import { useCallback, useEffect, useRef, useState } from "react";
import { call, EngineError } from "./rpc";
import type { AppList } from "./types";
import { useAppHidden } from "./useAppVisibility";

/** Enquanto houver pastas sendo medidas, relê a lista (do cache do motor) neste intervalo. */
export const SIZE_POLL_MS = 2000;

export interface InstalledApps {
  data: AppList | null;
  error: string | null;
  loading: boolean;
  refresh: () => void;
}

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");

/**
 * apps.list (somente leitura). Programas instalados mudam pouco: carrega ao abrir a tela e
 * quando o usuário pede; só relê sozinho enquanto o motor ainda mede tamanhos de pastas.
 */
export function useApps(): InstalledApps {
  const [data, setData] = useState<AppList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [generation, setGeneration] = useState(0);
  const hidden = useAppHidden();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    call<AppList>("apps.list", generation > 0 ? { refresh: true } : {})
      .then((r) => {
        if (!alive) return;
        setData(r);
        setError(null);
      })
      .catch((e) => alive && setError(errorText(e)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [generation]);

  const pending = data?.sizes_pending ?? 0;
  useEffect(() => {
    if (pending === 0 || hidden || loading) return;
    let alive = true;
    timer.current = setTimeout(() => {
      call<AppList>("apps.list")
        .then((r) => alive && setData(r))
        .catch((e) => alive && setError(errorText(e)));
    }, SIZE_POLL_MS);
    return () => {
      alive = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, [data, pending, hidden, loading]);

  const refresh = useCallback(() => setGeneration((g) => g + 1), []);
  return { data, error, loading, refresh };
}
