"""Desinstalação pelo caminho oficial (Etapa 4F-1). Um aplicativo por vez, pela tela Aplicativos.

O aplicativo NUNCA desinstala em silêncio: abre o desinstalador registrado pelo próprio programa
(UninstallString), o Windows Installer (`MsiExec /X{código}`) ou o lançador que o gerencia, e você
conduz as janelas dele. Depois o app acompanha o desinstalador (e as cópias que ele abre) e relê o
Registro para dizer se o programa saiu.

Regras:
- a entrada do Registro é relida e conferida (nome, versão, fabricante, comando) antes de agir;
- apps da Microsoft Store: só pelo fluxo oficial de Configurações (botão próprio, fora do plano);
- sem desinstalador, "não permite desinstalar", comando silencioso registrado, desinstalador que
  não existe mais e o próprio Windows Optimizer Pro: recusados;
- programas instalados para todos os usuários (HKLM) rodam pelo processo de administrador (UAC);
- runtimes, drivers e itens da Microsoft/Windows: alto risco, com o nome digitado;
- pastas que sobrarem NÃO são apagadas: o resultado só avisa. Não pode ser desfeito.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any, Callable

from ..analyzers import apps as analyzer
from ..collectors import apps as col
from .base import Inspection

MAX_WAIT_S = 60 * 60          # acompanha o desinstalador por até 1 hora
POLL_S = 1.0
ERROR_CANCELLED = 1223
SELF_NAME = "windows optimizer pro"
QUIET_RE = re.compile(r"(?:^|\s)[/-](?:s|silent|verysilent|quiet|qn|q|passive|uninstall-silent)(?:\s|$)", re.I)
HIGH_CATEGORIES = {"microsoft", "windows", "runtime", "driver"}


class UacDenied(Exception):
    pass


# --------------------------------------------------------------------------- Windows (injetável nos testes)


class Shell:
    def start(self, file: str, params: str, cwd: str | None) -> Any:
        """Abre o programa com janela normal. Devolve o handle do processo (ou None se o Windows não deu um)."""
        import pywintypes
        import win32con
        from win32com.shell import shell, shellcon

        try:
            info = shell.ShellExecuteEx(fMask=shellcon.SEE_MASK_NOCLOSEPROCESS | shellcon.SEE_MASK_FLAG_NO_UI,
                                        lpVerb="open", lpFile=file, lpParameters=params, lpDirectory=cwd or "",
                                        nShow=win32con.SW_SHOWNORMAL)
        except pywintypes.error as exc:
            if exc.winerror == ERROR_CANCELLED:
                raise UacDenied() from exc
            raise RuntimeError(f"O Windows não abriu o desinstalador: {exc.strerror}") from exc
        return info.get("hProcess")

    def pid_of(self, handle: Any) -> int | None:
        import win32process

        try:
            return int(win32process.GetProcessId(handle)) if handle else None
        except Exception:
            return None

    def open_uri(self, uri: str) -> None:
        os.startfile(uri)

    def descendants(self, pid: int) -> set[int]:
        import psutil

        try:
            return {c.pid for c in psutil.Process(pid).children(recursive=True)}
        except psutil.Error:
            return set()

    def alive(self, pids: set[int]) -> set[int]:
        import psutil

        return {p for p in pids if psutil.pid_exists(p)}


# --------------------------------------------------------------------------- operação


def _launch_plan(entry: dict[str, Any], values: dict[str, Any]) -> tuple[str, str, str] | None:
    """(como, arquivo, parâmetros) ou None. como: exe | msi | uri | launcher (lançador que conduz a remoção sozinho)."""
    u = entry["uninstall"]
    cmd = (u.get("command") or "").strip()
    if not cmd:
        return None
    if u["kind"] == "msi":
        guid = col.GUID_RE.search(cmd)
        return ("msi", "msiexec.exe", f"/X{guid.group(0)}") if guid else None
    if re.match(r"^[a-z][a-z0-9+.-]*://", cmd, re.I):
        return "uri", cmd, ""
    if u["kind"] == "winget":
        return "exe", "winget.exe", cmd[len("winget"):].strip()
    exe, params = col.split_command(cmd)
    if not exe:
        return None
    return ("launcher", exe, params) if u["kind"] == "launcher" else ("exe", exe, params)


class UninstallOp:
    type = "app.uninstall"
    label = "Desinstalar pelo desinstalador oficial"
    backup_kind = "other"
    reversible = False

    def __init__(self, *, finder: Callable[[str], tuple[dict[str, Any], dict[str, Any]] | None] = col.find_registry_app,
                 shell: Any = None, sleep: Callable[[float], None] = time.sleep,
                 exists: Callable[[str], bool] = os.path.isfile, dir_exists: Callable[[str], bool] = os.path.isdir) -> None:
        self._find = finder
        self._shell = shell or Shell()
        self._sleep = sleep
        self._exists = exists
        self._dir_exists = dir_exists

    # ----------------------------------------------------------------- revisão

    def inspect(self, target: dict[str, Any]) -> Inspection:
        app_id = target.get("id")
        name = str(target.get("name") or app_id)
        if isinstance(app_id, str) and app_id.startswith("appx:"):
            return Inspection(None, "protected", False, {"name": name}, blocked_reason=(
                "Apps da Microsoft Store são removidos pelo fluxo oficial: use \"Abrir em Configurações\"."))
        found = self._find(app_id) if isinstance(app_id, str) else None
        if found is None:
            return Inspection(None, "low", False, {"name": name})  # não existe mais
        entry, values = found
        category, _evidence = analyzer.classify(entry)
        admin = entry["scope"] == "machine"
        u = entry["uninstall"]
        launch = _launch_plan(entry, values)
        display: dict[str, Any] = {
            "name": entry["name"], "path": u.get("command"), "group": "app",
            "note": " · ".join(x for x in (entry.get("publisher"), entry.get("version") and f"versão {entry['version']}",
                                          analyzer.CATEGORIES[category], u["label"]) if x),
            "reversal": "Não pode ser desfeito pelo aplicativo. Para voltar a usar, instale de novo pelo site ou loja oficial.",
        }

        def blocked(reason: str) -> Inspection:
            return Inspection(None, "protected", admin, display, blocked_reason=reason)

        if SELF_NAME in entry["name"].lower():
            return blocked("Este é o próprio Windows Optimizer Pro: desinstale-o por Configurações › Aplicativos.")
        if u["kind"] == "none" or launch is None:
            return blocked(f"{u['label']}. Use Configurações › Aplicativos ou o site do fabricante.")
        how, file, params = launch
        if how in ("exe", "launcher") and QUIET_RE.search(" " + params):
            return blocked("O comando registrado desinstala em silêncio (sem janelas); o aplicativo só abre desinstaladores visíveis.")
        if how in ("exe", "launcher") and os.path.isabs(file) and not self._exists(file):
            return blocked("O desinstalador registrado não existe mais (entrada órfã). Use Configurações › Aplicativos.")

        high = category in HIGH_CATEGORIES
        risk = "high" if high else "moderate"
        via = {"msi": "o Windows Installer", "uri": "o aplicativo que gerencia este programa",
               "launcher": "o aplicativo que gerencia este programa", "exe": "o desinstalador do fabricante"}[how]
        display["what"] = (f"Abrir {via} para remover {entry['name']}. Siga as instruções na janela dele; "
                           "você pode cancelar por lá.")
        display["effects"] = {
            "runtime": "Outros programas e jogos podem depender desta biblioteca e deixar de abrir.",
            "driver": "Um dispositivo pode parar de funcionar corretamente.",
            "microsoft": "Pode ser usado pelo Windows, pelo Office ou por outros aplicativos da Microsoft.",
            "windows": "Componente do Windows: outros recursos podem depender dele.",
        }.get(category)
        display["warning"] = ("Não pode ser desfeito pelo aplicativo. Pastas e configurações que o desinstalador deixar "
                              "para trás não são apagadas.")
        fp = {"id": app_id, "name": entry["name"], "version": entry.get("version"), "publisher": entry.get("publisher"),
              "command": u.get("command"), "how": how, "file": file, "params": params}
        return Inspection(fp, risk, admin, display, confirm_phrase=entry["name"] if high else None)

    def backup(self, target: dict[str, Any]) -> dict[str, Any]:
        found = self._find(target["id"])
        if found is None:
            raise RuntimeError("O aplicativo já não aparece como instalado.")
        entry, _values = found
        return {k: entry.get(k) for k in ("name", "version", "publisher", "registry_key", "location", "scope")} | {
            "command": entry["uninstall"].get("command")}

    # ----------------------------------------------------------------- execução

    def execute(self, target: dict[str, Any], ctx: Any) -> dict[str, Any]:
        found = self._find(target["id"])
        if found is None:
            raise RuntimeError("O aplicativo já não aparece como instalado; nada foi feito.")
        entry, values = found
        location = entry.get("location")
        launch = _launch_plan(entry, values)  # a entrada acabou de ser conferida com a revisão (fingerprint)
        if launch is None:
            raise RuntimeError("Nenhum desinstalador registrado; nada foi feito.")
        how, file, params = launch
        handed_off = {"installed": None, "note": "A remoção continua no aplicativo que gerencia este programa "
                                                 "(por exemplo, o Steam). Confira depois na tela Aplicativos."}
        if how == "uri":
            self._shell.open_uri(file)
            return handed_off
        try:
            handle = self._shell.start(file, params, os.path.dirname(file) if os.path.isabs(file) else None)
        except UacDenied:
            raise RuntimeError("Permissão negada no Windows (UAC): o desinstalador não abriu e nada foi feito.")
        if how == "launcher":  # o lançador repassa o pedido e sai na hora: não dá para acompanhar daqui
            return handed_off
        root = self._shell.pid_of(handle)
        tracked: set[int] = {root} if root else set()
        started = time.monotonic()
        gone = False
        while time.monotonic() - started < MAX_WAIT_S:
            if getattr(ctx, "cancelled", False):
                return {"installed": True if self._find(target["id"]) else False,
                        "note": "Você parou o acompanhamento; o desinstalador continua aberto se ainda estiver rodando."}
            for pid in list(tracked):
                tracked |= self._shell.descendants(pid)
            tracked = self._shell.alive(tracked)
            if self._find(target["id"]) is None:
                gone = True
                if not tracked:
                    break
            elif not tracked:
                break
            self._sleep(POLL_S)
        if not gone:
            gone = self._find(target["id"]) is None
        if not gone and time.monotonic() - started >= MAX_WAIT_S:
            return {"installed": None, "note": "O desinstalador ainda está aberto após 1 hora; confira depois na tela Aplicativos."}
        if not gone:
            raise RuntimeError("O aplicativo continua instalado: o desinstalador foi cancelado ou não concluiu. Nada mais foi feito.")
        out: dict[str, Any] = {"installed": False}
        if location and self._dir_exists(location):
            out["leftover"] = location
            out["note"] = f"A pasta {location} ainda existe. Ela não foi apagada; confira antes de remover."
        return out

    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None:
        return None

    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: Any) -> dict[str, Any]:
        raise RuntimeError("Uma desinstalação não pode ser desfeita pelo aplicativo.")


def register_all() -> None:
    from . import base

    if base.get(UninstallOp.type) is None:
        base.register(UninstallOp())
