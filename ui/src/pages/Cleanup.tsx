import { ChevronDown, ChevronRight, FolderOpen, Info, Lock, Play, ShieldAlert, Square, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { formatBytes, formatDateTime } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { CleanupCategory, CleanupProgress, CleanupResult, CleanupRisk } from "../lib/types";
import { useAppHidden } from "../lib/useAppVisibility";

export const CLEANUP_POLL_MS = 500;

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");
const nf = new Intl.NumberFormat("pt-BR");

const RISK_LABEL: Record<CleanupRisk, string> = { low: "Baixo risco", moderate: "Risco moderado", high: "Alto risco", protected: "Protegido" };
const RISK_TONE: Record<CleanupRisk, string> = { low: "text-ok", moderate: "text-warn", high: "text-bad", protected: "text-bad" };
const RISK_HINT = {
  low: "Arquivos comprovadamente descartáveis, identificados por critérios confiáveis.",
  moderate: "Caches e dados que podem ser recriados, mas a remoção pode exigir novo carregamento, download ou reabrir o programa.",
  info: "Exibido só para conhecimento. Não entra no total: a remoção deve ser feita pelas ferramentas do próprio Windows.",
} as const;

function ageText(hours: number): string | null {
  if (!hours) return null;
  if (hours % 24 === 0) return `${hours / 24} dia(s)`;
  return `${hours} hora(s)`;
}

export function Cleanup() {
  const [progress, setProgress] = useState<CleanupProgress | null>(null);
  const [result, setResult] = useState<CleanupResult | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const hidden = useAppHidden();

  useEffect(() => {
    Promise.all([call<CleanupProgress>("cleanup.scan_status"), call<{ result: CleanupResult | null }>("cleanup.last")])
      .then(([p, last]) => {
        setProgress(p);
        setResult(p.result ?? last.result);
      })
      .catch((e) => {
        setError(errorText(e));
        setResult(null);
      });
  }, []);

  const running = progress?.state === "running";
  useEffect(() => {
    if (!running || hidden) return;
    const t = setTimeout(() => {
      call<CleanupProgress>("cleanup.scan_status")
        .then((p) => {
          setProgress(p);
          if (p.result) setResult(p.result);
        })
        .catch((e) => setError(errorText(e)));
      setTick((n) => n + 1);
    }, CLEANUP_POLL_MS);
    return () => clearTimeout(t);
  }, [running, hidden, tick]);

  const start = async () => {
    try {
      setError(null);
      setProgress(await call<CleanupProgress>("cleanup.scan_start"));
    } catch (e) {
      setError(errorText(e));
    }
  };
  const cancel = () => call("cleanup.scan_cancel").catch((e) => setError(errorText(e)));
  const reveal = useCallback((path: string) => {
    call("cleanup.reveal", { path }).catch((e) => setError(errorText(e)));
  }, []);

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-8 py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Limpeza inteligente</h1>
          <p className="mt-1 text-sm text-muted">Temporários, caches e restos que podem ser recuperados, com critério e risco de cada categoria.</p>
        </div>
        <p className="flex items-center gap-1.5 text-[12px] text-faint">
          <Lock size={13} /> Somente análise: nada é apagado. A remoção virá na Fase 4, com prévia exata e dupla confirmação.
        </p>
      </header>

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{error}</span>
        </div>
      )}

      {running && progress ? (
        <section aria-label="Análise em andamento" className="rounded-lg border border-line bg-panel p-4">
          <div className="flex items-center justify-between gap-4">
            <div className="min-w-0 text-[13px]">
              <span className="font-medium">Analisando…</span>{" "}
              <span className="text-muted tabular-nums">
                {progress.rules_done ?? 0} de {progress.rules_total ?? 0} categorias · {nf.format(progress.files ?? 0)} arquivos · {formatBytes(progress.bytes ?? 0)}
              </span>
              {progress.current && <div className="truncate text-[12px] text-faint">{progress.current}</div>}
            </div>
            <button type="button" onClick={cancel} className="inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 text-[13px] hover:border-bad/60">
              <Square size={13} /> Cancelar
            </button>
          </div>
          <div
            className="mt-3 h-1.5 overflow-hidden rounded-full bg-panel-2"
            role="progressbar"
            aria-valuenow={Math.round(((progress.rules_done ?? 0) / Math.max(progress.rules_total ?? 1, 1)) * 100)}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div className="h-full bg-accent" style={{ width: `${((progress.rules_done ?? 0) / Math.max(progress.rules_total ?? 1, 1)) * 100}%` }} />
          </div>
        </section>
      ) : (
        <section aria-label="Iniciar análise" className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-line bg-panel p-4">
          <div className="text-[13px]">
            {result ? (
              <>Última análise: <span className="font-medium">{formatDateTime(result.finished_at)}</span></>
            ) : result === null ? (
              "Nenhuma análise de limpeza feita ainda. Leva poucos segundos e não altera nada."
            ) : (
              "Carregando…"
            )}
            {progress?.state === "cancelled" && <div className="text-[12px] text-muted">A análise foi cancelada.</div>}
            {progress?.state === "error" && <div className="text-[12px] text-bad">{progress.error}</div>}
          </div>
          <button type="button" onClick={() => void start()} className="inline-flex items-center gap-1.5 rounded-md border border-accent/60 bg-accent/15 px-3 py-1.5 text-[13px] hover:bg-accent/25">
            <Play size={14} /> {result ? "Analisar de novo" : "Analisar agora"}
          </button>
        </section>
      )}

      {result && <CleanupView result={result} onReveal={reveal} />}
    </div>
  );
}

