import { useCallback, useEffect, useRef, useState } from "react";
import { call, EngineError } from "./rpc";
import { useAppHidden } from "./useAppVisibility";

/** Enquanto o motor ainda calcula algo em segundo plano, relê a lista (do cache dele) neste intervalo. */
export const PENDING_POLL_MS = 2000;

export interface EngineList<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  refresh: () => void;
}

const errorText = (e: unknown) => (e instanceof EngineError ? e.message : "Falha inesperada ao consultar o motor.");

/**
 * Lista somente leitura que muda pouco (aplicativos, inicialização, serviços): carrega ao abrir a
 * tela e quando o usuário pede (refresh: true = nova coleta). Só relê sozinha enquanto
 * `pendingOf(data)` > 0 (tamanhos, assinaturas…), e pausa com a janela minimizada.
 */
export function useEngineList<T>(method: string, pendingOf: (data: T) => number): EngineList<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [generation, setGeneration] = useState(0);
  const hidden = useAppHidden();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingFn = useRef(pendingOf);
  pendingFn.current = pendingOf;

  useEffect(() => {
    let alive = true;
    setLoading(true);
    call<T>(method, generation > 0 ? { refresh: true } : {})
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
  }, [method, generation]);

  const pending = data ? pendingFn.current(data) : 0;
  useEffect(() => {
    if (pending === 0 || hidden || loading) return;
    let alive = true;
    timer.current = setTimeout(() => {
      call<T>(method)
        .then((r) => alive && setData(r))
        .catch((e) => alive && setError(errorText(e)));
    }, PENDING_POLL_MS);
    return () => {
      alive = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, [method, data, pending, hidden, loading]);

  const refresh = useCallback(() => setGeneration((g) => g + 1), []);
  return { data, error, loading, refresh };
}
