import { ArrowRight, CircleCheck, ExternalLink, Globe, LoaderCircle, TriangleAlert } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { formatBytes } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { DriverCheck, DriverUpdate } from "../lib/types";

export const CHECK_POLL_MS = 1000;

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");
const day = (iso: string | null) => (iso ? iso.split("-").reverse().join("/") : null);

/** Desatualizados segundo o Windows Update. Só consulta a internet quando o usuário clica; não baixa nem instala. */
export function DriverUpdates({ onOpen }: { onOpen: (target: string) => void }) {
  const [check, setCheck] = useState<DriverCheck | null>(null);
  const [error, setError] = useState<string | null>(null);

  const request = (method: "drivers.check_status" | "drivers.check_start") =>
    call<DriverCheck>(method)
      .then((c) => {
        setCheck(c);
        setError(null);
      })
      .catch((e) => setError(errorText(e)));

  useEffect(() => {
    void request("drivers.check_status"); // só lê a última verificação; nunca inicia uma
  }, []);

  const running = check?.state === "running";
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void request("drivers.check_status"), CHECK_POLL_MS);
    return () => clearInterval(timer);
  }, [running]);

  const message = error ?? check?.error;
  const result = check?.state === "done" ? check.result : null;
  const outdated = result?.items.filter((i) => i.status === "outdated") ?? [];
  const offered = result?.items.filter((i) => i.status === "offered") ?? [];

  return (
    <div>
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void request("drivers.check_start")}
          disabled={running}
          className="inline-flex items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 text-[13px] font-medium text-bg hover:opacity-90 disabled:opacity-50"
        >
          <Globe size={14} /> {running ? "Verificando…" : result ? "Verificar de novo" : "Verificar atualizações"}
        </button>
        {result && check?.finished_at && (
          <span className="text-[12px] text-faint">
            Verificado às {new Date(check.finished_at * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}
          </span>
        )}
      </div>

      {!result && (
        <p className="mt-3 max-w-2xl text-[12px] leading-relaxed text-faint">
          Usa a internet: o Windows Update informa à Microsoft os componentes deste computador, como em qualquer busca dele. O aplicativo
          não envia mais nada, e nada é baixado nem instalado.
        </p>
      )}

      {running && (
        <p role="status" className="mt-4 flex items-center gap-2 text-[13px] text-muted">
          <LoaderCircle size={16} className="text-accent" /> Consultando o Windows Update. Costuma levar de 15 segundos a 2 minutos.
        </p>
      )}
      {message && (
        <div role="alert" className="mt-4 flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{message}</span>
        </div>
      )}

      {result && (
        <>
          {result.partial && (
            <p className="mt-4 text-[13px] text-warn">O Windows Update respondeu com avisos. A lista pode estar incompleta.</p>
          )}
          {outdated.length > 0 ? (
            <Section title={`Desatualizados (${outdated.length})`}>
              <p className="mb-3 text-[13px] text-muted">
                Se tudo funciona bem, não é urgente. Para atualizar, abra o Windows Update e procure em atualizações opcionais.
              </p>
              <ul aria-label="Drivers desatualizados" className="space-y-2.5">
                {outdated.map((u) => <UpdateCard key={u.id} u={u} />)}
              </ul>
              <OpenButton label="Abrir o Windows Update" onClick={() => onOpen("windows_update")} />
            </Section>
          ) : (
            <div className="mt-5 flex items-start gap-2.5 rounded-lg border border-line bg-panel px-4 py-4 text-[13px]">
              <CircleCheck size={18} className="shrink-0 text-ok" />
              <p>O Windows Update não tem versão mais nova para os drivers deste computador.</p>
            </div>
          )}

          {result.video_cards.length > 0 && (
            <Section title="Confira também no site do fabricante">
              <p className="mb-3 text-[13px] text-muted">
                O Windows Update costuma demorar a receber drivers de vídeo. Compare a versão instalada com a do site.
              </p>
              <ul className="space-y-2.5">
                {result.video_cards.map((c) => (
                  <li key={c.name} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-panel px-4 py-3">
                    <div className="min-w-0 text-[13px]">
                      <div className="font-medium [overflow-wrap:anywhere]">{c.name}</div>
                      <div className="text-[12px] text-muted selectable">Instalada: {c.version}{c.date && ` (${day(c.date)})`}</div>
                    </div>
                    <OpenButton label={`Site da ${c.support.label}`} onClick={() => onOpen(c.support.key)} />
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {offered.length > 0 && (
            <details className="mt-6 text-[13px]">
              <summary className="cursor-pointer text-muted hover:text-fg">Outras ofertas do Windows Update ({offered.length})</summary>
              <ul className="mt-2.5 space-y-2.5">
                {offered.map((u) => <UpdateCard key={u.id} u={u} />)}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="mt-6">
      <h2 className="mb-1 font-display text-[15px] font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function Version({ label, version, date }: { label: string; version: string | null; date: string | null }) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-faint">{label}</dt>
      <dd className="text-[13px] tabular-nums [overflow-wrap:anywhere] selectable">
        {version ?? "Não informada"}
        {date && <span className="text-muted"> · {day(date)}</span>}
      </dd>
    </div>
  );
}

function UpdateCard({ u }: { u: DriverUpdate }) {
  return (
    <li className="rounded-lg border border-line bg-panel px-4 py-3">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <h3 className="text-[13px] font-medium [overflow-wrap:anywhere] selectable">{u.name}</h3>
        <span className="text-[12px] text-faint">
          {u.class_label}
          {u.size_bytes !== null && ` · até ${formatBytes(u.size_bytes)}`}
        </span>
      </div>
      <dl className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1">
        {u.status === "outdated" && (
          <>
            <Version label="Instalada" version={u.installed_version} date={u.installed_date} />
            <ArrowRight size={14} className="text-faint" aria-hidden />
          </>
        )}
        <Version label="Disponível" version={u.available_version} date={u.available_date} />
      </dl>
      {(u.effect ?? u.note) && <p className="mt-2 text-[12px] leading-relaxed text-muted">{u.effect ?? u.note}</p>}
      {u.components.length > 0 && (
        <details className="mt-1.5 text-[12px] text-muted">
          <summary className="cursor-pointer text-faint hover:text-fg">{u.components.length} componentes neste pacote</summary>
          <ul className="mt-1 space-y-0.5 [overflow-wrap:anywhere]">
            {u.components.map((c) => <li key={c}>{c}</li>)}
          </ul>
        </details>
      )}
    </li>
  );
}

function OpenButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[12px] first:mt-0 hover:border-accent/60"
    >
      {label} <ExternalLink size={12} className="text-faint" />
    </button>
  );
}
