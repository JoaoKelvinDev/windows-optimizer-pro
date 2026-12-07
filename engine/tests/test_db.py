from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest

from wop_engine.core import db, paths

EXPECTED_TABLES = {
    "schema_version", "settings", "scans", "scan_modules", "findings", "recommendations",
    "metric_samples", "plans", "plan_items", "operations", "backups", "quarantine_items",
    "storage_scans", "storage_folder_sizes", "cleanup_scans", "perf_runs", "elevation_tokens",
}


def tables(conn):
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {r["name"] for r in rows} - {"sqlite_sequence"}


def test_database_created_in_isolated_dir(isolated_data_dir):
    with closing(db.open_database()) as conn:
        assert tables(conn) == EXPECTED_TABLES
    assert paths.db_path() == isolated_data_dir / "wop.db"
    assert paths.db_path().exists()


def test_migrate_is_idempotent():
    with closing(db.open_database()) as conn:
        v1 = db.current_version(conn)
        v2 = db.migrate(conn)
        assert v1 == v2 >= 1
        count = conn.execute("SELECT COUNT(*) AS c FROM schema_version").fetchone()["c"]
        assert count == v1


def test_foreign_keys_enforced():
    with closing(db.open_database()) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO scan_modules (scan_id, module, status) VALUES (999, 'x', 'pending')"
            )


def test_check_constraints_enforced():
    with closing(db.open_database()) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO plans (created_at, status, content_hash) VALUES ('t', 'executando_sozinho', 'h')"
            )


def test_failed_migration_rolls_back(monkeypatch):
    with closing(db.connect()) as conn:
        bad = [(1, "0001_bad.sql", "CREATE TABLE a (x INTEGER); CREATE TABLE ruim (")]
        monkeypatch.setattr(db, "_available_migrations", lambda: bad)
        with pytest.raises(sqlite3.Error):
            db.migrate(conn)
        assert "a" not in tables(conn)
        assert db.current_version(conn) == 0
