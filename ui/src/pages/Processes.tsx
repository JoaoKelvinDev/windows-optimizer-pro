import { ArrowDown, ArrowUp, Info, Lock, Pause, Search, ShieldAlert, TriangleAlert, X } from "lucide-react";
import { ProcessActions } from "../components/ProcessActions";
import type { Navigate } from "../nav";
import { useMemo, useState, type ReactNode } from "react";
import { formatBytes, formatDuration, formatPercent } from "../lib/format";
import type { ProcessCategory, ProcessInfo } from "../lib/types";
import { PROCESSES_REFRESH_SECONDS, useProcesses } from "../lib/useProcesses";

const CATEGORY_ORDER: ProcessCategory[] = ["user_app", "third_party", "windows", "critical", "protected", "unknown"];

const CATEGORY_STYLE: Record<ProcessCategory, string> = {
  critical: "bg-accent/12 text-accent",
  protected: "bg-accent/12 text-accent",
  windows: "bg-panel-2 text-muted",
  user_app: "bg-ok/12 text-ok",
  third_party: "bg-panel-2 text-fg",
  unknown: "bg-warn/12 text-warn",
};

const CONFIDENCE = { high: "alta", medium: "média", low: "baixa" } as const;
const RISK = { protected: "Bloqueado (protegido)", high: "Alto", moderate: "Moderado", low: "Baixo" } as const;
const ATTENTION_FLAGS = ["unexpected_location", "signature_mismatch", "signature_problem"];

type SortKey = "name" | "pid" | "cpu" | "memory" | "category";
type Filter = "all" | "attention" | "high_usage" | ProcessCategory;

const keyOf = (p: ProcessInfo) => `${p.pid}:${p.create_time ?? ""}`;
const needsAttention = (p: ProcessInfo) => p.flags.some((f) => ATTENTION_FLAGS.includes(f));

function sortValue(p: ProcessInfo, k: SortKey): string | number | null {
  switch (k) {
    case "name": return p.name.toLowerCase();
    case "pid": return p.pid;
    case "cpu": return p.cpu_percent;
    case "memory": return p.memory_bytes;
    case "category": return CATEGORY_ORDER.indexOf(p.category);
  }
}

export function matchesSearch(p: ProcessInfo, q: string): boolean {
  if (!q) return true;
  const hay = [p.name, p.exe, p.description, p.company, p.related_app, String(p.pid), ...p.services.map((s) => `${s.name} ${s.display_name}`)];
  return hay.some((h) => h?.toLowerCase().includes(q));
}

