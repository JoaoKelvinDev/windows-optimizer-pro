"""Registro de operações e backups (spec 11; Etapa 4A).

Toda operação gera uma linha em `operations` com o estado antes e depois, o resultado e o erro.
O backup do estado original é gravado ANTES da alteração; se não puder ser gravado, a operação não
roda (o executor garante a ordem).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

RESULTS = ("running", "success", "failed", "skipped_changed", "skipped_blocked", "cancelled")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _j(v: Any) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False, sort_keys=True)


def start(conn: Any, plan_item_id: int, state_before: dict[str, Any] | None) -> int:
    cur = conn.execute("INSERT INTO operations (plan_item_id, started_at, result, state_before_json) VALUES (?, ?, 'running', ?)",
                       (plan_item_id, _now(), _j(state_before)))
    conn.commit()
    return int(cur.lastrowid)


def finish(conn: Any, operation_id: int, result: str, *, state_after: dict[str, Any] | None = None, error: str | None = None,
           bytes_measured: int | None = None) -> None:
    if result not in RESULTS or result == "running":
        raise ValueError(f"Resultado inválido: {result}")
    conn.execute("UPDATE operations SET finished_at = ?, result = ?, state_after_json = ?, error = ?, bytes_measured = ? WHERE id = ?",
                 (_now(), result, _j(state_after), error, bytes_measured, operation_id))
    conn.commit()


def record(conn: Any, plan_item_id: int, result: str, *, state_before: dict[str, Any] | None = None, error: str | None = None) -> int:
    """Operação que não chegou a alterar nada (pulada, bloqueada, cancelada)."""
    op_id = start(conn, plan_item_id, state_before)
    finish(conn, op_id, result, error=error)
    return op_id


def add_backup(conn: Any, operation_id: int, kind: str, original: dict[str, Any]) -> int:
    cur = conn.execute("INSERT INTO backups (operation_id, kind, original_json, created_at) VALUES (?, ?, ?, ?)",
                       (operation_id, kind, json.dumps(original, ensure_ascii=False, sort_keys=True), _now()))
    conn.commit()
    return int(cur.lastrowid)


def mark_restored(conn: Any, backup_id: int) -> None:
    conn.execute("UPDATE backups SET restored_at = ? WHERE id = ?", (_now(), backup_id))
    conn.commit()


def operation(conn: Any, operation_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT o.*, i.operation_type, i.target, i.plan_id, i.display_json FROM operations o JOIN plan_items i ON i.id = o.plan_item_id "
        "WHERE o.id = ?", (operation_id,)).fetchone()
    if row is None:
        return None
    backup = conn.execute("SELECT * FROM backups WHERE operation_id = ? ORDER BY id DESC LIMIT 1", (operation_id,)).fetchone()
    return {
        "id": row["id"], "plan_id": row["plan_id"], "plan_item_id": row["plan_item_id"], "operation_type": row["operation_type"],
        "target": json.loads(row["target"]), "display": json.loads(row["display_json"] or "{}"), "result": row["result"],
        "error": row["error"], "started_at": row["started_at"], "finished_at": row["finished_at"],
        "state_before": json.loads(row["state_before_json"]) if row["state_before_json"] else None,
        "state_after": json.loads(row["state_after_json"]) if row["state_after_json"] else None,
        "bytes": row["bytes_measured"],
        "backup": None if backup is None else {"id": backup["id"], "kind": backup["kind"], "original": json.loads(backup["original_json"]),
                                                "created_at": backup["created_at"], "restored_at": backup["restored_at"]},
    }


def recent(conn: Any, type_prefix: str, limit: int = 200) -> list[dict[str, Any]]:
    """Operações concluídas e ainda não revertidas cujo tipo começa com `type_prefix` (mais recentes primeiro)."""
    rows = conn.execute(
        "SELECT o.id, o.finished_at, o.state_before_json, o.state_after_json, i.operation_type, i.target, i.display_json, "
        "i.requires_admin, b.original_json FROM operations o JOIN plan_items i ON i.id = o.plan_item_id "
        "JOIN backups b ON b.operation_id = o.id "
        "WHERE o.result = 'success' AND b.restored_at IS NULL AND i.operation_type LIKE ? ORDER BY o.id DESC LIMIT ?",
        (type_prefix.replace("%", "") + "%", limit)).fetchall()
    return [{"operation_id": r["id"], "operation_type": r["operation_type"], "finished_at": r["finished_at"],
             "target": json.loads(r["target"]), "display": json.loads(r["display_json"] or "{}"),
             "original": json.loads(r["original_json"]), "state_after": json.loads(r["state_after_json"]) if r["state_after_json"] else None,
             "requires_admin": bool(r["requires_admin"])} for r in rows]
