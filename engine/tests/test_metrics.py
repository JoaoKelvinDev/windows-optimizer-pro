"""Etapa 2A: métricas em tempo real, alertas e configurações."""

from __future__ import annotations

import time
from contextlib import closing

import psutil
import pytest

from wop_engine.analyzers import realtime
from wop_engine.collectors import metrics as mt
from wop_engine.core import db, errors, settings
from wop_engine.rpc import dispatch


def rpc(method, params=None):
    req = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        req["params"] = params
    return dispatch(req)


# ------------------------------------------------------------------ máquina real

def test_real_sample_values():
    s = mt.MetricsSampler()
    time.sleep(0.3)
    sample = s.sample()
    assert 0 <= sample["cpu"]["percent"] <= 100
    assert len(sample["cpu"]["per_core"]) == psutil.cpu_count()
    assert sample["memory"]["total_bytes"] == psutil.virtual_memory().total
    assert 0 < sample["memory"]["percent"] <= 100
    assert sample["processes"] > 10
    assert any(v["mountpoint"].upper().startswith("C:") for v in sample["volumes"])
    # disco: valor real OU motivo explícito — nunca os dois ausentes
    active = sample["disk"]["active_percent"]
    assert (active is not None and 0 <= active <= 100) or "disk_active" in sample["unavailable"]
    s.close()


def test_cpu_reading_works_from_new_threads():
    """Regressão: o pywebview chama cada método numa thread nova; a CPU não pode zerar."""
    import threading

    stop = threading.Event()

    def burn():
        while not stop.is_set():
            pass

    burner = threading.Thread(target=burn, daemon=True)
    burner.start()
    s = mt.MetricsSampler()
    readings = []
    try:
        for _ in range(3):
            time.sleep(0.5)
            th = threading.Thread(target=lambda: readings.append(s.sample()["cpu"]["percent"]))
            th.start()
            th.join()
    finally:
        stop.set()
        s.close()
    # uma thread ocupando 100% de um núcleo deve aparecer em todas as leituras
    assert all(r > 0 for r in readings), readings


def test_cpu_percent_between():
    from collections import namedtuple

    T = namedtuple("T", "user system idle")  # iterável, como os tempos do psutil
    prev = [T(user=10, system=5, idle=85), T(user=0, system=0, idle=100)]
    cur = [T(user=30, system=15, idle=105), T(user=0, system=0, idle=100)]
    # núcleo 1: total +50, ocioso +20 → 60%; núcleo 2: sem variação → 0
    assert mt.cpu_percent_between(prev, cur) == [60.0, 0.0]


def test_history_grows_and_is_pruned():
    s = mt.MetricsSampler(history_seconds=1)
    s.sample()
    time.sleep(1.2)
    s.sample()
    assert len(s.history()) == 1  # a amostra mais antiga que 1 s foi descartada
    s.close()


def test_sampling_is_light():
    """Spec 15: não consumir recursos em excesso. Uma amostra deve custar pouco."""
    s = mt.MetricsSampler()
    s.sample()
    started = time.perf_counter()
    for _ in range(10):
        s.sample()
    per_sample_ms = (time.perf_counter() - started) * 100
    assert per_sample_ms < 150, f"{per_sample_ms:.0f} ms por amostra"
    s.close()


def test_disk_counter_failure_is_reported(monkeypatch):
    s = mt.MetricsSampler()
    s._disk.close()
    s._disk.reason = "Contador de desempenho do disco indisponível neste Windows."
    sample = s.sample()
    assert sample["disk"]["active_percent"] is None
    assert "indisponível" in sample["unavailable"]["disk_active"]
    assert sample["cpu"]["percent"] is not None  # o resto continua


def test_rpc_sample_and_history():
    r = rpc("metrics.sample")["result"]
    assert {"sample", "alerts"} <= set(r)
    assert len(rpc("metrics.history")["result"]["points"]) >= 1


# ------------------------------------------------------------------ alertas

def series(metric, values, step=2.0, end=1000.0):
    start = end - step * (len(values) - 1)
    return [{"t": start + i * step, "cpu": None, "ram": None, "disk": None, metric: v} for i, v in enumerate(values)]


def test_sustained_cpu_triggers_with_evidence():
    h = series("cpu", [95, 97, 99, 93, 96, 98, 94, 95, 96, 97, 99, 95, 96, 92, 98, 97])  # 30 s
    alerts = realtime.evaluate(h, [], now=1000.0)
    assert [a["id"] for a in alerts] == ["sustained.cpu"]
    ev = alerts[0]["evidence"]
    assert ev["min_percent"] == 92 and ev["max_percent"] == 99 and ev["samples"] == 16
    assert "não indica" in alerts[0]["note"]


def test_single_spike_does_not_alert():
    h = series("cpu", [20, 30, 100, 25, 20, 30, 20, 25, 30, 20, 20, 25, 30, 20, 20, 25])
    assert realtime.evaluate(h, [], now=1000.0) == []


def test_short_high_period_does_not_alert():
    h = series("cpu", [95, 96, 97, 98])  # só 6 s
    assert realtime.evaluate(h, [], now=1000.0) == []


def test_missing_values_do_not_alert():
    h = series("disk", [None] * 20)
    assert realtime.evaluate(h, [], now=1000.0) == []


@pytest.mark.parametrize(
    "free_gb,total_gb,expected",
    [(200, 500, None), (40, 500, "warning"), (20, 500, "critical"), (4, 40, "warning"), (30, 64, None)],
)
def test_low_space(free_gb, total_gb, expected):
    gb = 1024**3
    vol = {"mountpoint": "C:\\", "free_bytes": free_gb * gb, "total_bytes": total_gb * gb, "percent_used": 0}
    alerts = realtime.evaluate([], [vol], now=0)
    assert (alerts[0]["severity"] if alerts else None) == expected


# ------------------------------------------------------------------ configurações

def test_settings_defaults_and_set():
    with closing(db.open_database()) as conn:
        assert settings.get_all(conn)["dashboard.refresh_seconds"] == 2
        assert settings.set_value(conn, "dashboard.refresh_seconds", 5)["dashboard.refresh_seconds"] == 5
        assert settings.get_all(conn)["dashboard.refresh_seconds"] == 5


@pytest.mark.parametrize("key,value", [("dashboard.refresh_seconds", 0), ("dashboard.refresh_seconds", 3),
                                        ("dashboard.refresh_seconds", True), ("nao.existe", 1)])
def test_settings_rejects_invalid(key, value):
    resp = rpc("settings.set", {"key": key, "value": value})
    assert resp["error"]["code"] == errors.INVALID_PARAMS


def test_settings_corrupted_value_falls_back_to_default():
    with closing(db.open_database()) as conn:
        conn.execute("INSERT INTO settings VALUES ('dashboard.refresh_seconds', '999', 'x')")
        conn.commit()
        assert settings.get_all(conn)["dashboard.refresh_seconds"] == 2
