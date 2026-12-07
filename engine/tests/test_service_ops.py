"""Etapa 4D-1: operações em serviços. O Gerenciador de Serviços é falso: nenhum serviço real muda.

A execução roda "como administrador" (is_admin falso → verdadeiro) para testar só as regras dos serviços;
o caminho do UAC é coberto em test_elevation.py.
"""

from __future__ import annotations

import pytest

from wop_engine.authorization import plans
from wop_engine.collectors import services as col
from wop_engine.executor import base, runner, service_ops

KIND_OF = {"auto": 2, "auto_delayed": 2, "manual": 3, "disabled": 4}


class FakeWorld:
    def __init__(self):
        self.svcs = {
            "OptSvc": dict(cls="optional", start="manual", state="running", deps=[], dependents=[]),
            "ThirdSvc": dict(cls="third_party", start="auto", state="running", deps=[], dependents=[]),
            "HwSvc": dict(cls="third_party", start="auto", state="running", deps=[], dependents=[], flags=["hardware"]),
            "CoreSvc": dict(cls="essential", start="auto", state="running", deps=[], dependents=[]),
            "ImpSvc": dict(cls="important", start="manual", state="stopped", deps=[], dependents=[]),
            "UnkSvc": dict(cls="unknown", start="auto", state="stopped", deps=[], dependents=[]),
            "OrphanSvc": dict(cls="unknown", start="auto", state="stopped", deps=[], dependents=[], flags=["missing_file"]),
            "ParentSvc": dict(cls="third_party", start="auto", state="running", deps=[], dependents=["ChildSvc"]),
            "ChildSvc": dict(cls="third_party", start="manual", state="running", deps=["ParentSvc"], dependents=[]),
            "NeedsSvc": dict(cls="optional", start="manual", state="stopped", deps=["ImpSvc"], dependents=[]),
            "UserSvc_1a2b": dict(cls="optional", start="manual", state="running", deps=[], dependents=[], per_user=True),
            # assinatura não confirmada: classificação cairia em "de terceiros", mas a base conhece o serviço
            "WinDefend": dict(cls="third_party", start="auto", state="running", deps=[], dependents=[]),
            "PendSvc": dict(cls="third_party", start="manual", state="stopped", deps=[], dependents=[], provisional=True),
        }
        self.calls = []

    def find(self, name):
        states = {n.lower(): s["state"] for n, s in self.svcs.items()}
        key = next((n for n in self.svcs if n.lower() == name.lower()), None)
        if key is None:
            return None, states
        s = self.svcs[key]
        item = {"name": key, "display_name": f"Serviço {key}", "state": s["state"], "state_label": col.STATE_LABELS[s["state"]],
                "start_type": s["start"], "binpath": f"C:\\x\\{key}.exe", "file": None, "file_exists": False,
                "dependencies": [{"name": d, "kind": "service", "exists": True} for d in s["deps"]],
                "dependents": s["dependents"], "per_user": s.get("per_user", False), "config_denied": False}
        return item, states

    def analyze(self, svc, states):
        s = self.svcs[svc["name"]]
        return {**svc, "class": s["cls"], "class_label": s["cls"], "flags": s.get("flags", []), "recommendation": "rec",
                "provisional": s.get("provisional", False), "template": None}

    # SCM falso
    def set_start(self, name, kind):
        self.calls.append(("set_start", name, kind))
        self.svcs[name]["start"] = kind

    def stop(self, name):
        self.calls.append(("stop", name))
        self.svcs[name]["state"] = "stopped"

    def start(self, name):
        self.calls.append(("start", name))
        self.svcs[name]["state"] = "running"


@pytest.fixture
def w(monkeypatch):
    world = FakeWorld()
    originals = {t: base.get(t) for t in ("service.set_start_type", "service.stop", "service.start")}
    for t in originals:
        base.unregister(t)
    ops = [service_ops.ServiceOp(a, finder=world.find, scm=world, analyze=world.analyze) for a in ("set_start_type", "stop", "start")]
    for op in ops:
        base.register(op)
    monkeypatch.setattr(plans, "is_admin", lambda: True)
    yield world
    for op in ops:
        base.unregister(op.type)
    for op in originals.values():
        if op is not None:
            base.register(op)


def item(action, name, **extra):
    return {"type": f"service.{action}", "target": {"name": name, **extra}}


def run(items, phrases=None):
    r = plans.create(items, source="services")
    p = r["plan"]
    assert p, r["rejected"]
    tok = plans.authorize(p["id"], p["content_hash"], phrases)["token"]
    runner.execute(p["id"], tok, background=False)
    return runner.status(p["id"])


def rejected(items):
    r = plans.create(items, source="services")
    assert r["plan"] is None
    return [x["reason"] for x in r["rejected"]]


def test_disable_running_service_also_stops_and_revert_restores_both(w):
    st = run([item("set_start_type", "OptSvc", start_type="disabled")])
    it = st["items"][0]
    assert it["requires_admin"] and it["risk"] == "moderate"
    assert "PARADO agora" in it["display"]["what"] and "não inicia" in it["display"]["what"]
    assert "warning" not in it["display"]  # reversível: não aparece como "não pode ser desfeito"
    assert it["operation"]["result"] == "success"
    assert w.calls == [("set_start", "OptSvc", "disabled"), ("stop", "OptSvc")]
    runner.revert(it["operation"]["id"])
    assert w.svcs["OptSvc"]["start"] == "manual" and w.svcs["OptSvc"]["state"] == "running"


def test_set_manual_keeps_running(w):
    op = run([item("set_start_type", "ThirdSvc", start_type="manual")])["items"][0]["operation"]
    assert op["result"] == "success" and w.calls == [("set_start", "ThirdSvc", "manual")] and w.svcs["ThirdSvc"]["state"] == "running"


