import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StartupItem, StartupList } from "./lib/types";
import { Startup } from "./pages/Startup";
import { setBridge } from "./test-setup";

const CAT = {
  app: "Aplicativo", hardware: "Software de hardware", driver: "Driver", security: "Segurança",
  windows: "Componente do Windows", orphan: "Entrada órfã", unknown: "Sem informações suficientes",
};
const SRC = {
  run: "Registro (Run)", runonce: "Registro (RunOnce: executa uma vez)", policy: "Registro (política de grupo)",
  startup_folder: "Pasta de Inicialização", appx: "App da Microsoft Store", task: "Tarefa agendada",
};

function item(over: Partial<StartupItem>): StartupItem {
  const category = over.category ?? "app";
  const source = over.source ?? "run";
  return {
    id: over.name ?? "x", source, source_label: SRC[source], origin: "HKCU\\Software\\...\\Run", name: "App",
    command: '"C:\\App\\app.exe" --tray', exe: "c:\\app\\app.exe", exe_exists: true, scope: "user", architecture: null,
    status: { state: "enabled", label: "Ativado", since: null, source: "Padrão" },
    publisher: "Fabricante", description: null,
    signature: { status: "Valid", status_text: "Válida", signer: "Fabricante", kind: null },
    category, category_label: CAT[category], risk: "low", confidence: "high", provisional: false, flags: [],
    evidence: ["Origem: Registro (Run)."], recommendation: "Recomendação de teste.",
    change: { allowed: true, reason: "Poderá ser desativado na Fase 4.", reversal: "Desativação reversível (StartupApproved)." },
    impact: { status: "not_measured", reason: "Exige administrador." }, running: null,
    ...over,
  };
}

function list(items: StartupItem[], over: Partial<StartupList> = {}): StartupList {
  const on = items.filter((i) => ["enabled", "policy", "run_once"].includes(i.status.state)).length;
  return {
    items,
    summary: {
      total: items.length, enabled: on, disabled: items.length - on, by_source: {}, source_labels: SRC,
      by_category: Object.fromEntries(Object.keys(CAT).map((k) => [k, 0])) as StartupList["summary"]["by_category"],
      category_labels: CAT, protected: 0, orphans: 0, attention: 0,
    },
    signatures_pending: 0, microsoft_tasks_hidden: 41, errors: [], collected_at: 1, duration_ms: 1200,
    ...over,
  };
}

const BASE = [
  item({ name: "WallpaperEngine", running: { instances: 1, memory_bytes: 57 * 1024 ** 2, cpu_percent: 0.4 } }),
  item({ name: "Steam", status: { state: "disabled", label: "Desativado", since: "2025-07-11T12:00:00+00:00", source: "HKCU\\...\\StartupApproved\\Run" } }),
  item({ name: "SecurityHealth", category: "security", risk: "protected",
    change: { allowed: false, reason: "Bloqueado: componente essencial, de segurança ou driver.", reversal: null } }),
  item({ name: "Yoosee", category: "orphan", exe_exists: false, status: { state: "disabled", label: "Desativado", since: null, source: null } }),
  item({ name: "Opera Autoupdate", source: "task", trigger: "Ao fazer logon",
    change: { allowed: true, reason: "Fase 4.", reversal: "Desativação reversível da tarefa agendada, sem excluí-la." } }),
  item({ name: "Falso Defender", category: "unknown", flags: ["unexpected_location"], risk: "moderate" }),
];

function engine(responses: StartupList[], extra: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  let n = 0;
  const call = vi.fn(async (method: unknown, _params?: unknown) => {
    if (extra[method as string]) return { ok: true, result: extra[method as string]((_params ?? {}) as Record<string, unknown>) };
    if (method !== "startup.list") throw new Error(`método inesperado ${String(method)}`);
    return { ok: true, result: responses[Math.min(n++, responses.length - 1)] };
  });
  setBridge(call);
  return call;
}

