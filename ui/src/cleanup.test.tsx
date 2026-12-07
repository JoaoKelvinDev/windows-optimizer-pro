import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CleanupCategory, CleanupProgress, CleanupResult, Plan, PlanItem, QuarantineSummary } from "./lib/types";
import { Cleanup } from "./pages/Cleanup";
import { setBridge } from "./test-setup";

const GB = 1024 ** 3;
const MB = 1024 ** 2;

function category(over: Partial<CleanupCategory>): CleanupCategory {
  return {
    id: "x", group: "temp", group_label: "Arquivos temporários", label: "X", kind: "files", risk: "low", confidence: "high",
    criterion: "critério", recommendation: "recomendação", note: null, requires_admin: false, min_age_hours: 0,
    counted: true, measured: true, files: 0, bytes: 0, recoverable_files: 0, recoverable_bytes: 0, oldest: null, newest: null,
    denied: 0, found: false, paths: [], sample: [], ...over,
  };
}

const path = (p: string, bytes: number, rec = bytes, over = {}) => ({
  path: p, files: 10, bytes, recoverable_files: 8, recoverable_bytes: rec, oldest: null, newest: null, denied: 0,
  skipped_links: 0, cloud_only: 0, access_denied: false, ...over,
});

const RESULT: CleanupResult = {
  started_at: "2026-12-03T10:00:00+00:00", finished_at: "2026-12-03T10:00:01+00:00",
  recoverable_bytes: 2.5 * GB + 11 * GB, recoverable_files: 1500,
  by_risk: { low: 2.5 * GB, moderate: 11 * GB }, info_bytes: 30 * GB, denied: 47,
  admin_needed: ["delivery_optimization"], groups: {},
  categories: [
    category({ id: "user_temp", label: "Temporários do usuário", min_age_hours: 24, found: true, files: 100, bytes: 2.7 * GB,
      recoverable_files: 90, recoverable_bytes: 2.5 * GB, oldest: "2026-01-01T00:00:00+00:00", newest: "2026-12-01T00:00:00+00:00",
      paths: [path("C:\\Users\\u\\AppData\\Local\\Temp", 2.7 * GB, 2.5 * GB)],
      sample: [{ path: "C:\\Users\\u\\AppData\\Local\\Temp\\setup.exe", name: "setup.exe", bytes: 300 * MB, modified: null }] }),
    category({ id: "nvidia", label: "NVIDIA (sombreadores)", group_label: "Cache de sombreadores", risk: "moderate", found: true,
      files: 189, bytes: 11 * GB, recoverable_files: 189, recoverable_bytes: 11 * GB, paths: [path("C:\\Users\\u\\AppData\\Local\\NVIDIA\\DXCache", 11 * GB)] }),
    category({ id: "delivery_optimization", label: "Cache da Otimização de Entrega", requires_admin: true, found: true, denied: 1,
      paths: [path("C:\\WINDOWS\\ServiceProfiles\\x\\Cache", 0, 0, { access_denied: true, denied: 1, files: 0 })] }),
    category({ id: "recycle_bin", label: "Lixeira", kind: "recycle_bin", found: false }),
    category({ id: "chrome", label: "Google Chrome", risk: "moderate", found: false }),
    category({ id: "windows_old", label: "Windows.old", kind: "info", counted: false, risk: "high", found: true, bytes: 30 * GB,
      paths: [path("C:\\Windows.old", 30 * GB, 0)] }),
    category({ id: "component_store", label: "Repositório de componentes (WinSxS)", kind: "info", counted: false, measured: false, risk: "protected" }),
  ],
};

const EMPTY_Q: QuarantineSummary = { groups: [], files: 0, bytes: 0, expired_groups: 0, expired_files: 0, expired_bytes: 0, retention_days: 7 };

function item(over: Partial<PlanItem> & { display: PlanItem["display"] }): PlanItem {
  return {
    id: 1, position: 0, operation_type: "cleanup.quarantine_files", target: {}, risk: "low", requires_admin: false, needs_phrase: false,
    confirm_phrase: null, recommendation_id: null, operation: null, ...over,
  };
}

