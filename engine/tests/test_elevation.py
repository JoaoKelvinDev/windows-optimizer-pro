"""Etapa 4D-1: processo elevado com código de uso único.

O UAC é simulado: o "lançador" roda worker.main numa thread marcada como administrador. Nada real
é elevado e os tipos de operação são só de teste (valores num dicionário).
"""

from __future__ import annotations

import threading
import time
from contextlib import closing
from datetime import timedelta

import pytest

from wop_engine.__main__ import main as cli_main
from wop_engine.authorization import plans
from wop_engine.core import db
from wop_engine.executor import base, elevation, runner, worker
from wop_engine.executor.base import Inspection

STORE: dict[str, int] = {}
_local = threading.local()


def is_admin_here() -> bool:
    return getattr(_local, "admin", False)


class ValueOp:
    """Muda STORE[name] de 1 para 0. `admin` define se exige administrador."""

    backup_kind = "other"
    reversible = True

    def __init__(self, type_, admin, slow=0.0):
        self.type, self.label, self.admin, self.slow = type_, type_, admin, slow

    def inspect(self, target):
        v = STORE.get(target["name"])
        if v is None:
            return Inspection(None, "low", self.admin, {"name": target["name"]})
        if v == 0:
            return Inspection(None, "low", self.admin, {"name": target["name"]}, blocked_reason="Já está em 0.")
        return Inspection({"name": target["name"], "v": v}, "low", self.admin, {"name": target["name"]})

    def backup(self, target):
        return {"v": STORE[target["name"]]}

    def execute(self, target, ctx):
        if self.slow:
            time.sleep(self.slow)
        if self.admin and not is_admin_here():
            raise PermissionError("acesso negado (não elevado)")
        STORE[target["name"]] = 0
        return {"v": 0}

    def current_state(self, target):
        return {"v": STORE.get(target["name"])}

    def revert(self, target, original, ctx):
        if self.admin and not is_admin_here():
            raise PermissionError("acesso negado (não elevado)")
        STORE[target["name"]] = original["v"]
        return {"v": original["v"]}


class Launcher:
    """Simula o UAC: aceita (roda o processo elevado numa thread de administrador) ou recusa."""

    def __init__(self, accept=True, before=None):
        self.accept, self.before, self.calls = accept, before, []

    def __call__(self, kind, ref, token):
        self.calls.append((kind, ref, token))
        if not self.accept:
            return None
        out = {}

        def run():
            _local.admin = True
            if self.before:
                self.before()
            out["code"] = worker.main(kind, ref, token)

        t = threading.Thread(target=run)
        t.start()

        def wait(s):
            t.join(s)
            return not t.is_alive()

        return elevation.Process(wait, lambda: out.get("code"))


@pytest.fixture
def env(monkeypatch):
    STORE.clear()
    STORE.update({"comum": 1, "adm1": 1, "adm2": 1})
    ops = [ValueOp("test.user", False), ValueOp("test.admin", True), ValueOp("test.admin_slow", True, slow=0.3)]
    for op in ops:
        base.register(op)
    monkeypatch.setattr(plans, "is_admin", is_admin_here)
    monkeypatch.setattr(base, "is_admin", is_admin_here)
    monkeypatch.setattr(worker, "_register_types", lambda: None)
    yield
    for op in ops:
        base.unregister(op.type)


def authorized(items):
    p = plans.create(items, source="test")["plan"]
    tok = plans.authorize(p["id"], p["content_hash"])["token"]
    return p, tok


def results(pid):
    return [i["operation"]["result"] for i in runner.status(pid)["items"]]


def test_mixed_plan_regular_here_admin_in_elevated_process(env, monkeypatch):
    launch = Launcher()
    monkeypatch.setattr(runner, "launcher", launch)
    p, tok = authorized([{"type": "test.admin", "target": {"name": "adm1"}}, {"type": "test.user", "target": {"name": "comum"}}])
    assert p["requires_admin"] == 1
    runner.execute(p["id"], tok, background=False)
    assert results(p["id"]) == ["success", "success"] and STORE == {"comum": 0, "adm1": 0, "adm2": 1}
    assert len(launch.calls) == 1 and launch.calls[0][:2] == ("plan", p["id"])
    assert runner.status(p["id"])["status"] == "done"


def test_uac_denied_skips_only_admin_items(env, monkeypatch):
    monkeypatch.setattr(runner, "launcher", Launcher(accept=False))
    p, tok = authorized([{"type": "test.user", "target": {"name": "comum"}}, {"type": "test.admin", "target": {"name": "adm1"}}])
    runner.execute(p["id"], tok, background=False)
    st = runner.status(p["id"])
    assert results(p["id"]) == ["success", "skipped_blocked"] and "UAC" in st["items"][1]["operation"]["error"]
    assert st["status"] == "partial" and STORE["adm1"] == 1


def test_no_admin_items_never_asks_uac(env, monkeypatch):
    launch = Launcher()
    monkeypatch.setattr(runner, "launcher", launch)
    p, tok = authorized([{"type": "test.user", "target": {"name": "comum"}}])
    runner.execute(p["id"], tok, background=False)
    assert launch.calls == [] and results(p["id"]) == ["success"]


