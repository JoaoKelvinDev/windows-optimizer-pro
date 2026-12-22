import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { setBridge } from "./test-setup";
import { FieldValue } from "./components/FieldValue";
import { formatBytes, formatDuration } from "./lib/format";
import { NAV_ITEMS } from "./nav";

afterEach(() => {
  cleanup();
  delete window.pywebview;
});

describe("navegação", () => {
  it("tem os 14 itens na ordem da especificação (13.2), com Drivers após Serviços", () => {
    expect(NAV_ITEMS.map((n) => n.label)).toEqual([
      "Dashboard", "Análise completa", "Processos", "Aplicativos instalados", "Inicialização",
      "Serviços do Windows", "Drivers", "Limpeza inteligente", "Armazenamento", "Desempenho",
      "Otimização inteligente", "Relatórios", "Histórico", "Configurações",
    ]);
  });

  it("todos os módulos estão implementados: Configurações abre a tela própria", () => {
    setBridge(vi.fn(() => new Promise(() => {})));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /Configurações/ }));
    expect(screen.getByRole("heading", { level: 1, name: "Configurações" })).toBeInTheDocument();
    expect(screen.queryByText("Módulo ainda não implementado")).toBeNull();
  });
});

describe("FieldValue", () => {
  it("mostra 'Não disponível' com o motivo quando não há valor", () => {
    render(<FieldValue field={{ value: null, reason: "Exige administrador." }} />);
    expect(screen.getByText("Não disponível")).toBeInTheDocument();
    expect(screen.getByText("Exige administrador.")).toBeInTheDocument();
  });

  it("mostra o valor formatado com a fonte no tooltip", () => {
    render(<FieldValue field={{ value: 1024, source: "psutil" }} format={formatBytes} />);
    expect(screen.getByText("1 KB")).toHaveAttribute("title", "Fonte: psutil");
  });
});

describe("dashboard", () => {
  it("ao abrir, só chama métodos de leitura (nenhuma gravação)", async () => {
    const api = { call: vi.fn(() => new Promise(() => {})) };
    setBridge(api.call);
    render(<App />);
    await vi.waitFor(() => expect(api.call.mock.calls.length).toBeGreaterThanOrEqual(3));
    const methods = new Set(api.call.mock.calls.map((c: unknown[]) => c[0]));
    const READ_ONLY = new Set(["system.info", "settings.get_all", "metrics.history", "metrics.sample", "scan.list", "scan.get", "report.get", "quarantine.summary"]);
    for (const m of methods) expect(READ_ONLY).toContain(m);
  });

  it("exibe erro do motor em vez de dados", async () => {
    setBridge(vi.fn().mockResolvedValue({ ok: false, error: { code: -32603, message: "Erro interno do motor." } }));
    render(<App />);
    const alerts = await screen.findAllByRole("alert");
    expect(alerts.some((a) => a.textContent?.includes("Erro interno do motor."))).toBe(true);
  });
});

describe("format", () => {
  it("formata bytes e durações", () => {
    expect(formatBytes(16869351424)).toBe("15,7 GB");
    expect(formatDuration(90061)).toBe("1 d 1 h 1 min");
  });
});
