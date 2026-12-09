"""Comparação de duas análises completas (spec 2.1 e 10; Etapa 5B). Função pura sobre o resultado de `scan.get`.

- Só compara análises COM índice de saúde (feitas a partir da Etapa 3D). A mais antiga é o "antes".
- Achados são casados pela identidade estável (módulo + tipo de alvo + alvo): novos, resolvidos e que continuam.
- Números vêm dos resumos gravados em cada etapa. Uma etapa que não terminou nas duas não é comparada.
- A comparação mostra diferenças; não afirma a causa. Medições de desempenho são momentâneas (30 s).
"""

from __future__ import annotations

from typing import Any

GB = 1024**3


class NotComparable(ValueError):
    """As análises escolhidas não podem ser comparadas (motivo na mensagem, para o usuário)."""


def _key(f: dict[str, Any]) -> tuple[str, str, str]:
    return (str(f.get("module")), str(f.get("target_type")), str(f.get("target_id")))


def _step(scan: dict[str, Any], step_id: str) -> dict[str, Any] | None:
    """Resumo da etapa se ela terminou (concluída); senão None."""
    for s in scan.get("steps", []):
        if s.get("id") == step_id:
            return (s.get("summary") or {}) if s.get("status") == "completed" else None
    return None


def _finding_view(f: dict[str, Any]) -> dict[str, Any]:
    return {"module": f.get("module"), "target_type": f.get("target_type"), "target_id": f.get("target_id"),
            "title": f.get("title"), "detail": f.get("detail"), "kind": f.get("kind"), "classification": f.get("classification")}


