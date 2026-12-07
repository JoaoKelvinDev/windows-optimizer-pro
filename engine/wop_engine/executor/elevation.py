"""Processo elevado (Etapa 4D-1; ARCHITECTURE 3.2).

O aplicativo roda sem administrador. Itens de um plano autorizado que exigem administrador são
executados por um processo separado, aberto pelo Windows com o pedido do UAC:

    <python> -m wop_engine --elevated-worker plan|revert <id> <código> --data-dir <pasta>

O código é aleatório, de uso único e vale 10 minutos (tempo para responder ao UAC). No banco fica só o
hash. O processo elevado lê o plano do BANCO (não de um arquivo), confere o código, o invalida, confere a
integridade do plano pelo hash do conteúdo e executa SÓ os itens de administrador daquele plano, com a
mesma revalidação de cada alvo. Ele só sabe executar os tipos de operação que existem no código.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from ..core import paths

TOKEN_TTL = timedelta(minutes=10)
# plan: itens de administrador de um plano; revert: reverter uma operação; qrestore_item / qrestore_group:
# restaurar da quarentena arquivos que vieram de pastas protegidas (Etapa 4D-2).
KINDS = ("plan", "revert", "qrestore_item", "qrestore_group")
ERROR_CANCELLED = 1223  # o usuário recusou ou fechou o UAC

now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)  # noqa: E731  (substituível nos testes)


class ElevationError(Exception):
    pass


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- códigos de uso único


def issue(conn: Any, kind: str, ref_id: int, params: dict[str, Any] | None = None) -> tuple[str, str]:
    """Cria um código para (kind, ref_id). Devolve (código, hash). Só o hash é gravado. `params` ficam no
    banco (nunca na linha de comando) e são lidos pelo processo elevado."""
    if kind not in KINDS:
        raise ValueError(kind)
    token = secrets.token_hex(32)  # só [0-9a-f]: seguro na linha de comando
    t = now()
    conn.execute("INSERT INTO elevation_tokens (token_hash, kind, ref_id, created_at, expires_at, params_json) VALUES (?,?,?,?,?,?)",
                 (_hash(token), kind, ref_id, t.isoformat(), (t + TOKEN_TTL).isoformat(), json.dumps(params or {})))
    conn.commit()
    return token, _hash(token)


def consume(conn: Any, token: str, kind: str, ref_id: int) -> str:
    """Valida e INVALIDA o código. Devolve o hash (chave para cancelamento e resultado)."""
    if not isinstance(token, str) or len(token) < 20:
        raise ElevationError("Código inválido.")
    th = _hash(token)
    row = conn.execute("SELECT * FROM elevation_tokens WHERE token_hash = ?", (th,)).fetchone()
    if row is None or row["kind"] != kind or row["ref_id"] != ref_id:
        raise ElevationError("Código desconhecido para esta operação.")
    if row["used_at"]:
        raise ElevationError("Código já utilizado.")
    if now() > datetime.fromisoformat(row["expires_at"]):
        raise ElevationError("Código expirado.")
    cur = conn.execute("UPDATE elevation_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL", (now().isoformat(), th))
    conn.commit()
    if cur.rowcount != 1:
        raise ElevationError("Código já utilizado.")
    return th


def params(conn: Any, token_hash: str) -> dict[str, Any]:
    row = conn.execute("SELECT params_json FROM elevation_tokens WHERE token_hash = ?", (token_hash,)).fetchone()
    return json.loads(row["params_json"]) if row and row["params_json"] else {}


def request_cancel(conn: Any, token_hash: str) -> None:
    conn.execute("UPDATE elevation_tokens SET cancel_requested = 1 WHERE token_hash = ?", (token_hash,))
    conn.commit()


def cancel_requested(conn: Any, token_hash: str) -> bool:
    row = conn.execute("SELECT cancel_requested FROM elevation_tokens WHERE token_hash = ?", (token_hash,)).fetchone()
    return bool(row and row["cancel_requested"])


def finish(conn: Any, token_hash: str, result: dict[str, Any]) -> None:
    conn.execute("UPDATE elevation_tokens SET finished_at = ?, result_json = ? WHERE token_hash = ?",
                 (now().isoformat(), json.dumps(result, ensure_ascii=False), token_hash))
    conn.commit()


def result(conn: Any, token_hash: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT result_json FROM elevation_tokens WHERE token_hash = ?", (token_hash,)).fetchone()
    return json.loads(row["result_json"]) if row and row["result_json"] else None


# --------------------------------------------------------------------------- abrir o processo elevado


@dataclass
class Process:
    """Processo elevado em andamento (alça do Windows ou, nos testes, um objeto equivalente)."""

    wait: Callable[[float], bool]        # espera até `s` segundos; True se terminou
    exit_code: Callable[[], int | None]


def worker_command(kind: str, ref_id: int, token: str) -> tuple[str, str, str]:
    """(executável, parâmetros, pasta) para abrir o processo elevado sem console."""
    data_dir = str(paths.data_dir())
    args = f'--elevated-worker {kind} {int(ref_id)} {token} --data-dir "{data_dir}"'
    if getattr(sys, "frozen", False):  # empacotado (Fase 6): o próprio wop.exe
        return sys.executable, args, os.path.dirname(sys.executable)
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    package_parent = str(Path(__file__).resolve().parents[2])  # pasta que contém wop_engine
    return str(pyw if pyw.exists() else exe), f"-m wop_engine {args}", package_parent


def launch_worker(kind: str, ref_id: int, token: str) -> Process | None:
    """Abre o processo elevado com o UAC. None se o usuário recusou. Bloqueia até a resposta do UAC."""
    import pywintypes
    import win32con
    import win32event
    import win32process
    from win32com.shell import shell, shellcon

    exe, params, cwd = worker_command(kind, ref_id, token)
    try:
        info = shell.ShellExecuteEx(fMask=shellcon.SEE_MASK_NOCLOSEPROCESS | shellcon.SEE_MASK_FLAG_NO_UI,
                                    lpVerb="runas", lpFile=exe, lpParameters=params, lpDirectory=cwd, nShow=win32con.SW_HIDE)
    except pywintypes.error as exc:
        if exc.winerror == ERROR_CANCELLED:
            return None
        raise
    handle = info["hProcess"]

    def wait(seconds: float) -> bool:
        return win32event.WaitForSingleObject(handle, int(seconds * 1000)) == win32event.WAIT_OBJECT_0

    def code() -> int | None:
        c = win32process.GetExitCodeProcess(handle)
        return None if c == 259 else int(c)  # 259 = STILL_ACTIVE

    return Process(wait, code)
