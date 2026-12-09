import { ArrowRight, CircleCheck, CirclePlus, Repeat, TriangleAlert } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { formatBytes, formatDateTime } from "../lib/format";
import { call } from "../lib/rpc";
import type { ComparisonFinding, ComparisonMetric, HistoryList, ScanComparison as Cmp } from "../lib/types";
import { typeLabel } from "../pages/History";
import { BAND_TONE } from "./HealthIndex";

/**
 * Comparação de duas análises (Etapa 5B). Só exibe: as alterações do aplicativo entre as duas datas vêm do
 * Histórico (history.list) e aparecem lado a lado, sem afirmar que causaram a diferença.
 */

const MODULE: Record<string, string> = {
  system: "Sistema", processes: "Processos", apps: "Aplicativos", startup: "Inicialização", services: "Serviços",
  storage: "Armazenamento", cleanup: "Limpeza", performance: "Desempenho",
};
const nf = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });
const signed = (n: number) => (n > 0 ? "+" : n < 0 ? "−" : "") + nf.format(Math.abs(n));

function value(v: number | null, unit: ComparisonMetric["unit"]) {
  if (v === null || v === undefined) return "—";
  if (unit === "bytes") return formatBytes(v);
  if (unit === "percent") return `${nf.format(v)}%`;
  return nf.format(v);
}

function change(m: ComparisonMetric) {
  if (m.change === null) return "—";
  if (m.unit === "bytes") return (m.change > 0 ? "+" : m.change < 0 ? "−" : "") + formatBytes(Math.abs(m.change));
  return signed(m.change) + (m.unit === "percent" ? " p.p." : "");
}

const TREND_TONE = { better: "text-ok", worse: "text-bad" } as const;

