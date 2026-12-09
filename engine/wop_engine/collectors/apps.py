"""Aplicativos instalados (spec 3.3). SOMENTE LEITURA.

Fontes:
- chaves de desinstalação do Registro (64 bits, 32 bits e do usuário atual);
- pacotes da Microsoft Store do usuário atual (Get-AppxPackage), com nome amigável lido do
  AppxManifest.xml e traduzido por SHLoadIndirectString (a mesma API que o Windows usa);
- serviços do Windows cujo executável fica dentro da pasta do aplicativo.

Tamanho: o informado pelo instalador (EstimatedSize); sem ele, a pasta de instalação é medida
em segundo plano (FolderSizer). Pastas genéricas ou compartilhadas não são medidas, porque o
número não representaria o aplicativo.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

import psutil

from ..core.logging_setup import get_logger
from . import _registry as reg

log = get_logger("collectors.apps")

UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
UNINSTALL_WOW = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"

# (raiz, caminho, escopo, arquitetura)
REG_SOURCES = [
    (reg.HKLM, UNINSTALL, "machine", "64 bits"),
    (reg.HKLM, UNINSTALL_WOW, "machine", "32 bits"),
    (reg.HKCU, UNINSTALL, "user", None),
]

UPDATE_RELEASE_TYPES = {"update", "hotfix", "security update", "service pack"}
KB_RE = re.compile(r"\(KB\d{6,}\)|^KB\d{6,}$", re.I)
GUID_RE = re.compile(r"\{[0-9A-Fa-f-]{36}\}")

CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

# --------------------------------------------------------------------------- utilidades


def norm(path: str | None) -> str | None:
    if not path:
        return None
    p = os.path.expandvars(path.strip().strip('"').replace("/", "\\"))
    if not p or not os.path.isabs(p):
        return None
    return os.path.normcase(os.path.normpath(p))


def is_within(path: str | None, directory: str | None) -> bool:
    if not path or not directory:
        return False
    return path == directory or path.startswith(directory.rstrip("\\") + "\\")


def parse_install_date(raw: Any) -> str | None:
    """InstallDate aparece como 20261128, 2026-11-22 ou carimbo Unix. Formato inválido → None."""
    if raw is None:
        return None
    s = str(raw).strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            d = datetime.strptime(s, fmt)
            return d.date().isoformat() if 1995 <= d.year <= datetime.now().year + 1 else None
        except ValueError:
            pass
    if s.isdigit() and len(s) in (9, 10):
        d = datetime.fromtimestamp(int(s), tz=timezone.utc)
        if 2000 <= d.year and d <= datetime.now(tz=timezone.utc):
            return d.date().isoformat()
    return None


def exe_from_command(cmd: str | None) -> str | None:
    """Executável de uma linha de comando ("C:\\a b\\x.exe" /arg ou C:\\a b\\x.exe /arg)."""
    if not cmd:
        return None
    cmd = cmd.strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 0 else None
    m = re.match(r"(.+?\.(?:exe|com|bat|cmd))(?:\s|$)", cmd, re.I)
    return m.group(1) if m else cmd.split(" ")[0]


def _generic_dirs() -> set[str]:
    env = os.environ
    candidates = [
        env.get("SystemRoot", r"C:\Windows"),
        env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("ProgramW6432"),
        env.get("ProgramData"), env.get("USERPROFILE"), env.get("LOCALAPPDATA"), env.get("APPDATA"),
        os.path.join(env.get("LOCALAPPDATA", ""), "Programs"),
        os.path.join(env.get("ProgramFiles", r"C:\Program Files"), "Common Files"),
        os.path.join(env.get("ProgramFiles", r"C:\Program Files"), "WindowsApps"),
        os.path.join(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Common Files"),
    ]
    return {n for n in (norm(c) for c in candidates if c) if n}


def generic_location_reason(path: str) -> str | None:
    """Motivo para NÃO medir uma pasta (medida não representaria o aplicativo)."""
    if re.fullmatch(r"[a-z]:\\?", path):
        return "O caminho registrado é a raiz de uma unidade."
    if path in _generic_dirs():
        return "O caminho registrado é uma pasta genérica do sistema, não a pasta do aplicativo."
    windir = norm(os.environ.get("SystemRoot", r"C:\Windows"))
    if is_within(path, windir):
        return "Fica dentro da pasta do Windows; o tamanho não é atribuível só a este item."
    return None


def infer_location(values: dict[str, Any]) -> tuple[str | None, str | None]:
    """Pasta de instalação: InstallLocation; sem ela, a pasta do desinstalador do próprio app."""
    loc = norm(values.get("InstallLocation"))
    if loc:
        return loc, "InstallLocation"
    exe = norm(exe_from_command(values.get("UninstallString")))
    if not exe:
        return None, None
    base = os.path.basename(exe)
    folder = os.path.dirname(exe)
    if not re.match(r"(unins|uninst|uninstall)", base, re.I):
        return None, None
    if "package cache" in folder or "\\installer" in folder or generic_location_reason(folder):
        return None, None
    return folder, "pasta do desinstalador"


def uninstall_method(values: dict[str, Any]) -> dict[str, Any]:
    cmd = values.get("UninstallString") or None
    if values.get("NoRemove") == 1:
        return {"kind": "none", "label": "O instalador não permite desinstalar (só modificar)", "command": None}
    if not cmd:
        return {"kind": "none", "label": "Nenhum desinstalador registrado", "command": None}
    low = cmd.lower()
    if values.get("WindowsInstaller") == 1 or "msiexec" in low:
        guid = GUID_RE.search(cmd)
        command = f"MsiExec.exe /X{guid.group(0)}" if guid else cmd
        return {"kind": "msi", "label": "Windows Installer (MSI)", "command": command}
    if low.startswith("winget "):
        return {"kind": "winget", "label": "Gerenciador de Pacotes do Windows (winget)", "command": cmd}
    if "steam://uninstall" in low:
        return {"kind": "launcher", "label": "Pelo Steam", "command": cmd}
    if "riotclientservices" in low:
        return {"kind": "launcher", "label": "Pelo Riot Client", "command": cmd}
    return {"kind": "exe", "label": "Desinstalador do fabricante", "command": cmd}


# --------------------------------------------------------------------------- Registro


def registry_entry(values: dict[str, Any], *, key: str, root_label: str, scope: str, arch: str | None) -> dict[str, Any] | None:
    name = (values.get("DisplayName") or "").strip()
    if not name:
        return None
    if values.get("SystemComponent") == 1 or values.get("ParentKeyName"):
        return None
    if str(values.get("ReleaseType") or "").lower() in UPDATE_RELEASE_TYPES or KB_RE.search(name):
        return None
    location, location_source = infer_location(values)
    installed = parse_install_date(values.get("InstallDate"))
    size_kb = values.get("EstimatedSize")
    size_bytes = int(size_kb) * 1024 if isinstance(size_kb, int) and size_kb > 0 else None
    return {
        "id": f"reg:{root_label}:{key}",
        "source": "registry",
        "name": name,
        "publisher": (values.get("Publisher") or "").strip() or None,
        "version": (str(values.get("DisplayVersion") or "")).strip() or None,
        "install_date": installed,
        "install_date_source": "InstallDate (Registro)" if installed else None,
        "location": location,
        "location_source": location_source,
        "registry_size_bytes": size_bytes,
        "scope": scope,
        "architecture": arch,
        "uninstall": uninstall_method(values),
        "registry_key": f"{root_label}\\{key}",
        "non_removable": False,
        "appx_signature": None,
    }


def read_registry_apps(
    subkeys: Callable[[int, str], Iterable[str]] = reg.subkeys,
    read_values: Callable[[int, str], dict[str, Any] | None] = reg.read_values,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str | None, str | None]] = set()
    for root, path, scope, arch in REG_SOURCES:
        root_label = reg.describe(root, path).replace("Registro ", "")
        for key in subkeys(root, path):
            values = read_values(root, f"{path}\\{key}")
            if not values:
                continue
            entry = registry_entry(values, key=key, root_label=root_label, scope=scope, arch=arch)
            if entry is None:
                continue
            ident = (entry["name"].lower(), entry["version"], (entry["publisher"] or "").lower())
            if ident in seen:  # mesmo programa registrado em duas visões do Registro
                continue
            seen.add(ident)
            out.append(entry)
    return out


# --------------------------------------------------------------------------- Microsoft Store

APPX_SCRIPT = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "@(Get-AppxPackage | Where-Object { -not $_.IsFramework -and -not $_.IsResourcePackage -and -not $_.IsBundle } |"
    " ForEach-Object { [pscustomobject]@{name=$_.Name; full=$_.PackageFullName; version=[string]$_.Version;"
    " kind=[string]$_.SignatureKind; nonremovable=[bool]$_.NonRemovable; location=$_.InstallLocation;"
    " arch=[string]$_.Architecture} }) | ConvertTo-Json -Compress -Depth 2"
)

ARCH_PT = {"X64": "64 bits", "X86": "32 bits", "Arm64": "ARM64", "Neutral": "Neutra"}


def run_appx_query() -> list[dict[str, Any]]:
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", APPX_SCRIPT],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        creationflags=CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS,
    )
    text = proc.stdout.strip()
    if not text:
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip()[:300] or f"PowerShell saiu com código {proc.returncode}")
        return []
    data = json.loads(text)
    return [data] if isinstance(data, dict) else data


def load_indirect_string(source: str) -> str | None:
    buf = ctypes.create_unicode_buffer(1024)
    try:
        hr = ctypes.windll.shlwapi.SHLoadIndirectString(source, buf, len(buf), None)
    except (AttributeError, OSError):
        return None
    return (buf.value or None) if hr == 0 else None


def resolve_resource(value: str | None, package_name: str, full_name: str,
                     loader: Callable[[str], str | None] = load_indirect_string) -> str | None:
    """Traduz 'ms-resource:Chave' do manifesto para o texto exibido pelo Windows."""
    if not value:
        return None
    if not value.startswith("ms-resource:"):
        return value
    key = value[len("ms-resource:"):]
    if key.startswith("//"):
        uris = [f"ms-resource:{key}"]
    elif key.startswith("/"):
        uris = [f"ms-resource://{package_name}{key}"]
    else:
        uris = [f"ms-resource://{package_name}/resources/{key}", f"ms-resource://{package_name}/{key}"]
    for uri in uris:
        text = loader(f"@{{{full_name}?{uri}}}")
        if text and not text.startswith("ms-resource:"):
            return text
    return None


def manifest_info(location: str | None) -> dict[str, Any]:
    """Nome, fabricante e se algum app do pacote aparece na lista de apps do Windows."""
    info: dict[str, Any] = {"display_name": None, "publisher": None, "listed": None}
    if not location:
        return info
    try:
        with open(os.path.join(location, "AppxManifest.xml"), encoding="utf-8-sig") as fh:
            xml = fh.read()
    except OSError:
        return info
    props = re.search(r"<Properties>(.*?)</Properties>", xml, re.S)
    block = props.group(1) if props else xml
    dn = re.search(r"<DisplayName>(.*?)</DisplayName>", block, re.S)
    pdn = re.search(r"<PublisherDisplayName>(.*?)</PublisherDisplayName>", block, re.S)
    info["display_name"] = dn.group(1).strip() if dn else None
    info["publisher"] = pdn.group(1).strip() if pdn else None
    apps = len(re.findall(r"<Application\s", xml))
    hidden = len(re.findall(r'AppListEntry\s*=\s*"none"', xml))
    info["listed"] = apps > hidden
    return info


def is_hidden_system_package(entry: dict[str, Any]) -> bool:
    """Pacote interno do Windows que o próprio Windows não mostra em Configurações › Aplicativos."""
    return entry.get("appx_signature") == "System" and entry.get("listed") is False


def appx_entry(p: dict[str, Any], loader: Callable[[str], str | None] = load_indirect_string) -> dict[str, Any]:
    name_id, full = p.get("name") or "", p.get("full") or ""
    location = norm(p.get("location"))
    manifest = manifest_info(p.get("location"))
    display = resolve_resource(manifest["display_name"], name_id, full, loader) or name_id
    publisher = resolve_resource(manifest["publisher"], name_id, full, loader)
    kind = p.get("kind") or ""
    installed = None
    if location:
        try:
            installed = datetime.fromtimestamp(os.stat(location).st_ctime).date().isoformat()
        except OSError:
            pass
    if kind == "System" or p.get("nonremovable"):
        uninstall = {"kind": "none", "label": "Não pode ser desinstalado (pacote do sistema)", "command": None}
    else:
        uninstall = {"kind": "settings", "label": "Configurações do Windows › Aplicativos", "command": None}
    return {
        "id": f"appx:{full}",
        "source": "appx",
        "name": display,
        "publisher": publisher,
        "version": p.get("version") or None,
        "install_date": installed,
        "install_date_source": "Criação da pasta desta versão do pacote" if installed else None,
        "location": location,
        "location_source": "InstallLocation (pacote)" if location else None,
        "registry_size_bytes": None,
        "scope": "user",
        "architecture": ARCH_PT.get(p.get("arch") or "", p.get("arch") or None),
        "uninstall": uninstall,
        "registry_key": None,
        "package_name": name_id,
        "non_removable": bool(p.get("nonremovable")),
        "appx_signature": kind or None,
        "listed": manifest["listed"],
    }


# --------------------------------------------------------------------------- serviços


def service_locations() -> list[dict[str, str]]:
    """Serviços com a pasta do executável (para associar a aplicativos)."""
    out = []
    for svc in psutil.win_service_iter():
        try:
            exe = norm(exe_from_command(svc.binpath()))
            if exe:
                out.append({"name": svc.name(), "display_name": svc.display_name(), "exe": exe})
        except (psutil.Error, OSError):
            continue
    return out


# --------------------------------------------------------------------------- tamanho de pastas

Size = dict[str, Any]  # {"status": "ok"|"pending"|"unavailable", "bytes": int|None, "reason": str|None, "files": int|None}


def measure_folder(path: str) -> Size:
    if not os.path.isdir(path):
        return {"status": "unavailable", "bytes": None, "files": None, "reason": "A pasta de instalação não existe mais."}
    total = files = denied = 0
    errors: list[OSError] = []
    for root, _dirs, names in os.walk(path, onerror=errors.append):
        for n in names:
            try:
                st = os.lstat(os.path.join(root, n))
                total += st.st_size
                files += 1
            except OSError:
                denied += 1
    denied += len(errors)
    if files == 0 and denied:
        return {"status": "unavailable", "bytes": None, "files": None, "reason": "O Windows negou acesso à pasta."}
    reason = f"{denied} item(ns) sem acesso não foram contados; o valor real pode ser maior." if denied else None
    return {"status": "ok", "bytes": total, "files": files, "reason": reason}


class FolderSizer:
    """Mede pastas em segundo plano (uma por vez, prioridade normal), com cache da sessão."""

    def __init__(self, measure: Callable[[str], Size] = measure_folder) -> None:
        self._measure = measure
        self._lock = threading.Lock()
        self._cache: dict[str, Size] = {}
        self._queue: list[str] = []
        self._worker: threading.Thread | None = None

    def get(self, path: str) -> Size:
        with self._lock:
            if path in self._cache:
                return self._cache[path]
            if path not in self._queue:
                self._queue.append(path)
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, name="wop-folder-sizes", daemon=True)
                self._worker.start()
        return {"status": "pending", "bytes": None, "files": None, "reason": None}

    def pending_count(self) -> int:
        with self._lock:
            return len(self._queue)

    def invalidate(self) -> None:
        with self._lock:
            self._cache.clear()

    def _run(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    return
                path = self._queue[0]
            started = time.monotonic()
            try:
                result = self._measure(path)
            except Exception as exc:  # nunca derrubar o worker
                log.warning("Falha ao medir %s: %s", path, exc)
                result = {"status": "unavailable", "bytes": None, "files": None, "reason": "Falha ao medir a pasta."}
            log.debug("Pasta medida em %.0f ms: %s", (time.monotonic() - started) * 1000, path)
            with self._lock:
                self._cache[path] = result
                if self._queue and self._queue[0] == path:
                    self._queue.pop(0)


# --------------------------------------------------------------------------- consulta de um item (Etapa 4F)


def find_registry_app(
    app_id: str,
    read_values: Callable[[int, str], dict[str, Any] | None] = reg.read_values,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(entrada, valores brutos) de um aplicativo do Registro pelo id da lista, lido agora; None se sumiu."""
    if not isinstance(app_id, str) or not app_id.startswith("reg:"):
        return None
    root_label, sep, key = app_id[4:].rpartition(":")
    if not sep or not key or "\\" in key:
        return None
    for root, path, scope, arch in REG_SOURCES:
        if reg.describe(root, path).replace("Registro ", "") != root_label:
            continue
        values = read_values(root, f"{path}\\{key}")
        if not values:
            return None
        entry = registry_entry(values, key=key, root_label=root_label, scope=scope, arch=arch)
        return (entry, values) if entry else None
    return None


def split_command(cmd: str) -> tuple[str, str]:
    """(executável, parâmetros) de uma linha de comando de desinstalação."""
    cmd = cmd.strip()
    exe = exe_from_command(cmd) or ""
    if cmd.startswith('"'):
        rest = cmd[len(exe) + 2:]
    else:
        rest = cmd[len(exe):]
    return exe, rest.strip()
