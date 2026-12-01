import type { ReactNode } from "react";
import type { Field } from "../lib/types";

interface Props<T> {
  field: Field<T> | undefined;
  format?: (v: T) => ReactNode;
}

/** Mostra o valor com a fonte no tooltip; se indisponível, mostra o motivo. Nunca inventa. */
export function FieldValue<T>({ field, format }: Props<T>) {
  if (!field || field.value === null || field.value === undefined) {
    const reason = field?.reason ?? "Não informado.";
    return (
      <span className="text-faint" title={field?.source ? `${reason}\nFonte: ${field.source}` : reason}>
        Não disponível
        <span className="mt-0.5 block text-[11px] leading-snug text-faint/80">{reason}</span>
      </span>
    );
  }
  return (
    <span className="selectable" title={field.source ? `Fonte: ${field.source}` : undefined}>
      {format ? format(field.value) : String(field.value)}
    </span>
  );
}

export function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[minmax(110px,38%)_1fr] gap-3 py-1.5 text-[13px]">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}
