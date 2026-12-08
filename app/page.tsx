"use client";
// Home dashboard: the latest quiz at a glance, the term so far, the students
// to watch and the weakest topics, with the next step for each.
import Link from "next/link";
import { useEffect, useState } from "react";
import Plot from "@/components/charts/Plot";
import { baseLayout, classColor } from "@/components/charts/theme";
import StudentLink from "@/components/StudentLink";
import { ErrorBox, Kpi, Loading, Section, Tag, useApi } from "@/components/ui";
import { getJSON } from "@/lib/api";
import { dateFr, num, pct } from "@/lib/format";

type TermQuiz = { quiz_title: string; date: string; mean: number; pct_below_10: number; by_class: Record<string, number> };
type Home = {
  empty: boolean;
  ai_enabled: boolean;
  planned: { title: string; date: string; kind: string; classes: string[] }[];
  counts?: { classes: number; students: number; quizzes: number; rattrapages: number };
  classes?: string[];
  latest?: TermQuiz & { n: number; median: number; delta: number | null; previous_title: string | null } | null;
  term?: TermQuiz[];
  at_risk?: { student_code: string; class_name: string; last_scores: number[]; mean: number }[];
  n_at_risk?: number;
  weak_topics?: { topic: string; rate: number; n_students_below_50: number; chapter: number | null }[];
};

const ACTIONS = [
  { href: "/import", label: "Importer des notes", text: "Excel, CSV ou PDF d'un quiz" },
  { href: "/similar", label: "Créer un quiz", text: "Rattrapage ou nouveau quiz depuis le manuel" },
  { href: "/students", label: "Élèves et notes", text: "Notes, rang et progression de chacun" },
  { href: "/manual", label: "Manuel", text: "Sous-thèmes et exercices" },
];

function Actions() {
  return (
    <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-3 mb-7">
      {ACTIONS.map((a) => (
        <Link key={a.href} href={a.href}
          className="group rounded-xl border border-line bg-surface px-4 py-3 hover:border-accent shadow-[var(--shadow-card)]">
          <div className="font-medium text-ink group-hover:text-accent">{a.label} →</div>
          <div className="text-[13px] text-muted">{a.text}</div>
        </Link>
      ))}
    </div>
  );
}

function Welcome() {
  const steps = [
    { n: 1, title: "Importez les notes", text: "Le fichier Excel ou CSV d'un quiz (ou les données de démonstration pour essayer).", href: "/import", cta: "Importer" },
    { n: 2, title: "Indiquez les thèmes", text: "Le chapitre du manuel de chaque quiz : il sert aux statistiques par thème.", href: "/quizzes", cta: "Quiz et thèmes" },
    { n: 3, title: "Analysez et préparez la suite", text: "Résultats, élèves à surveiller, puis un rattrapage ou un nouveau quiz depuis le manuel.", href: "/similar", cta: "Créer un quiz" },
  ];
  return (
    <Section title="Pour commencer" note="Aucune note n'est encore enregistrée.">
      <ol className="grid md:grid-cols-3 gap-4">
        {steps.map((s) => (
          <li key={s.n} className="rounded-lg border border-line bg-raised p-4">
            <div className="text-[12px] text-faint mb-1">Étape {s.n}</div>
            <div className="font-medium mb-1">{s.title}</div>
            <p className="text-[13.5px] text-muted mb-3">{s.text}</p>
            <Link href={s.href} className="text-[14px] text-accent hover:underline">{s.cta} →</Link>
          </li>
        ))}
      </ol>
    </Section>
  );
}

/** End-of-line labels moved apart so that they never overlap (gap in /20 points). */
function spread<T extends { y: number }>(labels: T[], gap: number): T[] {
  const out = [...labels].sort((a, b) => a.y - b.y).map((l) => ({ ...l }));
  for (let i = 1; i < out.length; i++) if (out[i].y - out[i - 1].y < gap) out[i].y = out[i - 1].y + gap;
  return out;
}

function TermChart({ term, classes }: { term: TermQuiz[]; classes: string[] }) {
  const last = term.length - 1;
  const [narrow, setNarrow] = useState(false);
  useEffect(() => setNarrow(window.innerWidth < 640), []);
  return (
    <Plot
      height={300}
      data={classes.map((c) => {
        const color = classColor(c, classes);
        return {
          type: "scatter" as const, mode: "lines+markers" as const, name: c,
          x: term.map((t) => t.quiz_title), y: term.map((t) => t.by_class[c] ?? null),
          line: { color, width: 2 }, marker: { size: 8, color, line: { color: "#fff", width: 2 } },
          hovertemplate: `${c} · %{x}<br>moyenne %{y:.1f}/20<extra></extra>`,
        };
      })}
      layout={baseLayout({
        margin: { l: 44, r: 56, t: 12, b: 64 },
        showlegend: true,
        legend: { orientation: "h", x: 0, y: -0.22 },
        yaxis: { range: [0, 20], dtick: 5, title: { text: "Moyenne /20" } },
        // Short tick labels on a phone ("Q1" for "Quiz 1"), so that they stay horizontal.
        xaxis: { type: "category", tickangle: 0, tickvals: term.map((t) => t.quiz_title),
          ticktext: term.map((t) => (narrow ? t.quiz_title.replace(/^Quiz\s*/i, "Q") : t.quiz_title)) },
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 10, y1: 10, line: { color: "#9aa1a9", width: 1, dash: "dot" } }],
        annotations: spread(classes.map((c) => ({ c, y: term[last].by_class[c] ?? 0 })), 1.5).map(({ c, y }) => ({
          x: term[last].quiz_title, y, text: c, showarrow: false,
          xanchor: "left" as const, xshift: 10, font: { size: 12, color: "#57606a" },
        })),
      })}
    />
  );
}

