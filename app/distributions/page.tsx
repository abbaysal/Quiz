"use client";
// Distributions of the marks /20: one quiz (all classes, then class by class),
// mention bands, every quiz of the term, and the students' averages.
import { useState } from "react";
import Plot from "@/components/charts/Plot";
import {
  ACCENT, BAND_COLORS, BAND_TEXT, GRAY, MUTED, baseLayout, chartTitle, classColor,
} from "@/components/charts/theme";
import { useSelection } from "@/components/Selection";
import { DataTable, EmptyState, type Column, ErrorBox, Kpi, Loading, PageHeader, Section, Tag, useApi } from "@/components/ui";
import { getJSON } from "@/lib/api";
import { num, pValue } from "@/lib/format";
import { useTheme } from "@/lib/theme";

type Band = { band: string; n: number; pct: number | null };
type Normality = { p_value: number | null; normal: boolean | null; message?: string } | null;
type Dist = {
  n: number; mean: number | null; sd: number | null; min: number | null; q1: number | null; median: number | null;
  q3: number | null; max: number | null; iqr: number | null; pct_below_10: number | null; p10: number | null; p90: number | null;
  skewness: number | null; kurtosis: number | null; shape: string; normality: Normality;
  histogram: number[]; kde: number[] | null; normal: number[] | null; bands: Band[]; values: number[];
};
type ClassDist = Dist & { class_name: string };
type QuizRow = Pick<Dist, "n" | "mean" | "sd" | "median" | "q1" | "q3" | "min" | "max" | "p10" | "p90" | "skewness" | "kurtosis" | "pct_below_10" | "kde" | "bands"> & {
  quiz_title: string; quiz_kind: string; date: string;
};
type Point = { code: string; name: string | null; class_name: string; score20: number; points: number; max_points: number };
type Data = {
  empty?: boolean;
  quiz: { quiz_title: string; overall: Dist; by_class: ClassDist[]; points: Point[] };
  quizzes: QuizRow[];
  averages: { overall: Dist; by_class: ClassDist[] };
  grid: number[];
};

const BIN_CENTRES = Array.from({ length: 20 }, (_, i) => i + 0.5);
const binLabel = (i: number) => (i === 19 ? "[19 ; 20]" : `[${i} ; ${i + 1}[`);

/** Histogram (one bar per point) + density curve + normal curve, threshold 10 dotted. */
function HistogramChart({ d, grid, title, height = 360 }: { d: Dist; grid: number[]; title: string; height?: number }) {
  const traces: Plotly.Data[] = [
    {
      type: "bar", x: BIN_CENTRES, y: d.histogram, width: 0.92, name: "Élèves par tranche d'un point",
      marker: { color: ACCENT, opacity: 0.55, line: { width: 0 } },
      customdata: BIN_CENTRES.map((_, i) => binLabel(i)),
      hovertemplate: "%{customdata} : %{y} élève(s)<extra></extra>",
    },
  ];
  if (d.kde) traces.push({
    type: "scatter", mode: "lines", x: grid, y: d.kde, name: "Densité (lissée)",
    line: { color: ACCENT, width: 2.5, shape: "spline" }, hovertemplate: "note %{x:.1f} : densité %{y:.2f} élève/pt<extra></extra>",
  });
  if (d.normal) traces.push({
    type: "scatter", mode: "lines", x: grid, y: d.normal, name: "Loi normale (même moyenne, même écart-type)",
    line: { color: GRAY, width: 1.5, dash: "dash" }, hoverinfo: "skip",
  });
  const top = Math.max(...d.histogram, ...(d.kde ?? [0]), ...(d.normal ?? [0]), 1);
  const vline = (x: number | null, dash: "dot" | "solid", color: string) =>
    x === null ? [] : [{ type: "line" as const, x0: x, x1: x, yref: "paper" as const, y0: 0, y1: 1, line: { color, width: 1.2, dash } }];
  return (
    <Plot
      height={height}
      data={traces}
      layout={baseLayout({
        title: chartTitle(title),
        showlegend: true,
        legend: { orientation: "h", x: 0, y: -0.3, font: { size: 12, color: MUTED } },
        bargap: 0,
        margin: { l: 56, r: 24, t: 48, b: 100 },
        xaxis: { title: { text: "Note (/20)" }, range: [0, 20], dtick: 2 },
        yaxis: { title: { text: "Nombre d'élèves" }, range: [0, top * 1.18], rangemode: "tozero" },
        shapes: [...vline(10, "dot", GRAY), ...vline(d.mean, "solid", MUTED)],
        annotations: [
          ...(d.mean !== null ? [{ x: d.mean, y: 1, yref: "paper" as const, text: `moyenne ${num(d.mean)}`, showarrow: false, xanchor: "left" as const, xshift: 4, yanchor: "top" as const, font: { size: 12, color: MUTED } }] : []),
          { x: 10, y: 0.9, yref: "paper" as const, text: "10", showarrow: false, xanchor: "right" as const, xshift: -4, font: { size: 12, color: MUTED } },
        ],
      })}
    />
  );
}

