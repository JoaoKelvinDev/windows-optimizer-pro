"""Desempenho (Etapa 3C): medição, eventos, energia, gargalos e métodos RPC. Somente leitura."""

from __future__ import annotations

import time
from collections import namedtuple
from datetime import datetime, timedelta, timezone

import pytest

from wop_engine.analyzers import findings as F
from wop_engine.analyzers import performance as an
from wop_engine.collectors import perf as col
from wop_engine.collectors import sysevents as ev
from wop_engine.collectors._ntprocess import NtProcess
from wop_engine.core import errors
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_perf as m
from wop_engine.rpc import methods_scan

GB = 1024**3
MB = 1024**2
CT = namedtuple("CT", "user system idle")
VM = namedtuple("VM", "percent available total")


# --------------------------------------------------------------------------- medição com fontes falsas


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def proc(pid, name, cpu_s, ws=100 * MB, priv=100 * MB, io=0, handles=100):
    return NtProcess(pid=pid, ppid=1, name=name, create_time=1000.0 + pid, cpu_seconds=cpu_s, working_set=ws, threads=1,
                     session_id=1, private_bytes=priv, io_read_bytes=io, io_write_bytes=0, handles=handles)


def fake_measurement(duration=10, interval=2, *, busy=0.9, ram=50.0, commit=(40, 100), counters=None, procs=None):
    clock = FakeClock()
    state = {"tick": 0}

    def cpu_times():
        k = state["tick"]
        # 2 núcleos; a cada amostra cada núcleo soma `interval` s, dos quais `busy` ocupados
        return [CT(user=k * interval * busy, system=0, idle=k * interval * (1 - busy))] * 2

    def snapshot():
        k = state["tick"]
        state["tick"] += 1
        return (procs or default_procs)(k, interval)

    class Pdh:
        reasons = {}

        def read(self):
            return counters or {"disk_idle": 90.0, "disk_queue": 0.1, "pages_input": 10.0}

        def close(self):
            pass

    meas = col.Measurement(duration, interval_s=interval, snapshot=snapshot, cpu_times=cpu_times,
                           memory=lambda: VM(ram, 4 * GB, 16 * GB), commit=lambda: (commit[0] * MB, commit[1] * MB),
                           counters=Pdh, clock=clock, sleep=clock.sleep)
    meas.start()
    meas.join(10)
    assert meas.state == "done", meas.error
    return meas


def default_procs(k, interval):
    # jogo.exe usa 1 núcleo inteiro (50% do total de 2); app.exe cresce 60 MB por amostra
    return [proc(0, "System Idle Process", 0), proc(10, "jogo.exe", k * interval * 1.0, io=k * 20 * MB),
            proc(11, "app.exe", k * 0.1, priv=100 * MB + k * 60 * MB), proc(12, "app.exe", k * 0.1)]


def test_measurement_samples_and_process_aggregation():
    meas = fake_measurement()
    r = meas.result
    assert len(r["samples"]) == 5 and r["period_s"] == 10
    s = r["samples"][0]
    assert s["cpu"] == 90.0 and s["ram"] == 50.0 and s["commit_pct"] == 40.0 and s["disk"] == 10.0
    assert s["top_cpu"][0] == ["jogo.exe", 50.0]
    top = r["processes"]["by_cpu"][0]
    assert top["name"] == "jogo.exe" and top["cpu_avg"] == 50.0
    app = next(p for p in r["processes"]["by_cpu"] if p["name"] == "app.exe")
    assert app["instances"] == 2 and app["memory_avg_bytes"] == 200 * MB
    assert r["processes"]["by_io"][0]["name"] == "jogo.exe" and r["processes"]["by_io"][0]["io_bps_avg"] == 10 * MB
    g = r["processes"]["memory_growth"][0]
    assert g["name"] == "app.exe" and g["pid"] == 11 and g["growth_bytes"] == 5 * 60 * MB - 60 * MB


