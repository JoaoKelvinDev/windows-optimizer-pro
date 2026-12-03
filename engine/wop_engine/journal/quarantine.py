"""Quarentena de arquivos (spec 6.2; ARCHITECTURE 10; Etapa 4A).

Mover para a quarentena:
- só arquivos comuns (não pastas, não links/junções);
- calcula o SHA-256 e guarda caminho original, tamanho, data de modificação e atributos;
- na mesma unidade é uma renomeação (instantânea, preserva metadados); entre unidades copia,
  confere o SHA-256 da cópia e só então remove o original;
- arquivo em uso ou sem permissão: NÃO é forçado; a operação falha e o arquivo fica onde estava.

Restaurar confere o SHA-256 e não sobrescreve: se já existe um arquivo no local original, devolve
"conflito" e só restaura com outro nome se o usuário pedir.

Retenção: 7 dias (decisão aprovada na 4A). Ao vencer, o aplicativo avisa; esvaziar a quarentena é
uma operação com dupla confirmação, nunca automática.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..core import paths

RETENTION_DAYS = 7
CHUNK = 1024 * 1024
ERROR_NOT_SAME_DEVICE = 17


class QuarantineError(Exception):
    pass


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_link(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT) or stat.S_ISLNK(st.st_mode)


def _move(src: str, dst: str, sha: str) -> None:
    try:
        os.rename(src, dst)
        return
    except OSError as exc:
        if getattr(exc, "winerror", None) != ERROR_NOT_SAME_DEVICE:
            raise
    shutil.copy2(src, dst)
    if sha256_file(dst) != sha:
        os.remove(dst)
        raise QuarantineError("A cópia na quarentena não confere com o original; o arquivo não foi movido.")
    try:
        os.remove(src)
    except OSError:
        os.remove(dst)  # não deixa duas cópias: desfaz a cópia
        raise


def move_in(conn: Any, operation_id: int, plan_id: int, path: str, *, expected: dict[str, Any] | None = None) -> dict[str, Any]:
    """Move UM arquivo para a quarentena e registra. `expected` (tamanho/mtime) é revalidado antes."""
    st = os.stat(path, follow_symlinks=False)
    if _is_link(st):
        raise QuarantineError("É um link ou junção: não é movido.")
    if not stat.S_ISREG(st.st_mode):
        raise QuarantineError("Não é um arquivo comum.")
    if expected is not None and (st.st_size != expected.get("size") or int(st.st_mtime) != int(expected.get("mtime", -1))):
        raise QuarantineError("O arquivo mudou depois da análise.")
    sha = sha256_file(path)
    dest_dir = paths.quarantine_dir() / str(plan_id) / str(operation_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    n = sum(1 for _ in dest_dir.iterdir())
    dest = dest_dir / f"{n:05d}_{Path(path).name}"
    _move(path, str(dest), sha)
    created = _now().isoformat()
    cur = conn.execute(
        "INSERT INTO quarantine_items (operation_id, original_path, quarantine_path, size_bytes, sha256, mtime, attributes, created_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (operation_id, path, str(dest), st.st_size, sha, datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
         getattr(st, "st_file_attributes", None), created))
    conn.commit()
    return {"id": int(cur.lastrowid), "original_path": path, "quarantine_path": str(dest), "size_bytes": st.st_size, "sha256": sha}


def _item(conn: Any, item_id: int) -> Any:
    row = conn.execute("SELECT * FROM quarantine_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise QuarantineError(f"Item {item_id} não está na quarentena.")
    return row


def _restored_name(original: str) -> str:
    p = Path(original)
    for i in range(1, 1000):
        cand = p.with_name(f"{p.stem} (restaurado{'' if i == 1 else f' {i}'}){p.suffix}")
        if not cand.exists():
            return str(cand)
    raise QuarantineError("Não foi possível escolher um nome livre para restaurar.")


def restore(conn: Any, item_id: int, *, on_conflict: str = "fail") -> dict[str, Any]:
    """Devolve o arquivo ao local original. on_conflict: 'fail' (padrão) ou 'keep_both'."""
    row = _item(conn, item_id)
    if row["restored_at"]:
        raise QuarantineError("Este arquivo já foi restaurado.")
    qpath = row["quarantine_path"]
    if not os.path.isfile(qpath):
        raise QuarantineError("O arquivo não está mais na pasta da quarentena.")
    if sha256_file(qpath) != row["sha256"]:
        raise QuarantineError("O arquivo na quarentena foi alterado; a restauração foi bloqueada.")
    target = row["original_path"]
    if os.path.lexists(target):
        if on_conflict != "keep_both":
            return {"restored": False, "conflict": True, "original_path": target,
                    "message": "Já existe um arquivo no local original. Escolha restaurar com outro nome ou cancele."}
        target = _restored_name(target)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    _move(qpath, target, row["sha256"])
    conn.execute("UPDATE quarantine_items SET restored_at = ? WHERE id = ?", (_now().isoformat(), item_id))
    conn.commit()
    return {"restored": True, "conflict": False, "path": target}


def list_items(conn: Any, *, include_restored: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM quarantine_items" + ("" if include_restored else " WHERE restored_at IS NULL") + " ORDER BY id DESC"
    out = []
    for r in conn.execute(sql):
        created = datetime.fromisoformat(r["created_at"])
        expires = created + timedelta(days=RETENTION_DAYS)
        out.append({"id": r["id"], "operation_id": r["operation_id"], "original_path": r["original_path"], "size_bytes": r["size_bytes"],
                    "created_at": r["created_at"], "expires_at": expires.isoformat(), "expired": _now() >= expires,
                    "restored_at": r["restored_at"], "present": os.path.isfile(r["quarantine_path"])})
    return out
