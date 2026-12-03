"""Análise completa (Etapa 3A): orquestrador, achados, gravação e métodos RPC. Somente leitura."""

from __future__ import annotations

import threading
import time
from contextlib import closing

import pytest

from wop_engine.analyzers import findings as F
from wop_engine.analyzers.full_scan import FullScan, Step, StepPartial, StepResult
from wop_engine.core import db, errors
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_scan as m


class MemStore:
    def __init__(self):
        self.steps, self.findings, self.finished = {}, [], None

    def begin(self, options, steps):
        self.options = options
        return 1

    def step(self, scan_id, step_id, status, duration_ms, error, summary):
        self.steps[step_id] = (status, error, summary)

    def add_findings(self, scan_id, findings):
        self.findings += findings

    def finish(self, scan_id, status, system, summary, errors):
        self.finished = (status, system, summary, errors)


def fnd(kind="opportunity"):
    return F.finding("startup", "startup_item", "x", title="t", detail="d", kind=kind, classification="c",
                     risk="low", confidence="high", evidence=["e"], screen="startup")


def run(steps, store=None):
    store = store or MemStore()
    scan = FullScan(steps, store, {"include_storage": False})
    scan.start()
    scan.join(10)
    return scan, store


# --------------------------------------------------------------------------- orquestrador

def test_failed_step_does_not_stop_the_others():
    def boom(ctx):
        raise OSError("WMI indisponível")

    scan, store = run([
        Step("a", "A", lambda ctx: StepResult(summary={"n": 1}, findings=[fnd()])),
        Step("b", "B", boom),
        Step("c", "C", lambda ctx: StepResult(findings=[fnd("attention")], system={"os": "Windows"})),
    ])
    assert scan.state == "partial"
    assert [s["status"] for s in scan.status()["steps"]] == ["completed", "failed", "completed"]
    assert store.steps["b"][1] == "OSError: WMI indisponível"
    status, system, summary, errs = store.finished
    assert status == "partial" and system == {"os": "Windows"}
    assert summary["findings"] == 2 and summary["findings_by_kind"] == {"opportunity": 1, "attention": 1}
    assert errs == [{"step": "b", "error": "OSError: WMI indisponível"}]
    assert len(store.findings) == 2


def test_partial_step_keeps_its_result():
    def partial(ctx):
        raise StepPartial("2 seções indisponíveis", StepResult(summary={"ok": 3}, findings=[fnd()]))

    scan, store = run([Step("a", "A", partial)])
    assert scan.state == "partial" and store.steps["a"] == ("partial", "2 seções indisponíveis", {"ok": 3})
    assert len(store.findings) == 1


def test_all_failed_is_failed_and_all_ok_is_completed():
    assert run([Step("a", "A", lambda c: 1 / 0)])[0].state == "failed"
    assert run([Step("a", "A", lambda c: StepResult())])[0].state == "completed"


def test_cancel_skips_remaining_steps():
    gate = threading.Event()

    def slow(ctx):
        gate.wait(5)
        return StepResult()

    store = MemStore()
    scan = FullScan([Step("a", "A", slow), Step("b", "B", lambda c: StepResult()), Step("c", "C", lambda c: StepResult())],
                    store, {})
    scan.start()
    for _ in range(100):
        if scan.status()["steps"][0]["status"] == "running":
            break
        time.sleep(0.01)
    scan.cancel()
    gate.set()
    scan.join(5)
    assert scan.state == "cancelled"
    assert [s["status"] for s in scan.status()["steps"]] == ["completed", "skipped", "skipped"]
    assert store.finished[0] == "cancelled"


def test_progress_detail_is_visible_while_running():
    gate = threading.Event()

    def step(ctx):
        ctx.progress("3 arquivos em verificação…")
        gate.wait(5)
        return StepResult()

    scan = FullScan([Step("a", "A", step)], MemStore(), {})
    scan.start()
    for _ in range(100):
        if scan.status()["steps"][0]["detail"]:
            break
        time.sleep(0.01)
    assert scan.status()["steps"][0]["detail"] == "3 arquivos em verificação…"
    gate.set()
    scan.join(5)
    assert scan.status()["steps"][0]["detail"] is None


