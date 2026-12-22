"""Atualizações de driver oferecidas pelo Windows Update (Etapa D-2). SÓ CONSULTA.

Usa a busca oficial (Microsoft.Update.Session → CreateUpdateSearcher → Search), sem administrador. Nada é
baixado nem instalado: este módulo não cria o baixador nem o instalador do Windows Update (conferido em teste).
É a única consulta do aplicativo que usa a internet, e só roda quando o usuário pede.
"""

from __future__ import annotations

import re
from typing import Any

from ..core.logging_setup import get_logger

log = get_logger("collectors.driver_updates")

CRITERIA = "IsInstalled=0 and IsHidden=0 and Type='Driver'"
SUCCEEDED, SUCCEEDED_WITH_ERRORS = 2, 3
_VERSION_RE = re.compile(r"\d+(?:\.\d+){1,3}")
_NO_NETWORK = "Sem resposta da Microsoft. Verifique a conexão com a internet e tente de novo."

ERRORS = {
    0x8024402C: _NO_NETWORK, 0x80072EE2: _NO_NETWORK, 0x80072EE7: _NO_NETWORK, 0x80072EFD: _NO_NETWORK, 0x80072EFE: _NO_NETWORK,
    0x8024401C: _NO_NETWORK, 0x80240438: _NO_NETWORK,
    0x80070422: "O serviço Windows Update está desativado neste computador.",
    0x8024002E: "O acesso ao Windows Update foi bloqueado por uma política deste computador.",
    0x80240009: "O Windows Update já está ocupado com outra tarefa. Tente de novo em alguns minutos.",
    0x8024001E: "O serviço Windows Update foi interrompido durante a busca. Tente de novo.",
}


class UpdateSearchError(Exception):
    """A busca não terminou; a mensagem pode ser mostrada ao usuário."""


def version_from_title(title: str | None) -> str | None:
    """O Windows Update não informa a versão num campo próprio; ela vem no fim do título."""
    found = _VERSION_RE.findall(title or "")
    return found[-1] if found else None


def error_message(hresult: int | None) -> str:
    code = (hresult or 0) & 0xFFFFFFFF
    return ERRORS.get(code) or f"O Windows Update não concluiu a busca (código 0x{code:08X}). Tente de novo mais tarde."


def _hresult(exc: Any) -> int | None:
    args = getattr(exc, "args", ())
    info = args[2] if len(args) > 2 else None
    # erro vindo de dentro do objeto: o código útil fica no fim do excepinfo
    return (info[5] if info and len(info) > 5 and info[5] else None) or (args[0] if args else None)


def _search() -> tuple[int, list[dict[str, Any]]]:
    from win32com.client import dynamic

    result = dynamic.Dispatch("Microsoft.Update.Session").CreateUpdateSearcher().Search(CRITERIA)
    updates = result.Updates
    out = []
    for n in range(updates.Count):
        u = updates.Item(n)
        date = u.DriverVerDate
        # só valores simples; nenhum objeto COM sai desta função
        out.append({
            "title": str(u.Title or ""), "model": str(u.DriverModel or "").strip() or None, "wu_class": str(u.DriverClass or ""),
            "provider": str(u.DriverProvider or u.DriverManufacturer or "").strip() or None,
            "date": date.strftime("%Y-%m-%d") if date else None, "hardware_id": str(u.DriverHardwareID or ""),
            "size_bytes": int(u.MaxDownloadSize or 0) or None, "version": version_from_title(u.Title),
        })
    return int(result.ResultCode), out


def search_updates() -> dict[str, Any]:
    """{"updates": [...], "partial": bool}. Bloqueia de segundos a alguns minutos."""
    import pythoncom
    import pywintypes

    pythoncom.CoInitialize()
    try:
        try:
            code, updates = _search()
            message = None
        except pywintypes.com_error as exc:
            log.info("Busca de drivers no Windows Update falhou: %s", exc)
            message = error_message(_hresult(exc))
        # fora do except: os objetos COM presos no traceback já foram soltos antes de CoUninitialize
        if message:
            raise UpdateSearchError(message)
        if code not in (SUCCEEDED, SUCCEEDED_WITH_ERRORS):
            raise UpdateSearchError("O Windows Update não concluiu a busca. Tente de novo mais tarde.")
        return {"updates": updates, "partial": code == SUCCEEDED_WITH_ERRORS}
    finally:
        pythoncom.CoUninitialize()
