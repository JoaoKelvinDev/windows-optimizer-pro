import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HealthIndex, Recommendation, ScanComparison, ScanDetail, ScanListItem } from "./lib/types";
import { Dashboard } from "./pages/Dashboard";
import { Reports } from "./pages/Reports";
import { setBridge } from "./test-setup";

const HEALTH: HealthIndex = {
  score: 78, band: "fair", band_label: "Atenção leve", methodology_version: 1, partial: true, not_evaluated: ["Estabilidade"],
  dimensions: [
    { id: "stability", label: "Estabilidade", max: 30, penalty: 0, evaluated: false, reason: "Os logs de eventos do Windows não puderam ser lidos.", items: [] },
    { id: "performance", label: "Desempenho", max: 25, penalty: 10, evaluated: true, reason: null,
      items: [{ points: 10, reason: "CPU ocupada por muito tempo (prioridade 1: 10 pontos)." }] },
    { id: "storage", label: "Armazenamento", max: 20, penalty: 12, evaluated: true, reason: null,
      items: [{ points: 12, reason: "C:\\ (Windows): 40,0 GB livres (8%); abaixo de 10% ou 5 GB." }] },
    { id: "integrity", label: "Integridade dos itens", max: 15, penalty: 0, evaluated: true, reason: null, items: [] },
    { id: "maintenance", label: "Manutenção", max: 10, penalty: 0, evaluated: true, reason: null, items: [] },
  ],
  not_covered: ["temperatura", "proteção antivírus"],
};

function rec(id: number, over: Partial<Recommendation> = {}): Recommendation {
  return {
    id, finding_id: id, module: "startup", target_id: `run:${id}`, action: `Desativar a inicialização automática de App${id}`,
    reason: "O programa abre sozinho a cada início do Windows.", benefit: "Pode deixar o início mais rápido. O ganho não foi medido.",
    side_effects: "O programa não abrirá sozinho.", reversible: true, reversal: "Reativar na tela Inicialização.", requires_admin: false,
    priority: 3, priority_label: "baixa", risk: "low", confidence: "high", evidence: [`Origem: Run ${id}.`],
    current_state: "Ativado", target_state: "Desativado", how: "app", how_label: "Pelo aplicativo, na Fase 4 (seleção + dupla confirmação)",
    screen: "startup", title: null, ...over,
  };
}

const LIST: ScanListItem[] = [
  { id: 5, started_at: "2026-12-03T15:00:00+00:00", finished_at: "2026-12-03T15:01:40+00:00", status: "completed",
    options: { include_storage: false }, summary: { findings: 1, findings_by_kind: { opportunity: 1 }, steps: {} }, health_score: 78 },
  { id: 4, started_at: "2026-12-01T15:00:00+00:00", finished_at: "2026-12-01T15:01:00+00:00", status: "completed",
    options: { include_storage: false }, summary: { findings: 0, findings_by_kind: {}, steps: {} }, health_score: null },
  { id: 3, started_at: "2026-11-30T15:00:00+00:00", finished_at: "2026-11-30T15:01:00+00:00", status: "completed",
    options: { include_storage: false }, summary: { findings: 2, findings_by_kind: {}, steps: {} }, health_score: 70 },
];

const DETAIL: ScanDetail = {
  ...LIST[0],
  system: { os: "Windows 11 Home", version: "26H2", build: "26300", cpu: "Ryzen", ram_bytes: 16 * 1024 ** 3,
            volumes: [{ mountpoint: "C:\\", total_bytes: 500 * 1024 ** 3, free_bytes: 40 * 1024 ** 3 }] },
  errors: [],
  steps: [{ id: "recommendations", status: "completed", duration_ms: 40, error: null, summary: null }],
  findings: [{ id: 1, module: "startup", target_type: "startup_item", target_id: "run:1", classification: "Aplicativo", risk: "low",
               confidence: "high", evidence: ["Origem: Run 1."], title: "Inicia com o Windows: App1", detail: "Pode ser avaliado.",
               kind: "opportunity", screen: "startup" }],
  recommendations: [rec(1, { priority: 1, priority_label: "alta", action: "Liberar espaço em C:\\", how: "manual", module: "system", screen: "cleanup" }),
                    rec(2), rec(3), rec(4)],
  health: HEALTH,
};
const COMPARISON: ScanComparison = {
  before: { id: 3, started_at: "2026-11-30T15:00:00+00:00", status: "completed" },
  after: { id: 5, started_at: "2026-12-03T15:00:00+00:00", status: "completed" },
  health: {
    before: 70, after: 78, change: 8, before_band: "fair", before_band_label: "Atenção leve", after_band: "fair", after_band_label: "Atenção leve",
    dimensions: [{ id: "performance", label: "Desempenho", max: 25, before_penalty: 18, after_penalty: 10, before_evaluated: true,
                   after_evaluated: true, change: 8, before_reasons: ["RAM alta"], after_reasons: ["CPU ocupada por muito tempo"] }],
  },
  findings: {
    new: [{ module: "services", target_type: "service", target_id: "x", title: "Serviço novo <X>", detail: null, kind: "opportunity", classification: "c" }],
    resolved: [{ module: "startup", target_type: "startup_item", target_id: "a", title: "Inicia com o Windows: Antigo", detail: null, kind: "opportunity", classification: "c" }],
    persisting: [],
  },
  metrics: [
    { id: "service_failures", label: "Falhas de serviços (últimos 7 dias)", unit: "count", before: 80, after: 53, change: -27, trend: "better", note: null },
    { id: "cleanup_recoverable", label: "Espaço recuperável pela limpeza", unit: "bytes", before: 6 * 1024 ** 3, after: 2 * 1024 ** 3, change: -4 * 1024 ** 3, trend: null, note: null },
  ],
  warnings: ["As análises usam versões diferentes da metodologia do índice."],
  note: "A comparação mostra o que mudou entre as duas análises; não prova a causa.",
};
const OLD: ScanDetail = { ...DETAIL, ...LIST[1], findings: [], recommendations: [], health: null };

