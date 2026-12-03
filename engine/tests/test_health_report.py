"""Etapa 3D: índice de saúde, recomendações, gravação na análise completa e relatório HTML."""

from __future__ import annotations

import time

import pytest

from wop_engine.analyzers import findings as F
from wop_engine.analyzers import health
from wop_engine.analyzers.full_scan import Step, StepResult
from wop_engine.core import errors
from wop_engine.recommender import recommend
from wop_engine.reports import html as report_html
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_report as rep
from wop_engine.rpc import methods_scan as m

GB = 1024**3


# --------------------------------------------------------------------------- índice de saúde


def perf_step(events=None, bottlenecks=(), repeated=0, evaluated=True, status="completed"):
    return {"status": status, "summary": {"events": events or {}, "events_evaluated": evaluated, "repeated_app_failures": repeated,
                                          "bottlenecks": list(bottlenecks)}}


def healthy_steps(**over):
    steps = {"performance": perf_step(), "system": {"status": "completed", "summary": {}},
             "processes": {"status": "completed"}, "startup": {"status": "completed"}, "services": {"status": "completed"},
             "cleanup": {"status": "completed", "summary": {"by_risk": {"low": GB}}}}
    steps.update(over)
    return steps


SYSTEM = {"system_drive": "C:\\", "volumes": [{"mountpoint": "C:\\", "free_bytes": 200 * GB, "total_bytes": 500 * GB}]}


def dims(h):
    return {d["id"]: d for d in h["dimensions"]}


def test_healthy_computer_scores_100():
    h = health.compute(steps=healthy_steps(), findings=[], system=SYSTEM)
    assert h["score"] == 100 and h["band"] == "good" and not h["partial"] and h["methodology_version"] == 1
    assert sum(d["max"] for d in h["dimensions"]) == 100
    assert "temperatura" in h["not_covered"]


def test_stability_penalties_and_cap():
    h = health.compute(steps=healthy_steps(performance=perf_step({"bugcheck": 1, "unexpected_shutdown": 2, "disk": 1}, repeated=1)),
                       findings=[], system=SYSTEM)
    st = dims(h)["stability"]
    assert st["penalty"] == 10 + 8 + 8 + 2 and h["score"] == 72 and h["band"] == "fair"
    assert any("tela(s) azul(is)" in i["reason"] for i in st["items"])
    # teto da dimensão: 30
    h = health.compute(steps=healthy_steps(performance=perf_step({"bugcheck": 5, "whea_fatal": 3, "disk": 9, "unexpected_shutdown": 9})),
                       findings=[], system=SYSTEM)
    assert dims(h)["stability"]["penalty"] == 30 and h["score"] == 70


def test_performance_points_by_priority_and_confidence():
    bs = [{"id": "cpu_sustained", "priority": 1, "confidence": "high", "kind": "attention", "title": "CPU"},
          {"id": "ram_pressure", "priority": 2, "confidence": "low", "kind": "attention", "title": "RAM"},
          {"id": "ram_busy", "priority": 3, "confidence": "high", "kind": "info", "title": "info não conta"},
          {"id": "events:bugcheck", "priority": 1, "confidence": "high", "kind": "attention", "title": "conta na estabilidade"}]
    h = health.compute(steps=healthy_steps(performance=perf_step(bottlenecks=bs)), findings=[], system=SYSTEM)
    assert dims(h)["performance"]["penalty"] == 12.5 and h["score"] == 88  # 10 + 5/2


@pytest.mark.parametrize("free_gb, total_gb, penalty", [(200, 500, 0), (70, 500, 5), (40, 500, 12), (4, 500, 20), (1.5, 20, 20)])
def test_storage_thresholds(free_gb, total_gb, penalty):
    sysinfo = {"system_drive": "C:\\", "volumes": [{"mountpoint": "C:\\", "free_bytes": free_gb * GB, "total_bytes": total_gb * GB}]}
    assert dims(health.compute(steps=healthy_steps(), findings=[], system=sysinfo))["storage"]["penalty"] == penalty


def finding(module, signal, kind="attention"):
    f = F.finding(module, "x", "id", title="t", detail="d", kind=kind, classification="c", risk="low", confidence="high",
                  evidence=["e"], screen=module, extra={"signal": signal})
    return f


