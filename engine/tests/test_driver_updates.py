"""Tela Drivers (Etapa D-2): desatualizados segundo o Windows Update. Nenhum teste usa a internet."""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path

import pytest

from wop_engine.analyzers import driver_updates as an
from wop_engine.collectors import _wmi
from wop_engine.collectors import driver_updates as col
from wop_engine.core import errors
from wop_engine.knowledge.catalog import drivers as catalog
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_drivers as m

UHD = r"pci\ven_8086&dev_a7a8&subsys_171e1025"
GPU = r"PCI\VEN_10DE&DEV_25AC"


def upd(hw=UHD, version="32.0.101.6733", date="2025-04-02", cls="Video", model="Intel(R) UHD Graphics", provider="Intel Corporation", size=100):
    return {"title": f"X - {version}", "model": model, "wu_class": cls, "provider": provider, "date": date, "hardware_id": hw,
            "size_bytes": size, "version": version}


def dev(id, cls, hw, compat=(), name="Dispositivo"):
    return {"id": id, "name": name, "pnp_class": cls, "code": 0, "service": None, "manufacturer": None,
            "hardware_ids": [hw], "compatible_ids": list(compat)}


DEVICES = [dev("PCI\\UHD", "Display", UHD.upper(), name="Intel UHD"), dev("PCI\\GPU", "Display", GPU, name="RTX 3050")]
INSTALLED = {"PCI\\UHD": {"version": "31.0.101.4146", "date": "2023-02-21", "provider": "Intel"},
             "PCI\\GPU": {"version": "32.0.16.2124", "date": "2026-07-10", "provider": "NVIDIA"}}


# --------------------------------------------------------------------------- coleta


@pytest.mark.parametrize("title, version", [
    ("Intel Corporation - Display - 32.0.101.6733", "32.0.101.6733"), ("MediaTek, Inc. Net Driver Update (3.6.0.1441)", "3.6.0.1441"),
    ("Driver 2.0 - System - 1.0.3832.0", "1.0.3832.0"), ("Sem versão", None), (None, None)])
def test_version_from_title(title, version):
    assert col.version_from_title(title) == version


def test_error_messages_are_clear():
    assert "internet" in col.error_message(0x8024402C - 2**32) and "desativado" in col.error_message(0x80070422 - 2**32)
    assert "0x80241234" in col.error_message(0x80241234 - 2**32)


def test_hresult_prefers_the_inner_code():
    class E(Exception):
        pass
    assert col._hresult(E(-2147352567, "x", (0, None, None, None, 0, -2145107924), None)) == -2145107924
    assert col._hresult(E(-5, "x", None, None)) == -5


def test_module_never_downloads_or_installs():
    src = Path(col.__file__).read_text(encoding="utf-8")
    assert not re.search(r"CreateUpdate(Downloader|Installer)|\.(Install|Download|AcceptEula)\(|UpdateColl", src)


# --------------------------------------------------------------------------- comparação


@pytest.mark.parametrize("old, old_date, new, new_date, expected", [
    ("31.0.101.4146", "2023-02-21", "32.0.101.6733", "2025-04-02", True),
    ("10.29.0.11633", None, "10.29.0.12108", None, True),
    ("3.6.0.1441", "2026-08-21", "3.6.0.1441", "2026-08-21", False),
    ("3.7", "2026-09-01", "3.6", "2026-08-01", False),
    ("1168.20.729.2024", "2024-07-28", "10.70.1.1", "2025-07-28", None),  # numeração mudou: não afirmar nada
    ("10.1.36.7", "1968-07-17", "10.1.40.0", "2024-01-01", True),        # data simbólica não atrapalha
    (None, "2024-01-01", None, "2025-01-01", True), (None, None, "1.0", "2025-01-01", None)])
def test_is_newer(old, old_date, new, new_date, expected):
    assert an.is_newer({"version": old, "date": old_date}, new, new_date) is expected


def test_not_installed_is_not_called_outdated():
    assert an.is_newer(None, "1.0", "2025-01-01") is None
    i = an.analyze([upd(hw="pci\\outro")], DEVICES, INSTALLED)[0]
    assert i["status"] == "offered" and i["effect"] is None and "comparar" in i["note"]


def test_outdated_video_shows_both_versions_and_effect():
    i = an.analyze([upd()], DEVICES, INSTALLED)[0]
    assert i["status"] == "outdated" and i["class"] == "display" and "Jogos" in i["effect"] and i["note"] is None
    assert (i["installed_version"], i["installed_date"]) == ("31.0.101.4146", "2023-02-21")
    assert (i["available_version"], i["available_date"]) == ("32.0.101.6733", "2025-04-02")


