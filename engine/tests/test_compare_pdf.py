"""Etapa 5B: comparação de duas análises e exportação em PDF (Edge sem janela)."""

from __future__ import annotations

import copy
import subprocess
from pathlib import Path

import pytest

from wop_engine.analyzers import compare as C
from wop_engine.core import errors
from wop_engine.reports import html as report_html
from wop_engine.reports import pdf as report_pdf
from wop_engine.rpc import dispatch
from wop_engine.rpc import methods_report as rep

GB = 1024**3


def dim(id_, label, cap, penalty=0, items=(), evaluated=True):
    return {"id": id_, "label": label, "max": cap, "penalty": penalty, "evaluated": evaluated, "reason": None,
            "items": [{"points": p, "reason": r} for p, r in items]}


def health(score, band="good", label="Bom", perf_penalty=0, partial=False, version=1):
    return {"score": score, "band": band, "band_label": label, "methodology_version": version, "partial": partial,
            "not_evaluated": ["Desempenho"] if partial else [], "not_covered": ["temperatura"],
            "dimensions": [dim("stability", "Estabilidade", 30, 0),
                           dim("performance", "Desempenho", 25, perf_penalty, [(perf_penalty, "RAM alta")] if perf_penalty else [],
                               evaluated=not partial),
                           dim("storage", "Armazenamento", 20)]}


def step(id_, summary, status="completed"):
    return {"id": id_, "status": status, "duration_ms": 10, "error": None, "summary": summary}


def scan(id_, started, score, *, perf_penalty=0, findings=(), recoverable=GB, failures=10, free=100 * GB, cpu=20.0, **kw):
    return {
        "id": id_, "started_at": started, "status": "completed",
        "system": {"volumes": [{"mountpoint": "C:\\", "free_bytes": free, "total_bytes": 500 * GB}]},
        "steps": [step("performance", {"cpu_avg": cpu, "ram_avg": 70.0, "attention": 1 if perf_penalty else 0,
                                       "events": {"service_failure": failures}, "events_evaluated": True, "repeated_app_failures": 0}),
                  step("startup", {"total": 20, "enabled": 6}),
                  step("cleanup", {"recoverable_bytes": recoverable})],
        "findings": [{"module": m, "target_type": t, "target_id": i, "title": f"Achado {i}", "detail": "d", "kind": "opportunity",
                      "classification": "x", "risk": "low", "confidence": "high", "evidence": ["e"]} for m, t, i in findings],
        "recommendations": [],
        "health": health(score, perf_penalty=perf_penalty, **kw),
    }


OLD = scan(3, "2026-12-07T17:32:00+00:00", 88, perf_penalty=10, findings=[("startup", "entry", "a"), ("cleanup", "rule", "low_risk")],
           recoverable=6 * GB, failures=80, free=90 * GB, cpu=40.0)
NEW = scan(4, "2026-12-09T18:17:00+00:00", 95, findings=[("cleanup", "rule", "low_risk"), ("services", "service", "<b>X</b>")],
           recoverable=2 * GB, failures=53, free=95 * GB, cpu=25.0)


def test_compare_orders_by_date_and_matches_findings():
    r = C.compare(NEW, OLD)  # ordem dos argumentos não importa
    assert r["before"]["id"] == 3 and r["after"]["id"] == 4
    assert r["health"]["before"] == 88 and r["health"]["after"] == 95 and r["health"]["change"] == 7
    perf = next(d for d in r["health"]["dimensions"] if d["id"] == "performance")
    assert perf["change"] == 10 and perf["before_reasons"] == ["RAM alta"] and perf["after_reasons"] == []
    f = r["findings"]
    assert [x["target_id"] for x in f["resolved"]] == ["a"]
    assert [x["target_id"] for x in f["new"]] == ["<b>X</b>"]
    assert [x["target_id"] for x in f["persisting"]] == ["low_risk"]
    assert r["warnings"] == [] and "não prova a causa" in r["note"]


