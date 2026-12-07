"""Itens que iniciam com o Windows (spec 4). SOMENTE LEITURA.

Fontes (todas legíveis sem administrador):
- Registro Run/RunOnce (usuário, máquina 64 e 32 bits) e Policies\\Explorer\\Run;
- pastas de Inicialização (usuário e todos os usuários), com atalhos resolvidos;
- tarefas de inicialização de apps da Microsoft Store (windows.startupTask);
- tarefas agendadas com gatilho "ao fazer logon" ou "ao iniciar o computador".

Status: o mesmo registro que o Gerenciador de Tarefas usa (Explorer\\StartupApproved), o estado
das tarefas de inicialização da Store (AppModel\\SystemAppData) e o estado das tarefas agendadas.
"""

from __future__ import annotations

import os
import re
import struct
import winreg
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from ..core.logging_setup import get_logger
from . import _registry as reg
from .apps import exe_from_command, norm, resolve_resource

log = get_logger("collectors.startup")

CV = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
CV_WOW = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion"
APPROVED = CV + r"\Explorer\StartupApproved"
HKCR = winreg.HKEY_CLASSES_ROOT
APPMODEL_PACKAGES = r"Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
APPMODEL_STATE = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData"

ROOT_LABEL = {reg.HKLM: "HKLM", reg.HKCU: "HKCU"}

# (raiz, chave, tipo, escopo, arquitetura, subchave do StartupApproved ou None)
REGISTRY_SOURCES = [
    (reg.HKCU, CV + r"\Run", "run", "user", None, "Run"),
    (reg.HKCU, CV + r"\RunOnce", "runonce", "user", None, None),
    (reg.HKLM, CV + r"\Run", "run", "machine", "64 bits", "Run"),
    (reg.HKLM, CV_WOW + r"\Run", "run", "machine", "32 bits", "Run32"),
    (reg.HKLM, CV + r"\RunOnce", "runonce", "machine", "64 bits", None),
    (reg.HKLM, CV_WOW + r"\RunOnce", "runonce", "machine", "32 bits", None),
    (reg.HKCU, CV + r"\Policies\Explorer\Run", "policy", "user", None, None),
    (reg.HKLM, CV + r"\Policies\Explorer\Run", "policy", "machine", None, None),
]

SOURCE_LABELS = {
    "run": "Registro (Run)",
    "runonce": "Registro (RunOnce: executa uma vez)",
    "policy": "Registro (política de grupo)",
    "startup_folder": "Pasta de Inicialização",
    "appx": "App da Microsoft Store",
    "task": "Tarefa agendada",
}

TASK_TRIGGER_BOOT = 8
TASK_TRIGGER_LOGON = 9
TASK_ACTION_EXEC = 0

# --------------------------------------------------------------------------- utilidades


