import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { squarify } from "./lib/treemap";
import type { FolderView, ScanProgress, StorageHistory } from "./lib/types";
import { Storage } from "./pages/Storage";
import { setBridge } from "./test-setup";

const GB = 1024 ** 3;
const MB = 1024 ** 2;

describe("treemap squarified", () => {
  it("áreas proporcionais, dentro dos limites e sem sobreposição", () => {
    const items = [6, 6, 4, 3, 2, 2, 1].map((v, i) => ({ id: i, v }));
    const placed = squarify(items, (t) => t.v, { x: 0, y: 0, w: 600, h: 400 });
    const total = 24;
    expect(placed).toHaveLength(7);
    for (const p of placed) {
      expect(p.w * p.h).toBeCloseTo((p.item.v / total) * 600 * 400, 3);
      expect(p.x).toBeGreaterThanOrEqual(-1e-6);
      expect(p.y).toBeGreaterThanOrEqual(-1e-6);
      expect(p.x + p.w).toBeLessThanOrEqual(600 + 1e-6);
      expect(p.y + p.h).toBeLessThanOrEqual(400 + 1e-6);
    }
    for (const a of placed) for (const b of placed) {
      if (a === b) continue;
      const overlap = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) > 1e-6 && Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) > 1e-6;
      expect(overlap).toBe(false);
    }
  });

  it("ignora valores zero e lista vazia", () => {
    expect(squarify([{ v: 0 }], (t) => t.v, { x: 0, y: 0, w: 10, h: 10 })).toEqual([]);
    expect(squarify([], () => 1, { x: 0, y: 0, w: 10, h: 10 })).toEqual([]);
  });
});

// --------------------------------------------------------------------------- tela

const VOL = { mountpoint: "C:\\", label: null, fstype: "NTFS", total_bytes: 475 * GB, used_bytes: 300 * GB, free_bytes: 175 * GB,
  percent_used: 63, system: true, scan_state: null };

const DONE: ScanProgress = {
  state: "done", root: "C:\\", files: 1_749_615, dirs: 335_701, bytes: 300 * GB, denied: 141, skipped_links: 4028, cloud_only: 0,
  current: "", error: null, elapsed_s: 106, started_at: 1, finished_at: 107,
  summary: {
    categories: [
      { id: "personal", label: "Arquivos pessoais", bytes: 150 * GB },
      { id: "system", label: "Sistema Windows", bytes: 42 * GB },
    ],
    categories_available: true,
    types: [{ id: "video", label: "Vídeos", bytes: 80 * GB, files: 300, percent: 26.7 }],
    large_files: [{ path: "C:\\Users\\u\\Videos\\filme.mp4", name: "filme.mp4", bytes: 4 * GB, modified: "2026-11-01T10:00:00+00:00", type: "video", type_label: "Vídeos" }],
    large_threshold_bytes: 100 * MB,
  },
};

function folder(path: string): FolderView {
  if (path === "C:\\") {
    return {
      path, bytes: 300 * GB, files: 10, denied: 0, category: "other", category_labels: {},
      breadcrumbs: [{ name: "C:\\", path: "C:\\" }],
      items: [
        { name: "Users", path: "C:\\Users", bytes: 180 * GB, files: 5, kind: "folder", category: "other", has_children: true },
        { name: "Windows", path: "C:\\Windows", bytes: 42 * GB, files: 5, kind: "folder", category: "system", has_children: true },
        { name: "Arquivos nesta pasta", path: null, bytes: 12 * GB, files: null, kind: "files", category: null, has_children: false },
      ],
    };
  }
  return {
    path, bytes: 180 * GB, files: 5, denied: 2, category: "other", category_labels: {},
    breadcrumbs: [{ name: "C:\\", path: "C:\\" }, { name: "Users", path: "C:\\Users" }],
    items: [{ name: "u", path: "C:\\Users\\u", bytes: 180 * GB, files: 5, kind: "folder", category: "other", has_children: true }],
  };
}

const NO_HISTORY: StorageHistory = { scans: [{ id: 1, finished_at: "2026-12-02T10:00:00+00:00", total_bytes: 1, files: 1 }], growth: [], compared: [], growth_min_bytes: 100 * MB };
const WITH_HISTORY: StorageHistory = {
  scans: [{ id: 2, finished_at: "2026-12-09T10:00:00+00:00", total_bytes: 1, files: 1 }, { id: 1, finished_at: "2026-12-02T10:00:00+00:00", total_bytes: 1, files: 1 }],
  compared: [{ id: 2, finished_at: "2026-12-09T10:00:00+00:00" }, { id: 1, finished_at: "2026-12-02T10:00:00+00:00" }],
  growth: [{ path: "C:\\Users\\u\\Downloads", before_bytes: 1 * GB, now_bytes: 3 * GB, delta_bytes: 2 * GB }],
  growth_min_bytes: 100 * MB,
};

function engine(over: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  const handlers: Record<string, (p: Record<string, unknown>) => unknown> = {
    "storage.volumes": () => ({ volumes: [VOL], active: null }),
    "storage.scan_status": () => DONE,
    "storage.folder": (p) => folder(p.path as string),
    "storage.history": () => NO_HISTORY,
    "storage.reveal": (p) => ({ revealed: p.path }),
    "apps.list": () => ({ apps: [], sizes_pending: 0 }),
    ...over,
  };
  const call = vi.fn(async (method: unknown, params?: unknown) => {
    const h = handlers[method as string];
    if (!h) throw new Error(`método inesperado ${String(method)}`);
    return { ok: true, result: await h((params ?? {}) as Record<string, unknown>) };
  });
  setBridge(call);
  return call;
}

