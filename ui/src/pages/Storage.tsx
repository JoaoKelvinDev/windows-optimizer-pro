import { ChevronRight, ExternalLink, FolderOpen, HardDrive, Info, Lock, Play, Square, TrendingUp, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { formatBytes, formatDate, formatDateTime } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import { squarify } from "../lib/treemap";
import type { AppList, FolderItem, FolderView, ScanProgress, StorageHistory, StorageVolume } from "../lib/types";
import { useAppHidden } from "../lib/useAppVisibility";

export const SCAN_POLL_MS = 1000;

export const CATEGORY_COLORS: Record<string, string> = {
  system: "#4c9dff",
  system_files: "#7aa7e0",
  apps: "#3ecf8e",
  appdata: "#f5b544",
  personal: "#b98cff",
  recycle: "#f2555a",
  other: "#8b93a7",
};
const GROUP_COLOR = "#3a4152";

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");

// --------------------------------------------------------------------------- estado da tela

function useStorage() {
  const [volumes, setVolumes] = useState<StorageVolume[] | null>(null);
  const [root, setRoot] = useState<string | null>(null);
  const [progress, setProgress] = useState<ScanProgress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const hidden = useAppHidden();

  useEffect(() => {
    call<{ volumes: StorageVolume[]; active: ScanProgress | null }>("storage.volumes")
      .then((r) => {
        setVolumes(r.volumes);
        const preferred = r.active?.root ?? r.volumes.find((v) => v.system)?.mountpoint ?? r.volumes[0]?.mountpoint ?? null;
        setRoot((cur) => cur ?? preferred);
      })
      .catch((e) => setError(errorText(e)));
  }, []);

  useEffect(() => {
    if (!root) return;
    let alive = true;
    call<ScanProgress>("storage.scan_status", { root })
      .then((p) => alive && setProgress(p))
      .catch((e) => alive && setError(errorText(e)));
    return () => {
      alive = false;
    };
  }, [root, tick]);

  // relê o progresso enquanto a análise roda (pausa com a janela minimizada; a análise continua no motor)
  const running = progress?.state === "running";
  useEffect(() => {
    if (!running || hidden) return;
    const t = setTimeout(() => setTick((n) => n + 1), SCAN_POLL_MS);
    return () => clearTimeout(t);
  }, [running, hidden, progress]);

  const start = useCallback(async () => {
    if (!root) return;
    try {
      setError(null);
      setProgress(await call<ScanProgress>("storage.scan_start", { root }));
    } catch (e) {
      setError(errorText(e));
    }
  }, [root]);

  const cancel = useCallback(async () => {
    await call("storage.scan_cancel").catch((e) => setError(errorText(e)));
    setTick((n) => n + 1);
  }, []);

  return { volumes, root, setRoot, progress, error, start, cancel };
}

async function reveal(path: string): Promise<string | null> {
  try {
    await call("storage.reveal", { path });
    return null;
  } catch (e) {
    return errorText(e);
  }
}

// --------------------------------------------------------------------------- página

export function Storage() {
  const s = useStorage();
  const [revealError, setRevealError] = useState<string | null>(null);
  const onReveal = async (path: string) => setRevealError(await reveal(path));
  const volume = s.volumes?.find((v) => v.mountpoint === s.root) ?? null;
  const p = s.progress;

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 md:px-8 py-5 md:py-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Armazenamento</h1>
          <p className="mt-1 text-sm text-muted">Onde está o espaço ocupado em cada unidade.</p>
        </div>
        <p className="flex items-center gap-1.5 text-[12px] text-faint">
          <Lock size={13} /> Somente leitura: nenhum arquivo é excluído, movido ou alterado.
        </p>
      </header>

      {(s.error || revealError) && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{s.error ?? revealError}</span>
        </div>
      )}

      <section aria-label="Unidades" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {s.volumes?.map((v) => (
          <button
            key={v.mountpoint}
            type="button"
            onClick={() => s.setRoot(v.mountpoint)}
            aria-pressed={v.mountpoint === s.root}
            className={`rounded-lg border p-4 text-left transition-colors ${
              v.mountpoint === s.root ? "border-accent/60 bg-accent/5" : "border-line bg-panel hover:border-line/80"
            }`}
          >
            <div className="flex items-center gap-2">
              <HardDrive size={16} className="text-accent" />
              <span className="font-medium">{v.label ? `${v.label} (${v.mountpoint})` : v.mountpoint}</span>
              {v.system && <span className="text-[11px] text-faint">unidade do Windows</span>}
            </div>
            <div className="mt-3 h-2 overflow-hidden rounded-full bg-panel-2">
              <div className={`h-full ${v.percent_used >= 90 ? "bg-bad" : v.percent_used >= 75 ? "bg-warn" : "bg-accent"}`} style={{ width: `${v.percent_used}%` }} />
            </div>
            <div className="mt-2 text-[12px] text-muted tabular-nums">
              {formatBytes(v.used_bytes)} usados de {formatBytes(v.total_bytes)} · {formatBytes(v.free_bytes)} livres
            </div>
          </button>
        ))}
        {!s.volumes && !s.error && <p className="text-[13px] text-muted">Lendo unidades…</p>}
      </section>

      {s.root && p && (
        <ScanPanel root={s.root} progress={p} usedBytes={volume?.used_bytes ?? null} onStart={s.start} onCancel={s.cancel} />
      )}

      {s.root && p?.state === "done" && p.summary && (
        <Results root={s.root} progress={p} onReveal={onReveal} />
      )}
    </div>
  );
}