const bodyRows = () => screen.getAllByRole("row").slice(1);
const names = () => bodyRows().map((r) => within(r).getAllByRole("cell")[1].querySelector("span")?.textContent ?? "");

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("tela de inicialização", () => {
  it("ativados primeiro; mostra resumo e tarefas do Windows ocultas", async () => {
    const call = engine([list(BASE)]);
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/4 ativado\(s\) e 2 desativado\(s\)/)).toBeInTheDocument();
    expect(names().slice(-2).sort()).toEqual(["Steam", "Yoosee"]);
    expect(screen.getByText(/41 tarefa\(s\) agendada\(s\) do próprio Windows/)).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(call).toHaveBeenCalledTimes(1); // sem assinaturas pendentes: não relê
  });

  it("relê enquanto há assinaturas em verificação", async () => {
    const pending = item({ name: "App", provisional: true });
    const call = engine([list([pending], { signatures_pending: 3 }), list([item({ name: "App" })])]);
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/provisório/)).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.queryByText(/provisório/)).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(call).toHaveBeenCalledTimes(2);
  });

  it("filtros: desativados, tarefas, não alteráveis, órfãos e atenção", async () => {
    engine([list(BASE)]);
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const pick = (label: RegExp) => fireEvent.click(screen.getByRole("button", { name: label }));
    pick(/^Desativados/);
    expect(names().sort()).toEqual(["Steam", "Yoosee"]);
    pick(/^Tarefas agendadas/);
    expect(names()).toEqual(["Opera Autoupdate"]);
    pick(/^Não alteráveis/);
    expect(names()).toEqual(["SecurityHealth"]);
    pick(/^Órfãos/);
    expect(names()).toEqual(["Yoosee"]);
    pick(/^Merecem atenção/);
    expect(names()).toEqual(["Falso Defender"]);
    pick(/^Todos/);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "--tray" } });
    expect(bodyRows().length).toBe(BASE.length); // a busca também olha o comando
  });

  it("painel mostra status com data, reversão, impacto não medido; abrir não altera nada", async () => {
    engine([list(BASE)]);
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("Steam"))!);
    const panel = screen.getByRole("complementary", { name: /Detalhes de Steam/ });
    expect(within(panel).getByText(/desde 11\/07\/2025/)).toBeInTheDocument();
    expect(within(panel).getByText(/Desativação reversível/)).toBeInTheDocument();
    expect(within(panel).getByText(/Não medido\. Exige administrador\./)).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Reativar…" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /remover|excluir/i })).toBeNull();
  });

  it("item protegido aparece como não alterável, sem método de reversão", async () => {
    engine([list(BASE)]);
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const row = bodyRows().find((r) => r.textContent?.startsWith("SecurityHealth"))!;
    expect(row).toHaveTextContent("Não alterável");
    fireEvent.click(row);
    const panel = screen.getByRole("complementary");
    expect(panel).toHaveTextContent(/Bloqueado: componente essencial/);
    expect(panel).not.toHaveTextContent(/reversível/);
  });

  it("consumo atual aparece só para o que está em execução", async () => {
    engine([list(BASE)]);
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const wall = bodyRows().find((r) => r.textContent?.startsWith("WallpaperEngine"))!;
    expect(wall).toHaveTextContent("57 MB");
    fireEvent.click(wall);
    expect(screen.getByRole("complementary")).toHaveTextContent(/1 instância\(s\) · 57 MB de RAM · 0,4% da CPU/);
  });

  it("Atualizar lista pede nova coleta; erros parciais aparecem", async () => {
    const call = engine([list(BASE, { errors: ["Não foi possível ler as tarefas agendadas."] })]);
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Não foi possível ler as tarefas agendadas/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Atualizar lista/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(call.mock.calls[1][1]).toEqual({ refresh: true });
  });

  it("seleção: itens alteráveis (máquina com aviso de UAC); revisar cria o plano com a ação certa", async () => {
    const machine = item({ name: "Riot Vanguard", scope: "machine",
      change: { allowed: true, requires_admin: true, reason: "Vale para todos os usuários.", reversal: "x" } });
    const plan = {
      id: 3, created_at: "", status: "draft", source: "startup", content_hash: "h".repeat(64), estimated_bytes: 0, requires_admin: 0,
      needs_phrase: [], authorized_at: null, finished_at: null, draft_expires_at: "", rejected: [],
      items: [{ id: 1, position: 0, operation_type: "startup.disable", target: { id: "WallpaperEngine" }, risk: "low", requires_admin: false,
        needs_phrase: false, confirm_phrase: null, recommendation_id: null, operation: null,
        display: { name: "WallpaperEngine", what: "Desativar: WallpaperEngine deixa de abrir com o Windows. A entrada não é apagada." } }],
    };
    const create = vi.fn(() => ({ plan, rejected: [] }));
    const call = engine([list([...BASE, machine])], { "plan.create": create });
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("checkbox", { name: "Desativar WallpaperEngine" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Reativar Steam" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: /SecurityHealth/ })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Desativar Riot Vanguard" })).toBeInTheDocument();  // 4D-2
    expect(screen.getAllByLabelText("Exige administrador")).toHaveLength(1);
    fireEvent.click(screen.getByRole("checkbox", { name: "Desativar WallpaperEngine" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Reativar Steam" }));
    expect(screen.getByText("1 para desativar")).toBeInTheDocument();
    expect(screen.getByText("1 para reativar")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Revisar alterações" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    const sent = call.mock.calls.find((c) => c[0] === "plan.create")![1] as { items: unknown[]; source: string };
    expect(sent.source).toBe("startup");
    expect(sent.items).toEqual([
      { type: "startup.disable", target: { id: "WallpaperEngine" } },
      { type: "startup.enable", target: { id: "Steam" } },
    ]);
    expect(within(screen.getByRole("dialog")).getByText(/A entrada não é apagada/)).toBeInTheDocument();
    expect(call.mock.calls.some((c) => c[0] === "plan.authorize" || c[0] === "plan.execute")).toBe(false);
  });

  it("vindo de uma recomendação: abre o item já marcado, sem executar", async () => {
    const call = engine([list(BASE)]);
    render(<Startup focusId="WallpaperEngine" />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("complementary", { name: /Detalhes de WallpaperEngine/ })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Desativar WallpaperEngine" })).toBeChecked();
    expect(screen.getByText("1 para desativar")).toBeInTheDocument();
    expect(call.mock.calls.every((c) => c[0] === "startup.list")).toBe(true);
  });

  it("recusa do motor aparece como aviso", async () => {
    engine([list(BASE)], { "plan.create": () => ({ plan: null, rejected: [{ index: 0, operation_type: "startup.disable", reason: "Já está desativado.", display: { name: "WallpaperEngine" } }] }) });
    render(<Startup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("checkbox", { name: "Desativar WallpaperEngine" }));
    fireEvent.click(screen.getByRole("button", { name: "Revisar alterações" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("status")).toHaveTextContent("WallpaperEngine: Já está desativado.");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
