"""Etapa 4A: autorização em duas etapas, execução com revalidação, backup, reversão e quarentena.

Tudo em ambiente isolado criado pelo próprio teste: pasta temporária e a chave HKCU\\Software\\WOPTest.
Os tipos de operação abaixo existem SÓ nos testes (o aplicativo não registra nenhum na 4A).
"""

from __future__ import annotations

import json
import os
import threading
import time
import winreg
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from wop_engine.authorization import plans
from wop_engine.core import db, errors
from wop_engine.executor import base, runner
from wop_engine.executor.base import Inspection
from wop_engine.journal import quarantine
from wop_engine.rpc import dispatch

TEST_KEY = r"Software\WOPTest"


# --------------------------------------------------------------------------- tipos de operação de teste


class FileOp:
    """Move um arquivo da pasta sandbox para a quarentena."""

    type = "test.file"
    label = "Arquivo de teste para a quarentena"
    backup_kind = "file"
    reversible = True

    def __init__(self, root, risk="low", fail_backup=False, slow=0.0):
        self.root, self.risk, self.fail_backup, self.slow = str(root), risk, fail_backup, slow

    def inspect(self, target):
        path = target["path"]
        if not os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(self.root)):
            return Inspection(None, "protected", False, {"name": path}, blocked_reason="Fora da pasta permitida.")
        try:
            st = os.stat(path)
        except FileNotFoundError:
            return Inspection(None, self.risk, False, {"name": os.path.basename(path), "path": path})
        risk = target.get("risk", self.risk)
        return Inspection({"path": path, "size": st.st_size, "mtime": int(st.st_mtime)}, risk, bool(target.get("admin")),
                          {"name": os.path.basename(path), "path": path, "size_bytes": st.st_size, "what": "Mover para a quarentena"})

    def backup(self, target):
        if self.fail_backup:
            raise OSError("disco cheio")
        return {"path": target["path"]}

    def execute(self, target, ctx):
        if self.slow:
            time.sleep(self.slow)
        st = os.stat(target["path"])
        q = quarantine.move_in(ctx.conn, ctx.operation_id, ctx.plan_id, target["path"],
                               expected={"size": st.st_size, "mtime": int(st.st_mtime)})
        return {"missing": True, "bytes": q["size_bytes"]}

    def current_state(self, target):
        return None if os.path.exists(target["path"]) else {"missing": True}

    def revert(self, target, original, ctx):
        row = ctx.conn.execute("SELECT id FROM quarantine_items WHERE operation_id = ?", (ctx.operation_id,)).fetchone()
        return quarantine.restore(ctx.conn, row["id"])


class RegOp:
    """Muda HKCU\\Software\\WOPTest\\<name> de 1 para 0 (como desativar um item)."""

    type = "test.reg"
    label = "Valor de teste no Registro"
    backup_kind = "registry"
    reversible = True

    def _read(self, name):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY) as k:
                return winreg.QueryValueEx(k, name)[0]
        except FileNotFoundError:
            return None

    def _write(self, name, value):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, TEST_KEY) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)

    def inspect(self, target):
        v = self._read(target["name"])
        return Inspection(None if v is None else {"name": target["name"], "value": v}, "moderate", False, {"name": target["name"]})

    def backup(self, target):
        return {"value": self._read(target["name"])}

    def execute(self, target, ctx):
        self._write(target["name"], 0)
        return {"name": target["name"], "value": 0}

    def current_state(self, target):
        v = self._read(target["name"])
        return None if v is None else {"name": target["name"], "value": v}

    def revert(self, target, original, ctx):
        self._write(target["name"], original["value"])
        return {"value": original["value"]}


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    root = tmp_path / "sandbox"
    root.mkdir()
    files = []
    for i in range(3):
        f = root / f"f{i}.tmp"
        f.write_bytes(b"x" * (100 + i))
        files.append(f)
    op = FileOp(root)
    base.register(op)
    monkeypatch.setattr(plans, "is_admin", lambda: False)
    yield root, files, op
    base.unregister(op.type)


@pytest.fixture
def regkey():
    op = RegOp()
    base.register(op)
    op._write("Item", 1)
    yield op
    base.unregister(op.type)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
    except FileNotFoundError:
        pass


def sel(files, **extra):
    return [{"type": "test.file", "target": {"path": str(f), **extra}} for f in files]


