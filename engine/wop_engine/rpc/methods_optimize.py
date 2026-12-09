"""Otimização inteligente (spec 8; Etapa 4F-2).

Reúne as recomendações da última análise numa lista revisável e transforma as escolhidas em UM plano
(`source="optimize"`), que passa pela mesma revisão, dupla confirmação, registro e reversão das outras
telas. Nada aqui executa: só lê, confere o estado de AGORA (a mesma revisão de cada tipo de operação)
e cria o plano.

Ligação recomendação → operação:
- Limpeza (baixo risco, caches, Lixeira): categorias de limpeza → lista exata de arquivos de agora;
- Inicialização (inicia com o Windows ou entrada órfã): `startup.disable` (decisão de 09/12: órfãs são
  desativadas, não apagadas);
- Serviço sem arquivo: `service.set_start_type` → Desativado;
- o resto (investigar, energia, espaço manual…) é orientação: feito pelo usuário.

Modos (spec 8.1), calculados com o risco de AGORA:
- seguro: baixo risco e reversível;
- personalizado: baixo e moderado;
- avançado: também alto risco (nome digitado na confirmação).
"""

from __future__ import annotations

import json
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from ..authorization import plans
from ..collectors import cleanup as cleanup_col
from ..core import db
from ..core.errors import InvalidParams
from ..executor import base, cleanup_ops
from . import methods_plan  # noqa: F401  (registra os tipos de operação)
from .registry import Param, method

STALE_DAYS = 7
TIERS = ("safe", "custom", "advanced")
MODULE_ORDER = {"cleanup": 0, "startup": 1, "services": 2}
_RISK_ORDER = {"low": 0, "moderate": 1, "high": 2}


# --------------------------------------------------------------------------- ligação recomendação → operação


def _rules() -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in cleanup_col.load_rules()["rules"]}


def cleanup_rules_for(rec: dict[str, Any], finding: dict[str, Any], rules: dict[str, dict[str, Any]]) -> list[str]:
    """Categorias de limpeza que uma recomendação de limpeza cobre."""
    if rec["target_id"] == "low_risk":
        listed = [r for r in (finding.get("rules") or []) if r in rules]
        if listed:
            return listed
        # análises anteriores à 4F-2 não gravavam a lista: mesmas regras que o achado soma (baixo risco, sem admin)
        return [r["id"] for r in rules.values() if r["risk"] == "low" and r["kind"] == "files" and not r.get("requires_admin")]
    rule = rules.get(rec["target_id"])
    return [rule["id"]] if rule and rule["kind"] in ("files", "recycle_bin", "do_cache") else []


