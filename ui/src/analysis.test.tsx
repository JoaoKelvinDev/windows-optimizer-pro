import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Finding, LiveScan, ScanDetail, ScanListItem } from "./lib/types";
import { Analysis } from "./pages/Analysis";
import { Dashboard } from "./pages/Dashboard";
import { setBridge } from "./test-setup";

function finding(over: Partial<Finding>): Finding {
  return {
    id: 1, module: "startup", target_type: "startup_item", target_id: "x", classification: "Aplicativo", risk: "low",
    confidence: "high", evidence: ["Origem: Registro (Run)."], title: "Inicia com o Windows: Steam",
    detail: "Pode ser avaliado.", kind: "opportunity", screen: "startup", ...over,
  };
}

const LIST: ScanListItem[] = [
  { id: 2, started_at: "2026-12-02T15:00:00+00:00", finished_at: "2026-12-02T15:00:30+00:00", status: "partial",
    options: { include_storage: false }, summary: { findings: 3, findings_by_kind: { attention: 1, opportunity: 2 }, steps: {} } },
  { id: 1, started_at: "2026-12-01T15:00:00+00:00", finished_at: "2026-12-01T15:00:30+00:00", status: "completed",
    options: { include_storage: true }, summary: { findings: 0, findings_by_kind: {}, steps: {} } },
];

const DETAIL: ScanDetail = {
  ...LIST[0],
  system: { os: "Windows 11 Home", version: "26H2", ram_bytes: 16 * 1024 ** 3 },
  errors: [{ step: "apps", error: "PowerShell indisponível." }],
  steps: [
    { id: "system", status: "completed", duration_ms: 300, error: null, summary: null },
    { id: "apps", status: "partial", duration_ms: 1500, error: "PowerShell indisponível.", summary: { total: 95 } },
    { id: "startup", status: "completed", duration_ms: 700, error: null, summary: { total: 23, enabled: 4 } },
    { id: "cleanup", status: "completed", duration_ms: 600, error: null, summary: { recoverable_bytes: 3 * 1024 ** 3, by_risk: {} } },
  ],
  findings: [
    finding({ id: 1, kind: "attention", title: "Processo merece atenção: svchost.exe", module: "processes", screen: "processes", risk: "unknown" }),
    finding({ id: 2 }),
    finding({ id: 3, title: "Serviço sem arquivo: mysql", module: "services", screen: "services" }),
  ],
};

