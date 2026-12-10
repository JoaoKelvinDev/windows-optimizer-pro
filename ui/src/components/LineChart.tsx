import { useEffect, useMemo, useRef, useState } from "react";

export interface ChartPoint {
  t: number; // epoch em segundos
  v: number | null;
}

interface Props {
  title: string;
  points: ChartPoint[];
  /** janela de tempo exibida, terminando em `now` */
  windowSeconds: number;
  now: number;
  height?: number;
  /** rótulos das pontas do eixo de tempo (padrão: "-N min" e "agora") */
  startLabel?: string;
  endLabel?: string;
}

const PAD = { top: 8, right: 8, bottom: 20, left: 34 };
const Y_TICKS = [0, 50, 100];

const timeFmt = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const pctFmt = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

function windowLabel(s: number): string {
  return s >= 60 ? `-${Math.round(s / 60)} min` : `-${s} s`;
}

/**
 * Gráfico de linha de uma única série percentual (0–100%), com escala fixa para que
 * gráficos lado a lado sejam comparáveis. Lacunas (valores null) quebram a linha
 * em vez de serem interpoladas. Hover: linha-guia + tooltip. Tabela acessível oculta.
 */
export function LineChart({ title, points, windowSeconds, now, height = 150, startLabel, endLabel }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(480);
  const [hover, setHover] = useState<ChartPoint | null>(null);

  useEffect(() => {
    const el = wrap.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.max(200, entry.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const start = now - windowSeconds;
  const visible = useMemo(() => points.filter((p) => p.t >= start && p.t <= now), [points, start, now]);

  const plotW = width - PAD.left - PAD.right;
  const plotH = height - PAD.top - PAD.bottom;
  const x = (t: number) => PAD.left + ((t - start) / windowSeconds) * plotW;
  const y = (v: number) => PAD.top + (1 - Math.min(100, Math.max(0, v)) / 100) * plotH;

  // Segmentos contínuos (sem atravessar lacunas).
  const segments = useMemo(() => {
    const segs: ChartPoint[][] = [];
    let cur: ChartPoint[] = [];
    for (const p of visible) {
      if (p.v === null) {
        if (cur.length) segs.push(cur);
        cur = [];
      } else cur.push(p);
    }
    if (cur.length) segs.push(cur);
    return segs;
  }, [visible]);

  const baseline = PAD.top + plotH;
  // Ponto isolado vira um traço curto para continuar visível.
  const linePath = (seg: ChartPoint[]) =>
    seg.length === 1
      ? `M${(x(seg[0].t) - 1.5).toFixed(1)},${y(seg[0].v!).toFixed(1)}h3`
      : seg.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v!).toFixed(1)}`).join("");

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!visible.length) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * width;
    const t = start + ((px - PAD.left) / plotW) * windowSeconds;
    let best = visible[0];
    for (const p of visible) if (Math.abs(p.t - t) < Math.abs(best.t - t)) best = p;
    setHover(best);
  };

  const recent = visible.slice(-10).reverse();

  return (
    <div ref={wrap} className="relative">
      <svg
        role="img"
        aria-label={`${title}: gráfico dos últimos ${windowLabel(windowSeconds).slice(1)}`}
        width="100%"
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
        className="block touch-none"
      >
        {Y_TICKS.map((v) => (
          <g key={v}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} stroke="var(--color-line)" strokeWidth={1} />
            <text x={PAD.left - 6} y={y(v) + 4} textAnchor="end" fontSize={10} fill="var(--color-faint)">
              {v}%
            </text>
          </g>
        ))}
        <text x={PAD.left} y={height - 4} fontSize={10} fill="var(--color-faint)">
          {startLabel ?? windowLabel(windowSeconds)}
        </text>
        <text x={width - PAD.right} y={height - 4} textAnchor="end" fontSize={10} fill="var(--color-faint)">
          {endLabel ?? "agora"}
        </text>

        {segments.map((seg, i) => (
          <path
            key={i}
            d={linePath(seg)}
            fill="none"
            stroke="var(--color-accent)"
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ))}

        {hover && hover.v !== null && (
          <g pointerEvents="none">
            <line x1={x(hover.t)} x2={x(hover.t)} y1={PAD.top} y2={baseline} stroke="var(--color-muted)" strokeWidth={1} strokeDasharray="3 3" />
            <circle cx={x(hover.t)} cy={y(hover.v)} r={4} fill="var(--color-accent)" stroke="var(--color-panel)" strokeWidth={2} />
          </g>
        )}
      </svg>

      {hover && (
        <div
          role="tooltip"
          className="pointer-events-none absolute top-1 rounded-md border border-line bg-panel-2 px-2 py-1 text-[12px] whitespace-nowrap shadow-lg"
          style={{
            left: `${(x(hover.t) / width) * 100}%`,
            transform: x(hover.t) > width * 0.6 ? "translateX(calc(-100% - 8px))" : "translateX(8px)",
          }}
        >
          <span className="text-muted">{timeFmt.format(hover.t * 1000)}</span>{" "}
          <span className="font-semibold text-fg">{hover.v === null ? "sem leitura" : `${pctFmt.format(hover.v)}%`}</span>
        </div>
      )}

      {/* sr-only no invólucro: uma <table> com sr-only cresce até o conteúdo e gera rolagem horizontal */}
      <div className="sr-only">
        <table>
          <caption>{title} — leituras mais recentes</caption>
          <thead>
            <tr>
              <th>Horário</th>
              <th>Valor</th>
            </tr>
          </thead>
          <tbody>
            {recent.map((p) => (
              <tr key={p.t}>
                <td>{timeFmt.format(p.t * 1000)}</td>
                <td>{p.v === null ? "sem leitura" : `${pctFmt.format(p.v)}%`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
