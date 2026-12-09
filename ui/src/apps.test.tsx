import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { formatDate } from "./lib/format";
import type { AppList, InstalledApp } from "./lib/types";
import { Apps } from "./pages/Apps";
import { setBridge } from "./test-setup";

const LABELS = {
  third_party: "Aplicativo de terceiros",
  microsoft: "Aplicativo da Microsoft",
  windows: "Componente do Windows",
  runtime: "Runtime ou biblioteca",
  driver: "Driver ou software de hardware",
};
const GB = 1024 ** 3;

function app(over: Partial<InstalledApp>): InstalledApp {
  const category = over.category ?? "third_party";
  return {
    id: over.name ?? "x", source: "registry", name: "App", publisher: "Fabricante", version: "1.0",
    install_date: "2026-11-02", install_date_source: "InstallDate (Registro)",
    location: "c:\\program files\\app", location_source: "InstallLocation", scope: "machine", architecture: "64 bits",
    uninstall: { kind: "exe", label: "Desinstalador do fabricante", command: '"C:\\Program Files\\App\\unins000.exe"' },
    registry_key: "HKLM\\X", non_removable: false, category, category_label: LABELS[category], type: "Programa tradicional",
    size: { status: "ok", bytes: 100 * 1024 ** 2, files: null, source: "Informado pelo instalador (pode estar desatualizado)", reason: null },
    services: [], startup: [], evidence: ["Fabricante registrado: Fabricante."], recommendation: "Recomendação de teste.", removal_note: null,
    ...over,
  };
}

function list(apps: InstalledApp[], over: Partial<AppList> = {}): AppList {
  const by = Object.fromEntries(Object.keys(LABELS).map((k) => [k, apps.filter((a) => a.category === k).length]));
  const sized = apps.filter((a) => a.size.status === "ok");
  return {
    apps,
    summary: {
      total: apps.length, by_category: by as AppList["summary"]["by_category"], category_labels: LABELS,
      with_services: apps.filter((a) => a.services.length).length,
      with_startup: apps.filter((a) => a.startup.some((x) => x.enabled)).length,
      large: sized.filter((a) => (a.size.bytes ?? 0) >= GB).length,
      known_size_bytes: sized.reduce((t, a) => t + (a.size.bytes ?? 0), 0), known_size_count: sized.length,
    },
    large_threshold_bytes: GB, sizes_pending: 0, appx_error: null, hidden_system_packages: 39, services_error: null, startup_error: null,
    collected_at: 1, duration_ms: 1500,
    ...over,
  };
}

const BASE = [
  app({ name: "VALORANT", size: { status: "ok", bytes: 33 * GB, files: null, source: "Informado pelo instalador", reason: null } }),
  app({ name: "Git", install_date: "2025-11-19",
    startup: [{ name: "Git Tray", source_label: "Registro (Run)", status_label: "Ativado", enabled: true }] }),
  app({ name: "Steam", startup: [{ name: "Steam", source_label: "Registro (Run)", status_label: "Desativado", enabled: false }] }),
  app({ name: "Microsoft Visual C++ 2013", category: "runtime", publisher: "Microsoft Corporation", install_date: null,
    size: { status: "unavailable", bytes: null, files: null, source: null, reason: "O instalador não informou o tamanho nem a pasta de instalação." } }),
  app({ name: "PostgreSQL 18", services: [{ name: "pg18", display_name: "PostgreSQL Server 18" }],
    uninstall: { kind: "msi", label: "Windows Installer (MSI)", command: "MsiExec.exe /X{ABC}" } }),
  app({ name: "Configurações", category: "windows", source: "appx", uninstall: { kind: "none", label: "Não pode ser desinstalado (pacote do sistema)", command: null } }),
];

function engine(responses: Record<string, unknown[]>) {
  const counters: Record<string, number> = {};
  const call = vi.fn(async (method: unknown) => {
    const m = method as string;
    const queue = responses[m];
    if (!queue) throw new Error(`método inesperado ${m}`);
    const i = (counters[m] = (counters[m] ?? -1) + 1);
    return { ok: true, result: queue[Math.min(i, queue.length - 1)] };
  });
  setBridge(call);
  return call;
}

