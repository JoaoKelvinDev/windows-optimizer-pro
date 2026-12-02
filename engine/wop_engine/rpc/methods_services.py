"""Serviços do Windows (somente leitura)."""

from __future__ import annotations

import threading
import time
from collections import Counter
from typing import Any

from ..analyzers import services as analyzer
from ..collectors import services as collector
from ..collectors.signatures import shared_verifier, version_info
from ..core.logging_setup import get_logger
from .registry import Param, method

log = get_logger("rpc.services")

_lock = threading.Lock()
_snapshot: dict[str, Any] | None = None


def _collect() -> dict[str, Any]:
    started = time.monotonic()
    raw = collector.collect_raw()
    items = collector.build(raw)
    return {"items": items, "denied": raw["denied"], "collected_at": time.time(),
            "duration_ms": round((time.monotonic() - started) * 1000)}


def _running_by_pid() -> dict[int, dict[str, Any]]:
    from .methods_processes import _deps

    try:
        raw = _deps()[0].collect()
    except Exception as exc:
        log.info("Processos indisponíveis para serviços: %s", exc)
        return {}
    return {p["pid"]: {"memory_bytes": p.get("memory_bytes"), "cpu_percent": p.get("cpu_percent")} for p in raw["processes"]}


@method("services.list", params={"refresh": Param(bool, required=False)})
def list_services(refresh: bool = False) -> dict[str, Any]:
    """Lista e classifica os serviços do Windows. Não inicia, para nem altera nada."""
    global _snapshot
    with _lock:
        if _snapshot is None or refresh:
            _snapshot = _collect()
        snap = _snapshot

    verifier = shared_verifier()
    procs = _running_by_pid()
    sharing = collector.pids_sharing(snap["items"])
    states = {s["name"].lower(): s["state"] for s in snap["items"]}
    items = []
    for svc in snap["items"]:
        file = svc["file"] if svc["file_exists"] else None
        running = None
        if svc["pid"]:
            proc = procs.get(svc["pid"], {})
            running = {"pid": svc["pid"], "memory_bytes": proc.get("memory_bytes"), "cpu_percent": proc.get("cpu_percent"),
                       "shared_with": sharing.get(svc["pid"], 1) - 1}
        items.append(analyzer.analyze(svc, verifier.get(file), version_info(file), running, states))
    items.sort(key=lambda s: s["display_name"].lower())

    classes = Counter(i["class"] for i in items)
    return {
        "items": items,
        "summary": {
            "total": len(items),
            "running": sum(1 for i in items if i["state"] == "running"),
            "stopped": sum(1 for i in items if i["state"] == "stopped"),
            "by_class": {k: classes.get(k, 0) for k in analyzer.CLASSES},
            "class_labels": analyzer.CLASSES,
            "by_start": dict(Counter(i["start_type"] or "unknown" for i in items)),
            "third_party_running": sum(1 for i in items if i["class"] == "third_party" and i["state"] == "running"),
            "attention": sum(1 for i in items if {"unexpected_location", "signature_problem", "missing_file"} & set(i["flags"])),
            "per_user": sum(1 for i in items if i["per_user"]),
        },
        "signatures_pending": verifier.pending_count(),
        "denied": snap["denied"],
        "collected_at": snap["collected_at"],
        "duration_ms": snap["duration_ms"],
        "memory_note": "Serviços no mesmo processo (svchost.exe) dividem a memória mostrada: o valor é do processo inteiro.",
    }
