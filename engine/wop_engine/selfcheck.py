"""Autoteste do aplicativo empacotado (`--self-check <arquivo>`, Etapa 6A).

O executável não tem console: um erro de empacotamento (arquivo de dados ou módulo que o PyInstaller não
levou) não aparece em lugar nenhum. Este autoteste confere, sem abrir janela e SEM ALTERAR NADA NO SISTEMA,
que tudo o que o aplicativo precisa está no pacote e responde, e grava o resultado em JSON.

Só usa métodos de leitura. O banco usado é o da pasta de dados (`--data-dir` nos testes).
Com `--window`, também abre a janela real (o mesmo código da abertura normal), espera a interface mostrar a
tela inicial, chama o motor pela ponte JavaScript e fecha a janela.
"""

from __future__ import annotations

import importlib
import json
import sys
import time
import traceback
from importlib import resources
from typing import Any, Callable

from . import __version__

# Módulos carregados só em tempo de execução (o PyInstaller pode não enxergá-los na análise estática).
RUNTIME_IMPORTS = (
    "webview",
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "clr",
    "pythoncom",
    "pywintypes",
    "win32api",
    "win32con",
    "win32event",
    "win32process",
    "win32service",
    "win32com.client",
    "win32com.shell.shell",
    "psutil",
)

# Leitura apenas: nenhum destes métodos altera o sistema.
READ_ONLY_RPC: tuple[tuple[str, dict], ...] = (
    ("system.ping", {}),
    ("system.version", {}),
    ("system.info", {}),
    ("app.info", {}),
    ("settings.get_all", {}),
    ("metrics.sample", {}),
    ("processes.list", {}),
    ("services.list", {}),
    ("drivers.list", {}),
    ("drivers.check_status", {}),
    ("drivers.runtimes", {}),
    ("startup.list", {}),
    ("apps.list", {}),
    ("storage.volumes", {}),
    ("plan.types", {}),
    ("history.list", {}),
    ("quarantine.summary", {}),
)


def _check(name: str, fn: Callable[[], Any]) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        detail = fn()
        ok = True
    except Exception as exc:  # noqa: BLE001 - o autoteste precisa do motivo, não de uma queda
        detail = f"{type(exc).__name__}: {exc}"
        ok = False
        if not getattr(sys, "frozen", False):
            detail += "\n" + traceback.format_exc(limit=3)
    return {"name": name, "ok": ok, "ms": round((time.perf_counter() - start) * 1000), "detail": detail}


def _imports() -> list[str]:
    for mod in RUNTIME_IMPORTS:
        importlib.import_module(mod)
    return list(RUNTIME_IMPORTS)


def _database() -> dict[str, Any]:
    from contextlib import closing

    from .core import db, paths

    available = len(list(db._available_migrations()))  # noqa: SLF001
    if available == 0:
        raise RuntimeError("nenhuma migração encontrada no pacote")
    with closing(db.open_database()) as conn:
        version = db.current_version(conn)
    if version != available:
        raise RuntimeError(f"banco na versão {version}, pacote tem {available} migrações")
    return {"schema_version": version, "data_dir": str(paths.data_dir())}


def _knowledge() -> dict[str, int]:
    out = {}
    for entry in resources.files("wop_engine.knowledge").iterdir():
        if entry.name.endswith(".json"):
            out[entry.name] = len(json.loads(entry.read_text(encoding="utf-8")))
    expected = {"cleanup_rules.json", "protected_processes.json", "startup_known.json", "windows_services.json"}
    missing = expected - set(out)
    if missing:
        raise RuntimeError(f"bases ausentes: {sorted(missing)}")
    return out


def _ui() -> dict[str, Any]:
    from .desktop import app

    index = app.ui_index()
    text = index.read_text(encoding="utf-8")
    if "<html" not in text.lower() or "<script" not in text.lower():
        raise RuntimeError("index.html sem o código da interface")
    return {"path": str(index), "bytes": len(text.encode("utf-8"))}


