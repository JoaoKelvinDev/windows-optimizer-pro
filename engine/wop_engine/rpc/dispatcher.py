"""Despacho de requisições JSON-RPC 2.0.

Erros esperados (WopError) voltam com mensagem para o usuário. Erros inesperados são
registrados no log com traceback, e a resposta traz apenas uma mensagem genérica.
"""

from __future__ import annotations

import json
from typing import Any

from ..core import errors
from ..core.logging_setup import get_logger
from . import registry

log = get_logger("rpc")


def _error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def dispatch(request: Any) -> dict[str, Any] | None:
    """Processa uma requisição já decodificada. Retorna None para notificações."""
    if not isinstance(request, dict):
        return _error(None, errors.INVALID_REQUEST, "Requisição deve ser um objeto JSON.")

    req_id = request.get("id")
    is_notification = "id" not in request

    if request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        return _error(req_id, errors.INVALID_REQUEST, "Requisição JSON-RPC 2.0 inválida.")
    if isinstance(req_id, bool) or (req_id is not None and not isinstance(req_id, (str, int))):
        return _error(None, errors.INVALID_REQUEST, "id deve ser texto ou número.")

    name = request["method"]
    spec = registry.get(name)
    try:
        if spec is None:
            raise errors.MethodNotFound(f"Método não encontrado: {name}")
        params = registry.validate_params(spec, request.get("params"))
        result = spec.func(**params)
    except errors.WopError as exc:
        log.warning("RPC %s falhou: [%s] %s", name, exc.code, exc.message)
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": req_id, "error": exc.to_dict()}
    except Exception:
        log.exception("Erro interno ao executar %s", name)
        if is_notification:
            return None
        return _error(req_id, errors.INTERNAL_ERROR, "Erro interno do motor. Detalhes no log local.")

    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def dispatch_line(line: str) -> str | None:
    """Processa uma linha JSON (modo --headless). Retorna a resposta serializada ou None."""
    try:
        request = json.loads(line)
    except json.JSONDecodeError:
        return json.dumps(_error(None, errors.PARSE_ERROR, "JSON inválido."), ensure_ascii=False)
    response = dispatch(request)
    return None if response is None else json.dumps(response, ensure_ascii=False)
