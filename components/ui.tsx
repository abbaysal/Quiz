"use client";
// Small, hand-built interface pieces used by every page.
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { downloadCsv, type CsvColumn } from "@/lib/csv";

/** Load data from the API; re-runs when `deps` change. */
export function useApi<T>(loader: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(loader, deps);
  const reload = useCallback(() => {
    setLoading(true);
    run()
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [run]);
  useEffect(reload, [reload]);
  return { data, error, loading, reload };
}

export function PageHeader({ title, subtitle, printable = true, children }: { title: string; subtitle?: string; printable?: boolean; children?: React.ReactNode }) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 mb-7">
      <div>
        <h1 className="text-[26px] font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="text-muted mt-1 max-w-3xl">{subtitle}</p>}
      </div>
      <div className="no-print flex gap-2 shrink-0">
        {children}
        {printable && (
          <Button variant="secondary" onClick={() => window.print()} title="Ouvre l'impression : choisir « Enregistrer au format PDF »">
            Exporter en PDF
          </Button>
        )}
      </div>
    </header>
  );
}

export function Section({
  title,
  note,
  actions,
  children,
}: {
  title: string;
  note?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="bg-surface border border-line rounded-xl shadow-[var(--shadow-card)] mb-6 overflow-hidden">
      <div className="flex items-start justify-between gap-4 px-5 pt-4 pb-3 border-b border-line">
        <div>
          <h2 className="text-[15px] font-semibold">{title}</h2>
          {note && <div className="text-[13px] text-muted mt-0.5">{note}</div>}
        </div>
        {actions && <div className="no-print flex gap-2">{actions}</div>}
      </div>
      <div className="p-5">{children}</div>
    </section>
  );
}

export function Button({
  variant = "primary",
  className = "",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "quiet" }) {
  const styles = {
    primary: "bg-accent text-on-accent font-medium shadow-sm hover:brightness-110 disabled:opacity-40 disabled:shadow-none",
    secondary: "border border-line bg-surface text-ink hover:bg-raised hover:border-faint/60 disabled:text-faint",
    quiet: "text-accent hover:underline disabled:text-faint",
  }[variant];
  return (
    <button
      className={`text-[13px] px-3 py-1.5 rounded-lg transition-[background-color,border-color,filter] disabled:cursor-not-allowed ${styles} ${className}`}
      {...props}
    />
  );
}

export function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="bg-surface border border-line rounded-xl shadow-[var(--shadow-card)] px-4 py-3.5">
      <div className="text-[12px] font-medium text-muted">{label}</div>
      <div className="num text-[28px] font-semibold tracking-tight leading-tight mt-1">{value}</div>
      {hint && <div className="text-[12px] text-faint mt-0.5">{hint}</div>}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "bad"; children: React.ReactNode }) {
  const styles = {
    info: "bg-accent-soft border-accent/20 text-ink",
    warn: "bg-warn-soft border-warn/30 text-warn",
    bad: "bg-bad-soft border-bad/30 text-bad",
  }[tone];
  return <div className={`border rounded-lg px-4 py-3 text-[14px] mb-4 ${styles}`}>{children}</div>;
}

export function Loading() {
  return <p className="text-muted text-sm">Calcul en cours…</p>;
}

export function ErrorBox({ message }: { message: string }) {
  return <Notice tone="bad">{message}</Notice>;
}

export function EmptyState() {
  return (
    <Notice>
      Aucune donnée pour l&apos;instant.{" "}
      <Link className="text-accent underline" href="/import">
        Importez un fichier ou chargez les données de démonstration
      </Link>
      .
    </Notice>
  );
}

/** A text written by the AI: always shown as a draft to review. */
export function Draft({ text, onClose }: { text: string; onClose?: () => void }) {
  return (
    <div className="border border-dashed border-line rounded-lg bg-paper px-5 py-4 mt-4">
      <div className="flex justify-between items-center mb-2">
        <span className="text-[12px] uppercase tracking-wide text-warn font-medium">Brouillon à relire</span>
        <div className="no-print flex gap-3">
          <button className="text-[12px] text-muted hover:text-ink" onClick={() => navigator.clipboard.writeText(text)}>
            Copier
          </button>
          {onClose && (
            <button className="text-[12px] text-muted hover:text-ink" onClick={onClose}>
              Fermer
            </button>
          )}
        </div>
      </div>
      <div className="text-[14px] whitespace-pre-wrap leading-relaxed">{text}</div>
      <p className="text-[12px] text-faint mt-3">
        Texte rédigé automatiquement à partir des statistiques calculées ci-dessus. Vérifiez-le avant de l&apos;utiliser.
      </p>
    </div>
  );
}

export type Column<T> = {
  header: string;
  cell: (row: T) => React.ReactNode;
  csv?: (row: T) => string | number | null | undefined;
  align?: "left" | "right";
  title?: string;
};

/** A plain table with an optional CSV download. */
export function DataTable<T>({
  columns,
  rows,
  csvName,
  rowClass,
  maxHeight,
}: {
  columns: Column<T>[];
  rows: T[];
  csvName?: string;
  rowClass?: (row: T) => string;
  maxHeight?: number;
}) {
  const csvColumns: CsvColumn<T>[] = columns
    .filter((c) => c.csv)
    .map((c) => ({ header: c.header, value: c.csv! }));
  return (
    <div>
      {csvName && (
        <div className="no-print flex justify-end mb-2">
          <Button variant="quiet" onClick={() => downloadCsv(csvName, csvColumns, rows)}>
            Télécharger en CSV
          </Button>
        </div>
      )}
      <div className="overflow-auto" style={maxHeight ? { maxHeight } : undefined}>
        <table className="w-full text-[13.5px] border-collapse">
          <thead className="sticky top-0 bg-surface z-[1]">
            <tr className="border-b border-line">
              {columns.map((c) => (
                <th
                  key={c.header}
                  title={c.title}
                  className={`py-2 px-2 font-medium text-muted ${c.align === "right" ? "text-right" : "text-left"}`}
                >
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className={`border-b border-line/70 hover:bg-raised ${rowClass ? rowClass(row) : ""}`}>
                {columns.map((c) => (
                  <td key={c.header} className={`py-1.5 px-2 ${c.align === "right" ? "text-right num whitespace-nowrap" : ""}`}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <p className="text-sm text-muted py-3">Aucune ligne.</p>}
      </div>
    </div>
  );
}

export function Tag({ tone = "neutral", children }: { tone?: "neutral" | "warn" | "bad" | "good"; children: React.ReactNode }) {
  const styles = {
    neutral: "bg-paper text-muted border-line",
    warn: "bg-warn-soft text-warn border-warn/30",
    bad: "bg-bad-soft text-bad border-bad/30",
    good: "bg-surface text-good border-good/30",
  }[tone];
  return <span className={`inline-block text-[12px] px-2 py-0.5 rounded-full border mr-1 ${styles}`}>{children}</span>;
}