const PLAN: Plan = {
  id: 7, created_at: "2026-12-07T10:00:00+00:00", status: "draft", source: "cleanup", content_hash: "abc123def4567890ffff",
  estimated_bytes: 2.5 * GB + 5 * MB, requires_admin: 0, needs_phrase: [], authorized_at: null, finished_at: null,
  draft_expires_at: "2026-12-07T10:30:00+00:00",
  items: [
    item({ id: 1, display: { name: "Temporários do usuário", path: "C:\\Temp", size_bytes: 2.5 * GB, files: 90, what: "Mover 90 arquivo(s) desta pasta para a quarentena.", reversal: "Pode ser desfeito na Quarentena por 7 dias." } }),
    item({ id: 2, position: 1, operation_type: "cleanup.empty_recycle_bin", risk: "moderate",
      display: { name: "Lixeira (C:)", size_bytes: 5 * MB, files: 3, warning: "Exclusão PERMANENTE: não pode ser recuperada." } }),
  ],
  rejected: [{ index: 2, operation_type: "cleanup.quarantine_files", reason: "O alvo não existe mais ou não pôde ser identificado.", display: { name: "Temporários do Windows" } }],
};

function engine(over: Record<string, (p: Record<string, unknown>) => unknown> = {}) {
  const handlers: Record<string, (p: Record<string, unknown>) => unknown> = {
    "cleanup.scan_status": () => ({ state: "none" }),
    "cleanup.last": () => ({ result: RESULT }),
    "cleanup.reveal": (p) => ({ revealed: p.path }),
    "quarantine.summary": () => EMPTY_Q,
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

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  delete window.pywebview;
  vi.useRealTimers();
});

