import { RefreshCw, RotateCcw, Search, ShieldAlert, TriangleAlert, X } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { formatBytes, formatDateTime } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { HistoryDetail, HistoryItem, HistoryList, RestoreGroupResult } from "../lib/types";

/**
 * Histórico (spec 10 e 11; Etapa 5A): tudo o que o aplicativo alterou, com filtros e detalhes.
 * A tela só consulta. "Desfazer…" usa a reversão que já existe (operation.revert), que confere o estado atual
 * antes de agir; arquivos de limpeza voltam pela quarentena. Sempre com confirmação explícita.
 */

const TYPE_LABELS: Record<string, string> = {
  "cleanup.quarantine_files": "Arquivos para a quarentena",
  "cleanup.empty_recycle_bin": "Esvaziar a Lixeira",
  "cleanup.delivery_optimization": "Cache da Otimização de Entrega",
  "quarantine.purge": "Esvaziar a quarentena",
  "startup.disable": "Desativar da inicialização",
  "startup.enable": "Reativar na inicialização",
  "service.set_start_type": "Tipo de inicialização do serviço",
  "service.stop": "Parar serviço",
  "service.start": "Iniciar serviço",
  "process.close": "Fechar programa",
  "process.terminate": "Encerrar processo à força",
  "app.uninstall": "Desinstalar aplicativo",
};
const RESULT_TONE: Record<string, string> = {
  success: "text-ok", failed: "text-bad", skipped_changed: "text-warn", skipped_blocked: "text-warn", cancelled: "text-muted", running: "text-accent",
};
const PERIODS = [
  { id: "", label: "Todo o período" },
  { id: "1", label: "Últimas 24 h" },
  { id: "7", label: "Últimos 7 dias" },
  { id: "30", label: "Últimos 30 dias" },
];
const PAGE = 50;
const nf = new Intl.NumberFormat("pt-BR");
const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao falar com o motor.");
export const typeLabel = (t: string) => TYPE_LABELS[t] ?? t;

function sinceOf(days: string): string | undefined {
  if (!days) return undefined;
  return new Date(Date.now() - Number(days) * 86_400_000).toISOString();
}

