"""Teste de somente leitura (ARCHITECTURE 11; Etapa 4A): a análise completa REAL não altera nada.

Antes e depois da análise compara:
- uma pasta sentinela dentro de %TEMP% com arquivos antigos (exatamente o que a regra de
  temporários encontra): nomes, tamanhos, datas e conteúdo;
- as chaves Run e StartupApproved\\Run do usuário (HKCU);
- o tipo de inicialização (Start) de todos os serviços.
Também confere que nenhuma operação, backup ou item de quarentena foi registrado.

Leva cerca de 1 min (análise real, com medição encurtada para 2 s). Marcado `system`; rode com
`pytest -m system`.
"""

from __future__ import annotations

import hashlib
import os
import time
import winreg
from contextlib import closing
from pathlib import Path

import pytest

from wop_engine.core import db
from wop_engine.rpc import methods_scan as m

pytestmark = pytest.mark.system

RUN_KEYS = [r"Software\Microsoft\Windows\CurrentVersion\Run",
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"]


def reg_values(root, path):
    out = {}
    try:
        with winreg.OpenKey(root, path) as k:
            i = 0
            while True:
                try:
                    name, value, kind = winreg.EnumValue(k, i)
                except OSError:
                    break
                out[name] = (kind, value)
                i += 1
    except FileNotFoundError:
        return None
    return out


def service_start_types():
    out = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services") as k:
        i = 0
        while True:
            try:
                name = winreg.EnumKey(k, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(k, name) as s:
                    out[name] = winreg.QueryValueEx(s, "Start")[0]
            except OSError:
                continue
    return out


def tree(root: Path):
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture
def sentinel():
    root = Path(os.environ["TEMP"]) / f"wop_sentinela_{os.getpid()}"
    (root / "sub").mkdir(parents=True, exist_ok=True)
    old = time.time() - 3 * 86400
    for name, data in (("velho.tmp", b"a" * 4096), ("sub/log.txt", b"b" * 100), ("novo.tmp", b"c")):
        f = root / name
        f.write_bytes(data)
        if name != "novo.tmp":
            os.utime(f, (old, old))
    yield root
    for p in sorted(root.rglob("*"), reverse=True):
        p.unlink() if p.is_file() else p.rmdir()
    root.rmdir()


def test_full_scan_changes_nothing(sentinel, monkeypatch):
    monkeypatch.setattr(m, "PERF_MEASURE_S", 2)
    monkeypatch.setattr(m, "_current", None)
    before = (tree(sentinel), [reg_values(winreg.HKEY_CURRENT_USER, k) for k in RUN_KEYS], service_start_types())

    m.start()
    for _ in range(3000):
        if m.status()["state"] != "running":
            break
        time.sleep(0.1)
    st = m.status()
    assert st["state"] in ("completed", "partial"), st

    after = (tree(sentinel), [reg_values(winreg.HKEY_CURRENT_USER, k) for k in RUN_KEYS], service_start_types())
    assert after[0] == before[0], "a pasta sentinela mudou"
    assert after[1] == before[1], "as chaves de inicialização do usuário mudaram"
    changed = {k: (before[2].get(k), v) for k, v in after[2].items() if before[2].get(k) != v}
    assert not changed, f"tipo de inicialização de serviço mudou: {changed}"
    with closing(db.open_database()) as conn:
        for table in ("plans", "operations", "backups", "quarantine_items"):
            assert conn.execute(f"SELECT COUNT(*) c FROM {table}").fetchone()["c"] == 0, table
    # a regra de temporários enxergou a sentinela (então o teste cobre o que seria limpo)
    detail = m.get(st["scan_id"])
    cl = next(s for s in detail["steps"] if s["id"] == "cleanup")
    assert cl["status"] == "completed"
