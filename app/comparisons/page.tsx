"use client";
import { useState } from "react";
import Plot from "@/components/charts/Plot";
import { ACCENT, DIVERGING, LIGHT_GRAY, SEQUENTIAL, baseLayout, chartTitle, classColor } from "@/components/charts/theme";
import { useSelection } from "@/components/Selection";
import TestResult, { type TestResultData } from "@/components/TestResult";
import { DataTable, EmptyState, ErrorBox, Loading, Notice, PageHeader, Section, useApi } from "@/components/ui";
import { getJSON } from "@/lib/api";
import { num, pct } from "@/lib/format";

type Group = { name: string; n: number; mean: number | null; sd: number | null; median: number | null; ci_low: number | null; ci_high: number | null };
type Compare = TestResultData & { quiz_title: string; groups: Group[]; error?: string; empty?: boolean };
type Topics = TestResultData & {
  classes: string[]; topics: string[]; errors: number[][]; error_rates: (number | null)[][]; residuals: (number | null)[][];
  threshold: number; error?: string; empty?: boolean;
};
type Paired = TestResultData & {
  error?: string; titles: string[]; selected: string; original_title: string; rattrapage_title: string; n_pairs: number;
  pairs: { student_code: string; class_name: string; original: number; rattrapage: number }[];
};

function ClassComparison({ quizTitle }: { quizTitle: string | null }) {
  const { classNames } = useSelection();
  const { data, error, loading } = useApi(() => getJSON<Compare>("stats/compare", { quiz_title: quizTitle }), [quizTitle]);
  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.empty) return <EmptyState />;
  if (data.error) return <Notice>{data.error}</Notice>;
  const groups = data.groups;
  return (
    <Section
      title={`Comparaison des classes — ${data.quiz_title}`}
      note="Deux classes : test t de Welch. Trois classes ou plus : ANOVA + Tukey. Test non paramétrique si la normalité est rejetée. (Toutes les classes, quel que soit le filtre.)"
    >
      <div className="grid md:grid-cols-[1fr_1.2fr] gap-6">
        <Plot
          height={300}
          data={groups.map((g) => ({
            type: "scatter",
            mode: "text+markers",
            x: [g.mean],
            y: [g.name],
            text: [`${num(g.mean)}`],
            textposition: "top center",
            marker: { size: 11, color: classColor(g.name, classNames) },
            error_x: { type: "data", symmetric: false, array: [(g.ci_high ?? 0) - (g.mean ?? 0)], arrayminus: [(g.mean ?? 0) - (g.ci_low ?? 0)], color: classColor(g.name, classNames), thickness: 2, width: 6 },
            hovertemplate: `${g.name} : moyenne %{x:.1f}/20 (n = ${g.n})<extra></extra>`,
          }))}
          layout={baseLayout({
            title: chartTitle(data.p_value !== null && data.p_value < 0.05 ? "Les classes diffèrent sur ce quiz" : "Pas d'écart net entre les classes"),
            xaxis: { title: { text: "Moyenne (/20) et IC 95 %" }, range: [0, 20], showgrid: true, gridcolor: "#ececea" },
            // Explicit reversed range with headroom so the value labels are not clipped.
            yaxis: { showgrid: false, range: [groups.length - 0.5, -0.8] },
            margin: { l: 56, r: 24, t: 48, b: 52 },
          })}
        />
        <TestResult r={data} explain={{ endpoint: "ai/explain", body: { kind: "classes", quiz_title: data.quiz_title } }} />
      </div>
    </Section>
  );
}

