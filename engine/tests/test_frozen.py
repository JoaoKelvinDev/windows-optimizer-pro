"""Executável empacotado (Etapa 6A). Marcador `frozen`: rode depois de packaging\\build.ps1 com
`pytest -m frozen`. Abre a janela real do executável por alguns segundos (autoteste com --window)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.frozen

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "packaging" / "dist" / "WindowsOptimizerPro"
EXE = APP / "WindowsOptimizerPro.exe"


@pytest.fixture(scope="module", autouse=True)
def built():
    if not EXE.is_file():
        pytest.skip("executável não gerado (rode packaging\\build.ps1)")


def _version() -> str:
    text = (ROOT / "engine" / "wop_engine" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([^"]+)"', text).group(1)


def test_executable_self_check_with_window(tmp_path):
    out = tmp_path / "out.json"
    data = tmp_path / "data"
    proc = subprocess.run([str(EXE), "--self-check", str(out), "--window", "--data-dir", str(data)], timeout=240)
    assert out.is_file(), f"sem resultado (código {proc.returncode})"
    result = json.loads(out.read_text(encoding="utf-8"))
    failed = [(c["name"], c["detail"]) for c in result["checks"] if not c["ok"]]
    assert proc.returncode == 0 and result["ok"], failed
    assert result["frozen"] is True and result["version"] == _version()
    assert Path(result["executable"]).resolve() == EXE.resolve()
    checks = {c["name"]: c for c in result["checks"]}
    # o processo elevado das operações aprovadas é o próprio executável (ARCHITECTURE 3.2)
    assert Path(checks["elevation_command"]["detail"]["exe"]).resolve() == EXE.resolve()
    assert checks["database"]["detail"]["data_dir"] == str(data)
    win = checks["window"]["detail"]
    assert win["h1"] == "Dashboard" and win["nav"] == 13 and win["ping"] and win["title"] == "Windows Optimizer Pro"
    # nada foi gravado na pasta de dados real: só na pasta indicada
    assert any(data.glob("*.db"))


def test_executable_has_version_resource_and_icon():
    import win32api

    info = win32api.GetFileVersionInfo(str(EXE), "\\")
    ms, ls = info["FileVersionMS"], info["FileVersionLS"]
    numbers = (ms >> 16, ms & 0xFFFF, ls >> 16)
    assert ".".join(map(str, numbers)) == _version()
    lang, page = win32api.GetFileVersionInfo(str(EXE), "\\VarFileInfo\\Translation")[0]
    base = f"\\StringFileInfo\\{lang:04x}{page:04x}\\"
    assert win32api.GetFileVersionInfo(str(EXE), base + "ProductName") == "Windows Optimizer Pro"
    assert win32api.GetFileVersionInfo(str(EXE), base + "OriginalFilename") == "WindowsOptimizerPro.exe"
    import win32gui

    large, small = win32gui.ExtractIconEx(str(EXE), 0)
    try:
        assert large and small, "executável sem ícone"
    finally:
        for h in large + small:
            win32gui.DestroyIcon(h)


def test_package_contains_data_files():
    internal = APP / "_internal"
    assert (internal / "ui" / "index.html").is_file()
    src_migrations = sorted(p.name for p in (ROOT / "engine" / "wop_engine" / "core" / "migrations").glob("*.sql"))
    pkg_migrations = sorted(p.name for p in (internal / "wop_engine" / "core" / "migrations").glob("*.sql"))
    assert pkg_migrations == src_migrations
    src_kb = sorted(p.name for p in (ROOT / "engine" / "wop_engine" / "knowledge").glob("*.json"))
    assert sorted(p.name for p in (internal / "wop_engine" / "knowledge").glob("*.json")) == src_kb
    # nenhum teste, cache ou ferramenta de desenvolvimento entrou no pacote
    assert not list(internal.rglob("test_*.py")) and not (internal / "pytest").exists()
    assert not (internal / "PyInstaller").exists()


def test_elevated_worker_mode_refuses_without_admin(tmp_path):
    """O modo de processo elevado existe no executável e não faz nada sem privilégio de administrador.
    (Elevado e com código inválido ele sai com 4: conferido à mão na 6A; depende da configuração do UAC.)"""
    import secrets

    data = tmp_path / "data"
    proc = subprocess.run([str(EXE), "--elevated-worker", "plan", "999999", secrets.token_hex(32), "--data-dir", str(data)],
                          timeout=60)
    assert proc.returncode == 3  # EXIT_NOT_ELEVATED
    log = (data / "logs" / "engine.log").read_text(encoding="utf-8")
    assert "sem privilégio de administrador; nada foi feito" in log
