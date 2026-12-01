import { useCallback, useEffect, useRef, useState } from "react";
import { call, EngineError } from "./rpc";
import type { Alert, AppSettings, HistoryPoint, MetricsSample } from "./types";

export const HISTORY_SECONDS = 30 * 60;
export const REFRESH_OPTIONS = [1, 2, 5, 10] as const;

export interface LiveMetrics {
  points: HistoryPoint[];
  latest: MetricsSample | null;
  alerts: Alert[];
  error: string | null;
  refreshSeconds: number;
  paused: boolean;
  setRefreshSeconds: (s: number) => Promise<void>;
}

function errorText(e: unknown): string {
  return e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.";
}

/**
 * Coleta periódica via metrics.sample (somente leitura).
 * - usa setTimeout encadeado: nunca há duas coletas sobrepostas;
 * - pausa quando a janela é minimizada (evento do app) ou a página fica oculta.
 */
export function useLiveMetrics(): LiveMetrics {
  const [points, setPoints] = useState<HistoryPoint[]>([]);
  const [latest, setLatest] = useState<MetricsSample | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [refreshSeconds, setRefresh] = useState<number | null>(null);
  const [hidden, setHidden] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Configuração e histórico da sessão (o motor guarda os últimos 30 min).
  useEffect(() => {
    let alive = true;
    Promise.all([call<AppSettings>("settings.get_all"), call<{ points: HistoryPoint[] }>("metrics.history")])
      .then(([settings, history]) => {
        if (!alive) return;
        setRefresh(settings["dashboard.refresh_seconds"]);
        setPoints(history.points);
      })
      .catch((e) => {
        if (!alive) return;
        setError(errorText(e));
        setRefresh(2); // padrão documentado; continua tentando coletar
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const onApp = (e: Event) => setHidden((e as CustomEvent<string>).detail === "hidden");
    const onDoc = () => setHidden(document.visibilityState === "hidden");
    window.addEventListener("wop:visibility", onApp);
    document.addEventListener("visibilitychange", onDoc);
    return () => {
      window.removeEventListener("wop:visibility", onApp);
      document.removeEventListener("visibilitychange", onDoc);
    };
  }, []);

  useEffect(() => {
    if (refreshSeconds === null || hidden) return;
    let alive = true;

    const tick = async () => {
      try {
        const r = await call<{ sample: MetricsSample; alerts: Alert[] }>("metrics.sample");
        if (!alive) return;
        const s = r.sample;
        setLatest(s);
        setAlerts(r.alerts);
        setError(null);
        setPoints((prev) => {
          const next = [...prev, { t: s.t, cpu: s.cpu.percent, ram: s.memory.percent, disk: s.disk.active_percent }];
          const cutoff = s.t - HISTORY_SECONDS;
          return next[0] && next[0].t < cutoff ? next.filter((p) => p.t >= cutoff) : next;
        });
      } catch (e) {
        if (alive) setError(errorText(e));
      }
      if (alive) timer.current = setTimeout(tick, refreshSeconds * 1000);
    };

    void tick();
    return () => {
      alive = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, [refreshSeconds, hidden]);

  const setRefreshSeconds = useCallback(async (s: number) => {
    const settings = await call<AppSettings>("settings.set", { key: "dashboard.refresh_seconds", value: s });
    setRefresh(settings["dashboard.refresh_seconds"]);
  }, []);

  return {
    points,
    latest,
    alerts,
    error,
    refreshSeconds: refreshSeconds ?? 2,
    paused: hidden,
    setRefreshSeconds,
  };
}
