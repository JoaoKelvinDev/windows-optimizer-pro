"""Métricas em tempo real e configurações."""

from __future__ import annotations

import threading
from contextlib import closing
from typing import Any

from ..analyzers import realtime
from ..collectors.metrics import MetricsSampler
from ..core import db, settings
from .registry import Param, method

_sampler: MetricsSampler | None = None
_sampler_lock = threading.Lock()


def sampler() -> MetricsSampler:
    global _sampler
    with _sampler_lock:
        if _sampler is None:
            _sampler = MetricsSampler()
        return _sampler


@method("metrics.sample")
def sample() -> dict[str, Any]:
    """Nova amostra (somente leitura) + alertas calculados sobre o histórico da sessão."""
    s = sampler()
    current = s.sample()
    alerts = realtime.evaluate(s.history(), current["volumes"], current["t"])
    return {"sample": current, "alerts": alerts}


@method("metrics.history")
def history() -> dict[str, Any]:
    """Histórico da sessão (últimos 30 min), para redesenhar os gráficos ao reabrir a tela."""
    return {"points": sampler().history()}


@method("settings.get_all")
def get_settings() -> dict[str, Any]:
    with closing(db.open_database()) as conn:
        return settings.get_all(conn)


@method("settings.set", params={"key": Param(str), "value": Param((int, float, str, bool))})
def set_setting(key: str, value: Any) -> dict[str, Any]:
    """Grava uma configuração do aplicativo (somente no banco local do app)."""
    with closing(db.open_database()) as conn:
        return settings.set_value(conn, key, value)
