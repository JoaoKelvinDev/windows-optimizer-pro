"""Execução de planos autorizados e reversão (ARCHITECTURE 9–10; Etapas 4A e 4D-1).

Para cada item, na ordem do plano:
1. inspeciona o alvo DE NOVO; bloqueado → `skipped_blocked`; fingerprint diferente ou alvo sumiu →
   `skipped_changed` (o usuário é informado; nada é alterado);
2. grava o backup do estado original; se falhar, a operação NÃO roda (`failed`);
3. executa e grava o estado depois.
A lista autorizada nunca é ampliada. Cancelar para antes do próximo item; os restantes ficam
`cancelled`. Um plano por vez.

4D-1: itens que exigem administrador rodam DEPOIS dos comuns, num processo elevado aberto com o UAC
(executor.elevation / executor.worker). UAC recusado → esses itens ficam `skipped_blocked` e o resto do
plano não é afetado. Se o próprio aplicativo já roda como administrador, eles rodam aqui mesmo.
"""

from __future__ import annotations

import json
import threading
from contextlib import closing
from datetime import datetime, timezone
from typing import Any, Callable

from ..authorization import plans
from ..core import db
from ..core.errors import InvalidParams, WopError
from ..core.logging_setup import get_logger
from ..journal import journal
from . import base, elevation

log = get_logger("executor.runner")

_lock = threading.Lock()
_running: dict[int, "Execution"] = {}

UAC_DENIED = "Permissão de administrador negada no Windows (UAC). Nada foi alterado neste item."
# Substituível nos testes: abre o processo elevado e devolve elevation.Process, ou None se o UAC foi recusado.
launcher: Callable[[str, int, str], elevation.Process | None] = elevation.launch_worker


class Context:
    def __init__(self, item_runner: "ItemRunner", operation_id: int) -> None:
        self._runner = item_runner
        self.operation_id = operation_id
        self.plan_id = item_runner.plan_id
        self.conn = item_runner.conn

    @property
    def cancelled(self) -> bool:
        return self._runner.cancelled()


class ItemRunner:
    """Executa itens de um plano com uma conexão própria (usado pelo app e pelo processo elevado)."""

    def __init__(self, conn: Any, plan_id: int, cancelled: Callable[[], bool]) -> None:
        self.conn, self.plan_id, self.cancelled = conn, plan_id, cancelled

    def run(self, row: Any) -> str:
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
            journal.record(self.conn, row["id"], "skipped_blocked", state_before=insp.fingerprint, error=UAC_DENIED)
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


def _has_operation(conn: Any, item_id: int) -> str | None:
    r = conn.execute("SELECT result FROM operations WHERE plan_item_id = ? ORDER BY id DESC LIMIT 1", (item_id,)).fetchone()
    return r["result"] if r else None


