"""Execução de planos autorizados e reversão (ARCHITECTURE 9–10; Etapa 4A).

Para cada item, na ordem do plano:
1. inspeciona o alvo DE NOVO; bloqueado → `skipped_blocked`; fingerprint diferente ou alvo sumiu →
   `skipped_changed` (o usuário é informado; nada é alterado);
2. grava o backup do estado original; se falhar, a operação NÃO roda (`failed`);
3. executa e grava o estado depois.
A lista autorizada nunca é ampliada. Cancelar para antes do próximo item; os restantes ficam
`cancelled`. Um plano por vez.
"""

from __future__ import annotations

import json
import threading
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from ..authorization import plans
from ..core import db
from ..core.errors import InvalidParams, WopError
from ..core.logging_setup import get_logger
from ..journal import journal
from . import base

log = get_logger("executor.runner")

_lock = threading.Lock()
_running: dict[int, "Execution"] = {}


class Context:
    def __init__(self, execution: "Execution", operation_id: int) -> None:
        self._execution = execution
        self.operation_id = operation_id
        self.plan_id = execution.plan_id
        self.conn = execution.conn

    @property
    def cancelled(self) -> bool:
        return self._execution.cancel_event.is_set()


class Execution:
    def __init__(self, plan_id: int, items: list[Any]) -> None:
        self.plan_id = plan_id
        self.items = items
        self.conn: Any = None  # aberta na thread que executa (SQLite não compartilha conexão entre threads)
        self.cancel_event = threading.Event()
        self.current: int | None = None
        self.thread: threading.Thread | None = None

    def run(self) -> None:
        results: list[str] = []
        self.conn = db.open_database()
        try:
            for row in self.items:
                if self.cancel_event.is_set():
                    journal.record(self.conn, row["id"], "cancelled", error="Cancelado antes de começar este item.")
                    results.append("cancelled")
                    continue
                self.current = row["id"]
                results.append(self._run_item(row))
        except Exception:  # nunca deixa o plano em 'executing'
            log.exception("Falha inesperada na execução do plano %s", self.plan_id)
            results.append("failed")
        finally:
            self.current = None
            if self.cancel_event.is_set():
                final = "partial" if "success" in results else "cancelled"
            elif results and all(r == "success" for r in results):
                final = "done"
            elif "success" in results:
                final = "partial"
            else:
                final = "failed"
            self.conn.execute("UPDATE plans SET status = ?, finished_at = ? WHERE id = ?",
                              (final, datetime.now(timezone.utc).isoformat(), self.plan_id))
            self.conn.commit()
            self.conn.close()
            with _lock:
                _running.pop(self.plan_id, None)
            log.info("Plano %s terminou: %s (%s)", self.plan_id, final, results)

    def _run_item(self, row: Any) -> str:
        target = json.loads(row["target"])
        frozen = json.loads(row["fingerprint_json"])
        op = base.get(row["operation_type"])
        if op is None:
            journal.record(self.conn, row["id"], "skipped_blocked", error="Tipo de operação indisponível.")
            return "skipped_blocked"
        try:
            insp = op.inspect(target)
        except Exception as exc:
            journal.record(self.conn, row["id"], "skipped_blocked", error=f"O alvo não pôde ser identificado com segurança: {exc}")
            return "skipped_blocked"
        if insp.blocked_reason or insp.risk == "protected":
            journal.record(self.conn, row["id"], "skipped_blocked", state_before=insp.fingerprint,
                           error=insp.blocked_reason or "Item protegido.")
            return "skipped_blocked"
        if insp.fingerprint is None:
            journal.record(self.conn, row["id"], "skipped_changed", error="O alvo não existe mais.")
            return "skipped_changed"
        if insp.fingerprint != frozen:
            journal.record(self.conn, row["id"], "skipped_changed", state_before=insp.fingerprint,
                           error="O alvo mudou depois da revisão final; nada foi alterado. Analise e autorize de novo se quiser.")
            return "skipped_changed"
        if row["requires_admin"] and not plans.is_admin():
            journal.record(self.conn, row["id"], "skipped_blocked", state_before=insp.fingerprint, error=plans.ADMIN_LATER)
            return "skipped_blocked"

        op_id = journal.start(self.conn, row["id"], insp.fingerprint)
        try:
            original = op.backup(target)
            if not isinstance(original, dict):
                raise TypeError("backup sem conteúdo")
            journal.add_backup(self.conn, op_id, op.backup_kind, original)
        except Exception as exc:
            log.warning("Backup falhou no item %s: %s", row["id"], exc)
            journal.finish(self.conn, op_id, "failed", error=f"O backup não pôde ser criado; nada foi alterado. ({exc})")
            return "failed"
        try:
            after = op.execute(target, Context(self, op_id))
        except Exception as exc:
            log.warning("Operação %s falhou: %s", op_id, exc)
            journal.finish(self.conn, op_id, "failed", error=str(exc) or type(exc).__name__)
            return "failed"
        after = dict(after) if isinstance(after, dict) else {}
        measured = after.pop("bytes", None)  # medida do resultado, não faz parte do estado comparado na reversão
        journal.finish(self.conn, op_id, "success", state_after=after, bytes_measured=measured if isinstance(measured, int) else None)
        return "success"


