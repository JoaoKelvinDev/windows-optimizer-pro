"""Desativar e reativar itens da inicialização (Etapa 4C). Nada é apagado.

- Registro (Run) e Pasta de Inicialização: grava o estado no Explorer\\StartupApproved, o mesmo valor
  binário do Gerenciador de Tarefas (1º byte 0x02 = ativado; 0x03 + FILETIME = desativado). A entrada
  em Run e o atalho ficam intactos.
- Apps da Microsoft Store: valor State da tarefa de inicialização em AppModel\\SystemAppData
  (1 = desativado pelo usuário, 2 = ativado), como em Configurações › Aplicativos › Inicialização.
- Tarefas agendadas: liga/desliga a tarefa pelo Agendador (Enabled), sem excluí-la. Só tarefas da
  própria conta, sem privilégios elevados.

Itens da máquina inteira (HKLM, pasta de Inicialização comum, tarefas de grupo ou de outras contas) exigem
administrador e rodam no processo elevado (UAC, Etapa 4D-2). Essenciais, de segurança, drivers, RunOnce e
política nunca entram em plano (decisão do analisador da Etapa 2D); tarefas em \\Microsoft nem são listadas.
Backup: o valor bruto anterior (ou "ausente"); a reversão restaura exatamente esse valor e é
bloqueada se o item foi alterado depois por outro programa.
"""

from __future__ import annotations

import struct
import time
import winreg
from typing import Any, Callable

from ..analyzers import startup as analyzer
from ..collectors import startup as col
from ..collectors.signatures import shared_verifier, version_info
from .base import Inspection

ROOTS = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
# Únicos lugares em que estas operações escrevem (os testes trocam por HKCU\Software\WOPTest).
ALLOWED_PREFIXES = (col.APPROVED + "\\", col.APPMODEL_STATE + "\\")
APPX_DISABLED, APPX_ENABLED = 1, 2


# --------------------------------------------------------------------------- valores brutos


def _filetime_now() -> int:
    return int((time.time() + 11644473600) * 10_000_000)


def approved_bytes(enable: bool) -> bytes:
    """Valor do StartupApproved como o Gerenciador de Tarefas grava."""
    if enable:
        return bytes([0x02]) + bytes(11)
    return bytes([0x03, 0, 0, 0]) + struct.pack("<Q", _filetime_now())


