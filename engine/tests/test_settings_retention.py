"""Etapa 5C: novas configuraÃ§Ãµes, retenÃ§Ã£o do histÃ³rico (sÃ³ o que nÃ£o pode mais ser desfeito) e dados do app."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone

import pytest

from wop_engine.core import db, settings
from wop_engine.core.errors import InvalidParams
from wop_engine.journal import history
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_plan as mp
from wop_engine.rpc import methods_system as ms

from test_history import _op, _quarantine

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
OLD = "2026-06-01T10:00:00+00:00"   # > 180 dias antes de NOW
RECENT = "2026-12-01T10:00:00+00:00"


def test_new_settings_defaults_and_strict_types():
    with closing(db.open_database()) as conn:
        s = settings.get_all(conn)
        assert s["performance.default_seconds"] == 120 and s["scan.include_storage"] is False and s["history.retention_days"] == 0
        assert settings.set_value(conn, "scan.include_storage", True)["scan.include_storage"] is True
        assert settings.set_value(conn, "performance.default_seconds", 30)["performance.default_seconds"] == 30
        for key, bad in (("scan.include_storage", 1), ("performance.default_seconds", True), ("history.retention_days", 7),
                         ("dashboard.refresh_seconds", "2")):
            with pytest.raises(InvalidParams):
                settings.set_value(conn, key, bad)
        # valor antigo invÃ¡lido gravado no banco volta ao padrÃ£o
        conn.execute("UPDATE settings SET value_json = '1' WHERE key = 'scan.include_storage'")
        conn.commit()
        assert settings.get_all(conn)["scan.include_storage"] is False


def _prune(days, preview=False):
    with closing(db.open_database()) as conn:
        return (history.retention_preview if preview else history.prune)(conn, days, NOW)


def _ids():
    with closing(db.open_database()) as conn:
        return [r[0] for r in conn.execute("SELECT id FROM operations ORDER BY id")]


def test_retention_keeps_everything_that_can_still_be_undone():
    gone_uninstall = _op("app.uninstall", source="apps", started=OLD, backup=False)
    gone_reverted = _op("startup.disable", started=OLD, restored=True)
    gone_failed = _op("service.stop", source="services", started=OLD, result="failed")
    keep_reversible = _op("startup.disable", started=OLD)  # backup pendente: ainda dÃ¡ para desfazer
    keep_quarantine = _op("cleanup.quarantine_files", source="cleanup", started=OLD, backup=False)
    _quarantine(keep_quarantine, 3, restored=1)  # 2 ainda na quarentena
    gone_quarantine = _op("cleanup.quarantine_files", source="cleanup", started=OLD, backup=False)
    _quarantine(gone_quarantine, 2, restored=1, purged=1)
    keep_recent = _op("app.uninstall", source="apps", started=RECENT, backup=False)

    assert _prune(0) == {"days": 0, "plans": 0, "operations": 0}  # "sempre" nÃ£o apaga nada
    assert _prune(180, preview=True) == {"days": 180, "plans": 4, "operations": 4}
    assert len(_ids()) == 7  # a prÃ©via nÃ£o apaga
    assert _prune(180) == {"days": 180, "plans": 4, "operations": 4}
    assert _ids() == [keep_reversible, keep_quarantine, keep_recent]
    with closing(db.open_database()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM quarantine_items").fetchone()[0] == 3  # sÃ³ os do grupo mantido
        assert conn.execute("SELECT COUNT(*) FROM backups WHERE operation_id NOT IN (SELECT id FROM operations)").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM plan_items WHERE plan_id NOT IN (SELECT id FROM plans)").fetchone()[0] == 0
    assert {gone_uninstall, gone_reverted, gone_failed, gone_quarantine}.isdisjoint(_ids())


def test_retention_ignores_plans_in_progress():
    op = _op("app.uninstall", source="apps", started=OLD, backup=False)
    with closing(db.open_database()) as conn:
        conn.execute("UPDATE plans SET status = 'executing'")
        conn.commit()
    assert _prune(30)["plans"] == 0 and _ids() == [op]


def test_retention_rpc_validates_saves_and_applies():
    _op("app.uninstall", source="apps", started="2020-01-01T10:00:00+00:00", backup=False)
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "history.retention_preview", "params": {"days": 7}})
    assert "error" in r
    assert mp.history_retention_preview(365)["operations"] == 1
    assert mp.history_set_retention(365)["operations"] == 1 and _ids() == []
    with closing(db.open_database()) as conn:
        assert settings.get_all(conn)["history.retention_days"] == 365


def test_startup_applies_saved_retention():
    import logging

    from wop_engine.__main__ import _apply_retention

    _op("app.uninstall", source="apps", started="2020-01-01T10:00:00+00:00", backup=False)
    keep = _op("startup.disable", started="2020-01-01T10:00:00+00:00")
    with closing(db.open_database()) as conn:
        _apply_retention(conn, logging.getLogger("t"))  # padrÃ£o "sempre": nada sai
        assert len(_ids()) == 2
        settings.set_value(conn, "history.retention_days", 30)
        _apply_retention(conn, logging.getLogger("t"))
    assert _ids() == [keep]


def test_app_info_reports_sizes(tmp_path):
    info = ms.app_info()
    assert info["database_bytes"] > 0 and info["quarantine_bytes"] >= 0 and info["health_methodology"] == 1
    assert info["data_dir"] and info["schema_version"] >= 10
