import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Processes } from "./pages/Processes";
import type { ProcessInfo, ProcessList } from "./lib/types";
import { setBridge } from "./test-setup";

const LABELS = {
  critical: "Essencial do Windows",
  protected: "Protegido pelo Windows",
  windows: "Componente do Windows",
  user_app: "Aplicativo do usuário",
  third_party: "Terceiros em segundo plano",
  unknown: "Sem informações suficientes",
};

function proc(over: Partial<ProcessInfo>): ProcessInfo {
  const category = over.category ?? "third_party";
  return {
    pid: 100, ppid: 4, create_time: 1, name: "app.exe", exe: "C:\\Program Files\\App\\app.exe",
    description: null, company: null, related_app: null,
    signature: { status: "Valid", status_text: "Válida", signer: "Fabricante", kind: "Embutida no arquivo" },
    cpu_percent: 1, memory_bytes: 100 * 2 ** 20, threads: 10, running_seconds: 600, owner: "Você (usuário atual)",
    has_window: false, services: [], category, category_label: LABELS[category], risk: "moderate",
    confidence: "high", provisional: false, flags: [], evidence: ["Executa em segundo plano, sem janela aberta."],
    recommendation: "Avalie se reconhece o programa.", termination: { allowed: true, reason: "Pode ser fechado ou encerrado." }, owner_category: "current_user",
    ...over,
  };
}

function list(processes: ProcessInfo[]): ProcessList {
  const by = Object.fromEntries(Object.keys(LABELS).map((k) => [k, processes.filter((p) => p.category === k).length]));
  return {
    t: 1, processes,
    summary: {
      total: processes.length, by_category: by as ProcessList["summary"]["by_category"], category_labels: LABELS,
      high_usage: processes.filter((p) => p.flags.includes("high_usage")).length, attention: 0,
    },
    signatures_pending: 0, details_denied: 0, cpu_note: "", memory_note: "",
  };
}

const BASE = [
  proc({ pid: 4, name: "System", exe: null, category: "critical", cpu_percent: 0.5, memory_bytes: 1e6, risk: "protected",
    termination: { allowed: false, reason: "Bloqueado: processo essencial ou protegido do Windows." } }),
  proc({ pid: 200, name: "chrome.exe", category: "user_app", cpu_percent: 30, memory_bytes: 2e9, has_window: true, flags: ["high_usage"] }),
  proc({ pid: 300, name: "updater.exe", category: "third_party", cpu_percent: null, memory_bytes: 5e7,
    services: [{ name: "UpdSvc", display_name: "Serviço de Atualização" }],
    termination: { allowed: false, service: true, reason: "Hospeda serviço(s) do Windows: para parar, use a tela Serviços." } }),
];

function engine(responses: ProcessList[]) {
  let i = 0;
  const call = vi.fn(async (method: unknown, params?: unknown) => {
    if (method === "plan.create") return { ok: true, result: planFor(params as { items: { type: string }[] }) };
    if (method === "plan.cancel") return { ok: true, result: {} };
    if (method !== "processes.list") throw new Error(`método inesperado ${String(method)}`);
    return { ok: true, result: responses[Math.min(i++, responses.length - 1)] };
  });
  setBridge(call);
  return call;
}

function planFor(p: { items: { type: string }[] }) {
  const type = p.items[0].type;
  return {
    plan: {
      id: 4, status: "draft", source: "processes", content_hash: "0123456789abcdef0123", created_at: "", draft_expires_at: "",
      requires_admin: 0, estimated_bytes: 0, rejected: [], needs_phrase: [], authorized_at: null, finished_at: null,
      items: [{ id: 1, position: 0, operation_type: type, target: {}, risk: "low", requires_admin: false, needs_phrase: false,
        confirm_phrase: null, recommendation_id: null, operation: null,
        display: { name: "chrome.exe", what: type === "process.close" ? "Pedir para chrome.exe fechar." : "Encerrar chrome.exe imediatamente." } }],
    },
    rejected: [],
  };
}

