"""Ponte JS↔Python exposta ao pywebview.

O pywebview expõe à página todo método público do objeto js_api. Por isso esta classe
tem UM único método público (`call`) e todo o resto é privado (prefixo `_`). `call`
apenas repassa para o despachante RPC, que só aceita métodos registrados e valida parâmetros.

O pywebview executa cada chamada vinda do JavaScript em uma thread própria, então
operações demoradas não travam a janela.
"""

from __future__ import annotations

import itertools
from typing import Any

from ..core.errors import INVALID_REQUEST
from ..rpc import dispatch


class Bridge:
    def __init__(self) -> None:
        self._ids = itertools.count(1)

    def call(self, method: Any, params: Any = None) -> dict[str, Any]:
        if not isinstance(method, str):
            return {"ok": False, "error": {"code": INVALID_REQUEST, "message": "Nome de método inválido."}}
        response = dispatch(
            {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": {} if params is None else params}
        )
        assert response is not None  # requisição com id sempre tem resposta
        if "error" in response:
            return {"ok": False, "error": response["error"]}
        return {"ok": True, "result": response["result"]}