def filetime_to_iso(raw: bytes) -> str | None:
    if len(raw) < 12:
        return None
    (ft,) = struct.unpack_from("<Q", raw, 4)
    if ft == 0:
        return None
    try:
        dt = datetime(1601, 1, 1, tzinfo=timezone.utc).timestamp() + ft / 10_000_000
        return datetime.fromtimestamp(dt, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def approved_state(raw: Any) -> tuple[str, str | None] | None:
    """StartupApproved: 1º byte par = ativado, ímpar = desativado; bytes 4–11 = quando foi desativado."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 1:
        return None
    if raw[0] & 1:
        return "disabled", filetime_to_iso(bytes(raw))
    return "enabled", None


def resolve_exe(command: str | None) -> str | None:
    """Executável principal (rundll32 → a DLL; nome solto → System32 se existir)."""
    exe = exe_from_command(command)
    if not exe:
        return None
    exe = os.path.expandvars(exe)
    if os.path.basename(exe).lower() == "rundll32.exe" and command:
        rest = command[command.lower().find("rundll32") :].split(None, 1)
        if len(rest) == 2:
            dll = rest[1].split(",", 1)[0].strip().strip('"')
            exe = os.path.expandvars(dll)
    if not os.path.isabs(exe):
        sysdir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        for candidate in (exe, exe + ".exe"):
            p = os.path.join(sysdir, candidate)
            if os.path.isfile(p):
                return norm(p)
        return None
    return norm(exe)


def _status(state: str, label: str, since: str | None = None, source: str | None = None) -> dict[str, Any]:
    return {"state": state, "label": label, "since": since, "source": source}


STATE_LABELS = {
    "enabled": "Ativado",
    "disabled": "Desativado",
    "run_once": "Executa uma vez no próximo logon",
    "policy": "Definido por política (ativado)",
    "disabled_policy": "Desativado por política",
}


def _item(**kw: Any) -> dict[str, Any]:
    exe = kw.get("exe")
    kw.setdefault("exe_exists", bool(exe) and os.path.exists(exe))
    kw["source_label"] = SOURCE_LABELS[kw["source"]]
    return kw


# --------------------------------------------------------------------------- Registro


def read_registry_items(
    read_values: Callable[[int, str], dict[str, Any] | None] = reg.read_values,
) -> list[dict[str, Any]]:
    out = []
    for root, path, kind, scope, arch, approved_sub in REGISTRY_SOURCES:
        values = read_values(root, path) or {}
        approved = (read_values(root, f"{APPROVED}\\{approved_sub}") or {}) if approved_sub else {}
        for name, command in values.items():
            if not name or not isinstance(command, str) or not command.strip():
                continue
            if kind == "runonce":
                status = _status("run_once", STATE_LABELS["run_once"])
            elif kind == "policy":
                status = _status("policy", STATE_LABELS["policy"], source="Políticas do Windows")
            else:
                st = approved_state(approved.get(name))
                src = f"{ROOT_LABEL[root]}\\{APPROVED}\\{approved_sub}"
                if st is None:  # sem registro no StartupApproved = ativado (padrão do Windows)
                    status = _status("enabled", STATE_LABELS["enabled"], source="Padrão (sem registro em StartupApproved)")
                else:
                    status = _status(st[0], STATE_LABELS[st[0]], st[1], src)
            out.append(_item(
                approved_key={"root": ROOT_LABEL[root], "path": f"{APPROVED}\\{approved_sub}", "name": name} if approved_sub else None,
                id=f"reg:{ROOT_LABEL[root]}:{path}:{name}",
                source=kind,
                origin=f"{ROOT_LABEL[root]}\\{path}",
                name=name,
                command=command,
                exe=resolve_exe(command),
                scope=scope,
                architecture=arch,
                status=status,
            ))
    return out


# --------------------------------------------------------------------------- pastas de Inicialização


def startup_folders() -> list[tuple[str, str, int]]:
    appdata = os.environ.get("APPDATA", "")
    programdata = os.environ.get("ProgramData", r"C:\ProgramData")
    return [
        (os.path.join(appdata, r"Microsoft\Windows\Start Menu\Programs\Startup"), "user", reg.HKCU),
        (os.path.join(programdata, r"Microsoft\Windows\Start Menu\Programs\StartUp"), "machine", reg.HKLM),
    ]


def resolve_shortcut(path: str) -> tuple[str | None, str]:
    """Destino e argumentos de um atalho .lnk (IShellLink, somente leitura)."""
    import pythoncom
    from win32com.shell import shell

    def read() -> tuple[str | None, str]:
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(path, 0)
        return link.GetPath(0)[0] or None, link.GetArguments() or ""

    pythoncom.CoInitialize()
    try:
        return read()  # objetos COM são liberados ao sair de read(), antes do CoUninitialize
    finally:
        pythoncom.CoUninitialize()


def read_folder_items(
    folders: Iterable[tuple[str, str, int]] | None = None,
    read_values: Callable[[int, str], dict[str, Any] | None] = reg.read_values,
    shortcut: Callable[[str], tuple[str | None, str]] = resolve_shortcut,
) -> list[dict[str, Any]]:
    out = []
    for folder, scope, root in folders if folders is not None else startup_folders():
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        approved = read_values(root, f"{APPROVED}\\StartupFolder") or {}
        for fname in names:
            full = os.path.join(folder, fname)
            if fname.lower() == "desktop.ini" or not os.path.isfile(full):
                continue
            if fname.lower().endswith(".lnk"):
                try:
                    target, args = shortcut(full)
                except Exception as exc:
                    log.info("Atalho ilegível %s: %s", full, exc)
                    target, args = None, ""
                command = f'"{target}" {args}'.strip() if target else full
                exe = norm(target) if target else None
            else:
                command, exe = full, norm(full)
            st = approved_state(approved.get(fname))
            if st is None:
                status = _status("enabled", STATE_LABELS["enabled"], source="Padrão (sem registro em StartupApproved)")
            else:
                status = _status(st[0], STATE_LABELS[st[0]], st[1], f"{ROOT_LABEL[root]}\\{APPROVED}\\StartupFolder")
            out.append(_item(
                approved_key={"root": ROOT_LABEL[root], "path": f"{APPROVED}\\StartupFolder", "name": fname},
                id=f"folder:{scope}:{fname}",
                source="startup_folder",
                origin=folder,
                name=os.path.splitext(fname)[0],
                command=command,
                exe=exe,
                scope=scope,
                architecture=None,
                status=status,
                file=full,
            ))
    return out


# --------------------------------------------------------------------------- Microsoft Store

APPX_STATES = {
    0: ("disabled", "Desativado"),
    1: ("disabled", "Desativado pelo usuário"),
    2: ("enabled", "Ativado"),
    3: ("disabled_policy", "Desativado por política"),
    4: ("policy", "Ativado por política"),
}

_STARTUP_EXT_RE = re.compile(
    r'<(?:\w+:)?Extension\b[^>]*Category="windows\.startupTask"[^>]*>(.*?)</(?:\w+:)?Extension>', re.S
)


def parse_startup_tasks(xml: str) -> list[dict[str, Any]]:
    tasks = []
    for m in _STARTUP_EXT_RE.finditer(xml):
        head = xml[m.start() : m.start() + xml[m.start():].find(">") + 1]
        exe = re.search(r'Executable="([^"]+)"', head)
        if not exe:  # herdado do <Application> que contém a extensão
            apps = list(re.finditer(r"<Application\s[^>]*>", xml[: m.start()]))
            exe = re.search(r'Executable="([^"]+)"', apps[-1].group(0)) if apps else None
        body = m.group(1)
        tid = re.search(r'TaskId="([^"]+)"', body)
        if not tid:
            continue
        enabled = re.search(r'Enabled="(\w+)"', body)
        dname = re.search(r'DisplayName="([^"]+)"', body)
        tasks.append({
            "task_id": tid.group(1),
            "executable": exe.group(1) if exe else None,
            "default_enabled": (enabled.group(1).lower() == "true") if enabled else False,
            "display_name": dname.group(1) if dname else None,
        })
    return tasks


def split_full_name(full: str) -> tuple[str, str, str] | None:
    """Nome_Versão_Arquitetura_IdRecurso_IdEditor → (nome, id_recurso, família)."""
    parts = full.split("_")
    if len(parts) != 5:
        return None
    name, _ver, _arch, resource, pub = parts
    return name, resource, f"{name}_{pub}"


def _hkcr_subkeys(path: str) -> list[str]:
    try:
        with winreg.OpenKey(HKCR, path, 0, winreg.KEY_READ) as key:
            out, i = [], 0
            while True:
                try:
                    out.append(winreg.EnumKey(key, i))
                    i += 1
                except OSError:
                    return out
    except OSError:
        return []


def _hkcr_values(path: str) -> dict[str, Any]:
    try:
        with winreg.OpenKey(HKCR, path, 0, winreg.KEY_READ) as key:
            out, i = {}, 0
            while True:
                try:
                    n, v, _t = winreg.EnumValue(key, i)
                    out[n] = v
                    i += 1
                except OSError:
                    return out
    except OSError:
        return {}


def installed_packages() -> list[dict[str, Any]]:
    """Pacotes do usuário (repositório do AppModel): nome amigável e pasta, sem PowerShell."""
    out = []
    for full in _hkcr_subkeys(APPMODEL_PACKAGES):
        parsed = split_full_name(full)
        if not parsed or parsed[1]:  # pacotes de recursos (idioma/escala) não têm tarefas
            continue
        vals = _hkcr_values(f"{APPMODEL_PACKAGES}\\{full}")
        out.append({"full": full, "name": parsed[0], "family": parsed[2],
                    "display_name": vals.get("DisplayName"), "root": vals.get("PackageRootFolder")})
    return out


def read_manifest(root: str | None) -> str | None:
    if not root:
        return None
    try:
        with open(os.path.join(root, "AppxManifest.xml"), encoding="utf-8-sig") as fh:
            return fh.read()
    except OSError:
        return None


def read_appx_items(
    packages: Callable[[], list[dict[str, Any]]] = installed_packages,
    manifest: Callable[[str | None], str | None] = read_manifest,
    read_values: Callable[[int, str], dict[str, Any] | None] = reg.read_values,
) -> list[dict[str, Any]]:
    out = []
    for pkg in packages():
        xml = manifest(pkg["root"])
        if not xml or "windows.startupTask" not in xml:
            continue
        for task in parse_startup_tasks(xml):
            vals = read_values(reg.HKCU, f"{APPMODEL_STATE}\\{pkg['family']}\\{task['task_id']}") or {}
            state_raw = vals.get("State")
            if state_raw in APPX_STATES:
                state, label = APPX_STATES[state_raw]
                source = "Estado salvo pelo Windows (AppModel\\SystemAppData)"
            else:
                state, label = ("enabled", "Ativado") if task["default_enabled"] else ("disabled", "Desativado")
                source = "Padrão definido pelo app (manifesto)"
            since = None
            ts = vals.get("LastDisabledTime")
            if state != "enabled" and isinstance(ts, int) and ts > 0:
                since = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
            exe = norm(os.path.join(pkg["root"], task["executable"])) if pkg["root"] and task["executable"] else None
            display = pkg.get("display_name")
            if display and str(display).startswith("ms-resource:"):
                display = resolve_resource(display, pkg["name"], pkg["full"])
            if not display or str(display).startswith("@"):
                display = task["display_name"] or pkg["name"]
            out.append(_item(
                approved_key={"root": "HKCU", "path": f"{APPMODEL_STATE}\\{pkg['family']}\\{task['task_id']}", "name": "State",
                              "kind": "appx"},
                id=f"appx:{pkg['family']}:{task['task_id']}",
                source="appx",
                origin=f"Pacote {pkg['full']}",
                name=display,
                command=task["executable"] or "(definido pelo pacote)",
                exe=exe,
                scope="user",
                architecture=None,
                status=_status(state, label, since, source),
                package_root=norm(pkg["root"]),
            ))
    return out


# --------------------------------------------------------------------------- tarefas agendadas


def current_user_ids() -> set[str]:
    """Formas como o Agendador identifica o usuário atual (nome, DOMÍNIO\\nome, SID), em minúsculas."""
    out: set[str] = set()
    user, domain = os.environ.get("USERNAME", ""), os.environ.get("USERDOMAIN", "")
    if user:
        out |= {user.lower(), f"{domain}\\{user}".lower()}
    try:
        import win32api
        import win32security

        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        out.add(win32security.ConvertSidToStringSid(sid).lower())
    except Exception:
        pass
    return out


def task_user_owned(user_id: str | None, run_level: int | None, me: set[str] | None = None) -> bool:
    """Tarefa da própria conta, sem "executar com privilégios mais altos": alterável sem administrador."""
    if not user_id or run_level not in (0, None):
        return False
    return user_id.lower() in (me if me is not None else current_user_ids())


def _task_item(task: Any, d: Any, triggers: list[int]) -> dict[str, Any]:
    exec_actions = [a for a in d.Actions if a.Type == TASK_ACTION_EXEC]
    if exec_actions:
        a = exec_actions[0]
        command = f'"{a.Path}" {a.Arguments or ""}'.strip()
        exe = resolve_exe(f'"{os.path.expandvars(a.Path)}"')
    else:
        command, exe = "(ação que não executa um programa)", None
    enabled = bool(task.Enabled)
    try:
        user_id, group_id, run_level = d.Principal.UserId or None, d.Principal.GroupId or None, d.Principal.RunLevel
    except Exception:
        user_id = group_id = run_level = None
    owned = task_user_owned(user_id, run_level)
    return _item(
        id=f"task:{task.Path}",
        source="task",
        origin=f"Agendador de Tarefas: {task.Path}",
        name=task.Name,
        command=command,
        exe=exe,
        scope="user" if owned else "machine",
        architecture=None,
        status=_status("enabled" if enabled else "disabled", "Ativada" if enabled else "Desativada", source="Agendador de Tarefas"),
        trigger="Ao iniciar o computador" if TASK_TRIGGER_BOOT in triggers else "Ao fazer logon",
        author=(d.RegistrationInfo.Author or None),
        task_path=task.Path,
        principal={"user": user_id, "group": group_id, "run_level": run_level},
    )


def read_task(path: str) -> dict[str, Any] | None:
    """Uma tarefa de logon/inicialização pelo caminho (fora da pasta \\Microsoft). SOMENTE LEITURA."""
    import pythoncom
    import win32com.client

    parent, _, name = path.rpartition("\\")
    if not name or parent.lower().startswith("\\microsoft"):
        return None

    def read() -> dict[str, Any] | None:
        svc = win32com.client.Dispatch("Schedule.Service")
        svc.Connect()
        try:
            task = svc.GetFolder(parent or "\\").GetTask(name)
        except Exception:
            return None
        d = task.Definition
        triggers = [t.Type for t in d.Triggers]
        if TASK_TRIGGER_BOOT not in triggers and TASK_TRIGGER_LOGON not in triggers:
            return None
        return _task_item(task, d, triggers)

    pythoncom.CoInitialize()
    try:
        return read()
    finally:
        pythoncom.CoUninitialize()


def find_item(item_id: str) -> dict[str, Any] | None:
    """Relê AGORA um item de inicialização pelo id (para revisão e revalidação). SOMENTE LEITURA."""
    if not isinstance(item_id, str):
        return None
    kind = item_id.split(":", 1)[0]
    if kind == "task":
        return read_task(item_id[len("task:"):])
    readers = {"reg": read_registry_items, "folder": read_folder_items, "appx": read_appx_items}
    if kind not in readers:
        return None
    return next((i for i in readers[kind]() if i["id"] == item_id), None)


def read_task_items() -> dict[str, Any]:
    """Tarefas com gatilho de logon/inicialização. As da pasta \\Microsoft\\ são só contadas."""
    import pythoncom
    import win32com.client

    items: list[dict[str, Any]] = []
    microsoft = 0
    denied = 0

    def collect() -> None:
        svc = win32com.client.Dispatch("Schedule.Service")
        svc.Connect()

        def walk(folder: Any) -> None:
            nonlocal microsoft, denied
            try:
                tasks = list(folder.GetTasks(1))  # 1 = incluir ocultas
            except Exception:
                denied += 1
                return
            for task in tasks:
                try:
                    d = task.Definition
                    triggers = [t.Type for t in d.Triggers]
                    if TASK_TRIGGER_BOOT not in triggers and TASK_TRIGGER_LOGON not in triggers:
                        continue
                    if folder.Path.lower().startswith("\\microsoft\\") or folder.Path.lower() == "\\microsoft":
                        microsoft += 1
                        continue
                    items.append(_task_item(task, d, triggers))
                except Exception:
                    denied += 1
            try:
                for sub in folder.GetFolders(0):
                    walk(sub)
            except Exception:
                denied += 1

        walk(svc.GetFolder("\\"))

    pythoncom.CoInitialize()
    try:
        collect()  # objetos COM liberados ao sair de collect(), antes do CoUninitialize
    finally:
        pythoncom.CoUninitialize()
    return {"items": items, "microsoft_hidden": microsoft, "denied": denied}
