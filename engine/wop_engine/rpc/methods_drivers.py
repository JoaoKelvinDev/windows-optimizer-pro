"""Drivers faltando, com problema (D-1) e desatualizados (D-2), e componentes de programas (D-3).

Somente leitura, com atalhos para as telas e páginas oficiais.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from ..analyzers import driver_updates as updates_analyzer
from ..analyzers import drivers as analyzer
from ..analyzers import runtimes as runtimes_analyzer
from ..collectors import driver_updates as updates_collector
from ..collectors import drivers as collector
from ..collectors import runtimes as runtimes_collector
from ..collectors._wmi import WmiError
from ..core import errors
from ..core.logging_setup import get_logger
from ..knowledge.catalog import drivers as catalog
from ..knowledge.catalog import runtimes as runtimes_catalog
from .registry import Param, method

log = get_logger("rpc.drivers")

# Destinos fixos; a interface só escolhe a chave, nunca envia um endereço.
WINDOWS_SCREENS = {
    "windows_update": "ms-settings:windowsupdate-optionalupdates",
    "device_manager": "devmgmt.msc",
}

_lock = threading.Lock()
_snapshot: dict[str, Any] | None = None


def _collect() -> dict[str, Any]:
    started = time.monotonic()
    try:
        devices = collector.read_devices()
    except WmiError as exc:
        raise errors.WopError(f"Não foi possível ler os dispositivos do Windows. {exc}", code=errors.NOT_AVAILABLE) from exc
    computer = collector.read_computer()
    installed: dict[str, Any] = {}
    if any(analyzer.status_of(d) for d in devices):  # a consulta mais lenta só roda se houver o que detalhar
        try:
            installed = collector.read_installed()
        except WmiError as exc:
            log.info("Versões de drivers indisponíveis: %s", exc)
    items = [i for d in devices if (i := analyzer.analyze(d, installed.get(d["id"].upper()), computer))]
    items.sort(key=analyzer.sort_key)
    return {
        "items": items,
        "summary": {"checked": len(devices), **{s: sum(1 for i in items if i["status"] == s) for s in analyzer.STATUS_LABEL}},
        "computer": computer,
        "collected_at": time.time(),
        "duration_ms": round((time.monotonic() - started) * 1000),
    }


@method("drivers.list", params={"refresh": Param(bool, required=False)})
def list_drivers(refresh: bool = False) -> dict[str, Any]:
    """Dispositivos com driver faltando ou com problema, segundo o Windows. Não instala nem altera nada."""
    global _snapshot
    with _lock:
        if _snapshot is None or refresh:
            _snapshot = _collect()
        return _snapshot


# --------------------------------------------------------------------------- desatualizados (D-2)


def _idle() -> dict[str, Any]:
    return {"state": "idle", "started_at": None, "finished_at": None, "error": None, "result": None}


_check_lock = threading.Lock()
_check: dict[str, Any] = _idle()


def _run_check() -> dict[str, Any]:
    found = updates_collector.search_updates()
    devices, installed = collector.read_devices(), collector.read_installed()
    items = updates_analyzer.analyze(found["updates"], devices, installed)
    return {"items": items, "summary": {s: sum(1 for i in items if i["status"] == s) for s in ("outdated", "offered")},
            "video_cards": updates_analyzer.video_cards(devices, installed, found["updates"]), "partial": found["partial"]}


def _check_worker() -> None:
    global _check
    result, error = None, None
    try:
        result = _run_check()
    except (updates_collector.UpdateSearchError, WmiError) as exc:
        error = str(exc)
    except Exception:
        log.exception("Verificação de drivers no Windows Update falhou")
        error = "Falha inesperada ao consultar o Windows Update."
    with _check_lock:
        _check = {**_check, "state": "error" if error else "done", "finished_at": time.time(), "error": error, "result": result}


@method("drivers.check_start")
def check_start() -> dict[str, Any]:
    """Pergunta ao Windows Update quais drivers têm versão mais nova. Usa a internet; não baixa nem instala nada."""
    global _check
    with _check_lock:
        if _check["state"] != "running":
            _check = {**_idle(), "state": "running", "started_at": time.time()}
            threading.Thread(target=_check_worker, name="driver-updates", daemon=True).start()
        return _check


@method("drivers.check_status")
def check_status() -> dict[str, Any]:
    """Situação da última verificação de atualizações (só lê; nunca inicia uma)."""
    with _check_lock:
        return _check


# --------------------------------------------------------------------------- componentes de programas (D-3)


def _runtime_facts(entry: dict[str, Any]) -> dict[str, Any]:
    kind = entry["kind"]
    if kind == "files":
        version = runtimes_collector.vc14_version(entry["vc14"]) if "vc14" in entry else None
        return {"missing": runtimes_collector.missing_files(entry["files"]), "registered": version is not None, "version": version}
    if kind == "dotnet4":
        release, version = runtimes_collector.dotnet4()
        return {"release": release, "version": version}
    if kind == "dotnet35":
        return {"installed": runtimes_collector.dotnet35_installed()}
    return {"versions": runtimes_collector.dotnet_desktop_versions()}


@method("drivers.runtimes", params={"refresh": Param(bool, required=False)})
def list_runtimes(refresh: bool = False) -> dict[str, Any]:
    """Componentes que programas exigem (Visual C++, .NET, DirectX). Lê sempre na hora; não instala nada."""
    try:
        items = [runtimes_analyzer.analyze(e, _runtime_facts(e)) for e in runtimes_catalog()["items"]]
    except OSError as exc:
        log.warning("Componentes de programas indisponíveis: %s", exc)
        raise errors.WopError("Não foi possível verificar os componentes instalados.", code=errors.NOT_AVAILABLE) from exc
    return {"items": items, "summary": runtimes_analyzer.summarize(items)}


@method("drivers.open", params={"target": Param(str)})
def open_target(target: str) -> dict[str, Any]:
    """Abre uma tela do Windows ou a página oficial de suporte de um fabricante. Não baixa nem instala nada."""
    uri = WINDOWS_SCREENS.get(target) or catalog()["support"].get(target, {}).get("url") \
        or runtimes_catalog()["links"].get(target, {}).get("url")
    if uri is None:
        raise errors.InvalidParams("Destino desconhecido.")
    try:
        os.startfile(uri)
    except OSError as exc:
        raise errors.WopError("O Windows não conseguiu abrir esse destino.", code=errors.NOT_AVAILABLE) from exc
    return {"opened": target}
