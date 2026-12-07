"""Etapa 4B: limpeza com quarentena, Lixeira e esvaziar a quarentena.

Tudo em pastas temporárias criadas pelo teste, com regras de teste injetadas. A Lixeira real nunca é
tocada: consulta e esvaziamento são funções falsas.
"""

from __future__ import annotations

import _winapi
import os
from contextlib import closing

import pytest

from wop_engine.authorization import plans
from wop_engine.core import db
from wop_engine.executor import base, cleanup_ops, runner
from wop_engine.journal import quarantine
from wop_engine.rpc import dispatch


def rpc(method, **params):
    return dispatch({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def make_rules(root, **extra):
    base_rule = {"group": "temp", "kind": "files", "risk": "low", "confidence": "high", "criterion": "c", "recommendation": "r",
                 "recursive": True, "min_age_hours": 0}
    return [
        {**base_rule, "id": "t_low", "label": "Temporários de teste", "paths": [str(root / "low")]},
        {**base_rule, "id": "t_mod", "label": "Cache de teste", "risk": "moderate", "paths": [str(root / "mod")], "patterns": ["*.bin"]},
        {**base_rule, "id": "t_new", "label": "Só antigos", "paths": [str(root / "new")], "min_age_hours": 24},
        {**base_rule, "id": "t_admin", "label": "Exige admin", "paths": [str(root / "admin")], "requires_admin": True},
        {**base_rule, "id": "t_info", "label": "Informativo", "kind": "info", "risk": "high", "paths": [str(root / "info")]},
        {"id": "t_rb", "group": "recycle", "label": "Lixeira", "kind": "recycle_bin", "risk": "low", "confidence": "high",
         "criterion": "c", "recommendation": "r"},
        *extra.get("more", []),
    ]


class FakeBin:
    def __init__(self):
        self.state = {"X:\\": (5000, 3)}
        self.emptied = []

    def query(self, drive):
        return self.state.get(drive)

    def empty(self, drive):
        self.emptied.append(drive)
        self.state[drive] = (0, 0)
        return 0

    def drives(self):
        return list(self.state)


@pytest.fixture
def env(tmp_path, monkeypatch):
    root = tmp_path / "sb"
    for d in ("low", "low/sub", "mod", "new", "admin", "info", "outside"):
        (root / d).mkdir(parents=True)
    for i in range(3):
        (root / "low" / f"a{i}.tmp").write_bytes(b"x" * (10 + i))
    (root / "low" / "sub" / "deep.tmp").write_bytes(b"y" * 7)
    (root / "mod" / "c.bin").write_bytes(b"z" * 20)
    (root / "mod" / "keep.txt").write_bytes(b"k")
    (root / "new" / "n.tmp").write_bytes(b"n")
    (root / "admin" / "s.tmp").write_bytes(b"s")
    (root / "outside" / "secret.txt").write_bytes(b"pessoal")
    rules = make_rules(root)
    fb = FakeBin()
    originals = {t: base.get(t) for t in base.registered()}
    for t in list(originals):
        base.unregister(t)
    ops = [cleanup_ops.QuarantineFilesOp(rules=lambda: rules), cleanup_ops.EmptyRecycleBinOp(fb.query, fb.empty, fb.drives),
           cleanup_ops.QuarantinePurgeOp()]
    for op in ops:
        base.register(op)
    monkeypatch.setattr(cleanup_ops.col, "load_rules", lambda: {"version": 1, "rules": rules, "groups": {}})
    monkeypatch.setattr(plans, "is_admin", lambda: False)
    yield root, rules, fb
    for op in ops:
        base.unregister(op.type)
    for t, op in originals.items():
        base.register(op)


def run(selection_or_result):
    p = selection_or_result["plan"]
    tok = plans.authorize(p["id"], p["content_hash"])["token"]
    runner.execute(p["id"], tok, background=False)
    return runner.status(p["id"])


def create(rule_ids, rules, fb=None):
    rb = cleanup_ops.EmptyRecycleBinOp(fb.query, fb.empty, fb.drives) if fb else None
    return plans.create(cleanup_ops.cleanup_selection(rule_ids, rules=rules, recycle=rb), source="cleanup")


# --------------------------------------------------------------------------- 1ª confirmação


def test_selection_freezes_exact_files_and_changes_nothing(env):
    root, rules, _ = env
    r = create(["t_low", "t_mod", "t_new"], rules)
    p = r["plan"]
    assert len(p["items"]) == 2  # t_new: nenhum arquivo com 24 h (acabaram de ser criados)
    low, mod = p["items"]
    assert low["display"]["files"] == 4 and low["display"]["size_bytes"] == 10 + 11 + 12 + 7
    assert mod["display"]["files"] == 1 and mod["risk"] == "moderate"  # keep.txt fora do padrão *.bin
    assert "quarentena" in low["display"]["reversal"].lower()
    assert [f[:2] for f in low["target"]["files"]] == [["a0.tmp", 10], ["a1.tmp", 11], ["a2.tmp", 12], ["sub\\deep.tmp", 7]]
    assert all(f.exists() for f in (root / "low").rglob("*.tmp"))


def test_admin_info_and_foreign_targets_are_rejected(env):
    root, rules, _ = env
    sel = [
        {"type": "cleanup.quarantine_files", "target": {"rule_id": "t_admin", "root": str(root / "admin"), "files": [["s.tmp", 1, 0]]}},
        {"type": "cleanup.quarantine_files", "target": {"rule_id": "t_info", "root": str(root / "info"), "files": [["x", 1, 0]]}},
        {"type": "cleanup.quarantine_files", "target": {"rule_id": "t_low", "root": str(root / "outside"), "files": [["secret.txt", 7, 0]]}},
        {"type": "cleanup.quarantine_files", "target": {"rule_id": "t_low", "root": str(root / "low"), "files": [["..\\outside\\secret.txt", 7, 0]]}},
        {"type": "cleanup.quarantine_files", "target": {"rule_id": "nao_existe", "root": str(root / "low"), "files": [["a0.tmp", 10, 0]]}},
    ]
    r = plans.create(sel, source="cleanup")
    assert r["plan"] is None
    reasons = [x["reason"] for x in r["rejected"]]
    assert "4D" in reasons[0]
    assert "informativa" in reasons[1]
    assert "não pertence" in reasons[2]
    assert "inválida" in reasons[3]
    assert "desconhecida" in reasons[4]
    assert (root / "outside" / "secret.txt").exists()


def test_junction_inside_rule_folder_is_not_followed(env):
    root, rules, _ = env
    _winapi.CreateJunction(str(root / "outside"), str(root / "low" / "link"))
    p = create(["t_low"], rules)["plan"]
    assert p["items"][0]["display"]["files"] == 4  # secret.txt (via junção) não entra
    run({"plan": p})
    assert (root / "outside" / "secret.txt").exists()


def test_rule_root_reached_through_junction_is_rejected(env, tmp_path):
    root, rules, _ = env
    real = tmp_path / "real"
    real.mkdir()
    (real / "f.tmp").write_bytes(b"1")
    _winapi.CreateJunction(str(real), str(root / "jroot"))
    rules.append({**rules[0], "id": "t_j", "paths": [str(root / "jroot")]})
    assert cleanup_ops.cleanup_selection(["t_j"], rules=rules) == []
    r = plans.create([{"type": "cleanup.quarantine_files", "target": {"rule_id": "t_j", "root": str(root / "jroot"), "files": [["f.tmp", 1, 0]]}}],
                     source="cleanup")
    assert r["plan"] is None and (real / "f.tmp").exists()


# --------------------------------------------------------------------------- execução


def test_execute_moves_to_quarantine_and_restore_group(env):
    root, rules, _ = env
    st = run(create(["t_low"], rules))
    op = st["items"][0]["operation"]
    assert st["status"] == "done" and op["result"] == "success"
    assert op["state_after"]["moved"] == 4 and op["bytes"] == 40
    assert not list((root / "low").rglob("*.tmp"))
    s = rpc("quarantine.summary")["result"]
    assert s["files"] == 4 and s["bytes"] == 40 and s["groups"][0]["label"] == "Temporários de teste" and not s["groups"][0]["expired"]
    r = rpc("quarantine.restore_group", operation_id=op["id"])["result"]
    assert r == {"operation_id": op["id"], "restored": 4, "conflicts": 0, "failed": 0, "errors": []}
    assert (root / "low" / "sub" / "deep.tmp").read_bytes() == b"y" * 7
    assert rpc("quarantine.summary")["result"]["files"] == 0


def test_restore_group_never_overwrites(env):
    root, rules, _ = env
    op = run(create(["t_low"], rules))["items"][0]["operation"]
    (root / "low" / "a0.tmp").write_bytes(b"novo")
    r = rpc("quarantine.restore_group", operation_id=op["id"])["result"]
    assert r["restored"] == 3 and r["conflicts"] == 1
    assert (root / "low" / "a0.tmp").read_bytes() == b"novo"
    r2 = rpc("quarantine.restore_group", operation_id=op["id"], keep_both=True)["result"]
    assert r2["restored"] == 1 and (root / "low" / "a0 (restaurado).tmp").exists()


def test_changed_in_use_and_gone_files_stay_and_are_counted(env):
    root, rules, _ = env
    p = create(["t_low"], rules)["plan"]
    (root / "low" / "a0.tmp").write_bytes(b"mudou de tamanho")  # mudou depois da revisão
    (root / "low" / "a1.tmp").unlink()                          # sumiu
    fh = open(root / "low" / "a2.tmp", "rb")                    # em uso por outro "programa"
    try:
        st = run({"plan": p})
    finally:
        fh.close()
    after = st["items"][0]["operation"]["state_after"]
    assert after == {"moved": 1, "in_use": 1, "changed": 1, "gone": 1, "failed": 0, "cancelled": False}
    assert (root / "low" / "a0.tmp").read_bytes() == b"mudou de tamanho" and (root / "low" / "a2.tmp").exists()
    assert not (root / "low" / "sub" / "deep.tmp").exists()


def test_new_files_after_review_are_not_added(env):
    root, rules, _ = env
    p = create(["t_low"], rules)["plan"]
    (root / "low" / "depois.tmp").write_bytes(b"d")
    run({"plan": p})
    assert (root / "low" / "depois.tmp").exists()  # a lista autorizada nunca é ampliada


def test_nothing_movable_is_reported_as_failed(env):
    root, rules, _ = env
    p = create(["t_mod"], rules)["plan"]
    (root / "mod" / "c.bin").unlink()
    op = run({"plan": p})["items"][0]["operation"]
    assert op["result"] == "failed" and "Nenhum arquivo foi movido" in op["error"]


def test_probe_detects_open_file(tmp_path):
    f = tmp_path / "x.tmp"
    f.write_bytes(b"1")
    assert quarantine.probe(str(f)) is None
    with open(f, "rb"):
        assert quarantine.probe(str(f)) == "in_use"
    os.chmod(f, 0o444)  # somente leitura não é "em uso"
    try:
        assert quarantine.probe(str(f)) is None
    finally:
        os.chmod(f, 0o666)


# --------------------------------------------------------------------------- Lixeira


def test_recycle_bin_is_permanent_and_rechecked(env):
    _, rules, fb = env
    p = create(["t_rb"], rules, fb)["plan"]
    item = p["items"][0]
    assert item["operation_type"] == "cleanup.empty_recycle_bin" and "PERMANENTE" in item["display"]["warning"]
    assert item["display"]["size_bytes"] == 5000 and item["risk"] == "moderate"
    fb.state["X:\\"] = (6000, 4)  # alguém apagou mais um arquivo depois da revisão
    st = run({"plan": p})
    assert st["items"][0]["operation"]["result"] == "skipped_changed" and fb.emptied == []

    p2 = create(["t_rb"], rules, fb)["plan"]
    st2 = run({"plan": p2})
    assert st2["items"][0]["operation"]["result"] == "success" and st2["items"][0]["operation"]["bytes"] == 6000
    assert fb.emptied == ["X:\\"]


def test_bulk_low_risk_rejects_recycle_bin(env):
    _, rules, fb = env
    sel = cleanup_ops.cleanup_selection(["t_low", "t_rb"], rules=rules, recycle=cleanup_ops.EmptyRecycleBinOp(fb.query, fb.empty, fb.drives))
    r = plans.create(sel, source="cleanup", bulk_low_risk=True)
    assert len(r["plan"]["items"]) == 1 and "baixo risco" in r["rejected"][0]["reason"]


# --------------------------------------------------------------------------- esvaziar a quarentena


def test_purge_deletes_only_frozen_items_with_double_confirmation(env):
    root, rules, _ = env
    op = run(create(["t_low"], rules))["items"][0]["operation"]
    r = rpc("plan.create_quarantine_purge", operation_ids=[op["id"]])["result"]
    p = r["plan"]
    assert p["source"] == "quarantine" and p["items"][0]["display"]["files"] == 4 and "PERMANENTE" in p["items"][0]["display"]["warning"]
    assert len(p["items"][0]["target"]["items"]) == 4
    assert rpc("plan.execute", plan_id=p["id"], token="x")["error"]  # sem a 2ª confirmação nada acontece
    assert rpc("quarantine.summary")["result"]["files"] == 4
    st = run(r)
    o = st["items"][0]["operation"]
    assert o["result"] == "success" and o["state_after"]["deleted"] == 4 and o["bytes"] == 40
    assert rpc("quarantine.summary")["result"]["files"] == 0
    assert not any(p.is_file() for p in (quarantine.paths.quarantine_dir()).rglob("*"))
    with closing(db.open_database()) as conn:
        row = conn.execute("SELECT id FROM quarantine_items LIMIT 1").fetchone()
        with pytest.raises(quarantine.QuarantineError, match="excluído definitivamente"):
            quarantine.restore(conn, row["id"])


def test_purge_skipped_if_group_changed_after_review(env):
    root, rules, _ = env
    op = run(create(["t_low"], rules))["items"][0]["operation"]
    r = rpc("plan.create_quarantine_purge", operation_ids=[op["id"]])["result"]
    with closing(db.open_database()) as conn:
        first = quarantine.open_items(conn, op["id"])[0]
        quarantine.restore(conn, first["id"])
    st = run(r)
    assert st["items"][0]["operation"]["result"] == "skipped_changed"
    assert rpc("quarantine.summary")["result"]["files"] == 3


def test_expired_only_and_empty_purge(env, monkeypatch):
    root, rules, _ = env
    assert rpc("plan.create_quarantine_purge")["result"]["plan"] is None
    run(create(["t_low"], rules))
    assert rpc("plan.create_quarantine_purge", expired_only=True)["result"]["plan"] is None
    from datetime import timedelta
    real_now = quarantine._now
    monkeypatch.setattr(quarantine, "_now", lambda: real_now() + timedelta(days=8))
    s = rpc("quarantine.summary")["result"]
    assert s["expired_groups"] == 1 and s["expired_files"] == 4
    assert rpc("plan.create_quarantine_purge", expired_only=True)["result"]["plan"] is not None
    # vencido só avisa: nada foi apagado sozinho
    assert rpc("quarantine.summary")["result"]["files"] == 4


# --------------------------------------------------------------------------- RPC


def test_rpc_create_cleanup_validates(env):
    assert rpc("plan.create_cleanup", rules=[])["error"]
    assert rpc("plan.create_cleanup", rules=[1])["error"]
    r = rpc("plan.create_cleanup", rules=["t_new"])["result"]
    assert r["plan"] is None and "Nada a limpar" in r["message"]
    r = rpc("plan.create_cleanup", rules=["t_low", "t_low"])["result"]
    assert len(r["plan"]["items"]) == 1 and r["plan"]["source"] == "cleanup"  # categoria repetida conta uma vez


def test_large_lists_are_summarized_in_review(env):
    root, rules, _ = env
    for i in range(30):
        (root / "low" / f"m{i}.tmp").write_bytes(b"m")
    p = create(["t_low"], rules)["plan"]
    assert p["items"][0]["target"]["files"] == {"count": 34}
    assert p["items"][0]["display"]["files"] == 34


def test_app_registers_cleanup_types():
    cleanup_ops.register_all()
    assert {"cleanup.quarantine_files", "cleanup.empty_recycle_bin", "quarantine.purge"} <= set(base.registered())
    assert not base.get("cleanup.quarantine_files").reversible