def authorized(selection, **kw):
    p = plans.create(selection, source="test", **kw)["plan"]
    tok = plans.authorize(p["id"], p["content_hash"])["token"]
    return p, tok


# --------------------------------------------------------------------------- 1ª confirmação


def test_without_registered_types_nothing_can_be_planned(tmp_path):
    f = tmp_path / "a.tmp"
    f.write_text("x")
    r = plans.create([{"type": "services.disable", "target": {"path": str(f)}}], source="test")
    assert r["plan"] is None and "ainda não está disponível" in r["rejected"][0]["reason"]
    assert f.exists()
    # o aplicativo só registra os tipos das subetapas já entregues (4B limpeza, 4C inicialização)
    assert set(base.registered()) <= {"cleanup.quarantine_files", "cleanup.empty_recycle_bin", "quarantine.purge", "cleanup.delivery_optimization",
                                      "startup.disable", "startup.enable", "service.set_start_type", "service.stop", "service.start",
                                      "process.close", "process.terminate", "app.uninstall"}


def test_create_freezes_plan_and_changes_nothing(sandbox):
    root, files, _ = sandbox
    r = plans.create(sel(files), source="test")
    p = r["plan"]
    assert p["status"] == "draft" and len(p["items"]) == 3 and r["rejected"] == []
    assert p["estimated_bytes"] == 100 + 101 + 102 and len(p["content_hash"]) == 64
    assert p["items"][0]["display"]["what"] == "Mover para a quarentena"
    assert all(f.exists() for f in files)
    with closing(db.open_database()) as conn:
        assert conn.execute("SELECT COUNT(*) c FROM operations").fetchone()["c"] == 0


def test_rejections_blocked_duplicate_invalid_and_admin(sandbox, tmp_path):
    root, files, _ = sandbox
    outside = tmp_path / "fora.txt"
    outside.write_text("x")
    items = sel(files[:1]) + sel(files[:1]) + [{"type": "test.file", "target": {"path": str(outside)}}, "lixo",
                                                {"type": "test.file", "target": {"path": str(files[1]), "admin": True}}]
    r = plans.create(items, source="test")
    reasons = [x["reason"] for x in r["rejected"]]
    # 4D-1: item que exige administrador ENTRA no plano (marcado); o UAC é pedido só na execução
    assert len(r["plan"]["items"]) == 2 and [i["requires_admin"] for i in r["plan"]["items"]] == [False, True]
    assert r["plan"]["requires_admin"] == 1
    assert any("repetido" in x for x in reasons) and any("Fora da pasta" in x for x in reasons)
    assert any("formato inválido" in x for x in reasons) and len(reasons) == 3


def test_bulk_selection_only_accepts_low_risk(sandbox):
    root, files, _ = sandbox
    items = sel(files[:1]) + sel(files[1:2], risk="moderate") + sel(files[2:], risk="unknown")
    r = plans.create(items, source="test", bulk_low_risk=True)
    assert [i["target"]["path"] for i in r["plan"]["items"]] == [str(files[0])]
    assert sum("baixo risco" in x["reason"] for x in r["rejected"]) == 2
    # individualmente, desconhecido vira alto risco com frase obrigatória
    r = plans.create(sel(files[2:], risk="unknown"), source="test")
    assert r["plan"]["items"][0]["risk"] == "high" and r["plan"]["items"][0]["confirm_phrase"] == "f2.tmp"


# --------------------------------------------------------------------------- 2ª confirmação


def test_authorize_requires_exact_hash(sandbox):
    _, files, _ = sandbox
    p = plans.create(sel(files), source="test")["plan"]
    with pytest.raises(plans.AuthorizationError, match="não corresponde"):
        plans.authorize(p["id"], "0" * 64)
    assert plans.get(p["id"])["status"] == "draft"


def test_tampered_plan_is_refused(sandbox):
    _, files, _ = sandbox
    p = plans.create(sel(files[:1]), source="test")["plan"]
    with closing(db.open_database()) as conn:  # alguém troca o alvo no banco depois da revisão
        conn.execute("UPDATE plan_items SET target = ? WHERE plan_id = ?", (json.dumps({"path": str(files[2])}), p["id"]))
        conn.commit()
    with pytest.raises(plans.AuthorizationError, match="não confere"):
        plans.authorize(p["id"], p["content_hash"])