def _brand() -> dict[str, int]:
    """Marca JK Systems dos relatórios (arquivo de dados do pacote, embutido no HTML/PDF exportado)."""
    from .reports import html

    uri = html._brand_mark()  # noqa: SLF001
    if not uri.startswith("data:image/png;base64,"):
        raise RuntimeError("marca dos relatórios inválida")
    return {"bytes": len(uri)}


def _elevation() -> dict[str, str]:
    from .executor import elevation

    exe, params, cwd = elevation.worker_command("plan", 1, "0" * 64)
    if getattr(sys, "frozen", False) and exe != sys.executable:
        raise RuntimeError(f"processo elevado apontaria para {exe}, não para o próprio executável")
    return {"exe": exe, "cwd": cwd}


def _rpc(method: str, params: dict) -> Callable[[], Any]:
    def call() -> Any:
        from .rpc import dispatch

        resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        if "error" in resp:
            raise RuntimeError(json.dumps(resp["error"], ensure_ascii=False)[:300])
        result = resp.get("result")
        # resumo curto: o arquivo de saída não precisa da lista inteira de processos
        if isinstance(result, dict):
            return {k: (len(v) if isinstance(v, list) else v) for k, v in list(result.items())[:8]
                    if isinstance(v, (int, float, str, bool, list)) or v is None}
        return type(result).__name__
    return call


WINDOW_PROBE = r"""
(async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  let h1 = "";
  for (let i = 0; i < 150 && !h1; i++) { h1 = ((document.querySelector("main h1") || {}).textContent || "").trim(); if (!h1) await wait(100); }
  const ping = await window.pywebview.api.call("system.ping", {});
  return JSON.stringify({ h1, nav: document.querySelectorAll("nav li button").length, ping: !!(ping && ping.ok),
                          title: document.title, alert: !!document.querySelector('[role="alert"]') });
})()
"""


def _window_check() -> dict[str, Any]:
    """Abre a janela real, espera a interface responder e fecha. Bloqueia até a janela fechar."""
    import threading

    from .desktop import app

    started = time.perf_counter()
    box: dict[str, Any] = {}

    def probe(window: Any) -> None:
        try:
            if not window.events.loaded.wait(60):
                box["error"] = "a página não carregou em 60 s"
                return
            box["loaded_ms"] = round((time.perf_counter() - started) * 1000)
            window.restore()  # o Windows pode abrir minimizada (proteção de foco); minimizada a página congela
            done = threading.Event()
            got: list = []
            window.evaluate_js(WINDOW_PROBE, lambda v: (got.append(v), done.set()))  # callback só para Promise
            if not done.wait(60):
                box["error"] = "a interface não respondeu em 60 s"
                return
            box.update(json.loads(got[0]))
            box["ready_ms"] = round((time.perf_counter() - started) * 1000)
        except Exception as exc:  # noqa: BLE001
            box["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            window.destroy()

    app.run(on_start=probe)
    if "error" in box:
        raise RuntimeError(box["error"])
    if not (box.get("h1") and box.get("nav", 0) >= 13 and box.get("ping") and not box.get("alert")):
        raise RuntimeError(f"interface incompleta: {box}")
    return box


def run(out_path: str, window: bool = False) -> int:
    checks = [
        _check("imports", _imports),
        _check("database", _database),
        _check("knowledge", _knowledge),
        _check("ui", _ui),
        _check("report_brand", _brand),
        _check("elevation_command", _elevation),
    ]
    checks += [_check(f"rpc:{m}", _rpc(m, p)) for m, p in READ_ONLY_RPC]
    if window:
        checks.append(_check("window", _window_check))
    result = {
        "version": __version__,
        "frozen": bool(getattr(sys, "frozen", False)),
        "executable": sys.executable,
        "ok": all(c["ok"] for c in checks),
        "checks": checks,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1, default=str)
    return 0 if result["ok"] else 1
