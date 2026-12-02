"""Inicialização (Etapa 2D): coleta, status, classificação e método RPC. Somente leitura."""

from __future__ import annotations

import os
import struct
from datetime import datetime, timezone

import pytest

from wop_engine.analyzers import startup as analyzer
from wop_engine.collectors import _registry as reg
from wop_engine.collectors import startup as col
from wop_engine.collectors.signatures import PENDING, UNAVAILABLE, Signature
from wop_engine.core import errors
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_startup

WINDIR = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
MS_WINDOWS = Signature("Valid", "Microsoft Windows", "Catalog")
VENDOR = Signature("Valid", "Fabricante Ltda", "Authenticode")


def approved(disabled: bool, when: datetime | None = None) -> bytes:
    ft = 0
    if when:
        ft = int((when - datetime(1601, 1, 1, tzinfo=timezone.utc)).total_seconds() * 10_000_000)
    return bytes([3 if disabled else 2, 0, 0, 0]) + struct.pack("<Q", ft)


# --------------------------------------------------------------------------- utilidades

def test_approved_state():
    when = datetime(2026, 3, 31, 12, 0, tzinfo=timezone.utc)
    assert col.approved_state(approved(False)) == ("enabled", None)
    state, since = col.approved_state(approved(True, when))
    assert state == "disabled" and since.startswith("2026-03-31T12:00")
    assert col.approved_state(approved(True)) == ("disabled", None)  # sem data registrada
    assert col.approved_state(bytes([6]) + bytes(11))[0] == "enabled"  # 06 também é ativado
    assert col.approved_state(None) is None and col.approved_state("x") is None


def test_resolve_exe():
    assert col.resolve_exe(r'"C:\Program Files\App\app.exe" --min') == os.path.normcase(r"C:\Program Files\App\app.exe")
    assert col.resolve_exe(r"rundll32.exe C:\Libs\coisa.dll,Inicio") == os.path.normcase(r"C:\Libs\coisa.dll")
    # nome solto: procura em System32 (cmd.exe existe em qualquer Windows)
    assert col.resolve_exe("cmd.exe /c x") == os.path.join(WINDIR, "system32", "cmd.exe")
    assert col.resolve_exe("programa-inexistente.exe") is None
    assert col.resolve_exe(None) is None


# --------------------------------------------------------------------------- Registro

def fake_registry(data):
    def read_values(root, path):
        return data.get((root, path))
    return read_values


def test_registry_items_status_by_source(tmp_path):
    exe = tmp_path / "app.exe"
    exe.write_bytes(b"MZ")
    run, run_wow = col.CV + r"\Run", col.CV_WOW + r"\Run"
    when = datetime(2025, 10, 26, tzinfo=timezone.utc)
    data = {
        (reg.HKCU, run): {"Ativo": f'"{exe}" --tray', "Desligado": f'"{exe}"', "Vazio": ""},
        (reg.HKCU, col.APPROVED + r"\Run"): {"Desligado": approved(True, when), "Orfao-no-approved": approved(True)},
        (reg.HKLM, run_wow): {"Antigo32": r'"C:\Nao\Existe.exe"'},
        (reg.HKLM, col.APPROVED + r"\Run32"): {"Antigo32": approved(False)},
        (reg.HKCU, col.CV + r"\RunOnce"): {"UmaVez": f'"{exe}" /setup'},
        (reg.HKLM, col.CV + r"\Policies\Explorer\Run"): {"Politica": f'"{exe}"'},
    }
    items = {i["name"]: i for i in col.read_registry_items(fake_registry(data))}
    assert set(items) == {"Ativo", "Desligado", "Antigo32", "UmaVez", "Politica"}  # valor vazio é ignorado
    assert items["Ativo"]["status"]["state"] == "enabled" and "Padrão" in items["Ativo"]["status"]["source"]
    assert items["Ativo"]["exe_exists"] and items["Ativo"]["scope"] == "user"
    assert items["Desligado"]["status"]["state"] == "disabled" and items["Desligado"]["status"]["since"].startswith("2025-10-26")
    assert items["Antigo32"]["architecture"] == "32 bits" and not items["Antigo32"]["exe_exists"]
    assert items["Antigo32"]["status"]["source"].endswith(r"StartupApproved\Run32")
    assert items["UmaVez"]["status"]["state"] == "run_once" and items["UmaVez"]["source"] == "runonce"
    assert items["Politica"]["status"]["state"] == "policy" and items["Politica"]["scope"] == "machine"


# --------------------------------------------------------------------------- pastas de Inicialização

