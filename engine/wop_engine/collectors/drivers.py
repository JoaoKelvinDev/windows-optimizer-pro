"""Dispositivos e seus drivers (Etapa D-1). SOMENTE LEITURA.

Usa os mesmos dados do Gerenciador de Dispositivos, por WMI e sem administrador:
- Win32_PnPEntity: dispositivos e o código de problema que o Windows dá a cada um;
- Win32_PnPSignedDriver: versão, data e fornecedor do driver instalado;
- Win32_ComputerSystem e Win32_BIOS: fabricante, modelo e versão da BIOS em uso.
"""

from __future__ import annotations

from typing import Any

from . import _wmi
from ._fields import OEM_PLACEHOLDERS

CIMV2 = "root\\cimv2"

DEVICES_WQL = ("SELECT Name, DeviceID, PNPClass, ConfigManagerErrorCode, Present, Service, Manufacturer, HardwareID, CompatibleID "
               "FROM Win32_PnPEntity")
DRIVERS_WQL = "SELECT DeviceID, DriverVersion, DriverDate, DriverProviderName FROM Win32_PnPSignedDriver"
COMPUTER_WQL = "SELECT Manufacturer, Model FROM Win32_ComputerSystem"
BIOS_WQL = "SELECT SMBIOSBIOSVersion FROM Win32_BIOS"


def _text(value: Any) -> str | None:
    s = str(value or "").strip()
    return None if s.lower() in OEM_PLACEHOLDERS else s


def _date(value: Any) -> str | None:
    """Data CIM (20230221000000.000000-000) → 2023-02-21."""
    s = str(value or "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 and s[:8].isdigit() else None


def _ids(value: Any) -> list[str]:
    return [str(v) for v in value] if isinstance(value, (list, tuple)) else []


def read_devices() -> list[dict[str, Any]]:
    """Dispositivos presentes. Levanta WmiError se o Windows não responder."""
    out = []
    for r in _wmi.query(CIMV2, DEVICES_WQL):
        if r.get("Present") is False or not r.get("DeviceID"):
            continue
        out.append({
            "id": str(r["DeviceID"]), "name": _text(r.get("Name")), "pnp_class": _text(r.get("PNPClass")),
            "code": int(r.get("ConfigManagerErrorCode") or 0), "service": _text(r.get("Service")),
            "manufacturer": _text(r.get("Manufacturer")),
            "hardware_ids": _ids(r.get("HardwareID")), "compatible_ids": _ids(r.get("CompatibleID")),
        })
    return out


def read_installed() -> dict[str, dict[str, Any]]:
    """Driver instalado por dispositivo (chave: DeviceID em maiúsculas)."""
    return {
        str(r["DeviceID"]).upper(): {"version": _text(r.get("DriverVersion")), "date": _date(r.get("DriverDate")),
                                     "provider": _text(r.get("DriverProviderName"))}
        for r in _wmi.query(CIMV2, DRIVERS_WQL) if r.get("DeviceID") and r.get("DriverVersion")
    }


def read_computer() -> dict[str, str | None]:
    out: dict[str, str | None] = {"manufacturer": None, "model": None, "bios": None}
    try:
        cs = next(iter(_wmi.query(CIMV2, COMPUTER_WQL)), {})
        out["manufacturer"], out["model"] = _text(cs.get("Manufacturer")), _text(cs.get("Model"))
        out["bios"] = _text(next(iter(_wmi.query(CIMV2, BIOS_WQL)), {}).get("SMBIOSBIOSVersion"))
    except _wmi.WmiError:
        pass  # só enriquece a tela; os dispositivos são o que importa
    return out