function engine(over: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  const handlers: Record<string, (p: Record<string, unknown>) => unknown> = {
    "settings.get_all": () => ({ "dashboard.refresh_seconds": 2 }), "metrics.history": () => ({ points: [] }),
    "scan.list": () => ({ scans: LIST }),
    "report.get": (p) => (p.scan_id === 5 ? DETAIL : OLD),
    "report.export": (p) => ({ saved: `C:\\Users\\x\\Documents\\Relatorio.${String(p.format)}`, cancelled: false }),
    "report.export_comparison": (p) => ({ saved: `C:\\Users\\x\\Documents\\Comparacao.${String(p.format)}`, cancelled: false }),
    "report.compare": () => COMPARISON,
    "history.list": () => ({ items: [{ operation_id: 9, started_at: "2026-12-02T10:00:00+00:00", operation_type: "startup.disable",
                                       name: "WallpaperEngine", result_label: "Concluída" }], total: 1, offset: 0, limit: 50 }),
    ...over,
  };
  const call = vi.fn(async (method: unknown, params?: unknown) => {
    if (method === "metrics.sample" || method === "system.info") return new Promise(() => {});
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

describe("dashboard: índice de saúde e recomendações", () => {
  it("mostra o índice, o cálculo sob demanda e as 3 recomendações prioritárias", async () => {
    engine();
    const nav = vi.fn();
    render(<Dashboard onNavigate={nav} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const box = screen.getByRole("region", { name: "Saúde e recomendações" });
    expect(box).toHaveTextContent(/78Atenção leve/);
    expect(box).toHaveTextContent(/Índice parcial: Estabilidade não avaliado/);
    expect(within(box).queryByText(/CPU ocupada/)).toBeNull();
    fireEvent.click(within(box).getByRole("button", { name: "Como é calculado" }));
    expect(box).toHaveTextContent(/−10: CPU ocupada por muito tempo/);
    expect(box).toHaveTextContent(/Estabilidadenão avaliada/);
    expect(box).toHaveTextContent(/Recomendações pendentes: 4/);
    const items = within(box).getAllByRole("listitem").filter((li) => /Prioridade/.test(li.textContent ?? ""));
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent(/Prioridade alta.*Liberar espaço em C:\\/);
    fireEvent.click(within(box).getByRole("button", { name: "Ver relatório completo" }));
    expect(nav).toHaveBeenCalledWith("reports");
    fireEvent.click(within(box).getByRole("button", { name: "Analisar computador" }));
    expect(nav).toHaveBeenCalledWith("analysis");
    // nenhum botão de execução
    expect(within(box).queryByRole("button", { name: /^(desativar|remover|limpar|esvaziar|executar|aplicar)/i })).toBeNull();
  });

  it("sem índice na última análise, explica e não inventa número", async () => {
    engine({ "scan.list": () => ({ scans: [LIST[1]] }) });
    render(<Dashboard onNavigate={vi.fn()} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const box = screen.getByRole("region", { name: "Saúde e recomendações" });
    expect(box).toHaveTextContent(/não calculou o índice/);
    expect(box).toHaveTextContent(/Recomendações pendentes(?!:)/);
  });
});

describe("relatórios", () => {
  it("abre a análise mais recente com índice, recomendações completas, achados e etapas", async () => {
    engine();
    render(<Reports onNavigate={vi.fn()} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const report = screen.getByRole("article", { name: "Relatório" });
    expect(within(report).getByRole("region", { name: "Índice de saúde" })).toHaveTextContent(/−12: C:\\ \(Windows\)/);
    const recs = within(report).getByRole("region", { name: "Recomendações" });
    expect(recs).toHaveTextContent(/Recomendações \(4\)/);
    for (const t of ["Evidências", "Benefício esperado", "Efeito colateral", "Reversão", "Administrador", "Estado atual → pretendido", "Como"]) {
      expect(recs).toHaveTextContent(t);
    }
    expect(recs).toHaveTextContent(/Ativado → Desativado/);
    expect(within(report).getByRole("region", { name: "Computador" })).toHaveTextContent(/Unidade C:\\40 GB livres de 500 GB/);
    expect(within(report).getByRole("region", { name: "Etapas" })).toHaveTextContent(/Recomendações e índice de saúdeConcluída/);
  });

  it("troca de análise e mostra quando o índice não existe", async () => {
    const call = engine();
    render(<Reports />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const navList = screen.getByRole("navigation", { name: "Análises" });
    fireEvent.click(within(navList).getAllByRole("button")[1]);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "report.get").at(-1)![1]).toEqual({ scan_id: 4 });
    expect(screen.getByText(/Índice não calculado nesta análise/)).toBeInTheDocument();
  });

  it("salvar em PDF ou HTML pede o local e mostra onde foi salvo; cancelar não mostra nada", async () => {
    const call = engine();
    render(<Reports />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Salvar relatório \(PDF\)/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "report.export")[0][1]).toEqual({ scan_id: 5, format: "pdf" });
    expect(screen.getByRole("status")).toHaveTextContent(/Relatório salvo em C:\\Users\\x\\Documents\\Relatorio.pdf/);
    fireEvent.click(screen.getByRole("button", { name: /Salvar relatório \(HTML\)/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "report.export").at(-1)![1]).toEqual({ scan_id: 5, format: "html" });
    engine({ "report.export": () => ({ saved: null, cancelled: true }) });
    fireEvent.click(screen.getByRole("button", { name: /Salvar relatório \(PDF\)/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("erro do PDF (ex.: Edge ausente) aparece e nada é dado como salvo", async () => {
    engine({ "report.export": () => { throw new Error("O Microsoft Edge não foi encontrado"); } });
    render(<Reports />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Salvar relatório \(PDF\)/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("compara só com análises que têm índice e mostra antes/depois, achados e alterações do período", async () => {
    const call = engine();
    render(<Reports />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const select = screen.getByRole("combobox");
    const opts = within(select).getAllByRole("option").map((o) => o.textContent);
    expect(opts).toHaveLength(2); // placeholder + análise 3 (a 4 não tem índice; a 5 é a aberta)
    expect(opts[1]).toMatch(/índice 70/);
    fireEvent.change(select, { target: { value: "3" } });
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "report.compare")[0][1]).toEqual({ scan_a: 5, scan_b: 3 });
    const art = screen.getByRole("article", { name: "Comparação" });
    expect(within(art).getByRole("region", { name: "Índice de saúde: antes e depois" })).toHaveTextContent(/70.*78.*\(\+8 ponto\(s\)\)/);
    expect(within(art).getByRole("region", { name: "Números: antes e depois" })).toHaveTextContent(/80.*53.*−27 · melhorou/);
    expect(within(art).getByRole("region", { name: "Não aparecem mais" })).toHaveTextContent(/Antigo/);
    expect(within(art).getByRole("region", { name: "Novos" })).toHaveTextContent("Serviço novo <X>");
    expect(within(art).getByRole("list", { name: "Avisos da comparação" })).toHaveTextContent(/metodologia/);
    expect(calls(call, "history.list")[0][1]).toEqual({ filters: { since: COMPARISON.before.started_at, until: COMPARISON.after.started_at }, limit: 50 });
    expect(within(art).getByRole("region", { name: "Alterações do aplicativo entre as análises" })).toHaveTextContent(/Desativar da inicialização: WallpaperEngine/);
    fireEvent.click(within(art).getByRole("button", { name: /Salvar comparação \(PDF\)/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "report.export_comparison")[0][1]).toEqual({ scan_a: 3, scan_b: 5, format: "pdf" });
    expect(screen.getByRole("status")).toHaveTextContent(/Comparação salva em .*Comparacao.pdf/);
    fireEvent.click(within(art).getByRole("button", { name: /Voltar ao relatório/ }));
    expect(screen.getByRole("article", { name: "Relatório" })).toBeInTheDocument();
  });

  it("análise sem índice não oferece comparação", async () => {
    engine();
    render(<Reports />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(within(screen.getByRole("navigation", { name: "Análises" })).getAllByRole("button")[1]);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText(/não tem índice de saúde, por isso não pode ser comparada/)).toBeInTheDocument();
  });

  it("sem análises, oferece fazer a primeira", async () => {
    engine({ "scan.list": () => ({ scans: [] }) });
    const nav = vi.fn();
    render(<Reports onNavigate={nav} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: "Fazer a primeira análise" }));
    expect(nav).toHaveBeenCalledWith("analysis");
  });
});