def test_token_is_single_use_scoped_and_expires(env):
    with closing(db.open_database()) as conn:
        tok, _ = elevation.issue(conn, "plan", 7)
        with pytest.raises(elevation.ElevationError, match="desconhecido"):
            elevation.consume(conn, tok, "revert", 7)
        with pytest.raises(elevation.ElevationError, match="desconhecido"):
            elevation.consume(conn, tok, "plan", 8)
        elevation.consume(conn, tok, "plan", 7)
        with pytest.raises(elevation.ElevationError, match="já utilizado"):
            elevation.consume(conn, tok, "plan", 7)
        tok2, _ = elevation.issue(conn, "plan", 9)
        real = elevation.now
        elevation.now = lambda: real() + timedelta(minutes=11)
        try:
            with pytest.raises(elevation.ElevationError, match="expirado"):
                elevation.consume(conn, tok2, "plan", 9)
        finally:
            elevation.now = real
        assert all(r["token_hash"] != tok for r in conn.execute("SELECT token_hash FROM elevation_tokens"))  # só o hash


def test_worker_refuses_without_elevation_or_valid_token(env):
    with closing(db.open_database()) as conn:
        tok, _ = elevation.issue(conn, "plan", 1)
    assert worker.main("plan", 1, tok) == worker.EXIT_NOT_ELEVATED  # esta thread não é "administrador"
    _local.admin = True
    try:
        assert worker.main("plan", 1, "0" * 64) == worker.EXIT_BAD_TOKEN
    finally:
        _local.admin = False


def test_worker_only_runs_the_executing_plan_and_checks_integrity(env, monkeypatch):
    def tamper():
        with closing(db.open_database()) as conn:
            conn.execute("UPDATE plan_items SET display_json = '{\"name\":\"outro\"}' WHERE operation_type = 'test.admin'")
            conn.commit()

    monkeypatch.setattr(runner, "launcher", Launcher(before=tamper))
    p, tok = authorized([{"type": "test.admin", "target": {"name": "adm1"}}])
    runner.execute(p["id"], tok, background=False)
    op = runner.status(p["id"])["items"][0]["operation"]
    assert op["result"] == "failed" and "não confere" in op["error"] and STORE["adm1"] == 1


def test_target_changed_is_rechecked_inside_elevated_process(env, monkeypatch):
    monkeypatch.setattr(runner, "launcher", Launcher(before=lambda: STORE.__setitem__("adm1", 5)))
    p, tok = authorized([{"type": "test.admin", "target": {"name": "adm1"}}])
    runner.execute(p["id"], tok, background=False)
    assert results(p["id"]) == ["skipped_changed"] and STORE["adm1"] == 5


def test_cancel_reaches_elevated_process(env, monkeypatch):
    monkeypatch.setattr(runner, "launcher", Launcher())
    p, tok = authorized([{"type": "test.admin_slow", "target": {"name": "adm1"}}, {"type": "test.admin_slow", "target": {"name": "adm2"}}])
    runner.execute(p["id"], tok)
    for _ in range(100):
        if runner.status(p["id"])["items"][0]["operation"]:  # o 1º item já começou; antes disso, cancelar os dois seria o certo
            break
        time.sleep(0.01)
    runner.cancel(p["id"])
    runner.join(p["id"], 10)
    assert results(p["id"]) == ["success", "cancelled"] and STORE["adm2"] == 1
    assert runner.status(p["id"])["status"] == "partial"


def test_revert_of_admin_operation_uses_elevated_process(env, monkeypatch):
    launch = Launcher()
    monkeypatch.setattr(runner, "launcher", launch)
    p, tok = authorized([{"type": "test.admin", "target": {"name": "adm1"}}])
    runner.execute(p["id"], tok, background=False)
    op_id = runner.status(p["id"])["items"][0]["operation"]["id"]
    r = runner.revert(op_id)
    assert r["reverted"] and STORE["adm1"] == 1 and launch.calls[-1][:2] == ("revert", op_id)
    monkeypatch.setattr(runner, "launcher", Launcher(accept=False))
    with pytest.raises(runner.RevertError, match="já foi revertida"):
        runner.revert(op_id)


def test_revert_denied_uac(env, monkeypatch):
    monkeypatch.setattr(runner, "launcher", Launcher())
    p, tok = authorized([{"type": "test.admin", "target": {"name": "adm1"}}])
    runner.execute(p["id"], tok, background=False)
    op_id = runner.status(p["id"])["items"][0]["operation"]["id"]
    monkeypatch.setattr(runner, "launcher", Launcher(accept=False))
    with pytest.raises(runner.RevertError, match="UAC"):
        runner.revert(op_id)
    assert STORE["adm1"] == 0


def test_revert_blocked_inside_elevated_process_when_changed(env, monkeypatch):
    monkeypatch.setattr(runner, "launcher", Launcher())
    p, tok = authorized([{"type": "test.admin", "target": {"name": "adm1"}}])
    runner.execute(p["id"], tok, background=False)
    op_id = runner.status(p["id"])["items"][0]["operation"]["id"]
    STORE["adm1"] = 7
    with pytest.raises(runner.RevertError, match="alterado depois"):
        runner.revert(op_id)
    assert STORE["adm1"] == 7


def test_worker_command_line(tmp_path):
    exe, params, cwd = elevation.worker_command("plan", 12, "ab" * 32)
    assert params.endswith(f'--elevated-worker plan 12 {"ab" * 32} --data-dir "{elevation.paths.data_dir()}"')
    assert "-m wop_engine" in params and exe.lower().endswith((".exe",))


def test_cli_rejects_bad_worker_args():
    assert cli_main(["--elevated-worker", "outro", "1", "x" * 64]) == 2
    assert cli_main(["--elevated-worker", "plan", "abc", "x" * 64]) == 2
    if not base.is_admin():
        assert cli_main(["--elevated-worker", "plan", "1", "x" * 64]) == worker.EXIT_NOT_ELEVATED