def test_raising_start_type_is_low_risk(w):
    p = plans.create([item("set_start_type", "OptSvc", start_type="auto_delayed")], source="services")["plan"]
    assert p["items"][0]["risk"] == "low"


def test_hardware_vendor_service_needs_typed_name(w):
    p = plans.create([item("stop", "HwSvc")], source="services")["plan"]
    i = p["items"][0]
    assert i["risk"] == "high" and i["confirm_phrase"] == "Serviço HwSvc"
    with pytest.raises(plans.AuthorizationError):
        plans.authorize(p["id"], p["content_hash"])


def test_blocked_classes_and_invalid_targets(w):
    reasons = rejected([
        item("stop", "CoreSvc"), item("start", "ImpSvc"), item("set_start_type", "UnkSvc", start_type="manual"),
        item("stop", "UserSvc_1a2b"), item("set_start_type", "OptSvc", start_type="boot"),
        item("set_start_type", "OptSvc", start_type="manual"), item("stop", "Inexistente"),
    ])
    assert "Essencial" in reasons[0]
    assert "Importante" in reasons[1]
    assert "investigue" in reasons[2]
    assert "por usuário" in reasons[3]
    assert "inválido" in reasons[4]
    assert reasons[5] == "Já está como Manual."
    assert "não existe" in reasons[6]
    assert w.calls == []


def test_security_services_known_by_the_base_are_never_offered(w):
    """Microsoft Defender sem assinatura confirmada (ex.: PowerShell bloqueado) não pode virar 'de terceiros' alterável."""
    reasons = rejected([item("stop", "WinDefend"), item("set_start_type", "WinDefend", start_type="disabled"),
                        item("set_start_type", "PendSvc", start_type="disabled")])
    assert all("Antivírus Microsoft Defender" in r and "protegido" in r for r in reasons[:2])
    assert "em verificação" in reasons[2]
    assert w.calls == []


def test_every_security_service_in_the_base_is_blocked():
    from wop_engine.knowledge import catalog

    kb = catalog.windows_services()
    for name in ("windefend", "mdcoresvc", "wdnissvc", "mpssvc", "securityhealthservice", "wscsvc", "sense"):
        assert kb[name]["class"] in ("essential", "important")
        a = {"name": name, "template": None, "class": "third_party", "flags": [], "provisional": False}
        assert "protegido" in service_ops._allowed(a)


def test_orphan_unknown_service_can_be_disabled(w):
    op = run([item("set_start_type", "OrphanSvc", start_type="disabled")])["items"][0]
    assert op["risk"] == "low" and op["operation"]["result"] == "success"


def test_stop_refused_with_running_dependents(w):
    reasons = rejected([item("stop", "ParentSvc"), item("set_start_type", "ParentSvc", start_type="disabled")])
    assert all("ChildSvc" in r for r in reasons)
    # sem parar agora (manual), pode
    assert run([item("set_start_type", "ParentSvc", start_type="manual")])["items"][0]["operation"]["result"] == "success"


def test_start_refused_with_stopped_dependency_or_disabled(w):
    reasons = rejected([item("start", "NeedsSvc"), item("start", "OptSvc")])
    assert "ImpSvc" in reasons[0] and "sem sua autorização" in reasons[0]
    assert reasons[1] == "O serviço não está parado."
    w.svcs["OrphanSvc"]["start"] = "disabled"
    assert "mude o tipo" in rejected([item("start", "OrphanSvc")])[0]


def test_changed_after_review_is_skipped(w):
    p = plans.create([item("stop", "ThirdSvc")], source="services")["plan"]
    w.svcs["ChildSvc"]["deps"] = ["ThirdSvc"]
    w.svcs["ThirdSvc"]["dependents"] = ["ChildSvc"]  # agora alguém depende dele
    tok = plans.authorize(p["id"], p["content_hash"])["token"]
    runner.execute(p["id"], tok, background=False)
    op = runner.status(p["id"])["items"][0]["operation"]
    assert op["result"] == "skipped_blocked" and "ChildSvc" in op["error"] and w.calls == []


def test_revert_blocked_if_changed_later(w):
    op = run([item("set_start_type", "ThirdSvc", start_type="manual")])["items"][0]["operation"]
    w.svcs["ThirdSvc"]["start"] = "disabled"  # outra ferramenta mudou depois
    with pytest.raises(runner.RevertError, match="alterado depois"):
        runner.revert(op["id"])
    assert w.svcs["ThirdSvc"]["start"] == "disabled"


def test_scm_failure_reports_failed(w, monkeypatch):
    def boom(name):
        raise RuntimeError("O serviço não respondeu em 30 s.")

    monkeypatch.setattr(w, "stop", boom)
    op = run([item("stop", "ThirdSvc")])["items"][0]["operation"]
    assert op["result"] == "failed" and "não respondeu" in op["error"]


def test_recent_operations_for_restore(w):
    from wop_engine.rpc import dispatch

    op = run([item("set_start_type", "ThirdSvc", start_type="manual")])["items"][0]["operation"]
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "operation.recent", "params": {"type_prefix": "service."}})["result"]
    rec = r["operations"][0]
    assert rec["operation_id"] == op["id"] and rec["target"]["name"] == "ThirdSvc" and rec["original"]["start_type"] == "auto"
    runner.revert(op["id"])
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "operation.recent", "params": {"type_prefix": "service."}})["result"]
    assert r["operations"] == []


def test_app_registers_service_types():
    service_ops.register_all()
    assert {"service.set_start_type", "service.stop", "service.start"} <= set(base.registered())
