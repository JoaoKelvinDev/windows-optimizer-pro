import { afterEach, describe, expect, it, vi } from "vitest";
import { setBridge } from "../test-setup";
import { call, ENGINE_NOT_CONNECTED, EngineError } from "./rpc";

afterEach(() => {
  delete window.pywebview;
  vi.useRealTimers();
});

describe("rpc.call", () => {
  it("encaminha método e parâmetros para a ponte e devolve o resultado", async () => {
    const api = { call: vi.fn().mockResolvedValue({ ok: true, result: { pong: true } }) };
    setBridge(api.call);
    await expect(call("system.ping", { echo: "a" })).resolves.toEqual({ pong: true });
    expect(api.call).toHaveBeenCalledWith("system.ping", { echo: "a" });
  });

  it("converte erro do motor em EngineError com código", async () => {
    setBridge(vi.fn().mockResolvedValue({ ok: false, error: { code: -32601, message: "Método não encontrado" } }));
    const err = await call<never>("x.y").catch((e: EngineError) => e);
    expect(err).toBeInstanceOf(EngineError);
    expect(err.code).toBe(-32601);
  });

  it("rejeita resposta malformada", async () => {
    setBridge(vi.fn().mockResolvedValue("lixo"));
    await expect(call("system.ping")).rejects.toThrow("Resposta inválida");
  });

  it("aguarda o evento pywebviewready", async () => {
    const p = call("system.ping");
    setBridge(vi.fn().mockResolvedValue({ ok: true, result: 1 }));
    window.dispatchEvent(new Event("pywebviewready"));
    await expect(p).resolves.toBe(1);
  });

  it("sem o motor, falha com erro explícito (nunca usa dados de exemplo)", async () => {
    vi.useFakeTimers();
    const p = call<never>("system.info").catch((e: EngineError) => e);
    await vi.advanceTimersByTimeAsync(6000);
    const err = await p;
    expect(err).toBeInstanceOf(EngineError);
    expect(err.code).toBe(ENGINE_NOT_CONNECTED);
  });
});
