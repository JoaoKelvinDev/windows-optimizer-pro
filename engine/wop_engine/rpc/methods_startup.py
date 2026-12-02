"""Itens de inicialização (somente leitura)."""

from __future__ import annotations

import threading
import time
from collections import Counter
from typing import Any

from ..analyzers import startup as analyzer
from ..collectors import startup as collector
from ..collectors.apps import norm
from ..collectors.signatures import shared_verifier, version_info
from ..core.logging_setup import get_logger
from .registry import Param, method

log = get_logger("rpc.startup")

_lock = threading.Lock()
_snapshot: dict[str, Any] | None = None


def _collect() -> dict[str, Any]:
    started = time.monotonic()
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    for label, fn in (("Registro", collector.read_registry_items),
                      ("pastas de Inicialização", collector.read_folder_items),
                      ("apps da Microsoft Store", collector.read_appx_items)):
        try:
            items += fn()
        except Exception as exc:
            log.warning("Falha ao ler %s: %s", label, exc)
            errors.append(f"Não foi possível ler: {label}.")
    tasks_hidden = 0
    try:
        tasks = collector.read_task_items()
        items += tasks["items"]
        tasks_hidden = tasks["microsoft_hidden"]
        if tasks["denied"]:
            errors.append(f"O Windows negou acesso a {tasks['denied']} tarefa(s) ou pasta(s) do Agendador de Tarefas.")
    except Exception as exc:
        log.warning("Falha ao ler tarefas agendadas: %s", exc)
        errors.append("Não foi possível ler as tarefas agendadas.")
    return {"items": items, "errors": errors, "microsoft_tasks_hidden": tasks_hidden,
            "collected_at": time.time(), "duration_ms": round((time.monotonic() - started) * 1000)}


def snapshot(refresh: bool = False) -> dict[str, Any]:
    """Coleta guardada (também usada pela tela de Aplicativos)."""
    global _snapshot
    with _lock:
        if _snapshot is None or refresh:
            _snapshot = _collect()
        return _snapshot


def _running_by_exe() -> dict[str, dict[str, Any]]:
    """Processos em execução agrupados pelo executável (mesmo coletor da tela de Processos)."""
    from .methods_processes import _deps

    out: dict[str, dict[str, Any]] = {}
    try:
        raw = _deps()[0].collect()
    except Exception as exc:
        log.info("Processos indisponíveis para a inicialização: %s", exc)
        return out
    for p in raw["processes"]:
        exe = norm(p.get("exe"))
        if not exe:
            continue
        r = out.setdefault(exe, {"instances": 0, "memory_bytes": 0, "cpu_percent": None})
        r["instances"] += 1
        r["memory_bytes"] += p.get("memory_bytes") or 0
        if p.get("cpu_percent") is not None:
            r["cpu_percent"] = round((r["cpu_percent"] or 0) + p["cpu_percent"], 1)
    return out


@method("startup.list", params={"refresh": Param(bool, required=False)})
def list_startup(refresh: bool = False) -> dict[str, Any]:
    """Lista e classifica o que inicia com o Windows. Não altera nada."""
    snap = snapshot(refresh)
    verifier = shared_verifier()
    running = _running_by_exe()
    items = []
    for item in snap["items"]:
        exe = item.get("exe") if item.get("exe_exists") else None
        sig = verifier.get(exe)
        items.append(analyzer.analyze(item, sig, version_info(exe), running.get(exe) if exe else None))
    items.sort(key=lambda i: i["name"].lower())

    states = Counter(i["status"]["state"] for i in items)
    return {
        "items": items,
        "summary": {
            "total": len(items),
            "enabled": states["enabled"] + states["policy"] + states["run_once"],
            "disabled": states["disabled"] + states["disabled_policy"],
            "by_source": dict(Counter(i["source"] for i in items)),
            "source_labels": collector.SOURCE_LABELS,
            "by_category": {k: sum(1 for i in items if i["category"] == k) for k in analyzer.CATEGORIES},
            "category_labels": analyzer.CATEGORIES,
            "protected": sum(1 for i in items if not i["change"]["allowed"]),
            "orphans": sum(1 for i in items if i["category"] == "orphan"),
            "attention": sum(1 for i in items if {"unexpected_location", "signature_problem"} & set(i["flags"])),
        },
        "signatures_pending": verifier.pending_count(),
        "microsoft_tasks_hidden": snap["microsoft_tasks_hidden"],
        "errors": snap["errors"],
        "collected_at": snap["collected_at"],
        "duration_ms": snap["duration_ms"],
    }
