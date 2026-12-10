"""Métodos básicos do motor (somente leitura)."""

from __future__ import annotations

import os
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


# --------------------------------------------------------------------------- Configurações (Etapa 5C)


def _folder_size(path: "os.PathLike[str] | str") -> tuple[int, int]:
    total = files = 0
    for root, _dirs, names in os.walk(path):
        for n in names:
            try:
                total += os.path.getsize(os.path.join(root, n))
                files += 1
            except OSError:
                pass
    return total, files


@method("app.info")
def app_info() -> dict:
    """Pasta de dados do aplicativo e quanto ela ocupa (banco, quarentena, logs). Somente leitura."""
    from ..analyzers.health import METHODOLOGY_VERSION
    from ..core import paths

    with closing(db.open_database()) as conn:
        schema = db.current_version(conn)
    base = paths.data_dir()
    db_bytes = sum(os.path.getsize(p) for p in base.glob(paths.db_path().name + "*") if p.is_file())
    q_bytes, q_files = _folder_size(base / "quarantine") if (base / "quarantine").is_dir() else (0, 0)
    l_bytes, _ = _folder_size(base / "logs") if (base / "logs").is_dir() else (0, 0)
    return {
        "data_dir": str(base), "database_bytes": db_bytes, "quarantine_bytes": q_bytes, "quarantine_files": q_files,
        "logs_bytes": l_bytes, "engine": __version__, "python": platform.python_version(),
        "frozen": bool(getattr(sys, "frozen", False)), "schema_version": schema, "health_methodology": METHODOLOGY_VERSION,
    }


@method("app.open_data_folder")
def open_data_folder() -> dict:
    """Abre a pasta de dados do aplicativo no Explorador (caminho fixo; nada é alterado)."""
    import subprocess

    from ..core import paths

    folder = str(paths.data_dir())
    subprocess.Popen(["explorer.exe", folder])  # noqa: S603,S607 - caminho do próprio app
    return {"opened": folder}
