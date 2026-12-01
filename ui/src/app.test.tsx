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
  it("tem os 13 itens na ordem da especificação (13.2)", () => {
    expect(NAV_ITEMS.map((n) => n.label)).toEqual([
      "Dashboard", "Análise completa", "Processos", "Aplicativos instalados", "Inicialização",
      "Serviços do Windows", "Limpeza inteligente", "Armazenamento", "Desempenho",
      "Otimização inteligente", "Relatórios", "Histórico", "Configurações",
    ]);
  });

  it("módulo não implementado avisa claramente e não tem botões de ação", () => {
    setBridge(vi.fn(() => new Promise(() => {})));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /Limpeza inteligente/ }));
    expect(screen.getByText("Módulo ainda não implementado")).toBeInTheDocument();
    const main = screen.getByRole("main");
    expect(main.querySelectorAll("button")).toHaveLength(0);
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
  it("só consulta o motor com system.info (leitura) ao abrir", async () => {
    const api = { call: vi.fn(() => new Promise(() => {})) };
    setBridge(api.call);
    render(<App />);
    await vi.waitFor(() => expect(api.call).toHaveBeenCalled());
    const methods = api.call.mock.calls.map((c: unknown[]) => c[0]);
    expect(new Set(methods)).toEqual(new Set(["system.info"]));
  });

  it("exibe erro do motor em vez de dados", async () => {
    setBridge(vi.fn().mockResolvedValue({ ok: false, error: { code: -32603, message: "Erro interno do motor." } }));
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Erro interno do motor.");
  });
});

describe("format", () => {
  it("formata bytes e durações", () => {
    expect(formatBytes(16869351424)).toBe("15,7 GB");
    expect(formatDuration(90061)).toBe("1 d 1 h 1 min");
  });
});