def test_compare_metrics_and_trend():
    m = {x["id"]: x for x in C.compare(OLD, NEW)["metrics"]}
    assert m["service_failures"]["change"] == -27 and m["service_failures"]["trend"] == "better"
    assert m["free:C:\\"]["change"] == 5 * GB and m["free:C:\\"]["trend"] == "better"
    assert m["cleanup_recoverable"]["trend"] is None  # só informa
    assert m["cpu_avg"]["change"] == -15.0 and m["cpu_avg"]["trend"] is None and "momentânea" in m["cpu_avg"]["note"]
    assert m["startup_enabled"]["change"] == 0
    assert "apps_total" not in m  # etapa ausente nas duas: não comparada


def test_steps_not_completed_are_not_compared_and_warned():
    new = copy.deepcopy(NEW)
    new["steps"][2]["status"] = "failed"
    r = C.compare(OLD, new)
    assert "cleanup_recoverable" not in {x["id"] for x in r["metrics"]}
    assert any("cleanup" in w for w in r["warnings"])


def test_partial_index_and_methodology_change_warn():
    new = copy.deepcopy(NEW)
    new["health"] = health(95, partial=True, version=2)
    r = C.compare(OLD, new)
    assert any("metodologia" in w for w in r["warnings"]) and any("parcial" in w for w in r["warnings"])
    perf = next(d for d in r["health"]["dimensions"] if d["id"] == "performance")
    assert perf["change"] is None and perf["after_evaluated"] is False


@pytest.mark.parametrize("a, b, text", [
    (OLD, OLD, "duas análises diferentes"),
    (OLD, {**NEW, "health": None}, "índice de saúde"),
    (OLD, {**NEW, "status": "running"}, "em andamento"),
])
def test_not_comparable(a, b, text):
    with pytest.raises(C.NotComparable, match=text):
        C.compare(a, b)


def test_comparison_html_escaped_and_self_contained():
    out = report_html.render_comparison(C.compare(OLD, NEW))
    assert out.startswith("<!DOCTYPE html>") and "<b>X</b>" not in out and "Achado &lt;b&gt;X&lt;/b&gt;" in out
    for text in ("Comparação de análises", "88", "95", "(+7)", "Não aparecem mais (1)", "Novos (1)", "Continuam (1)",
                 "Falhas de serviços", "−27 · melhorou", "+5,0 GB · melhorou", "size:A4 portrait", "<td class=''>0</td>"):
        assert text in out, text
    assert "<script" not in out and "http://" not in out and "https://" not in out


# --------------------------------------------------------------------------- PDF


class FakeEdge:
    def __init__(self, write: bytes | None = b"%PDF-1.7\n...", exc: Exception | None = None):
        self.write, self.exc, self.calls = write, exc, []

    def __call__(self, args, timeout):
        self.calls.append(args)
        if self.exc:
            raise self.exc
        out = Path(next(a for a in args if a.startswith("--print-to-pdf=")).split("=", 1)[1])
        html = Path(args[-1].replace("file:///", ""))
        assert html.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
        if self.write is not None:
            out.write_bytes(self.write)
        return 0


@pytest.fixture
def edge(monkeypatch):
    monkeypatch.setattr(report_pdf, "edge_locator", lambda: r"C:\Edge\msedge.exe")

    def use(fake):
        monkeypatch.setattr(report_pdf, "runner", fake)
        return fake
    return use


