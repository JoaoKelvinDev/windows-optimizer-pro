"""Armazenamento (Etapa 2F): varredura, categorias, navegação, histórico e Explorador. Somente leitura."""

from __future__ import annotations

import os
import subprocess
import time
from contextlib import closing

import pytest

from wop_engine.collectors import storage as col
from wop_engine.core import db, errors
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_storage as m

MB = 1024**2


def write(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.truncate(size)  # arquivo esparso: tamanho lógico sem gastar disco no teste


def run(root, **kw):
    scan = col.StorageScan(str(root), background=False, **kw)
    scan.start()
    scan.join(30)
    assert scan.state == "done", scan.error
    return scan


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "disco"
    write(root / "Grande" / "filme.mp4", 150 * MB)
    write(root / "Grande" / "sub" / "dados.pak", 3 * MB)
    write(root / "Docs" / "a.pdf", 2 * MB)
    write(root / "Docs" / "minusculo" / "x.txt", 10)
    write(root / "solto.zip", 5 * MB)
    return root


# --------------------------------------------------------------------------- varredura

def test_scan_totals_tree_types_and_large_files(tree):
    scan = run(tree)
    assert scan.files == 5 and scan.bytes == 150 * MB + 3 * MB + 2 * MB + 10 + 5 * MB
    assert scan.root.size == scan.bytes
    grande = scan.find(str(tree / "Grande"))
    assert grande.size == 153 * MB and grande.files == 2
    # pastas menores que 1 MB viram "itens menores" (economia de memória)
    docs = scan.find(str(tree / "docs"))  # sem diferenciar maiúsculas
    assert "minusculo" not in docs.children and docs.small_count == 1 and docs.small_bytes == 10
    assert [os.path.basename(p) for _n, p, _m in scan.large_files] == ["filme.mp4"]
    assert scan.types["video"] == [150 * MB, 1] and scan.types["archive"] == [5 * MB, 1]
    assert scan.find(str(tree / "nao-existe")) is None
    assert scan.find(r"Z:\fora\da\analise") is None


def test_scan_does_not_follow_directory_junctions(tree, tmp_path):
    target = tmp_path / "alvo"
    write(target / "pesado.bin", 50 * MB)
    link = tree / "atalho"
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if r.returncode != 0:
        pytest.skip("não foi possível criar a junção")
    scan = run(tree)
    assert scan.skipped_links == 1
    assert scan.bytes == 160 * MB + 10  # o conteúdo do alvo não foi somado


def test_scan_can_be_cancelled(tree):
    scan = col.StorageScan(str(tree), background=False)
    scan.cancel()
    scan.start()
    scan.join(10)
    assert scan.state == "cancelled" and scan.root is None


def test_progress_reports_counts(tree):
    p = run(tree).progress()
    assert p["state"] == "done" and p["files"] == 5 and p["dirs"] >= 4 and p["elapsed_s"] >= 0


def test_on_done_runs_before_done_is_visible(tree):
    seen = []
    scan = run(tree, on_done=lambda s: seen.append(s.state))
    assert seen == ["running"] and scan.state == "done"


# --------------------------------------------------------------------------- categorias

@pytest.mark.parametrize("parts, expected", [
    (["Windows"], "system"),
    (["Program Files"], "apps"),
    (["ProgramData"], "apps"),
    (["$Recycle.Bin"], "recycle"),
    (["Riot Games"], "other"),
    (["Users", "joao", "Downloads"], "personal"),
    (["Users", "joao", "OneDrive - Empresa"], "personal"),
    (["Users", "joao", "AppData", "Roaming"], "appdata"),
    (["Users", "joao", "AppData", "Local", "Temp"], "appdata"),
    (["Users", "joao", "AppData", "Local", "Programs", "Discord"], "apps"),
    (["Users", "joao", ".docker"], "other"),
])
def test_child_category(parts, expected):
    node = col.Node("C:\\", None, "other")
    for depth, name in enumerate(parts, start=1):
        node = col.Node(name, node, col.child_category(node, name, depth, "windows"))
    assert col.public_category(node.category) == expected


def test_file_groups():
    assert col.file_group("a.MP4") == "video" and col.file_group("b.ts") == "code"
    assert col.file_group("modelo.gguf") == "ai_model" and col.file_group("disco.vhdx") == "vdisk"
    assert col.file_group("semextensao") == "other"


# --------------------------------------------------------------------------- RPC

@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(m, "_scans", {})
    monkeypatch.setattr(m, "_active", None)


def wait_done(root, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        st = m.scan_status(str(root))
        if st["state"] != "running":
            return st
        time.sleep(0.05)
    raise AssertionError("análise não terminou")


def test_rpc_scan_summary_folder_and_history(tree, fresh):
    assert m.scan_status(str(tree)) == {"state": "none"}
    m.scan_start(str(tree))
    st = wait_done(tree)
    assert st["state"] == "done"
    s = st["summary"]
    assert s["categories_available"] is False  # pasta, não raiz de unidade
    assert [f["name"] for f in s["large_files"]] == ["filme.mp4"] and s["large_files"][0]["type_label"] == "Vídeos"
    assert s["types"][0]["id"] == "video"

    f = m.folder(str(tree), str(tree))
    kinds = {i["name"]: i["kind"] for i in f["items"]}
    assert kinds["Grande"] == "folder" and kinds["Docs"] == "folder" and kinds["Arquivos nesta pasta"] == "files"
    assert f["items"][0]["name"] == "Grande" and f["breadcrumbs"][0]["path"] == str(tree)
    docs = m.folder(str(tree), str(tree / "Docs"))
    assert any(i["kind"] == "group" and "menores que 1 MB" in i["name"] for i in docs["items"])
    assert [c["name"] for c in docs["breadcrumbs"]] == [str(tree), "Docs"]

    h = m.history(str(tree))
    assert len(h["scans"]) == 1 and h["growth"] == []  # primeira análise: ainda sem histórico


def test_rpc_growth_between_scans(tree, fresh, monkeypatch):
    real = col.StorageScan.folders_for_history
    monkeypatch.setattr(col.StorageScan, "folders_for_history", lambda self: real(self, min_bytes=1 * MB))
    m.scan_start(str(tree))
    wait_done(tree)
    write(tree / "Grande" / "sub" / "novo.bin", 200 * MB)
    m.scan_start(str(tree))
    wait_done(tree)
    growth = m.history(str(tree))["growth"]
    # a subpasta que cresceu aparece; os pais (que só cresceram por causa dela) não
    assert [os.path.basename(g["path"]) for g in growth] == ["sub"]
    assert growth[0]["delta_bytes"] == 200 * MB


def test_history_keeps_last_scans_only(tree, fresh, monkeypatch):
    monkeypatch.setattr(m, "HISTORY_KEEP", 2)
    for _ in range(3):
        m.scan_start(str(tree))
        wait_done(tree)
    assert len(m.history(str(tree))["scans"]) == 2
    with closing(db.open_database()) as conn:
        orphans = conn.execute("SELECT COUNT(*) AS c FROM storage_folder_sizes WHERE scan_id NOT IN (SELECT id FROM storage_scans)").fetchone()["c"]
    assert orphans == 0  # ON DELETE CASCADE limpou os tamanhos das análises antigas


def test_rpc_rejects_bad_requests(tree, fresh):
    for bad in ("relativo\\pasta", str(tree / "nao-existe")):
        resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "storage.scan_start", "params": {"root": bad}})
        assert resp["error"]["code"] == errors.INVALID_PARAMS
    resp = dispatch({"jsonrpc": "2.0", "id": 2, "method": "storage.folder", "params": {"root": str(tree), "path": str(tree)}})
    assert resp["error"]["code"] == errors.INVALID_PARAMS  # ainda não analisada
    resp = dispatch({"jsonrpc": "2.0", "id": 3, "method": "storage.delete", "params": {}})
    assert resp["error"]["code"] == errors.METHOD_NOT_FOUND  # análise não exclui nada


