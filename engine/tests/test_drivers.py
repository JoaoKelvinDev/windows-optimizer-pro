"""Tela Drivers (Etapa D-1): faltando, com problema e o que pode dar errado."""

from __future__ import annotations

import pytest

from wop_engine.analyzers import drivers as an
from wop_engine.collectors import _wmi
from wop_engine.collectors import drivers as col
from wop_engine.core import errors
from wop_engine.knowledge.catalog import drivers as catalog
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_drivers as m

ACER = {"manufacturer": "Acer", "model": "Nitro", "bios": "V1.26"}


def dev(code=0, *, id=r"PCI\VEN_1234&DEV_1\1", name="Dispositivo", cls=None, service=None, hw=(), compat=()):
    return {"id": id, "name": name, "pnp_class": cls, "code": code, "service": service, "manufacturer": None,
            "hardware_ids": list(hw), "compatible_ids": list(compat)}


def call(method, params=None):
    return dispatch({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


@pytest.fixture(autouse=True)
def no_cache(monkeypatch):
    monkeypatch.setattr(m, "_snapshot", None)


# --------------------------------------------------------------------------- análise


def test_healthy_and_disconnected_devices_are_not_listed():
    for code in (0, 45, 46, 47):
        assert an.analyze(dev(code, cls="Net"), None, ACER) is None


@pytest.mark.parametrize("code, status", [(28, "missing"), (1, "missing"), (18, "missing"), (10, "problem"), (43, "problem"),
                                          (39, "problem"), (52, "problem"), (14, "restart"), (22, "disabled"), (999, "problem")])
def test_status_by_windows_code(code, status):
    i = an.analyze(dev(code, cls="Net"), None, ACER)
    assert i["status"] == status and i["reason"] and f"{code}" in i["evidence"][0]
    assert i["severity"] == ("low" if status in ("restart", "disabled") else "high")


def test_missing_video_driver_explains_programs_that_fail():
    i = an.analyze(dev(28, name="Controlador de vídeo", hw=[r"PCI\VEN_10DE&DEV_25AC"], compat=[r"PCI\CC_030000", r"PCI\CC_0300"]), None, ACER)
    assert i["class"] == "display" and i["severity"] == "high"
    assert "Jogos" in i["effects"][0] and "DirectX" in i["error_hint"]
    assert [s["key"] for s in i["support"]] == ["nvidia", "acer"] and "site da NVIDIA" in i["advice"]


def test_basic_display_driver_counts_as_missing_only_on_a_real_card():
    real = an.analyze(dev(0, id=r"PCI\VEN_1002&DEV_1\1", cls="Display", service="BasicDisplay"), None, ACER)
    assert real["status"] == "missing" and "driver básico" in real["reason"] and real["support"][0]["key"] == "amd"
    assert an.analyze(dev(0, id=r"ROOT\BASICDISPLAY\0000", cls="System", service="BasicDisplay"), None, ACER) is None


@pytest.mark.parametrize("compat, expected", [
    (r"PCI\CC_0280", "net"), (r"PCI\CC_0403", "media"), (r"PCI\CC_0C0330", "usb"), (r"PCI\CC_0C05", "system"),
    (r"USB\Class_E0&SubClass_01&Prot_01", "bluetooth"), (r"USB\Class_0E&SubClass_03", "camera"), (r"USB\Class_FF", "unknown")])
def test_class_from_hardware_ids_when_windows_has_no_class(compat, expected):
    assert an.device_class(dev(28, id="X\\1", compat=[compat])) == expected


def test_firmware_never_suggests_forcing_and_shows_bios_in_use():
    i = an.analyze(dev(10, id="UEFI\\RES_{X}\\0", name="Acer Inc. System Firmware V1.60", cls="Firmware"),
                   {"version": "1.0.60.0", "date": "2026-08-03", "provider": "Insyde Software"}, ACER)
    assert i["severity"] == "low" and i["advice"].startswith("Não force") and "Acer" in i["advice"]
    assert "Versão da BIOS em uso: V1.26." in i["evidence"] and "versão 1.0.60.0" in i["evidence"][1]


def test_virtual_device_is_low_severity_and_points_to_the_program():
    i = an.analyze(dev(28, id=r"ROOT\NET\0001", cls="Net"), None, ACER)
    assert i["severity"] == "low" and "programa" in i["advice"] and i["support"] == [] and i["error_hint"] is None


@pytest.mark.parametrize("name, key", [("Acer", "acer"), ("HP", "hp"), ("Hewlett-Packard", "hp"), ("Dell Inc.", "dell"),
                                       ("LENOVO", "lenovo"), ("ASUSTeK COMPUTER INC.", "asus"), ("Micro-Star International", "msi"),
                                       ("HPE Ltda", None), ("Positivo", None), (None, None)])
def test_maker(name, key):
    assert an.maker_key(name) == key


def test_unknown_maker_still_gives_advice():
    i = an.analyze(dev(28, cls="Net"), None, {"manufacturer": None, "model": None, "bios": None})
    assert i["support"] == [] and "site do fabricante do computador" in i["advice"]


# --------------------------------------------------------------------------- base curada


def test_knowledge_is_consistent():
    base = catalog()
    classes = set(base["classes"])
    assert {c for c in base["pnp_classes"].values()} | {c for _, c in base["hardware_ids"]} <= classes
    assert all(p == p.upper() for p, _ in base["hardware_ids"])
    assert all(c["severity"] in an.SEVERITY_LABEL and c["effects"] for c in base["classes"].values())
    assert all(c["status"] in (*an.STATUS_LABEL, "ignore") and c["reason"].endswith(".") for c in base["codes"].values())
    assert {*base["vendors"].values(), *(k for _, k in base["makers"])} <= set(base["support"])
    assert all(s["url"].startswith("https://") for s in base["support"].values())


# --------------------------------------------------------------------------- coleta e RPC


def fake_wmi(devices, calls=None):
    def query(_ns, wql):
        if calls is not None:
            calls.append(wql)
        if wql == col.DEVICES_WQL:
            return devices
        if wql == col.DRIVERS_WQL:
            return [{"DeviceID": "pci\\a", "DriverVersion": "1.2", "DriverDate": "20230221000000.000000-000", "DriverProviderName": "Intel"}]
        return [{"Manufacturer": "Acer", "Model": "Nitro", "SMBIOSBIOSVersion": "V1.26"}]
    return query


def row(id_, code, present=True, **over):
    return {"Name": id_, "DeviceID": id_, "PNPClass": "Net", "ConfigManagerErrorCode": code, "Present": present, "Service": None,
            "Manufacturer": None, "HardwareID": None, "CompatibleID": None, **over}


def test_rpc_list_summary_order_and_cache(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(_wmi, "query", fake_wmi([row("PCI\\OK", 0), row("PCI\\A", 10), row("PCI\\B", 28), row("PCI\\C", 22),
                                                 row("PCI\\GONE", 28, present=False)], calls))
    r = call("drivers.list")["result"]
    assert r["summary"] == {"checked": 4, "missing": 1, "problem": 1, "restart": 0, "disabled": 1}
    assert [i["id"] for i in r["items"]] == ["PCI\\B", "PCI\\A", "PCI\\C"]
    assert "Intel, versão 1.2" in r["items"][1]["evidence"][1]
    n = len(calls)
    call("drivers.list")
    assert len(calls) == n
    call("drivers.list", {"refresh": True})
    assert len(calls) == 2 * n


def test_rpc_all_fine_skips_the_slow_query(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(_wmi, "query", fake_wmi([row("PCI\\OK", 0)], calls))
    r = call("drivers.list")["result"]
    assert r["items"] == [] and r["summary"]["checked"] == 1 and col.DRIVERS_WQL not in calls


def test_rpc_wmi_failure_is_an_error_not_an_empty_list(monkeypatch):
    def broken(*_a):
        raise _wmi.WmiError("Consulta WMI indisponível neste computador.")
    monkeypatch.setattr(_wmi, "query", broken)
    r = call("drivers.list")
    assert r["error"]["code"] == errors.NOT_AVAILABLE and "dispositivos" in r["error"]["message"]


def test_open_only_accepts_known_targets(monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(m.os, "startfile", opened.append, raising=False)
    assert call("drivers.open", {"target": "windows_update"})["result"] == {"opened": "windows_update"}
    call("drivers.open", {"target": "nvidia"})
    assert opened == ["ms-settings:windowsupdate-optionalupdates", "https://www.nvidia.com/pt-br/drivers/"]
    for bad in ("https://exemplo.com", "calc.exe", "", "NVIDIA"):
        assert call("drivers.open", {"target": bad})["error"]["code"] == errors.INVALID_PARAMS
    assert len(opened) == 2


def test_real_computer_reads_devices():
    r = call("drivers.list")["result"]
    assert r["summary"]["checked"] > 20 and all(i["effects"] and i["advice"] for i in r["items"])
