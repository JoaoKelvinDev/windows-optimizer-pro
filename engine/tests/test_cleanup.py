"""Limpeza (Etapa 3B): regras, critério de idade, segurança dos caminhos, achados e métodos RPC. Somente leitura."""

from __future__ import annotations

import os
import subprocess
import time
from contextlib import closing

import pytest

from wop_engine.analyzers import findings as F
from wop_engine.collectors import cleanup as col
from wop_engine.core import db, errors
from wop_engine.knowledge import catalog
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_cleanup as m
from wop_engine.rpc import methods_scan

MB = 1024**2
HOUR = 3600


def write(path, size=10, age_h=0.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.truncate(size)
    if age_h:
        t = time.time() - age_h * HOUR
        os.utime(path, (t, t))
    return path


def rule(rid, paths, **kw):
    base = {"id": rid, "group": "temp", "label": rid, "kind": "files", "paths": [str(p) for p in paths],
            "recursive": True, "min_age_hours": 0, "risk": "low", "confidence": "high",
            "criterion": "c", "recommendation": "r", "note": ""}
    return {**base, **kw}


def run(rules, *, now=None, recycle=lambda d: None, drives=lambda: ["C:\\"]):
    scan = col.CleanupScan(rules, background=False, now=now, recycle_query=recycle, drives=drives)
    scan.start()
    scan.join(30)
    assert scan.state == "done", scan.error
    return scan.result


def cat(result, rid):
    return next(c for c in result["categories"] if c["id"] == rid)


# --------------------------------------------------------------------------- base de regras


def test_rules_file_is_valid_and_never_points_to_personal_folders():
    data = catalog.cleanup_rules()
    ids = [r["id"] for r in data["rules"]]
    assert len(ids) == len(set(ids))
    profile = os.environ["USERPROFILE"]
    for r in data["rules"]:
        assert r["kind"] in col.VALID_KINDS and r["risk"] in col.VALID_RISKS, r["id"]
        assert r["group"] in data["groups"], r["id"]
        assert r["confidence"] in ("low", "medium", "high")
        assert r["criterion"] and r["recommendation"] and r["label"]
        if r["kind"] == "files":
            assert r["paths"], f"{r['id']}: regra de arquivos precisa de pasta (nunca só padrão de nome)"
        for p in r.get("paths", []):
            assert col.rule_path_is_safe(p, profile), f"{r['id']}: {p}"
        # informativos nunca somam ao total recuperável
        if r["kind"] == "info":
            assert r["risk"] in ("high", "protected")


@pytest.mark.parametrize("path, safe", [
    (r"C:\Users\Ana\AppData\Local\Temp", True),
    (r"C:\Users\Ana", False),
    (r"C:\Users\Ana\Downloads", False),
    (r"C:\Users\Ana\Documents\cache", False),
    (r"C:\Users\Ana\OneDrive - Empresa\x", False),
    (r"C:\Users\Ana\AppData\Local\Pictures", False),
    (r"C:\Windows\Temp", True),
    ("C:\\", False),
    ("Temp", False),
])
def test_rule_path_safety(path, safe):
    assert col.rule_path_is_safe(path, r"C:\Users\Ana") is safe


# --------------------------------------------------------------------------- critério e varredura


def test_age_uses_newest_of_creation_and_modification(tmp_path):
    temp = tmp_path / "Temp"
    write(temp / "velho.tmp", 3 * MB, age_h=48)      # modificado há 48 h, mas criado agora
    write(temp / "sub" / "novo.tmp", 1 * MB)
    r = rule("t", [temp], min_age_hours=24)
    # agora: o arquivo "velho" foi criado agora (ex.: extraído por um instalador) → não é elegível
    c = cat(run([r]), "t")
    assert c["files"] == 2 and c["bytes"] == 4 * MB
    assert c["recoverable_files"] == 0 and c["recoverable_bytes"] == 0
    # 30 h depois: os dois passaram do critério
    c = cat(run([r], now=time.time() + 30 * HOUR), "t")
    assert c["recoverable_files"] == 2 and c["recoverable_bytes"] == 4 * MB
    assert [s["name"] for s in c["sample"]] == ["velho.tmp", "novo.tmp"]
    assert c["oldest"] and c["newest"]


def test_patterns_and_non_recursive(tmp_path):
    exp = tmp_path / "Explorer"
    write(exp / "thumbcache_256.db", 2 * MB)
    write(exp / "IconCache_16.db", 1 * MB)
    write(exp / "ExplorerStartupLog.etl", 5 * MB)
    write(exp / "sub" / "thumbcache_99.db", 7 * MB)
    c = cat(run([rule("th", [exp], recursive=False, patterns=["thumbcache_*.db", "iconcache_*.db"])]), "th")
    assert c["files"] == 2 and c["recoverable_bytes"] == 3 * MB


def test_missing_folders_and_variables_are_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("WOP_TEST_BASE", str(tmp_path))
    write(tmp_path / "A" / "x.tmp", MB)
    r = rule("v", ["%WOP_TEST_BASE%\\A", "%WOP_TEST_BASE%\\nao-existe", "%VARIAVEL_INEXISTENTE%\\Temp"])
    c = cat(run([r]), "v")
    assert [p["path"] for p in c["paths"]] == [str(tmp_path / "A")] and c["found"]
    c = cat(run([rule("n", [tmp_path / "nada"])]), "n")
    assert c["found"] is False and c["paths"] == []


def test_profile_glob(tmp_path):
    ud = tmp_path / "User Data"
    write(ud / "Default" / "Cache" / "a", 2 * MB)
    write(ud / "Profile 1" / "Cache" / "b", 3 * MB)
    write(ud / "Default" / "Preferences", 9 * MB)   # fora das pastas de cache
    write(ud / "Safe Browsing" / "Cache" / "c", 4 * MB)  # não é perfil
    r = rule("br", [ud / "Default" / "Cache", str(ud / "Profile *" / "Cache")])
    c = cat(run([r]), "br")
    assert c["recoverable_bytes"] == 5 * MB and len(c["paths"]) == 2


def test_does_not_follow_junctions(tmp_path):
    target = tmp_path / "pessoal"
    write(target / "foto.jpg", 50 * MB)
    temp = tmp_path / "Temp"
    write(temp / "a.tmp", MB)
    link = temp / "atalho"
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if r.returncode != 0:
        pytest.skip("não foi possível criar a junção")
    c = cat(run([rule("t", [temp])]), "t")
    assert c["bytes"] == MB and c["paths"][0]["skipped_links"] == 1
    # uma regra que aponte para dentro da junção é descartada
    c = cat(run([rule("j", [link])]), "j")
    assert c["paths"] == []


def test_overlapping_rules_count_once(tmp_path):
    write(tmp_path / "Temp" / "x", 2 * MB)
    write(tmp_path / "Temp" / "Sub" / "y", 3 * MB)
    res = run([rule("a", [tmp_path / "Temp"]), rule("b", [tmp_path / "Temp" / "Sub"])])
    assert cat(res, "a")["bytes"] == 5 * MB and cat(res, "b")["bytes"] == 0
    assert res["recoverable_bytes"] == 5 * MB


def test_recycle_bin_info_and_totals(tmp_path):
    write(tmp_path / "old" / "big.bin", 40 * MB)
    write(tmp_path / "Temp" / "t", 2 * MB)
    rules = [
        rule("rb", [], kind="recycle_bin", group="recycle"),
        rule("t", [tmp_path / "Temp"]),
        rule("m", [tmp_path / "Temp2"], risk="moderate"),
        rule("old", [tmp_path / "old"], kind="info", group="info", risk="high"),
    ]
    write(tmp_path / "Temp2" / "c", 6 * MB)
    sizes = {"C:\\": (10 * MB, 3), "D:\\": None}
    res = run(rules, recycle=lambda d: sizes[d], drives=lambda: ["C:\\", "D:\\"])
    rb = cat(res, "rb")
    assert rb["bytes"] == 10 * MB and rb["files"] == 3 and len(rb["paths"]) == 1
    info = cat(res, "old")
    assert info["bytes"] == 40 * MB and info["recoverable_bytes"] == 0 and info["counted"] is False
    assert res["by_risk"] == {"low": 12 * MB, "moderate": 6 * MB}
    assert res["recoverable_bytes"] == 18 * MB and res["info_bytes"] == 40 * MB


def test_access_denied_folder_is_reported(tmp_path, monkeypatch):
    locked = tmp_path / "SemAcesso"
    monkeypatch.setattr(col, "_access_denied", lambda p: os.path.normpath(p) == str(locked))
    c = cat(run([rule("d", [locked])]), "d")
    assert c["paths"][0]["access_denied"] is True and c["denied"] == 1 and c["recoverable_bytes"] == 0


def test_scan_can_be_cancelled(tmp_path):
    write(tmp_path / "Temp" / "a", MB)
    scan = col.CleanupScan([rule("t", [tmp_path / "Temp"])], background=False)
    scan.cancel()
    scan.start()
    scan.join(10)
    assert scan.state == "cancelled" and scan.result is None


def test_scan_never_deletes_anything(tmp_path):
    files = [write(tmp_path / "Temp" / f"f{i}.tmp", MB, age_h=100) for i in range(5)]
    run([rule("t", [tmp_path / "Temp"])], now=time.time() + 200 * HOUR)
    assert all(f.exists() for f in files)


# --------------------------------------------------------------------------- achados


def _result(tmp_path, low=200 * MB, moderate=600 * MB, recycle=2 * 1024 * MB, info=0):
    write(tmp_path / "L" / "a", low)
    write(tmp_path / "M" / "b", moderate)
    rules = [rule("low", [tmp_path / "L"]), rule("mod", [tmp_path / "M"], risk="moderate", group="gpu_cache"),
             rule("rb", [], kind="recycle_bin", group="recycle")]
    if info:
        write(tmp_path / "I" / "c", info)
        rules.append(rule("wold", [tmp_path / "I"], kind="info", group="info", risk="high"))
    return run(rules, recycle=lambda d: (recycle, 4))


def test_cleanup_findings(tmp_path):
    out = F.cleanup_findings(_result(tmp_path, info=5 * MB))
    by_target = {f["target_id"]: f for f in out}
    assert set(by_target) == {"low_risk", "mod", "rb", "wold"}
    assert by_target["low_risk"]["data"]["kind"] == "opportunity" and by_target["low_risk"]["risk"] == "low"
    assert "200 MB" in by_target["low_risk"]["data"]["title"]
    assert by_target["mod"]["risk"] == "moderate" and by_target["mod"]["data"]["screen"] == "cleanup"
    assert by_target["rb"]["data"]["title"] == "Lixeira com 2,0 GB"
    assert by_target["wold"]["data"]["kind"] == "info"


def test_cleanup_findings_thresholds(tmp_path):
    out = F.cleanup_findings(_result(tmp_path, low=50 * MB, moderate=100 * MB, recycle=10 * MB))
    assert out == []
    assert F.cleanup_findings(None) == []


# --------------------------------------------------------------------------- RPC


@pytest.fixture
def fake_rules(tmp_path, monkeypatch):
    write(tmp_path / "Temp" / "a.tmp", 3 * MB, age_h=0)
    rules = [rule("t", [tmp_path / "Temp"])]
    real = col.CleanupScan

    def factory(*a, **kw):
        return real(rules, background=False, **kw)

    monkeypatch.setattr(m.col, "CleanupScan", factory)
    monkeypatch.setattr(m, "_current", None)
    return tmp_path


def wait():
    for _ in range(200):
        s = m.scan_status()
        if s["state"] != "running":
            return s
        time.sleep(0.02)
    raise AssertionError("análise não terminou")


def test_rpc_scan_saves_and_reloads(fake_rules):
    assert m.scan_status() == {"state": "none"}
    assert m.last() == {"result": None}
    resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "cleanup.scan_start", "params": {}})
    assert "result" in resp, resp
    s = wait()
    assert s["state"] == "done" and s["result"]["recoverable_bytes"] == 3 * MB
    saved = m.last()["result"]
    assert saved["recoverable_bytes"] == 3 * MB and saved["categories"][0]["sample"][0]["name"] == "a.tmp"
    h = m.history()["scans"]
    assert len(h) == 1 and h[0]["low_risk_bytes"] == 3 * MB


