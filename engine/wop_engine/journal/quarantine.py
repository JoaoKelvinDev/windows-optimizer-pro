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

import ctypes
import hashlib
import json
import os
import shutil
import stat
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..core import paths

RETENTION_DAYS = 7
CHUNK = 1024 * 1024
ERROR_NOT_SAME_DEVICE = 17
_seq: dict[str, int] = {}  # próximo número de arquivo por pasta de operação


class QuarantineError(Exception):
    pass


class FileInUse(QuarantineError):
    pass


# --------------------------------------------------------------------------- arquivo em uso

_GENERIC_READ = 0x80000000
_GENERIC_WRITE = 0x40000000
_DELETE = 0x00010000
_OPEN_EXISTING = 3
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_IN_USE_ERRORS = {32, 33, 1224}  # compartilhamento, bloqueio, arquivo mapeado (DLL/EXE carregado)

try:
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE]
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
except (AttributeError, OSError):  # fora do Windows (não suportado)
    _k32 = None


def _try_exclusive(path: str, access: int) -> int:
    """0 se o arquivo abriu SEM compartilhamento (ninguém o usa); senão o código de erro do Windows."""
    h = _k32.CreateFileW(path, access, 0, None, _OPEN_EXISTING, _FILE_FLAG_OPEN_REPARSE_POINT | _FILE_FLAG_BACKUP_SEMANTICS, None)
    if h is None or h == _INVALID_HANDLE:
        return ctypes.get_last_error() or 1
    _k32.CloseHandle(h)
    return 0


