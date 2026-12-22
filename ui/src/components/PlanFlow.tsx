import { CircleCheck, CircleX, Loader2, ShieldAlert, Square, TriangleAlert, X } from "lucide-react";
import { useEffect, useState } from "react";
import { formatBytes } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { OperationResult, Plan, PlanItem, PlanRejected, PlanRisk, PlanStatus } from "../lib/types";
import { openScreen } from "../nav";

/**
 * Dupla confirmação (spec 18; ARCHITECTURE 9). Recebe um plano já CRIADO (a lista congelada).
 * 1. Revisão: a lista exata, com risco, efeito e reversão de cada item; os recusados com motivo.
 * 2. Confirmação final: totais, avisos, frases de alto risco e o código do plano. Só aqui o motor
 *    recebe plan.authorize (com o hash exibido) e plan.execute (com o token de uso único).
 * 3. Execução com progresso e cancelamento; 4. Resultado por item.
 * Fechar/voltar antes da execução cancela o plano: nada é executado.
 */

export const PLAN_POLL_MS = 500;

const nf = new Intl.NumberFormat("pt-BR");
const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao falar com o motor.");

const RISK: Record<PlanRisk, { label: string; tone: string }> = {
  low: { label: "Baixo risco", tone: "text-ok border-ok/40" },
  moderate: { label: "Risco moderado", tone: "text-warn border-warn/40" },
  high: { label: "Alto risco", tone: "text-bad border-bad/40" },
};

const RESULT: Record<OperationResult, { label: string; tone: string }> = {
  running: { label: "Em andamento", tone: "text-muted" },
  success: { label: "Concluído", tone: "text-ok" },
  failed: { label: "Falhou", tone: "text-bad" },
  skipped_changed: { label: "Não executado: mudou depois da revisão", tone: "text-warn" },
  skipped_blocked: { label: "Não executado: bloqueado", tone: "text-warn" },
  cancelled: { label: "Cancelado", tone: "text-muted" },
};

type Step = "review" | "final" | "running" | "result";

interface Props {
  plan: Plan;
  title: string;
  /** chamado ao fechar; `executed` indica se algo chegou a ser executado */
  onClose: (executed: boolean) => void;
}

