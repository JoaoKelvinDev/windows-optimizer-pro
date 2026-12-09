"""Relatório de análise (Etapa 3D) e comparação de análises (Etapa 5B): consulta e exportação em HTML ou PDF.

A exportação grava UM arquivo (.html ou .pdf) no local que o usuário escolher na janela padrão do Windows.
O PDF é gerado numa pasta temporária própria (apagada no fim) e só é copiado depois de conferido.
Fora isso, nenhum arquivo é criado ou alterado; sem escolha, nada é gravado.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Callable

from ..analyzers import compare as cmp
from ..core.errors import InvalidParams
from ..core.logging_setup import get_logger
from ..reports import html as report_html
from ..reports import pdf as report_pdf
from .registry import Param, method

log = get_logger("rpc.report")


FORMATS = {"html": ("Relatório HTML (*.html)", (".html", ".htm")), "pdf": ("Documento PDF (*.pdf)", (".pdf",))}


def _default_dialog(filename: str) -> str | None:
    """Janela 'Salvar como' do Windows (via pywebview). O tipo vem da extensão do nome sugerido. None se cancelada."""
    import webview

    kind = "pdf" if filename.lower().endswith(".pdf") else "html"
    if not webview.windows:
        raise InvalidParams("A exportação só está disponível pelo aplicativo.")
    result = webview.windows[0].create_file_dialog(
        webview.FileDialog.SAVE, directory=os.path.join(os.path.expanduser("~"), "Documents"), save_filename=filename,
        file_types=(FORMATS[kind][0],))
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


def _stamp(iso: str | None) -> str:
    return (iso or "")[:19].replace(":", "-").replace("T", "_") or datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def _check_format(fmt: str) -> None:
    if fmt not in FORMATS:
        raise InvalidParams("Formato inválido: use html ou pdf.")


def _save(content: str, base_name: str, fmt: str) -> dict[str, Any]:
    _check_format(fmt)
    path = save_dialog(f"{base_name}.{fmt}")
    if not path:
        return {"saved": None, "cancelled": True}
    if not path.lower().endswith(FORMATS[fmt][1]):
        path += f".{fmt}"
    if fmt == "pdf":
        try:
            size = report_pdf.html_to_pdf(content, path)
        except report_pdf.PdfError as exc:
            log.warning("PDF não gerado: %s", exc)
            raise InvalidParams(str(exc)) from exc
    else:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        size = len(content.encode("utf-8"))
    log.info("Relatório exportado para %s", path)
    return {"saved": path, "cancelled": False, "bytes": size, "format": fmt}


@method("report.export_html", params={"scan_id": Param(int)})
def export_html(scan_id: int) -> dict[str, Any]:
    """Pede ao usuário onde salvar e grava o relatório em HTML. Cancelar não grava nada."""
    return export(scan_id, "html")


@method("report.export", params={"scan_id": Param(int), "format": Param(str)})
def export(scan_id: int, format: str) -> dict[str, Any]:  # noqa: A002 - nome do parâmetro na API
    """Relatório de uma análise em HTML ou PDF (A4), no local escolhido pelo usuário. Cancelar não grava nada."""
    _check_format(format)
    detail = _detail(scan_id)
    return _save(report_html.render(detail), f"Relatorio_analise_{_stamp(detail.get('started_at'))}", format)


def _comparison(scan_a: int, scan_b: int) -> dict[str, Any]:
    try:
        return cmp.compare(_detail(scan_a), _detail(scan_b))
    except cmp.NotComparable as exc:
        raise InvalidParams(str(exc)) from exc


@method("report.compare", params={"scan_a": Param(int), "scan_b": Param(int)})
def compare(scan_a: int, scan_b: int) -> dict[str, Any]:
    """Compara duas análises completas com índice de saúde (a mais antiga é o "antes"). Somente leitura."""
    return _comparison(scan_a, scan_b)


@method("report.export_comparison", params={"scan_a": Param(int), "scan_b": Param(int), "format": Param(str)})
def export_comparison(scan_a: int, scan_b: int, format: str) -> dict[str, Any]:  # noqa: A002
    """Comparação em HTML ou PDF, no local escolhido pelo usuário."""
    _check_format(format)
    c = _comparison(scan_a, scan_b)
    return _save(report_html.render_comparison(c),
                 f"Comparacao_{_stamp(c['before']['started_at'])}_x_{_stamp(c['after']['started_at'])}", format)
