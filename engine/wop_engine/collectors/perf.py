"""Medição de desempenho (spec 7, Etapa 3C). SOMENTE LEITURA: só lê contadores, nada é alterado.

Amostra em intervalos fixos, durante um período escolhido:
- CPU total e por núcleo (psutil.cpu_times), RAM, memória confirmada (GetPerformanceInfo);
- contadores PDH: tempo ativo e fila do disco, páginas lidas do disco por segundo;
- todos os processos numa chamada (NtQuerySystemInformation): CPU, memória e E/S por processo.

Os processos são agregados por nome (ex.: vários chrome.exe), e cada processo individual guarda a
memória no início e no fim, para apontar crescimento contínuo.
"""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from datetime import datetime, timezone
from typing import Any, Callable

import psutil

from ..core.logging_setup import get_logger
from . import _ntprocess
from .metrics import cpu_percent_between

log = get_logger("collectors.perf")

DEFAULT_INTERVAL_S = 2.0
TOP_PER_SAMPLE = 3
TOP_PROCESSES = 15

COUNTERS = {
    "disk_idle": r"\PhysicalDisk(_Total)\% Idle Time",
    "disk_queue": r"\PhysicalDisk(_Total)\Avg. Disk Queue Length",
    "pages_input": r"\Memory\Pages Input/sec",
}

SOURCES = {
    "cpu": "psutil.cpu_times (variação entre leituras)",
    "memory": "psutil.virtual_memory",
    "commit": "GetPerformanceInfo (memória confirmada e limite)",
    "disk": "Contadores PDH \\PhysicalDisk(_Total) (% Idle Time, Avg. Disk Queue Length)",
    "pages_input": "Contador PDH \\Memory\\Pages Input/sec (páginas lidas do disco por falta de RAM ou arquivos mapeados)",
    "processes": "NtQuerySystemInformation (CPU, memória e E/S de todos os processos)",
}


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else None


# --------------------------------------------------------------------------- fontes


class _PERFORMANCE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("CommitTotal", ctypes.c_size_t), ("CommitLimit", ctypes.c_size_t),
        ("CommitPeak", ctypes.c_size_t), ("PhysicalTotal", ctypes.c_size_t), ("PhysicalAvailable", ctypes.c_size_t),
        ("SystemCache", ctypes.c_size_t), ("KernelTotal", ctypes.c_size_t), ("KernelPaged", ctypes.c_size_t),
        ("KernelNonpaged", ctypes.c_size_t), ("PageSize", ctypes.c_size_t), ("HandleCount", wintypes.DWORD),
        ("ProcessCount", wintypes.DWORD), ("ThreadCount", wintypes.DWORD),
    ]


def commit_info() -> tuple[int, int] | None:
    """(memória confirmada, limite) em bytes; None se indisponível."""
    try:
        pi = _PERFORMANCE_INFORMATION()
        pi.cb = ctypes.sizeof(pi)
        if not ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(pi), pi.cb):
            return None
        return pi.CommitTotal * pi.PageSize, pi.CommitLimit * pi.PageSize
    except (AttributeError, OSError):
        return None


class PdhCounters:
    """Vários contadores PDH numa consulta. Contadores indisponíveis viram None, com motivo."""

    def __init__(self, counters: dict[str, str] = COUNTERS) -> None:
        self.reasons: dict[str, str] = {}
        self._counters: dict[str, Any] = {}
        self._query = None
        try:
            import win32pdh

            self._pdh = win32pdh
            self._query = win32pdh.OpenQuery()
        except Exception as exc:
            self.reasons = {k: f"Contadores de desempenho indisponíveis: {exc}" for k in counters}
            return
        for key, path in counters.items():
            try:
                self._counters[key] = win32pdh.AddEnglishCounter(self._query, path)
            except Exception as exc:
                self.reasons[key] = f"Contador {path} indisponível neste Windows ({exc})."
        try:
            win32pdh.CollectQueryData(self._query)  # base para contadores de taxa
        except Exception as exc:
            log.info("Coleta inicial PDH falhou: %s", exc)

    def read(self) -> dict[str, float | None]:
        out: dict[str, float | None] = {k: None for k in COUNTERS}
        if self._query is None:
            return out
        try:
            self._pdh.CollectQueryData(self._query)
        except Exception as exc:
            log.info("Coleta PDH falhou: %s", exc)
            return out
        for key, counter in self._counters.items():
            try:
                _t, value = self._pdh.GetFormattedCounterValue(counter, self._pdh.PDH_FMT_DOUBLE)
                out[key] = float(value)
            except Exception:
                out[key] = None  # primeira leitura de taxa, ou contador sem dados
        return out

    def close(self) -> None:
        if self._query is not None:
            try:
                self._pdh.CloseQuery(self._query)
            except Exception:
                pass
            self._query = None


