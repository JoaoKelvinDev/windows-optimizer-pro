"""Operações de limpeza (Etapa 4B): quarentena de arquivos, Lixeira e esvaziar a quarentena.

- `cleanup.quarantine_files`: move para a quarentena EXATAMENTE os arquivos listados no plano (lista
  congelada na 1ª confirmação, com tamanho e data). Antes de mover cada um: ainda está dentro da pasta
  da regra, sem junção no caminho, mesmo tamanho e data, ainda atende à regra e nenhum programa o usa.
  O que não passar fica onde está e é contado. Pode ser desfeito pela Quarentena por 7 dias; o espaço
  só é liberado ao esvaziar a quarentena.
- `cleanup.empty_recycle_bin`: esvazia a Lixeira de uma unidade pela API do Windows. Exclusão
  permanente (dito na revisão final). Se a Lixeira mudou depois da revisão, não executa.
- `quarantine.purge`: exclui definitivamente um grupo da quarentena (só os itens congelados no plano).

Etapa 4D-2: categorias em pastas protegidas do Windows exigem administrador e rodam no processo elevado
(UAC). A lista continua sendo a da revisão: sem administrador, o app só enxerga parte dessas pastas, e o
que ele não viu NÃO entra (a lista nunca é ampliada). Esses arquivos mantêm as permissões do Windows na
quarentena, então restaurar ou esvaziar também pede o UAC.
- `cleanup.delivery_optimization`: cache da Otimização de Entrega pelo comando oficial do Windows
  (Delete-DeliveryOptimizationCache). Exclusão permanente (dita na revisão), não passa pela quarentena.
Categorias informativas, protegidas ou de alto risco nunca entram em plano.
"""

from __future__ import annotations

import ctypes
import os
import time
from contextlib import closing
from typing import Any, Callable

from ..collectors import cleanup as col
from ..core import db
from ..journal import quarantine
from . import base
from .base import Inspection

PARTIAL_VIEW = ("Sem administrador, a revisão só enxerga parte desta pasta do Windows: entram apenas os arquivos "
                "listados aqui. Para incluir o restante, abra o aplicativo como administrador e analise de novo.")
QUARANTINE_NOTE = (f"Pode ser desfeito na tela Limpeza › Quarentena por {quarantine.RETENTION_DAYS} dias. "
                   "O espaço em disco só é liberado quando a quarentena for esvaziada (com nova confirmação).")
COMMIT_EVERY = 200


def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(p))


def _files_ok(files: Any) -> bool:
    if not isinstance(files, list) or len(files) > col.MAX_PLAN_FILES:
        return False
    for f in files:
        if not (isinstance(f, list) and len(f) == 3 and isinstance(f[0], str) and isinstance(f[1], int) and isinstance(f[2], int)):
            return False
        rel = f[0]
        if not rel or os.path.isabs(rel) or ":" in rel or any(part == ".." for part in rel.replace("/", "\\").split("\\")):
            return False
    return True


# --------------------------------------------------------------------------- arquivos → quarentena


