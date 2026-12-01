"""Métodos básicos do motor (somente leitura)."""

from __future__ import annotations

import platform
import sys
from contextlib import closing

from .. import __version__
from ..core import db
from .registry import Param, method


@method("system.ping", params={"echo": Param(str, required=False)})
def ping(echo: str | None = None) -> dict:
    """Verifica se o motor está respondendo."""
    return {"pong": True, "echo": echo}


@method("system.info")
def info() -> dict:
    """Hardware e Windows (somente leitura). Campos indisponíveis vêm com o motivo."""
    from ..collectors.system_info import collect_system_info

    return collect_system_info()


@method("system.version")
def version() -> dict:
    """Versões do motor, do Python e do esquema do banco."""
    with closing(db.open_database()) as conn:
        schema = db.current_version(conn)
    return {
        "engine": __version__,
        "python": platform.python_version(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "schema_version": schema,
    }
