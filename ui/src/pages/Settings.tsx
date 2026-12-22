import { Check, FolderOpen, Info, ShieldCheck, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import jkLogo from "../assets/jk-logo.jpg";
import { formatBytes } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { AppInfo, AppSettings, RetentionResult } from "../lib/types";
import { REFRESH_OPTIONS } from "../lib/useLiveMetrics";

/**
 * Configurações (Etapa 5C). Tudo aqui grava só no banco do próprio aplicativo.
 * A retenção do histórico só apaga registros que não podem mais ser desfeitos, e pede confirmação quando apaga algo.
 */

const PERF_OPTIONS = [
  { s: 30, label: "30 segundos" }, { s: 60, label: "1 minuto" }, { s: 120, label: "2 minutos" }, { s: 300, label: "5 minutos" },
];
const RETENTION = [
  { d: 0, label: "Sempre" }, { d: 30, label: "30 dias" }, { d: 90, label: "90 dias" }, { d: 180, label: "180 dias" }, { d: 365, label: "1 ano" },
];
const nf = new Intl.NumberFormat("pt-BR");
const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao falar com o motor.");
const selectCls = "rounded-md border border-line bg-panel-2 px-2 py-1 text-[13px]";

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line/50 py-3 first:border-t-0">
      <div className="min-w-0 max-w-xl [overflow-wrap:anywhere]">
        <div className="text-[13px]">{label}</div>
        {hint && <div className="text-[12px] text-faint">{hint}</div>}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="rounded-lg border border-line bg-panel px-4 py-3">
      <h2 className="mb-1 text-[14px] font-medium">{title}</h2>
      {children}
    </section>
  );
}