export function PlanFlow({ plan, title, onClose }: Props) {
  const [step, setStep] = useState<Step>("review");
  const [status, setStatus] = useState<PlanStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [phrases, setPhrases] = useState<Record<string, string>>({});
  const [tick, setTick] = useState(0);

  const items = plan.items;
  const total = plan.estimated_bytes;
  const files = items.reduce((n, i) => n + (i.display.files ?? 0), 0);
  const irreversible = items.filter((i) => i.display.warning);
  const phraseItems = items.filter((i) => i.needs_phrase);
  const adminCount = items.filter((i) => i.requires_admin).length;
  const phrasesOk = phraseItems.every((i) => (phrases[String(i.id)] ?? "").trim().toLowerCase() === (i.confirm_phrase ?? "").trim().toLowerCase());

  const running = step === "running";
  useEffect(() => {
    if (!running) return;
    const t = setTimeout(() => {
      call<PlanStatus>("plan.status", { plan_id: plan.id })
        .then((s) => {
          setStatus(s);
          if (!s.running && s.status !== "executing") setStep("result");
        })
        .catch((e) => setError(errorText(e)));
      setTick((n) => n + 1);
    }, PLAN_POLL_MS);
    return () => clearTimeout(t);
  }, [running, tick, plan.id]);

  const abandon = async () => {
    try {
      await call("plan.cancel", { plan_id: plan.id });
    } catch {
      // plano expirado ou já cancelado: nada a fazer, nada foi executado
    }
    onClose(false);
  };

  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      const auth = await call<{ token: string }>("plan.authorize", { plan_id: plan.id, content_hash: plan.content_hash, phrases });
      await call("plan.execute", { plan_id: plan.id, token: auth.token });
      setStep("running");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const stop = () => call("plan.cancel", { plan_id: plan.id }).catch((e) => setError(errorText(e)));

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-3 sm:p-6">
      <div role="dialog" aria-modal="true" aria-label={title} className="flex max-h-full w-full max-w-3xl flex-col rounded-xl border border-line bg-panel shadow-xl">
        <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
          <div>
            <h2 className="font-display text-lg font-semibold">{title}</h2>
            <Steps step={step} />
          </div>
          {(step === "review" || step === "final") && (
            <button type="button" onClick={() => void abandon()} aria-label="Fechar sem executar" className="rounded p-1 text-muted hover:text-fg">
              <X size={18} />
            </button>
          )}
        </header>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4 text-[13px]">
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-3 py-2">
              <TriangleAlert size={15} className="mt-0.5 shrink-0 text-bad" />
              <span className="text-muted">{error}</span>
            </div>
          )}

          {step === "review" && (
            <>
              <p className="text-muted">
                Esta é a lista exata que será executada. Nada foi alterado até agora. Confira cada item antes de continuar.
              </p>
              <ul className="space-y-2">{items.map((i) => <ItemCard key={i.id} item={i} />)}</ul>
              {plan.rejected.length > 0 && <Rejected rejected={plan.rejected} />}
            </>
          )}

          {step === "final" && (
            <>
              <section aria-label="Resumo final" className="grid gap-3 sm:grid-cols-3">
                <Tile label="Itens" value={nf.format(items.length)} />
                <Tile label="Arquivos" value={files ? nf.format(files) : "—"} />
                <Tile label="Tamanho" value={total ? formatBytes(total) : "—"} />
              </section>
              <ul className="space-y-1">
                {items.map((i) => (
                  <li key={i.id} className="flex items-center justify-between gap-3 border-b border-line/50 py-1">
                    <span className="min-w-0 truncate">{i.display.name}</span>
                    <span className="flex shrink-0 items-center gap-3">
                      <RiskBadge risk={i.risk} />
                      {i.display.size_bytes !== undefined && <span className="tabular-nums text-muted">{formatBytes(i.display.size_bytes)}</span>}
                    </span>
                  </li>
                ))}
              </ul>
              {irreversible.length > 0 && (
                <div className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-3 py-2">
                  <ShieldAlert size={15} className="mt-0.5 shrink-0 text-bad" />
                  <div>
                    <div className="font-medium text-bad">Não pode ser desfeito</div>
                    <ul className="text-muted">{irreversible.map((i) => <li key={i.id}>{i.display.name}: {i.display.warning}</li>)}</ul>
                  </div>
                </div>
              )}
              {adminCount > 0 && (
                <div role="note" aria-label="Permissão de administrador" className="flex items-start gap-2 rounded-lg border border-warn/40 bg-warn/5 px-3 py-2">
                  <ShieldAlert size={15} className="mt-0.5 shrink-0 text-warn" />
                  <span className="text-muted">
                    {adminCount === 1 ? "1 item vai" : `${nf.format(adminCount)} itens vão`} pedir permissão de administrador (UAC).
                    O Windows mostra o pedido depois dos demais itens; se você recusar, só {adminCount === 1 ? "esse item é pulado" : "esses itens são pulados"}.
                  </span>
                </div>
              )}
              {phraseItems.map((i) => (
                <label key={i.id} className="block">
                  <span className="text-muted">Item de alto risco. Para confirmar, digite: <span className="font-medium text-fg selectable">{i.confirm_phrase}</span></span>
                  <input
                    value={phrases[String(i.id)] ?? ""}
                    onChange={(e) => setPhrases((p) => ({ ...p, [String(i.id)]: e.target.value }))}
                    className="mt-1 w-full rounded-md border border-line bg-panel-2 px-2 py-1"
                    aria-label={`Confirmação de ${i.display.name}`}
                  />
                </label>
              ))}
              <label className="flex items-start gap-2">
                <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} className="mt-0.5" />
                <span>Revisei a lista e quero executar exatamente estes {nf.format(items.length)} item(ns).</span>
              </label>
              <p className="text-[11px] text-faint">
                Código do plano: <span className="selectable font-mono">{plan.content_hash.slice(0, 16)}</span>. Itens que mudarem antes da execução são pulados, nunca ampliados.
              </p>
            </>
          )}

          {(step === "running" || step === "result") && <Progress plan={plan} status={status} />}
        </div>

        <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-5 py-3">
          {step === "review" && (
            <>
              <button type="button" onClick={() => void abandon()} className="rounded-md border border-line px-3 py-1.5 hover:border-fg/40">Cancelar</button>
              <button type="button" onClick={() => setStep("final")} className="rounded-md border border-accent/60 bg-accent/15 px-3 py-1.5 hover:bg-accent/25">
                Continuar para a confirmação final
              </button>
            </>
          )}
          {step === "final" && (
            <>
              <button type="button" onClick={() => setStep("review")} disabled={busy} className="rounded-md border border-line px-3 py-1.5 hover:border-fg/40">Voltar</button>
              <button type="button" onClick={() => void abandon()} disabled={busy} className="rounded-md border border-line px-3 py-1.5 hover:border-fg/40">Cancelar</button>
              <button
                type="button"
                onClick={() => void confirm()}
                disabled={!agreed || !phrasesOk || busy}
                className="rounded-md border border-accent/60 bg-accent/25 px-3 py-1.5 font-medium enabled:hover:bg-accent/35 disabled:opacity-40"
              >
                Confirmar e executar
              </button>
            </>
          )}
          {step === "running" && (
            <button type="button" onClick={() => void stop()} disabled={status?.cancel_requested} className="inline-flex items-center gap-1.5 rounded-md border border-line px-3 py-1.5 hover:border-bad/60 disabled:opacity-40">
              <Square size={13} /> {status?.cancel_requested ? "Cancelando…" : "Cancelar o restante"}
            </button>
          )}
          {step === "result" && (
            <>
              <button type="button" onClick={() => { onClose(true); openScreen("history"); }}
                className="rounded-md border border-line px-3 py-1.5 hover:border-fg/40">Ver no Histórico</button>
              <button type="button" onClick={() => onClose(true)} className="rounded-md border border-accent/60 bg-accent/15 px-3 py-1.5 hover:bg-accent/25">Fechar</button>
            </>
          )}
        </footer>
      </div>
    </div>
  );
}

