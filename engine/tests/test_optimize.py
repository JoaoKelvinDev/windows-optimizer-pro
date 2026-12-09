"""Otimização inteligente (Etapa 4F-2): recomendações → lista revisável → plano único. Nada é executado aqui."""

from __future__ import annotations

import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from wop_engine.core import db
from wop_engine.core.errors import InvalidParams
from wop_engine.executor import base
from wop_engine.executor.base import Inspection
from wop_engine.rpc import methods_optimize as mo

RULES = {
    "user_temp": {"id": "user_temp", "label": "Temporários", "kind": "files", "risk": "low"},
    "thumbs": {"id": "thumbs", "label": "Miniaturas", "kind": "files", "risk": "low"},
    "win_temp": {"id": "win_temp", "label": "Temp do Windows", "kind": "files", "risk": "low", "requires_admin": True},
    "edge_cache": {"id": "edge_cache", "label": "Edge", "kind": "files", "risk": "moderate"},
    "recycle_bin": {"id": "recycle_bin", "label": "Lixeira", "kind": "recycle_bin", "risk": "low"},
}


class FakeOp:
    backup_kind = "other"
    label = "teste"

    def __init__(self, type_: str, *, risk: str = "low", admin: bool = False, blocked: str | None = None,
                 gone: bool = False, reversible: bool = True) -> None:
        self.type, self.risk, self.admin, self.blocked, self.gone, self.reversible = type_, risk, admin, blocked, gone, reversible

    def inspect(self, target):
        name = str(target.get("id") or target.get("name") or target.get("rule_id"))
        if self.blocked:
            return Inspection(None, "low", False, {"name": name}, blocked_reason=self.blocked)
        if self.gone:
            return Inspection(None, "low", False, {"name": name})
        return Inspection({"t": target}, self.risk, self.admin, {"name": name, "current": "Ativado"})

    def backup(self, target):
        return {}

    def execute(self, target, ctx):
        raise AssertionError("nada deve ser executado nestes testes")

    def current_state(self, target):
        return None

    def revert(self, target, original, ctx):
        raise AssertionError


@pytest.fixture
def ops(monkeypatch):
    reg = {
        "startup.disable": FakeOp("startup.disable"),
        "service.set_start_type": FakeOp("service.set_start_type", risk="unknown", admin=True),
        "test.cleanup": FakeOp("test.cleanup"),
    }
    for k, v in reg.items():
        monkeypatch.setitem(base._TYPES, k, v)
    monkeypatch.setattr(mo, "_rules", lambda: RULES)
    calls: list[list[str]] = []

    def selection(rule_ids):
        calls.append(list(rule_ids))
        return [{"type": "test.cleanup", "target": {"rule_id": r}} for r in rule_ids if r != "edge_cache"]

    monkeypatch.setattr(mo.cleanup_ops, "cleanup_selection", selection)
    return reg, calls


def _scan(finished: datetime | None = None, status: str = "completed") -> int:
    finished = finished or datetime.now(timezone.utc)
    with closing(db.open_database()) as conn:
        cur = conn.execute("INSERT INTO scans (started_at, finished_at, status, engine_version) VALUES (?,?,?,?)",
                           (finished.isoformat(), finished.isoformat(), status, "test"))
        conn.commit()
        return int(cur.lastrowid)


def _rec(scan_id: int, module: str, target_id: str, *, signal: str | None = None, how: str = "app", risk: str = "low",
         reversible: bool = True, priority: int = 3, action: str | None = None, finding_extra: dict | None = None) -> int:
    data = {"signal": signal, **(finding_extra or {})}
    rec = {"module": module, "target_id": target_id, "how": how, "risk": risk, "reversible": reversible, "priority": priority,
           "action": action or f"Ação {target_id}", "reason": "porque", "benefit": "b", "side_effects": "s", "requires_admin": False,
           "evidence": ["e"], "current_state": "c", "target_state": "t"}
    with closing(db.open_database()) as conn:
        f = conn.execute("INSERT INTO findings (scan_id, module, target_type, target_id, data_json, classification, risk, confidence,"
                         " evidence_json) VALUES (?,?,?,?,?,?,?,?,?)",
                         (scan_id, module, "x", target_id, json.dumps(data), "c", risk if risk != "moderate" else "moderate", "high", "[]"))
        r = conn.execute("INSERT INTO recommendations (finding_id, action, reason, reversible, requires_admin, priority, data_json)"
                         " VALUES (?,?,?,?,?,?,?)", (f.lastrowid, rec["action"], "porque", int(reversible), 0, priority, json.dumps(rec)))
        conn.commit()
        return int(r.lastrowid)


