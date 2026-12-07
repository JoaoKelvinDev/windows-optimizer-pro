import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Plan, RecentOperation, ServiceInfo, ServiceList } from "./lib/types";
import { Services } from "./pages/Services";
import { setBridge } from "./test-setup";

const CLS = { essential: "Essencial", important: "Importante", optional: "Opcional", third_party: "De terceiros", unknown: "Desconhecido" };

function svc(over: Partial<ServiceInfo>): ServiceInfo {
  const cls = over.class ?? "important";
  const running = (over.state ?? "running") === "running";
  return {
    name: "Svc", display_name: over.name ?? "Svc", description: "Descrição.", state: "running", state_label: running ? "Em execução" : "Parado",
    start_type: "auto", start_label: "Automático", triggered: false, pid: running ? 100 : null,
    binpath: "C:\\Windows\\System32\\svchost.exe -k netsvcs", exe: "c:\\windows\\system32\\svchost.exe", service_dll: null,
    file: "c:\\windows\\system32\\x.dll", file_exists: true, shared_process: true, account: "Sistema Local (LocalSystem)",
    per_user: false, template: null, dependencies: [], dependents: [], config_denied: false,
    publisher: "Microsoft Corporation", file_description: null,
    signature: { status: "Valid", status_text: "Válida", signer: "Microsoft Windows", kind: null },
    class: cls, class_label: CLS[cls], role: null, confidence: "high", provisional: false, flags: [],
    evidence: ["Arquivo assinado por \"Microsoft Windows\"."], recommendation: "Recomendação de teste.",
    change: { level: "not_recommended", reason: "Sem justificativa, não modificar.", restore: "O estado anterior é registrado para restaurar." },
    running: running ? { pid: 100, memory_bytes: 40 * 1024 ** 2, cpu_percent: 0.2, shared_with: 3 } : null,
    ...over,
  };
}

function list(items: ServiceInfo[], over: Partial<ServiceList> = {}): ServiceList {
  const by = Object.fromEntries(Object.keys(CLS).map((k) => [k, items.filter((i) => i.class === k).length]));
  return {
    items,
    summary: {
      total: items.length, running: items.filter((i) => i.state === "running").length,
      stopped: items.filter((i) => i.state === "stopped").length,
      by_class: by as ServiceList["summary"]["by_class"], class_labels: CLS, by_start: {},
      third_party_running: 0, attention: 0, per_user: 0,
    },
    signatures_pending: 0, denied: ["McmSvc"], collected_at: 1, duration_ms: 1100,
    memory_note: "Serviços no mesmo processo dividem a memória.",
    ...over,
  };
}

const BASE = [
  svc({ name: "RpcSs", display_name: "Chamada de Procedimento Remoto (RPC)", class: "essential",
    dependents: ["Dnscache"], change: { level: "blocked", reason: "Essencial: não modificar.", restore: "x" } }),
  svc({ name: "Dnscache", display_name: "Cliente DNS", dependencies: [{ name: "RpcSs", kind: "service", exists: true },
    { name: "NetworkProvider", kind: "group", exists: null }, { name: "Fantasma", kind: "service", exists: false }] }),
  svc({ name: "Fax", display_name: "Fax", class: "optional", state: "stopped", start_type: "manual", start_label: "Manual",
    change: { level: "evaluate", reason: "Pode ser avaliado. Só é necessário para enviar fax.", restore: "Registro para restaurar." } }),
  svc({ name: "NVDisplay", display_name: "NVIDIA Display Container", class: "third_party", publisher: "NVIDIA Corporation", shared_process: false,
    running: { pid: 900, memory_bytes: 300 * 1024 ** 2, cpu_percent: null, shared_with: 0 } }),
  svc({ name: "mysql", display_name: "mysql", class: "unknown", state: "stopped", start_type: "disabled", start_label: "Desativado",
    flags: ["missing_file"], file_exists: false, change: { level: "investigate", reason: "Investigue.", restore: "x" } }),
];

interface Extra {
  recent?: RecentOperation[];
  create?: (params: Record<string, unknown>) => unknown;
}

function engine(responses: ServiceList[], extra: Extra = {}) {
  let n = 0;
  const call = vi.fn(async (method: unknown, params?: unknown) => {
    const p = (params ?? {}) as Record<string, unknown>;
    if (method === "services.list") return { ok: true, result: responses[Math.min(n++, responses.length - 1)] };
    if (method === "operation.recent") return { ok: true, result: { operations: extra.recent ?? [], admin: false } };
    if (method === "plan.create" && extra.create) return { ok: true, result: extra.create(p) };
    if (method === "operation.revert") return { ok: true, result: { reverted: true } };
    if (method === "plan.cancel") return { ok: true, result: {} };
    throw new Error(`método inesperado ${String(method)}`);
  });
  setBridge(call);
  return call;
}