function ShapeNote({ d }: { d: Dist }) {
  const p = d.normality?.p_value ?? null;
  return (
    <div className="text-[13.5px] space-y-1.5">
      <p>{d.shape}</p>
      <p className="text-muted num">
        Asymétrie : {num(d.skewness, 2)} · aplatissement : {num(d.kurtosis, 2)}
        {p !== null && <> · Shapiro–Wilk : p = {pValue(p)} ({p < 0.05 ? "les notes s'écartent d'une loi normale" : "compatible avec une loi normale"})</>}
      </p>
      <p className="text-muted num">
        10 % des élèves ont moins de {num(d.p10)} ; 10 % ont plus de {num(d.p90)}. La moitié des notes est entre {num(d.q1)} et {num(d.q3)}.
      </p>
    </div>
  );
}

type Stat = Omit<QuizRow, "quiz_title" | "quiz_kind" | "date"> & { normality?: Normality };

function statColumns<T extends Stat>(withNormality = true): Column<T>[] {
  const cols: Column<T>[] = [
    { header: "n", cell: (r: T) => r.n, csv: (r: T) => r.n, align: "right" as const, sort: (r: T) => r.n },
    { header: "Moyenne", cell: (r: T) => num(r.mean), csv: (r: T) => r.mean, align: "right" as const, sort: (r: T) => r.mean },
    { header: "Écart-type", cell: (r: T) => num(r.sd), csv: (r: T) => r.sd, align: "right" as const, sort: (r: T) => r.sd },
    { header: "Min", cell: (r: T) => num(r.min), csv: (r: T) => r.min, align: "right" as const },
    { header: "Q1", cell: (r: T) => num(r.q1), csv: (r: T) => r.q1, align: "right" as const },
    { header: "Médiane", cell: (r: T) => num(r.median), csv: (r: T) => r.median, align: "right" as const, sort: (r: T) => r.median },
    { header: "Q3", cell: (r: T) => num(r.q3), csv: (r: T) => r.q3, align: "right" as const },
    { header: "Max", cell: (r: T) => num(r.max), csv: (r: T) => r.max, align: "right" as const },
    { header: "Asymétrie", cell: (r: T) => num(r.skewness, 2), csv: (r: T) => r.skewness, align: "right" as const, title: "< 0 : queue de notes basses ; > 0 : queue de bonnes notes" },
    { header: "Aplatissement", cell: (r: T) => num(r.kurtosis, 2), csv: (r: T) => r.kurtosis, align: "right" as const, title: "0 pour une loi normale ; > 0 : pic et valeurs extrêmes ; < 0 : notes étalées" },
    { header: "Shapiro p", cell: (r: T) => pValue(r.normality?.p_value), csv: (r: T) => r.normality?.p_value, align: "right" as const },
    { header: "% < 10", cell: (r: T) => `${num(r.pct_below_10, 0)} %`, csv: (r: T) => r.pct_below_10, align: "right" as const, sort: (r: T) => r.pct_below_10 },
  ];
  return withNormality ? cols : cols.filter((c) => c.header !== "Shapiro p");
}

const classColumn: Column<ClassDist> = { header: "Classe", cell: (r) => r.class_name, csv: (r) => r.class_name, sort: (r) => r.class_name };

