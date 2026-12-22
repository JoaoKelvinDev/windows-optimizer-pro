"""Gargalos de desempenho (spec 7, Etapa 3C). Funções puras sobre dados já coletados.

Princípios:
- Nenhum defeito é afirmado com um indicador isolado: um indicador sozinho vira, no máximo,
  "para conhecimento" ou uma conclusão com confiança baixa/média.
- Impacto é qualitativo (alto/médio/baixo): nunca promete percentual de ganho.
- A confiança depende do tempo observado (medições curtas valem menos).

Cada gargalo: id, title, problem, evidence, period, impact, cause, recommendation, priority
(1 alta, 2 média, 3 baixa), confidence, kind (attention | info) e screen (onde agir/ver mais).
"""

from __future__ import annotations

import re
import statistics
from typing import Any

GB = 1024**3
MB = 1024**2

CPU_HIGH = 85.0
CPU_AVG_HIGH = 80.0
CORE_SATURATED = 95.0
RAM_HIGH = 85.0
COMMIT_HIGH = 85.0
PAGES_INPUT_HIGH = 1000.0      # páginas/s (≈ 4 MB/s lidos do disco por falta de memória ou arquivos mapeados)
DISK_BUSY = 90.0
DISK_QUEUE_HIGH = 2.0
SUSTAINED_FRACTION = 0.5
GROWTH_MIN_BYTES = 200 * MB
GROWTH_MIN_FRACTION = 0.3
PROCESS_HOG_CPU = 25.0         # % do total de núcleos, em média
BOOT_SLOW_OFFICIAL_S = 90.0
BOOT_SLOW_ESTIMATE_S = 120.0
BOOT_DEGRADER_AVG_S = 5.0      # atraso médio por inicialização
BATTERY_WEAR_HIGH = 40.0
BATTERY_WEAR_NOTE = 20.0
LOW_SPACE_FRACTION = 0.10
LOW_SPACE_BYTES = 5 * GB

IMPACT_LABEL = {"high": "alto", "medium": "médio", "low": "baixo"}
PRIORITY_LABEL = {1: "alta", 2: "média", 3: "baixa"}

# Fora das pastas do Windows (ou sem caminho no evento), mas que não faz sentido desativar
BOOT_COMPONENTS = {"msedgewebview2.exe", "msmpeng.exe", "svchost.exe", "explorer.exe", "powershell.exe", "services.exe"}

# Processos do próprio Windows cujo consumo alto tem causa conhecida e passageira
TRANSIENT_SYSTEM = {"msmpeng.exe": "verificação do antivírus (Microsoft Defender)",
                    "tiworker.exe": "instalação de atualizações do Windows",
                    "trustedinstaller.exe": "instalação de atualizações do Windows",
                    "searchindexer.exe": "indexação da pesquisa do Windows",
                    "compattelrunner.exe": "telemetria de compatibilidade do Windows"}


def _fmt_bytes(n: float) -> str:
    return f"{n / GB:.1f} GB".replace(".", ",") if n >= GB else f"{n / MB:.0f} MB"


def _pct(v: float) -> str:
    return f"{v:.0f}%"


def item(id_: str, *, title: str, problem: str, evidence: list[str], period: str, impact: str, cause: str,
         recommendation: str, priority: int, confidence: str, kind: str = "attention", screen: str = "performance",
         extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"id": id_, "title": title, "problem": problem, "evidence": evidence, "period": period, "impact": impact,
            "impact_label": IMPACT_LABEL[impact], "cause": cause, "recommendation": recommendation, "priority": priority,
            "priority_label": PRIORITY_LABEL[priority], "confidence": confidence, "kind": kind, "screen": screen,
            **(extra or {})}


# --------------------------------------------------------------------------- medição


def _series(samples: list[dict[str, Any]], key: str) -> list[float]:
    return [s[key] for s in samples if s.get(key) is not None]


def _frac(values: list[float], threshold: float) -> float:
    return sum(1 for v in values if v >= threshold) / len(values) if values else 0.0


def measurement_confidence(m: dict[str, Any]) -> str:
    n = len(m.get("samples") or [])
    period = m.get("period_s") or 0
    if n >= 30 and period >= 60:
        return "high"
    if n >= 10 and period >= 20:
        return "medium"
    return "low"


