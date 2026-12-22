import { CircleCheck, ExternalLink, Lock, RefreshCw, TriangleAlert } from "lucide-react";
import { useState, type ReactNode } from "react";
import { DriverRuntimes } from "../components/DriverRuntimes";
import { DriverUpdates } from "../components/DriverUpdates";
import { call, EngineError } from "../lib/rpc";
import type { DriverIssue, DriverList, DriverStatus } from "../lib/types";
import { useEngineList } from "../lib/useEngineList";

const STATUS_STYLE: Record<DriverStatus, string> = {
  missing: "bg-bad/12 text-bad",
  problem: "bg-warn/12 text-warn",
  restart: "bg-accent/12 text-accent",
  disabled: "bg-panel-2 text-muted",
};

const SUMMARY: { id: DriverStatus; label: string }[] = [
  { id: "missing", label: "Faltando" },
  { id: "problem", label: "Com problema" },
  { id: "restart", label: "Precisam reiniciar" },
  { id: "disabled", label: "Desativados" },
];

type Tab = "issues" | "updates" | "runtimes";

const plural = (n: number) => `${n} ${n === 1 ? "dispositivo verificado" : "dispositivos verificados"}`;

/** Só avisa e abre as telas oficiais: não baixa, instala nem altera drivers. */
export function Drivers() {
  const { data, error, loading, refresh } = useEngineList<DriverList>("drivers.list", () => 0);
  const [openError, setOpenError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("issues");

  const open = (target: string) => {
    setOpenError(null);
    call("drivers.open", { target }).catch((e) =>
      setOpenError(e instanceof EngineError ? e.message : "Não foi possível abrir."),
    );
  };

  const tabs: { id: Tab; label: string }[] = [
    { id: "issues", label: data ? `Faltando ou com problema (${data.items.length})` : "Faltando ou com problema" },
    { id: "updates", label: "Desatualizados" },
    { id: "runtimes", label: "Componentes de programas" },
  ];
  const computer = data ? [data.computer.manufacturer, data.computer.model].filter(Boolean).join(" ") : "";
  return (
    <div className="px-4 md:px-8 py-5 md:py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Drivers</h1>
          <p className="mt-1 text-sm text-muted">
            {data ? `${plural(data.summary.checked)}${computer ? ` · ${computer}` : ""}` : error ? "Verificação não concluída." : "Verificando dispositivos…"}
          </p>
        </div>
        {tab === "issues" && (
          <button
            type="button"
            onClick={refresh}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[13px] hover:border-accent/60 disabled:opacity-50"
          >
            <RefreshCw size={14} /> {loading ? "Verificando…" : "Verificar de novo"}
          </button>
        )}
      </header>

      <div role="tablist" aria-label="Verificações de drivers" className="mt-5 flex flex-wrap gap-x-5 border-b border-line">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`-mb-px border-b-2 pb-2 text-[13px] ${tab === t.id ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg"}`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {[tab === "issues" ? error : null, openError].map((msg, i) => msg && (
        <div key={i} role="alert" className="mt-4 flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{msg}</span>
        </div>
      ))}

      {tab === "updates" && (
        <div className="mt-5">
          <DriverUpdates onOpen={open} />
        </div>
      )}

      {tab === "runtimes" && (
        <div className="mt-5">
          <DriverRuntimes onOpen={open} />
        </div>
      )}

      {tab === "issues" && data && (
        <>
          <dl aria-label="Resumo" className="mt-5 flex flex-wrap gap-3">
            {SUMMARY.filter((s) => s.id === "missing" || s.id === "problem" || data.summary[s.id] > 0).map((s) => (
              <div key={s.id} className="min-w-32 rounded-lg border border-line bg-panel px-4 py-3">
                <dt className="text-[12px] text-muted">{s.label}</dt>
                <dd className="font-display text-2xl font-semibold tabular-nums">{data.summary[s.id]}</dd>
              </div>
            ))}
          </dl>

          {data.items.length === 0 ? (
            <div className="mt-5 flex items-start gap-2.5 rounded-lg border border-line bg-panel px-4 py-4 text-[13px]">
              <CircleCheck size={18} className="shrink-0 text-ok" />
              <p>Nenhum driver faltando ou com problema.</p>
            </div>
          ) : (
            <ul aria-label="Drivers que precisam de atenção" className="mt-5 space-y-3">
              {data.items.map((d) => (
                <DriverCard key={d.id} d={d} onOpen={open} />
              ))}
            </ul>
          )}

          <p className="mt-5 flex items-start gap-1.5 text-[12px] leading-relaxed text-faint">
            <Lock size={13} className="mt-0.5 shrink-0" />
            <span>
              O aplicativo só avisa: não baixa nem instala drivers. Esta verificação usa os dados do próprio Windows, sem internet.
            </span>
          </p>
        </>
      )}
    </div>
  );
}

function DriverCard({ d, onOpen }: { d: DriverIssue; onOpen: (target: string) => void }) {
  return (
    <li className="rounded-lg border border-line bg-panel p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-display text-[15px] font-semibold [overflow-wrap:anywhere] selectable">{d.name}</h2>
        <span className={`rounded px-1.5 py-0.5 text-[11px] ${STATUS_STYLE[d.status]}`}>{d.status_label}</span>
        <span className="text-[12px] text-faint">
          {d.class_label} · Gravidade {d.severity_label.toLowerCase()}
        </span>
      </div>
      <p className="mt-1.5 text-[13px] text-muted">{d.reason}</p>

      <div className="mt-3 grid gap-4 lg:grid-cols-2">
        <Block title="O que pode dar errado">
          <ul className="space-y-1">
            {d.effects.map((e) => (
              <li key={e} className="flex gap-1.5">
                <span className="text-faint">•</span>
                <span>{e}</span>
              </li>
            ))}
          </ul>
          {d.error_hint && <p className="mt-1.5 text-muted">{d.error_hint}</p>}
        </Block>
        <Block title="O que fazer">
          <p>{d.advice}</p>
        </Block>
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        {d.class !== "firmware" && !d.virtual && (d.status === "missing" || d.status === "problem") && (
          <OpenButton label="Abrir o Windows Update" onClick={() => onOpen("windows_update")} />
        )}
        {d.status !== "restart" && d.support.map((s) => (
          <OpenButton key={s.key} label={`Site da ${s.label}`} onClick={() => onOpen(s.key)} />
        ))}
        <OpenButton label="Gerenciador de Dispositivos" onClick={() => onOpen("device_manager")} />
      </div>

      <details className="mt-3 text-[12px] text-muted">
        <summary className="cursor-pointer text-faint hover:text-fg">Detalhes técnicos</summary>
        <ul className="mt-1.5 space-y-0.5 [overflow-wrap:anywhere] selectable">
          {d.evidence.map((e) => (
            <li key={e}>{e}</li>
          ))}
          {d.hardware_id && <li className="font-mono text-[11px]">{d.hardware_id}</li>}
        </ul>
      </details>
    </li>
  );
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="min-w-0 text-[13px] leading-relaxed">
      <h3 className="mb-1 text-[12px] font-medium text-muted">{title}</h3>
      {children}
    </section>
  );
}

function OpenButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[12px] hover:border-accent/60"
    >
      {label} <ExternalLink size={12} className="text-faint" />
    </button>
  );
}