# --------------------------------------------------------------------------- achados

def test_system_findings_low_space():
    gb = 1024**3
    out = F.system_findings([
        {"mountpoint": "C:\\", "total_bytes": 500 * gb, "free_bytes": 20 * gb},   # 4%: atenção
        {"mountpoint": "D:\\", "total_bytes": 40 * gb, "free_bytes": 4.5 * gb},   # 11%, mas < 5 GB: atenção
        {"mountpoint": "E:\\", "total_bytes": 500 * gb, "free_bytes": 100 * gb},  # ok
    ])
    assert [f["target_id"] for f in out] == ["C:\\", "D:\\"] and out[0]["data"]["kind"] == "attention"


def proc(**kw):
    base = {"name": "app.exe", "pid": 10, "exe": "c:\\app.exe", "flags": [], "category_label": "Terceiros",
            "risk": "moderate", "confidence": "high", "evidence": ["Usando 40% da CPU total."], "cpu_percent": 40.0,
            "memory_bytes": 1}
    return {**base, **kw}


def test_process_findings():
    out = F.process_findings({"processes": [
        proc(flags=["unexpected_location"]), proc(name="b.exe", flags=["high_usage"]),
        proc(name="eu.exe", flags=["high_usage", "self"]), proc(name="ok.exe"),
    ]})
    assert [(f["target_id"], f["data"]["kind"]) for f in out] == [("app.exe:10", "attention"), ("b.exe:10", "info")]
    assert "não significa que o processo seja desnecessário" in out[1]["data"]["detail"]


def st_item(**kw):
    base = {"id": "r1", "name": "App", "flags": [], "category": "app", "category_label": "Aplicativo", "risk": "low",
            "confidence": "high", "evidence": [], "source_label": "Registro (Run)", "command": "x",
            "status": {"state": "enabled"}, "change": {"allowed": True}}
    return {**base, **kw}


def test_startup_findings():
    out = F.startup_findings({"items": [
        st_item(id="a"),                                                   # ativo: oportunidade
        st_item(id="b", status={"state": "disabled"}),                     # já desativado: nada
        st_item(id="c", category="orphan", status={"state": "disabled"}),  # órfão: oportunidade
        st_item(id="d", category="security", change={"allowed": False}),  # protegido: nada
        st_item(id="e", flags=["signature_problem"]),                      # atenção
    ]})
    assert [(f["target_id"], f["data"]["kind"]) for f in out] == [("a", "opportunity"), ("c", "opportunity"), ("e", "attention")]


def svc(**kw):
    base = {"name": "S", "display_name": "S", "flags": [], "class": "third_party", "class_label": "De terceiros",
            "confidence": "high", "evidence": [], "state": "running", "start_type": "auto"}
    return {**base, **kw}


def test_service_findings():
    out = F.service_findings({"items": [
        svc(name="ok"), svc(name="miss", flags=["missing_file"], **{"class": "unknown"}),
        svc(name="unk", **{"class": "unknown"}), svc(name="fake", flags=["unexpected_location"], **{"class": "unknown"}),
        svc(name="ess", **{"class": "essential"}),
    ]})
    assert [(f["target_id"], f["data"]["kind"]) for f in out] == [("miss", "opportunity"), ("unk", "attention"), ("fake", "attention")]


def test_storage_findings_only_big_files_and_never_suggest_deleting():
    gb = 1024**3
    out = F.storage_findings({"summary": {"large_files": [
        {"path": "C:\\a.vhdx", "name": "a.vhdx", "bytes": 30 * gb, "type_label": "Discos virtuais"},
        {"path": "C:\\b.mp4", "name": "b.mp4", "bytes": 200 * 1024**2, "type_label": "Vídeos"},
    ]}})
    assert [f["target_id"] for f in out] == ["C:\\a.vhdx"]
    assert out[0]["data"]["kind"] == "info" and "não indica que o arquivo seja dispensável" in out[0]["data"]["detail"]


