import { ArrowDown, ArrowUp, Info, Lock, RefreshCw, Search, ShieldAlert, TriangleAlert, X } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { PlanFlow } from "../components/PlanFlow";
import { formatBytes, formatDateTime, formatPercent } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { Plan, PlanCreateResult, StartupCategory, StartupItem, StartupSource } from "../lib/types";
import { useStartup } from "../lib/useStartup";

const CATEGORY_ORDER: StartupCategory[] = ["app", "hardware", "unknown", "orphan", "driver", "security", "windows"];

const CATEGORY_STYLE: Record<StartupCategory, string> = {
  app: "bg-panel-2 text-fg",
  hardware: "bg-warn/12 text-warn",
  driver: "bg-accent/12 text-accent",
  security: "bg-accent/12 text-accent",
  windows: "bg-accent/12 text-accent",
  orphan: "bg-panel-2 text-muted",
  unknown: "bg-warn/12 text-warn",
};

const RISK = { protected: "Bloqueado (protegido)", high: "Alto", moderate: "Moderado", low: "Baixo" } as const;
const CONFIDENCE = { high: "alta", medium: "média", low: "baixa" } as const;
const ENABLED_STATES = new Set(["enabled", "policy", "run_once"]);
const REGISTRY_SOURCES = new Set<StartupSource>(["run", "runonce", "policy"]);
const ATTENTION = ["unexpected_location", "signature_problem"];

type SortKey = "name" | "status" | "category" | "running";
type Filter = "all" | "enabled" | "disabled" | "registry" | "startup_folder" | "appx" | "task" | "locked" | "orphan" | "attention";

const isEnabled = (i: StartupItem) => ENABLED_STATES.has(i.status.state);

/** Pode entrar num plano: alterável e ativado ou desativado (não política/RunOnce). Itens da máquina inteira
 *  também (4D-2): o Windows pede o UAC ao executar. */
export const pickable = (i: StartupItem) =>
  i.change.allowed && (i.status.state === "enabled" || i.status.state === "disabled");
const actionOf = (i: StartupItem) => (i.status.state === "enabled" ? "startup.disable" : "startup.enable");
const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao falar com o motor.");
const needsAttention = (i: StartupItem) => i.flags.some((f) => ATTENTION.includes(f));

export function matchesStartup(i: StartupItem, q: string): boolean {
  if (!q) return true;
  return [i.name, i.command, i.publisher, i.description, i.origin].some((h) => h?.toLowerCase().includes(q));
}

function sortValue(i: StartupItem, k: SortKey): string | number | null {
  switch (k) {
    case "name": return i.name.toLowerCase();
    case "status": return isEnabled(i) ? 0 : 1;
    case "category": return CATEGORY_ORDER.indexOf(i.category);
    case "running": return i.running ? i.running.memory_bytes : null;
  }
}

function passes(i: StartupItem, f: Filter): boolean {
  switch (f) {
    case "all": return true;
    case "enabled": return isEnabled(i);
    case "disabled": return !isEnabled(i);
    case "registry": return REGISTRY_SOURCES.has(i.source);
    case "startup_folder": case "appx": case "task": return i.source === f;
    case "locked": return !i.change.allowed;
    case "orphan": return i.category === "orphan";
    case "attention": return needsAttention(i);
  }
}

