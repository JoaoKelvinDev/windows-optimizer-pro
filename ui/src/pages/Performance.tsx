import { ArrowRight, BatteryMedium, CircleAlert, Info, Lock, Play, Power, ScrollText, Square, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { LineChart } from "../components/LineChart";
import { formatBytes, formatDateTime, formatPercent } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { AppSettings, Bottleneck, PerfProcessRow, PerfProgress, PerfReport, PerfRun, PerfSample, PerfSystem } from "../lib/types";
import { useAppHidden } from "../lib/useAppVisibility";
import { NAV_ITEMS, type Navigate } from "../nav";

export const PERF_POLL_MS = 1000;
export const DURATIONS = [
  { s: 30, label: "30 segundos" },
  { s: 60, label: "1 minuto" },
  { s: 120, label: "2 minutos" },
  { s: 300, label: "5 minutos" },
];

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");
const CONFIDENCE = { high: "alta", medium: "média", low: "baixa" } as const;
const PRIORITY_TONE = { 1: "border-bad/50 text-bad", 2: "border-warn/50 text-warn", 3: "border-line text-muted" } as const;

function periodText(s: number): string {
  return s >= 90 ? `${(s / 60).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} min` : `${Math.round(s)} s`;
}

function avg(samples: PerfSample[], key: "cpu" | "ram" | "disk"): number | null {
  const v = samples.map((s) => s[key]).filter((x): x is number => typeof x === "number");
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}

export function Performance({ onNavigate }: { onNavigate?: Navigate }) {
  const [duration, setDuration] = useState(120);
  const [progress, setProgress] = useState<PerfProgress | null>(null);
  const [report, setReport] = useState<PerfReport | null | undefined>(undefined);
  const [system, setSystem] = useState<PerfReport | null>(null);
  const [runs, setRuns] = useState<PerfRun[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const hidden = useAppHidden();

  useEffect(() => {  // 5C: duração padrão escolhida em Configurações
    call<AppSettings>("settings.get_all")
      .then((s) => { const d = s["performance.default_seconds"]; if (d) setDuration(d); })
      .catch(() => {});
  }, []);

  const loadHistory = useCallback(() => {
    call<{ runs: PerfRun[] }>("perf.history").then((r) => setRuns(r.runs)).catch((e) => setError(errorText(e)));
  }, []);

  useEffect(() => {
    Promise.all([call<PerfProgress>("perf.measure_status"), call<{ report: PerfReport | null }>("perf.last")])
      .then(([p, last]) => {
        setProgress(p);
        const r = p.report ?? last.report;
        setReport(r);
        // sem medição gravada: mostra ao menos eventos, inicialização e energia
        if (!r) call<PerfReport>("perf.system").then(setSystem).catch((e) => setError(errorText(e)));
      })
      .catch((e) => {
        setError(errorText(e));
        setReport(null);
      });
    loadHistory();
  }, [loadHistory]);

  const running = progress?.state === "running";
  useEffect(() => {
    // a medição continua no motor mesmo minimizada; só a atualização da tela pausa
    if (!running || hidden) return;
    const t = setTimeout(() => {
      call<PerfProgress>("perf.measure_status")
        .then((p) => {
          setProgress(p);
          if (p.state !== "running") {
            if (p.report) setReport(p.report);
            loadHistory();
          }
        })
        .catch((e) => setError(errorText(e)));
      setTick((n) => n + 1);
    }, PERF_POLL_MS);
    return () => clearTimeout(t);
  }, [running, hidden, tick, loadHistory]);

  const start = async () => {
    try {
      setError(null);
      setProgress(await call<PerfProgress>("perf.measure_start", { duration_s: duration }));
    } catch (e) {
      setError(errorText(e));
    }
  };
  const cancel = () => call("perf.measure_cancel").catch((e) => setError(errorText(e)));
  const openRun = (id: number) =>
    call<{ report: PerfReport }>("perf.get", { run_id: id }).then((r) => setReport(r.report)).catch((e) => setError(errorText(e)));

  const shown = report ?? system;

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 md:px-8 py-5 md:py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Desempenho</h1>
          <p className="mt-1 text-sm text-muted">Gargalos identificados com evidências, período observado e nível de confiança.</p>
        </div>
        <p className="flex items-center gap-1.5 text-[12px] text-faint">
          <Lock size={13} /> Somente diagnóstico: nada é alterado.
        </p>
      </header>

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{error}</span>
        </div>
      )}

      {running && progress ? (
        <RunningMeasurement progress={progress} onCancel={cancel} />
      ) : (
        <section aria-label="Iniciar medição" className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-line bg-panel p-4">
          <div className="text-[13px]">
            <label className="flex items-center gap-2">
              Duração da medição
              <select value={duration} onChange={(e) => setDuration(Number(e.target.value))} className="rounded-md border border-line bg-panel-2 px-2 py-1 text-[13px]">
                {DURATIONS.map((d) => <option key={d.s} value={d.s}>{d.label}</option>)}
              </select>
            </label>
            <p className="mt-1 text-[12px] text-faint">Use o computador normalmente enquanto mede: o objetivo é observar o seu uso real.</p>
            {progress?.state === "cancelled" && <p className="text-[12px] text-muted">A medição foi cancelada.</p>}
            {progress?.state === "error" && <p className="text-[12px] text-bad">{progress.error}</p>}
          </div>
          <button type="button" onClick={() => void start()} className="inline-flex items-center gap-1.5 rounded-md border border-accent/60 bg-accent/15 px-3 py-1.5 text-[13px] hover:bg-accent/25">
            <Play size={14} /> Medir agora
          </button>
        </section>
      )}

      {report === null && !running && (
        <p className="text-[13px] text-muted">Nenhuma medição feita ainda. Abaixo, o que já dá para saber sem medir.</p>
      )}

      {shown && <ReportView report={shown} onNavigate={onNavigate} />}

      {runs.length > 0 && (
        <section aria-label="Medições anteriores" className="rounded-lg border border-line bg-panel p-4">
          <h2 className="text-[13px] font-medium">Medições anteriores</h2>
          <ul className="mt-2 divide-y divide-line/60 text-[12px]">
            {runs.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => void openRun(r.id)} aria-current={report?.id === r.id ? "true" : undefined}
                  className={`flex w-full flex-wrap items-center justify-between gap-3 px-2 py-1.5 text-left hover:bg-panel-2 ${report?.id === r.id ? "bg-accent/10" : ""}`}>
                  <span>{formatDateTime(r.started_at)} · {periodText(r.duration_s)}{r.source === "full_scan" ? " · na análise completa" : ""}</span>
                  <span className="text-muted tabular-nums">
                    CPU {r.summary.cpu_avg ?? "—"}% · RAM {r.summary.ram_avg ?? "—"}% · {r.summary.attention} gargalo(s)
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function RunningMeasurement({ progress, onCancel }: { progress: PerfProgress; onCancel: () => void }) {
  const dur = progress.duration_s ?? 1;
  const el = progress.elapsed_s ?? 0;
  const recent = progress.recent ?? [];
  const now = recent.length ? recent[recent.length - 1].t : Date.now() / 1000;
  return (
    <section aria-label="Medição em andamento" className="rounded-lg border border-line bg-panel p-4">
      <div className="flex items-center justify-between gap-4">
        <div className="text-[13px]">
          <span className="font-medium">Medindo…</span>{" "}
          <span className="text-muted tabular-nums">{Math.round(el)} de {Math.round(dur)} s · {progress.samples ?? 0} amostras</span>
          {progress.source === "full_scan" && <span className="text-faint"> (parte da análise completa)</span>}
        </div>
        <button type="button" onClick={onCancel} className="inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 text-[13px] hover:border-bad/60">
          <Square size={13} /> Cancelar
        </button>
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-panel-2" role="progressbar" aria-valuenow={Math.round((el / dur) * 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full bg-accent" style={{ width: `${Math.min(100, (el / dur) * 100)}%` }} />
      </div>
      {recent.length > 1 && (
        <div className="mt-3 grid gap-3 md:grid-cols-3">
          {(["cpu", "ram", "disk"] as const).map((k) => (
            <LineChart key={k} title={{ cpu: "CPU", ram: "RAM", disk: "Disco (tempo ativo)" }[k]}
              points={recent.map((s) => ({ t: s.t, v: s[k] }))} windowSeconds={Math.max(dur, 10)} now={now} height={100} startLabel="início" endLabel="agora" />
          ))}
        </div>
      )}
    </section>
  );
}

function ReportView({ report, onNavigate }: { report: PerfReport; onNavigate?: Navigate }) {
  const m = report.measurement;
  const attention = report.bottlenecks.filter((b) => b.kind === "attention");
  const info = report.bottlenecks.filter((b) => b.kind === "info");
  return (
    <>
      {m && (
        <section aria-label="Resumo da medição" className="space-y-3">
          <p className="text-[12px] text-muted">
            Medição de {m.started_at ? formatDateTime(m.started_at) : "—"} · {periodText(m.period_s)} · {m.samples.length} amostras
            {report.source === "full_scan" ? " · feita na análise completa" : ""}
          </p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="CPU média" value={fmtPct(avg(m.samples, "cpu"))} />
            <Tile label="RAM média" value={fmtPct(avg(m.samples, "ram"))} hint={`de ${formatBytes(m.total_memory_bytes)}`} />
            <Tile label="Disco (tempo ativo médio)" value={fmtPct(avg(m.samples, "disk"))} hint={m.disk_kinds?.length ? m.disk_kinds.join(", ") : undefined} />
            <Tile label="Gargalos" value={String(attention.length)} hint={`${info.length} constatação(ões) para conhecimento`} />
          </div>
        </section>
      )}

      <section aria-label="Gargalos" className="rounded-lg border border-line bg-panel p-4">
        <h2 className="flex items-center gap-1.5 text-[13px] font-medium"><CircleAlert size={14} className="text-warn" /> Gargalos identificados ({attention.length})</h2>
        {attention.length === 0 ? (
          <p className="mt-2 text-[13px] text-muted">
            {m ? "Nenhum gargalo identificado neste período." : "Nenhum gargalo identificado nos eventos, na inicialização e na energia. Faça uma medição para avaliar CPU, memória e disco."}
          </p>
        ) : (
          <ul className="mt-3 space-y-2">{attention.map((b) => <BottleneckCard key={b.id} b={b} onNavigate={onNavigate} />)}</ul>
        )}
        {info.length > 0 && (
          <>
            <h3 className="mt-4 flex items-center gap-1.5 text-[13px] font-medium text-muted"><Info size={14} /> Para conhecimento ({info.length})</h3>
            <ul className="mt-2 space-y-2">{info.map((b) => <BottleneckCard key={b.id} b={b} onNavigate={onNavigate} />)}</ul>
          </>
        )}
      </section>

      {m && <MeasurementDetail m={m} />}
      <SystemView system={report.system} />
    </>
  );
}

const fmtPct = (v: number | null) => (v === null ? "—" : formatPercent(v));

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-line bg-panel px-4 py-3">
      <div className="text-[12px] text-muted">{label}</div>
      <div className="mt-1 font-display text-2xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="text-[11px] text-faint">{hint}</div>}
    </div>
  );
}

function BottleneckCard({ b, onNavigate }: { b: Bottleneck; onNavigate?: Navigate }) {
  const screen = b.screen !== "performance" ? NAV_ITEMS.find((n) => n.id === b.screen) : undefined;
  return (
    <li className="rounded-md border border-line/70 px-3 py-2">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            {b.kind === "attention" && (
              <span className={`rounded border px-1.5 text-[11px] ${PRIORITY_TONE[b.priority]}`}>Prioridade {b.priority_label}</span>
            )}
            <span className="text-[13px] font-medium">{b.title}</span>
          </div>
          <p className="mt-0.5 text-[12px] text-muted">{b.problem}</p>
        </div>
        {screen && onNavigate && (
          <button type="button" onClick={() => onNavigate(screen.id)} className="inline-flex shrink-0 items-center gap-1 text-[12px] text-accent hover:underline">
            Ver em {screen.label} <ArrowRight size={12} />
          </button>
        )}
      </div>
      <dl className="mt-2 grid gap-x-4 gap-y-1 text-[12px] [overflow-wrap:anywhere] sm:grid-cols-[auto_minmax(0,1fr)]">
        <dt className="text-faint">Evidências</dt>
        <dd><ul className="space-y-0.5 selectable">{b.evidence.map((e, i) => <li key={i}>• {e}</li>)}</ul></dd>
        <dt className="text-faint">Período observado</dt><dd>{b.period}</dd>
        <dt className="text-faint">Impacto estimado</dt><dd>{b.impact_label}</dd>
        <dt className="text-faint">Possível causa</dt><dd>{b.cause}</dd>
        <dt className="text-faint">Recomendação</dt><dd>{b.recommendation}</dd>
        <dt className="text-faint">Confiança</dt><dd>{CONFIDENCE[b.confidence]}</dd>
      </dl>
    </li>
  );
}

function MeasurementDetail({ m }: { m: NonNullable<PerfReport["measurement"]> }) {
  const now = m.samples.length ? m.samples[m.samples.length - 1].t : 0;
  const win = Math.max(m.period_s, 10);
  const unavailable = Object.values(m.unavailable ?? {});
  return (
    <section aria-label="Detalhes da medição" className="space-y-4 rounded-lg border border-line bg-panel p-4">
      <h2 className="text-[13px] font-medium">Detalhes da medição</h2>
      <div className="grid gap-3 md:grid-cols-3">
        {(["cpu", "ram", "disk"] as const).map((k) => (
          <LineChart key={k} title={{ cpu: "CPU", ram: "RAM", disk: "Disco (tempo ativo)" }[k]}
            points={m.samples.map((s) => ({ t: s.t, v: s[k] }))} windowSeconds={win} now={now} height={110} startLabel="início" endLabel="fim" />
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <ProcTable title="Mais CPU (média do período)" rows={m.processes.by_cpu} value={(r) => formatPercent(r.cpu_avg)} />
        <ProcTable title="Mais memória (média)" rows={m.processes.by_memory} value={(r) => formatBytes(r.memory_avg_bytes)} />
        <ProcTable title="Mais E/S (média)" rows={m.processes.by_io} value={(r) => `${formatBytes(r.io_bps_avg)}/s`} note="Inclui disco, rede e dispositivos." />
      </div>
      {unavailable.length > 0 && <p className="text-[12px] text-faint">Indisponível nesta medição: {unavailable.join(" ")}</p>}
    </section>
  );
}

function ProcTable({ title, rows, value, note }: { title: string; rows: PerfProcessRow[]; value: (r: PerfProcessRow) => string; note?: string }) {
  return (
    <div>
      <h3 className="text-[12px] text-muted">{title}</h3>
      {rows.length === 0 ? (
        <p className="mt-1 text-[12px] text-faint">Sem dados.</p>
      ) : (
        <ul className="mt-1 space-y-0.5 text-[12px]">
          {rows.slice(0, 6).map((r) => (
            <li key={r.name} className="flex justify-between gap-2">
              <span className="truncate" title={r.name}>{r.name}{r.instances > 1 ? <span className="text-faint"> ×{r.instances}</span> : null}</span>
              <span className="shrink-0 tabular-nums text-muted">{value(r)}</span>
            </li>
          ))}
        </ul>
      )}
      {note && <p className="mt-1 text-[11px] text-faint">{note}</p>}
    </div>
  );
}

function SystemView({ system }: { system: PerfSystem }) {
  const { boot, problems, power } = system;
  const boots = boot.source === "diagnostics" ? [] : boot.system_boots;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <section aria-label="Inicialização" className="rounded-lg border border-line bg-panel p-4 text-[12px]">
        <h2 className="flex items-center gap-1.5 text-[13px] font-medium"><Power size={14} /> Inicialização</h2>
        {boot.source === "diagnostics" ? (
          <ul className="mt-2 space-y-0.5">
            {boot.boots.map((b, i) => (
              <li key={i} className="flex justify-between"><span>{b.start ? formatDateTime(b.start) : "—"}</span><span className="tabular-nums">{b.boot_s ?? "—"} s</span></li>
            ))}
          </ul>
        ) : boots.length ? (
          <>
            <p className="mt-1 text-faint">Do início do Windows até o logon (inclui o tempo na tela de bloqueio).</p>
            <ul className="mt-2 space-y-0.5">
              {boots.slice(0, 6).map((b) => (
                <li key={b.start} className="flex justify-between gap-2">
                  <span>{formatDateTime(b.start)} <span className="text-faint">· {b.type_label}</span></span>
                  <span className="tabular-nums">{b.to_logon_s !== null ? `${Math.round(b.to_logon_s)} s` : "—"}</span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="mt-2 text-muted">Nenhuma inicialização registrada nos últimos 30 dias.</p>
        )}
        {boot.official_reason && <p className="mt-2 text-faint">{boot.official_reason}</p>}
        {boot.fast_startup !== null && (
          <p className="mt-1 text-faint">Inicialização Rápida: {boot.fast_startup ? "em uso" : "não usada nas inicializações recentes"}.</p>
        )}
      </section>

      <section aria-label="Eventos do sistema" className="rounded-lg border border-line bg-panel p-4 text-[12px]">
        <h2 className="flex items-center gap-1.5 text-[13px] font-medium"><ScrollText size={14} /> Eventos do sistema ({problems.days} dias)</h2>
        {problems.categories.length === 0 ? (
          <p className="mt-2 text-muted">Nenhum evento relevante de estabilidade.</p>
        ) : (
          <ul className="mt-2 space-y-1">
            {problems.categories.map((c) => (
              <li key={c.id}>
                <div className="flex justify-between gap-2"><span>{c.label}</span><span className="tabular-nums">{c.count}</span></div>
                {c.top && c.top.length > 0 && <div className="text-faint">{c.top.slice(0, 3).map((t) => `${t.name} (${t.count})`).join(", ")}</div>}
              </li>
            ))}
          </ul>
        )}
        {problems.errors.map((e) => <p key={e} className="mt-1 text-warn">{e}</p>)}
      </section>

      <section aria-label="Energia" className="rounded-lg border border-line bg-panel p-4 text-[12px]">
        <h2 className="flex items-center gap-1.5 text-[13px] font-medium"><BatteryMedium size={14} /> Energia</h2>
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
          <dt className="text-faint">Plano</dt><dd>{power.plan.scheme_name ?? "—"}</dd>
          <dt className="text-faint">Modo</dt><dd>{power.plan.mode_label ?? "—"}</dd>
          {power.battery.present ? (
            <>
              <dt className="text-faint">Bateria</dt>
              <dd>{power.battery.percent}% · {power.battery.plugged_in ? "na tomada" : "usando a bateria"}</dd>
              <dt className="text-faint">Desgaste</dt>
              <dd>{power.battery.wear_percent != null ? `${power.battery.wear_percent}%` : "não informado"}{power.battery.cycles ? ` · ${power.battery.cycles} ciclos` : ""}</dd>
            </>
          ) : (
            <><dt className="text-faint">Bateria</dt><dd>{power.battery.present === false ? "não há" : "não informada"}</dd></>
          )}
        </dl>
        {power.plan.error && <p className="mt-1 text-warn">{power.plan.error}</p>}
        {power.battery.error && <p className="mt-1 text-faint">{power.battery.error}</p>}
      </section>
    </div>
  );
}