def test_integrity_and_maintenance_from_findings():
    fs = ([finding("processes", "location_signature"), finding("startup", "location_signature")]
          + [finding("services", "unknown")] * 7 + [finding("startup", "orphan", "opportunity")] * 5
          + [finding("services", "missing_file", "opportunity")])
    h = health.compute(steps=healthy_steps(cleanup={"status": "completed", "summary": {"by_risk": {"low": 12 * GB}}}), findings=fs, system=SYSTEM)
    d = dims(h)
    assert d["integrity"]["penalty"] == 10 + 5      # 2 × 5 + 7 × 1 limitado a 5
    assert d["maintenance"]["penalty"] == 3 + 1 + 4  # órfãs até 3, serviço sem arquivo, ≥ 10 GB recuperáveis
    assert h["score"] == 100 - 15 - 8


def test_not_evaluated_dimensions_make_partial_index():
    steps = healthy_steps(performance={"status": "failed", "summary": None}, system={"status": "failed"})
    h = health.compute(steps=steps, findings=[], system=None)
    d = dims(h)
    assert not d["stability"]["evaluated"] and not d["performance"]["evaluated"] and not d["storage"]["evaluated"]
    assert h["partial"] and h["not_evaluated"] == ["Estabilidade", "Desempenho", "Armazenamento"] and h["score"] == 100
    # logs de eventos ilegíveis: estabilidade não avaliada, mesmo com eventos parciais
    h = health.compute(steps=healthy_steps(performance=perf_step({"bugcheck": 1}, evaluated=False)), findings=[], system=SYSTEM)
    assert not dims(h)["stability"]["evaluated"] and dims(h)["stability"]["penalty"] == 0


@pytest.mark.parametrize("score, band", [(100, "good"), (85, "good"), (84, "fair"), (70, "fair"), (69, "attention"), (50, "attention"), (49, "critical")])
def test_bands(score, band):
    assert health._band(score)[0] == band


# --------------------------------------------------------------------------- recomendações


def startup_finding(signal, classification="Aplicativo", scope="user"):
    return {"id": 7, **F.finding("startup", "startup_item", "run:x", title="Inicia com o Windows: X", detail="d", kind="opportunity",
                                 classification=classification, risk="low", confidence="high", evidence=["Origem: Run."], screen="startup",
                                 extra={"signal": signal, "name": "X", "scope": scope, "source_kind": "run", "reversal": "Reativar."})}


def test_startup_recommendation_fields():
    r = recommend.build([startup_finding("startup_enabled")])[0]
    for key in ("action", "reason", "evidence", "benefit", "risk", "side_effects", "reversible", "requires_admin",
                "current_state", "target_state", "priority", "how"):
        assert key in r
    assert r["action"] == "Desativar a inicialização automática de X" and r["how"] == "app" and r["finding_id"] == 7
    assert r["current_state"] == "Ativado" and r["target_state"] == "Desativado" and r["reversible"] and not r["requires_admin"]
    assert "não foi medido" in r["benefit"]
    hw = recommend.build([startup_finding("startup_enabled", "Software de hardware", scope="machine")])[0]
    assert "ventoinhas" in hw["side_effects"] and hw["requires_admin"]


def test_attention_items_get_investigation_not_removal():
    r = recommend.build([startup_finding("location_signature")])[0]
    assert r["how"] == "manual" and r["action"].startswith("Investigar") and r["priority"] == 2


def test_info_findings_without_action_are_skipped_and_order_by_priority():
    info = F.finding("processes", "process", "a:1", title="Consumo", detail="d", kind="info", classification="c", risk="low",
                     confidence="medium", evidence=[], screen="processes")
    low = F.finding("cleanup", "cleanup_group", "low_risk", title="2 GB", detail="d", kind="opportunity", classification="c",
                    risk="low", confidence="high", evidence=[], screen="cleanup", extra={"bytes": 2 * GB})
    vol = F.finding("system", "volume", "C:\\", title="Pouco espaço", detail="Restam 3 GB.", kind="attention", classification="c",
                    risk="low", confidence="high", evidence=[], screen="storage")
    recs = recommend.build([info, startup_finding("startup_enabled"), low, vol])
    assert [r["module"] for r in recs] == ["system", "cleanup", "startup"]
    assert "2,0 GB" in recs[1]["action"] and "estimativa" in recs[1]["benefit"]


def test_recycle_bin_is_not_reversible():
    f = F.finding("cleanup", "cleanup_category", "recycle_bin", title="Lixeira com 2,1 GB", detail="d", kind="opportunity",
                  classification="Lixeira", risk="low", confidence="high", evidence=[], screen="cleanup", extra={"bytes": 2 * GB})
    r = recommend.build([f])[0]
    assert r["reversible"] is False and "conferir" in r["action"]


