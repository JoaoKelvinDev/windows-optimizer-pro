/**
 * Treemap "squarified" (Bruls, Huizing e van Wijk, 2000): divide um retângulo em áreas
 * proporcionais aos valores, mantendo os blocos o mais próximo possível de quadrados.
 */

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Placed<T> extends Rect {
  item: T;
}

function worst(row: number[], side: number): number {
  const sum = row.reduce((a, b) => a + b, 0);
  const max = Math.max(...row);
  const min = Math.min(...row);
  const s2 = side * side;
  const sum2 = sum * sum;
  return Math.max((s2 * max) / sum2, sum2 / (s2 * min));
}

export function squarify<T>(items: T[], value: (t: T) => number, bounds: Rect): Placed<T>[] {
  const valid = items.filter((t) => value(t) > 0).sort((a, b) => value(b) - value(a));
  const total = valid.reduce((s, t) => s + value(t), 0);
  if (!valid.length || total <= 0 || bounds.w <= 0 || bounds.h <= 0) return [];
  const scale = (bounds.w * bounds.h) / total;
  const areas = valid.map((t) => value(t) * scale);
  const out: Placed<T>[] = [];
  let { x, y, w, h } = bounds;
  let i = 0;
  while (i < valid.length) {
    const side = Math.min(w, h);
    const row: number[] = [areas[i]];
    let j = i + 1;
    while (j < valid.length && worst([...row, areas[j]], side) <= worst(row, side)) {
      row.push(areas[j]);
      j++;
    }
    const rowSum = row.reduce((a, b) => a + b, 0);
    if (w >= h) {
      // coluna à esquerda
      const cw = rowSum / h;
      let cy = y;
      row.forEach((a, k) => {
        const ch = a / cw;
        out.push({ item: valid[i + k], x, y: cy, w: cw, h: ch });
        cy += ch;
      });
      x += cw;
      w -= cw;
    } else {
      // linha no topo
      const rh = rowSum / w;
      let cx = x;
      row.forEach((a, k) => {
        const rw = a / rh;
        out.push({ item: valid[i + k], x: cx, y, w: rw, h: rh });
        cx += rw;
      });
      y += rh;
      h -= rh;
    }
    i = j;
  }
  return out;
}