def execute(plan_id: int, token: str, *, background: bool = True) -> dict[str, Any]:
    """CONFIRMAR E EXECUTAR: consome o token (uso único) e executa só o que foi autorizado."""
    with _lock:
        if _running:
            raise InvalidParams("Já existe uma execução em andamento. Aguarde terminar.")
        with closing(db.open_database()) as conn:
            _, items = plans.consume_token(conn, plan_id, token)
        ex = Execution(plan_id, [dict(r) for r in items])
        _running[plan_id] = ex
    if background:
        ex.thread = threading.Thread(target=ex.run, name=f"wop-plan-{plan_id}", daemon=True)
        ex.thread.start()
    else:
        ex.run()
    return {"plan_id": plan_id, "state": "executing" if background else plans.get(plan_id)["status"]}


def cancel(plan_id: int) -> dict[str, Any]:
    with _lock:
        ex = _running.get(plan_id)
    if ex is not None:
        ex.cancel_event.set()
        return {"plan_id": plan_id, "cancelling": True}
    return {**plans.cancel_draft(plan_id), "cancelling": False}


def join(plan_id: int, timeout: float | None = None) -> None:
    with _lock:
        ex = _running.get(plan_id)
    if ex and ex.thread:
        ex.thread.join(timeout)


def status(plan_id: int) -> dict[str, Any]:
    p = plans.get(plan_id)
    with _lock:
        ex = _running.get(plan_id)
    done = sum(1 for i in p["items"] if i["operation"] and i["operation"]["result"] != "running")
    counts: dict[str, int] = {}
    for i in p["items"]:
        if i["operation"]:
            counts[i["operation"]["result"]] = counts.get(i["operation"]["result"], 0) + 1
    return {**p, "running": ex is not None, "current_item": ex.current if ex else None, "done": done, "total": len(p["items"]),
            "results": counts, "cancel_requested": bool(ex and ex.cancel_event.is_set())}


class RevertError(WopError):
    code = InvalidParams.code


def revert(operation_id: int) -> dict[str, Any]:
    """Reversão individual: só se o estado atual ainda é o que a operação deixou."""
    with closing(db.open_database()) as conn:
        info = journal.operation(conn, operation_id)
        if info is None:
            raise InvalidParams(f"Operação {operation_id} não encontrada.")
        op = base.get(info["operation_type"])
        if op is None or not op.reversible:
            raise RevertError("Esta operação não pode ser desfeita pelo aplicativo.")
        if info["result"] != "success" or not info["backup"]:
            raise RevertError("Só operações concluídas com backup podem ser revertidas.")
        if info["backup"]["restored_at"]:
            raise RevertError("Esta operação já foi revertida.")
        current = op.current_state(info["target"])
        if current != info["state_after"]:
            raise RevertError("O item foi alterado depois desta operação (por você ou por outro programa). Reverter agora "
                              "sobrescreveria essa mudança, por isso foi bloqueado.", data={"current": current, "expected": info["state_after"]})

        class _Ctx:
            operation_id = info["id"]
            plan_id = info["plan_id"]
            cancelled = False

        ctx = _Ctx()
        ctx.conn = conn  # type: ignore[attr-defined]
        after = op.revert(info["target"], info["backup"]["original"], ctx)  # type: ignore[arg-type]
        journal.mark_restored(conn, info["backup"]["id"])
    log.info("Operação %s revertida", operation_id)
    return {"operation_id": operation_id, "reverted": True, "state": after}
