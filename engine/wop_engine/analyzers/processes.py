"""Classificação de processos (spec 3.2). SOMENTE LEITURA.

Regras da especificação respeitadas aqui:
- não classificar como seguro/essencial só pelo nome (exige caminho + assinatura);
- consumo elevado não significa que o processo é desnecessário;
- nome desconhecido não significa malicioso;
- processos críticos/protegidos nunca são candidatos a encerramento.
Cada classificação traz evidências e nível de confiança.
"""

from __future__ import annotations

import os
from typing import Any

from ..collectors.signatures import Signature
from ..knowledge import catalog

CATEGORIES = {
    "critical": "Essencial do Windows",
    "protected": "Protegido pelo Windows",
    "windows": "Componente do Windows",
    "user_app": "Aplicativo do usuário",
    "third_party": "Terceiros em segundo plano",
    "unknown": "Sem informações suficientes",
}

# risco de ENCERRAR o processo
RISK_BY_CATEGORY = {
    "critical": "protected",
    "protected": "protected",
    "windows": "high",
    "unknown": "high",
    "third_party": "moderate",
    "user_app": "low",
}

HIGH_CPU_PERCENT = 25.0          # % da CPU total (todos os núcleos)
HIGH_MEMORY_MIN_BYTES = 1536 * 2**20
HIGH_MEMORY_FRACTION = 0.10

RECOMMENDATIONS = {
    "critical": "Processo essencial do Windows. Não deve ser encerrado.",
    "protected": "O Windows restringe o acesso a este processo. Não pode ser analisado em detalhe nem encerrado por aplicativos comuns.",
    "windows": "Componente do Windows. Encerrá-lo pode afetar recursos do sistema; normalmente não é necessário.",
    "user_app": "Aplicativo aberto na sua sessão. Se não estiver usando, feche-o pela própria janela para salvar seu trabalho.",
    "third_party": "Programa de terceiros rodando em segundo plano. Avalie se reconhece o programa e se precisa dele.",
    "unknown": "Informações insuficientes para classificar. Isso não indica que seja malicioso; investigue antes de qualquer ação.",
}


def _in_dir(path: str | None, directory: str) -> bool:
    if not path:
        return False
    p = catalog.normalize_path(path)
    return p.startswith(directory.rstrip("\\") + "\\")


def high_usage(proc: dict[str, Any], total_memory: int) -> list[str]:
    reasons = []
    cpu = proc.get("cpu_percent")
    if cpu is not None and cpu >= HIGH_CPU_PERCENT:
        reasons.append(f"Usando {cpu:g}% da CPU total (limite de atenção: {HIGH_CPU_PERCENT:g}%).")
    mem = proc.get("memory_bytes")
    limit = max(HIGH_MEMORY_MIN_BYTES, int(total_memory * HIGH_MEMORY_FRACTION))
    if mem is not None and mem >= limit:
        reasons.append(f"Usando {mem / 2**30:.1f} GB de RAM (limite de atenção: {limit / 2**30:.1f} GB).")
    return reasons


