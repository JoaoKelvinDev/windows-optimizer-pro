"""Locais de dados do aplicativo.

Padrão: %LOCALAPPDATA%\\WindowsOptimizerPro. A variável de ambiente WOP_DATA_DIR
substitui o local (usada pelos testes para isolar o banco e os logs).
"""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "WindowsOptimizerPro"


def data_dir() -> Path:
    override = os.environ.get("WOP_DATA_DIR")
    if override:
        base = Path(override)
    else:
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise RuntimeError("LOCALAPPDATA não definido; não é possível localizar a pasta de dados.")
        base = Path(local) / APP_DIR_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def _sub(name: str) -> Path:
    path = data_dir() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    return _sub("logs")


def quarantine_dir() -> Path:
    return _sub("quarantine")


def db_path() -> Path:
    return data_dir() / "wop.db"