class QuarantineFilesOp:
    type = "cleanup.quarantine_files"
    label = "Mover arquivos para a quarentena"
    backup_kind = "file"
    reversible = False  # desfeito pela quarentena (restaurar), não pela reversão do executor

    def __init__(self, rules: Callable[[], list[dict[str, Any]]] | None = None, now: Callable[[], float] = time.time) -> None:
        self._rules = rules or (lambda: col.load_rules()["rules"])
        self._now = now

    def _rule(self, target: dict[str, Any]) -> dict[str, Any] | None:
        rid = target.get("rule_id")
        return col.rule_by_id(rid, self._rules()) if isinstance(rid, str) else None

    def inspect(self, target: dict[str, Any]) -> Inspection:
        rule = self._rule(target)
        root = target.get("root")
        if rule is None or not isinstance(root, str):
            return Inspection(None, "protected", False, {"name": str(target.get("rule_id"))}, blocked_reason="Categoria de limpeza desconhecida.")
        files = target.get("files")
        size = sum(f[1] for f in files) if _files_ok(files) else 0
        display = {
            "name": rule["label"], "group": rule.get("group"), "path": root, "size_bytes": size,
            "files": len(files) if isinstance(files, list) else 0,
            "eligible_files": target.get("eligible_files"), "eligible_bytes": target.get("eligible_bytes"),
            "what": f"Mover {len(files) if isinstance(files, list) else 0} arquivo(s) desta pasta para a quarentena.",
            "effects": rule.get("recommendation"), "note": rule.get("note"), "reversal": QUARANTINE_NOTE,
        }
        if rule["kind"] != "files" or rule["risk"] not in ("low", "moderate"):
            return Inspection(None, "protected", False, display, blocked_reason="Esta categoria é só informativa ou protegida: não pode ser limpa pelo aplicativo.")
        admin = bool(rule.get("requires_admin"))
        if admin:
            display["reversal"] = (QUARANTINE_NOTE + " Estes arquivos vieram de uma pasta protegida do Windows: "
                                   "restaurar ou esvaziar também pede permissão de administrador (UAC).")
            if not base.is_admin():
                display["note"] = PARTIAL_VIEW  # substitui a nota da análise, que fala do mesmo limite
        if not _files_ok(files) or not files:
            return Inspection(None, "protected", False, display, blocked_reason="Lista de arquivos inválida.")
        if _norm(root) not in {_norm(p) for p in col.expand_rule_paths(rule)}:
            return Inspection(None, "protected", False, display, blocked_reason="A pasta não pertence a esta categoria (ou passa por uma junção).")
        try:
            st = os.stat(root)
        except OSError:
            return Inspection(None, rule["risk"], admin, display)
        fp = {"rule_id": rule["id"], "root": _norm(root), "dev": st.st_dev, "ino": st.st_ino, "rules_version": col.rules_version()}
        return Inspection(fp, rule["risk"], admin, display)

    def backup(self, target: dict[str, Any]) -> dict[str, Any]:
        # O "backup" de cada arquivo é a própria quarentena (cópia exata com SHA-256); aqui fica o resumo.
        return {"rule_id": target["rule_id"], "root": target["root"], "files": len(target["files"]),
                "bytes": sum(f[1] for f in target["files"])}

    def execute(self, target: dict[str, Any], ctx: Any) -> dict[str, Any]:
        rule = self._rule(target)
        if rule is None:
            raise RuntimeError("Categoria de limpeza desconhecida.")
        root = os.path.normpath(target["root"])
        root_key = _norm(root)
        now = self._now()
        link_cache: dict[str, bool] = {}
        counts = {"moved": 0, "in_use": 0, "changed": 0, "gone": 0, "failed": 0}
        moved_bytes = 0
        cancelled = False
        try:
            for i, (rel, size, mtime) in enumerate(target["files"]):
                if ctx.cancelled:
                    cancelled = True
                    break
                path = os.path.normpath(os.path.join(root, rel))
                if not _norm(path).startswith(root_key + "\\"):
                    counts["failed"] += 1
                    continue
                parent = os.path.dirname(path)
                if parent not in link_cache:
                    link_cache[parent] = col.crosses_link(parent)
                if link_cache[parent]:
                    counts["changed"] += 1
                    continue
                try:
                    st = os.lstat(path)
                except FileNotFoundError:
                    counts["gone"] += 1
                    continue
                except OSError:
                    counts["failed"] += 1
                    continue
                if st.st_size != size or int(st.st_mtime) != mtime or not col.is_eligible_now(rule, st, os.path.basename(path), now):
                    counts["changed"] += 1
                    continue
                try:
                    q = quarantine.move_in(ctx.conn, ctx.operation_id, ctx.plan_id, path, expected={"size": size, "mtime": mtime},
                                           commit=False, protected_origin=bool(rule.get("requires_admin")))
                except quarantine.FileInUse:
                    counts["in_use"] += 1
                    continue
                except FileNotFoundError:
                    counts["gone"] += 1
                    continue
                except (quarantine.QuarantineError, OSError):
                    counts["failed"] += 1
                    continue
                counts["moved"] += 1
                moved_bytes += q["size_bytes"]
                if i % COMMIT_EVERY == COMMIT_EVERY - 1:
                    ctx.conn.commit()
        finally:
            ctx.conn.commit()
        if counts["moved"] == 0 and not cancelled:
            raise RuntimeError(f"Nenhum arquivo foi movido: {counts['in_use']} em uso, {counts['changed']} alterado(s) depois da revisão, "
                               f"{counts['gone']} já não existia(m), {counts['failed']} com erro.")
        return {**counts, "cancelled": cancelled, "bytes": moved_bytes}

    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None:
        return None

    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: Any) -> dict[str, Any]:
        raise RuntimeError("Use a Quarentena para restaurar estes arquivos.")


# --------------------------------------------------------------------------- Lixeira

SHERB_NOCONFIRMATION, SHERB_NOPROGRESSUI, SHERB_NOSOUND = 0x1, 0x2, 0x4


def sh_empty_recycle_bin(drive: str) -> int:
    """API oficial do Windows (sem diálogo, sem som). Devolve o HRESULT."""
    return int(ctypes.windll.shell32.SHEmptyRecycleBinW(None, ctypes.c_wchar_p(drive),
                                                         SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND)) & 0xFFFFFFFF


