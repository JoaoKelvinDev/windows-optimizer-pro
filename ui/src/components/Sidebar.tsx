import { Menu } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import jkMark from "../assets/jk-mark.png";
import { NAV_ITEMS } from "../nav";

interface Props {
  active: string;
  onSelect: (id: string) => void;
}

/** Menu lateral. Em janelas estreitas mostra só os ícones; o botão do topo abre os nomes por cima do conteúdo. */
export function Sidebar({ active, onSelect }: Props) {
  const [open, setOpen] = useState(false);
  const current = useRef<HTMLButtonElement>(null);

  // a lista rola em janelas baixas: a tela atual fica sempre à vista
  useEffect(() => {
    // chaves de propósito: no WebView2 atual scrollIntoView devolve uma Promise, e o React a usaria como função de limpeza
    void current.current?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const text = open ? "" : "sr-only lg:not-sr-only";
  return (
    <div className="w-16 shrink-0 lg:w-60">
      {open && <div aria-hidden className="fixed inset-0 z-40 bg-black/50 lg:hidden" onClick={() => setOpen(false)} />}
      <nav
        aria-label="Módulos"
        className={`flex h-full flex-col border-r border-line bg-panel py-4 lg:static lg:w-full lg:px-3 lg:shadow-none ${
          open ? "fixed inset-y-0 left-0 z-50 w-60 px-3 shadow-2xl" : "w-full px-2"
        }`}
      >
        <div className={`mb-3 flex items-center gap-2.5 lg:mb-5 lg:justify-start lg:px-2 ${open ? "px-2" : "justify-center"}`}>
          <img src={jkMark} alt="JK Systems" width={32} height={32} className="size-8 shrink-0" draggable={false} />
          <div className={`leading-tight ${text}`}>
            <div className="font-display text-[15px] font-semibold">Optimizer Pro</div>
            <div className="text-[11px] text-faint">por JK Systems</div>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          aria-label={open ? "Recolher o menu" : "Mostrar os nomes do menu"}
          title={open ? "Recolher o menu" : "Mostrar os nomes do menu"}
          className={`mb-1 flex shrink-0 items-center rounded-md px-2.5 py-1.5 text-muted hover:bg-panel-2/60 hover:text-fg lg:hidden ${open ? "" : "justify-center"}`}
        >
          <Menu size={16} />
        </button>

        <ul className="relative flex min-h-0 flex-1 flex-col gap-0.5 overflow-x-hidden overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const selected = item.id === active;
            return (
              <li key={item.id}>
                <button
                  ref={selected ? current : undefined}
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    onSelect(item.id);
                  }}
                  aria-current={selected ? "page" : undefined}
                  title={item.label}
                  className={`flex w-full items-center gap-2.5 rounded-md py-1.5 text-left text-[13px] transition-colors focus-visible:-outline-offset-2 lg:justify-start lg:px-2.5 ${
                    open ? "px-2.5" : "justify-center"
                  } ${
                    selected
                      ? "bg-panel-2 text-fg shadow-[inset_2px_0_0_var(--color-accent)]"
                      : "text-muted hover:bg-panel-2/60 hover:text-fg"
                  }`}
                >
                  <Icon size={16} className={`shrink-0 ${selected ? "text-accent" : ""}`} />
                  <span className={open ? "truncate" : "sr-only lg:not-sr-only lg:truncate"}>{item.label}</span>
                </button>
              </li>
            );
          })}
        </ul>

        <div className={`px-2 pt-4 text-[11px] leading-relaxed text-faint [@media(max-height:639px)]:hidden ${open ? "" : "hidden lg:block"}`}>
          Nenhuma alteração é feita sem sua seleção e dupla confirmação.
        </div>
      </nav>
    </div>
  );
}