function Dashboard({ d }: { d: Home }) {
  const latest = d.latest!;
  const delta = latest.delta;
  return (
    <>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-7">
        <Kpi label="Dernier quiz" value={latest.quiz_title} hint={`${dateFr(latest.date)} · ${latest.n} copies`} />
        <Kpi label="Moyenne" value={`${num(latest.mean)}/20`}
          hint={delta === null ? `médiane ${num(latest.median)}` : `${delta >= 0 ? "+" : "−"}${num(Math.abs(delta))} par rapport au ${latest.previous_title}`} />
        <Kpi label="Sous 10/20" value={pct(latest.pct_below_10)} hint="des copies du dernier quiz" />
        <Kpi label="Élèves à risque" value={String(d.n_at_risk ?? 0)} hint="sous 10 aux deux derniers quiz" />
      </div>

      <div className="grid xl:grid-cols-[1.4fr_1fr] gap-6">
        <Section title="Le trimestre, quiz par quiz" note="Moyenne de chaque classe aux quiz originaux ; pointillé : 10/20."
          actions={<Link href="/evolution" className="text-[13px] text-accent hover:underline">Évolution détaillée →</Link>}>
          <TermChart term={d.term!} classes={d.classes!} />
        </Section>

        <Section title="À surveiller" note="Sous 10/20 aux deux derniers quiz passés."
          actions={<Link href="/overview" className="text-[13px] text-accent hover:underline">Vue d&apos;ensemble →</Link>}>
          {d.at_risk!.length === 0 ? (
            <p className="text-[14px] text-muted">Aucun élève sous 10 aux deux derniers quiz.</p>
          ) : (
            <ul className="divide-y divide-line">
              {d.at_risk!.map((r) => (
                <li key={r.student_code} className="py-2 flex items-center gap-3 text-[14px]">
                  <span className="flex-1 min-w-0 truncate"><StudentLink code={r.student_code} /></span>
                  <span className="text-muted text-[13px]">{r.class_name}</span>
                  <span className="num text-[13px] text-bad w-28 text-right" title="Dernières notes /20">
                    {r.last_scores.map((x) => num(x)).join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {(d.n_at_risk ?? 0) > d.at_risk!.length && (
            <p className="text-[12.5px] text-muted mt-2">… et {d.n_at_risk! - d.at_risk!.length} autre(s) : voir « Évolution ».</p>
          )}
        </Section>
      </div>

      <div className="grid xl:grid-cols-[1.4fr_1fr] gap-6">
        <Section title="Thèmes les moins réussis" note="Taux de réussite moyen des élèves, quiz originaux."
          actions={<Link href="/rattrapage" className="text-[13px] text-accent hover:underline">Thèmes à retravailler →</Link>}>
          <ul className="space-y-3">
            {d.weak_topics!.map((t) => (
              <li key={t.topic} className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <span className="w-44 shrink-0 font-medium first-letter:uppercase">{t.topic}</span>
                <span className="flex-1 min-w-[120px] h-2.5 rounded-full bg-raised border border-line overflow-hidden" aria-hidden>
                  <span className="block h-full bg-accent" style={{ width: `${Math.round(t.rate * 100)}%` }} />
                </span>
                <span className="num w-12 text-right">{pct(t.rate, 0, true)}</span>
                <span className="text-[12.5px] text-muted">{t.n_students_below_50} élève(s) sous 50 %</span>
                {t.chapter && (
                  <Link href={`/similar?from=manual&s=${t.chapter}`} className="text-[13px] text-accent hover:underline whitespace-nowrap">
                    Créer un quiz →
                  </Link>
                )}
              </li>
            ))}
          </ul>
        </Section>

        <Section title="Quiz prévus" note="Créés sur « Créer un quiz », en attente des notes.">
          {d.planned.length === 0 ? (
            <p className="text-[14px] text-muted">Aucun quiz prévu.</p>
          ) : (
            <ul className="divide-y divide-line text-[14px]">
              {d.planned.map((p) => (
                <li key={p.title} className="py-2 flex flex-wrap items-center gap-2">
                  <span className="font-medium">{p.title}</span>
                  <Tag tone={p.kind === "rattrapage" ? "warn" : "neutral"}>{p.kind === "rattrapage" ? "rattrapage" : "quiz"}</Tag>
                  <span className="text-muted text-[13px] ml-auto">{dateFr(p.date)} · {p.classes.join(", ")}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="text-[12.5px] text-muted mt-3">
            {d.counts!.students} élèves, {d.counts!.classes} classes, {d.counts!.quizzes} quiz et {d.counts!.rattrapages} rattrapage(s) enregistrés.
          </p>
        </Section>
      </div>
    </>
  );
}

export default function Home() {
  const { data, error, loading } = useApi(() => getJSON<Home>("stats/home"), []);
  const today = new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  return (
    <div>
      <header className="mb-6">
        <h1 className="text-[26px] font-semibold tracking-tight">Bonjour</h1>
        <p className="text-muted first-letter:uppercase">{today}</p>
      </header>
      <Actions />
      {error && <ErrorBox message={error} />}
      {loading && !data && <Loading />}
      {data && (data.empty || !data.latest ? <Welcome /> : <Dashboard d={data} />)}
    </div>
  );
}
