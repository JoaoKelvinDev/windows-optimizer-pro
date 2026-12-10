"""Relatório de análise em HTML autocontido (Etapa 3D). Sem scripts, sem recursos externos.

Todo texto vindo da análise passa por html.escape: nomes de programas e caminhos são dados.
"""

from __future__ import annotations

import base64
import html
from datetime import datetime
from functools import lru_cache
from importlib import resources
from typing import Any

from .. import __version__

GB = 1024**3

STATUS = {"completed": "Concluída", "partial": "Parcial", "failed": "Falhou", "cancelled": "Cancelada", "running": "Em andamento",
          "skipped": "Pulada", "pending": "Aguardando"}
KIND = {"attention": "Merecem atenção", "opportunity": "Podem ser avaliados", "info": "Para conhecimento"}
RISK = {"low": "baixo", "moderate": "moderado", "high": "alto", "protected": "protegido", "unknown": "não determinado"}
CONF = {"high": "alta", "medium": "média", "low": "baixa"}
MODULE = {"system": "Sistema", "processes": "Processos", "apps": "Aplicativos", "startup": "Inicialização", "services": "Serviços",
          "storage": "Armazenamento", "cleanup": "Limpeza", "performance": "Desempenho"}
STEP = {"performance": "Desempenho (medição)", "system": "Sistema e hardware", "processes": "Processos", "apps": "Aplicativos",
        "startup": "Inicialização", "services": "Serviços", "signatures": "Assinaturas digitais", "cleanup": "Limpeza",
        "storage": "Armazenamento", "findings": "Consolidação dos achados", "recommendations": "Recomendações e índice de saúde"}
BAND_COLOR = {"good": "#1f9d6b", "fair": "#b7791f", "attention": "#c2621a", "critical": "#c53030"}

CSS = """
body{font-family:'Segoe UI',system-ui,sans-serif;color:#1a202c;margin:0;background:#f7f8fa}
main{max-width:960px;margin:0 auto;padding:32px 24px}
h1{font-size:24px;margin:0} h2{font-size:17px;margin:28px 0 8px;border-bottom:1px solid #e2e8f0;padding-bottom:4px}
h3{font-size:14px;margin:16px 0 6px}
.muted{color:#5a6475;font-size:13px} .small{font-size:12px}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:12px 14px;margin:8px 0}
.score{font-size:40px;font-weight:700} table{border-collapse:collapse;width:100%;font-size:13px}
td,th{text-align:left;padding:4px 6px;border-bottom:1px solid #edf0f4;vertical-align:top} th{color:#5a6475;font-weight:600}
ul{margin:4px 0 0 18px;padding:0} li{margin:2px 0} .tag{display:inline-block;border:1px solid #cbd2dc;border-radius:4px;padding:0 6px;font-size:11px;margin-right:4px}
.p1{border-color:#c53030;color:#c53030} .p2{border-color:#b7791f;color:#b7791f}
footer{margin-top:32px;font-size:11px;color:#8a93a3}
@page{size:A4 portrait;margin:14mm 12mm}
@media print{body{background:#fff}main{max-width:none;padding:0}.card{break-inside:avoid}h2{break-after:avoid}
tr{break-inside:avoid}.score{font-size:32px}}
.up{color:#1f9d6b}.down{color:#c53030}
"""


def e(v: Any) -> str:
    return html.escape("" if v is None else str(v))


