"""Ponto de entrada do executável empacotado (PyInstaller não roda `python -m`)."""

import sys

from wop_engine.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
