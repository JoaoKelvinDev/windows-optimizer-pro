import { CircleCheck, ExternalLink, RefreshCw, TriangleAlert } from "lucide-react";
import type { RuntimeItem, RuntimeList } from "../lib/types";
import { useEngineList } from "../lib/useEngineList";

/** Componentes que programas exigem para abrir (Visual C++, .NET, DirectX). Só avisa e abre as páginas oficiais. */
export function DriverRuntimes({ onOpen }: { onOpen: (target: string) => void }) {
  const { data, error, loading, refresh } = useEngineList<RuntimeList>("drivers.runtimes", () => 0);
  const alerts = data?.items.filter((i) => i.status === "missing" || i.status === "incomplete") ?? [];
  const optional = data?.items.filter((i) => i.status === "optional") ?? [];
  const installed = data?.items.filter((i) => i.status === "installed") ?? [];

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-[13px] text-muted">
          Não são drivers, mas a falta deles é uma causa comum de erro ao abrir jogos e programas.
        </p>
        <button
          type="button"
          onClick={refresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[13px] hover:border-accent/60 disabled:opacity-50"
        >
          <RefreshCw size={14} /> {loading ? "Verificando…" : "Verificar de novo"}
        </button>
      </div>

      {error && (
        <div role="alert" className="mt-4 flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{error}</span>
        </div>
      )}

      {data && !error && (
        <>
          {alerts.length === 0 ? (
            <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-line bg-panel px-4 py-4 text-[13px]">
              <CircleCheck size={18} className="shrink-0 text-ok" />
              <p>Os componentes que a maioria dos programas usa estão instalados.</p>
            </div>
          ) : (
            <ul aria-label="Componentes faltando" className="mt-4 space-y-2.5">
              {alerts.map((i) => <RuntimeCard key={i.id} i={i} onOpen={onOpen} />)}
            </ul>
          )}

          {optional.length > 0 && (
            <section aria-label="Só se um programa pedir" className="mt-6">
              <h2 className="mb-1 font-display text-[15px] font-semibold">Só se um programa pedir ({optional.length})</h2>
              <p className="mb-3 text-[13px] text-muted">
                Não estão instalados por completo, e isso não é um problema. Instale só se um programa mostrar o erro indicado.
              </p>
              <ul className="space-y-2.5">
                {optional.map((i) => <RuntimeCard key={i.id} i={i} onOpen={onOpen} />)}
              </ul>
            </section>
          )}

          {installed.length > 0 && (
            <details className="mt-6 text-[13px]">
              <summary className="cursor-pointer text-muted hover:text-fg">Instalados ({installed.length})</summary>
              <ul aria-label="Componentes instalados" className="mt-2 divide-y divide-line/60 rounded-lg border border-line bg-panel px-4">
                {installed.map((i) => (
                  <li key={i.id} className="py-2">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-4">
                      <span>{i.name}</span>
                      {i.version && <span className="text-[12px] text-muted tabular-nums [overflow-wrap:anywhere] selectable">{i.version}</span>}
                    </div>
                    <p className="text-[12px] text-faint">{i.used_by}</p>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}

function RuntimeCard({ i, onOpen }: { i: RuntimeItem; onOpen: (target: string) => void }) {
  const alert = i.status !== "optional";
  return (
    <li className="rounded-lg border border-line bg-panel px-4 py-3 text-[13px] leading-relaxed">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-medium">{i.name}</h3>
        <span className={`rounded px-1.5 py-0.5 text-[11px] ${alert ? "bg-warn/12 text-warn" : "bg-panel-2 text-muted"}`}>{i.status_label}</span>
      </div>
      <p className="text-[12px] text-faint">{i.used_by}</p>
      {i.note && <p className="mt-1.5 text-muted">{i.note}</p>}
      <p className="mt-1.5">{i.effect}</p>
      <p className="mt-1 text-muted selectable">Mensagem comum: {i.error}</p>
      <div className="mt-2.5 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => onOpen(i.link.key)}
          className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[12px] hover:border-accent/60"
        >
          {i.link.label} <ExternalLink size={12} className="text-faint" />
        </button>
        <span className="text-[12px] text-muted">{i.advice}</span>
      </div>
      {i.evidence.length > 0 && (
        <details className="mt-2 text-[12px] text-muted">
          <summary className="cursor-pointer text-faint hover:text-fg">Detalhes técnicos</summary>
          {i.evidence.map((e) => <p key={e} className="mt-1 [overflow-wrap:anywhere] selectable">{e}</p>)}
        </details>
      )}
    </li>
  );
}
