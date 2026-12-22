import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DriverCheck, DriverIssue, DriverList, DriverUpdate, RuntimeItem } from "./lib/types";
import { CHECK_POLL_MS } from "./components/DriverUpdates";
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

  it("tudo certo: diz isso; verificar de novo refaz a coleta", async () => {
    const call = engine([list([]), list([issue()])]);
    render(<Drivers />);
    expect(await screen.findByText("Nenhum driver faltando ou com problema.")).toBeInTheDocument();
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

const IDLE: DriverCheck = { state: "idle", started_at: null, finished_at: null, error: null, result: null };

function update(over: Partial<DriverUpdate> = {}): DriverUpdate {
  return {
    id: "u1", name: "Intel UHD Graphics", status: "outdated", class: "display", class_label: "Vídeo", provider: "Intel",
    installed_version: "31.0.101.4146", installed_date: "2023-02-22", available_version: "32.0.101.6733", available_date: "2025-04-02",
    size_bytes: 1024 ** 2, components: [], effect: "Jogos novos podem pedir um driver mais recente.", note: null, ...over,
  };
}

const done = (items: DriverUpdate[], over: Partial<NonNullable<DriverCheck["result"]>> = {}): DriverCheck => ({
  state: "done", started_at: 1, finished_at: 2, error: null,
  result: { items, summary: { outdated: 0, offered: 0 }, video_cards: [], partial: false, ...over },
});

/** status: respostas sucessivas de drivers.check_status (a última se repete). */
function checkEngine(status: DriverCheck[]) {
  let n = 0;
  const call = vi.fn(async (method: unknown, _params?: unknown) => {
    if (method === "drivers.list") return { ok: true, result: list([]) };
    if (method === "drivers.check_status") return { ok: true, result: status[Math.min(n++, status.length - 1)] };
    if (method === "drivers.check_start") return { ok: true, result: { ...IDLE, state: "running", started_at: 1 } };
    return { ok: true, result: { opened: "x" } };
  });
  setBridge(call);
  return call;
}

const count = (call: ReturnType<typeof checkEngine>, m: string) => call.mock.calls.filter((c) => c[0] === m).length;

describe("Drivers: desatualizados", () => {
  afterEach(() => vi.useRealTimers());

  it("abrir a aba não usa a internet: só busca ao clicar, e acompanha até terminar", async () => {
    vi.useFakeTimers();
    const running: DriverCheck = { ...IDLE, state: "running", started_at: 1 };
    const call = checkEngine([IDLE, running, done([update()])]);
    render(<Drivers />);
    fireEvent.click(screen.getByRole("tab", { name: "Desatualizados" }));
    await act(() => vi.advanceTimersByTimeAsync(5 * CHECK_POLL_MS));
    expect(count(call, "drivers.check_start")).toBe(0);
    expect(count(call, "drivers.check_status")).toBe(1);
    expect(screen.getByText(/Usa a internet/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Verificar atualizações" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(screen.getByRole("status")).toHaveTextContent("Consultando o Windows Update");
    expect(screen.getByRole("button", { name: "Verificando…" })).toBeDisabled();
    await act(() => vi.advanceTimersByTimeAsync(2 * CHECK_POLL_MS));
    const card = within(screen.getByRole("list", { name: "Drivers desatualizados" })).getByRole("listitem");
    for (const t of ["31.0.101.4146", "22/02/2023", "32.0.101.6733", "02/04/2025", "Jogos novos"]) expect(card).toHaveTextContent(t);
    const polls = count(call, "drivers.check_status");
    await act(() => vi.advanceTimersByTimeAsync(5 * CHECK_POLL_MS));
    expect(count(call, "drivers.check_status")).toBe(polls); // parou de consultar
    expect(count(call, "drivers.check_start")).toBe(1);
    expect(screen.queryByRole("button", { name: /instalar|baixar/i })).toBeNull();
  });

  it("placa sem oferta leva ao site; oferta sem comparação não é chamada de desatualizada", async () => {
    const call = checkEngine([done([update({ status: "offered", name: "Acer Agent", effect: null, note: "É um complemento do fabricante." })], {
      video_cards: [{ name: "RTX 3050", version: "621.24", date: "2026-07-11", support: { key: "nvidia", label: "NVIDIA" } }],
    })]);
    render(<Drivers />);
    fireEvent.click(screen.getByRole("tab", { name: "Desatualizados" }));
    expect(await screen.findByText(/não tem versão mais nova/)).toBeInTheDocument();
    expect(screen.getByText(/Instalada: 621.24/)).toBeInTheDocument();
    expect(screen.getByText("Outras ofertas do Windows Update (1)")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Drivers desatualizados" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Site da NVIDIA" }));
    await vi.waitFor(() => expect(call).toHaveBeenCalledWith("drivers.open", { target: "nvidia" }));
  });

  it("erro e resposta parcial são mostrados, nunca como tudo certo", async () => {
    checkEngine([{ ...IDLE, state: "error", finished_at: 2, error: "Sem resposta da Microsoft." }]);
    render(<Drivers />);
    fireEvent.click(screen.getByRole("tab", { name: "Desatualizados" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Sem resposta da Microsoft.");
    expect(screen.queryByText(/não tem versão mais nova/)).toBeNull();
    cleanup();
    checkEngine([done([update()], { partial: true })]);
    render(<Drivers />);
    fireEvent.click(screen.getByRole("tab", { name: "Desatualizados" }));
    expect(await screen.findByText(/lista pode estar incompleta/)).toBeInTheDocument();
  });
});

describe("Drivers: componentes de programas", () => {
  const rt = (over: Partial<RuntimeItem>): RuntimeItem => ({
    id: "vc", name: "Visual C++", status: "missing", status_label: "Faltando", version: null, used_by: "Jogos atuais.",
    effect: "Muitos jogos não abrem.", error: "VCRUNTIME140.dll não foi encontrado.", advice: "Baixe o pacote.", note: null,
    evidence: ["Arquivos ausentes: vcruntime140.dll."], link: { key: "rt_visual_cpp", label: "Página do Visual C++" }, ...over,
  });
  const engineWith = (items: RuntimeItem[] | null) => {
    const call = vi.fn(async (method: unknown, _params?: unknown) => {
      if (method === "drivers.list") return { ok: true, result: list([]) };
      if (method !== "drivers.runtimes") return { ok: true, result: { opened: "x" } };
      return items ? { ok: true, result: { items, summary: {} } } : { ok: false, error: { code: -32002, message: "Não foi possível verificar." } };
    });
    setBridge(call);
    render(<Drivers />);
    fireEvent.click(screen.getByRole("tab", { name: "Componentes de programas" }));
    return call;
  };

  it("faltando: mostra o erro que o programa exibe e abre a página oficial", async () => {
    const call = engineWith([rt({}), rt({ id: "dx", name: "DirectX 9", status: "optional", status_label: "Não instalado" })]);
    const missing = await screen.findByRole("list", { name: "Componentes faltando" });
    expect(within(missing).getAllByRole("listitem")).toHaveLength(1);
    expect(missing).toHaveTextContent("VCRUNTIME140.dll não foi encontrado");
    expect(screen.getByRole("region", { name: "Só se um programa pedir" })).toHaveTextContent("DirectX 9");
    expect(screen.queryByRole("button", { name: /instalar|baixar/i })).toBeNull();
    fireEvent.click(within(missing).getByRole("button", { name: "Página do Visual C++" }));
    await vi.waitFor(() => expect(call).toHaveBeenCalledWith("drivers.open", { target: "rt_visual_cpp" }));
  });

  it("tudo instalado: diz isso e lista as versões", async () => {
    engineWith([rt({ status: "installed", status_label: "Instalado", version: "14.51" })]);
    expect(await screen.findByText(/estão instalados\./)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Componentes instalados" })).toHaveTextContent("14.51");
    expect(screen.queryByRole("region", { name: "Só se um programa pedir" })).toBeNull();
  });

  it("erro nunca aparece como tudo certo", async () => {
    engineWith(null);
    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível verificar.");
    expect(screen.queryByText(/estão instalados/)).toBeNull();
  });
});
