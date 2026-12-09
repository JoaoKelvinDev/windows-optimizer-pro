import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { OptimizeAction, OptimizeList, Plan, Recommendation } from "./lib/types";
import { Optimize } from "./pages/Optimize";
import { setBridge } from "./test-setup";

afterEach(() => {
  cleanup();
  delete window.pywebview;
});

function rec(over: Partial<Recommendation>): Recommendation {
  return {
    id: 1, finding_id: 1, module: "startup", target_id: "t", action: "Ação", reason: "Motivo", benefit: "Benefício",
    side_effects: "Efeito", reversible: true, reversal: "Reativar", requires_admin: false, priority: 3, priority_label: "baixa",
    risk: "low", confidence: "high", evidence: ["Evidência 1"], current_state: "Ativado", target_state: "Desativado",
    how: "app", how_label: "Pelo aplicativo", screen: "startup", title: null, ...over,
  };
}

function action(over: Partial<OptimizeAction> & { id: number }): OptimizeAction {
  return {
    ...rec({}), scan_id: 3, applied: null, tier: "safe", risk_now: "low", reversible_now: true,
    check: { status: "ready", risk: "low", requires_admin: false, reversible: true, needs_phrase: false, current: "Ativado",
      technical: { operation: "startup.disable", target: { id: "t" } } },
    ...over,
  } as OptimizeAction;
}

const LIST: OptimizeList = {
  scan: { id: 3, finished_at: "2026-12-07T17:32:43+00:00", status: "completed", age_days: 2, stale: false },
  stale_days: 7,
  actions: [
    action({ id: 1, module: "cleanup", action: "Remover arquivos de baixo risco (1,4 GB)" }),
    action({ id: 13, action: "Desativar a inicialização automática de WallpaperEngine" }),
    action({ id: 2, module: "cleanup", action: "Avaliar a limpeza: Edge", tier: "custom", risk_now: "moderate",
      check: { status: "ready", risk: "moderate", requires_admin: false, current: null } }),
    action({ id: 9, action: "Desativar NitroSense", tier: "advanced", risk_now: "high",
      check: { status: "ready", risk: "high", requires_admin: true, needs_phrase: true, current: "Ativado",
        technical: { operation: "startup.disable", target: { id: "task:\\NitroSense" } } } }),
    action({ id: 8, action: "Desativar a entrada órfã ApidogAppAgent", tier: null,
      check: { status: "resolved", reason: "Já está desativado." } }),
  ],
  manual: [rec({ id: 20, how: "manual", module: "processes", action: "Investigar o processo x", screen: "processes" })],
};

const PLAN: Plan = {
  id: 9, created_at: "2026-12-09T00:00:00+00:00", status: "draft", source: "optimize", content_hash: "h".repeat(64),
  items: [], rejected: [], estimated_bytes: 0, requires_admin: 0, needs_phrase: [], authorized_at: null, finished_at: null,
  draft_expires_at: "2026-12-09T00:30:00+00:00",
};

function engine(list: OptimizeList = LIST, create: (p: Record<string, unknown>) => unknown = () => ({ plan: PLAN, rejected: [], skipped: [] })) {
  const call = vi.fn(async (method: unknown, params?: unknown) => {
    if (method === "optimize.list") return { ok: true, result: list };
    if (method === "optimize.create") return { ok: true, result: create((params ?? {}) as Record<string, unknown>) };
    if (method === "plan.get" || method === "plan.status") return { ok: true, result: { ...PLAN, running: false, done: 0, total: 0, results: {} } };
    throw new Error(`método inesperado ${String(method)}`);
  });
  setBridge(call);
  return call;
}

const cards = () => within(screen.getByRole("list", { name: "Ações recomendadas" })).getAllByRole("checkbox");

