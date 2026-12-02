"""Serviços do Windows (Etapa 2E): montagem, classificação e método RPC. Somente leitura."""

from __future__ import annotations

import os

import pytest

from wop_engine.analyzers import services as analyzer
from wop_engine.collectors import services as col
from wop_engine.collectors.signatures import PENDING, UNAVAILABLE, Signature
from wop_engine.core import errors
from wop_engine.knowledge import catalog
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_services

WINDIR = os.environ.get("SystemRoot", r"C:\Windows")
SVCHOST = os.path.join(WINDIR, "System32", "svchost.exe")
MS_WINDOWS = Signature("Valid", "Microsoft Windows", "Catalog")
MS_CORP = Signature("Valid", "Microsoft Corporation", "Authenticode")
WHQL = Signature("Valid", "Microsoft Windows Hardware Compatibility Publisher", "Authenticode")
VENDOR = Signature("Valid", "Fabricante Ltda", "Authenticode")


def raw(name, *, binpath=None, deps=(), state=4, start=2, svc_type=0x20, pid=100, delayed=False, denied=False, display=None):
    return {"name": name, "display_name": display or name, "type": svc_type, "state": state, "pid": pid if state == 4 else 0,
            "start": None if denied else start, "binpath": None if denied else (binpath or f'"{SVCHOST}" -k netsvcs'),
            "dependencies": list(deps), "account": "LocalSystem", "description": f"Descrição de {name}",
            "delayed": delayed, "config_denied": denied}


def no_extras(_name):
    return {"service_dll": None, "triggered": False}


# --------------------------------------------------------------------------- montagem

def test_build_dependencies_dependents_groups_and_start_types(tmp_path):
    exe = tmp_path / "svc.exe"
    exe.write_bytes(b"MZ")
    services = [
        raw("RpcSs"),
        raw("Dnscache", deps=["RpcSs", "+NetworkProvider"], delayed=True),
        raw("Terceiro", binpath=f'"{exe}" --service', deps=["dnscache", "Fantasma"], state=1, start=3),
        raw("Desligado", state=1, start=4),
    ]
    items = {i["name"]: i for i in col.build({"services": services, "denied": []}, no_extras)}
    assert items["RpcSs"]["dependents"] == ["Dnscache"]
    assert items["Dnscache"]["dependents"] == ["Terceiro"]  # dependência sem diferenciar maiúsculas
    assert items["Dnscache"]["dependencies"] == [{"name": "RpcSs", "kind": "service", "exists": True},
                                                 {"name": "NetworkProvider", "kind": "group", "exists": None}]
    assert {"name": "Fantasma", "kind": "service", "exists": False} in items["Terceiro"]["dependencies"]
    assert items["Dnscache"]["start_type"] == "auto_delayed" and "atraso" in items["Dnscache"]["start_label"]
    assert items["Terceiro"]["start_label"] == "Manual" and items["Terceiro"]["pid"] is None
    assert items["Terceiro"]["file"] == os.path.normcase(str(exe)) and items["Terceiro"]["file_exists"]
    assert items["Desligado"]["start_type"] == "disabled" and items["Desligado"]["state_label"] == "Parado"
    assert items["RpcSs"]["shared_process"] and items["RpcSs"]["account"] == "Sistema Local (LocalSystem)"


def test_svchost_service_uses_service_dll_and_trigger():
    dll = os.path.normcase(os.path.join(WINDIR, "System32", "dnsrslvr.dll"))
    [item] = col.build({"services": [raw("Dnscache", start=3)], "denied": []},
                       lambda n: {"service_dll": dll, "triggered": True})
    assert item["file"] == dll and item["exe"].endswith("svchost.exe")
    assert item["start_label"] == "Manual (disparado por gatilho)"


def test_per_user_instance_maps_to_template_and_account():
    [item] = col.build({"services": [raw("CDPUserSvc_4a2b1", svc_type=0xE0)], "denied": []}, no_extras)
    assert item["per_user"] and item["template"] == "CDPUserSvc"
    assert item["account"] == "Usuário conectado (serviço por usuário)"


def test_denied_service_is_kept_without_inventing_config():
    [item] = col.build({"services": [raw("McmSvc", denied=True)], "denied": ["McmSvc"]}, no_extras)
    assert item["config_denied"] and item["start_type"] is None and item["start_label"] == "Não disponível"
    assert item["file"] is None


