"""Ponto de entrada.

  (sem opções) abre a janela do aplicativo.
  --dev        janela carregando a interface do Vite (npm run dev), para desenvolvimento.
  --debug      habilita DevTools na janela.
  --headless   lê requisições JSON-RPC (uma por linha) do stdin e responde no stdout.
               Usado em testes e diagnóstico; não abre janela.
  --version    mostra a versão.
  --self-check <arquivo> [--window]
               autoteste sem alterar nada (Etapa 6A): confere que o pacote tem tudo e que os métodos de
               leitura respondem; grava o resultado em JSON. Código de saída 0 = tudo certo. Com --window,
               também abre a janela real, espera a interface e a fecha.
  --data-dir <pasta>
               usa outra pasta de dados (testes); o padrão é %LOCALAPPDATA%\\WindowsOptimizerPro.
  --elevated-worker plan|revert|qrestore_item|qrestore_group <id> <código> [--data-dir <pasta>]
               processo elevado (UAC) aberto pelo próprio aplicativo para executar os itens de
               administrador de um plano já autorizado (ou uma reversão). Ver executor/elevation.py.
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


def _apply_retention(conn, log) -> None:
    """Retenção do histórico (5C): só registros do app que não podem mais ser desfeitos. Falha não impede abrir."""
    try:
        from .core import settings
        from .journal import history

        days = settings.get_all(conn)["history.retention_days"]
        if days:
            out = history.prune(conn, days)
            if out["plans"]:
                log.info("Retenção do histórico (%s dias): %s plano(s), %s operação(ões) removidos", days, out["plans"], out["operations"])
    except Exception as exc:  # noqa: BLE001
        log.warning("Retenção do histórico não aplicada: %s", exc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wop", description="Windows Optimizer Pro — motor")
    parser.add_argument("--headless", action="store_true", help="modo JSON-RPC por stdin/stdout")
    parser.add_argument("--version", action="store_true", help="mostra a versão e sai")
    parser.add_argument("--dev", action="store_true", help="carrega a interface do Vite (desenvolvimento)")
    parser.add_argument("--debug", action="store_true", help="habilita DevTools")
    parser.add_argument("--self-check", metavar="ARQUIVO", help="autoteste; grava o resultado em JSON")
    parser.add_argument("--window", action="store_true", help="com --self-check: testa também a janela real")
    parser.add_argument("--elevated-worker", nargs=3, metavar=("TIPO", "ID", "CODIGO"), help=argparse.SUPPRESS)
    parser.add_argument("--data-dir", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.data_dir:  # o processo elevado não herda o ambiente: recebe a mesma pasta de dados do aplicativo
        import os

        os.environ["WOP_DATA_DIR"] = args.data_dir

    if args.elevated_worker:
        kind, ref, token = args.elevated_worker
        from .executor import elevation

        if kind not in elevation.KINDS or not ref.isdigit():
            return 2
        setup_logging()
        from .executor import worker

        return worker.main(kind, int(ref), token)

    if args.version:
        print(f"Windows Optimizer Pro engine {__version__}")
        return 0

    if args.self_check:
        setup_logging()
        from . import selfcheck

        return selfcheck.run(args.self_check, window=args.window)

    log = setup_logging()
    log.info("Motor iniciado (versão %s)", __version__)
    with closing(db.open_database()) as conn:  # garante esquema atualizado na inicialização
        _apply_retention(conn, log)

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
