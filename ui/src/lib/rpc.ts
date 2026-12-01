/**
 * Única camada da interface que conhece a ponte do pywebview (ARCHITECTURE.md 4.1).
 * Trocar o shell desktop no futuro significa reescrever só este arquivo.
 *
 * Não há dados de exemplo: sem o motor conectado, toda chamada falha com erro explícito.
 */

export interface EngineErrorInfo {
  code: number;
  message: string;
  data?: unknown;
}

type BridgeResponse =
  | { ok: true; result: unknown }
  | { ok: false; error: EngineErrorInfo };

interface PywebviewApi {
  call(method: string, params: Record<string, unknown>): Promise<BridgeResponse>;
}

declare global {
  interface Window {
    pywebview?: { api: PywebviewApi };
  }
}

export const ENGINE_NOT_CONNECTED = -1;

export class EngineError extends Error {
  readonly code: number;
  readonly data?: unknown;

  constructor(info: EngineErrorInfo) {
    super(info.message);
    this.name = "EngineError";
    this.code = info.code;
    this.data = info.data;
  }
}

function hasBridge(): boolean {
  return typeof window.pywebview?.api?.call === "function";
}

export function waitForBridge(timeoutMs = 5000): Promise<PywebviewApi> {
  if (hasBridge()) return Promise.resolve(window.pywebview!.api);
  return new Promise((resolve, reject) => {
    const onReady = () => {
      clearTimeout(timer);
      if (hasBridge()) resolve(window.pywebview!.api);
      else reject(notConnected());
    };
    const timer = setTimeout(() => {
      window.removeEventListener("pywebviewready", onReady);
      reject(notConnected());
    }, timeoutMs);
    window.addEventListener("pywebviewready", onReady, { once: true });
  });
}

function notConnected(): EngineError {
  return new EngineError({
    code: ENGINE_NOT_CONNECTED,
    message:
      "Motor de diagnóstico não conectado. Abra a interface pelo aplicativo (python -m wop_engine), não pelo navegador.",
  });
}

export async function call<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  const api = await waitForBridge();
  const response = await api.call(method, params);
  if (!response || typeof response !== "object" || !("ok" in response)) {
    throw new EngineError({ code: -32603, message: "Resposta inválida do motor." });
  }
  if (!response.ok) throw new EngineError(response.error);
  return response.result as T;
}