def test_same_package_is_grouped_and_audio_wins_over_system():
    names = ["Intel® Smart Sound Technology for USB Audio", "Intel® Smart Sound Technology for Digital Microphones", "Intel® Smart Sound Technology BUS"]
    hws = ["intelaudio\\a", "intelaudio\\b", "pci\\ven_8086&dev_51ca&cc_0401"]
    devices = [dev(f"D{n}", c, h, compat) for n, (c, h, compat) in enumerate(
        [("System", hws[2], [r"PCI\CC_0401"]), ("MEDIA", hws[0], []), ("MEDIA", hws[1], [])])]
    installed = {f"D{n}": {"version": "10.29.0.11633", "date": "2024-11-19", "provider": "Intel"} for n in range(3)}
    out = an.analyze([upd(hw=h, version="10.29.0.12108", model=n, cls="OtherHardware") for h, n in zip(hws, names)], devices, installed)
    assert len(out) == 1 and out[0]["name"] == "Intel® Smart Sound Technology" and out[0]["components"] == names
    assert out[0]["class"] == "media" and out[0]["installed_version"] == "10.29.0.11633" and out[0]["size_bytes"] == 100


def test_extension_is_a_complement_not_outdated():
    devices = [dev("ACPI\\X", "System", "acpi\\ven_1025&dev_165f")]
    i = an.analyze([upd(hw="ACPI\\VEN_1025&DEV_165F", cls="Extension", model="Acer Agent", version="1.2.112.0")], devices,
                   {"ACPI\\X": {"version": "1.0.0.1", "date": "2020-01-01", "provider": "Acer"}})[0]
    assert i["status"] == "offered" and i["installed_version"] is None and "complemento" in i["note"]


def test_video_cards_without_offer_are_listed_with_the_public_version():
    cards = an.video_cards(DEVICES, INSTALLED, [upd()])
    assert [c["name"] for c in cards] == ["RTX 3050"] and cards[0]["version"] == "621.24" and cards[0]["support"]["key"] == "nvidia"
    assert an.friendly_version("intel", "31.0.101.4146") is None


def test_knowledge_outdated_texts():
    base = catalog()
    assert "default" in base["outdated"] and set(base["outdated"]) - {"default"} <= set(base["classes"])


# --------------------------------------------------------------------------- RPC


def call(method, params=None):
    return dispatch({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def wait_done():
    for _ in range(200):
        s = call("drivers.check_status")["result"]
        if s["state"] != "running":
            return s
        time.sleep(0.02)
    raise AssertionError("não terminou")


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    monkeypatch.setattr(m, "_check", m._idle())
    monkeypatch.setattr(m.collector, "read_devices", lambda: DEVICES)
    monkeypatch.setattr(m.collector, "read_installed", lambda: INSTALLED)


def test_check_only_runs_when_asked_and_only_once_at_a_time(monkeypatch):
    gate, runs = threading.Event(), []

    def search():
        runs.append(1)
        gate.wait(5)
        return {"updates": [upd()], "partial": False}
    monkeypatch.setattr(m.updates_collector, "search_updates", search)
    assert call("drivers.check_status")["result"]["state"] == "idle" and runs == []
    assert call("drivers.check_start")["result"]["state"] == "running"
    assert call("drivers.check_start")["result"]["state"] == "running"
    gate.set()
    s = wait_done()
    assert s["state"] == "done" and len(runs) == 1
    r = s["result"]
    assert r["summary"] == {"outdated": 1, "offered": 0} and r["video_cards"][0]["name"] == "RTX 3050" and not r["partial"]


@pytest.mark.parametrize("exc, text", [(col.UpdateSearchError("Sem resposta da Microsoft."), "Sem resposta"),
                                       (_wmi.WmiError("Acesso negado."), "Acesso negado"), (RuntimeError("segredo interno"), "inesperada")])
def test_failure_is_reported_never_as_all_good(monkeypatch, exc, text):
    def broken():
        raise exc
    monkeypatch.setattr(m.updates_collector, "search_updates", broken)
    call("drivers.check_start")
    s = wait_done()
    assert s["state"] == "error" and text in s["error"] and s["result"] is None and "segredo" not in s["error"]


def test_failed_recheck_keeps_no_stale_result(monkeypatch):
    monkeypatch.setattr(m.updates_collector, "search_updates", lambda: {"updates": [], "partial": True})
    call("drivers.check_start")
    assert wait_done()["result"]["partial"] is True

    def broken():
        raise col.UpdateSearchError("x")
    monkeypatch.setattr(m.updates_collector, "search_updates", broken)
    call("drivers.check_start")
    assert wait_done()["result"] is None


def test_check_takes_no_parameters():
    assert call("drivers.check_start", {"criteria": "x"})["error"]["code"] == errors.INVALID_PARAMS
