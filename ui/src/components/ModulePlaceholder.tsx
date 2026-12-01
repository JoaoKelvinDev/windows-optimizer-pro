import { Construction } from "lucide-react";
import type { NavItem } from "../nav";

/** Módulo ainda não implementado: diz isso claramente, sem dados ou botões fictícios (spec 19.2). */
export function ModulePlaceholder({ item }: { item: NavItem }) {
  const Icon = item.icon;
  return (
    <div className="mx-auto max-w-3xl px-8 py-10">
      <header className="mb-6 flex items-center gap-3">
        <Icon size={22} className="text-accent" />
        <h1 className="font-display text-2xl font-semibold">{item.label}</h1>
      </header>
      <section className="rounded-xl border border-line bg-panel p-6">
        <div className="mb-3 flex items-center gap-2 text-warn">
          <Construction size={16} />
          <span className="text-sm font-medium">Módulo ainda não implementado</span>
        </div>
        <p className="mb-4 text-muted">{item.summary}</p>
        <p className="text-sm text-faint">
          Previsto para a <span className="text-fg">{item.availableIn}</span> do desenvolvimento.
          Até lá, esta tela não exibe dados nem executa ações.
        </p>
      </section>
    </div>
  );
}
