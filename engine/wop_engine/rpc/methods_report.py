"""Relatório de análise (Etapa 3D): consulta e exportação em HTML.

A exportação grava UM arquivo .html no local que o usuário escolher na janela padrão do Windows.
Nenhum outro arquivo é criado ou alterado; sem escolha, nada é gravado.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Callable

from ..core.errors import InvalidParams
from ..core.logging_setup import get_logger
from ..reports import html as report_html
from .registry import Param, method

log = get_logger("rpc.report")


def _default_dialog(filename: str) -> str | None:
    """Janela 'Salvar como' do Windows (via pywebview). None se cancelada ou sem janela."""
    import webview

    if not webview.windows:
        raise InvalidParams("A exportação só está disponível pelo aplicativo.")
    result = webview.windows[0].create_file_dialog(
        webview.FileDialog.SAVE, directory=os.path.join(os.path.expanduser("~"), "Documents"), save_filename=filename,
        file_types=("Relatório HTML (*.html)",))
    if not result:
        return None
    return result if isinstance(result, str) else result[0]


save_dialog: Callable[[str], str | None] = _default_dialog


def _detail(scan_id: int) -> dict[str, Any]:
    from .methods_scan import get

    return get(scan_id)


@method("report.get", params={"scan_id": Param(int)})
def get(scan_id: int) -> dict[str, Any]:
    """Relatório de uma análise completa: computador, índice de saúde, recomendações, achados e etapas."""
    return _detail(scan_id)


@method("report.export_html", params={"scan_id": Param(int)})
def export_html(scan_id: int) -> dict[str, Any]:
    """Pede ao usuário onde salvar e grava o relatório em HTML. Cancelar não grava nada."""
    detail = _detail(scan_id)
    when = (detail.get("started_at") or "")[:19].replace(":", "-").replace("T", "_") or datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = save_dialog(f"Relatorio_analise_{when}.html")
    if not path:
        return {"saved": None, "cancelled": True}
    if not path.lower().endswith((".html", ".htm")):
        path += ".html"
    content = report_html.render(detail)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
    log.info("Relatório exportado para %s", path)
    return {"saved": path, "cancelled": False, "bytes": len(content.encode("utf-8"))}
