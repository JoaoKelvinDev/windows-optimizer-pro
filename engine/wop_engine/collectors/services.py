"""Serviços do Windows (spec 5). SOMENTE LEITURA.

Fonte: Gerenciador de Controle de Serviços (SCM), aberto só com direitos de consulta
(SC_MANAGER_ENUMERATE_SERVICE e SERVICE_QUERY_CONFIG | SERVICE_QUERY_STATUS), e a chave
HKLM\\SYSTEM\\CurrentControlSet\\Services do Registro (ServiceDll e gatilhos).
Drivers de kernel ficam de fora (decisão da Etapa 2E).

A coleta bruta (collect_raw) é separada da montagem (build) para ser testável sem o SCM.
"""

from __future__ import annotations

import os
import re
from typing import Any, Callable, Iterable

from ..core.logging_setup import get_logger
from . import _registry as reg
from .apps import exe_from_command, norm

log = get_logger("collectors.services")

SERVICES_KEY = r"SYSTEM\CurrentControlSet\Services"

STATE = {1: "stopped", 2: "start_pending", 3: "stop_pending", 4: "running", 5: "continue_pending", 6: "pause_pending", 7: "paused"}
STATE_LABELS = {
    "stopped": "Parado", "start_pending": "Iniciando", "stop_pending": "Parando", "running": "Em execução",
    "continue_pending": "Retomando", "pause_pending": "Pausando", "paused": "Pausado",
}
START = {0: "boot", 1: "system", 2: "auto", 3: "manual", 4: "disabled"}
START_LABELS = {
    "auto": "Automático", "auto_delayed": "Automático (atraso na inicialização)", "manual": "Manual",
    "disabled": "Desativado", "boot": "Inicialização do sistema", "system": "Sistema",
}
ACCOUNT_LABELS = {
    "localsystem": "Sistema Local (LocalSystem)",
    "nt authority\\localservice": "Serviço Local (LocalService)",
    "nt authority\\networkservice": "Serviço de Rede (NetworkService)",
}

SERVICE_USER_OWN = 0x50
SERVICE_USER_SHARE = 0x60
SERVICE_USERSERVICE_INSTANCE = 0x80
USER_INSTANCE_RE = re.compile(r"^(.+)_[0-9a-f]{4,8}$", re.I)

# --------------------------------------------------------------------------- coleta bruta (SCM)


def collect_raw() -> dict[str, Any]:
    import win32service as ws

    out: list[dict[str, Any]] = []
    denied: list[str] = []
    scm = ws.OpenSCManager(None, None, ws.SC_MANAGER_ENUMERATE_SERVICE | ws.SC_MANAGER_CONNECT)
    try:
        for s in ws.EnumServicesStatusEx(scm, ws.SERVICE_WIN32, ws.SERVICE_STATE_ALL):
            name = s["ServiceName"]
            raw: dict[str, Any] = {
                "name": name, "display_name": s["DisplayName"], "type": s["ServiceType"],
                "state": s["CurrentState"], "pid": s["ProcessId"] or None,
                "start": None, "binpath": None, "dependencies": [], "account": None,
                "description": None, "delayed": False, "config_denied": False,
            }
            try:
                h = ws.OpenService(scm, name, ws.SERVICE_QUERY_CONFIG | ws.SERVICE_QUERY_STATUS)
            except Exception:
                raw["config_denied"] = True
                denied.append(name)
                out.append(raw)
                continue
            try:
                cfg = ws.QueryServiceConfig(h)
                raw.update(start=cfg[1], binpath=cfg[3], dependencies=list(cfg[6] or []), account=cfg[7])
                try:
                    raw["description"] = ws.QueryServiceConfig2(h, ws.SERVICE_CONFIG_DESCRIPTION) or None
                except Exception:
                    pass
                try:
                    raw["delayed"] = bool(ws.QueryServiceConfig2(h, ws.SERVICE_CONFIG_DELAYED_AUTO_START_INFO))
                except Exception:
                    pass
            except Exception:
                raw["config_denied"] = True
                denied.append(name)
            finally:
                ws.CloseServiceHandle(h)
            out.append(raw)
    finally:
        ws.CloseServiceHandle(scm)
    return {"services": out, "denied": denied}


# --------------------------------------------------------------------------- Registro


