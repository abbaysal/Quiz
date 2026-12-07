"use client";
// "Quiz et thèmes": the quizzes in order, and the topic of each one. Quiz
// titles carry no topic ("Quiz 1", "Quiz 2"…): the teacher marks it here,
// from the chapters of the class manual (or a topic of her own). The topic
// feeds the statistics by topic and the manual chapter used to write a
// rattrapage.
import { Fragment, useState } from "react";
import { useSelection } from "@/components/Selection";
import { Button, EmptyState, ErrorBox, Loading, Notice, PageHeader, Section, Tag, useApi } from "@/components/ui";
import { getJSON, postJSON } from "@/lib/api";
import { dateFr } from "@/lib/format";

type Question = { position: number; label: string; max_points: number; topic: string | null };
type QuizRow = {
  title: string;
  kind: "original" | "rattrapage";
  date: string;
  classes: string[];
  has_scores: boolean;
  questions: Question[];
  topic: string | null;
  mixed: boolean;
};
type Chapter = { number: number; title: string; topic: string };
type Data = { quizzes: QuizRow[]; chapters: Chapter[]; topics: string[] };

const OTHER = "__other__";

/** A chapter of the manual, another known topic, or a free text. */
function TopicPicker({ value, chapters, others, onSave, compact = false }: {
  value: string | null;
  chapters: Chapter[];
  others: string[];
  onSave: (topic: string | null) => Promise<void>;
  compact?: boolean;
}) {
  const known = new Set([...chapters.map((c) => c.topic), ...others]);
  const [custom, setCustom] = useState<string | null>(value && !known.has(value) ? value : null);
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const save = async (t: string | null) => {
    setState("saving");
    try {
      await onSave(t);
      setState("saved");
      setTimeout(() => setState((s) => (s === "saved" ? "idle" : s)), 1500);
    } catch {
      setState("error");
    }
  };
  const selectValue = custom !== null ? OTHER : value ?? "";
  return (
    <div className="flex items-center gap-2">
      <select
        className={`border rounded-lg px-2 py-1.5 text-[13.5px] ${compact ? "w-56" : "w-72"}`}
        value={selectValue}
        onChange={(e) => {
          const v = e.target.value;
          if (v === OTHER) {
            setCustom(value ?? "");
            return;
          }
          setCustom(null);
          save(v || null);
        }}
      >
        <option value="">— Thème à indiquer —</option>
        <optgroup label="Chapitres du manuel">
          {chapters.map((c) => (
            <option key={c.number} value={c.topic}>
              {c.number}. {c.title}
            </option>
          ))}
        </optgroup>
        {others.filter((t) => !chapters.some((c) => c.topic === t)).length > 0 && (
          <optgroup label="Autres thèmes déjà utilisés">
            {others.filter((t) => !chapters.some((c) => c.topic === t)).map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </optgroup>
        )}
        <option value={OTHER}>Autre…</option>
      </select>
      {custom !== null && (
        <input
          autoFocus
          className="border rounded-lg px-2 py-1.5 text-[13.5px] w-44"
          placeholder="Thème"
          value={custom}
          onChange={(e) => setCustom(e.target.value)}
          onBlur={() => custom.trim() !== (value ?? "") && save(custom.trim() || null)}
          onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
        />
      )}
      <span className="text-[12px] w-20" aria-live="polite">
        {state === "saving" && <span className="text-muted">Enregistrement…</span>}
        {state === "saved" && <span className="text-good">Enregistré</span>}
        {state === "error" && <span className="text-bad">Erreur</span>}
      </span>
    </div>
  );
}

export default function QuizzesPage() {
  const { reloadMeta } = useSelection();
  const { data, error, loading, reload } = useApi(() => getJSON<Data>("quizzes/topics"), []);
  const [open, setOpen] = useState<Record<string, boolean>>({});

  if (loading && !data) return <><PageHeader title="Quiz et thèmes" printable={false} /><Loading /></>;
  if (error) return <><PageHeader title="Quiz et thèmes" printable={false} /><ErrorBox message={error} /></>;
  if (!data || data.quizzes.length === 0) return <><PageHeader title="Quiz et thèmes" printable={false} /><EmptyState /></>;

  const setTopic = async (title: string, topic: string | null, position?: number) => {
    await postJSON("quizzes/topic", { title, topic, position: position ?? null }, "PUT");
    await reloadMeta();
    reload();
  };
  const missing = data.quizzes.filter((q) => !q.topic).length;

  return (
    <>
      <PageHeader
        title="Quiz et thèmes"
        printable={false}
        subtitle="Les quiz dans l'ordre. Indiquez le thème de chaque quiz, de préférence un chapitre du manuel : il sert aux statistiques par thème et au choix des pages du manuel pour créer un rattrapage."
      />
      {missing > 0 && <Notice tone="warn">{missing} quiz sans thème : leurs questions sont comptées « (sans thème) » dans les statistiques.</Notice>}
      <Section title={`${data.quizzes.length} quiz`} note="Le thème choisi s'applique à toutes les questions du quiz, dans toutes les classes. « Détail » : un thème par question, quand un quiz reprend aussi un chapitre précédent.">
        <div className="overflow-x-auto">
          <table className="w-full text-[14px] border-collapse">
            <thead>
              <tr className="border-b border-line text-left text-muted text-[13px]">
                <th className="py-2 px-2 font-medium">Quiz</th>
                <th className="py-2 px-2 font-medium">Date</th>
                <th className="py-2 px-2 font-medium">Classes</th>
                <th className="py-2 px-2 font-medium text-right">Questions</th>
                <th className="py-2 px-2 font-medium">Thème</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.quizzes.map((q) => (
                <Fragment key={q.title}>
                  <tr className="border-b border-line/70 hover:bg-raised">
                    <td className="py-2 px-2 font-medium whitespace-nowrap">
                      {q.title} {q.kind === "rattrapage" && <Tag>rattrapage</Tag>}
                      {!q.has_scores && <Tag tone="warn">prévu</Tag>}
                    </td>
                    <td className="py-2 px-2 num whitespace-nowrap">{dateFr(q.date)}</td>
                    <td className="py-2 px-2 text-muted">{q.classes.join(", ")}</td>
                    <td className="py-2 px-2 num text-right">{q.questions.length}</td>
                    <td className="py-2 px-2">
                      <TopicPicker key={`${q.title}|${q.topic}`} value={q.topic} chapters={data.chapters} others={data.topics}
                        onSave={(t) => setTopic(q.title, t)} />
                      {q.mixed && (
                        <div className="text-[12px] text-muted mt-1">
                          Aussi : {[...new Set(q.questions.filter((x) => x.topic !== q.topic).map((x) => x.topic ?? "sans thème"))].join(", ")}
                          {" "}(voir le détail)
                        </div>
                      )}
                    </td>
                    <td className="py-2 px-2 text-right">
                      {q.questions.length > 1 && (
                        <Button variant="quiet" onClick={() => setOpen((o) => ({ ...o, [q.title]: !o[q.title] }))}>
                          {open[q.title] ? "Masquer" : "Détail"}
                        </Button>
                      )}
                    </td>
                  </tr>
                  {open[q.title] && q.questions.map((x) => (
                    <tr key={`${q.title}|${x.position}`} className="border-b border-line/50 bg-raised/60">
                      <td className="py-1.5 px-2 pl-8 text-muted" colSpan={3}>{x.label}</td>
                      <td className="py-1.5 px-2 num text-right text-muted">{String(x.max_points).replace(".", ",")} pt</td>
                      <td className="py-1.5 px-2" colSpan={2}>
                        <TopicPicker compact key={`${q.title}|${x.position}|${x.topic}`} value={x.topic} chapters={data.chapters}
                          others={data.topics} onSave={(t) => setTopic(q.title, t, x.position)} />
                      </td>
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
