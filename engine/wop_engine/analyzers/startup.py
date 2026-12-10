"""Classificação de itens de inicialização (spec 4). SOMENTE LEITURA.

Regras da especificação respeitadas aqui:
- entradas essenciais do Windows, de segurança e drivers nunca são alteráveis;
- desativação reversível é preferida a exclusão (o método de reversão é informado por origem);
- toda classificação traz evidências; nome sozinho não basta (exige local + assinatura).
"""

from __future__ import annotations

import os
from typing import Any

from ..collectors.apps import is_within
from ..collectors.signatures import Signature
from ..knowledge import catalog

CATEGORIES = {
    "app": "Aplicativo",
    "hardware": "Software de hardware",
    "driver": "Driver",
    "security": "Segurança",
    "windows": "Componente do Windows",
    "orphan": "Entrada órfã",
    "unknown": "Sem informações suficientes",
}

RISK_BY_CATEGORY = {  # risco de DESATIVAR
    "security": "protected",
    "windows": "protected",
    "driver": "protected",
    "hardware": "high",
    "unknown": "moderate",
    "app": "low",
    "orphan": "low",
}

RECOMMENDATIONS = {
    "security": "Componente de segurança do Windows. Não deve ser desativado.",
    "windows": "Componente do Windows. Não deve ser desativado.",
    "driver": "Instalado junto com um driver de hardware. Desativá-lo pode fazer recursos do dispositivo pararem de funcionar.",
    "hardware": (
        "Software do fabricante do hardware (áudio, painel de controle, ventoinhas, iluminação, teclado). "
        "Desativar não afeta o Windows, mas o recurso do fabricante pode deixar de funcionar até você abri-lo manualmente."
    ),
    "app": (
        "Aplicativo que abre junto com o Windows. Se você não precisa dele aberto logo ao ligar o computador, "
        "desativar a inicialização costuma deixar o início mais rápido, sem desinstalar o programa."
    ),
    "orphan": (
        "Aponta para um arquivo que não existe mais, então não executa nada. Normalmente é resto de um programa "
        "já desinstalado."
    ),
    "unknown": (
        "Informações insuficientes para classificar. Isso não indica que seja malicioso; verifique se reconhece o "
        "programa antes de qualquer alteração."
    ),
}

REVERSAL = {
    "run": "Desativação reversível pelo mesmo registro do Gerenciador de Tarefas (StartupApproved), sem apagar a entrada.",
    "startup_folder": "Desativação reversível pelo mesmo registro do Gerenciador de Tarefas (StartupApproved), sem apagar o atalho.",
    "appx": "Desativação reversível pelo estado da tarefa de inicialização do app, como em Configurações › Aplicativos › Inicialização.",
    "task": "Desativação reversível da tarefa agendada, sem excluí-la.",
}

IMPACT = {
    "status": "not_measured",
    "reason": (
        "O Windows só disponibiliza a medição de impacto na inicialização para administradores. "
        "A tela Desempenho estima o tempo de inicialização pelo log do Sistema."
    ),
}


