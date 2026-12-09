"""Análise completa (somente leitura): orquestra os módulos e grava análise, etapas e achados."""

from __future__ import annotations

import json
import os
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

import psutil

from .. import __version__
from ..analyzers import findings as F
from ..analyzers.full_scan import FullScan, Step, StepContext, StepPartial, StepResult
from ..collectors.signatures import shared_verifier
from ..core import db
from ..core.errors import InvalidParams
from ..core.logging_setup import get_logger
from .registry import Param, method

log = get_logger("rpc.scan")

KEEP_SCANS = 20
SIGNATURE_WAIT_S = 120
STORAGE_WAIT_S = 30 * 60
CLEANUP_WAIT_S = 10 * 60
PERF_MEASURE_S = 30

_lock = threading.Lock()
_current: FullScan | None = None
_SYSTEM_CACHE: dict[int, dict[str, Any]] = {}  # resumo do sistema por análise, antes de ser gravado no fim


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- gravação


class DbStore:
    def begin(self, options: dict[str, Any], steps: list[Step]) -> int:
        with closing(db.open_database()) as conn:
            cur = conn.execute("INSERT INTO scans (started_at, status, engine_version, options_json) VALUES (?, 'running', ?, ?)",
                               (_now(), __version__, json.dumps(options)))
            scan_id = int(cur.lastrowid)
            conn.executemany("INSERT INTO scan_modules (scan_id, module, status) VALUES (?, ?, 'pending')",
                             [(scan_id, s.id) for s in steps])
            conn.commit()
            return scan_id

    def step(self, scan_id, step_id, status, duration_ms, error, summary) -> None:
        with closing(db.open_database()) as conn:
            conn.execute("UPDATE scan_modules SET status = ?, duration_ms = ?, error = ?, summary_json = ? WHERE scan_id = ? AND module = ?",
                         (status, duration_ms, error, json.dumps(summary, ensure_ascii=False) if summary is not None else None,
                          scan_id, step_id))
            conn.commit()

    def add_findings(self, scan_id, findings) -> None:
        with closing(db.open_database()) as conn:
            conn.executemany(
                "INSERT INTO findings (scan_id, module, target_type, target_id, data_json, classification, risk, confidence, evidence_json)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                [(scan_id, f["module"], f["target_type"], f["target_id"], json.dumps(f["data"], ensure_ascii=False),
                  f["classification"], f["risk"], f["confidence"], json.dumps(f["evidence"], ensure_ascii=False)) for f in findings])
            conn.commit()

    def finish(self, scan_id, status, system, summary, errors) -> None:
        with closing(db.open_database()) as conn:
            conn.execute("UPDATE scans SET finished_at = ?, status = ?, system_json = ?, summary_json = ?, errors_json = ? WHERE id = ?",
                         (_now(), status, json.dumps(system, ensure_ascii=False) if system else None,
                          json.dumps(summary, ensure_ascii=False), json.dumps(errors, ensure_ascii=False), scan_id))
            old = conn.execute("SELECT id FROM scans WHERE status != 'running' ORDER BY id DESC LIMIT -1 OFFSET ?", (KEEP_SCANS,)).fetchall()
            for row in old:
                conn.execute("DELETE FROM scans WHERE id = ?", (row["id"],))  # etapas e achados saem em cascata
            conn.commit()


# --------------------------------------------------------------------------- etapas


def _field(f: dict[str, Any] | None) -> Any:
    return f.get("value") if isinstance(f, dict) else None


def step_system(ctx: StepContext) -> StepResult:
    from .methods_system import info

    data = info()
    volumes = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            u = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        volumes.append({"mountpoint": part.mountpoint, "total_bytes": u.total, "free_bytes": u.free})
    system = {
        "os": _field(data["os"]["name"]), "version": _field(data["os"]["display_version"]), "build": _field(data["os"]["build"]),
        "cpu": _field(data["cpu"]["model"]), "ram_bytes": _field(data["memory"]["total_bytes"]),
        "volumes": volumes,
        "system_drive": os.path.splitdrive(os.environ.get("SystemRoot", r"C:\Windows"))[0] + "\\",
    }
    if ctx.scan_id is not None:
        _SYSTEM_CACHE.clear()
        _SYSTEM_CACHE[ctx.scan_id] = system
    result = StepResult(summary={"volumes": len(volumes), "errors": len(data["errors"])}, system=system,
                        findings=F.system_findings(volumes))
    if data["errors"]:
        raise StepPartial(f"{len(data['errors'])} seção(ões) do inventário indisponível(is).", result)
    return result