def test_pids_sharing():
    items = [{"pid": 10}, {"pid": 10}, {"pid": 11}, {"pid": None}]
    assert col.pids_sharing(items) == {10: 2, 11: 1}


# --------------------------------------------------------------------------- base curada

def test_knowledge_base_is_consistent():
    kb = catalog.windows_services()
    assert all(v["class"] in ("essential", "important", "optional") for v in kb.values())
    assert all(v.get("use") for v in kb.values() if v["class"] == "optional")  # opcional sempre explica o uso
    # segurança, rede, atualização e recuperação nunca são "opcionais" (spec 5.3)
    for name in ("windefend", "mpssvc", "wscsvc", "dhcp", "dnscache", "wuauserv", "bits", "vss", "bfe"):
        assert kb[name]["class"] in ("essential", "important"), name


# --------------------------------------------------------------------------- classificação

def svc(name, file, exists=True, **kw):
    base = {"name": name, "template": None, "file": os.path.normcase(file) if file else None, "file_exists": exists,
            "config_denied": False, "dependents": [], "shared_process": False}
    return {**base, **kw}


SYS32 = os.path.join(WINDIR, "System32")


@pytest.mark.parametrize("s, sig, version, cls", [
    (svc("RpcSs", os.path.join(SYS32, "rpcss.dll")), MS_WINDOWS, {}, "essential"),
    (svc("wuauserv", os.path.join(SYS32, "wuaueng.dll")), MS_WINDOWS, {}, "important"),
    (svc("Fax", os.path.join(SYS32, "fxssvc.exe")), MS_WINDOWS, {}, "optional"),
    (svc("CDPUserSvc_4a2b1", os.path.join(SYS32, "cdpusersvc.dll"), template="CDPUserSvc"), MS_WINDOWS, {}, "optional"),
    (svc("NovoServicoMS", os.path.join(SYS32, "novo.dll")), MS_WINDOWS, {}, "important"),  # fora da base: na dúvida, importante
    (svc("WSLService", r"C:\Program Files\WSL\wslservice.exe"), MS_CORP, {}, "important"),
    (svc("edgeupdate", r"C:\Program Files (x86)\Microsoft\EdgeUpdate\MicrosoftEdgeUpdate.exe"), MS_CORP, {"company": "Microsoft Corporation"}, "third_party"),
    (svc("NVDisplay", r"C:\Program Files\NVIDIA\nvc.exe"), WHQL, {"company": "NVIDIA Corporation"}, "third_party"),
    (svc("PostgreSQL", r"C:\Program Files\PostgreSQL\pg_ctl.exe"), VENDOR, {"company": "PostgreSQL"}, "third_party"),
    (svc("Apache2.4", r"C:\xampp\apache\httpd.exe", exists=False), UNAVAILABLE, {}, "unknown"),
    (svc("Estranho", r"C:\x\y.exe"), Signature("NotSigned", None, None), {}, "unknown"),
])
def test_classification(s, sig, version, cls):
    assert analyzer.classify(s, sig, version)[0] == cls


def test_windows_name_outside_windows_without_microsoft_signature_is_flagged():
    cls, _conf, _prov, evidence, flags = analyzer.classify(svc("WinDefend", r"C:\Users\u\AppData\defender.exe"), VENDOR, {})
    assert cls == "unknown" and "unexpected_location" in flags
    assert any("não é, por si só, prova" in e.lower() for e in evidence)


def test_known_name_in_windows_folder_with_unverifiable_signature_keeps_class_with_low_confidence():
    s = svc("PrintNotify", os.path.join(SYS32, "spool", "drivers", "x64", "3", "printconfig.dll"))
    cls, conf, _prov, evidence, flags = analyzer.classify(s, Signature("NotSigned", None, None), {"company": "Microsoft Corporation"})
    assert cls == "optional" and conf == "low" and flags == []
    assert any("não pôde ser confirmada" in e for e in evidence)


def test_pending_signature_in_windows_folder_is_provisional():
    cls, conf, prov, *_ = analyzer.classify(svc("RpcSs", os.path.join(SYS32, "rpcss.dll")), PENDING, {})
    assert cls == "essential" and prov and conf == "low"


def test_denied_config_uses_knowledge_or_important():
    assert analyzer.classify(svc("RpcSs", None, config_denied=True), UNAVAILABLE, {})[0] == "essential"
    assert analyzer.classify(svc("McmSvc", None, config_denied=True), UNAVAILABLE, {})[0] == "important"


