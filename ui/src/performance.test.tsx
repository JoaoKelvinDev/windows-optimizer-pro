import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Bottleneck, PerfProgress, PerfReport, PerfSystem } from "./lib/types";
import { Performance } from "./pages/Performance";
import { setBridge } from "./test-setup";

const GB = 1024 ** 3;

const SYSTEM: PerfSystem = {
  problems: { days: 7, errors: [], categories: [{ id: "service_failure", label: "Serviços que falharam ou não iniciaram", count: 89, last: null, top: [{ name: "BcastDVRUserService", count: 82 }] }] },
  boot: {
    source: "system_log", official_reason: "O log oficial de inicialização do Windows exige administrador; os tempos abaixo são estimados.",
    fast_startup: false, boots: [], degraders: [],
    system_boots: [{ start: "2026-12-03T16:56:17+00:00", to_logon_s: 28.7, type: 0, type_label: "Inicialização completa" }],
  },
  power: {
    plan: { scheme_name: "Alto desempenho", mode: "best_performance", mode_label: "Máximo desempenho", error: null },
    battery: { present: true, percent: 80, plugged_in: true, wear_percent: 0, cycles: 203, error: null },
  },
  volumes: [], disk_kinds: ["NVMe"],
};

function bottleneck(over: Partial<Bottleneck>): Bottleneck {
  return {
    id: "ram_pressure", title: "Memória RAM sob pressão", problem: "A RAM ficou em média em 87%.", evidence: ["RAM em uso: média 87%."],
    period: "Medição de 2,0 min (60 amostras a cada 2 s)", impact: "medium", impact_label: "médio", cause: "Programas abertos.",
    recommendation: "Feche programas que não está usando.", priority: 2, priority_label: "média", confidence: "medium", kind: "attention",
    screen: "performance", ...over,
  };
}

const REPORT: PerfReport = {
  id: 5, source: "manual", system: SYSTEM,
  measurement: {
    started_at: "2026-12-03T17:00:00+00:00", finished_at: "2026-12-03T17:02:00+00:00", duration_s: 120, interval_s: 2, period_s: 120,
    samples: [{ t: 1, cpu: 40, ram: 86, disk: 10 }, { t: 3, cpu: 60, ram: 88, disk: 20 }],
    logical_cpus: 12, total_memory_bytes: 16 * GB, unavailable: {}, disk_kinds: ["NVMe"],
    processes: {
      by_cpu: [{ name: "opera.exe", cpu_avg: 12, cpu_max: 30, memory_avg_bytes: 3 * GB, memory_max_bytes: 3 * GB, io_bps_avg: 1000, instances: 31 }],
      by_memory: [], by_io: [], memory_growth: [],
    },
  },
  bottlenecks: [
    bottleneck({}),
    bottleneck({ id: "process_cpu:x", title: "Processo com consumo alto: x.exe", screen: "processes", priority: 1, priority_label: "alta" }),
    bottleneck({ id: "events:service_failure", title: "Serviços que falham repetidamente", kind: "info", priority: 3, priority_label: "baixa", screen: "services" }),
  ],
};