def test_rpc_keeps_last_10(fake_rules, monkeypatch):
    monkeypatch.setattr(m, "KEEP_SCANS", 2)
    for _ in range(3):
        m.scan_start()
        wait()
    assert len(m.history()["scans"]) == 2
    with closing(db.open_database()) as conn:
        assert conn.execute("SELECT COUNT(*) AS c FROM cleanup_scans").fetchone()["c"] == 2


def test_rpc_reveal_only_known_paths(fake_rules, monkeypatch):
    opened = []
    monkeypatch.setattr(m.subprocess, "Popen", lambda cmd: opened.append(cmd))
    m.scan_start()
    wait()
    for bad in (r"C:\Windows\System32\cmd.exe", str(fake_rules)):
        r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "cleanup.reveal", "params": {"path": bad}})
        assert r["error"]["code"] == errors.INVALID_PARAMS
    assert m.reveal(str(fake_rules / "Temp" / "a.tmp"))["revealed"].endswith("a.tmp")
    assert m.reveal(str(fake_rules / "Temp"))
    assert opened[0].startswith("explorer.exe /select,") and opened[1].startswith('explorer.exe "')
    # também vale para a análise gravada (após reiniciar o aplicativo)
    monkeypatch.setattr(m, "_current", None)
    assert m.reveal(str(fake_rules / "Temp" / "a.tmp"))


def test_rpc_one_scan_at_a_time(monkeypatch, tmp_path):
    class Busy:
        state = "running"

        def cancel(self):
            self.cancelled = True

    busy = Busy()
    monkeypatch.setattr(m, "_current", busy)
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "cleanup.scan_start", "params": {}})
    assert r["error"]["code"] == errors.INVALID_PARAMS
    assert m.scan_cancel() == {"cancelling": True} and busy.cancelled


def test_full_scan_has_cleanup_step_before_findings():
    ids = [s.id for s in methods_scan.build_steps(False)]
    assert ids.index("signatures") < ids.index("cleanup") < ids.index("findings")
