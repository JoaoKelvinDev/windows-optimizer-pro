"""Métricas em tempo real (CPU, RAM, disco, processos). SOMENTE LEITURA.

O amostrador guarda estado (contadores anteriores) para calcular taxas, e mantém o
histórico da sessão em memória. Chamadas podem vir de threads diferentes (pywebview),
por isso tudo passa por um lock.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

import psutil

from ..core.logging_setup import get_logger

log = get_logger("collectors.metrics")

HISTORY_SECONDS = 30 * 60

MIN_CPU_INTERVAL_S = 0.25

SOURCES = {
    "cpu": "psutil.cpu_times (variação entre leituras)",
    "memory": "psutil.virtual_memory",
    "disk_active": "Contador de desempenho \\PhysicalDisk(_Total)\\% Idle Time (PDH)",
    "disk_io": "psutil.disk_io_counters",
    "processes": "psutil.pids",
    "volumes": "psutil.disk_usage",
}


class DiskActivity:
    """% de tempo ativo de todos os discos físicos, como no Gerenciador de Tarefas.

    Usa o nome do contador em inglês (AddEnglishCounter), que funciona em Windows de
    qualquer idioma. A primeira leitura de um contador de taxa não tem valor válido.
    """

    def __init__(self) -> None:
        self.reason: str | None = None
        self._query = None
        self._counter = None
        try:
            import win32pdh

            self._pdh = win32pdh
            self._query = win32pdh.OpenQuery()
            self._counter = win32pdh.AddEnglishCounter(self._query, r"\PhysicalDisk(_Total)\% Idle Time")
            win32pdh.CollectQueryData(self._query)
        except Exception as exc:  # contadores podem estar desativados/corrompidos no sistema
            log.info("Contador de disco indisponível: %s", exc)
            self.reason = "Contador de desempenho do disco indisponível neste Windows."
            self._query = None

    def read(self) -> float | None:
        if self._query is None:
            return None
        try:
            # A coleta feita no __init__ serve de base: esta leitura já é válida.
            self._pdh.CollectQueryData(self._query)
            _type, idle = self._pdh.GetFormattedCounterValue(self._counter, self._pdh.PDH_FMT_DOUBLE)
        except Exception as exc:
            log.info("Leitura do contador de disco falhou: %s", exc)
            self.reason = "Leitura do contador de desempenho do disco falhou."
            return None
        # "% Idle Time" pode passar de 100 com vários discos/filas; limita ao intervalo válido.
        return round(max(0.0, min(100.0, 100.0 - float(idle))), 1)

    def close(self) -> None:
        if self._query is not None:
            try:
                self._pdh.CloseQuery(self._query)
            except Exception:
                pass
            self._query = None


def cpu_percent_between(prev: list[Any], cur: list[Any]) -> list[float]:
    """% de uso por núcleo entre duas leituras de psutil.cpu_times(percpu=True).

    Não usamos psutil.cpu_percent(interval=None): no psutil 7 a leitura anterior é
    guardada por thread, e o pywebview atende cada chamada numa thread nova, o que
    fazia toda leitura retornar 0. Aqui o estado fica no amostrador.
    """
    out = []
    for p, c in zip(prev, cur):
        total = sum(c) - sum(p)
        idle = c.idle - p.idle
        if total <= 0:
            out.append(0.0)
        else:
            out.append(round(max(0.0, min(100.0, (total - idle) / total * 100)), 1))
    return out


def fixed_volumes() -> list[dict[str, Any]]:
    out = []
    for part in psutil.disk_partitions(all=False):
        if "fixed" not in part.opts or not part.fstype:
            continue
        try:
            u = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue  # unidade inacessível: o inventário (system.info) explica o motivo
        out.append({
            "mountpoint": part.mountpoint,
            "total_bytes": u.total,
            "free_bytes": u.free,
            "percent_used": u.percent,
        })
    return out


class MetricsSampler:
    def __init__(self, history_seconds: int = HISTORY_SECONDS) -> None:
        self._lock = threading.Lock()
        self._history_seconds = history_seconds
        self._history: deque[dict[str, Any]] = deque()
        self._first = True
        self._prev_cpu = psutil.cpu_times(percpu=True)  # base para a primeira leitura
        self._prev_io = psutil.disk_io_counters()
        self._prev_t = time.monotonic()
        self._disk = DiskActivity()

    def sample(self) -> dict[str, Any]:
        with self._lock:
            return self._sample_locked()

    def history(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history)

    def _sample_locked(self) -> dict[str, Any]:
        # Só na primeira leitura: logo após criar o amostrador, o intervalo é curto demais
        # para uma taxa confiável. Nas demais, o intervalo vem do ritmo da interface (≥ 1 s).
        if self._first:
            self._first = False
            wait = MIN_CPU_INTERVAL_S - (time.monotonic() - self._prev_t)
            if wait > 0:
                time.sleep(wait)
        now_mono = time.monotonic()
        now = time.time()
        unavailable: dict[str, str] = {}

        cur_cpu = psutil.cpu_times(percpu=True)
        per_core = cpu_percent_between(self._prev_cpu, cur_cpu)
        self._prev_cpu = cur_cpu
        cpu = round(sum(per_core) / len(per_core), 1) if per_core else None
        if cpu is None:
            unavailable["cpu"] = "Leitura da CPU não retornou dados."

        vm = psutil.virtual_memory()

        elapsed = now_mono - self._prev_t
        io = psutil.disk_io_counters()
        read_bps = write_bps = None
        if io is None or self._prev_io is None:
            unavailable["disk_io"] = "Contadores de E/S de disco indisponíveis."
        elif elapsed > 0:
            read_bps = max(0, int((io.read_bytes - self._prev_io.read_bytes) / elapsed))
            write_bps = max(0, int((io.write_bytes - self._prev_io.write_bytes) / elapsed))
        self._prev_io, self._prev_t = io, now_mono

        disk_active = self._disk.read()
        if disk_active is None:
            unavailable["disk_active"] = self._disk.reason or "Indisponível."

        sample = {
            "t": now,
            "ts": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "cpu": {"percent": cpu, "per_core": [round(c, 1) for c in per_core]},
            "memory": {
                "percent": vm.percent,
                "total_bytes": vm.total,
                "used_bytes": vm.total - vm.available,
                "available_bytes": vm.available,
            },
            "disk": {"active_percent": disk_active, "read_bps": read_bps, "write_bps": write_bps},
            "processes": len(psutil.pids()),
            "uptime_seconds": int(now - psutil.boot_time()),
            "volumes": fixed_volumes(),
            "unavailable": unavailable,
            "sources": SOURCES,
        }

        self._history.append({"t": now, "cpu": cpu, "ram": vm.percent, "disk": disk_active})
        cutoff = now - self._history_seconds
        while self._history and self._history[0]["t"] < cutoff:
            self._history.popleft()
        return sample

    def close(self) -> None:
        self._disk.close()
