"""Registro explícito de métodos expostos à interface.

Cada método declara seus parâmetros (nome → tipo, obrigatório). Parâmetros desconhecidos,
ausentes ou com tipo errado são rejeitados antes de a função ser chamada.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from ..core.errors import InvalidParams

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")


@dataclass(frozen=True)
class Param:
    type: type | tuple[type, ...]
    required: bool = True


@dataclass(frozen=True)
class MethodSpec:
    name: str
    func: Callable[..., Any]
    params: dict[str, Param] = field(default_factory=dict)
    description: str = ""


_REGISTRY: dict[str, MethodSpec] = {}


def method(name: str, params: dict[str, Param] | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorador que registra uma função como método RPC."""
    if not _NAME_RE.match(name):
        raise ValueError(f"Nome de método inválido: {name!r} (use 'modulo.acao').")

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        if name in _REGISTRY:
            raise ValueError(f"Método já registrado: {name}")
        _REGISTRY[name] = MethodSpec(name, func, dict(params or {}), (func.__doc__ or "").strip())
        return func

    return decorator


def get(name: str) -> MethodSpec | None:
    return _REGISTRY.get(name)


def registered_methods() -> list[str]:
    return sorted(_REGISTRY)


def validate_params(spec: MethodSpec, params: Any) -> dict[str, Any]:
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise InvalidParams("Os parâmetros devem ser um objeto com nomes (não uma lista).")

    unknown = set(params) - set(spec.params)
    if unknown:
        raise InvalidParams(f"Parâmetros desconhecidos: {', '.join(sorted(unknown))}")

    for pname, pspec in spec.params.items():
        if pname not in params:
            if pspec.required:
                raise InvalidParams(f"Parâmetro obrigatório ausente: {pname}")
            continue
        value = params[pname]
        # bool é subclasse de int em Python; não aceitar True onde se espera número.
        expected = pspec.type if isinstance(pspec.type, tuple) else (pspec.type,)
        if isinstance(value, bool) and bool not in expected:
            raise InvalidParams(f"Tipo inválido para {pname}")
        if not isinstance(value, expected):
            raise InvalidParams(f"Tipo inválido para {pname}")
    return params
