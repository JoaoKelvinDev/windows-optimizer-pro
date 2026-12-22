"""Eventos do Windows relevantes para desempenho e estabilidade (Etapa 3C). SOMENTE LEITURA.

Lê o Visualizador de Eventos com consultas XPath (win32evtlog.EvtQuery), sem alterar nem limpar logs.
- Problemas dos últimos 7 dias: desligamentos inesperados, telas azuis, erros de disco/NTFS,
  erros de hardware (WHEA), serviços que falharam e aplicativos que travaram.
- Inicialização: pelo log oficial (Diagnostics-Performance, exige administrador) ou, sem ele, uma
  estimativa pelo log do Sistema: início do Windows (Kernel-General 12) até o logon (Winlogon 7001).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..core.logging_setup import get_logger

log = get_logger("collectors.sysevents")

NS = {"e": "http://schemas.microsoft.com/win/2004/08/events/event"}
PROBLEM_DAYS = 7
BOOT_DAYS = 30
MAX_EVENTS = 2000
MAX_BOOTS = 10

SYSTEM_PROBLEMS_XPATH = (
    "*[System[("
    "(Provider[@Name='Microsoft-Windows-Kernel-Power'] and EventID=41) or "
    "(Provider[@Name='EventLog'] and EventID=6008) or "
    "(Provider[@Name='Microsoft-Windows-WER-SystemErrorReporting'] and EventID=1001) or "
    "(Provider[@Name='disk'] and (EventID=7 or EventID=11 or EventID=51 or EventID=153)) or "
    "(Provider[@Name='Ntfs' or @Name='Microsoft-Windows-Ntfs'] and EventID=55) or "
    "(Provider[@Name='Microsoft-Windows-WHEA-Logger'] and (EventID=17 or EventID=18 or EventID=19 or EventID=47)) or "
    "(Provider[@Name='Service Control Manager'] and (EventID=7000 or EventID=7009 or EventID=7023 or EventID=7031 or EventID=7034))"
    ") and TimeCreated[timediff(@SystemTime) <= {ms}]]]"
)
APP_PROBLEMS_XPATH = (
    "*[System[(Provider[@Name='Application Error'] and EventID=1000) or (Provider[@Name='Application Hang'] and EventID=1002)]"
    " and System[TimeCreated[timediff(@SystemTime) <= {ms}]]]"
)
BOOT_XPATH = (
    "*[System[((Provider[@Name='Microsoft-Windows-Kernel-General'] and EventID=12) or "
    "(Provider[@Name='Microsoft-Windows-Winlogon'] and EventID=7001) or "
    "(Provider[@Name='Microsoft-Windows-Kernel-Boot'] and EventID=27)) and TimeCreated[timediff(@SystemTime) <= {ms}]]]"
)
DIAG_PERF_XPATH = "*[System[(EventID>=100 and EventID<=110) and TimeCreated[timediff(@SystemTime) <= {ms}]]]"

CATEGORIES = {
    "unexpected_shutdown": "Desligamentos inesperados",
    "bugcheck": "Telas azuis (erro fatal do sistema)",
    "disk": "Erros de disco ou do sistema de arquivos",
    "whea_fatal": "Erros de hardware não corrigidos (WHEA)",
    "whea_corrected": "Erros de hardware corrigidos (WHEA)",
    "service_failure": "Serviços que falharam ou não iniciaram",
    "app_crash": "Aplicativos que pararam de funcionar",
    "app_hang": "Aplicativos que pararam de responder",
}

BOOT_TYPES = {0: "Inicialização completa", 1: "Inicialização Rápida (híbrida)", 2: "Retorno da hibernação"}


class AccessDenied(Exception):
    pass


# --------------------------------------------------------------------------- leitura


def _parse(xml: str) -> dict[str, Any]:
    root = ET.fromstring(xml)
    sysn = root.find("e:System", NS)
    prov = sysn.find("e:Provider", NS) if sysn is not None else None
    tc = sysn.find("e:TimeCreated", NS) if sysn is not None else None
    data: dict[str, str] = {}
    positional: list[str] = []
    ed = root.find("e:EventData", NS)
    if ed is not None:
        for d in ed.findall("e:Data", NS):
            val = d.text or ""
            positional.append(val)
            if d.get("Name"):
                data[d.get("Name")] = val
    level = sysn.findtext("e:Level", default="0", namespaces=NS) if sysn is not None else "0"
    return {
        "provider": prov.get("Name") if prov is not None else "",
        "id": int(sysn.findtext("e:EventID", default="0", namespaces=NS)) if sysn is not None else 0,
        "time": _parse_time(tc.get("SystemTime")) if tc is not None else None,
        "level": int(level or 0),
        "data": data,
        "params": positional,
    }


def _parse_time(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.rstrip("Z")
    if "." in s:
        head, frac = s.split(".", 1)
        s = f"{head}.{frac[:6]}"
    try:
        return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def query_log(channel: str, xpath: str, limit: int = MAX_EVENTS) -> list[dict[str, Any]]:
    """Eventos mais recentes primeiro. Levanta AccessDenied quando o log exige administrador."""
    import pywintypes
    import win32evtlog

    try:
        h = win32evtlog.EvtQuery(channel, win32evtlog.EvtQueryChannelPath | win32evtlog.EvtQueryReverseDirection, xpath)
    except pywintypes.error as exc:
        if exc.winerror == 5:
            raise AccessDenied(channel) from exc
        if exc.winerror in (15007, 2):  # canal inexistente
            return []
        raise
    out: list[dict[str, Any]] = []
    while len(out) < limit:
        try:
            batch = win32evtlog.EvtNext(h, 100)
        except pywintypes.error:
            break
        if not batch:
            break
        for ev in batch:
            try:
                out.append(_parse(win32evtlog.EvtRender(ev, win32evtlog.EvtRenderEventXml)))
            except Exception as exc:  # evento malformado: ignora
                log.debug("Evento ignorado: %s", exc)
    return out[:limit]


Query = Callable[[str, str], list[dict[str, Any]]]


def _ms(days: int) -> int:
    return days * 24 * 3600 * 1000


# --------------------------------------------------------------------------- problemas


def categorize(ev: dict[str, Any]) -> str | None:
    p, i = ev["provider"], ev["id"]
    if (p == "Microsoft-Windows-Kernel-Power" and i == 41) or (p == "EventLog" and i == 6008):
        return "unexpected_shutdown"
    if p == "Microsoft-Windows-WER-SystemErrorReporting" and i == 1001:
        return "bugcheck"
    if p in ("disk", "Ntfs", "Microsoft-Windows-Ntfs"):
        return "disk"
    if p == "Microsoft-Windows-WHEA-Logger":
        return "whea_fatal" if i == 18 else "whea_corrected"
    if p == "Service Control Manager":
        return "service_failure"
    if p == "Application Error":
        return "app_crash"
    if p == "Application Hang":
        return "app_hang"
    return None


PER_USER_SERVICE_SUFFIX = re.compile(r"_[0-9a-f]{4,8}$", re.IGNORECASE)


def _subject(cat: str, ev: dict[str, Any]) -> str | None:
    params = ev["params"]
    first = ev["data"].get("param1") or (params[0] if params else "")
    if cat in ("app_crash", "app_hang"):
        return first or None
    if cat == "service_failure":
        # 7009 (tempo esgotado): param1 é o tempo em ms e param2 o serviço
        name = (ev["data"].get("param2") or (params[1] if len(params) > 1 else "")) if ev["id"] == 7009 else first
        # serviços por usuário (ex.: BcastDVRUserService_c9e73) viram um só nome
        return PER_USER_SERVICE_SUFFIX.sub("", name) or None
    return None


def summarize_problems(events: list[dict[str, Any]], days: int = PROBLEM_DAYS) -> dict[str, Any]:
    cats: dict[str, dict[str, Any]] = {}
    subjects: dict[str, Counter] = {}
    # Kernel-Power 41 e EventLog 6008 descrevem o MESMO desligamento: conta por boot (eventos a até 2 min)
    shutdown_times: list[datetime] = []
    for ev in events:
        cat = categorize(ev)
        if cat is None:
            continue
        if cat == "unexpected_shutdown" and ev["time"]:
            if any(abs((ev["time"] - t).total_seconds()) < 120 for t in shutdown_times):
                continue
            shutdown_times.append(ev["time"])
        c = cats.setdefault(cat, {"id": cat, "label": CATEGORIES[cat], "count": 0, "last": None})
        c["count"] += 1
        if ev["time"] and (c["last"] is None or ev["time"].isoformat() > c["last"]):
            c["last"] = ev["time"].isoformat()
        subj = _subject(cat, ev)
        if subj:
            subjects.setdefault(cat, Counter())[subj] += 1
    for cat, cnt in subjects.items():
        cats[cat]["top"] = [{"name": n, "count": k} for n, k in cnt.most_common(5)]
    order = list(CATEGORIES)
    return {"days": days, "categories": sorted(cats.values(), key=lambda c: order.index(c["id"]))}


def collect_problems(query: Query = query_log) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    errors: list[str] = []
    for channel, xp in (("System", SYSTEM_PROBLEMS_XPATH), ("Application", APP_PROBLEMS_XPATH)):
        try:
            events += query(channel, xp.replace("{ms}", str(_ms(PROBLEM_DAYS))))
        except AccessDenied:
            errors.append(f"Log {channel} exige administrador.")
        except Exception as exc:
            log.info("Leitura do log %s falhou: %s", channel, exc)
            errors.append(f"Leitura do log {channel} falhou: {exc}")
    out = summarize_problems(events)
    out["errors"] = errors
    return out


# --------------------------------------------------------------------------- inicialização


def boots_from_system_log(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pareia início do Windows (12) com o logon seguinte (7001) e o tipo de inicialização (27)."""
    evs = sorted((e for e in events if e["time"]), key=lambda e: e["time"])
    boots: list[dict[str, Any]] = []
    for e in evs:
        if e["provider"] == "Microsoft-Windows-Kernel-General" and e["id"] == 12:
            boots.append({"start": e["time"], "logon": None, "type": None})
        elif not boots:
            continue
        elif e["provider"] == "Microsoft-Windows-Kernel-Boot" and e["id"] == 27 and boots[-1]["type"] is None:
            if abs((e["time"] - boots[-1]["start"]).total_seconds()) < 120:
                try:
                    boots[-1]["type"] = int(e["data"].get("BootType", ""))
                except ValueError:
                    pass
        elif e["provider"] == "Microsoft-Windows-Winlogon" and e["id"] == 7001 and boots[-1]["logon"] is None:
            boots[-1]["logon"] = e["time"]
    out = []
    for b in reversed(boots):
        secs = (b["logon"] - b["start"]).total_seconds() if b["logon"] else None
        out.append({
            "start": b["start"].isoformat(), "to_logon_s": round(secs, 1) if secs is not None and secs >= 0 else None,
            "type": b["type"], "type_label": BOOT_TYPES.get(b["type"], "Tipo não informado") if b["type"] is not None else "Tipo não informado",
        })
    return out[:MAX_BOOTS]


