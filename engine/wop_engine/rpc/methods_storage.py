"""Armazenamento (somente leitura): unidades, análise em segundo plano, navegação e histórico."""

from __future__ import annotations

import os
import subprocess
import threading
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

import psutil

from ..collectors import storage as col
from ..core import db
from ..core.errors import InvalidParams
from ..core.logging_setup import get_logger
from .registry import Param, method

log = get_logger("rpc.storage")

HISTORY_KEEP = 10            # análises guardadas por unidade/pasta
GROWTH_MIN_BYTES = 100 * 1024**2
TOP_CHILDREN = 60

_lock = threading.Lock()
_scans: dict[str, col.StorageScan] = {}   # raiz (minúsculas) → última análise
_active: col.StorageScan | None = None


def _key(root: str) -> str:
    return os.path.normcase(os.path.abspath(root)).rstrip("\\") or root.lower()


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else None


# --------------------------------------------------------------------------- unidades


def _volume_label(mount: str) -> str | None:
    try:
        import win32api

        return win32api.GetVolumeInformation(mount)[0] or None
    except Exception:
        return None


@method("storage.volumes")
def volumes() -> dict[str, Any]:
    """Unidades fixas com capacidade, usado e livre."""
    out = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            u = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        scan = _scans.get(_key(part.mountpoint))
        out.append({
            "mountpoint": part.mountpoint, "label": _volume_label(part.mountpoint), "fstype": part.fstype,
            "total_bytes": u.total, "used_bytes": u.used, "free_bytes": u.free, "percent_used": u.percent,
            "system": os.path.splitdrive(os.environ.get("SystemRoot", "C:"))[0].lower() == part.mountpoint[:2].lower(),
            "scan_state": scan.state if scan else None,
        })
    return {"volumes": out, "active": _active.progress() if _active and _active.state == "running" else None}


# --------------------------------------------------------------------------- análise


def _save_history(scan: col.StorageScan) -> None:
    folders = scan.folders_for_history()
    with closing(db.open_database()) as conn:
        cur = conn.execute(
            "INSERT INTO storage_scans (root, started_at, finished_at, total_bytes, files, dirs, denied) VALUES (?,?,?,?,?,?,?)",
            (_key(scan.root_path), _iso(scan.started_at), _iso(scan.finished_at), scan.bytes, scan.files, scan.dirs, scan.denied),
        )
        conn.executemany("INSERT INTO storage_folder_sizes (scan_id, path, size_bytes) VALUES (?,?,?)",
                         [(cur.lastrowid, p, s) for p, s in folders])
        old = conn.execute("SELECT id FROM storage_scans WHERE root = ? ORDER BY finished_at DESC LIMIT -1 OFFSET ?",
                           (_key(scan.root_path), HISTORY_KEEP)).fetchall()
        for row in old:
            conn.execute("DELETE FROM storage_scans WHERE id = ?", (row["id"],))
        conn.commit()


@method("storage.scan_start", params={"root": Param(str)})
def scan_start(root: str) -> dict[str, Any]:
    """Inicia a análise (somente leitura) de uma unidade ou pasta existente."""
    global _active
    if not os.path.isabs(root) or not os.path.isdir(root):
        raise InvalidParams("Informe uma unidade ou pasta existente.")
    with _lock:
        if _active and _active.state == "running":
            raise InvalidParams(f"Já existe uma análise em andamento ({_active.root_path}). Cancele-a ou aguarde.")
        scan = col.StorageScan(root, on_done=_save_history)
        _scans[_key(root)] = scan
        _active = scan
        scan.start()
    return scan.progress()


@method("storage.scan_cancel")
def scan_cancel() -> dict[str, Any]:
    if _active and _active.state == "running":
        _active.cancel()
        return {"cancelling": True}
    return {"cancelling": False}


def _scan_for(root: str) -> col.StorageScan:
    scan = _scans.get(_key(root))
    if scan is None:
        raise InvalidParams("Esta unidade ainda não foi analisada nesta sessão.")
    return scan


@method("storage.scan_status", params={"root": Param(str)})
def scan_status(root: str) -> dict[str, Any]:
    """Progresso e, ao concluir, o resumo da análise."""
    scan = _scans.get(_key(root))
    if scan is None:
        return {"state": "none"}
    out = scan.progress()
    if scan.state != "done":
        return out
    total = sum(v[0] for v in scan.types.values()) or 1
    out["summary"] = {
        "categories": sorted(
            ({"id": k, "label": col.CATEGORIES[k], "bytes": v} for k, v in scan.categories.items() if v > 0),
            key=lambda c: -c["bytes"],
        ),
        "categories_available": scan.is_drive_root,
        "types": sorted(
            ({"id": k, "label": col.TYPE_GROUPS[k][0] if k in col.TYPE_GROUPS else "Outros tipos", "bytes": v[0], "files": v[1],
              "percent": round(v[0] * 100 / total, 1)} for k, v in scan.types.items()),
            key=lambda t: -t["bytes"],
        ),
        "large_files": [
            {"path": p, "name": os.path.basename(p), "bytes": n, "modified": _iso(m), "type": col.file_group(p),
             "type_label": col.TYPE_GROUPS.get(col.file_group(p), ("Outros tipos",))[0]}
            for n, p, m in scan.large_files
        ],
        "large_threshold_bytes": col.LARGE_FILE_BYTES,
    }
    return out


