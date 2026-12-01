"""Alertas do dashboard a partir das métricas da sessão. SOMENTE LEITURA.

Princípios (spec 3.2 e 7):
- um pico isolado não gera alerta: exige consumo sustentado durante uma janela de tempo;
- todo alerta traz as evidências (valores, período, quantidade de amostras);
- consumo elevado não significa problema nem que algo deva ser encerrado.
"""

from __future__ import annotations

from typing import Any

GB = 1024**3

# (métrica no histórico, limite %, janela em segundos, título)
SUSTAINED_RULES = [
    ("cpu", 90.0, 30, "CPU com uso elevado e contínuo"),
    ("ram", 90.0, 60, "Memória RAM sob pressão"),
    ("disk", 90.0, 30, "Disco com atividade elevada e contínua"),
]
MIN_SAMPLES = 3

LOW_SPACE_WARNING_PCT = 10.0
LOW_SPACE_CRITICAL_PCT = 5.0
LOW_SPACE_MIN_BYTES = 5 * GB

CONTEXT_NOTE = (
    "Consumo elevado não indica, por si só, defeito ou programa desnecessário. "
    "A análise de processos (Fase 2B) mostrará quem está consumindo."
)


def sustained(history: list[dict[str, Any]], metric: str, threshold: float,
              window_s: int, now: float) -> dict[str, Any] | None:
    """Evidência se TODAS as amostras da janela estão acima do limite e cobrem a janela inteira."""
    window = [p for p in history if p["t"] >= now - window_s and p.get(metric) is not None]
    if len(window) < MIN_SAMPLES:
        return None
    covered = window[-1]["t"] - window[0]["t"]
    if covered < window_s * 0.8:  # tolera pequena irregularidade no intervalo de coleta
        return None
    values = [p[metric] for p in window]
    if min(values) < threshold:
        return None
    return {
        "threshold_percent": threshold,
        "period_seconds": round(covered),
        "samples": len(values),
        "min_percent": round(min(values), 1),
        "avg_percent": round(sum(values) / len(values), 1),
        "max_percent": round(max(values), 1),
        "from": window[0]["t"],
        "to": window[-1]["t"],
    }


def low_space(volume: dict[str, Any]) -> dict[str, Any] | None:
    total, free = volume["total_bytes"], volume["free_bytes"]
    if total <= 0:
        return None
    free_pct = free / total * 100
    if free_pct >= LOW_SPACE_WARNING_PCT and free >= LOW_SPACE_MIN_BYTES:
        return None
    return {
        "severity": "critical" if free_pct < LOW_SPACE_CRITICAL_PCT else "warning",
        "evidence": {
            "mountpoint": volume["mountpoint"],
            "free_bytes": free,
            "total_bytes": total,
            "free_percent": round(free_pct, 1),
            "rule": f"livre < {LOW_SPACE_WARNING_PCT:g}% ou < {LOW_SPACE_MIN_BYTES // GB} GB",
        },
    }


def evaluate(history: list[dict[str, Any]], volumes: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for metric, threshold, window_s, title in SUSTAINED_RULES:
        ev = sustained(history, metric, threshold, window_s, now)
        if ev:
            alerts.append({
                "id": f"sustained.{metric}",
                "severity": "warning",
                "title": title,
                "message": (
                    f"Acima de {threshold:g}% durante {ev['period_seconds']} s "
                    f"(média {ev['avg_percent']:g}%, mínimo {ev['min_percent']:g}%)."
                ),
                "evidence": ev,
                "note": CONTEXT_NOTE,
            })
    for vol in volumes:
        res = low_space(vol)
        if res:
            ev = res["evidence"]
            alerts.append({
                "id": f"low_space.{ev['mountpoint']}",
                "severity": res["severity"],
                "title": f"Pouco espaço livre em {ev['mountpoint']}",
                "message": f"{ev['free_percent']:g}% livre.",
                "evidence": ev,
                "note": "Pouco espaço pode deixar o Windows lento e impedir atualizações.",
            })
    return alerts
