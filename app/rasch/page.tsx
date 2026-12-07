"use client";
import Plot from "@/components/charts/Plot";
import { ACCENT, GRAY, MUTED, baseLayout, chartTitle } from "@/components/charts/theme";
import { useSelection } from "@/components/Selection";
import { DataTable, EmptyState, ErrorBox, Loading, Notice, PageHeader, Section, Tag, useApi } from "@/components/ui";
import { getJSON } from "@/lib/api";
import { interval, num } from "@/lib/format";

type Item = {
  item_key: string; quiz_title: string; label: string; topic: string | null; kind: string;
  b: number; b_se: number; b_low: number; b_high: number; steps: number[]; steps_se: number[]; categories: number[];
  infit: number; outfit: number; n: number; flag: string;
};
type Person = { student_code: string; class_name: string; theta: number; se: number; infit: number; outfit: number; n_items: number };
type Equivalence = {
  original_title: string; rattrapage_title: string; mean_b_original: number; mean_b_rattrapage: number;
  difference: number; se: number; ci90: number[]; ci95: number[]; margin: number; verdict: string;
  theta_takers: number; expected_original: number; expected_rattrapage: number; headline: string;
  tcc: { theta: number[]; original: number[]; rattrapage: number[] };
};
type Rasch = {
  error?: string; n_persons: number; n_items: number; n_responses: number; converged: boolean; iterations: number;
  person_reliability: number | null; excluded_persons: string[]; excluded_items: string[];
  items: Item[]; persons: Person[]; equivalence: Equivalence[]; misfit_bounds: number[];
};

function WrightMap({ data }: { data: Rasch }) {
  // Spread items horizontally inside each 0.25-logit band so they do not overlap.
  const sorted = [...data.items].sort((a, b) => a.b - b.b);
  const slot = new Map<number, number>();
  const xs = sorted.map((it) => {
    const band = Math.round(it.b * 4);
    const k = slot.get(band) ?? 0;
    slot.set(band, k + 1);
    return k;
  });
  const thetas = data.persons.map((p) => p.theta);
  const meanTheta = thetas.reduce((a, b) => a + b, 0) / thetas.length;
  const meanB = sorted.reduce((a, b) => a + b.b, 0) / sorted.length;
  const all = [...thetas, ...sorted.map((i) => i.b)];
  const range: [number, number] = [Math.floor(Math.min(...all)) - 0.5, Math.ceil(Math.max(...all)) + 0.5];
  return (
    <Plot
      height={560}
      data={[
        {
          type: "histogram", y: thetas, ybins: { size: 0.25 }, orientation: "h",
          marker: { color: GRAY, line: { color: "#fff", width: 1 } }, xaxis: "x", yaxis: "y",
          hovertemplate: "θ ≈ %{y} : %{x} élève(s)<extra></extra>",
        },
        {
          type: "scatter", mode: "markers", x: xs, y: sorted.map((i) => i.b), xaxis: "x2", yaxis: "y",
          marker: {
            size: 9,
            color: sorted.map((i) => (i.kind === "rattrapage" ? ACCENT : "#ffffff")),
            line: { color: sorted.map((i) => (i.flag ? "#a3392b" : ACCENT)), width: sorted.map((i) => (i.flag ? 2.5 : 1.5)) },
          },
          text: sorted.map((i) => `${i.item_key}${i.topic ? ` (${i.topic})` : ""}`),
          customdata: sorted.map((i) => [i.b_se, i.infit, i.flag || "ajustement correct"]),
          hovertemplate: "%{text}<br>b = %{y:.2f} ± %{customdata[0]:.2f}<br>infit %{customdata[1]:.2f} · %{customdata[2]}<extra></extra>",
        },
      ]}
      layout={baseLayout({
        title: chartTitle(
          `Élèves (à gauche) et questions (à droite) sur la même échelle : θ moyen ${num(meanTheta, 2)}, b moyen ${num(meanB, 2)} logit`,
        ),
        xaxis: { domain: [0, 0.36], autorange: "reversed", title: { text: "Nombre d'élèves" }, showgrid: false },
        xaxis2: { domain: [0.42, 1], showticklabels: false, showgrid: false, zeroline: false, title: { text: "Questions (○ quiz, ● rattrapage, contour rouge : mal ajustée)" }, anchor: "y" } as never,
        yaxis: { title: { text: "Échelle logit (capacité θ / difficulté b)" }, range, zeroline: true, zerolinecolor: "#d0d0cc" },
        shapes: [{ type: "line", xref: "paper", x0: 0.39, x1: 0.39, y0: range[0], y1: range[1], line: { color: "#d0d0cc", width: 1 } }],
        annotations: [{ xref: "paper", x: 0.39, y: range[1], text: "plus capable / plus difficile ↑", showarrow: false, yanchor: "top", font: { size: 11, color: MUTED } }],
      })}
    />
  );
}

