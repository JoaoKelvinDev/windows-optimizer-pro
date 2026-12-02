"""Classificação de serviços (spec 5.1 e 5.3). SOMENTE LEITURA.

Regras da especificação respeitadas aqui:
- 5 classes: essencial, importante, opcional, de terceiros, desconhecido;
- a base curada só vale com assinatura do Windows (nome sozinho não basta);
- serviço do Windows fora da base = "importante" (na dúvida, não recomendado modificar);
- nunca recomendar desativação só para reduzir a quantidade de serviços;
- dependências e dependentes entram na avaliação.
"""

from __future__ import annotations

from typing import Any

from ..collectors.apps import is_within
from ..collectors.signatures import Signature
from ..knowledge import catalog

CLASSES = {
    "essential": "Essencial",
    "important": "Importante",
    "optional": "Opcional",
    "third_party": "De terceiros",
    "unknown": "Desconhecido",
}

CHANGE = {
    "essential": ("blocked", "Essencial do Windows: não deve ser modificado. Não será oferecido para alteração."),
    "important": ("not_recommended", "Sem uma justificativa técnica específica, não é recomendado modificar. "
                                     "Na Fase 4 não será oferecido sem essa justificativa e autorização adequada."),
    "optional": ("evaluate", "Pode ser avaliado conforme o uso do computador."),
    "third_party": ("evaluate", "Avalie conforme a necessidade do aplicativo que o instalou."),
    "unknown": ("investigate", "Investigue antes de qualquer alteração."),
}

RESTORE = ("Na Fase 4, o estado e o tipo de inicialização atuais são registrados antes de qualquer alteração, "
           "permitindo restaurar a configuração anterior.")


def kb_entry(svc: dict[str, Any]) -> dict[str, Any] | None:
    kb = catalog.windows_services()
    return kb.get(svc["name"].lower()) or (kb.get(svc["template"].lower()) if svc.get("template") else None)


def classify(svc: dict[str, Any], sig: Signature, version: dict[str, str | None]) -> tuple[str, str, bool, list[str], list[str]]:
    """(classe, confiança, provisório, evidências, sinais de atenção)."""
    evidence: list[str] = []
    flags: list[str] = []
    entry = kb_entry(svc)
    file = svc.get("file")
    provisional = sig.status == "Pending"
    in_windows = bool(file) and is_within(file, catalog.windows_dir())

    if svc.get("config_denied"):
        evidence.append("O Windows negou acesso à configuração deste serviço (comum em serviços protegidos do sistema).")
        if entry:
            evidence.append(f"Função conhecida: {entry['role']}")
            return entry["class"], "medium", False, evidence, flags
        return "important", "low", False, evidence, flags

    if not file:
        evidence.append("Não foi possível identificar o arquivo executado pelo serviço.")
        return "unknown", "low", False, evidence, flags
    if not svc["file_exists"]:
        flags.append("missing_file")
        evidence.append(f"O arquivo do serviço não existe: {file}. Pode ser resto de um programa desinstalado.")
        return "unknown", "high", False, evidence, flags

    signer = (sig.signer or "").lower()
    # Assinatura da Microsoft não é falsificável; a de compatibilidade de hardware (WHQL) é dada a terceiros.
    microsoft_signed = sig.valid and signer.startswith("microsoft") and "hardware compatibility" not in signer
    windows_owned = (sig.is_windows or (microsoft_signed and (in_windows or entry is not None))
                     or (in_windows and provisional))
    if windows_owned:
        if provisional:
            evidence.append("Arquivo na pasta do Windows; assinatura digital ainda em verificação.")
        else:
            evidence.append(f"Arquivo assinado por \"{sig.signer}\" (componente do Windows).")
        conf = "low" if provisional else "high"
        if entry:
            evidence.insert(0, entry["role"])
            return entry["class"], conf, provisional, evidence, flags
        evidence.append("Serviço do Windows sem informações nesta base: na dúvida, é tratado como importante.")
        return "important", "medium" if not provisional else "low", provisional, evidence, flags

    if entry and in_windows and not provisional:
        # Gravar na pasta do Windows exige administrador; alguns arquivos (ex.: drivers de impressão) são
        # assinados por catálogo de driver, que a verificação de assinatura não alcança.
        evidence.insert(0, entry["role"])
        evidence.append("Fica na pasta do Windows, mas a assinatura digital não pôde ser confirmada "
                        f"({sig.to_dict()['status_text'].lower()}). A classificação usa o local e o nome, com confiança baixa.")
        return entry["class"], "low", False, evidence, flags
    if entry and not provisional:
        flags.append("unexpected_location")
        evidence.append(f"Usa o nome de um serviço do Windows ({svc['name']}), mas o arquivo não tem assinatura do Windows.")
        evidence.append("Isso merece investigação (por exemplo, uma verificação do antivírus). Não é, por si só, prova de algo malicioso.")
        return "unknown", "medium", False, evidence, flags

    company = version.get("company")
    if sig.valid or company or provisional:
        who = company or sig.signer
        if who and who.lower().startswith("microsoft"):
            evidence.append(f"Instalado por um aplicativo da Microsoft ({who}), não pelo próprio Windows.")
        elif who:
            evidence.append(f"Instalado por software externo: {who}.")
        else:
            evidence.append("Instalado por software externo; assinatura ainda em verificação.")
        vendor = catalog.hardware_vendor(company, sig.signer)
        if vendor:
            flags.append("hardware")
            evidence.append(f"Fabricante de hardware ({vendor}): pode controlar recursos do dispositivo.")
        conf = "high" if sig.valid else ("low" if provisional else "medium")
        return "third_party", conf, provisional, evidence, flags

    evidence.append("Sem assinatura digital válida e sem fabricante informado no arquivo.")
    return "unknown", "medium", False, evidence, flags


