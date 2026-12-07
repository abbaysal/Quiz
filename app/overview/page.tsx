"use client";
import { useState } from "react";
import StudentLink from "@/components/StudentLink";
import Plot from "@/components/charts/Plot";
import { ACCENT, baseLayout, chartTitle, classColor } from "@/components/charts/theme";
import { useSelection } from "@/components/Selection";
import { AiAction } from "@/components/TestResult";
import { Button, DataTable, Draft, EmptyState, ErrorBox, Kpi, Loading, Notice, PageHeader, Section, useApi } from "@/components/ui";
import { getJSON, postJSON } from "@/lib/api";
import { num, pct } from "@/lib/format";

type Summary = {
  n: number; mean: number | null; sd: number | null; min: number | null; q1: number | null;
  median: number | null; q3: number | null; max: number | null; pct_below_10: number | null;
};
type Overview = {
  empty?: boolean;
  quiz_title: string;
  overall: Summary;
  per_class: (Summary & { class_name: string })[];
  values_by_class: Record<string, number[]>;
  outliers: { student_code: string; class_name: string; score20: number; z: number; level: string }[];
  kpi: { mean: number | null; median: number | null; pct_below_10: number | null; alpha: number | null; at_risk: number; n: number };
  at_risk: { student_code: string; class_name: string; status: string; current: boolean; last_scores: number[]; mean: number }[];
  table: (Summary & { class_name: string; quiz_title: string; quiz_kind: string })[];
};

const summaryColumns = <T extends Summary>(first: { header: string; get: (r: T) => string }[]) => [
  ...first.map((f) => ({ header: f.header, cell: f.get, csv: f.get })),
  { header: "n", cell: (r: T) => r.n, csv: (r: T) => r.n, align: "right" as const },
  { header: "Moyenne", cell: (r: T) => num(r.mean), csv: (r: T) => r.mean, align: "right" as const },
  { header: "Écart-type", cell: (r: T) => num(r.sd), csv: (r: T) => r.sd, align: "right" as const },
  { header: "Min", cell: (r: T) => num(r.min), csv: (r: T) => r.min, align: "right" as const },
  { header: "Q1", cell: (r: T) => num(r.q1), csv: (r: T) => r.q1, align: "right" as const },
  { header: "Médiane", cell: (r: T) => num(r.median), csv: (r: T) => r.median, align: "right" as const },
  { header: "Q3", cell: (r: T) => num(r.q3), csv: (r: T) => r.q3, align: "right" as const },
  { header: "Max", cell: (r: T) => num(r.max), csv: (r: T) => r.max, align: "right" as const },
  { header: "< 10/20", cell: (r: T) => pct(r.pct_below_10), csv: (r: T) => r.pct_below_10, align: "right" as const },
];

