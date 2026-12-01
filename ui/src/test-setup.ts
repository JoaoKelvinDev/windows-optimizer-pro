import "@testing-library/jest-dom/vitest";

/** Instala uma ponte falsa do pywebview para testes (só a função call). */
export function setBridge(call: (...args: unknown[]) => unknown): void {
  window.pywebview = { api: { call } } as unknown as Window["pywebview"];
}