@pytest.fixture
def out(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    return d


def temp_dirs():
    import tempfile
    return {p.name for p in Path(tempfile.gettempdir()).glob("wop_pdf_*")}


def test_pdf_written_only_to_destination_and_temp_removed(edge, out):
    fake = edge(FakeEdge())
    before = temp_dirs()
    dest = out / "r.pdf"
    size = report_pdf.html_to_pdf("<!DOCTYPE html><p>oi</p>", str(dest))
    assert size == dest.stat().st_size and dest.read_bytes().startswith(b"%PDF-")
    args = fake.calls[0]
    assert args[0] == r"C:\Edge\msedge.exe" and "--headless=new" in args and "--no-pdf-header-footer" in args
    assert any(a.startswith("--user-data-dir=") and "wop_pdf_" in a for a in args)  # perfil isolado
    assert temp_dirs() == before and list(out.iterdir()) == [dest]


@pytest.mark.parametrize("fake, text", [
    (FakeEdge(write=None), "não gerou"),
    (FakeEdge(write=b"<html>"), "não é um PDF"),
    (FakeEdge(exc=subprocess.TimeoutExpired("msedge", 60)), "60 s"),
    (FakeEdge(exc=FileNotFoundError(2, "não encontrado")), "Não foi possível abrir"),
])
def test_pdf_failures_write_nothing(edge, out, fake, text):
    edge(fake)
    before = temp_dirs()
    with pytest.raises(report_pdf.PdfError, match=text):
        report_pdf.html_to_pdf("<!DOCTYPE html>", str(out / "r.pdf"))
    assert list(out.iterdir()) == [] and temp_dirs() == before


def test_pdf_without_edge(monkeypatch, tmp_path):
    monkeypatch.setattr(report_pdf, "edge_locator", lambda: None)
    with pytest.raises(report_pdf.PdfError, match="Edge não foi encontrado"):
        report_pdf.html_to_pdf("<!DOCTYPE html>", str(tmp_path / "r.pdf"))


@pytest.mark.system
def test_real_edge_prints_a4_pdf(tmp_path):
    if not report_pdf.find_edge():
        pytest.skip("Edge ausente")
    dest = tmp_path / "real.pdf"
    report_pdf.html_to_pdf(report_html.render_comparison(C.compare(OLD, NEW)), str(dest))
    data = dest.read_bytes()
    assert data.startswith(b"%PDF-")
    import re

    boxes = {tuple(round(float(x)) for x in m) for m in re.findall(rb"/MediaBox\s*\[0 0 ([\d.]+) ([\d.]+)\]", data)}
    assert boxes == {(595, 842)}  # A4 retrato, em pontos


# --------------------------------------------------------------------------- RPC


@pytest.fixture
def scans(monkeypatch):
    data = {3: OLD, 4: NEW}

    def detail(i):
        if i not in data:
            raise errors.InvalidParams("Análise não encontrada.")
        return copy.deepcopy(data[i])
    monkeypatch.setattr(rep, "_detail", detail)


def test_rpc_compare_and_errors(scans):
    assert rep.compare(4, 3)["health"]["change"] == 7
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "report.compare", "params": {"scan_a": 3, "scan_b": 3}})
    assert r["error"]["code"] == errors.INVALID_PARAMS and "diferentes" in r["error"]["message"]


def test_rpc_export_pdf_and_comparison(scans, edge, out, monkeypatch):
    tmp_path = out
    edge(FakeEdge())
    asked = []
    monkeypatch.setattr(rep, "save_dialog", lambda name: (asked.append(name), str(tmp_path / "saida"))[1])
    r = rep.export(4, "pdf")
    assert r["saved"] == str(tmp_path / "saida.pdf") and r["format"] == "pdf" and asked[-1].endswith(".pdf")
    r = rep.export_comparison(4, 3, "html")
    assert asked[-1].startswith("Comparacao_2026-12-07") and r["saved"].endswith(".html")
    assert (tmp_path / "saida.html").read_text(encoding="utf-8").count("Comparação de análises") >= 1
    monkeypatch.setattr(rep, "save_dialog", lambda name: None)
    assert rep.export(4, "pdf") == {"saved": None, "cancelled": True}


def test_rpc_export_rejects_format_and_reports_pdf_error(scans, out, monkeypatch):
    tmp_path = out
    monkeypatch.setattr(rep, "save_dialog", lambda name: str(tmp_path / "x"))
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "report.export", "params": {"scan_id": 4, "format": "docx"}})
    assert r["error"]["code"] == errors.INVALID_PARAMS
    monkeypatch.setattr(report_pdf, "edge_locator", lambda: None)
    r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "report.export", "params": {"scan_id": 4, "format": "pdf"}})
    assert r["error"]["code"] == errors.INVALID_PARAMS and "Edge" in r["error"]["message"]
    assert list(tmp_path.iterdir()) == []


def test_exported_reports_carry_jk_systems_brand():
    """Cabeçalho com o monograma embutido (data URI, continua offline) e autoria no rodapé."""
    out = report_html.render_comparison(C.compare(OLD, NEW))
    assert "<header class='brand'><img src='data:image/png;base64," in out
    assert "JK Systems — Soluções Digitais" in out and "pelo Windows Optimizer Pro (JK Systems)" in out
    assert "src='http" not in out and "src='file:" not in out
