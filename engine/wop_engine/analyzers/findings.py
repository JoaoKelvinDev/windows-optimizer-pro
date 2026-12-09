"""Achados da análise completa (Etapa 3A). SOMENTE LEITURA: funções puras sobre os resultados dos módulos.

Modelo único de achado (gravado em `findings`):
- module / target_type / target_id: o que foi observado;
- classification: rótulo legível da classe do item no módulo;
- risk: risco de AGIR sobre o item (low, moderate, high, protected, unknown), o mesmo das telas;
- confidence: low, medium, high;
- evidence: frases verificáveis;
- data: title, detail, kind e a tela onde o item aparece.

kind:
- "attention": merece investigação (local inesperado, assinatura com problema, sem informações);
- "opportunity": algo que pode ser avaliado para liberar recursos (órfãos, itens na inicialização);
- "info": constatação útil sem ação sugerida (ex.: consumo elevado no momento da análise).

Só vira achado o que merece atenção ou avaliação; as listas completas continuam nas telas.
"""

from __future__ import annotations

from typing import Any

ATTENTION_FLAGS = {"unexpected_location", "signature_problem", "signature_mismatch"}
VALID_RISKS = {"low", "moderate", "high", "protected", "unknown"}
LOW_SPACE_FRACTION = 0.10
LOW_SPACE_BYTES = 5 * 1024**3
LARGE_FILE_FINDING_BYTES = 1024**3


def finding(module: str, target_type: str, target_id: str, *, title: str, detail: str, kind: str, classification: str,
            risk: str, confidence: str, evidence: list[str], screen: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "module": module,
        "target_type": target_type,
        "target_id": target_id,
        "classification": classification,
        "risk": risk if risk in VALID_RISKS else "unknown",
        "confidence": confidence if confidence in ("low", "medium", "high") else "low",
        "evidence": evidence,
        "data": {"title": title, "detail": detail, "kind": kind, "screen": screen, **(extra or {})},
    }


# --------------------------------------------------------------------------- sistema


