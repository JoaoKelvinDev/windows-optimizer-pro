"""Tela Drivers (Etapa D-3): componentes que programas exigem para abrir."""

from __future__ import annotations

import pytest

from wop_engine.analyzers import runtimes as an
from wop_engine.collectors import runtimes as col
from wop_engine.core import errors
from wop_engine.knowledge.catalog import drivers, runtimes as catalog
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_drivers as m

ENTRIES = {e["id"]: e for e in catalog()["items"]}


def call(method, params=None):
    return dispatch({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def fill(root, files, skip=()):
    for arch, names in files.items():
        d = root / col.ARCH_DIRS[arch]
        d.mkdir(parents=True, exist_ok=True)
        for n in names:
            if (arch, n) not in skip:
                (d / n).write_bytes(b"x")


def by_files(id_, tmp_path, registered=False):
    e = ENTRIES[id_]
    return an.analyze(e, {"missing": col.missing_files(e["files"], tmp_path), "registered": registered, "version": None})


# --------------------------------------------------------------------------- por arquivos


def test_all_files_present_is_installed(tmp_path):
    fill(tmp_path, ENTRIES["vc14_x64"]["files"])
    i = by_files("vc14_x64", tmp_path)
    assert i["status"] == "installed" and i["evidence"] == [] and i["note"] is None


def test_recommended_missing_explains_the_error_the_user_sees(tmp_path):
    i = by_files("vc14_x64", tmp_path)
    assert i["status"] == "missing" and "VCRUNTIME140.dll" in i["error"] and i["link"]["key"] == "rt_visual_cpp"
    assert "vcruntime140.dll (64 bits)" in i["evidence"][0]


@pytest.mark.parametrize("registered, skip", [(False, [("x64", "vcruntime140_1.dll")]), (True, [("x64", n) for n in ENTRIES["vc14_x64"]["files"]["x64"]])])
def test_recommended_with_lost_files_is_incomplete(tmp_path, registered, skip):
    fill(tmp_path, ENTRIES["vc14_x64"]["files"], skip)
    i = by_files("vc14_x64", tmp_path, registered)
    assert i["status"] == "incomplete" and "reparar" in i["note"]


def test_on_demand_missing_or_partial_is_never_an_alert(tmp_path):
    assert by_files("directx9", tmp_path)["status"] == "optional"
    files = ENTRIES["directx9"]["files"]
    fill(tmp_path, {"x86": ["d3dx9_43.dll"]})  # jogo que copiou só o que usa
    i = by_files("directx9", tmp_path)
    assert i["status"] == "optional" and "parte" in i["note"]
    fill(tmp_path, {"x86": files["x86"]})
    assert by_files("directx9", tmp_path)["note"] == "Só a versão de 32 bits está completa."


# --------------------------------------------------------------------------- .NET


@pytest.mark.parametrize("release, status", [(None, "missing"), (461808, "incomplete"), (528040, "installed"), (534296, "installed")])
def test_dotnet4(release, status):
    assert an.analyze(ENTRIES["dotnet4"], {"release": release, "version": "4.7"})["status"] == status


def test_dotnet_desktop_lists_versions_newest_first(tmp_path):
    for v in ("8.0.19", "10.0.1", "9.0.3", "lixo"):
        (tmp_path / "shared" / "Microsoft.WindowsDesktop.App" / v).mkdir(parents=True)
    versions = col.dotnet_desktop_versions([tmp_path, tmp_path / "ausente"])
    assert versions == ["10.0.1", "9.0.3", "8.0.19"]
    assert an.analyze(ENTRIES["dotnet_desktop"], {"versions": versions})["version"] == "10.0.1, 9.0.3, 8.0.19"
    assert an.analyze(ENTRIES["dotnet_desktop"], {"versions": []})["status"] == "optional"


def test_dotnet35():
    assert [an.analyze(ENTRIES["dotnet35"], {"installed": x})["status"] for x in (True, False)] == ["installed", "optional"]


def test_absent_registry_key_is_not_an_error():
    assert col._value(r"SOFTWARE\WOPTest\NaoExiste", "x") is None


# --------------------------------------------------------------------------- base e RPC


def test_knowledge_is_consistent():
    base = catalog()
    assert len(ENTRIES) == len(base["items"])
    for e in base["items"]:
        assert e["level"] in ("recommended", "on_demand") and e["kind"] in ("files", "dotnet4", "dotnet35", "dotnet_desktop")
        assert e["link"] in base["links"] and all(e[k] for k in ("used_by", "effect", "error", "advice"))
        assert set(e.get("files", {})) <= set(col.ARCH_DIRS)
    assert all(x["url"].startswith(("https://learn.microsoft.com/", "https://dotnet.microsoft.com/", "https://www.microsoft.com/", "ms-settings:"))
               for x in base["links"].values())
    assert not set(base["links"]) & (set(drivers()["support"]) | set(m.WINDOWS_SCREENS))  # as chaves dividem o mesmo drivers.open


def test_rpc_real_computer():
    r = call("drivers.runtimes")["result"]
    assert [i["id"] for i in r["items"]] == list(ENTRIES) and sum(r["summary"].values()) == len(ENTRIES)
    assert call("drivers.runtimes", {"refresh": True})["result"]["summary"] == r["summary"]


def test_rpc_registry_failure_is_an_error_not_missing(monkeypatch):
    def denied():
        raise PermissionError("negado")
    monkeypatch.setattr(m.runtimes_collector, "dotnet4", denied)
    assert call("drivers.runtimes")["error"]["code"] == errors.NOT_AVAILABLE


def test_open_accepts_runtime_links(monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(m.os, "startfile", opened.append, raising=False)
    call("drivers.open", {"target": "rt_directx"})
    assert opened == [catalog()["links"]["rt_directx"]["url"]]