/** 100 % stacked bars of the mention bands, one bar per group. */
function BandsChart({ rows, title }: { rows: { label: string; bands: Band[]; n: number }[]; title: string }) {
  const dark = useTheme() === "dark";
  const colors = BAND_COLORS[dark ? "dark" : "light"];
  const text = BAND_TEXT[dark ? "dark" : "light"];
  const labels = rows[0]?.bands.map((b) => b.band) ?? [];
  const y = rows.map((r) => r.label);
  const left = Math.min(220, 24 + 7 * Math.max(...y.map((l) => l.length), 4));
  return (
    <Plot
      height={Math.max(200, 90 + rows.length * 44)}
      data={labels.map((band, k) => ({
        type: "bar" as const, orientation: "h" as const, name: band, y, x: rows.map((r) => r.bands[k].pct ?? 0),
        marker: { color: colors[k], line: { color: dark ? "#171a20" : "#ffffff", width: 2 } },
        text: rows.map((r) => ((r.bands[k].pct ?? 0) >= 7 ? `${num(r.bands[k].pct, 0)} %` : "")),
        textposition: "inside" as const, insidetextanchor: "middle" as const,
        textfont: { color: text[k], size: 12 }, cliponaxis: false,
        customdata: rows.map((r) => [r.bands[k].n, r.n]),
        hovertemplate: `%{y} · ${band} : %{x:.0f} % (%{customdata[0]} sur %{customdata[1]})<extra></extra>`,
      }))}
      layout={baseLayout({
        title: chartTitle(title),
        barmode: "stack",
        showlegend: true,
        legend: { orientation: "h", x: 0, y: -0.25, traceorder: "normal", font: { size: 12, color: MUTED } },
        margin: { l: left, r: 24, t: 48, b: 70 },
        xaxis: { range: [0, 100], ticksuffix: " %", showgrid: false },
        yaxis: { showgrid: false, autorange: "reversed" },
      })}
    />
  );
}

