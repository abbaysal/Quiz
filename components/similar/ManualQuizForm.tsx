"use client";
// "Depuis le manuel": choose sub-topics (or exercises) of the class manual
// and the number of questions; Claude writes a new quiz in their style,
// which then goes through the usual review / templates / SymPy steps.
import { useState } from "react";
import { Button } from "@/components/ui";
import { ExerciseCard } from "@/components/manual/ExerciseImage";
import { exercisesOf, useManual } from "@/components/manual/data";

const input = "border border-line rounded px-2 py-1 bg-surface text-[14px]";

export type ManualQuizRequest = { sections: string[]; exercises: string[]; n_questions: number; wishes: string };

export default function ManualQuizForm({ initialSection, busy, disabled, onSubmit }: {
  initialSection?: string | null;
  busy: boolean;
  disabled?: boolean;
  onSubmit: (r: ManualQuizRequest) => void;
}) {
  const { data: m, error } = useManual();
  const [chapter, setChapter] = useState(() => Number((initialSection ?? "1").split(".")[0]) || 1);
  const [sections, setSections] = useState<string[]>(initialSection && initialSection.includes(".") ? [initialSection] : []);
  const [exercises, setExercises] = useState<string[]>([]);
  const [picking, setPicking] = useState(false);
  const [n, setN] = useState(4);
  const [wishes, setWishes] = useState("");

  if (error) return <p className="text-bad text-[14px]">{error}</p>;
  if (!m) return <p className="text-muted text-[14px]">Chargement du manuel…</p>;

  const c = m.chapters.find((x) => x.number === chapter);
  const toggle = (id: string) => setSections((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const pool = [...new Map(sections.flatMap((s) => exercisesOf(m, s)).map((e) => [e.id, e])).values()]
    .sort((a, b) => a.chapter - b.chapter || a.number - b.number);
  const sent = exercises.length || Math.min(pool.length, m.max_exercises);
  const chip = (active: boolean) =>
    `px-2 py-0.5 rounded-full border text-[12.5px] ${active ? "bg-accent text-on-accent border-accent" : "border-line bg-surface hover:border-faint"}`;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 text-[14px]">
        <label className="flex items-center gap-2">
          Chapitre
          <select className={input} value={chapter} onChange={(e) => setChapter(Number(e.target.value))}>
            {m.chapters.map((x) => <option key={x.number} value={x.number}>{x.number} — {x.title}</option>)}
          </select>
        </label>
        <a href={`/manual?s=c${chapter}`} target="_blank" className="text-[13px] text-accent hover:underline">Voir le chapitre ↗</a>
      </div>
      {c && (
        <div>
          <div className="text-[13px] text-muted mb-2">Sous-thèmes à travailler (un ou plusieurs, de n&apos;importe quel chapitre) :</div>
          <div className="flex flex-wrap gap-1.5">
            {c.sections.flatMap((s) => [s, ...s.subsections]).map((h) => {
              const count = exercisesOf(m, h.id).length;
              return count > 0 ? (
                <button key={h.id} className={chip(sections.includes(h.id))} onClick={() => toggle(h.id)} aria-pressed={sections.includes(h.id)}>
                  <span className="num">{h.id}</span> {h.title} <span className="opacity-70 num">· {count}</span>
                </button>
              ) : null;
            })}
          </div>
          {sections.some((s) => Number(s.split(".")[0]) !== chapter) && (
            <p className="text-[12.5px] text-muted mt-2">
              Aussi choisis : {sections.filter((s) => Number(s.split(".")[0]) !== chapter).join(", ")}
              <button className="ml-2 text-accent hover:underline" onClick={() => setSections((s) => s.filter((x) => Number(x.split(".")[0]) === chapter))}>retirer</button>
            </p>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-end gap-4">
        <label className="text-[13px] text-muted flex flex-col gap-1">
          Nombre de questions
          <input type="number" min={1} max={10} className={`${input} w-20 num`} value={n}
            onChange={(e) => setN(Math.max(1, Math.min(10, Number(e.target.value) || 1)))} />
        </label>
        <label className="text-[13px] text-muted flex flex-col gap-1 flex-1 min-w-[260px]">
          Souhaits (facultatif)
          <input className={input} maxLength={400} value={wishes} onChange={(e) => setWishes(e.target.value)}
            placeholder="ex. : niveau facile, une question par sous-thème, barème sur 10" />
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={busy || disabled || (sections.length === 0 && exercises.length === 0)}
          onClick={() => onSubmit({ sections: exercises.length ? [] : sections, exercises, n_questions: n, wishes })}>
          {busy ? "Écriture du quiz… (jusqu'à 1 min)" : "Écrire le quiz (IA)"}
        </Button>
        {pool.length > 0 && (
          <Button variant="secondary" onClick={() => setPicking((p) => !p)}>
            {picking ? "Fermer" : exercises.length ? `Exercices choisis (${exercises.length})` : "Choisir les exercices modèles…"}
          </Button>
        )}
        <span className="text-[12.5px] text-muted">
          {sections.length === 0 && exercises.length === 0
            ? "Choisissez au moins un sous-thème."
            : `L'IA lit ${sent} exercice(s) du manuel et écrit ${n} question(s) nouvelles dans le même style (sans les recopier).`}
        </span>
      </div>
      {picking && (
        <div>
          <p className="text-[12.5px] text-muted mb-2">Cochez les exercices modèles (au plus {m.max_exercises}) : seuls ceux-là seront lus.</p>
          <div className="grid md:grid-cols-2 gap-3 max-h-[70vh] overflow-y-auto pr-1">
            {pool.map((e) => (
              <ExerciseCard key={e.id} e={e} scale={0.42} selected={exercises.includes(e.id)}
                onToggle={() => setExercises((x) => (x.includes(e.id) ? x.filter((y) => y !== e.id) : x.length >= m.max_exercises ? x : [...x, e.id]))} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