export function Processes({ onNavigate }: { onNavigate?: Navigate } = {}) {
  const { data, error, paused } = useProcesses();
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "cpu", desc: true });
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [lastSelected, setLastSelected] = useState<ProcessInfo | null>(null);

  const rows = useMemo(() => {
    if (!data) return [];
    const q = query.trim().toLowerCase();
    const list = data.processes.filter((p) => {
      if (filter === "attention" && !needsAttention(p)) return false;
      if (filter === "high_usage" && !p.flags.includes("high_usage")) return false;
      if (filter !== "all" && filter !== "attention" && filter !== "high_usage" && p.category !== filter) return false;
      return matchesSearch(p, q);
    });
    const dir = sort.desc ? -1 : 1;
    return list.sort((a, b) => {
      const va = sortValue(a, sort.key);
      const vb = sortValue(b, sort.key);
      if (va === vb) return a.pid - b.pid;
      if (va === null) return 1; // sem valor sempre no fim
      if (vb === null) return -1;
      return (va < vb ? -1 : 1) * dir;
    });
  }, [data, filter, query, sort]);

  const live = data && selectedKey ? data.processes.find((p) => keyOf(p) === selectedKey) ?? null : null;
  const selected = live ?? (selectedKey ? lastSelected : null);
  if (live && live !== lastSelected) setLastSelected(live);

  const select = (p: ProcessInfo) => {
    setSelectedKey(keyOf(p));
    setLastSelected(p);
  };

  const toggleSort = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, desc: !s.desc } : { key, desc: key === "cpu" || key === "memory" }));

  const s = data?.summary;
  const filters: { id: Filter; label: string; count: number | undefined }[] = [
    { id: "all", label: "Todos", count: s?.total },
    ...CATEGORY_ORDER.map((c) => ({ id: c as Filter, label: s?.category_labels[c] ?? c, count: s?.by_category[c] })),
    { id: "high_usage", label: "Alto consumo", count: s?.high_usage },
    { id: "attention", label: "Merecem atenção", count: s?.attention },
  ];

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-end justify-between gap-4 px-8 pt-8 pb-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Processos</h1>
          <p className="mt-1 flex items-center gap-2 text-sm text-muted">
            {paused ? (
              <>
                <Pause size={14} /> Atualização pausada enquanto a janela está minimizada.
              </>
            ) : (
              <>
                <span className="inline-flex size-2 rounded-full bg-ok" aria-hidden />
                {data ? `Ao vivo · atualiza a cada ${PROCESSES_REFRESH_SECONDS} s` : "Lendo processos…"}
              </>
            )}
          </p>
        </div>
        <p className="flex items-center gap-1.5 text-[12px] text-faint">
          <Lock size={13} /> Nada é encerrado sem sua escolha: um processo por vez, com revisão e dupla confirmação.
        </p>
      </header>

      <div className="space-y-3 px-8 pb-3">
        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
            <span>
              <span className="font-medium text-bad">Não foi possível ler os processos.</span>{" "}
              <span className="text-muted">{error} Nova tentativa a cada {PROCESSES_REFRESH_SECONDS} s.</span>
            </span>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <label className="relative">
            <span className="sr-only">Buscar processo</span>
            <Search size={14} className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-faint" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Nome, caminho, fabricante, PID ou serviço"
              className="w-80 rounded-md border border-line bg-panel-2 py-1.5 pr-2 pl-8 text-[13px] text-fg placeholder:text-faint"
            />
          </label>
          <div role="group" aria-label="Filtrar por categoria" className="flex flex-wrap gap-1.5">
            {filters.map((f) => (
              <button
                key={f.id}
                type="button"
                aria-pressed={filter === f.id}
                onClick={() => setFilter(f.id)}
                className={`rounded-full border px-2.5 py-1 text-[12px] transition-colors ${
                  filter === f.id
                    ? "border-accent/60 bg-accent/10 text-fg"
                    : "border-line text-muted hover:text-fg"
                }`}
              >
                {f.label}
                {f.count !== undefined && <span className="ml-1.5 text-faint tabular-nums">{f.count}</span>}
              </button>
            ))}
          </div>
        </div>

        {data && (data.signatures_pending > 0 || data.details_denied > 0) && (
          <p className="flex items-center gap-1.5 text-[12px] text-faint">
            <Info size={13} />
            {data.signatures_pending > 0 && `Verificando assinatura digital de ${data.signatures_pending} arquivo(s) em segundo plano; classificações marcadas como provisórias podem mudar. `}
            {data.details_denied > 0 && `O Windows negou acesso aos detalhes de ${data.details_denied} processo(s) protegido(s), o que é normal sem privilégios de administrador.`}
          </p>
        )}
      </div>

      <div className="flex min-h-0 flex-1 gap-4 px-8 pb-6">
        <div className="min-w-0 flex-1 overflow-auto rounded-lg border border-line bg-panel">
          <table className="w-full border-collapse text-[13px]">
            <thead className="sticky top-0 z-10 bg-panel text-left text-[12px] text-muted">
              <tr className="border-b border-line">
                <SortHeader label="Processo" k="name" sort={sort} onSort={toggleSort} />
                <SortHeader label="PID" k="pid" sort={sort} onSort={toggleSort} align="right" />
                <SortHeader label="CPU" k="cpu" sort={sort} onSort={toggleSort} align="right" />
                <SortHeader label="Memória" k="memory" sort={sort} onSort={toggleSort} align="right" />
                <SortHeader label="Classificação" k="category" sort={sort} onSort={toggleSort} />
                <th className="px-3 py-2 font-medium">Assinatura</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const k = keyOf(p);
                const active = k === selectedKey;
                return (
                  <tr
                    key={k}
                    onClick={() => select(p)}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), select(p))}
                    tabIndex={0}
                    aria-selected={active}
                    className={`cursor-default border-b border-line/60 ${active ? "bg-accent/10" : "hover:bg-panel-2"}`}
                  >
                    <td className="max-w-0 px-3 py-1.5">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate font-medium">{p.name}</span>
                        {p.flags.includes("high_usage") && <span title="Consumo elevado" className="size-1.5 shrink-0 rounded-full bg-warn" />}
                        {needsAttention(p) && <ShieldAlert size={13} className="shrink-0 text-warn" aria-label="Merece atenção" />}
                      </div>
                      <div className="truncate text-[11px] text-faint">{p.related_app ?? p.description ?? p.company ?? " "}</div>
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono text-[12px] text-muted tabular-nums">{p.pid}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {p.cpu_percent === null ? <Dash title="Ainda medindo ou sem acesso" /> : formatPercent(p.cpu_percent)}
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {p.memory_bytes === null ? <Dash title="O Windows negou acesso a este dado" /> : formatBytes(p.memory_bytes)}
                    </td>
                    <td className="px-3 py-1.5">
                      <CategoryBadge p={p} />
                    </td>
                    <td className="max-w-40 truncate px-3 py-1.5 text-[12px] text-muted">
                      {p.exe ? p.signature.status_text : <Dash title="Sem caminho do arquivo" />}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {data && rows.length === 0 && (
            <p className="px-4 py-10 text-center text-[13px] text-muted">Nenhum processo corresponde ao filtro ou à busca.</p>
          )}
          {!data && !error && <p className="px-4 py-10 text-center text-[13px] text-muted">Lendo processos…</p>}
          {data && (
            <p className="border-t border-line px-3 py-2 text-[11px] text-faint">
              {rows.length} de {data.summary.total} processos · {data.cpu_note} {data.memory_note}
            </p>
          )}
        </div>

        {selected && (
          <ProcessDetails p={selected} ended={!live && !!data} onClose={() => setSelectedKey(null)} onNavigate={onNavigate} />
        )}
      </div>
    </div>
  );
}