export default function DistributionsPage() {
  const { classId, quizTitle, classNames, label } = useSelection();
  const [view, setView] = useState<"all" | "class">("all");
  const { data, error, loading } = useApi(
    () => getJSON<Data>("stats/distributions", { class_id: classId, quiz_title: quizTitle }),
    [classId, quizTitle],
  );
  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.empty) return (<><PageHeader title="Distributions" /><EmptyState /></>);

  const q = data.quiz;
  const d = q.overall;
  const several = q.by_class.length > 1;
  const show = (name: string | null, code: string) => (name ? label(code) : code);
  const originals = data.quizzes.filter((r) => r.quiz_kind === "original");

  return (
    <>
      <PageHeader
        title="Distributions"
        subtitle={`Comment les notes se répartissent : ${q.quiz_title}, puis tous les quiz du trimestre et les moyennes des élèves. Toutes les notes sont ramenées sur 20.`}
      />

      <div className="grid grid-cols-2 md:grid-cols-6 gap-3 mb-6">
        <Kpi label="Élèves" value={String(d.n)} hint={q.quiz_title} />
        <Kpi label="Moyenne" value={num(d.mean)} hint="sur 20" />
        <Kpi label="Médiane" value={num(d.median)} hint={`Q1 ${num(d.q1)} · Q3 ${num(d.q3)}`} />
        <Kpi label="Écart-type" value={num(d.sd)} hint="dispersion des notes" />
        <Kpi label="Asymétrie" value={num(d.skewness, 2)} hint={d.skewness === null ? "" : d.skewness < -0.5 ? "queue de notes basses" : d.skewness > 0.5 ? "queue de bonnes notes" : "à peu près symétrique"} />
        <Kpi label="Sous 10" value={`${num(d.pct_below_10, 0)} %`} hint={`${d.bands[0].n + d.bands[1].n} élève(s)`} />
      </div>

      <Section
        title={`Répartition des notes — ${q.quiz_title}`}
        note="Barres : nombre d'élèves par tranche d'un point. Courbe : densité lissée (noyau gaussien). Tirets : loi normale de même moyenne et même écart-type, pour comparer la forme."
        actions={several ? (
          <div className="flex rounded-lg bg-paper p-0.5 border border-line text-[13px]" role="radiogroup" aria-label="Affichage">
            {([["all", "Toutes les classes"], ["class", "Par classe"]] as const).map(([v, l]) => (
              <button key={v} role="radio" aria-checked={view === v} onClick={() => setView(v)}
                className={`px-2.5 py-1 rounded-md whitespace-nowrap ${view === v ? "bg-surface shadow-sm text-ink font-medium" : "text-muted"}`}>{l}</button>
            ))}
          </div>
        ) : undefined}
      >
        {view === "all" || !several ? (
          <div className="grid lg:grid-cols-[1.6fr_1fr] gap-6 items-start">
            <HistogramChart d={d} grid={data.grid} title={`Moyenne ${num(d.mean)}/20, ${num(d.pct_below_10, 0)} % sous 10`} />
            <ShapeNote d={d} />
          </div>
        ) : (
          <>
            <Plot
              height={380}
              data={q.by_class.filter((c) => c.kde).map((c) => ({
                type: "scatter" as const, mode: "lines" as const, x: data.grid, y: c.kde!.map((v) => v / c.n), name: c.class_name,
                line: { color: classColor(c.class_name, classNames), width: 2.5, shape: "spline" as const },
                hovertemplate: `${c.class_name} · note %{x:.1f}<extra></extra>`,
              }))}
              layout={baseLayout({
                title: chartTitle(`Densités par classe — ${q.quiz_title}`),
                showlegend: true,
                legend: { orientation: "h", x: 0, y: -0.2, font: { size: 12, color: MUTED } },
                margin: { l: 56, r: 24, t: 48, b: 80 },
                xaxis: { title: { text: "Note (/20)" }, range: [0, 20], dtick: 2 },
                yaxis: { title: { text: "Densité (part des élèves par point)" }, tickformat: ".0%", rangemode: "tozero" },
                shapes: [{ type: "line", x0: 10, x1: 10, yref: "paper", y0: 0, y1: 1, line: { color: GRAY, dash: "dot", width: 1.2 } }],
                annotations: q.by_class.filter((c) => c.kde).map((c) => {
                  const k = c.kde!.indexOf(Math.max(...c.kde!));
                  return { x: data.grid[k], y: c.kde![k] / c.n, text: `<b>${c.class_name}</b>`, showarrow: false, yanchor: "bottom" as const, yshift: 4, font: { size: 12, color: classColor(c.class_name, classNames) } };
                }),
              })}
            />
            <p className="text-[12px] text-faint mt-1">Les densités sont rapportées à l'effectif de chaque classe : on compare des formes, pas des nombres d'élèves.</p>
          </>
        )}
        <div className="mt-5">
          <DataTable csvName={`distribution-${q.quiz_title}`} rows={several ? [{ ...d, class_name: "Toutes" }, ...q.by_class] : q.by_class} columns={[classColumn, ...statColumns<ClassDist>()]} />
        </div>
      </Section>

      <Section
        title={`Les notes des élèves — ${q.quiz_title}`}
        note="Un point par élève (décalés verticalement pour ne pas se recouvrir). Survolez un point pour voir l'élève et sa note."
      >
        <Plot
          height={Math.max(220, 80 + q.by_class.length * 70)}
          data={q.by_class.map((c) => {
            const pts = q.points.filter((p) => p.class_name === c.class_name);
            // Deterministic jitter: spread the students who share a mark.
            const seen: Record<string, number> = {};
            const yj = pts.map((p) => {
              const k = num(p.score20, 1);
              seen[k] = (seen[k] ?? 0) + 1;
              const j = seen[k] - 1;
              return (j % 2 ? -1 : 1) * Math.ceil(j / 2) * 0.09;
            });
            const color = classColor(c.class_name, classNames);
            return {
              type: "scatter" as const, mode: "markers" as const, name: c.class_name,
              x: pts.map((p) => p.score20),
              y: yj.map((v) => v + q.by_class.findIndex((b) => b.class_name === c.class_name)),
              text: pts.map((p) => `${show(p.name, p.code)} · ${num(p.score20)}/20 (${num(p.points, 1)}/${num(p.max_points, 0)} pts)`),
              marker: { size: 9, color, opacity: 0.85, line: { color: "#ffffff", width: 1 } },
              hovertemplate: "%{text}<extra></extra>",
            };
          })}
          layout={baseLayout({
            title: chartTitle("Chaque point est un élève"),
            margin: { l: 70, r: 24, t: 48, b: 52 },
            xaxis: { title: { text: "Note (/20)" }, range: [-0.3, 20.3], dtick: 2, showgrid: true, gridcolor: "#ececea" },
            yaxis: { showgrid: false, tickvals: q.by_class.map((_, i) => i), ticktext: q.by_class.map((c) => c.class_name), range: [-0.6, q.by_class.length - 0.4], autorange: "reversed" },
            shapes: [{ type: "line", x0: 10, x1: 10, yref: "paper", y0: 0, y1: 1, line: { color: GRAY, dash: "dot", width: 1.2 } }],
          })}
        />
      </Section>

      <Section title="Mentions" note="Part des élèves dans chaque tranche de notes. Rouge : sous 10 ; bleu : 10 et plus, plus foncé quand la note monte.">
        <BandsChart
          title={`${q.quiz_title} : ${num(100 - (d.pct_below_10 ?? 0), 0)} % des élèves ont au moins 10`}
          rows={[
            ...(several ? [{ label: "Toutes", bands: d.bands, n: d.n }] : []),
            ...q.by_class.map((c) => ({ label: c.class_name, bands: c.bands, n: c.n })),
          ]}
        />
      </Section>

      <Section
        title="Au fil du trimestre"
        note="Une boîte par quiz : la boîte va de Q1 à Q3 (la moitié des élèves), le trait est la médiane, les moustaches vont de la note la plus basse à la plus haute. Les rattrapages (en gris) ne concernent qu'une partie des élèves."
      >
        <Plot
          height={400}
          data={[
            {
              type: "box" as const, name: "Quiz",
              x: data.quizzes.map((r) => r.quiz_title),
              q1: data.quizzes.map((r) => r.q1 ?? 0), median: data.quizzes.map((r) => r.median ?? 0), q3: data.quizzes.map((r) => r.q3 ?? 0),
              lowerfence: data.quizzes.map((r) => r.min ?? 0), upperfence: data.quizzes.map((r) => r.max ?? 0),
              mean: data.quizzes.map((r) => r.mean ?? 0),
              boxmean: true,
              marker: { color: ACCENT }, line: { color: ACCENT, width: 1.5 }, fillcolor: "rgba(31,78,121,0.18)",
              hoverinfo: "y+x",
            } as unknown as Plotly.Data,
          ]}
          layout={baseLayout({
            title: chartTitle(originals.length > 1
              ? `Médiane de ${num(originals[0].median)} (${originals[0].quiz_title}) à ${num(originals[originals.length - 1].median)} (${originals[originals.length - 1].quiz_title})`
              : "Distribution de chaque quiz"),
            margin: { l: 56, r: 24, t: 48, b: 120 },
            xaxis: { tickangle: -30, categoryorder: "array", categoryarray: data.quizzes.map((r) => r.quiz_title) },
            yaxis: { title: { text: "Note (/20)" }, range: [0, 20.5] },
            shapes: [
              { type: "line", xref: "paper", x0: 0, x1: 1, y0: 10, y1: 10, line: { color: GRAY, dash: "dot", width: 1 } },
              ...data.quizzes.map((r, i) => r.quiz_kind === "original" ? null : ({
                type: "rect" as const, xref: "x" as const, yref: "paper" as const, x0: i - 0.45, x1: i + 0.45, y0: 0, y1: 1,
                fillcolor: "rgba(140,149,159,0.12)", line: { width: 0 }, layer: "below" as const,
              })).filter(Boolean) as Partial<Plotly.Shape>[],
            ],
          })}
        />
        <BandsChart
          title="Mentions quiz par quiz"
          rows={data.quizzes.map((r) => ({ label: r.quiz_title, bands: r.bands, n: r.n }))}
        />
        <div className="mt-4">
          <DataTable
            csvName="distributions-quiz"
            rows={data.quizzes}
            columns={[
              { header: "Quiz", cell: (r) => <span className="inline-flex items-center gap-2">{r.quiz_title}{r.quiz_kind !== "original" && <Tag>rattrapage</Tag>}</span>, csv: (r) => r.quiz_title },
              ...statColumns<QuizRow>(false),
            ]}
          />
        </div>
      </Section>

      <Section
        title="Moyennes des élèves sur le trimestre"
        note="Moyenne de chaque élève sur les quiz originaux qu'il a passés (rattrapages exclus)."
      >
        <div className="grid lg:grid-cols-[1.6fr_1fr] gap-6 items-start">
          <HistogramChart d={data.averages.overall} grid={data.grid} title={`${num(data.averages.overall.pct_below_10, 0)} % des élèves ont une moyenne sous 10`} />
          <ShapeNote d={data.averages.overall} />
        </div>
        <BandsChart
          title="Mentions des moyennes"
          rows={[
            ...(data.averages.by_class.length > 1 ? [{ label: "Toutes", bands: data.averages.overall.bands, n: data.averages.overall.n }] : []),
            ...data.averages.by_class.map((c) => ({ label: c.class_name, bands: c.bands, n: c.n })),
          ]}
        />
        <div className="mt-4">
          <DataTable csvName="distribution-moyennes" rows={data.averages.by_class} columns={[classColumn, ...statColumns<ClassDist>()]} />
        </div>
      </Section>
    </>
  );
}
