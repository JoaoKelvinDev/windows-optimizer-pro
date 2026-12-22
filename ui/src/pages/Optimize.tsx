import { ArrowRight, Check, ChevronDown, ChevronRight, Info, RefreshCw, ShieldAlert, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { RecommendationCard } from "../components/HealthIndex";
import { PlanFlow } from "../components/PlanFlow";
import { formatDateTime } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { OptimizeAction, OptimizeCreateResult, OptimizeList, OptimizeTier, Plan } from "../lib/types";
import type { Navigate } from "../nav";

/**
 * Otimização inteligente (spec 8; Etapa 4F-2). Reúne as recomendações da última análise numa lista revisável.
 * Cada item é conferido AGORA pelo motor. As escolhidas viram UM plano, com a mesma revisão, dupla confirmação,
 * registro e reversão das outras telas. Nada é pré-selecionado nem executado sem as duas confirmações.
 */

const MODES: { id: OptimizeTier; label: string; text: string }[] = [
  { id: "safe", label: "Segura", text: "Só ações de baixo risco que podem ser desfeitas. Mesmo aqui, você escolhe e confirma cada uma." },
  { id: "custom", label: "Personalizada", text: "Todas as ações de baixo e moderado risco, escolhidas uma a uma." },
  { id: "advanced", label: "Avançada", text: "Inclui ações de alto risco, com detalhes técnicos. A confirmação final pede o nome digitado." },
];
const VISIBLE: Record<OptimizeTier, OptimizeTier[]> = { safe: ["safe"], custom: ["safe", "custom"], advanced: ["safe", "custom", "advanced"] };
const RISK = { low: "baixo", moderate: "moderado", high: "alto", protected: "protegido", unknown: "não determinado" } as const;
const RISK_TONE = { low: "text-ok", moderate: "text-warn", high: "text-bad", protected: "text-bad", unknown: "text-bad" } as const;
const MODULE = { cleanup: "Limpeza", startup: "Inicialização", services: "Serviços" } as Record<string, string>;
const STATUS = { resolved: "Já está como pretendido", gone: "Não existe mais", unavailable: "Indisponível agora" } as const;

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao falar com o motor.");

export function Optimize({ onNavigate }: { onNavigate?: Navigate }) {
  const [data, setData] = useState<OptimizeList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<OptimizeTier>("safe");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string[] | null>(null);
  const [flow, setFlow] = useState<Plan | null>(null);
  const [showOther, setShowOther] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await call<OptimizeList>("optimize.list"));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const ready = useMemo(() => (data?.actions ?? []).filter((a) => a.check.status === "ready" && a.tier), [data]);
  const visible = ready.filter((a) => VISIBLE[mode].includes(a.tier as OptimizeTier));
  const others = (data?.actions ?? []).filter((a) => a.check.status !== "ready");
  const chosen = visible.filter((a) => picked.has(a.id));
  const safeIds = ready.filter((a) => a.tier === "safe").map((a) => a.id);

  const toggle = (id: number) =>
    setPicked((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const review = async () => {
    if (!chosen.length) return;
    setBusy(true);
    setNotice(null);
    try {
      const r = await call<OptimizeCreateResult>("optimize.create", {
        recommendation_ids: chosen.map((a) => a.id), bulk_low_risk: mode === "safe",
      });
      const name = (id?: number) => data?.actions.find((a) => a.id === id)?.action ?? "Item";
      const notes = [
        ...r.skipped.map((s) => `${s.action ?? name(s.recommendation_id)}: ${s.reason}`),
        ...r.rejected.map((x) => `${x.display.name ?? name(x.recommendation_id)}: ${x.reason}`),
      ];
      if (r.plan) {
        setFlow(r.plan);
        setNotice(notes.length ? notes : null);
      } else {
        setNotice([r.message ?? "Nenhuma das ações escolhidas pode ser feita agora.", ...notes]);
      }
    } catch (e) {
      setNotice([errorText(e)]);
    } finally {
      setBusy(false);
    }
  };

  const closeFlow = (executed: boolean) => {
    setFlow(null);
    if (executed) {
      setPicked(new Set());
      setNotice(null);
      void load();
    }
  };

  const scan = data?.scan ?? null;

  return (
    <div className="flex min-h-full flex-col">
      <header className="flex flex-wrap items-end justify-between gap-4 px-4 md:px-8 pt-5 md:pt-8 pb-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Otimização inteligente</h1>
          <p className="mt-1 text-sm text-muted">
            {scan?.finished_at
              ? `Recomendações da análise de ${formatDateTime(scan.finished_at)}, conferidas agora.`
              : loading ? "Lendo recomendações…" : "Nenhuma análise completa ainda."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {onNavigate && (
            <button type="button" onClick={() => onNavigate("analysis")}
              className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[13px] hover:border-accent/60">
              Nova análise <ArrowRight size={14} />
            </button>
          )}
          <button type="button" onClick={() => void load()} disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[13px] hover:border-accent/60 disabled:opacity-50">
            <RefreshCw size={14} /> {loading ? "Conferindo…" : "Conferir de novo"}
          </button>
        </div>
      </header>

      <div className="grow space-y-4 px-4 pb-6 md:px-8">
        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
            <span className="text-muted">{error}</span>
          </div>
        )}
        {scan?.stale && (
          <p role="status" className="flex items-start gap-2 rounded-lg border border-warn/40 bg-warn/5 px-4 py-2 text-[13px] text-muted">
            <TriangleAlert size={15} className="mt-0.5 shrink-0 text-warn" />
            A análise tem mais de {data?.stale_days} dias. Os itens são conferidos agora, mas novas oportunidades só aparecem com uma nova análise.
          </p>
        )}
        {data && !scan && (
          <div className="rounded-lg border border-line bg-panel px-4 py-6 text-center text-[13px] text-muted">
            Faça uma análise completa para ver as recomendações aqui.
            {onNavigate && (
              <button type="button" onClick={() => onNavigate("analysis")} className="ml-2 text-accent hover:underline">Ir para Análise completa</button>
            )}
          </div>
        )}

        {scan && (
          <>
            <div role="tablist" aria-label="Modalidade" className="flex flex-wrap gap-1.5">
              {MODES.map((m) => {
                const n = ready.filter((a) => VISIBLE[m.id].includes(a.tier as OptimizeTier)).length;
                return (
                  <button key={m.id} type="button" role="tab" aria-selected={mode === m.id} onClick={() => setMode(m.id)}
                    className={`rounded-full border px-3 py-1 text-[13px] transition-colors ${
                      mode === m.id ? "border-accent/60 bg-accent/10 text-fg" : "border-line text-muted hover:text-fg"}`}>
                    {m.label}<span className="ml-1.5 text-faint tabular-nums">{n}</span>
                  </button>
                );
              })}
            </div>
            <p className="flex items-start gap-1.5 text-[12px] text-faint">
              <Info size={13} className="mt-0.5 shrink-0" /> {MODES.find((m) => m.id === mode)?.text} Nada é feito sem a revisão e a
              dupla confirmação; o que for alterado fica registrado e, quando possível, pode ser desfeito.
            </p>

            {notice && (
              <ul role="status" className="space-y-0.5 rounded-lg border border-line bg-panel px-4 py-2 text-[13px] text-muted">
                {notice.map((n, i) => <li key={i}>{n}</li>)}
              </ul>
            )}

            {visible.length === 0 ? (
              <p className="rounded-lg border border-line bg-panel px-4 py-4 text-[13px] text-muted">
                Nenhuma ação {mode === "safe" ? "segura" : ""} disponível agora.
                {mode !== "advanced" && " Veja as outras modalidades."}
              </p>
            ) : (
              <ul aria-label="Ações recomendadas" className="space-y-2">
                {visible.map((a) => (
                  <ActionCard key={a.id} a={a} picked={picked.has(a.id)} onToggle={() => toggle(a.id)} advanced={mode === "advanced"} />
                ))}
              </ul>
            )}

            {others.length > 0 && (
              <section>
                <button type="button" aria-expanded={showOther} onClick={() => setShowOther((o) => !o)}
                  className="inline-flex items-center gap-1 text-[13px] text-muted hover:text-fg">
                  {showOther ? <ChevronDown size={14} /> : <ChevronRight size={14} />} Já resolvidas ou indisponíveis ({others.length})
                </button>
                {showOther && (
                  <ul className="mt-2 space-y-1.5">
                    {others.map((a) => (
                      <li key={a.id} className="rounded-md border border-line/70 px-3 py-2 text-[13px]">
                        <div className="flex flex-wrap items-center gap-2">
                          {a.check.status === "resolved" && <Check size={14} className="text-ok" />}
                          <span className="font-medium">{a.action}</span>
                          <span className="text-[12px] text-faint">{STATUS[a.check.status as keyof typeof STATUS]}</span>
                        </div>
                        {a.check.reason && <p className="text-[12px] text-muted">{a.check.reason}</p>}
                        {a.applied && <p className="text-[12px] text-faint">Feita pelo plano {a.applied.plan_id}.</p>}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}

            {(data?.manual.length ?? 0) > 0 && (
              <section>
                <h2 className="mb-2 text-[14px] font-medium">Orientações (feitas por você)</h2>
                <p className="mb-2 text-[12px] text-faint">O aplicativo não executa estas: são verificações ou ajustes com as ferramentas do Windows.</p>
                <ul className="space-y-2">
                  {data?.manual.map((r) => <RecommendationCard key={r.id} r={r} onNavigate={onNavigate} brief />)}
                </ul>
              </section>
            )}
          </>
        )}
      </div>

      {scan && visible.length > 0 && (
        <footer className="sticky bottom-0 z-20 flex flex-wrap items-center justify-between gap-3 border-t border-line bg-panel px-4 md:px-8 py-3 text-[13px]">
          <span className="text-muted">
            {chosen.length} de {visible.length} selecionada(s)
            {chosen.some((a) => a.check.requires_admin) && (
              <span className="ml-2 inline-flex items-center gap-1 text-warn"><ShieldAlert size={13} /> inclui itens que pedem administrador (UAC)</span>
            )}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {mode === "safe" && safeIds.length > 0 && (
              <button type="button" onClick={() => setPicked((cur) => new Set([...cur, ...safeIds]))}
                className="rounded-md border border-line px-2.5 py-1.5 hover:border-accent/60">
                Selecionar todas as seguras
              </button>
            )}
            {chosen.length > 0 && (
              <button type="button" onClick={() => setPicked(new Set())} className="rounded-md px-2.5 py-1.5 text-muted hover:text-fg">Limpar seleção</button>
            )}
            <button type="button" disabled={!chosen.length || busy} onClick={() => void review()}
              className="rounded-md border border-accent/60 bg-accent/15 px-3 py-1.5 hover:bg-accent/25 disabled:opacity-40">
              {busy ? "Montando revisão…" : `Revisar ${chosen.length} ação(ões)…`}
            </button>
          </div>
        </footer>
      )}

      {flow && <PlanFlow plan={flow} title="Otimização inteligente" onClose={closeFlow} />}
    </div>
  );
}

function ActionCard({ a, picked, onToggle, advanced }: { a: OptimizeAction; picked: boolean; onToggle: () => void; advanced: boolean }) {
  const [open, setOpen] = useState(advanced);
  useEffect(() => setOpen(advanced), [advanced]);
  const c = a.check;
  const tech = c.technical;
  return (
    <li className={`rounded-lg border px-3 py-2.5 ${picked ? "border-accent/60 bg-accent/5" : "border-line bg-panel"}`}>
      <div className="flex items-start gap-3">
        <input type="checkbox" checked={picked} onChange={onToggle} aria-label={`Selecionar: ${a.action}`} className="mt-1" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded border border-line px-1.5 text-[11px] text-muted">{MODULE[a.module] ?? a.module}</span>
            <span className="text-[13px] font-medium">{a.action}</span>
          </div>
          <p className="mt-0.5 text-[12px] text-muted">{a.reason}</p>
          <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[12px]">
            <span>Risco <span className={RISK_TONE[a.risk_now]}>{RISK[a.risk_now]}</span></span>
            <span className={a.reversible_now ? "text-faint" : "text-warn"}>{a.reversible_now ? "Pode ser desfeito" : "Não pode ser desfeito"}</span>
            {c.requires_admin && <span className="inline-flex items-center gap-1 text-warn"><ShieldAlert size={12} /> Administrador (UAC)</span>}
            {c.needs_phrase && <span className="text-bad">Confirmação com o nome digitado</span>}
            {a.applied && <span className="text-faint">Já feita antes pelo plano {a.applied.plan_id}</span>}
          </div>
          <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="mt-1 text-[12px] text-accent hover:underline">
            {open ? "Ocultar detalhes" : "Detalhes"}
          </button>
          {open && (
            <dl className="mt-2 grid gap-x-4 gap-y-1 text-[12px] [overflow-wrap:anywhere] sm:grid-cols-[auto_minmax(0,1fr)]">
              <dt className="text-faint">O que será feito</dt><dd>{a.action}</dd>
              <dt className="text-faint">Por quê</dt><dd>{a.reason}</dd>
              <dt className="text-faint">Evidências</dt>
              <dd><ul className="space-y-0.5 selectable">{a.evidence.map((e, i) => <li key={i}>• {e}</li>)}</ul></dd>
              <dt className="text-faint">Benefício esperado</dt><dd>{a.benefit}</dd>
              <dt className="text-faint">Efeito colateral</dt><dd>{a.side_effects}</dd>
              <dt className="text-faint">Reversão</dt><dd>{a.reversible_now ? a.reversal ?? "Possível" : "Não é possível desfazer"}</dd>
              <dt className="text-faint">Administrador</dt><dd>{c.requires_admin ? "Exige (o Windows pede permissão)" : "Não exige"}</dd>
              <dt className="text-faint">Estado atual → pretendido</dt><dd>{c.current ?? a.current_state} → {a.target_state}</dd>
              {advanced && tech && (
                <>
                  <dt className="text-faint">Técnico</dt>
                  <dd className="font-mono text-[11px] break-all text-muted selectable">
                    {tech.operation}
                    {tech.rules && ` · categorias: ${tech.rules.map((r) => r.label).join(", ")}`}
                    {tech.target && ` · ${JSON.stringify(tech.target)}`}
                    {tech.path && <div>{tech.path}</div>}
                    {tech.note && <div className="font-sans">{tech.note}</div>}
                  </dd>
                </>
              )}
            </dl>
          )}
        </div>
      </div>
    </li>
  );
}