def _dt(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return iso


def _bytes(n: Any) -> str:
    if not isinstance(n, (int, float)):
        return "—"
    return f"{n / GB:.1f} GB".replace(".", ",")


def render(detail: dict[str, Any]) -> str:
    sysinfo = detail.get("system") or {}
    health = detail.get("health")
    findings = detail.get("findings", [])
    recs = detail.get("recommendations", [])
    parts: list[str] = []
    a = parts.append

    a(f"<h1>Relatório de análise</h1><p class='muted'>Windows Optimizer Pro {e(__version__)} · análise de {e(_dt(detail.get('started_at')))} · "
      f"situação: {e(STATUS.get(detail.get('status'), detail.get('status')))}</p>")
    a("<p class='muted small'>Somente leitura: esta análise não alterou nada no computador. As recomendações dependem da sua "
      "decisão; as que o aplicativo executa exigem seleção e dupla confirmação.</p>")

    # computador
    a("<h2>Computador</h2><div class='card'><table>")
    for label, value in (("Sistema", f"{sysinfo.get('os') or '—'} {sysinfo.get('version') or ''} (build {sysinfo.get('build') or '—'})"),
                         ("Processador", sysinfo.get("cpu")), ("Memória RAM", _bytes(sysinfo.get("ram_bytes")))):
        a(f"<tr><th>{e(label)}</th><td>{e(value or '—')}</td></tr>")
    for v in sysinfo.get("volumes", []):
        a(f"<tr><th>Unidade {e(v['mountpoint'])}</th><td>{e(_bytes(v['free_bytes']))} livres de {e(_bytes(v['total_bytes']))}</td></tr>")
    a("</table></div>")

    # índice de saúde
    a("<h2>Índice de saúde</h2>")
    if health:
        color = BAND_COLOR.get(health["band"], "#1a202c")
        a(f"<div class='card'><span class='score' style='color:{color}'>{e(health['score'])}</span> "
          f"<strong style='color:{color}'>{e(health['band_label'])}</strong>"
          f"<span class='muted'> · metodologia v{e(health['methodology_version'])}"
          f"{' · índice parcial: ' + e(', '.join(health['not_evaluated'])) + ' não avaliado(s)' if health.get('partial') else ''}</span>")
        a("<table><tr><th>Dimensão</th><th>Desconto</th><th>Motivos</th></tr>")
        for d in health["dimensions"]:
            if not d["evaluated"]:
                reasons = f"<em>Não avaliada: {e(d['reason'])}</em>"
            else:
                reasons = "<ul>" + "".join(f"<li>−{e(i['points'])}: {e(i['reason'])}</li>" for i in d["items"]) + "</ul>" if d["items"] else "Nenhum desconto."
                if d.get("reason"):
                    reasons += f"<div class='muted small'>{e(d['reason'])}</div>"
            a(f"<tr><td>{e(d['label'])}</td><td>{e(d['penalty'])} de {e(d['max'])}</td><td>{reasons}</td></tr>")
        a("</table><p class='muted small'>Começa em 100 e desconta pontos por fatores verificáveis. Não mede: "
          f"{e(', '.join(health['not_covered']))}.</p></div>")
    else:
        a("<p class='muted'>Índice não calculado nesta análise (feita antes da Etapa 3D ou interrompida).</p>")

    # recomendações
    a(f"<h2>Recomendações ({len(recs)})</h2>")
    if not recs:
        a("<p class='muted'>Nenhuma recomendação nesta análise.</p>")
    for r in recs:
        a(f"<div class='card'><span class='tag p{e(r['priority'])}'>Prioridade {e(r['priority_label'])}</span>"
          f"<span class='tag'>{e(MODULE.get(r['module'], r['module']))}</span><strong>{e(r['action'])}</strong>"
          "<table>"
          f"<tr><th>Por quê</th><td>{e(r['reason'])}</td></tr>"
          f"<tr><th>Evidências</th><td><ul>{''.join(f'<li>{e(x)}</li>' for x in r['evidence'])}</ul></td></tr>"
          f"<tr><th>Benefício esperado</th><td>{e(r['benefit'])}</td></tr>"
          f"<tr><th>Risco</th><td>{e(RISK.get(r['risk'], r['risk']))} · confiança {e(CONF.get(r['confidence'], r['confidence']))}</td></tr>"
          f"<tr><th>Efeito colateral</th><td>{e(r['side_effects'])}</td></tr>"
          f"<tr><th>Reversão</th><td>{e(r['reversal'] if r['reversible'] and r.get('reversal') else ('Possível' if r['reversible'] else 'Não é possível desfazer'))}</td></tr>"
          f"<tr><th>Administrador</th><td>{'Exige' if r['requires_admin'] else 'Não exige'}</td></tr>"
          f"<tr><th>Estado atual → pretendido</th><td>{e(r['current_state'])} → {e(r['target_state'])}</td></tr>"
          f"<tr><th>Como</th><td>{e(r['how_label'])}</td></tr>"
          "</table></div>")

    # achados
    a(f"<h2>Problemas e constatações ({len(findings)})</h2>")
    for kind in ("attention", "opportunity", "info"):
        items = [f for f in findings if f.get("kind") == kind]
        if not items:
            continue
        a(f"<h3>{e(KIND[kind])} ({len(items)})</h3>")
        for f in items:
            a(f"<div class='card'><strong>{e(f.get('title'))}</strong><div class='muted'>{e(f.get('detail'))}</div>"
              f"<div class='small muted'>{e(MODULE.get(f['module'], f['module']))} · {e(f['classification'])} · risco de agir: "
              f"{e(RISK.get(f['risk'], f['risk']))} · confiança {e(CONF.get(f['confidence'], f['confidence']))}</div>"
              f"<ul class='small'>{''.join(f'<li>{e(x)}</li>' for x in f['evidence'])}</ul></div>")

    # etapas
    a("<h2>Etapas da análise</h2><div class='card'><table><tr><th>Etapa</th><th>Situação</th><th>Duração</th><th>Erro</th></tr>")
    for s in detail.get("steps", []):
        dur = f"{s['duration_ms'] / 1000:.1f} s".replace(".", ",") if s.get("duration_ms") is not None else "—"
        a(f"<tr><td>{e(STEP.get(s['id'], s['id']))}</td><td>{e(STATUS.get(s['status'], s['status']))}</td><td>{e(dur)}</td>"
          f"<td>{e(s.get('error') or '')}</td></tr>")
    a("</table></div>")

    a(f"<footer>Gerado em {e(datetime.now().strftime('%d/%m/%Y %H:%M:%S'))} pelo Windows Optimizer Pro (JK Systems). "
      "Dados coletados localmente; nada foi enviado para a internet.</footer>")
    return _document(f"Relatório de análise — {_dt(detail.get('started_at'))}", "".join(parts))


BRAND_CSS = (".brand{display:flex;align-items:center;gap:10px;padding-bottom:10px;margin-bottom:14px;"
             "border-bottom:1px solid #d9dde5}.brand img{width:36px;height:36px}"
             ".brand b{display:block;font-size:14px}.brand span{font-size:11px;color:#5b6475}")


@lru_cache(maxsize=1)
def _brand_mark() -> str:
    """Monograma JK Systems embutido (data URI): o arquivo exportado continua autocontido e offline."""
    data = resources.files("wop_engine.reports").joinpath("assets/jk-mark.png").read_bytes()
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _document(title: str, body: str) -> str:
    brand = (f"<header class='brand'><img src='{_brand_mark()}' alt='JK Systems'>"
             "<div><b>Windows Optimizer Pro</b><span>JK Systems — Soluções Digitais</span></div></header>")
    return (f"<!DOCTYPE html><html lang='pt-BR'><head><meta charset='utf-8'><title>{e(title)}</title>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><style>{CSS}{BRAND_CSS}</style></head>"
            f"<body><main>{brand}{body}</main></body></html>")


def _signed(n: Any) -> str:
    if not isinstance(n, (int, float)):
        return "—"
    if n == 0:
        return "0"
    txt = f"{n:+.1f}".replace(".", ",") if isinstance(n, float) and not float(n).is_integer() else f"{int(n):+d}"
    return txt.replace("-", "−")


def _metric_value(v: Any, unit: str) -> str:
    if v is None:
        return "—"
    if unit == "bytes":
        return _bytes(v)
    if unit == "percent":
        return f"{v:.1f}%".replace(".", ",")
    return str(v)


def _metric_change(m: dict[str, Any]) -> str:
    c = m.get("change")
    if c is None:
        return "—"
    if m["unit"] == "bytes":
        return ("+" if c > 0 else "−" if c < 0 else "") + _bytes(abs(c))
    if m["unit"] == "percent":
        return _signed(round(c, 1)) + " p.p."
    return _signed(c)


TREND = {"better": ("up", "melhorou"), "worse": ("down", "piorou")}


def render_comparison(cmp: dict[str, Any]) -> str:
    """Relatório comparativo de duas análises (Etapa 5B). Mesmo cuidado: tudo escapado, sem scripts."""
    h = cmp["health"]
    b_at, a_at = _dt(cmp["before"]["started_at"]), _dt(cmp["after"]["started_at"])
    parts: list[str] = []
    a = parts.append
    a(f"<h1>Comparação de análises</h1><p class='muted'>Windows Optimizer Pro {e(__version__)} · antes: {e(b_at)} · depois: {e(a_at)}</p>")
    a(f"<p class='muted small'>{e(cmp['note'])}</p>")
    for w in cmp.get("warnings", []):
        a(f"<div class='card small'><strong>Atenção:</strong> {e(w)}</div>")

    a("<h2>Índice de saúde</h2><div class='card'>")
    cb, ca = BAND_COLOR.get(h["before_band"], "#1a202c"), BAND_COLOR.get(h["after_band"], "#1a202c")
    cls = "up" if h["change"] > 0 else "down" if h["change"] < 0 else "muted"
    a(f"<span class='score' style='color:{cb}'>{e(h['before'])}</span> <span class='muted'>{e(h['before_band_label'])}</span> → "
      f"<span class='score' style='color:{ca}'>{e(h['after'])}</span> <span class='muted'>{e(h['after_band_label'])}</span> "
      f"<strong class='{cls}'>({e(_signed(h['change']))})</strong>")
    a("<table><tr><th>Dimensão</th><th>Desconto antes</th><th>Desconto depois</th><th>Motivos depois</th></tr>")
    for d in h["dimensions"]:
        bp = f"{d['before_penalty']} de {d['max']}" if d["before_evaluated"] else "não avaliada"
        ap = f"{d['after_penalty']} de {d['max']}" if d["after_evaluated"] else "não avaliada"
        reasons = ("<ul>" + "".join(f"<li>{e(r)}</li>" for r in d["after_reasons"]) + "</ul>") if d["after_reasons"] else "Nenhum desconto."
        a(f"<tr><td>{e(d['label'])}</td><td>{e(bp)}</td><td>{e(ap)}</td><td>{reasons}</td></tr>")
    a("</table></div>")

    a("<h2>Números</h2><div class='card'><table><tr><th>Indicador</th><th>Antes</th><th>Depois</th><th>Diferença</th></tr>")
    for m in cmp["metrics"]:
        cls, word = TREND.get(m.get("trend") or "", ("", ""))
        note = f"<div class='muted small'>{e(m['note'])}</div>" if m.get("note") else ""
        a(f"<tr><td>{e(m['label'])}{note}</td><td>{e(_metric_value(m['before'], m['unit']))}</td>"
          f"<td>{e(_metric_value(m['after'], m['unit']))}</td><td class='{cls}'>{e(_metric_change(m))}{(' · ' + word) if word else ''}</td></tr>")
    a("</table></div>")

    f = cmp["findings"]
    for key, title in (("resolved", "Não aparecem mais"), ("new", "Novos"), ("persisting", "Continuam")):
        items = f[key]
        a(f"<h2>{e(title)} ({len(items)})</h2>")
        if not items:
            a("<p class='muted'>Nenhum.</p>")
            continue
        a("<div class='card'><ul>")
        for it in items:
            a(f"<li><strong>{e(it['title'])}</strong> <span class='muted small'>· {e(MODULE.get(it['module'], it['module']))} · "
              f"{e(KIND.get(it['kind'], it['kind']))}</span></li>")
        a("</ul></div>")
    a("<p class='muted small'>As alterações feitas pelo aplicativo entre as duas análises estão na tela Histórico.</p>")
    a(f"<footer>Gerado em {e(datetime.now().strftime('%d/%m/%Y %H:%M:%S'))} pelo Windows Optimizer Pro (JK Systems). "
      "Dados coletados localmente; nada foi enviado para a internet.</footer>")
    return _document(f"Comparação de análises — {b_at} × {a_at}", "".join(parts))
