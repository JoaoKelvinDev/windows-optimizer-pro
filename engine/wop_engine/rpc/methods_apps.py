"""Aplicativos instalados (somente leitura) e atalho para a tela oficial do Windows."""

from __future__ import annotations

import os
import threading
import time
from collections import Counter
from typing import Any

from ..analyzers import apps as analyzer
from ..collectors import apps as collector
from ..core.logging_setup import get_logger
from .registry import Param, method

log = get_logger("rpc.apps")

SETTINGS_URI = "ms-settings:appsfeatures"
LARGE_BYTES = 1024**3  # filtro "maiores": 1 GB ou mais

_lock = threading.Lock()
_sizer = collector.FolderSizer()
_snapshot: dict[str, Any] | None = None


def _collect() -> dict[str, Any]:
    started = time.monotonic()
    apps = collector.read_registry_apps()
    appx_error = None
    hidden_system = 0
    try:
        for p in collector.run_appx_query():
            entry = collector.appx_entry(p)
            if collector.is_hidden_system_package(entry):
                hidden_system += 1
            else:
                apps.append(entry)
    except Exception as exc:  # PowerShell bloqueado/ausente: segue só com o Registro
        log.warning("Pacotes da Store indisponíveis: %s", exc)
        appx_error = "Não foi possível listar os apps da Microsoft Store (PowerShell indisponível ou bloqueado)."
    try:
        services = collector.service_locations()
        services_error = None
    except Exception as exc:
        log.warning("Serviços indisponíveis: %s", exc)
        services, services_error = [], "Não foi possível ler os serviços do Windows."
    return {
        "apps": apps,
        "services": services,
        "appx_error": appx_error,
        "hidden_system_packages": hidden_system,
        "services_error": services_error,
        "collected_at": time.time(),
        "duration_ms": round((time.monotonic() - started) * 1000),
    }


def _size_for(app: dict[str, Any], shared: Counter) -> tuple[dict[str, Any], bool]:
    """(tamanho, pasta_é_do_app). A pasta só é atribuída ao app se não for genérica nem compartilhada."""
    loc = app.get("location")
    location_ok = False
    reason = None
    if loc:
        reason = collector.generic_location_reason(loc)
        if reason is None and shared[loc] > 1:
            reason = f"A pasta é compartilhada com outros {shared[loc] - 1} item(ns) instalados; o tamanho não seria só deste."
        location_ok = reason is None
    if app.get("registry_size_bytes"):
        return {"status": "ok", "bytes": app["registry_size_bytes"], "files": None,
                "source": "Informado pelo instalador (pode estar desatualizado)", "reason": None}, location_ok
    if not loc:
        return {"status": "unavailable", "bytes": None, "files": None, "source": None,
                "reason": "O instalador não informou o tamanho nem a pasta de instalação."}, False
    if reason:
        return {"status": "unavailable", "bytes": None, "files": None, "source": None, "reason": reason}, False
    size = dict(_sizer.get(loc))
    size["source"] = "Calculado a partir da pasta de instalação" if size["status"] == "ok" else None
    return size, True


def _startup_items() -> tuple[list[dict[str, Any]], str | None]:
    from .methods_startup import snapshot

    try:
        return snapshot()["items"], None
    except Exception as exc:
        log.warning("Inicialização indisponível para Aplicativos: %s", exc)
        return [], "Não foi possível ler os itens de inicialização."


@method("apps.list", params={"refresh": Param(bool, required=False)})
def list_apps(refresh: bool = False) -> dict[str, Any]:
    """Lista e classifica os aplicativos instalados. Não altera nada."""
    global _snapshot
    with _lock:
        if _snapshot is None or refresh:
            if refresh:
                _sizer.invalidate()
            _snapshot = _collect()
        snap = _snapshot

    shared = Counter(a["location"] for a in snap["apps"] if a.get("location"))
    startup_items, startup_error = _startup_items()
    sized = [(app, *_size_for(app, shared)) for app in snap["apps"]]
    owners = analyzer.startup_owners(startup_items, [a["location"] for a, _s, ok in sized if ok])
    items = []
    for app, size, location_ok in sized:
        services = analyzer.associate_services(app, snap["services"], location_ok)
        analyzed = analyzer.analyze(app, size, services)
        analyzed["startup"] = analyzer.associate_startup(app, startup_items, owners) if location_ok else []
        items.append(analyzed)
    items.sort(key=lambda a: a["name"].lower())

    counts = Counter(i["category"] for i in items)
    known_sizes = [i["size"]["bytes"] for i in items if i["size"]["status"] == "ok"]
    return {
        "apps": items,
        "summary": {
            "total": len(items),
            "by_category": {k: counts.get(k, 0) for k in analyzer.CATEGORIES},
            "category_labels": analyzer.CATEGORIES,
            "with_services": sum(1 for i in items if i["services"]),
            "with_startup": sum(1 for i in items if any(s["enabled"] for s in i["startup"])),
            "large": sum(1 for b in known_sizes if b >= LARGE_BYTES),
            "known_size_bytes": sum(known_sizes),
            "known_size_count": len(known_sizes),
        },
        "large_threshold_bytes": LARGE_BYTES,
        "sizes_pending": sum(1 for i in items if i["size"]["status"] == "pending"),
        "appx_error": snap["appx_error"],
        "hidden_system_packages": snap["hidden_system_packages"],
        "services_error": snap["services_error"],
        "startup_error": startup_error,
        "collected_at": snap["collected_at"],
        "duration_ms": snap["duration_ms"],
    }


@method("apps.open_settings")
def open_settings() -> dict[str, Any]:
    """Abre Configurações › Aplicativos do Windows. Não desinstala nem altera nada."""
    os.startfile(SETTINGS_URI)  # URI fixa; nenhum dado vindo da interface
    return {"opened": SETTINGS_URI}
