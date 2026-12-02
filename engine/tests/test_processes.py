"""Etapa 2B: processos — coleta nativa, assinaturas e classificação."""

from __future__ import annotations

import os
import time

import psutil
import pytest

from wop_engine.analyzers import processes as an
from wop_engine.collectors import _ntprocess, signatures as sg
from wop_engine.collectors.processes import owner_category
from wop_engine.collectors.signatures import Signature
from wop_engine.rpc import dispatch

WIN = os.environ.get("SystemRoot", r"C:\Windows")
VALID_WIN = Signature("Valid", "Microsoft Windows", "Catalog")
VALID_OTHER = Signature("Valid", "Contoso Ltd", "Authenticode")
WHQL = Signature("Valid", "Microsoft Windows Hardware Compatibility Publisher", "Catalog")
UNSIGNED = Signature("NotSigned", None, None)
NOVER = {"company": None, "description": None, "product": None}
GB = 2**30


def proc(name, exe, pid=1234, ppid=600, owner="current_user", window=False, cpu=1.0, mem=50 * 2**20, services=()):
    return {
        "pid": pid, "ppid": ppid, "name": name, "exe": exe, "create_time": 1.0, "running_seconds": 10,
        "cpu_percent": cpu, "memory_bytes": mem, "threads": 3,
        "owner": {"category": owner, "label": "x"}, "has_window": window, "services": list(services),
    }


def classify(p, sig=VALID_OTHER, version=NOVER, self_pids=frozenset()):
    return an.classify(p, sig, version, total_memory=16 * GB, self_pids=set(self_pids))


# ------------------------------------------------------------------ coleta nativa (máquina real)

def test_native_snapshot_matches_psutil():
    snap = {p.pid: p for p in _ntprocess.snapshot()}
    ppids = psutil._psplatform.ppid_map()
    common = set(snap) & set(ppids)
    assert len(common) > 0.9 * len(snap)
    assert all(snap[pid].ppid == ppids[pid] for pid in common)
    me = snap[os.getpid()]
    assert abs(me.create_time - psutil.Process().create_time()) < 0.01
    assert me.working_set > 0 and me.cpu_seconds > 0


def test_rpc_list_real_and_fast():
    dispatch({"jsonrpc": "2.0", "id": 1, "method": "processes.list"})  # aquece caches
    t = time.perf_counter()
    r = dispatch({"jsonrpc": "2.0", "id": 2, "method": "processes.list"})["result"]
    assert time.perf_counter() - t < 1.5
    by_pid = {p["pid"]: p for p in r["processes"]}
    assert by_pid[4]["category"] == "critical"
    assert "self" in by_pid[os.getpid()]["flags"]
    assert not by_pid[os.getpid()]["termination"]["allowed"]
    assert sum(r["summary"]["by_category"].values()) == r["summary"]["total"]


def test_no_usernames_exposed():
    import getpass

    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "processes.list"})["result"]
    owners = {p["owner"] for p in r["processes"]}
    assert getpass.getuser().lower() not in repr(owners).lower()


# ------------------------------------------------------------------ assinaturas

def test_powershell_receives_paths_literally(tmp_path):
    """Caminho com caracteres especiais vai como dado (stdin JSON), nunca como comando."""
    evil = tmp_path / "a'; Remove-Item -Recurse x; $(calc).exe"
    evil.write_bytes(b"MZ nao e executavel")
    sentinel = tmp_path / "x"
    sentinel.mkdir()
    result = sg.run_powershell([str(evil)])
    assert sentinel.exists()
    assert result[os.path.normcase(str(evil))].status in ("NotSigned", "UnknownError", "NotSupportedFileFormat")


def test_real_windows_binary_signed_by_windows():
    notepad = os.path.join(WIN, "System32", "notepad.exe")
    if not os.path.exists(notepad):
        pytest.skip("notepad.exe ausente")
    sig = sg.run_powershell([notepad])[os.path.normcase(notepad)]
    assert sig.valid


def test_verifier_pending_then_cached(tmp_path):
    f = tmp_path / "a.exe"
    f.write_bytes(b"x")
    calls = []

    def fake(paths):
        calls.append(paths)
        return {os.path.normcase(p): VALID_OTHER for p in paths}

    v = sg.SignatureVerifier(runner=fake)
    assert v.get(str(f)).status == "Pending"
    for _ in range(50):
        if v.pending_count() == 0:
            break
        time.sleep(0.02)
    assert v.get(str(f)) == VALID_OTHER
    v.get(str(f))
    assert len(calls) == 1  # cache: não verifica de novo


def test_verifier_failure_becomes_unavailable(tmp_path):
    f = tmp_path / "a.exe"
    f.write_bytes(b"x")

    def broken(_paths):
        raise RuntimeError("powershell bloqueado")

    v = sg.SignatureVerifier(runner=broken)
    v.get(str(f))
    for _ in range(50):
        if v.pending_count() == 0:
            break
        time.sleep(0.02)
    assert v.get(str(f)).status == "Unavailable"


