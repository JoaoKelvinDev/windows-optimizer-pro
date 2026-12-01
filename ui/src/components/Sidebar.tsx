import { MonitorCog } from "lucide-react";
import { NAV_ITEMS } from "../nav";

interface Props {
  active: string;
  onSelect: (id: string) => void;
}

export function Sidebar({ active, onSelect }: Props) {
  return (
    <nav
      aria-label="Módulos"
      className="flex w-60 shrink-0 flex-col border-r border-line bg-panel px-3 py-4"
    >
      <div className="mb-5 flex items-center gap-2.5 px-2">
        <div className="grid size-8 place-items-center rounded-lg bg-accent/15 text-accent">
          <MonitorCog size={18} />
        </div>
        <div className="leading-tight">
          <div className="font-display text-[15px] font-semibold">Optimizer Pro</div>
          <div className="text-[11px] text-faint">Diagnóstico local e seguro</div>
        </div>
      </div>

      <ul className="flex flex-col gap-0.5">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const selected = item.id === active;
          return (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => onSelect(item.id)}
                aria-current={selected ? "page" : undefined}
                className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left text-[13px] transition-colors ${
                  selected
                    ? "bg-panel-2 text-fg shadow-[inset_2px_0_0_var(--color-accent)]"
                    : "text-muted hover:bg-panel-2/60 hover:text-fg"
                }`}
              >
                <Icon size={16} className={selected ? "text-accent" : ""} />
                <span className="truncate">{item.label}</span>
              </button>
            </li>
          );
        })}
      </ul>

      <div className="mt-auto px-2 pt-4 text-[11px] leading-relaxed text-faint">
        Nenhuma alteração é feita sem sua seleção e dupla confirmação.
      </div>
    </nav>
  );
}