def test_folder_items_resolve_shortcuts_and_status(tmp_path):
    folder = tmp_path / "Startup"
    folder.mkdir()
    (folder / "desktop.ini").write_text("x")
    (folder / "Ollama.lnk").write_bytes(b"lnk")
    (folder / "script.bat").write_text("echo")
    target = tmp_path / "ollama app.exe"
    target.write_bytes(b"MZ")
    data = {(reg.HKCU, col.APPROVED + r"\StartupFolder"): {"Ollama.lnk": approved(True)}}
    items = col.read_folder_items([(str(folder), "user", reg.HKCU)], fake_registry(data),
                                  shortcut=lambda p: (str(target), "--hidden"))
    by = {i["name"]: i for i in items}
    assert set(by) == {"Ollama", "script"}
    assert by["Ollama"]["command"] == f'"{target}" --hidden' and by["Ollama"]["exe_exists"]
    assert by["Ollama"]["status"]["state"] == "disabled"
    assert by["script"]["status"]["state"] == "enabled"


def test_unreadable_shortcut_is_kept_without_exe(tmp_path):
    folder = tmp_path / "S"
    folder.mkdir()
    (folder / "quebrado.lnk").write_bytes(b"?")

    def boom(_):
        raise OSError("ilegível")

    [item] = col.read_folder_items([(str(folder), "user", reg.HKCU)], fake_registry({}), shortcut=boom)
    assert item["exe"] is None and item["name"] == "quebrado"


# --------------------------------------------------------------------------- Microsoft Store

MANIFEST = """<Package><Applications>
<Application Id="App" Executable="app\\claude.exe" EntryPoint="x">
<Extensions>
  <desktop:Extension Category="windows.startupTask" Executable="app\\claude.exe" EntryPoint="Windows.FullTrustApplication">
    <desktop:StartupTask TaskId="ClaudeStartup" Enabled="false" DisplayName="Claude" />
  </desktop:Extension>
</Extensions></Application>
<Application Id="Term" Executable="WindowsTerminal.exe" EntryPoint="y">
<Extensions>
  <uap3:Extension Category="windows.appExecutionAlias" Executable="wt.exe"><x/></uap3:Extension>
  <uap5:Extension Category="windows.startupTask">
    <uap5:StartupTask TaskId="TermTask" Enabled="true" DisplayName="ms-resource:AppName" />
  </uap5:Extension>
</Extensions></Application>
</Applications></Package>"""


def test_parse_startup_tasks_inherits_application_executable():
    tasks = {t["task_id"]: t for t in col.parse_startup_tasks(MANIFEST)}
    assert tasks["ClaudeStartup"]["executable"] == r"app\claude.exe" and tasks["ClaudeStartup"]["default_enabled"] is False
    assert tasks["TermTask"]["executable"] == "WindowsTerminal.exe" and tasks["TermTask"]["default_enabled"] is True


def test_split_full_name():
    assert col.split_full_name("Claude_6.2_x64__pzs8") == ("Claude", "", "Claude_pzs8")
    assert col.split_full_name("App_1.0_neutral_split.scale-100_abc")[1] == "split.scale-100"
    assert col.split_full_name("invalido") is None


def test_appx_items_state_from_windows_or_manifest(tmp_path):
    root = tmp_path / "Claude_6.2_x64__pzs8"
    (root / "app").mkdir(parents=True)
    (root / "app" / "claude.exe").write_bytes(b"MZ")
    pkgs = [{"full": "Claude_6.2_x64__pzs8", "name": "Claude", "family": "Claude_pzs8", "display_name": "Claude", "root": str(root)}]
    state_key = col.APPMODEL_STATE + r"\Claude_pzs8"
    data = {(reg.HKCU, state_key + r"\ClaudeStartup"): {"State": 1, "LastDisabledTime": 1777127367}}
    items = {i["id"]: i for i in col.read_appx_items(lambda: pkgs, lambda r: MANIFEST, fake_registry(data))}
    claude = items["appx:Claude_pzs8:ClaudeStartup"]
    assert claude["status"]["label"] == "Desativado pelo usuário" and claude["status"]["since"].startswith("2026-")
    assert claude["exe_exists"] and claude["name"] == "Claude"
    term = items["appx:Claude_pzs8:TermTask"]  # sem estado salvo: vale o padrão do manifesto
    assert term["status"]["state"] == "enabled" and "manifesto" in term["status"]["source"]


# --------------------------------------------------------------------------- classificação

def item(exe, exists=True, source="run", state="enabled"):
    return {"id": "x", "name": "x", "exe": exe, "exe_exists": exists, "source": source, "source_label": col.SOURCE_LABELS[source],
            "origin": "HKCU\\Run", "command": exe or "?", "status": {"state": state, "label": "", "since": None, "source": None}}


SEC = os.path.join(WINDIR, "system32", "securityhealthsystray.exe")


@pytest.mark.parametrize("it, sig, version, category", [
    (item(SEC), MS_WINDOWS, {}, "security"),
    (item(os.path.join(WINDIR, "system32", "driverstore", "filerepository", "r.inf", "rtkauduservice64.exe")), VENDOR,
     {"company": "Realtek Semiconductor"}, "driver"),
    (item(os.path.join(WINDIR, "system32", "algo.exe")), MS_WINDOWS, {}, "windows"),
    (item(r"c:\program files\nitrosense\n.exe"), VENDOR, {"company": "ULIC Tek Inc."}, "hardware"),
    (item(r"c:\program files\app\app.exe"), VENDOR, {"company": "Fabricante"}, "app"),
    (item(r"c:\x\y.exe"), Signature("NotSigned", None, None), {}, "unknown"),
    (item(r"c:\nao\existe.exe", exists=False), UNAVAILABLE, {}, "orphan"),
    (item(None), UNAVAILABLE, {}, "unknown"),
])
def test_classification(it, sig, version, category):
    assert analyzer.classify(it, sig, version)[0] == category


