import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LineChart } from "./components/LineChart";
import { Dashboard } from "./pages/Dashboard";
import { setBridge } from "./test-setup";

function sample(t: number, cpu: number | null = 20) {
  return {
    t,
    ts: new Date(t * 1000).toISOString(),
    cpu: { percent: cpu, per_core: [cpu ?? 0, cpu ?? 0] },
    memory: { percent: 50, total_bytes: 16 * 2 ** 30, used_bytes: 8 * 2 ** 30, available_bytes: 8 * 2 ** 30 },
    disk: { active_percent: null, read_bps: 0, write_bps: 0 },
    processes: 300,
    uptime_seconds: 100,
    volumes: [{ mountpoint: "C:\\", total_bytes: 500 * 2 ** 30, free_bytes: 20 * 2 ** 30, percent_used: 96 }],
    unavailable: { disk_active: "Contador de desempenho do disco indisponível neste Windows." },
    sources: { cpu: "psutil", memory: "psutil", disk_active: "PDH", processes: "psutil", volumes: "psutil" },
  };
}

function engine(overrides: Record<string, unknown> = {}) {
  let t = 1_000_000;
  const handlers: Record<string, (p: Record<string, unknown>) => unknown> = {
    "settings.get_all": () => ({ "dashboard.refresh_seconds": 2 }),
    "settings.set": (p) => ({ "dashboard.refresh_seconds": p.value }),
    "metrics.history": () => ({ points: [] }),
    "metrics.sample": () => ({ sample: sample((t += 2)), alerts: [] }),
    "system.info": () => new Promise(() => {}),
    ...overrides,
  };
  const call = vi.fn(async (method: unknown, params: unknown) => {
    const r = await handlers[method as string]((params ?? {}) as Record<string, unknown>);
    return { ok: true, result: r };
  });
  setBridge(call);
  return call;
}

const count = (call: ReturnType<typeof vi.fn>, m: string) => call.mock.calls.filter((c) => c[0] === m).length;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("dashboard em tempo real", () => {
  it("coleta no intervalo configurado e mostra valores reais recebidos", async () => {
    const call = engine();
    render(<Dashboard />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(count(call, "metrics.sample")).toBe(1);
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(count(call, "metrics.sample")).toBe(2);
    expect(screen.getByText("300")).toBeInTheDocument();
  });

  it("métrica indisponível mostra o motivo, não um número", async () => {
    engine();
    render(<Dashboard />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Contador de desempenho do disco indisponível/)).toBeInTheDocument();
  });

  it("pausa enquanto a janela está minimizada e retoma ao restaurar", async () => {
    const call = engine();
    render(<Dashboard />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    act(() => {
      window.dispatchEvent(new CustomEvent("wop:visibility", { detail: "hidden" }));
    });
    const before = count(call, "metrics.sample");
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(count(call, "metrics.sample")).toBe(before);
    expect(screen.getByText(/pausada/)).toBeInTheDocument();
    act(() => {
      window.dispatchEvent(new CustomEvent("wop:visibility", { detail: "visible" }));
    });
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(count(call, "metrics.sample")).toBe(before + 1);
  });

  it("trocar o intervalo grava só a configuração do app e altera o ritmo", async () => {
    const call = engine();
    render(<Dashboard />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "10" } });
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(call).toHaveBeenCalledWith("settings.set", { key: "dashboard.refresh_seconds", value: 10 });
    const before = count(call, "metrics.sample");
    await act(() => vi.advanceTimersByTimeAsync(9000));
    expect(count(call, "metrics.sample")).toBe(before);
    await act(() => vi.advanceTimersByTimeAsync(1100));
    expect(count(call, "metrics.sample")).toBe(before + 1);
  });

  it("alerta aparece com rótulo textual (não só cor)", async () => {
    engine({
      "metrics.sample": () => ({
        sample: sample(1_000_002),
        alerts: [{ id: "low_space.C:\\", severity: "critical", title: "Pouco espaço livre em C:\\", message: "4% livre.", evidence: {}, note: "x" }],
      }),
    });
    render(<Dashboard />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Crítico/)).toHaveTextContent("Pouco espaço livre em C:\\");
  });
});

describe("LineChart", () => {
  it("quebra a linha em lacunas em vez de interpolar", () => {
    const pts = [
      { t: 100, v: 10 }, { t: 102, v: 20 }, { t: 104, v: null }, { t: 106, v: 30 }, { t: 108, v: 40 },
    ];
    const { container } = render(<LineChart title="CPU" points={pts} windowSeconds={60} now={110} />);
    const lines = container.querySelectorAll('path[fill="none"]');
    expect(lines).toHaveLength(2);
  });

  it("tem tabela acessível com as leituras recentes", () => {
    render(<LineChart title="CPU" points={[{ t: 100, v: 12.5 }]} windowSeconds={60} now={110} />);
    expect(screen.getByRole("table")).toHaveTextContent("12,5%");
  });
});

describe("aviso de quarentena vencida", () => {
  it("só aparece com itens vencidos e leva para a Limpeza, sem apagar nada", async () => {
    const q = { groups: [], files: 5, bytes: 2 ** 30, expired_groups: 1, expired_files: 5, expired_bytes: 2 ** 30, retention_days: 7 };
    const call = engine({ "quarantine.summary": () => q });
    const nav = vi.fn();
    render(<Dashboard onNavigate={nav} />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("status", { name: "Quarentena vencida" })).toHaveTextContent("1 GB com mais de 7 dias");
    fireEvent.click(screen.getByRole("button", { name: "Revisar na Limpeza" }));
    expect(nav).toHaveBeenCalledWith("cleanup");
    expect(call.mock.calls.filter((c) => String(c[0]).startsWith("plan.")).length).toBe(0);
  });

  it("sem itens vencidos não mostra nada", async () => {
    engine({ "quarantine.summary": () => ({ groups: [], files: 5, bytes: 1, expired_groups: 0, expired_files: 0, expired_bytes: 0, retention_days: 7 }) });
    render(<Dashboard />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.queryByRole("status", { name: "Quarentena vencida" })).toBeNull();
  });
});