def test_high_risk_needs_typed_name(sandbox):
    _, files, _ = sandbox
    p = plans.create(sel(files[:1], risk="high"), source="test")["plan"]
    item = p["items"][0]["id"]
    with pytest.raises(plans.AuthorizationError) as e:
        plans.authorize(p["id"], p["content_hash"])
    assert e.value.data == {"items": [item]}
    with pytest.raises(plans.AuthorizationError):
        plans.authorize(p["id"], p["content_hash"], {str(item): "outro"})
    assert plans.authorize(p["id"], p["content_hash"], {str(item): " F0.TMP "})["token"]


def test_expired_draft_cannot_be_authorized(sandbox, monkeypatch):
    _, files, _ = sandbox
    p = plans.create(sel(files), source="test")["plan"]
    later = datetime.now(timezone.utc) + timedelta(minutes=31)
    monkeypatch.setattr(plans, "now", lambda: later)
    assert plans.get(p["id"])["status"] == "expired"
    with pytest.raises(plans.AuthorizationError, match="expirou"):
        plans.authorize(p["id"], p["content_hash"])


# --------------------------------------------------------------------------- execução


def test_execute_without_valid_token_is_refused(sandbox):
    _, files, _ = sandbox
    p = plans.create(sel(files), source="test")["plan"]
    with pytest.raises(plans.AuthorizationError, match="sem autorização"):
        runner.execute(p["id"], "qualquer", background=False)
    plans.authorize(p["id"], p["content_hash"])
    with pytest.raises(plans.AuthorizationError, match="inválido"):
        runner.execute(p["id"], "errado", background=False)
    assert all(f.exists() for f in files)


def test_token_is_single_use(sandbox):
    _, files, _ = sandbox
    p, tok = authorized(sel(files))
    runner.execute(p["id"], tok, background=False)
    assert plans.get(p["id"])["status"] == "done"
    with pytest.raises(plans.AuthorizationError):
        runner.execute(p["id"], tok, background=False)


def test_expired_token_cancels_plan(sandbox, monkeypatch):
    _, files, _ = sandbox
    p, tok = authorized(sel(files))
    later = datetime.now(timezone.utc) + timedelta(minutes=6)
    monkeypatch.setattr(plans, "now", lambda: later)
    with pytest.raises(plans.AuthorizationError, match="expirou"):
        runner.execute(p["id"], tok, background=False)
    assert plans.get(p["id"])["status"] == "cancelled" and all(f.exists() for f in files)


def test_changed_and_missing_targets_are_skipped_and_list_never_grows(sandbox):
    root, files, _ = sandbox
    p, tok = authorized(sel(files))
    files[0].write_bytes(b"conteudo novo maior")       # mudou depois da revisão
    files[1].unlink()                                    # sumiu
    (root / "novo.tmp").write_text("apareceu depois")   # não pode entrar
    runner.execute(p["id"], tok, background=False)
    st = runner.status(p["id"])
    results = [i["operation"]["result"] for i in st["items"]]
    assert results == ["skipped_changed", "skipped_changed", "success"] and st["status"] == "partial"
    assert "mudou depois da revisão final" in st["items"][0]["operation"]["error"]
    assert files[0].read_bytes() == b"conteudo novo maior" and not files[2].exists()
    assert (root / "novo.tmp").exists()
    assert st["items"][2]["operation"]["bytes"] == 102


def test_failed_backup_means_no_change(sandbox):
    root, files, op = sandbox
    op.fail_backup = True
    p, tok = authorized(sel(files[:1]))
    runner.execute(p["id"], tok, background=False)
    it = runner.status(p["id"])["items"][0]["operation"]
    assert it["result"] == "failed" and "backup não pôde ser criado" in it["error"]
    assert files[0].exists() and plans.get(p["id"])["status"] == "failed"


def test_admin_item_is_skipped_if_privilege_lost(sandbox, monkeypatch):
    _, files, _ = sandbox
    monkeypatch.setattr(plans, "is_admin", lambda: True)
    p, tok = authorized(sel(files[:1], admin=True))
    monkeypatch.setattr(plans, "is_admin", lambda: False)
    runner.execute(p["id"], tok, background=False)
    assert runner.status(p["id"])["items"][0]["operation"]["result"] == "skipped_blocked" and files[0].exists()