# --------------------------------------------------------------------------- ligação


def test_link_maps_each_kind():
    assert mo.link({"how": "app", "module": "startup", "target_id": "a"}, {"signal": "startup_enabled"}, RULES) == \
        {"kind": "op", "type": "startup.disable", "target": {"id": "a"}}
    assert mo.link({"how": "app", "module": "startup", "target_id": "a"}, {"signal": "orphan"}, RULES)["type"] == "startup.disable"
    assert mo.link({"how": "app", "module": "services", "target_id": "svc"}, {"signal": "missing_file"}, RULES) == \
        {"kind": "op", "type": "service.set_start_type", "target": {"name": "svc", "start_type": "disabled"}}
    assert mo.link({"how": "app", "module": "cleanup", "target_id": "edge_cache"}, {}, RULES) == {"kind": "cleanup", "rules": ["edge_cache"]}
    assert mo.link({"how": "manual", "module": "startup", "target_id": "a"}, {"signal": "startup_enabled"}, RULES) is None
    assert mo.link({"how": "app", "module": "startup", "target_id": "a"}, {"signal": "location_signature"}, RULES) is None
    assert mo.link({"how": "app", "module": "cleanup", "target_id": "nao_existe"}, {}, RULES) is None


def test_low_risk_uses_listed_rules_or_falls_back_without_admin():
    rec = {"target_id": "low_risk"}
    assert mo.cleanup_rules_for(rec, {"rules": ["thumbs", "sumiu"]}, RULES) == ["thumbs"]
    assert mo.cleanup_rules_for(rec, {}, RULES) == ["user_temp", "thumbs"]  # análise antiga: sem admin, sem Lixeira


def test_tiers():
    assert mo.tier_of("low", True) == "safe"
    assert mo.tier_of("low", False) == "custom"
    assert mo.tier_of("moderate", True) == "custom"
    assert mo.tier_of("high", True) == "advanced"


# --------------------------------------------------------------------------- lista


def test_list_without_analysis():
    assert mo.optimize_list()["scan"] is None


def test_list_checks_now_and_separates_manual(ops, monkeypatch):
    reg, _ = ops
    sid = _scan()
    a = _rec(sid, "startup", "wall", signal="startup_enabled")
    o = _rec(sid, "startup", "orf", signal="orphan", action="Remover a entrada órfã orf")
    s = _rec(sid, "services", "svc", signal="missing_file", risk="unknown")
    c = _rec(sid, "cleanup", "recycle_bin", reversible=False)
    m = _rec(sid, "processes", "p", signal="location_signature", how="manual")
    monkeypatch.setitem(base._TYPES, "startup.disable", type("Op", (FakeOp,), {
        "inspect": lambda self, t: (Inspection(None, "low", False, {"name": "orf"}, blocked_reason="Já está desativado.")
                                    if t["id"] == "orf" else FakeOp.inspect(self, t))})("startup.disable"))
    res = mo.optimize_list()
    by = {x["id"]: x for x in res["actions"]}
    assert set(by) == {a, o, s, c} and [x["id"] for x in res["manual"]] == [m]
    assert by[a]["check"]["status"] == "ready" and by[a]["tier"] == "safe" and by[a]["check"]["current"] == "Ativado"
    assert by[o]["check"]["status"] == "resolved" and by[o]["tier"] is None
    assert by[o]["action"] == "Desativar a entrada órfã orf"
    assert by[s]["risk_now"] == "high" and by[s]["tier"] == "advanced" and by[s]["check"]["needs_phrase"]
    assert by[s]["check"]["requires_admin"] is True
    assert by[c]["tier"] == "custom" and by[c]["reversible_now"] is False  # Lixeira: exclusão permanente
    assert res["actions"][-1]["id"] == o  # o que não está pronto vai para o fim
    assert res["scan"]["stale"] is False


def test_list_marks_stale_and_uses_latest_scan(ops):
    old = _scan(datetime.now(timezone.utc) - timedelta(days=30))
    _rec(old, "startup", "velho", signal="startup_enabled")
    new = _scan(datetime.now(timezone.utc) - timedelta(days=9))
    r = _rec(new, "startup", "novo", signal="startup_enabled")
    _scan(status="failed")  # análise que falhou não conta
    res = mo.optimize_list()
    assert res["scan"]["id"] == new and res["scan"]["stale"] is True
    assert [x["id"] for x in res["actions"]] == [r]


