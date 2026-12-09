"""PDF a partir do relatório HTML (Etapa 5B), impresso pelo Microsoft Edge do sistema em modo sem janela.

- Nada é instalado: usa o msedge.exe que já existe (caminho padrão ou App Paths no Registro).
- O HTML e o perfil do Edge ficam numa pasta temporária própria, apagada no fim. O perfil é isolado:
  não toca no Edge do usuário (favoritos, sessões, extensões).
- O PDF só é copiado para o destino escolhido depois de conferido (cabeçalho %PDF). Se algo falhar, nada é gravado.
- Página A4 retrato, definida no CSS de impressão do próprio relatório.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

TIMEOUT_S = 60
_CREATE_NO_WINDOW = 0x08000000


class PdfError(RuntimeError):
    """Falha ao gerar o PDF (mensagem pronta para o usuário)."""


def _registry_edge() -> str | None:
    try:
        import winreg
    except ImportError:  # pragma: no cover - só Windows
        return None
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
                value, _ = winreg.QueryValueEx(k, "")
                if value:
                    return str(value)
        except OSError:
            continue
    return None


def find_edge() -> str | None:
    """Caminho do msedge.exe ou None."""
    candidates = [os.path.join(os.environ.get(var, ""), "Microsoft", "Edge", "Application", "msedge.exe")
                  for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA") if os.environ.get(var)]
    reg = _registry_edge()
    if reg:
        candidates.append(reg.strip('"'))
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _run(args: list[str], timeout: float) -> int:
    proc = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_CREATE_NO_WINDOW, check=False)
    return proc.returncode


Runner = Callable[[list[str], float], int]
runner: Runner = _run
edge_locator: Callable[[], str | None] = find_edge


def edge_args(edge: str, profile: Path, html_path: Path, pdf_path: Path) -> list[str]:
    return [edge, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            "--disable-sync", "--no-pdf-header-footer", f"--user-data-dir={profile}", f"--print-to-pdf={pdf_path}",
            html_path.as_uri()]


def _cleanup(folder: Path) -> None:
    # o Edge pode demorar um instante para soltar o perfil
    for _ in range(10):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.2)


def html_to_pdf(content: str, dest: str) -> int:
    """Gera o PDF de `content` e grava em `dest`. Retorna o tamanho em bytes. Levanta PdfError."""
    edge = edge_locator()
    if not edge:
        raise PdfError("O Microsoft Edge não foi encontrado neste computador; ele é usado para gerar o PDF. "
                       "Salve o relatório em HTML e, se quiser, imprima-o como PDF pelo navegador.")
    work = Path(tempfile.mkdtemp(prefix="wop_pdf_"))
    try:
        html_path, pdf_path = work / "relatorio.html", work / "relatorio.pdf"
        html_path.write_text(content, encoding="utf-8")
        try:
            runner(edge_args(edge, work / "perfil", html_path, pdf_path), TIMEOUT_S)
        except subprocess.TimeoutExpired as exc:
            raise PdfError(f"O Edge não terminou de gerar o PDF em {TIMEOUT_S} s. Nada foi salvo.") from exc
        except OSError as exc:
            raise PdfError(f"Não foi possível abrir o Edge para gerar o PDF ({exc.strerror or exc}). Nada foi salvo.") from exc
        if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            raise PdfError("O Edge não gerou o PDF. Nada foi salvo; tente salvar em HTML.")
        with open(pdf_path, "rb") as fh:
            if fh.read(5) != b"%PDF-":
                raise PdfError("O arquivo gerado pelo Edge não é um PDF válido. Nada foi salvo.")
        shutil.copyfile(pdf_path, dest)
        return os.path.getsize(dest)
    finally:
        _cleanup(work)
