"""Processo elevado (Etapa 4D-1): executa SÓ os itens de administrador de um plano já autorizado, ou uma
reversão, e termina. Não fica residente e não abre janela.

Ordem das verificações (nada é alterado antes de todas passarem):
1. o processo está mesmo elevado;
2. o código de uso único confere com (tipo, id) e ainda não foi usado nem expirou → é invalidado;
3. o plano está em execução pelo aplicativo e o conteúdo gravado confere com o hash autorizado;
4. cada item é revalidado pelo mesmo ItemRunner do aplicativo (fingerprint, backup antes, registro depois).
"""

from __future__ import annotations

from contextlib import closing
from typing import Any

from ..authorization import plans
from ..core import db
from ..core.logging_setup import get_logger
from . import base, elevation, runner

log = get_logger("executor.worker")

EXIT_OK, EXIT_ERROR, EXIT_NOT_ELEVATED, EXIT_BAD_TOKEN = 0, 1, 3, 4


def _register_types() -> None:
    from ..rpc import methods_plan  # noqa: F401  (registra os tipos de operação, como no aplicativo)


def _run_plan(conn: Any, plan_id: int, token_hash: str) -> dict[str, Any]:
    plan = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    if plan is None or plan["status"] != "executing":
        return {"error": "O plano não está em execução pelo aplicativo."}
    items = conn.execute("SELECT * FROM plan_items WHERE plan_id = ? ORDER BY position", (plan_id,)).fetchall()
    if not plans.verify_integrity(conn, plan, items):
        return {"error": "O plano gravado não confere com o que foi autorizado. Nada foi executado."}
    cancelled = lambda: elevation.cancel_requested(conn, token_hash)  # noqa: E731
    item_runner = runner.ItemRunner(conn, plan_id, cancelled)
    results: dict[str, int] = {}
    for row in items:
        if not row["requires_admin"] or runner._has_operation(conn, row["id"]) is not None:
            continue  # só os itens de administrador ainda não executados
        if cancelled():
            from ..journal import journal

            journal.record(conn, row["id"], "cancelled", error="Cancelado antes de começar este item.")
            res = "cancelled"
        else:
            res = item_runner.run(row)
        results[res] = results.get(res, 0) + 1
    return {"results": results}


def _run_revert(operation_id: int) -> dict[str, Any]:
    try:
        return runner.revert(operation_id)
    except runner.RevertError as exc:
        return {"error": exc.message, "data": exc.data}


def _run_qrestore(conn: Any, kind: str, ref_id: int, token_hash: str) -> dict[str, Any]:
    from ..journal import quarantine

    keep_both = bool(elevation.params(conn, token_hash).get("keep_both"))
    try:
        if kind == "qrestore_item":
            return quarantine.restore(conn, ref_id, on_conflict="keep_both" if keep_both else "fail")
        return quarantine.restore_group(conn, ref_id, keep_both=keep_both)
    except quarantine.QuarantineError as exc:
        return {"error": str(exc)}


def main(kind: str, ref_id: int, token: str) -> int:
    if not base.is_admin():
        log.warning("Processo elevado sem privilégio de administrador; nada foi feito.")
        return EXIT_NOT_ELEVATED
    _register_types()
    with closing(db.open_database()) as conn:
        try:
            th = elevation.consume(conn, token, kind, ref_id)
        except elevation.ElevationError as exc:
            log.warning("Processo elevado recusado (%s %s): %s", kind, ref_id, exc)
            return EXIT_BAD_TOKEN
        log.info("Processo elevado iniciado: %s %s", kind, ref_id)
        try:
            if kind == "plan":
                result = _run_plan(conn, ref_id, th)
            elif kind == "revert":
                result = _run_revert(ref_id)
            else:
                result = _run_qrestore(conn, kind, ref_id, th)
        except Exception as exc:
            log.exception("Falha no processo elevado")
            result = {"error": f"Falha inesperada no processo de administrador: {exc}"}
        elevation.finish(conn, th, result)
        log.info("Processo elevado terminou: %s", result)
    return EXIT_ERROR if result.get("error") else EXIT_OK
