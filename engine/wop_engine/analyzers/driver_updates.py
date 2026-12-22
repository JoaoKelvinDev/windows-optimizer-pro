"""Compara os drivers instalados com os oferecidos pelo Windows Update (Etapa D-2). Funções puras.

"Desatualizado" só quando há versão mais nova confirmada pela comparação. Idade sozinha não conta: um driver
antigo pode ser o mais recente para aquela peça.
"""

from __future__ import annotations

import re
from typing import Any

from ..knowledge.catalog import drivers as catalog
from .drivers import device_class, vendor_key

_WU_CLASSES = {"video": "display", "sound": "media", "networking": "net", "printers": "printer"}
_VAGUE = ("system", "software", "unknown")
VIDEO_VENDORS = ("nvidia", "amd", "intel")


def version_tuple(v: str | None) -> tuple[int, ...] | None:
    if not v or not re.fullmatch(r"\d+(\.\d+)*", v):
        return None
    parts = [int(x) for x in v.split(".")]
    return tuple(parts + [0] * (4 - len(parts)))


def real_date(date: str | None) -> str | None:
    """Intel e Microsoft gravam datas simbólicas (1968, 2006) em drivers genéricos; não servem para comparar."""
    return date if date and date >= "2007" else None


def is_newer(installed: dict[str, Any] | None, version: str | None, date: str | None) -> bool | None:
    """True/False, ou None quando não dá para comparar com segurança."""
    if not installed:
        return None
    old_v, new_v = version_tuple(installed.get("version")), version_tuple(version)
    old_d, new_d = real_date(installed.get("date")), real_date(date)
    if old_v and new_v:
        if new_v == old_v:
            return False
        if old_d and new_d and new_d != old_d and (new_v > old_v) != (new_d > old_d):
            return None  # versão e data discordam: o fabricante mudou a numeração
        return new_v > old_v
    return new_d > old_d if old_d and new_d else None


def friendly_version(vendor: str | None, version: str | None) -> str | None:
    """A NVIDIA divulga 621.24 para o driver 32.0.16.2124: são os cinco últimos dígitos."""
    t = version_tuple(version)
    if vendor != "nvidia" or t is None or len(t) != 4:
        return None
    digits = f"{t[2]}{t[3]:04d}"[-5:]
    return f"{digits[:3]}.{digits[3:]}" if len(digits) == 5 else None


def match_device(hardware_id: str, devices: list[dict[str, Any]]) -> dict[str, Any] | None:
    hid = hardware_id.lower()
    if not hid:
        return None
    for key in ("hardware_ids", "compatible_ids"):
        for d in devices:
            if any(i.lower() == hid for i in d[key]):
                return d
    return None


def update_class(u: dict[str, Any], device: dict[str, Any] | None) -> str:
    """Componentes de áudio e afins vêm como "Sistema" no Windows; os IDs do hardware dizem melhor o que são."""
    by_hw = device_class({"pnp_class": None, "id": u["hardware_id"], "hardware_ids": [u["hardware_id"]],
                          "compatible_ids": device["compatible_ids"] if device else []})
    if by_hw not in _VAGUE:
        return by_hw
    by_windows = device_class(device) if device else "unknown"
    if by_windows != "unknown":
        return by_windows
    return _WU_CLASSES.get(u["wu_class"].lower(), by_hw)


def _group_name(names: list[str]) -> str:
    """Início comum dos nomes ("Intel® Smart Sound Technology"), se ele disser algo; senão, o primeiro nome."""
    words = [n.split() for n in names]
    common = []
    for col in zip(*words):
        if len(set(col)) > 1:
            break
        common.append(col[0])
    while common and common[-1].lower() in ("for", "de", "para", "-"):
        common.pop()
    return " ".join(common) if len(common) >= 2 else names[0]


def analyze(updates: list[dict[str, Any]], devices: list[dict[str, Any]], installed: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Um item por pacote: componentes do mesmo fornecedor, versão e data ficam juntos."""
    base = catalog()
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for u in updates:
        device = match_device(u["hardware_id"], devices)
        current = installed.get(device["id"].upper()) if device else None
        extension = u["wu_class"].lower() == "extension"
        # um complemento não substitui o driver do dispositivo: comparar com ele daria resultado falso
        newer = None if extension else is_newer(current, u["version"], u["date"])
        status = "outdated" if newer else "offered"
        part = {"u": u, "current": None if extension else current, "extension": extension, "newer": newer,
                "class": update_class(u, device), "name": u["model"] or (device or {}).get("name") or u["title"]}
        groups.setdefault((status, extension, (u["provider"] or "").lower(), u["version"] or u["title"], u["date"]), []).append(part)

    items = []
    for (status, extension, *_), parts in groups.items():
        first = parts[0]
        u = first["u"]
        cls = next((p["class"] for p in parts if p["class"] not in _VAGUE), first["class"])
        olds = {(p["current"]["version"], real_date(p["current"]["date"])) for p in parts if p["current"]}
        old = next(iter(olds)) if len(olds) == 1 else None
        if status == "outdated":
            note = None
        elif extension:
            note = "É um complemento do fabricante, instalado junto com o driver principal. Não dá para comparar a versão."
        elif first["newer"] is False:
            note = "A versão oferecida não é mais nova que a instalada."
        else:
            note = "Não foi possível comparar com a versão instalada."
        items.append({
            "id": f"{status}|{u['hardware_id']}|{u['version']}", "name": _group_name([p["name"] for p in parts]),
            "status": status, "class": cls, "class_label": base["classes"][cls]["label"], "provider": u["provider"],
            "installed_version": old[0] if old else None, "installed_date": old[1] if old else None,
            "available_version": u["version"], "available_date": u["date"],
            "size_bytes": max((p["u"]["size_bytes"] or 0 for p in parts), default=0) or None,
            "components": [p["name"] for p in parts] if len(parts) > 1 else [],
            "effect": base["outdated"].get(cls, base["outdated"]["default"]) if status == "outdated" else None, "note": note,
        })
    order = list(base["classes"])
    items.sort(key=lambda i: (i["status"] != "outdated", order.index(i["class"]), i["name"].lower()))
    return items


def video_cards(devices: list[dict[str, Any]], installed: dict[str, dict[str, Any]], updates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Placas de vídeo sem oferta no Windows Update: ele costuma ficar atrás do site do fabricante."""
    offered = {d["id"] for u in updates if (d := match_device(u["hardware_id"], devices))}
    out = []
    for d in devices:
        vendor = vendor_key(d)
        current = installed.get(d["id"].upper())
        if (d["pnp_class"] or "").lower() != "display" or vendor not in VIDEO_VENDORS or d["id"] in offered or not current:
            continue
        out.append({"name": d["name"] or "Placa de vídeo", "version": friendly_version(vendor, current["version"]) or current["version"],
                    "date": real_date(current["date"]), "support": {"key": vendor, "label": catalog()["support"][vendor]["label"]}})
    return out