def probe(path: str) -> str | None:
    """None se nenhum programa está usando o arquivo; 'in_use' ou 'denied' caso contrário.

    Abre com acesso de escrita e exclusão SEM compartilhamento: falha se outro programa tem o arquivo
    aberto ou se é uma DLL/EXE carregada (que o Windows deixaria renomear, quebrando o programa).
    Abrir não altera o arquivo. Arquivos somente leitura são testados sem o acesso de escrita.
    """
    if _k32 is None:
        return None
    err = _try_exclusive(path, _GENERIC_READ | _GENERIC_WRITE | _DELETE)
    if err == 5:  # acesso negado: pode ser só o atributo somente leitura
        try:
            readonly = bool(os.stat(path, follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
        except OSError:
            readonly = False
        if readonly:
            err = _try_exclusive(path, _GENERIC_READ | _DELETE)
    if err == 0:
        return None
    return "in_use" if err in _IN_USE_ERRORS else "denied"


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


def move_in(conn: Any, operation_id: int, plan_id: int, path: str, *, expected: dict[str, Any] | None = None,
            check_in_use: bool = True, commit: bool = True, protected_origin: bool = False) -> dict[str, Any]:
    """Move UM arquivo para a quarentena e registra. `expected` (tamanho/mtime) é revalidado antes.

    Arquivo em uso por outro programa → FileInUse (não é movido). commit=False: quem chama confirma a
    transação em lotes (limpezas com milhares de arquivos).
    """
    st = os.stat(path, follow_symlinks=False)
    if _is_link(st):
        raise QuarantineError("É um link ou junção: não é movido.")
    if not stat.S_ISREG(st.st_mode):
        raise QuarantineError("Não é um arquivo comum.")
    if expected is not None and (st.st_size != expected.get("size") or int(st.st_mtime) != int(expected.get("mtime", -1))):
        raise QuarantineError("O arquivo mudou depois da análise.")
    if check_in_use:
        state = probe(path)
        if state == "in_use":
            raise FileInUse("O arquivo está em uso por outro programa.")
        if state == "denied":
            raise QuarantineError("O Windows negou acesso ao arquivo.")
    sha = sha256_file(path)
    dest_dir = paths.quarantine_dir() / str(plan_id) / str(operation_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    key = str(dest_dir)
    if key not in _seq:  # contar a pasta a cada arquivo seria quadrático em limpezas grandes
        _seq[key] = sum(1 for _ in dest_dir.iterdir())
    while True:
        dest = dest_dir / f"{_seq[key]:05d}_{Path(path).name}"
        _seq[key] += 1
        if not os.path.lexists(dest):
            break
    _move(path, str(dest), sha)
    created = _now().isoformat()
    cur = conn.execute(
        "INSERT INTO quarantine_items (operation_id, original_path, quarantine_path, size_bytes, sha256, mtime, attributes, created_at,"
        " protected_origin) VALUES (?,?,?,?,?,?,?,?,?)",
        (operation_id, path, str(dest), st.st_size, sha, datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
         getattr(st, "st_file_attributes", None), created, int(protected_origin)))
    if commit:
        conn.commit()
    return {"id": int(cur.lastrowid), "original_path": path, "quarantine_path": str(dest), "size_bytes": st.st_size, "sha256": sha}


def needs_admin(conn: Any, *, item_id: int | None = None, operation_id: int | None = None) -> bool:
    """True se o item (ou algum item aberto do grupo) veio de uma pasta protegida do Windows."""
    if item_id is not None:
        row = conn.execute("SELECT protected_origin FROM quarantine_items WHERE id = ?", (item_id,)).fetchone()
    else:
        row = conn.execute(f"SELECT MAX(protected_origin) protected_origin FROM quarantine_items WHERE operation_id = ? AND {_OPEN}",
                           (operation_id,)).fetchone()
    return bool(row and row["protected_origin"])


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


def restore(conn: Any, item_id: int, *, on_conflict: str = "fail", commit: bool = True) -> dict[str, Any]:
    """Devolve o arquivo ao local original. on_conflict: 'fail' (padrão) ou 'keep_both'."""
    row = _item(conn, item_id)
    if row["restored_at"]:
        raise QuarantineError("Este arquivo já foi restaurado.")
    if row["purged_at"]:
        raise QuarantineError("Este arquivo já foi excluído definitivamente ao esvaziar a quarentena.")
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
    if commit:
        conn.commit()
    return {"restored": True, "conflict": False, "path": target}


def list_items(conn: Any, *, include_restored: bool = False) -> list[dict[str, Any]]:
    sql = ("SELECT * FROM quarantine_items WHERE purged_at IS NULL" + ("" if include_restored else " AND restored_at IS NULL")
           + " ORDER BY id DESC")
    out = []
    for r in conn.execute(sql):
        created = datetime.fromisoformat(r["created_at"])
        expires = created + timedelta(days=RETENTION_DAYS)
        out.append({"id": r["id"], "operation_id": r["operation_id"], "original_path": r["original_path"], "size_bytes": r["size_bytes"],
                    "created_at": r["created_at"], "expires_at": expires.isoformat(), "expired": _now() >= expires,
                    "restored_at": r["restored_at"], "present": os.path.isfile(r["quarantine_path"]),
                    "requires_admin": bool(r["protected_origin"])})
    return out


# --------------------------------------------------------------------------- grupos (uma operação = um grupo)

_OPEN = "restored_at IS NULL AND purged_at IS NULL"


def _expiry(created_at: str) -> tuple[str, bool]:
    expires = datetime.fromisoformat(created_at) + timedelta(days=RETENTION_DAYS)
    return expires.isoformat(), _now() >= expires


def groups(conn: Any) -> list[dict[str, Any]]:
    """Arquivos ainda na quarentena, agrupados pela operação que os moveu (ex.: uma categoria de limpeza)."""
    rows = conn.execute(
        f"SELECT q.operation_id, COUNT(*) n, COALESCE(SUM(q.size_bytes),0) b, MIN(q.created_at) c, i.display_json, i.plan_id, "
        f"MAX(q.protected_origin) p "
        f"FROM quarantine_items q JOIN operations o ON o.id = q.operation_id JOIN plan_items i ON i.id = o.plan_item_id "
        f"WHERE q.restored_at IS NULL AND q.purged_at IS NULL GROUP BY q.operation_id ORDER BY q.operation_id DESC").fetchall()
    out = []
    for r in rows:
        display = json.loads(r["display_json"] or "{}")
        expires, expired = _expiry(r["c"])
        out.append({"operation_id": r["operation_id"], "plan_id": r["plan_id"], "label": display.get("name") or "Arquivos",
                    "path": display.get("path"), "files": r["n"], "bytes": r["b"], "created_at": r["c"],
                    "expires_at": expires, "expired": expired, "requires_admin": bool(r["p"])})
    return out


def summary(conn: Any) -> dict[str, Any]:
    gs = groups(conn)
    exp = [g for g in gs if g["expired"]]
    return {"groups": gs, "files": sum(g["files"] for g in gs), "bytes": sum(g["bytes"] for g in gs),
            "expired_groups": len(exp), "expired_files": sum(g["files"] for g in exp), "expired_bytes": sum(g["bytes"] for g in exp),
            "retention_days": RETENTION_DAYS}


def open_items(conn: Any, operation_id: int) -> list[Any]:
    return conn.execute(f"SELECT * FROM quarantine_items WHERE operation_id = ? AND {_OPEN} ORDER BY id",
                        (operation_id,)).fetchall()


def restore_group(conn: Any, operation_id: int, *, keep_both: bool = False) -> dict[str, Any]:
    """Restaura todos os arquivos de um grupo. Conflitos (já existe arquivo no local) ficam na quarentena,
    a menos que keep_both; nada é sobrescrito."""
    rows = open_items(conn, operation_id)
    if not rows:
        raise QuarantineError("Não há arquivos deste grupo na quarentena.")
    restored = conflicts = failed = 0
    errors: list[str] = []
    try:
        for i, r in enumerate(rows):
            try:
                res = restore(conn, r["id"], on_conflict="keep_both" if keep_both else "fail", commit=False)
            except (QuarantineError, OSError) as exc:
                failed += 1
                if len(errors) < 5:
                    errors.append(f"{r['original_path']}: {exc}")
                continue
            if res["restored"]:
                restored += 1
            else:
                conflicts += 1
            if i % 200 == 199:
                conn.commit()
    finally:
        conn.commit()
    return {"operation_id": operation_id, "restored": restored, "conflicts": conflicts, "failed": failed, "errors": errors}


def _inside_quarantine(path: str) -> bool:
    root = os.path.normcase(os.path.abspath(paths.quarantine_dir()))
    p = os.path.normcase(os.path.abspath(path))
    return p.startswith(root + os.sep)


def purge_items(conn: Any, item_ids: list[int], *, cancelled: Any = lambda: False) -> dict[str, Any]:
    """EXCLUI DEFINITIVAMENTE arquivos da quarentena. Chamado só pelo executor (plano com dupla confirmação).

    Só apaga dentro da pasta da quarentena e só itens ainda abertos (não restaurados/excluídos).
    """
    deleted = missing = skipped = 0
    freed = 0
    dirs: set[str] = set()
    try:
        for n, item_id in enumerate(item_ids):
            if cancelled():
                break
            row = conn.execute(f"SELECT * FROM quarantine_items WHERE id = ? AND {_OPEN}", (item_id,)).fetchone()
            if row is None or not _inside_quarantine(row["quarantine_path"]):
                skipped += 1
                continue
            qpath = row["quarantine_path"]
            try:
                st = os.lstat(qpath)
                if _is_link(st) or not stat.S_ISREG(st.st_mode):
                    skipped += 1
                    continue
                os.chmod(qpath, stat.S_IWRITE)  # remove somente leitura, se houver
                os.remove(qpath)
                deleted += 1
                freed += st.st_size
            except FileNotFoundError:
                missing += 1
            except OSError:
                skipped += 1
                continue
            dirs.add(os.path.dirname(qpath))
            conn.execute("UPDATE quarantine_items SET purged_at = ? WHERE id = ?", (_now().isoformat(), item_id))
            if n % 200 == 199:
                conn.commit()
    finally:
        conn.commit()
    for d in sorted(dirs, key=len, reverse=True):  # pastas vazias da quarentena
        for cand in (d, os.path.dirname(d)):
            try:
                if _inside_quarantine(cand):
                    os.rmdir(cand)
            except OSError:
                pass
    return {"deleted": deleted, "missing": missing, "skipped": skipped, "bytes": freed}
