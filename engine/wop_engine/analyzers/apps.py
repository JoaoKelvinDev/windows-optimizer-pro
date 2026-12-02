"""Classificação de aplicativos instalados (spec 3.3). SOMENTE LEITURA.

Regras da especificação respeitadas aqui:
- nunca considerar um aplicativo desnecessário por ser antigo, grande ou pouco conhecido;
- toda classificação traz as evidências usadas;
- desinstalar só pelo mecanismo oficial (executado apenas na Fase 4, com dupla confirmação).
"""

from __future__ import annotations

import re
from typing import Any

from ..collectors.apps import is_within

CATEGORIES = {
    "third_party": "Aplicativo de terceiros",
    "microsoft": "Aplicativo da Microsoft",
    "windows": "Componente do Windows",
    "runtime": "Runtime ou biblioteca",
    "driver": "Driver ou software de hardware",
}

RUNTIME_RE = re.compile(
    r"visual c\+\+|redistributable|\bruntime\b|\.net\b|directx|webview2|xna framework|\bopenal\b|physx"
    r"|vulkan run|java\(tm\)|visual basic/c\+\+",
    re.I,
)
DRIVER_RE = re.compile(r"\bdriver\b|\bbus driver\b|chipset|firmware", re.I)

RECOMMENDATIONS = {
    "third_party": (
        "Programa instalado por você ou pelo fabricante do computador. Se não usa mais, pode ser removido "
        "pelo desinstalador oficial. Tamanho, data de instalação ou fabricante pouco conhecido, sozinhos, "
        "não indicam que ele seja desnecessário."
    ),
    "microsoft": (
        "Aplicativo da Microsoft. Alguns acompanham o Windows ou o Office e são usados por outros recursos; "
        "remova apenas se tiver certeza de que não usa."
    ),
    "windows": "Componente do Windows. Não é recomendado remover.",
    "runtime": (
        "Biblioteca usada por outros programas para funcionar. Removê-la pode impedir jogos e aplicativos de "
        "abrir. Várias versões instaladas ao mesmo tempo é normal: cada programa usa a sua."
    ),
    "driver": (
        "Driver ou software de hardware. Removê-lo pode fazer um dispositivo parar de funcionar. Para corrigir "
        "problemas, prefira atualizar pelo site do fabricante."
    ),
}


def classify(app: dict[str, Any]) -> tuple[str, list[str]]:
    name = app["name"]
    publisher = (app.get("publisher") or "").lower()
    evidence: list[str] = []
    if app["source"] == "appx" and app.get("appx_signature") == "System":
        evidence.append("Pacote assinado como parte do sistema operacional (SignatureKind = System).")
        return "windows", evidence
    if DRIVER_RE.search(name):
        evidence.append(f"O nome indica driver ou software de hardware: \"{name}\".")
        return "driver", evidence
    if RUNTIME_RE.search(name):
        evidence.append(f"O nome indica um runtime ou biblioteca compartilhada: \"{name}\".")
        return "runtime", evidence
    if name.lower().startswith("microsoft windows") and (not publisher or publisher.startswith("microsoft")):
        evidence.append("Nome de componente do Windows" + (" registrado pela Microsoft." if publisher else " (sem fabricante registrado)."))
        return "windows", evidence
    if publisher.startswith("microsoft"):
        evidence.append(f"Fabricante registrado: {app['publisher']}.")
        return "microsoft", evidence
    if app.get("publisher"):
        evidence.append(f"Fabricante registrado: {app['publisher']}.")
    else:
        evidence.append("Nenhum fabricante registrado (comum em instaladores simples; não indica problema).")
    return "third_party", evidence


def app_type(app: dict[str, Any]) -> str:
    if app["source"] == "appx":
        return "Pacote do sistema" if app.get("appx_signature") == "System" else "App da Microsoft Store"
    kind = app["uninstall"]["kind"]
    return {
        "msi": "Programa tradicional (instalador MSI)",
        "winget": "Programa tradicional (instalado pelo winget)",
        "launcher": "Programa gerenciado por outro aplicativo",
    }.get(kind, "Programa tradicional")


def associate_services(app: dict[str, Any], services: list[dict[str, str]], location_ok: bool) -> list[dict[str, str]]:
    if not location_ok or not app.get("location"):
        return []
    return [{"name": s["name"], "display_name": s["display_name"]} for s in services if is_within(s["exe"], app["location"])]


def startup_owners(startup_items: list[dict[str, Any]], locations: list[str]) -> dict[str, str]:
    """id do item de inicialização → pasta do app dono. Vence a pasta mais específica
    (ex.: um jogo dentro de steamapps pertence ao jogo, não ao Steam)."""
    owners = {}
    for item in startup_items:
        exe = item.get("exe")
        matches = [loc for loc in locations if exe and is_within(exe, loc)]
        if matches:
            owners[item["id"]] = max(matches, key=len)
    return owners


def associate_startup(app: dict[str, Any], startup_items: list[dict[str, Any]], owners: dict[str, str]) -> list[dict[str, Any]]:
    """Itens de inicialização cujo executável fica dentro da pasta deste aplicativo."""
    loc = app.get("location")
    if not loc:
        return []
    return [
        {"name": i["name"], "source_label": i["source_label"], "status_label": i["status"]["label"],
         "enabled": i["status"]["state"] in ("enabled", "policy", "run_once")}
        for i in startup_items
        if owners.get(i["id"]) == loc
    ]


def analyze(app: dict[str, Any], size: dict[str, Any], services: list[dict[str, str]]) -> dict[str, Any]:
    category, evidence = classify(app)
    if app["source"] == "appx":
        evidence.append("Fonte: pacotes da Microsoft Store do usuário atual (Get-AppxPackage).")
    else:
        evidence.append(f"Fonte: chave de desinstalação {app['registry_key']}.")
    if services:
        names = ", ".join(s["display_name"] for s in services[:4])
        more = len(services) - 4
        evidence.append(f"Serviço(s) do Windows dentro da pasta do aplicativo: {names}" + (f" e mais {more}" if more > 0 else "") + ".")
    note = None
    if category in ("windows", "runtime", "driver"):
        note = "Não será sugerido para remoção nas recomendações automáticas."
    return {
        **{k: v for k, v in app.items() if k not in ("registry_size_bytes", "appx_signature", "listed")},
        "category": category,
        "category_label": CATEGORIES[category],
        "type": app_type(app),
        "size": size,
        "services": services,
        "evidence": evidence,
        "recommendation": RECOMMENDATIONS[category],
        "removal_note": note,
    }