def step_processes(ctx: StepContext) -> StepResult:
    from .methods_processes import list_processes

    r = list_processes()
    return StepResult(summary={"total": r["summary"]["total"], "by_category": r["summary"]["by_category"]})


def step_apps(ctx: StepContext) -> StepResult:
    from .methods_apps import list_apps

    r = list_apps(refresh=True)
    result = StepResult(summary={"total": r["summary"]["total"], "by_category": r["summary"]["by_category"],
                                 "with_startup": r["summary"]["with_startup"]})
    problems = [e for e in (r["appx_error"], r["services_error"], r["startup_error"]) if e]
    if problems:
        raise StepPartial(" ".join(problems), result)
    return result


def step_startup(ctx: StepContext) -> StepResult:
    from .methods_startup import list_startup

    r = list_startup(refresh=True)
    result = StepResult(summary={"total": r["summary"]["total"], "enabled": r["summary"]["enabled"]})
    if r["errors"]:
        raise StepPartial(" ".join(r["errors"]), result)
    return result


def step_services(ctx: StepContext) -> StepResult:
    from .methods_services import list_services

    r = list_services(refresh=True)
    return StepResult(summary={"total": r["summary"]["total"], "running": r["summary"]["running"],
                               "by_class": r["summary"]["by_class"]})


def step_signatures(ctx: StepContext) -> StepResult:
    """Espera a verificação de assinaturas iniciada pelas etapas anteriores (classificações definitivas)."""
    verifier = shared_verifier()
    deadline = time.monotonic() + SIGNATURE_WAIT_S
    while (pending := verifier.pending_count()) > 0:
        if ctx.cancelled:
            return StepResult(summary={"pending": pending})
        if time.monotonic() > deadline:
            raise StepPartial(f"{pending} assinatura(s) ainda em verificação; essas classificações ficam provisórias.",
                              StepResult(summary={"pending": pending}))
        ctx.progress(f"{pending} arquivo(s) em verificação…")
        time.sleep(0.5)
    return StepResult(summary={"pending": 0})


def step_storage(ctx: StepContext) -> StepResult:
    from . import methods_storage as st

    root = os.path.splitdrive(os.environ.get("SystemRoot", r"C:\Windows"))[0] + "\\"
    try:
        st.scan_start(root)
    except InvalidParams as exc:
        raise RuntimeError(str(exc)) from exc
    deadline = time.monotonic() + STORAGE_WAIT_S
    while (p := st.scan_status(root))["state"] == "running":
        if ctx.cancelled:
            st.scan_cancel()
        if time.monotonic() > deadline:
            st.scan_cancel()
            raise RuntimeError("A análise do armazenamento passou do tempo limite.")
        ctx.progress(f"{p.get('files', 0):,} arquivos · {p.get('bytes', 0) / 1024**3:.1f} GB".replace(",", "."))
        time.sleep(1)
    if p["state"] != "done":
        if ctx.cancelled:
            return StepResult(summary={"state": p["state"]})
        raise RuntimeError(p.get("error") or f"Análise do armazenamento terminou como '{p['state']}'.")
    return StepResult(summary={"root": root, "files": p["files"], "bytes": p["bytes"], "denied": p["denied"]},
                      findings=F.storage_findings(p))


def step_performance(ctx: StepContext) -> StepResult:
    """Medição curta de desempenho + eventos, inicialização e energia (somente leitura).

    Roda primeiro, antes das etapas que usam CPU e disco, para medir o uso normal do computador.
    """
    from . import methods_perf as pf

    try:
        m = pf.start_measurement(PERF_MEASURE_S, source="full_scan")
    except InvalidParams as exc:
        raise RuntimeError(str(exc)) from exc
    deadline = time.monotonic() + PERF_MEASURE_S + 120
    while m.state == "running":
        if ctx.cancelled:
            m.cancel()
        if time.monotonic() > deadline:
            m.cancel()
            raise RuntimeError("A medição de desempenho passou do tempo limite.")
        p = m.progress()
        ctx.progress(f"Medindo uso de CPU, memória e disco: {p['elapsed_s']:.0f} de {PERF_MEASURE_S} s")
        time.sleep(0.5)
    report = getattr(m, "report", None)
    if m.state != "done" or report is None:
        if ctx.cancelled:
            return StepResult(summary={"state": m.state})
        raise RuntimeError(m.error or f"Medição de desempenho terminou como '{m.state}'.")
    result = StepResult(summary=pf.summary_of(report), findings=F.performance_findings(report["bottlenecks"]))
    errors = report["system"]["problems"].get("errors") or []
    if errors:
        raise StepPartial(" ".join(errors), result)
    return result