const calls = (call: ReturnType<typeof engine>, method: string) => call.mock.calls.filter((c) => c[0] === method);

function plan(type: string, what: string): Plan {
  return {
    id: 9, status: "draft", source: "services", content_hash: "abcdef0123456789abcdef", created_at: "", expires_at: "",
    requires_admin: 1, estimated_bytes: 0, rejected: [],
    items: [{ id: 1, position: 0, operation_type: type, target: {}, fingerprint: {}, risk: "moderate", requires_admin: true,
      needs_phrase: false, confirm_phrase: null, display: { name: "Fax", path: "Fax", what }, operation: null }],
  } as unknown as Plan;
}

const bodyRows = () => screen.getAllByRole("row").slice(1);
const names = () => bodyRows().map((r) => within(r).getAllByRole("cell")[0].querySelector(".font-mono")?.textContent ?? "");
const chip = (group: RegExp, label: RegExp) =>
  fireEvent.click(within(screen.getByRole("group", { name: group })).getByRole("button", { name: label }));

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("tela de serviços", () => {
  it("mostra resumo, serviços negados e aviso de drivers; não relê sem pendências", async () => {
    const call = engine([list(BASE)]);
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/5 serviços: 3 em execução e 2 parados/)).toBeInTheDocument();
    expect(screen.getByText(/negou acesso à configuração de 1 serviço/)).toBeInTheDocument();
    expect(screen.getByText(/Drivers de kernel não aparecem/)).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(calls(call, "services.list")).toHaveLength(1);
  });

  it("filtros de classe e de estado se combinam", async () => {
    engine([list(BASE)]);
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    chip(/classe/, /^Essencial/);
    expect(names()).toEqual(["RpcSs"]);
    chip(/classe/, /^Todas/);
    chip(/estado/, /^Parados/);
    expect(names().sort()).toEqual(["Fax", "mysql"]);
    chip(/classe/, /^Opcional/);
    expect(names()).toEqual(["Fax"]);
    chip(/classe/, /^Todas/);
    chip(/estado/, /^Merecem atenção/);
    expect(names()).toEqual(["mysql"]);
    chip(/estado/, /^De terceiros em execução/);
    expect(names()).toEqual(["NVDisplay"]);
  });

  it("ordena por memória do processo, com parados no fim", async () => {
    engine([list(BASE)]);
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: "Memória do processo" }));
    expect(names()[0]).toBe("NVDisplay");
    expect(names().slice(-2).sort()).toEqual(["Fax", "mysql"]);
  });

  it("painel navega pelas dependências e dependentes", async () => {
    engine([list(BASE)]);
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.includes("Cliente DNS"))!);
    let panel = screen.getByRole("complementary", { name: /Detalhes de Cliente DNS/ });
    expect(within(panel).getByText(/Grupo de serviços “NetworkProvider”/)).toBeInTheDocument();
    expect(within(panel).getByText(/Fantasma \(não instalado\)/)).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: /Chamada de Procedimento Remoto/ }));
    panel = screen.getByRole("complementary", { name: /Detalhes de Chamada de Procedimento Remoto/ });
    expect(within(panel).getByText("Serviços que dependem dele (1)")).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: /Cliente DNS/ }));
    expect(screen.getByRole("complementary", { name: /Detalhes de Cliente DNS/ })).toBeInTheDocument();
  });

  it("essencial mostra 'Não modificar' sem texto de restauração; processo compartilhado é explicado", async () => {
    engine([list(BASE)]);
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.includes("RpcSs"))!);
    const panel = screen.getByRole("complementary");
    expect(panel).toHaveTextContent("Alteração: Não modificar");
    expect(panel).not.toHaveTextContent(/restaurar/);
    expect(panel).toHaveTextContent(/PID 100 · 40 MB de RAM · 0,2% da CPU · dividido com mais 3 serviço\(s\)/);
  });

  it("essenciais, importantes e desconhecidos não têm botões de alteração", async () => {
    engine([list(BASE)]);
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const ACTION = /^(iniciar|parar|revisar mudança|restaurar)/i;
    for (const [name, why] of [["RpcSs", /Essencial do Windows/], ["Dnscache", /Importante para o Windows/]] as const) {
      fireEvent.click(bodyRows().find((r) => r.textContent?.includes(name))!);
      const panel = screen.getByRole("complementary");
      expect(within(panel).getByRole("region", { name: "Alterar serviço" })).toHaveTextContent(why);
      expect(within(panel).queryByRole("button", { name: ACTION })).toBeNull();
      expect(within(panel).queryByRole("combobox")).toBeNull();
    }
  });

  it("órfão desconhecido (arquivo sumiu) pode ser alterado; desativado não oferece Iniciar", async () => {
    engine([list(BASE)]);
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.includes("mysql"))!);
    const panel = screen.getByRole("complementary");
    const opts = within(panel).getAllByRole("option").map((o) => o.textContent);
    expect(opts).not.toContain("Desativado");
    expect(within(panel).queryByRole("button", { name: /^Iniciar/ })).toBeNull();
  });

  it("mudar inicialização abre a revisão com aviso de UAC; nada muda antes de confirmar", async () => {
    let sent: Record<string, unknown> | null = null;
    const call = engine([list(BASE)], {
      create: (p) => { sent = p; return { plan: plan("service.set_start_type", "Mudar a inicialização de Manual para Desativado."), rejected: [] }; },
    });
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.includes("Fax"))!);
    const panel = screen.getByRole("complementary");
    expect(panel).toHaveTextContent(/Exige administrador/);
    const revisar = within(panel).getByRole("button", { name: "Revisar mudança…" });
    expect(revisar).toBeDisabled();
    fireEvent.change(within(panel).getByRole("combobox", { name: "Novo tipo de inicialização" }), { target: { value: "disabled" } });
    fireEvent.click(revisar);
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(sent).toEqual({ items: [{ type: "service.set_start_type", target: { name: "Fax", start_type: "disabled" } }], source: "services" });
    const dialog = screen.getByRole("dialog", { name: "Serviço: Fax" });
    expect(dialog).toHaveTextContent("Mudar a inicialização de Manual para Desativado.");
    fireEvent.click(within(dialog).getByRole("button", { name: /Continuar para a confirmação final/ }));
    expect(within(dialog).getByRole("note", { name: "Permissão de administrador" })).toHaveTextContent(/1 item vai pedir permissão de administrador \(UAC\)/);
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls(call, "plan.authorize")).toHaveLength(0);
    expect(calls(call, "plan.execute")).toHaveLength(0);
  });

  it("Iniciar pede plano service.start; recusa do motor aparece como aviso", async () => {
    engine([list(BASE)], { create: () => ({ plan: null, rejected: [{ reason: "Depende de serviços parados: X.", display: {} }] }) });
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.includes("Fax"))!);
    fireEvent.click(within(screen.getByRole("complementary")).getByRole("button", { name: "Iniciar…" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(screen.getByRole("status")).toHaveTextContent("Depende de serviços parados: X.");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("alteração feita pelo aplicativo pode ser restaurada e a lista é relida", async () => {
    const rec: RecentOperation = {
      operation_id: 41, operation_type: "service.set_start_type", finished_at: "2026-12-07T12:00:00+00:00",
      target: { name: "NVDisplay", start_type: "manual" }, display: {}, original: { start_type: "auto", state: "running" },
      state_after: { start_type: "manual", state: "running" }, requires_admin: true,
    };
    const call = engine([list(BASE)], { recent: [rec] });
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.includes("Fax"))!);
    expect(within(screen.getByRole("complementary")).queryByRole("button", { name: /Restaurar/ })).toBeNull();
    fireEvent.click(bodyRows().find((r) => r.textContent?.includes("NVDisplay"))!);
    const panel = screen.getByRole("complementary");
    expect(panel).toHaveTextContent(/Antes: Automático, em execução/);
    fireEvent.click(within(panel).getByRole("button", { name: /Restaurar configuração anterior/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "operation.revert")[0][1]).toEqual({ operation_id: 41 });
    expect(calls(call, "services.list").at(-1)![1]).toEqual({ refresh: true });
    expect(screen.getByRole("status")).toHaveTextContent("Configuração anterior restaurada.");
  });

  it("busca por descrição e arquivo; Atualizar lista pede nova coleta", async () => {
    const call = engine([list(BASE)]);
    render(<Services />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "nvidia" } });
    expect(names()).toEqual(["NVDisplay"]);
    fireEvent.click(screen.getByRole("button", { name: /Atualizar lista/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "services.list")[1][1]).toEqual({ refresh: true });
  });
});
