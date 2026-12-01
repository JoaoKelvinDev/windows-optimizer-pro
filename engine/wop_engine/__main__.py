"""Ponto de entrada.

  (sem opções) abre a janela do aplicativo.
  --dev        janela carregando a interface do Vite (npm run dev), para desenvolvimento.
  --debug      habilita DevTools na janela.
  --headless   lê requisições JSON-RPC (uma por linha) do stdin e responde no stdout.
               Usado em testes e diagnóstico; não abre janela.
  --version    mostra a versão.

O worker elevado chega na Fase 4.
"""

from __future__ import annotations

import argparse
import sys
from contextlib import closing

from . import __version__
from .core import db
from .core.logging_setup import setup_logging


def run_headless() -> int:
    from .rpc import dispatch_line

    # UTF-8 explícito (o padrão do console Windows é cp1252); "-sig" descarta o BOM
    # que o PowerShell 5.1 adiciona ao redirecionar texto.
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")

    for line in sys.stdin:
        line = line.lstrip("﻿").strip()
        if not line:
            continue
        response = dispatch_line(line)
        if response is not None:
            sys.stdout.write(response + "\n")
            sys.stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wop", description="Windows Optimizer Pro — motor")
    parser.add_argument("--headless", action="store_true", help="modo JSON-RPC por stdin/stdout")
    parser.add_argument("--version", action="store_true", help="mostra a versão e sai")
    parser.add_argument("--dev", action="store_true", help="carrega a interface do Vite (desenvolvimento)")
    parser.add_argument("--debug", action="store_true", help="habilita DevTools")
    args = parser.parse_args(argv)

    if args.version:
        print(f"Windows Optimizer Pro engine {__version__}")
        return 0

    log = setup_logging()
    log.info("Motor iniciado (versão %s)", __version__)
    with closing(db.open_database()):
        pass  # garante esquema atualizado na inicialização

    if args.headless:
        return run_headless()

    from .desktop import app

    try:
        app.run(dev=args.dev, debug=args.debug)
    except app.UiNotBuilt as exc:
        log.error("%s", exc)
        print(exc, file=sys.stderr)
        return 2
    log.info("Janela encerrada")
    return 0


if __name__ == "__main__":
    sys.exit(main())
