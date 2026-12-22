import { X } from "lucide-react";
import { useEffect, type ReactNode } from "react";

/**
 * Painel de detalhes das listas. Em janelas largas fica ao lado da tabela; nas demais, abre por cima dela,
 * para não espremer as colunas. O botão de fechar acompanha a rolagem, e Esc também fecha.
 */
export function DetailPanel({ label, onClose, wide, children }: { label: string; onClose: () => void; wide?: boolean; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // com a revisão de um plano aberta, Esc não pode fechar o painel que a contém
      if (e.key === "Escape" && !document.querySelector('[role="dialog"]')) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <aside
      aria-label={label}
      className={`fixed inset-y-0 right-0 z-30 w-[26rem] max-w-[calc(100%-4rem)] overflow-y-auto border-l border-line bg-panel p-4 text-[13px] shadow-2xl xl:static xl:max-w-none xl:shrink-0 xl:rounded-lg xl:border xl:shadow-none ${wide ? "" : "xl:w-96"}`}
    >
      <button
        type="button"
        onClick={onClose}
        aria-label="Fechar detalhes"
        className="sticky top-0 z-10 float-right ml-2 rounded bg-panel p-1 text-muted hover:bg-panel-2 hover:text-fg"
      >
        <X size={16} />
      </button>
      {children}
    </aside>
  );
}