def test_measurement_cancel_and_progress():
    clock = FakeClock()
    meas = col.Measurement(60, snapshot=lambda: [], cpu_times=lambda: [CT(0, 0, 0)], memory=lambda: VM(1, 1, 1),
                           commit=lambda: None, counters=lambda: None, clock=clock,
                           sleep=lambda s: (meas.cancel(), clock.sleep(s)))
    meas.start()
    meas.join(5)
    assert meas.state == "cancelled" and meas.result is None
    assert meas.progress()["state"] == "cancelled"


def test_measurement_never_touches_processes():
    # A medição só lê o instantâneo: não recebe nenhuma função capaz de alterar processos.
    import inspect
    src = inspect.getsource(col)
    for forbidden in ("terminate", "kill", "suspend", "nice(", "SetPriorityClass", "TerminateProcess"):
        assert forbidden not in src


# --------------------------------------------------------------------------- gargalos da medição


def report(samples, period=120, interval=2, procs=None, kinds=None):
    return {"samples": samples, "period_s": period, "interval_s": interval, "disk_kinds": kinds or [],
            "processes": procs or {"by_cpu": [], "by_memory": [], "by_io": [], "memory_growth": []}}


def S(cpu=10, ram=50, commit=40, disk=5, queue=0.1, pages=10, core=None, avail=8 * GB):
    return {"cpu": cpu, "cpu_max_core": core if core is not None else cpu, "ram": ram, "commit_pct": commit, "disk": disk,
            "disk_queue": queue, "pages_input": pages, "available_bytes": avail}


def ids(items):
    return [i["id"] for i in items]


def test_idle_machine_has_no_bottlenecks():
    assert an.analyze_measurement(report([S()] * 60)) == []
    assert an.analyze_measurement(None) == [] and an.analyze_measurement(report([])) == []


def test_cpu_sustained_with_culprit_and_confidence():
    procs = {"by_cpu": [{"name": "MsMpEng.exe", "cpu_avg": 40, "cpu_max": 90, "instances": 1}], "by_memory": [], "by_io": [], "memory_growth": []}
    out = an.analyze_measurement(report([S(cpu=95)] * 60, procs=procs))
    cpu = out[0]
    assert cpu["id"] == "cpu_sustained" and cpu["priority"] == 1 and cpu["impact"] == "high" and cpu["confidence"] == "high"
    assert "MsMpEng.exe" in cpu["cause"] and "antivírus" in cpu["cause"]
    # medição curta: mesma conclusão com confiança menor
    short = an.analyze_measurement(report([S(cpu=95)] * 5, period=10))
    assert short[0]["confidence"] == "low"
    # picos curtos não disparam
    assert "cpu_sustained" not in ids(an.analyze_measurement(report([S(cpu=95)] * 10 + [S(cpu=20)] * 50)))


def test_single_core_and_process_hog_are_separate():
    out = an.analyze_measurement(report([S(cpu=20, core=100)] * 60))
    assert ids(out) == ["single_core"] and out[0]["kind"] == "info"
    procs = {"by_cpu": [{"name": "render.exe", "cpu_avg": 30, "cpu_max": 60, "instances": 1}], "by_memory": [], "by_io": [], "memory_growth": []}
    out = an.analyze_measurement(report([S(cpu=40)] * 60, procs=procs))
    assert ids(out) == ["process_cpu:render.exe"] and out[0]["screen"] == "processes"


def test_ram_needs_corroboration():
    # só uso alto: informativo, não "falta de memória"
    out = an.analyze_measurement(report([S(ram=92)] * 60))
    assert ids(out) == ["ram_busy"] and out[0]["kind"] == "info" and out[0]["priority"] == 3
    # uso alto + memória confirmada alta + leitura de páginas: pressão com confiança alta
    out = an.analyze_measurement(report([S(ram=92, commit=95, pages=3000)] * 60))
    assert ids(out) == ["ram_pressure"] and out[0]["priority"] == 1 and out[0]["confidence"] == "high"
    # um sinal só: prioridade média e confiança rebaixada
    out = an.analyze_measurement(report([S(ram=92, commit=95)] * 60))
    assert out[0]["id"] == "ram_pressure" and out[0]["priority"] == 2 and out[0]["confidence"] == "medium"