def boots_from_diagnostics(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(inicializações oficiais, itens que atrasaram) do log Diagnostics-Performance."""
    boots, degraders = [], []
    for e in events:
        d = e["data"]
        if e["id"] == 100:
            def ms(k: str) -> float | None:
                try:
                    return round(int(d[k]) / 1000, 1)
                except (KeyError, ValueError):
                    return None
            boots.append({"start": e["time"].isoformat() if e["time"] else None, "boot_s": ms("BootTime"),
                          "main_path_s": ms("MainPathBootTime"), "post_boot_s": ms("BootPostBootTime")})
        elif 101 <= e["id"] <= 110:
            name = d.get("FriendlyName") or d.get("Name") or "Item não identificado"
            try:
                deg = round(int(d.get("DegradationTime", "0")) / 1000, 1)
            except ValueError:
                deg = None
            degraders.append({"name": name, "file": d.get("Name"), "path": d.get("Path"), "event_id": e["id"], "degradation_s": deg,
                              "time": e["time"].isoformat() if e["time"] else None,
                              "kind": {101: "aplicativo", 102: "driver", 103: "serviço", 109: "dispositivo"}.get(e["id"], "outro")})
    return boots[:MAX_BOOTS], degraders


def collect_boot(query: Query = query_log) -> dict[str, Any]:
    out: dict[str, Any] = {"source": None, "boots": [], "degraders": [], "official_reason": None, "fast_startup": None}
    try:
        diag = query("Microsoft-Windows-Diagnostics-Performance/Operational", DIAG_PERF_XPATH.replace("{ms}", str(_ms(BOOT_DAYS))))
        boots, degraders = boots_from_diagnostics(diag)
        if boots:
            # boots é limitado a MAX_BOOTS; os atrasos cobrem o período todo e precisam do total para a média
            out.update(source="diagnostics", boots=boots, degraders=degraders,
                       boot_count=sum(1 for e in diag if e["id"] == 100))
    except AccessDenied:
        out["official_reason"] = "O log oficial de inicialização do Windows exige administrador; os tempos abaixo são estimados."
    except Exception as exc:
        out["official_reason"] = f"Leitura do log oficial de inicialização falhou: {exc}"
    try:
        sysb = boots_from_system_log(query("System", BOOT_XPATH.replace("{ms}", str(_ms(BOOT_DAYS)))))
    except Exception as exc:
        sysb = []
        out.setdefault("errors", []).append(f"Leitura do log do Sistema falhou: {exc}")
    out["system_boots"] = sysb
    if out["source"] is None and sysb:
        out["source"] = "system_log"
    types = [b["type"] for b in sysb if b["type"] is not None]
    out["fast_startup"] = (1 in types) if types else None
    return out


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def recent(iso: str | None, days: int) -> bool:
    if not iso:
        return False
    try:
        return datetime.fromisoformat(iso) >= now_utc() - timedelta(days=days)
    except ValueError:
        return False
