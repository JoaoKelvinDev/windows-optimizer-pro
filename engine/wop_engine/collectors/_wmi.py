"""Consultas WMI/CIM somente leitura via COM (pywin32).

Apenas SELECT é permitido: o helper recusa qualquer outra instrução, e nunca chama
métodos de objetos WMI (ExecMethod), que é como WMI altera o sistema.
"""

from __future__ import annotations

import re
from typing import Any

from ..core.logging_setup import get_logger

log = get_logger("collectors.wmi")

_SELECT_RE = re.compile(r"^\s*SELECT\s+[\w\s,*]+\s+FROM\s+\w+(\s+WHERE\s+.+)?$", re.IGNORECASE)

_ACCESS_DENIED = {-2147217405, -2147024891}  # WBEM_E_ACCESS_DENIED, E_ACCESSDENIED


class WmiError(Exception):
    """WMI indisponível, namespace inexistente ou acesso negado."""


def _run(namespace: str, wql: str) -> list[dict[str, Any]]:
    import win32com.client

    service = win32com.client.GetObject(f"winmgmts:{{impersonationLevel=impersonate}}!\\\\.\\{namespace}")
    # Copia só valores simples; nenhum objeto COM sai desta função.
    return [{p.Name: p.Value for p in obj.Properties_} for obj in service.ExecQuery(wql)]


def query(namespace: str, wql: str) -> list[dict[str, Any]]:
    if not _SELECT_RE.match(wql):
        raise ValueError(f"Somente consultas SELECT são permitidas: {wql!r}")
    try:
        import pythoncom
        import pywintypes
    except ImportError as exc:  # pragma: no cover - só ocorre fora do Windows
        raise WmiError("pywin32 não disponível") from exc

    pythoncom.CoInitialize()
    try:
        try:
            return _run(namespace, wql)
        except pywintypes.com_error as exc:
            hresult = exc.args[0] if exc.args else None
            log.info("WMI falhou em %s / %s: %s", namespace, wql, exc)
            if hresult in _ACCESS_DENIED:
                message = "Acesso negado (pode exigir administrador)."
            else:
                message = "Consulta WMI indisponível neste computador."
        # Lançado fora do except: o traceback (que prende objetos COM) já foi descartado
        # antes de CoUninitialize, evitando liberar COM após encerrar a sessão.
        raise WmiError(message)
    finally:
        pythoncom.CoUninitialize()