def test_disk_busy_corroboration():
    out = an.analyze_measurement(report([S(disk=99, queue=0.5)] * 60))
    assert ids(out) == ["disk_busy"] and out[0]["priority"] == 2 and out[0]["confidence"] == "medium"
    out = an.analyze_measurement(report([S(disk=99, queue=0.5)] * 60, kinds=["HDD"]))
    assert out[0]["priority"] == 1 and "SSD" in out[0]["recommendation"]
    out = an.analyze_measurement(report([S(disk=99, queue=3)] * 60))
    assert out[0]["impact"] == "high" and out[0]["confidence"] == "high"


def test_memory_growth_thresholds():
    g = lambda grow, start=500 * MB: {"name": "x.exe", "pid": 7, "private_start_bytes": start, "private_end_bytes": start + grow,  # noqa: E731
                                     "growth_bytes": grow, "handles": 10}
    procs = lambda *gs: {"by_cpu": [], "by_memory": [], "by_io": [], "memory_growth": list(gs)}  # noqa: E731
    assert ids(an.analyze_measurement(report([S()] * 60, procs=procs(g(300 * MB))))) == ["memory_growth:x.exe:7"]
    assert an.analyze_measurement(report([S()] * 60, procs=procs(g(100 * MB)))) == []        # pouco
    assert an.analyze_measurement(report([S()] * 60, procs=procs(g(300 * MB, 3 * GB)))) == []  # pouco em proporção
    assert an.analyze_measurement(report([S()] * 15, period=30, procs=procs(g(300 * MB)))) == []  # medição curta


def test_no_percent_gain_promises():
    samples = [S(cpu=95, ram=95, commit=95, pages=3000, disk=99, queue=3)] * 60
    for i in an.analyze_measurement(report(samples, kinds=["HDD"])):
        text = " ".join([i["recommendation"], i["cause"], i["problem"]]).lower()
        assert "mais rápido" not in text and "ganho de" not in text
        assert i["impact"] in ("high", "medium", "low")


# --------------------------------------------------------------------------- eventos


def xml_event(provider, eid, when, data=None, level=2, named=True):
    items = "".join(f'<Data Name="{k}">{v}</Data>' if named else f"<Data>{v}</Data>" for k, v in (data or {}).items())
    return (f'<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System><Provider Name="{provider}"/>'
            f'<EventID>{eid}</EventID><Level>{level}</Level><TimeCreated SystemTime="{when}"/></System>'
            f"<EventData>{items}</EventData></Event>")


def test_event_xml_parsing():
    e = ev._parse(xml_event("Service Control Manager", 7009, "2026-12-03T02:29:15.1606330Z", {"param1": "30000", "param2": "BcastDVRUserService_c9e73"}))
    assert e["provider"] == "Service Control Manager" and e["id"] == 7009 and e["level"] == 2
    assert e["time"] == datetime(2026, 12, 3, 2, 29, 15, 160633, tzinfo=timezone.utc)
    assert ev._subject("service_failure", e) == "BcastDVRUserService"
    a = ev._parse(xml_event("Application Error", 1000, "2026-12-01T10:00:00Z", {"a": "jogo.exe", "b": "1.0"}, named=False))
    assert ev._subject("app_crash", a) == "jogo.exe"


def E(provider, eid, minutes, **data):
    return {"provider": provider, "id": eid, "time": datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(minutes=minutes),
            "level": 2, "data": {k: str(v) for k, v in data.items()}, "params": [str(v) for v in data.values()]}


def test_problem_summary_dedupes_shutdowns_and_ranks_subjects():
    events = [E("Microsoft-Windows-Kernel-Power", 41, 0), E("EventLog", 6008, 1), E("Microsoft-Windows-Kernel-Power", 41, 600),
              E("Application Error", 1000, 5, param1="a.exe"), E("Application Error", 1000, 6, param1="a.exe"),
              E("Application Error", 1000, 7, param1="b.exe"), E("Microsoft-Windows-WHEA-Logger", 18, 9),
              E("Microsoft-Windows-WHEA-Logger", 19, 9), E("Some-Other", 1, 1)]
    s = ev.summarize_problems(events)
    cats = {c["id"]: c for c in s["categories"]}
    assert cats["unexpected_shutdown"]["count"] == 2  # 41 + 6008 do mesmo desligamento contam uma vez
    assert cats["app_crash"]["top"] == [{"name": "a.exe", "count": 2}, {"name": "b.exe", "count": 1}]
    assert cats["whea_fatal"]["count"] == 1 and cats["whea_corrected"]["count"] == 1
    assert [c["id"] for c in s["categories"]] == ["unexpected_shutdown", "whea_fatal", "whea_corrected", "app_crash"]


