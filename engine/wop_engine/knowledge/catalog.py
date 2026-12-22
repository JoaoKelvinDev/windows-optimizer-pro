"""Carregamento das bases curadas (somente leitura)."""

from __future__ import annotations

import fnmatch
import json
import os
from functools import lru_cache
from importlib import resources
from typing import Any


@lru_cache(maxsize=None)
def protected_processes() -> dict[str, Any]:
    raw = resources.files("wop_engine.knowledge").joinpath("protected_processes.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    # nomes de arquivo no Windows não diferenciam maiúsculas
    data["critical"] = {k.lower(): v for k, v in data["critical"].items()}
    return data


@lru_cache(maxsize=None)
def startup_known() -> dict[str, Any]:
    raw = resources.files("wop_engine.knowledge").joinpath("startup_known.json").read_text(encoding="utf-8")
    return json.loads(raw)


def normalize_path(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.expandvars(path)))


def expected_path_matches(name: str, exe: str | None) -> bool | None:
    """True/False se o caminho bate com o esperado para um nome crítico; None se o nome não é crítico."""
    entry = protected_processes()["critical"].get(name.lower())
    if entry is None:
        return None
    if not exe:
        return False
    target = normalize_path(exe)
    return any(fnmatch.fnmatch(target, normalize_path(p)) for p in entry["paths"])


def windows_dir() -> str:
    return normalize_path(os.environ.get("SystemRoot", r"C:\Windows"))


@lru_cache(maxsize=None)
def windows_services() -> dict[str, dict[str, Any]]:
    raw = resources.files("wop_engine.knowledge").joinpath("windows_services.json").read_text(encoding="utf-8")
    return {k.lower(): v for k, v in json.loads(raw)["services"].items()}


def hardware_vendor(*names: str | None) -> str | None:
    """Primeiro nome (fabricante/assinante) que corresponde a um fabricante de hardware conhecido."""
    vendors = startup_known()["hardware_vendors"]
    for n in names:
        low = (n or "").lower()
        for v in vendors:
            if low.startswith(v) or f" {v}" in f" {low}":
                return n
    return None


@lru_cache(maxsize=None)
def drivers() -> dict[str, Any]:
    """Códigos de problema, efeitos por tipo de dispositivo e páginas oficiais (Etapa D-1)."""
    raw = resources.files("wop_engine.knowledge").joinpath("drivers.json").read_text(encoding="utf-8")
    return json.loads(raw)


@lru_cache(maxsize=None)
def runtimes() -> dict[str, Any]:
    """Componentes que programas exigem para abrir e páginas oficiais (Etapa D-3)."""
    raw = resources.files("wop_engine.knowledge").joinpath("runtimes.json").read_text(encoding="utf-8")
    return json.loads(raw)


@lru_cache(maxsize=None)
def cleanup_rules() -> dict[str, Any]:
    """Regras de limpeza (Etapa 3B): caminhos exatos, critério, risco e recomendação."""
    raw = resources.files("wop_engine.knowledge").joinpath("cleanup_rules.json").read_text(encoding="utf-8")
    return json.loads(raw)
