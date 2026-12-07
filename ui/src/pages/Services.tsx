import { ArrowDown, ArrowUp, Info, Lock, RefreshCw, Search, ShieldAlert, TriangleAlert, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ServiceActions } from "../components/ServiceActions";
import { formatBytes, formatPercent } from "../lib/format";
import { call } from "../lib/rpc";
import type { RecentOperation, ServiceClass, ServiceInfo } from "../lib/types";
import { useServices } from "../lib/useServices";

const CLASS_ORDER: ServiceClass[] = ["essential", "important", "optional", "third_party", "unknown"];

const CLASS_STYLE: Record<ServiceClass, string> = {
  essential: "bg-accent/12 text-accent",
  important: "bg-accent/12 text-accent",
  optional: "bg-panel-2 text-fg",
  third_party: "bg-panel-2 text-muted",
  unknown: "bg-warn/12 text-warn",
};

const CHANGE_LABEL = {
  blocked: "Não modificar",
  not_recommended: "Não recomendado modificar",
  evaluate: "Pode ser avaliado",
  investigate: "Investigar antes",
} as const;

const CONFIDENCE = { high: "alta", medium: "média", low: "baixa" } as const;
const ATTENTION = ["unexpected_location", "signature_problem", "missing_file"];

type SortKey = "name" | "state" | "start" | "class" | "memory";
type ClassFilter = "all" | ServiceClass;
type StateFilter = "any" | "running" | "stopped" | "auto" | "manual" | "disabled" | "third_running" | "attention";

const needsAttention = (s: ServiceInfo) => s.flags.some((f) => ATTENTION.includes(f));
const START_ORDER = ["auto", "auto_delayed", "manual", "disabled"];

export function matchesService(s: ServiceInfo, q: string): boolean {
  if (!q) return true;
  return [s.name, s.display_name, s.description, s.file, s.publisher].some((h) => h?.toLowerCase().includes(q));
}

function passesState(s: ServiceInfo, f: StateFilter): boolean {
  switch (f) {
    case "any": return true;
    case "running": return s.state === "running";
    case "stopped": return s.state === "stopped";
    case "auto": return s.start_type === "auto" || s.start_type === "auto_delayed";
    case "manual": return s.start_type === "manual";
    case "disabled": return s.start_type === "disabled";
    case "third_running": return s.class === "third_party" && s.state === "running";
    case "attention": return needsAttention(s);
  }
}

function sortValue(s: ServiceInfo, k: SortKey): string | number | null {
  switch (k) {
    case "name": return s.display_name.toLowerCase();
    case "state": return s.state === "running" ? 0 : 1;
    case "start": return s.start_type ? START_ORDER.indexOf(s.start_type) : null;
    case "class": return CLASS_ORDER.indexOf(s.class);
    case "memory": return s.running?.memory_bytes ?? null;
  }
}