def test_boot_pairing_from_system_log():
    events = [E("Microsoft-Windows-Kernel-General", 12, 0), E("Microsoft-Windows-Kernel-Boot", 27, 0, BootType=0),
              E("Microsoft-Windows-Winlogon", 7001, 0.5),
              E("Microsoft-Windows-Kernel-General", 12, 100), E("Microsoft-Windows-Kernel-Boot", 27, 100, BootType=1),
              E("Microsoft-Windows-Winlogon", 7001, 103), E("Microsoft-Windows-Winlogon", 7001, 200),  # 2º logon do mesmo boot
              E("Microsoft-Windows-Kernel-General", 12, 300)]  # sem logon ainda
    boots = ev.boots_from_system_log(events)
    assert [b["to_logon_s"] for b in boots] == [None, 180.0, 30.0]
    assert boots[1]["type"] == 1 and "Rápida" in boots[1]["type_label"]


def test_collect_boot_falls_back_when_official_log_denied():
    def q(channel, xpath):
        if channel.startswith("Microsoft-Windows-Diagnostics-Performance"):
            raise ev.AccessDenied(channel)
        return [E("Microsoft-Windows-Kernel-General", 12, 0), E("Microsoft-Windows-Winlogon", 7001, 3)]
    b = ev.collect_boot(q)
    assert b["source"] == "system_log" and "administrador" in b["official_reason"]
    assert b["system_boots"][0]["to_logon_s"] == 180.0 and b["fast_startup"] is None


def test_collect_boot_uses_official_log_with_degraders():
    def q(channel, xpath):
        if channel.startswith("Microsoft-Windows-Diagnostics-Performance"):
            return [E("x", 100, 0, BootTime=95000, MainPathBootTime=40000, BootPostBootTime=55000),
                    E("x", 101, 0, Name="steam.exe", FriendlyName="Steam", DegradationTime=8000)]
        return []
    b = ev.collect_boot(q)
    assert b["source"] == "diagnostics" and b["boots"][0]["boot_s"] == 95.0
    assert b["degraders"][0]["name"] == "Steam" and b["degraders"][0]["kind"] == "aplicativo"
    out = an.analyze_boot(b)
    assert ids(out) == ["boot_slow", "boot_degrader:Steam"] and out[0]["confidence"] == "high"


def _official(boot_s, degraders, boot_count=10):
    return {"source": "diagnostics", "boots": [{"boot_s": boot_s}] * min(boot_count, 10), "boot_count": boot_count,
            "degraders": [{"name": n, "file": f, "path": p, "degradation_s": s} for n, f, p, s in degraders]}


RIOT = ("Riot Client", "RiotClientServices.exe", r"C:\Riot Games\Riot Client\RiotClientServices.exe", 80.0)
DEFENDER = ("Defender", "MsMpEng.exe", r"C:\ProgramData\Microsoft\Windows Defender\Platform\4.18\MsMpEng.exe", 90.0)
SVCHOST = ("Host", "svchost.exe", r"C:\Windows\System32\svchost.exe", 90.0)


def test_boot_degraders_are_only_info_when_boot_is_fast():
    out = an.analyze_boot(_official(59.0, [RIOT, DEFENDER, SVCHOST]))
    assert len(out) == 3 and {b["kind"] for b in out} == {"info"} and {b["priority"] for b in out} == {3}
    assert "nenhuma ação" in out[0]["recommendation"]


