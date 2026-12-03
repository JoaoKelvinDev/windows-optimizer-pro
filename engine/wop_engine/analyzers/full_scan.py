"""Orquestrador da análise completa (spec 3; Etapa 3A). SOMENTE LEITURA.

Executa etapas em sequência, em segundo plano, com status próprio por etapa:
pending → running → completed | partial | failed | skipped.
Uma etapa com falha não interrompe as outras (a análise termina "partial").
Cancelar marca as etapas restantes como "skipped" e a análise como "cancelled".

Não conhece o banco nem os coletores: recebe as etapas e um `store` (injeção de dependência),
o que permite testar falhas e cancelamento sem tocar no Windows.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from ..core.logging_setup import get_logger

log = get_logger("analyzers.full_scan")


class StepPartial(Exception):
    """A etapa produziu resultado, mas incompleto. `result` é aproveitado."""

    def __init__(self, message: str, result: "StepResult") -> None:
        super().__init__(message)
        self.result = result


@dataclass
class StepResult:
    summary: dict[str, Any] = field(default_factory=dict)
    findings: list[dict[str, Any]] = field(default_factory=list)
    system: dict[str, Any] | None = None   # resumo do sistema (gravado na análise)


@dataclass
class Step:
    id: str
    label: str
    run: Callable[["StepContext"], StepResult]


class StepContext:
    """O que uma etapa pode usar: saber se foi cancelada e informar progresso."""

    def __init__(self, scan: "FullScan", step_id: str) -> None:
        self._scan = scan
        self._step_id = step_id

    @property
    def scan_id(self) -> int | None:
        return self._scan.scan_id

    @property
    def cancelled(self) -> bool:
        return self._scan.cancel_event.is_set()

    def progress(self, text: str) -> None:
        self._scan._set_step(self._step_id, detail=text)


class Store(Protocol):
    def begin(self, options: dict[str, Any], steps: list[Step]) -> int: ...
    def step(self, scan_id: int, step_id: str, status: str, duration_ms: int | None, error: str | None,
             summary: dict[str, Any] | None) -> None: ...
    def add_findings(self, scan_id: int, findings: list[dict[str, Any]]) -> None: ...
    def finish(self, scan_id: int, status: str, system: dict[str, Any] | None, summary: dict[str, Any],
               errors: list[dict[str, str]]) -> None: ...


class FullScan:
    def __init__(self, steps: list[Step], store: Store, options: dict[str, Any]) -> None:
        self.steps = steps
        self.store = store
        self.options = options
        self.cancel_event = threading.Event()
        self._lock = threading.Lock()
        self.scan_id: int | None = None
        self.state = "pending"
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self._steps: dict[str, dict[str, Any]] = {
            s.id: {"id": s.id, "label": s.label, "status": "pending", "duration_ms": None, "error": None,
                   "detail": None, "summary": None, "findings": 0}
            for s in steps
        }
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ controle

    def start(self) -> int:
        self.scan_id = self.store.begin(self.options, self.steps)
        self.state = "running"
        self.started_at = time.time()
        self._thread = threading.Thread(target=self._run, name="wop-full-scan", daemon=True)
        self._thread.start()
        return self.scan_id

    def cancel(self) -> None:
        self.cancel_event.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def status(self) -> dict[str, Any]:
        with self._lock:
            steps = [dict(self._steps[s.id]) for s in self.steps]
            return {
                "scan_id": self.scan_id, "state": self.state, "options": self.options,
                "started_at": self.started_at, "finished_at": self.finished_at,
                "elapsed_s": round((self.finished_at or time.time()) - self.started_at, 1) if self.started_at else 0,
                "steps": steps,
            }

    def _set_step(self, step_id: str, **kw: Any) -> None:
        with self._lock:
            self._steps[step_id].update(kw)

    # ------------------------------------------------------------------ execução

    def _run(self) -> None:
        assert self.scan_id is not None
        system: dict[str, Any] | None = None
        errors: list[dict[str, str]] = []
        totals: dict[str, int] = {}
        for step in self.steps:
            if self.cancel_event.is_set():
                self._record(step.id, "skipped", None, "Análise cancelada antes desta etapa.", None)
                continue
            self._set_step(step.id, status="running")
            t0 = time.monotonic()
            status, error, result = "completed", None, None
            try:
                result = step.run(StepContext(self, step.id))
            except StepPartial as exc:
                status, error, result = "partial", str(exc), exc.result
            except Exception as exc:  # uma etapa nunca derruba as outras
                log.exception("Etapa %s falhou", step.id)
                status, error = "failed", f"{type(exc).__name__}: {exc}"
            if self.cancel_event.is_set() and status == "completed" and result is None:
                status = "skipped"
            ms = round((time.monotonic() - t0) * 1000)
            if result is not None:
                if result.system is not None:
                    system = result.system
                if result.findings:
                    try:
                        self.store.add_findings(self.scan_id, result.findings)
                    except Exception as exc:
                        log.exception("Falha ao gravar achados de %s", step.id)
                        status, error = "partial", f"Achados não gravados: {exc}"
                for f in result.findings:
                    totals[f["data"]["kind"]] = totals.get(f["data"]["kind"], 0) + 1
                self._set_step(step.id, findings=len(result.findings))
            if error:
                errors.append({"step": step.id, "error": error})
            self._record(step.id, status, ms, error, result.summary if result else None)

        statuses = [self._steps[s.id]["status"] for s in self.steps]
        if self.cancel_event.is_set():
            final = "cancelled"
        elif statuses and all(s == "failed" for s in statuses):
            final = "failed"
        elif any(s in ("failed", "partial") for s in statuses):
            final = "partial"
        else:
            final = "completed"
        summary = {"findings_by_kind": totals, "findings": sum(totals.values()),
                   "steps": {s.id: self._steps[s.id]["status"] for s in self.steps}}
        try:
            self.store.finish(self.scan_id, final, system, summary, errors)
        except Exception:
            log.exception("Falha ao concluir a análise %s", self.scan_id)
        with self._lock:
            self.finished_at = time.time()
            self.state = final

    def _record(self, step_id: str, status: str, ms: int | None, error: str | None, summary: dict[str, Any] | None) -> None:
        self._set_step(step_id, status=status, duration_ms=ms, error=error, summary=summary, detail=None)
        try:
            assert self.scan_id is not None
            self.store.step(self.scan_id, step_id, status, ms, error, summary)
        except Exception:
            log.exception("Falha ao gravar a etapa %s", step_id)
