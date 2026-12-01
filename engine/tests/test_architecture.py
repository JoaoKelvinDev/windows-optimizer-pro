"""Garante a separação entre leitura e escrita (ARCHITECTURE.md, seção 6).

Os pacotes de leitura não podem importar executor nem journal, direta ou indiretamente
por import relativo. A verificação é estática (AST), então pega imports em qualquer função.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PKG_ROOT = Path(__file__).resolve().parents[1] / "wop_engine"
READ_ONLY_PACKAGES = ["collectors", "knowledge", "analyzers", "recommender", "ai"]
FORBIDDEN = {"executor", "journal"}


def imported_modules(py_file: Path) -> set[str]:
    """Nomes absolutos (wop_engine.x.y) importados por um arquivo."""
    tree = ast.parse(py_file.read_text(encoding="utf-8-sig"))
    rel_parts = py_file.relative_to(PKG_ROOT.parent).with_suffix("").parts
    package_parts = list(rel_parts[:-1])  # pacote do arquivo
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package_parts[: len(package_parts) - node.level + 1]
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module or ""
            found.add(mod)
            found.update(f"{mod}.{alias.name}" for alias in node.names)
    return found


def violations(package: str) -> list[str]:
    bad = []
    for py in (PKG_ROOT / package).rglob("*.py"):
        for mod in imported_modules(py):
            parts = mod.split(".")
            if parts[0] == "wop_engine" and len(parts) > 1 and parts[1] in FORBIDDEN:
                bad.append(f"{py.relative_to(PKG_ROOT)} importa {mod}")
    return bad


@pytest.mark.parametrize("package", READ_ONLY_PACKAGES)
def test_read_only_packages_do_not_import_write_side(package):
    assert violations(package) == []


def test_checker_detects_violation(tmp_path, monkeypatch):
    """O próprio verificador precisa detectar um import proibido (relativo e absoluto)."""
    fake_root = tmp_path / "wop_engine"
    (fake_root / "collectors").mkdir(parents=True)
    (fake_root / "collectors" / "x.py").write_text(
        "def f():\n    from ..executor import cleanup\n"
        "import wop_engine.journal.backup\nfrom .ok import y\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(globals(), "PKG_ROOT", fake_root)
    found = " | ".join(violations("collectors"))
    assert "wop_engine.executor" in found        # relativo, dentro de função
    assert "wop_engine.journal.backup" in found  # absoluto
    assert "ok" not in found                     # import permitido não é acusado