const bodyRows = () => screen.getAllByRole("row").slice(1);
const firstCells = () => bodyRows().map((r) => within(r).getAllByRole("cell")[0].textContent ?? "");
const calls = (c: ReturnType<typeof vi.fn>, m: string) => c.mock.calls.filter((x) => x[0] === m);

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("tela de aplicativos instalados", () => {
  it("carrega uma vez e não fica relendo quando não há tamanhos pendentes", async () => {
    const call = engine({ "apps.list": [list(BASE)] });
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(calls(call, "apps.list")).toHaveLength(1);
    expect(calls(call, "apps.list")[0][1]).toEqual({});
    expect(screen.getByText(/39 pacote\(s\) internos do Windows/)).toBeInTheDocument();
  });

  it("relê enquanto o motor mede pastas e para quando termina", async () => {
    const pendingApp = app({ name: "OBS", size: { status: "pending", bytes: null, files: null, source: null, reason: null } });
    const doneApp = app({ name: "OBS", size: { status: "ok", bytes: 455 * 1024 ** 2, files: 900, source: "Calculado a partir da pasta de instalação", reason: null } });
    const call = engine({ "apps.list": [list([pendingApp], { sizes_pending: 1 }), list([doneApp])] });
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText("calculando…")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByText("455 MB")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(calls(call, "apps.list")).toHaveLength(2);
  });

  it("botão Atualizar lista pede nova coleta ao motor", async () => {
    const call = engine({ "apps.list": [list(BASE)] });
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Atualizar lista/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "apps.list")[1][1]).toEqual({ refresh: true });
  });

  it("ordena por tamanho (sem valor no fim) e filtra maiores, runtimes e serviços", async () => {
    engine({ "apps.list": [list(BASE)] });
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(firstCells()[0]).toMatch(/^Configurações/); // padrão: nome

    fireEvent.click(screen.getByRole("button", { name: "Tamanho" }));
    expect(firstCells()[0]).toMatch(/^VALORANT/);
    expect(firstCells().at(-1)).toMatch(/^Microsoft Visual C\+\+/);

    fireEvent.click(screen.getByRole("button", { name: /^Maiores/ }));
    expect(firstCells()).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: /^Runtimes/ }));
    expect(firstCells()[0]).toMatch(/^Microsoft Visual C\+\+/);
    fireEvent.click(screen.getByRole("button", { name: /^Com serviços/ }));
    expect(firstCells()[0]).toMatch(/^PostgreSQL/);

    // só conta como "inicia com o Windows" quando a entrada está ativada
    fireEvent.click(screen.getByRole("button", { name: /^Com inicialização automática/ }));
    expect(firstCells().map((c) => c.split("Fabricante")[0])).toEqual(["Git"]);

    fireEvent.click(screen.getByRole("button", { name: /^Todos/ }));
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "postgresql server" } });
    expect(firstCells()).toHaveLength(1);
  });

  it("painel: Desinstalar… abre a revisão com o alvo exato; nada é executado sem confirmar", async () => {
    const plan = {
      id: 9, status: "draft", source: "apps", content_hash: "0123456789abcdef0123", created_at: "", draft_expires_at: "",
      requires_admin: 1, estimated_bytes: 0, rejected: [], needs_phrase: [], authorized_at: null, finished_at: null,
      items: [{ id: 1, position: 0, operation_type: "app.uninstall", target: {}, risk: "moderate", requires_admin: true, needs_phrase: false,
        confirm_phrase: null, recommendation_id: null, operation: null, display: { name: "PostgreSQL 18", what: "Abrir o Windows Installer." } }],
    };
    const call = engine({ "apps.list": [list(BASE)], "plan.create": [{ plan, rejected: [] }], "plan.cancel": [{}] });
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("PostgreSQL"))!);

    const panel = screen.getByRole("complementary", { name: /Detalhes de PostgreSQL/ });
    expect(within(panel).getByText("MsiExec.exe /X{ABC}")).toBeInTheDocument();
    expect(within(panel).getByText(/PostgreSQL Server 18/)).toBeInTheDocument();
    expect(panel).toHaveTextContent(/todos os usuários: o Windows pede permissão de administrador \(UAC\)/);
    fireEvent.click(within(panel).getByRole("button", { name: "Desinstalar…" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(calls(call, "plan.create")[0][1]).toEqual({ items: [{ type: "app.uninstall", target: { id: "PostgreSQL 18", name: "PostgreSQL 18" } }], source: "apps" });
    expect(screen.getByRole("dialog", { name: "Desinstalar PostgreSQL 18" })).toBeInTheDocument();
    expect(calls(call, "plan.authorize")).toHaveLength(0);
    expect(calls(call, "plan.execute")).toHaveLength(0);
  });

  it("runtime avisa do nome digitado; app da Store só oferece abrir as Configurações", async () => {
    const store = app({ name: "Spotify", source: "appx", scope: "user", uninstall: { kind: "settings", label: "Configurações do Windows › Aplicativos", command: null } });
    const call = engine({ "apps.list": [list([...BASE, store])], "apps.open_settings": [{ opened: "ms-settings:appsfeatures" }] });
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("Microsoft Visual"))!);
    expect(screen.getByRole("complementary", { name: /Detalhes de Microsoft Visual/ })).toHaveTextContent(/pede o nome digitado/);

    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("Spotify"))!);
    const panel = screen.getByRole("complementary", { name: /Detalhes de Spotify/ });
    expect(within(panel).queryByRole("button", { name: /Desinstalar/ })).toBeNull();
    fireEvent.click(within(panel).getByRole("button", { name: /Abrir Configurações/ }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(calls(call, "apps.open_settings")).toHaveLength(1);
    expect(calls(call, "apps.open_settings")[0][1]).toEqual({});
  });

  it("app que não pode ser desinstalado não oferece botão no painel", async () => {
    engine({ "apps.list": [list(BASE)] });
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("Configurações"))!);
    const panel = screen.getByRole("complementary", { name: /Detalhes de Configurações/ });
    expect(within(panel).getByText(/Não pode ser desinstalado/)).toBeInTheDocument();
    expect(within(panel).getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Fechar detalhes"]);
  });

  it("tamanho não calculável mostra o motivo, não um número", async () => {
    engine({ "apps.list": [list(BASE)] });
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(bodyRows().find((r) => r.textContent?.startsWith("Microsoft Visual"))!);
    expect(screen.getByRole("complementary")).toHaveTextContent(/Não calculável\. O instalador não informou/);
  });

  it("erro do motor aparece sem dados inventados", async () => {
    setBridge(vi.fn(async () => ({ ok: false, error: { code: -32603, message: "Falha Y." } })));
    render(<Apps />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("alert")).toHaveTextContent("Falha Y.");
    expect(screen.queryAllByRole("row")).toHaveLength(1);
  });

  it("formata datas ISO sem deslocamento de fuso", () => {
    expect(formatDate("2026-11-02")).toBe("02/11/2026");
    expect(formatDate("lixo")).toBe("—");
  });
});