// --------------------------------------------------------------------------- análise

function ScanPanel({ root, progress: p, usedBytes, onStart, onCancel }: {
  root: string;
  progress: ScanProgress;
  usedBytes: number | null;
  onStart: () => void;
  onCancel: () => void;
}) {
  if (p.state === "running") {
    const pct = usedBytes && p.bytes ? Math.min(99, (p.bytes / usedBytes) * 100) : null;
    return (
      <section aria-label="Análise em andamento" className="rounded-lg border border-line bg-panel p-4">
        <div className="flex items-center justify-between gap-4">
          <div className="text-[13px]">
            <span className="font-medium">Analisando {root}…</span>{" "}
            <span className="text-muted tabular-nums">
              {(p.files ?? 0).toLocaleString("pt-BR")} arquivos · {formatBytes(p.bytes ?? 0)} contados · {Math.round(p.elapsed_s ?? 0)} s
            </span>
          </div>
          <button type="button" onClick={onCancel} className="inline-flex items-center gap-1.5 rounded-md border border-line px-2.5 py-1 text-[13px] hover:border-bad/60">
            <Square size={13} /> Cancelar
          </button>
        </div>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-panel-2" role="progressbar" aria-valuenow={pct ?? undefined} aria-valuemin={0} aria-valuemax={100}>
          <div className="h-full bg-accent" style={{ width: `${pct ?? 5}%` }} />
        </div>
        <p className="mt-2 truncate text-[11px] text-faint" title={p.current}>{p.current}</p>
        <p className="mt-1 text-[11px] text-faint">
          Roda em segundo plano com prioridade baixa; você pode trocar de tela. O percentual é estimado pelo espaço usado da unidade.
        </p>
      </section>
    );
  }
  return (
    <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-panel p-4 text-[13px]">
      <div className="text-muted">
        {p.state === "none" && <>Esta unidade ainda não foi analisada nesta sessão. A análise completa leva de 1 a 3 minutos e roda em segundo plano.</>}
        {p.state === "cancelled" && <>A análise foi cancelada.</>}
        {p.state === "error" && <span className="text-bad">{p.error}</span>}
        {p.state === "done" && (
          <>
            Análise concluída em {Math.round(p.elapsed_s ?? 0)} s: {(p.files ?? 0).toLocaleString("pt-BR")} arquivos,{" "}
            {formatBytes(p.bytes ?? 0)}.
            {(p.denied ?? 0) > 0 && <> {p.denied} item(ns) sem acesso não foram contados.</>}
            {(p.skipped_links ?? 0) > 0 && <> {p.skipped_links} atalho(s) de pasta não foram seguidos (evita contar duas vezes).</>}
            {(p.cloud_only ?? 0) > 0 && <> {p.cloud_only} arquivo(s) só na nuvem não ocupam disco e não foram somados.</>}
          </>
        )}
      </div>
      <button type="button" onClick={onStart} className="inline-flex items-center gap-1.5 rounded-md border border-line bg-panel-2 px-3 py-1.5 hover:border-accent/60">
        <Play size={14} /> {p.state === "done" ? "Analisar de novo" : "Analisar unidade"}
      </button>
    </section>
  );
}

