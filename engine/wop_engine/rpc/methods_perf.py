"""Desempenho — Etapa 3C: SOMENTE DIAGNÓSTICO. Nenhum método aqui altera configurações ou processos."""

from __future__ import annotations

import json
import statistics
import threading
from contextlib import closing
from typing import Any

from ..analyzers import performance as an
from ..collectors import perf as col
from ..collectors import power, sysevents
from ..collectors.metrics import fixed_volumes
from ..core import db
from ..core.errors import InvalidParams
from ..core.logging_setup import get_logger
from .registry import Param, method

log = get_logger("rpc.perf")

KEEP_RUNS = 10
DURATIONS = (30, 60, 120, 300)

_lock = threading.Lock()
_current: col.Measurement | None = None
_current_source = "manual"
_disk_kinds: list[str] | None = None


def disk_kinds() -> list[str]:
    global _disk_kinds
    if _disk_kinds is None:
        try:
            _disk_kinds = col.disk_kinds()
        except Exception as exc:
            log.info("Tipos de disco indisponíveis: %s", exc)
            _disk_kinds = []
    return _disk_kinds


def system_snapshot() -> dict[str, Any]:
    """Eventos, inicialização, energia e espaço (leitura instantânea)."""
    return {
        "problems": sysevents.collect_problems(),
        "boot": sysevents.collect_boot(),
        "power": power.collect_power(),
        "volumes": fixed_volumes(),
        "disk_kinds": disk_kinds(),
    }


def build_report(measurement: dict[str, Any] | None, system: dict[str, Any]) -> dict[str, Any]:
    if measurement is not None:
        measurement = {**measurement, "disk_kinds": system.get("disk_kinds", [])}
    bottlenecks = an.analyze(measurement, problems=system["problems"], boot=system["boot"], power=system["power"],
                             volumes=system["volumes"])
    return {"measurement": measurement, "system": system, "bottlenecks": bottlenecks}


def summary_of(report: dict[str, Any]) -> dict[str, Any]:
    m = report.get("measurement") or {}
    samples = m.get("samples") or []

    def avg(k: str) -> float | None:
        vals = [s[k] for s in samples if s.get(k) is not None]
        return round(statistics.fmean(vals), 1) if vals else None

    by_priority: dict[str, int] = {}
    for b in report["bottlenecks"]:
        if b["kind"] == "attention":
            by_priority[str(b["priority"])] = by_priority.get(str(b["priority"]), 0) + 1
    problems = ((report.get("system") or {}).get("problems") or {})
    return {"cpu_avg": avg("cpu"), "ram_avg": avg("ram"), "disk_avg": avg("disk"), "samples": len(samples),
            "period_s": m.get("period_s"),
            "attention": sum(by_priority.values()), "by_priority": by_priority,
            "info": sum(1 for b in report["bottlenecks"] if b["kind"] == "info"),
            # usados pelo índice de saúde (Etapa 3D)
            "events": {c["id"]: c["count"] for c in problems.get("categories", [])},
            "events_evaluated": not problems.get("errors"),
            "repeated_app_failures": sum(1 for c in problems.get("categories", []) if c["id"] in ("app_crash", "app_hang")
                                         for t in c.get("top", []) if t["count"] >= 3),
            "bottlenecks": [{"id": b["id"], "priority": b["priority"], "confidence": b["confidence"], "kind": b["kind"],
                             "title": b["title"]} for b in report["bottlenecks"]]}


def save_report(report: dict[str, Any], source: str) -> None:
    m = report.get("measurement") or {}
    with closing(db.open_database()) as conn:
        conn.execute(
            "INSERT INTO perf_runs (started_at, finished_at, duration_s, source, summary_json, report_json) VALUES (?,?,?,?,?,?)",
            (m.get("started_at"), m.get("finished_at"), m.get("period_s") or 0, source,
             json.dumps(summary_of(report), ensure_ascii=False), json.dumps(report, ensure_ascii=False)),
        )
        old = conn.execute("SELECT id FROM perf_runs ORDER BY id DESC LIMIT -1 OFFSET ?", (KEEP_RUNS,)).fetchall()
        for row in old:
            conn.execute("DELETE FROM perf_runs WHERE id = ?", (row["id"],))
        conn.commit()


def _on_done(m: col.Measurement) -> None:
    if m.result is None:
        return
    report = build_report(m.result, system_snapshot())
    m.report = report  # type: ignore[attr-defined]
    save_report(report, _current_source)


def start_measurement(duration_s: int, source: str = "manual") -> col.Measurement:
    """Inicia uma medição (uma por vez). Usado também pela análise completa."""
    global _current, _current_source
    with _lock:
        if _current and _current.state == "running":
            raise InvalidParams("Já existe uma medição de desempenho em andamento. Cancele-a ou aguarde.")
        m = col.Measurement(duration_s, on_done=_on_done)
        m.report = None  # type: ignore[attr-defined]
        _current, _current_source = m, source
        m.start()
    return m


# --------------------------------------------------------------------------- métodos


@method("perf.system")
def system() -> dict[str, Any]:
    """Eventos, inicialização, energia e espaço, com os gargalos que dependem só deles."""
    snap = system_snapshot()
    return build_report(None, snap)


@method("perf.measure_start", params={"duration_s": Param(int)})
def measure_start(duration_s: int) -> dict[str, Any]:
    """Inicia a medição de desempenho (somente leitura)."""
    if duration_s not in DURATIONS:
        raise InvalidParams(f"Duração inválida. Use uma destas (segundos): {', '.join(map(str, DURATIONS))}.")
    return start_measurement(duration_s).progress()


@method("perf.measure_cancel")
def measure_cancel() -> dict[str, Any]:
    if _current and _current.state == "running":
        _current.cancel()
        return {"cancelling": True}
    return {"cancelling": False}


@method("perf.measure_status")
def measure_status() -> dict[str, Any]:
    """Progresso da medição desta sessão (com as últimas amostras) e, ao concluir, o relatório."""
    if _current is None:
        return {"state": "none"}
    out = _current.progress()
    out["source"] = _current_source
    if _current.state == "done":
        report = getattr(_current, "report", None)
        out["report"] = {**report, "source": _current_source} if report else None
    return out


@method("perf.last")
def last() -> dict[str, Any]:
    """Último relatório gravado (inclusive de sessões anteriores)."""
    with closing(db.open_database()) as conn:
        row = conn.execute("SELECT id, source, report_json FROM perf_runs ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        return {"report": None}
    return {"report": {**json.loads(row["report_json"]), "id": row["id"], "source": row["source"]}}


@method("perf.get", params={"run_id": Param(int)})
def get(run_id: int) -> dict[str, Any]:
    with closing(db.open_database()) as conn:
        row = conn.execute("SELECT id, source, report_json FROM perf_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise InvalidParams("Medição não encontrada.")
    return {"report": {**json.loads(row["report_json"]), "id": row["id"], "source": row["source"]}}


@method("perf.history")
def history() -> dict[str, Any]:
    """Medições anteriores (as 10 mais recentes), só os resumos."""
    with closing(db.open_database()) as conn:
        rows = conn.execute("SELECT id, started_at, finished_at, duration_s, source, summary_json FROM perf_runs ORDER BY id DESC").fetchall()
    return {"runs": [{"id": r["id"], "started_at": r["started_at"], "finished_at": r["finished_at"], "duration_s": r["duration_s"],
                      "source": r["source"], "summary": json.loads(r["summary_json"])} for r in rows]}
