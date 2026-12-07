import { Lock, RotateCcw, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { call, EngineError } from "../lib/rpc";
import type { Plan, PlanCreateResult, RecentOperation, ServiceInfo } from "../lib/types";
import { PlanFlow } from "./PlanFlow";

/**
 * Ações num serviço (Etapa 4D-1), um por vez, sempre pelo plano com dupla confirmação e UAC.
 * A interface só oferece o que o motor aceitaria; o motor revalida tudo de novo (é ele quem decide).
 */

export const START_CHOICES = [
  { id: "auto", label: "Automático" },
  { id: "auto_delayed", label: "Automático (atraso na inicialização)" },
  { id: "manual", label: "Manual" },
  { id: "disabled", label: "Desativado" },
] as const;

const START_LABEL: Record<string, string> = Object.fromEntries(START_CHOICES.map((c) => [c.id, c.label]));
const STATE_LABEL: Record<string, string> = { running: "em execução", stopped: "parado" };
const PENDING = ["start_pending", "stop_pending", "continue_pending", "pause_pending"];

/** null se o serviço pode ser alterado pelo aplicativo; senão o motivo (o mesmo critério do motor, que além
 *  disso bloqueia todo serviço que a base conhece como essencial ou importante). */
export function lockedReason(s: ServiceInfo): string | null {
  if (s.per_user) return "Serviço por usuário: o Windows o recria a cada logon. Não é alterado pelo aplicativo.";
  if (s.config_denied) return "O Windows não permitiu ler a configuração deste serviço.";
  if (s.class === "essential") return "Essencial do Windows: não pode ser modificado.";
  if (s.class === "important") return "Importante para o Windows: o aplicativo não oferece alteração.";
  if (s.provisional) return "A assinatura digital do arquivo ainda está em verificação. Aguarde um instante.";
  if (s.class === "optional" || s.class === "third_party") return null;
  if (s.class === "unknown" && s.flags.includes("missing_file")) return null;
  return "Sem informações suficientes: investigue antes de qualquer alteração.";
}

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao falar com o motor.");

export function ServiceActions({ s, recent, onChanged }: {
  s: ServiceInfo;
  /** última alteração deste serviço feita pelo aplicativo e ainda não restaurada */
  recent: RecentOperation | null;
  onChanged: () => void;
}) {
  const [start, setStart] = useState<string>("");
  const [flow, setFlow] = useState<Plan | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const locked = lockedReason(s);
  const pending = PENDING.includes(s.state);
  const choices = START_CHOICES.filter((c) => c.id !== s.start_type);

  const review = async (type: string, extra: Record<string, unknown> = {}) => {
    setBusy(true);
    setNotice(null);
    try {
      const r = await call<PlanCreateResult>("plan.create", { items: [{ type, target: { name: s.name, ...extra } }], source: "services" });
      if (r.plan) setFlow(r.plan);
      else setNotice(r.rejected.map((x) => x.reason).join(" "));
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const restore = async () => {
    if (!recent) return;
    setBusy(true);
    setNotice("Aguardando sua permissão no Windows (UAC)…");
    try {
      await call("operation.revert", { operation_id: recent.operation_id });
      setNotice("Configuração anterior restaurada.");
      onChanged();
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Alterar serviço" className="mt-3 rounded-md border border-line px-3 py-2 text-[12px]">
      {locked ? (
        <p className="flex items-start gap-1.5 text-muted">
          <Lock size={13} className="mt-0.5 shrink-0" /> {locked}
        </p>
      ) : pending ? (
        <p className="text-muted">O serviço está mudando de estado agora. Atualize em instantes.</p>
      ) : (
        <>
          <p className="flex items-start gap-1.5 text-faint">
            <ShieldAlert size={13} className="mt-0.5 shrink-0 text-warn" />
            Exige administrador: o Windows pede permissão (UAC) ao executar. Você revisa tudo antes.
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5">
              <span className="text-muted">Inicialização</span>
              <select
                value={start}
                onChange={(e) => setStart(e.target.value)}
                aria-label="Novo tipo de inicialização"
                className="rounded-md border border-line bg-panel-2 px-1.5 py-1"
              >
                <option value="">Escolha…</option>
                {choices.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
              </select>
            </label>
            <button
              type="button"
              disabled={!start || busy}
              onClick={() => void review("service.set_start_type", { start_type: start })}
              className="rounded-md border border-accent/60 bg-accent/15 px-2.5 py-1 enabled:hover:bg-accent/25 disabled:opacity-40"
            >
              Revisar mudança…
            </button>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            {s.state === "running" && (
              <button type="button" disabled={busy} onClick={() => void review("service.stop")} className="rounded-md border border-line px-2.5 py-1 hover:border-fg/40 disabled:opacity-40">
                Parar…
              </button>
            )}
            {s.state === "stopped" && s.start_type !== "disabled" && (
              <button type="button" disabled={busy} onClick={() => void review("service.start")} className="rounded-md border border-line px-2.5 py-1 hover:border-fg/40 disabled:opacity-40">
                Iniciar…
              </button>
            )}
          </div>
        </>
      )}

      {recent && (
        <div className="mt-2 border-t border-line pt-2">
          <p className="text-muted">
            Alterado pelo aplicativo em {new Date(recent.finished_at).toLocaleString("pt-BR")}. Antes:{" "}
            {START_LABEL[String(recent.original.start_type)] ?? String(recent.original.start_type)},{" "}
            {STATE_LABEL[String(recent.original.state)] ?? String(recent.original.state)}.
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={() => void restore()}
            className="mt-1 inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 hover:border-fg/40 disabled:opacity-40"
          >
            <RotateCcw size={13} /> Restaurar configuração anterior
          </button>
        </div>
      )}

      {notice && <p role="status" className="mt-2 text-muted">{notice}</p>}

      {flow && (
        <PlanFlow
          plan={flow}
          title={`Serviço: ${s.display_name}`}
          onClose={(executed) => {
            setFlow(null);
            setStart("");
            if (executed) onChanged();
          }}
        />
      )}
    </section>
  );
}
