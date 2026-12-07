import { Lock, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { call, EngineError } from "../lib/rpc";
import type { Plan, PlanCreateResult, ProcessInfo } from "../lib/types";
import type { Navigate } from "../nav";
import { PlanFlow } from "./PlanFlow";

/**
 * Fechar ou encerrar UM processo (Etapa 4E), sempre pelo plano com dupla confirmação.
 * "Fechar" pede ao programa para fechar (como o X da janela); "Encerrar à força" é uma ação separada,
 * com aviso de perda de dados. O motor confere tudo de novo (PID + horário de início + executável).
 */

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao falar com o motor.");

export function ProcessActions({ p, ended, onNavigate }: { p: ProcessInfo; ended: boolean; onNavigate?: Navigate }) {
  const [flow, setFlow] = useState<{ plan: Plan; title: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const review = async (action: "close" | "terminate") => {
    setBusy(true);
    setNotice(null);
    try {
      const target = { pid: p.pid, create_time: p.create_time, exe: p.exe, name: p.name };
      const r = await call<PlanCreateResult>("plan.create", { items: [{ type: `process.${action}`, target }], source: "processes" });
      if (r.plan) setFlow({ plan: r.plan, title: action === "close" ? `Fechar ${p.name}` : `Encerrar à força: ${p.name}` });
      else setNotice(r.rejected.map((x) => x.reason).join(" "));
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  if (ended) return null;
  const admin = p.owner_category !== undefined && p.owner_category !== "current_user";

  return (
    <section aria-label="Encerrar processo" className="mt-3 rounded-md border border-line px-3 py-2 text-[12px]">
      {!p.termination.allowed ? (
        <>
          <p className="flex items-start gap-1.5 text-muted">
            <Lock size={13} className="mt-0.5 shrink-0" /> {p.termination.reason}
          </p>
          {p.termination.service && onNavigate && (
            <button type="button" onClick={() => onNavigate("services")} className="mt-1.5 text-accent hover:underline">
              Abrir Serviços do Windows
            </button>
          )}
        </>
      ) : (
        <>
          {admin && (
            <p className="flex items-start gap-1.5 text-faint">
              <ShieldAlert size={13} className="mt-0.5 shrink-0 text-warn" />
              Processo de outra conta: o Windows pede permissão de administrador (UAC) ao executar.
            </p>
          )}
          <div className="mt-1.5 flex flex-wrap gap-2">
            {p.has_window && (
              <button type="button" disabled={busy} onClick={() => void review("close")}
                className="rounded-md border border-accent/60 bg-accent/15 px-2.5 py-1 enabled:hover:bg-accent/25 disabled:opacity-40">
                Fechar…
              </button>
            )}
            <button type="button" disabled={busy} onClick={() => void review("terminate")}
              className="rounded-md border border-line px-2.5 py-1 hover:border-bad/60 disabled:opacity-40">
              Encerrar à força…
            </button>
          </div>
          <p className="mt-1.5 text-faint">
            {p.has_window
              ? "Prefira Fechar: o programa fecha como pelo X da janela. Encerrar à força pode perder dados não salvos."
              : "Sem janela aberta: só é possível encerrar à força, o que pode perder dados não salvos."}{" "}
            Não pode ser desfeito.
          </p>
        </>
      )}
      {notice && <p role="status" className="mt-2 text-muted">{notice}</p>}
      {flow && <PlanFlow plan={flow.plan} title={flow.title} onClose={() => setFlow(null)} />}
    </section>
  );
}
