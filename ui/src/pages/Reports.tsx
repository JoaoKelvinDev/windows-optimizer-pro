import type { Navigate } from "../nav";
import { CircleAlert, Download, Info, Lightbulb, Lock, TriangleAlert } from "lucide-react";
import { Fragment, useCallback, useEffect, useState } from "react";
import { HealthIndexView, RecommendationCard } from "../components/HealthIndex";
import { formatBytes, formatDateTime } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { FindingKind, ScanDetail, ScanListItem } from "../lib/types";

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
  const [saving, setSaving] = useState(false);

  const open = useCallback((id: number) => {
    setSaved(null);
    call<ScanDetail>("report.get", { scan_id: id }).then(setDetail).catch((e) => setError(errorText(e)));
  }, []);

  useEffect(() => {
    call<{ scans: ScanListItem[] }>("scan.list")
      .then((r) => {
        const done = r.scans.filter((s) => s.status !== "running");
        setScans(done);
        if (done[0]) open(done[0].id);
      })
      .catch((e) => setError(errorText(e)));
  }, [open]);

  const exportHtml = async () => {
    if (!detail) return;
    setSaving(true);
    setError(null);
    try {
      const r = await call<{ saved: string | null; cancelled: boolean }>("report.export_html", { scan_id: detail.id });
      setSaved(r.saved);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-8 py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Relatórios</h1>
          <p className="mt-1 text-sm text-muted">Relatório de cada análise completa: índice de saúde, recomendações, problemas e evidências.</p>
        </div>
        <p className="flex items-center gap-1.5 text-[12px] text-faint">
          <Lock size={13} /> Exportação em PDF, histórico de operações e comparação chegam na Fase 5.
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
          <nav aria-label="Análises" className="space-y-1 text-[12px]">
            {scans.map((s) => (
              <button key={s.id} type="button" onClick={() => open(s.id)} aria-current={detail?.id === s.id ? "true" : undefined}
                className={`block w-full rounded-md px-2.5 py-1.5 text-left hover:bg-panel-2 ${detail?.id === s.id ? "bg-accent/10" : ""}`}>
                <div>{formatDateTime(s.started_at)}</div>
                <div className="text-faint">{STATUS[s.status]} · {s.summary?.findings ?? 0} achado(s)</div>
              </button>
            ))}
          </nav>
          {detail && (
            <article aria-label="Relatório" className="min-w-0 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-[15px] font-medium">Análise de {formatDateTime(detail.started_at)} · {STATUS[detail.status]}</h2>
                <button type="button" onClick={() => void exportHtml()} disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-md border border-accent/60 bg-accent/15 px-3 py-1.5 text-[13px] hover:bg-accent/25 disabled:opacity-50">
                  <Download size={14} /> Salvar relatório (HTML)
                </button>
              </div>
              {saved && <p role="status" className="text-[12px] text-ok">Relatório salvo em {saved}</p>}

              <section aria-label="Computador" className="rounded-lg border border-line bg-panel p-4 text-[12px]">
                <h3 className="text-[13px] font-medium">Computador</h3>
                <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5">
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
                <p className="mt-0.5 text-[12px] text-faint">Nada é executado aqui. O que o aplicativo poderá fazer exige sua seleção e dupla confirmação (Fase 4).</p>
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