def _health(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    hb, ha = before["health"], after["health"]
    dims_b = {d["id"]: d for d in hb["dimensions"]}
    dims = []
    for da in ha["dimensions"]:
        db_ = dims_b.get(da["id"])
        both = bool(db_ and db_["evaluated"] and da["evaluated"])
        dims.append({
            "id": da["id"], "label": da["label"], "max": da["max"],
            "before_penalty": db_["penalty"] if db_ else None, "after_penalty": da["penalty"],
            "before_evaluated": bool(db_ and db_["evaluated"]), "after_evaluated": bool(da["evaluated"]),
            # positivo = melhorou (perdeu menos pontos)
            "change": round(db_["penalty"] - da["penalty"], 1) if both and db_ else None,
            "before_reasons": [i["reason"] for i in (db_ or {}).get("items", [])],
            "after_reasons": [i["reason"] for i in da.get("items", [])],
        })
    return {"before": hb["score"], "after": ha["score"], "change": ha["score"] - hb["score"],
            "before_band": hb["band"], "before_band_label": hb["band_label"],
            "after_band": ha["band"], "after_band_label": ha["band_label"], "dimensions": dims}


# (id, rótulo, etapa, extrator, unidade, melhor quando: "lower" | "higher" | None = só informa)
_METRICS: list[tuple[str, str, str, Any, str, str | None]] = [
    ("cleanup_recoverable", "Espaço recuperável pela limpeza", "cleanup", lambda s: s.get("recoverable_bytes"), "bytes", None),
    ("service_failures", "Falhas de serviços (últimos 7 dias)", "performance",
     lambda s: (s.get("events") or {}).get("service_failure", 0) if s.get("events_evaluated") else None, "count", "lower"),
    ("app_failures", "Programas que travaram ou fecharam 3+ vezes (7 dias)", "performance",
     lambda s: s.get("repeated_app_failures") if s.get("events_evaluated") else None, "count", "lower"),
    ("perf_attention", "Gargalos de desempenho que merecem atenção", "performance", lambda s: s.get("attention"), "count", "lower"),
    ("startup_enabled", "Itens de inicialização ativos", "startup", lambda s: s.get("enabled"), "count", None),
    ("apps_total", "Aplicativos instalados", "apps", lambda s: s.get("total"), "count", None),
    ("services_running", "Serviços em execução", "services", lambda s: s.get("running"), "count", None),
    ("processes_total", "Processos em execução no momento", "processes", lambda s: s.get("total"), "count", None),
    ("cpu_avg", "CPU média na medição", "performance", lambda s: s.get("cpu_avg"), "percent", None),
    ("ram_avg", "RAM média na medição", "performance", lambda s: s.get("ram_avg"), "percent", None),
]


def _metric(id_: str, label: str, unit: str, better: str | None, b: Any, a: Any, note: str | None = None) -> dict[str, Any]:
    num = isinstance(b, (int, float)) and isinstance(a, (int, float))
    change = round(a - b, 1) if num else None
    trend = None
    if change is not None and better and change != 0:
        trend = "better" if (change < 0) == (better == "lower") else "worse"
    return {"id": id_, "label": label, "unit": unit, "before": b, "after": a, "change": change, "trend": trend, "note": note}


def _metrics(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for id_, label, step, get, unit, better in _METRICS:
        sb, sa = _step(before, step), _step(after, step)
        if sb is None or sa is None:
            continue
        b, a = get(sb), get(sa)
        if b is None and a is None:
            continue
        note = "Medição momentânea de 30 s: varia com o que estava aberto." if id_ in ("cpu_avg", "ram_avg", "processes_total") else None
        out.append(_metric(id_, label, unit, better, b, a, note))
    vols_b = {v["mountpoint"]: v for v in (before.get("system") or {}).get("volumes", [])}
    for v in (after.get("system") or {}).get("volumes", []):
        vb = vols_b.get(v["mountpoint"])
        if vb:
            out.append(_metric(f"free:{v['mountpoint']}", f"Espaço livre em {v['mountpoint']}", "bytes", "higher",
                               vb.get("free_bytes"), v.get("free_bytes")))
    return out


def compare(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Compara duas análises (em qualquer ordem: a mais antiga vira "antes")."""
    if a.get("id") == b.get("id"):
        raise NotComparable("Escolha duas análises diferentes.")
    for s in (a, b):
        if s.get("status") == "running":
            raise NotComparable("Uma das análises ainda está em andamento.")
        if not s.get("health"):
            raise NotComparable("Só é possível comparar análises com índice de saúde (feitas a partir da versão com "
                                "recomendações). Faça uma nova análise completa para comparar.")
    before, after = sorted((a, b), key=lambda s: (s.get("started_at") or "", s.get("id") or 0))

    warnings: list[str] = []
    if before["health"].get("methodology_version") != after["health"].get("methodology_version"):
        warnings.append("As análises usam versões diferentes da metodologia do índice: a diferença de pontos pode vir da regra, não do computador.")
    for label, s in (("antes", before), ("depois", after)):
        if s["health"].get("partial"):
            warnings.append(f"Índice parcial na análise de {label}: {', '.join(s['health'].get('not_evaluated', []))} não avaliado(s).")
    skipped = sorted({st["id"] for s in (before, after) for st in s.get("steps", []) if st.get("status") != "completed"})
    if skipped:
        warnings.append(f"Etapas que não terminaram em pelo menos uma das análises (números dessas etapas não comparados): {', '.join(skipped)}.")

    fb = {_key(f): f for f in before.get("findings", [])}
    fa = {_key(f): f for f in after.get("findings", [])}
    new = [_finding_view(fa[k]) for k in fa if k not in fb]
    resolved = [_finding_view(fb[k]) for k in fb if k not in fa]
    persisting = [{**_finding_view(fa[k]), "kind_before": fb[k].get("kind")} for k in fa if k in fb]

    return {
        "before": {"id": before["id"], "started_at": before.get("started_at"), "status": before.get("status")},
        "after": {"id": after["id"], "started_at": after.get("started_at"), "status": after.get("status")},
        "health": _health(before, after),
        "findings": {"new": new, "resolved": resolved, "persisting": persisting},
        "metrics": _metrics(before, after),
        "warnings": warnings,
        "note": "A comparação mostra o que mudou entre as duas análises; não prova a causa. Mudanças podem vir de ações "
                "do aplicativo, de você, de atualizações ou de outros programas.",
    }