const calls = (c: ReturnType<typeof vi.fn>, m: string) => c.mock.calls.filter((x) => x[0] === m);

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("tela de armazenamento", () => {
  it("unidade não analisada: explica e só analisa quando o usuário pede", async () => {
    let state: ScanProgress = { state: "none" };
    const call = engine({
      "storage.scan_status": () => state,
      "storage.scan_start": () => (state = { state: "running", root: "C:\\", files: 10, bytes: 30 * GB, elapsed_s: 3, current: "C:\\Windows" }),
    });
    render(<Storage />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/ainda não foi analisada nesta sessão/)).toBeInTheDocument();
    expect(calls(call, "storage.scan_start")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /Analisar unidade/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "storage.scan_start")[0][1]).toEqual({ root: "C:\\" });
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "10"); // 30 de 300 GB usados
    expect(screen.getByText(/Analisando C:\\…/)).toBeInTheDocument();
  });

  it("acompanha o progresso e permite cancelar", async () => {
    let state: ScanProgress = { state: "running", root: "C:\\", files: 1, bytes: GB, elapsed_s: 1, current: "C:\\x" };
    const call = engine({ "storage.scan_status": () => state, "storage.scan_cancel": () => ((state = { state: "cancelled" }), { cancelling: true }) });
    render(<Storage />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(calls(call, "storage.scan_status").length).toBeGreaterThanOrEqual(2);
    fireEvent.click(screen.getByRole("button", { name: /Cancelar/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/A análise foi cancelada/)).toBeInTheDocument();
    const before = calls(call, "storage.scan_status").length;
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(calls(call, "storage.scan_status").length).toBe(before); // parou de reler
  });

  it("resultado: categorias, tipos, arquivos grandes, avisos e mapa navegável", async () => {
    const call = engine();
    render(<Storage />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/141 item\(ns\) sem acesso não foram contados/)).toBeInTheDocument();
    expect(screen.getByText(/4028 atalho\(s\) de pasta não foram seguidos/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Distribuição por categoria" })).toHaveTextContent(/Arquivos pessoais150 GB/);
    expect(screen.getByRole("region", { name: /Arquivos grandes/ })).toHaveTextContent(/filme\.mp4/);

    const map = screen.getByRole("img", { name: /Mapa de ocupação de C:\\/ });
    expect(map.querySelectorAll("rect")).toHaveLength(3);
    fireEvent.click(within(screen.getByRole("region", { name: /Pastas que mais ocupam/ })).getByRole("button", { name: "Users" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "storage.folder").at(-1)![1]).toEqual({ root: "C:\\", path: "C:\\Users" });
    expect(screen.getByText(/2 item\(ns\) desta pasta não puderam ser lidos/)).toBeInTheDocument();
    // trilha volta para a raiz
    fireEvent.click(within(screen.getByRole("navigation", { name: "Caminho" })).getByRole("button", { name: "C:\\" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "storage.folder").at(-1)![1]).toEqual({ root: "C:\\", path: "C:\\" });
  });

  it("Mostrar no Explorador envia só o caminho do item", async () => {
    const call = engine();
    render(<Storage />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: "Mostrar filme.mp4 no Explorador" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(calls(call, "storage.reveal")[0][1]).toEqual({ path: "C:\\Users\\u\\Videos\\filme.mp4" });
  });

  it("nenhum botão de excluir, mover ou limpar", async () => {
    engine();
    render(<Storage />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.queryByRole("button", { name: /excluir|apagar|remover|mover|limpar/i })).toBeNull();
  });

  it("histórico: avisa na primeira análise e mostra crescimento depois", async () => {
    engine();
    const { unmount } = render(<Storage />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Ainda não há histórico/)).toBeInTheDocument();
    unmount();
    engine({ "storage.history": () => WITH_HISTORY });
    render(<Storage />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const growth = screen.getByRole("region", { name: "Pastas que mais cresceram" });
    expect(growth).toHaveTextContent(/C:\\Users\\u\\Downloads\s*\+2 GB/);
    expect(growth).toHaveTextContent(/Comparando 02\/12\/2026.* com 09\/12\/2026/); // da mais antiga para a mais nova
  });

  it("erro ao mostrar no Explorador aparece para o usuário", async () => {
    setBridge(vi.fn(async (method: unknown) => {
      if (method === "storage.reveal") return { ok: false, error: { code: -32602, message: "O item não existe mais." } };
      const map: Record<string, unknown> = {
        "storage.volumes": { volumes: [VOL], active: null }, "storage.scan_status": DONE, "storage.folder": folder("C:\\"),
        "storage.history": NO_HISTORY, "apps.list": { apps: [], sizes_pending: 0 },
      };
      return { ok: true, result: map[method as string] };
    }));
    render(<Storage />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: "Mostrar filme.mp4 no Explorador" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(screen.getByRole("alert")).toHaveTextContent("O item não existe mais.");
  });
});