export function History() {
  const [data, setData] = useState<HistoryList | null>(null);
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [period, setPeriod] = useState("");
  const [module, setModule] = useState("");
  const [result, setResult] = useState("");
  const [source, setSource] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<number | null>(null);

  const filters = { since: sinceOf(period), module, result, source, query: query.trim() };
  const key = JSON.stringify({ period, module, result, source, query: query.trim() });

  const load = useCallback(async (offset = 0) => {
    setLoading(true);
    setError(null);
    try {
      const r = await call<HistoryList>("history.list", { filters: JSON.parse(JSON.stringify(filters)), offset, limit: PAGE });
      setData(r);
      setItems((cur) => (offset ? [...cur, ...r.items] : r.items));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  useEffect(() => {
    const t = setTimeout(() => void load(0), query ? 250 : 0);
    return () => clearTimeout(t);
  }, [load, query]);

  const chip = (active: boolean) =>
    `rounded-full border px-2.5 py-1 text-[12px] transition-colors ${active ? "border-accent/60 bg-accent/10 text-fg" : "border-line text-muted hover:text-fg"}`;

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-end justify-between gap-4 px-8 pt-8 pb-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Histórico</h1>
          <p className="mt-1 text-sm text-muted">
            {data
              ? `${nf.format(data.total)} alteração(ões) registradas · ${nf.format(data.totals.success)} concluída(s), ${nf.format(data.totals.failed)} com falha · ${formatBytes(data.totals.measured_bytes)} medidos`
              : "Lendo o histórico…"}
          </p>
        </div>
        <button type="button" onClick={() => void load(0)} disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[13px] hover:border-accent/60 disabled:opacity-50">
          <RefreshCw size={14} /> {loading ? "Lendo…" : "Atualizar"}
        </button>
      </header>

      <div className="space-y-2 px-8 pb-3">
        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
            <span className="text-muted">{error}</span>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <label className="relative">
            <span className="sr-only">Buscar no histórico</span>
            <Search size={14} className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-faint" />
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Nome ou caminho"
              className="w-64 rounded-md border border-line bg-panel-2 py-1.5 pr-2 pl-8 text-[13px] text-fg placeholder:text-faint" />
          </label>
          <Select label="Período" value={period} onChange={setPeriod} options={PERIODS.map((p) => [p.id, p.label])} />
          <Select label="Resultado" value={result} onChange={setResult}
            options={[["", "Todos os resultados"], ...Object.entries(data?.facets.results ?? {})]} />
          <Select label="Origem" value={source} onChange={setSource}
            options={[["", "Todas as origens"], ...Object.entries(data?.facets.sources ?? {})]} />
        </div>
        <div role="group" aria-label="Filtrar por módulo" className="flex flex-wrap gap-1.5">
          <button type="button" aria-pressed={module === ""} onClick={() => setModule("")} className={chip(module === "")}>Todos</button>
          {Object.entries(data?.facets.modules ?? {}).map(([id, label]) => (
            <button key={id} type="button" aria-pressed={module === id} onClick={() => setModule(id)} className={chip(module === id)}>{label}</button>
          ))}
        </div>
      </div>

      <div className="flex min-h-0 flex-1 gap-4 px-8 pb-6">
        <div className="min-w-0 flex-1 overflow-auto rounded-lg border border-line bg-panel">
          {items.length === 0 && !loading ? (
            <p className="px-4 py-6 text-center text-[13px] text-muted">
              {period || module || result || source || query.trim() ? "Nenhuma alteração com estes filtros." : "Nenhuma alteração feita pelo aplicativo ainda."}
            </p>
          ) : (
            <table className="w-full border-collapse text-[13px]">
              <thead className="sticky top-0 z-10 bg-panel text-left text-[12px] text-muted">
                <tr className="border-b border-line">
                  <th className="px-3 py-2 font-medium">Quando</th>
                  <th className="px-3 py-2 font-medium">Alteração</th>
                  <th className="px-3 py-2 font-medium">Origem</th>
                  <th className="px-3 py-2 font-medium">Resultado</th>
                  <th className="px-3 py-2 text-right font-medium">Espaço (estimado → medido)</th>
                  <th className="px-3 py-2 font-medium">Desfazer</th>
                </tr>
              </thead>
              <tbody>
                {items.map((i) => {
                  const active = i.operation_id === selected;
                  const open = () => setSelected(i.operation_id);
                  return (
                    <tr key={i.operation_id} tabIndex={0} aria-selected={active} onClick={open}
                      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), open())}
                      className={`cursor-default border-b border-line/60 ${active ? "bg-accent/10" : "hover:bg-panel-2"}`}>
                      <td className="px-3 py-2 whitespace-nowrap text-muted tabular-nums">{formatDateTime(i.started_at)}</td>
                      <td className="px-3 py-2">
                        <span className="font-medium">{i.name ?? "—"}</span>
                        <div className="text-[12px] text-faint">{typeLabel(i.operation_type)} · plano {i.plan_id}</div>
                      </td>
                      <td className="px-3 py-2 text-muted">{i.source_label ?? "—"}</td>
                      <td className={`px-3 py-2 ${RESULT_TONE[i.result] ?? ""}`}>{i.result_label}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-muted">{space(i)}</td>
                      <td className="px-3 py-2 text-[12px]">
                        {i.undo.available ? <span className="text-accent">Disponível</span>
                          : i.undo.reverted_at ? <span className="text-faint">Desfeita</span> : <span className="text-faint">—</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          {data && items.length < data.total && (
            <div className="border-t border-line p-2 text-center">
              <button type="button" disabled={loading} onClick={() => void load(items.length)} className="text-[13px] text-accent hover:underline disabled:opacity-50">
                Carregar mais ({nf.format(data.total - items.length)} restante(s))
              </button>
            </div>
          )}
        </div>
        {selected !== null && (
          <Details key={selected} id={selected} onClose={() => setSelected(null)} onChanged={() => void load(0)} />
        )}
      </div>
    </div>
  );
}

function space(i: HistoryItem): string {
  if (i.estimated_bytes == null && i.measured_bytes == null) return "—";
  const est = i.estimated_bytes != null ? formatBytes(i.estimated_bytes) : "—";
  const got = i.measured_bytes != null ? formatBytes(i.measured_bytes) : "nada";
  return `${est} → ${got}`;
}

function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <label>
      <span className="sr-only">{label}</span>
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}
        className="rounded-md border border-line bg-panel-2 px-2 py-1.5 text-[13px] text-fg">
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

function Json({ value }: { value: unknown }) {
  if (value == null) return <span className="text-faint">—</span>;
  return <pre className="max-h-40 overflow-auto rounded bg-panel-2 px-2 py-1 font-mono text-[11px] whitespace-pre-wrap break-all text-muted selectable">{JSON.stringify(value, null, 1)}</pre>;
}

function Details({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const [d, setD] = useState<HistoryDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);

  const load = useCallback(async () => {
    try {
      setD(await call<HistoryDetail>("history.get", { operation_id: id }));
    } catch (e) {
      setError(errorText(e));
    }
  }, [id]);
  useEffect(() => void load(), [load]);

  const undo = async (keep_both = false) => {
    if (!d) return;
    setBusy(true);
    setError(null);
    setMsg(d.undo.requires_admin && !d.admin ? "Aguardando sua permissão no Windows (UAC)…" : null);
    try {
      if (d.undo.kind === "quarantine") {
        const r = await call<RestoreGroupResult>("quarantine.restore_group", { operation_id: d.operation_id, keep_both });
        const parts = [`${nf.format(r.restored)} arquivo(s) restaurado(s) ao local original.`];
        if (r.conflicts) parts.push(`${nf.format(r.conflicts)} não foram restaurados porque já existe um arquivo com o mesmo nome no local; nada foi sobrescrito.`);
        if (r.failed) parts.push(`${nf.format(r.failed)} com erro.`);
        setMsg(parts.join(" "));
        setConflict(r.conflicts > 0);
      } else {
        await call("operation.revert", { operation_id: d.operation_id });
        setMsg("Alteração desfeita: o item voltou ao estado anterior.");
      }
      setConfirming(false);
      onChanged();
      await load();
    } catch (e) {
      setMsg(null);
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const rows: [string, ReactNode][] = d ? [
    ["Tipo", typeLabel(d.operation_type)],
    ["Origem", `${d.source_label ?? "—"} · plano ${d.plan.id} (${d.plan.items} item(ns))`],
    ["Autorizada em", d.authorized_at ? formatDateTime(d.authorized_at) : "—"],
    ["Executada", `${formatDateTime(d.started_at)}${d.finished_at ? ` → ${formatDateTime(d.finished_at)}` : ""}`],
    ["Resultado", <span className={RESULT_TONE[d.result]}>{d.result_label}</span>],
    ["Risco", { low: "baixo", moderate: "moderado", high: "alto" }[d.risk] + (d.requires_admin ? " · exigiu administrador" : "")],
    ...(d.path ? [["Alvo", <span className="font-mono text-[11px] break-all selectable">{d.path}</span>] as [string, ReactNode]] : []),
    ...(d.estimated_bytes != null || d.measured_bytes != null
      ? [["Espaço", `estimado na revisão ${d.estimated_bytes != null ? formatBytes(d.estimated_bytes) : "—"} · medido depois ${d.measured_bytes != null ? formatBytes(d.measured_bytes) : "nada"}`] as [string, ReactNode]]
      : []),
    ...(d.error ? [["Erro", <span className="text-bad">{d.error}</span>] as [string, ReactNode]] : []),
  ] : [];

  return (
    <aside aria-label="Detalhes da alteração" className="w-[26rem] shrink-0 overflow-y-auto rounded-lg border border-line bg-panel p-4 text-[13px]">
      <div className="flex items-start justify-between gap-2">
        <h2 className="font-medium">{d?.name ?? "Alteração"}</h2>
        <button type="button" aria-label="Fechar detalhes" onClick={onClose} className="text-muted hover:text-fg"><X size={16} /></button>
      </div>
      {!d && !error && <p className="mt-2 text-muted">Lendo…</p>}
      {error && <p role="alert" className="mt-2 rounded-md border border-bad/40 bg-bad/5 px-3 py-2 text-[12px] text-muted">{error}</p>}
      {d && (
        <>
          {d.what && <p className="mt-1 text-[12px] text-muted">{d.what}</p>}
          <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[12px]">
            {rows.map(([k, v]) => (
              <div key={k} className="contents"><dt className="text-faint">{k}</dt><dd>{v}</dd></div>
            ))}
          </dl>
          {d.quarantine && (
            <p className="mt-3 rounded-md bg-panel-2 px-3 py-2 text-[12px] text-muted">
              Quarentena: {nf.format(d.quarantine.files)} arquivo(s) · {nf.format(d.quarantine.open)} ainda lá ({formatBytes(d.quarantine.open_bytes)}) ·{" "}
              {nf.format(d.quarantine.restored)} restaurado(s) · {nf.format(d.quarantine.purged)} excluído(s)
              {d.quarantine.expires_at && d.quarantine.open > 0 && ` · prazo até ${formatDateTime(d.quarantine.expires_at)}`}
            </p>
          )}

          <section aria-label="Desfazer" className="mt-3 rounded-md border border-line px-3 py-2 text-[12px]">
            <p className={d.undo.available ? "text-fg" : "text-muted"}>{d.undo.reason}</p>
            {d.undo.available && !confirming && (
              <button type="button" onClick={() => setConfirming(true)}
                className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 hover:border-accent/60">
                <RotateCcw size={13} /> {d.undo.kind === "quarantine" ? "Restaurar da quarentena…" : "Desfazer…"}
              </button>
            )}
            {confirming && (
              <div className="mt-2 space-y-2">
                <p>
                  {d.undo.kind === "quarantine"
                    ? `Devolver ${nf.format(d.quarantine?.open ?? 0)} arquivo(s) ao local original? Nada é sobrescrito: arquivos com o mesmo nome no local ficam na quarentena.`
                    : `Voltar "${d.name}" ao estado anterior? O aplicativo confere de novo se nada mudou depois; se mudou, não faz nada.`}
                </p>
                {d.undo.requires_admin && !d.admin && (
                  <p className="flex items-start gap-1.5 text-warn"><ShieldAlert size={13} className="mt-0.5 shrink-0" /> O Windows vai pedir permissão de administrador (UAC).</p>
                )}
                <div className="flex gap-2">
                  <button type="button" disabled={busy} onClick={() => void undo()}
                    className="rounded-md border border-accent/60 bg-accent/15 px-2.5 py-1 hover:bg-accent/25 disabled:opacity-40">
                    {busy ? "Desfazendo…" : "Confirmar"}
                  </button>
                  <button type="button" disabled={busy} onClick={() => setConfirming(false)} className="rounded-md px-2.5 py-1 text-muted hover:text-fg">Cancelar</button>
                </div>
              </div>
            )}
            {msg && (
              <p role="status" className="mt-2 text-muted">
                {msg}{" "}
                {conflict && (
                  <button type="button" disabled={busy} onClick={() => void undo(true)} className="text-accent hover:underline">Restaurar os restantes com outro nome</button>
                )}
              </p>
            )}
          </section>

          <details className="mt-3">
            <summary className="cursor-pointer text-[12px] text-muted hover:text-fg">Registro técnico (estado antes/depois e backup)</summary>
            <dl className="mt-2 space-y-2 text-[12px]">
              <div><dt className="text-faint">Alvo</dt><dd><Json value={d.target} /></dd></div>
              <div><dt className="text-faint">Estado antes</dt><dd><Json value={d.state_before} /></dd></div>
              <div><dt className="text-faint">Estado depois</dt><dd><Json value={d.state_after} /></dd></div>
              {"state_now" in d && <div><dt className="text-faint">Estado agora</dt><dd><Json value={d.state_now} /></dd></div>}
              <div><dt className="text-faint">Backup{d.backup ? ` (${d.backup.kind}, ${formatDateTime(d.backup.created_at)})` : ""}</dt><dd><Json value={d.backup?.original} /></dd></div>
            </dl>
          </details>
        </>
      )}
    </aside>
  );
}
