"use client";
import StudentLink from "@/components/StudentLink";
import Plot from "@/components/charts/Plot";
import { ACCENT, GRAY, baseLayout, chartTitle } from "@/components/charts/theme";
import { useSelection } from "@/components/Selection";
import { AiAction } from "@/components/TestResult";
import { DataTable, EmptyState, ErrorBox, Loading, PageHeader, Section, useApi } from "@/components/ui";
import { getJSON } from "@/lib/api";
import { interval, num, pct } from "@/lib/format";

type TopicRate = { topic: string; rate: number; low: number | null; high: number | null; n_students: number; n_questions: number };
type WeakTopic = TopicRate & {
  questions: { quiz_title: string; label: string; p: number; n: number }[];
  students_below_50: { student_code: string; rate: number }[];
};
type Data = { empty?: boolean; topics: WeakTopic[]; all_topics: TopicRate[] };

export default function RattrapagePage() {
  const { classId } = useSelection();
  const { data, error, loading } = useApi(() => getJSON<Data>("stats/rattrapage", { class_id: classId }), [classId]);
  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.empty || !data.topics?.length) return (<><PageHeader title="Thèmes à retravailler" /><EmptyState /></>);

  const weakSet = new Set(data.topics.map((t) => t.topic));
  // Lowest success at the top of the chart.
  const all = [...data.all_topics].sort((a, b) => b.rate - a.rate);

  return (
    <>
      <PageHeader
        title="Thèmes à retravailler"
        subtitle="Les 3 thèmes les moins réussis (quiz originaux), les questions à retravailler et les élèves concernés. La sélection est faite par calcul ; la rédaction est un brouillon à relire."
      />

      <Section title="Réussite par thème" note="Part moyenne des points obtenus par élève, avec intervalle de confiance à 95 %. Les thèmes retenus sont en bleu.">
        <Plot
          height={Math.max(260, 70 + all.length * 34)}
          data={[{
            type: "scatter", mode: "markers",
            x: all.map((t) => t.rate), y: all.map((t) => t.topic),
            marker: { size: 10, color: all.map((t) => (weakSet.has(t.topic) ? ACCENT : GRAY)) },
            error_x: {
              type: "data", symmetric: false,
              array: all.map((t) => (t.high ?? t.rate) - t.rate),
              arrayminus: all.map((t) => t.rate - (t.low ?? t.rate)),
              color: "#8c959f", thickness: 1.5, width: 4,
            },
            customdata: all.map((t) => [t.n_questions, t.n_students]),
            hovertemplate: "%{y} : %{x:.0%} de réussite<br>%{customdata[0]} questions, %{customdata[1]} élèves<extra></extra>",
          }]}
          layout={baseLayout({
            title: chartTitle(`À revoir en priorité : ${data.topics.map((t) => t.topic).join(", ")}`),
            xaxis: { title: { text: "Réussite moyenne (part des points)" }, range: [0, 1], tickformat: ".0%", showgrid: true, gridcolor: "#ececea" },
            yaxis: { showgrid: false },
            margin: { l: 170, r: 24, t: 48, b: 52 },
          })}
        />
        <div className="mt-2">
          <AiAction label="Préparer un rattrapage" endpoint="ai/rattrapage" body={{ class_id: classId }} />
        </div>
      </Section>

      {data.topics.map((t, i) => (
        <Section
          key={t.topic}
          title={`${i + 1}. ${t.topic} — ${pct(t.rate, 0, true)} de réussite`}
          note={`IC 95 % ${interval(t.low, t.high, 2)} · ${t.n_questions} questions · ${t.n_students} élèves`}
        >
          <div className="grid md:grid-cols-2 gap-6">
            <div>
              <h3 className="text-[13px] font-medium text-muted mb-2">Questions à retravailler (les moins réussies)</h3>
              <DataTable
                csvName={`rattrapage-${t.topic}-questions`}
                rows={t.questions}
                columns={[
                  { header: "Quiz", cell: (r) => r.quiz_title, csv: (r) => r.quiz_title },
                  { header: "Question", cell: (r) => r.label, csv: (r) => r.label },
                  { header: "Réussite p", cell: (r) => num(r.p, 2), csv: (r) => r.p, align: "right" },
                  { header: "Élèves", cell: (r) => r.n, csv: (r) => r.n, align: "right" },
                ]}
              />
            </div>
            <div>
              <h3 className="text-[13px] font-medium text-muted mb-2">
                Élèves sous 50 % de réussite sur ce thème ({t.students_below_50.length})
              </h3>
              <DataTable
                csvName={`rattrapage-${t.topic}-eleves`}
                maxHeight={260}
                rows={t.students_below_50}
                columns={[
                  { header: "Élève", cell: (r) => <StudentLink code={r.student_code} />, csv: (r) => r.student_code },
                  { header: "Réussite", cell: (r) => pct(r.rate, 0, true), csv: (r) => r.rate, align: "right" },
                ]}
              />
            </div>
          </div>
        </Section>
      ))}
    </>
  );
}
