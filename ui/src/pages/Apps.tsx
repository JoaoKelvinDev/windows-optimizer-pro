import { ArrowDown, ArrowUp, ExternalLink, Info, Lock, RefreshCw, Search, TriangleAlert, X } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { formatBytes, formatDate } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { AppCategory, InstalledApp } from "../lib/types";
import { useApps } from "../lib/useApps";

const CATEGORY_ORDER: AppCategory[] = ["third_party", "microsoft", "windows", "runtime", "driver"];

const CATEGORY_STYLE: Record<AppCategory, string> = {
  third_party: "bg-panel-2 text-fg",
  microsoft: "bg-accent/12 text-accent",
  windows: "bg-accent/12 text-accent",
  runtime: "bg-warn/12 text-warn",
  driver: "bg-warn/12 text-warn",
};

type SortKey = "name" | "date" | "size" | "category";
type Filter = "all" | "third_party" | "ms_windows" | "runtime" | "driver" | "services" | "startup" | "large";

export function matchesApp(a: InstalledApp, q: string): boolean {
  if (!q) return true;
  return [a.name, a.publisher, a.version, a.location, ...a.services.map((s) => s.display_name)].some((h) =>
    h?.toLowerCase().includes(q),
  );
}

function sortValue(a: InstalledApp, k: SortKey): string | number | null {
  switch (k) {
    case "name": return a.name.toLowerCase();
    case "date": return a.install_date;
    case "size": return a.size.status === "ok" ? a.size.bytes : null;
    case "category": return CATEGORY_ORDER.indexOf(a.category);
  }
}

export async function openWindowsAppsSettings(): Promise<string | null> {
  try {
    await call("apps.open_settings");
    return null;
  } catch (e) {
    return e instanceof EngineError ? e.message : "Não foi possível abrir as Configurações.";
  }
}

