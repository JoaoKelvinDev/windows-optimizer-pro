import { BAND_TONE } from "../components/HealthIndex";
import { ArrowRight, CircleAlert, CircleCheck, CircleDashed, CircleMinus, CircleX, Info, Lightbulb, Loader, Lock, Play, Square, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { formatBytes, formatDateTime } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { AppSettings, Finding, FindingKind, LiveScan, ScanDetail, ScanListItem, ScanStep, StepStatus } from "../lib/types";
import { useAppHidden } from "../lib/useAppVisibility";
import { NAV_ITEMS, type Navigate } from "../nav";

export const SCAN_STATUS_POLL_MS = 1000;

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");

const STATUS_LABEL: Record<string, string> = {
  pending: "Aguardando", running: "Em andamento", completed: "Concluída", partial: "Parcial", failed: "Falhou",
  skipped: "Pulada", cancelled: "Cancelada",
};
const STATE_TONE: Record<string, string> = {
  completed: "text-ok", partial: "text-warn", failed: "text-bad", cancelled: "text-muted", running: "text-accent",
};

const KIND = {
  attention: { label: "Merecem atenção", icon: CircleAlert, tone: "text-warn", hint: "Itens a investigar: nome, local ou assinatura não conferem, ou faltam informações." },
  opportunity: { label: "Podem ser avaliados", icon: Lightbulb, tone: "text-accent", hint: "Itens que podem liberar recursos, sempre com sua decisão." },
  info: { label: "Para conhecimento", icon: Info, tone: "text-muted", hint: "Constatações sem ação sugerida." },
} as const;
const KIND_ORDER: FindingKind[] = ["attention", "opportunity", "info"];
const RISK = { low: "baixo", moderate: "moderado", high: "alto", protected: "protegido", unknown: "não determinado" } as const;
const CONFIDENCE = { high: "alta", medium: "média", low: "baixa" } as const;
const MODULE_LABEL: Record<string, string> = {
  system: "Sistema", processes: "Processos", apps: "Aplicativos", startup: "Inicialização", services: "Serviços", storage: "Armazenamento", cleanup: "Limpeza", performance: "Desempenho",
};

function StepIcon({ status }: { status: StepStatus }) {
  const map = {
    pending: [CircleDashed, "text-faint"], running: [Loader, "text-accent"], completed: [CircleCheck, "text-ok"],
    partial: [TriangleAlert, "text-warn"], failed: [CircleX, "text-bad"], skipped: [CircleMinus, "text-faint"],
  } as const;
  const [Icon, tone] = map[status];
  return <Icon size={15} className={`shrink-0 ${tone}`} aria-hidden />;
}

export function Analysis({ onNavigate }: { onNavigate?: Navigate }) {
  const [live, setLive] = useState<LiveScan | null>(null);
  const [history, setHistory] = useState<ScanListItem[] | null>(null);
  const [detail, setDetail] = useState<ScanDetail | null>(null);
  const [includeStorage, setIncludeStorage] = useState(false);

  useEffect(() => {  // 5C: padrão escolhido em Configurações
    call<AppSettings>("settings.get_all")
      .then((s) => { if (typeof s["scan.include_storage"] === "boolean") setIncludeStorage(s["scan.include_storage"]); })
      .catch(() => {});
  }, []);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const hidden = useAppHidden();

  const loadHistory = useCallback(async (selectId?: number) => {
    try {
      const r = await call<{ scans: ScanListItem[] }>("scan.list");
      setHistory(r.scans);
      const id = selectId ?? r.scans[0]?.id;
      if (id !== undefined) setDetail(await call<ScanDetail>("scan.get", { scan_id: id }));
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    call<LiveScan>("scan.status").then(setLive).catch((e) => setError(errorText(e)));
    void loadHistory();
  }, [loadHistory]);

  const running = live?.state === "running";
  useEffect(() => {
    if (!running || hidden) return;
    const t = setTimeout(() => {
      call<LiveScan>("scan.status")
        .then((s) => {
          setLive(s);
          if (s.state !== "running") void loadHistory(s.scan_id);
        })
        .catch((e) => setError(errorText(e)));
      setTick((n) => n + 1);
    }, SCAN_STATUS_POLL_MS);
    return () => clearTimeout(t);
  }, [running, hidden, tick, loadHistory]);

  const start = async () => {
    try {
      setError(null);
      setLive(await call<LiveScan>("scan.start", { include_storage: includeStorage }));
    } catch (e) {
      setError(errorText(e));
    }
  };
  const cancel = () => call("scan.cancel").catch((e) => setError(errorText(e)));

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 md:px-8 py-5 md:py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Análise completa</h1>
          <p className="mt-1 text-sm text-muted">Executa todos os módulos de diagnóstico e reúne o que merece sua atenção.</p>
        </div>
        <p className="flex items-center gap-1.5 text-[12px] text-faint">
          <Lock size={13} /> Somente leitura: nada é apagado, encerrado ou alterado.
        </p>
      </header>

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{error}</span>
        </div>
      )}

      {running && live?.steps ? (
        <RunningScan live={live} onCancel={cancel} />
      ) : (
        <section aria-label="Iniciar análise" className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-line bg-panel p-4">
          <label className="flex items-start gap-2 text-[13px]">
            <input type="checkbox" checked={includeStorage} onChange={(e) => setIncludeStorage(e.target.checked)} className="mt-0.5" />
            <span>
              Incluir análise do armazenamento do disco do Windows
              <span className="block text-[12px] text-faint">Leva de 1 a 3 minutos a mais. Sem ela, a análise dura cerca de 1 minuto (inclui 30 s de medição de desempenho).</span>
            </span>
          </label>
          <button type="button" onClick={() => void start()} className="inline-flex items-center gap-1.5 rounded-md border border-accent/60 bg-accent/15 px-3 py-1.5 text-[13px] hover:bg-accent/25">
            <Play size={14} /> Iniciar análise completa
          </button>
        </section>
      )}

      {!running && detail && <ScanResult detail={detail} onNavigate={onNavigate} />}
      {!running && history && history.length === 0 && (
        <p className="text-[13px] text-muted">Nenhuma análise completa foi feita ainda neste computador.</p>
      )}

      {history && history.length > 0 && (
        <section aria-label="Análises anteriores" className="rounded-lg border border-line bg-panel p-4">
          <h2 className="text-[13px] font-medium">Análises anteriores</h2>
          <ul className="mt-2 divide-y divide-line/60 text-[12px]">
            {history.map((h) => (
              <li key={h.id}>
                <button
                  type="button"
                  onClick={() => void loadHistory(h.id)}
                  aria-current={detail?.id === h.id ? "true" : undefined}
                  className={`flex w-full items-center justify-between gap-3 px-2 py-1.5 text-left hover:bg-panel-2 ${detail?.id === h.id ? "bg-accent/10" : ""}`}
                >
                  <span>{formatDateTime(h.started_at)}{h.options.include_storage ? " · com armazenamento" : ""}</span>
                  <span className="flex items-center gap-3">
                    <span className={STATE_TONE[h.status]}>{STATUS_LABEL[h.status]}</span>
                    <span className="text-muted tabular-nums">{h.summary?.findings ?? 0} achado(s)</span>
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

function RunningScan({ live, onCancel }: { live: LiveScan; onCancel: () => void }) {
  const steps = live.steps ?? [];
  const done = steps.filter((s) => !["pending", "running"].includes(s.status)).length;
  return (
    <section aria-label="Análise em andamento" className="rounded-lg border border-line bg-panel p-4">
      <div className="flex items-center justify-between gap-4">
        <div className="text-[13px]">
          <span className="font-medium">Analisando…</span>{" "}
          <span className="text-muted tabular-nums">{done} de {steps.length} etapas · {Math.round(live.elapsed_s ?? 0)} s</span>
        </div>
        <button type="button" onClick={onCancel} className="inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 text-[13px] hover:border-bad/60">
          <Square size={13} /> Cancelar
        </button>
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-panel-2" role="progressbar" aria-valuenow={Math.round((done / Math.max(steps.length, 1)) * 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full bg-accent" style={{ width: `${(done / Math.max(steps.length, 1)) * 100}%` }} />
      </div>
      <StepList steps={steps} />
    </section>
  );
}

function StepList({ steps, labels }: { steps: ScanStep[]; labels?: Record<string, string> }) {
  return (
    <ol className="mt-3 space-y-1 text-[13px]">
      {steps.map((s) => (
        <li key={s.id} className="flex items-start gap-2">
          <StepIcon status={s.status} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap justify-between gap-x-3">
              <span>{s.label ?? labels?.[s.id] ?? s.id}</span>
              <span className="text-[12px] text-muted tabular-nums">
                {STATUS_LABEL[s.status]}
                {s.duration_ms !== null && ` · ${(s.duration_ms / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`}
              </span>
            </div>
            {s.detail && <div className="text-[12px] text-faint">{s.detail}</div>}
            {s.error && <div className="text-[12px] text-warn">{s.error}</div>}
          </div>
        </li>
      ))}
    </ol>
  );
}

const STEP_LABELS: Record<string, string> = {
  performance: "Desempenho (medição de 30 s)", system: "Sistema e hardware", processes: "Processos", apps: "Aplicativos instalados", startup: "Inicialização",
  services: "Serviços do Windows", signatures: "Assinaturas digitais", cleanup: "Limpeza (o que pode ser recuperado)", storage: "Armazenamento (disco do Windows)",
  findings: "Consolidação dos achados", recommendations: "Recomendações e índice de saúde",
};

function ScanResult({ detail, onNavigate }: { detail: ScanDetail; onNavigate?: Navigate }) {
  const byKind = (k: FindingKind) => detail.findings.filter((f) => f.kind === k);
  const duration = detail.finished_at ? (new Date(detail.finished_at).getTime() - new Date(detail.started_at).getTime()) / 1000 : null;
  return (
    <section aria-label="Resultado da análise" className="space-y-4">
      <div className="rounded-lg border border-line bg-panel p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <h2 className="text-[15px] font-medium">
            Análise de {formatDateTime(detail.started_at)}:{" "}
            <span className={STATE_TONE[detail.status]}>{STATUS_LABEL[detail.status]}</span>
          </h2>
          <span className="text-[12px] text-muted">
            {duration !== null && `${Math.round(duration)} s · `}
            {detail.system?.os}{detail.system?.version ? ` ${detail.system.version}` : ""}
            {detail.system?.ram_bytes ? ` · ${formatBytes(detail.system.ram_bytes)} de RAM` : ""}
          </span>
        </div>
        {detail.status === "partial" && (
          <p className="mt-1 text-[12px] text-warn">Algumas etapas não terminaram por completo; os resultados das demais são válidos.</p>
        )}
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          {KIND_ORDER.map((k) => {
            const K = KIND[k];
            return (
              <div key={k} className="rounded-md bg-panel-2 px-3 py-2">
                <div className={`flex items-center gap-1.5 text-[12px] ${K.tone}`}><K.icon size={13} /> {K.label}</div>
                <div className="mt-0.5 font-display text-xl font-semibold tabular-nums">{byKind(k).length}</div>
              </div>
            );
          })}
        </div>
        {detail.health && (
          <div className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded-md bg-panel-2 px-3 py-2 text-[12px]">
            <span>Índice de saúde</span>
            <span className={`font-display text-xl font-semibold tabular-nums ${BAND_TONE[detail.health.band]}`}>{detail.health.score}</span>
            <span className={BAND_TONE[detail.health.band]}>{detail.health.band_label}{detail.health.partial ? " (parcial)" : ""}</span>
            <span className="text-muted">· {detail.recommendations?.length ?? 0} recomendação(ões)</span>
            {onNavigate && (
              <button type="button" onClick={() => onNavigate("reports")} className="text-accent hover:underline">Ver relatório completo</button>
            )}
            {onNavigate && (detail.recommendations?.length ?? 0) > 0 && (
              <button type="button" onClick={() => onNavigate("optimize")} className="text-accent hover:underline">Abrir Otimização inteligente</button>
            )}
          </div>
        )}
        <details className="mt-3">
          <summary className="cursor-pointer text-[12px] text-muted hover:text-fg">Etapas da análise</summary>
          <StepList steps={detail.steps} labels={STEP_LABELS} />
        </details>
      </div>

      {detail.findings.length === 0 && (
        <p className="rounded-lg border border-line bg-panel p-4 text-[13px] text-muted">
          Nenhum item merece atenção ou avaliação nesta análise.
        </p>
      )}
      {KIND_ORDER.map((k) => {
        const items = byKind(k);
        if (!items.length) return null;
        const K = KIND[k];
        return (
          <section key={k} aria-label={K.label} className="rounded-lg border border-line bg-panel p-4">
            <h3 className={`flex items-center gap-1.5 text-[13px] font-medium ${K.tone}`}><K.icon size={14} /> {K.label} ({items.length})</h3>
            <p className="mt-0.5 text-[12px] text-faint">{K.hint}</p>
            <ul className="mt-3 space-y-2">
              {items.map((f) => <FindingRow key={f.id} f={f} onNavigate={onNavigate} />)}
            </ul>
          </section>
        );
      })}
    </section>
  );
}

function FindingRow({ f, onNavigate }: { f: Finding; onNavigate?: Navigate }) {
  const screen = NAV_ITEMS.find((n) => n.id === f.screen);
  return (
    <li className="rounded-md border border-line/70 px-3 py-2">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-[13px] font-medium break-words">{f.title}</div>
          <div className="mt-0.5 text-[12px] text-muted">{f.detail}</div>
        </div>
        {screen && onNavigate && (
          <button type="button" onClick={() => onNavigate(screen.id)} className="inline-flex shrink-0 items-center gap-1 text-[12px] text-accent hover:underline">
            Ver em {screen.label} <ArrowRight size={12} />
          </button>
        )}
      </div>
      <div className="mt-1 text-[11px] text-faint">
        {MODULE_LABEL[f.module] ?? f.module} · {f.classification} · risco de agir: {RISK[f.risk]} · confiança {CONFIDENCE[f.confidence]}
      </div>
      {f.evidence.length > 0 && (
        <details className="mt-1">
          <summary className="cursor-pointer text-[11px] text-muted hover:text-fg">Evidências</summary>
          <ul className="mt-1 space-y-0.5 text-[12px] text-muted selectable">
            {f.evidence.map((e, n) => <li key={n}>• {e}</li>)}
          </ul>
        </details>
      )}
    </li>
  );
}
