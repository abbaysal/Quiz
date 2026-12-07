"use client";
import Plot from "@/components/charts/Plot";
import { ACCENT, GRAY, SEQUENTIAL, baseLayout, chartTitle } from "@/components/charts/theme";
import { useSelection } from "@/components/Selection";
import { DataTable, EmptyState, ErrorBox, Loading, Notice, PageHeader, Section, Tag, useApi } from "@/components/ui";
import { getJSON } from "@/lib/api";
import { num, pct } from "@/lib/format";

type Item = {
  label: string; topic: string | null; max_points: number; mean_points: number; p: number; D: number | null;
  r_it: number | null; alpha_if_deleted: number | null; weak: boolean; flags: string[];
};
type ItemsData = {
  empty?: boolean; warning?: string; single_mark?: boolean;
  quiz_title: string; n_students: number; n_excluded: number; alpha: number | null; alpha_label: string;
  items: Item[];
  heatmap: { students: string[]; topics: string[]; values: (number | null)[][] };
};

export default function QuestionsPage() {
  const { classId, quizTitle, label } = useSelection();
  const { data, error, loading } = useApi(
    () => getJSON<ItemsData>("stats/items", { class_id: classId, quiz_title: quizTitle }),
    [classId, quizTitle],
  );
  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.empty) return (<><PageHeader title="Questions" /><EmptyState /></>);

  const weak = data.items.filter((i) => i.weak);
  const scatterTitle = weak.length
    ? `${weak.map((i) => i.label).join(", ")} discrimine${weak.length > 1 ? "nt" : ""} mal (D < 0,2)`
    : "Toutes les questions séparent bien les élèves (D ≥ 0,2)";

  const hm = data.heatmap;
  const topicMeans = hm.topics.map((_, j) => {
    const col = hm.values.map((row) => row[j]).filter((v): v is number => v !== null);
    return col.reduce((a, b) => a + b, 0) / Math.max(col.length, 1);
  });

  return (
    <>
      <PageHeader
        title="Questions"
        subtitle={`${data.quiz_title} — analyse de chaque question (${data.n_students} élèves${data.n_excluded ? `, ${data.n_excluded} copie(s) incomplète(s) exclue(s)` : ""})`}
      />
      {data.warning && <Notice tone={data.single_mark ? "info" : "warn"}>{data.warning}</Notice>}

      {!data.single_mark && (
      <Section
        title={`Fiabilité du quiz : alpha de Cronbach = ${num(data.alpha, 2)}`}
        note={`${data.alpha_label}. Repères usuels : ≥ 0,7 acceptable, ≥ 0,8 bon (à nuancer pour un quiz de 5–6 questions).`}
      >
        <div className="grid md:grid-cols-[1fr_1.4fr] gap-6">
          <Plot
            data={[
              {
                type: "scatter",
                mode: "text+markers",
                x: data.items.map((i) => i.p),
                y: data.items.map((i) => i.D),
                text: data.items.map((i) => i.label),
                textposition: "top center",
                textfont: { size: 12 },
                marker: { size: 10, color: data.items.map((i) => (i.weak ? ACCENT : GRAY)), line: { color: "#fff", width: 2 } },
                customdata: data.items.map((i) => i.topic ?? ""),
                hovertemplate: "%{text} (%{customdata})<br>p = %{x:.2f}<br>D = %{y:.2f}<extra></extra>",
              },
            ]}
            layout={baseLayout({
              title: chartTitle(scatterTitle),
              xaxis: { title: { text: "Indice de difficulté p (1 = facile)" }, range: [0, 1.05], tickformat: ".1f" },
              yaxis: { title: { text: "Discrimination D" }, range: [Math.min(-0.1, ...data.items.map((i) => i.D ?? 0)) - 0.05, 1] },
              shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0.2, y1: 0.2, line: { color: "#8c959f", dash: "dot", width: 1 } }],
              annotations: [{ xref: "paper", x: 1, y: 0.2, text: "seuil 0,2", showarrow: false, xanchor: "right", yanchor: "bottom", font: { size: 11, color: "#57606a" } }],
            })}
          />
          <DataTable
            csvName={`questions-${data.quiz_title}`}
            rows={data.items}
            rowClass={(r) => (r.weak ? "bg-warn-soft" : "")}
            columns={[
              { header: "Question", cell: (r) => r.label, csv: (r) => r.label },
              { header: "Thème", cell: (r) => r.topic ?? "–", csv: (r) => r.topic },
              { header: "Barème", cell: (r) => num(r.max_points, 0), csv: (r) => r.max_points, align: "right" },
              { header: "p", title: "Indice de difficulté : moyenne / barème", cell: (r) => num(r.p, 2), csv: (r) => r.p, align: "right" },
              { header: "D", title: "Discrimination : groupe fort (27 %) − groupe faible (27 %)", cell: (r) => num(r.D, 2), csv: (r) => r.D, align: "right" },
              { header: "r", title: "Corrélation question / total des autres questions", cell: (r) => num(r.r_it, 2), csv: (r) => r.r_it, align: "right" },
              { header: "α sans", title: "Alpha de Cronbach sans cette question", cell: (r) => num(r.alpha_if_deleted, 2), csv: (r) => r.alpha_if_deleted, align: "right" },
              {
                header: "Signalements",
                cell: (r) => r.flags.map((f) => <Tag key={f} tone={f.startsWith("discrimination") ? "warn" : "neutral"}>{f}</Tag>),
                csv: (r) => r.flags.join(" / "),
              },
            ]}
          />
        </div>
      </Section>
      )}

      <Section
        title="Réussite par thème et par élève"
        note="Part des points obtenus sur tous les quiz (hors rattrapages). Élèves les plus en difficulté en haut, thèmes les plus difficiles à gauche."
      >
        {hm.students.length === 0 ? (
          <p className="text-sm text-muted">Pas de données.</p>
        ) : (
          <Plot
            height={Math.max(320, 60 + hm.students.length * 14)}
            data={[
              {
                type: "heatmap",
                x: hm.topics,
                y: hm.students.map(label),
                z: hm.values,
                zmin: 0,
                zmax: 1,
                colorscale: SEQUENTIAL,
                xgap: 2,
                ygap: 1,
                colorbar: { title: { text: "Réussite" }, tickformat: ".0%", thickness: 10, outlinewidth: 0 },
                hovertemplate: "%{y}<br>%{x} : %{z:.0%}<extra></extra>",
              },
            ]}
            layout={baseLayout({
              title: chartTitle(`Thème le plus difficile : ${hm.topics[0]} (${pct(topicMeans[0], 0, true)} de réussite moyenne)`),
              margin: { l: 150, r: 24, t: 48, b: 90 },
              yaxis: { autorange: "reversed", showgrid: false, tickfont: { size: 10 } },
              xaxis: { side: "bottom", tickangle: -25 },
            })}
          />
        )}
      </Section>
    </>
  );
}
