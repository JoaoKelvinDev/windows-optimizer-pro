"""Logs locais em arquivo rotativo (sem envio externo)."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from . import paths

_LOGGER_NAME = "wop"
_configured = False


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configura o logger raiz do motor uma única vez e o retorna."""
    global _configured
    logger = logging.getLogger(_LOGGER_NAME)
    if _configured:
        return logger

    handler = RotatingFileHandler(
        paths.logs_dir() / "engine.log",
        maxBytes=1_000_000,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    _configured = True
    return logger


def reset_logging() -> None:
    """Remove handlers (usado pelos testes ao trocar a pasta de dados)."""
    global _configured
    logger = logging.getLogger(_LOGGER_NAME)
    for h in list(logger.handlers):
        h.close()
        logger.removeHandler(h)
    _configured = False


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"{_LOGGER_NAME}.{name}")
