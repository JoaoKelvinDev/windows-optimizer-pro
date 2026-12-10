"""Planos, autorização, execução, reversão e quarentena (Etapa 4A).

Ordem obrigatória (spec 18.5): plan.create (1ª confirmação) → plan.get (revisão final) →
plan.authorize com o hash exibido (2ª confirmação) → plan.execute com o token de uso único.
Nenhum outro método executa alterações. Sem tipos de operação registrados (cada subetapa da
Fase 4 registra os seus), plan.create recusa todos os itens.

Etapa 4B: tipos de limpeza (quarentena de arquivos, Lixeira, esvaziar a quarentena). Os atalhos
plan.create_cleanup / plan.create_quarantine_purge só MONTAM a seleção (somente leitura) e chamam a
mesma 1ª confirmação; a execução continua exigindo a 2ª confirmação e o token.
"""

from __future__ import annotations

from contextlib import closing
from typing import Any

from ..authorization import plans
from ..core import db, settings
from ..core.errors import InvalidParams
from ..core.logging_setup import get_logger
from ..executor import base, cleanup_ops, process_ops, runner, service_ops, startup_ops, uninstall_ops
from ..journal import history, journal, quarantine
from .registry import Param, method

log = get_logger("rpc.plan")

cleanup_ops.register_all()
startup_ops.register_all()
service_ops.register_all()
process_ops.register_all()
uninstall_ops.register_all()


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
        protected = quarantine.needs_admin(conn, item_id=item_id)
        if not (protected and not base.is_admin()):
            try:
                return quarantine.restore(conn, item_id, on_conflict="keep_both" if keep_both else "fail")
            except quarantine.QuarantineError as exc:
                raise InvalidParams(str(exc)) from exc
    return _elevated_restore("qrestore_item", item_id, keep_both)


def _elevated_restore(kind: str, ref_id: int, keep_both: bool) -> dict[str, Any]:
    """Arquivos que vieram de pastas protegidas do Windows voltam pelo processo de administrador (UAC)."""
    res = runner.elevated_call(kind, ref_id, {"keep_both": keep_both})
    if res is None:
        raise InvalidParams("Permissão de administrador negada no Windows (UAC). Nada foi restaurado.")
    if res.get("error"):
        raise InvalidParams(res["error"])
    return res


@method("plan.create_cleanup", params={"rules": Param(list)})
def create_cleanup(rules: list[Any]) -> dict[str, Any]:
    """1ª confirmação da limpeza: lista exata de AGORA para as categorias escolhidas. Não executa nada."""
    if not rules or not all(isinstance(r, str) for r in rules):
        raise InvalidParams("Escolha ao menos uma categoria.")
    selection = cleanup_ops.cleanup_selection(list(dict.fromkeys(rules)))
    if not selection:
        return {"plan": None, "rejected": [], "message": "Nada a limpar nas categorias escolhidas neste momento."}
    return plans.create(selection, source="cleanup")


@method("plan.create_quarantine_purge", params={"operation_ids": Param(list, required=False), "expired_only": Param(bool, required=False)})
def create_quarantine_purge(operation_ids: list[Any] | None = None, expired_only: bool = False) -> dict[str, Any]:
    """1ª confirmação para esvaziar a quarentena (grupos escolhidos, só os vencidos ou tudo)."""
    if operation_ids is not None and not all(isinstance(i, int) for i in operation_ids):
        raise InvalidParams("Grupos inválidos.")
    selection = cleanup_ops.purge_selection(operation_ids, expired_only=expired_only)
    if not selection:
        return {"plan": None, "rejected": [], "message": "A quarentena não tem arquivos para excluir."}
    return plans.create(selection, source="quarantine")


@method("quarantine.summary")
def quarantine_summary() -> dict[str, Any]:
    """Grupos na quarentena, com tamanho, vencimento e o total vencido (para o aviso)."""
    with closing(db.open_database()) as conn:
        return quarantine.summary(conn)