export default function RaschPage() {
  const { label } = useSelection();
  const { data, error, loading } = useApi(() => getJSON<Rasch>("stats/rasch"), []);
  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data) return <EmptyState />;
  if (data.error) return (<><PageHeader title="Modèle de Rasch" /><Notice>{data.error}</Notice></>);
  const misfits = data.items.filter((i) => i.flag);

  return (
    <>
      <PageHeader
        title="Modèle de Rasch"
        subtitle="Modèle à crédit partiel (Partial Credit Model) estimé sur toutes les classes et tous les quiz réunis, car 30 élèves par classe, c'est peu."
      />
      <Notice>
        {data.n_persons} élèves, {data.n_items} questions, {data.n_responses} réponses.{" "}
        Fiabilité des mesures des élèves : {num(data.person_reliability, 2)}.{" "}
        {data.converged ? `Estimation convergée (${data.iterations} itérations).` : "Attention : l'estimation n'a pas convergé."}
        {data.excluded_persons.length > 0 &&
          ` ${data.excluded_persons.length} élève(s) au score extrême (tout juste ou tout faux) mis à part : ${data.excluded_persons.join(", ")}.`}
      </Notice>

      <Section title="Carte de Wright" note="Un élève a une chance sur deux de franchir une étape quand sa capacité θ égale la difficulté de l'étape. Les barres d'incertitude sont dans les tableaux.">
        <WrightMap data={data} />
      </Section>

      <Section title="Rattrapage équivalent à l'original ?" note={`Écart des difficultés moyennes sur l'échelle commune. « Équivalent » si l'IC à 90 % de l'écart reste dans ± ${num(0.5, 1)} logit (test d'équivalence TOST).`}>
        {data.equivalence.length === 0 && <p className="text-sm text-muted">Aucun rattrapage relié à un quiz original.</p>}
        <div className="grid md:grid-cols-2 gap-6">
          {data.equivalence.map((e) => (
            <div key={e.rattrapage_title}>
              <Plot
                height={300}
                data={[
                  { type: "scatter", mode: "lines", x: e.tcc.theta, y: e.tcc.original, line: { color: GRAY, width: 2 }, hovertemplate: "Original · θ %{x:.1f} : %{y:.1f}/20<extra></extra>" },
                  { type: "scatter", mode: "lines", x: e.tcc.theta, y: e.tcc.rattrapage, line: { color: ACCENT, width: 2 }, hovertemplate: "Rattrapage · θ %{x:.1f} : %{y:.1f}/20<extra></extra>" },
                ]}
                layout={baseLayout({
                  title: chartTitle(`${e.rattrapage_title} : ${e.verdict}`),
                  xaxis: { title: { text: "Capacité θ (logit)" } },
                  yaxis: { title: { text: "Note attendue (/20)" }, range: [0, 20] },
                  annotations: [
                    { x: 2.6, y: e.tcc.original[66], text: "original", showarrow: false, yshift: -12, font: { color: MUTED, size: 12 } },
                    { x: 2.6, y: e.tcc.rattrapage[66], text: "rattrapage", showarrow: false, yshift: 12, font: { color: ACCENT, size: 12 } },
                  ],
                  shapes: [{ type: "line", x0: e.theta_takers, x1: e.theta_takers, yref: "paper", y0: 0, y1: 1, line: { color: "#8c959f", dash: "dot", width: 1 } }],
                })}
              />
              <p className="text-[13.5px] num mt-1">
                Écart (rattrapage − original) : <b>{num(e.difference, 2)} logit</b>, IC 90 % {interval(e.ci90[0], e.ci90[1], 2)}, IC 95 % {interval(e.ci95[0], e.ci95[1], 2)}.
                Pour un élève de niveau moyen parmi ceux qui ont passé le rattrapage (pointillés) : {num(e.expected_original)} /20 à l&apos;original contre {num(e.expected_rattrapage)} /20 au rattrapage.
              </p>
            </div>
          ))}
        </div>
      </Section>

      <Section
        title="Difficulté et ajustement des questions"
        note={`b : difficulté (logit) avec erreur-type. Infit/outfit : 1 = conforme au modèle ; hors [${num(data.misfit_bounds[0])} ; ${num(data.misfit_bounds[1])}] signalé. ${misfits.length} question(s) signalée(s).`}
      >
        <DataTable
          csvName="rasch-questions"
          maxHeight={480}
          rows={data.items}
          rowClass={(r) => (r.flag ? "bg-warn-soft" : "")}
          columns={[
            { header: "Quiz", cell: (r) => r.quiz_title, csv: (r) => r.quiz_title },
            { header: "Question", cell: (r) => r.label, csv: (r) => r.label },
            { header: "Thème", cell: (r) => r.topic ?? "–", csv: (r) => r.topic },
            { header: "b", cell: (r) => num(r.b, 2), csv: (r) => r.b, align: "right" },
            { header: "Erreur-type", cell: (r) => num(r.b_se, 2), csv: (r) => r.b_se, align: "right" },
            { header: "IC 95 %", cell: (r) => interval(r.b_low, r.b_high, 2), csv: (r) => `${r.b_low} ; ${r.b_high}`, align: "right" },
            { header: "Étapes δ", cell: (r) => r.steps.map((s) => num(s, 1)).join(" · "), csv: (r) => r.steps.join(" ") },
            { header: "Infit", cell: (r) => num(r.infit, 2), csv: (r) => r.infit, align: "right" },
            { header: "Outfit", cell: (r) => num(r.outfit, 2), csv: (r) => r.outfit, align: "right" },
            { header: "n", cell: (r) => r.n, csv: (r) => r.n, align: "right" },
            { header: "", cell: (r) => (r.flag ? <Tag tone="warn">{r.flag}</Tag> : null), csv: (r) => r.flag },
          ]}
        />
      </Section>

      <Section title="Capacité des élèves (θ)" note="Erreur-type d'environ 0,2 à 0,4 logit : deux élèves proches ne sont pas vraiment distinguables.">
        <DataTable
          csvName="rasch-eleves"
          maxHeight={420}
          rows={[...data.persons].sort((a, b) => a.theta - b.theta)}
          columns={[
            { header: "Élève", cell: (r) => label(r.student_code), csv: (r) => r.student_code },
            { header: "Classe", cell: (r) => r.class_name, csv: (r) => r.class_name },
            { header: "θ", cell: (r) => num(r.theta, 2), csv: (r) => r.theta, align: "right" },
            { header: "Erreur-type", cell: (r) => num(r.se, 2), csv: (r) => r.se, align: "right" },
            { header: "IC 95 %", cell: (r) => interval(r.theta - 1.96 * r.se, r.theta + 1.96 * r.se, 2), csv: (r) => `${r.theta - 1.96 * r.se} ; ${r.theta + 1.96 * r.se}`, align: "right" },
            { header: "Infit", cell: (r) => num(r.infit, 2), csv: (r) => r.infit, align: "right" },
            { header: "Questions", cell: (r) => r.n_items, csv: (r) => r.n_items, align: "right" },
          ]}
        />
      </Section>
    </>
  );
}