def disk_kinds() -> list[str]:
    """Tipos dos discos físicos (SSD/HDD/NVMe) informados pelo Windows; vazio se indisponível."""
    from .system_info import collect_physical_disks

    data = collect_physical_disks()
    out = []
    for d in data.get("value") or []:
        t = (d.get("type") or {}).get("value")
        if t:
            out.append(t)
    return out


# --------------------------------------------------------------------------- medição


class _ProcAgg:
    __slots__ = ("name", "cpu_sum", "cpu_max", "seen", "mem_sum", "mem_max", "io_bytes", "instances")

    def __init__(self, name: str) -> None:
        self.name = name
        self.cpu_sum = 0.0     # soma dos % de CPU (do total de núcleos) em cada amostra
        self.cpu_max = 0.0
        self.seen = 0          # amostras em que apareceu
        self.mem_sum = 0       # soma da memória (todos os processos com esse nome) por amostra
        self.mem_max = 0
        self.io_bytes = 0      # E/S somada no período
        self.instances: set[tuple[int, float]] = set()


class Measurement:
    """Uma medição. Rode com start(); acompanhe com progress(); cancele com cancel()."""

    def __init__(self, duration_s: float, *, interval_s: float = DEFAULT_INTERVAL_S,
                 snapshot: Callable[[], list[Any]] = _ntprocess.snapshot,
                 cpu_times: Callable[[], list[Any]] = lambda: psutil.cpu_times(percpu=True),
                 memory: Callable[[], Any] = psutil.virtual_memory,
                 commit: Callable[[], tuple[int, int] | None] = commit_info,
                 counters: Callable[[], Any] = PdhCounters,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] | None = None,
                 on_done: Callable[["Measurement"], None] | None = None) -> None:
        self.duration_s = float(duration_s)
        self.interval_s = float(interval_s)
        self._snapshot = snapshot
        self._cpu_times = cpu_times
        self._memory = memory
        self._commit = commit
        self._counters_factory = counters
        self._clock = clock
        self._cancel = threading.Event()
        self._sleep = sleep or (lambda s: self._cancel.wait(s))
        self._on_done = on_done
        self._lock = threading.Lock()
        self.state = "pending"  # pending → running → done | cancelled | error
        self.error: str | None = None
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.samples: list[dict[str, Any]] = []
        self.result: dict[str, Any] | None = None
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ controle

    def start(self) -> None:
        self.state = "running"
        self.started_at = time.time()
        self._thread = threading.Thread(target=self._run, name="wop-perf-measure", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def progress(self) -> dict[str, Any]:
        with self._lock:
            elapsed = round((self.finished_at or time.time()) - self.started_at, 1) if self.started_at else 0
            return {
                "state": self.state, "duration_s": self.duration_s, "elapsed_s": min(elapsed, self.duration_s),
                "samples": len(self.samples), "error": self.error,
                "recent": [{k: s[k] for k in ("t", "cpu", "ram", "disk")} for s in self.samples[-60:]],
            }

    def _run(self) -> None:
        state, error = "done", None
        try:
            self._measure()
            self.finished_at = time.time()
            if self._cancel.is_set():
                state = "cancelled"
            elif self._on_done:
                try:
                    self._on_done(self)
                except Exception:
                    log.exception("Falha ao gravar a medição")
        except Exception as exc:  # nunca derrubar o motor
            log.exception("Falha na medição de desempenho")
            state, error = "error", f"Falha inesperada na medição: {exc}"
        finally:
            with self._lock:
                self.finished_at = self.finished_at or time.time()
                self.state, self.error = state, error

    # ------------------------------------------------------------------ amostragem

    def _measure(self) -> None:
        pdh = self._counters_factory()
        try:
            self._loop(pdh)
        finally:
            close = getattr(pdh, "close", None)
            if close:
                close()

    def _loop(self, pdh: Any) -> None:
        procs: dict[str, _ProcAgg] = {}
        first_seen: dict[tuple[int, float], tuple[str, int, int]] = {}   # (pid, ctime) → (nome, memória, privada)
        last_seen: dict[tuple[int, float], tuple[int, int, int]] = {}    # → (memória, privada, handles)
        prev_cpu = self._cpu_times()
        prev_snap = {(p.pid, p.create_time or 0.0): p for p in self._snapshot()}
        t_prev = t0 = self._clock()
        t_end = t_prev + self.duration_s
        ncpu = self._ncpu = max(len(prev_cpu), 1)
        while not self._cancel.is_set():
            self._sleep(max(0.0, min(self.interval_s, t_end - self._clock())))
            if self._cancel.is_set():
                return
            now = self._clock()
            dt = max(now - t_prev, 1e-6)
            cur_cpu = self._cpu_times()
            per_core = cpu_percent_between(prev_cpu, cur_cpu)
            vm = self._memory()
            com = self._commit()
            ctr = pdh.read() if pdh else {}
            snap = self._snapshot()

            # processos: variação entre esta amostra e a anterior
            names_cpu: dict[str, float] = {}
            names_mem: dict[str, int] = {}
            names_io: dict[str, int] = {}
            cur_snap = {}
            for p in snap:
                key = (p.pid, p.create_time or 0.0)
                cur_snap[key] = p
                if p.pid in (0,):
                    continue
                before = prev_snap.get(key)
                cpu = max(0.0, (p.cpu_seconds - before.cpu_seconds) / dt / ncpu * 100) if before else 0.0
                io = max(0, (p.io_read_bytes + p.io_write_bytes) - (before.io_read_bytes + before.io_write_bytes)) if before else 0
                name = p.name or f"PID {p.pid}"
                names_cpu[name] = names_cpu.get(name, 0.0) + cpu
                names_mem[name] = names_mem.get(name, 0) + p.working_set
                names_io[name] = names_io.get(name, 0) + io
                agg = procs.get(name) or procs.setdefault(name, _ProcAgg(name))
                agg.instances.add(key)
                if key not in first_seen:
                    first_seen[key] = (name, p.working_set, p.private_bytes)
                last_seen[key] = (p.working_set, p.private_bytes, p.handles)
            for name, cpu in names_cpu.items():
                agg = procs[name]
                agg.cpu_sum += cpu
                agg.cpu_max = max(agg.cpu_max, cpu)
                agg.seen += 1
                agg.mem_sum += names_mem[name]
                agg.mem_max = max(agg.mem_max, names_mem[name])
                agg.io_bytes += names_io[name]

            idle = ctr.get("disk_idle")
            sample = {
                "t": time.time(),
                "cpu": round(sum(per_core) / len(per_core), 1) if per_core else None,
                "cpu_max_core": max(per_core) if per_core else None,
                "ram": vm.percent,
                "available_bytes": vm.available,
                "commit_pct": round(com[0] * 100 / com[1], 1) if com and com[1] else None,
                "disk": round(max(0.0, min(100.0, 100.0 - idle)), 1) if idle is not None else None,
                "disk_queue": round(ctr["disk_queue"], 2) if ctr.get("disk_queue") is not None else None,
                "pages_input": round(ctr["pages_input"], 1) if ctr.get("pages_input") is not None else None,
                "top_cpu": [[n, round(v, 1)] for n, v in sorted(names_cpu.items(), key=lambda x: -x[1])[:TOP_PER_SAMPLE] if v > 0],
                "top_io": [[n, int(v / dt)] for n, v in sorted(names_io.items(), key=lambda x: -x[1])[:TOP_PER_SAMPLE] if v > 0],
            }
            with self._lock:
                self.samples.append(sample)
            prev_cpu, prev_snap, t_prev = cur_cpu, cur_snap, now
            if now >= t_end:
                break
        if self._cancel.is_set():
            return
        self._period = t_prev - t0  # relógio monotônico: não muda com ajustes de hora do Windows
        self.result = self._summarize(procs, first_seen, last_seen, pdh)

    # ------------------------------------------------------------------ resumo

    def _summarize(self, procs, first_seen, last_seen, pdh) -> dict[str, Any]:
        n = len(self.samples)
        period = self._period if n else 0
        top = sorted(procs.values(), key=lambda a: -(a.cpu_sum / max(n, 1)))
        def row(a: _ProcAgg) -> dict[str, Any]:
            return {"name": a.name, "cpu_avg": round(a.cpu_sum / max(n, 1), 1), "cpu_max": round(a.cpu_max, 1),
                    "memory_avg_bytes": int(a.mem_sum / max(a.seen, 1)), "memory_max_bytes": a.mem_max,
                    "io_bps_avg": int(a.io_bytes / max(period, 1e-6)), "instances": len(a.instances)}
        by_cpu = [row(a) for a in top[:TOP_PROCESSES]]
        by_mem = [row(a) for a in sorted(procs.values(), key=lambda a: -(a.mem_sum / max(a.seen, 1)))[:TOP_PROCESSES]]
        by_io = [row(a) for a in sorted(procs.values(), key=lambda a: -a.io_bytes)[:TOP_PROCESSES] if a.io_bytes > 0]
        # crescimento de memória por processo (mesmo PID do início ao fim)
        growth = []
        for key, (name, ws0, priv0) in first_seen.items():
            if key not in last_seen:
                continue
            ws1, priv1, handles = last_seen[key]
            growth.append({"name": name, "pid": key[0], "private_start_bytes": priv0, "private_end_bytes": priv1,
                           "growth_bytes": priv1 - priv0, "handles": handles})
        growth.sort(key=lambda g: -g["growth_bytes"])
        reasons = dict(getattr(pdh, "reasons", {}) or {})
        return {
            "started_at": _iso(self.started_at), "finished_at": _iso(time.time()),
            "duration_s": self.duration_s, "interval_s": self.interval_s, "period_s": round(period, 1), "samples": self.samples,
            "logical_cpus": self._ncpu,
            "total_memory_bytes": self._memory().total,
            "processes": {"by_cpu": by_cpu, "by_memory": by_mem, "by_io": by_io, "memory_growth": growth[:10]},
            "unavailable": reasons, "sources": SOURCES,
        }