def link(rec: dict[str, Any], finding: dict[str, Any], rules: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Como o aplicativo faz esta recomendação: {"kind": "cleanup", "rules": [...]} ou {"kind": "op", "type", "target"}."""
    if rec.get("how") != "app":
        return None
    signal = finding.get("signal")
    if rec["module"] == "cleanup":
        ids = cleanup_rules_for(rec, finding, rules)
        return {"kind": "cleanup", "rules": ids} if ids else None
    if rec["module"] == "startup" and signal in ("startup_enabled", "orphan"):
        return {"kind": "op", "type": "startup.disable", "target": {"id": rec["target_id"]}}
    if rec["module"] == "services" and signal == "missing_file":
        return {"kind": "op", "type": "service.set_start_type", "target": {"name": rec["target_id"], "start_type": "disabled"}}
    return None


def tier_of(risk: str, reversible: bool) -> str:
    if risk == "low" and reversible:
        return "safe"
    return "custom" if risk in ("low", "moderate") else "advanced"


# --------------------------------------------------------------------------- leitura


def _latest_scan(conn: Any) -> Any:
    return conn.execute(
        "SELECT s.* FROM scans s WHERE s.status IN ('completed', 'partial') AND EXISTS ("
        "SELECT 1 FROM recommendations r JOIN findings f ON f.id = r.finding_id WHERE f.scan_id = s.id) ORDER BY s.id DESC LIMIT 1"
    ).fetchone()


def _load_recs(conn: Any, *, scan_id: int | None = None, ids: list[int] | None = None) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    sql = ("SELECT r.id, r.data_json, f.data_json AS finding_json, f.scan_id FROM recommendations r "
           "JOIN findings f ON f.id = r.finding_id WHERE r.data_json IS NOT NULL AND ")
    if ids is not None:
        rows = conn.execute(sql + f"r.id IN ({','.join('?' * len(ids))}) ORDER BY r.priority, r.id", ids).fetchall()
    else:
        rows = conn.execute(sql + "f.scan_id = ? ORDER BY r.priority, r.id", (scan_id,)).fetchall()
    return [({**json.loads(r["data_json"]), "id": r["id"], "scan_id": r["scan_id"]}, json.loads(r["finding_json"] or "{}"))
            for r in rows]


def _applied(conn: Any, rec_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Recomendações já feitas por um plano (ao menos uma operação com sucesso)."""
    if not rec_ids:
        return {}
    rows = conn.execute(
        "SELECT i.recommendation_id AS rid, i.plan_id, o.finished_at, o.result FROM plan_items i "
        "JOIN operations o ON o.plan_item_id = i.id "
        f"WHERE i.recommendation_id IN ({','.join('?' * len(rec_ids))}) AND o.result = 'success' ORDER BY o.id",
        rec_ids).fetchall()
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        out[r["rid"]] = {"plan_id": r["plan_id"], "at": r["finished_at"]}
    return out


def _check_op(lk: dict[str, Any]) -> dict[str, Any]:
    """Revisão de agora (a mesma do plano), sem criar nada."""
    op = base.get(lk["type"])
    if op is None:
        return {"status": "unavailable", "reason": "Este tipo de operação não está disponível."}
    try:
        insp = op.inspect(lk["target"])
    except Exception:
        return {"status": "unavailable", "reason": "O item não pôde ser conferido agora."}
    current = insp.display.get("current")
    if insp.blocked_reason:
        # "Já está desativado." etc.: o estado pretendido já foi alcançado (por aqui ou por fora)
        done = insp.blocked_reason.startswith("Já ")
        return {"status": "resolved" if done else "unavailable", "reason": insp.blocked_reason, "current": current}
    if insp.risk == "protected":
        return {"status": "unavailable", "reason": "Item protegido: não pode ser alterado.", "current": current}
    if insp.fingerprint is None:
        return {"status": "gone", "reason": "O item não existe mais.", "current": current}
    risk = "high" if insp.risk == "unknown" else insp.risk
    return {"status": "ready", "risk": risk, "requires_admin": bool(insp.requires_admin), "current": current,
            "reversible": bool(op.reversible), "needs_phrase": risk == "high", "technical": {
                "operation": lk["type"], "target": lk["target"], "path": insp.display.get("path"), "note": insp.display.get("note")}}


def _check_cleanup(lk: dict[str, Any], rules: dict[str, dict[str, Any]]) -> dict[str, Any]:
    chosen = [rules[r] for r in lk["rules"]]
    recycle = any(r["kind"] == "recycle_bin" for r in chosen)
    risk = max((("moderate" if r["kind"] == "recycle_bin" else r["risk"]) for r in chosen), key=lambda x: _RISK_ORDER.get(x, 2))
    return {"status": "ready", "risk": risk, "requires_admin": any(bool(r.get("requires_admin")) for r in chosen),
            "reversible": not recycle and all(r["kind"] == "files" for r in chosen), "needs_phrase": False,
            "current": None, "technical": {"operation": "cleanup", "rules": [{"id": r["id"], "label": r["label"]} for r in chosen],
                                           "note": "A lista exata de arquivos é montada na revisão, com o que existe agora."}}


def _age_days(finished_at: str | None) -> float | None:
    if not finished_at:
        return None
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(finished_at)).total_seconds() / 86400
    except ValueError:
        return None


