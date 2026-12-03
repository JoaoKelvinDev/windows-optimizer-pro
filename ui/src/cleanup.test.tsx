import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CleanupCategory, CleanupProgress, CleanupResult } from "./lib/types";
import { Cleanup } from "./pages/Cleanup";
import { setBridge } from "./test-setup";

const GB = 1024 ** 3;
const MB = 1024 ** 2;

function category(over: Partial<CleanupCategory>): CleanupCategory {
  return {
    id: "x", group: "temp", group_label: "Arquivos temporários", label: "X", kind: "files", risk: "low", confidence: "high",
    criterion: "critério", recommendation: "recomendação", note: null, requires_admin: false, min_age_hours: 0,
    counted: true, measured: true, files: 0, bytes: 0, recoverable_files: 0, recoverable_bytes: 0, oldest: null, newest: null,
    denied: 0, found: false, paths: [], sample: [], ...over,
  };
}

const path = (p: string, bytes: number, rec = bytes, over = {}) => ({
  path: p, files: 10, bytes, recoverable_files: 8, recoverable_bytes: rec, oldest: null, newest: null, denied: 0,
  skipped_links: 0, cloud_only: 0, access_denied: false, ...over,
});

const RESULT: CleanupResult = {
  started_at: "2026-12-03T10:00:00+00:00", finished_at: "2026-12-03T10:00:01+00:00",
  recoverable_bytes: 2.5 * GB + 11 * GB, recoverable_files: 1500,
  by_risk: { low: 2.5 * GB, moderate: 11 * GB }, info_bytes: 30 * GB, denied: 47,
  admin_needed: ["delivery_optimization"], groups: {},
  categories: [
    category({ id: "user_temp", label: "Temporários do usuário", min_age_hours: 24, found: true, files: 100, bytes: 2.7 * GB,
      recoverable_files: 90, recoverable_bytes: 2.5 * GB, oldest: "2026-01-01T00:00:00+00:00", newest: "2026-12-01T00:00:00+00:00",
      paths: [path("C:\\Users\\u\\AppData\\Local\\Temp", 2.7 * GB, 2.5 * GB)],
      sample: [{ path: "C:\\Users\\u\\AppData\\Local\\Temp\\setup.exe", name: "setup.exe", bytes: 300 * MB, modified: null }] }),
    category({ id: "nvidia", label: "NVIDIA (sombreadores)", group_label: "Cache de sombreadores", risk: "moderate", found: true,
      files: 189, bytes: 11 * GB, recoverable_files: 189, recoverable_bytes: 11 * GB, paths: [path("C:\\Users\\u\\AppData\\Local\\NVIDIA\\DXCache", 11 * GB)] }),
    category({ id: "delivery_optimization", label: "Cache da Otimização de Entrega", requires_admin: true, found: true, denied: 1,
      paths: [path("C:\\WINDOWS\\ServiceProfiles\\x\\Cache", 0, 0, { access_denied: true, denied: 1, files: 0 })] }),
    category({ id: "recycle_bin", label: "Lixeira", kind: "recycle_bin", found: false }),
    category({ id: "chrome", label: "Google Chrome", risk: "moderate", found: false }),
    category({ id: "windows_old", label: "Windows.old", kind: "info", counted: false, risk: "high", found: true, bytes: 30 * GB,
      paths: [path("C:\\Windows.old", 30 * GB, 0)] }),
    category({ id: "component_store", label: "Repositório de componentes (WinSxS)", kind: "info", counted: false, measured: false, risk: "protected" }),
  ],
};

function engine(over: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  const handlers: Record<string, (p: Record<string, unknown>) => unknown> = {
    "cleanup.scan_status": () => ({ state: "none" }),
    "cleanup.last": () => ({ result: RESULT }),
    "cleanup.reveal": (p) => ({ revealed: p.path }),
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

describe("tela de limpeza", () => {
  it("sem análise anterior: explica e só analisa quando o usuário pede", async () => {
    let state: CleanupProgress = { state: "none" };
    const call = engine({
      "cleanup.last": () => ({ result: null }),
      "cleanup.scan_status": () => state,
      "cleanup.scan_start": () => (state = { state: "running", rules_done: 5, rules_total: 20, files: 1000, bytes: GB, current: "Temporários" }),
    });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Nenhuma análise de limpeza feita ainda/)).toBeInTheDocument();
    expect(calls(call, "cleanup.scan_start")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /Analisar agora/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "25");
    // termina: mostra o resultado vindo do status
    state = { state: "done", result: RESULT };
    await act(() => vi.advanceTimersByTimeAsync(600));
    expect(screen.getByRole("region", { name: "Resumo" })).toHaveTextContent("13,5 GB");
  });

  it("cancelar a análise", async () => {
    let state: CleanupProgress = { state: "running", rules_done: 1, rules_total: 20 };
    const call = engine({ "cleanup.scan_status": () => state, "cleanup.scan_cancel": () => ((state = { state: "cancelled" }), { cancelling: true }) });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Cancelar/ }));
    await act(() => vi.advanceTimersByTimeAsync(600));
    expect(calls(call, "cleanup.scan_cancel")).toHaveLength(1);
    expect(screen.getByText(/A análise foi cancelada/)).toBeInTheDocument();
  });

  it("resumo por risco, informativos fora do total e nenhum botão de apagar", async () => {
    engine();
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const resumo = screen.getByRole("region", { name: "Resumo" });
    expect(resumo).toHaveTextContent("13,5 GB");
    expect(resumo).toHaveTextContent("2,5 GB");
    expect(resumo).toHaveTextContent("30 GB");
    const low = screen.getByRole("region", { name: "Baixo risco" });
    expect(within(low).getByText("Temporários do usuário")).toBeInTheDocument();
    expect(within(low).getByText("sem acesso")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Risco moderado" })).getByText("NVIDIA (sombreadores)")).toBeInTheDocument();
    const info = screen.getByRole("region", { name: "Informativo" });
    expect(within(info).getByText("Windows.old")).toBeInTheDocument();
    expect(within(info).getByText("não medido")).toBeInTheDocument();
    expect(screen.getByText(/Nada encontrado neste computador \(2\)/)).toBeInTheDocument();
    expect(screen.getByText(/não deixa medir: Cache da Otimização de Entrega/)).toBeInTheDocument();
    for (const b of screen.getAllByRole("button")) expect(b.textContent ?? "").not.toMatch(/apagar|excluir|remover|limpar/i);
  });

  it("detalhes: critério, idade mínima, pastas e mostrar no Explorador", async () => {
    const call = engine();
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Temporários do usuário/ }));
    expect(screen.getByText(/idade mínima: 1 dia/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Abrir pasta C:\\Users\\u\\AppData\\Local\\Temp/ }));
    fireEvent.click(screen.getByRole("button", { name: /Mostrar setup.exe no Explorador/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "cleanup.reveal").map((c) => (c[1] as { path: string }).path)).toEqual([
      "C:\\Users\\u\\AppData\\Local\\Temp", "C:\\Users\\u\\AppData\\Local\\Temp\\setup.exe",
    ]);
  });

  it("pasta sem acesso não tem botão de abrir", async () => {
    engine();
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Cache da Otimização de Entrega/ }));
    expect(screen.getByText(/sem acesso \(requer administrador\)/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Abrir pasta C:\\WINDOWS/ })).toBeNull();
  });

  it("erro do motor aparece como alerta", async () => {
    setBridge(vi.fn().mockResolvedValue({ ok: false, error: { code: -32603, message: "Erro interno do motor." } }));
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("alert")).toHaveTextContent("Erro interno do motor.");
  });
});
