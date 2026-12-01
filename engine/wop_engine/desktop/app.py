"""Janela do aplicativo (pywebview + WebView2 do sistema).

Produção: carrega ui/dist/index.html (arquivo único, JS/CSS embutidos) via file://,
sem servidor HTTP nem porta local. Desenvolvimento (--dev): carrega o Vite em 127.0.0.1:5173.
"""

from __future__ import annotations

import sys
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


def create_window(*, dev: bool = False) -> Any:
    import webview

    url = DEV_URL if dev else ui_index().as_uri()
    log.info("Abrindo janela (%s)", "dev" if dev else "produção")
    window = webview.create_window(
        TITLE,
        url=url,
        js_api=Bridge(),
        width=1280,
        height=820,
        min_size=(960, 640),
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