def classify(proc: dict[str, Any], sig: Signature, version: dict[str, str | None],
             *, total_memory: int, self_pids: set[int]) -> dict[str, Any]:
    name = proc["name"]
    exe = proc["exe"]
    pid = proc["pid"]
    owner = proc["owner"]["category"]
    windir = catalog.windows_dir()
    data = catalog.protected_processes()
    evidence: list[str] = []
    flags: list[str] = []
    provisional = sig.status == "Pending"
    category: str
    confidence: str

    pseudo = data["pseudo_processes"].get(name)
    path_ok = catalog.expected_path_matches(name, exe)

    if pseudo and exe is None and (pseudo.get("pid") == pid or (pseudo.get("parent_pid") is not None and proc["ppid"] == pseudo["parent_pid"])):
        category, confidence = "critical", "high"
        evidence.append(pseudo["role"])
        evidence.append("Processo interno do Windows (sem arquivo executável), identificado pelo PID/processo pai.")
        provisional = False
    elif path_ok is not None:  # nome de processo crítico
        role = data["critical"][name.lower()]["role"]
        if exe is None:
            category, confidence = "protected", "medium"
            evidence.append(f"Nome de processo essencial ({role})")
            evidence.append("O Windows negou acesso ao caminho do arquivo — comportamento normal de processos protegidos.")
            provisional = False
        elif not path_ok:
            category, confidence = "unknown", "medium"
            flags.append("unexpected_location")
            evidence.append(f"Usa o nome de um processo essencial do Windows ({name}), mas está fora do local esperado: {exe}")
            evidence.append("Isso merece investigação (por exemplo, uma verificação do antivírus). Não é, por si só, prova de algo malicioso.")
        elif sig.is_windows:
            category, confidence = "critical", "high"
            evidence.append(role)
            evidence.append(f"Local esperado e assinatura digital válida de \"{sig.signer}\".")
        elif provisional:
            category, confidence = "critical", "low"
            evidence.append(role)
            evidence.append("Local esperado; assinatura digital ainda em verificação.")
        else:
            category, confidence = "unknown", "medium"
            flags.append("signature_mismatch")
            evidence.append(f"Nome e local de processo essencial, mas a assinatura não confere ({sig.to_dict()['status_text']}; assinante: {sig.signer or 'nenhum'}).")
    elif exe is None:
        if owner in ("system", "unknown"):
            category, confidence = "protected", "medium"
            evidence.append("O Windows negou acesso aos detalhes deste processo (executa com privilégios do sistema).")
        else:
            category, confidence = "unknown", "low"
            evidence.append("Caminho do executável indisponível.")
        provisional = False
    elif proc["has_window"]:
        category, confidence = "user_app", "high" if sig.valid else "medium"
        evidence.append("Tem uma janela aberta na sua área de trabalho.")
    elif _in_dir(exe, windir) and sig.is_windows:
        category, confidence = "windows", "high"
        evidence.append(f"Fica na pasta do Windows e é assinado por \"{sig.signer}\".")
    elif _in_dir(exe, windir) and provisional:
        category, confidence = "windows", "low"
        evidence.append("Fica na pasta do Windows; assinatura digital ainda em verificação.")
    elif not provisional and not sig.valid and not version.get("company"):
        category, confidence = "unknown", "medium"
        evidence.append("Sem assinatura digital válida e sem fabricante informado no arquivo.")
    else:
        category = "third_party"
        confidence = "high" if sig.valid else ("low" if provisional else "medium")
        evidence.append("Executa em segundo plano, sem janela aberta.")

    # evidências complementares
    if exe and sig.status not in ("Pending", "Unavailable"):
        text = sig.to_dict()["status_text"]
        evidence.append(f"Assinatura: {text}" + (f" — {sig.signer}" if sig.signer else "") + ".")
        if sig.status in ("HashMismatch", "NotTrusted"):
            flags.append("signature_problem")
    if version.get("company"):
        evidence.append(f"Fabricante informado no arquivo: {version['company']}.")
    if proc["services"]:
        names = ", ".join(s["display_name"] for s in proc["services"][:5])
        more = len(proc["services"]) - 5
        evidence.append(f"Hospeda serviço(s): {names}" + (f" e mais {more}" if more > 0 else "") + ".")

    usage = high_usage(proc, total_memory)
    if usage:
        flags.append("high_usage")
        evidence.extend(usage)
        evidence.append("Consumo elevado não significa que o processo seja desnecessário.")

    is_self = pid in self_pids
    if is_self:
        flags.append("self")

    if category in ("critical", "protected"):
        termination = {"allowed": False, "reason": "Bloqueado: processo essencial ou protegido do Windows."}
    elif is_self:
        termination = {"allowed": False, "reason": "É parte do próprio Windows Optimizer Pro."}
    elif category == "windows":
        termination = {"allowed": False, "reason": "Componente do Windows: não será oferecido para encerramento."}
    elif category == "unknown":
        termination = {"allowed": False, "reason": "Não recomendado sem investigação: a identidade do processo não está clara."}
    elif proc["services"]:
        termination = {"allowed": False, "service": True,
                       "reason": "Hospeda serviço(s) do Windows: para parar, use a tela Serviços, que confere as dependências."}
    else:
        termination = {"allowed": True, "reason": ("Pode ser fechado ou encerrado, um por vez, com revisão e dupla confirmação. "
                                                   "Encerrar não pode ser desfeito.")}

    related = None
    if proc["services"]:
        related = proc["services"][0]["display_name"] + (f" (+{len(proc['services']) - 1})" if len(proc["services"]) > 1 else "")
    elif version.get("product") or version.get("description"):
        related = version.get("product") or version.get("description")

    return {
        "pid": pid,
        "ppid": proc["ppid"],
        "create_time": proc["create_time"],
        "name": name,
        "exe": exe,
        "description": version.get("description"),
        "company": version.get("company"),
        "related_app": related,
        "signature": sig.to_dict(),
        "cpu_percent": proc["cpu_percent"],
        "memory_bytes": proc["memory_bytes"],
        "threads": proc["threads"],
        "running_seconds": proc["running_seconds"],
        "owner": proc["owner"]["label"],
        "owner_category": proc["owner"]["category"],
        "has_window": proc["has_window"],
        "services": proc["services"],
        "category": category,
        "category_label": CATEGORIES[category],
        "risk": RISK_BY_CATEGORY[category],
        "confidence": confidence,
        "provisional": provisional,
        "flags": flags,
        "evidence": evidence,
        "recommendation": RECOMMENDATIONS[category],
        "termination": termination,
    }


def self_pids() -> set[int]:
    """O próprio aplicativo e seus processos filhos (WebView2)."""
    import psutil

    pids = {os.getpid()}
    try:
        pids.update(c.pid for c in psutil.Process().children(recursive=True))
    except psutil.Error:
        pass
    return pids
