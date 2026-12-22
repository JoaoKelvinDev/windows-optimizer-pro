import type { Navigate } from "../nav";
import {
  Activity,
  Archive,
  CircleAlert,
  Cpu,
  HardDrive,
  MemoryStick,
  Pause,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { HealthIndexView, RecommendationCard } from "../components/HealthIndex";
import { LineChart } from "../components/LineChart";
import { SystemInventory, UsageBar } from "../components/SystemInventory";
import { formatBytes, formatDateTime, formatPercent } from "../lib/format";
import { call } from "../lib/rpc";
import type { Alert, HistoryPoint, QuarantineSummary, ScanDetail, ScanListItem } from "../lib/types";
import { REFRESH_OPTIONS, useLiveMetrics } from "../lib/useLiveMetrics";

const RANGES = [
  { label: "1 min", seconds: 60 },
  { label: "5 min", seconds: 300 },
  { label: "15 min", seconds: 900 },
  { label: "30 min", seconds: 1800 },
];

export function Dashboard({ onNavigate }: { onNavigate?: Navigate } = {}) {
  const live = useLiveMetrics();
  const [range, setRange] = useState(300);
  const s = live.latest;
  const now = s?.t ?? Date.now() / 1000;
  const series = (key: keyof Omit<HistoryPoint, "t">) => live.points.map((p) => ({ t: p.t, v: p[key] }));

  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 md:px-8 py-5 md:py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Dashboard</h1>
          <p className="mt-1 flex items-center gap-2 text-sm text-muted">
            {live.paused ? (
              <>
                <Pause size={14} /> Atualização pausada enquanto a janela está minimizada.
              </>
            ) : (
              <>
                {/* indicador fixo: animação contínua redesenharia a tela o tempo todo */}
                <span className="inline-flex size-2 rounded-full bg-ok" aria-hidden />

                {s ? `Ao vivo · última leitura ${formatDateTime(s.ts)}` : "Iniciando leituras…"}
              </>
            )}
          </p>
        </div>
        <label className="flex items-center gap-2 text-[13px] text-muted">
          Atualizar a cada
          <select
            value={live.refreshSeconds}
            onChange={(e) => void live.setRefreshSeconds(Number(e.target.value))}
            className="rounded-md border border-line bg-panel-2 px-2 py-1 text-fg"
          >
            {REFRESH_OPTIONS.map((o) => (
              <option key={o} value={o}>
                {o} s
              </option>
            ))}
          </select>
        </label>
      </header>

      {live.error && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span>
            <span className="font-medium text-bad">Leituras em tempo real indisponíveis.</span>{" "}
            <span className="text-muted">{live.error} Nova tentativa a cada {live.refreshSeconds} s.</span>
          </span>
        </div>
      )}

      {live.alerts.length > 0 && <Alerts alerts={live.alerts} />}

      <QuarantineNotice onNavigate={onNavigate} />

      <section aria-label="Uso atual" className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile
          icon={Cpu}
          label="CPU"
          value={s?.cpu.percent ?? null}
          reason={s?.unavailable.cpu}
          sub={s ? `${s.cpu.per_core.length} processadores lógicos` : undefined}
          source={s?.sources.cpu}
        />
        <StatTile
          icon={MemoryStick}
          label="Memória RAM"
          value={s?.memory.percent ?? null}
          sub={s ? `${formatBytes(s.memory.available_bytes)} disponíveis de ${formatBytes(s.memory.total_bytes)}` : undefined}
          source={s?.sources.memory}
        />
        <StatTile
          icon={HardDrive}
          label="Disco (tempo ativo)"
          value={s?.disk.active_percent ?? null}
          reason={s?.unavailable.disk_active}
          sub={s && s.disk.read_bps !== null && s.disk.write_bps !== null
            ? `Leitura ${formatBytes(s.disk.read_bps)}/s · Escrita ${formatBytes(s.disk.write_bps)}/s`
            : undefined}
          source={s?.sources.disk_active}
        />
        <StatTile
          icon={Activity}
          label="Processos ativos"
          value={s?.processes ?? null}
          isCount
          sub="Detalhes na tela Processos"
          source={s?.sources.processes}
        />
      </section>

      <section aria-labelledby="charts-title" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="charts-title" className="font-display text-lg font-semibold">Uso ao longo da sessão</h2>
          <div role="group" aria-label="Período exibido" className="flex rounded-md border border-line bg-panel p-0.5">
            {RANGES.map((r) => (
              <button
                key={r.seconds}
                type="button"
                aria-pressed={range === r.seconds}
                onClick={() => setRange(r.seconds)}
                className={`rounded px-2.5 py-1 text-[12px] ${range === r.seconds ? "bg-panel-2 text-fg" : "text-muted hover:text-fg"}`}
              >
                {r.label}
              </button>
            ))}
          </div>
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          {([["CPU", "cpu"], ["Memória RAM", "ram"], ["Disco (tempo ativo)", "disk"]] as const).map(([title, key]) => (
            <figure key={key} className="rounded-xl border border-line bg-panel p-4">
              <figcaption className="mb-2 text-[13px] font-medium text-muted">{title}</figcaption>
              <LineChart title={title} points={series(key)} windowSeconds={range} now={now} />
            </figure>
          ))}
        </div>
        <p className="text-[12px] text-faint">
          Histórico mantido apenas durante esta sessão (até 30 min). Passe o mouse sobre um gráfico para ver cada leitura.
        </p>
      </section>

      {s && s.volumes.length > 0 && (
        <section aria-labelledby="space-title">
          <h2 id="space-title" className="mb-3 font-display text-lg font-semibold">Espaço livre</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {s.volumes.map((v) => (
              <div key={v.mountpoint} className="rounded-xl border border-line bg-panel p-4" title={`Fonte: ${s.sources.volumes}`}>
                <div className="mb-2 flex items-baseline justify-between">
                  <span className="font-medium">{v.mountpoint}</span>
                  <span className="text-[12px] text-muted">{formatPercent(v.percent_used)} usado</span>
                </div>
                <UsageBar percent={v.percent_used} />
                <div className="mt-2 text-[12px] text-muted">
                  {formatBytes(v.free_bytes)} livres de {formatBytes(v.total_bytes)}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <LastScan onNavigate={onNavigate} />

      <SystemInventory />
    </div>
  );
}

function level(v: number): { tone: string; label: string } | null {
  if (v >= 90) return { tone: "text-bad", label: "Muito alto" };
  if (v >= 75) return { tone: "text-warn", label: "Alto" };
  return null;
}

interface TileProps {
  icon: LucideIcon;
  label: string;
  value: number | null;
  sub?: string;
  reason?: string;
  source?: string;
  isCount?: boolean;
}

function StatTile({ icon: Icon, label, value, sub, reason, source, isCount }: TileProps) {
  const lvl = value !== null && !isCount ? level(value) : null;
  return (
    <div className="rounded-xl border border-line bg-panel p-4" title={source ? `Fonte: ${source}` : undefined}>
      <div className="mb-2 flex items-center justify-between text-[13px] text-muted">
        <span className="flex items-center gap-2">
          <Icon size={15} className="text-accent" /> {label}
        </span>
        {lvl && (
          <span className={`flex items-center gap-1 text-[12px] font-medium ${lvl.tone}`}>
            <CircleAlert size={13} /> {lvl.label}
          </span>
        )}
      </div>
      {value === null ? (
        <div>
          <div className="font-display text-2xl text-faint">—</div>
          <div className="mt-1 text-[12px] text-faint">{reason ?? "Aguardando leitura…"}</div>
        </div>
      ) : (
        <>
          <div className="font-display text-3xl font-semibold tabular-nums">
            {isCount ? value.toLocaleString("pt-BR") : formatPercent(value)}
          </div>
          {sub && <div className="mt-1 text-[12px] text-muted">{sub}</div>}
        </>
      )}
    </div>
  );
}

function Alerts({ alerts }: { alerts: Alert[] }) {
  return (
    <section aria-label="Alertas" className="space-y-2">
      {alerts.map((a) => {
        const critical = a.severity === "critical";
        return (
          <div
            key={a.id}
            role="status"
            className={`rounded-lg border px-4 py-3 text-[13px] ${critical ? "border-bad/40 bg-bad/5" : "border-warn/40 bg-warn/5"}`}
          >
            <div className={`flex items-center gap-2 font-medium ${critical ? "text-bad" : "text-warn"}`}>
              <TriangleAlert size={15} /> {critical ? "Crítico" : "Atenção"}: {a.title}
            </div>
            <p className="mt-1 text-fg">{a.message}</p>
            <p className="mt-1 text-[12px] text-muted">{a.note}</p>
          </div>
        );
      })}
    </section>
  );
}

const STEP_NUMBER = (v: unknown) => (typeof v === "number" ? v : null);

/** Última análise completa (Etapa 3A) e as contagens que ela registrou. */
function LastScan({ onNavigate }: { onNavigate?: Navigate }) {
  const [scan, setScan] = useState<ScanDetail | null | undefined>(undefined);
  useEffect(() => {
    call<{ scans: ScanListItem[] }>("scan.list")
      .then((r) => {
        const last = r.scans.find((x) => x.status !== "running");
        return last ? call<ScanDetail>("report.get", { scan_id: last.id }) : null;
      })
      .then(setScan)
      .catch(() => setScan(null));
  }, []);
  if (scan === undefined) return null;
  const step = (id: string) => scan?.steps.find((s) => s.id === id)?.summary ?? null;
  const apps = STEP_NUMBER(step("apps")?.total);
  const startup = STEP_NUMBER(step("startup")?.enabled);
  const recoverable = STEP_NUMBER(step("cleanup")?.recoverable_bytes);
  const byKind = scan?.summary?.findings_by_kind ?? {};
  const recs = scan?.recommendations ?? [];
  return (
    <>
    <section aria-label="Saúde e recomendações" className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <div className="rounded-xl border border-line bg-panel p-4">
        <h2 className="mb-2 text-[13px] font-medium text-muted">Índice de saúde</h2>
        {scan?.health ? (
          <>
            <HealthIndexView health={scan.health} compact />
            <p className="mt-2 text-[11px] text-faint">Da análise de {formatDateTime(scan.started_at)}.</p>
          </>
        ) : (
          <p className="text-[13px] text-muted">
            {scan ? "A última análise não calculou o índice (feita antes desta versão ou interrompida)." : "Calculado na análise completa."}
          </p>
        )}
        {onNavigate && (
          <button type="button" onClick={() => onNavigate("analysis")}
            className="mt-3 rounded-md border border-accent/60 bg-accent/15 px-3 py-1.5 text-[13px] hover:bg-accent/25">
            Analisar computador
          </button>
        )}
      </div>
      <div className="rounded-xl border border-line bg-panel p-4">
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-[13px] font-medium text-muted">
            Recomendações pendentes{scan?.health ? `: ${recs.length}` : ""}
          </h2>
          {scan && onNavigate && (
            <span className="flex gap-3">
              {recs.length > 0 && (
                <button type="button" onClick={() => onNavigate("optimize")} className="text-[12px] text-accent hover:underline">
                  Abrir Otimização inteligente
                </button>
              )}
              <button type="button" onClick={() => onNavigate("reports")} className="text-[12px] text-accent hover:underline">
                Ver relatório completo
              </button>
            </span>
          )}
        </div>
        {!scan?.health ? (
          <p className="text-[13px] text-muted">Aparecem depois de uma análise completa.</p>
        ) : recs.length === 0 ? (
          <p className="text-[13px] text-muted">Nenhuma recomendação na última análise.</p>
        ) : (
          <>
            <p className="mb-2 text-[12px] text-faint">As 3 de maior prioridade. Nada é executado sem sua seleção e dupla confirmação.</p>
            <ul className="space-y-2">
              {recs.slice(0, 3).map((r) => <RecommendationCard key={r.id} r={r} onNavigate={onNavigate} brief />)}
            </ul>
          </>
        )}
      </div>
    </section>
    <section aria-label="Última análise completa" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
      <div className="rounded-lg border border-line bg-panel px-4 py-3 sm:col-span-2">
        <div className="text-[12px] text-muted">Última análise completa</div>
        {scan ? (
          <>
            <div className="mt-1 text-[15px] font-medium">{formatDateTime(scan.started_at)}</div>
            <div className="mt-0.5 text-[12px] text-muted">
              {(byKind.attention ?? 0)} merecem atenção · {(byKind.opportunity ?? 0)} podem ser avaliados
              {scan.status === "partial" ? " · análise parcial" : ""}
            </div>
          </>
        ) : (
          <div className="mt-1 text-[13px] text-muted">Nenhuma análise completa feita ainda.</div>
        )}
        {onNavigate && (
          <button type="button" onClick={() => onNavigate("analysis")} className="mt-2 text-[12px] text-accent hover:underline">
            {scan ? "Ver resultado ou analisar de novo" : "Fazer a primeira análise"}
          </button>
        )}
      </div>
      <div className="rounded-lg border border-line bg-panel px-4 py-3">
        <div className="text-[12px] text-muted">Aplicativos instalados</div>
        <div className="mt-1 font-display text-2xl font-semibold tabular-nums">{apps ?? "—"}</div>
        <div className="text-[11px] text-faint">{apps !== null ? "na última análise" : "aparece após uma análise completa"}</div>
      </div>
      <div className="rounded-lg border border-line bg-panel px-4 py-3">
        <div className="text-[12px] text-muted">Programas na inicialização</div>
        <div className="mt-1 font-display text-2xl font-semibold tabular-nums">{startup ?? "—"}</div>
        <div className="text-[11px] text-faint">{startup !== null ? "ativados, na última análise" : "aparece após uma análise completa"}</div>
      </div>
      <div className="rounded-lg border border-line bg-panel px-4 py-3">
        <div className="text-[12px] text-muted">Espaço recuperável</div>
        <div className="mt-1 font-display text-2xl font-semibold tabular-nums">{recoverable !== null ? formatBytes(recoverable) : "—"}</div>
        {recoverable !== null && onNavigate ? (
          <button type="button" onClick={() => onNavigate("cleanup")} className="text-[11px] text-accent hover:underline">ver na Limpeza</button>
        ) : (
          <div className="text-[11px] text-faint">aparece após uma análise completa</div>
        )}
      </div>
    </section>
    </>
  );
}

/** Quarentena com prazo vencido: só avisa. Esvaziar é uma operação com dupla confirmação na Limpeza. */
function QuarantineNotice({ onNavigate }: { onNavigate?: Navigate }) {
  const [q, setQ] = useState<QuarantineSummary | null>(null);
  useEffect(() => {
    call<QuarantineSummary>("quarantine.summary").then(setQ).catch(() => setQ(null));
  }, []);
  if (!q || !q.expired_groups) return null;
  return (
    <div role="status" aria-label="Quarentena vencida" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-warn/40 bg-warn/5 px-4 py-3 text-[13px]">
      <span className="flex items-center gap-2">
        <Archive size={15} className="shrink-0 text-warn" />
        <span>
          A quarentena tem {formatBytes(q.expired_bytes)} com mais de {q.retention_days} dias. Nada é apagado sozinho: revise e esvazie quando quiser.
        </span>
      </span>
      {onNavigate && (
        <button type="button" onClick={() => onNavigate("cleanup")} className="text-[12px] text-accent hover:underline">Revisar na Limpeza</button>
      )}
    </div>
  );
}