// --------------------------------------------------------------------------- resultados

function Results({ root, progress, onReveal }: { root: string; progress: ScanProgress; onReveal: (p: string) => void }) {
  const summary = progress.summary!;
  return (
    <>
      <div className="grid gap-4 lg:grid-cols-2">
        {summary.categories_available && <Categories categories={summary.categories} />}
        <Types types={summary.types} />
      </div>
      <FolderExplorer root={root} finishedAt={progress.finished_at ?? 0} onReveal={onReveal} />
      <div className="grid gap-4 lg:grid-cols-2">
        <LargeFiles files={summary.large_files} threshold={summary.large_threshold_bytes} onReveal={onReveal} />
        <div className="space-y-4">
          <HeavyApps />
          <Growth root={root} doneAt={progress.finished_at ?? 0} />
        </div>
      </div>
    </>
  );
}

function Card({ title, children, label }: { title: string; children: ReactNode; label?: string }) {
  return (
    <section aria-label={label ?? title} className="rounded-lg border border-line bg-panel p-4">
      <h2 className="text-[13px] font-medium">{title}</h2>
      <div className="mt-3">{children}</div>
    </section>
  );
}

function Categories({ categories }: { categories: { id: string; label: string; bytes: number }[] }) {
  const total = categories.reduce((s, c) => s + c.bytes, 0) || 1;
  return (
    <Card title="Distribuição por categoria">
      <div className="flex h-3 overflow-hidden rounded-full" aria-hidden>
        {categories.map((c) => (
          <div key={c.id} style={{ width: `${(c.bytes / total) * 100}%`, background: CATEGORY_COLORS[c.id] }} />
        ))}
      </div>
      <ul className="mt-3 space-y-1.5 text-[12px]">
        {categories.map((c) => (
          <li key={c.id} className="flex items-center justify-between gap-3">
            <span className="flex min-w-0 items-center gap-2">
              <span className="size-2.5 shrink-0 rounded-sm" style={{ background: CATEGORY_COLORS[c.id] }} />
              <span className="truncate">{c.label}</span>
            </span>
            <span className="shrink-0 text-muted tabular-nums">
              {formatBytes(c.bytes)} · {((c.bytes / total) * 100).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Types({ types }: { types: { id: string; label: string; bytes: number; files: number; percent: number }[] }) {
  const max = Math.max(...types.map((t) => t.bytes), 1);
  return (
    <Card title="Tipos de arquivo predominantes">
      <ul className="space-y-1.5 text-[12px]">
        {types.slice(0, 9).map((t) => (
          <li key={t.id}>
            <div className="flex justify-between gap-3">
              <span className="truncate">{t.label}</span>
              <span className="shrink-0 text-muted tabular-nums">
                {formatBytes(t.bytes)} · {t.files.toLocaleString("pt-BR")} arquivos
              </span>
            </div>
            <div className="mt-0.5 h-1 rounded-full bg-panel-2">
              <div className="h-full rounded-full bg-accent/70" style={{ width: `${(t.bytes / max) * 100}%` }} />
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

// --------------------------------------------------------------------------- navegação + mapa

const MAP_W = 760;
const MAP_H = 380;

function FolderExplorer({ root, finishedAt, onReveal }: { root: string; finishedAt: number; onReveal: (p: string) => void }) {
  const [path, setPath] = useState(root);
  const [view, setView] = useState<FolderView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => setPath(root), [root, finishedAt]);
  useEffect(() => {
    let alive = true;
    call<FolderView>("storage.folder", { root, path })
      .then((v) => {
        if (!alive) return;
        setView(v);
        setError(null);
      })
      .catch((e) => alive && setError(errorText(e)));
    return () => {
      alive = false;
    };
  }, [root, path, finishedAt]);

  const placed = useMemo(
    () => (view ? squarify(view.items, (i) => i.bytes, { x: 0, y: 0, w: MAP_W, h: MAP_H }) : []),
    [view],
  );
  const open = (i: FolderItem) => i.kind === "folder" && i.path && i.has_children && setPath(i.path);

  return (
    <section aria-label="Pastas que mais ocupam espaço" className="rounded-lg border border-line bg-panel p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[13px] font-medium">Pastas que mais ocupam espaço</h2>
        {view && (
          <button type="button" onClick={() => onReveal(view.path)} className="inline-flex items-center gap-1.5 text-[12px] text-muted hover:text-fg">
            <FolderOpen size={13} /> Mostrar no Explorador
          </button>
        )}
      </div>
      {view && (
        <nav aria-label="Caminho" className="mt-2 flex flex-wrap items-center gap-0.5 text-[12px]">
          {view.breadcrumbs.map((c, n) => (
            <span key={c.path} className="flex items-center gap-0.5">
              {n > 0 && <ChevronRight size={12} className="text-faint" />}
              <button type="button" onClick={() => setPath(c.path)} className={n === view.breadcrumbs.length - 1 ? "text-fg" : "text-accent hover:underline"}>
                {c.name}
              </button>
            </span>
          ))}
          <span className="ml-2 text-faint tabular-nums">· {formatBytes(view.bytes)}</span>
        </nav>
      )}
      {error && <p className="mt-2 text-[12px] text-bad">{error}</p>}
      {view && (
        <div className="mt-3 grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
          <svg viewBox={`0 0 ${MAP_W} ${MAP_H}`} className="w-full rounded-md bg-panel-2" role="img" aria-label={`Mapa de ocupação de ${view.path}`}>
            {placed.map(({ item, x, y, w, h }) => {
              const color = item.kind === "folder" ? CATEGORY_COLORS[item.category ?? "other"] ?? CATEGORY_COLORS.other : GROUP_COLOR;
              const clickable = item.kind === "folder" && item.has_children;
              return (
                <g key={`${item.kind}:${item.name}`} onClick={() => open(item)} className={clickable ? "cursor-pointer" : undefined}>
                  <title>{`${item.name} — ${formatBytes(item.bytes)}`}</title>
                  <rect x={x + 1} y={y + 1} width={Math.max(0, w - 2)} height={Math.max(0, h - 2)} rx={3} fill={color} fillOpacity={item.kind === "folder" ? 0.55 : 0.8} />
                  {w > 70 && h > 30 && (
                    <text x={x + 7} y={y + 18} fontSize={12} fill="#e6e8ee" className="pointer-events-none">
                      {item.name.length > w / 7.5 ? `${item.name.slice(0, Math.floor(w / 7.5) - 1)}…` : item.name}
                    </text>
                  )}
                  {w > 70 && h > 46 && (
                    <text x={x + 7} y={y + 34} fontSize={11} fill="#e6e8ee" fillOpacity={0.75} className="pointer-events-none">
                      {formatBytes(item.bytes)}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
          <ul className="max-h-[380px] space-y-0.5 overflow-y-auto text-[12px]">
            {view.items.map((i) => {
              const pct = view.bytes ? (i.bytes / view.bytes) * 100 : 0;
              const clickable = i.kind === "folder" && i.has_children;
              return (
                <li key={`${i.kind}:${i.name}`} className="group rounded px-2 py-1 hover:bg-panel-2">
                  <div className="flex items-center justify-between gap-2">
                    {clickable ? (
                      <button type="button" onClick={() => open(i)} className="truncate text-left text-accent hover:underline">{i.name}</button>
                    ) : (
                      <span className={`truncate ${i.kind === "folder" ? "" : "text-muted"}`}>{i.name}</span>
                    )}
                    <span className="flex shrink-0 items-center gap-2 text-muted tabular-nums">
                      {formatBytes(i.bytes)}
                      {i.kind === "folder" && i.path && (
                        <button type="button" onClick={() => onReveal(i.path!)} aria-label={`Mostrar ${i.name} no Explorador`} className="text-faint opacity-0 group-hover:opacity-100 hover:text-fg focus:opacity-100">
                          <ExternalLink size={12} />
                        </button>
                      )}
                    </span>
                  </div>
                  <div className="mt-0.5 h-0.5 rounded-full bg-panel-2">
                    <div className="h-full rounded-full bg-accent/60" style={{ width: `${pct}%` }} />
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {view && view.denied > 0 && (
        <p className="mt-2 text-[11px] text-faint">{view.denied} item(ns) desta pasta não puderam ser lidos (acesso negado pelo Windows) e não foram contados.</p>
      )}
    </section>
  );
}

function LargeFiles({ files, threshold, onReveal }: {
  files: NonNullable<ScanProgress["summary"]>["large_files"];
  threshold: number;
  onReveal: (p: string) => void;
}) {
  return (
    <Card title={`Arquivos grandes (${formatBytes(threshold)} ou mais)`}>
      {files.length === 0 ? (
        <p className="text-[12px] text-muted">Nenhum arquivo com {formatBytes(threshold)} ou mais.</p>
      ) : (
        <ul className="max-h-96 space-y-1 overflow-y-auto text-[12px]">
          {files.map((f) => (
            <li key={f.path} className="group rounded px-2 py-1 hover:bg-panel-2">
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-medium" title={f.path}>{f.name}</span>
                <span className="flex shrink-0 items-center gap-2 text-muted tabular-nums">
                  {formatBytes(f.bytes)}
                  <button type="button" onClick={() => onReveal(f.path)} aria-label={`Mostrar ${f.name} no Explorador`} className="text-faint opacity-0 group-hover:opacity-100 hover:text-fg focus:opacity-100">
                    <ExternalLink size={12} />
                  </button>
                </span>
              </div>
              <div className="truncate text-[11px] text-faint selectable" title={f.path}>
                {f.type_label}
                {f.modified && <> · modificado em {formatDate(f.modified)}</>} · {f.path}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function HeavyApps() {
  const [apps, setApps] = useState<AppList | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    call<AppList>("apps.list").then(setApps).catch((e) => setError(errorText(e)));
  }, []);
  const top = (apps?.apps ?? [])
    .filter((a) => a.size.status === "ok" && (a.size.bytes ?? 0) > 0)
    .sort((a, b) => (b.size.bytes ?? 0) - (a.size.bytes ?? 0))
    .slice(0, 8);
  return (
    <Card title="Aplicativos mais pesados">
      {error && <p className="text-[12px] text-bad">{error}</p>}
      {!apps && !error && <p className="text-[12px] text-muted">Lendo aplicativos…</p>}
      <ul className="space-y-1 text-[12px]">
        {top.map((a) => (
          <li key={a.id} className="flex justify-between gap-3">
            <span className="truncate">{a.name}</span>
            <span className="shrink-0 text-muted tabular-nums" title={a.size.source ?? undefined}>{formatBytes(a.size.bytes!)}</span>
          </li>
        ))}
      </ul>
      {apps && apps.sizes_pending > 0 && <p className="mt-2 text-[11px] text-faint">Ainda medindo o tamanho de {apps.sizes_pending} aplicativo(s).</p>}
      <p className="mt-2 text-[11px] text-faint">Tamanhos da tela Aplicativos instalados (informados pelo instalador ou medidos da pasta).</p>
    </Card>
  );
}

function Growth({ root, doneAt }: { root: string; doneAt: number }) {
  const [h, setH] = useState<StorageHistory | null>(null);
  useEffect(() => {
    call<StorageHistory>("storage.history", { root }).then(setH).catch(() => setH(null));
  }, [root, doneAt]);
  return (
    <Card title="Pastas que mais cresceram">
      {!h && <p className="text-[12px] text-muted">Lendo histórico…</p>}
      {h && h.scans.length < 2 && (
        <p className="flex items-start gap-1.5 text-[12px] text-muted">
          <Info size={13} className="mt-0.5 shrink-0" />
          Ainda não há histórico: a comparação aparece a partir da próxima análise desta unidade.
        </p>
      )}
      {h && h.scans.length >= 2 && (
        <>
          <p className="text-[11px] text-faint">
            Comparando {formatDateTime(h.compared[1].finished_at)} com {formatDateTime(h.compared[0].finished_at)}. Pastas que
            cresceram {formatBytes(h.growth_min_bytes)} ou mais.
          </p>
          {h.growth.length === 0 ? (
            <p className="mt-2 text-[12px] text-muted">Nenhuma pasta cresceu {formatBytes(h.growth_min_bytes)} ou mais nesse intervalo.</p>
          ) : (
            <ul className="mt-2 space-y-1 text-[12px]">
              {h.growth.map((g) => (
                <li key={g.path} className="flex items-center justify-between gap-3">
                  <span className="truncate selectable" title={g.path}>{g.path}</span>
                  <span className="flex shrink-0 items-center gap-1 text-warn tabular-nums">
                    <TrendingUp size={12} /> +{formatBytes(g.delta_bytes)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Card>
  );
}