@method("quarantine.restore_group", params={"operation_id": Param(int), "keep_both": Param(bool, required=False)})
def quarantine_restore_group(operation_id: int, keep_both: bool = False) -> dict[str, Any]:
    """Restaura um grupo inteiro; arquivos com conflito ficam na quarentena (nada é sobrescrito)."""
    with closing(db.open_database()) as conn:
        protected = quarantine.needs_admin(conn, operation_id=operation_id)
        if not (protected and not base.is_admin()):
            try:
                return quarantine.restore_group(conn, operation_id, keep_both=keep_both)
            except quarantine.QuarantineError as exc:
                raise InvalidParams(str(exc)) from exc
    return _elevated_restore("qrestore_group", operation_id, keep_both)


_HISTORY_FILTERS = ("since", "until", "module", "type", "result", "source", "query")


@method("history.list", params={"filters": Param(dict, required=False), "offset": Param(int, required=False),
                                "limit": Param(int, required=False)})
def history_list(filters: dict[str, Any] | None = None, offset: int = 0, limit: int = 50) -> dict[str, Any]:
    """Histórico de alterações (somente leitura), mais recentes primeiro."""
    clean: dict[str, Any] = {}
    for k, v in (filters or {}).items():
        if k not in _HISTORY_FILTERS:
            raise InvalidParams(f"Filtro desconhecido: {k}.")
        if v in (None, ""):
            continue
        if not isinstance(v, str) or len(v) > 200:
            raise InvalidParams(f"Filtro inválido: {k}.")
        clean[k] = v
    with closing(db.open_database()) as conn:
        return {**history.list_operations(conn, clean, offset=offset, limit=limit), "admin": base.is_admin()}


@method("history.get", params={"operation_id": Param(int)})
def history_get(operation_id: int) -> dict[str, Any]:
    """Uma alteração com todos os detalhes. Para as reversíveis, confere AGORA se o item mudou depois (sem alterar nada)."""
    with closing(db.open_database()) as conn:
        out = history.get_operation(conn, operation_id)
    if out is None:
        raise InvalidParams(f"Operação {operation_id} não encontrada.")
    undo = out["undo"]
    if undo["kind"] == "revert" and undo["available"]:
        op = base.get(out["operation_type"])
        try:
            with closing(db.open_database()) as conn:
                raw_target = journal.operation(conn, operation_id)["target"]  # type: ignore[index]
            current = op.current_state(raw_target) if op else None
        except Exception:
            current = None
            undo.update(available=False, reason="Não foi possível conferir o estado atual do item agora.")
        else:
            out["state_now"] = current
            if current != out["state_after"]:
                undo.update(available=False, changed=True, reason=(
                    "O item foi alterado depois desta operação (por você ou por outro programa). Desfazer agora "
                    "sobrescreveria essa mudança, por isso está bloqueado."))
    out["admin"] = base.is_admin()
    return out


@method("history.retention_preview", params={"days": Param(int)})
def history_retention_preview(days: int) -> dict[str, Any]:
    """Quantos registros sairiam com esta retenção (só os que não podem mais ser desfeitos). Não apaga nada."""
    if days not in settings.SPECS["history.retention_days"].allowed:
        raise InvalidParams("Prazo de retenção não permitido.")
    with closing(db.open_database()) as conn:
        return history.retention_preview(conn, days)


@method("history.set_retention", params={"days": Param(int)})
def history_set_retention(days: int) -> dict[str, Any]:
    """Grava a retenção e já aplica: remove só registros do app que não podem mais ser desfeitos."""
    with closing(db.open_database()) as conn:
        settings.set_value(conn, "history.retention_days", days)
        removed = history.prune(conn, days)
    log.info("Retenção do histórico: %s dia(s); removidos %s plano(s), %s operação(ões)", days, removed["plans"], removed["operations"])
    return removed


@method("operation.recent", params={"type_prefix": Param(str)})
def operation_recent(type_prefix: str) -> dict[str, Any]:
    """Alterações feitas pelo aplicativo que ainda podem ser restauradas (ex.: "service.")."""
    if not type_prefix or len(type_prefix) > 40:
        raise InvalidParams("Prefixo inválido.")
    with closing(db.open_database()) as conn:
        return {"operations": journal.recent(conn, type_prefix), "admin": base.is_admin()}