class Execution:
    def __init__(self, plan_id: int, items: list[Any]) -> None:
        self.plan_id = plan_id
        self.items = items
        self.conn: Any = None  # aberta na thread que executa (SQLite não compartilha conexão entre threads)
        self.cancel_event = threading.Event()
        self.current: int | None = None
        self.thread: threading.Thread | None = None
        self.elevation: str | None = None  # None | waiting | running | done | denied | failed
        self.elevation_hash: str | None = None  # código do processo elevado em andamento (para cancelar na hora)

    def run(self) -> None:
        results: list[str] = []
        self.conn = db.open_database()
        runner = ItemRunner(self.conn, self.plan_id, self.cancel_event.is_set)
        regular = [r for r in self.items if not r["requires_admin"]]
        admin = [r for r in self.items if r["requires_admin"]]
        try:
            for row in regular:
                results.append(self._step(runner, row))
            if admin:
                if self.cancel_event.is_set() or plans.is_admin():
                    for row in admin:
                        results.append(self._step(runner, row))
                else:
                    results += self._run_elevated(admin)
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

    def _step(self, runner: ItemRunner, row: Any) -> str:
        if self.cancel_event.is_set():
            journal.record(self.conn, row["id"], "cancelled", error="Cancelado antes de começar este item.")
            return "cancelled"
        self.current = row["id"]
        return runner.run(row)

    def _run_elevated(self, rows: list[Any]) -> list[str]:
        """Itens de administrador: um processo elevado (UAC) executa todos e termina."""
        token, th = elevation.issue(self.conn, "plan", self.plan_id)
        self.elevation_hash = th
        self.elevation = "waiting"
        try:
            proc = launcher("plan", self.plan_id, token)
        except Exception as exc:
            log.warning("Processo elevado não abriu: %s", exc)
            self.elevation = "failed"
            for r in rows:
                journal.record(self.conn, r["id"], "failed", error=f"Não foi possível abrir o processo de administrador: {exc}")
            return ["failed"] * len(rows)
        if proc is None:
            self.elevation = "denied"
            for r in rows:
                journal.record(self.conn, r["id"], "skipped_blocked", error=UAC_DENIED)
            return ["skipped_blocked"] * len(rows)
        self.elevation = "running"
        asked = False
        while not proc.wait(0.3):
            if self.cancel_event.is_set() and not asked:
                elevation.request_cancel(self.conn, th)
                asked = True
            self.current = self._current_elevated(rows)
        self.conn.commit()  # enxerga o que o processo elevado gravou
        summary = elevation.result(self.conn, th) or {}
        self.elevation = "failed" if summary.get("error") else "done"
        out = []
        for r in rows:
            res = _has_operation(self.conn, r["id"])
            if res is None or res == "running":
                why = summary.get("error") or "O processo de administrador terminou sem executar este item."
                if res is None:
                    journal.record(self.conn, r["id"], "cancelled" if self.cancel_event.is_set() else "failed", error=why)
                else:
                    op = self.conn.execute("SELECT id FROM operations WHERE plan_item_id = ? ORDER BY id DESC LIMIT 1", (r["id"],)).fetchone()
                    journal.finish(self.conn, op["id"], "failed", error=why)
                res = "cancelled" if self.cancel_event.is_set() and res is None else "failed"
            out.append(res)
        return out

    def _current_elevated(self, rows: list[Any]) -> int | None:
        for r in rows:
            if _has_operation(self.conn, r["id"]) in (None, "running"):
                return r["id"]
        return None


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
        th = ex.elevation_hash
        if th and ex.elevation in ("waiting", "running"):
            # avisa o processo elevado já, sem esperar a próxima volta do laço de espera (até 0,3 s)
            try:
                with closing(db.open_database()) as conn:
                    elevation.request_cancel(conn, th)
            except Exception as exc:  # o laço de espera repete o pedido
                log.warning("Pedido de cancelamento ao processo elevado adiado: %s", exc)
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
            "results": counts, "cancel_requested": bool(ex and ex.cancel_event.is_set()),
            "elevation": ex.elevation if ex else None}


class RevertError(WopError):
    code = InvalidParams.code


def elevated_call(kind: str, ref_id: int, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Abre um processo elevado (UAC) para uma ação avulsa e espera. None = UAC recusado."""
    with closing(db.open_database()) as conn:
        token, th = elevation.issue(conn, kind, ref_id, params)
    proc = launcher(kind, ref_id, token)
    if proc is None:
        return None
    while not proc.wait(0.5):
        pass
    with closing(db.open_database()) as conn:
        res = elevation.result(conn, th)
    return res or {"error": "O processo de administrador terminou sem concluir a ação."}


def _revert_elevated(operation_id: int) -> dict[str, Any]:
    """Reversão que exige administrador: um processo elevado (UAC) só para ela."""
    res = elevated_call("revert", operation_id)
    if res is None:
        raise RevertError("Permissão de administrador negada no Windows (UAC). Nada foi revertido.")
    if res.get("error"):
        raise RevertError(res["error"], data=res.get("data"))
    return res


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
        needs_admin = bool(conn.execute("SELECT requires_admin FROM plan_items WHERE id = ?", (info["plan_item_id"],)).fetchone()[0])
    if needs_admin and not plans.is_admin():
        return _revert_elevated(operation_id)
    with closing(db.open_database()) as conn:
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