class EmptyRecycleBinOp:
    type = "cleanup.empty_recycle_bin"
    label = "Esvaziar a Lixeira"
    backup_kind = "other"
    reversible = False

    def __init__(self, query: Callable[[str], tuple[int, int] | None] = col.query_recycle_bin,
                 empty: Callable[[str], int] = sh_empty_recycle_bin, drives: Callable[[], list[str]] = col.fixed_drives) -> None:
        self._query, self._empty, self._drives = query, empty, drives

    def inspect(self, target: dict[str, Any]) -> Inspection:
        drive = target.get("drive")
        display: dict[str, Any] = {"name": f"Lixeira ({str(drive).rstrip(chr(92))})", "path": drive, "group": "recycle",
                                   "what": "Esvaziar a Lixeira desta unidade.",
                                   "warning": "Exclusão PERMANENTE: os itens da Lixeira não vão para a quarentena e não podem ser recuperados pelo aplicativo.",
                                   "reversal": "Não pode ser desfeito."}
        if not isinstance(drive, str) or _norm(drive) not in {_norm(d) for d in self._drives()}:
            return Inspection(None, "protected", False, display, blocked_reason="Unidade desconhecida.")
        r = self._query(drive)
        if r is None or r[1] == 0:
            return Inspection(None, "moderate", False, display)
        display.update(size_bytes=r[0], files=r[1])
        return Inspection({"drive": _norm(drive), "bytes": r[0], "items": r[1]}, "moderate", False, display)

    def backup(self, target: dict[str, Any]) -> dict[str, Any]:
        r = self._query(target["drive"])
        return {"drive": target["drive"], "bytes": r[0] if r else None, "items": r[1] if r else None}

    def execute(self, target: dict[str, Any], ctx: Any) -> dict[str, Any]:
        before = self._query(target["drive"]) or (0, 0)
        hr = self._empty(target["drive"])
        after = self._query(target["drive"]) or (0, 0)
        if hr != 0 and after[1] >= before[1]:
            raise RuntimeError(f"O Windows não esvaziou a Lixeira (código 0x{hr:08X}).")
        return {"items_left": after[1], "bytes_left": after[0], "bytes": max(before[0] - after[0], 0)}

    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None:
        return None

    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: Any) -> dict[str, Any]:
        raise RuntimeError("A Lixeira esvaziada não pode ser restaurada.")


# --------------------------------------------------------------------------- Otimização de Entrega (4D-2)


def delete_do_cache() -> None:
    """Comando oficial do Windows; exige administrador. Arquivos fixados (pinned) ficam."""
    import subprocess

    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "$ErrorActionPreference='Stop'; Delete-DeliveryOptimizationCache -Force"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, creationflags=col.CREATE_NO_WINDOW)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "").strip().splitlines()[0] if (proc.stderr or proc.stdout) else
                           f"O comando do Windows falhou (código {proc.returncode}).")


class DeliveryOptimizationOp:
    type = "cleanup.delivery_optimization"
    label = "Limpar o cache da Otimização de Entrega"
    backup_kind = "other"
    reversible = False
    RULE_ID = "delivery_optimization"

    def __init__(self, query: Callable[[], int | None] = col.query_do_cache, delete: Callable[[], None] = delete_do_cache) -> None:
        self._query, self._delete = query, delete

    def inspect(self, target: dict[str, Any]) -> Inspection:
        display: dict[str, Any] = {
            "name": "Cache da Otimização de Entrega", "group": "windows_update", "path": None,
            "what": "Limpar o cache pelo comando oficial do Windows (Delete-DeliveryOptimizationCache).",
            "effects": "Pacotes de atualização guardados para compartilhar com outros computadores. O Windows baixa de novo se precisar.",
            "warning": "Exclusão PERMANENTE: o cache não vai para a quarentena e não pode ser recuperado pelo aplicativo.",
            "reversal": "Não pode ser desfeito.",
        }
        if target.get("rule_id") != self.RULE_ID:
            return Inspection(None, "protected", True, display, blocked_reason="Alvo inválido.")
        size = self._query()
        if size is None:
            return Inspection(None, "protected", True, display, blocked_reason="O Windows não informou o tamanho do cache (serviço indisponível).")
        display["size_bytes"] = size
        if size == 0:
            return Inspection(None, "low", True, display, blocked_reason="O cache já está vazio.")
        # O tamanho muda com o uso normal do serviço: não faz parte da impressão digital.
        return Inspection({"rule_id": self.RULE_ID, "rules_version": col.rules_version()}, "low", True, display)

    def backup(self, target: dict[str, Any]) -> dict[str, Any]:
        return {"bytes": self._query()}

    def execute(self, target: dict[str, Any], ctx: Any) -> dict[str, Any]:
        before = self._query() or 0
        self._delete()
        after = self._query() or 0
        return {"bytes_left": after, "bytes": max(before - after, 0)}

    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None:
        return None

    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: Any) -> dict[str, Any]:
        raise RuntimeError("O cache apagado não pode ser restaurado.")


