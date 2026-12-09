import { ExternalLink, ShieldAlert, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { call, EngineError } from "../lib/rpc";
import type { InstalledApp, Plan, PlanCreateResult } from "../lib/types";
import { PlanFlow } from "./PlanFlow";

/**
 * Desinstalar UM aplicativo pelo caminho oficial (Etapa 4F-1): o motor abre o desinstalador registrado
 * (ou o Windows Installer / o lançador) com janela, depois da revisão e da dupla confirmação.
 * Apps da Store: só pelo fluxo oficial de Configurações.
 */

const HIGH = new Set(["microsoft", "windows", "runtime", "driver"]);
const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao falar com o motor.");

export function AppUninstall({ a, onOpenSettings, onFinished }: { a: InstalledApp; onOpenSettings: () => void; onFinished: () => void }) {
  const [flow, setFlow] = useState<Plan | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const review = async () => {
    setBusy(true);
    setNotice(null);
    try {
      const r = await call<PlanCreateResult>("plan.create", {
        items: [{ type: "app.uninstall", target: { id: a.id, name: a.name } }], source: "apps",
      });
      if (r.plan) setFlow(r.plan);
      else setNotice(r.rejected.map((x) => x.reason).join(" "));
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const settingsButton = (
    <button type="button" onClick={onOpenSettings}
      className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 text-fg hover:border-accent/60">
      <ExternalLink size={13} /> Abrir Configurações › Aplicativos
    </button>
  );

  return (
    <section aria-label="Desinstalar" className="mt-4 rounded-md border border-line bg-panel-2 px-3 py-2 text-[12px]">
      <div className="text-faint">
        Forma oficial de desinstalar: <span className="text-fg">{a.uninstall.label}</span>
      </div>
      {a.uninstall.command && <div className="mt-1 font-mono text-[11px] break-all text-muted selectable">{a.uninstall.command}</div>}
      {a.source === "appx" ? (
        a.uninstall.kind !== "none" && (
          <>
            <p className="mt-2 text-muted">Apps da Microsoft Store são removidos pela tela oficial do Windows:</p>
            {settingsButton}
          </>
        )
      ) : a.uninstall.kind === "none" ? null : (
        <>
          {HIGH.has(a.category) && (
            <p className="mt-2 flex items-start gap-1.5 text-muted">
              <TriangleAlert size={13} className="mt-0.5 shrink-0 text-warn" />
              {a.category_label}: outros programas ou o Windows podem depender dele. A confirmação pede o nome digitado.
            </p>
          )}
          {a.scope === "machine" && (
            <p className="mt-2 flex items-start gap-1.5 text-faint">
              <ShieldAlert size={13} className="mt-0.5 shrink-0 text-warn" />
              Instalado para todos os usuários: o Windows pede permissão de administrador (UAC).
            </p>
          )}
          <button type="button" disabled={busy} onClick={() => void review()}
            className="mt-2 rounded-md border border-line px-2.5 py-1 text-fg hover:border-bad/60 disabled:opacity-40">
            Desinstalar…
          </button>
          <p className="mt-1.5 text-faint">
            Abre o desinstalador oficial, com as janelas dele; nada é removido em silêncio. Pastas que sobrarem não são
            apagadas. Não pode ser desfeito.
          </p>
        </>
      )}
      {notice && <p role="status" className="mt-2 text-muted">{notice}</p>}
      {flow && (
        <PlanFlow plan={flow} title={`Desinstalar ${a.name}`} onClose={() => { setFlow(null); onFinished(); }} />
      )}
    </section>
  );
}