function Steps({ step }: { step: Step }) {
  const labels: [Step, string][] = [["review", "1. Revisão"], ["final", "2. Confirmação final"], ["running", "3. Execução"]];
  const order = { review: 0, final: 1, running: 2, result: 2 };
  return (
    <ol className="mt-1 flex flex-wrap gap-x-3 text-[11px]">
      {labels.map(([s, l]) => (
        <li key={s} className={order[s] === order[step] ? "font-medium text-accent" : order[s] < order[step] ? "text-muted" : "text-faint"}>{l}</li>
      ))}
    </ol>
  );
}

function RiskBadge({ risk }: { risk: PlanRisk }) {
  return <span className={`rounded border px-1.5 py-px text-[11px] ${RISK[risk].tone}`}>{RISK[risk].label}</span>;
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-line px-3 py-2">
      <div className="text-[11px] text-muted">{label}</div>
      <div className="font-display text-xl font-semibold tabular-nums">{value}</div>
    </div>
  );
}

function ItemCard({ item }: { item: PlanItem }) {
  const d = item.display;
  const partial = typeof d.eligible_files === "number" && d.files !== undefined && d.eligible_files > d.files;
  return (
    <li className="rounded-md border border-line/70 px-3 py-2">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="font-medium">{d.name}</div>
          {d.path && <div className="break-all text-[11px] text-faint selectable">{d.path}</div>}
        </div>
        <div className="shrink-0 text-right">
          {d.size_bytes !== undefined && <div className="font-display text-[15px] font-semibold tabular-nums">{formatBytes(d.size_bytes)}</div>}
          {d.files !== undefined && <div className="text-[11px] text-faint tabular-nums">{nf.format(d.files)} arquivo(s)</div>}
        </div>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <RiskBadge risk={item.risk} />
        {item.requires_admin && <span className="text-[11px] text-warn">exige administrador</span>}
      </div>
      {d.what && <p className="mt-1">{d.what}</p>}
      {partial && <p className="text-[12px] text-muted">Nesta vez entram {nf.format(d.files!)} de {nf.format(d.eligible_files!)} arquivos; o restante fica para a próxima limpeza.</p>}
      {d.effects && <p className="text-[12px] text-muted">{d.effects}</p>}
      {d.note && <p className="text-[12px] text-faint">{d.note}</p>}
      {d.warning && <p className="text-[12px] font-medium text-bad">{d.warning}</p>}
      {d.reversal && <p className="text-[12px] text-faint">Reversão: {d.reversal}</p>}
    </li>
  );
}

function Rejected({ rejected }: { rejected: PlanRejected[] }) {
  return (
    <details className="rounded-md border border-line/70 px-3 py-2">
      <summary className="cursor-pointer text-muted hover:text-fg">{rejected.length} item(ns) não entram no plano</summary>
      <ul className="mt-1 space-y-0.5 text-[12px]">
        {rejected.map((r) => (
          <li key={r.index}><span className="font-medium">{r.display.name ?? r.operation_type}</span>: <span className="text-muted">{r.reason}</span></li>
        ))}
      </ul>
    </details>
  );
}

