"""Histórico de alterações (Etapa 5A): só consulta. Linhas gravadas direto no banco temporário de cada teste."""

from __future__ import annotations

import json
from contextlib import closing

import pytest

from wop_engine.core import db
from wop_engine.core.errors import InvalidParams
from wop_engine.executor import base
from wop_engine.executor.base import Inspection
from wop_engine.journal import history
from wop_engine.rpc import methods_plan as mp


def _op(type_: str, *, result: str = "success", source: str = "startup", name: str = "Item", started: str = "2026-12-05T10:00:00+00:00",
        backup: bool = True, restored: bool = False, measured: int | None = None, size: int | None = None, admin: bool = False,
        state_after: dict | None = None, target: dict | None = None, error: str | None = None) -> int:
    display = {"name": name, "path": f"C:\\{name}", **({"size_bytes": size} if size is not None else {})}
    with closing(db.open_database()) as conn:
        p = conn.execute("INSERT INTO plans (created_at, status, content_hash, source, authorized_at) VALUES (?,?,?,?,?)",
                         (started, "done", "h", source, started)).lastrowid
        i = conn.execute("INSERT INTO plan_items (plan_id, operation_type, target, fingerprint_json, risk, requires_admin, display_json,"
                         " position) VALUES (?,?,?,?,?,?,?,0)",
                         (p, type_, json.dumps(target or {"id": name}), "{}", "low", int(admin), json.dumps(display))).lastrowid
        o = conn.execute("INSERT INTO operations (plan_item_id, started_at, finished_at, result, state_before_json, state_after_json, error,"
                         " bytes_measured) VALUES (?,?,?,?,?,?,?,?)",
                         (i, started, started, result, json.dumps({"state": "enabled"}), json.dumps(state_after or {"state": "disabled"}),
                          error, measured)).lastrowid
        if backup:
            conn.execute("INSERT INTO backups (operation_id, kind, original_json, created_at, restored_at) VALUES (?,?,?,?,?)",
                         (o, "registry", json.dumps({"raw": "02", "files": list(range(30))}), started, started if restored else None))
        conn.commit()
        return int(o)


def _quarantine(op_id: int, n: int, *, restored: int = 0, purged: int = 0, protected: bool = False) -> None:
    with closing(db.open_database()) as conn:
        for k in range(n):
            conn.execute("INSERT INTO quarantine_items (operation_id, original_path, quarantine_path, size_bytes, sha256, created_at,"
                         " restored_at, purged_at, protected_origin) VALUES (?,?,?,?,?,?,?,?,?)",
                         (op_id, f"C:\\a\\{k}", f"Q:\\{k}", 100, "x", "2026-12-05T10:00:00+00:00",
                          "2026-12-06" if k < restored else None, "2026-12-06" if restored <= k < restored + purged else None,
                          int(protected)))
        conn.commit()


def _list(**filters):
    with closing(db.open_database()) as conn:
        return history.list_operations(conn, filters)


def test_list_newest_first_with_labels_and_totals():
    a = _op("startup.disable", name="Wallpaper", started="2026-12-01T10:00:00+00:00")
    b = _op("cleanup.quarantine_files", source="optimize", name="Edge", size=500, measured=300, backup=True)
    c = _op("app.uninstall", source="apps", name="Roblox", result="failed", backup=False, error="cancelado")
    res = _list()
    assert [i["operation_id"] for i in res["items"]] == [c, b, a]
    by = {i["operation_id"]: i for i in res["items"]}
    assert by[b]["source_label"] == "Otimização inteligente" and by[b]["module_label"] == "Limpeza"
    assert (by[b]["estimated_bytes"], by[b]["measured_bytes"]) == (500, 300)  # estimado ≠ medido
    assert by[c]["result_label"] == "Falhou" and by[c]["error"] == "cancelado"
    assert res["total"] == 3 and res["totals"] == {"success": 2, "failed": 1, "measured_bytes": 300}
    assert res["facets"]["types"] == ["app.uninstall", "cleanup.quarantine_files", "startup.disable"]