export function Services() {
  const { data, error, loading, refresh } = useServices();
  const [classFilter, setClassFilter] = useState<ClassFilter>("all");
  const [stateFilter, setStateFilter] = useState<StateFilter>("any");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "name", desc: false });
  const [selected, setSelected] = useState<string | null>(null);
  const [recent, setRecent] = useState<RecentOperation[]>([]);

  const loadRecent = useCallback(() => {
    call<{ operations: RecentOperation[] }>("operation.recent", { type_prefix: "service." })
      .then((r) => setRecent(r.operations))
      .catch(() => setRecent([]));
  }, []);
  useEffect(loadRecent, [loadRecent]);
  const changed = () => {
    refresh();
    loadRecent();
  };

  const byName = useMemo(() => new Map((data?.items ?? []).map((s) => [s.name.toLowerCase(), s])), [data]);
  const rows = useMemo(() => {
    if (!data) return [];
    const q = query.trim().toLowerCase();
    const dir = sort.desc ? -1 : 1;
    return data.items
      .filter((s) => (classFilter === "all" || s.class === classFilter) && passesState(s, stateFilter) && matchesService(s, q))
      .sort((a, b) => {
        const va = sortValue(a, sort.key);
        const vb = sortValue(b, sort.key);
        if (va === vb) return a.display_name.localeCompare(b.display_name, "pt-BR");
        if (va === null) return 1;
        if (vb === null) return -1;
        return (va < vb ? -1 : 1) * dir;
      });
  }, [data, classFilter, stateFilter, query, sort]);

  const current = selected ? byName.get(selected.toLowerCase()) ?? null : null;
  const all = data?.items ?? [];
  const classChips: { id: ClassFilter; label: string; n?: number }[] = [
    { id: "all", label: "Todas as classes", n: data?.summary.total },
    ...CLASS_ORDER.map((c) => ({ id: c as ClassFilter, label: data?.summary.class_labels[c] ?? c, n: data?.summary.by_class[c] })),
  ];
  const stateChips: { id: StateFilter; label: string }[] = [
    { id: "any", label: "Qualquer estado" },
    { id: "running", label: "Em execução" },
    { id: "stopped", label: "Parados" },
    { id: "auto", label: "Automáticos" },
    { id: "manual", label: "Manuais" },
    { id: "disabled", label: "Desativados" },
    { id: "third_running", label: "De terceiros em execução" },
    { id: "attention", label: "Merecem atenção" },
  ];

  const toggleSort = (key: SortKey) =>
    setSort((cur) => (cur.key === key ? { key, desc: !cur.desc } : { key, desc: key === "memory" }));

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-end justify-between gap-4 px-8 pt-8 pb-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Serviços do Windows</h1>
          <p className="mt-1 text-sm text-muted">
            {data ? `${data.summary.total} serviços: ${data.summary.running} em execução e ${data.summary.stopped} parados.` : "Lendo serviços…"}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <p className="flex items-center gap-1.5 text-[12px] text-faint">
            <Lock size={13} /> Nada muda sem sua escolha: alterações são feitas um serviço por vez, com revisão, dupla confirmação e permissão de administrador (UAC).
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

      <div className="space-y-2.5 px-8 pb-3">
        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
            <span className="text-muted">{error}</span>
          </div>
        )}
        <label className="relative block w-fit">
          <span className="sr-only">Buscar serviço</span>
          <Search size={14} className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-faint" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Nome, descrição, arquivo ou fabricante"
            className="w-80 rounded-md border border-line bg-panel-2 py-1.5 pr-2 pl-8 text-[13px] text-fg placeholder:text-faint"
          />
        </label>
        <ChipGroup label="Filtrar por classe" chips={classChips} value={classFilter} onChange={setClassFilter} />
        <ChipGroup
          label="Filtrar por estado e inicialização"
          chips={stateChips.map((c) => ({ ...c, n: data ? all.filter((s) => passesState(s, c.id)).length : undefined }))}
          value={stateFilter}
          onChange={setStateFilter}
        />
        {data && (
          <p className="flex flex-wrap items-center gap-x-1.5 text-[12px] text-faint">
            <Info size={13} />
            {data.signatures_pending > 0 && <span>Verificando assinaturas digitais em segundo plano…</span>}
            {data.denied.length > 0 && (
              <span>O Windows negou acesso à configuração de {data.denied.length} serviço(s) protegido(s).</span>
            )}
            <span>Drivers de kernel não aparecem nesta lista.</span>
          </p>
        )}
      </div>

      <div className="flex min-h-0 flex-1 gap-4 px-8 pb-6">
        <div className="min-w-0 flex-1 overflow-auto rounded-lg border border-line bg-panel">
          <table className="w-full border-collapse text-[13px]">
            <thead className="sticky top-0 z-10 bg-panel text-left text-[12px] text-muted">
              <tr className="border-b border-line">
                <SortHeader label="Serviço" k="name" sort={sort} onSort={toggleSort} />
                <SortHeader label="Estado" k="state" sort={sort} onSort={toggleSort} />
                <SortHeader label="Inicialização" k="start" sort={sort} onSort={toggleSort} />
                <SortHeader label="Classe" k="class" sort={sort} onSort={toggleSort} />
                <th className="px-3 py-2 font-medium">Fabricante</th>
                <SortHeader label="Memória do processo" k="memory" sort={sort} onSort={toggleSort} align="right" />
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => {
                const active = current?.name === s.name;
                const select = () => setSelected(s.name);
                return (
                  <tr
                    key={s.name}
                    onClick={select}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), select())}
                    tabIndex={0}
                    aria-selected={active}
                    className={`cursor-default border-b border-line/60 ${active ? "bg-accent/10" : "hover:bg-panel-2"}`}
                  >
                    <td className="max-w-0 px-3 py-1.5">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate font-medium">{s.display_name}</span>
                        {needsAttention(s) && <ShieldAlert size={13} className="shrink-0 text-warn" aria-label="Merece atenção" />}
                      </div>
                      <div className="truncate font-mono text-[11px] text-faint">{s.name}</div>
                    </td>
                    <td className="px-3 py-1.5 whitespace-nowrap">
                      <span className={`inline-flex items-center gap-1.5 text-[12px] ${s.state === "running" ? "text-ok" : "text-muted"}`}>
                        <span className={`size-1.5 rounded-full ${s.state === "running" ? "bg-ok" : "bg-faint"}`} aria-hidden />
                        {s.state_label}
                      </span>
                    </td>
                    <td className="max-w-44 truncate px-3 py-1.5 text-[12px] text-muted" title={s.start_label}>
                      {s.start_label}
                    </td>
                    <td className="px-3 py-1.5">
                      <span className={`rounded px-1.5 py-0.5 text-[11px] whitespace-nowrap ${CLASS_STYLE[s.class]}`}>
                        {s.class_label}
                        {s.provisional && " · provisório"}
                      </span>
                    </td>
                    <td className="max-w-40 truncate px-3 py-1.5 text-[12px] text-muted">{s.publisher ?? "—"}</td>
                    <td className="px-3 py-1.5 text-right text-[12px] whitespace-nowrap tabular-nums">
                      {s.running?.memory_bytes != null ? formatBytes(s.running.memory_bytes) : <span className="text-faint">—</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {data && rows.length === 0 && (
            <p className="px-4 py-10 text-center text-[13px] text-muted">Nenhum serviço corresponde aos filtros ou à busca.</p>
          )}
          {!data && !error && <p className="px-4 py-10 text-center text-[13px] text-muted">Lendo serviços…</p>}
          {data && (
            <p className="border-t border-line px-3 py-2 text-[11px] text-faint">
              {rows.length} de {data.summary.total} serviços · {data.memory_note} · Lido em{" "}
              {(data.duration_ms / 1000).toLocaleString("pt-BR")} s
            </p>
          )}
        </div>

        {current && (
          <ServiceDetails
            s={current}
            byName={byName}
            onSelect={setSelected}
            onClose={() => setSelected(null)}
            actions={
              <ServiceActions
                key={current.name}
                s={current}
                recent={recent.find((r) => String(r.target.name).toLowerCase() === current.name.toLowerCase()) ?? null}
                onChanged={changed}
              />
            }
          />
        )}
      </div>
    </div>
  );
}