def system_findings(volumes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for v in volumes:
        free, total = v["free_bytes"], v["total_bytes"]
        if total and (free < total * LOW_SPACE_FRACTION or free < LOW_SPACE_BYTES):
            gb = free / 1024**3
            out.append(finding(
                "system", "volume", v["mountpoint"],
                title=f"Pouco espaço livre em {v['mountpoint']}",
                detail=f"Restam {gb:.1f} GB livres ({free * 100 / total:.1f}% da unidade).",
                kind="attention", classification="Espaço livre baixo", risk="low", confidence="high",
                evidence=[f"Livre: {gb:.1f} GB de {total / 1024**3:.1f} GB (limite de atenção: 10% ou 5 GB)."],
                screen="storage",
            ))
    return out


# --------------------------------------------------------------------------- processos


def process_findings(result: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for p in result["processes"]:
        flags = set(p["flags"])
        target = f"{p['name']}:{p['pid']}"
        if flags & ATTENTION_FLAGS:
            out.append(finding(
                "processes", "process", target,
                title=f"Processo merece atenção: {p['name']}",
                detail="Nome, local ou assinatura não conferem com o esperado. Não é, por si só, prova de algo malicioso.",
                kind="attention", classification=p["category_label"], risk=p["risk"], confidence=p["confidence"],
                evidence=p["evidence"], screen="processes", extra={"exe": p["exe"], "pid": p["pid"], "signal": "location_signature"},
            ))
        elif "high_usage" in flags and "self" not in flags:
            out.append(finding(
                "processes", "process", target,
                title=f"Consumo elevado no momento da análise: {p['name']}",
                detail="Leitura pontual. Consumo elevado não significa que o processo seja desnecessário.",
                kind="info", classification=p["category_label"], risk=p["risk"], confidence="medium",
                evidence=[e for e in p["evidence"] if "Usando" in e] or p["evidence"], screen="processes",
                extra={"exe": p["exe"], "pid": p["pid"], "cpu_percent": p["cpu_percent"], "memory_bytes": p["memory_bytes"]},
            ))
    return out


# --------------------------------------------------------------------------- inicialização


def startup_findings(result: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for i in result["items"]:
        flags = set(i["flags"])
        enabled = i["status"]["state"] in ("enabled", "policy", "run_once")
        base = dict(target_type="startup_item", target_id=i["id"], classification=i["category_label"], risk=i["risk"],
                    confidence=i["confidence"], evidence=i["evidence"], screen="startup",
                    extra={"source": i["source_label"], "enabled": enabled, "command": i["command"], "name": i["name"],
                           "scope": i.get("scope"), "source_kind": i.get("source"), "reversal": i["change"].get("reversal")})
        if flags & ATTENTION_FLAGS:
            base["extra"]["signal"] = "location_signature"
            out.append(finding("startup", title=f"Item de inicialização merece atenção: {i['name']}",
                               detail="Local ou assinatura não conferem com o esperado.", kind="attention", **base))
        elif i["category"] == "orphan":
            base["extra"]["signal"] = "orphan"
            out.append(finding("startup", title=f"Entrada órfã na inicialização: {i['name']}",
                               detail="Aponta para um arquivo que não existe mais; não executa nada.", kind="opportunity", **base))
        elif enabled and i["change"]["allowed"] and i["category"] in ("app", "hardware", "unknown"):
            base["extra"]["signal"] = "startup_enabled"
            out.append(finding("startup", title=f"Inicia com o Windows: {i['name']}",
                               detail="Pode ser avaliado: se não precisa dele aberto ao ligar o computador, desativar a inicialização "
                                      "costuma deixar o início mais rápido, sem desinstalar o programa.",
                               kind="opportunity", **base))
    return out


# --------------------------------------------------------------------------- serviços


def service_findings(result: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for s in result["items"]:
        flags = set(s["flags"])
        base = dict(target_type="service", target_id=s["name"], classification=s["class_label"],
                    risk={"essential": "protected", "important": "high", "optional": "moderate",
                          "third_party": "moderate", "unknown": "unknown"}[s["class"]],
                    confidence=s["confidence"], evidence=s["evidence"], screen="services",
                    extra={"display_name": s["display_name"], "state": s["state"], "start_type": s["start_type"]})
        if flags & ATTENTION_FLAGS:
            base["extra"]["signal"] = "location_signature"
            out.append(finding("services", title=f"Serviço merece atenção: {s['display_name']}",
                               detail="Nome, local ou assinatura não conferem com o esperado.", kind="attention", **base))
        elif "missing_file" in flags:
            base["extra"]["signal"] = "missing_file"
            out.append(finding("services", title=f"Serviço sem arquivo: {s['display_name']}",
                               detail="O arquivo do serviço não existe mais; normalmente é resto de um programa desinstalado.",
                               kind="opportunity", **base))
        elif s["class"] == "unknown":
            base["extra"]["signal"] = "unknown"
            out.append(finding("services", title=f"Serviço sem informações suficientes: {s['display_name']}",
                               detail="Investigue antes de qualquer alteração.", kind="attention", **base))
    return out


# --------------------------------------------------------------------------- armazenamento


def storage_findings(status: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    summary = status.get("summary") or {}
    for f in summary.get("large_files", [])[:10]:
        if f["bytes"] < LARGE_FILE_FINDING_BYTES:
            continue
        out.append(finding(
            "storage", "file", f["path"],
            title=f"Arquivo grande: {f['name']}",
            detail="Só para conferência: tamanho não indica que o arquivo seja dispensável.",
            kind="info", classification=f["type_label"], risk="unknown", confidence="high",
            evidence=[f"{f['bytes'] / 1024**3:.1f} GB em {f['path']}."], screen="storage",
            extra={"bytes": f["bytes"]},
        ))
    return out


# --------------------------------------------------------------------------- limpeza

CLEANUP_LOW_MIN_BYTES = 100 * 1024**2        # total de baixo risco que vira achado
CLEANUP_CATEGORY_MIN_BYTES = 500 * 1024**2   # categoria de risco moderado que vira achado
CLEANUP_RECYCLE_MIN_BYTES = 1024**3


def _gb(n: int) -> str:
    return f"{n / 1024**3:.1f} GB".replace(".", ",") if n >= 1024**3 else f"{n / 1024**2:.0f} MB"


def cleanup_findings(result: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Achados da análise de limpeza (nada é apagado: só aponta o que pode ser avaliado)."""
    if not result:
        return []
    out = []
    cats = result["categories"]
    low = [c for c in cats if c["counted"] and c["risk"] == "low" and c["kind"] == "files" and c["recoverable_bytes"] > 0]
    low_total = sum(c["recoverable_bytes"] for c in low)
    if low_total >= CLEANUP_LOW_MIN_BYTES:
        out.append(finding(
            "cleanup", "cleanup_group", "low_risk",
            title=f"{_gb(low_total)} recuperáveis com baixo risco",
            detail="Temporários, miniaturas, relatórios de erro e caches que o Windows recria. Nada foi apagado.",
            kind="opportunity", classification="Limpeza de baixo risco", risk="low", confidence="high",
            evidence=[f"{c['label']}: {_gb(c['recoverable_bytes'])} ({c['recoverable_files']} arquivo(s))."
                      for c in sorted(low, key=lambda c: -c["recoverable_bytes"])],
            screen="cleanup", extra={"bytes": low_total, "rules": [c["id"] for c in low]},
        ))
    for c in cats:
        if c["kind"] == "recycle_bin" and c["bytes"] >= CLEANUP_RECYCLE_MIN_BYTES:
            out.append(finding(
                "cleanup", "cleanup_category", c["id"], title=f"Lixeira com {_gb(c['bytes'])}",
                detail="Itens que você já excluiu continuam ocupando espaço até a Lixeira ser esvaziada.",
                kind="opportunity", classification=c["group_label"], risk="low", confidence="high",
                evidence=[f"{p['path']} {_gb(p['bytes'])} ({p['files']} item(ns))." for p in c["paths"] if p["bytes"]],
                screen="cleanup", extra={"bytes": c["bytes"]},
            ))
        elif c["counted"] and c["risk"] == "moderate" and c["recoverable_bytes"] >= CLEANUP_CATEGORY_MIN_BYTES:
            out.append(finding(
                "cleanup", "cleanup_category", c["id"], title=f"{c['group_label']}: {c['label']} ocupa {_gb(c['recoverable_bytes'])}",
                detail=c["recommendation"],
                kind="opportunity", classification=c["group_label"], risk="moderate", confidence=c["confidence"],
                evidence=[c["criterion"]] + [f"{p['path']}: {_gb(p['recoverable_bytes'])}." for p in c["paths"] if p["recoverable_bytes"]],
                screen="cleanup", extra={"bytes": c["recoverable_bytes"]},
            ))
        elif not c["counted"] and c["bytes"] > 0:
            out.append(finding(
                "cleanup", "cleanup_category", c["id"], title=f"{c['label']}: {_gb(c['bytes'])}",
                detail=c["recommendation"],
                kind="info", classification=c["group_label"], risk=c["risk"], confidence=c["confidence"],
                evidence=[c["criterion"]] + [f"{p['path']}: {_gb(p['bytes'])}." for p in c["paths"]],
                screen="cleanup", extra={"bytes": c["bytes"]},
            ))
    return out


# --------------------------------------------------------------------------- desempenho

PERF_CLASSIFICATION = {"events": "Estabilidade do sistema", "boot": "Inicialização", "battery": "Energia", "power": "Energia",
                       "low": "Espaço em disco"}


def performance_findings(bottlenecks: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Gargalos da Etapa 3C como achados (o relatório completo fica na tela Desempenho)."""
    out = []
    for b in bottlenecks or []:
        if b["id"].startswith("low_space:"):
            continue  # a etapa "Sistema e hardware" já aponta pouco espaço livre
        prefix = b["id"].split(":", 1)[0].split("_", 1)[0]
        out.append(finding(
            "performance", "bottleneck", b["id"],
            title=b["title"], detail=b["problem"], kind="attention" if b["kind"] == "attention" else "info",
            classification=PERF_CLASSIFICATION.get(prefix, "Gargalo de desempenho"), risk="unknown", confidence=b["confidence"],
            evidence=b["evidence"], screen=b["screen"],
            extra={"priority": b["priority"], "impact": b["impact"], "cause": b["cause"], "recommendation": b["recommendation"],
                   "period": b["period"]},
        ))
    return out
