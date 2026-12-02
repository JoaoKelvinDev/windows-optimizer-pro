"""Processos em execução (somente leitura)."""

from __future__ import annotations

import threading
from collections import Counter
from typing import Any

import psutil

from ..analyzers import processes as analyzer
from ..collectors.processes import ProcessCollector
from ..collectors.signatures import SignatureVerifier, shared_verifier, version_info
from .registry import method

_lock = threading.Lock()
_collector: ProcessCollector | None = None
_verifier: SignatureVerifier | None = None


def _deps() -> tuple[ProcessCollector, SignatureVerifier]:
    global _collector, _verifier
    with _lock:
        if _collector is None:
            _collector = ProcessCollector()
            _verifier = shared_verifier()
        assert _verifier is not None
        return _collector, _verifier


@method("processes.list")
def list_processes() -> dict[str, Any]:
    """Lista e classifica os processos. Não encerra nem altera nada."""
    collector, verifier = _deps()
    raw = collector.collect()
    total_memory = psutil.virtual_memory().total
    mine = analyzer.self_pids()
    items = [
        analyzer.classify(p, verifier.get(p["exe"]), version_info(p["exe"]), total_memory=total_memory, self_pids=mine)
        for p in raw["processes"]
    ]
    counts = Counter(i["category"] for i in items)
    return {
        "t": raw["t"],
        "processes": items,
        "summary": {
            "total": len(items),
            "by_category": {k: counts.get(k, 0) for k in analyzer.CATEGORIES},
            "category_labels": analyzer.CATEGORIES,
            "high_usage": sum(1 for i in items if "high_usage" in i["flags"]),
            "attention": sum(1 for i in items if {"unexpected_location", "signature_mismatch", "signature_problem"} & set(i["flags"])),
        },
        "signatures_pending": verifier.pending_count(),
        "details_denied": raw["details_denied"],
        "cpu_note": "CPU em % do total de todos os núcleos, medida entre esta leitura e a anterior.",
        "memory_note": "Memória = conjunto de trabalho (RAM física em uso pelo processo).",
    }
