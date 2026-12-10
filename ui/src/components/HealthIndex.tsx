import { ArrowRight } from "lucide-react";
import { useState } from "react";
import type { HealthIndex as Health, Recommendation } from "../lib/types";
import { NAV_ITEMS, type Navigate } from "../nav";

export const BAND_TONE: Record<Health["band"], string> = {
  good: "text-ok", fair: "text-warn", attention: "text-warn", critical: "text-bad",
};

/** Índice de saúde com a explicação do cálculo (metodologia documentada em docs/INDICE_SAUDE.md). */
export function HealthIndexView({ health, compact = false }: { health: Health; compact?: boolean }) {
  const [open, setOpen] = useState(!compact);
  return (
    <div>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className={`font-display text-4xl font-semibold tabular-nums ${BAND_TONE[health.band]}`}>{health.score}</span>
        <span className={`text-[14px] font-medium ${BAND_TONE[health.band]}`}>{health.band_label}</span>
        {health.partial && (
          <span className="text-[12px] text-warn">Índice parcial: {health.not_evaluated.join(", ")} não avaliado(s).</span>
        )}
      </div>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="mt-1 text-[12px] text-accent hover:underline">
        {open ? "Ocultar o cálculo" : "Como é calculado"}
      </button>
      {open && (
        <div className="mt-2 space-y-2 text-[12px]">
          <p className="text-muted">
            Começa em 100 e desconta pontos por fatores verificáveis, em 5 dimensões com limite próprio (metodologia v{health.methodology_version}).
          </p>
          <ul className="space-y-1.5">
            {health.dimensions.map((d) => (
              <li key={d.id} className="rounded-md bg-panel-2 px-3 py-2">
                <div className="flex justify-between gap-3">
                  <span className="font-medium">{d.label}</span>
                  <span className="tabular-nums text-muted">
                    {d.evaluated ? `−${d.penalty.toLocaleString("pt-BR")} de ${d.max}` : "não avaliada"}
                  </span>
                </div>
                {!d.evaluated && d.reason && <p className="text-faint">{d.reason}</p>}
                {d.evaluated && d.items.length === 0 && <p className="text-faint">Nenhum desconto.</p>}
                {d.items.map((i, n) => (
                  <p key={n} className="text-muted">−{i.points.toLocaleString("pt-BR")}: {i.reason}</p>
                ))}
                {d.evaluated && d.reason && <p className="text-faint">{d.reason}</p>}
              </li>
            ))}
          </ul>
          <p className="text-faint">Não mede: {health.not_covered.join(", ")}.</p>
        </div>
      )}
    </div>
  );
}

const RISK = { low: "baixo", moderate: "moderado", high: "alto", protected: "protegido", unknown: "não determinado" } as const;
const CONFIDENCE = { high: "alta", medium: "média", low: "baixa" } as const;
const PRIORITY_TONE = { 1: "border-bad/50 text-bad", 2: "border-warn/50 text-warn", 3: "border-line text-muted" } as const;

export function RecommendationCard({ r, onNavigate, brief = false }: { r: Recommendation; onNavigate?: Navigate; brief?: boolean }) {
  const screen = r.screen ? NAV_ITEMS.find((n) => n.id === r.screen) : undefined;
  return (
    <li className="rounded-md border border-line/70 px-3 py-2">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded border px-1.5 text-[11px] ${PRIORITY_TONE[r.priority]}`}>Prioridade {r.priority_label}</span>
            <span className="text-[13px] font-medium">{r.action}</span>
          </div>
          <p className="mt-0.5 text-[12px] text-muted">{r.reason}</p>
        </div>
        {screen && onNavigate && (
          r.module === "startup" && r.how === "app" && screen.id === "startup" ? (
            // abre a Inicialização com o item marcado; a alteração ainda passa pela revisão e dupla confirmação
            <button type="button" onClick={() => onNavigate(screen.id, r.target_id)} className="inline-flex shrink-0 items-center gap-1 text-[12px] text-accent hover:underline">
              Selecionar na Inicialização <ArrowRight size={12} />
            </button>
          ) : (
            <button type="button" onClick={() => onNavigate(screen.id)} className="inline-flex shrink-0 items-center gap-1 text-[12px] text-accent hover:underline">
              Ver em {screen.label} <ArrowRight size={12} />
            </button>
          )
        )}
      </div>
      {!brief && (
        <dl className="mt-2 grid gap-x-4 gap-y-1 text-[12px] [overflow-wrap:anywhere] sm:grid-cols-[auto_minmax(0,1fr)]">
          <dt className="text-faint">Evidências</dt>
          <dd><ul className="space-y-0.5 selectable">{r.evidence.map((e, i) => <li key={i}>• {e}</li>)}</ul></dd>
          <dt className="text-faint">Benefício esperado</dt><dd>{r.benefit}</dd>
          <dt className="text-faint">Risco</dt><dd>{RISK[r.risk]} · confiança {CONFIDENCE[r.confidence]}</dd>
          <dt className="text-faint">Efeito colateral</dt><dd>{r.side_effects}</dd>
          <dt className="text-faint">Reversão</dt><dd>{r.reversible ? r.reversal ?? "Possível" : "Não é possível desfazer"}</dd>
          <dt className="text-faint">Administrador</dt><dd>{r.requires_admin ? "Exige" : "Não exige"}</dd>
          <dt className="text-faint">Estado atual → pretendido</dt><dd>{r.current_state} → {r.target_state}</dd>
          <dt className="text-faint">Como</dt><dd>{r.how_label}</dd>
        </dl>
      )}
    </li>
  );
}