export function Settings() {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [pending, setPending] = useState<{ days: number; preview: RetentionResult } | null>(null);
  const [retentionMsg, setRetentionMsg] = useState<string | null>(null);

  const loadInfo = useCallback(() => {
    call<AppInfo>("app.info").then(setInfo).catch((e) => setError(errorText(e)));
  }, []);

  useEffect(() => {
    call<AppSettings>("settings.get_all").then(setSettings).catch((e) => setError(errorText(e)));
    loadInfo();
  }, [loadInfo]);

  const save = async (key: keyof AppSettings, value: number | boolean, label: string) => {
    setError(null);
    setSaved(null);
    try {
      setSettings(await call<AppSettings>("settings.set", { key, value }));
      setSaved(label);
    } catch (e) {
      setError(errorText(e));
    }
  };

  const applyRetention = async (days: number) => {
    setError(null);
    try {
      const r = await call<RetentionResult>("history.set_retention", { days });
      setSettings((s) => (s ? { ...s, "history.retention_days": days } : s));
      setRetentionMsg(r.operations ? `${nf.format(r.operations)} registro(s) antigo(s) removido(s) do Histórico.` : "Retenção salva. Nenhum registro precisou ser removido.");
      setPending(null);
      loadInfo();
    } catch (e) {
      setError(errorText(e));
    }
  };

  const chooseRetention = async (days: number) => {
    setRetentionMsg(null);
    setPending(null);
    if (days === 0) return applyRetention(0);
    try {
      const preview = await call<RetentionResult>("history.retention_preview", { days });
      if (preview.operations === 0) return applyRetention(days);
      setPending({ days, preview });
    } catch (e) {
      setError(errorText(e));
    }
  };

  const openFolder = () => {
    call("app.open_data_folder").catch((e) => setError(errorText(e)));
  };

  const retention = settings?.["history.retention_days"] ?? 0;

  return (
    <div className="mx-auto max-w-4xl space-y-5 px-4 md:px-8 py-5 md:py-8">
      <header>
        <h1 className="font-display text-2xl font-semibold">Configurações</h1>
        <p className="mt-1 text-sm text-muted">Preferências do aplicativo. Nada aqui altera o Windows: tudo fica no banco do próprio aplicativo.</p>
      </header>

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-bad/40 bg-bad/5 px-4 py-3 text-[13px]">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-bad" />
          <span className="text-muted">{error}</span>
        </div>
      )}
      {saved && <p role="status" className="flex items-center gap-1.5 text-[12px] text-ok"><Check size={13} /> {saved}: salvo.</p>}

      {settings && (
        <Section title="Geral">
          <Row label="Intervalo de atualização do Dashboard" hint="Com a janela minimizada a coleta pausa.">
            <select aria-label="Intervalo de atualização do Dashboard" className={selectCls} value={settings["dashboard.refresh_seconds"]}
              onChange={(e) => void save("dashboard.refresh_seconds", Number(e.target.value), "Intervalo do Dashboard")}>
              {REFRESH_OPTIONS.map((o) => <option key={o} value={o}>{o} s</option>)}
            </select>
          </Row>
          <Row label="Duração padrão da medição de desempenho" hint="Medições mais longas dão resultados mais confiáveis. Dá para trocar em cada medição.">
            <select aria-label="Duração padrão da medição de desempenho" className={selectCls} value={settings["performance.default_seconds"] ?? 120}
              onChange={(e) => void save("performance.default_seconds", Number(e.target.value), "Duração da medição")}>
              {PERF_OPTIONS.map((o) => <option key={o.s} value={o.s}>{o.label}</option>)}
            </select>
          </Row>
          <Row label="Incluir o armazenamento na análise completa" hint="Mapeia as pastas da unidade do Windows: deixa a análise bem mais demorada (minutos).">
            <input type="checkbox" aria-label="Incluir o armazenamento na análise completa" className="h-4 w-4"
              checked={settings["scan.include_storage"] ?? false}
              onChange={(e) => void save("scan.include_storage", e.target.checked, "Armazenamento na análise")} />
          </Row>
        </Section>
      )}

      {settings && (
        <Section title="Histórico">
          <Row label="Guardar registros que não podem mais ser desfeitos por"
            hint="Ex.: desinstalações, processos encerrados, itens já revertidos. O que ainda pode ser desfeito nunca é apagado. Aplicado agora e a cada abertura.">
            <select aria-label="Retenção do histórico" className={selectCls} value={pending?.days ?? retention}
              onChange={(e) => void chooseRetention(Number(e.target.value))}>
              {RETENTION.map((o) => <option key={o.d} value={o.d}>{o.label}</option>)}
            </select>
          </Row>
          {pending && (
            <div role="alertdialog" aria-label="Confirmar retenção" className="mb-3 rounded-md border border-warn/50 bg-warn/5 p-3 text-[12px]">
              <p>
                Isso remove do Histórico <strong>{nf.format(pending.preview.operations)} registro(s)</strong> de {nf.format(pending.preview.plans)} plano(s)
                com mais de {pending.days} dias, que não podem mais ser desfeitos. Não dá para recuperar esses registros depois.
                Arquivos e configurações do Windows não são alterados.
              </p>
              <div className="mt-2 flex gap-2">
                <button type="button" onClick={() => void applyRetention(pending.days)}
                  className="rounded-md border border-warn/60 bg-warn/15 px-3 py-1 hover:bg-warn/25">Remover e salvar</button>
                <button type="button" onClick={() => setPending(null)} className="rounded-md border border-line px-3 py-1 hover:border-fg/40">Cancelar</button>
              </div>
            </div>
          )}
          {retentionMsg && <p role="status" className="mb-2 text-[12px] text-ok">{retentionMsg}</p>}
        </Section>
      )}

      <Section title="Dados do aplicativo">
        {info ? (
          <>
            <Row label="Pasta de dados" hint={info.data_dir}>
              <button type="button" onClick={openFolder}
                className="inline-flex items-center gap-1.5 rounded-md border border-line px-3 py-1.5 text-[13px] hover:border-fg/40">
                <FolderOpen size={14} /> Abrir pasta
              </button>
            </Row>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1 border-t border-line/50 py-3 text-[12px]">
              <dt className="text-faint">Banco de dados</dt><dd className="tabular-nums">{formatBytes(info.database_bytes)}</dd>
              <dt className="text-faint">Quarentena</dt>
              <dd className="tabular-nums">{formatBytes(info.quarantine_bytes)} · {nf.format(info.quarantine_files)} arquivo(s) <span className="text-faint">— gerenciada na tela Limpeza inteligente; o espaço só volta ao esvaziar.</span></dd>
              <dt className="text-faint">Registros (logs)</dt><dd className="tabular-nums">{formatBytes(info.logs_bytes)} <span className="text-faint">— até 6 arquivos de 1 MB, os mais antigos saem sozinhos.</span></dd>
            </dl>
          </>
        ) : <p className="py-2 text-[12px] text-faint">Carregando…</p>}
      </Section>

      <Section title="Sobre">
        <div className="flex items-center gap-4 border-b border-line/50 py-3">
          <img src={jkLogo} alt="Logo JK Systems" width={96} height={96} className="size-24 shrink-0 rounded-full" draggable={false} />
          <div className="text-[12px] leading-relaxed">
            <div className="font-display text-[15px] font-semibold text-fg">Windows Optimizer Pro</div>
            <div className="text-muted">Desenvolvido por <span className="font-medium text-fg">JK Systems</span> — Soluções Digitais</div>
            <div className="text-faint">© 2026 JK Systems. Todos os direitos reservados.</div>
          </div>
        </div>
        {info && (
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1 py-2 text-[12px]">
            <dt className="text-faint">Versão</dt><dd>Windows Optimizer Pro {info.engine}{info.frozen ? "" : " (desenvolvimento)"}</dd>
            <dt className="text-faint">Motor</dt><dd>Python {info.python} · esquema do banco v{info.schema_version}</dd>
            <dt className="text-faint">Índice de saúde</dt><dd>Metodologia v{info.health_methodology}</dd>
          </dl>
        )}
        <p className="flex items-start gap-2 border-t border-line/50 py-3 text-[12px] text-muted">
          <ShieldCheck size={14} className="mt-0.5 shrink-0 text-ok" />
          Tudo é analisado no próprio computador. O aplicativo só usa a internet quando você clica em verificar atualizações de drivers, pelo Windows Update. Analisar não altera nada: qualquer mudança exige sua seleção e dupla confirmação.
        </p>
        <p className="flex items-start gap-2 pb-2 text-[12px] text-faint">
          <Info size={14} className="mt-0.5 shrink-0" /> O tamanho mínimo da janela é 640 × 480.
        </p>
      </Section>
    </div>
  );
}
