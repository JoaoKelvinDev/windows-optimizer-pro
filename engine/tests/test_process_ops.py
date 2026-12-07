"""Etapa 4E: fechar e encerrar processos.

Regras com processos falsos; dois testes com processos REAIS criados pelo próprio teste (um Python
sem janela para encerrar à força e um com janela Tk para fechar normalmente). Nenhum processo do
usuário é tocado.
"""

from __future__ import annotations

import subprocess
import sys
import time

import psutil
import pytest

from wop_engine.authorization import plans
from wop_engine.executor import base, process_ops, runner

CT = 1_700_000_000.123
# O python.exe de um venv no Windows é um redirecionador que abre o interpretador real como FILHO (outro PID):
# os processos de teste usam o interpretador base, para o PID ser o do processo de verdade.
PY = getattr(sys, "_base_executable", sys.executable)


class World:
    def __init__(self):
        self.procs = {
            100: dict(name="editor.exe", exe=r"C:\apps\editor.exe", window=True, owner="current_user", allowed=True),
            101: dict(name="sync.exe", exe=r"C:\apps\sync.exe", window=False, owner="current_user", allowed=True),
            102: dict(name="vendor.exe", exe=r"C:\apps\vendor.exe", window=True, owner="current_user", allowed=True, company="NVIDIA Corporation"),
            103: dict(name="svchost.exe", exe=r"C:\Windows\System32\svchost.exe", window=False, owner="system", allowed=False,
                      reason="Hospeda serviço(s) do Windows: para parar, use a tela Serviços."),
            104: dict(name="other.exe", exe=r"C:\apps\other.exe", window=True, owner="other_user", allowed=True),
        }
        self.alive = set(self.procs)
        self.closed, self.killed = [], []
        self.refuse_close = set()

    # coletor/analisador falsos
    def find(self, pid):
        p = self.procs.get(pid)
        if p is None or pid not in self.alive:
            return None
        return {"pid": pid, "name": p["name"], "exe": p["exe"], "create_time": CT, "has_window": p["window"],
                "owner": {"category": p["owner"], "label": p["owner"]}, "services": []}

    def analyze(self, proc):
        p = self.procs[proc["pid"]]
        return {"termination": {"allowed": p["allowed"], "reason": p.get("reason", "ok")}, "category_label": "App",
                "company": p.get("company"), "signature": {"signer": p.get("company")}}

    # Windows falso
    def window_handles(self, pid):
        return [pid * 10] if self.procs[pid]["window"] and pid in self.alive else []

    def post_close(self, hwnd):
        pid = hwnd // 10
        self.closed.append(pid)
        if pid not in self.refuse_close:
            self.alive.discard(pid)

    def is_alive(self, pid, ctime):
        return pid in self.alive

    def terminate(self, pid, ctime):
        self.killed.append(pid)
        self.alive.discard(pid)

    def launch_info(self, pid):
        return {"cmdline": [self.procs[pid]["exe"], "--x"], "cwd": r"C:\apps"}


class WinAdapter:
    def __init__(self, w):
        self.w = w
        self.window_handles, self.post_close, self.terminate, self.launch_info = w.window_handles, w.post_close, w.terminate, w.launch_info

    def alive(self, pid, ctime):
        return self.w.is_alive(pid, ctime)


@pytest.fixture
def w(monkeypatch):
    world = World()
    originals = {t: base.get(t) for t in ("process.close", "process.terminate")}
    for t in originals:
        base.unregister(t)
    ops = [process_ops.ProcessOp(a, finder=world.find, win=WinAdapter(world), analyze=world.analyze, sleep=lambda s: None)
           for a in ("close", "terminate")]
    for op in ops:
        base.register(op)
    monkeypatch.setattr(plans, "is_admin", lambda: True)
    monkeypatch.setattr(process_ops, "CLOSE_WAIT_S", 0.05)
    monkeypatch.setattr(process_ops, "TERMINATE_WAIT_S", 0.05)
    yield world
    for op in ops:
        base.unregister(op.type)
    for op in originals.values():
        if op is not None:
            base.register(op)


def item(action, pid, **over):
    p = World().procs.get(pid, {})
    return {"type": f"process.{action}", "target": {"pid": pid, "create_time": CT, "exe": p.get("exe"), "name": p.get("name"), **over}}


def run(items, phrases=None):
    r = plans.create(items, source="processes")
    p = r["plan"]
    assert p, r["rejected"]
    tok = plans.authorize(p["id"], p["content_hash"], phrases)["token"]
    runner.execute(p["id"], tok, background=False)
    return runner.status(p["id"])


def rejected(items):
    r = plans.create(items, source="processes")
    assert r["plan"] is None
    return [x["reason"] for x in r["rejected"]]


def test_close_asks_the_window_and_keeps_launch_info(w):
    st = run([item("close", 100)])
    it = st["items"][0]
    assert it["risk"] == "low" and not it["requires_admin"] and "X da janela" in it["display"]["what"]
    assert "warning" not in it["display"] and "Não pode ser desfeito" in it["display"]["reversal"]
    assert it["operation"]["result"] == "success" and w.closed == [100] and w.killed == []


