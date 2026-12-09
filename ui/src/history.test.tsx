import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { HistoryDetail, HistoryItem, HistoryList } from "./lib/types";
import { openScreen } from "./nav";
import { History } from "./pages/History";
import { setBridge } from "./test-setup";

afterEach(() => {
  cleanup();
  delete window.pywebview;
});

const MB = 1024 ** 2;

function item(over: Partial<HistoryItem> & { operation_id: number }): HistoryItem {
  return {
    plan_id: 1, source: "startup", source_label: "Inicialização", operation_type: "startup.disable", module: "startup",
    module_label: "Inicialização", name: "WallpaperEngine", path: "HKCU\\Run", what: "Desativar.", risk: "low", requires_admin: false,
    result: "success", result_label: "Concluída", error: null, started_at: "2026-12-07T18:00:00+00:00", finished_at: "2026-12-07T18:00:01+00:00",
    authorized_at: "2026-12-07T17:59:00+00:00", estimated_bytes: null, measured_bytes: null, recommendation_id: null, quarantine: null,
    undo: { kind: "revert", available: true, reason: "O estado anterior foi guardado.", requires_admin: false },
    ...over,
  };
}

const ITEMS = [
  item({ operation_id: 7, plan_id: 10, source: "optimize", source_label: "Otimização inteligente", operation_type: "cleanup.quarantine_files",
    module: "cleanup", module_label: "Limpeza", name: "Microsoft Edge", estimated_bytes: 446 * MB, measured_bytes: 263 * MB,
    quarantine: { files: 1678, open: 1678, open_bytes: 263 * MB, restored: 0, purged: 0, protected: false, expires_at: "2026-12-16T18:00:00+00:00" },
    undo: { kind: "quarantine", available: true, reason: "1678 arquivo(s) ainda na quarentena podem voltar ao lugar original." } }),
  item({ operation_id: 6, plan_id: 8, source: "apps", source_label: "Aplicativos", operation_type: "app.uninstall", module: "apps",
    module_label: "Aplicativos", name: "Roblox Player", undo: { kind: null, available: false, reason: "Este tipo de alteração não pode ser desfeito pelo aplicativo." } }),
  item({ operation_id: 3, name: "WallpaperEngine" }),
  item({ operation_id: 4, name: "Steam Client Service", result: "failed", result_label: "Falhou", error: "Acesso negado",
    undo: { kind: null, available: false, reason: "A operação não foi concluída." } }),
];

const LIST: HistoryList = {
  items: ITEMS, offset: 0, limit: 50, total: 4, totals: { success: 3, failed: 1, measured_bytes: 263 * MB },
  facets: { modules: { cleanup: "Limpeza", startup: "Inicialização", services: "Serviços", processes: "Processos", apps: "Aplicativos" },
    sources: { optimize: "Otimização inteligente", startup: "Inicialização" }, results: { success: "Concluída", failed: "Falhou" }, types: [] },
  admin: false,
};

function detail(i: HistoryItem, over: Partial<HistoryDetail> = {}): HistoryDetail {
  return { ...i, display: {}, target: { id: "x" }, state_before: { state: "enabled" }, state_after: { state: "disabled" },
    state_now: { state: "disabled" }, backup: { id: 1, kind: "registry", created_at: i.started_at, restored_at: null, original: { raw: "02" } },
    plan: { id: i.plan_id, status: "done", source: i.source, items: 1 }, admin: false, ...over };
}

function engine(extra: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  const call = vi.fn(async (method: unknown, params?: unknown) => {
    const p = (params ?? {}) as Record<string, unknown>;
    if (extra[method as string]) return { ok: true, result: extra[method as string](p) };
    if (method === "history.list") return { ok: true, result: LIST };
    if (method === "history.get") return { ok: true, result: detail(ITEMS.find((i) => i.operation_id === p.operation_id)!) };
    throw new Error(`método inesperado ${String(method)}`);
  });
  setBridge(call);
  return call;
}

const rows = () => screen.getAllByRole("row").slice(1);