export function Apps() {
  const { data, error, loading, refresh } = useApps();
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "name", desc: false });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  const large = data?.large_threshold_bytes ?? 1024 ** 3;
  const rows = useMemo(() => {
    if (!data) return [];
    const q = query.trim().toLowerCase();
    const list = data.apps.filter((a) => {
      switch (filter) {
        case "third_party": if (a.category !== "third_party") return false; break;
        case "ms_windows": if (a.category !== "microsoft" && a.category !== "windows") return false; break;
        case "runtime": if (a.category !== "runtime") return false; break;
        case "driver": if (a.category !== "driver") return false; break;
        case "services": if (a.services.length === 0) return false; break;
        case "startup": if (!a.startup.some((st) => st.enabled)) return false; break;
        case "large": if (!(a.size.status === "ok" && (a.size.bytes ?? 0) >= large)) return false; break;
      }
      return matchesApp(a, q);
    });
    const dir = sort.desc ? -1 : 1;
    return list.sort((x, y) => {
      const vx = sortValue(x, sort.key);
      const vy = sortValue(y, sort.key);
      if (vx === vy) return x.name.localeCompare(y.name, "pt-BR");
      if (vx === null) return 1; // sem valor sempre no fim
      if (vy === null) return -1;
      return (vx < vy ? -1 : 1) * dir;
    });
  }, [data, filter, query, sort, large]);

  const selected = data?.apps.find((a) => a.id === selectedId) ?? null;
  const s = data?.summary;
  const filters: { id: Filter; label: string; count: number | undefined }[] = [
    { id: "all", label: "Todos", count: s?.total },
    { id: "third_party", label: "Terceiros", count: s?.by_category.third_party },
    { id: "ms_windows", label: "Microsoft e Windows", count: s ? s.by_category.microsoft + s.by_category.windows : undefined },
    { id: "runtime", label: "Runtimes e bibliotecas", count: s?.by_category.runtime },
    { id: "driver", label: "Drivers", count: s?.by_category.driver },
    { id: "services", label: "Com serviços", count: s?.with_services },
    { id: "startup", label: "Com inicialização automática", count: s?.with_startup },
    { id: "large", label: `Maiores (≥ ${formatBytes(large)})`, count: s?.large },
  ];

  const toggleSort = (key: SortKey) =>
    setSort((cur) => (cur.key === key ? { key, desc: !cur.desc } : { key, desc: key === "size" || key === "date" }));

  const openSettings = async () => setSettingsError(await openWindowsAppsSettings());

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-end justify-between gap-4 px-8 pt-8 pb-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Aplicativos instalados</h1>
          <p className="mt-1 flex items-center gap-1.5 text-sm text-muted">
            <Lock size={13} /> Somente leitura: nada é desinstalado nesta tela.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void openSettings()}
            className="inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1.5 text-[13px] text-muted hover:bg-panel-2 hover:text-fg"
          >
            <ExternalLink size={14} /> Abrir Configurações › Aplicativos
          </button>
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
        {(error || settingsError) && (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
            <span className="text-muted">{error ?? settingsError}</span>
          </div>
        )}
        {data && (data.appx_error || data.services_error || data.startup_error) && (
          <p className="flex items-center gap-1.5 text-[12px] text-warn">
            <TriangleAlert size={13} /> {[data.appx_error, data.services_error, data.startup_error].filter(Boolean).join(" ")}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <label className="relative">
            <span className="sr-only">Buscar aplicativo</span>
            <Search size={14} className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-faint" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Nome, fabricante, versão, pasta ou serviço"
              className="w-80 rounded-md border border-line bg-panel-2 py-1.5 pr-2 pl-8 text-[13px] text-fg placeholder:text-faint"
            />
          </label>
          <div role="group" aria-label="Filtrar aplicativos" className="flex flex-wrap gap-1.5">
            {filters.map((f) => (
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
                {f.count !== undefined && <span className="ml-1.5 text-faint tabular-nums">{f.count}</span>}
              </button>
            ))}
          </div>
        </div>

        {data && (
          <p className="flex flex-wrap items-center gap-x-1.5 text-[12px] text-faint">
            <Info size={13} />
            {data.sizes_pending > 0 && <span>Calculando o tamanho de {data.sizes_pending} pasta(s) em segundo plano…</span>}
            {data.hidden_system_packages > 0 && (
              <span>
                {data.hidden_system_packages} pacote(s) internos do Windows não aparecem na lista; o próprio Windows também os
                esconde em Configurações.
              </span>
            )}
          </p>
        )}
      </div>

      <div className="flex min-h-0 flex-1 gap-4 px-8 pb-6">
        <div className="min-w-0 flex-1 overflow-auto rounded-lg border border-line bg-panel">
          <table className="w-full border-collapse text-[13px]">
            <thead className="sticky top-0 z-10 bg-panel text-left text-[12px] text-muted">
              <tr className="border-b border-line">
                <SortHeader label="Aplicativo" k="name" sort={sort} onSort={toggleSort} />
                <th className="px-3 py-2 font-medium">Versão</th>
                <SortHeader label="Instalado em" k="date" sort={sort} onSort={toggleSort} />
                <SortHeader label="Tamanho" k="size" sort={sort} onSort={toggleSort} align="right" />
                <SortHeader label="Classificação" k="category" sort={sort} onSort={toggleSort} />
                <th className="px-3 py-2 font-medium">Desinstalação</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => {
                const active = a.id === selectedId;
                const select = () => setSelectedId(a.id);
                return (
                  <tr
                    key={a.id}
                    onClick={select}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), select())}
                    tabIndex={0}
                    aria-selected={active}
                    className={`cursor-default border-b border-line/60 ${active ? "bg-accent/10" : "hover:bg-panel-2"}`}
                  >
                    <td className="max-w-0 px-3 py-1.5">
                      <div className="truncate font-medium">{a.name}</div>
                      <div className="truncate text-[11px] text-faint">{a.publisher ?? "Fabricante não registrado"}</div>
                    </td>
                    <td className="max-w-28 truncate px-3 py-1.5 text-[12px] text-muted">{a.version ?? "—"}</td>
                    <td className="px-3 py-1.5 text-[12px] whitespace-nowrap text-muted tabular-nums">
                      {a.install_date ? formatDate(a.install_date) : "—"}
                    </td>
                    <td className="px-3 py-1.5 text-right whitespace-nowrap tabular-nums">
                      <SizeCell size={a.size} />
                    </td>
                    <td className="px-3 py-1.5">
                      <span className={`rounded px-1.5 py-0.5 text-[11px] whitespace-nowrap ${CATEGORY_STYLE[a.category]}`}>
                        {a.category_label}
                      </span>
                    </td>
                    <td className="max-w-44 truncate px-3 py-1.5 text-[12px] text-muted">{a.uninstall.label}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {data && rows.length === 0 && (
            <p className="px-4 py-10 text-center text-[13px] text-muted">Nenhum aplicativo corresponde ao filtro ou à busca.</p>
          )}
          {!data && !error && <p className="px-4 py-10 text-center text-[13px] text-muted">Lendo aplicativos instalados…</p>}
          {data && s && (
            <p className="border-t border-line px-3 py-2 text-[11px] text-faint">
              {rows.length} de {s.total} aplicativos · Tamanho conhecido: {formatBytes(s.known_size_bytes)} em{" "}
              {s.known_size_count} aplicativo(s) · Lido em {(data.duration_ms / 1000).toLocaleString("pt-BR")} s
            </p>
          )}
        </div>

        {selected && <AppDetails a={selected} onClose={() => setSelectedId(null)} onOpenSettings={() => void openSettings()} />}
      </div>
    </div>
  );
}

