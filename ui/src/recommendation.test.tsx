import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RecommendationCard } from "./components/HealthIndex";
import type { Recommendation } from "./lib/types";

const rec = (over: Partial<Recommendation>): Recommendation => ({
  id: 1, finding_id: 1, module: "startup", target_id: "reg:HKCU:Run:Steam", action: "Desativar a inicialização automática de Steam",
  reason: "Abre sozinho.", benefit: "Início mais rápido.", side_effects: "Nenhum.", reversible: true, reversal: "StartupApproved",
  requires_admin: false, priority: 2, priority_label: "média", risk: "low", confidence: "high", evidence: [], current_state: "Ativado",
  target_state: "Desativado", how: "app", how_label: "Pelo aplicativo", screen: "startup", title: null, ...over,
});

afterEach(cleanup);

describe("recomendação → tela", () => {
  it("inicialização pelo aplicativo abre a tela com o item marcado", () => {
    const nav = vi.fn();
    render(<ul><RecommendationCard r={rec({})} onNavigate={nav} brief /></ul>);
    fireEvent.click(screen.getByRole("button", { name: /Selecionar na Inicialização/ }));
    expect(nav).toHaveBeenCalledWith("startup", "reg:HKCU:Run:Steam");
  });

  it("recomendação manual só leva à tela", () => {
    const nav = vi.fn();
    render(<ul><RecommendationCard r={rec({ how: "manual", how_label: "Manualmente" })} onNavigate={nav} brief /></ul>);
    fireEvent.click(screen.getByRole("button", { name: /Ver em Inicialização/ }));
    expect(nav).toHaveBeenCalledWith("startup");
  });
});
