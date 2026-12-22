import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DriverIssue, DriverList } from "./lib/types";
import { Drivers } from "./pages/Drivers";
import { setBridge } from "./test-setup";

afterEach(() => {
  cleanup();
  delete window.pywebview;
});

function issue(over: Partial<DriverIssue> = {}): DriverIssue {
  return {
    id: "PCI\\1", name: "Controlador de vídeo", class: "display", class_label: "Vídeo", status: "missing", status_label: "Faltando",
    severity: "high", severity_label: "Alta", code: 28, reason: "Nenhum driver está instalado para este dispositivo.",
    effects: ["Jogos podem não abrir."], error_hint: "Mensagens comuns: falha de DirectX.", advice: "Procure no Windows Update.",
    support: [{ key: "nvidia", label: "NVIDIA" }], evidence: ["Código do Windows: 28."], hardware_id: "PCI\\VEN_10DE",
    manufacturer: null, virtual: false, ...over,
  };
}

function list(items: DriverIssue[]): DriverList {
  const n = (s: string) => items.filter((i) => i.status === s).length;
  return {
    items, summary: { checked: 190, missing: n("missing"), problem: n("problem"), restart: n("restart"), disabled: n("disabled") },
    computer: { manufacturer: "Acer", model: "Nitro", bios: "V1.26" }, collected_at: 1, duration_ms: 500,
  };
}

function engine(lists: DriverList[], open: unknown = { ok: true, result: { opened: "x" } }) {
  let n = 0;
  const call = vi.fn(async (method: unknown, _params?: unknown) =>
    method === "drivers.list" ? { ok: true, result: lists[Math.min(n++, lists.length - 1)] } : open);
  setBridge(call);
  return call;
}

describe("Drivers", () => {
  it("driver faltando: mostra motivo, o que pode dar errado e o que fazer, sem botão de instalar", async () => {
    engine([list([issue()])]);
    render(<Drivers />);
    const card = (await screen.findByText("Controlador de vídeo")).closest("li")!;
    for (const text of ["Faltando", /Gravidade alta/, /Nenhum driver está instalado/, "Jogos podem não abrir.", /falha de DirectX/, "Procure no Windows Update."])
      expect(within(card).getByText(text)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /instalar|baixar|corrigir/i })).toBeNull();
    expect(screen.getByText("190 dispositivos verificados · Acer Nitro")).toBeInTheDocument();
  });

  it("os botões só enviam destinos conhecidos ao motor", async () => {
    const call = engine([list([issue()])]);
    render(<Drivers />);
    fireEvent.click(await screen.findByRole("button", { name: "Abrir o Windows Update" }));
    fireEvent.click(screen.getByRole("button", { name: "Site da NVIDIA" }));
    fireEvent.click(screen.getByRole("button", { name: "Gerenciador de Dispositivos" }));
    await vi.waitFor(() => expect(call.mock.calls.filter((c) => c[0] === "drivers.open").map((c) => c[1]))
      .toEqual([{ target: "windows_update" }, { target: "nvidia" }, { target: "device_manager" }]));
  });

  it("firmware não oferece Windows Update", async () => {
    engine([list([issue({ class: "firmware", status: "problem", support: [{ key: "acer", label: "Acer" }] })])]);
    render(<Drivers />);
    expect(await screen.findByRole("button", { name: "Site da Acer" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Abrir o Windows Update" })).toBeNull();
  });

  it("tudo certo: diz isso e avisa que não confere versões; verificar de novo refaz a coleta", async () => {
    const call = engine([list([]), list([issue()])]);
    render(<Drivers />);
    expect(await screen.findByText("Nenhum driver faltando ou com problema.")).toBeInTheDocument();
    expect(screen.getByText(/não\s+confere se existem versões mais novas/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Verificar de novo" }));
    expect(await screen.findByText("Controlador de vídeo")).toBeInTheDocument();
    expect(call.mock.calls.filter((c) => c[0] === "drivers.list").map((c) => c[1])).toEqual([{}, { refresh: true }]);
  });

  it("falha na leitura aparece como erro, nunca como tudo certo", async () => {
    setBridge(vi.fn().mockResolvedValue({ ok: false, error: { code: -32002, message: "Não foi possível ler os dispositivos." } }));
    render(<Drivers />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível ler os dispositivos.");
    expect(screen.queryByText(/Nenhum driver faltando/)).toBeNull();
  });

  it("falha ao abrir um destino é mostrada", async () => {
    engine([list([issue()])], { ok: false, error: { code: -32002, message: "O Windows não conseguiu abrir esse destino." } });
    render(<Drivers />);
    fireEvent.click(await screen.findByRole("button", { name: "Site da NVIDIA" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("não conseguiu abrir");
  });
});
