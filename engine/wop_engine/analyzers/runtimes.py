"""Situação dos componentes que programas exigem (Etapa D-3). Funções puras.

Só o que quase todo computador precisa vira aviso. O resto aparece como "só se um programa pedir": a falta dele
não é um problema, e instalar tudo por precaução não ajuda.
"""

from __future__ import annotations

from typing import Any

from ..knowledge.catalog import runtimes as catalog

STATUS_LABEL = {"missing": "Faltando", "incomplete": "Incompleto", "optional": "Não instalado", "installed": "Instalado"}
ARCH_LABEL = {"x64": "64 bits", "x86": "32 bits"}


def _from_files(entry: dict[str, Any], missing: dict[str, list[str]], registered: bool) -> tuple[str, str | None, list[str]]:
    absent = [f"{name} ({ARCH_LABEL[arch]})" for arch, names in missing.items() for name in names]
    if not absent:
        return "installed", None, []
    evidence = ["Arquivos ausentes: " + ", ".join(absent) + "."]
    nothing = all(len(missing[arch]) == len(names) for arch, names in entry["files"].items())
    if entry["level"] == "recommended":
        if nothing and not registered:
            return "missing", None, evidence
        return "incomplete", "O componente está instalado em parte: faltam arquivos. Instale de novo para reparar.", evidence
    if nothing:
        return "optional", None, evidence
    # instaladores de jogos costumam copiar só os arquivos que usam; não é defeito
    whole = [ARCH_LABEL[a] for a, names in missing.items() if not names]
    note = f"Só a versão de {whole[0]} está completa." if whole else "Só parte dos arquivos está instalada."
    return "optional", note, evidence


def analyze(entry: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    """facts: missing/registered/version (files), release/version (dotnet4), installed (dotnet35) ou versions (dotnet_desktop)."""
    kind, note, evidence, version = entry["kind"], None, [], facts.get("version")
    if kind == "files":
        status, note, evidence = _from_files(entry, facts["missing"], facts.get("registered", False))
    elif kind == "dotnet4":
        release = facts["release"]
        status = "installed" if release and release >= entry["min_release"] else "incomplete" if release else "missing"
        if status == "incomplete":
            note = f"A versão instalada ({version or 'não informada'}) é anterior à 4.8."
    elif kind == "dotnet35":
        status = "installed" if facts["installed"] else "optional"
    else:
        version = ", ".join(facts["versions"]) or None
        status = "installed" if version else "optional"
    link = catalog()["links"][entry["link"]]
    return {"id": entry["id"], "name": entry["name"], "status": status, "status_label": STATUS_LABEL[status], "version": version,
            "used_by": entry["used_by"], "effect": entry["effect"], "error": entry["error"], "advice": entry["advice"], "note": note,
            "evidence": evidence, "link": {"key": entry["link"], "label": link["label"]}}


def summarize(items: list[dict[str, Any]]) -> dict[str, int]:
    return {s: sum(1 for i in items if i["status"] == s) for s in STATUS_LABEL}
