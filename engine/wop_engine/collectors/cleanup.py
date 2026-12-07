"""Análise de limpeza (spec 6, Etapa 3B). SOMENTE LEITURA: nada é excluído, movido ou alterado.

- Só olha os caminhos das regras curadas (knowledge/cleanup_rules.json); nunca busca por extensão,
  nome ou tamanho fora delas. Pastas pessoais (Documentos, Downloads, Área de Trabalho…) nunca entram.
- Critério de idade usa a data MAIS RECENTE entre criação e modificação: um arquivo extraído agora
  com data antiga (comum em instaladores) não é considerado "antigo".
- Não segue junções/links de pasta, não soma arquivos só na nuvem e conta o que o Windows nega.
- Uma pasta já coberta por uma regra anterior não é somada de novo.
- Roda em segundo plano com prioridade baixa e pode ser cancelada.
"""

from __future__ import annotations

import ctypes
import fnmatch
import glob
import heapq
import os
import stat
import threading
import time
from ctypes import wintypes
from datetime import datetime, timezone
from typing import Any, Callable

from ..core.logging_setup import get_logger
from ..knowledge import catalog
from .storage import CLOUD_ONLY, _background

log = get_logger("collectors.cleanup")

SAMPLE_FILES = 20
VALID_RISKS = {"low", "moderate", "high", "protected"}
VALID_KINDS = {"files", "recycle_bin", "info", "do_cache"}
CREATE_NO_WINDOW = 0x08000000

# Bases permitidas para regras (depois de expandir variáveis). Nenhuma regra pode apontar para a
# própria pasta do usuário ou para pastas pessoais.
PERSONAL_NAMES = {"desktop", "documents", "downloads", "pictures", "videos", "music", "onedrive",
                  "área de trabalho", "documentos", "imagens", "vídeos", "músicas"}


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else None


def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(p))


# --------------------------------------------------------------------------- regras


def load_rules() -> dict[str, Any]:
    return catalog.cleanup_rules()


def _crosses_link(path: str) -> bool:
    """True se algum trecho do caminho é junção ou link simbólico (nomes curtos 8.3 não contam)."""
    cur = os.path.normpath(path)
    while True:
        try:
            if os.lstat(cur).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return True
        except OSError:
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent


def _access_denied(path: str) -> bool:
    """True se o Windows nega até a consulta do item (existe, mas só com administrador)."""
    try:
        os.stat(path)
    except PermissionError:
        return True
    except OSError:
        return False
    return False


def expand_rule_paths(rule: dict[str, Any], denied: list[str] | None = None) -> list[str]:
    """Pastas existentes de uma regra: variáveis expandidas, '*' resolvido, junções descartadas.

    Caminhos que existem mas o Windows nega (sem administrador) vão para `denied`, quando informado.
    """
    out: list[str] = []
    denied = denied if denied is not None else []
    for raw in rule.get("paths", []):
        path = os.path.expandvars(raw)
        if "%" in path:
            continue  # variável inexistente nesta máquina
        matches = sorted(glob.glob(glob.escape(path).replace("[*]", "*"))) if "*" in path else [path]
        for m in matches:
            if not os.path.isdir(m):
                if "*" not in path and _access_denied(m):
                    denied.append(os.path.normpath(m))
                continue
            # descarta caminhos que passem por junção/link (o conteúdo real estaria em outro lugar)
            if _crosses_link(m):
                continue
            out.append(os.path.normpath(m))
    return out


def rule_path_is_safe(path: str, profile: str | None = None) -> bool:
    """Garante que a regra não aponta para a pasta do usuário nem para pastas pessoais."""
    profile = _norm(profile or os.environ.get("USERPROFILE", ""))
    target = _norm(os.path.expandvars(path))
    if not os.path.isabs(target) or len(target) <= 3:
        return False
    if profile and target == profile:
        return False
    if profile and target.startswith(profile + "\\"):
        first = target[len(profile) + 1 :].split("\\", 1)[0]
        if first != "appdata":
            return False
    return not any(part in PERSONAL_NAMES or part.startswith("onedrive") for part in target.split("\\"))