function detail(item: PlanItem): string | null {
  const s = item.operation?.state_after;
  if (!s) return null;
  const n = (k: string) => (typeof s[k] === "number" ? (s[k] as number) : 0);
  if (item.operation_type === "cleanup.quarantine_files") {
    const parts = [`${nf.format(n("moved"))} movido(s) para a quarentena`];
    if (n("in_use")) parts.push(`${nf.format(n("in_use"))} em uso (ficaram no lugar)`);
    if (n("changed")) parts.push(`${nf.format(n("changed"))} mudaram depois da revisão (ficaram no lugar)`);
    if (n("gone")) parts.push(`${nf.format(n("gone"))} já não existiam`);
    if (n("failed")) parts.push(`${nf.format(n("failed"))} com erro`);
    if (s.cancelled) parts.push("interrompido pelo cancelamento");
    return parts.join(" · ");
  }
  if (item.operation_type === "quarantine.purge") return `${nf.format(n("deleted"))} arquivo(s) excluído(s) definitivamente`;
  if (item.operation_type === "cleanup.delivery_optimization") return n("bytes_left") ? `${formatBytes(n("bytes_left"))} continuaram no cache (arquivos em uso pelo Windows)` : "Cache limpo";
  if (item.operation_type === "app.uninstall") {
    const head = s.installed === false ? "Desinstalado" : s.installed === null ? "Não foi possível confirmar daqui" : "Ainda instalado";
    return typeof s.note === "string" ? `${head}. ${s.note}` : head;
  }
  if (item.operation_type === "cleanup.empty_recycle_bin") return n("items_left") ? `${nf.format(n("items_left"))} item(ns) continuaram na Lixeira` : "Lixeira esvaziada";
  return null;
}

function Progress({ plan, status }: { plan: Plan; status: PlanStatus | null }) {
  const items = status?.items ?? plan.items;
  const done = status?.done ?? 0;
  const total = status?.total ?? plan.items.length;
  const finished = status && !status.running && status.status !== "executing";
  const freed = items.reduce((n, i) => n + (i.operation?.result === "success" ? i.operation.bytes ?? 0 : 0), 0);
  return (
    <>
      <div className="flex items-center justify-between gap-3">
        <span className="font-medium">
          {finished ? (status.status === "done" ? "Concluído" : status.status === "cancelled" ? "Cancelado" : status.status === "partial" ? "Concluído em parte" : "Não concluído") : "Executando…"}
        </span>
        <span className="tabular-nums text-muted">{done} de {total} item(ns){freed ? ` · ${formatBytes(freed)}` : ""}</span>
      </div>
      {!finished && items.some((i) => i.operation_type === "app.uninstall") && status?.elevation !== "waiting" && (
        <div role="status" className="rounded-lg border border-line px-3 py-2 text-muted">
          O desinstalador foi aberto em outra janela: siga as instruções dele. Este aplicativo acompanha até ele terminar.
        </div>
      )}
      {!finished && status?.elevation === "waiting" && (
        <div role="status" className="flex items-center gap-2 rounded-lg border border-warn/40 bg-warn/5 px-3 py-2">
          <ShieldAlert size={15} className="shrink-0 text-warn" />
          <span>Aguardando sua permissão no Windows… Responda ao pedido de administrador (UAC) para continuar.</span>
        </div>
      )}
      {status?.elevation === "denied" && (
        <div role="status" className="rounded-lg border border-line px-3 py-2 text-muted">Permissão de administrador negada: os itens que exigiam administrador não foram executados.</div>
      )}
      <div className="h-1.5 overflow-hidden rounded-full bg-panel-2" role="progressbar" aria-valuenow={Math.round((done / Math.max(total, 1)) * 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full bg-accent" style={{ width: `${(done / Math.max(total, 1)) * 100}%` }} />
      </div>
      <ul className="space-y-1.5">
        {items.map((i) => {
          const op = i.operation;
          const current = status?.current_item === i.id;
          return (
            <li key={i.id} className="rounded-md border border-line/60 px-3 py-1.5">
              <div className="flex items-center justify-between gap-3">
                <span className="flex min-w-0 items-center gap-1.5">
                  {op?.result === "success" ? <CircleCheck size={14} className="shrink-0 text-ok" /> : op && op.result !== "running" ? <CircleX size={14} className="shrink-0 text-warn" /> : current ? <Loader2 size={14} className="shrink-0 text-accent" /> : <span className="size-3.5 shrink-0" />}
                  <span className="truncate">{i.display.name}</span>
                </span>
                <span className={`shrink-0 text-[12px] ${op ? RESULT[op.result].tone : "text-faint"}`}>
                  {op ? RESULT[op.result].label : current ? "Em andamento" : "Aguardando"}
                  {op?.result === "success" && op.bytes ? ` · ${formatBytes(op.bytes)}` : ""}
                </span>
              </div>
              {detail(i) && <div className="text-[12px] text-muted">{detail(i)}</div>}
              {op?.error && <div className="text-[12px] text-muted">{op.error}</div>}
            </li>
          );
        })}
      </ul>
    </>
  );
}
