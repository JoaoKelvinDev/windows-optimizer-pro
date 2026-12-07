"""Fechar e encerrar processos (Etapa 4E). Um processo por vez, pela tela Processos.

- `process.close`: pede para o programa fechar, como clicar no X da janela (WM_CLOSE nas janelas
  visíveis dele), e espera até 10 s. Se ele não fechar (por exemplo, perguntando se quer salvar), o
  item termina como "falhou" e nada é forçado.
- `process.terminate`: encerra à força (TerminateProcess). Dados não salvos podem se perder: dito na
  revisão, e é sempre uma confirmação separada.

O PID sozinho não identifica um processo (o Windows reaproveita números): a revisão congela PID +
horário de início + executável, e tudo é conferido de novo imediatamente antes de agir. Essenciais,
protegidos, componentes do Windows, desconhecidos, o próprio aplicativo e processos que hospedam
serviços nunca entram em plano (regra do analisador da Etapa 2B). Processos de outra conta ou do
sistema exigem administrador (processo elevado, UAC). Não há como desfazer: o registro guarda o
caminho e a linha de comando para abrir o programa de novo.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from ..analyzers import processes as analyzer
from ..collectors import processes as col
from ..collectors.signatures import shared_verifier, version_info
from ..knowledge import catalog
from .base import Inspection

CLOSE_WAIT_S = 10.0
TERMINATE_WAIT_S = 5.0
WM_CLOSE = 0x0010


# --------------------------------------------------------------------------- Windows (injetável nos testes)


class Win:
    def window_handles(self, pid: int) -> list[int]:
        import win32gui
        import win32process

        out: list[int] = []

        def cb(hwnd: int, _: Any) -> bool:
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindow(hwnd, 4) == 0:  # GW_OWNER: só janelas principais
                if win32process.GetWindowThreadProcessId(hwnd)[1] == pid:
                    out.append(hwnd)
            return True

        win32gui.EnumWindows(cb, None)
        return out

    def post_close(self, hwnd: int) -> None:
        import win32gui

        win32gui.PostMessage(hwnd, WM_CLOSE, 0, 0)

    def alive(self, pid: int, create_time: float) -> bool:
        import psutil

        try:
            p = psutil.Process(pid)
            return abs(p.create_time() - create_time) < 0.01 and p.is_running()
        except psutil.Error:
            return False

    def terminate(self, pid: int, create_time: float) -> None:
        import psutil

        p = psutil.Process(pid)
        if abs(p.create_time() - create_time) >= 0.01:
            raise RuntimeError("O PID agora pertence a outro processo; nada foi feito.")
        p.terminate()

    def launch_info(self, pid: int) -> dict[str, Any]:
        import psutil

        out: dict[str, Any] = {"cmdline": None, "cwd": None}
        try:
            p = psutil.Process(pid)
            out["cmdline"] = p.cmdline() or None
            out["cwd"] = p.cwd() or None
        except psutil.Error:
            pass
        return out


# --------------------------------------------------------------------------- operação


def _same(a: float | None, b: Any) -> bool:
    return isinstance(b, (int, float)) and a is not None and abs(a - float(b)) < 0.01


class ProcessOp:
    backup_kind = "other"
    reversible = False
    LABELS = {"close": "Fechar o programa", "terminate": "Encerrar o processo à força"}

    def __init__(self, action: str, *, finder: Callable[[int], dict[str, Any] | None] = col.find_process,
                 win: Any = None, analyze: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        if action not in self.LABELS:
            raise ValueError(action)
        self.action = action
        self.type = f"process.{action}"
        self.label = self.LABELS[action]
        self._find = finder
        self._win = win or Win()
        self._analyze = analyze or self._default_analyze
        self._sleep = sleep

    @staticmethod
    def _default_analyze(proc: dict[str, Any]) -> dict[str, Any]:
        import psutil

        # espera a assinatura: nenhuma decisão de segurança com ela "em verificação"
        sig = shared_verifier().get_now(proc["exe"])
        return analyzer.classify(proc, sig, version_info(proc["exe"]), total_memory=psutil.virtual_memory().total,
                                 self_pids=analyzer.self_pids())

    def _load(self, target: dict[str, Any]) -> dict[str, Any] | None:
        pid = target.get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 4:
            return None
        proc = self._find(pid)
        if proc is None or not _same(proc.get("create_time"), target.get("create_time")):
            return None  # terminou, ou o PID foi reaproveitado por outro processo
        return proc

    def inspect(self, target: dict[str, Any]) -> Inspection:
        proc = self._load(target)
        name = str(target.get("name") or f"PID {target.get('pid')}")
        if proc is None:
            return Inspection(None, "low", False, {"name": name})
        a = self._analyze(proc)
        admin = proc["owner"]["category"] != "current_user"
        display: dict[str, Any] = {
            "name": proc["name"], "path": proc["exe"], "group": "process",
            "note": " · ".join(x for x in (a.get("category_label"), a.get("company"), f"PID {proc['pid']}",
                                          proc["owner"].get("label")) if x),
            "effects": a.get("description") or a.get("related_app"),
            "reversal": "Não pode ser desfeito. O caminho e a linha de comando ficam registrados para você abrir o programa de novo.",
        }
        if not a["termination"]["allowed"]:
            return Inspection(None, "protected", admin, display, blocked_reason=a["termination"]["reason"])
        if target.get("exe") != proc["exe"]:
            return Inspection(None, "protected", admin, display, blocked_reason="O executável não confere com o da revisão.")
        hardware = catalog.hardware_vendor(a.get("company"), (a.get("signature") or {}).get("signer"))
        if self.action == "close":
            if not proc["has_window"]:
                return Inspection(None, "low", admin, display, blocked_reason=(
                    "Não tem janela aberta para fechar normalmente. Se precisar, use Encerrar à força."))
            risk = "moderate" if hardware else "low"
            display["what"] = (f"Pedir para {proc['name']} fechar, como clicar no X da janela, e esperar até {int(CLOSE_WAIT_S)} s. "
                               "Se o programa perguntar algo (por exemplo, salvar), responda na janela dele.")
        else:
            risk = "high" if hardware else "moderate"
            display["what"] = f"Encerrar {proc['name']} imediatamente (sem perguntar ao programa)."
            display["warning"] = ("Encerrar à força não pode ser desfeito: dados não salvos neste programa podem ser perdidos "
                                  "e ele não tem chance de fechar arquivos corretamente.")
        fp = {"pid": proc["pid"], "create_time": proc["create_time"], "exe": proc["exe"], "name": proc["name"]}
        return Inspection(fp, risk, admin, display, confirm_phrase=proc["name"] if risk == "high" else None)

    def backup(self, target: dict[str, Any]) -> dict[str, Any]:
        proc = self._load(target)
        if proc is None:
            raise RuntimeError("O processo já não está em execução.")
        return {"name": proc["name"], "exe": proc["exe"], **self._win.launch_info(proc["pid"])}

    def _wait_gone(self, pid: int, ctime: float, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if not self._win.alive(pid, ctime):
                return True
            self._sleep(0.2)
        return not self._win.alive(pid, ctime)

    def execute(self, target: dict[str, Any], ctx: Any) -> dict[str, Any]:
        pid, ctime = target["pid"], float(target["create_time"])
        if not self._win.alive(pid, ctime):
            raise RuntimeError("O processo já não está em execução.")
        if self.action == "close":
            handles = self._win.window_handles(pid)
            if not handles:
                raise RuntimeError("O programa não tem mais janela aberta; nada foi feito.")
            for h in handles:
                self._win.post_close(h)
            if not self._wait_gone(pid, ctime, CLOSE_WAIT_S):
                raise RuntimeError(f"O programa não fechou em {int(CLOSE_WAIT_S)} s (pode estar perguntando algo na janela dele). "
                                   "Nada foi forçado; se precisar, use Encerrar à força.")
        else:
            self._win.terminate(pid, ctime)
            if not self._wait_gone(pid, ctime, TERMINATE_WAIT_S):
                raise RuntimeError("O Windows não confirmou o encerramento.")
        return {"running": False}

    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None:
        return None

    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: Any) -> dict[str, Any]:
        raise RuntimeError("Um processo encerrado não pode ser restaurado.")


def register_all() -> None:
    from . import base

    for action in ("close", "terminate"):
        op = ProcessOp(action)
        if base.get(op.type) is None:
            base.register(op)
