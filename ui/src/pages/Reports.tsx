import type { Navigate } from "../nav";
import { ArrowLeftRight, CircleAlert, Download, Info, Lightbulb, TriangleAlert, X } from "lucide-react";
import { Fragment, useCallback, useEffect, useState } from "react";
import { HealthIndexView, RecommendationCard } from "../components/HealthIndex";
import { ScanComparisonView } from "../components/ScanComparison";
import { formatBytes, formatDateTime } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { ExportFormat, ExportResult, FindingKind, ScanComparison, ScanDetail, ScanListItem } from "../lib/types";

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");
const STATUS: Record<string, string> = {
  completed: "Concluída", partial: "Parcial", failed: "Falhou", cancelled: "Cancelada", running: "Em andamento", skipped: "Pulada", pending: "Aguardando",
};
const KIND: Record<FindingKind, { label: string; icon: typeof Info; tone: string }> = {
  attention: { label: "Merecem atenção", icon: CircleAlert, tone: "text-warn" },
  opportunity: { label: "Podem ser avaliados", icon: Lightbulb, tone: "text-accent" },
  info: { label: "Para conhecimento", icon: Info, tone: "text-muted" },
};
const STEP: Record<string, string> = {
  performance: "Desempenho (medição)", system: "Sistema e hardware", processes: "Processos", apps: "Aplicativos", startup: "Inicialização",
  services: "Serviços", signatures: "Assinaturas digitais", cleanup: "Limpeza", storage: "Armazenamento",
  findings: "Consolidação dos achados", recommendations: "Recomendações e índice de saúde",
};