def test_finding_normalizes_risk_and_confidence():
    f = F.finding("m", "t", "i", title="", detail="", kind="info", classification="", risk="???", confidence="?",
                  evidence=[], screen="x")
    assert f["risk"] == "unknown" and f["confidence"] == "low"


# --------------------------------------------------------------------------- banco + RPC

def fake_steps(include_storage):
    return [
        Step("system", "Sistema", lambda c: StepResult(system={"os": "Windows 11"}, findings=[fnd("attention")])),
        Step("broken", "Quebrada", lambda c: 1 / 0),
        Step("findings", "Consolidação", lambda c: StepResult(summary={"by_module": {"startup": 1}}, findings=[fnd()])),
    ]


@pytest.fixture
def fake_rpc(monkeypatch):
    monkeypatch.setattr(m, "build_steps", fake_steps)
    monkeypatch.setattr(m, "_current", None)


def wait():
    for _ in range(200):
        if m.status()["state"] != "running":
            return m.status()
        time.sleep(0.02)
    raise AssertionError("análise não terminou")


def test_rpc_full_cycle_persists_scan_steps_and_findings(fake_rpc):
    assert m.status() == {"state": "none"}
    started = m.start()
    assert started["options"] == {"include_storage": False}
    st = wait()
    assert st["state"] == "partial"
    g = m.get(st["scan_id"])
    assert g["status"] == "partial" and g["system"] == {"os": "Windows 11"}
    assert [(s["id"], s["status"]) for s in g["steps"]] == [("system", "completed"), ("broken", "failed"), ("findings", "completed")]
    assert "ZeroDivisionError" in g["steps"][1]["error"]
    assert [f["kind"] for f in g["findings"]] == ["attention", "opportunity"]
    assert g["findings"][0]["title"] == "t" and g["findings"][0]["evidence"] == ["e"]
    assert m.list_scans()["scans"][0]["summary"]["findings"] == 2


def test_rpc_keeps_last_20_scans_with_cascade(fake_rpc, monkeypatch):
    monkeypatch.setattr(m, "KEEP_SCANS", 2)
    for _ in range(3):
        m.start()
        wait()
    assert len(m.list_scans()["scans"]) == 2
    with closing(db.open_database()) as conn:
        assert conn.execute("SELECT COUNT(*) AS c FROM findings WHERE scan_id NOT IN (SELECT id FROM scans)").fetchone()["c"] == 0
        assert conn.execute("SELECT COUNT(*) AS c FROM scan_modules WHERE scan_id NOT IN (SELECT id FROM scans)").fetchone()["c"] == 0


def test_rpc_one_scan_at_a_time_and_cancel(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(m, "_current", None)
    monkeypatch.setattr(m, "build_steps", lambda inc: [Step("a", "A", lambda c: (gate.wait(5), StepResult())[1]),
                                                       Step("b", "B", lambda c: StepResult())])
    m.start()
    resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "scan.start", "params": {}})
    assert resp["error"]["code"] == errors.INVALID_PARAMS
    assert m.cancel() == {"cancelling": True}
    gate.set()
    assert wait()["state"] == "cancelled"
    assert m.cancel() == {"cancelling": False}


def test_rpc_param_validation():
    for params, code in (({"include_storage": "sim"}, errors.INVALID_PARAMS),):
        assert dispatch({"jsonrpc": "2.0", "id": 1, "method": "scan.start", "params": params})["error"]["code"] == code
    assert dispatch({"jsonrpc": "2.0", "id": 2, "method": "scan.get", "params": {"scan_id": 999}})["error"]["code"] == errors.INVALID_PARAMS


def test_real_steps_list_includes_storage_only_when_asked():
    assert "storage" not in [s.id for s in m.build_steps(False)]
    ids = [s.id for s in m.build_steps(True)]
    assert ids.index("storage") < ids.index("findings") < ids.index("recommendations") and ids[-1] == "recommendations"