def test_close_that_does_not_finish_is_never_forced(w):
    w.refuse_close.add(100)
    op = run([item("close", 100)])["items"][0]["operation"]
    assert op["result"] == "failed" and "Nada foi forçado" in op["error"] and w.killed == [] and 100 in w.alive


def test_terminate_is_a_separate_confirmation_with_warning(w):
    st = run([item("terminate", 101)])
    it = st["items"][0]
    assert it["risk"] == "moderate" and "dados não salvos" in it["display"]["warning"]
    assert it["operation"]["result"] == "success" and w.killed == [101]


def test_hardware_vendor_needs_typed_name(w):
    p = plans.create([item("terminate", 102)], source="processes")["plan"]
    assert p["items"][0]["risk"] == "high" and p["items"][0]["confirm_phrase"] == "vendor.exe"
    with pytest.raises(plans.AuthorizationError):
        plans.authorize(p["id"], p["content_hash"])


def test_rejections(w):
    reasons = rejected([
        item("terminate", 103),                       # hospeda serviço
        item("close", 101),                           # sem janela
        item("close", 100, create_time=CT + 5),       # PID reaproveitado
        item("terminate", 100, exe=r"C:\outro.exe"),  # executável diferente
        item("terminate", 4), item("terminate", 999), {"type": "process.terminate", "target": {"pid": True, "create_time": CT}},
    ])
    assert "Serviços" in reasons[0]
    assert "Não tem janela" in reasons[1]
    assert all("não existe" in r for r in (reasons[2], reasons[4], reasons[5], reasons[6]))
    assert "não confere" in reasons[3]
    assert w.closed == [] and w.killed == []


def test_other_user_process_requires_admin(w):
    p = plans.create([item("close", 104)], source="processes")["plan"]
    assert p["items"][0]["requires_admin"]


def test_process_gone_or_reused_after_review_is_skipped(w):
    p = plans.create([item("terminate", 101)], source="processes")["plan"]
    w.alive.discard(101)
    tok = plans.authorize(p["id"], p["content_hash"])["token"]
    runner.execute(p["id"], tok, background=False)
    assert runner.status(p["id"])["items"][0]["operation"]["result"] == "skipped_changed" and w.killed == []


def test_not_reversible(w):
    op = run([item("terminate", 101)])["items"][0]["operation"]
    with pytest.raises(runner.RevertError, match="não pode ser desfeita"):
        runner.revert(op["id"])


def test_app_registers_process_types():
    process_ops.register_all()
    assert {"process.close", "process.terminate"} <= set(base.registered())


# --------------------------------------------------------------------------- processos reais do teste


def _real_op(action, proc_info, monkeypatch):
    def find(pid):
        return proc_info if pid == proc_info["pid"] else None

    def analyze(_):
        return {"termination": {"allowed": True, "reason": "ok"}, "category_label": "Teste", "company": None, "signature": {}}

    op = process_ops.ProcessOp(action, finder=find, analyze=analyze)
    base.unregister(op.type)
    base.register(op)
    monkeypatch.setattr(plans, "is_admin", lambda: False)
    return op


def _info(proc, window):
    p = psutil.Process(proc.pid)
    return {"pid": proc.pid, "name": p.name(), "exe": p.exe(), "create_time": p.create_time(), "has_window": window,
            "owner": {"category": "current_user", "label": "Você"}, "services": []}


def test_real_terminate_of_a_test_process(monkeypatch):
    proc = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"], creationflags=0x08000000)
    try:
        info = _info(proc, False)
        op = _real_op("terminate", info, monkeypatch)
        try:
            st = run([{"type": "process.terminate", "target": {k: info[k] for k in ("pid", "create_time", "exe", "name")}}])
            assert st["items"][0]["operation"]["result"] == "success"
            assert proc.wait(5) is not None
        finally:
            base.unregister(op.type)
    finally:
        if proc.poll() is None:
            proc.kill()


def test_real_close_of_a_test_window(monkeypatch):
    pytest.importorskip("tkinter")
    code = "import tkinter as t; r=t.Tk(); r.title('WOPTest_4E'); r.mainloop()"
    proc = subprocess.Popen([PY, "-c", code])
    try:
        win = process_ops.Win()
        for _ in range(50):
            if win.window_handles(proc.pid):
                break
            time.sleep(0.1)
        else:
            pytest.skip("a janela de teste não apareceu")
        info = _info(proc, True)
        op = _real_op("close", info, monkeypatch)
        try:
            st = run([{"type": "process.close", "target": {k: info[k] for k in ("pid", "create_time", "exe", "name")}}])
            assert st["items"][0]["operation"]["result"] == "success", st["items"][0]["operation"]
            assert proc.wait(5) == 0  # fechou normalmente, não foi morto
        finally:
            base.unregister(op.type)
    finally:
        if proc.poll() is None:
            proc.kill()