def _down(conf: str) -> str:
    return {"high": "medium", "medium": "low", "low": "low"}[conf]


def _period(m: dict[str, Any]) -> str:
    secs = m.get("period_s") or 0
    span = f"{secs / 60:.1f} min".replace(".", ",") if secs >= 90 else f"{secs:.0f} s"
    return f"Medição de {span} ({len(m.get('samples') or [])} amostras a cada {m.get('interval_s', 2):.0f} s)"


def _top_names(rows: list[dict[str, Any]], key: str, fmt, minimum: float, limit: int = 3) -> list[str]:
    return [f"{r['name']} ({fmt(r[key])}{' em ' + str(r['instances']) + ' processos' if r.get('instances', 1) > 1 else ''})"
            for r in rows if r[key] >= minimum][:limit]


def _transient_note(rows: list[dict[str, Any]]) -> str:
    for r in rows[:3]:
        why = TRANSIENT_SYSTEM.get(r["name"].lower())
        if why:
            return f" {r['name']} costuma ter picos durante {why}; se for o caso, o consumo é passageiro."
    return ""


def analyze_measurement(m: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not m or not m.get("samples"):
        return []
    out: list[dict[str, Any]] = []
    samples = m["samples"]
    conf = measurement_confidence(m)
    period = _period(m)
    procs = m.get("processes") or {}
    by_cpu, by_mem, by_io = procs.get("by_cpu", []), procs.get("by_memory", []), procs.get("by_io", [])

    # ---- CPU
    cpu = _series(samples, "cpu")
    if cpu:
        avg, frac = statistics.fmean(cpu), _frac(cpu, CPU_HIGH)
        if avg >= CPU_AVG_HIGH or frac >= SUSTAINED_FRACTION:
            culprits = _top_names(by_cpu, "cpu_avg", _pct, 5.0)
            out.append(item(
                "cpu_sustained", title="Processador sobrecarregado de forma contínua",
                problem=f"A CPU ficou em média em {_pct(avg)} e passou de {_pct(CPU_HIGH)} em {_pct(frac * 100)} do tempo medido.",
                evidence=[f"Média {_pct(avg)}, máxima {_pct(max(cpu))}.", f"Acima de {_pct(CPU_HIGH)} em {_pct(frac * 100)} das amostras."]
                         + ([f"Maiores consumidores (média): {', '.join(culprits)}."] if culprits else []),
                period=period, impact="high" if avg >= 90 else "medium",
                cause=("Consumo concentrado em: " + ", ".join(culprits) + "." if culprits else "Consumo distribuído entre vários processos.")
                      + _transient_note(by_cpu),
                recommendation="Feche ou adie o que não está usando entre os maiores consumidores. Se o consumo alto se repetir em "
                               "outras medições com os mesmos programas, avalie tirá-los da inicialização ou substituí-los.",
                priority=1 if avg >= 90 else 2, confidence=conf,
            ))
        else:
            core = _series(samples, "cpu_max_core")
            if core and _frac(core, CORE_SATURATED) >= SUSTAINED_FRACTION and avg < 50:
                out.append(item(
                    "single_core", title="Um núcleo do processador ficou no limite",
                    problem="Um núcleo ficou acima de 95% na maior parte do tempo, com a CPU total baixa.",
                    evidence=[f"Núcleo mais ocupado acima de {_pct(CORE_SATURATED)} em {_pct(_frac(core, CORE_SATURATED) * 100)} das amostras.",
                              f"CPU total média: {_pct(avg)}."],
                    period=period, impact="low",
                    cause="Programa que usa um núcleo só (comum em jogos antigos, scripts e algumas ferramentas)."
                          + (f" Maior consumidor: {by_cpu[0]['name']}." if by_cpu else ""),
                    recommendation="Normalmente não é um problema do computador. Se um programa parecer lento, ele pode estar limitado por isso.",
                    priority=3, confidence=_down(conf), kind="info",
                ))

        hogs = [r for r in by_cpu if r["cpu_avg"] >= PROCESS_HOG_CPU]
        if hogs and not any(o["id"] == "cpu_sustained" for o in out):
            for r in hogs[:2]:
                out.append(item(
                    f"process_cpu:{r['name']}", title=f"Processo com consumo alto e contínuo de CPU: {r['name']}",
                    problem=f"{r['name']} usou em média {_pct(r['cpu_avg'])} de toda a CPU durante a medição.",
                    evidence=[f"Média {_pct(r['cpu_avg'])}, máxima {_pct(r['cpu_max'])} do total de núcleos."],
                    period=period, impact="medium",
                    cause="Uso intenso pelo próprio programa (tarefa pesada em andamento ou comportamento anormal)." + _transient_note([r]),
                    recommendation="Confira na tela Processos se é algo que você está usando. Se não for e o consumo se repetir, investigue o programa.",
                    priority=2, confidence=_down(conf), screen="processes", extra={"process": r["name"]},
                ))

    # ---- RAM
    ram = _series(samples, "ram")
    commit = _series(samples, "commit_pct")
    pages = _series(samples, "pages_input")
    if ram and statistics.fmean(ram) >= RAM_HIGH:
        ram_avg = statistics.fmean(ram)
        signals = []
        if commit and statistics.fmean(commit) >= COMMIT_HIGH:
            signals.append(f"memória confirmada em {_pct(statistics.fmean(commit))} do limite")
        if pages and _frac(pages, PAGES_INPUT_HIGH) >= 0.3:
            signals.append(f"leituras de páginas do disco acima de {PAGES_INPUT_HIGH:.0f}/s em {_pct(_frac(pages, PAGES_INPUT_HIGH) * 100)} do tempo")
        avail = _series(samples, "available_bytes")
        culprits = _top_names(by_mem, "memory_avg_bytes", _fmt_bytes, 300 * MB)
        ev = [f"RAM em uso: média {_pct(ram_avg)}, máxima {_pct(max(ram))}."]
        if avail:
            ev.append(f"Disponível no pior momento: {_fmt_bytes(min(avail))}.")
        if commit:
            ev.append(f"Memória confirmada: média {_pct(statistics.fmean(commit))} do limite.")
        if pages:
            ev.append(f"Páginas lidas do disco: média {statistics.fmean(pages):.0f}/s.")
        if culprits:
            ev.append(f"Maiores consumidores: {', '.join(culprits)}.")
        if signals:
            out.append(item(
                "ram_pressure", title="Memória RAM sob pressão",
                problem=f"A RAM ficou em média em {_pct(ram_avg)} e há sinais de falta: {'; '.join(signals)}.",
                evidence=ev, period=period, impact="high" if len(signals) == 2 else "medium",
                cause="Programas abertos ocupando quase toda a memória" + (f", principalmente {', '.join(culprits)}" if culprits else "") + ".",
                recommendation="Feche programas e abas que não está usando. Se acontecer sempre com o seu uso normal, a memória pode ser "
                               "insuficiente para esse uso; confirme com outras medições antes de pensar em ampliar.",
                priority=1 if len(signals) == 2 else 2, confidence=conf if len(signals) == 2 else _down(conf),
            ))
        else:
            out.append(item(
                "ram_busy", title="Memória RAM bastante ocupada, sem sinais de falta",
                problem=f"A RAM ficou em média em {_pct(ram_avg)}, mas sem memória confirmada alta nem leitura intensa do disco.",
                evidence=ev, period=period, impact="low",
                cause="O Windows usa a RAM livre como cache e devolve quando precisa; uso alto sozinho não indica falta de memória."
                      + (f" Maiores consumidores: {', '.join(culprits)}." if culprits else ""),
                recommendation="Nenhuma ação necessária agora. Se notar lentidão ao alternar entre programas, meça de novo nesse momento.",
                priority=3, confidence=conf, kind="info",
            ))

    # ---- disco
    disk = _series(samples, "disk")
    if disk and _frac(disk, DISK_BUSY) >= SUSTAINED_FRACTION:
        queue = _series(samples, "disk_queue")
        q_avg = statistics.fmean(queue) if queue else None
        hdd = "HDD" in (m.get("disk_kinds") or [])
        corroborated = (q_avg is not None and q_avg >= DISK_QUEUE_HIGH) or hdd
        culprits = _top_names(by_io, "io_bps_avg", lambda v: _fmt_bytes(v) + "/s", 1 * MB)
        out.append(item(
            "disk_busy", title="Disco ocupado a maior parte do tempo",
            problem=f"O disco ficou acima de {_pct(DISK_BUSY)} de tempo ativo em {_pct(_frac(disk, DISK_BUSY) * 100)} da medição.",
            evidence=[f"Tempo ativo: média {_pct(statistics.fmean(disk))}."]
                     + ([f"Fila média do disco: {q_avg:.1f}".replace(".", ",") + "."] if q_avg is not None else [])
                     + (["Há um disco rígido (HDD) neste computador."] if hdd else [])
                     + ([f"Maior E/S: {', '.join(culprits)} (inclui rede e dispositivos)."] if culprits else []),
            period=period, impact="high" if corroborated else "medium",
            cause=("Leitura e gravação intensas" + (f" por {', '.join(culprits)}" if culprits else "") + "."
                   + (" Discos rígidos (HDD) saturam com muito menos uso que SSDs." if hdd else "")),
            recommendation="Espere terminar atualizações, sincronizações e verificações em andamento e meça de novo. "
                           + ("Se o sistema estiver num HDD, um SSD costuma ser a mudança de maior efeito." if hdd else ""),
            priority=1 if corroborated else 2, confidence=conf if corroborated else _down(conf),
        ))

    # ---- memória crescendo (mesmo processo do início ao fim)
    if (m.get("period_s") or 0) >= 60:
        for g in procs.get("memory_growth", []):
            if g["growth_bytes"] >= GROWTH_MIN_BYTES and g["growth_bytes"] >= g["private_start_bytes"] * GROWTH_MIN_FRACTION:
                out.append(item(
                    f"memory_growth:{g['name']}:{g['pid']}", title=f"Memória crescendo durante a medição: {g['name']}",
                    problem=f"{g['name']} (PID {g['pid']}) aumentou a memória privada em {_fmt_bytes(g['growth_bytes'])}.",
                    evidence=[f"De {_fmt_bytes(g['private_start_bytes'])} para {_fmt_bytes(g['private_end_bytes'])}.",
                              f"Handles abertos ao fim: {g['handles']}."],
                    period=period, impact="low",
                    cause="Pode ser uso normal (abrir arquivos, carregar páginas) ou um vazamento de memória; uma medição só não distingue.",
                    recommendation="Se o programa ficar lento com o tempo ou a memória continuar subindo em outras medições, reinicie-o "
                                   "e verifique se há atualização.",
                    priority=3, confidence="low", kind="info", screen="processes", extra={"process": g["name"]},
                ))
    return out


# --------------------------------------------------------------------------- sistema


def analyze_events(problems: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not problems:
        return []
    out = []
    days = problems.get("days", 7)
    period = f"Eventos do Windows dos últimos {days} dias"
    cats = {c["id"]: c for c in problems.get("categories", [])}
    last = lambda c: f" Último em {c['last'][:10]}." if c.get("last") else ""  # noqa: E731

    if (c := cats.get("bugcheck")):
        out.append(item("events:bugcheck", title=f"{c['count']} tela(s) azul(is) registrada(s)",
                        problem="O Windows parou com erro fatal e reiniciou.",
                        evidence=[f"{c['count']} evento(s) de erro fatal (BugCheck).{last(c)}"], period=period, impact="high",
                        cause="Costuma vir de drivers, memória RAM ou superaquecimento; o código do erro (no Visualizador de Eventos) indica a pista.",
                        recommendation="Atualize os drivers de vídeo, chipset e armazenamento pelo fabricante. Se continuar, verifique a memória "
                                       "(Diagnóstico de Memória do Windows) e guarde os arquivos de despejo para análise.",
                        priority=1, confidence="high"))
    if (c := cats.get("whea_fatal")):
        out.append(item("events:whea_fatal", title="Erro de hardware não corrigido registrado",
                        problem="O próprio processador ou a placa informaram um erro de hardware que não pôde ser corrigido.",
                        evidence=[f"{c['count']} evento(s) WHEA de erro fatal.{last(c)}"], period=period, impact="high",
                        cause="Pode envolver processador, memória, barramento PCIe ou instabilidade (overclock, temperatura, energia).",
                        recommendation="Desfaça ajustes de overclock, verifique ventilação e atualize o BIOS. Um evento isolado não prova "
                                       "defeito; se repetir, procure assistência técnica.",
                        priority=1, confidence="medium"))
    if (c := cats.get("disk")):
        out.append(item("events:disk", title=f"{c['count']} erro(s) de disco ou do sistema de arquivos",
                        problem="O Windows registrou falhas de leitura/gravação ou de estrutura do sistema de arquivos.",
                        evidence=[f"{c['count']} evento(s) de disco/NTFS.{last(c)}"], period=period, impact="high",
                        cause="Pode ser cabo ou conexão, desligamento incorreto, pen drive/disco externo com problema ou desgaste do disco.",
                        recommendation="Faça backup dos arquivos importantes. Depois, confira a saúde do disco com a ferramenta do fabricante; "
                                       "um evento isolado não significa que o disco está com defeito.",
                        priority=1, confidence="medium"))
    if (c := cats.get("unexpected_shutdown")):
        out.append(item("events:unexpected_shutdown", title=f"{c['count']} desligamento(s) inesperado(s)",
                        problem="O computador desligou ou reiniciou sem o processo normal de desligamento.",
                        evidence=[f"{c['count']} desligamento(s) sem encerramento correto.{last(c)}"], period=period,
                        impact="medium" if c["count"] < 3 else "high",
                        cause="Falta de energia, bateria esgotada, botão de energia pressionado, travamento ou superaquecimento.",
                        recommendation="Se não foi você nem falta de energia, observe se acontece sob carga (jogos, vídeos), o que aponta para "
                                       "temperatura ou fonte.",
                        priority=2 if c["count"] < 3 else 1, confidence="medium"))
    if (c := cats.get("whea_corrected")) and c["count"] >= 10:
        out.append(item("events:whea_corrected", title=f"{c['count']} erros de hardware corrigidos",
                        problem="O hardware corrigiu erros sozinho, mas eles foram frequentes.",
                        evidence=[f"{c['count']} evento(s) WHEA corrigidos.{last(c)}"], period=period, impact="low",
                        cause="Comum em alguns barramentos PCIe com economia de energia; às vezes indica instabilidade.",
                        recommendation="Atualize BIOS e drivers de chipset. Sem outros sintomas, não exige ação.",
                        priority=3, confidence="low", kind="info"))
    for cid, label in (("app_crash", "parou de funcionar"), ("app_hang", "parou de responder")):
        c = cats.get(cid)
        for t in (c or {}).get("top", []):
            if t["count"] >= 3:
                out.append(item(f"events:{cid}:{t['name']}", title=f"{t['name']} {label} {t['count']} vezes",
                                problem=f"O aplicativo {t['name']} {label} repetidamente.",
                                evidence=[f"{t['count']} evento(s) nos últimos {days} dias."], period=period, impact="low",
                                cause="Falha do próprio aplicativo, conflito com extensão/plugin ou arquivo corrompido.",
                                recommendation="Atualize ou reinstale o aplicativo; se continuar, procure o suporte do fabricante.",
                                priority=3, confidence="high", kind="info", screen="apps"))
    if (c := cats.get("service_failure")):
        tops = [t for t in c.get("top", []) if t["count"] >= 5]
        if tops:
            out.append(item("events:service_failure", title="Serviços que falham repetidamente",
                            problem="Alguns serviços falharam ou não iniciaram várias vezes.",
                            evidence=[f"{t['name']}: {t['count']} vez(es)." for t in tops], period=period, impact="low",
                            cause="Serviço de programa desinstalado, desatualizado ou que depende de algo ausente; alguns serviços do "
                                  "Windows registram essas falhas sem efeito prático.",
                            recommendation="Confira o serviço na tela Serviços. Atualize ou reinstale o programa dono do serviço.",
                            priority=3, confidence="medium", kind="info", screen="services"))
    return out


def _is_boot_component(d: dict[str, Any]) -> bool:
    """Parte do Windows (ou o WebView2, usado por outros aplicativos): o usuário não deve desativar."""
    path = (d.get("path") or "").replace("/", "\\").lower()
    file = (d.get("file") or "").rsplit("\\", 1)[-1].lower()
    return (file in BOOT_COMPONENTS or "\\windows defender\\" in path
            or re.match(r"(?:[a-z]:|\\device\\harddiskvolume\d+|%systemroot%|\\systemroot)\\(?:windows\\)?(?:system32|syswow64|systemapps)\\", path) is not None)


def _boot_degraders(boot: dict[str, Any], slow: bool) -> list[dict[str, Any]]:
    """Itens que o Windows registrou atrasando o início. Só são um problema quando o início é lento e o
    item não é do próprio Windows; a relevância vem do atraso médio por inicialização, não da soma do mês."""
    agg: dict[str, dict[str, Any]] = {}
    for d in boot.get("degraders", []):
        a = agg.setdefault(d["name"], {"secs": [], "component": False})
        a["secs"].append(d.get("degradation_s") or 0)
        a["component"] = a["component"] or _is_boot_component(d)
    n_boots = max(boot.get("boot_count") or len(boot["boots"]), 1)
    out = []
    for name, a in sorted(agg.items(), key=lambda x: (x[1]["component"], -sum(x[1]["secs"])))[:5]:
        total, times = sum(a["secs"]), len(a["secs"])
        avg = total / n_boots
        problem = slow and not a["component"]
        if a["component"]:
            rec = "Faz parte do Windows ou é usado por outros programas: não precisa ser desativado."
        elif slow:
            rec = "Se for um programa que não precisa abrir com o Windows, avalie desativar a inicialização dele."
        else:
            rec = "A inicialização está dentro do esperado; nenhuma ação é necessária."
        out.append(item(f"boot_degrader:{name}",
                        title=f"Atrasa a inicialização: {name}" if problem else f"Demorou mais que o normal ao iniciar: {name}",
                        problem=f"O Windows registrou {name} demorando mais que o normal em {times} ocasião(ões), entre {n_boots} inicialização(ões).",
                        evidence=[f"Atraso médio por inicialização: {avg:.1f} s (total de {total:.0f} s no período).".replace(".", ",", 1)],
                        period="Log oficial de inicialização (30 dias)",
                        impact="medium" if problem and avg >= BOOT_DEGRADER_AVG_S else "low",
                        cause="Programa, serviço ou driver lento para iniciar.", recommendation=rec,
                        priority=2 if problem and avg >= BOOT_DEGRADER_AVG_S else 3, confidence="high",
                        kind="attention" if problem else "info", screen="startup"))
    return out


def analyze_boot(boot: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not boot:
        return []
    out = []
    if boot.get("source") == "diagnostics" and boot.get("boots"):
        times = [b["boot_s"] for b in boot["boots"] if b.get("boot_s")]
        slow = bool(times) and statistics.median(times) >= BOOT_SLOW_OFFICIAL_S
        if slow:
            med = statistics.median(times)
            out.append(item("boot_slow", title="Inicialização lenta",
                            problem=f"A inicialização levou em mediana {med:.0f} s nas últimas {len(times)} vezes (log oficial do Windows).",
                            evidence=[f"Tempos: {', '.join(f'{t:.0f} s' for t in times[:5])}."], period=f"Últimas {len(times)} inicializações",
                            impact="medium", cause="Itens que atrasam a inicialização (abaixo, quando o Windows os identificou), disco lento ou atualizações.",
                            recommendation="Revise os programas da inicialização; os que o Windows apontou como causa de atraso são os primeiros candidatos.",
                            priority=2, confidence="high", screen="startup"))
        out += _boot_degraders(boot, slow)
    elif boot.get("system_boots"):
        times = [b["to_logon_s"] for b in boot["system_boots"] if b.get("to_logon_s") is not None]
        if times and statistics.median(times) >= BOOT_SLOW_ESTIMATE_S:
            med = statistics.median(times)
            out.append(item("boot_slow", title="Inicialização possivelmente lenta",
                            problem=f"Do início do Windows até o logon passaram em mediana {med:.0f} s nas últimas {len(times)} vezes.",
                            evidence=[f"Tempos: {', '.join(f'{t:.0f} s' for t in times[:5])}.",
                                      "Estimativa pelo log do Sistema: inclui o tempo que você leva para entrar na conta."],
                            period=f"Últimas {len(times)} inicializações", impact="low",
                            cause="Não é possível separar o tempo do Windows do tempo na tela de bloqueio sem o log oficial.",
                            recommendation="Para um diagnóstico preciso, a leitura do log oficial exige abrir o aplicativo como administrador.",
                            priority=3, confidence="low", screen="startup"))
    return out


def analyze_power(power: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not power:
        return []
    out = []
    plan, bat = power.get("plan") or {}, power.get("battery") or {}
    if bat.get("present") and bat.get("wear_percent") is not None:
        wear = bat["wear_percent"]
        if wear >= BATTERY_WEAR_NOTE:
            out.append(item("battery_wear", title=f"Bateria com {wear:.0f}% de desgaste",
                            problem=f"A bateria carrega hoje {100 - wear:.0f}% da capacidade de fábrica.",
                            evidence=[f"Capacidade de projeto {bat['design_mwh']} mWh; atual {bat['full_mwh']} mWh."]
                                     + ([f"{bat['cycles']} ciclos de carga."] if bat.get("cycles") else []),
                            period="Leitura atual do driver da bateria", impact="medium" if wear >= BATTERY_WEAR_HIGH else "low",
                            cause="Desgaste natural com ciclos de carga, calor e tempo.",
                            recommendation="Desgaste não afeta a velocidade do computador, só a autonomia. Acima de 40%, avalie a troca se a "
                                           "duração não atende.",
                            priority=2 if wear >= BATTERY_WEAR_HIGH else 3, confidence="medium", kind="info"))
    on_battery = bat.get("present") and bat.get("plugged_in") is False
    if on_battery and plan.get("mode") == "best_performance":
        out.append(item("power_mode_battery", title="Modo de máximo desempenho usando a bateria",
                        problem="O modo de energia está em máximo desempenho enquanto o computador usa a bateria.",
                        evidence=[f"Modo: {plan.get('mode_label')}; plano: {plan.get('scheme_name')}.", "Fonte de energia: bateria."],
                        period="Leitura atual", impact="low", cause="Configuração de energia escolhida no Windows.",
                        recommendation="Para mais autonomia longe da tomada, use o modo Equilibrado ou de eficiência (Configurações > Sistema > Energia).",
                        priority=3, confidence="high", kind="info"))
    if plan.get("mode") == "efficiency" or (plan.get("scheme_name") or "").lower() in ("economia de energia", "power saver"):
        out.append(item("power_saver", title="Modo de economia de energia ativo",
                        problem="O Windows está priorizando economia de energia, o que reduz o desempenho do processador.",
                        evidence=[f"Modo: {plan.get('mode_label') or '—'}; plano: {plan.get('scheme_name') or '—'}."],
                        period="Leitura atual", impact="medium" if not on_battery else "low",
                        cause="Configuração de energia escolhida no Windows (ou automática, com a bateria baixa).",
                        recommendation="Ligado na tomada, o modo Equilibrado costuma dar mais desempenho sem desperdício.",
                        priority=2 if not on_battery else 3, confidence="high", kind="info" if on_battery else "attention"))
    return out


def analyze_space(volumes: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out = []
    for v in volumes or []:
        free, total = v["free_bytes"], v["total_bytes"]
        if total and (free < total * LOW_SPACE_FRACTION or free < LOW_SPACE_BYTES):
            out.append(item(f"low_space:{v['mountpoint']}", title=f"Pouco espaço livre em {v['mountpoint']}",
                            problem=f"Restam {_fmt_bytes(free)} ({free * 100 / total:.0f}% da unidade).",
                            evidence=[f"Livre {_fmt_bytes(free)} de {_fmt_bytes(total)}."], period="Leitura atual", impact="medium",
                            cause="Pouco espaço deixa atualizações falharem e reduz o espaço da memória virtual e de arquivos temporários.",
                            recommendation="Veja na tela Limpeza o que pode ser recuperado e, no Armazenamento, o que mais ocupa espaço.",
                            priority=2, confidence="high", screen="cleanup"))
    return out


def analyze(measurement: dict[str, Any] | None = None, *, problems: dict[str, Any] | None = None,
            boot: dict[str, Any] | None = None, power: dict[str, Any] | None = None,
            volumes: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    items = (analyze_measurement(measurement) + analyze_space(volumes) + analyze_events(problems)
             + analyze_boot(boot) + analyze_power(power))
    impact_rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(items, key=lambda i: (i["priority"], impact_rank[i["impact"]], i["kind"] != "attention"))