function SizeCell({ size }: { size: InstalledApp["size"] }) {
  if (size.status === "ok" && size.bytes !== null) return <span title={size.source ?? undefined}>{formatBytes(size.bytes)}</span>;
  if (size.status === "pending") return <span className="text-[12px] text-faint">calculando…</span>;
  return (
    <span className="text-faint" title={size.reason ?? undefined}>
      —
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

function sizeText(size: InstalledApp["size"]): ReactNode {
  if (size.status === "pending") return "Calculando…";
  if (size.status === "unavailable" || size.bytes === null) return `Não calculável. ${size.reason ?? ""}`;
  const files = size.files !== null ? ` · ${size.files.toLocaleString("pt-BR")} arquivos` : "";
  return (
    <>
      {formatBytes(size.bytes)}
      <span className="text-faint">{files}</span>
      <div className="text-faint">{size.source}</div>
      {size.reason && <div className="text-faint">{size.reason}</div>}
    </>
  );
}

function AppDetails({ a, onClose, onOpenSettings }: { a: InstalledApp; onClose: () => void; onOpenSettings: () => void }) {
  const rows: [string, ReactNode][] = [
    ["Tipo", a.type],
    ["Fabricante", a.publisher ?? "Não registrado"],
    ["Versão", a.version ?? "—"],
    ["Instalado em", a.install_date ? <>{formatDate(a.install_date)} <span className="text-faint">({a.install_date_source})</span></> : "Não informado"],
    ["Pasta de instalação", a.location ? <>{a.location} <span className="text-faint">({a.location_source})</span></> : "Não informada pelo instalador"],
    ["Tamanho", sizeText(a.size)],
    ["Arquitetura", a.architecture ?? "—"],
    ["Instalado para", a.scope === "machine" ? "Todos os usuários" : "Somente este usuário"],
  ];
  return (
    <aside aria-label={`Detalhes de ${a.name}`} className="w-96 shrink-0 overflow-y-auto rounded-lg border border-line bg-panel p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="font-display text-lg leading-snug font-semibold break-words selectable">{a.name}</h2>
          <span className={`mt-1 inline-block rounded px-1.5 py-0.5 text-[11px] ${CATEGORY_STYLE[a.category]}`}>{a.category_label}</span>
        </div>
        <button type="button" onClick={onClose} aria-label="Fechar detalhes" className="rounded p-1 text-muted hover:bg-panel-2 hover:text-fg">
          <X size={16} />
        </button>
      </div>

      <p className="mt-4 text-[13px] leading-relaxed">{a.recommendation}</p>
      {a.removal_note && <p className="mt-1 text-[12px] text-faint">{a.removal_note}</p>}

      <h3 className="mt-4 text-[12px] font-medium text-muted">Por que esta classificação</h3>
      <ul className="mt-1.5 space-y-1 text-[12px] leading-relaxed text-muted selectable">
        {a.evidence.map((e, i) => (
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
        {a.startup.length > 0 && (
          <div>
            <dt className="text-faint">Inicia com o Windows ({a.startup.length})</dt>
            <dd className="selectable">
              <ul className="mt-0.5 space-y-0.5">
                {a.startup.map((st) => (
                  <li key={`${st.source_label}:${st.name}`}>
                    {st.name} <span className={st.enabled ? "text-ok" : "text-faint"}>· {st.status_label}</span>{" "}
                    <span className="text-faint">({st.source_label})</span>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        )}
        {a.services.length > 0 && (
          <div>
            <dt className="text-faint">Serviços associados ({a.services.length})</dt>
            <dd className="selectable">
              <ul className="mt-0.5 space-y-0.5">
                {a.services.map((sv) => (
                  <li key={sv.name}>
                    {sv.display_name} <span className="text-faint">({sv.name})</span>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        )}
      </dl>

      <div className="mt-4 rounded-md border border-line bg-panel-2 px-3 py-2 text-[12px]">
        <div className="text-faint">
          Forma oficial de desinstalar: <span className="text-fg">{a.uninstall.label}</span>
        </div>
        {a.uninstall.command && <div className="mt-1 font-mono text-[11px] break-all text-muted selectable">{a.uninstall.command}</div>}
        {a.uninstall.kind !== "none" && (
          <>
            <p className="mt-2 text-muted">
              A desinstalação pelo próprio aplicativo chega na Fase 4, com dupla confirmação. Por enquanto, use a tela
              oficial do Windows:
            </p>
            <button
              type="button"
              onClick={onOpenSettings}
              className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 text-fg hover:border-accent/60"
            >
              <ExternalLink size={13} /> Abrir Configurações › Aplicativos
            </button>
          </>
        )}
      </div>
    </aside>
  );
}
