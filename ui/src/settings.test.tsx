import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AppInfo, AppSettings } from "./lib/types";
import { Settings } from "./pages/Settings";
import { setBridge } from "./test-setup";

const SETTINGS: AppSettings = {
  "dashboard.refresh_seconds": 2, "performance.default_seconds": 120, "scan.include_storage": false, "history.retention_days": 0,
};
const INFO: AppInfo = {
  data_dir: "C:\\Users\\x\\AppData\\Local\\WindowsOptimizerPro", database_bytes: 9 * 1024 ** 2, quarantine_bytes: 2 * 1024 ** 3,
  quarantine_files: 17457, logs_bytes: 30 * 1024, engine: "0.1.0", python: "3.13.5", frozen: false, schema_version: 10, health_methodology: 1,
};

function engine(over: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  let current = { ...SETTINGS };
  const handlers: Record<string, (p: Record<string, unknown>) => unknown> = {
    "settings.get_all": () => current,
    "settings.set": (p) => (current = { ...current, [p.key as string]: p.value }),
    "app.info": () => INFO,
    "app.open_data_folder": () => ({ opened: INFO.data_dir }),
    "history.retention_preview": (p) => ({ days: p.days, plans: 2, operations: 5 }),
    "history.set_retention": (p) => ({ days: p.days, plans: 2, operations: 5 }),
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
const flush = () => act(() => vi.advanceTimersByTimeAsync(50));

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("configurações", () => {
  it("mostra as preferências e grava cada uma ao mudar", async () => {
    const call = engine();
    render(<Settings />);
    await flush();
    fireEvent.change(screen.getByLabelText("Duração padrão da medição de desempenho"), { target: { value: "300" } });
    await flush();
    expect(calls(call, "settings.set")[0][1]).toEqual({ key: "performance.default_seconds", value: 300 });
    expect(screen.getByRole("status")).toHaveTextContent(/Duração da medição: salvo/);
    fireEvent.click(screen.getByLabelText("Incluir o armazenamento na análise completa"));
    await flush();
    expect(calls(call, "settings.set")[1][1]).toEqual({ key: "scan.include_storage", value: true });
    fireEvent.change(screen.getByLabelText("Intervalo de atualização do Dashboard"), { target: { value: "5" } });
    await flush();
    expect(calls(call, "settings.set")[2][1]).toEqual({ key: "dashboard.refresh_seconds", value: 5 });
  });

  it("retenção que apaga registros pede confirmação; cancelar não grava", async () => {
    const call = engine();
    render(<Settings />);
    await flush();
    fireEvent.change(screen.getByLabelText("Retenção do histórico"), { target: { value: "90" } });
    await flush();
    expect(calls(call, "history.retention_preview")[0][1]).toEqual({ days: 90 });
    const dlg = screen.getByRole("alertdialog", { name: "Confirmar retenção" });
    expect(dlg).toHaveTextContent(/5 registro\(s\).*2 plano\(s\).*mais de 90 dias/);
    fireEvent.click(within(dlg).getByRole("button", { name: "Cancelar" }));
    expect(calls(call, "history.set_retention")).toHaveLength(0);
    expect(screen.getByLabelText<HTMLSelectElement>("Retenção do histórico").value).toBe("0");

    fireEvent.change(screen.getByLabelText("Retenção do histórico"), { target: { value: "90" } });
    await flush();
    fireEvent.click(screen.getByRole("button", { name: "Remover e salvar" }));
    await flush();
    expect(calls(call, "history.set_retention")[0][1]).toEqual({ days: 90 });
    expect(screen.getByText(/5 registro\(s\) antigo\(s\) removido\(s\)/)).toBeInTheDocument();
  });

  it("retenção sem nada a remover salva direto; 'Sempre' não consulta prévia", async () => {
    const call = engine({ "history.retention_preview": (p) => ({ days: p.days, plans: 0, operations: 0 }),
                          "history.set_retention": (p) => ({ days: p.days, plans: 0, operations: 0 }) });
    render(<Settings />);
    await flush();
    fireEvent.change(screen.getByLabelText("Retenção do histórico"), { target: { value: "365" } });
    await flush();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(calls(call, "history.set_retention")[0][1]).toEqual({ days: 365 });
    fireEvent.change(screen.getByLabelText("Retenção do histórico"), { target: { value: "0" } });
    await flush();
    expect(calls(call, "history.retention_preview")).toHaveLength(1);
    expect(calls(call, "history.set_retention")[1][1]).toEqual({ days: 0 });
  });

  it("dados do aplicativo: tamanhos e abrir a pasta", async () => {
    const call = engine();
    render(<Settings />);
    await flush();
    const box = screen.getByRole("region", { name: "Dados do aplicativo" });
    expect(box).toHaveTextContent(/WindowsOptimizerPro/);
    expect(box).toHaveTextContent(/Quarentena2 GB · 17\.457 arquivo/);
    fireEvent.click(within(box).getByRole("button", { name: /Abrir pasta/ }));
    await flush();
    expect(calls(call, "app.open_data_folder")).toHaveLength(1);
    expect(screen.getByRole("region", { name: "Sobre" })).toHaveTextContent(/só usa a internet quando você clica/);
    // marca JK Systems
    expect(screen.getByRole("img", { name: "Logo JK Systems" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Sobre" })).toHaveTextContent(/Desenvolvido por JK Systems — Soluções Digitais/);
  });

  it("erro do motor aparece", async () => {
    engine({ "app.info": () => { throw new Error("falhou"); } });
    render(<Settings />);
    await flush();
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });
});
