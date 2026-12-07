"""Operações em serviços do Windows (Etapa 4D-1). Sempre exigem administrador (processo elevado, UAC).

- `service.set_start_type`: Automático, Automático (atraso), Manual ou Desativado. Desativar um serviço em
  execução também o para agora (dito na revisão).
- `service.stop`: recusado se há serviços EM EXECUÇÃO que dependem dele (pará-lo pararia outros sem
  autorização específica — spec 5.3 / 18).
- `service.start`: recusado se alguma dependência está parada (o Windows iniciaria outros serviços).

Só entram em plano: opcionais, de terceiros e desconhecidos cujo arquivo não existe mais. Essenciais e
importantes continuam bloqueados; desconhecidos exigem investigação; serviços por usuário (instâncias de
um modelo) não são alterados. Backup: tipo de inicialização e estado; a reversão restaura os dois e é
bloqueada se o serviço foi mudado depois por outra fonte.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from ..analyzers import services as analyzer
from ..collectors import services as col
from ..collectors.signatures import shared_verifier, version_info
from .base import Inspection

KINDS = ("auto", "auto_delayed", "manual", "disabled")
WAIT_S = 30.0
PENDING = {"start_pending", "stop_pending", "continue_pending", "pause_pending"}


# --------------------------------------------------------------------------- Gerenciador de Serviços (SCM)


class Scm:
    """Alterações reais pelo Gerenciador de Serviços do Windows (exige administrador)."""

    START = {"auto": 2, "auto_delayed": 2, "manual": 3, "disabled": 4}

    def _open(self, name: str, access: int) -> tuple[Any, Any]:
        import win32service as ws

        scm = ws.OpenSCManager(None, None, ws.SC_MANAGER_CONNECT)
        try:
            return scm, ws.OpenService(scm, name, access)
        except Exception:
            ws.CloseServiceHandle(scm)
            raise

    def _close(self, scm: Any, h: Any) -> None:
        import win32service as ws

        ws.CloseServiceHandle(h)
        ws.CloseServiceHandle(scm)

    def set_start(self, name: str, kind: str) -> None:
        import win32service as ws

        scm, h = self._open(name, ws.SERVICE_CHANGE_CONFIG | ws.SERVICE_QUERY_CONFIG)
        try:
            ws.ChangeServiceConfig(h, ws.SERVICE_NO_CHANGE, self.START[kind], ws.SERVICE_NO_CHANGE,
                                   None, None, 0, None, None, None, None)
            if kind in ("auto", "auto_delayed"):
                ws.ChangeServiceConfig2(h, ws.SERVICE_CONFIG_DELAYED_AUTO_START_INFO, kind == "auto_delayed")
        finally:
            self._close(scm, h)

    def _wait(self, h: Any, want: int) -> None:
        import win32service as ws

        deadline = time.monotonic() + WAIT_S
        while time.monotonic() < deadline:
            if ws.QueryServiceStatus(h)[1] == want:
                return
            time.sleep(0.25)
        raise RuntimeError(f"O serviço não respondeu em {int(WAIT_S)} s.")

    def stop(self, name: str) -> None:
        import win32service as ws

        scm, h = self._open(name, ws.SERVICE_STOP | ws.SERVICE_QUERY_STATUS)
        try:
            ws.ControlService(h, ws.SERVICE_CONTROL_STOP)
            self._wait(h, ws.SERVICE_STOPPED)
        finally:
            self._close(scm, h)

    def start(self, name: str) -> None:
        import win32service as ws

        scm, h = self._open(name, ws.SERVICE_START | ws.SERVICE_QUERY_STATUS)
        try:
            ws.StartService(h, None)
            self._wait(h, ws.SERVICE_RUNNING)
        finally:
            self._close(scm, h)


# --------------------------------------------------------------------------- regras


def _allowed(a: dict[str, Any]) -> str | None:
    """None se o serviço pode entrar em plano; senão o motivo."""
    known = analyzer.kb_entry(a)
    if known and known["class"] in ("essential", "important"):
        # Defesa extra: um serviço que a base conhece como essencial/importante (ex.: Microsoft Defender)
        # nunca é alterado, mesmo que a assinatura não tenha sido confirmada e a classificação caia em
        # "de terceiros" ou "desconhecido".
        return f"{known['role']} Serviço protegido: não é alterado pelo aplicativo."
    if a.get("provisional"):
        return "A assinatura digital do arquivo ainda está em verificação. Tente de novo em instantes."
    if a.get("per_user"):
        return "Serviço por usuário: o Windows o recria a partir do modelo a cada logon. Não é alterado pelo aplicativo."
    if a.get("config_denied"):
        return "O Windows não permitiu ler a configuração deste serviço."
    cls = a["class"]
    if cls in ("optional", "third_party"):
        return None
    if cls == "unknown" and "missing_file" in a.get("flags", []):
        return None
    if cls == "essential":
        return "Essencial do Windows: não pode ser modificado."
    if cls == "important":
        return "Importante para o Windows: sem uma justificativa técnica específica, não é modificado pelo aplicativo."
    return "Sem informações suficientes: investigue antes de qualquer alteração."


def _risk(a: dict[str, Any], lowering: bool) -> str:
    """Risco da ação. lowering = deixa o serviço menos ativo (parar, manual, desativar)."""
    if a["class"] == "unknown":  # só chega aqui se o arquivo não existe (órfão)
        return "low"
    if not lowering:
        return "low"
    if a["class"] == "third_party" and "hardware" in a.get("flags", []):
        return "high"
    return "moderate"


# --------------------------------------------------------------------------- operação


class ServiceOp:
    backup_kind = "service"
    reversible = True

    LABELS = {"set_start_type": "Mudar o tipo de inicialização do serviço", "stop": "Parar o serviço", "start": "Iniciar o serviço"}

    def __init__(self, action: str, *, finder: Callable[[str], tuple[dict[str, Any] | None, dict[str, str]]] = col.find_service,
                 scm: Any = None, analyze: Callable[[dict[str, Any], dict[str, str]], dict[str, Any]] | None = None) -> None:
        if action not in self.LABELS:
            raise ValueError(action)
        self.action = action
        self.type = f"service.{action}"
        self.label = self.LABELS[action]
        self._find = finder
        self._scm = scm or Scm()
        self._analyze = analyze or self._default_analyze

    @staticmethod
    def _default_analyze(svc: dict[str, Any], states: dict[str, str]) -> dict[str, Any]:
        file = svc["file"] if svc.get("file_exists") else None
        return analyzer.analyze(svc, shared_verifier().get_now(file), version_info(file), None, states)

    def _load(self, target: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str]]:
        name = target.get("name")
        if not isinstance(name, str) or not name or len(name) > 256:
            return None, {}
        return self._find(name)

    @staticmethod
    def _running_dependents(svc: dict[str, Any], states: dict[str, str]) -> list[str]:
        return sorted(d for d in svc["dependents"] if states.get(d.lower()) in ("running", "start_pending", "continue_pending"))

    @staticmethod
    def _stopped_dependencies(svc: dict[str, Any], states: dict[str, str]) -> list[str]:
        out = []
        for d in svc["dependencies"]:
            if d["kind"] == "group":
                out.append(f"grupo {d['name']}")
            elif states.get(d["name"].lower()) != "running":
                out.append(d["name"])
        return sorted(out)

    def inspect(self, target: dict[str, Any]) -> Inspection:
        svc, states = self._load(target)
        if svc is None:
            return Inspection(None, "low", True, {"name": str(target.get("name"))})
        a = self._analyze(svc, states)
        label = col.START_LABELS.get(svc["start_type"] or "", "não disponível")
        running_deps = self._running_dependents(svc, states)
        display: dict[str, Any] = {
            "name": svc["display_name"], "path": svc["name"], "group": "service",
            "effects": a.get("recommendation"),
            "note": f"{a.get('class_label')} · hoje: {svc['state_label']}, inicialização {label}"
                    + (f" · {len(svc['dependents'])} serviço(s) dependem dele" if svc["dependents"] else ""),
            "reversal": (f"O tipo de inicialização ({label}) e o estado ({svc['state_label']}) de agora ficam registrados; "
                         "dá para restaurar na tela Serviços."),
            "current": f"{svc['state_label']} · {label}",
        }
        why = _allowed(a)
        if why:
            return Inspection(None, "protected", True, display, blocked_reason=why)
        if svc["state"] in PENDING:
            return Inspection(None, "moderate", True, display, blocked_reason="O serviço está mudando de estado agora. Tente de novo em instantes.")
        if svc["start_type"] not in KINDS + ("auto_delayed",):
            return Inspection(None, "protected", True, display, blocked_reason="Tipo de inicialização não alterável pelo aplicativo.")

        lowering = False
        if self.action == "set_start_type":
            kind = target.get("start_type")
            if kind not in KINDS:
                return Inspection(None, "protected", True, display, blocked_reason="Tipo de inicialização inválido.")
            if kind == svc["start_type"]:
                return Inspection(None, "low", True, display, blocked_reason=f"Já está como {col.START_LABELS[kind]}.")
            will_stop = kind == "disabled" and svc["state"] == "running"
            if will_stop and running_deps:
                return Inspection(None, "high", True, display, blocked_reason=(
                    "Desativar pararia o serviço agora, e estes serviços em execução dependem dele: " + ", ".join(running_deps) + "."))
            lowering = KINDS.index(kind) > KINDS.index(svc["start_type"])
            display["what"] = (f"Mudar a inicialização de {label} para {col.START_LABELS[kind]}."
                               + (" O serviço está em execução e será PARADO agora." if will_stop else ""))
            if kind == "disabled":
                display["what"] += " Desativado, ele não inicia nem quando um programa ou o Windows precisar dele."
        elif self.action == "stop":
            if svc["state"] != "running":
                return Inspection(None, "low", True, display, blocked_reason="O serviço não está em execução.")
            if running_deps:
                return Inspection(None, "high", True, display, blocked_reason=(
                    "Estes serviços em execução dependem dele e também parariam: " + ", ".join(running_deps) + "."))
            lowering = True
            display["what"] = (f"Parar o serviço agora. A inicialização continua {label}: ele pode voltar a iniciar "
                               "no próximo reinício ou quando um programa precisar dele.")
        else:  # start
            if svc["state"] != "stopped":
                return Inspection(None, "low", True, display, blocked_reason="O serviço não está parado.")
            if svc["start_type"] == "disabled":
                return Inspection(None, "low", True, display, blocked_reason="O serviço está desativado: mude o tipo de inicialização antes.")
            stopped = self._stopped_dependencies(svc, states)
            if stopped:
                return Inspection(None, "moderate", True, display, blocked_reason=(
                    "Depende de serviços parados, que o Windows iniciaria junto sem sua autorização: " + ", ".join(stopped) + "."))
            display["what"] = "Iniciar o serviço agora. O tipo de inicialização não muda."
        risk = _risk(a, lowering)
        fp = {"name": svc["name"], "binpath": svc.get("binpath"), "start_type": svc["start_type"], "state": svc["state"],
              "running_dependents": running_deps, "stopped_dependencies": self._stopped_dependencies(svc, states)}
        return Inspection(fp, risk, True, display, confirm_phrase=svc["display_name"] if risk == "high" else None)

    def backup(self, target: dict[str, Any]) -> dict[str, Any]:
        svc, _ = self._load(target)
        if svc is None:
            raise RuntimeError("O serviço não existe mais.")
        return {"start_type": svc["start_type"], "state": svc["state"]}

    def execute(self, target: dict[str, Any], ctx: Any) -> dict[str, Any]:
        name = target["name"]
        svc, _ = self._load(target)
        if svc is None:
            raise RuntimeError("O serviço não existe mais.")
        if self.action == "set_start_type":
            self._scm.set_start(name, target["start_type"])
            if target["start_type"] == "disabled" and svc["state"] == "running":
                self._scm.stop(name)
        elif self.action == "stop":
            self._scm.stop(name)
        else:
            self._scm.start(name)
        after = self.current_state(target)
        if after is None:
            raise RuntimeError("O serviço sumiu durante a alteração.")
        expected_state = {"stop": "stopped", "start": "running"}.get(self.action)
        if self.action == "set_start_type":
            if after["start_type"] != target["start_type"]:
                raise RuntimeError("O Windows não confirmou o novo tipo de inicialização.")
            if target["start_type"] == "disabled":
                expected_state = "stopped"
        if expected_state and after["state"] != expected_state:
            raise RuntimeError(f"O Windows não confirmou o estado esperado ({expected_state}).")
        return after

    def current_state(self, target: dict[str, Any]) -> dict[str, Any] | None:
        svc, _ = self._load(target)
        return None if svc is None else {"start_type": svc["start_type"], "state": svc["state"]}

    def revert(self, target: dict[str, Any], original: dict[str, Any], ctx: Any) -> dict[str, Any]:
        name = target["name"]
        now = self.current_state(target)
        if now is None:
            raise RuntimeError("O serviço não existe mais.")
        if original.get("start_type") in KINDS and now["start_type"] != original["start_type"]:
            self._scm.set_start(name, original["start_type"])
        if original.get("state") == "running" and now["state"] == "stopped":
            self._scm.start(name)
        elif original.get("state") == "stopped" and now["state"] == "running":
            self._scm.stop(name)
        return self.current_state(target) or {}


def register_all() -> None:
    from . import base

    for action in ("set_start_type", "stop", "start"):
        op = ServiceOp(action)
        if base.get(op.type) is None:
            base.register(op)
