"""Janela do aplicativo (pywebview + WebView2 do sistema).

Produção: carrega ui/dist/index.html (arquivo único, JS/CSS embutidos) via file://,
sem servidor HTTP nem porta local. Desenvolvimento (--dev): carrega o Vite em 127.0.0.1:5173.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable

from ..core.logging_setup import get_logger
from .bridge import Bridge

log = get_logger("desktop")

DEV_URL = "http://127.0.0.1:5173"
TITLE = "Windows Optimizer Pro"


class UiNotBuilt(RuntimeError):
    pass


def ui_index() -> Path:
    if getattr(sys, "frozen", False):  # executável PyInstaller (Fase 6)
        index = Path(getattr(sys, "_MEIPASS")) / "ui" / "index.html"
    else:  # engine/wop_engine/desktop/app.py → raiz do projeto
        index = Path(__file__).resolve().parents[3] / "ui" / "dist" / "index.html"
    if not index.is_file():
        raise UiNotBuilt(f"Interface não encontrada em {index}. Rode 'npm run build' na pasta ui.")
    return index


MIN_SIZE = (640, 480)
IDEAL_SIZE = (1280, 820)
EDGE_MARGIN = 24  # folga até as bordas da área útil


def work_area() -> tuple[int, int] | None:
    """Área útil da tela principal (sem a barra de tarefas), em pixels lógicos como os do pywebview."""
    rect = wintypes.RECT()
    try:
        if not ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
            return None
        scale = ctypes.windll.user32.GetDpiForSystem() / 96 or 1  # 1 quando o Windows já entrega em pixels lógicos
    except (AttributeError, OSError):
        return None
    return int((rect.right - rect.left) / scale), int((rect.bottom - rect.top) / scale)


def window_sizes(area: tuple[int, int] | None) -> tuple[tuple[int, int], tuple[int, int]]:
    """(tamanho inicial, tamanho mínimo): a janela nunca abre maior que a tela, senão o rodapé fica atrás da barra."""
    if not area or min(area) <= 0:
        return IDEAL_SIZE, MIN_SIZE
    minimum = (min(MIN_SIZE[0], area[0]), min(MIN_SIZE[1], area[1]))
    size = tuple(max(m, min(i, a - EDGE_MARGIN)) for i, a, m in zip(IDEAL_SIZE, area, minimum))
    return size, minimum  # type: ignore[return-value]


def create_window(*, dev: bool = False) -> Any:
    import webview

    url = DEV_URL if dev else ui_index().as_uri()
    log.info("Abrindo janela (%s)", "dev" if dev else "produção")
    (width, height), min_size = window_sizes(work_area())
    window = webview.create_window(
        TITLE,
        url=url,
        js_api=Bridge(),
        width=width,
        height=height,
        min_size=min_size,
        background_color="#0B0D12",
        text_select=True,
    )
    _forward_visibility(window)
    return window


def visibility_script(state: str) -> str:
    if state not in ("hidden", "visible"):
        raise ValueError(state)
    return f"window.dispatchEvent(new CustomEvent('wop:visibility', {{ detail: '{state}' }}))"


def _forward_visibility(window: Any) -> None:
    """Avisa a página quando a janela é minimizada/restaurada, para pausar a coleta
    em tempo real (o WebView2 nem sempre altera document.visibilityState)."""

    def send(state: str) -> None:
        log.info("Janela %s: coleta em tempo real %s", "minimizada" if state == "hidden" else "restaurada",
                 "pausada" if state == "hidden" else "retomada")
        try:
            window.evaluate_js(visibility_script(state))
        except Exception as exc:  # janela fechando: nada a fazer
            log.debug("Falha ao avisar visibilidade: %s", exc)

    window.events.minimized += lambda: send("hidden")
    window.events.restored += lambda: send("visible")
    window.events.maximized += lambda: send("visible")


def run(*, dev: bool = False, debug: bool = False,
        on_start: Callable[..., None] | None = None) -> None:
    import webview

    window = create_window(dev=dev)
    webview.start(
        on_start,
        (window,) if on_start else None,
        gui="edgechromium",
        debug=debug,          # DevTools só com --debug
        private_mode=True,    # nada de cookies/cache persistentes do WebView
    )