def test_list_reports_gone_and_unavailable(ops, monkeypatch):
    sid = _scan()
    g = _rec(sid, "startup", "sumiu", signal="startup_enabled")
    monkeypatch.setitem(base._TYPES, "startup.disable", FakeOp("startup.disable", gone=True))
    u = _rec(sid, "services", "svc", signal="missing_file")
    monkeypatch.setitem(base._TYPES, "service.set_start_type", FakeOp("service.set_start_type", blocked="Serviço essencial."))
    by = {x["id"]: x for x in mo.optimize_list()["actions"]}
    assert by[g]["check"]["status"] == "gone"
    assert by[u]["check"] == {"status": "unavailable", "reason": "Serviço essencial.", "current": None}


# --------------------------------------------------------------------------- plano


def test_create_single_mixed_plan_in_module_order(ops):
    _, calls = ops
    sid = _scan()
    s = _rec(sid, "services", "svc", signal="missing_file", priority=3)
    a = _rec(sid, "startup", "wall", signal="startup_enabled", priority=3)
    c = _rec(sid, "cleanup", "low_risk", finding_extra={"rules": ["user_temp", "thumbs"]}, priority=2)
    res = mo.optimize_create([s, a, c])
    plan = res["plan"]
    assert plan["source"] == "optimize" and plan["status"] == "draft"
    assert [(i["operation_type"], i["recommendation_id"]) for i in plan["items"]] == [
        ("test.cleanup", c), ("test.cleanup", c), ("startup.disable", a), ("service.set_start_type", s)]
    assert calls == [["user_temp", "thumbs"]]
    svc = plan["items"][-1]
    assert svc["risk"] == "high" and svc["needs_phrase"] and svc["requires_admin"]
    assert res["skipped"] == [] and res["rejected"] == []


def test_create_skips_manual_empty_and_unknown(ops):
    sid = _scan()
    m = _rec(sid, "processes", "p", signal="location_signature", how="manual")
    e = _rec(sid, "cleanup", "edge_cache", risk="moderate")  # nada a limpar agora
    a = _rec(sid, "startup", "wall", signal="startup_enabled")
    res = mo.optimize_create([m, e, a, 999])
    assert [i["recommendation_id"] for i in res["plan"]["items"]] == [a]
    reasons = {x["recommendation_id"]: x["reason"] for x in res["skipped"]}
    assert set(reasons) == {m, e, 999}
    assert "manual" in reasons[m].lower() and "Nada a limpar" in reasons[e]


def test_create_rejections_carry_the_recommendation(ops, monkeypatch):
    sid = _scan()
    a = _rec(sid, "startup", "wall", signal="startup_enabled")
    monkeypatch.setitem(base._TYPES, "startup.disable", FakeOp("startup.disable", blocked="Já está desativado."))
    res = mo.optimize_create([a])
    assert res["plan"] is None or res["plan"]["items"] == []
    assert res.get("message") or res["rejected"][0]["recommendation_id"] == a


def test_create_bulk_low_risk_refuses_higher_risk(ops):
    sid = _scan()
    a = _rec(sid, "startup", "wall", signal="startup_enabled")
    s = _rec(sid, "services", "svc", signal="missing_file")
    res = mo.optimize_create([a, s], bulk_low_risk=True)
    assert [i["recommendation_id"] for i in res["plan"]["items"]] == [a]
    assert res["rejected"][0]["recommendation_id"] == s


def test_applied_comes_from_successful_operations(ops):
    sid = _scan()
    a = _rec(sid, "startup", "wall", signal="startup_enabled")
    plan = mo.optimize_create([a])["plan"]
    with closing(db.open_database()) as conn:
        conn.execute("INSERT INTO operations (plan_item_id, started_at, finished_at, result) VALUES (?,?,?,?)",
                     (plan["items"][0]["id"], "2026-12-09T00:00:00", "2026-12-09T00:00:01", "failed"))
        conn.commit()
    assert mo.optimize_list()["actions"][0]["applied"] is None  # falha não conta como aplicada
    with closing(db.open_database()) as conn:
        conn.execute("INSERT INTO operations (plan_item_id, started_at, finished_at, result) VALUES (?,?,?,?)",
                     (plan["items"][0]["id"], "2026-12-09T00:00:00", "2026-12-09T00:00:01", "success"))
        conn.commit()
    act = mo.optimize_list()["actions"][0]
    assert act["applied"] == {"plan_id": plan["id"], "at": "2026-12-09T00:00:01"}


@pytest.mark.parametrize("bad", [[], ["1"], [True]])
def test_create_validates_ids(bad):
    with pytest.raises(InvalidParams):
        mo.optimize_create(bad)