def test_only_one_scan_at_a_time(tree, fresh, monkeypatch):
    import threading
    gate = threading.Event()
    real = col.StorageScan._scan
    monkeypatch.setattr(col.StorageScan, "_scan", lambda self: (gate.wait(5), real(self)))
    m.scan_start(str(tree))
    with pytest.raises(Exception, match="Já existe uma análise"):
        m.scan_start(str(tree))
    assert m.scan_cancel() == {"cancelling": True}
    gate.set()
    assert wait_done(tree)["state"] == "cancelled"


def test_reveal_only_accepts_paths_from_the_analysis(tree, fresh, monkeypatch):
    opened = []
    monkeypatch.setattr(m.subprocess, "Popen", lambda cmd: opened.append(cmd))
    resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "storage.reveal", "params": {"path": str(tree / "Grande")}})
    assert resp["error"]["code"] == errors.INVALID_PARAMS  # nenhuma análise ainda
    m.scan_start(str(tree))
    wait_done(tree)
    assert m.reveal(str(tree / "Grande" / "filme.mp4"))["revealed"].endswith("filme.mp4")  # arquivo grande
    m.reveal(str(tree / "Docs"))  # pasta da árvore
    assert opened[0] == f'explorer.exe /select,"{tree / "Grande" / "filme.mp4"}"'
    resp = dispatch({"jsonrpc": "2.0", "id": 2, "method": "storage.reveal", "params": {"path": r"C:\Windows\System32\cmd.exe"}})
    assert resp["error"]["code"] == errors.INVALID_PARAMS
    assert len(opened) == 2
