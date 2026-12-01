"""Etapa 1B: coleta de hardware/Windows.

Parte dos testes roda contra a máquina real (sem mocks), como exige a spec.
A outra parte simula falhas para garantir que nada é inventado nem quebra a coleta.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import psutil
import pytest

from wop_engine.collectors import _fields, _wmi
from wop_engine.collectors import system_info as si
from wop_engine.rpc import dispatch


def assert_field(f: Any, path: str) -> None:
    """Todo campo é {value, source} ou {value: None, reason}. Percorre listas e dicts aninhados."""
    assert isinstance(f, dict), f"{path} não é um campo: {f!r}"
    assert "value" in f, f"{path} sem 'value'"
    if f["value"] is None:
        assert f.get("reason"), f"{path} indisponível sem motivo"
        return
    assert f.get("source"), f"{path} sem fonte"
    v = f["value"]
    if isinstance(v, list):
        for i, item in enumerate(v):
            if isinstance(item, dict):
                for k, sub in item.items():
                    assert_field(sub, f"{path}[{i}].{k}")
    elif isinstance(v, dict):
        for k, sub in v.items():
            assert_field(sub, f"{path}.{k}")


def walk_sections(info: dict) -> None:
    for name in si.SECTIONS:
        section = info[name]
        if "value" in section:  # seção é um campo (lista/objeto)
            assert_field(section, name)
        else:  # seção é um grupo de campos
            for k, f in section.items():
                assert_field(f, f"{name}.{k}")


# ------------------------------------------------------------------ máquina real

@pytest.fixture(scope="module")
def real_info():
    return si.collect_system_info()


def test_real_collection_structure(real_info):
    assert real_info["errors"] == []
    walk_sections(real_info)


def test_real_values_are_consistent(real_info):
    assert "Windows" in real_info["os"]["name"]["value"]
    assert real_info["cpu"]["threads"]["value"] == psutil.cpu_count()
    assert real_info["memory"]["total_bytes"]["value"] == psutil.virtual_memory().total
    mounts = [v["mountpoint"]["value"] for v in real_info["volumes"]["value"]]
    assert any(m.upper().startswith("C:") for m in mounts)


def test_no_personal_identifiers_collected(real_info):
    """Spec 15: não coletar dados pessoais desnecessários."""
    import getpass
    import os
    import platform

    flat = repr(real_info).lower()
    assert getpass.getuser().lower() not in flat
    assert platform.node().lower() not in flat
    assert os.environ.get("COMPUTERNAME", "§").lower() not in flat
    assert "serialnumber" not in flat


def test_rpc_system_info():
    resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "system.info"})
    assert "result" in resp and resp["result"]["os"]["name"]["value"]


def test_wmi_rejects_non_select():
    for bad in ["DELETE FROM Win32_Process", "SELECT * FROM Win32_Process; DROP", "CALL x"]:
        with pytest.raises(ValueError):
            _wmi.query("root\\cimv2", bad)


# ------------------------------------------------------------------ falhas simuladas

def test_wmi_down_everything_degrades_honestly(monkeypatch):
    def broken(*_a, **_k):
        raise _wmi.WmiError("Consulta WMI indisponível neste computador.")

    monkeypatch.setattr(_wmi, "query", broken)
    info = si.collect_system_info()
    assert info["errors"] == []
    walk_sections(info)
    # psutil e Registro continuam funcionando como fonte alternativa
    assert info["cpu"]["threads"]["value"] == psutil.cpu_count()
    assert "Registro" in info["cpu"]["model"]["source"]
    assert "Windows" in info["os"]["name"]["value"]
    # o que depende só de WMI fica indisponível, com motivo
    assert info["physical_disks"]["value"] is None
    assert info["gpus"]["value"] is None
    assert info["memory"]["modules"]["value"] is None
    assert "WMI" in info["board"]["board_model"]["reason"]


def test_unexpected_exception_isolated_to_section(monkeypatch):
    def boom():
        raise RuntimeError("x")

    monkeypatch.setitem(si.SECTIONS, "gpus", boom)
    info = si.collect_system_info()
    assert info["gpus"]["value"] is None and info["gpus"]["reason"]
    assert info["errors"] == [{"section": "gpus", "error": "RuntimeError"}]
    assert info["cpu"]["model"]["value"]  # as outras seções seguem


def test_volume_access_denied(monkeypatch):
    part = SimpleNamespace(device="Z:\\", mountpoint="Z:\\", fstype="NTFS", opts="rw,fixed")
    monkeypatch.setattr(psutil, "disk_partitions", lambda all=False: [part])

    def denied(_p):
        raise PermissionError(5, "Acesso negado")

    monkeypatch.setattr(psutil, "disk_usage", denied)
    vol = si.collect_volumes()["value"][0]
    assert vol["free_bytes"] == {"value": None, "source": vol["free_bytes"]["source"], "reason": "Acesso negado."}


def test_no_battery(monkeypatch):
    monkeypatch.setattr(psutil, "sensors_battery", lambda: None)
    b = si.collect_battery()
    assert b["value"] is None and "Nenhuma bateria" in b["reason"]


# ------------------------------------------------------------------ regras de interpretação

@pytest.mark.parametrize(
    "media,bus,expected",
    [(4, 17, "NVMe"), (0, 17, "NVMe"), (4, 11, "SSD"), (3, 11, "HDD"), (0, 11, None), (None, None, None)],
)
def test_classify_disk(media, bus, expected):
    assert si.classify_disk(media, bus)[0] == expected


def test_gpu_memory_rules():
    reg_map = {"GPU X": 8 * 2**30}
    assert si.gpu_memory("GPU X", 2**32 - 1, reg_map)["value"] == 8 * 2**30  # Registro vence a WMI
    capped = si.gpu_memory("GPU Y", si.WMI_VRAM_CAP, {})
    assert capped["value"] is None and "4 GB" in capped["reason"]          # não exibe valor saturado
    assert si.gpu_memory("GPU Y", 2 * 2**30, {})["value"] == 2 * 2**30
    assert si.gpu_memory("GPU Y", 0, {})["value"] is None


@pytest.mark.parametrize("raw", ["To be filled by O.E.M.", "Default string", "  ", None])
def test_oem_placeholders_are_not_shown(raw):
    assert _fields.text(raw, "x")["value"] is None


def test_temperature_implausible_discarded(monkeypatch):
    rows = [{"InstanceName": "TZ0", "CurrentTemperature": 2732}, {"InstanceName": "TZ1", "CurrentTemperature": 3232}]
    monkeypatch.setattr(_wmi, "query", lambda *_a: rows)
    t = si.collect_temperatures()
    # 2732 → 0 °C (implausível, descartado); 3232 → 50,05 °C
    assert [r["celsius"]["value"] for r in t["value"]] == [pytest.approx(50.05, abs=0.1)]
