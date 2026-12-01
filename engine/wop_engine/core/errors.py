"""Erros padronizados do motor, mapeados para códigos JSON-RPC 2.0."""

from __future__ import annotations

from typing import Any

# Códigos reservados pela especificação JSON-RPC 2.0
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

# Códigos do aplicativo (faixa -32000 a -32099)
PERMISSION_DENIED = -32001      # operação exige privilégio que o processo não tem
NOT_AVAILABLE = -32002          # dado/recurso não disponível nesta máquina
AUTHORIZATION_REQUIRED = -32010  # execução sem plano/token válido
TARGET_CHANGED = -32011         # alvo mudou entre análise e execução
TARGET_BLOCKED = -32012         # alvo protegido; operação proibida


class WopError(Exception):
    """Erro esperado, com mensagem segura para exibir ao usuário."""

    code: int = INTERNAL_ERROR

    def __init__(self, message: str, *, code: int | None = None, data: Any = None):
        super().__init__(message)
        if code is not None:
            self.code = code
        self.message = message
        self.data = data

    def to_dict(self) -> dict[str, Any]:
        err: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:
            err["data"] = self.data
        return err


class InvalidParams(WopError):
    code = INVALID_PARAMS


class MethodNotFound(WopError):
    code = METHOD_NOT_FOUND


class InvalidRequest(WopError):
    code = INVALID_REQUEST
