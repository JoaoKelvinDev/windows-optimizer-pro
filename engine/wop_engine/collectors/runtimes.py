"""Componentes que programas exigem para abrir (Etapa D-3). SOMENTE LEITURA, sem administrador.

Confere se as DLLs existem nas pastas do Windows e lê, no Registro, as versões do .NET e do Visual C++.
"""

from __future__ import annotations

import os
import winreg
from pathlib import Path
from typing import Any, Iterable

ARCH_DIRS = {"x64": "System32", "x86": "SysWOW64"}
NDP = r"SOFTWARE\Microsoft\NET Framework Setup\NDP"
VC14_KEYS = {"x64": r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64",
             "x86": r"SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x86"}


def windows_root() -> Path:
    return Path(os.environ.get("SystemRoot", r"C:\Windows"))


def missing_files(files: dict[str, list[str]], root: Path | None = None) -> dict[str, list[str]]:
    """Arquivos ausentes por arquitetura (lista vazia = completo)."""
    root = root or windows_root()
    return {arch: [n for n in names if not (root / ARCH_DIRS[arch] / n).is_file()] for arch, names in files.items()}


def _value(path: str, name: str) -> Any:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None  # chave ou valor ausente = componente não instalado; outros erros sobem


def vc14_version(arch: str) -> str | None:
    if _value(VC14_KEYS[arch], "Installed") != 1:
        return None
    return str(_value(VC14_KEYS[arch], "Version") or "").lstrip("v") or None


def dotnet4() -> tuple[int | None, str | None]:
    release = _value(NDP + r"\v4\Full", "Release")
    return (release if isinstance(release, int) else None), _value(NDP + r"\v4\Full", "Version")


def dotnet35_installed() -> bool:
    return _value(NDP + r"\v3.5", "Install") == 1


def _version_key(v: str) -> list[int]:
    return [int(x) if x.isdigit() else 0 for x in v.split("-")[0].split(".")]


def dotnet_desktop_versions(roots: Iterable[Path] | None = None) -> list[str]:
    """Versões do .NET Desktop Runtime, da mais nova para a mais antiga."""
    if roots is None:
        roots = [Path(p) / "dotnet" for p in {os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles"),
                                              os.environ.get("ProgramFiles(x86)")} if p]
    found = set()
    for root in roots:
        folder = root / "shared" / "Microsoft.WindowsDesktop.App"
        if folder.is_dir():
            found |= {d.name for d in folder.iterdir() if d.is_dir() and d.name[:1].isdigit()}
    return sorted(found, key=_version_key, reverse=True)