def registry_extras(name: str, read_values=reg.read_values, subkeys=reg.subkeys) -> dict[str, Any]:
    """ServiceDll (serviços hospedados em svchost) e se o serviço é iniciado por gatilho."""
    base = f"{SERVICES_KEY}\\{name}"
    params = read_values(reg.HKLM, base + r"\Parameters") or {}
    root = read_values(reg.HKLM, base) or {}
    dll = params.get("ServiceDll") or root.get("ServiceDll")
    triggered = any(True for _ in subkeys(reg.HKLM, base + r"\TriggerInfo"))
    return {"service_dll": norm(os.path.expandvars(dll)) if isinstance(dll, str) else None, "triggered": triggered}


# --------------------------------------------------------------------------- montagem


def template_name(name: str, svc_type: int) -> str | None:
    """Serviço por usuário (ex.: CDPUserSvc_4a2b1) → nome do modelo (CDPUserSvc)."""
    if svc_type & SERVICE_USERSERVICE_INSTANCE:
        m = USER_INSTANCE_RE.match(name)
        return m.group(1) if m else None
    return None


def account_label(account: str | None, svc_type: int) -> str | None:
    if svc_type & SERVICE_USERSERVICE_INSTANCE or (svc_type & 0xF0) in (SERVICE_USER_OWN, SERVICE_USER_SHARE):
        return "Usuário conectado (serviço por usuário)"
    if not account:
        return None
    return ACCOUNT_LABELS.get(account.lower(), account)


def start_kind(start: int | None, delayed: bool) -> str | None:
    kind = START.get(start) if start is not None else None
    return "auto_delayed" if kind == "auto" and delayed else kind


def build(raw: dict[str, Any], extras: Callable[[str], dict[str, Any]] = registry_extras) -> list[dict[str, Any]]:
    services = raw["services"]
    names = {s["name"].lower(): s["name"] for s in services}
    dependents: dict[str, list[str]] = {}
    for s in services:
        for dep in s["dependencies"]:
            if not dep.startswith("+"):
                dependents.setdefault(dep.lower(), []).append(s["name"])

    items = []
    for s in services:
        ex = extras(s["name"])
        exe = norm(exe_from_command(s["binpath"])) if s["binpath"] else None
        host = os.path.basename(exe) if exe else None
        file = ex["service_dll"] if ex["service_dll"] and host == "svchost.exe" else exe
        state = STATE.get(s["state"], "stopped")
        kind = start_kind(s["start"], s["delayed"])
        deps = []
        for d in s["dependencies"]:
            if d.startswith("+"):
                deps.append({"name": d[1:], "kind": "group", "exists": None})
            else:
                deps.append({"name": names.get(d.lower(), d), "kind": "service", "exists": d.lower() in names})
        items.append({
            "name": s["name"],
            "display_name": s["display_name"] or s["name"],
            "description": s["description"],
            "state": state,
            "state_label": STATE_LABELS[state],
            "start_type": kind,
            "start_label": (START_LABELS.get(kind) if kind else "Não disponível")
                           + (" (disparado por gatilho)" if ex["triggered"] and kind in ("manual", "auto", "auto_delayed") else ""),
            "triggered": ex["triggered"],
            "pid": s["pid"] if state != "stopped" else None,
            "binpath": s["binpath"],
            "exe": exe,
            "service_dll": ex["service_dll"],
            "file": file,
            "file_exists": bool(file) and os.path.exists(file),
            "shared_process": host == "svchost.exe",
            "account": account_label(s["account"], s["type"]),
            "per_user": bool(s["type"] & SERVICE_USERSERVICE_INSTANCE),
            "template": template_name(s["name"], s["type"]),
            "dependencies": deps,
            "dependents": sorted(dependents.get(s["name"].lower(), []), key=str.lower),
            "config_denied": s["config_denied"],
        })
    return items


def pids_sharing(items: Iterable[dict[str, Any]]) -> dict[int, int]:
    counts: dict[int, int] = {}
    for i in items:
        if i["pid"]:
            counts[i["pid"]] = counts.get(i["pid"], 0) + 1
    return counts


def find_service(name: str) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Relê AGORA um serviço pelo nome (para revisão e revalidação), com o estado de todos os serviços
    (para avaliar dependências e dependentes). SOMENTE LEITURA."""
    items = build(collect_raw())
    states = {s["name"].lower(): s["state"] for s in items}
    item = next((s for s in items if s["name"].lower() == str(name).lower()), None)
    return item, states