def test_hardware_vendor_flag():
    *_, flags = analyzer.classify(svc("RtkSvc", r"C:\Program Files\Realtek\svc.exe"), VENDOR, {"company": "Realtek Semiconductor"})
    assert "hardware" in flags


def test_recommendations_never_suggest_disabling_to_reduce_count():
    texts = [analyzer.recommendation(c, {}, {"role": "Função.", "use": "Uso."}, []) for c in analyzer.CLASSES]
    for t in texts:
        assert "reduzir" not in t.lower() and "quantidade" not in t.lower()
    assert "não deve ser modificado" in analyzer.recommendation("essential", {}, None, []).lower()


def test_change_levels_and_running_dependents():
    s = svc("Fax", os.path.join(SYS32, "fxssvc.exe"), dependents=["A", "B"])
    out = analyzer.analyze(s, MS_WINDOWS, {}, None, {"a": "running", "b": "stopped"})
    assert out["change"]["level"] == "evaluate" and "Só é necessário" in out["change"]["reason"]
    assert "running_dependents" in out["flags"] and "1 serviço(s) em execução dependem dele" in out["change"]["reason"]
    assert "restaurar" in out["change"]["restore"]
    ess = analyzer.analyze(svc("RpcSs", os.path.join(SYS32, "rpcss.dll")), MS_WINDOWS, {}, None, {})
    assert ess["change"]["level"] == "blocked"
    imp = analyzer.analyze(svc("wuauserv", os.path.join(SYS32, "w.dll")), MS_WINDOWS, {}, None, {})
    assert imp["change"]["level"] == "not_recommended"


# --------------------------------------------------------------------------- método RPC

class FakeVerifier:
    def get(self, path):
        return MS_WINDOWS if path and "system32" in path else (VENDOR if path else UNAVAILABLE)

    def pending_count(self):
        return 0


@pytest.fixture
def fake_scm(monkeypatch, tmp_path):
    exe = tmp_path / "terceiro.exe"
    exe.write_bytes(b"MZ")
    dll = os.path.normcase(os.path.join(SYS32, "rpcss.dll"))
    services = [raw("RpcSs", pid=500), raw("Dnscache", pid=500, deps=["RpcSs"]),
                raw("Terceiro", binpath=f'"{exe}"', pid=900), raw("Fax", state=1, start=3)]
    calls = []
    monkeypatch.setattr(col, "collect_raw", lambda: calls.append(1) or {"services": services, "denied": []})
    monkeypatch.setattr(col, "registry_extras", lambda n: {"service_dll": dll if n == "RpcSs" else None, "triggered": False})
    monkeypatch.setattr(methods_services, "shared_verifier", lambda: FakeVerifier())
    monkeypatch.setattr(methods_services, "_running_by_pid", lambda: {500: {"memory_bytes": 40, "cpu_percent": 0.1},
                                                                       900: {"memory_bytes": 7, "cpu_percent": None}})
    monkeypatch.setattr(methods_services, "_snapshot", None)
    return calls


def test_services_list_summary_running_and_cache(fake_scm):
    r = methods_services.list_services()
    by = {i["name"]: i for i in r["items"]}
    assert by["RpcSs"]["class"] == "essential"
    assert by["RpcSs"]["running"] == {"pid": 500, "memory_bytes": 40, "cpu_percent": 0.1, "shared_with": 1}
    assert by["Terceiro"]["class"] == "third_party" and by["Terceiro"]["running"]["shared_with"] == 0
    assert by["Fax"]["running"] is None and by["Fax"]["class"] == "optional"
    assert r["summary"]["running"] == 3 and r["summary"]["stopped"] == 1
    assert r["summary"]["third_party_running"] == 1
    methods_services.list_services()
    assert len(fake_scm) == 1
    methods_services.list_services(refresh=True)
    assert len(fake_scm) == 2


def test_services_list_rejects_bad_params(fake_scm):
    resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "services.list", "params": {"refresh": "sim"}})
    assert resp["error"]["code"] == errors.INVALID_PARAMS
    resp = dispatch({"jsonrpc": "2.0", "id": 2, "method": "services.stop", "params": {}})
    assert resp["error"]["code"] == errors.METHOD_NOT_FOUND  # nenhuma operação de escrita existe nesta fase
