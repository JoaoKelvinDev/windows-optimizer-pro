"""Planos de execução e dupla confirmação (spec 18; ARCHITECTURE 9; Etapa 4A).

Fluxo:
1. `create` (1ª confirmação): a seleção vira um plano IMUTÁVEL. Para cada item o tipo de operação
   inspeciona o alvo AGORA e congela a fingerprint e o texto da revisão final. Itens bloqueados,
   protegidos, de tipo inexistente ou (na seleção em massa) que não sejam de baixo risco são recusados
   com motivo. Nada é executado.
2. `authorize` (2ª confirmação): recebe o hash do plano que a tela exibiu. Se não for igual ao do banco
   (recalculado a partir dos itens), recusa. Itens de alto risco exigem a frase digitada. Emite um
   token de uso único que vale 5 minutos (só o hash do token fica gravado).
3. A execução (executor.runner) consome o token e revalida cada alvo.

Marcar itens, abrir detalhes, analisar ou fechar janelas não chamam nada daqui.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..core import db
from ..core.errors import AUTHORIZATION_REQUIRED, InvalidParams, WopError
from ..core.logging_setup import get_logger
from ..executor import base

log = get_logger("authorization.plans")

DRAFT_TTL = timedelta(minutes=30)   # depois disso a revisão está velha: crie outro plano
TOKEN_TTL = timedelta(minutes=5)
MAX_ITEMS = 5000
ADMIN_LATER = "Exige administrador: disponível a partir da Etapa 4D."

now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)  # noqa: E731  (substituível nos testes)
is_admin: Callable[[], bool] = base.is_admin


class AuthorizationError(WopError):
    code = AUTHORIZATION_REQUIRED


def _canon(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _item_payload(row: Any) -> dict[str, Any]:
    return {"position": row["position"], "operation_type": row["operation_type"], "target": json.loads(row["target"]),
            "fingerprint": json.loads(row["fingerprint_json"]), "risk": row["risk"], "requires_admin": bool(row["requires_admin"]),
            "confirm_phrase": row["confirm_phrase"], "display": json.loads(row["display_json"] or "{}")}


def content_hash(plan_id: int, created_at: str, items: list[dict[str, Any]]) -> str:
    return hashlib.sha256(_canon({"plan": plan_id, "created_at": created_at, "items": items}).encode("utf-8")).hexdigest()


def _rejection(index: int, entry: Any, reason: str, display: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"index": index, "operation_type": entry.get("type") if isinstance(entry, dict) else None,
            "target": _target_view(entry.get("target")) if isinstance(entry, dict) else None, "reason": reason, "display": display or {}}


def create(selection: list[Any], *, source: str, bulk_low_risk: bool = False) -> dict[str, Any]:
    """1ª confirmação. `selection`: [{"type": str, "target": {...}, "recommendation_id"?: int}]."""
    if not selection:
        raise InvalidParams("Nenhum item selecionado.")
    if len(selection) > MAX_ITEMS:
        raise InvalidParams(f"No máximo {MAX_ITEMS} itens por plano.")
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()
    admin = is_admin()
    for i, entry in enumerate(selection):
        if not isinstance(entry, dict) or not isinstance(entry.get("type"), str) or not isinstance(entry.get("target"), dict):
            rejected.append(_rejection(i, entry, "Item em formato inválido."))
            continue
        op = base.get(entry["type"])
        if op is None:
            rejected.append(_rejection(i, entry, "Este tipo de operação ainda não está disponível."))
            continue
        key = entry["type"] + _canon(entry["target"])
        if key in seen:
            rejected.append(_rejection(i, entry, "Item repetido na seleção."))
            continue
        seen.add(key)
        try:
            insp = op.inspect(entry["target"])
        except Exception as exc:
            log.warning("Inspeção falhou para %s: %s", entry["type"], exc)
            rejected.append(_rejection(i, entry, "O alvo não pôde ser identificado com segurança."))
            continue
        risk = insp.risk
        if insp.blocked_reason:
            rejected.append(_rejection(i, entry, insp.blocked_reason, insp.display))
            continue
        if risk == "protected":
            rejected.append(_rejection(i, entry, "Item protegido: não pode ser alterado.", insp.display))
            continue
        if insp.fingerprint is None:
            rejected.append(_rejection(i, entry, "O alvo não existe mais ou não pôde ser identificado.", insp.display))
            continue
        if bulk_low_risk and risk != "low":
            rejected.append(_rejection(i, entry, "A seleção em massa só aceita itens de baixo risco: selecione este individualmente.",
                                       insp.display))
            continue
        if insp.requires_admin and not admin:
            rejected.append(_rejection(i, entry, ADMIN_LATER, insp.display))
            continue
        phrase = insp.confirm_phrase
        if risk == "unknown":  # sem informação suficiente: tratado como alto risco
            risk = "high"
        if risk == "high" and not phrase:
            phrase = str(insp.display.get("name") or entry["target"])
        if risk not in base.RISKS:
            rejected.append(_rejection(i, entry, "Risco não determinado.", insp.display))
            continue
        accepted.append({"operation_type": entry["type"], "target": entry["target"], "fingerprint": insp.fingerprint, "risk": risk,
                         "requires_admin": insp.requires_admin, "confirm_phrase": phrase if risk == "high" else None,
                         "display": insp.display, "recommendation_id": entry.get("recommendation_id")})
    if not accepted:
        return {"plan": None, "rejected": rejected}

    created = now().isoformat()
    with closing(db.open_database()) as conn:
        cur = conn.execute("INSERT INTO plans (created_at, status, content_hash, source, rejected_json) VALUES (?, 'draft', '', ?, ?)",
                           (created, source, _canon(rejected)))
        plan_id = int(cur.lastrowid)
        for pos, a in enumerate(accepted):
            rec_id = a["recommendation_id"] if isinstance(a["recommendation_id"], int) else None
            if rec_id is not None and not conn.execute("SELECT 1 FROM recommendations WHERE id = ?", (rec_id,)).fetchone():
                rec_id = None
            conn.execute(
                "INSERT INTO plan_items (plan_id, recommendation_id, operation_type, target, fingerprint_json, risk, requires_admin,"
                " confirm_phrase, display_json, position) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (plan_id, rec_id, a["operation_type"], _canon(a["target"]), _canon(a["fingerprint"]), a["risk"],
                 int(a["requires_admin"]), a["confirm_phrase"], _canon(a["display"]), pos))
        rows = conn.execute("SELECT * FROM plan_items WHERE plan_id = ? ORDER BY position", (plan_id,)).fetchall()
        h = content_hash(plan_id, created, [_item_payload(r) for r in rows])
        conn.execute("UPDATE plans SET content_hash = ? WHERE id = ?", (h, plan_id))
        conn.commit()
    log.info("Plano %s criado (%s): %d itens, %d recusados", plan_id, source, len(accepted), len(rejected))
    return {"plan": get(plan_id), "rejected": rejected}


def _load(conn: Any, plan_id: int) -> tuple[Any, list[Any]]:
    plan = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    if plan is None:
        raise InvalidParams(f"Plano {plan_id} não encontrado.")
    items = conn.execute("SELECT * FROM plan_items WHERE plan_id = ? ORDER BY position", (plan_id,)).fetchall()
    return plan, items


def _target_view(target: Any) -> Any:
    """Alvo para exibição: listas grandes (ex.: arquivos de uma limpeza) viram só a contagem.
    O hash e a execução usam o alvo completo gravado no banco."""
    if not isinstance(target, dict):
        return target
    return {k: ({"count": len(v)} if isinstance(v, list) and len(v) > 20 else v) for k, v in target.items()}


def _expired_draft(plan: Any) -> bool:
    return plan["status"] == "draft" and now() - datetime.fromisoformat(plan["created_at"]) > DRAFT_TTL


def get(plan_id: int) -> dict[str, Any]:
    """Exatamente o que a revisão final deve mostrar, com o hash que a tela devolve na autorização."""
    with closing(db.open_database()) as conn:
        plan, items = _load(conn, plan_id)
        ops = {r["plan_item_id"]: r for r in conn.execute(
            "SELECT o.* FROM operations o JOIN plan_items i ON i.id = o.plan_item_id WHERE i.plan_id = ? ORDER BY o.id", (plan_id,))}
    out_items = []
    for r in items:
        op = ops.get(r["id"])
        out_items.append({
            "id": r["id"], "position": r["position"], "operation_type": r["operation_type"], "target": _target_view(json.loads(r["target"])),
            "risk": r["risk"], "requires_admin": bool(r["requires_admin"]), "needs_phrase": r["confirm_phrase"] is not None,
            "confirm_phrase": r["confirm_phrase"], "display": json.loads(r["display_json"] or "{}"),
            "recommendation_id": r["recommendation_id"],
            "operation": None if op is None else {
                "id": op["id"], "result": op["result"], "error": op["error"], "bytes": op["bytes_measured"],
                "started_at": op["started_at"], "finished_at": op["finished_at"],
                "state_after": json.loads(op["state_after_json"]) if op["state_after_json"] else None},
        })
    sizes = [i["display"].get("size_bytes") for i in out_items]
    status = "expired" if _expired_draft(plan) else plan["status"]
    return {
        "id": plan["id"], "created_at": plan["created_at"], "status": status, "source": plan["source"],
        "content_hash": plan["content_hash"], "items": out_items, "rejected": json.loads(plan["rejected_json"] or "[]"),
        "estimated_bytes": sum(s for s in sizes if isinstance(s, int)),
        "requires_admin": sum(1 for i in out_items if i["requires_admin"]),
        "needs_phrase": [i["id"] for i in out_items if i["needs_phrase"]],
        "authorized_at": plan["authorized_at"], "finished_at": plan["finished_at"],
        "draft_expires_at": (datetime.fromisoformat(plan["created_at"]) + DRAFT_TTL).isoformat(),
    }


def verify_integrity(conn: Any, plan: Any, items: list[Any]) -> bool:
    return secrets.compare_digest(content_hash(plan["id"], plan["created_at"], [_item_payload(r) for r in items]), plan["content_hash"])


def authorize(plan_id: int, shown_hash: str, phrases: dict[str, Any] | None = None) -> dict[str, Any]:
    """2ª confirmação: só autoriza o plano exatamente como exibido. Devolve o token (uso único, 5 min)."""
    phrases = phrases or {}
    with closing(db.open_database()) as conn:
        plan, items = _load(conn, plan_id)
        if plan["status"] != "draft":
            raise AuthorizationError("Este plano não pode mais ser autorizado (já autorizado, executado ou cancelado).")
        if _expired_draft(plan):
            raise AuthorizationError("A revisão expirou (30 min). Revise a seleção de novo para gerar um plano atualizado.")
        if not verify_integrity(conn, plan, items):
            raise AuthorizationError("O plano gravado não confere com o próprio conteúdo. Nada será executado.")
        if not isinstance(shown_hash, str) or not secrets.compare_digest(shown_hash, plan["content_hash"]):
            raise AuthorizationError("A lista exibida não corresponde ao plano. Nada será executado: revise de novo.")
        missing = []
        for r in items:
            if r["confirm_phrase"] is None:
                continue
            typed = phrases.get(str(r["id"]))
            if not isinstance(typed, str) or typed.strip().casefold() != r["confirm_phrase"].strip().casefold():
                missing.append(r["id"])
        if missing:
            raise AuthorizationError("Digite o nome de cada item de alto risco para confirmar.", data={"items": missing})
        token = secrets.token_urlsafe(32)
        t = now()
        cur = conn.execute("UPDATE plans SET status = 'authorized', token_hash = ?, expires_at = ?, authorized_at = ? "
                           "WHERE id = ? AND status = 'draft'",
                           (hashlib.sha256(token.encode()).hexdigest(), (t + TOKEN_TTL).isoformat(), t.isoformat(), plan_id))
        if cur.rowcount != 1:
            raise AuthorizationError("O plano mudou de estado durante a autorização.")
        conn.commit()
    log.info("Plano %s autorizado", plan_id)
    return {"plan_id": plan_id, "token": token, "expires_at": (t + TOKEN_TTL).isoformat()}


def consume_token(conn: Any, plan_id: int, token: str) -> tuple[Any, list[Any]]:
    """Valida e INVALIDA o token (uso único). Passa o plano para 'executing'. Chamado só pelo executor."""
    plan, items = _load(conn, plan_id)
    if plan["status"] != "authorized" or not plan["token_hash"]:
        raise AuthorizationError("Plano sem autorização válida: confirme na revisão final.")
    if not isinstance(token, str) or not secrets.compare_digest(hashlib.sha256(token.encode()).hexdigest(), plan["token_hash"]):
        raise AuthorizationError("Token de execução inválido.")
    if now() > datetime.fromisoformat(plan["expires_at"]):
        conn.execute("UPDATE plans SET status = 'cancelled', token_hash = NULL, finished_at = ? WHERE id = ?", (now().isoformat(), plan_id))
        conn.commit()
        raise AuthorizationError("A autorização expirou (5 min). Revise e confirme de novo.")
    if not verify_integrity(conn, plan, items):
        raise AuthorizationError("O plano gravado não confere com o que foi autorizado. Nada será executado.")
    cur = conn.execute("UPDATE plans SET status = 'executing', token_hash = NULL, token_used_at = ? "
                       "WHERE id = ? AND status = 'authorized' AND token_hash = ?", (now().isoformat(), plan_id, plan["token_hash"]))
    if cur.rowcount != 1:
        raise AuthorizationError("Token já utilizado.")
    conn.commit()
    return plan, items


def cancel_draft(plan_id: int) -> dict[str, Any]:
    """VOLTAR / CANCELAR antes da execução."""
    with closing(db.open_database()) as conn:
        plan, _ = _load(conn, plan_id)
        if plan["status"] not in ("draft", "authorized"):
            raise InvalidParams("Só é possível cancelar um plano que ainda não começou.")
        conn.execute("UPDATE plans SET status = 'cancelled', token_hash = NULL, finished_at = ? WHERE id = ? AND status IN ('draft','authorized')",
                     (now().isoformat(), plan_id))
        conn.commit()
    return {"plan_id": plan_id, "status": "cancelled"}
