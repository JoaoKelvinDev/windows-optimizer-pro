import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PlanFlow, PLAN_POLL_MS } from "./components/PlanFlow";
import type { Plan, PlanStatus } from "./lib/types";
import { setBridge } from "./test-setup";

const PLAN = {
  id: 3, status: "draft", source: "services", content_hash: "0123456789abcdef0123", created_at: "", expires_at: "",
  requires_admin: 1, estimated_bytes: 0, rejected: [],
  items: [{ id: 1, position: 0, operation_type: "service.stop", target: {}, fingerprint: {}, risk: "moderate", requires_admin: true,
    needs_phrase: false, confirm_phrase: null, display: { name: "Serviço X", what: "Parar o serviço agora." }, operation: null }],
} as unknown as Plan;

function status(elevation: PlanStatus["elevation"], over: Partial<PlanStatus> = {}): PlanStatus {
  return { ...PLAN, status: "executing", running: true, current_item: 1, done: 0, total: 1, results: {}, cancel_requested: false, elevation, ...over };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("PlanFlow com itens de administrador", () => {
  it("avisa do UAC antes de confirmar e mostra a espera pela permissão e a recusa", async () => {
    const seq = [
      status("waiting"),
      status("denied", { running: false, status: "failed", done: 1,
        items: [{ ...PLAN.items[0], operation: { id: 5, result: "skipped_blocked", error: "Permissão de administrador negada no Windows (UAC).", bytes: null } }] } as Partial<PlanStatus>),
    ];
    let n = 0;
    setBridge(vi.fn(async (method: unknown) => {
      if (method === "plan.authorize") return { ok: true, result: { token: "t" } };
      if (method === "plan.execute") return { ok: true, result: { plan_id: 3, state: "executing" } };
      if (method === "plan.status") return { ok: true, result: seq[Math.min(n++, seq.length - 1)] };
      throw new Error(String(method));
    }));
    render(<PlanFlow plan={PLAN} title="Teste" onClose={() => {}} />);
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("exige administrador");
    expect(dialog).not.toHaveTextContent(/\d+ B\b/);  // serviços não têm tamanho
    fireEvent.click(within(dialog).getByRole("button", { name: /Continuar/ }));
    expect(within(dialog).getByRole("note", { name: "Permissão de administrador" })).toHaveTextContent(/só esse item é pulado/);
    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Confirmar e executar" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    await act(() => vi.advanceTimersByTimeAsync(PLAN_POLL_MS + 10));
    expect(within(dialog).getByRole("status")).toHaveTextContent(/Aguardando sua permissão no Windows/);
    await act(() => vi.advanceTimersByTimeAsync(PLAN_POLL_MS + 10));
    expect(within(dialog).getByRole("status")).toHaveTextContent(/Permissão de administrador negada/);
    expect(dialog).toHaveTextContent("Não executado: bloqueado");
  });
});