def test_security_name_outside_windows_is_flagged_not_trusted():
    cat, _conf, _prov, evidence, flags = analyzer.classify(item(r"c:\users\u\appdata\securityhealthsystray.exe"), VENDOR, {})
    assert cat == "unknown" and "unexpected_location" in flags
    assert any("não é, por si só, prova" in e.lower() for e in evidence)


def test_pending_signature_is_provisional():
    cat, conf, prov, *_ = analyzer.classify(item(r"c:\program files\app\a.exe"), PENDING, {"company": "X"})
    assert cat == "app" and prov and conf == "low"


def test_change_rules():
    assert analyzer.alterable(item(SEC), "security")["allowed"] is False
    assert analyzer.alterable(item("c:\\a.exe", source="policy"), "app")["allowed"] is False
    assert analyzer.alterable(item("c:\\a.exe", source="runonce"), "app")["allowed"] is False
    ok = analyzer.alterable(item("c:\\a.exe", source="task"), "app")
    assert ok["allowed"] and "sem excluí-la" in ok["reversal"]
    assert "StartupApproved" in analyzer.alterable(item("c:\\a.exe", source="run"), "app")["reversal"]


def test_disabled_item_recommendation_and_unmeasured_impact():
    out = analyzer.analyze(item(r"c:\program files\app\app.exe", state="disabled"), VENDOR, {"company": "F"}, None)
    assert out["recommendation"].startswith("Já está desativado")
    assert out["impact"]["status"] == "not_measured" and "administradores" in out["impact"]["reason"]
    assert out["publisher"] == "F"


# --------------------------------------------------------------------------- método RPC

class FakeVerifier:
    def get(self, path):
        return VENDOR if path else UNAVAILABLE

    def pending_count(self):
        return 0


@pytest.fixture
def fake_sources(monkeypatch, tmp_path):
    exe = tmp_path / "app.exe"
    exe.write_bytes(b"MZ")
    norm_exe = os.path.normcase(str(exe))
    reg_items = [col._item(id="r1", source="run", origin="HKCU\\Run", name="App", command=str(exe), exe=norm_exe,
                           scope="user", architecture=None, status=col._status("enabled", "Ativado")),
                 col._item(id="r2", source="run", origin="HKCU\\Run", name="Velho", command="c:\\x.exe", exe="c:\\nao\\x.exe",
                           scope="user", architecture=None, status=col._status("disabled", "Desativado"))]
    monkeypatch.setattr(col, "read_registry_items", lambda: reg_items)
    monkeypatch.setattr(col, "read_folder_items", lambda: (_ for _ in ()).throw(OSError("negado")))
    monkeypatch.setattr(col, "read_appx_items", lambda: [])
    monkeypatch.setattr(col, "read_task_items", lambda: {"items": [], "microsoft_hidden": 41, "denied": 2})
    monkeypatch.setattr(methods_startup, "shared_verifier", lambda: FakeVerifier())
    monkeypatch.setattr(methods_startup, "_running_by_exe", lambda: {norm_exe: {"instances": 2, "memory_bytes": 50, "cpu_percent": 1.0}})
    monkeypatch.setattr(methods_startup, "_snapshot", None)
    return norm_exe


def test_startup_list_summary_errors_and_running(fake_sources):
    r = methods_startup.list_startup()
    by = {i["name"]: i for i in r["items"]}
    assert by["App"]["running"] == {"instances": 2, "memory_bytes": 50, "cpu_percent": 1.0}
    assert by["Velho"]["category"] == "orphan" and by["Velho"]["running"] is None
    assert r["summary"]["enabled"] == 1 and r["summary"]["disabled"] == 1 and r["summary"]["orphans"] == 1
    assert r["microsoft_tasks_hidden"] == 41
    assert any("pastas de Inicialização" in e for e in r["errors"])  # uma fonte falhou; as outras seguem
    assert any("negou acesso a 2" in e for e in r["errors"])


def test_startup_list_rejects_bad_params(fake_sources):
    resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "startup.list", "params": {"refresh": 1}})
    assert resp["error"]["code"] == errors.INVALID_PARAMS


def test_snapshot_cached_until_refresh(fake_sources, monkeypatch):
    calls = []
    real = methods_startup._collect
    monkeypatch.setattr(methods_startup, "_collect", lambda: calls.append(1) or real())
    methods_startup.list_startup()
    methods_startup.list_startup()
    assert len(calls) == 1
    methods_startup.list_startup(refresh=True)
    assert len(calls) == 2