def read_raw(key: dict[str, Any]) -> dict[str, Any] | None:
    """{"type", "hex"} do valor, ou None se o valor não existe."""
    try:
        with winreg.OpenKey(ROOTS[key["root"]], key["path"], 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            value, typ = winreg.QueryValueEx(k, key["name"])
    except FileNotFoundError:
        return None
    if typ == winreg.REG_BINARY:
        return {"type": typ, "hex": bytes(value).hex()}
    if typ == winreg.REG_DWORD:
        return {"type": typ, "value": int(value)}
    return {"type": typ, "value": value}


def write_raw(key: dict[str, Any], raw: dict[str, Any] | None) -> None:
    """Grava o valor bruto; None apaga o valor (volta ao padrão do Windows). Nunca apaga chaves."""
    access = winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
    if raw is None:
        try:
            with winreg.OpenKey(ROOTS[key["root"]], key["path"], 0, access) as k:
                winreg.DeleteValue(k, key["name"])
        except FileNotFoundError:
            pass
        return
    with winreg.CreateKeyEx(ROOTS[key["root"]], key["path"], 0, access) as k:
        if raw["type"] == winreg.REG_BINARY:
            winreg.SetValueEx(k, key["name"], 0, winreg.REG_BINARY, bytes.fromhex(raw["hex"]))
        else:
            winreg.SetValueEx(k, key["name"], 0, raw["type"], raw["value"])


# --------------------------------------------------------------------------- tarefas agendadas


def _with_task(path: str, fn: Callable[[Any], Any]) -> Any:
    import pythoncom
    import win32com.client

    def run() -> Any:
        svc = win32com.client.Dispatch("Schedule.Service")
        svc.Connect()
        parent, _, name = path.rpartition("\\")
        return fn(svc.GetFolder(parent or "\\").GetTask(name))

    pythoncom.CoInitialize()
    try:
        return run()
    finally:
        pythoncom.CoUninitialize()


def task_enabled(path: str) -> bool | None:
    try:
        return bool(_with_task(path, lambda t: t.Enabled))
    except Exception:
        return None


def set_task_enabled(path: str, enabled: bool) -> None:
    def setter(t: Any) -> None:
        t.Enabled = enabled

    _with_task(path, setter)


# --------------------------------------------------------------------------- operação


class StartupStateOp:
    """startup.disable / startup.enable para um item (target {"id": id da tela Inicialização})."""

    backup_kind = "registry"
    reversible = True

    def __init__(self, enable: bool, *, finder: Callable[[str], dict[str, Any] | None] = col.find_item,
                 allowed_prefixes: tuple[str, ...] = ALLOWED_PREFIXES,
                 task_get: Callable[[str], bool | None] = task_enabled,
                 task_set: Callable[[str, bool], None] = set_task_enabled,
                 analyze: Callable[[dict[str, Any]], dict[str, Any]] | None = None) -> None:
        self.enable = enable
        self.type = "startup.enable" if enable else "startup.disable"
        self.label = "Reativar na inicialização" if enable else "Desativar da inicialização"
        self._find, self._prefixes, self._task_get, self._task_set = finder, allowed_prefixes, task_get, task_set
        self._analyze = analyze or self._default_analyze

    @staticmethod
    def _default_analyze(item: dict[str, Any]) -> dict[str, Any]:
        exe = item.get("exe") if item.get("exe_exists") else None
        # Espera a assinatura: nenhuma decisão de segurança com a assinatura "em verificação".
        return analyzer.analyze(item, shared_verifier().get_now(exe), version_info(exe), None)

    # ------------------------------------------------------------------ onde fica o estado

    def _key(self, item: dict[str, Any]) -> dict[str, Any] | None:
        key = item.get("approved_key")
        if item["source"] == "task" or not isinstance(key, dict):
            return None
        if key.get("root") not in ROOTS or not any(key["path"].startswith(p) for p in self._prefixes):
            raise ValueError("Local de estado fora do permitido.")
        return key

    def _raw(self, item: dict[str, Any]) -> Any:
        if item["source"] == "task":
            return {"enabled": self._task_get(item["task_path"])}
        key = self._key(item)
        return None if key is None else read_raw(key)

    # ------------------------------------------------------------------ contrato

    def inspect(self, target: dict[str, Any]) -> Inspection:
        item = self._find(target.get("id")) if isinstance(target.get("id"), str) else None
        if item is None:
            return Inspection(None, "low", False, {"name": str(target.get("id"))})
        a = self._analyze(item)
        state = item["status"]["state"]
        display = {
            "name": item["name"], "path": item.get("origin"), "group": item["source"],
            "what": (f"Reativar: {item['name']} volta a abrir com o Windows." if self.enable else
                     f"Desativar: {item['name']} deixa de abrir com o Windows. A entrada não é apagada."),
            "effects": a.get("recommendation"),
            "note": " · ".join(x for x in (a.get("category_label"), a.get("publisher"), item.get("command")) if x),
            "reversal": analyzer.REVERSAL.get(item["source"]),
            "current": item["status"]["label"],
        }
        if not a["change"]["allowed"]:
            return Inspection(None, "protected", False, display, blocked_reason=a["change"]["reason"])
        if item["source"] not in analyzer.REVERSAL or (item["source"] != "task" and not item.get("approved_key")):
            return Inspection(None, "protected", False, display, blocked_reason="Este tipo de item não pode ser alterado pelo aplicativo.")
        want_from = "disabled" if self.enable else "enabled"
        if state != want_from:
            reason = ("Já está ativado." if state == "enabled" else "Já está desativado." if state == "disabled"
                      else f"Estado atual ({item['status']['label']}) não pode ser alterado pelo aplicativo.")
            return Inspection(None, "low", False, display, blocked_reason=reason)
        if self.enable:
            risk = "moderate" if a["category"] == "unknown" else "low"
        else:
            risk = a["risk"] if a["risk"] in ("low", "moderate", "high") else "moderate"
        admin = item.get("scope") == "machine"
        if admin:
            display["note"] = " · ".join(x for x in ("Vale para todos os usuários deste computador", display["note"]) if x)
        try:
            raw = self._raw(item)
        except ValueError as exc:
            return Inspection(None, "protected", admin, display, blocked_reason=str(exc))
        fp = {"id": item["id"], "command": item.get("command"), "exe": item.get("exe"), "state": state, "raw": raw}
        return Inspection(fp, risk, admin, display, confirm_phrase=item["name"] if risk == "high" else None)

    def backup(self, target: dict[str, Any]) -> dict[str, Any]:
        item = self._find(target["id"])
        if item is None:
            raise RuntimeError("O item sumiu antes do backup.")
        return {"raw": self._raw(item), "state": item["status"]["state"]}

    def execute(self, target: dict[str, Any], ctx: Any) -> dict[str, Any]:
        item = self._find(target["id"])
        if item is None:
            raise RuntimeError("O item sumiu antes da alteração.")
        if item["source"] == "task":
            self._task_set(item["task_path"], self.enable)
        else:
            key = self._key(item)
            if key is None:
                raise RuntimeError("Local de estado desconhecido.")
            if key.get("kind") == "appx":
                write_raw(key, {"type": winreg.REG_DWORD, "value": APPX_ENABLED if self.enable else APPX_DISABLED})
            else:
                write_raw(key, {"type": winreg.REG_BINARY, "hex": approved_bytes(self.enable).hex()})
        after = self.current_state(target)
        if after is None or after["state"] != ("enabled" if self.enable else "disabled"):
            raise RuntimeError("O Windows não confirmou a mudança de estado.")
        return after

    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None:
        item = self._find(target["id"])
        if item is None:
            return None
        return {"state": item["status"]["state"], "raw": self._raw(item)}

    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: Any) -> dict[str, Any]:
        item = self._find(target["id"])
        if item is None:
            raise RuntimeError("O item não existe mais.")
        if item["source"] == "task":
            self._task_set(item["task_path"], bool(original["raw"]["enabled"]))
        else:
            write_raw(self._key(item), original["raw"])  # type: ignore[arg-type]
        return self.current_state(target) or {}


def register_all() -> None:
    from . import base

    for op in (StartupStateOp(False), StartupStateOp(True)):
        if base.get(op.type) is None:
            base.register(op)