const bodyRows = () => screen.getAllByRole("row").slice(1);
const names = () => bodyRows().map((r) => within(r).getAllByRole("cell")[0].textContent ?? "");

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("tela de processos", () => {
  it("atualiza a cada 3 s e pausa quando a janela é minimizada", async () => {
    const call = engine([list(BASE)]);
    render(<Processes />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(call).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(call).toHaveBeenCalledTimes(2);

    act(() => void window.dispatchEvent(new CustomEvent("wop:visibility", { detail: "hidden" })));
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(call).toHaveBeenCalledTimes(2);
    expect(screen.getByText(/pausada/)).toBeInTheDocument();

    act(() => void window.dispatchEvent(new CustomEvent("wop:visibility", { detail: "visible" })));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(call).toHaveBeenCalledTimes(3);
  });

  it("ordena por CPU (maior primeiro, sem valor no fim) e por nome ao clicar", async () => {
    engine([list(BASE)]);
    render(<Processes />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(names()[0]).toMatch(/^chrome\.exe/);
    expect(names()[2]).toMatch(/^updater\.exe/);

    fireEvent.click(screen.getByRole("button", { name: "Processo" }));
    expect(names().map((n) => n.trim())).toEqual(["chrome.exe", "System", "updater.exe"]);
  });

  it("filtra por categoria e busca por serviço", async () => {
    engine([list(BASE)]);
    render(<Processes />);
    await act(() => vi.advanceTimersByTimeAsync(50));

    fireEvent.click(screen.getByRole("button", { name: /Essencial do Windows/ }));
    expect(bodyRows()).toHaveLength(1);
    expect(names()[0]).toMatch(/^System/);

    fireEvent.click(screen.getByRole("button", { name: /^Todos/ }));
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "atualização" } });
    expect(bodyRows()).toHaveLength(1);
    expect(names()[0]).toMatch(/^updater/);

    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "nada-assim" } });
    expect(screen.getByText(/Nenhum processo corresponde/)).toBeInTheDocument();
  });

  it("processo protegido: painel mostra evidências e não oferece encerrar", async () => {
    engine([list(BASE)]);
    render(<Processes />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("System"))!);

    const panel = screen.getByRole("complementary", { name: /Detalhes de System/ });
    expect(within(panel).getByText(/Bloqueado: processo essencial/)).toBeInTheDocument();
    expect(within(panel).getByText(/acesso negado pelo Windows/)).toBeInTheDocument();
    // único botão do painel é fechar; nenhum botão de encerrar em toda a tela
    expect(within(panel).getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Fechar detalhes"]);
    expect(screen.queryByRole("button", { name: /encerrar|finalizar|matar/i })).toBeNull();
  });

  it("avisa quando o processo selecionado foi encerrado", async () => {
    engine([list(BASE), list(BASE.filter((p) => p.pid !== 300))]);
    render(<Processes />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("updater"))!);
    expect(screen.getByText("Serviço de Atualização")).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(screen.getByRole("status")).toHaveTextContent(/foi encerrado/);
    expect(screen.getByRole("complementary", { name: /Detalhes de updater/ })).toBeInTheDocument();
  });

  it("aplicativo com janela: Fechar e Encerrar à força abrem a revisão com o alvo exato", async () => {
    const call = engine([list(BASE)]);
    render(<Processes />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("chrome"))!);
    const panel = screen.getByRole("complementary", { name: /Detalhes de chrome/ });
    expect(within(panel).getByText(/Prefira Fechar/)).toBeInTheDocument();
    expect(within(panel).queryByText(/UAC/)).toBeNull();
    fireEvent.click(within(panel).getByRole("button", { name: "Fechar…" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    const sent = call.mock.calls.find((c) => c[0] === "plan.create")![1];
    expect(sent).toEqual({ items: [{ type: "process.close", target: { pid: 200, create_time: 1, exe: "C:\\Program Files\\App\\app.exe", name: "chrome.exe" } }], source: "processes" });
    const dialog = screen.getByRole("dialog", { name: "Fechar chrome.exe" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Fechar sem executar" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    fireEvent.click(within(panel).getByRole("button", { name: "Encerrar à força…" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(call.mock.calls.filter((c) => c[0] === "plan.create")[1][1]).toMatchObject({ items: [{ type: "process.terminate" }] });
    expect(screen.getByRole("dialog", { name: "Encerrar à força: chrome.exe" })).toBeInTheDocument();
    expect(call.mock.calls.some((c) => c[0] === "plan.authorize" || c[0] === "plan.execute")).toBe(false);
  });

  it("processo que hospeda serviço leva à tela Serviços; de outra conta avisa do UAC", async () => {
    const other = proc({ pid: 500, name: "helper.exe", owner: "Outro usuário", owner_category: "other_user" });
    engine([list([...BASE, other])]);
    const nav = vi.fn();
    render(<Processes onNavigate={nav} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("updater"))!);
    let panel = screen.getByRole("complementary", { name: /Detalhes de updater/ });
    expect(within(panel).queryByRole("button", { name: /Encerrar|Fechar…/ })).toBeNull();
    fireEvent.click(within(panel).getByRole("button", { name: "Abrir Serviços do Windows" }));
    expect(nav).toHaveBeenCalledWith("services");
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("helper"))!);
    panel = screen.getByRole("complementary", { name: /Detalhes de helper/ });
    expect(panel).toHaveTextContent(/outra conta: o Windows pede permissão de administrador \(UAC\)/);
    expect(within(panel).queryByRole("button", { name: "Fechar…" })).toBeNull();  // sem janela
    expect(within(panel).getByRole("button", { name: "Encerrar à força…" })).toBeInTheDocument();
  });

  it("erro do motor aparece sem dados inventados", async () => {
    setBridge(vi.fn(async () => ({ ok: false, error: { code: -32603, message: "Falha X." } })));
    render(<Processes />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("alert")).toHaveTextContent("Falha X.");
    expect(screen.queryAllByRole("row")).toHaveLength(1); // só o cabeçalho
  });
});
