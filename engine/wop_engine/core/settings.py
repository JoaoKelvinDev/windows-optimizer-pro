"""Configurações do aplicativo (tabela settings).

Só chaves declaradas aqui existem; valores são validados contra a lista permitida.
Isto grava apenas no banco do próprio aplicativo, nunca no sistema.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .errors import InvalidParams


@dataclass(frozen=True)
class SettingSpec:
    default: Any
    allowed: tuple[Any, ...]
    description: str


SPECS: dict[str, SettingSpec] = {
    "dashboard.refresh_seconds": SettingSpec(
        default=2, allowed=(1, 2, 5, 10), description="Intervalo de atualização do dashboard (segundos)"
    ),
    # Etapa 5C
    "performance.default_seconds": SettingSpec(
        default=120, allowed=(30, 60, 120, 300), description="Duração padrão da medição de desempenho (segundos)"
    ),
    "scan.include_storage": SettingSpec(
        default=False, allowed=(False, True), description="Incluir o armazenamento na análise completa por padrão"
    ),
    "history.retention_days": SettingSpec(
        default=0, allowed=(0, 30, 90, 180, 365),
        description="Por quantos dias guardar registros que não podem mais ser desfeitos (0 = sempre)"
    ),
}


def _valid(spec: SettingSpec, value: Any) -> bool:
    """Tipo exato (True não vale como 1, nem 1 como True) e valor na lista permitida."""
    return type(value) is type(spec.default) and value in spec.allowed


def get_all(conn: sqlite3.Connection) -> dict[str, Any]:
    stored = {r["key"]: r["value_json"] for r in conn.execute("SELECT key, value_json FROM settings")}
    out = {}
    for key, spec in SPECS.items():
        value = spec.default
        if key in stored:
            try:
                candidate = json.loads(stored[key])
                if _valid(spec, candidate):
                    value = candidate  # valor antigo inválido volta ao padrão
            except json.JSONDecodeError:
                pass
        out[key] = value
    return out


def set_value(conn: sqlite3.Connection, key: str, value: Any) -> dict[str, Any]:
    spec = SPECS.get(key)
    if spec is None:
        raise InvalidParams(f"Configuração desconhecida: {key}")
    if not _valid(spec, value):
        raise InvalidParams(f"Valor não permitido para {key}. Permitidos: {list(spec.allowed)}")
    conn.execute(
        "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (key, json.dumps(value), datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    return get_all(conn)