# --------------------------------------------------------------------------- esvaziar a quarentena


class QuarantinePurgeOp:
    type = "quarantine.purge"
    label = "Esvaziar a quarentena (exclusão definitiva)"
    backup_kind = "file"
    reversible = False

    def inspect(self, target: dict[str, Any]) -> Inspection:
        op_id, items = target.get("operation_id"), target.get("items")
        if not isinstance(op_id, int) or not isinstance(items, list) or not all(isinstance(i, int) for i in items) or not items:
            return Inspection(None, "protected", False, {"name": "Quarentena"}, blocked_reason="Grupo da quarentena inválido.")
        with closing(db.open_database()) as conn:
            group = next((g for g in quarantine.groups(conn) if g["operation_id"] == op_id), None)
            open_rows = {r["id"]: r for r in quarantine.open_items(conn, op_id)}
        wanted = [i for i in items if i in open_rows]
        size = sum(open_rows[i]["size_bytes"] for i in wanted)
        display = {"name": f"Quarentena: {group['label'] if group else 'grupo ' + str(op_id)}", "path": group["path"] if group else None,
                   "group": "quarantine", "size_bytes": size, "files": len(wanted), "expired": bool(group and group["expired"]),
                   "what": f"Excluir definitivamente {len(wanted)} arquivo(s) da quarentena e liberar o espaço.",
                   "warning": "Exclusão PERMANENTE: depois disso estes arquivos não podem mais ser restaurados.",
                   "reversal": "Não pode ser desfeito."}
        admin = any(open_rows[i]["protected_origin"] for i in wanted)
        if not wanted:
            return Inspection(None, "moderate", admin, display)
        return Inspection({"operation_id": op_id, "items": sorted(wanted), "bytes": size}, "moderate", admin, display)

    def backup(self, target: dict[str, Any]) -> dict[str, Any]:
        return {"operation_id": target["operation_id"], "items": len(target["items"])}

    def execute(self, target: dict[str, Any], ctx: Any) -> dict[str, Any]:
        r = quarantine.purge_items(ctx.conn, sorted(target["items"]), cancelled=lambda: ctx.cancelled)
        if r["deleted"] == 0 and r["missing"] == 0:
            raise RuntimeError("Nenhum arquivo foi excluído da quarentena.")
        return r

    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None:
        return None

    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: Any) -> dict[str, Any]:
        raise RuntimeError("Arquivos excluídos da quarentena não podem ser restaurados.")


# --------------------------------------------------------------------------- seleção → itens do plano


def cleanup_selection(rule_ids: list[str], *, rules: list[dict[str, Any]] | None = None,
                      recycle: EmptyRecycleBinOp | None = None) -> list[dict[str, Any]]:
    """Itens de plano para as categorias escolhidas, com a lista exata de arquivos de AGORA (somente leitura)."""
    rules = rules if rules is not None else col.load_rules()["rules"]
    out: list[dict[str, Any]] = []
    for rule, root in col.plan_roots(rule_ids, rules):
        files, n, b = col.eligible_files(rule, root)
        if files:
            out.append({"type": QuarantineFilesOp.type,
                        "target": {"rule_id": rule["id"], "root": root, "files": files, "eligible_files": n, "eligible_bytes": b}})
    if any(r["id"] in rule_ids and r["kind"] == "do_cache" for r in rules):
        out.append({"type": DeliveryOptimizationOp.type, "target": {"rule_id": DeliveryOptimizationOp.RULE_ID}})
    if any(r["id"] in rule_ids and r["kind"] == "recycle_bin" for r in rules):
        rb = recycle or base.get(EmptyRecycleBinOp.type)
        if rb is not None:
            for drive in rb._drives():  # type: ignore[attr-defined]
                r = rb._query(drive)  # type: ignore[attr-defined]
                if r and r[1] > 0:
                    out.append({"type": EmptyRecycleBinOp.type, "target": {"drive": drive}})
    return out


def purge_selection(operation_ids: list[int] | None = None, *, expired_only: bool = False) -> list[dict[str, Any]]:
    with closing(db.open_database()) as conn:
        out = []
        for g in quarantine.groups(conn):
            if operation_ids is not None and g["operation_id"] not in operation_ids:
                continue
            if expired_only and not g["expired"]:
                continue
            ids = [r["id"] for r in quarantine.open_items(conn, g["operation_id"])]
            if ids:
                out.append({"type": QuarantinePurgeOp.type, "target": {"operation_id": g["operation_id"], "items": ids}})
    return out


def register_all() -> None:
    for op in (QuarantineFilesOp(), EmptyRecycleBinOp(), QuarantinePurgeOp(), DeliveryOptimizationOp()):
        if base.get(op.type) is None:
            base.register(op)