describe("tela de limpeza", () => {
  it("sem análise anterior: explica e só analisa quando o usuário pede", async () => {
    let state: CleanupProgress = { state: "none" };
    const call = engine({
      "cleanup.last": () => ({ result: null }),
      "cleanup.scan_status": () => state,
      "cleanup.scan_start": () => (state = { state: "running", rules_done: 5, rules_total: 20, files: 1000, bytes: GB, current: "Temporários" }),
    });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Nenhuma análise de limpeza feita ainda/)).toBeInTheDocument();
    expect(calls(call, "cleanup.scan_start")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /Analisar agora/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "25");
    // termina: mostra o resultado vindo do status
    state = { state: "done", result: RESULT };
    await act(() => vi.advanceTimersByTimeAsync(600));
    expect(screen.getByRole("region", { name: "Resumo" })).toHaveTextContent("13,5 GB");
  });

  it("cancelar a análise", async () => {
    let state: CleanupProgress = { state: "running", rules_done: 1, rules_total: 20 };
    const call = engine({ "cleanup.scan_status": () => state, "cleanup.scan_cancel": () => ((state = { state: "cancelled" }), { cancelling: true }) });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Cancelar/ }));
    await act(() => vi.advanceTimersByTimeAsync(600));
    expect(calls(call, "cleanup.scan_cancel")).toHaveLength(1);
    expect(screen.getByText(/A análise foi cancelada/)).toBeInTheDocument();
  });

  it("resumo por risco, informativos fora do total e nenhum botão de apagar", async () => {
    engine();
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const resumo = screen.getByRole("region", { name: "Resumo" });
    expect(resumo).toHaveTextContent("13,5 GB");
    expect(resumo).toHaveTextContent("2,5 GB");
    expect(resumo).toHaveTextContent("30 GB");
    const low = screen.getByRole("region", { name: "Baixo risco" });
    expect(within(low).getByText("Temporários do usuário")).toBeInTheDocument();
    expect(within(low).getByText("sem acesso")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Risco moderado" })).getByText("NVIDIA (sombreadores)")).toBeInTheDocument();
    const info = screen.getByRole("region", { name: "Informativo" });
    expect(within(info).getByText("Windows.old")).toBeInTheDocument();
    expect(within(info).getByText("não medido")).toBeInTheDocument();
    expect(screen.getByText(/Nada encontrado neste computador \(2\)/)).toBeInTheDocument();
    expect(screen.getByText(/não deixa medir: Cache da Otimização de Entrega/)).toBeInTheDocument();
    // sem seleção, nenhum botão de remover
    for (const b of screen.getAllByRole("button")) expect(b.textContent ?? "").not.toMatch(/apagar|excluir|remover|limpar/i);
  });

  it("detalhes: critério, idade mínima, pastas e mostrar no Explorador", async () => {
    const call = engine();
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Temporários do usuário/ }));
    expect(screen.getByText(/idade mínima: 1 dia/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Abrir pasta C:\\Users\\u\\AppData\\Local\\Temp/ }));
    fireEvent.click(screen.getByRole("button", { name: /Mostrar setup.exe no Explorador/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "cleanup.reveal").map((c) => (c[1] as { path: string }).path)).toEqual([
      "C:\\Users\\u\\AppData\\Local\\Temp", "C:\\Users\\u\\AppData\\Local\\Temp\\setup.exe",
    ]);
  });

  it("pasta sem acesso não tem botão de abrir", async () => {
    engine();
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: /Cache da Otimização de Entrega/ }));
    expect(screen.getByText(/sem acesso \(requer administrador\)/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Abrir pasta C:\\WINDOWS/ })).toBeNull();
  });

  it("erro do motor aparece como alerta", async () => {
    setBridge(vi.fn().mockResolvedValue({ ok: false, error: { code: -32603, message: "Erro interno do motor." } }));
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("alert")).toHaveTextContent("Erro interno do motor.");
  });

  it("seleção: só categorias permitidas têm caixa; revisar monta o plano sem executar", async () => {
    const call = engine({ "plan.create_cleanup": () => ({ plan: PLAN, rejected: [] }) });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByRole("checkbox", { name: "Selecionar Temporários do usuário" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: /Otimização de Entrega/ })).toBeNull(); // sem tamanho medido (sem acesso)
    expect(screen.queryByRole("checkbox", { name: /Windows.old/ })).toBeNull(); // informativo
    fireEvent.click(within(screen.getByRole("region", { name: "Baixo risco" })).getByRole("button", { name: "Selecionar todas" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar NVIDIA (sombreadores)" }));
    expect(screen.getByText("2 categoria(s)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Revisar limpeza" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "plan.create_cleanup")[0][1]).toEqual({ rules: ["user_temp", "nvidia"] });
    const dlg = screen.getByRole("dialog");
    expect(within(dlg).getByText("Temporários do usuário")).toBeInTheDocument();
    expect(within(dlg).getByText(/Exclusão PERMANENTE/)).toBeInTheDocument();
    expect(within(dlg).getByText(/1 item\(ns\) não entram no plano/)).toBeInTheDocument();
    expect(calls(call, "plan.authorize")).toHaveLength(0);
    expect(calls(call, "plan.execute")).toHaveLength(0);
  });

  it("dupla confirmação: autoriza com o hash exibido, executa com o token e mostra o resultado", async () => {
    let status = "executing";
    const done = {
      ...PLAN, status: "partial", running: false, current_item: null, done: 2, total: 2, results: {}, cancel_requested: false,
      items: [
        { ...PLAN.items[0], operation: { id: 11, result: "success", error: null, bytes: 2 * GB, started_at: "", finished_at: "", state_after: { moved: 80, in_use: 10, changed: 0, gone: 0, failed: 0 } } },
        { ...PLAN.items[1], operation: { id: 12, result: "skipped_changed", error: "O alvo mudou depois da revisão final; nada foi alterado.", bytes: null, started_at: "", finished_at: "", state_after: null } },
      ],
    };
    const call = engine({
      "plan.create_cleanup": () => ({ plan: PLAN, rejected: [] }),
      "plan.authorize": () => ({ token: "TOKEN-1" }),
      "plan.execute": () => ({ state: "executing" }),
      "plan.status": () => (status === "executing" ? { ...PLAN, status: "executing", running: true, current_item: 1, done: 0, total: 2, results: {}, cancel_requested: false } : done),
      "cleanup.scan_start": () => ({ state: "running" }),
    });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar Temporários do usuário" }));
    fireEvent.click(screen.getByRole("button", { name: "Revisar limpeza" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: "Continuar para a confirmação final" }));
    const confirm = screen.getByRole("button", { name: "Confirmar e executar" });
    expect(confirm).toBeDisabled();
    expect(screen.getByText("abc123def4567890")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: /quero executar exatamente estes 2/ }));
    fireEvent.click(confirm);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "plan.authorize")[0][1]).toEqual({ plan_id: 7, content_hash: PLAN.content_hash, phrases: {} });
    expect(calls(call, "plan.execute")[0][1]).toEqual({ plan_id: 7, token: "TOKEN-1" });
    await act(() => vi.advanceTimersByTimeAsync(600));
    expect(screen.getByText("Executando…")).toBeInTheDocument();
    status = "done";
    await act(() => vi.advanceTimersByTimeAsync(600));
    expect(screen.getByText("Concluído em parte")).toBeInTheDocument();
    expect(screen.getByText(/80 movido\(s\) para a quarentena · 10 em uso/)).toBeInTheDocument();
    expect(screen.getByText("Não executado: mudou depois da revisão")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Fechar" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "cleanup.scan_start")).toHaveLength(1); // números atualizados
    expect(calls(call, "quarantine.summary").length).toBeGreaterThan(1);
  });

  it("fechar na revisão cancela o plano e nada é executado", async () => {
    const call = engine({ "plan.create_cleanup": () => ({ plan: PLAN, rejected: [] }), "plan.cancel": () => ({ status: "cancelled" }) });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar Temporários do usuário" }));
    fireEvent.click(screen.getByRole("button", { name: "Revisar limpeza" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: "Continuar para a confirmação final" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "plan.cancel")[0][1]).toEqual({ plan_id: 7 });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls(call, "plan.authorize")).toHaveLength(0);
  });

  it("item de alto risco exige a frase digitada", async () => {
    const high: Plan = { ...PLAN, items: [item({ id: 5, risk: "high", needs_phrase: true, confirm_phrase: "Cache X", display: { name: "Cache X" } })], rejected: [] };
    engine({ "plan.create_cleanup": () => ({ plan: high, rejected: [] }) });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar Temporários do usuário" }));
    fireEvent.click(screen.getByRole("button", { name: "Revisar limpeza" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: "Continuar para a confirmação final" }));
    fireEvent.click(screen.getByRole("checkbox", { name: /quero executar/ }));
    const confirm = screen.getByRole("button", { name: "Confirmar e executar" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: "Confirmação de Cache X" }), { target: { value: "cache x" } });
    expect(confirm).toBeEnabled();
  });

  it("nada a limpar: avisa sem abrir a revisão", async () => {
    engine({ "plan.create_cleanup": () => ({ plan: null, rejected: [], message: "Nada a limpar nas categorias escolhidas neste momento." }) });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar Temporários do usuário" }));
    fireEvent.click(screen.getByRole("button", { name: "Revisar limpeza" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getByText(/Nada a limpar/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("quarentena: grupos, aviso de vencidos, restaurar sem sobrescrever e excluir com revisão", async () => {
    const Q: QuarantineSummary = {
      ...EMPTY_Q, files: 95, bytes: 3 * GB, expired_groups: 1, expired_files: 5, expired_bytes: GB,
      groups: [
        { operation_id: 11, plan_id: 7, label: "Temporários do usuário", path: "C:\\Temp", files: 90, bytes: 2 * GB, created_at: "2026-12-06T10:00:00+00:00", expires_at: "2099-12-13T10:00:00+00:00", expired: false, requires_admin: false },
        { operation_id: 9, plan_id: 5, label: "Miniaturas", path: null, files: 5, bytes: GB, created_at: "2026-11-20T10:00:00+00:00", expires_at: "2026-11-27T10:00:00+00:00", expired: true, requires_admin: true },
      ],
    };
    const call = engine({
      "quarantine.summary": () => Q,
      "quarantine.restore_group": (p) => (p.keep_both ? { operation_id: 11, restored: 2, conflicts: 0, failed: 0, errors: [] } : { operation_id: 11, restored: 88, conflicts: 2, failed: 0, errors: [] }),
      "plan.create_quarantine_purge": () => ({ plan: { ...PLAN, source: "quarantine" }, rejected: [] }),
    });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const q = screen.getByRole("region", { name: "Quarentena" });
    expect(within(q).getByText(/passaram de 7 dias/)).toBeInTheDocument();
    expect(within(q).getByText(/prazo de 7 dias vencido/)).toBeInTheDocument();
    fireEvent.click(within(q).getAllByRole("button", { name: "Restaurar" })[0]);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(within(q).getByText(/88 arquivo\(s\) restaurado\(s\).*2 não foram restaurados.*nada foi sobrescrito/)).toBeInTheDocument();
    fireEvent.click(within(q).getByRole("button", { name: "Restaurar os restantes com outro nome" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "quarantine.restore_group").map((c) => c[1])).toEqual([{ operation_id: 11, keep_both: false }, { operation_id: 11, keep_both: true }]);
    fireEvent.click(within(q).getByRole("button", { name: "Esvaziar vencidos" }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "plan.create_quarantine_purge")[0][1]).toEqual({ expired_only: true });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(calls(call, "plan.authorize")).toHaveLength(0);
  });

  it("4D-2: pastas protegidas e Otimização de Entrega podem ser selecionadas, com aviso de UAC e de exclusão permanente", async () => {
    const R: CleanupResult = {
      ...RESULT,
      categories: [
        category({ id: "windows_temp", label: "Temporários do Windows", requires_admin: true, found: true, files: 16, bytes: 2 * MB,
          recoverable_files: 16, recoverable_bytes: 2 * MB, paths: [path("C:\\WINDOWS\\Temp", 2 * MB)] }),
        category({ id: "delivery_optimization", label: "Cache da Otimização de Entrega", kind: "do_cache", group: "windows_update",
          requires_admin: true, found: true, bytes: 174 * MB, recoverable_bytes: 174 * MB,
          paths: [path("C:\\WINDOWS\\ServiceProfiles\\x\\Cache", 174 * MB)] }),
      ],
    };
    const call = engine({ "cleanup.last": () => ({ result: R }), "plan.create_cleanup": () => ({ plan: PLAN, rejected: [] }) });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(screen.getAllByLabelText("Exige administrador")).toHaveLength(2);
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar Temporários do Windows" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Selecionar Cache da Otimização de Entrega" }));
    fireEvent.click(screen.getByRole("button", { name: /Cache da Otimização de Entrega/ }));
    expect(screen.getByText(/comando oficial do Windows e é exclusão permanente/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Abrir pasta C:\\WINDOWS\\ServiceProfiles/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Temporários do Windows/ }));
    expect(screen.getByText(/só entram os arquivos que o aplicativo consegue ver agora/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Revisar limpeza/ }));
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(calls(call, "plan.create_cleanup")[0][1]).toEqual({ rules: ["windows_temp", "delivery_optimization"] });
  });

  it("quarentena: grupo de pasta protegida avisa e mostra a espera pelo UAC ao restaurar", async () => {
    let release: (v: unknown) => void = () => {};
    const Q: QuarantineSummary = {
      ...EMPTY_Q, files: 3, bytes: MB,
      groups: [{ operation_id: 20, plan_id: 8, label: "Temporários do Windows", path: "C:\\WINDOWS\\Temp", files: 3, bytes: MB,
        created_at: "2026-12-07T10:00:00+00:00", expires_at: "2099-12-14T10:00:00+00:00", expired: false, requires_admin: true }],
    };
    engine({
      "quarantine.summary": () => Q,
      "quarantine.restore_group": () => new Promise((r) => { release = r; }),
    });
    render(<Cleanup />);
    await act(() => vi.advanceTimersByTimeAsync(50));
    const q = screen.getByRole("region", { name: "Quarentena" });
    expect(q).toHaveTextContent(/restaurar ou excluir pede permissão de administrador \(UAC\)/);
    fireEvent.click(within(q).getByRole("button", { name: "Restaurar" }));
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(q).toHaveTextContent("Aguardando sua permissão no Windows (UAC)…");
    release({ operation_id: 20, restored: 3, conflicts: 0, failed: 0, errors: [] });
    await act(() => vi.advanceTimersByTimeAsync(50));
    expect(q).toHaveTextContent("3 arquivo(s) restaurado(s)");
  });
});
