"use client";
// The teacher's gradebook: every student with their name and marks, average,
// rank in the class and trend; click a student to see them against the class.
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import Plot from "@/components/charts/Plot";
import { ACCENT, GRAY, MUTED, baseLayout, chartTitle } from "@/components/charts/theme";
import { useSelection } from "@/components/Selection";
import { Button, DataTable, EmptyState, ErrorBox, Kpi, Loading, PageHeader, Section, Tag, useApi, type Column } from "@/components/ui";
import { getJSON } from "@/lib/api";
import { num } from "@/lib/format";

type Mark = { score20: number | null; points: number | null; max_points: number | null };
type Student = {
  code: string; name: string | null; class_name: string; marks: Record<string, Mark>;
  average: number | null; n_quizzes: number; absences: number; below_10: number;
  rank: number | null; class_size: number | null; percentile: number | null; trend: number | null;
};
type Book = {
  empty?: boolean;
  quizzes: { title: string; kind: string; date: string; max_points: number | null }[];
  students: Student[];
  class_means: Record<string, string | number>[];
};
type Detail = {
  code: string; name: string | null; class_name: string;
  quizzes: {
    quiz_title: string; quiz_kind: string; date: string; score20: number; points: number; max_points: number;
    class_mean: number; class_q1: number; class_median: number; class_q3: number; class_min: number; class_max: number;
    percentile: number; z: number | null; class_values: number[];
  }[];
  topics: { topic: string | null; rate: number; class_rate: number; percentile: number }[];
};

const shortTitle = (t: string) => t.replace(/^Rattrapage\s*(\d+)\s*[–-]\s*/i, "Ratt. $1 – ");

/** A mark /20: below 10 in bold red (bold too, so it is not colour alone). */
function MarkCell({ m, mode }: { m?: Mark; mode: "20" | "pts" }) {
  if (!m || m.score20 === null) return <span className="text-faint" title="Absent ou non noté">–</span>;
  const low = m.score20 < 10;
  const text = mode === "20" ? num(m.score20) : `${num(m.points, 1)}/${num(m.max_points, 0)}`;
  return <span className={low ? "text-bad font-semibold" : ""} title={low ? "Sous 10/20" : undefined}>{text}</span>;
}

function TrendCell({ t }: { t: number | null }) {
  if (t === null) return <span className="text-faint">–</span>;
  if (Math.abs(t) < 0.005) t = 0;
  const arrow = t > 0.25 ? "↗" : t < -0.25 ? "↘" : "→";
  const tone = t > 0.25 ? "text-good" : t < -0.25 ? "text-bad" : "text-muted";
  return <span className={tone} title={`${num(t, 2)} point par quiz (droite des moindres carrés)`}>{arrow} {t > 0 ? "+" : ""}{num(t, 2)}</span>;
}

function StudentDetail({ code, onClose, onPrev, onNext, position }: {
  code: string; onClose: () => void; onPrev?: () => void; onNext?: () => void; position?: string;
}) {
  const { label } = useSelection();
  const { data, error, loading } = useApi(() => getJSON<Detail>("stats/student", { code }), [code]);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [code]);
  const who = data?.name ? `${data.name} (${code})` : label(code);
  return (
    <div ref={ref} className="scroll-mt-20">
      <Section
        title={`${who} — ${data?.class_name ?? ""}`}
        note="Ses notes comparées à sa classe : bande foncée = la moitié centrale de la classe (Q1 à Q3), bande claire = de la plus basse à la plus haute note."
        actions={
          <>
            {position && <span className="self-center text-[12px] text-faint num mr-1 whitespace-nowrap">{position}</span>}
            <Button variant="secondary" onClick={onPrev} disabled={!onPrev} title="Élève précédent (←)">‹ Précédent</Button>
            <Button variant="secondary" onClick={onNext} disabled={!onNext} title="Élève suivant (→)">Suivant ›</Button>
            <Button variant="quiet" onClick={onClose} title="Fermer (Échap)">Fermer</Button>
          </>
        }
      >
        {error && <ErrorBox message={error} />}
        {loading && !data && <Loading />}
        {data && <DetailBody d={data} />}
      </Section>
    </div>
  );
}

