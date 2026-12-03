"""Limpeza inteligente — Etapa 3B: SOMENTE ANÁLISE. Nenhum método aqui exclui, move ou altera arquivos."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from contextlib import closing
from typing import Any

from ..collectors import cleanup as col
from ..core import db
from ..core.errors import InvalidParams
from ..core.logging_setup import get_logger
from .registry import Param, method

log = get_logger("rpc.cleanup")

KEEP_SCANS = 10

_lock = threading.Lock()
_current: col.CleanupScan | None = None


def _save(scan: col.CleanupScan) -> None:
    r = scan.result
    if r is None:
        return
    with closing(db.open_database()) as conn:
        conn.execute(
            "INSERT INTO cleanup_scans (started_at, finished_at, recoverable_bytes, low_risk_bytes, result_json) VALUES (?,?,?,?,?)",
            (r["started_at"], r["finished_at"], r["recoverable_bytes"], r["by_risk"].get("low", 0), json.dumps(r, ensure_ascii=False)),
        )
        old = conn.execute("SELECT id FROM cleanup_scans ORDER BY id DESC LIMIT -1 OFFSET ?", (KEEP_SCANS,)).fetchall()
        for row in old:
            conn.execute("DELETE FROM cleanup_scans WHERE id = ?", (row["id"],))
        conn.commit()


def start_scan() -> col.CleanupScan:
    """Inicia uma análise (uma por vez). Usado também pela análise completa."""
    global _current
    with _lock:
        if _current and _current.state == "running":
            raise InvalidParams("Já existe uma análise de limpeza em andamento. Cancele-a ou aguarde.")
        scan = col.CleanupScan(on_done=_save)
        _current = scan
        scan.start()
    return scan


@method("cleanup.scan_start")
def scan_start() -> dict[str, Any]:
    """Inicia a análise de limpeza (somente leitura: nada é apagado)."""
    return start_scan().progress()


@method("cleanup.scan_cancel")
def scan_cancel() -> dict[str, Any]:
    if _current and _current.state == "running":
        _current.cancel()
        return {"cancelling": True}
    return {"cancelling": False}


@method("cleanup.scan_status")
def scan_status() -> dict[str, Any]:
    """Progresso da análise desta sessão e, ao concluir, o resultado completo."""
    if _current is None:
        return {"state": "none"}
    out = _current.progress()
    if _current.state == "done":
        out["result"] = _current.result
    return out


def _last_saved() -> dict[str, Any] | None:
    with closing(db.open_database()) as conn:
        row = conn.execute("SELECT result_json FROM cleanup_scans ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(row["result_json"]) if row else None


@method("cleanup.last")
def last() -> dict[str, Any]:
    """Resultado da última análise gravada (inclusive de sessões anteriores)."""
    return {"result": _last_saved()}


@method("cleanup.history")
def history() -> dict[str, Any]:
    """Análises anteriores (as 10 mais recentes), só os totais."""
    with closing(db.open_database()) as conn:
        rows = conn.execute("SELECT id, started_at, finished_at, recoverable_bytes, low_risk_bytes FROM cleanup_scans "
                            "ORDER BY id DESC").fetchall()
    return {"scans": [dict(r) for r in rows]}


@method("cleanup.reveal", params={"path": Param(str)})
def reveal(path: str) -> dict[str, Any]:
    """Mostra uma pasta ou arquivo no Explorador. Só aceita caminhos que apareceram numa análise de limpeza."""
    known = col.result_paths(_current.result if _current and _current.result else None) | col.result_paths(_last_saved())
    target = os.path.normcase(os.path.normpath(path))
    if target not in known:
        raise InvalidParams("Só é possível mostrar itens que apareceram na análise de limpeza.")
    if not os.path.exists(path):
        raise InvalidParams("O item não existe mais.")
    norm = os.path.normpath(path)
    # caminhos do Windows não podem conter aspas; e só aceitamos caminhos vindos da análise
    if os.path.isdir(norm):
        subprocess.Popen(f'explorer.exe "{norm}"')
    else:
        subprocess.Popen(f'explorer.exe /select,"{norm}"')
    return {"revealed": norm}