def step_cleanup(ctx: StepContext) -> StepResult:
    """Análise de limpeza (somente leitura): o que pode ser recuperado, por risco."""
    from . import methods_cleanup as cl

    try:
        scan = cl.start_scan()
    except InvalidParams as exc:
        raise RuntimeError(str(exc)) from exc
    deadline = time.monotonic() + CLEANUP_WAIT_S
    while scan.state == "running":
        if ctx.cancelled:
            scan.cancel()
        if time.monotonic() > deadline:
            scan.cancel()
            raise RuntimeError("A análise de limpeza passou do tempo limite.")
        p = scan.progress()
        ctx.progress(f"{p['rules_done']} de {p['rules_total']} categorias · {p['bytes'] / 1024**3:.1f} GB".replace(".", ","))
        time.sleep(0.5)
    if scan.state != "done" or scan.result is None:
        if ctx.cancelled:
            return StepResult(summary={"state": scan.state})
        raise RuntimeError(scan.error or f"Análise de limpeza terminou como '{scan.state}'.")
    r = scan.result
    return StepResult(summary={"recoverable_bytes": r["recoverable_bytes"], "by_risk": r["by_risk"],
                               "info_bytes": r["info_bytes"], "denied": r["denied"]},
                      findings=F.cleanup_findings(r))


def step_findings(ctx: StepContext) -> StepResult:
    """Consolida os achados com as classificações finais (dados já em cache: é rápido)."""
    from .methods_processes import list_processes
    from .methods_services import list_services
    from .methods_startup import list_startup

    out: list[dict[str, Any]] = []
    out += F.process_findings(list_processes())
    out += F.startup_findings(list_startup())
    out += F.service_findings(list_services())
    by_module: dict[str, int] = {}
    for f in out:
        by_module[f["module"]] = by_module.get(f["module"], 0) + 1
    return StepResult(summary={"by_module": by_module}, findings=out)


def _finding_rows(conn: Any, scan_id: int) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM findings WHERE scan_id = ? ORDER BY id", (scan_id,)).fetchall()
    return [{"id": f["id"], "module": f["module"], "target_type": f["target_type"], "target_id": f["target_id"],
             "classification": f["classification"], "risk": f["risk"], "confidence": f["confidence"],
             "evidence": json.loads(f["evidence_json"]), "data": json.loads(f["data_json"])} for f in rows]


def save_recommendations(conn: Any, recs: list[dict[str, Any]]) -> None:
    conn.executemany(
        "INSERT INTO recommendations (finding_id, action, reason, benefit, side_effects, reversible, requires_admin, priority, data_json)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        [(r["finding_id"], r["action"], r["reason"], r["benefit"], r["side_effects"], int(r["reversible"]), int(r["requires_admin"]),
          r["priority"], json.dumps(r, ensure_ascii=False)) for r in recs])


def step_recommendations(ctx: StepContext) -> StepResult:
    """Recomendações individualizadas e índice de saúde a partir do que esta análise gravou."""
    from ..analyzers import health
    from ..recommender import recommend

    scan_id = ctx.scan_id
    if scan_id is None:
        raise RuntimeError("Análise sem identificador.")
    with closing(db.open_database()) as conn:
        findings = _finding_rows(conn, scan_id)
        steps = {m["module"]: {"status": m["status"], "summary": json.loads(m["summary_json"]) if m["summary_json"] else None}
                 for m in conn.execute("SELECT module, status, summary_json FROM scan_modules WHERE scan_id = ?", (scan_id,))}
        sys_step = steps.get("system") or {}
        system = None
        if sys_step.get("status") in ("completed", "partial"):
            system = _SYSTEM_CACHE.get(scan_id)
        recs = recommend.build(findings)
        score = health.compute(steps=steps, findings=findings, system=system)
        save_recommendations(conn, recs)
        conn.execute("UPDATE scans SET health_json = ? WHERE id = ?", (json.dumps(score, ensure_ascii=False), scan_id))
        conn.commit()
    by_how: dict[str, int] = {}
    for r in recs:
        by_how[r["how"]] = by_how.get(r["how"], 0) + 1
    return StepResult(summary={"score": score["score"], "band": score["band"], "partial": score["partial"],
                               "recommendations": len(recs), "by_how": by_how})