def test_cancel_stops_before_next_item(sandbox):
    _, files, op = sandbox
    op.slow = 0.3
    p, tok = authorized(sel(files))
    runner.execute(p["id"], tok)
    time.sleep(0.1)
    assert runner.cancel(p["id"])["cancelling"]
    runner.join(p["id"], 5)
    st = runner.status(p["id"])
    assert [i["operation"]["result"] for i in st["items"]] == ["success", "cancelled", "cancelled"]
    assert st["status"] == "partial" and files[1].exists() and files[2].exists()


def test_only_one_execution_at_a_time(sandbox):
    _, files, op = sandbox
    op.slow = 0.3
    p1, t1 = authorized(sel(files[:1]))
    p2, t2 = authorized(sel(files[1:2]))
    runner.execute(p1["id"], t1)
    with pytest.raises(errors.InvalidParams, match="em andamento"):
        runner.execute(p2["id"], t2)
    runner.join(p1["id"], 5)
    assert plans.get(p2["id"])["status"] == "authorized"  # token não foi consumido


def test_cancel_draft_before_execution(sandbox):
    _, files, _ = sandbox
    p, tok = authorized(sel(files))
    assert runner.cancel(p["id"]) == {"plan_id": p["id"], "status": "cancelled", "cancelling": False}
    with pytest.raises(plans.AuthorizationError):
        runner.execute(p["id"], tok, background=False)


# --------------------------------------------------------------------------- backup e reversão (Registro)


def test_registry_change_backup_and_revert(regkey):
    p, tok = authorized([{"type": "test.reg", "target": {"name": "Item"}}])
    runner.execute(p["id"], tok, background=False)
    op_id = runner.status(p["id"])["items"][0]["operation"]["id"]
    assert regkey._read("Item") == 0
    with closing(db.open_database()) as conn:
        b = conn.execute("SELECT * FROM backups WHERE operation_id = ?", (op_id,)).fetchone()
    assert b["kind"] == "registry" and json.loads(b["original_json"]) == {"value": 1}
    assert runner.revert(op_id)["reverted"] and regkey._read("Item") == 1
    with pytest.raises(runner.RevertError, match="já foi revertida"):
        runner.revert(op_id)


def test_revert_blocked_when_changed_afterwards(regkey):
    p, tok = authorized([{"type": "test.reg", "target": {"name": "Item"}}])
    runner.execute(p["id"], tok, background=False)
    op_id = runner.status(p["id"])["items"][0]["operation"]["id"]
    regkey._write("Item", 7)  # outro programa mudou depois
    with pytest.raises(runner.RevertError, match="alterado depois"):
        runner.revert(op_id)
    assert regkey._read("Item") == 7


# --------------------------------------------------------------------------- quarentena


def test_quarantine_roundtrip_conflict_and_keep_both(sandbox):
    _, files, _ = sandbox
    p, tok = authorized(sel(files[:1]))
    runner.execute(p["id"], tok, background=False)
    op_id = runner.status(p["id"])["items"][0]["operation"]["id"]
    with closing(db.open_database()) as conn:
        items = quarantine.list_items(conn)
        assert len(items) == 1 and items[0]["original_path"] == str(files[0]) and not items[0]["expired"]
        assert datetime.fromisoformat(items[0]["expires_at"]) - datetime.fromisoformat(items[0]["created_at"]) == timedelta(days=7)
        row = conn.execute("SELECT * FROM quarantine_items").fetchone()
        assert row["sha256"] == quarantine.sha256_file(row["quarantine_path"]) and row["size_bytes"] == 100
        files[0].write_text("outro arquivo com o mesmo nome")
        r = quarantine.restore(conn, row["id"])
        assert r["conflict"] and not r["restored"]
        assert files[0].read_text() == "outro arquivo com o mesmo nome"  # nunca sobrescreve
        r = quarantine.restore(conn, row["id"], on_conflict="keep_both")
        assert r["restored"] and r["path"].endswith("f0 (restaurado).tmp")
        assert open(r["path"], "rb").read() == b"x" * 100
    assert op_id