# --------------------------------------------------------------------------- Lixeira


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def query_recycle_bin(drive: str) -> tuple[int, int] | None:
    """(bytes, itens) da Lixeira de uma unidade pela API oficial; None se indisponível."""
    try:
        info = _SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(info)
        hr = ctypes.windll.shell32.SHQueryRecycleBinW(ctypes.c_wchar_p(drive), ctypes.byref(info))
        if hr != 0:
            return None
        return int(info.i64Size), int(info.i64NumItems)
    except (AttributeError, OSError):
        return None


# --------------------------------------------------------------------------- Otimização de Entrega (4D-2)


def query_do_cache() -> int | None:
    """Tamanho do cache da Otimização de Entrega informado pelo próprio Windows (não exige administrador,
    ao contrário de ler a pasta). None se o serviço não respondeu."""
    import subprocess

    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "(Get-DeliveryOptimizationPerfSnap -ErrorAction Stop).CacheSizeBytes"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (proc.stdout or "").strip()
    return int(text) if proc.returncode == 0 and text.isdigit() else None


def fixed_drives() -> list[str]:
    import psutil

    out = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        out.append(part.mountpoint)
    return out


# --------------------------------------------------------------------------- resultado de uma pasta


class _PathTotals:
    __slots__ = ("path", "files", "bytes", "eligible_files", "eligible_bytes", "oldest", "newest", "denied",
                 "skipped_links", "cloud_only", "sample")

    def __init__(self, path: str) -> None:
        self.path = path
        self.files = self.bytes = self.eligible_files = self.eligible_bytes = 0
        self.oldest: float | None = None
        self.newest: float | None = None
        self.denied = self.skipped_links = self.cloud_only = 0
        self.sample: list[tuple[int, str, float]] = []

    def as_dict(self) -> dict[str, Any]:
        return {"path": self.path, "files": self.files, "bytes": self.bytes,
                "recoverable_files": self.eligible_files, "recoverable_bytes": self.eligible_bytes,
                "oldest": _iso(self.oldest), "newest": _iso(self.newest), "denied": self.denied,
                "skipped_links": self.skipped_links, "cloud_only": self.cloud_only, "access_denied": False}


# --------------------------------------------------------------------------- varredura