def test_cn_parsing():
    assert sg.cn_of("CN=Microsoft Windows, O=Microsoft Corporation, C=US") == "Microsoft Windows"
    assert sg.cn_of('CN="Foo, Inc.", O=Foo') == "Foo, Inc."
    assert sg.cn_of(None) is None


def test_whql_signer_is_not_windows_component():
    assert VALID_WIN.is_windows
    assert not WHQL.is_windows  # driver de terceiro certificado pela Microsoft


# ------------------------------------------------------------------ classificação

def test_critical_requires_path_and_signature():
    ok = classify(proc("lsass.exe", rf"{WIN}\System32\lsass.exe", owner="system"), VALID_WIN)
    assert ok["category"] == "critical" and ok["confidence"] == "high"
    assert not ok["termination"]["allowed"]


def test_critical_name_in_wrong_place_is_flagged_not_called_malicious():
    r = classify(proc("lsass.exe", r"C:\Users\x\AppData\Local\Temp\lsass.exe"), UNSIGNED)
    assert r["category"] == "unknown"
    assert "unexpected_location" in r["flags"]
    text = " ".join(r["evidence"]).lower()
    assert "não é, por si só, prova" in text and "malicioso" in text
    assert not r["termination"]["allowed"]


def test_critical_name_right_place_wrong_signer():
    r = classify(proc("svchost.exe", rf"{WIN}\System32\svchost.exe"), VALID_OTHER)
    assert r["category"] == "unknown" and "signature_mismatch" in r["flags"]


def test_pending_signature_is_provisional():
    r = classify(proc("svchost.exe", rf"{WIN}\System32\svchost.exe"), sg.PENDING)
    assert r["category"] == "critical" and r["provisional"] and r["confidence"] == "low"


def test_pseudo_processes():
    idle = classify(proc("System Idle Process", None, pid=0, ppid=0, cpu=None), sg.UNAVAILABLE)
    system = classify(proc("System", None, pid=4, ppid=0), sg.UNAVAILABLE)
    fake = classify(proc("System", None, pid=999, ppid=500, owner="current_user"), sg.UNAVAILABLE)
    assert idle["category"] == system["category"] == "critical"
    assert fake["category"] != "critical"  # nome sozinho não basta


def test_access_denied_system_process_is_protected():
    r = classify(proc("SomeSvc.exe", None, owner="system"), sg.UNAVAILABLE)
    assert r["category"] == "protected" and not r["termination"]["allowed"]


def test_windows_component_vs_whql_driver():
    comp = classify(proc("RuntimeBroker.exe", rf"{WIN}\System32\RuntimeBroker.exe"), VALID_WIN)
    acer = classify(proc("Agent.exe", r"C:\Program Files\Acer\Agent.exe"), WHQL, {"company": "Acer", "description": None, "product": None})
    assert comp["category"] == "windows"
    assert acer["category"] == "third_party" and acer["company"] == "Acer"


def test_user_app_and_unknown():
    app = classify(proc("Code.exe", r"C:\Apps\Code.exe", window=True))
    unk = classify(proc("tool.exe", r"C:\x\tool.exe"), UNSIGNED, NOVER)
    assert app["category"] == "user_app" and app["termination"]["allowed"]
    assert unk["category"] == "unknown" and "não indica que seja malicioso" in unk["recommendation"]


def test_high_usage_flag_with_context():
    r = classify(proc("render.exe", r"C:\Apps\render.exe", cpu=40.0, mem=3 * GB))
    assert "high_usage" in r["flags"]
    assert any("não significa que o processo seja desnecessário" in e for e in r["evidence"])
    assert r["category"] == "third_party"  # consumo não muda a classificação


def test_self_is_never_terminable():
    r = classify(proc("python.exe", r"C:\py\python.exe", pid=77), self_pids={77})
    assert "self" in r["flags"] and not r["termination"]["allowed"]


def test_services_listed_as_evidence():
    svcs = [{"name": "Dnscache", "display_name": "Cliente DNS"}]
    r = classify(proc("svchost.exe", rf"{WIN}\System32\svchost.exe", owner="system", services=svcs), VALID_WIN)
    assert r["related_app"] == "Cliente DNS"
    assert any("Cliente DNS" in e for e in r["evidence"])


def test_owner_category_hides_names():
    assert owner_category("PC\\joao", "pc\\joao")["label"] == "Você (usuário atual)"
    assert owner_category("NT AUTHORITY\\SYSTEM", "pc\\joao")["label"] == "Sistema (SYSTEM)"
    assert owner_category("PC\\maria", "pc\\joao")["label"] == "Outro usuário"
    assert owner_category(None, "pc\\joao")["label"] is None