def test_revert_of_quarantine_operation_restores_file(sandbox):
    _, files, _ = sandbox
    p, tok = authorized(sel(files[:1]))
    runner.execute(p["id"], tok, background=False)
    assert not files[0].exists()
    runner.revert(runner.status(p["id"])["items"][0]["operation"]["id"])
    assert files[0].read_bytes() == b"x" * 100


def test_quarantine_refuses_tampered_copy_and_links(sandbox, tmp_path):
    _, files, _ = sandbox
    p, tok = authorized(sel(files[:1]))
    runner.execute(p["id"], tok, background=False)
    with closing(db.open_database()) as conn:
        row = conn.execute("SELECT * FROM quarantine_items").fetchone()
        with open(row["quarantine_path"], "ab") as fh:
            fh.write(b"!")
        with pytest.raises(quarantine.QuarantineError, match="alterado"):
            quarantine.restore(conn, row["id"])
        d = tmp_path / "pasta"
        d.mkdir()
        with pytest.raises(quarantine.QuarantineError, match="arquivo comum"):
            quarantine.move_in(conn, 1, 1, str(d))
    assert not files[0].exists()


def test_quarantine_across_volumes_copies_and_verifies(sandbox, monkeypatch):
    _, files, _ = sandbox
    real_rename = os.rename

    def cross_device(src, dst):
        if "quarantine" in str(dst):
            e = OSError("outra unidade")
            e.winerror = 17
            raise e
        return real_rename(src, dst)

    monkeypatch.setattr(os, "rename", cross_device)
    p, tok = authorized(sel(files[:1]))
    runner.execute(p["id"], tok, background=False)
    assert runner.status(p["id"])["items"][0]["operation"]["result"] == "success" and not files[0].exists()


def test_file_in_use_is_not_forced(sandbox, monkeypatch):
    _, files, _ = sandbox

    def busy(src, dst):
        raise PermissionError(32, "O arquivo já está sendo usado por outro processo")

    monkeypatch.setattr(os, "rename", busy)
    p, tok = authorized(sel(files[:1]))
    runner.execute(p["id"], tok, background=False)
    op = runner.status(p["id"])["items"][0]["operation"]
    assert op["result"] == "failed" and "sendo usado" in op["error"] and files[0].exists()


# --------------------------------------------------------------------------- RPC


def rpc(method, **params):
    return dispatch({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def test_rpc_full_flow_and_validation(sandbox):
    _, files, _ = sandbox
    assert "test.file" in [t["type"] for t in rpc("plan.types")["result"]["types"]]
    r = rpc("plan.create", items=sel(files[:2]), source="test")["result"]
    pid = r["plan"]["id"]
    assert rpc("plan.execute", plan_id=pid, token="x")["error"]["code"] == errors.AUTHORIZATION_REQUIRED
    assert rpc("plan.authorize", plan_id=pid, content_hash="nope")["error"]["code"] == errors.AUTHORIZATION_REQUIRED
    shown = rpc("plan.get", plan_id=pid)["result"]
    tok = rpc("plan.authorize", plan_id=pid, content_hash=shown["content_hash"])["result"]["token"]
    assert rpc("plan.execute", plan_id=pid, token=tok)["result"]["state"] == "executing"
    runner.join(pid, 5)
    st = rpc("plan.status", plan_id=pid)["result"]
    assert st["status"] == "done" and st["results"] == {"success": 2}
    q = rpc("quarantine.list")["result"]
    assert q["retention_days"] == 7 and len(q["items"]) == 2
    assert rpc("quarantine.restore", item_id=q["items"][0]["id"])["result"]["restored"]
    assert rpc("plan.create", items="x", source="test")["error"]["code"] == errors.INVALID_PARAMS
    assert rpc("plan.create", items=[], source="test")["error"]["code"] == errors.INVALID_PARAMS
    assert rpc("plan.execute", plan_id=pid)["error"]["code"] == errors.INVALID_PARAMS


def test_execution_thread_never_leaves_plan_executing(sandbox, monkeypatch):
    _, files, op = sandbox
    p, tok = authorized(sel(files[:1]))
    monkeypatch.setattr(runner.journal, "start", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("banco travado")))
    runner.execute(p["id"], tok)
    runner.join(p["id"], 5)
    assert plans.get(p["id"])["status"] == "failed" and files[0].exists()
    assert not threading.enumerate() or all(t.name != f"wop-plan-{p['id']}" for t in threading.enumerate())
