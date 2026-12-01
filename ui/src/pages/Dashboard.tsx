import {
  BatteryMedium,
  CircuitBoard,
  Cpu,
  HardDrive,
  Info,
  LoaderCircle,
  MemoryStick,
  Monitor,
  RefreshCw,
  Thermometer,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { FieldValue, Row } from "../components/FieldValue";
import { formatBytes, formatDateTime, formatDuration, formatPercent } from "../lib/format";
import { call, EngineError } from "../lib/rpc";
import type { SystemInfo, Volume } from "../lib/types";

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; info: SystemInfo; refreshing: boolean };

export function Dashboard() {
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(async () => {
    setState((s) => (s.kind === "ready" ? { ...s, refreshing: true } : { kind: "loading" }));
    try {
      const info = await call<SystemInfo>("system.info");
      setState({ kind: "ready", info, refreshing: false });
    } catch (e) {
      const message = e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.";
      setState({ kind: "error", message });
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="mx-auto max-w-6xl px-8 py-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold">Dashboard</h1>
          <p className="mt-1 text-sm text-muted">
            {state.kind === "ready"
              ? `Informações coletadas em ${formatDateTime(state.info.collected_at)} (${state.info.duration_ms} ms) — somente leitura.`
              : "Informações deste computador — somente leitura."}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={state.kind === "loading" || (state.kind === "ready" && state.refreshing)}
          className="inline-flex items-center gap-2 rounded-md border border-line bg-panel-2 px-3 py-1.5 text-[13px] hover:border-accent/60 disabled:opacity-50"
        >
          <RefreshCw size={14} className={state.kind === "ready" && state.refreshing ? "animate-spin" : ""} />
          Atualizar informações
        </button>
      </header>

      <div className="mb-6 flex items-start gap-2.5 rounded-lg border border-accent/25 bg-accent/5 px-4 py-3 text-[13px] text-muted">
        <Info size={16} className="mt-0.5 shrink-0 text-accent" />
        <span>
          Indicadores em tempo real (CPU, RAM, disco), índice de saúde e recomendações chegam na Fase 2.
          Por enquanto, este painel mostra o inventário do computador.
        </span>
      </div>

      {state.kind === "loading" && (
        <div className="flex items-center gap-2 py-16 text-muted" role="status">
          <LoaderCircle size={18} className="animate-spin" /> Coletando informações do sistema…
        </div>
      )}

      {state.kind === "error" && (
        <div role="alert" className="rounded-xl border border-bad/40 bg-bad/5 p-5">
          <div className="mb-1 flex items-center gap-2 font-medium text-bad">
            <TriangleAlert size={16} /> Não foi possível obter as informações
          </div>
          <p className="mb-4 text-sm text-muted">{state.message}</p>
          <button
            type="button"
            onClick={() => void load()}
            className="rounded-md border border-line bg-panel-2 px-3 py-1.5 text-[13px] hover:border-accent/60"
          >
            Tentar novamente
          </button>
        </div>
      )}

      {state.kind === "ready" && <SystemCards info={state.info} />}
    </div>
  );
}

function Card({ icon: Icon, title, children, wide }: { icon: LucideIcon; title: string; children: ReactNode; wide?: boolean }) {
  return (
    <section className={`rounded-xl border border-line bg-panel p-5 ${wide ? "lg:col-span-2" : ""}`}>
      <h2 className="mb-3 flex items-center gap-2 text-[13px] font-semibold tracking-wide text-muted uppercase">
        <Icon size={15} className="text-accent" />
        {title}
      </h2>
      {children}
    </section>
  );
}

function UsageBar({ percent }: { percent: number }) {
  const tone = percent >= 90 ? "bg-bad" : percent >= 75 ? "bg-warn" : "bg-ok";
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-line" aria-hidden>
      <div className={`h-full ${tone}`} style={{ width: `${Math.min(100, Math.max(0, percent))}%` }} />
    </div>
  );
}

function Unavailable({ reason }: { reason?: string }) {
  return <FieldValue field={{ value: null, reason }} />;
}

function SystemCards({ info }: { info: SystemInfo }) {
  const { os, cpu, board, memory } = info;
  const mhz = (v: number) => `${(v / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 2 })} GHz`;

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {info.errors.length > 0 && (
        <div role="alert" className="rounded-lg border border-warn/40 bg-warn/5 px-4 py-3 text-[13px] text-warn lg:col-span-2">
          Coleta parcial: {info.errors.map((e) => e.section).join(", ")} falharam. Detalhes no log local.
        </div>
      )}

      <Card icon={Monitor} title="Windows">
        <dl>
          <Row label="Sistema"><FieldValue field={os.name} /></Row>
          <Row label="Versão"><FieldValue field={os.display_version} /></Row>
          <Row label="Compilação"><FieldValue field={os.build} /></Row>
          <Row label="Edição"><FieldValue field={os.edition} /></Row>
          <Row label="Arquitetura"><FieldValue field={os.architecture} /></Row>
          <Row label="Ligado há"><FieldValue field={os.uptime_seconds} format={formatDuration} /></Row>
        </dl>
      </Card>

      <Card icon={Cpu} title="Processador">
        <dl>
          <Row label="Modelo"><FieldValue field={cpu.model} /></Row>
          <Row label="Fabricante"><FieldValue field={cpu.manufacturer} /></Row>
          <Row label="Núcleos / threads">
            <FieldValue field={cpu.cores} /> / <FieldValue field={cpu.threads} />
          </Row>
          <Row label="Clock base"><FieldValue field={cpu.max_clock_mhz} format={mhz} /></Row>
        </dl>
      </Card>

      <Card icon={MemoryStick} title="Memória RAM">
        <dl>
          <Row label="Total"><FieldValue field={memory.total_bytes} format={formatBytes} /></Row>
          <Row label="Disponível agora"><FieldValue field={memory.available_bytes} format={formatBytes} /></Row>
          <Row label="Em uso agora"><FieldValue field={memory.percent_used} format={formatPercent} /></Row>
        </dl>
        <h3 className="mt-3 mb-1 text-[12px] text-faint">Módulos</h3>
        {memory.modules.value === null ? (
          <Unavailable reason={memory.modules.reason} />
        ) : (
          <ul className="space-y-1.5 text-[13px]">
            {memory.modules.value.map((m, i) => (
              <li key={i} className="rounded-md bg-panel-2 px-3 py-2">
                <div className="flex flex-wrap gap-x-2">
                  <FieldValue field={m.capacity_bytes} format={formatBytes} />
                  <FieldValue field={m.type} />
                  <FieldValue field={m.speed_mhz} format={(v) => `${v} MT/s`} />
                </div>
                <div className="text-[12px] text-muted">
                  <FieldValue field={m.slot} /> · <FieldValue field={m.manufacturer} /> · <FieldValue field={m.part_number} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card icon={CircuitBoard} title="Equipamento">
        <dl>
          <Row label="Fabricante"><FieldValue field={board.system_manufacturer} /></Row>
          <Row label="Modelo"><FieldValue field={board.system_model} /></Row>
          <Row label="Tipo"><FieldValue field={board.form_factor} /></Row>
          <Row label="Placa-mãe">
            <FieldValue field={board.board_manufacturer} /> <FieldValue field={board.board_model} />
          </Row>
          <Row label="BIOS">
            <FieldValue field={board.bios_manufacturer} /> <FieldValue field={board.bios_version} />
          </Row>
        </dl>
      </Card>

      <Card icon={HardDrive} title="Armazenamento" wide>
        <div className="grid gap-5 md:grid-cols-2">
          <div>
            <h3 className="mb-1 text-[12px] text-faint">Unidades</h3>
            {info.volumes.value === null ? (
              <Unavailable reason={info.volumes.reason} />
            ) : (
              <ul className="space-y-3">
                {info.volumes.value.map((v, i) => (
                  <VolumeRow key={i} v={v} />
                ))}
              </ul>
            )}
          </div>
          <div>
            <h3 className="mb-1 text-[12px] text-faint">Discos físicos</h3>
            {info.physical_disks.value === null ? (
              <Unavailable reason={info.physical_disks.reason} />
            ) : (
              <ul className="space-y-1.5 text-[13px]">
                {info.physical_disks.value.map((d, i) => (
                  <li key={i} className="rounded-md bg-panel-2 px-3 py-2">
                    <FieldValue field={d.model} />
                    <div className="text-[12px] text-muted">
                      <FieldValue field={d.type} /> · <FieldValue field={d.bus} /> ·{" "}
                      <FieldValue field={d.size_bytes} format={formatBytes} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </Card>

      <Card icon={Monitor} title="Vídeo">
        {info.gpus.value === null ? (
          <Unavailable reason={info.gpus.reason} />
        ) : (
          <ul className="space-y-1.5 text-[13px]">
            {info.gpus.value.map((g, i) => (
              <li key={i} className="rounded-md bg-panel-2 px-3 py-2">
                <FieldValue field={g.name} />
                <dl className="mt-1">
                  <Row label="Memória dedicada"><FieldValue field={g.dedicated_memory_bytes} format={formatBytes} /></Row>
                  <Row label="Driver"><FieldValue field={g.driver_version} /></Row>
                </dl>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card icon={BatteryMedium} title="Energia e sensores">
        <dl>
          {info.battery.value === null ? (
            <Row label="Bateria"><Unavailable reason={info.battery.reason} /></Row>
          ) : (
            <>
              <Row label="Bateria"><FieldValue field={info.battery.value.percent} format={formatPercent} /></Row>
              <Row label="Na tomada">
                <FieldValue field={info.battery.value.plugged_in} format={(v) => (v ? "Sim" : "Não")} />
              </Row>
              <Row label="Tempo restante">
                <FieldValue field={info.battery.value.seconds_left} format={formatDuration} />
              </Row>
            </>
          )}
          <Row label="Temperatura">
            {info.temperatures.value === null ? (
              <span className="inline-flex gap-1.5">
                <Thermometer size={14} className="mt-0.5 shrink-0 text-faint" />
                <Unavailable reason={info.temperatures.reason} />
              </span>
            ) : (
              info.temperatures.value.map((t, i) => (
                <div key={i}>
                  <FieldValue field={t.celsius} format={(c) => `${c.toLocaleString("pt-BR")} °C`} />
                </div>
              ))
            )}
          </Row>
        </dl>
      </Card>
    </div>
  );
}

function VolumeRow({ v }: { v: Volume }) {
  const pct = v.percent_used.value;
  return (
    <li className="text-[13px]">
      <div className="mb-1 flex items-baseline justify-between gap-2">
        <span className="font-medium">
          <FieldValue field={v.mountpoint} /> <span className="text-[12px] text-faint"><FieldValue field={v.filesystem} /></span>
        </span>
        {pct !== null && (
          <span className="text-[12px] text-muted">
            <FieldValue field={v.free_bytes} format={formatBytes} /> livres de{" "}
            <FieldValue field={v.total_bytes} format={formatBytes} />
          </span>
        )}
      </div>
      {pct !== null ? <UsageBar percent={pct} /> : <Unavailable reason={v.percent_used.reason} />}
    </li>
  );
}
