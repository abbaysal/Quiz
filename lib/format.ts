// French number formatting (decimal comma), used everywhere in the interface.

export function num(x: number | null | undefined, digits = 1): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  return x.toLocaleString("fr-FR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** Percentage. Pass isFraction=true when x is between 0 and 1. */
export function pct(x: number | null | undefined, digits = 0, isFraction = false): string {
  if (x === null || x === undefined) return "–";
  return `${num(isFraction ? x * 100 : x, digits)} %`;
}

export function pValue(p: number | null | undefined): string {
  if (p === null || p === undefined) return "–";
  if (p < 0.001) return "< 0,001";
  return num(p, 3);
}

export function interval(lo: number | null | undefined, hi: number | null | undefined, digits = 1): string {
  return `[${num(lo, digits)} ; ${num(hi, digits)}]`;
}

export function dateFr(iso: string): string {
  const d = new Date(iso.slice(0, 10) + "T12:00:00");
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
}