describe("Otimização inteligente", () => {
  it("modo Seguro mostra só as seguras, nada pré-selecionado, e só lê ao abrir", async () => {
    const call = engine();
    render(<Optimize />);
    expect(await screen.findByText("Remover arquivos de baixo risco (1,4 GB)")).toBeInTheDocument();
    expect(cards()).toHaveLength(2);
    expect(cards().every((c) => !(c as HTMLInputElement).checked)).toBe(true);
    expect(screen.queryByText("Avaliar a limpeza: Edge")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Revisar 0 ação/ })).toBeDisabled();
    expect(new Set(call.mock.calls.map((c) => c[0]))).toEqual(new Set(["optimize.list"]));
  });

  it("Personalizada e Avançada acrescentam os riscos maiores; Avançada mostra detalhes técnicos", async () => {
    engine();
    render(<Optimize />);
    await screen.findByText("Remover arquivos de baixo risco (1,4 GB)");
    fireEvent.click(screen.getByRole("tab", { name: /Personalizada/ }));
    expect(cards()).toHaveLength(3);
    fireEvent.click(screen.getByRole("tab", { name: /Avançada/ }));
    expect(cards()).toHaveLength(4);
    expect(screen.getByText("Confirmação com o nome digitado")).toBeInTheDocument();
    expect(screen.getAllByText(/startup\.disable/).length).toBeGreaterThan(0);
  });

  it("selecionar todas as seguras + revisar cria UM plano pelo motor e abre a revisão", async () => {
    const create = vi.fn(() => ({ plan: PLAN, rejected: [], skipped: [{ recommendation_id: 1, reason: "Nada a limpar nesta categoria agora." }] }));
    const call = engine(LIST, create);
    render(<Optimize />);
    await screen.findByText("Remover arquivos de baixo risco (1,4 GB)");
    fireEvent.click(screen.getByRole("button", { name: "Selecionar todas as seguras" }));
    fireEvent.click(screen.getByRole("button", { name: /Revisar 2 ação/ }));
    await vi.waitFor(() => expect(create).toHaveBeenCalled());
    expect(create).toHaveBeenCalledWith({ recommendation_ids: [1, 13], bulk_low_risk: true });
    expect(await screen.findByText(/Nada a limpar nesta categoria agora/)).toBeInTheDocument();
    expect(call.mock.calls.some((c) => c[0] === "plan.authorize" || c[0] === "plan.execute")).toBe(false);
  });

  it("no modo Avançado a seleção não é em massa", async () => {
    const create = vi.fn(() => ({ plan: null, rejected: [], skipped: [], message: "Nenhuma das ações escolhidas pode ser feita agora." }));
    engine(LIST, create);
    render(<Optimize />);
    await screen.findByText("Remover arquivos de baixo risco (1,4 GB)");
    fireEvent.click(screen.getByRole("tab", { name: /Avançada/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: /NitroSense/ }));
    fireEvent.click(screen.getByRole("button", { name: /Revisar 1 ação/ }));
    await vi.waitFor(() => expect(create).toHaveBeenCalledWith({ recommendation_ids: [9], bulk_low_risk: false }));
    expect(await screen.findByText("Nenhuma das ações escolhidas pode ser feita agora.")).toBeInTheDocument();
  });

  it("separa as já resolvidas e as orientações manuais", async () => {
    engine();
    render(<Optimize />);
    await screen.findByText("Remover arquivos de baixo risco (1,4 GB)");
    fireEvent.click(screen.getByRole("button", { name: /Já resolvidas ou indisponíveis \(1\)/ }));
    expect(screen.getByText("Já está desativado.")).toBeInTheDocument();
    expect(screen.getByText("Investigar o processo x")).toBeInTheDocument();
    expect(screen.getByText(/Orientações \(feitas por você\)/)).toBeInTheDocument();
  });

  it("avisa análise antiga e o caso sem análise", async () => {
    engine({ ...LIST, scan: { ...LIST.scan!, stale: true, age_days: 9 } });
    render(<Optimize />);
    expect(await screen.findByText(/A análise tem mais de 7 dias/)).toBeInTheDocument();
    cleanup();
    const nav = vi.fn();
    engine({ scan: null, actions: [], manual: [], stale_days: 7 });
    render(<Optimize onNavigate={nav} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ir para Análise completa" }));
    expect(nav).toHaveBeenCalledWith("analysis");
  });
});
