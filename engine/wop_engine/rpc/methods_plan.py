"""Planos, autorização, execução, reversão e quarentena (Etapa 4A).

Ordem obrigatória (spec 18.5): plan.create (1ª confirmação) → plan.get (revisão final) →
plan.authorize com o hash exibido (2ª confirmação) → plan.execute com o token de uso único.
Nenhum outro método executa alterações. Sem tipos de operação registrados (cada subetapa da
Fase 4 registra os seus), plan.create recusa todos os itens.
"""

from __future__ import annotations

from contextlib import closing
from typing import Any

from ..authorization import plans
from ..core import db
from ..core.errors import InvalidParams
from ..executor import base, runner
from ..journal import quarantine
from .registry import Param, method


@method("plan.types")
def types() -> dict[str, Any]:
    """Tipos de operação disponíveis nesta versão."""
    return {"types": [{"type": t, "label": base.get(t).label, "reversible": base.get(t).reversible} for t in base.registered()],  # type: ignore[union-attr]
            "admin": base.is_admin()}


@method("plan.create", params={"items": Param(list), "source": Param(str), "bulk_low_risk": Param(bool, required=False)})
def create(items: list[Any], source: str, bulk_low_risk: bool = False) -> dict[str, Any]:
    """1ª confirmação: cria o plano imutável. Não executa nada."""
    if not source.strip() or len(source) > 40:
        raise InvalidParams("Origem inválida.")
    return plans.create(items, source=source, bulk_low_risk=bulk_low_risk)


@method("plan.get", params={"plan_id": Param(int)})
def get(plan_id: int) -> dict[str, Any]:
    return plans.get(plan_id)


@method("plan.authorize", params={"plan_id": Param(int), "content_hash": Param(str), "phrases": Param(dict, required=False)})
def authorize(plan_id: int, content_hash: str, phrases: dict[str, Any] | None = None) -> dict[str, Any]:
    """2ª confirmação: autoriza exatamente o plano exibido. Devolve o token de execução."""
    return plans.authorize(plan_id, content_hash, phrases)


@method("plan.execute", params={"plan_id": Param(int), "token": Param(str)})
def execute(plan_id: int, token: str) -> dict[str, Any]:
    return runner.execute(plan_id, token)


@method("plan.status", params={"plan_id": Param(int)})
def status(plan_id: int) -> dict[str, Any]:
    return runner.status(plan_id)


@method("plan.cancel", params={"plan_id": Param(int)})
def cancel(plan_id: int) -> dict[str, Any]:
    return runner.cancel(plan_id)


@method("operation.revert", params={"operation_id": Param(int)})
def revert(operation_id: int) -> dict[str, Any]:
    return runner.revert(operation_id)


@method("quarantine.list", params={"include_restored": Param(bool, required=False)})
def quarantine_list(include_restored: bool = False) -> dict[str, Any]:
    with closing(db.open_database()) as conn:
        items = quarantine.list_items(conn, include_restored=include_restored)
    return {"items": items, "retention_days": quarantine.RETENTION_DAYS}


@method("quarantine.restore", params={"item_id": Param(int), "keep_both": Param(bool, required=False)})
def quarantine_restore(item_id: int, keep_both: bool = False) -> dict[str, Any]:
    """Restaura um arquivo ao local original; nunca sobrescreve (conflito → pergunta)."""
    with closing(db.open_database()) as conn:
        try:
            return quarantine.restore(conn, item_id, on_conflict="keep_both" if keep_both else "fail")
        except quarantine.QuarantineError as exc:
            raise InvalidParams(str(exc)) from exc
