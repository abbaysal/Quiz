"use client";
import StudentLink from "@/components/StudentLink";
import Plot from "@/components/charts/Plot";
import { ACCENT, DIVERGING, GRAY, LIGHT_GRAY, baseLayout, chartTitle, classColor } from "@/components/charts/theme";
import { useSelection } from "@/components/Selection";
import { DataTable, EmptyState, ErrorBox, Loading, Notice, PageHeader, Section, Tag, useApi } from "@/components/ui";
import { getJSON } from "@/lib/api";
import { interval, num, pValue } from "@/lib/format";

type Fit = { n: number; slope: number | null; intercept: number | null; slope_low: number | null; slope_high: number | null; p_value: number | null; r2: number | null };
type ClassTrend = { class_name: string; weeks: number[]; titles: string[]; means: number[]; counts: number[]; fit: Fit; headline: string };
type Coef = { name: string; estimate: number; se: number; t: number; p_value: number; low: number; high: number };
type Trends = {
  empty?: boolean;
  classes: ClassTrend[];
  trajectories: { student_code: string; class_name: string; weeks: number[]; scores: number[] }[];
  at_risk: { student_code: string; class_name: string; status: string; current: boolean; last_scores: number[]; mean: number; n_below: number }[];
  correlations: { titles: string[]; values: (number | null)[][] };
  prediction: {
    error?: string; n: number; coefficients: Coef[]; r2: number; adj_r2: number; rmse: number; loo_rmse: number;
    predictors: string[]; target: string; points: { student_code: string; observed: number; fitted: number }[];
  };
  threshold: number;
};

