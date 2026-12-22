"""Índice de saúde (spec 2.1; Etapa 3D). Função pura sobre o resultado de uma análise completa.

Metodologia v2 (documentada em docs/INDICE_SAUDE.md; v2 = itens que atrasam o início só descontam se ele for lento):
- Começa em 100 e desconta pontos por fatores verificáveis, em 5 dimensões com teto próprio.
- Cada desconto traz o motivo; a soma dos descontos de uma dimensão nunca passa do teto dela.
- Dimensão cuja etapa não rodou (ou falhou) fica "não avaliada": não desconta, e o índice é
  marcado como parcial.
- O índice não mede velocidade nem qualidade do hardware, temperatura, antivírus ou drivers.

Faixas: 85–100 Bom · 70–84 Atenção leve · 50–69 Atenção · < 50 Crítico.
"""

from __future__ import annotations

from typing import Any

METHODOLOGY_VERSION = 2
GB = 1024**3

DIMENSIONS = [
    ("stability", "Estabilidade", 30),
    ("performance", "Desempenho", 25),
    ("storage", "Armazenamento", 20),
    ("integrity", "Integridade dos itens", 15),
    ("maintenance", "Manutenção", 10),
]
BANDS = [(85, "good", "Bom"), (70, "fair", "Atenção leve"), (50, "attention", "Atenção"), (0, "critical", "Crítico")]
NOT_COVERED = ["velocidade ou qualidade do hardware", "temperatura", "proteção antivírus", "atualização de drivers",
               "saúde física (SMART) dos discos"]

# desempenho: pontos por prioridade do gargalo (confiança baixa vale metade)
PERF_POINTS = {1: 10, 2: 5, 3: 2}
PERF_IDS = ("cpu_sustained", "ram_pressure", "disk_busy", "process_cpu", "boot_slow", "boot_degrader", "power_saver")


def _band(score: int) -> tuple[str, str]:
    for floor, key, label in BANDS:
        if score >= floor:
            return key, label
    return BANDS[-1][1], BANDS[-1][2]


class _Dim:
    def __init__(self, id_: str, label: str, cap: int) -> None:
        self.id, self.label, self.cap = id_, label, cap
        self.items: list[dict[str, Any]] = []
        self.evaluated = True
        self.reason: str | None = None

    def add(self, points: float, reason: str) -> None:
        if points <= 0:
            return
        self.items.append({"points": round(points, 1), "reason": reason})

    def not_evaluated(self, reason: str) -> None:
        self.evaluated, self.reason = False, reason

    @property
    def penalty(self) -> float:
        return min(self.cap, sum(i["points"] for i in self.items)) if self.evaluated else 0

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "max": self.cap, "penalty": round(self.penalty, 1),
                "evaluated": self.evaluated, "reason": self.reason, "items": self.items if self.evaluated else []}


def _capped(per: float, n: int, cap: float) -> float:
    return min(cap, per * n)


def _ok(status: str | None) -> bool:
    return status in ("completed", "partial")