function ChipGroup<T extends string>({ label, chips, value, onChange }: {
  label: string;
  chips: { id: T; label: string; n?: number }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1.5">
      {chips.map((c) => (
        <button
          key={c.id}
          type="button"
          aria-pressed={value === c.id}
          onClick={() => onChange(c.id)}
          className={`rounded-full border px-2.5 py-1 text-[12px] transition-colors ${
            value === c.id ? "border-accent/60 bg-accent/10 text-fg" : "border-line text-muted hover:text-fg"
          }`}
        >
          {c.label}
          {c.n !== undefined && <span className="ml-1.5 text-faint tabular-nums">{c.n}</span>}
        </button>
      ))}
    </div>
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

function ServiceLink({ name, byName, onSelect }: { name: string; byName: Map<string, ServiceInfo>; onSelect: (n: string) => void }) {
  const target = byName.get(name.toLowerCase());
  if (!target) return <span className="text-faint">{name} (não instalado)</span>;
  return (
    <button type="button" onClick={() => onSelect(target.name)} className="text-left text-accent hover:underline">
      {target.display_name}
      <span className={`ml-1 ${target.state === "running" ? "text-ok" : "text-faint"}`}>· {target.state_label}</span>
    </button>
  );
}

function ServiceDetails({ s, byName, onSelect, onClose, actions }: {
  s: ServiceInfo;
  actions?: ReactNode;
  byName: Map<string, ServiceInfo>;
  onSelect: (n: string) => void;
  onClose: () => void;
}) {
  const run = s.running;
  const rows: [string, ReactNode][] = [
    ["Nome do serviço", <span className="font-mono">{s.name}</span>],
    ["Estado", s.state_label],
    ["Tipo de inicialização", s.start_label],
    ["Conta de execução", s.account ?? "Não disponível"],
    ["Executável", s.binpath ?? "Não disponível"],
    ...(s.service_dll ? ([["DLL do serviço", s.service_dll]] as [string, ReactNode][]) : []),
    ...(s.file && !s.file_exists ? ([["Arquivo", <span className="text-warn">{s.file} (não existe)</span>]] as [string, ReactNode][]) : []),
    ["Fabricante", s.publisher ?? "Não identificado"],
    ["Assinatura", s.file && s.file_exists ? `${s.signature.status_text}${s.signature.signer ? ` — ${s.signature.signer}` : ""}` : "—"],
    ["Processo", run
      ? `PID ${run.pid}${run.memory_bytes != null ? ` · ${formatBytes(run.memory_bytes)} de RAM` : ""}${run.cpu_percent != null ? ` · ${formatPercent(run.cpu_percent)} da CPU` : ""}${run.shared_with ? ` · dividido com mais ${run.shared_with} serviço(s)` : ""}`
      : "Não está em execução"],
  ];
  return (
    <aside aria-label={`Detalhes de ${s.display_name}`} className="w-[26rem] shrink-0 overflow-y-auto rounded-lg border border-line bg-panel p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="font-display text-lg leading-snug font-semibold break-words selectable">{s.display_name}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[12px] text-muted">
            <span className={`rounded px-1.5 py-0.5 text-[11px] ${CLASS_STYLE[s.class]}`}>{s.class_label}</span>
            <span>Confiança {CONFIDENCE[s.confidence]}</span>
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label="Fechar detalhes" className="rounded p-1 text-muted hover:bg-panel-2 hover:text-fg">
          <X size={16} />
        </button>
      </div>

      {s.description && <p className="mt-3 text-[12px] leading-relaxed text-muted selectable">{s.description}</p>}
      <p className="mt-3 text-[13px] leading-relaxed">{s.recommendation}</p>

      <h3 className="mt-4 text-[12px] font-medium text-muted">Justificativa da classificação</h3>
      <ul className="mt-1.5 space-y-1 text-[12px] leading-relaxed text-muted selectable">
        {s.evidence.map((e, n) => (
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

      <h3 className="mt-4 text-[12px] font-medium text-muted">Depende de ({s.dependencies.length})</h3>
      {s.dependencies.length === 0 ? (
        <p className="mt-1 text-[12px] text-faint">Nenhuma dependência.</p>
      ) : (
        <ul className="mt-1 space-y-0.5 text-[12px]">
          {s.dependencies.map((d) => (
            <li key={`${d.kind}:${d.name}`}>
              {d.kind === "group" ? <span className="text-muted">Grupo de serviços “{d.name}”</span> : <ServiceLink name={d.name} byName={byName} onSelect={onSelect} />}
            </li>
          ))}
        </ul>
      )}

      <h3 className="mt-3 text-[12px] font-medium text-muted">Serviços que dependem dele ({s.dependents.length})</h3>
      {s.dependents.length === 0 ? (
        <p className="mt-1 text-[12px] text-faint">Nenhum.</p>
      ) : (
        <ul className="mt-1 space-y-0.5 text-[12px]">
          {s.dependents.map((d) => (
            <li key={d}>
              <ServiceLink name={d} byName={byName} onSelect={onSelect} />
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4 rounded-md border border-line bg-panel-2 px-3 py-2 text-[12px]">
        <div className="text-faint">
          Alteração: <span className="text-fg">{CHANGE_LABEL[s.change.level]}</span>
        </div>
        <div className="mt-1 text-muted">{s.change.reason}</div>
        {s.change.level !== "blocked" && <div className="mt-1 text-faint">{s.change.restore}</div>}
      </div>
      {actions}
    </aside>
  );
}