function DetailBody({ d }: { d: Detail }) {
  const qs = d.quizzes;
  const x = qs.map((q) => shortTitle(q.quiz_title));
  const above = qs.filter((q) => q.score20 >= q.class_mean).length;
  const avgPct = qs.length ? qs.reduce((a, q) => a + q.percentile, 0) / qs.length : null;
  const band = (lo: number[], hi: number[], fill: string, name: string) => [
    { type: "scatter" as const, mode: "lines" as const, x, y: hi, line: { width: 0 }, hoverinfo: "skip" as const, showlegend: false },
    { type: "scatter" as const, mode: "lines" as const, x, y: lo, fill: "tonexty" as const, fillcolor: fill, line: { width: 0 }, name, hoverinfo: "skip" as const },
  ];
  const topics = [...d.topics].sort((a, b) => (a.rate - a.class_rate) - (b.rate - b.class_rate));
  return (
    <>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-5">
        <Kpi label="Quiz passés" value={String(qs.length)} />
        <Kpi label="Au-dessus de la moyenne de classe" value={`${above} / ${qs.length}`} />
        <Kpi label="Percentile moyen" value={num(avgPct, 0)} hint="50 = au milieu de la classe" />
        <Kpi label="Notes sous 10" value={String(qs.filter((q) => q.score20 < 10).length)} />
      </div>
      <div className="grid lg:grid-cols-[1.5fr_1fr] gap-6 items-start">
        <Plot
          height={360}
          data={[
            ...band(qs.map((q) => q.class_min), qs.map((q) => q.class_max), "rgba(140,149,159,0.13)", "Classe : min – max"),
            ...band(qs.map((q) => q.class_q1), qs.map((q) => q.class_q3), "rgba(140,149,159,0.30)", "Classe : Q1 – Q3"),
            {
              type: "scatter", mode: "lines", x, y: qs.map((q) => q.class_mean), name: "Moyenne de la classe",
              line: { color: GRAY, width: 1.5, dash: "dash" }, hovertemplate: "moyenne de classe %{y:.1f}<extra></extra>",
            },
            {
              type: "scatter", mode: "lines+markers", x, y: qs.map((q) => q.score20), name: "Élève",
              line: { color: ACCENT, width: 2.5 }, marker: { size: 9, color: ACCENT, line: { color: "#ffffff", width: 2 } },
              customdata: qs.map((q) => [num(q.points, 1), num(q.max_points, 0), num(q.percentile, 0)]),
              hovertemplate: "%{x}<br><b>%{y:.1f}/20</b> (%{customdata[0]}/%{customdata[1]} pts)<br>percentile %{customdata[2]}<extra></extra>",
            },
          ]}
          layout={baseLayout({
            title: chartTitle(`Au-dessus de la moyenne de classe à ${above} quiz sur ${qs.length}`),
            showlegend: true,
            legend: { orientation: "h", x: 0, y: -0.32, font: { size: 12, color: MUTED } },
            hovermode: "x unified",
            margin: { l: 56, r: 24, t: 48, b: 110 },
            xaxis: { tickangle: -30 },
            yaxis: { title: { text: "Note (/20)" }, range: [0, 20.5] },
            shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 10, y1: 10, line: { color: GRAY, dash: "dot", width: 1 } }],
          })}
        />
        {topics.length > 0 && (
          <Plot
            height={Math.max(300, 120 + topics.length * 34)}
            data={[
              ...topics.map((t) => ({
                type: "scatter" as const, mode: "lines" as const, x: [t.class_rate, t.rate], y: [t.topic ?? "(sans thème)", t.topic ?? "(sans thème)"],
                line: { color: "#d0d0cc", width: 2 }, hoverinfo: "skip" as const, showlegend: false,
              })),
              {
                type: "scatter", mode: "markers", name: "Classe", x: topics.map((t) => t.class_rate), y: topics.map((t) => t.topic ?? "(sans thème)"),
                marker: { size: 9, color: GRAY, symbol: "line-ns-open", line: { width: 2.5, color: GRAY } },
                hovertemplate: "%{y} · classe %{x:.0f} %<extra></extra>",
              },
              {
                type: "scatter", mode: "markers", name: "Élève", x: topics.map((t) => t.rate), y: topics.map((t) => t.topic ?? "(sans thème)"),
                marker: { size: 10, color: ACCENT, line: { color: "#ffffff", width: 1.5 } },
                customdata: topics.map((t) => num(t.percentile, 0)),
                hovertemplate: "%{y} · élève %{x:.0f} % (percentile %{customdata})<extra></extra>",
              },
            ]}
            layout={baseLayout({
              title: chartTitle("Réussite par thème, élève et classe"),
              showlegend: true,
              legend: { orientation: "h", x: 0, y: -0.3, font: { size: 12, color: MUTED } },
              margin: { l: Math.min(230, 20 + 7 * Math.max(...topics.map((t) => (t.topic ?? "(sans thème)").length))), r: 24, t: 48, b: 100 },
              xaxis: { title: { text: "Points obtenus (%)" }, range: [0, 100], ticksuffix: " %", showgrid: true, gridcolor: "#ececea" },
              yaxis: { showgrid: false },
            })}
          />
        )}
      </div>
      <div className="mt-4">
        <DataTable
          csvName={`eleve-${d.code}`}
          rows={qs}
          columns={[
            { header: "Quiz", cell: (r) => <span className="inline-flex items-center gap-2">{r.quiz_title}{r.quiz_kind !== "original" && <Tag>rattrapage</Tag>}</span>, csv: (r) => r.quiz_title },
            { header: "Note /20", cell: (r) => <MarkCell m={r} mode="20" />, csv: (r) => r.score20, align: "right" },
            { header: "Points", cell: (r) => `${num(r.points, 1)} / ${num(r.max_points, 0)}`, csv: (r) => r.points, align: "right" },
            { header: "Moyenne classe", cell: (r) => num(r.class_mean), csv: (r) => r.class_mean, align: "right" },
            { header: "Médiane classe", cell: (r) => num(r.class_median), csv: (r) => r.class_median, align: "right" },
            { header: "Écart", cell: (r) => `${r.score20 - r.class_mean > 0 ? "+" : ""}${num(r.score20 - r.class_mean)}`, csv: (r) => r.score20 - r.class_mean, align: "right" },
            { header: "Percentile", cell: (r) => num(r.percentile, 0), csv: (r) => r.percentile, align: "right", title: "Part de la classe en dessous (50 = milieu)" },
            { header: "Score z", cell: (r) => num(r.z, 2), csv: (r) => r.z, align: "right", title: "Écart à la moyenne en écarts-types" },
          ]}
        />
      </div>
    </>
  );
}

