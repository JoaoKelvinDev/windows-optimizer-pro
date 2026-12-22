import { ArrowDown, ArrowUp } from "lucide-react";

/** Cabeçalho de coluna que ordena a tabela. `className` serve para esconder a coluna em tabelas estreitas. */
export function SortHeader<K extends string>({ label, k, sort, onSort, align, className = "" }: {
  label: string;
  k: K;
  sort: { key: K; desc: boolean };
  onSort: (k: K) => void;
  align?: "right";
  className?: string;
}) {
  const active = sort.key === k;
  const Icon = sort.desc ? ArrowDown : ArrowUp;
  return (
    <th className={`px-3 py-2 font-medium ${className}`} aria-sort={active ? (sort.desc ? "descending" : "ascending") : "none"}>
      <button
        type="button"
        onClick={() => onSort(k)}
        className={`inline-flex items-center gap-1 hover:text-fg ${align === "right" ? "w-full justify-end" : ""} ${active ? "text-fg" : ""}`}
      >
        {label}
        {active && <Icon size={12} />}
      </button>
    </th>
  );
}