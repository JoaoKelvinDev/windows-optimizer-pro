"""Histórico de alterações (spec 10 e 11; Etapa 5A). SOMENTE consulta: nada aqui altera o sistema nem o registro.

Cada linha é uma operação registrada pelo executor (um item de plano que chegou a ser processado: com
sucesso, com falha, pulado ou cancelado), com o plano que a autorizou, o backup e, na limpeza, a quarentena.

"Pode desfazer" é calculado sem tocar no sistema:
- tipos reversíveis (inicialização, serviços): concluída, com backup e ainda não revertida → `operation.revert`
  (que confere o estado atual antes de agir);
- arquivos na quarentena: enquanto houver arquivos não restaurados e não excluídos → restaurar o grupo;
- o resto (desinstalar, encerrar processo, Lixeira, cache da Otimização de Entrega, esvaziar quarentena): não.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from . import quarantine

MODULES = {"cleanup": "Limpeza", "startup": "Inicialização", "services": "Serviços", "processes": "Processos",
           "apps": "Aplicativos"}
_PREFIX = {"cleanup.": "cleanup", "quarantine.": "cleanup", "startup.": "startup", "service.": "services",
           "process.": "processes", "app.": "apps"}
SOURCES = {"cleanup": "Limpeza", "startup": "Inicialização", "services": "Serviços", "processes": "Processos",
           "apps": "Aplicativos", "optimize": "Otimização inteligente"}
RESULTS = {"success": "Concluída", "failed": "Falhou", "skipped_changed": "Pulada (mudou depois da revisão)",
           "skipped_blocked": "Pulada (bloqueada)", "cancelled": "Cancelada", "running": "Em andamento"}
REVERSIBLE = {"startup.disable", "startup.enable", "service.set_start_type", "service.start", "service.stop"}
MAX_LIMIT = 200


def module_of(operation_type: str) -> str:
    for prefix, mod in _PREFIX.items():
        if operation_type.startswith(prefix):
            return mod
    return "other"


def _type_prefixes(module: str) -> list[str]:
    return [p for p, m in _PREFIX.items() if m == module]


def _quarantine_counts(conn: Any, op_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not op_ids:
        return {}
    rows = conn.execute(
        "SELECT operation_id, COUNT(*) total, "
        "SUM(CASE WHEN restored_at IS NULL AND purged_at IS NULL THEN 1 ELSE 0 END) open_n, "
        "SUM(CASE WHEN restored_at IS NULL AND purged_at IS NULL THEN size_bytes ELSE 0 END) open_b, "
        "SUM(CASE WHEN restored_at IS NOT NULL THEN 1 ELSE 0 END) restored, SUM(CASE WHEN purged_at IS NOT NULL THEN 1 ELSE 0 END) purged, "
        "MAX(protected_origin) protected, MIN(created_at) created "
        f"FROM quarantine_items WHERE operation_id IN ({','.join('?' * len(op_ids))}) GROUP BY operation_id", op_ids).fetchall()
    out = {}
    for r in rows:
        expires = None
        if r["created"]:
            expires = (datetime.fromisoformat(r["created"]) + timedelta(days=quarantine.RETENTION_DAYS)).isoformat()
        out[r["operation_id"]] = {"files": r["total"], "open": r["open_n"] or 0, "open_bytes": r["open_b"] or 0,
                                  "restored": r["restored"] or 0, "purged": r["purged"] or 0, "protected": bool(r["protected"]),
                                  "expires_at": expires}
    return out


def _undo(r: Any, q: dict[str, Any] | None) -> dict[str, Any]:
    t = r["operation_type"]
    if q is not None and t == "cleanup.quarantine_files":
        if q["open"]:
            return {"kind": "quarantine", "available": True, "requires_admin": q["protected"],
                    "reason": f"{q['open']} arquivo(s) ainda na quarentena podem voltar ao lugar original."}
        why = ("todos os arquivos já foram restaurados" if q["restored"] and not q["purged"]
               else "os arquivos já foram excluídos ao esvaziar a quarentena" if q["purged"] and not q["restored"]
               else "os arquivos foram restaurados ou excluídos da quarentena")
        return {"kind": "quarantine", "available": False, "reason": f"Nada a restaurar: {why}."}
    if r["result"] != "success":
        return {"kind": None, "available": False, "reason": "A operação não foi concluída: não há alteração registrada para desfazer."}
    if t not in REVERSIBLE:
        return {"kind": None, "available": False, "reason": "Este tipo de alteração não pode ser desfeito pelo aplicativo."}
    if r["backup_id"] is None:
        return {"kind": "revert", "available": False, "reason": "Sem backup registrado."}
    if r["restored_at"]:
        return {"kind": "revert", "available": False, "reason": "Já foi desfeita.", "reverted_at": r["restored_at"]}
    return {"kind": "revert", "available": True, "requires_admin": bool(r["requires_admin"]),
            "reason": "O estado anterior foi guardado. Antes de desfazer, o aplicativo confere se nada mudou depois."}


_SELECT = (
    "SELECT o.id, o.started_at, o.finished_at, o.result, o.error, o.bytes_measured, o.state_before_json, o.state_after_json, "
    "i.id AS item_id, i.plan_id, i.operation_type, i.target, i.display_json, i.risk, i.requires_admin, i.recommendation_id, "
    "p.source, p.authorized_at, p.status AS plan_status, "
    "b.id AS backup_id, b.kind AS backup_kind, b.original_json, b.created_at AS backup_at, b.restored_at "
    "FROM operations o JOIN plan_items i ON i.id = o.plan_item_id JOIN plans p ON p.id = i.plan_id "
    "LEFT JOIN backups b ON b.id = (SELECT MAX(id) FROM backups WHERE operation_id = o.id) "
)


def _row(r: Any, q: dict[str, Any] | None) -> dict[str, Any]:
    display = json.loads(r["display_json"] or "{}")
    t = r["operation_type"]
    mod = module_of(t)
    est = display.get("size_bytes") if isinstance(display.get("size_bytes"), int) else None
    return {
        "operation_id": r["id"], "plan_id": r["plan_id"], "source": r["source"], "source_label": SOURCES.get(r["source"] or "", r["source"]),
        "operation_type": t, "module": mod, "module_label": MODULES.get(mod, "Outros"),
        "name": display.get("name"), "path": display.get("path"), "what": display.get("what"),
        "risk": r["risk"], "requires_admin": bool(r["requires_admin"]),
        "result": r["result"], "result_label": RESULTS.get(r["result"], r["result"]), "error": r["error"],
        "started_at": r["started_at"], "finished_at": r["finished_at"], "authorized_at": r["authorized_at"],
        "estimated_bytes": est, "measured_bytes": r["bytes_measured"],
        "recommendation_id": r["recommendation_id"],
        "quarantine": q, "undo": _undo(r, q),
    }


def _where(filters: dict[str, Any]) -> tuple[str, list[Any]]:
    clauses, args = [], []
    if filters.get("since"):
        clauses.append("o.started_at >= ?")
        args.append(filters["since"])
    if filters.get("until"):
        clauses.append("o.started_at < ?")
        args.append(filters["until"])
    if filters.get("module"):
        prefixes = _type_prefixes(filters["module"])
        if not prefixes:
            clauses.append("0")
        else:
            clauses.append("(" + " OR ".join("i.operation_type LIKE ?" for _ in prefixes) + ")")
            args += [p + "%" for p in prefixes]
    if filters.get("type"):
        clauses.append("i.operation_type = ?")
        args.append(filters["type"])
    if filters.get("result"):
        if filters["result"] == "skipped":
            clauses.append("o.result IN ('skipped_changed', 'skipped_blocked')")
        else:
            clauses.append("o.result = ?")
            args.append(filters["result"])
    if filters.get("source"):
        clauses.append("p.source = ?")
        args.append(filters["source"])
    if filters.get("query"):
        clauses.append("(i.display_json LIKE ? OR i.target LIKE ?)")
        like = "%" + str(filters["query"]).replace("%", "").replace("_", "") + "%"
        args += [like, like]
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", args


def list_operations(conn: Any, filters: dict[str, Any] | None = None, *, offset: int = 0, limit: int = 50) -> dict[str, Any]:
    """Operações registradas, mais recentes primeiro, com filtros (data, módulo, tipo, resultado, origem, texto)."""
    filters = filters or {}
    limit = max(1, min(int(limit), MAX_LIMIT))
    where, args = _where(filters)
    base_from = ("FROM operations o JOIN plan_items i ON i.id = o.plan_item_id JOIN plans p ON p.id = i.plan_id")
    totals = conn.execute(
        f"SELECT COUNT(*) n, COALESCE(SUM(o.bytes_measured), 0) measured, "
        f"SUM(CASE WHEN o.result = 'success' THEN 1 ELSE 0 END) ok, SUM(CASE WHEN o.result = 'failed' THEN 1 ELSE 0 END) bad "
        f"{base_from}{where}", args).fetchone()
    rows = conn.execute(f"{_SELECT}{where} ORDER BY o.id DESC LIMIT ? OFFSET ?", [*args, limit, max(0, int(offset))]).fetchall()
    q = _quarantine_counts(conn, [r["id"] for r in rows if r["operation_type"] == "cleanup.quarantine_files"])
    items = [_row(r, q.get(r["id"])) for r in rows]
    types = [r["operation_type"] for r in conn.execute("SELECT DISTINCT operation_type FROM plan_items i "
                                                         "WHERE EXISTS (SELECT 1 FROM operations o WHERE o.plan_item_id = i.id) ORDER BY 1")]
    return {
        "items": items, "offset": max(0, int(offset)), "limit": limit,
        "total": totals["n"], "totals": {"success": totals["ok"] or 0, "failed": totals["bad"] or 0, "measured_bytes": totals["measured"]},
        "facets": {"modules": MODULES, "sources": SOURCES, "results": {"success": RESULTS["success"], "failed": RESULTS["failed"],
                                                                       "skipped": "Pulada", "cancelled": RESULTS["cancelled"]},
                   "types": types},
    }


def get_operation(conn: Any, operation_id: int) -> dict[str, Any] | None:
    """Detalhes de uma alteração: alvo, estado antes/depois, backup, erro, espaço estimado × medido, se pode desfazer."""
    r = conn.execute(f"{_SELECT} WHERE o.id = ?", (operation_id,)).fetchone()
    if r is None:
        return None
    q = _quarantine_counts(conn, [r["id"]]).get(r["id"]) if r["operation_type"] == "cleanup.quarantine_files" else None
    out = _row(r, q)
    display = json.loads(r["display_json"] or "{}")
    target = json.loads(r["target"])
    out.update({
        "display": display,
        "target": _short(target),
        "state_before": json.loads(r["state_before_json"]) if r["state_before_json"] else None,
        "state_after": json.loads(r["state_after_json"]) if r["state_after_json"] else None,
        "backup": None if r["backup_id"] is None else {
            "id": r["backup_id"], "kind": r["backup_kind"], "created_at": r["backup_at"], "restored_at": r["restored_at"],
            "original": _short(json.loads(r["original_json"]))},
        "plan": {"id": r["plan_id"], "status": r["plan_status"], "source": r["source"],
                 "items": conn.execute("SELECT COUNT(*) FROM plan_items WHERE plan_id = ?", (r["plan_id"],)).fetchone()[0]},
    })
    return out


def _short(value: Any) -> Any:
    """Listas grandes (ex.: arquivos de uma limpeza) viram só a contagem, como na revisão do plano."""
    if isinstance(value, dict):
        return {k: ({"count": len(v)} if isinstance(v, list) and len(v) > 20 else v) for k, v in value.items()}
    return value


# --------------------------------------------------------------------------- retenção (Etapa 5C)
# Apaga só registros do PRÓPRIO aplicativo, de planos inteiros, quando nenhuma operação do plano pode mais ser
# desfeita (sem arquivos ainda na quarentena e sem backup de reversível pendente). Nada no sistema é tocado.

_ACTIVE = ("draft", "reviewed", "authorized", "executing")


def _cutoff(days: int, now: datetime | None = None) -> str:
    from datetime import timezone

    return ((now or datetime.now(timezone.utc)) - timedelta(days=days)).isoformat()


def prunable_plans(conn: Any, days: int, now: datetime | None = None) -> list[int]:
    """Planos cujos registros podem sair: mais antigos que `days`, terminados e sem nada que ainda dê para desfazer."""
    if days <= 0:
        return []
    cutoff = _cutoff(days, now)
    plans = conn.execute(
        "SELECT p.id, p.created_at, (SELECT MAX(o.started_at) FROM operations o JOIN plan_items i ON i.id = o.plan_item_id "
        "WHERE i.plan_id = p.id) last_op FROM plans p WHERE p.status NOT IN (" + ",".join("?" * len(_ACTIVE)) + ")",
        _ACTIVE).fetchall()
    old = [p["id"] for p in plans if (p["last_op"] or p["created_at"]) < cutoff]
    out = []
    for pid in old:
        rows = conn.execute(f"{_SELECT} WHERE i.plan_id = ?", (pid,)).fetchall()
        q = _quarantine_counts(conn, [r["id"] for r in rows if r["operation_type"] == "cleanup.quarantine_files"])
        if not any(_undo(r, q.get(r["id"]))["available"] for r in rows):
            out.append(pid)
    return out


def retention_preview(conn: Any, days: int, now: datetime | None = None) -> dict[str, Any]:
    pids = prunable_plans(conn, days, now)
    ops = 0
    if pids:
        ops = conn.execute("SELECT COUNT(*) FROM operations o JOIN plan_items i ON i.id = o.plan_item_id "
                           f"WHERE i.plan_id IN ({','.join('?' * len(pids))})", pids).fetchone()[0]
    return {"days": days, "plans": len(pids), "operations": ops}


def prune(conn: Any, days: int, now: datetime | None = None) -> dict[str, Any]:
    """Remove os registros elegíveis (numa transação). Retorna quantos saíram."""
    pids = prunable_plans(conn, days, now)
    if not pids:
        return {"days": days, "plans": 0, "operations": 0}
    marks = ",".join("?" * len(pids))
    op_ids = [r[0] for r in conn.execute(
        f"SELECT o.id FROM operations o JOIN plan_items i ON i.id = o.plan_item_id WHERE i.plan_id IN ({marks})", pids)]
    try:
        if op_ids:
            om = ",".join("?" * len(op_ids))
            conn.execute(f"DELETE FROM quarantine_items WHERE operation_id IN ({om})", op_ids)
            conn.execute(f"DELETE FROM backups WHERE operation_id IN ({om})", op_ids)
            conn.execute(f"DELETE FROM operations WHERE id IN ({om})", op_ids)
        conn.execute(f"DELETE FROM elevation_tokens WHERE kind = 'plan' AND ref_id IN ({marks})", pids)
        conn.execute(f"DELETE FROM plans WHERE id IN ({marks})", pids)  # plan_items em cascata
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"days": days, "plans": len(pids), "operations": len(op_ids)}