# --------------------------------------------------------------------------- análise completa + relatório


def fake_steps(include_storage):
    def perf(ctx):
        return StepResult(summary={"events": {"bugcheck": 1}, "events_evaluated": True, "repeated_app_failures": 0, "bottlenecks": []})

    def system(ctx):
        m._SYSTEM_CACHE[ctx.scan_id] = {"system_drive": "C:\\", "volumes": [{"mountpoint": "C:\\", "free_bytes": 3 * GB, "total_bytes": 100 * GB}]}
        return StepResult(system={"os": "Windows 11 <Home>", "volumes": []},
                          findings=[F.finding("system", "volume", "C:\\", title="Pouco espaço em C:\\", detail="Restam 3 GB.",
                                              kind="attention", classification="Espaço", risk="low", confidence="high",
                                              evidence=["<script>alert(1)</script>"], screen="storage")])

    def findings(ctx):
        return StepResult(findings=[startup_finding("startup_enabled")])

    return [Step("performance", "P", perf), Step("system", "S", system), Step("processes", "Pr", lambda c: StepResult()),
            Step("startup", "St", lambda c: StepResult()), Step("services", "Sv", lambda c: StepResult()),
            Step("findings", "F", findings), Step("recommendations", "R", m.step_recommendations)]


@pytest.fixture
def scan(monkeypatch):
    monkeypatch.setattr(m, "build_steps", fake_steps)
    monkeypatch.setattr(m, "_current", None)
    m.start()
    for _ in range(300):
        if m.status()["state"] != "running":
            break
        time.sleep(0.02)
    st = m.status()
    assert st["state"] == "completed", st
    return st["scan_id"]


def test_full_scan_saves_health_and_recommendations(scan):
    g = m.get(scan)
    h = g["health"]
    assert h["score"] == 100 - 10 - 20 and h["band"] == "fair"  # tela azul + 3% livre na unidade do Windows
    assert [r["module"] for r in g["recommendations"]] == ["system", "startup"]
    assert g["recommendations"][0]["finding_id"] is not None and g["recommendations"][1]["action"].startswith("Desativar")
    step = next(s for s in g["steps"] if s["id"] == "recommendations")
    assert step["summary"]["score"] == 70 and step["summary"]["recommendations"] == 2


def test_report_html_is_escaped_and_complete(scan):
    out = report_html.render(m.get(scan))
    assert out.startswith("<!DOCTYPE html>") and "<script>" not in out and "&lt;script&gt;" in out
    assert "Windows 11 &lt;Home&gt;" in out
    for text in ("Índice de saúde", "Recomendações (2)", "Estado atual → pretendido", "Etapas da análise", "metodologia v1"):
        assert text in out
    assert "http://" not in out and "https://" not in out  # autocontido


def test_export_html_writes_only_chosen_file(scan, tmp_path, monkeypatch):
    target = tmp_path / "saida" / "meu_relatorio"
    target.parent.mkdir()
    asked = []
    monkeypatch.setattr(rep, "save_dialog", lambda name: (asked.append(name), str(target))[1])
    r = rep.export_html(scan)
    assert r["saved"] == str(target) + ".html" and asked[0].startswith("Relatorio_analise_") and asked[0].endswith(".html")
    assert (tmp_path / "saida" / "meu_relatorio.html").read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    assert sorted(p.name for p in (tmp_path / "saida").iterdir()) == ["meu_relatorio.html"]
    monkeypatch.setattr(rep, "save_dialog", lambda name: None)
    assert rep.export_html(scan) == {"saved": None, "cancelled": True}


def test_report_rpc_validation():
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "report.get", "params": {"scan_id": 999}})
    assert r["error"]["code"] == errors.INVALID_PARAMS
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "report.export_html", "params": {"scan_id": "x"}})
    assert r["error"]["code"] == errors.INVALID_PARAMS


def test_migration_0006_adds_columns():
    from contextlib import closing

    from wop_engine.core import db

    with closing(db.open_database()) as conn:
        rec_cols = {r["name"] for r in conn.execute("PRAGMA table_info(recommendations)")}
        scan_cols = {r["name"] for r in conn.execute("PRAGMA table_info(scans)")}
    assert "data_json" in rec_cols and "health_json" in scan_cols
