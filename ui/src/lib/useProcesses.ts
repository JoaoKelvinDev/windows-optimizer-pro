import { useEffect, useRef, useState } from "react";
import { call, EngineError } from "./rpc";
import type { ProcessList } from "./types";
import { useAppHidden } from "./useAppVisibility";

export const PROCESSES_REFRESH_SECONDS = 3;

export interface LiveProcesses {
  data: ProcessList | null;
  error: string | null;
  paused: boolean;
}

/**
 * processes.list a cada 3 s (somente leitura), com setTimeout encadeado
 * (sem coletas sobrepostas) e pausa quando a janela é minimizada.
 */
export function useProcesses(): LiveProcesses {
  const [data, setData] = useState<ProcessList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const hidden = useAppHidden();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (hidden) return;
    let alive = true;
    const tick = async () => {
      try {
        const r = await call<ProcessList>("processes.list");
        if (!alive) return;
        setData(r);
        setError(null);
      } catch (e) {
        if (alive) setError(e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");
      }
      if (alive) timer.current = setTimeout(tick, PROCESSES_REFRESH_SECONDS * 1000);
    };
    void tick();
    return () => {
      alive = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, [hidden]);

  return { data, error, paused: hidden };
}