def compute(*, steps: dict[str, dict[str, Any]], findings: list[dict[str, Any]],
            system: dict[str, Any] | None) -> dict[str, Any]:
    """steps: id → {"status", "summary"}; findings: achados da análise; system: resumo gravado (volumes)."""
    dims = {d[0]: _Dim(*d) for d in DIMENSIONS}

    # ---- estabilidade e desempenho (etapa "performance")
    perf = steps.get("performance") or {}
    ps = perf.get("summary") or {}
    if not _ok(perf.get("status")) or "events" not in ps:
        dims["stability"].not_evaluated("A etapa de desempenho (eventos do Windows) não foi concluída.")
        dims["performance"].not_evaluated("A medição de desempenho não foi concluída.")
    else:
        st = dims["stability"]
        if not ps.get("events_evaluated", True):
            st.not_evaluated("Os logs de eventos do Windows não puderam ser lidos.")
        ev = ps["events"]
        if n := ev.get("bugcheck", 0):
            st.add(_capped(10, n, 20), f"{n} tela(s) azul(is) nos últimos 7 dias (10 pontos cada, até 20).")
        if n := ev.get("whea_fatal", 0):
            st.add(_capped(10, n, 20), f"{n} erro(s) de hardware não corrigido(s) (10 pontos cada, até 20).")
        if n := ev.get("disk", 0):
            st.add(12 if n >= 5 else 8, f"{n} erro(s) de disco ou sistema de arquivos (8 pontos; 12 a partir de 5).")
        if n := ev.get("unexpected_shutdown", 0):
            st.add(_capped(4, n, 12), f"{n} desligamento(s) inesperado(s) (4 pontos cada, até 12).")
        if n := ps.get("repeated_app_failures", 0):
            st.add(_capped(2, n, 6), f"{n} aplicativo(s) com falhas repetidas (3 ou mais; 2 pontos cada, até 6).")

        pf = dims["performance"]
        for b in ps.get("bottlenecks", []):
            if b["kind"] != "attention" or not b["id"].split(":", 1)[0] in PERF_IDS:
                continue
            pts = PERF_POINTS.get(b["priority"], 0)
            note = ""
            if b["confidence"] == "low":
                pts, note = pts / 2, " Confiança baixa: metade dos pontos."
            pf.add(pts, f"{b['title']} (prioridade {b['priority']}: {PERF_POINTS.get(b['priority'], 0)} pontos).{note}")

    # ---- armazenamento (etapa "system")
    sysstep = steps.get("system") or {}
    vols = (system or {}).get("volumes") or []
    sd = dims["storage"]
    if not _ok(sysstep.get("status")) or not vols:
        sd.not_evaluated("O espaço das unidades não foi lido nesta análise.")
    else:
        sysdrive = (system or {}).get("system_drive") or "C:\\"
        other_pts = 0.0
        for v in vols:
            free, total = v["free_bytes"], v["total_bytes"]
            if not total:
                continue
            frac = free / total
            free_txt = f"{free / GB:.1f} GB livres ({frac * 100:.0f}%)".replace(".", ",")
            if v["mountpoint"].lower() == sysdrive.lower():
                if frac < 0.05 or free < 2 * GB:
                    sd.add(20, f"{v['mountpoint']} (Windows): {free_txt}; abaixo de 5% ou 2 GB.")
                elif frac < 0.10 or free < 5 * GB:
                    sd.add(12, f"{v['mountpoint']} (Windows): {free_txt}; abaixo de 10% ou 5 GB.")
                elif frac < 0.15:
                    sd.add(5, f"{v['mountpoint']} (Windows): {free_txt}; abaixo de 15%.")
            elif frac < 0.05 and other_pts < 6:
                other_pts += 3
                sd.add(3, f"{v['mountpoint']}: {free_txt}; abaixo de 5% (3 pontos por unidade, até 6).")

    # ---- integridade e manutenção (achados das etapas de processos, inicialização e serviços)
    integ, maint = dims["integrity"], dims["maintenance"]
    needed = ("processes", "startup", "services")
    missing = [s for s in needed if not _ok((steps.get(s) or {}).get("status"))]
    if len(missing) == len(needed):
        integ.not_evaluated("Processos, inicialização e serviços não foram analisados.")
    elif missing:
        integ.reason = "Parcial: " + ", ".join(missing) + " não concluído(s)."

    def sig(f: dict[str, Any]) -> str | None:
        return (f.get("data") or f).get("signal")

    loc = [f for f in findings if f["module"] in needed and sig(f) == "location_signature"]
    unknown = [f for f in findings if f["module"] == "services" and sig(f) == "unknown"]
    if loc:
        integ.add(_capped(5, len(loc), 15), f"{len(loc)} item(ns) com local ou assinatura que não conferem (5 pontos cada).")
    if unknown:
        integ.add(_capped(1, len(unknown), 5), f"{len(unknown)} serviço(s) sem informações suficientes (1 ponto cada, até 5).")

    orphans = [f for f in findings if f["module"] == "startup" and sig(f) == "orphan"]
    no_file = [f for f in findings if f["module"] == "services" and sig(f) == "missing_file"]
    if orphans:
        maint.add(_capped(1, len(orphans), 3), f"{len(orphans)} entrada(s) órfã(s) na inicialização (1 ponto cada, até 3).")
    if no_file:
        maint.add(_capped(1, len(no_file), 3), f"{len(no_file)} serviço(s) cujo arquivo não existe mais (1 ponto cada, até 3).")
    cl = steps.get("cleanup") or {}
    if _ok(cl.get("status")):
        low = ((cl.get("summary") or {}).get("by_risk") or {}).get("low", 0)
        if low >= 10 * GB:
            maint.add(4, f"{low / GB:.1f} GB recuperáveis com baixo risco (10 GB ou mais).".replace(".", ",", 1))
        elif low >= 5 * GB:
            maint.add(2, f"{low / GB:.1f} GB recuperáveis com baixo risco (5 GB ou mais).".replace(".", ",", 1))
    elif not missing:
        maint.reason = "Parcial: a análise de limpeza não foi concluída."

    penalty = sum(d.penalty for d in dims.values())
    score = max(0, round(100 - penalty))
    band, band_label = _band(score)
    not_eval = [d.label for d in dims.values() if not d.evaluated]
    return {
        "score": score, "band": band, "band_label": band_label, "methodology_version": METHODOLOGY_VERSION,
        "partial": bool(not_eval), "not_evaluated": not_eval,
        "dimensions": [d.as_dict() for d in dims.values()],
        "not_covered": NOT_COVERED,
    }