export default function StudentsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Gradebook />
    </Suspense>
  );
}

function Gradebook() {
  const params = useSearchParams();
  const { classId } = useSelection();
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<"20" | "pts">("20");
  const [withRetakes, setWithRetakes] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const { data, error, loading } = useApi(() => getJSON<Book>("stats/students", { class_id: classId }), [classId]);

  const rows = useMemo(() => {
    if (!data?.students) return [];
    const q = query.trim().toLowerCase();
    const list = q ? data.students.filter((s) => `${s.name ?? ""} ${s.code} ${s.class_name}`.toLowerCase().includes(q)) : data.students;
    return [...list].sort((a, b) => a.class_name.localeCompare(b.class_name) || (a.rank ?? 1e9) - (b.rank ?? 1e9));
  }, [data, query]);

  // Open the sheet named in the address (/students?code=12B-07), keep the address in step.
  const wanted = params.get("code");
  useEffect(() => {
    if (wanted) setSelected(wanted);
  }, [wanted]);
  useEffect(() => {
    const url = new URL(window.location.href);
    if (selected) url.searchParams.set("code", selected);
    else url.searchParams.delete("code");
    window.history.replaceState(null, "", url);
  }, [selected]);

  // Previous / next student in the list as shown; ← → and Échap on the keyboard.
  const at = selected ? rows.findIndex((r) => r.code === selected) : -1;
  const prev = at > 0 ? rows[at - 1].code : null;
  const next = at >= 0 && at < rows.length - 1 ? rows[at + 1].code : null;
  useEffect(() => {
    if (!selected) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && e.target.closest("input, textarea, select")) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "ArrowLeft" && prev) setSelected(prev);
      else if (e.key === "ArrowRight" && next) setSelected(next);
      else if (e.key === "Escape") setSelected(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected, prev, next]);

  if (error) return <ErrorBox message={error} />;
  if (loading && !data) return <Loading />;
  if (!data || data.empty) return (<><PageHeader title="Élèves et notes" /><EmptyState /></>);

  const quizzes = data.quizzes.filter((q) => withRetakes || q.kind === "original");
  const avgs = data.students.map((s) => s.average).filter((v): v is number => v !== null);
  const mean = avgs.length ? avgs.reduce((a, b) => a + b, 0) / avgs.length : null;
  const nameOf = (s: Student) => s.name ?? "—";

  const columns: Column<Student>[] = [
    { header: "Rang", cell: (r) => (r.rank ? `${r.rank}/${r.class_size}` : "–"), csv: (r) => r.rank, align: "right", sort: (r) => r.rank, title: "Rang dans la classe, par la moyenne des quiz originaux" },
    { header: "Élève", cell: (r) => <span className="font-medium whitespace-nowrap">{nameOf(r)}</span>, csv: (r) => r.name ?? "", sort: (r) => r.name ?? r.code },
    { header: "Code", cell: (r) => <span className="text-muted whitespace-nowrap">{r.code}</span>, csv: (r) => r.code, sort: (r) => r.code },
    { header: "Classe", cell: (r) => r.class_name, csv: (r) => r.class_name, sort: (r) => r.class_name },
    ...quizzes.map((q): Column<Student> => ({
      header: shortTitle(q.title),
      title: `${q.title}${q.max_points ? ` (sur ${num(q.max_points, 0)} pts)` : ""}`,
      cell: (r) => <MarkCell m={r.marks[q.title]} mode={mode} />,
      csv: (r) => (mode === "20" ? r.marks[q.title]?.score20 : r.marks[q.title]?.points) ?? "",
      sort: (r) => r.marks[q.title]?.score20,
      align: "right",
    })),
    { header: "Moyenne", cell: (r) => <span className={`font-semibold ${r.average !== null && r.average < 10 ? "text-bad" : ""}`}>{num(r.average)}</span>, csv: (r) => r.average, sort: (r) => r.average, align: "right", title: "Moyenne des quiz originaux passés (/20)" },
    { header: "Percentile", cell: (r) => num(r.percentile, 0), csv: (r) => r.percentile, sort: (r) => r.percentile, align: "right", title: "Part de la classe sous sa moyenne (50 = milieu)" },
    { header: "Tendance", cell: (r) => <TrendCell t={r.trend} />, csv: (r) => r.trend, sort: (r) => r.trend, align: "right", title: "Points gagnés ou perdus par quiz, en moyenne" },
    { header: "< 10", cell: (r) => r.below_10, csv: (r) => r.below_10, sort: (r) => r.below_10, align: "right", title: "Nombre de quiz originaux sous 10" },
    { header: "Abs.", cell: (r) => r.absences || "", csv: (r) => r.absences, sort: (r) => r.absences, align: "right", title: "Quiz originaux sans note" },
  ];

  return (
    <>
      <PageHeader
        title="Élèves et notes"
        subtitle="Les notes de chaque élève, quiz par quiz, avec sa moyenne, son rang dans la classe et sa progression. Cliquez sur un élève pour le comparer à sa classe. Les noms restent sur cet écran : ils ne sont jamais envoyés à l'IA."
      />

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
        <Kpi label="Élèves" value={String(data.students.length)} />
        <Kpi label="Moyenne des moyennes" value={num(mean)} hint="quiz originaux, sur 20" />
        <Kpi label="Moyenne sous 10/20" value={String(avgs.filter((v) => v < 10).length)} hint="élève(s)" />
        <Kpi label="En baisse" value={String(data.students.filter((s) => (s.trend ?? 0) < -0.25).length)} hint="perdent plus de 0,25 pt par quiz" />
      </div>

      {selected && (
        <StudentDetail
          code={selected}
          onClose={() => setSelected(null)}
          onPrev={prev ? () => setSelected(prev) : undefined}
          onNext={next ? () => setSelected(next) : undefined}
          position={at >= 0 ? `${at + 1} / ${rows.length}` : undefined}
        />
      )}

      <Section
        title="Carnet de notes"
        note={<>Notes en <span className="text-bad font-semibold">rouge et gras</span> : sous 10. « – » : pas de note. Cliquez sur un en-tête pour trier.</>}
      >
        <div className="no-print flex flex-wrap items-center gap-3 mb-3">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Rechercher un élève…"
            aria-label="Rechercher un élève"
            className="h-9 rounded-lg border border-line bg-surface px-3 text-[14px] w-64 max-w-full"
          />
          <div className="flex rounded-lg bg-paper p-0.5 border border-line text-[13px]" role="radiogroup" aria-label="Unité">
            {([["20", "Notes /20"], ["pts", "Points"]] as const).map(([v, l]) => (
              <button key={v} role="radio" aria-checked={mode === v} onClick={() => setMode(v)}
                className={`px-2.5 py-1 rounded-md ${mode === v ? "bg-surface shadow-sm text-ink font-medium" : "text-muted"}`}>{l}</button>
            ))}
          </div>
          <label className="inline-flex items-center gap-2 text-[13px] text-muted">
            <input type="checkbox" checked={withRetakes} onChange={(e) => setWithRetakes(e.target.checked)} />
            Afficher les rattrapages
          </label>
          <span className="text-[13px] text-faint ml-auto">{rows.length} élève(s)</span>
        </div>
        <DataTable
          csvName="carnet-de-notes"
          rows={rows}
          columns={columns}
          maxHeight={640}
          onRowClick={(r) => setSelected(r.code)}
          rowClass={(r) => (r.code === selected ? "bg-raised" : "")}
        />
      </Section>
    </>
  );
}
