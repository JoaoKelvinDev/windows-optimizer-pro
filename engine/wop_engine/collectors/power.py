"""Energia (Etapa 3C). SOMENTE LEITURA: plano e modo de energia ativos, bateria e desgaste.

Plano/modo via powrprof (PowerGetActiveScheme, PowerGetActualOverlayScheme); bateria via psutil e,
para capacidade e ciclos, as classes WMI root\\wmi do driver de bateria ACPI (quando expostas).
"""

from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes
from typing import Any

import psutil

from ..core.logging_setup import get_logger
from . import _wmi

log = get_logger("collectors.power")

WMI_NS = "root\\wmi"

# Modo de energia (Configurações > Sistema > Energia). Zero = "Equilibrado"/recomendado.
OVERLAYS = {
    "00000000-0000-0000-0000-000000000000": ("balanced", "Equilibrado"),
    "961cc777-2547-4f9d-8174-7d86181b8a7a": ("efficiency", "Melhor eficiência de energia"),
    "3af9b8d9-7c97-431d-ad78-34a8bfea439f": ("better_performance", "Melhor desempenho"),
    "ded574b5-45a0-4f42-8737-46345c09c238": ("best_performance", "Máximo desempenho"),
}
KNOWN_SCHEMES = {
    "381b4222-f694-41f0-9685-ff5bb260df2e": "Equilibrado",
    "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "Alto desempenho",
    "a1841308-3541-4fab-bc81-f71556f20b4a": "Economia de energia",
    "e9a42b02-d5df-448d-aa00-03f14749eb61": "Desempenho máximo",
}


class _GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]


def _guid_str(g: _GUID) -> str:
    return str(uuid.UUID(bytes_le=bytes(g.b)))


def power_plan() -> dict[str, Any]:
    try:
        pp = ctypes.windll.powrprof
        ptr = ctypes.c_void_p()
        if pp.PowerGetActiveScheme(None, ctypes.byref(ptr)) != 0:
            raise OSError("PowerGetActiveScheme falhou")
        try:
            guid = _guid_str(ctypes.cast(ptr, ctypes.POINTER(_GUID)).contents)
            buf = ctypes.create_string_buffer(1024)
            size = wintypes.DWORD(1024)
            name = ctypes.wstring_at(buf) if pp.PowerReadFriendlyName(None, ptr, None, None, buf, ctypes.byref(size)) == 0 else None
        finally:
            ctypes.windll.kernel32.LocalFree(ptr)
        overlay = None
        try:
            o = _GUID()
            if pp.PowerGetActualOverlayScheme(ctypes.byref(o)) == 0:
                overlay = _guid_str(o)
        except AttributeError:
            pass  # Windows sem modo de energia
        mode = OVERLAYS.get(overlay or "", (None, None))
        return {"scheme_guid": guid, "scheme_name": name or KNOWN_SCHEMES.get(guid, "Plano personalizado"),
                "overlay_guid": overlay, "mode": mode[0], "mode_label": mode[1], "error": None}
    except (AttributeError, OSError) as exc:
        return {"scheme_guid": None, "scheme_name": None, "overlay_guid": None, "mode": None, "mode_label": None,
                "error": f"Plano de energia indisponível: {exc}"}


def battery() -> dict[str, Any]:
    try:
        b = psutil.sensors_battery()
    except Exception as exc:
        return {"present": None, "error": f"Leitura da bateria falhou: {exc}"}
    if b is None:
        return {"present": False, "error": None}
    out: dict[str, Any] = {"present": True, "percent": round(b.percent, 1), "plugged_in": b.power_plugged,
                           "design_mwh": None, "full_mwh": None, "wear_percent": None, "cycles": None, "error": None}
    try:
        full = _wmi.query(WMI_NS, "SELECT FullChargedCapacity FROM BatteryFullChargedCapacity")
        design = _wmi.query(WMI_NS, "SELECT DesignedCapacity FROM BatteryStaticData")
        if full and design and design[0].get("DesignedCapacity"):
            f, d = int(full[0]["FullChargedCapacity"]), int(design[0]["DesignedCapacity"])
            out.update(design_mwh=d, full_mwh=f, wear_percent=round(max(0.0, (1 - f / d) * 100), 1))
        cyc = _wmi.query(WMI_NS, "SELECT CycleCount FROM BatteryCycleCount")
        if cyc and cyc[0].get("CycleCount"):
            out["cycles"] = int(cyc[0]["CycleCount"])
    except Exception as exc:  # muitos drivers não expõem essas classes
        log.info("Capacidade da bateria indisponível: %s", exc)
        out["error"] = "O driver da bateria não informa capacidade de projeto e atual."
    return out


def collect_power() -> dict[str, Any]:
    return {"plan": power_plan(), "battery": battery()}
