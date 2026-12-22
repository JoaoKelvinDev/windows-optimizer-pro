"""Drivers faltando ou com problema (Etapa D-1). Funções puras.

O diagnóstico vem do código que o próprio Windows dá ao dispositivo; nada é adivinhado. A exceção é o driver
básico de vídeo: o Windows o usa quando falta o do fabricante, sem marcar erro nenhum.
"""

from __future__ import annotations

from typing import Any

from ..knowledge.catalog import drivers as catalog

STATUS_LABEL = {"missing": "Faltando", "problem": "Com problema", "restart": "Precisa reiniciar", "disabled": "Desativado"}
SEVERITY_LABEL = {"high": "Alta", "medium": "Média", "low": "Baixa"}
_STATUS_ORDER = list(STATUS_LABEL)
_SEVERITY_ORDER = list(SEVERITY_LABEL)
VIRTUAL_PREFIXES = ("ROOT\\", "SWD\\")
HARDWARE_FAULT_CODES = {9, 33, 43}


def device_class(d: dict[str, Any]) -> str:
    """Tipo do dispositivo pela classe do Windows; sem classe (comum quando falta driver), pelos IDs do hardware."""
    base = catalog()
    known = base["pnp_classes"].get((d["pnp_class"] or "").lower())
    if known:
        return known
    ids = [i.upper() for i in (*d["compatible_ids"], *d["hardware_ids"], d["id"])]
    # do prefixo mais específico para o mais geral
    for prefix, cls in sorted(base["hardware_ids"], key=lambda x: -len(x[0])):
        if any(i.startswith(prefix) for i in ids):
            return cls
    return "unknown"


def is_generic_video(d: dict[str, Any]) -> bool:
    # ROOT\BASICDISPLAY existe em todo Windows; só conta quando ele controla uma placa de verdade
    return (d["service"] or "").lower() == "basicdisplay" and not d["id"].upper().startswith(VIRTUAL_PREFIXES)


def status_of(d: dict[str, Any]) -> tuple[str, str] | None:
    """(situação, motivo), ou None quando não há nada a mostrar."""
    base = catalog()
    if d["code"] == 0:
        return ("missing", base["generic_video"]) if is_generic_video(d) else None
    entry = base["codes"].get(str(d["code"]))
    if entry is None:
        return "problem", "O Windows informou um problema que o aplicativo não conhece."
    return None if entry["status"] == "ignore" else (entry["status"], entry["reason"])


def vendor_key(d: dict[str, Any]) -> str | None:
    ids = [i.upper() for i in (*d["hardware_ids"], d["id"])]
    return next((key for mark, key in catalog()["vendors"].items() if any(mark in i for i in ids)), None)


def maker_key(manufacturer: str | None) -> str | None:
    low = (manufacturer or "").lower()
    return next((key for prefix, key in catalog()["makers"] if low == prefix or low.startswith((prefix + " ", prefix + "-"))
                 or low.startswith(prefix) and len(prefix) > 2), None)


def _advice(status: str, cls: str, code: int, virtual: bool, support: str | None) -> str:
    site = f"no site da {support}" if support else "no site do fabricante do computador"
    if cls == "firmware":
        return (f"Não force a instalação. Se quiser atualizar a BIOS/UEFI, use a versão para o seu modelo exato {site}, "
                "com o computador na tomada. Uma atualização interrompida pode impedir o computador de ligar.")
    if status == "restart":
        return "Reinicie o computador e verifique de novo."
    if status == "disabled":
        if code == 29:
            return "Se você usa este dispositivo, ative-o na BIOS/UEFI. Se foi de propósito, não precisa fazer nada."
        return "Se foi de propósito, não precisa fazer nada. Para usar de novo, ative-o no Gerenciador de Dispositivos."
    if virtual:
        return "Este dispositivo foi criado por um programa. Atualize ou reinstale esse programa."
    if status == "missing":
        return f"Procure primeiro no Windows Update, em atualizações opcionais. Se não aparecer, baixe o driver {site}."
    extra = " Se o problema continuar, pode ser defeito no aparelho." if code in HARDWARE_FAULT_CODES else ""
    return f"Reinicie o computador. Se continuar, reinstale o driver pelo Windows Update ou {site}.{extra}"


def analyze(d: dict[str, Any], installed: dict[str, Any] | None, computer: dict[str, Any]) -> dict[str, Any] | None:
    found = status_of(d)
    if found is None:
        return None
    status, reason = found
    base = catalog()
    cls = device_class(d)
    if cls == "firmware" and d["code"] == 10:
        reason = "O Windows tem este pacote de atualização de firmware, mas não conseguiu iniciá-lo."
    info = base["classes"][cls]
    virtual = d["id"].upper().startswith(VIRTUAL_PREFIXES)
    effects, error, severity = list(info["effects"]), info["error"], info["severity"]
    if virtual and cls != "software":
        effects, error = list(base["classes"]["software"]["effects"]), None
    if virtual or status in ("disabled", "restart"):
        severity = "low"

    # placa de vídeo e afins: site do fabricante da peça; o resto, site do fabricante do computador
    vendor, maker = vendor_key(d), maker_key(computer.get("manufacturer"))
    order = (maker, vendor) if cls in ("firmware", "system") else (vendor, maker)
    keys = [] if virtual else list(dict.fromkeys(k for k in order if k and not (cls == "firmware" and k != maker)))
    support = [{"key": k, "label": base["support"][k]["label"]} for k in keys]

    evidence = [f"Código do Windows: {d['code']}." if d["code"] else "Driver em uso: BasicDisplay (básico do Windows)."]
    if installed:
        evidence.append("Driver instalado: " + ", ".join(
            x for x in (installed["provider"], f"versão {installed['version']}" if installed["version"] else None) if x) + ".")
    if cls == "firmware" and computer.get("bios"):
        evidence.append(f"Versão da BIOS em uso: {computer['bios']}.")
    return {
        "id": d["id"], "name": d["name"] or "Dispositivo desconhecido", "class": cls, "class_label": info["label"],
        "status": status, "status_label": STATUS_LABEL[status], "severity": severity, "severity_label": SEVERITY_LABEL[severity],
        "code": d["code"], "reason": reason, "effects": effects, "error_hint": error,
        "advice": _advice(status, cls, d["code"], virtual, support[0]["label"] if support else None),
        "support": support, "evidence": evidence, "hardware_id": next(iter(d["hardware_ids"]), None),
        "manufacturer": d["manufacturer"], "virtual": virtual,
    }


def sort_key(item: dict[str, Any]) -> tuple[int, int, str]:
    return _STATUS_ORDER.index(item["status"]), _SEVERITY_ORDER.index(item["severity"]), item["name"].lower()