function AskData({ classId }: { classId: number | null }) {
  const { meta } = useSelection();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<{ answerable: boolean; answer: string; tables_used: string[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const enabled = meta?.ai_enabled ?? false;
  async function ask() {
    setBusy(true);
    setError(null);
    setAnswer(null);
    try {
      setAnswer(await postJSON("ai/ask", { question, class_id: classId }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Section
      title="Interroger les données"
      note="La réponse s'appuie uniquement sur les tableaux statistiques calculés (élèves identifiés par leur code)."
    >
      <textarea
        className="w-full border border-line rounded px-3 py-2 text-[14px] focus:outline-none focus:border-accent"
        rows={2}
        maxLength={1000}
        placeholder="Exemple : quels élèves de 12B ont baissé sur les trois derniers quiz ?"
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        disabled={!enabled}
      />
      <div className="mt-2 flex items-center gap-3">
        <Button disabled={!enabled || busy || question.trim().length < 3} onClick={ask}>
          {busy ? "Recherche…" : "Poser la question"}
        </Button>
        {!enabled && <span className="text-[13px] text-faint">Indisponible : clé API non configurée.</span>}
      </div>
      {error && <p className="text-[13px] text-bad mt-2">{error}</p>}
      {answer && (
        <>
          {!answer.answerable && <Notice tone="warn">Les données disponibles ne permettent pas de répondre à cette question.</Notice>}
          <Draft text={answer.answer + (answer.tables_used.length ? `\n\nTableaux utilisés : ${answer.tables_used.join(", ")}` : "")} />
        </>
      )}
    </Section>
  );
}

export default function OverviewPage() {
  const { classId, quizTitle, classNames } = useSelection();
  const { data, error, loading } = useApi(
    () => getJSON<Overview>("stats/overview", { class_id: classId, quiz_title: quizTitle }),
    [classId, quizTitle],
  );

  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.empty) return (<><PageHeader title="Vue d'ensemble" /><EmptyState /></>);

  const classes = Object.keys(data.values_by_class).sort();
  const best = [...data.per_class].sort((a, b) => (b.median ?? 0) - (a.median ?? 0))[0];
  const boxTitle =
    classes.length > 1 && best
      ? `${best.class_name} a la médiane la plus haute (${num(best.median)}/20)`
      : `Médiane : ${num(data.overall.median)}/20`;
  const below = data.overall.pct_below_10 ?? 0;

  return (
    <>
      <PageHeader title="Vue d'ensemble" subtitle={data.quiz_title} />

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-6">
        <Kpi label="Moyenne" value={`${num(data.kpi.mean)} /20`} hint={`${data.kpi.n} copies`} />
        <Kpi label="Médiane" value={`${num(data.kpi.median)} /20`} />
        <Kpi label="Sous 10/20" value={pct(data.kpi.pct_below_10)} />
        <Kpi label="Alpha de Cronbach" value={num(data.kpi.alpha, 2)} hint="cohérence du quiz" />
        <Kpi label="Élèves à risque" value={String(data.kpi.at_risk)} hint="< 10 aux 2 derniers quiz" />
      </div>

      <Section title="Répartition des notes" note="Boîtes : médiane, quartiles (Q1–Q3) et étendue ; chaque point est un élève.">
        <div className="grid md:grid-cols-2 gap-6">
          <Plot
            data={classes.map((c) => ({
              type: "box",
              name: c,
              y: data.values_by_class[c],
              boxpoints: "all",
              jitter: 0.4,
              pointpos: 0,
              marker: { color: classColor(c, classNames), size: 5, opacity: 0.6 },
              line: { color: classColor(c, classNames), width: 1.5 },
              fillcolor: "rgba(0,0,0,0)",
              hovertemplate: `${c} : %{y:.1f}/20<extra></extra>`,
            }))}
            layout={baseLayout({
              title: chartTitle(boxTitle),
              yaxis: { title: { text: "Note (/20)" }, range: [-0.5, 20.5], dtick: 5 },
              xaxis: { title: { text: "Classe" } },
            })}
          />
          <Plot
            data={[
              {
                type: "histogram",
                x: classes.flatMap((c) => data.values_by_class[c]),
                xbins: { start: 0, end: 20.001, size: 1 },
                marker: { color: ACCENT, line: { color: "#ffffff", width: 2 } },
                hovertemplate: "%{x} : %{y} élève(s)<extra></extra>",
              },
            ]}
            layout={baseLayout({
              title: chartTitle(`${pct(below)} des copies sous 10/20`),
              xaxis: { title: { text: "Note (/20)" }, range: [0, 20.5] },
              yaxis: { title: { text: "Nombre d'élèves" } },
              bargap: 0.05,
              shapes: [{ type: "line", x0: 10, x1: 10, yref: "paper", y0: 0, y1: 1, line: { color: "#8c959f", dash: "dot", width: 1 } }],
            })}
          />
        </div>
      </Section>

      <Section title="Résumé par classe">
        <DataTable
          csvName={`resume-${data.quiz_title}`}
          rows={data.per_class}
          columns={summaryColumns<(typeof data.per_class)[number]>([{ header: "Classe", get: (r) => r.class_name }])}
        />
      </Section>

      <Section title="Résumé de la semaine" note="Rédigé à partir des statistiques de ce quiz uniquement, sans les noms des élèves.">
        <AiAction label="Générer le résumé" endpoint="ai/summary" body={{ class_id: classId, quiz_title: data.quiz_title }} />
      </Section>

      <div className="grid md:grid-cols-2 gap-6">
        <Section title="Notes atypiques" note="|z| ≥ 2 : à plus de deux écarts-types de la moyenne de la classe.">
          <DataTable
            csvName={`atypiques-${data.quiz_title}`}
            rows={data.outliers}
            columns={[
              { header: "Élève", cell: (r) => <StudentLink code={r.student_code} />, csv: (r) => r.student_code },
              { header: "Classe", cell: (r) => r.class_name, csv: (r) => r.class_name },
              { header: "Note", cell: (r) => num(r.score20), csv: (r) => r.score20, align: "right" },
              { header: "z", cell: (r) => num(r.z, 2), csv: (r) => r.z, align: "right" },
              { header: "", cell: (r) => <span className="text-muted">{r.level}</span>, csv: (r) => r.level },
            ]}
          />
        </Section>
        <Section title="Élèves à risque" note="Sous 10/20 aux deux derniers quiz passés.">
          <DataTable
            csvName="eleves-a-risque"
            rows={data.at_risk.filter((r) => r.current)}
            columns={[
              { header: "Élève", cell: (r) => <StudentLink code={r.student_code} />, csv: (r) => r.student_code },
              { header: "Classe", cell: (r) => r.class_name, csv: (r) => r.class_name },
              { header: "Dernières notes", cell: (r) => r.last_scores.map((s) => num(s)).join(" · "), csv: (r) => r.last_scores.join(" ") },
              { header: "Moyenne", cell: (r) => num(r.mean), csv: (r) => r.mean, align: "right" },
            ]}
          />
        </Section>
      </div>

      <AskData classId={classId} />

      <Section title="Tous les quiz" note="Une ligne par classe et par quiz.">
        <DataTable
          csvName="tous-les-quiz"
          maxHeight={420}
          rows={data.table}
          columns={summaryColumns<(typeof data.table)[number]>([
            { header: "Classe", get: (r) => r.class_name },
            { header: "Quiz", get: (r) => r.quiz_title },
          ])}
        />
      </Section>
    </>
  );
}