class CleanupScan:
    """Uma análise. Rode com start(); acompanhe com progress(); cancele com cancel()."""

    def __init__(self, rules: list[dict[str, Any]] | None = None, *, background: bool = True, now: float | None = None,
                 recycle_query: Callable[[str], tuple[int, int] | None] = query_recycle_bin,
                 drives: Callable[[], list[str]] = fixed_drives,
                 do_query: Callable[[], int | None] = query_do_cache,
                 on_done: Callable[["CleanupScan"], None] | None = None) -> None:
        data = load_rules()
        self.rules = rules if rules is not None else data["rules"]
        self.groups: dict[str, str] = data["groups"]
        self._background = background
        self._now = now
        self._recycle_query = recycle_query
        self._drives = drives
        self._do_query = do_query
        self._on_done = on_done
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self.state = "pending"  # pending → running → done | cancelled | error
        self.error: str | None = None
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.rules_done = 0
        self.files = 0
        self.bytes = 0
        self.current = ""
        self.result: dict[str, Any] | None = None
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ controle

    def start(self) -> None:
        self.state = "running"
        self.started_at = time.time()
        self._thread = threading.Thread(target=self._run, name="wop-cleanup-scan", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def progress(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self.state, "rules_done": self.rules_done, "rules_total": len(self.rules),
                "files": self.files, "bytes": self.bytes, "current": self.current, "error": self.error,
                "started_at": self.started_at, "finished_at": self.finished_at,
                "elapsed_s": round((self.finished_at or time.time()) - self.started_at, 1) if self.started_at else 0,
            }

    def _run(self) -> None:
        if self._background:
            _background(True)
        state, error = "done", None
        try:
            self._scan()
            self.finished_at = time.time()
            if self._cancel.is_set():
                state = "cancelled"
            elif self._on_done:
                try:
                    self._on_done(self)
                except Exception:
                    log.exception("Falha ao gravar a análise de limpeza")
        except Exception as exc:  # nunca derrubar o motor
            log.exception("Falha na análise de limpeza")
            state, error = "error", f"Falha inesperada na análise: {exc}"
        finally:
            if self._background:
                _background(False)
            with self._lock:
                self.finished_at = self.finished_at or time.time()
                self.state, self.error = state, error

    def _scan(self) -> None:
        now = self._now if self._now is not None else time.time()
        covered: list[str] = []  # pastas já somadas por regras anteriores
        categories = []
        for rule in self.rules:
            if self._cancel.is_set():
                return
            with self._lock:
                self.current = rule["label"]
            if rule["kind"] == "recycle_bin":
                cat = self._recycle(rule)
            elif rule["kind"] == "do_cache":
                cat = self._do_cache(rule)
            else:
                cat = self._files_rule(rule, now, covered)
            if cat is None:
                return  # cancelado no meio
            categories.append(cat)
            with self._lock:
                self.rules_done += 1
        self.result = self._summarize(categories)

    # ------------------------------------------------------------------ regras

    def _base(self, rule: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": rule["id"], "group": rule["group"], "group_label": self.groups.get(rule["group"], rule["group"]),
            "label": rule["label"], "kind": rule["kind"], "risk": rule["risk"], "confidence": rule["confidence"],
            "criterion": rule["criterion"], "recommendation": rule["recommendation"], "note": rule.get("note") or None,
            "requires_admin": bool(rule.get("requires_admin")), "min_age_hours": rule.get("min_age_hours", 0),
            "counted": rule["kind"] != "info",
            "measured": rule["kind"] == "recycle_bin" or bool(rule.get("paths")),
            "files": 0, "bytes": 0, "recoverable_files": 0, "recoverable_bytes": 0,
            "oldest": None, "newest": None, "denied": 0, "paths": [], "sample": [], "found": False,
        }

    def _recycle(self, rule: dict[str, Any]) -> dict[str, Any]:
        cat = self._base(rule)
        for drive in self._drives():
            r = self._recycle_query(drive)
            if r is None:
                continue
            size, items = r
            cat["paths"].append({"path": drive, "files": items, "bytes": size, "recoverable_files": items,
                                 "recoverable_bytes": size, "oldest": None, "newest": None, "denied": 0,
                                 "skipped_links": 0, "cloud_only": 0, "access_denied": False})
            cat["files"] += items
            cat["bytes"] += size
        cat["recoverable_files"], cat["recoverable_bytes"] = cat["files"], cat["bytes"]
        cat["found"] = cat["files"] > 0
        return cat

    def _do_cache(self, rule: dict[str, Any]) -> dict[str, Any]:
        cat = self._base(rule)
        size = self._do_query()
        path = os.path.expandvars(rule["paths"][0]) if rule.get("paths") else "Otimização de Entrega"
        if size is None:
            cat["paths"].append({**_PathTotals(path).as_dict(), "denied": 1, "access_denied": True})
            cat["denied"] = 1
            return cat
        cat["paths"].append({**_PathTotals(path).as_dict(), "bytes": size, "recoverable_bytes": size})
        cat["bytes"] = cat["recoverable_bytes"] = size
        cat["found"] = size > 0
        return cat

    def _files_rule(self, rule: dict[str, Any], now: float, covered: list[str]) -> dict[str, Any] | None:
        cat = self._base(rule)
        min_age_s = float(rule.get("min_age_hours", 0)) * 3600
        patterns = [p.lower() for p in rule.get("patterns", [])]
        heap: list[tuple[int, str, float]] = []
        oldest = newest = None
        no_access: list[str] = []
        roots = expand_rule_paths(rule, no_access)
        for root in no_access:
            cat["paths"].append({**_PathTotals(root).as_dict(), "denied": 1, "access_denied": True})
            cat["denied"] += 1
        for root in roots:
            key = _norm(root)
            if any(key == c or key.startswith(c + "\\") for c in covered):
                continue
            covered.append(key)
            totals = self._walk(root, bool(rule.get("recursive", True)), patterns, now, min_age_s, heap)
            if totals is None:
                return None
            cat["paths"].append(totals.as_dict())
            for k in ("files", "bytes", "denied"):
                cat[k] += getattr(totals, k)
            cat["recoverable_files"] += totals.eligible_files
            cat["recoverable_bytes"] += totals.eligible_bytes
            if totals.oldest is not None:
                oldest = totals.oldest if oldest is None else min(oldest, totals.oldest)
                newest = totals.newest if newest is None else max(newest, totals.newest)
        cat["found"] = bool(cat["paths"])
        cat["oldest"], cat["newest"] = _iso(oldest), _iso(newest)
        cat["sample"] = [{"path": p, "name": os.path.basename(p), "bytes": n, "modified": _iso(m)}
                         for n, p, m in sorted(heap, reverse=True)]
        if not cat["counted"]:
            cat["recoverable_files"] = cat["recoverable_bytes"] = 0
        return cat

    def _walk(self, root: str, recursive: bool, patterns: list[str], now: float, min_age_s: float,
              heap: list[tuple[int, str, float]]) -> _PathTotals | None:
        t = _PathTotals(root)
        stack = [root]
        last_update = 0.0
        while stack:
            if self._cancel.is_set():
                return None
            path = stack.pop()
            try:
                it = os.scandir(path)
            except OSError:
                t.denied += 1
                continue
            files = size = 0
            with it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        t.denied += 1
                        continue
                    attrs = getattr(st, "st_file_attributes", 0)
                    if stat.S_ISDIR(st.st_mode):
                        if attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                            t.skipped_links += 1  # junção/link de pasta: não seguir
                        elif recursive:
                            stack.append(entry.path)
                        continue
                    if attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT and not attrs & CLOUD_ONLY:
                        t.skipped_links += 1  # link simbólico de arquivo: o conteúdo está em outro lugar
                        continue
                    if attrs & CLOUD_ONLY:
                        t.cloud_only += 1
                        continue
                    if patterns and not any(fnmatch.fnmatch(entry.name.lower(), p) for p in patterns):
                        continue
                    n = st.st_size
                    files += 1
                    size += n
                    # data mais recente entre criação e modificação
                    stamp = max(st.st_mtime, getattr(st, "st_birthtime", st.st_mtime))
                    t.oldest = stamp if t.oldest is None else min(t.oldest, stamp)
                    t.newest = stamp if t.newest is None else max(t.newest, stamp)
                    if now - stamp >= min_age_s:
                        t.eligible_files += 1
                        t.eligible_bytes += n
                        item = (n, entry.path, stamp)
                        if len(heap) < SAMPLE_FILES:
                            heapq.heappush(heap, item)
                        elif n > heap[0][0]:
                            heapq.heapreplace(heap, item)
            t.files += files
            t.bytes += size
            nowm = time.monotonic()
            with self._lock:
                self.files += files
                self.bytes += size
                if nowm - last_update > 0.25:
                    self.current = path
                    last_update = nowm
        return t

    # ------------------------------------------------------------------ resumo

    def _summarize(self, categories: list[dict[str, Any]]) -> dict[str, Any]:
        by_risk: dict[str, int] = {}
        for c in categories:
            if c["counted"] and c["recoverable_bytes"]:
                by_risk[c["risk"]] = by_risk.get(c["risk"], 0) + c["recoverable_bytes"]
        return {
            "started_at": _iso(self.started_at), "finished_at": _iso(time.time()),
            "recoverable_bytes": sum(by_risk.values()),
            "recoverable_files": sum(c["recoverable_files"] for c in categories if c["counted"]),
            "by_risk": by_risk,
            "info_bytes": sum(c["bytes"] for c in categories if not c["counted"]),
            "denied": sum(c["denied"] for c in categories),
            "admin_needed": [c["id"] for c in categories if any(p.get("access_denied") for p in c["paths"])],
            "categories": categories,
            "groups": self.groups,
        }

    # ------------------------------------------------------------------ consultas

    def known_paths(self) -> set[str]:
        return result_paths(self.result)


def result_paths(result: dict[str, Any] | None) -> set[str]:
    """Pastas e arquivos que aparecem num resultado (os únicos que podem ser mostrados no Explorador)."""
    out: set[str] = set()
    if not result:
        return out
    for c in result["categories"]:
        if c["kind"] in ("recycle_bin", "do_cache"):
            continue
        out.update(_norm(p["path"]) for p in c["paths"] if not p.get("access_denied"))
        out.update(_norm(s["path"]) for s in c["sample"])
    return out


# --------------------------------------------------------------------------- lista exata para um plano (Etapa 4B)

MAX_PLAN_FILES = 20000  # por pasta; o restante fica para a próxima limpeza


def rule_by_id(rule_id: str, rules: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    return next((r for r in (rules if rules is not None else load_rules()["rules"]) if r["id"] == rule_id), None)


def rules_version() -> int:
    return int(load_rules().get("version", 1))


def eligible_files(rule: dict[str, Any], root: str, *, now: float | None = None,
                   limit: int = MAX_PLAN_FILES) -> tuple[list[list[Any]], int, int]:
    """Arquivos de `root` que atendem à regra AGORA, com os mesmos critérios da análise.

    Devolve ([[caminho relativo, tamanho, mtime inteiro], ...] até `limit`, total de arquivos elegíveis,
    total de bytes elegíveis). Não segue junções/links, ignora arquivos só na nuvem e links de arquivo.
    SOMENTE LEITURA.
    """
    now = time.time() if now is None else now
    min_age_s = float(rule.get("min_age_hours", 0)) * 3600
    patterns = [p.lower() for p in rule.get("patterns", [])]
    recursive = bool(rule.get("recursive", True))
    out: list[list[Any]] = []
    total_files = total_bytes = 0
    stack = [root]
    while stack:
        path = stack.pop()
        try:
            it = os.scandir(path)
        except OSError:
            continue
        with it:
            for entry in it:
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                attrs = getattr(st, "st_file_attributes", 0)
                if stat.S_ISDIR(st.st_mode):
                    if recursive and not attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        stack.append(entry.path)
                    continue
                if attrs & (stat.FILE_ATTRIBUTE_REPARSE_POINT | CLOUD_ONLY) or not stat.S_ISREG(st.st_mode):
                    continue
                if patterns and not any(fnmatch.fnmatch(entry.name.lower(), p) for p in patterns):
                    continue
                stamp = max(st.st_mtime, getattr(st, "st_birthtime", st.st_mtime))
                if now - stamp < min_age_s:
                    continue
                total_files += 1
                total_bytes += st.st_size
                if len(out) < limit:
                    out.append([os.path.relpath(entry.path, root), st.st_size, int(st.st_mtime)])
    out.sort(key=lambda f: f[0].lower())
    return out, total_files, total_bytes


def is_eligible_now(rule: dict[str, Any], st: os.stat_result, name: str, now: float | None = None) -> bool:
    """O arquivo (já consultado com lstat) ainda atende à regra? Usado na revalidação antes de mover."""
    now = time.time() if now is None else now
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & (stat.FILE_ATTRIBUTE_REPARSE_POINT | CLOUD_ONLY) or not stat.S_ISREG(st.st_mode):
        return False
    patterns = [p.lower() for p in rule.get("patterns", [])]
    if patterns and not any(fnmatch.fnmatch(name.lower(), p) for p in patterns):
        return False
    stamp = max(st.st_mtime, getattr(st, "st_birthtime", st.st_mtime))
    return now - stamp >= float(rule.get("min_age_hours", 0)) * 3600


def plan_roots(rule_ids: list[str], rules: list[dict[str, Any]] | None = None) -> list[tuple[dict[str, Any], str]]:
    """(regra, pasta) na ordem das regras, sem pastas sobrepostas: a pasta fica com a mesma regra que a
    somou na análise, mesmo que essa regra não tenha sido selecionada."""
    covered: list[str] = []
    out = []
    for rule in rules if rules is not None else load_rules()["rules"]:
        if rule["kind"] != "files":
            continue
        for root in expand_rule_paths(rule):
            key = _norm(root)
            if any(key == c or key.startswith(c + "\\") for c in covered):
                continue
            covered.append(key)
            if rule["id"] in rule_ids:
                out.append((rule, root))
    return out


def crosses_link(path: str) -> bool:
    return _crosses_link(path)