function engine(over: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  const handlers: Record<string, (p: Record<string, unknown>) => unknown> = {
    "perf.measure_status": () => ({ state: "none" }),
    "perf.last": () => ({ report: REPORT }),
    "perf.history": () => ({ runs: [{ id: 5, started_at: "2026-12-03T17:00:00+00:00", finished_at: "x", duration_s: 120, source: "manual",
      summary: { cpu_avg: 50, ram_avg: 87, disk_avg: 15, samples: 60, attention: 2, info: 1 } }] }),
    "perf.get": () => ({ report: REPORT }),
    "perf.system": () => ({ measurement: null, system: SYSTEM, bottlenecks: [] }),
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

describe("tela de desempenho", () => {
  it("sem medição: mostra eventos, inicialização e energia e só mede quando pedido (2 min por padrão)", async () => {
    let state: PerfProgress = { state: "none" };
    const call = engine({
      "perf.last": () => ({ report: null }),
      "perf.history": () => ({ runs: [] }),
      "perf.measure_status": () => state,
      "perf.measure_start": (p) => (state = { state: "running", duration_s: p.duration_s as number, elapsed_s: 30, samples: 15, recent: [] }),
    });
    render(<Performance />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Nenhuma medição feita ainda/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Inicialização" })).getByText(/29 s/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Energia" })).getByText("Máximo desempenho")).toBeInTheDocument();
    expect(calls(call, "perf.measure_start")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /Medir agora/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "perf.measure_start")[0][1]).toEqual({ duration_s: 120 });
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "25");
    state = { state: "done", report: REPORT };
    await act(() => vi.advanceTimersByTimeAsync(1100));
    expect(screen.getByRole("region", { name: "Gargalos" })).toHaveTextContent("Memória RAM sob pressão");
  });

  it("usa a duração padrão de Configurações (5C)", async () => {
    let state: PerfProgress = { state: "none" };
    const call = engine({
      "settings.get_all": () => ({ "dashboard.refresh_seconds": 2, "performance.default_seconds": 30 }),
      "perf.last": () => ({ report: null }), "perf.history": () => ({ runs: [] }), "perf.measure_status": () => state,
      "perf.measure_start": (p) => (state = { state: "running", duration_s: p.duration_s as number, elapsed_s: 0, samples: 0, recent: [] }),
    });
    render(<Performance />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Medir agora/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "perf.measure_start")[0][1]).toEqual({ duration_s: 30 });
  });

  it("duração escolhida e cancelamento", async () => {
    let state: PerfProgress = { state: "none" };
    const call = engine({
      "perf.measure_status": () => state,
      "perf.measure_start": () => (state = { state: "running", duration_s: 300, elapsed_s: 1, samples: 0 }),
      "perf.measure_cancel": () => ((state = { state: "cancelled" }), { cancelling: true }),
    });
    render(<Performance />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "300" } });
    fireEvent.click(screen.getByRole("button", { name: /Medir agora/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "perf.measure_start")[0][1]).toEqual({ duration_s: 300 });
    fireEvent.click(screen.getByRole("button", { name: /Cancelar/ }));
    await act(() => vi.advanceTimersByTimeAsync(1100));
    expect(screen.getByText(/A medição foi cancelada/)).toBeInTheDocument();
  });

  it("gargalo mostra todos os campos do relatório e leva à tela certa", async () => {
    engine();
    const nav = vi.fn();
    render(<Performance onNavigate={nav} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const g = screen.getByRole("region", { name: "Gargalos" });
    for (const label of ["Evidências", "Período observado", "Impacto estimado", "Possível causa", "Recomendação", "Confiança"]) {
      expect(within(g).getAllByText(label).length).toBeGreaterThan(0);
    }
    expect(within(g).getByText("Prioridade alta")).toBeInTheDocument();
    expect(within(g).getByText(/Para conhecimento \(1\)/)).toBeInTheDocument();
    fireEvent.click(within(g).getByRole("button", { name: /Ver em Processos/ }));
    expect(nav).toHaveBeenCalledWith("processes");
    expect(screen.getByRole("region", { name: "Resumo da medição" })).toHaveTextContent("Gargalos2");
    expect(screen.getByRole("region", { name: "Detalhes da medição" })).toHaveTextContent("opera.exe ×31");
    for (const b of screen.getAllByRole("button")) expect(b.textContent ?? "").not.toMatch(/otimizar|corrigir|encerrar|desativar/i);
  });

  it("abre medição anterior pelo histórico", async () => {
    const call = engine();
    render(<Performance />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(within(screen.getByRole("region", { name: "Medições anteriores" })).getByRole("button"));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "perf.get")[0][1]).toEqual({ run_id: 5 });
  });

  it("erro do motor aparece como alerta", async () => {
    setBridge(vi.fn().mockResolvedValue({ ok: false, error: { code: -32603, message: "Erro interno do motor." } }));
    render(<Performance />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getAllByRole("alert")[0]).toHaveTextContent("Erro interno do motor.");
  });
});
