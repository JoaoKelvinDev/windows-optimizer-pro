"""Leitura do Registro do Windows. Somente leitura: abre chaves com KEY_READ."""

from __future__ import annotations

import winreg
from typing import Any, Iterator

HKLM = winreg.HKEY_LOCAL_MACHINE
HKCU = winreg.HKEY_CURRENT_USER

_ROOT_NAMES = {HKLM: "HKLM", HKCU: "HKCU"}


def describe(root: int, path: str) -> str:
    return f"Registro {_ROOT_NAMES.get(root, '?')}\\{path}"


def read_value(root: int, path: str, name: str) -> Any:
    """Retorna o valor ou None se a chave/valor não existir ou o acesso for negado."""
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            value, _type = winreg.QueryValueEx(key, name)
            return value
    except OSError:
        return None


def read_values(root: int, path: str) -> dict[str, Any] | None:
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            out = {}
            i = 0
            while True:
                try:
                    name, value, _type = winreg.EnumValue(key, i)
                except OSError:
                    break
                out[name] = value
                i += 1
            return out
    except OSError:
        return None


def subkeys(root: int, path: str) -> Iterator[str]:
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            i = 0
            while True:
                try:
                    yield winreg.EnumKey(key, i)
                except OSError:
                    return
                i += 1
    except OSError:
        return