export default function EvolutionPage() {
  const { classId, classNames, label } = useSelection();
  const { data, error, loading } = useApi(() => getJSON<Trends>("stats/trends", { class_id: classId }), [classId]);
  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.empty) return (<><PageHeader title="Évolution" /><EmptyState /></>);

  // Title = the clearest trend (largest slope whose CI excludes 0), else "no clear trend".
  const clear = data.classes
    .filter((c) => c.fit.slope_low !== null && (c.fit.slope_low! > 0 || c.fit.slope_high! < 0))
    .sort((a, b) => Math.abs(b.fit.slope!) - Math.abs(a.fit.slope!));
  const trendTitle = clear.length ? clear.map((c) => c.headline).join(" ; ") : "Pas de tendance nette sur le trimestre";
  const riskCodes = new Set(data.at_risk.filter((r) => r.current).map((r) => r.student_code));
  const maxWeek = Math.max(...data.classes.flatMap((c) => c.weeks), 1);
  const pred = data.prediction;
  const offDiagonal = data.correlations.values.flatMap((row, i) => row.filter((v, j) => i !== j && v !== null) as number[]);
  const meanR = offDiagonal.reduce((a, b) => a + b, 0) / Math.max(offDiagonal.length, 1);

  return (
    <>
      <PageHeader title="Évolution" subtitle="Quiz originaux uniquement (les rattrapages ne concernent qu'une partie des élèves)." />

      <Section title="Moyenne de classe par semaine" note="Points : moyenne de la classe ; tirets : droite de régression (moindres carrés).">
        <Plot
          height={380}
          data={data.classes.flatMap((c) => {
            const color = classColor(c.class_name, classNames);
            const x0 = Math.min(...c.weeks), x1 = Math.max(...c.weeks);
            const line = c.fit.slope !== null ? [{
              type: "scatter" as const, mode: "lines" as const, x: [x0, x1],
              y: [c.fit.intercept! + c.fit.slope! * x0, c.fit.intercept! + c.fit.slope! * x1],
              line: { color, width: 1.5, dash: "dash" as const }, hoverinfo: "skip" as const,
            }] : [];
            return [
              {
                type: "scatter" as const, mode: "lines+markers" as const, x: c.weeks, y: c.means, name: c.class_name,
                line: { color, width: 2 }, marker: { size: 8, color, line: { color: "#fff", width: 2 } },
                customdata: c.titles, hovertemplate: `${c.class_name} · %{customdata}<br>moyenne %{y:.1f}/20<extra></extra>`,
              },
              ...line,
            ];
          })}
          layout={baseLayout({
            title: chartTitle(trendTitle),
            xaxis: { title: { text: "Semaine" }, dtick: 1, range: [0.5, maxWeek + 1.2] },
            yaxis: { title: { text: "Moyenne (/20)" }, range: [0, 20] },
            annotations: data.classes.map((c) => ({
              x: c.weeks[c.weeks.length - 1], y: c.means[c.means.length - 1], text: `<b>${c.class_name}</b>`,
              xanchor: "left" as const, xshift: 10, showarrow: false, font: { color: classColor(c.class_name, classNames), size: 13 },
            })),
          })}
        />
        <DataTable
          csvName="tendances"
          rows={data.classes}
          columns={[
            { header: "Classe", cell: (r) => r.class_name, csv: (r) => r.class_name },
            { header: "Pente (pt/semaine)", cell: (r) => num(r.fit.slope, 2), csv: (r) => r.fit.slope, align: "right" },
            { header: "IC 95 % de la pente", cell: (r) => interval(r.fit.slope_low, r.fit.slope_high, 2), csv: (r) => `${r.fit.slope_low} ; ${r.fit.slope_high}`, align: "right" },
            { header: "p", cell: (r) => pValue(r.fit.p_value), csv: (r) => r.fit.p_value, align: "right" },
            { header: "R²", cell: (r) => num(r.fit.r2, 2), csv: (r) => r.fit.r2, align: "right" },
            { header: "Quiz", cell: (r) => r.fit.n, csv: (r) => r.fit.n, align: "right" },
            { header: "Lecture", cell: (r) => r.headline, csv: (r) => r.headline },
          ]}
        />
      </Section>

      <Section
        title="Trajectoires individuelles"
        note={`En bleu : élèves à risque (sous ${num(data.threshold, 0)}/20 aux deux derniers quiz). Survolez une ligne pour voir l'élève.`}
      >
        <Plot
          height={400}
          data={[
            ...data.trajectories.filter((t) => !riskCodes.has(t.student_code)).map((t) => ({
              type: "scatter" as const, mode: "lines" as const, x: t.weeks, y: t.scores,
              line: { color: LIGHT_GRAY, width: 1 }, opacity: 0.8,
              hovertemplate: `${label(t.student_code)} : %{y:.1f}/20<extra></extra>`,
            })),
            ...data.trajectories.filter((t) => riskCodes.has(t.student_code)).map((t) => ({
              type: "scatter" as const, mode: "lines+markers" as const, x: t.weeks, y: t.scores,
              line: { color: ACCENT, width: 2 }, marker: { size: 5, color: ACCENT },
              hovertemplate: `${label(t.student_code)} : %{y:.1f}/20<extra></extra>`,
            })),
          ]}
          layout={baseLayout({
            title: chartTitle(`${riskCodes.size} élève(s) à risque actuellement`),
            xaxis: { title: { text: "Semaine" }, dtick: 1 },
            yaxis: { title: { text: "Note (/20)" }, range: [0, 20.5] },
            shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: data.threshold, y1: data.threshold, line: { color: GRAY, dash: "dot", width: 1 } }],
          })}
        />
        <DataTable
          csvName="eleves-en-difficulte"
          rows={data.at_risk}
          columns={[
            { header: "Élève", cell: (r) => <StudentLink code={r.student_code} />, csv: (r) => r.student_code },
            { header: "Classe", cell: (r) => r.class_name, csv: (r) => r.class_name },
            { header: "Statut", cell: (r) => <Tag tone={r.current ? "bad" : "neutral"}>{r.status}</Tag>, csv: (r) => r.status },
            { header: "Quiz sous le seuil", cell: (r) => r.n_below, csv: (r) => r.n_below, align: "right" },
            { header: "3 dernières notes", cell: (r) => r.last_scores.map((s) => num(s)).join(" · "), csv: (r) => r.last_scores.join(" ") },
            { header: "Moyenne", cell: (r) => num(r.mean), csv: (r) => r.mean, align: "right" },
          ]}
        />
      </Section>

      <Section title="Corrélations entre quiz" note="Coefficient de Pearson entre les notes de deux quiz (mêmes élèves). Proche de 1 : les deux quiz classent les élèves de la même façon.">
        <Plot
          height={Math.max(360, 60 + data.correlations.titles.length * 42)}
          data={[{
            type: "heatmap", x: data.correlations.titles, y: data.correlations.titles, z: data.correlations.values,
            zmin: -1, zmax: 1, zmid: 0, colorscale: DIVERGING.slice().reverse().map(([, c], i, a) => [i / (a.length - 1), c]) as [number, string][],
            xgap: 2, ygap: 2,
            text: data.correlations.values.map((r) => r.map((v) => num(v, 2))) as unknown as string[], texttemplate: "%{text}",
            colorbar: { title: { text: "r" }, thickness: 10, outlinewidth: 0 },
            hovertemplate: "%{y}<br>%{x}<br>r = %{z:.2f}<extra></extra>",
          }]}
          layout={baseLayout({ title: chartTitle(`Corrélation moyenne entre deux quiz : r = ${num(meanR, 2)}`), margin: { l: 170, r: 24, t: 48, b: 130 }, xaxis: { tickangle: -30 }, yaxis: { showgrid: false, autorange: "reversed" } })}
        />
      </Section>

      <Section
        title="Prévoir la fin du trimestre"
        note="Régression linéaire multiple : la moyenne des derniers quiz expliquée par les notes des premiers quiz."
      >
        {pred.error ? <Notice>{pred.error}</Notice> : (
          <div className="grid md:grid-cols-[1fr_1.3fr] gap-6">
            <Plot
              data={[
                { type: "scatter", mode: "markers", x: pred.points.map((p) => p.fitted), y: pred.points.map((p) => p.observed), text: pred.points.map((p) => label(p.student_code)), marker: { size: 7, color: ACCENT, opacity: 0.75, line: { color: "#fff", width: 1 } }, hovertemplate: "%{text}<br>prévu %{x:.1f} · observé %{y:.1f}<extra></extra>" },
                { type: "scatter", mode: "lines", x: [0, 20], y: [0, 20], line: { color: GRAY, dash: "dot", width: 1 }, hoverinfo: "skip" },
              ]}
              layout={baseLayout({
                title: chartTitle(`Les premiers quiz expliquent ${num(pred.r2 * 100, 0)} % de la variance (R²)`),
                xaxis: { title: { text: "Moyenne prévue (/20)" }, range: [0, 20] },
                yaxis: { title: { text: "Moyenne observée (/20)" }, range: [0, 20] },
              })}
            />
            <div>
              <p className="text-[14px] mb-3 num">
                Cible : {pred.target}. n = {pred.n} élèves. R² = {num(pred.r2, 2)}, R² ajusté = {num(pred.adj_r2, 2)}.
                Erreur de prévision (validation croisée, un élève laissé de côté) : ± {num(pred.loo_rmse, 1)} pt.
              </p>
              <DataTable
                csvName="regression-fin-de-trimestre"
                rows={pred.coefficients}
                columns={[
                  { header: "Variable", cell: (r) => r.name, csv: (r) => r.name },
                  { header: "Coefficient", cell: (r) => num(r.estimate, 3), csv: (r) => r.estimate, align: "right" },
                  { header: "Erreur-type", cell: (r) => num(r.se, 3), csv: (r) => r.se, align: "right" },
                  { header: "IC 95 %", cell: (r) => interval(r.low, r.high, 2), csv: (r) => `${r.low} ; ${r.high}`, align: "right" },
                  { header: "p", cell: (r) => pValue(r.p_value), csv: (r) => r.p_value, align: "right" },
                ]}
              />
              <p className="text-[12px] text-faint mt-2">
                Les quiz sont corrélés entre eux : un coefficient isolé non significatif ne veut pas dire que ce quiz est inutile.
              </p>
            </div>
          </div>
        )}
      </Section>
    </>
  );
}