function CleanupView({ result, onReveal }: { result: CleanupResult; onReveal: (path: string) => void }) {
  const cats = result.categories;
  const shown = (c: CleanupCategory) => c.found && (c.bytes > 0 || c.paths.some((p) => p.access_denied));
  const counted = (risk: CleanupRisk) =>
    cats.filter((c) => c.counted && c.risk === risk && shown(c)).sort((a, b) => b.recoverable_bytes - a.recoverable_bytes);
  const info = cats.filter((c) => !c.counted && c.kind === "info" && (shown(c) || !c.measured)).sort((a, b) => b.bytes - a.bytes);
  const absent = cats.filter((c) => c.counted && !shown(c));
  const adminLabels = cats.filter((c) => result.admin_needed.includes(c.id)).map((c) => c.label);

  return (
    <>
      <section aria-label="Resumo" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Recuperável no total" value={formatBytes(result.recoverable_bytes)} hint={`${nf.format(result.recoverable_files)} arquivo(s) que atendem aos critérios`} />
        <Tile label="Baixo risco" value={formatBytes(result.by_risk.low ?? 0)} tone="text-ok" hint="Pode ser removido com segurança" />
        <Tile label="Risco moderado" value={formatBytes(result.by_risk.moderate ?? 0)} tone="text-warn" hint="Avalie cada categoria" />
        <Tile label="Não contabilizado" value={formatBytes(result.info_bytes)} hint="Só informativo (ferramentas do Windows)" />
      </section>

      {adminLabels.length > 0 && (
        <p className="flex items-start gap-2 rounded-lg border border-line bg-panel px-4 py-3 text-[12px] text-muted">
          <ShieldAlert size={15} className="mt-0.5 shrink-0 text-warn" />
          <span>
            Sem permissão de administrador, o Windows não deixa medir: {adminLabels.join(", ")}. Essas categorias não entram no total.
          </span>
        </p>
      )}

      {(["low", "moderate"] as const).map((risk) => {
        const items = counted(risk);
        if (!items.length) return null;
        return (
          <section key={risk} aria-label={RISK_LABEL[risk]} className="rounded-lg border border-line bg-panel p-4">
            <h2 className={`text-[13px] font-medium ${RISK_TONE[risk]}`}>
              {RISK_LABEL[risk]} · {formatBytes(result.by_risk[risk] ?? 0)}
            </h2>
            <p className="mt-0.5 text-[12px] text-faint">{RISK_HINT[risk]}</p>
            <ul className="mt-3 space-y-2">
              {items.map((c) => <CategoryRow key={c.id} c={c} onReveal={onReveal} />)}
            </ul>
          </section>
        );
      })}

      {info.length > 0 && (
        <section aria-label="Informativo" className="rounded-lg border border-line bg-panel p-4">
          <h2 className="flex items-center gap-1.5 text-[13px] font-medium text-muted"><Info size={14} /> Informativo (não contabilizado)</h2>
          <p className="mt-0.5 text-[12px] text-faint">{RISK_HINT.info}</p>
          <ul className="mt-3 space-y-2">
            {info.map((c) => <CategoryRow key={c.id} c={c} onReveal={onReveal} />)}
          </ul>
        </section>
      )}

      {absent.length > 0 && (
        <details className="rounded-lg border border-line bg-panel p-4 text-[12px]">
          <summary className="cursor-pointer text-muted hover:text-fg">Nada encontrado neste computador ({absent.length})</summary>
          <p className="mt-2 text-faint">{absent.map((c) => c.label).join(" · ")}</p>
        </details>
      )}

      {result.denied > 0 && (
        <p className="text-[12px] text-faint">
          {nf.format(result.denied)} item(ns) não puderam ser lidos por falta de permissão e não foram somados.
        </p>
      )}
    </>
  );
}

function Tile({ label, value, hint, tone }: { label: string; value: string; hint: string; tone?: string }) {
  return (
    <div className="rounded-lg border border-line bg-panel px-4 py-3">
      <div className={`text-[12px] ${tone ?? "text-muted"}`}>{label}</div>
      <div className="mt-1 font-display text-2xl font-semibold tabular-nums">{value}</div>
      <div className="text-[11px] text-faint">{hint}</div>
    </div>
  );
}