def test_filters():
    _op("startup.disable", name="Wallpaper", started="2026-12-01T10:00:00+00:00")
    _op("service.set_start_type", source="services", name="Apache", started="2026-12-05T10:00:00+00:00")
    _op("cleanup.quarantine_files", source="optimize", name="Edge", started="2026-12-09T10:00:00+00:00")
    _op("quarantine.purge", source="cleanup", name="Quarentena", started="2026-12-09T11:00:00+00:00", result="skipped_changed")
    names = lambda r: [i["name"] for i in r["items"]]  # noqa: E731
    assert names(_list(module="services")) == ["Apache"]
    assert names(_list(module="cleanup")) == ["Quarentena", "Edge"]  # quarantine.* também é Limpeza
    assert names(_list(since="2026-12-04", until="2026-12-09")) == ["Apache"]
    assert names(_list(result="skipped")) == ["Quarentena"]
    assert names(_list(source="optimize")) == ["Edge"]
    assert names(_list(type="startup.disable")) == ["Wallpaper"]
    assert names(_list(query="apach")) == ["Apache"]
    assert names(_list(module="nada")) == []


def test_pagination_and_limit_cap():
    for k in range(5):
        _op("startup.disable", name=f"I{k}")
    with closing(db.open_database()) as conn:
        page = history.list_operations(conn, {}, offset=2, limit=2)
        assert [i["name"] for i in page["items"]] == ["I2", "I1"] and page["total"] == 5
        assert history.list_operations(conn, {}, limit=10_000)["limit"] == history.MAX_LIMIT


def test_undo_rules():
    ok = _op("startup.disable", admin=True)
    done = _op("service.set_start_type", restored=True)
    nob = _op("service.stop", backup=False)
    fail = _op("startup.disable", result="failed")
    irr = _op("process.terminate", source="processes")
    q_open = _op("cleanup.quarantine_files")
    _quarantine(q_open, 3, restored=1, protected=True)
    q_back = _op("cleanup.quarantine_files")
    _quarantine(q_back, 2, restored=2)
    q_purged = _op("cleanup.quarantine_files")
    _quarantine(q_purged, 2, purged=2)
    by = {i["operation_id"]: i["undo"] for i in _list()["items"]}
    assert by[ok] == {"kind": "revert", "available": True, "requires_admin": True, "reason": by[ok]["reason"]}
    assert not by[done]["available"] and by[done]["reason"] == "Já foi desfeita."
    assert not by[nob]["available"] and "backup" in by[nob]["reason"]
    assert not by[fail]["available"] and "não foi concluída" in by[fail]["reason"]
    assert not by[irr]["available"] and by[irr]["kind"] is None
    assert by[q_open]["available"] and by[q_open]["requires_admin"] and by[q_open]["reason"].startswith("2 arquivo(s)")
    assert not by[q_back]["available"] and "restaurados" in by[q_back]["reason"]
    assert not by[q_purged]["available"] and "esvaziar" in by[q_purged]["reason"]
    q = {i["operation_id"]: i["quarantine"] for i in _list()["items"]}[q_open]
    assert (q["files"], q["open"], q["restored"], q["open_bytes"]) == (3, 2, 1, 200) and q["expires_at"].startswith("2026-12-12")


class _StateOp:
    type = "startup.disable"
    label = "teste"
    backup_kind = "registry"
    reversible = True

    def __init__(self, now):
        self.now = now

    def inspect(self, target):
        return Inspection(None, "low", False, {})

    def current_state(self, target):
        if isinstance(self.now, Exception):
            raise self.now
        return self.now


def test_get_checks_current_state_without_changing_anything(monkeypatch):
    oid = _op("startup.disable", state_after={"state": "disabled"})
    monkeypatch.setitem(base._TYPES, "startup.disable", _StateOp({"state": "disabled"}))
    g = mp.history_get(oid)
    assert g["undo"]["available"] and g["state_now"] == {"state": "disabled"}
    assert g["backup"]["original"]["files"] == {"count": 30}  # listas grandes resumidas
    assert g["plan"]["items"] == 1 and g["state_before"] == {"state": "enabled"}
    monkeypatch.setitem(base._TYPES, "startup.disable", _StateOp({"state": "enabled"}))
    g = mp.history_get(oid)
    assert not g["undo"]["available"] and g["undo"]["changed"] and "sobrescreveria" in g["undo"]["reason"]
    monkeypatch.setitem(base._TYPES, "startup.disable", _StateOp(RuntimeError("x")))
    assert not mp.history_get(oid)["undo"]["available"]


def test_rpc_validation():
    with pytest.raises(InvalidParams):
        mp.history_list({"bad": "x"})
    with pytest.raises(InvalidParams):
        mp.history_list({"module": 3})
    with pytest.raises(InvalidParams):
        mp.history_get(999)
    assert mp.history_list({"module": "", "query": None})["total"] == 0
