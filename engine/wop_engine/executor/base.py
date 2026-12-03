"""Contrato dos tipos de operação (Etapa 4A) e registro dos tipos disponíveis.

Cada tipo de operação (ex.: mover arquivo para a quarentena, desativar item de inicialização)
implementa `Operation`:

- `inspect(target)`: LÊ o estado atual do alvo e devolve uma `Inspection` com a fingerprint, o risco,
  se exige administrador, se está bloqueado e o texto da revisão final. Não altera nada. É usada na
  1ª confirmação (para congelar a fingerprint) e de novo imediatamente antes de executar.
- `backup(target)`: devolve o estado original a ser gravado ANTES da alteração.
- `execute(target, ctx)`: faz a alteração e devolve o estado depois. A chave opcional "bytes" (espaço
  medido) é separada pelo executor e não faz parte do estado.
- `current_state(target)` + `revert(target, original, ctx)`: reversão (opcional), só quando o estado
  atual ainda é o que a operação deixou.

O registro começa VAZIO: cada subetapa (4B limpeza, 4C inicialização…) registra os seus tipos.
Sem tipo registrado, nenhum plano pode ser criado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

RISKS = ("low", "moderate", "high")


@dataclass
class Inspection:
    fingerprint: dict[str, Any] | None   # None: o alvo não existe mais / não pôde ser identificado
    risk: str                            # low | moderate | high | unknown | protected
    requires_admin: bool
    display: dict[str, Any] = field(default_factory=dict)  # nome, caminho, tamanho, o que acontecerá, efeitos, reversão
    blocked_reason: str | None = None    # preenchido → não pode entrar em plano
    confirm_phrase: str | None = None    # alto risco: texto a digitar na 2ª confirmação


class OperationContext(Protocol):
    operation_id: int
    plan_id: int

    @property
    def cancelled(self) -> bool: ...


class Operation(Protocol):
    type: str
    label: str
    backup_kind: str       # registry | service | power | file | scheduled_task | other
    reversible: bool

    def inspect(self, target: dict[str, Any]) -> Inspection: ...
    def backup(self, target: dict[str, Any]) -> dict[str, Any]: ...
    def execute(self, target: dict[str, Any], ctx: OperationContext) -> dict[str, Any]: ...
    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None: ...
    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: OperationContext) -> dict[str, Any]: ...


_TYPES: dict[str, Operation] = {}


def register(op: Operation) -> Operation:
    if op.type in _TYPES:
        raise ValueError(f"Tipo de operação já registrado: {op.type}")
    _TYPES[op.type] = op
    return op


def unregister(type_: str) -> None:
    _TYPES.pop(type_, None)


def get(type_: str) -> Operation | None:
    return _TYPES.get(type_)


def registered() -> list[str]:
    return sorted(_TYPES)


def is_admin() -> bool:
    """O processo atual tem privilégio de administrador (token elevado)?"""
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False