@method("storage.folder", params={"root": Param(str), "path": Param(str)})
def folder(root: str, path: str) -> dict[str, Any]:
    """Conteúdo de uma pasta já analisada (para navegar e desenhar o mapa)."""
    scan = _scan_for(root)
    if scan.state != "done":
        raise InvalidParams("A análise desta unidade não terminou.")
    node = scan.find(path)
    if node is None:
        raise InvalidParams("Pasta não encontrada na análise (pode ter sido agrupada entre os itens menores).")
    children = sorted(node.children.values(), key=lambda c: -c.size)
    files_bytes = node.size - sum(c.size for c in node.children.values()) - node.small_bytes
    items = [{"name": c.name, "path": scan.path_of(c), "bytes": c.size, "files": c.files, "kind": "folder",
              "category": col.public_category(c.category), "has_children": bool(c.children) or c.small_count > 0}
             for c in children[:TOP_CHILDREN]]
    rest = children[TOP_CHILDREN:]
    if rest:
        items.append({"name": f"{len(rest)} outras pastas", "path": None, "bytes": sum(c.size for c in rest),
                      "files": sum(c.files for c in rest), "kind": "group", "category": None, "has_children": False})
    if node.small_count:
        items.append({"name": f"{node.small_count} pastas menores que 1 MB", "path": None, "bytes": node.small_bytes,
                      "files": None, "kind": "group", "category": None, "has_children": False})
    if files_bytes > 0:
        items.append({"name": "Arquivos nesta pasta", "path": None, "bytes": files_bytes, "files": None,
                      "kind": "files", "category": None, "has_children": False})
    items.sort(key=lambda i: -i["bytes"])
    crumbs = []
    n: col.Node | None = node
    while n is not None:
        crumbs.append({"name": n.name if n.parent else scan.root_path, "path": scan.path_of(n)})
        n = n.parent
    return {"path": scan.path_of(node), "bytes": node.size, "files": node.files, "denied": node.denied,
            "category": col.public_category(node.category), "items": items, "breadcrumbs": list(reversed(crumbs)),
            "category_labels": col.CATEGORIES}


# --------------------------------------------------------------------------- histórico


@method("storage.history", params={"root": Param(str)})
def history(root: str) -> dict[str, Any]:
    """Análises anteriores e pastas que mais cresceram entre as duas últimas."""
    with closing(db.open_database()) as conn:
        scans = [dict(r) for r in conn.execute(
            "SELECT id, finished_at, total_bytes, files FROM storage_scans WHERE root = ? ORDER BY finished_at DESC",
            (_key(root),))]
        growth: list[dict[str, Any]] = []
        if len(scans) >= 2:
            new, old = scans[0]["id"], scans[1]["id"]
            rows = conn.execute(
                "SELECT n.path, n.size_bytes AS now, o.size_bytes AS before FROM storage_folder_sizes n "
                "LEFT JOIN storage_folder_sizes o ON o.scan_id = ? AND o.path = n.path WHERE n.scan_id = ?",
                (old, new)).fetchall()
            for r in rows:
                before = r["before"] or 0
                delta = r["now"] - before
                if delta >= GROWTH_MIN_BYTES:
                    growth.append({"path": r["path"], "before_bytes": r["before"], "now_bytes": r["now"], "delta_bytes": delta})
            growth.sort(key=lambda g: -g["delta_bytes"])
            # mostra a pasta mais específica: remove pais cujo crescimento vem todo de um filho listado
            growth = _most_specific(growth)[:20]
    return {"scans": scans, "growth": growth, "compared": scans[:2] if len(scans) >= 2 else [],
            "growth_min_bytes": GROWTH_MIN_BYTES}


def _most_specific(growth: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove a pasta pai quando uma subpasta listada explica 90% ou mais do crescimento dela."""
    keep = []
    for g in growth:
        prefix = g["path"].rstrip("\\").lower() + "\\"
        if any(c is not g and c["path"].lower().startswith(prefix) and c["delta_bytes"] >= g["delta_bytes"] * 0.9 for c in growth):
            continue
        keep.append(g)
    return keep


# --------------------------------------------------------------------------- Explorador


def _known_path(path: str) -> bool:
    target = os.path.normcase(os.path.normpath(path))
    for scan in list(_scans.values()):
        if scan.state != "done":
            continue
        if any(os.path.normcase(p) == target for _n, p, _m in scan.large_files):
            return True
        if scan.find(path) is not None:
            return True
    return False


@method("storage.reveal", params={"path": Param(str)})
def reveal(path: str) -> dict[str, Any]:
    """Mostra o item no Explorador do Windows. Só aceita caminhos vindos de uma análise."""
    if not _known_path(path):
        raise InvalidParams("Só é possível mostrar itens que apareceram na análise.")
    if not os.path.exists(path):
        raise InvalidParams("O item não existe mais.")
    # caminhos do Windows não podem conter aspas; e só aceitamos caminhos vindos da análise
    subprocess.Popen(f'explorer.exe /select,"{os.path.normpath(path)}"')
    return {"revealed": os.path.normpath(path)}