def classify(item: dict[str, Any], sig: Signature, version: dict[str, str | None]) -> tuple[str, str, bool, list[str], list[str]]:
    """(categoria, confiança, provisório, evidências, sinais de atenção)."""
    exe = item.get("exe")
    evidence: list[str] = []
    flags: list[str] = []
    provisional = sig.status == "Pending"
    windir = catalog.windows_dir()
    known = catalog.startup_known()["security_executables"]
    base = os.path.basename(exe) if exe else None

    if not exe:
        evidence.append("Não foi possível identificar o arquivo executado pelo comando.")
        return "unknown", "low", False, evidence, flags
    if not item["exe_exists"]:
        evidence.append(f"O arquivo apontado não existe: {exe}")
        return "orphan", "high", False, evidence, flags

    in_windows = is_within(exe, windir)
    driver_store = is_within(exe, os.path.join(windir, "system32", "driverstore"))
    company = version.get("company")

    if base in known:
        if in_windows and sig.is_windows:
            evidence.append(f"{known[base]}; fica na pasta do Windows e é assinado por \"{sig.signer}\".")
            return "security", "high", False, evidence, flags
        if in_windows and provisional:
            evidence.append(f"{known[base]}; fica na pasta do Windows. Assinatura ainda em verificação.")
            return "security", "low", True, evidence, flags
        flags.append("unexpected_location")
        evidence.append(f"Usa o nome de um componente de segurança do Windows ({base}), mas o local ou a assinatura não conferem.")
        evidence.append("Isso merece investigação (por exemplo, uma verificação do antivírus). Não é, por si só, prova de algo malicioso.")
        return "unknown", "medium", provisional, evidence, flags

    if driver_store:
        evidence.append("Fica no repositório de drivers do Windows (DriverStore): foi instalado junto com um driver.")
        return "driver", "high" if sig.valid else ("low" if provisional else "medium"), provisional, evidence, flags
    if in_windows and sig.is_windows:
        evidence.append(f"Fica na pasta do Windows e é assinado por \"{sig.signer}\".")
        return "windows", "high", False, evidence, flags

    vendor = catalog.hardware_vendor(company, sig.signer)
    if vendor:
        evidence.append(f"Fabricante de hardware identificado: {vendor}.")
        return "hardware", "high" if sig.valid else ("low" if provisional else "medium"), provisional, evidence, flags

    if not provisional and not sig.valid and not company:
        evidence.append("Sem assinatura digital válida e sem fabricante informado no arquivo.")
        return "unknown", "medium", False, evidence, flags
    return "app", "high" if sig.valid else ("low" if provisional else "medium"), provisional, evidence, flags


def alterable(item: dict[str, Any], category: str) -> dict[str, Any]:
    if category in ("security", "windows", "driver"):
        return {"allowed": False, "reason": "Bloqueado: componente essencial, de segurança ou driver.", "reversal": None}
    if item["source"] == "policy":
        return {"allowed": False, "reason": "Definido por política de grupo: só pode ser mudado pela própria política.", "reversal": None}
    if item["source"] == "runonce":
        return {"allowed": False, "reason": "Entrada de execução única: o Windows a remove sozinho depois de executar.", "reversal": None}
    return {
        "allowed": True,
        "reason": ("Vale para todos os usuários: pode ser desativado ou reativado com sua seleção e dupla confirmação; "
                   "o Windows pede permissão de administrador (UAC) ao executar."
                   if item.get("scope") == "machine" else
                   "Pode ser desativado ou reativado com sua seleção e dupla confirmação, sem apagar a entrada."),
        "requires_admin": item.get("scope") == "machine",
        "reversal": REVERSAL[item["source"]],
    }


def analyze(item: dict[str, Any], sig: Signature, version: dict[str, str | None], running: dict[str, Any] | None) -> dict[str, Any]:
    category, confidence, provisional, evidence, flags = classify(item, sig, version)
    evidence.append(f"Origem: {item['source_label']} — {item['origin']}.")
    if item.get("exe") and item["exe_exists"] and sig.status not in ("Pending", "Unavailable"):
        text = sig.to_dict()["status_text"]
        evidence.append(f"Assinatura: {text}" + (f" — {sig.signer}" if sig.signer else "") + ".")
        if sig.status in ("HashMismatch", "NotTrusted"):
            flags.append("signature_problem")
    if version.get("company"):
        evidence.append(f"Fabricante informado no arquivo: {version['company']}.")
    if item["status"]["state"] in ("disabled", "disabled_policy"):
        recommendation = "Já está desativado: não inicia com o Windows."
        if category == "orphan":
            recommendation += " " + RECOMMENDATIONS["orphan"]
    else:
        recommendation = RECOMMENDATIONS[category]
    return {
        **item,
        "publisher": version.get("company") or sig.signer,
        "description": version.get("description"),
        "signature": sig.to_dict(),
        "category": category,
        "category_label": CATEGORIES[category],
        "risk": RISK_BY_CATEGORY[category],
        "confidence": confidence,
        "provisional": provisional,
        "flags": flags,
        "evidence": evidence,
        "recommendation": recommendation,
        "change": alterable(item, category),
        "impact": IMPACT,
        "running": running,
    }