describe("Histórico", () => {
  it("lista as alterações com estimado → medido e só lê ao abrir", async () => {
    const call = engine();
    render(<History />);
    expect(await screen.findByText("Microsoft Edge")).toBeInTheDocument();
    expect(rows()).toHaveLength(4);
    expect(within(rows()[0]).getByText("446 MB → 263 MB")).toBeInTheDocument();
    expect(screen.getByText(/4 alteração\(ões\) registradas · 3 concluída\(s\), 1 com falha/)).toBeInTheDocument();
    expect(new Set(call.mock.calls.map((c) => c[0]))).toEqual(new Set(["history.list"]));
  });

  it("filtros vão ao motor", async () => {
    const call = engine();
    render(<History />);
    await screen.findByText("Microsoft Edge");
    fireEvent.click(screen.getByRole("button", { name: "Serviços" }));
    await vi.waitFor(() => expect(call.mock.calls.at(-1)?.[1]).toMatchObject({ filters: { module: "services" } }));
    fireEvent.change(screen.getByRole("combobox", { name: "Resultado" }), { target: { value: "failed" } });
    await vi.waitFor(() => expect(call.mock.calls.at(-1)?.[1]).toMatchObject({ filters: { module: "services", result: "failed" } }));
    fireEvent.change(screen.getByRole("combobox", { name: "Período" }), { target: { value: "7" } });
    await vi.waitFor(() => expect((call.mock.calls.at(-1)?.[1] as { filters: { since?: string } }).filters.since).toBeTruthy());
  });

  it("desfazer pede confirmação e usa operation.revert", async () => {
    const revert = vi.fn(() => ({ operation_id: 3, reverted: true }));
    engine({ "operation.revert": revert });
    render(<History />);
    fireEvent.click((await screen.findAllByText("WallpaperEngine"))[0]);
    const panel = await screen.findByRole("complementary", { name: "Detalhes da alteração" });
    fireEvent.click(await within(panel).findByRole("button", { name: /Desfazer…/ }));
    expect(revert).not.toHaveBeenCalled();
    fireEvent.click(within(panel).getByRole("button", { name: "Confirmar" }));
    await vi.waitFor(() => expect(revert).toHaveBeenCalledWith({ operation_id: 3 }));
    expect(await within(panel).findByText(/Alteração desfeita/)).toBeInTheDocument();
  });

  it("limpeza volta pela quarentena; conflitos oferecem manter os dois", async () => {
    const restore = vi.fn((p: Record<string, unknown>) => ({ operation_id: 7, restored: p.keep_both ? 2 : 1676, conflicts: p.keep_both ? 0 : 2, failed: 0, errors: [] }));
    engine({ "quarantine.restore_group": restore });
    render(<History />);
    fireEvent.click(await screen.findByText("Microsoft Edge"));
    const panel = await screen.findByRole("complementary", { name: "Detalhes da alteração" });
    fireEvent.click(await within(panel).findByRole("button", { name: /Restaurar da quarentena…/ }));
    fireEvent.click(within(panel).getByRole("button", { name: "Confirmar" }));
    expect(await within(panel).findByText(/2 não foram restaurados/)).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Restaurar os restantes com outro nome" }));
    await vi.waitFor(() => expect(restore).toHaveBeenLastCalledWith({ operation_id: 7, keep_both: true }));
  });

  it("sem desfazer quando não é possível, com o motivo e o erro", async () => {
    engine();
    render(<History />);
    fireEvent.click(await screen.findByText("Steam Client Service"));
    const panel = await screen.findByRole("complementary", { name: "Detalhes da alteração" });
    expect(await within(panel).findByText("Acesso negado")).toBeInTheDocument();
    expect(within(panel).getByText("A operação não foi concluída.")).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /Desfazer|Restaurar/ })).not.toBeInTheDocument();
  });

  it("o fim de um plano pode abrir o Histórico (evento de navegação)", async () => {
    engine();
    const bridge = window.pywebview!.api.call as ReturnType<typeof vi.fn>;
    bridge.mockImplementation(async (m: unknown) => (m === "history.list" ? { ok: true, result: LIST } : new Promise(() => {})));
    render(<App />);
    openScreen("history");
    expect(await screen.findByRole("heading", { name: "Histórico" })).toBeInTheDocument();
  });
});
