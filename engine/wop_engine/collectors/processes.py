"""Processos em execução (spec 3.2). SOMENTE LEITURA.

Identidade de um processo = PID + horário de criação (o PID sozinho pode ser reutilizado).
Dados numéricos vêm de um único instantâneo nativo (_ntprocess); o psutil só fornece
caminho do executável e dono, que são rápidos de obter.
O uso de CPU é calculado pela variação do tempo de CPU entre leituras, guardada aqui.
Do usuário dono do processo, só a CATEGORIA é exposta (você / sistema / outro usuário),
nunca o nome da conta (spec 15).
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

import psutil

from ..core.logging_setup import get_logger
from . import _ntprocess

log = get_logger("collectors.processes")

SERVICE_MAP_TTL_S = 30
SYSTEM_ACCOUNTS = {
    "nt authority\\system": "Sistema (SYSTEM)",
    "nt authority\\local service": "Serviço local",
    "nt authority\\network service": "Serviço de rede",
    "autoridade nt\\system": "Sistema (SYSTEM)",
    "autoridade nt\\serviço local": "Serviço local",
    "autoridade nt\\serviço de rede": "Serviço de rede",
}

FAST_ATTRS = ["exe", "username"]


def current_user() -> str | None:
    try:
        return psutil.Process().username().lower()
    except psutil.Error:
        return None


def owner_category(username: str | None, me: str | None) -> dict[str, str | None]:
    if not username:
        return {"category": "unknown", "label": None}
    u = username.lower()
    if me and u == me:
        return {"category": "current_user", "label": "Você (usuário atual)"}
    if u in SYSTEM_ACCOUNTS:
        return {"category": "system", "label": SYSTEM_ACCOUNTS[u]}
    if u.startswith(("nt authority\\", "autoridade nt\\", "font driver host\\", "window manager\\")):
        return {"category": "system", "label": "Conta do sistema"}
    return {"category": "other_user", "label": "Outro usuário"}


def visible_window_pids() -> set[int]:
    """PIDs com janela principal visível (aplicativos abertos pelo usuário)."""
    pids: set[int] = set()
    try:
        import win32gui
        import win32process

        def cb(hwnd: int, _: Any) -> bool:
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) and not win32gui.GetWindow(hwnd, 4):  # GW_OWNER
                _tid, pid = win32process.GetWindowThreadProcessId(hwnd)
                pids.add(pid)
            return True

        win32gui.EnumWindows(cb, None)
    except Exception as exc:
        log.info("Enumeração de janelas falhou: %s", exc)
    return pids


class ServiceMap:
    """PID → serviços hospedados (cache curto: a consulta custa ~centenas de ms)."""

    def __init__(self) -> None:
        self._at = 0.0
        self._map: dict[int, list[dict[str, str]]] = {}

    def get(self) -> dict[int, list[dict[str, str]]]:
        if time.monotonic() - self._at > SERVICE_MAP_TTL_S:
            mapping: dict[int, list[dict[str, str]]] = {}
            try:
                for svc in psutil.win_service_iter():
                    try:
                        pid = svc.pid()
                        if pid:
                            mapping.setdefault(pid, []).append({"name": svc.name(), "display_name": svc.display_name()})
                    except (psutil.Error, OSError):
                        continue
            except Exception as exc:
                log.info("Lista de serviços indisponível: %s", exc)
            self._map, self._at = mapping, time.monotonic()
        return self._map


class ProcessCollector:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._prev: dict[tuple[int, float], tuple[float, float]] = {}  # (pid, ctime) → (cpu_s, mono)
        self._services = ServiceMap()
        self._me = current_user()
        self._ncpu = psutil.cpu_count() or 1

    def collect(self) -> dict[str, Any]:
        with self._lock:
            return self._collect_locked()

    def _collect_locked(self) -> dict[str, Any]:
        now_mono, now = time.monotonic(), time.time()
        snap = _ntprocess.snapshot()
        fast = {p.pid: p.info for p in psutil.process_iter(FAST_ATTRS, ad_value=None)}
        windows = visible_window_pids()
        services = self._services.get()
        seen: dict[tuple[int, float], tuple[float, float]] = {}
        records = []
        denied = 0

        for proc in snap:
            pid = proc.pid
            ctime = proc.create_time or 0.0
            key = (pid, ctime)

            cpu_pct = None
            if pid != 0:  # o "System Idle Process" mede tempo OCIOSO, não uso
                seen[key] = (proc.cpu_seconds, now_mono)
                prev = self._prev.get(key)
                if prev and now_mono > prev[1]:
                    cpu_pct = round(max(0.0, (proc.cpu_seconds - prev[0]) / (now_mono - prev[1]) / self._ncpu * 100), 1)

            info = fast.get(pid) or {}
            exe = info.get("exe") or None  # "" e ausente viram None
            if exe and not os.path.isabs(exe):
                exe = None  # pseudo-processos não têm arquivo executável
            if exe is None and pid not in (0, 4):
                denied += 1

            records.append({
                "pid": pid,
                "ppid": proc.ppid,
                "name": proc.name or f"PID {pid}",
                "exe": exe,
                "create_time": proc.create_time,
                "running_seconds": int(now - ctime) if ctime else None,
                "cpu_percent": cpu_pct,
                "memory_bytes": proc.working_set,
                "threads": proc.threads,
                "owner": owner_category(info.get("username"), self._me),
                "has_window": pid in windows,
                "services": services.get(pid, []),
            })

        self._prev = seen  # descarta processos que terminaram
        return {"t": now, "processes": records, "details_denied": denied, "logical_cpus": self._ncpu}


def find_process(pid: int) -> dict[str, Any] | None:
    """Relê AGORA um processo pelo PID (para revisão e revalidação). SOMENTE LEITURA."""
    raw = ProcessCollector().collect()
    return next((p for p in raw["processes"] if p["pid"] == pid), None)