export function Startup({ focusId }: { focusId?: string | null } = {}) {
  const { data, error, loading, refresh } = useStartup();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [flow, setFlow] = useState<Plan | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [focused, setFocused] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "status", desc: false });
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const rows = useMemo(() => {
    if (!data) return [];
    const q = query.trim().toLowerCase();
    const dir = sort.desc ? -1 : 1;
    return data.items
      .filter((i) => passes(i, filter) && matchesStartup(i, q))
      .sort((a, b) => {
        const va = sortValue(a, sort.key);
        const vb = sortValue(b, sort.key);
        if (va === vb) return a.name.localeCompare(b.name, "pt-BR");
        if (va === null) return 1;
        if (vb === null) return -1;
        return (va < vb ? -1 : 1) * dir;
      });
  }, [data, filter, query, sort]);

  // vindo de uma recomendação: abre o item e já o deixa marcado (nada é executado)
  useEffect(() => {
    if (!data || !focusId || focused === focusId) return;
    setFocused(focusId);
    const it = data.items.find((i) => i.id === focusId);
    if (!it) return;
    setSelectedId(it.id);
    if (pickable(it)) setPicked((cur) => new Set(cur).add(it.id));
  }, [data, focusId, focused]);

  const togglePick = (id: string) =>
    setPicked((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const review = async (ids: string[]) => {
    if (!data) return;
    const items = data.items.filter((i) => ids.includes(i.id) && pickable(i)).map((i) => ({ type: actionOf(i), target: { id: i.id } }));
    if (!items.length) return;
    setBusy(true);
    setNotice(null);
    try {
      const r = await call<PlanCreateResult>("plan.create", { items, source: "startup" });
      if (r.plan) setFlow(r.plan);
      else setNotice(`Nenhum item pôde entrar no plano: ${r.rejected.map((x) => `${x.display.name ?? ""}: ${x.reason}`).join(" ")}`);
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const closeFlow = (executed: boolean) => {
    setFlow(null);
    if (executed) {
      setPicked(new Set());
      refresh();
    }
  };

  const pickedItems = (data?.items ?? []).filter((i) => picked.has(i.id) && pickable(i));
  const toDisable = pickedItems.filter((i) => i.status.state === "enabled").length;
  const toEnable = pickedItems.length - toDisable;

  const selected = data?.items.find((i) => i.id === selectedId) ?? null;
  const all = data?.items ?? [];
  const count = (f: Filter) => (data ? all.filter((i) => passes(i, f)).length : undefined);
  const filters: { id: Filter; label: string }[] = [
    { id: "all", label: "Todos" },
    { id: "enabled", label: "Ativados" },
    { id: "disabled", label: "Desativados" },
    { id: "registry", label: "Registro" },
    { id: "startup_folder", label: "Pasta de Inicialização" },
    { id: "appx", label: "Apps da Store" },
    { id: "task", label: "Tarefas agendadas" },
    { id: "locked", label: "Não alteráveis" },
    { id: "orphan", label: "Órfãos" },
    { id: "attention", label: "Merecem atenção" },
  ];

  const toggleSort = (key: SortKey) =>
    setSort((cur) => (cur.key === key ? { key, desc: !cur.desc } : { key, desc: key === "running" }));

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-end justify-between gap-4 px-8 pt-8 pb-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Inicialização</h1>
          <p className="mt-1 text-sm text-muted">
            {data
              ? `${data.summary.enabled} ativado(s) e ${data.summary.disabled} desativado(s) ao iniciar o Windows.`
              : "Lendo itens de inicialização…"}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <p className="flex max-w-xs items-start gap-1.5 text-[12px] text-faint">
            <Lock size={13} className="mt-0.5 shrink-0" /> Desativar não apaga nada e pode ser desfeito. Toda alteração passa por revisão e dupla confirmação.
          </p>
          <button
            type="button"
            onClick={refresh}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-2.5 py-1.5 text-[13px] hover:border-accent/60 disabled:opacity-50"
          >
            <RefreshCw size={14} /> {loading ? "Lendo…" : "Atualizar lista"}
          </button>
        </div>
      </header>

      <div className="space-y-3 px-8 pb-3">
        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
            <span className="text-muted">{error}</span>
          </div>
        )}
        {notice && <p role="status" className="rounded-lg border border-line bg-panel px-4 py-2 text-[13px] text-muted">{notice}</p>}
        {data && data.errors.length > 0 && (
          <p className="flex items-center gap-1.5 text-[12px] text-warn">
            <TriangleAlert size={13} /> {data.errors.join(" ")}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <label className="relative">
            <span className="sr-only">Buscar item de inicialização</span>
            <Search size={14} className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-faint" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Nome, comando, fabricante ou origem"
              className="w-80 rounded-md border border-line bg-panel-2 py-1.5 pr-2 pl-8 text-[13px] text-fg placeholder:text-faint"
            />
          </label>
          <div role="group" aria-label="Filtrar itens de inicialização" className="flex flex-wrap gap-1.5">
            {filters.map((f) => {
              const n = count(f.id);
              return (
                <button
                  key={f.id}
                  type="button"
                  aria-pressed={filter === f.id}
                  onClick={() => setFilter(f.id)}
                  className={`rounded-full border px-2.5 py-1 text-[12px] transition-colors ${
                    filter === f.id ? "border-accent/60 bg-accent/10 text-fg" : "border-line text-muted hover:text-fg"
                  }`}
                >
                  {f.label}
                  {n !== undefined && <span className="ml-1.5 text-faint tabular-nums">{n}</span>}
                </button>
              );
            })}
          </div>
        </div>

        {data && (
          <p className="flex flex-wrap items-center gap-x-1.5 text-[12px] text-faint">
            <Info size={13} />
            {data.signatures_pending > 0 && <span>Verificando assinaturas digitais em segundo plano…</span>}
            {data.microsoft_tasks_hidden > 0 && (
              <span>
                {data.microsoft_tasks_hidden} tarefa(s) agendada(s) do próprio Windows (pasta \Microsoft) não aparecem na lista.
              </span>
            )}
            <span>Impacto na inicialização: medição na Fase 3 (Desempenho).</span>
          </p>
        )}
      </div>

      <div className="flex min-h-0 flex-1 gap-4 px-8 pb-6">
        <div className="min-w-0 flex-1 overflow-auto rounded-lg border border-line bg-panel">
          <table className="w-full border-collapse text-[13px]">
            <thead className="sticky top-0 z-10 bg-panel text-left text-[12px] text-muted">
              <tr className="border-b border-line">
                <th className="w-8 px-2 py-2"><span className="sr-only">Selecionar</span></th>
                <SortHeader label="Item" k="name" sort={sort} onSort={toggleSort} />
                <SortHeader label="Status" k="status" sort={sort} onSort={toggleSort} />
                <th className="px-3 py-2 font-medium">Origem</th>
                <SortHeader label="Classificação" k="category" sort={sort} onSort={toggleSort} />
                <th className="px-3 py-2 font-medium">Risco de desativar</th>
                <SortHeader label="Em execução agora" k="running" sort={sort} onSort={toggleSort} align="right" />
              </tr>
            </thead>
            <tbody>
              {rows.map((i) => {
                const active = i.id === selectedId;
                const select = () => setSelectedId(i.id);
                return (
                  <tr
                    key={i.id}
                    onClick={select}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), select())}
                    tabIndex={0}
                    aria-selected={active}
                    className={`cursor-default border-b border-line/60 ${active ? "bg-accent/10" : "hover:bg-panel-2"}`}
                  >
                    <td className="w-8 px-2 py-1.5 text-center" onClick={(e) => e.stopPropagation()}>
                      {pickable(i) ? (
                        <span className="inline-flex items-center gap-1">
                          <input
                            type="checkbox"
                            checked={picked.has(i.id)}
                            onChange={() => togglePick(i.id)}
                            aria-label={`${isEnabled(i) ? "Desativar" : "Reativar"} ${i.name}`}
                          />
                          {i.change.requires_admin && (
                            <span title="Vale para todos os usuários: o Windows pede permissão de administrador (UAC) ao executar.">
                              <ShieldAlert size={11} className="text-warn" aria-label="Exige administrador" />
                            </span>
                          )}
                        </span>
                      ) : null}
                    </td>
                    <td className="max-w-0 px-3 py-1.5">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate font-medium">{i.name}</span>
                        {needsAttention(i) && <ShieldAlert size={13} className="shrink-0 text-warn" aria-label="Merece atenção" />}
                      </div>
                      <div className="truncate text-[11px] text-faint">{i.publisher ?? i.command}</div>
                    </td>
                    <td className="px-3 py-1.5 whitespace-nowrap">
                      <StatusBadge item={i} />
                    </td>
                    <td className="px-3 py-1.5 text-[12px] whitespace-nowrap text-muted">{i.source_label}</td>
                    <td className="px-3 py-1.5">
                      <span className={`rounded px-1.5 py-0.5 text-[11px] whitespace-nowrap ${CATEGORY_STYLE[i.category]}`}>
                        {i.category_label}
                        {i.provisional && " · provisório"}
                      </span>
                    </td>
                    <td className="px-3 py-1.5 text-[12px] whitespace-nowrap text-muted">
                      {i.change.allowed ? RISK[i.risk] : <span className="inline-flex items-center gap-1"><Lock size={11} /> Não alterável</span>}
                    </td>
                    <td className="px-3 py-1.5 text-right text-[12px] whitespace-nowrap tabular-nums">
                      {i.running ? formatBytes(i.running.memory_bytes) : <span className="text-faint">não</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {data && rows.length === 0 && (
            <p className="px-4 py-10 text-center text-[13px] text-muted">Nenhum item corresponde ao filtro ou à busca.</p>
          )}
          {!data && !error && <p className="px-4 py-10 text-center text-[13px] text-muted">Lendo itens de inicialização…</p>}
          {data && (
            <p className="border-t border-line px-3 py-2 text-[11px] text-faint">
              {rows.length} de {data.summary.total} itens · "Em execução agora" soma a RAM das instâncias abertas no momento,
              que podem ter sido abertas de outra forma · Lido em {(data.duration_ms / 1000).toLocaleString("pt-BR")} s
            </p>
          )}
        </div>

        {selected && <StartupDetails i={selected} onClose={() => setSelectedId(null)} onChange={pickable(selected) && !busy ? () => void review([selected.id]) : undefined} />}
      </div>

      {pickedItems.length > 0 && (
        <div className="mx-8 mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent/50 bg-panel px-4 py-3 shadow-lg">
          <div className="text-[13px]">
            {toDisable > 0 && <span className="font-medium">{toDisable} para desativar</span>}
            {toDisable > 0 && toEnable > 0 && " · "}
            {toEnable > 0 && <span className="font-medium">{toEnable} para reativar</span>}
            <div className="text-[11px] text-faint">Nada muda antes da revisão e da confirmação final.</div>
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={() => setPicked(new Set())} className="rounded-md border border-line px-3 py-1.5 text-[13px] hover:border-fg/40">Desmarcar</button>
            <button type="button" disabled={busy} onClick={() => void review([...picked])} className="rounded-md border border-accent/60 bg-accent/20 px-3 py-1.5 text-[13px] font-medium hover:bg-accent/30 disabled:opacity-50">
              {busy ? "Preparando…" : "Revisar alterações"}
            </button>
          </div>
        </div>
      )}

      {flow && <PlanFlow plan={flow} title="Inicialização: revisão e confirmação" onClose={closeFlow} />}
    </div>
  );
}

function StatusBadge({ item }: { item: StartupItem }) {
  const on = isEnabled(item);
  return (
    <span className={`inline-flex items-center gap-1.5 text-[12px] ${on ? "text-ok" : "text-muted"}`}>
      <span className={`size-1.5 rounded-full ${on ? "bg-ok" : "bg-faint"}`} aria-hidden />
      {item.status.label}
    </span>
  );
}

function SortHeader({ label, k, sort, onSort, align }: {
  label: string;
  k: SortKey;
  sort: { key: SortKey; desc: boolean };
  onSort: (k: SortKey) => void;
  align?: "right";
}) {
  const active = sort.key === k;
  const Icon = sort.desc ? ArrowDown : ArrowUp;
  return (
    <th className="px-3 py-2 font-medium" aria-sort={active ? (sort.desc ? "descending" : "ascending") : "none"}>
      <button
        type="button"
        onClick={() => onSort(k)}
        className={`inline-flex items-center gap-1 hover:text-fg ${align === "right" ? "w-full justify-end" : ""} ${active ? "text-fg" : ""}`}
      >
        {label}
        {active && <Icon size={12} />}
      </button>
    </th>
  );
}

function StartupDetails({ i, onClose, onChange }: { i: StartupItem; onClose: () => void; onChange?: () => void }) {
  const run = i.running;
  const rows: [string, ReactNode][] = [
    ["Status", <>{i.status.label}{i.status.since && <> desde {formatDateTime(i.status.since)}</>}{i.status.source && <div className="text-faint">{i.status.source}</div>}</>],
    ["Comando", <span className="font-mono text-[11px]">{i.command}</span>],
    ["Arquivo", i.exe ? <>{i.exe}{!i.exe_exists && <span className="text-warn"> (não existe)</span>}</> : "Não identificado"],
    ["Origem", <>{i.source_label}<div className="text-faint">{i.origin}</div></>],
    ...(i.trigger ? ([["Quando executa", i.trigger]] as [string, ReactNode][]) : []),
    ["Fabricante", i.publisher ?? "Não identificado"],
    ["Assinatura", i.exe && i.exe_exists ? `${i.signature.status_text}${i.signature.signer ? ` — ${i.signature.signer}` : ""}` : "—"],
    ["Escopo", i.scope === "user" ? "Somente este usuário" : "Todos os usuários / computador"],
    ["Em execução agora", run
      ? `${run.instances} instância(s) · ${formatBytes(run.memory_bytes)} de RAM${run.cpu_percent !== null ? ` · ${formatPercent(run.cpu_percent)} da CPU` : ""}`
      : "Não"],
    ["Impacto na inicialização", <span className="text-muted">Não medido. {i.impact.reason}</span>],
  ];
  return (
    <aside aria-label={`Detalhes de ${i.name}`} className="w-96 shrink-0 overflow-y-auto rounded-lg border border-line bg-panel p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="font-display text-lg leading-snug font-semibold break-words selectable">{i.name}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[12px] text-muted">
            <span className={`rounded px-1.5 py-0.5 text-[11px] ${CATEGORY_STYLE[i.category]}`}>{i.category_label}</span>
            <span>Confiança {CONFIDENCE[i.confidence]}</span>
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label="Fechar detalhes" className="rounded p-1 text-muted hover:bg-panel-2 hover:text-fg">
          <X size={16} />
        </button>
      </div>

      <p className="mt-4 text-[13px] leading-relaxed">{i.recommendation}</p>

      <h3 className="mt-4 text-[12px] font-medium text-muted">Por que esta classificação</h3>
      <ul className="mt-1.5 space-y-1 text-[12px] leading-relaxed text-muted selectable">
        {i.evidence.map((e, n) => (
          <li key={n} className="flex gap-1.5">
            <span className="text-faint">•</span>
            <span>{e}</span>
          </li>
        ))}
      </ul>

      <dl className="mt-4 space-y-2 text-[12px]">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt className="text-faint">{label}</dt>
            <dd className="break-all selectable">{value}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-4 rounded-md border border-line bg-panel-2 px-3 py-2 text-[12px]">
        <div className="text-faint">
          Risco de desativar: <span className="text-fg">{RISK[i.risk]}</span>
        </div>
        <div className="mt-1 text-muted">{i.change.reason}</div>
        {i.change.reversal && <div className="mt-1 text-muted">{i.change.reversal}</div>}
        {onChange && (
          <button type="button" onClick={onChange} className="mt-2 rounded-md border border-accent/60 bg-accent/15 px-2.5 py-1 text-[12px] hover:bg-accent/25">
            {isEnabled(i) ? "Desativar…" : "Reativar…"}
          </button>
        )}
      </div>
    </aside>
  );
}