function TopicChi2() {
  const { data, error, loading } = useApi(() => getJSON<Topics>("stats/topics"), []);
  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.empty) return null;
  if (data.error) return <Notice>{data.error}</Notice>;
  const rows = data.classes.map((c, i) => ({ c, i }));
  // Takeaway title: the class x topic cell with the highest error rate.
  let worst = { c: "", t: "", v: -1 };
  data.error_rates.forEach((row, i) => row.forEach((v, j) => {
    if (v !== null && v > worst.v) worst = { c: data.classes[i], t: data.topics[j], v };
  }));
  return (
    <Section
      title="Erreurs par thème et par classe (khi-deux)"
      note={`Une réponse compte comme erreur si l'élève obtient moins de ${pct(data.threshold, 0, true)} des points. Tous les quiz originaux.`}
    >
      <div className="grid md:grid-cols-2 gap-6">
        <Plot
          height={260}
          data={[{
            type: "heatmap", x: data.topics, y: data.classes, z: data.error_rates, zmin: 0, zmax: 1,
            colorscale: SEQUENTIAL, xgap: 2, ygap: 2,
            text: data.error_rates.map((r) => r.map((v) => pct(v, 0, true))) as unknown as string[], texttemplate: "%{text}",
            colorbar: { title: { text: "Taux d'erreur" }, tickformat: ".0%", thickness: 10, outlinewidth: 0 },
            hovertemplate: "%{y} · %{x} : %{z:.0%} d'erreurs<extra></extra>",
          }]}
          layout={baseLayout({ title: chartTitle(`Taux d'erreur le plus élevé : ${worst.t} en ${worst.c} (${pct(worst.v, 0, true)})`), margin: { l: 56, r: 24, t: 48, b: 100 }, xaxis: { tickangle: -25 }, yaxis: { showgrid: false } })}
        />
        <Plot
          height={260}
          data={[{
            type: "heatmap", x: data.topics, y: data.classes, z: data.residuals, zmid: 0, zmin: -4, zmax: 4,
            colorscale: DIVERGING, xgap: 2, ygap: 2,
            colorbar: { title: { text: "Résidu" }, thickness: 10, outlinewidth: 0 },
            hovertemplate: "%{y} · %{x} : résidu ajusté %{z:.1f}<extra></extra>",
          }]}
          layout={baseLayout({
            title: chartTitle("Écart à l'indépendance (|résidu| > 2 : notable)"),
            margin: { l: 56, r: 24, t: 48, b: 100 }, xaxis: { tickangle: -25 }, yaxis: { showgrid: false },
          })}
        />
      </div>
      <div className="mt-4">
        <TestResult r={data} explain={{ endpoint: "ai/explain", body: { kind: "topics" } }} />
      </div>
      <details className="mt-4 text-[13px]">
        <summary className="cursor-pointer text-muted">Tableau des effectifs d&apos;erreurs</summary>
        <DataTable
          csvName="erreurs-par-theme"
          rows={rows}
          columns={[
            { header: "Classe", cell: (r) => r.c, csv: (r) => r.c },
            ...data.topics.map((t, j) => ({ header: t, cell: (r: { i: number }) => data.errors[r.i][j], csv: (r: { i: number }) => data.errors[r.i][j], align: "right" as const })),
          ]}
        />
      </details>
    </Section>
  );
}

function PairedComparison() {
  const { classId, label } = useSelection();
  const [title, setTitle] = useState<string | null>(null);
  const { data, error, loading } = useApi(
    () => getJSON<Paired>("stats/paired", { rattrapage_title: title, class_id: classId }),
    [title, classId],
  );
  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data) return null;
  if (data.error && !data.titles?.length) return <Section title="Original et rattrapage"><Notice>{data.error}</Notice></Section>;
  return (
    <Section
      title="Original et rattrapage (mêmes élèves)"
      note="Test t apparié sur les élèves qui ont passé les deux (Wilcoxon si les différences ne sont pas normales)."
      actions={
        <select className="border border-line rounded px-2 py-1 text-[13px]" value={data.selected} onChange={(e) => setTitle(e.target.value)}>
          {data.titles.map((t) => <option key={t}>{t}</option>)}
        </select>
      }
    >
      {data.error ? <Notice>{data.error}</Notice> : (
        <div className="grid md:grid-cols-[1fr_1.2fr] gap-6">
          <Plot
            height={360}
            data={[
              ...data.pairs.map((p) => ({
                type: "scatter" as const, mode: "lines+markers" as const,
                x: ["Original", "Rattrapage"], y: [p.original, p.rattrapage],
                line: { color: LIGHT_GRAY, width: 1 }, marker: { size: 5, color: LIGHT_GRAY },
                hovertemplate: `${label(p.student_code)} : %{y:.1f}/20<extra></extra>`,
              })),
              {
                type: "scatter", mode: "text+lines+markers", x: ["Original", "Rattrapage"],
                y: [data.groups![0].mean, data.groups![1].mean],
                text: ["", `moyenne ${num(data.groups![1].mean)}`], textposition: "middle right",
                line: { color: ACCENT, width: 3 }, marker: { size: 10, color: ACCENT },
                hovertemplate: "Moyenne : %{y:.1f}/20<extra></extra>",
              },
            ]}
            layout={baseLayout({
              title: chartTitle(`${data.original_title} → ${data.rattrapage_title}`),
              yaxis: { title: { text: "Note (/20)" }, range: [0, 20.5] },
              xaxis: { range: [-0.3, 1.6] },
            })}
          />
          <TestResult r={data} explain={{ endpoint: "ai/explain", body: { kind: "paired", rattrapage_title: data.selected, class_id: classId } }} />
        </div>
      )}
    </Section>
  );
}

export default function ComparisonsPage() {
  const { quizTitle, quizTitles } = useSelection();
  const isRetake = quizTitles.find((q) => q.title === quizTitle)?.kind === "rattrapage";
  return (
    <>
      <PageHeader title="Comparaisons" subtitle="Tests statistiques : statistique, p-valeur, taille d'effet et intervalle de confiance à 95 %." />
      {isRetake && <Notice>Le quiz sélectionné est un rattrapage : la comparaison des classes porte sur ses seuls participants.</Notice>}
      <ClassComparison quizTitle={quizTitle} />
      <PairedComparison />
      <TopicChi2 />
    </>
  );
}