def test_boot_degraders_slow_boot_uses_average_and_skips_windows_components():
    small = ("Pequeno", "p.exe", r"D:\p\p.exe", 20.0)  # 2 s por inicialização, embora some 20 s
    out = {b["id"]: b for b in an.analyze_boot(_official(120.0, [DEFENDER, SVCHOST, small, RIOT]))}
    assert out["boot_degrader:Riot Client"]["kind"] == "attention" and out["boot_degrader:Riot Client"]["priority"] == 2
    assert "8,0 s" in out["boot_degrader:Riot Client"]["evidence"][0]
    assert out["boot_degrader:Pequeno"]["kind"] == "attention" and out["boot_degrader:Pequeno"]["priority"] == 3
    for name in ("Defender", "Host"):
        assert out[f"boot_degrader:{name}"]["kind"] == "info" and "não precisa" in out[f"boot_degrader:{name}"]["recommendation"]


def test_boot_average_uses_all_boots_not_only_the_listed_ones():
    out = an.analyze_boot(_official(120.0, [RIOT], boot_count=40))
    assert out[1]["priority"] == 3 and "2,0 s" in out[1]["evidence"][0]


@pytest.mark.parametrize("file, path, expected", [
    ("svchost.exe", None, True), ("x.exe", r"\Device\HarddiskVolume3\Windows\System32\x.exe", True),
    ("x.exe", r"C:\Windows\SysWOW64\x.exe", True), ("x.exe", r"C:\Jogos\Windows\System32\x.exe", False),
    ("RiotClientServices.exe", None, False), (None, None, False)])
def test_boot_component_detection(file, path, expected):
    assert an._is_boot_component({"file": file, "path": path}) is expected


def test_collect_problems_reports_log_errors():
    def q(channel, xpath):
        if channel == "Application":
            raise ev.AccessDenied(channel)
        return []
    p = ev.collect_problems(q)
    assert p["categories"] == [] and p["errors"] == ["Log Application exige administrador."]


def test_event_bottlenecks():
    probs = {"days": 7, "categories": [
        {"id": "bugcheck", "label": "", "count": 1, "last": "2026-12-01T00:00:00+00:00"},
        {"id": "disk", "label": "", "count": 2, "last": None},
        {"id": "whea_corrected", "label": "", "count": 3, "last": None},
        {"id": "app_crash", "label": "", "count": 4, "last": None, "top": [{"name": "a.exe", "count": 4}, {"name": "b.exe", "count": 1}]},
        {"id": "service_failure", "label": "", "count": 6, "last": None, "top": [{"name": "svc", "count": 6}]},
    ]}
    out = an.analyze_events(probs)
    assert ids(out) == ["events:bugcheck", "events:disk", "events:app_crash:a.exe", "events:service_failure"]
    disk = out[1]
    assert disk["confidence"] == "medium" and "não significa que o disco está com defeito" in disk["recommendation"]


def test_boot_estimate_is_low_confidence():
    b = {"source": "system_log", "system_boots": [{"to_logon_s": 150.0}, {"to_logon_s": 130.0}, {"to_logon_s": 20.0}]}
    out = an.analyze_boot(b)
    assert out[0]["id"] == "boot_slow" and out[0]["confidence"] == "low"
    assert an.analyze_boot({"source": "system_log", "system_boots": [{"to_logon_s": 30.0}]}) == []


def test_power_rules():
    bat = {"present": True, "plugged_in": False, "wear_percent": 45.0, "design_mwh": 50000, "full_mwh": 27500, "cycles": 600}
    out = an.analyze_power({"plan": {"mode": "best_performance", "mode_label": "Máximo desempenho", "scheme_name": "Equilibrado"}, "battery": bat})
    assert ids(out) == ["battery_wear", "power_mode_battery"] and out[0]["priority"] == 2
    out = an.analyze_power({"plan": {"mode": "efficiency", "scheme_name": "Equilibrado"}, "battery": {"present": False}})
    assert ids(out) == ["power_saver"] and out[0]["kind"] == "attention"
    assert an.analyze_power({"plan": {"mode": "balanced"}, "battery": {"present": True, "plugged_in": True, "wear_percent": 5.0}}) == []


def test_analyze_orders_by_priority():
    out = an.analyze(report([S(ram=92)] * 60), problems={"days": 7, "categories": [{"id": "bugcheck", "label": "", "count": 1, "last": None}]},
                     volumes=[{"mountpoint": "C:\\", "free_bytes": 2 * GB, "total_bytes": 500 * GB}])
    assert ids(out) == ["events:bugcheck", "low_space:C:\\", "ram_busy"]