export function Reports({ onNavigate }: { onNavigate?: Navigate }) {
  const [scans, setScans] = useState<ScanListItem[] | null>(null);
  const [detail, setDetail] = useState<ScanDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [saving, setSaving] = useState<ExportFormat | null>(null);
  const [compareWith, setCompareWith] = useState<number | null>(null);
  const [comparison, setComparison] = useState<ScanComparison | null>(null);

  const open = useCallback((id: number) => {
    setSaved(null);
    setError(null);
    setCompareWith(null);
    setComparison(null);
    call<ScanDetail>("report.get", { scan_id: id }).then(setDetail).catch((e) => setError(errorText(e)));
  }, []);

  const startCompare = (otherId: number) => {
    if (!detail) return;
    setSaved(null);
    setError(null);
    setCompareWith(otherId);
    setComparison(null);
    call<ScanComparison>("report.compare", { scan_a: detail.id, scan_b: otherId })
      .then(setComparison)
      .catch((e) => { setError(errorText(e)); setCompareWith(null); });
  };
  const stopCompare = () => { setCompareWith(null); setComparison(null); setSaved(null); };

  useEffect(() => {
    call<{ scans: ScanListItem[] }>("scan.list")
      .then((r) => {
        const done = r.scans.filter((s) => s.status !== "running");
        setScans(done);
        if (done[0]) open(done[0].id);
      })
      .catch((e) => setError(errorText(e)));
  }, [open]);

  const exportAs = async (format: ExportFormat) => {
    if (!detail) return;
    setSaving(format);
    setSaved(null);
    setError(null);
    try {
      const r = comparison
        ? await call<ExportResult>("report.export_comparison", { scan_a: comparison.before.id, scan_b: comparison.after.id, format })
        : await call<ExportResult>("report.export", { scan_id: detail.id, format });
      setSaved(r.saved);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(null);
    }
  };
  const comparable = (scans ?? []).filter((s) => s.health_score != null && s.id !== detail?.id && s.status !== "running");
  const what = comparison ? "comparação" : "relatório";
  const exportButtons = (
    <div className="flex flex-wrap gap-2">
      {(["pdf", "html"] as ExportFormat[]).map((f) => (
        <button key={f} type="button" onClick={() => void exportAs(f)} disabled={saving !== null || (compareWith !== null && !comparison)}
          className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-[13px] disabled:opacity-50 ${f === "pdf" ? "border-accent/60 bg-accent/15 hover:bg-accent/25" : "border-line hover:border-fg/40"}`}>
          <Download size={14} /> {saving === f ? "Gerando…" : `Salvar ${what} (${f.toUpperCase()})`}
        </button>
      ))}
    </div>
  );

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 md:px-8 py-5 md:py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Relatórios</h1>
          <p className="mt-1 text-sm text-muted">Relatório de cada análise completa: índice de saúde, recomendações, problemas e evidências.</p>
        </div>
        <p className="max-w-sm text-[12px] text-faint">
          O PDF é gerado pelo Microsoft Edge do próprio Windows, sem abrir janela. Nada é enviado para a internet.
        </p>
      </header>

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{error}</span>
        </div>
      )}

      {scans && scans.length === 0 && (
        <div className="rounded-lg border border-line bg-panel p-4 text-[13px] text-muted">
          Nenhuma análise completa feita ainda.{" "}
          {onNavigate && <button type="button" onClick={() => onNavigate("analysis")} className="text-accent hover:underline">Fazer a primeira análise</button>}
        </div>
      )}

      {scans && scans.length > 0 && (
        <div className="grid gap-6 lg:grid-cols-[220px_1fr]">
          <nav aria-label="Análises" className="space-y-1 text-[12px] max-lg:max-h-40 max-lg:overflow-y-auto max-lg:rounded-lg max-lg:border max-lg:border-line max-lg:p-1.5">
            {scans.map((s) => (
              <button key={s.id} type="button" onClick={() => open(s.id)} aria-current={detail?.id === s.id ? "true" : undefined}
                className={`block w-full rounded-md px-2.5 py-1.5 text-left hover:bg-panel-2 ${detail?.id === s.id ? "bg-accent/10" : ""}`}>
                <div>{formatDateTime(s.started_at)}</div>
                <div className="text-faint">{STATUS[s.status]} · {s.summary?.findings ?? 0} achado(s)</div>
              </button>
            ))}
          </nav>
          {detail && compareWith !== null && (
            <article aria-label="Comparação" className="min-w-0 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-[15px] font-medium">
                  {comparison ? <>Comparação: {formatDateTime(comparison.before.started_at)} → {formatDateTime(comparison.after.started_at)}</> : "Comparando…"}
                </h2>
                <div className="flex flex-wrap gap-2">
                  {exportButtons}
                  <button type="button" onClick={stopCompare}
                    className="inline-flex items-center gap-1.5 rounded-md border border-line px-3 py-1.5 text-[13px] hover:border-fg/40">
                    <X size={14} /> Voltar ao relatório
                  </button>
                </div>
              </div>
              {saved && <p role="status" className="text-[12px] text-ok">Comparação salva em {saved}</p>}
              {comparison && <ScanComparisonView cmp={comparison} />}
            </article>
          )}
          {detail && compareWith === null && (
            <article aria-label="Relatório" className="min-w-0 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-[15px] font-medium">Análise de {formatDateTime(detail.started_at)} · {STATUS[detail.status]}</h2>
                {exportButtons}
              </div>
              {saved && <p role="status" className="text-[12px] text-ok">Relatório salvo em {saved}</p>}

              <div className="flex flex-wrap items-center gap-2 text-[12px]">
                <ArrowLeftRight size={14} className="text-faint" />
                {!detail.health ? (
                  <span className="text-faint">Esta análise não tem índice de saúde, por isso não pode ser comparada. Análises novas podem.</span>
                ) : comparable.length === 0 ? (
                  <span className="text-faint">Para comparar, é preciso outra análise com índice de saúde.</span>
                ) : (
                  <label className="flex items-center gap-2">
                    <span className="text-muted">Comparar com</span>
                    <select value="" onChange={(e) => e.target.value && startCompare(Number(e.target.value))}
                      className="rounded-md border border-line bg-panel px-2 py-1">
                      <option value="">escolha uma análise…</option>
                      {comparable.map((s) => (
                        <option key={s.id} value={s.id}>{formatDateTime(s.started_at)} · índice {s.health_score}</option>
                      ))}
                    </select>
                  </label>
                )}
              </div>

              <section aria-label="Computador" className="rounded-lg border border-line bg-panel p-4 text-[12px]">
                <h3 className="text-[13px] font-medium">Computador</h3>
                <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-0.5 [overflow-wrap:anywhere]">
                  <dt className="text-faint">Sistema</dt><dd>{detail.system?.os ?? "—"} {detail.system?.version ?? ""} (build {detail.system?.build ?? "—"})</dd>
                  <dt className="text-faint">Processador</dt><dd>{detail.system?.cpu ?? "—"}</dd>
                  <dt className="text-faint">Memória RAM</dt><dd>{detail.system?.ram_bytes ? formatBytes(detail.system.ram_bytes) : "—"}</dd>
                  {(detail.system?.volumes ?? []).map((v) => (
                    <Fragment key={v.mountpoint}><dt className="text-faint">Unidade {v.mountpoint}</dt><dd>{formatBytes(v.free_bytes)} livres de {formatBytes(v.total_bytes)}</dd></Fragment>
                  ))}
                </dl>
              </section>

              <section aria-label="Índice de saúde" className="rounded-lg border border-line bg-panel p-4">
                <h3 className="mb-2 text-[13px] font-medium">Índice de saúde</h3>
                {detail.health ? <HealthIndexView health={detail.health} /> : (
                  <p className="text-[12px] text-muted">Índice não calculado nesta análise (feita antes desta versão ou interrompida).</p>
                )}
              </section>

              <section aria-label="Recomendações" className="rounded-lg border border-line bg-panel p-4">
                <h3 className="text-[13px] font-medium">Recomendações ({detail.recommendations?.length ?? 0})</h3>
                <p className="mt-0.5 text-[12px] text-faint">Nada é executado aqui. O que o aplicativo pode fazer exige sua seleção e dupla confirmação, na tela de cada módulo ou em Otimização inteligente.</p>
                <ul className="mt-3 space-y-2">
                  {(detail.recommendations ?? []).map((r) => <RecommendationCard key={r.id} r={r} onNavigate={onNavigate} />)}
                </ul>
              </section>

              <section aria-label="Problemas e constatações" className="rounded-lg border border-line bg-panel p-4">
                <h3 className="text-[13px] font-medium">Problemas e constatações ({detail.findings.length})</h3>
                {(["attention", "opportunity", "info"] as FindingKind[]).map((k) => {
                  const items = detail.findings.filter((f) => f.kind === k);
                  if (!items.length) return null;
                  const K = KIND[k];
                  return (
                    <div key={k} className="mt-3">
                      <h4 className={`flex items-center gap-1.5 text-[12px] font-medium ${K.tone}`}><K.icon size={13} /> {K.label} ({items.length})</h4>
                      <ul className="mt-1 space-y-1 text-[12px]">
                        {items.map((f) => (
                          <li key={f.id}>
                            <details>
                              <summary className="cursor-pointer">{f.title}</summary>
                              <p className="text-muted">{f.detail}</p>
                              <ul className="text-muted selectable">{f.evidence.map((e, i) => <li key={i}>• {e}</li>)}</ul>
                            </details>
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </section>

              <section aria-label="Etapas" className="rounded-lg border border-line bg-panel p-4 text-[12px]">
                <h3 className="text-[13px] font-medium">Etapas da análise</h3>
                <table className="mt-2 w-full text-left">
                  <tbody>
                    {detail.steps.map((s) => (
                      <tr key={s.id} className="border-t border-line/50 align-top">
                        <td className="py-1 pr-2">{STEP[s.id] ?? s.id}</td>
                        <td className="py-1 pr-2">{STATUS[s.status]}</td>
                        <td className="py-1 pr-2 tabular-nums">{s.duration_ms !== null ? `${(s.duration_ms / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s` : "—"}</td>
                        <td className="py-1 text-warn">{s.error ?? ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            </article>
          )}
        </div>
      )}
    </div>
  );
}
