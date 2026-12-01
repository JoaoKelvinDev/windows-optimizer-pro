"""Banco SQLite local com migrações versionadas.

Migrações ficam em core/migrations/NNNN_descricao.sql e são aplicadas em ordem,
cada uma em sua própria transação. A tabela schema_version registra o que já foi aplicado.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path

from . import paths
from .logging_setup import get_logger

log = get_logger("db")

_MIGRATION_RE = re.compile(r"^(\d{4})_[\w-]+\.sql$")


def connect(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or paths.db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _available_migrations() -> list[tuple[int, str, str]]:
    found = []
    for entry in resources.files("wop_engine.core.migrations").iterdir():
        m = _MIGRATION_RE.match(entry.name)
        if m:
            found.append((int(m.group(1)), entry.name, entry.read_text(encoding="utf-8")))
    found.sort()
    versions = [v for v, _, _ in found]
    if len(versions) != len(set(versions)):
        raise RuntimeError("Migrações com número de versão duplicado.")
    return found


def current_version(conn: sqlite3.Connection) -> int:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        " version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
    return row["v"] or 0


def migrate(conn: sqlite3.Connection) -> int:
    """Aplica migrações pendentes. Retorna a versão final do esquema."""
    version = current_version(conn)
    conn.commit()
    for number, name, sql in _available_migrations():
        if number <= version:
            continue
        log.info("Aplicando migração %s", name)
        try:
            conn.execute("BEGIN")
            # executescript faria COMMIT implícito; executamos instrução por instrução.
            for statement in _split_sql(sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_version (version, name, applied_at) VALUES (?, ?, ?)",
                (number, name, datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            log.exception("Falha na migração %s; transação revertida", name)
            raise
        version = number
    return version


def _split_sql(sql: str) -> list[str]:
    """Divide o script em instruções. As migrações não usam ';' dentro de literais ou triggers."""
    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def open_database(path: Path | None = None) -> sqlite3.Connection:
    """Abre o banco e garante que o esquema está atualizado."""
    conn = connect(path)
    migrate(conn)
    return conn