def test_performance_findings_skip_low_space():
    items = an.analyze(report([S(cpu=95)] * 60), volumes=[{"mountpoint": "C:\\", "free_bytes": GB, "total_bytes": 500 * GB}])
    fs = F.performance_findings(items)
    assert [f["target_id"] for f in fs] == ["cpu_sustained"]
    assert fs[0]["data"]["kind"] == "attention" and fs[0]["data"]["priority"] == 1 and fs[0]["data"]["screen"] == "performance"


# --------------------------------------------------------------------------- RPC


SYSTEM = {"problems": {"days": 7, "categories": [], "errors": []}, "boot": {"source": None, "system_boots": []},
          "power": {"plan": {}, "battery": {"present": False}}, "volumes": [], "disk_kinds": ["NVMe"]}


@pytest.fixture
def fake_rpc(monkeypatch):
    monkeypatch.setattr(m, "_current", None)
    monkeypatch.setattr(m, "system_snapshot", lambda: SYSTEM)
    real = col.Measurement

    def factory(duration_s, on_done=None):
        clock = FakeClock()
        return real(duration_s, interval_s=2, snapshot=lambda: [proc(10, "a.exe", clock.t)], cpu_times=lambda: [CT(clock.t, 0, clock.t)],
                    memory=lambda: VM(50, 8 * GB, 16 * GB), commit=lambda: None, counters=lambda: None, clock=clock,
                    sleep=clock.sleep, on_done=on_done)

    monkeypatch.setattr(m.col, "Measurement", factory)


def wait():
    for _ in range(200):
        s = m.measure_status()
        if s["state"] != "running":
            return s
        time.sleep(0.02)
    raise AssertionError("medição não terminou")


def test_rpc_measure_saves_report(fake_rpc):
    assert m.measure_status() == {"state": "none"} and m.last() == {"report": None}
    resp = dispatch({"jsonrpc": "2.0", "id": 1, "method": "perf.measure_start", "params": {"duration_s": 30}})
    assert "result" in resp, resp
    s = wait()
    assert s["state"] == "done" and s["report"]["measurement"]["disk_kinds"] == ["NVMe"] and s["report"]["source"] == "manual"
    last = m.last()["report"]
    assert len(last["measurement"]["samples"]) == 15 and last["source"] == "manual"
    h = m.history()["runs"]
    assert len(h) == 1 and h[0]["summary"]["cpu_avg"] == 50.0 and h[0]["summary"]["samples"] == 15
    assert m.get(h[0]["id"])["report"]["bottlenecks"] == last["bottlenecks"]


def test_rpc_keeps_last_10(fake_rpc, monkeypatch):
    monkeypatch.setattr(m, "KEEP_RUNS", 2)
    for _ in range(3):
        m.measure_start(30)
        wait()
    assert len(m.history()["runs"]) == 2


def test_rpc_validation_and_one_at_a_time(monkeypatch):
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "perf.measure_start", "params": {"duration_s": 7}})
    assert r["error"]["code"] == errors.INVALID_PARAMS
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "perf.get", "params": {"run_id": 999}})
    assert r["error"]["code"] == errors.INVALID_PARAMS

    class Busy:
        state = "running"

        def cancel(self):
            self.cancelled = True

    busy = Busy()
    monkeypatch.setattr(m, "_current", busy)
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "perf.measure_start", "params": {"duration_s": 30}})
    assert r["error"]["code"] == errors.INVALID_PARAMS
    assert m.measure_cancel() == {"cancelling": True} and busy.cancelled


def test_rpc_system_snapshot(monkeypatch):
    monkeypatch.setattr(m, "system_snapshot", lambda: {**SYSTEM, "volumes": [{"mountpoint": "D:\\", "free_bytes": GB, "total_bytes": 100 * GB}]})
    r = m.system()
    assert r["measurement"] is None and ids(r["bottlenecks"]) == ["low_space:D:\\"]


def test_full_scan_measures_first():
    steps = [s.id for s in methods_scan.build_steps(False)]
    assert steps[0] == "performance" and steps[-1] == "recommendations"