function engine(over: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  const handlers: Record<string, (p: Record<string, unknown>) => unknown> = {
    "scan.status": () => ({ state: "none" }),
    "scan.list": () => ({ scans: LIST }),
    "scan.get": (p) => (p.scan_id === 2 ? DETAIL : { ...DETAIL, ...LIST[1], findings: [], errors: [] }),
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

describe("tela de análise completa", () => {
  it("mostra a última análise, contagens por tipo, aviso de parcial e etapas", async () => {
    engine();
    render(<Analysis />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const result = screen.getByRole("region", { name: "Resultado da análise" });
    expect(result).toHaveTextContent(/Parcial/);
    expect(result).toHaveTextContent(/Algumas etapas não terminaram por completo/);
    expect(result).toHaveTextContent(/Merecem atenção1/);
    expect(result).toHaveTextContent(/Podem ser avaliados2/);
    expect(within(result).getByText("PowerShell indisponível.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Merecem atenção" })).toHaveTextContent(/svchost\.exe.*risco de agir: não determinado/);
  });

  it("inicia com ou sem armazenamento, acompanha etapas e recarrega ao terminar", async () => {
    let live: LiveScan = { state: "none" };
    const running: LiveScan = { scan_id: 3, state: "running", elapsed_s: 2, options: { include_storage: true }, steps: [
      { id: "system", label: "Sistema e hardware", status: "completed", duration_ms: 300, error: null, summary: null },
      { id: "signatures", label: "Assinaturas digitais", status: "running", duration_ms: null, error: null, summary: null, detail: "12 arquivo(s) em verificação…" },
      { id: "findings", label: "Consolidação dos achados", status: "pending", duration_ms: null, error: null, summary: null },
    ] };
    const call = engine({
      "scan.status": () => live,
      "scan.start": (p) => ((live = running), { ...running, options: { include_storage: p.include_storage as boolean } }),
    });
    render(<Analysis />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("checkbox", { name: /Incluir análise do armazenamento/ }));
    fireEvent.click(screen.getByRole("button", { name: /Iniciar análise completa/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "scan.start")[0][1]).toEqual({ include_storage: true });
    const box = screen.getByRole("region", { name: "Análise em andamento" });
    expect(box).toHaveTextContent(/1 de 3 etapas/);
    expect(box).toHaveTextContent(/12 arquivo\(s\) em verificação/);

    live = { ...running, state: "completed" };
    const listsBefore = calls(call, "scan.list").length;
    await act(() => vi.advanceTimersByTimeAsync(1000));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "scan.list").length).toBe(listsBefore + 1);
    expect(calls(call, "scan.get").at(-1)![1]).toEqual({ scan_id: 3 });
  });

  it("usa o padrão de Configurações para incluir o armazenamento (5C)", async () => {
    const call = engine({ "settings.get_all": () => ({ "dashboard.refresh_seconds": 2, "scan.include_storage": true }),
                          "scan.start": () => ({ scan_id: 9, state: "running", elapsed_s: 0, options: { include_storage: true }, steps: [] }) });
    render(<Analysis />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("checkbox", { name: /Incluir análise do armazenamento/ })).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: /Iniciar análise completa/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "scan.start")[0][1]).toEqual({ include_storage: true });
  });

  it("cancelar chama o motor", async () => {
    const running: LiveScan = { scan_id: 3, state: "running", steps: [{ id: "a", label: "A", status: "running", duration_ms: null, error: null, summary: null }] };
    const call = engine({ "scan.status": () => running, "scan.cancel": () => ({ cancelling: true }) });
    render(<Analysis />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Cancelar/ }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(calls(call, "scan.cancel")).toHaveLength(1);
  });

  it("achado leva à tela do módulo", async () => {
    engine();
    const nav = vi.fn();
    render(<Analysis onNavigate={nav} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(within(screen.getByRole("region", { name: "Merecem atenção" })).getByRole("button", { name: /Ver em Processos/ }));
    expect(nav).toHaveBeenCalledWith("processes");
  });

  it("histórico permite abrir uma análise anterior", async () => {
    const call = engine();
    render(<Analysis />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const hist = screen.getByRole("region", { name: "Análises anteriores" });
    fireEvent.click(within(hist).getAllByRole("button")[1]);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "scan.get").at(-1)![1]).toEqual({ scan_id: 1 });
    expect(screen.getByText(/Nenhum item merece atenção ou avaliação/)).toBeInTheDocument();
  });

  it("nenhum botão de limpar, encerrar, desativar ou desinstalar", async () => {
    engine();
    render(<Analysis />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.queryByRole("button", { name: /limpar|excluir|encerrar|desativar|desinstalar|corrigir|otimizar/i })).toBeNull();
  });

  it("sem nenhuma análise ainda, explica", async () => {
    engine({ "scan.list": () => ({ scans: [] }) });
    render(<Analysis />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Nenhuma análise completa foi feita ainda/)).toBeInTheDocument();
  });
});

describe("dashboard: última análise completa", () => {
  function dashEngine(scans: ScanListItem[]) {
    setBridge(vi.fn(async (method: unknown, params?: unknown) => {
      const map: Record<string, unknown> = {
        "settings.get_all": { "dashboard.refresh_seconds": 2 }, "metrics.history": { points: [] },
        "scan.list": { scans }, "report.get": DETAIL,
      };
      if (method === "metrics.sample" || method === "system.info") return new Promise(() => {});
      void params;
      return { ok: true, result: map[method as string] };
    }));
  }

  it("mostra data, achados e contagens de apps e inicialização registradas", async () => {
    dashEngine(LIST);
    const nav = vi.fn();
    render(<Dashboard onNavigate={nav} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const card = screen.getByRole("region", { name: "Última análise completa" });
    expect(card).toHaveTextContent(/1 merecem atenção · 2 podem ser avaliados · análise parcial/);
    expect(card).toHaveTextContent(/Aplicativos instalados95/);
    expect(card).toHaveTextContent(/Programas na inicialização4ativados/);
    expect(card).toHaveTextContent(/Espaço recuperável3 GB/);
    fireEvent.click(within(card).getByRole("button", { name: /Ver resultado/ }));
    expect(nav).toHaveBeenCalledWith("analysis");
    fireEvent.click(within(card).getByRole("button", { name: /ver na Limpeza/ }));
    expect(nav).toHaveBeenCalledWith("cleanup");
  });

  it("sem análise, não inventa números", async () => {
    dashEngine([]);
    render(<Dashboard onNavigate={vi.fn()} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const card = screen.getByRole("region", { name: "Última análise completa" });
    expect(card).toHaveTextContent(/Nenhuma análise completa feita ainda/);
    expect(card).toHaveTextContent(/Aplicativos instalados—aparece após uma análise completa/);
    expect(card).toHaveTextContent(/Espaço recuperável—aparece após uma análise completa/);
  });
});