function FindingList({ title, icon, items, empty }: { title: string; icon: ReactNode; items: ComparisonFinding[]; empty: string }) {
  return (
    <section aria-label={title} className="rounded-lg border border-line bg-panel p-4 text-[12px]">
      <h4 className="flex items-center gap-1.5 text-[13px] font-medium">{icon} {title} ({items.length})</h4>
      {items.length === 0 ? <p className="mt-1 text-faint">{empty}</p> : (
        <ul className="mt-2 space-y-1">
          {items.map((f) => (
            <li key={`${f.module}|${f.target_type}|${f.target_id}`}>
              <span>{f.title}</span> <span className="text-faint">· {MODULE[f.module] ?? f.module}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function ScanComparisonView({ cmp }: { cmp: Cmp }) {
  const h = cmp.health;
  const [ops, setOps] = useState<HistoryList | null>(null);
  const [opsError, setOpsError] = useState(false);

  useEffect(() => {
    setOps(null);
    setOpsError(false);
    call<HistoryList>("history.list", { filters: { since: cmp.before.started_at, until: cmp.after.started_at }, limit: 50 })
      .then(setOps)
      .catch(() => setOpsError(true));
  }, [cmp.before.started_at, cmp.after.started_at]);

  return (
    <div className="space-y-4">
      <p className="text-[12px] text-faint">{cmp.note}</p>
      {cmp.warnings.length > 0 && (
        <ul aria-label="Avisos da comparação" className="space-y-1 rounded-lg border border-warn/40 bg-warn/5 px-4 py-3 text-[12px]">
          {cmp.warnings.map((w) => <li key={w} className="flex items-start gap-2"><TriangleAlert size={14} className="mt-0.5 shrink-0 text-warn" /><span className="text-muted">{w}</span></li>)}
        </ul>
      )}

      <section aria-label="Índice de saúde: antes e depois" className="rounded-lg border border-line bg-panel p-4">
        <h4 className="text-[13px] font-medium">Índice de saúde</h4>
        <div className="mt-2 flex flex-wrap items-baseline gap-3">
          <span className={`font-display text-3xl font-semibold tabular-nums ${BAND_TONE[h.before_band]}`}>{h.before}</span>
          <span className={`text-[12px] ${BAND_TONE[h.before_band]}`}>{h.before_band_label}</span>
          <ArrowRight size={16} className="text-faint" />
          <span className={`font-display text-3xl font-semibold tabular-nums ${BAND_TONE[h.after_band]}`}>{h.after}</span>
          <span className={`text-[12px] ${BAND_TONE[h.after_band]}`}>{h.after_band_label}</span>
          <span className={`text-[14px] font-medium ${h.change > 0 ? "text-ok" : h.change < 0 ? "text-bad" : "text-muted"}`}>
            ({h.change === 0 ? "sem mudança" : `${signed(h.change)} ponto(s)`})
          </span>
        </div>
        <table className="mt-3 w-full text-left text-[12px]">
          <thead className="text-faint"><tr><th className="py-1 pr-2 font-normal">Dimensão</th><th className="py-1 pr-2 font-normal">Desconto antes</th><th className="py-1 pr-2 font-normal">Desconto depois</th><th className="py-1 font-normal">Motivos agora</th></tr></thead>
          <tbody>
            {h.dimensions.map((d) => (
              <tr key={d.id} className="border-t border-line/50 align-top">
                <td className="py-1 pr-2">{d.label}</td>
                <td className="py-1 pr-2 tabular-nums">{d.before_evaluated ? `${nf.format(d.before_penalty ?? 0)} de ${d.max}` : "não avaliada"}</td>
                <td className={`py-1 pr-2 tabular-nums ${d.change && d.change > 0 ? "text-ok" : d.change && d.change < 0 ? "text-bad" : ""}`}>
                  {d.after_evaluated ? `${nf.format(d.after_penalty)} de ${d.max}` : "não avaliada"}
                </td>
                <td className="py-1 text-muted">{d.after_reasons.length ? d.after_reasons.join(" · ") : "Nenhum desconto."}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section aria-label="Números: antes e depois" className="rounded-lg border border-line bg-panel p-4">
        <h4 className="text-[13px] font-medium">Números</h4>
        <table className="mt-2 w-full text-left text-[12px]">
          <thead className="text-faint"><tr><th className="py-1 pr-2 font-normal">Indicador</th><th className="py-1 pr-2 font-normal">Antes</th><th className="py-1 pr-2 font-normal">Depois</th><th className="py-1 font-normal">Diferença</th></tr></thead>
          <tbody>
            {cmp.metrics.map((m) => (
              <tr key={m.id} className="border-t border-line/50 align-top">
                <td className="py-1 pr-2">{m.label}{m.note && <div className="text-faint">{m.note}</div>}</td>
                <td className="py-1 pr-2 tabular-nums">{value(m.before, m.unit)}</td>
                <td className="py-1 pr-2 tabular-nums">{value(m.after, m.unit)}</td>
                <td className={`py-1 tabular-nums ${m.trend ? TREND_TONE[m.trend] : ""}`}>
                  {change(m)}{m.trend === "better" ? " · melhorou" : m.trend === "worse" ? " · piorou" : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <div className="grid gap-4 lg:grid-cols-3">
        <FindingList title="Não aparecem mais" icon={<CircleCheck size={14} className="text-ok" />} items={cmp.findings.resolved} empty="Nenhum achado deixou de aparecer." />
        <FindingList title="Novos" icon={<CirclePlus size={14} className="text-warn" />} items={cmp.findings.new} empty="Nenhum achado novo." />
        <FindingList title="Continuam" icon={<Repeat size={14} className="text-muted" />} items={cmp.findings.persisting} empty="Nenhum." />
      </div>

      <section aria-label="Alterações do aplicativo entre as análises" className="rounded-lg border border-line bg-panel p-4 text-[12px]">
        <h4 className="text-[13px] font-medium">Alterações feitas pelo aplicativo entre as duas análises</h4>
        <p className="mt-0.5 text-faint">Do Histórico, de {formatDateTime(cmp.before.started_at)} a {formatDateTime(cmp.after.started_at)}. Podem ou não explicar as diferenças acima.</p>
        {opsError && <p className="mt-2 text-warn">Não foi possível consultar o Histórico agora.</p>}
        {ops && ops.items.length === 0 && <p className="mt-2 text-muted">Nenhuma alteração feita pelo aplicativo nesse período.</p>}
        {ops && ops.items.length > 0 && (
          <ul className="mt-2 space-y-1">
            {ops.items.map((o) => (
              <li key={o.operation_id}>
                <span className="tabular-nums text-faint">{formatDateTime(o.started_at)}</span> · {typeLabel(o.operation_type)}
                {o.name ? `: ${o.name}` : ""} · <span className="text-muted">{o.result_label}</span>
              </li>
            ))}
            {ops.total > ops.items.length && <li className="text-faint">… e mais {ops.total - ops.items.length} na tela Histórico.</li>}
          </ul>
        )}
      </section>
    </div>
  );
}
