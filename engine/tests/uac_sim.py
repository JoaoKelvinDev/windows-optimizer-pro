"""UAC simulado para os testes (Etapas 4D-1 e 4D-2).

`Launcher` faz o papel de ShellExecuteEx "runas": aceita (roda worker.main numa thread marcada como
administrador) ou recusa (devolve None, como o erro 1223). `use(monkeypatch)` faz is_admin olhar essa
marca por thread, então o processo do "aplicativo" continua sem administrador.
"""

from __future__ import annotations

import threading

from wop_engine.authorization import plans
from wop_engine.executor import base, elevation, runner, worker

_local = threading.local()


def is_admin_here() -> bool:
    return getattr(_local, "admin", False)


class Launcher:
    def __init__(self, accept: bool = True, before=None):
        self.accept, self.before, self.calls = accept, before, []

    def __call__(self, kind, ref, token):
        self.calls.append((kind, ref, token))
        if not self.accept:
            return None
        out = {}

        def run():
            _local.admin = True
            if self.before:
                self.before()
            out["code"] = worker.main(kind, ref, token)

        t = threading.Thread(target=run)
        t.start()

        def wait(s):
            t.join(s)
            return not t.is_alive()

        return elevation.Process(wait, lambda: out.get("code"))


def use(monkeypatch, launcher: Launcher | None = None) -> Launcher:
    launcher = launcher or Launcher()
    monkeypatch.setattr(plans, "is_admin", is_admin_here)
    monkeypatch.setattr(base, "is_admin", is_admin_here)
    monkeypatch.setattr(worker, "_register_types", lambda: None)
    monkeypatch.setattr(runner, "launcher", launcher)
    return launcher
