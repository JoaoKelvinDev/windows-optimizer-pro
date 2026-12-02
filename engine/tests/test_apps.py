"""Aplicativos instalados (Etapa 2C): coleta, classificação e método RPC. Somente leitura."""

from __future__ import annotations

import os
import threading
import time

import pytest

from wop_engine.analyzers import apps as analyzer
from wop_engine.collectors import apps as col
from wop_engine.collectors import _registry as reg
from wop_engine.core import errors
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_apps

PF = os.path.normcase(os.environ.get("ProgramFiles", r"C:\Program Files"))


# --------------------------------------------------------------------------- utilidades

@pytest.mark.parametrize("raw, expected", [
    ("20261128", "2026-11-28"),
    ("2026-11-22", "2026-11-22"),
    (1793646541, "2026-11-02"),
    ("1793646541", "2026-11-02"),
    ("lixo", None),
    ("19000101", None),
    (None, None),
])
def test_parse_install_date(raw, expected):
    assert col.parse_install_date(raw) == expected


def test_install_date_in_the_future_is_rejected():
    assert col.parse_install_date(str(int(time.time()) + 10 * 86400)) is None


@pytest.mark.parametrize("cmd, exe", [
    (r'"C:\Program Files\Git\unins000.exe"', r"C:\Program Files\Git\unins000.exe"),
    (r"C:\Program Files\WinRAR\uninstall.exe", r"C:\Program Files\WinRAR\uninstall.exe"),
    (r'"C:\Program Files (x86)\OpenAL\oalinst.exe" /U', r"C:\Program Files (x86)\OpenAL\oalinst.exe"),
    (r"C:\Program Files\My App\svc.exe -service", r"C:\Program Files\My App\svc.exe"),
    (None, None),
])
def test_exe_from_command(cmd, exe):
    assert col.exe_from_command(cmd) == exe


def test_uninstall_methods():
    msi = col.uninstall_method({"UninstallString": "MsiExec.exe /I{0463EF6C-7AE0-4657-970D-FD4634A98A35}", "WindowsInstaller": 1})
    assert msi["kind"] == "msi" and msi["command"] == "MsiExec.exe /X{0463EF6C-7AE0-4657-970D-FD4634A98A35}"
    assert col.uninstall_method({"UninstallString": "winget uninstall --product-code X"})["kind"] == "winget"
    assert col.uninstall_method({"UninstallString": r'"C:\Steam\steam.exe" steam://uninstall/431960'})["label"] == "Pelo Steam"
    assert col.uninstall_method({"UninstallString": r"C:\x\uninstall.exe"})["kind"] == "exe"
    assert col.uninstall_method({})["kind"] == "none"
    assert col.uninstall_method({"UninstallString": "x.exe", "NoRemove": 1})["kind"] == "none"


def test_generic_locations_are_not_measured():
    assert col.generic_location_reason("c:\\") is not None
    assert col.generic_location_reason(PF) is not None
    assert col.generic_location_reason(os.path.normcase(os.path.join(os.environ["SystemRoot"], "SystemApps", "X"))) is not None
    assert col.generic_location_reason(os.path.join(PF, "git")) is None


def test_infer_location_from_uninstaller_only_when_safe():
    loc, src = col.infer_location({"UninstallString": rf'"{PF}\obs-studio\uninstall.exe"'})
    assert loc == os.path.join(PF, "obs-studio") and src == "pasta do desinstalador"
    # o desinstalador fica num cache de pacotes: a pasta não é a do aplicativo
    assert col.infer_location({"UninstallString": r'"C:\ProgramData\Package Cache\{x}\vc_redist.exe" /uninstall'}) == (None, None)
    # executável que não é desinstalador (ex.: steam.exe) não define a pasta
    assert col.infer_location({"UninstallString": r'"C:\Steam\steam.exe" steam://uninstall/1'}) == (None, None)
    # InstallLocation tem prioridade e barras normais são aceitas
    loc, src = col.infer_location({"InstallLocation": "C:/Riot Games/VALORANT/live"})
    assert loc == os.path.normcase(r"C:\Riot Games\VALORANT\live") and src == "InstallLocation"