function CategoryRow({ c, onReveal }: { c: CleanupCategory; onReveal: (path: string) => void }) {
  const [open, setOpen] = useState(false);
  const size = c.counted ? c.recoverable_bytes : c.bytes;
  const noAccess = c.paths.length > 0 && c.paths.every((p) => p.access_denied);
  const age = ageText(c.min_age_hours);
  return (
    <li className="rounded-md border border-line/70">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left hover:bg-panel-2"
      >
        <span className="flex min-w-0 items-center gap-2">
          {open ? <ChevronDown size={14} className="shrink-0 text-muted" /> : <ChevronRight size={14} className="shrink-0 text-muted" />}
          <span className="min-w-0">
            <span className="block text-[13px] font-medium">{c.label}</span>
            <span className="block text-[11px] text-faint">{c.group_label}</span>
          </span>
        </span>
        <span className="shrink-0 text-right">
          <span className="block font-display text-[15px] font-semibold tabular-nums">
            {noAccess ? "sem acesso" : !c.measured ? "não medido" : formatBytes(size)}
          </span>
          {!noAccess && c.counted && c.kind === "files" && (
            <span className="block text-[11px] text-faint tabular-nums">
              {nf.format(c.recoverable_files)} de {nf.format(c.files)} arquivo(s) · {formatBytes(c.bytes)} no total
            </span>
          )}
          {c.kind === "recycle_bin" && <span className="block text-[11px] text-faint tabular-nums">{nf.format(c.files)} item(ns)</span>}
        </span>
      </button>
      {open && (
        <div className="space-y-2 border-t border-line/70 px-3 py-2 text-[12px]">
          <p><span className="text-faint">Critério: </span>{c.criterion}{age ? ` (idade mínima: ${age})` : ""}</p>
          <p><span className="text-faint">Recomendação: </span>{c.recommendation}</p>
          {c.note && <p className="text-muted">{c.note}</p>}
          {c.requires_admin && <p className="text-faint">Parte desta categoria só é acessível com permissão de administrador.</p>}
          {c.oldest && c.newest && (
            <p className="text-faint">Arquivos de {formatDateTime(c.oldest)} a {formatDateTime(c.newest)}.</p>
          )}

          {c.paths.length > 0 && (
            <table className="w-full text-left">
              <thead className="text-[11px] text-faint">
                <tr><th className="py-1 font-normal">{c.kind === "recycle_bin" ? "Unidade" : "Pasta"}</th><th className="py-1 text-right font-normal">Arquivos</th><th className="py-1 text-right font-normal">Tamanho</th><th className="py-1 text-right font-normal">Recuperável</th><th /></tr>
              </thead>
              <tbody>
                {c.paths.map((p) => (
                  <tr key={p.path} className="border-t border-line/50 align-top">
                    <td className="py-1 pr-2 break-all selectable">{p.path}{p.denied > 0 && !p.access_denied ? <span className="text-faint"> · {p.denied} sem acesso</span> : null}</td>
                    {p.access_denied ? (
                      <td colSpan={3} className="py-1 text-right text-warn">sem acesso (requer administrador)</td>
                    ) : (
                      <>
                        <td className="py-1 text-right tabular-nums">{nf.format(p.files)}</td>
                        <td className="py-1 text-right tabular-nums">{formatBytes(p.bytes)}</td>
                        <td className="py-1 text-right tabular-nums">{c.counted ? formatBytes(p.recoverable_bytes) : "—"}</td>
                      </>
                    )}
                    <td className="py-1 pl-2 text-right">
                      {c.kind !== "recycle_bin" && !p.access_denied && (
                        <button type="button" onClick={() => onReveal(p.path)} className="inline-flex items-center gap-1 text-accent hover:underline" aria-label={`Abrir pasta ${p.path}`}>
                          <FolderOpen size={12} /> Abrir
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {c.sample.length > 0 && (
            <details>
              <summary className="cursor-pointer text-muted hover:text-fg">Maiores arquivos que atendem ao critério ({c.sample.length})</summary>
              <ul className="mt-1 space-y-0.5">
                {c.sample.map((s) => (
                  <li key={s.path} className="flex items-center justify-between gap-3">
                    <span className="min-w-0 truncate selectable" title={s.path}>{s.path}</span>
                    <span className="flex shrink-0 items-center gap-3">
                      <span className="tabular-nums text-muted">{formatBytes(s.bytes)}</span>
                      <button type="button" onClick={() => onReveal(s.path)} className="text-accent hover:underline" aria-label={`Mostrar ${s.name} no Explorador`}>
                        Mostrar
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </li>
  );
}
