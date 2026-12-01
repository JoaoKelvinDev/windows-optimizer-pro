"""Formato padrão de cada dado coletado.

Todo valor exibido vem com a fonte. Quando não há dado, o valor é None e há um motivo,
para que a interface mostre "não disponível" sem inventar nada (spec 3.1).
"""

from __future__ import annotations

from typing import Any

# Textos que fabricantes deixam no firmware quando não preenchem o campo.
OEM_PLACEHOLDERS = {
    "to be filled by o.e.m.",
    "to be filled by oem",
    "default string",
    "system product name",
    "system manufacturer",
    "not applicable",
    "not specified",
    "none",
    "o.e.m.",
    "oem",
    "base board product name",
    "type1productconfigid",
    "",
}


def ok(value: Any, source: str) -> dict[str, Any]:
    return {"value": value, "source": source}


def na(reason: str, source: str | None = None) -> dict[str, Any]:
    return {"value": None, "source": source, "reason": reason}


def text(value: Any, source: str) -> dict[str, Any]:
    """Texto vindo do firmware/WMI: vazio ou genérico vira 'não disponível'."""
    if value is None:
        return na("Não informado pelo sistema.", source)
    s = str(value).strip()
    if s.lower() in OEM_PLACEHOLDERS:
        return na("Fabricante não preencheu esta informação.", source)
    return ok(s, source)


def to_int(value: Any) -> int | None:
    """WMI devolve uint64 como texto via COM; normaliza para int."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def number(value: Any, source: str, *, positive: bool = True) -> dict[str, Any]:
    n = to_int(value)
    if n is None:
        return na("Não informado pelo sistema.", source)
    if positive and n <= 0:
        return na("Valor informado é inválido (zero ou negativo).", source)
    return ok(n, source)