def recommendation(cls: str, svc: dict[str, Any], entry: dict[str, Any] | None, flags: list[str]) -> str:
    if cls == "essential":
        return "Essencial para o funcionamento do Windows. Não deve ser modificado."
    if cls == "important":
        role = f"{entry['role']} " if entry else ""
        return role + "Mudanças exigem análise específica do impacto; sem um motivo técnico claro, não é recomendado modificar."
    if cls == "optional":
        assert entry is not None
        return (f"{entry['role']} {entry['use']} Manter como está não causa problema; só faz sentido avaliar uma "
                "mudança se você não usa esse recurso.")
    if cls == "third_party":
        text = "Funciona para o aplicativo que o instalou. Avalie conforme sua necessidade desse aplicativo."
        if "hardware" in flags:
            text += " Por ser do fabricante do hardware, mudar pode afetar recursos do dispositivo."
        return text
    if "missing_file" in flags:
        return "O arquivo do serviço não existe mais, então ele não consegue iniciar. Normalmente é resto de um programa desinstalado."
    return ("Informações insuficientes para classificar. Isso não indica que seja malicioso; investigue antes de "
            "qualquer alteração.")


def analyze(svc: dict[str, Any], sig: Signature, version: dict[str, str | None],
            running: dict[str, Any] | None, states: dict[str, str]) -> dict[str, Any]:
    cls, confidence, provisional, evidence, flags = classify(svc, sig, version)
    entry = kb_entry(svc)
    if svc.get("file") and svc["file_exists"] and sig.status not in ("Pending", "Unavailable"):
        text = sig.to_dict()["status_text"]
        evidence.append(f"Assinatura: {text}" + (f" — {sig.signer}" if sig.signer else "") + ".")
        if sig.status in ("HashMismatch", "NotTrusted"):
            flags.append("signature_problem")
    if version.get("company"):
        evidence.append(f"Fabricante informado no arquivo: {version['company']}.")
    running_dependents = [d for d in svc["dependents"] if states.get(d.lower()) == "running"]
    if svc["dependents"]:
        evidence.append(f"{len(svc['dependents'])} serviço(s) dependem dele"
                        + (f", {len(running_dependents)} em execução agora." if running_dependents else "."))
        if running_dependents:
            flags.append("running_dependents")
    if svc["shared_process"]:
        evidence.append("Roda dentro de um processo compartilhado (svchost.exe) com outros serviços.")

    level, reason = CHANGE[cls]
    if cls == "optional" and entry:
        reason = f"{reason} {entry['use']}"
    if running_dependents and level == "evaluate":
        reason += f" Atenção: {len(running_dependents)} serviço(s) em execução dependem dele."
    return {
        **svc,
        "publisher": version.get("company") or sig.signer,
        "file_description": version.get("description"),
        "signature": sig.to_dict(),
        "class": cls,
        "class_label": CLASSES[cls],
        "role": entry["role"] if entry and cls in ("essential", "important", "optional") else None,
        "confidence": confidence,
        "provisional": provisional,
        "flags": flags,
        "evidence": evidence,
        "recommendation": recommendation(cls, svc, entry if cls in ("important", "optional") else None, flags),
        "change": {"level": level, "reason": reason, "restore": RESTORE},
        "running": running,
    }