# --------------------------------------------------------------------------- Registro

FAKE_REG = {
    (reg.HKLM, col.UNINSTALL): {
        "Git_is1": {"DisplayName": "Git", "Publisher": "The Git Development Community", "DisplayVersion": "2.51",
                    "InstallDate": "20251119", "InstallLocation": "C:\\Program Files\\Git\\", "EstimatedSize": 354563,
                    "UninstallString": '"C:\\Program Files\\Git\\unins000.exe"'},
        "{GUID-HIDDEN}": {"DisplayName": "Componente oculto", "SystemComponent": 1, "UninstallString": "x"},
        "KB5000001": {"DisplayName": "Atualização de Segurança (KB5000001)", "UninstallString": "x"},
        "Child": {"DisplayName": "Parte de outro", "ParentKeyName": "Office"},
        "Hotfix": {"DisplayName": "Hotfix X", "ReleaseType": "Hotfix"},
        "NoName": {"UninstallString": "x"},
    },
    (reg.HKLM, col.UNINSTALL_WOW): {
        "Git_is1": {"DisplayName": "Git", "Publisher": "The Git Development Community", "DisplayVersion": "2.51"},
        "vc": {"DisplayName": "Microsoft Visual C++ 2013 Redistributable (x86)", "Publisher": "Microsoft Corporation",
               "UninstallString": '"C:\\ProgramData\\Package Cache\\{x}\\vcredist.exe" /uninstall'},
    },
    (reg.HKCU, col.UNINSTALL): {
        "Discord": {"DisplayName": "Discord", "Publisher": "Discord Inc.", "InstallDate": "2025-11-09", "EstimatedSize": 0,
                    "UninstallString": "C:\\Users\\u\\AppData\\Local\\Discord\\Update.exe --uninstall"},
    },
}


def fake_subkeys(root, path):
    return list(FAKE_REG.get((root, path), {}))


def fake_values(root, path):
    base, key = path.rsplit("\\", 1)
    return FAKE_REG.get((root, base), {}).get(key)


def test_registry_filters_hidden_updates_children_and_duplicates():
    apps = col.read_registry_apps(fake_subkeys, fake_values)
    assert sorted(a["name"] for a in apps) == ["Discord", "Git", "Microsoft Visual C++ 2013 Redistributable (x86)"]
    git = next(a for a in apps if a["name"] == "Git")
    assert git["registry_size_bytes"] == 354563 * 1024
    assert git["install_date"] == "2025-11-19" and git["architecture"] == "64 bits"  # a 1ª visão vence
    discord = next(a for a in apps if a["name"] == "Discord")
    assert discord["scope"] == "user" and discord["registry_size_bytes"] is None  # EstimatedSize 0 = desconhecido


# --------------------------------------------------------------------------- Microsoft Store

MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<Package><Properties><DisplayName>ms-resource:AppStoreName</DisplayName>
<PublisherDisplayName>Microsoft Corporation</PublisherDisplayName></Properties>
<Applications><Application Id="App"><uap:VisualElements DisplayName="x" {extra}/></Application></Applications></Package>"""


def write_manifest(tmp_path, extra=""):
    (tmp_path / "AppxManifest.xml").write_text(MANIFEST.format(extra=extra), encoding="utf-8")
    return str(tmp_path)


def test_resolve_resource_tries_official_uris():
    asked = []

    def loader(src):
        asked.append(src)
        return "Calculadora" if "/resources/AppStoreName" in src else None

    assert col.resolve_resource("ms-resource:AppStoreName", "Microsoft.Calc", "Microsoft.Calc_1_x64__abc", loader) == "Calculadora"
    assert asked[0] == "@{Microsoft.Calc_1_x64__abc?ms-resource://Microsoft.Calc/resources/AppStoreName}"
    assert col.resolve_resource("Texto direto", "a", "b", loader) == "Texto direto"
    assert col.resolve_resource("ms-resource:Nada", "a", "b", lambda s: None) is None


def test_appx_entry_store_app(tmp_path):
    loc = write_manifest(tmp_path)
    entry = col.appx_entry(
        {"name": "Microsoft.Calc", "full": "Microsoft.Calc_1_x64__abc", "version": "11.0", "kind": "Store",
         "nonremovable": False, "location": loc, "arch": "X64"},
        loader=lambda s: "Calculadora",
    )
    assert entry["name"] == "Calculadora" and entry["publisher"] == "Microsoft Corporation"
    assert entry["uninstall"]["kind"] == "settings" and entry["architecture"] == "64 bits"
    assert entry["listed"] is True and entry["install_date"] is not None


def test_system_package_hidden_only_when_windows_hides_it(tmp_path):
    hidden = col.appx_entry({"name": "Internal", "full": "Internal_1", "kind": "System", "location": write_manifest(tmp_path, 'AppListEntry="none"')},
                            loader=lambda s: None)
    assert hidden["name"] == "Internal"  # sem nome traduzível: usa o identificador do pacote
    assert col.is_hidden_system_package(hidden)
    assert hidden["uninstall"]["kind"] == "none"
    visible = dict(hidden, listed=True)
    assert not col.is_hidden_system_package(visible)
    assert not col.is_hidden_system_package(dict(hidden, appx_signature="Store"))


# --------------------------------------------------------------------------- tamanho de pastas

def test_measure_folder(tmp_path):
    root = tmp_path / "app"  # tmp_path também recebe o log do conftest
    (root / "sub").mkdir(parents=True)
    (root / "a.bin").write_bytes(b"x" * 1000)
    (root / "sub" / "b.bin").write_bytes(b"y" * 24)
    assert col.measure_folder(str(root)) == {"status": "ok", "bytes": 1024, "files": 2, "reason": None}
    assert col.measure_folder(str(tmp_path / "nao-existe"))["status"] == "unavailable"


def test_folder_sizer_background_and_cache():
    gate = threading.Event()
    calls = []

    def measure(path):
        calls.append(path)
        gate.wait(5)
        return {"status": "ok", "bytes": 10, "files": 1, "reason": None}

    sizer = col.FolderSizer(measure)
    assert sizer.get("c:\\a")["status"] == "pending"
    assert sizer.get("c:\\a")["status"] == "pending"  # não enfileira duas vezes
    gate.set()
    for _ in range(100):
        if sizer.pending_count() == 0:
            break
        time.sleep(0.02)
    assert sizer.get("c:\\a")["bytes"] == 10 and calls == ["c:\\a"]
    sizer.invalidate()
    assert sizer.get("c:\\a")["status"] == "pending"


def test_folder_sizer_survives_errors():
    sizer = col.FolderSizer(lambda p: 1 / 0)
    sizer.get("c:\\x")
    for _ in range(100):
        if sizer.pending_count() == 0:
            break
        time.sleep(0.02)
    assert sizer.get("c:\\x")["status"] == "unavailable"


# --------------------------------------------------------------------------- classificação

def app(name, publisher=None, source="registry", **kw):
    base = {"name": name, "publisher": publisher, "source": source, "registry_key": "HKLM\\X", "appx_signature": None,
            "uninstall": {"kind": "exe", "label": "", "command": "x"}, "location": None}
    return {**base, **kw}


@pytest.mark.parametrize("a, category", [
    (app("Microsoft Visual C++ 2013 Redistributable (x64)", "Microsoft Corporation"), "runtime"),
    (app("Microsoft Windows Desktop Runtime - 8.0.19 (x64)", "Microsoft Corporation"), "runtime"),
    (app("NVIDIA Driver de gráficos 621.24", "NVIDIA Corporation"), "driver"),
    (app("ViGEm Bus Driver", "Nefarius"), "driver"),
    (app("Microsoft Windows Application Compatibility Fix Database"), "windows"),
    (app("Configurações", "Microsoft Corporation", source="appx", appx_signature="System"), "windows"),
    (app("Microsoft Teams", "Microsoft"), "microsoft"),
    (app("Git", "The Git Development Community"), "third_party"),
    (app("Programa Antigo Sem Fabricante"), "third_party"),
    # nome imitando o Windows, mas de outro fabricante: não vira componente do Windows
    (app("Microsoft Windows Optimizer Turbo", "Fulano Ltda"), "third_party"),
])
def test_classification(a, category):
    assert analyzer.classify(a)[0] == category


def test_recommendations_never_call_an_app_unnecessary():
    for text in analyzer.RECOMMENDATIONS.values():
        assert "desnecessári" not in text.lower() or "não indicam" in text.lower()


def test_startup_belongs_to_most_specific_app_folder():
    steam = os.path.normcase(r"C:\Steam")
    game = os.path.normcase(r"C:\Steam\steamapps\common\jogo")
    items = [{"id": "w", "name": "Jogo", "exe": os.path.join(game, "jogo.exe"), "source_label": "Registro (Run)",
              "status": {"state": "disabled", "label": "Desativado"}},
             {"id": "s", "name": "Steam", "exe": os.path.join(steam, "steam.exe"), "source_label": "Registro (Run)",
              "status": {"state": "enabled", "label": "Ativado"}}]
    owners = analyzer.startup_owners(items, [steam, game])
    assert [s["name"] for s in analyzer.associate_startup(app("Steam", location=steam), items, owners)] == ["Steam"]
    jogo = analyzer.associate_startup(app("Jogo", location=game), items, owners)
    assert jogo == [{"name": "Jogo", "source_label": "Registro (Run)", "status_label": "Desativado", "enabled": False}]


def test_services_associated_only_inside_app_folder():
    services = [
        {"name": "pg", "display_name": "PostgreSQL", "exe": os.path.normcase(r"C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe")},
        {"name": "other", "display_name": "Outro", "exe": os.path.normcase(r"C:\Program Files\PostgreSQL-extra\x.exe")},
    ]
    a = app("PostgreSQL 18", location=os.path.normcase(r"C:\Program Files\PostgreSQL\18"))
    assert [s["name"] for s in analyzer.associate_services(a, services, True)] == ["pg"]
    assert analyzer.associate_services(a, services, False) == []


# --------------------------------------------------------------------------- método RPC

@pytest.fixture
def fake_engine(monkeypatch, tmp_path):
    app_dir = tmp_path / "MeuApp"
    app_dir.mkdir()
    (app_dir / "a.bin").write_bytes(b"x" * 2048)
    shared = os.path.normcase(str(tmp_path / "Shared"))
    loc = os.path.normcase(str(app_dir))
    apps = [
        {**app("Meu App", "Fulano", location=loc, registry_key="HKLM\\A", id="reg:a"), "registry_size_bytes": None,
         "scope": "machine", "architecture": "64 bits", "version": "1", "install_date": None},
        {**app("Jogo", "Estúdio", registry_key="HKLM\\B", id="reg:b"), "registry_size_bytes": 5 * 1024**3,
         "scope": "machine", "architecture": "64 bits", "version": "1", "install_date": None},
        {**app("Parte 1", "N", location=shared, registry_key="HKLM\\C", id="reg:c"), "registry_size_bytes": None},
        {**app("Parte 2", "N", location=shared, registry_key="HKLM\\D", id="reg:d"), "registry_size_bytes": None},
    ]
    collects = []

    def collect():
        collects.append(1)
        return {"apps": [dict(a) for a in apps], "services": [{"name": "s", "display_name": "Serviço do App", "exe": os.path.join(loc, "s.exe")}],
                "appx_error": None, "hidden_system_packages": 7, "services_error": None, "collected_at": 1.0, "duration_ms": 5}

    monkeypatch.setattr(methods_apps, "_collect", collect)
    startup = [
        {"id": "a", "name": "Meu App Tray", "exe": os.path.join(loc, "bin", "tray.exe"), "source_label": "Registro (Run)",
         "status": {"state": "enabled", "label": "Ativado"}},
        {"id": "b", "name": "Outro", "exe": os.path.normcase(r"C:\Outro\x.exe"), "source_label": "Registro (Run)",
         "status": {"state": "enabled", "label": "Ativado"}},
    ]
    monkeypatch.setattr(methods_apps, "_startup_items", lambda: (startup, None))
    monkeypatch.setattr(methods_apps, "_snapshot", None)
    monkeypatch.setattr(methods_apps, "_sizer", col.FolderSizer())
    return collects


def wait_sizes(timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        r = methods_apps.list_apps()
        if r["sizes_pending"] == 0:
            return r
        time.sleep(0.05)
    raise AssertionError("tamanhos não terminaram")


def test_apps_list_sizes_services_and_cache(fake_engine):
    first = methods_apps.list_apps()
    by = {a["name"]: a for a in first["apps"]}
    assert by["Meu App"]["size"]["status"] == "pending"
    assert by["Jogo"]["size"] == {"status": "ok", "bytes": 5 * 1024**3, "files": None,
                                  "source": "Informado pelo instalador (pode estar desatualizado)", "reason": None}
    assert by["Parte 1"]["size"]["status"] == "unavailable" and "compartilhada" in by["Parte 1"]["size"]["reason"]
    assert by["Meu App"]["services"] == [{"name": "s", "display_name": "Serviço do App"}]
    assert "registry_size_bytes" not in by["Meu App"]

    done = wait_sizes()
    meu = next(a for a in done["apps"] if a["name"] == "Meu App")
    assert meu["size"]["bytes"] == 2048 and meu["size"]["source"] == "Calculado a partir da pasta de instalação"
    assert done["summary"]["large"] == 1 and done["summary"]["with_services"] == 1
    assert done["hidden_system_packages"] == 7
    assert meu["startup"] == [{"name": "Meu App Tray", "source_label": "Registro (Run)", "status_label": "Ativado", "enabled": True}]
    assert done["summary"]["with_startup"] == 1
    assert len(fake_engine) == 1  # coleta guardada; só refresh coleta de novo
    methods_apps.list_apps(refresh=True)
    assert len(fake_engine) == 2


def test_apps_list_rejects_bad_params(fake_engine):
    resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "apps.list", "params": {"refresh": "sim"}})
    assert resp["error"]["code"] == errors.INVALID_PARAMS
    resp = dispatch({"jsonrpc": "2.0", "id": 2, "method": "apps.open_settings", "params": {"uri": "cmd.exe"}})
    assert resp["error"]["code"] == errors.INVALID_PARAMS


def test_open_settings_uses_fixed_uri(monkeypatch):
    opened = []
    monkeypatch.setattr(methods_apps.os, "startfile", opened.append)
    assert methods_apps.open_settings() == {"opened": "ms-settings:appsfeatures"}
    assert opened == ["ms-settings:appsfeatures"]


def test_collect_survives_appx_failure(monkeypatch):
    monkeypatch.setattr(col, "read_registry_apps", lambda: [])
    monkeypatch.setattr(col, "run_appx_query", lambda: (_ for _ in ()).throw(RuntimeError("bloqueado")))
    monkeypatch.setattr(col, "service_locations", lambda: [])
    snap = methods_apps._collect()
    assert snap["apps"] == [] and "Microsoft Store" in snap["appx_error"]