def build_steps(include_storage: bool) -> list[Step]:
    steps = [
        Step("performance", "Desempenho (medição de 30 s)", step_performance),
        Step("system", "Sistema e hardware", step_system),
        Step("processes", "Processos", step_processes),
        Step("apps", "Aplicativos instalados", step_apps),
        Step("startup", "Inicialização", step_startup),
        Step("services", "Serviços do Windows", step_services),
        Step("signatures", "Assinaturas digitais", step_signatures),
        Step("cleanup", "Limpeza (o que pode ser recuperado)", step_cleanup),
    ]
    if include_storage:
        steps.append(Step("storage", "Armazenamento (disco do Windows)", step_storage))
    steps.append(Step("findings", "Consolidação dos achados", step_findings))
    steps.append(Step("recommendations", "Recomendações e índice de saúde", step_recommendations))
    return steps


# --------------------------------------------------------------------------- métodos


@method("scan.start", params={"include_storage": Param(bool, required=False)})
def start(include_storage: bool = False) -> dict[str, Any]:
    """Inicia a análise completa (somente leitura)."""
    global _current
    with _lock:
        if _current and _current.state == "running":
            raise InvalidParams("Já existe uma análise completa em andamento.")
        scan = FullScan(build_steps(include_storage), DbStore(), {"include_storage": include_storage})
        scan.start()
        _current = scan
    return scan.status()


@method("scan.cancel")
def cancel() -> dict[str, Any]:
    if _current and _current.state == "running":
        _current.cancel()
        return {"cancelling": True}
    return {"cancelling": False}


@method("scan.status")
def status() -> dict[str, Any]:
    """Análise em andamento (ou a última desta sessão)."""
    return _current.status() if _current else {"state": "none"}


def _scan_row(r: Any) -> dict[str, Any]:
    return {"id": r["id"], "started_at": r["started_at"], "finished_at": r["finished_at"], "status": r["status"],
            "options": json.loads(r["options_json"]) if r["options_json"] else {},
            "summary": json.loads(r["summary_json"]) if r["summary_json"] else None,
            # 5B: só análises com índice podem ser comparadas
            "health_score": json.loads(r["health_json"]).get("score") if r["health_json"] else None}


@method("scan.list")
def list_scans() -> dict[str, Any]:
    """Análises anteriores (as 20 mais recentes)."""
    with closing(db.open_database()) as conn:
        rows = conn.execute("SELECT * FROM scans ORDER BY id DESC LIMIT ?", (KEEP_SCANS,)).fetchall()
    return {"scans": [_scan_row(r) for r in rows]}


@method("scan.get", params={"scan_id": Param(int)})
def get(scan_id: int) -> dict[str, Any]:
    """Uma análise com etapas e achados."""
    with closing(db.open_database()) as conn:
        row = conn.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
        if row is None:
            raise InvalidParams("Análise não encontrada.")
        mods = conn.execute("SELECT * FROM scan_modules WHERE scan_id = ? ORDER BY id", (scan_id,)).fetchall()
        finds = conn.execute("SELECT * FROM findings WHERE scan_id = ? ORDER BY id", (scan_id,)).fetchall()
        recs = conn.execute("SELECT r.data_json, r.id FROM recommendations r JOIN findings f ON f.id = r.finding_id "
                            "WHERE f.scan_id = ? ORDER BY r.priority, r.id", (scan_id,)).fetchall()
    return {
        **_scan_row(row),
        "system": json.loads(row["system_json"]) if row["system_json"] else None,
        "errors": json.loads(row["errors_json"]) if row["errors_json"] else [],
        "steps": [{"id": m["module"], "status": m["status"], "duration_ms": m["duration_ms"], "error": m["error"],
                   "summary": json.loads(m["summary_json"]) if m["summary_json"] else None} for m in mods],
        "findings": [{"id": f["id"], "module": f["module"], "target_type": f["target_type"], "target_id": f["target_id"],
                      "classification": f["classification"], "risk": f["risk"], "confidence": f["confidence"],
                      "evidence": json.loads(f["evidence_json"]), **json.loads(f["data_json"])} for f in finds],
        "recommendations": [{**json.loads(r["data_json"]), "id": r["id"]} for r in recs if r["data_json"]],
        "health": json.loads(row["health_json"]) if row["health_json"] else None,
    }