@method("optimize.list")
def optimize_list() -> dict[str, Any]:
    """Recomendações da última análise: o que o aplicativo pode fazer (conferido agora) e orientações manuais."""
    with closing(db.open_database()) as conn:
        scan = _latest_scan(conn)
        if scan is None:
            return {"scan": None, "actions": [], "manual": [], "stale_days": STALE_DAYS}
        recs = _load_recs(conn, scan_id=scan["id"])
        applied = _applied(conn, [r["id"] for r, _ in recs])
    rules = _rules()
    actions, manual = [], []
    for rec, finding in recs:
        lk = link(rec, finding, rules)
        if lk is None:
            manual.append(rec)
            continue
        if finding.get("signal") == "orphan":  # análises antigas diziam "Remover"; a ação é desativar (reversível)
            rec = {**rec, "action": rec["action"].replace("Remover a entrada órfã", "Desativar a entrada órfã"),
                   "target_state": "Entrada desativada"}
        check = _check_cleanup(lk, rules) if lk["kind"] == "cleanup" else _check_op(lk)
        reversible = bool(rec.get("reversible")) and check.get("reversible", True)
        risk = check.get("risk") or rec.get("risk")
        actions.append({**rec, "check": check, "applied": applied.get(rec["id"]),
                        "tier": tier_of(risk, reversible) if check["status"] == "ready" else None,
                        "risk_now": risk, "reversible_now": reversible})
    actions.sort(key=lambda a: (a["check"]["status"] != "ready", MODULE_ORDER.get(a["module"], 9), a["priority"]))
    age = _age_days(scan["finished_at"])
    return {"scan": {"id": scan["id"], "finished_at": scan["finished_at"], "status": scan["status"],
                     "age_days": age, "stale": age is not None and age > STALE_DAYS},
            "actions": actions, "manual": manual, "stale_days": STALE_DAYS}


# --------------------------------------------------------------------------- plano


@method("optimize.create", params={"recommendation_ids": Param(list), "bulk_low_risk": Param(bool, required=False)})
def optimize_create(recommendation_ids: list[Any], bulk_low_risk: bool = False) -> dict[str, Any]:
    """1ª confirmação: um plano único com as recomendações escolhidas (limpeza + inicialização + serviços). Não executa."""
    ids = list(dict.fromkeys(recommendation_ids))
    if not ids or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        raise InvalidParams("Escolha ao menos uma recomendação.")
    with closing(db.open_database()) as conn:
        found = _load_recs(conn, ids=ids)
    rules = _rules()
    by_id = {rec["id"]: (rec, finding) for rec, finding in found}
    skipped: list[dict[str, Any]] = []
    selection: list[dict[str, Any]] = []
    ordered = sorted(ids, key=lambda i: (MODULE_ORDER.get(by_id[i][0]["module"], 9), by_id[i][0]["priority"]) if i in by_id else (99, 0))
    for rid in ordered:
        if rid not in by_id:
            skipped.append({"recommendation_id": rid, "reason": "Recomendação não encontrada."})
            continue
        rec, finding = by_id[rid]
        lk = link(rec, finding, rules)
        if lk is None:
            skipped.append({"recommendation_id": rid, "action": rec["action"], "reason": "Orientação manual: o aplicativo não executa."})
            continue
        if lk["kind"] == "cleanup":
            entries = cleanup_ops.cleanup_selection(lk["rules"])
            if not entries:
                skipped.append({"recommendation_id": rid, "action": rec["action"], "reason": "Nada a limpar nesta categoria agora."})
            selection += [{**e, "recommendation_id": rid} for e in entries]
        else:
            selection.append({"type": lk["type"], "target": lk["target"], "recommendation_id": rid})
    if not selection:
        return {"plan": None, "rejected": [], "skipped": skipped, "message": "Nenhuma das ações escolhidas pode ser feita agora."}
    res = plans.create(selection, source="optimize", bulk_low_risk=bulk_low_risk)
    for r in res.get("rejected", []):
        idx = r.get("index")
        if isinstance(idx, int) and 0 <= idx < len(selection):
            r["recommendation_id"] = selection[idx]["recommendation_id"]
    return {**res, "skipped": skipped}