function Dash({ title }: { title: string }) {
  return (
    <span className="text-faint" title={title}>
      —
    </span>
  );
}

function CategoryBadge({ p }: { p: ProcessInfo }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] whitespace-nowrap ${CATEGORY_STYLE[p.category]}`}>
      {p.category_label}
      {p.provisional && <span title="Assinatura digital ainda em verificação">· provisório</span>}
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
    <th
      className="px-3 py-2 font-medium"
      aria-sort={active ? (sort.desc ? "descending" : "ascending") : "none"}
    >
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

function ProcessDetails({ p, ended, onClose, onNavigate }: { p: ProcessInfo; ended: boolean; onClose: () => void; onNavigate?: Navigate }) {
  const rows: [string, ReactNode][] = [
    ["Caminho", p.exe ?? "Não disponível (acesso negado pelo Windows)"],
    ["Descrição", p.description ?? "—"],
    ["Fabricante", p.company ?? "Não informado no arquivo"],
    ["Assinatura", p.exe ? `${p.signature.status_text}${p.signature.kind ? ` (${p.signature.kind})` : ""}` : "—"],
    ["Assinante", p.signature.signer ?? "—"],
    ["PID / processo pai", `${p.pid} / ${p.ppid ?? "—"}`],
    ["CPU", p.cpu_percent === null ? "—" : formatPercent(p.cpu_percent)],
    ["Memória", p.memory_bytes === null ? "—" : formatBytes(p.memory_bytes)],
    ["Threads", p.threads ?? "—"],
    ["Em execução há", p.running_seconds === null ? "—" : formatDuration(p.running_seconds)],
    ["Usuário", p.owner ?? "Não disponível"],
    ["Janela aberta", p.has_window ? "Sim" : "Não"],
  ];
  return (
    <aside aria-label={`Detalhes de ${p.name}`} className="w-96 shrink-0 overflow-y-auto rounded-lg border border-line bg-panel p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="truncate font-display text-lg font-semibold selectable">{p.name}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[12px] text-muted">
            <CategoryBadge p={p} />
            <span>Confiança {CONFIDENCE[p.confidence]}</span>
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label="Fechar detalhes" className="rounded p-1 text-muted hover:bg-panel-2 hover:text-fg">
          <X size={16} />
        </button>
      </div>

      {ended && (
        <p role="status" className="mt-3 rounded-md border border-line bg-panel-2 px-3 py-2 text-[12px] text-muted">
          Este processo não aparece mais na lista: ele foi encerrado. Os dados abaixo são da última leitura.
        </p>
      )}

      <p className="mt-4 text-[13px] leading-relaxed">{p.recommendation}</p>

      <h3 className="mt-4 text-[12px] font-medium text-muted">Por que esta classificação</h3>
      <ul className="mt-1.5 space-y-1 text-[12px] leading-relaxed text-muted selectable">
        {p.evidence.map((e, i) => (
          <li key={i} className="flex gap-1.5">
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
        {p.services.length > 0 && (
          <div>
            <dt className="text-faint">Serviços hospedados ({p.services.length})</dt>
            <dd className="selectable">
              <ul className="mt-0.5 space-y-0.5">
                {p.services.map((s) => (
                  <li key={s.name}>
                    {s.display_name} <span className="text-faint">({s.name})</span>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        )}
      </dl>

      <div className="mt-4 rounded-md border border-line bg-panel-2 px-3 py-2 text-[12px]">
        <div className="text-faint">Risco de encerrar: <span className="text-fg">{RISK[p.risk]}</span></div>
      </div>
      <ProcessActions key={`${p.pid}:${p.create_time}`} p={p} ended={ended} onNavigate={onNavigate} />
    </aside>
  );
}
