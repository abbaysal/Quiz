"use client";
// What Claude reads from the class manual to write the templates:
// the exercises of the questions' sub-topics (default), sub-topics or
// exercises chosen here, a whole chapter, or nothing. Mirrors
// api/generator/manual.py: resolve_source.
import { useMemo, useState } from "react";
import { Button } from "@/components/ui";
import { ExerciseCard } from "@/components/manual/ExerciseImage";
import { exercisesOf, useManual } from "@/components/manual/data";
import type { ManualChapter, Quiz } from "./types";

const input = "border border-line rounded px-2 py-1 bg-surface text-[14px]";

export default function ManualSource({ quiz, chapters, onChange }: { quiz: Quiz; chapters: ManualChapter[]; onChange: (q: Quiz) => void }) {
  const { data: m } = useManual();
  const [picking, setPicking] = useState(false);
  const chosenChapter = quiz.manual_chapters?.[0] ?? -1;
  const none = chosenChapter === 0;
  const fromQuestions = useMemo(
    () => [...new Set(quiz.questions.map((q) => q.subtopic).filter((s): s is string => !!s))]
      .filter((s) => chosenChapter <= 0 || Number(s.split(".")[0]) === chosenChapter),
    [quiz.questions, chosenChapter],
  );
  const chosenSections = quiz.manual_sections ?? [];
  const chosenExercises = quiz.manual_exercises ?? [];
  // Sub-topics shown as chosen; their exercises are sent unless exercises are picked one by one.
  const basis = chosenSections.length ? chosenSections : fromQuestions;
  const sections = chosenExercises.length ? [] : basis;

  // Chapters whose sub-topics are offered: the chosen one, else those of the questions.
  const shown = useMemo(() => {
    if (chosenChapter > 0) return [chosenChapter];
    const nums = new Set<number>();
    quiz.questions.forEach((q) => {
      if (q.subtopic) nums.add(Number(q.subtopic.split(".")[0]));
      const c = chapters.find((c) => c.topic === (q.topic ?? "").toLowerCase());
      if (c) nums.add(c.number);
    });
    chosenSections.forEach((s) => nums.add(Number(s.split(".")[0])));
    return [...nums].sort((a, b) => a - b);
  }, [chosenChapter, quiz.questions, chapters, chosenSections]);

  const set = (patch: Partial<Quiz>) => onChange({ ...quiz, ...patch });
  const toggleSection = (id: string) => {
    const next = basis.includes(id) ? basis.filter((s) => s !== id) : [...basis, id];
    set({ manual_sections: next.length ? next : undefined });
  };
  const toggleExercise = (id: string) => {
    const next = chosenExercises.includes(id) ? chosenExercises.filter((x) => x !== id) : [...chosenExercises, id];
    set({ manual_exercises: next.length ? next : undefined });
  };

  // What will be sent (summary line).
  const max = m?.max_exercises ?? 16;
  const pool = m ? [...new Map([...chosenExercises.map((id) => m.exercises.find((e) => e.id === id)), ...sections.flatMap((s) => exercisesOf(m, s))]
    .filter((e) => !!e).map((e) => [e!.id, e!])).values()] : [];
  let summary: string;
  if (none) summary = "Le manuel n'est pas utilisé.";
  else if (pool.length) {
    const what = chosenExercises.length ? "exercice(s) choisi(s)" : chosenSections.length ? "exercice(s) des sous-thèmes choisis" : "exercice(s) des sous-thèmes des questions";
    summary = `Joints à la demande : ${Math.min(pool.length, max)} ${what}${pool.length > max ? ` (${max} sur ${pool.length}, répartis sur tout le sous-thème)` : ""} (et le rappel de cours du sous-thème quand il y en a un).`;
  } else if (chosenChapter > 0) summary = `Joint à la demande : le chapitre ${chosenChapter} en entier.`;
  else summary = "Joint à la demande : le chapitre du thème des questions en entier (aucun sous-thème reconnu).";

  // Exercises offered in the picker: those of the sub-topics (and the ones already picked), else the whole chapter(s).
  const candidates = m ? (() => {
    const base = basis.length ? basis.flatMap((s) => exercisesOf(m, s)) : shown.flatMap((n) => m.exercises.filter((e) => e.chapter === n));
    const picked = chosenExercises.map((id) => m.exercises.find((e) => e.id === id)).filter((e) => !!e);
    return [...new Map([...base, ...picked].map((e) => [e!.id, e!])).values()]
      .sort((a, b) => a.chapter - b.chapter || a.number - b.number);
  })() : [];
  const chip = (active: boolean) =>
    `px-2 py-0.5 rounded-full border text-[12.5px] ${active ? "bg-accent text-on-accent border-accent" : "border-line bg-surface hover:border-faint"}`;

  return (
    <div className="mb-4 rounded-lg border border-line bg-raised px-4 py-3 text-[14px] space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <span className="font-medium">Source : manuel de la classe</span>
        <select className={input} value={chosenChapter}
          onChange={(e) => {
            const n = Number(e.target.value);
            set({ manual_chapters: n < 0 ? undefined : [n], manual_sections: undefined, manual_exercises: undefined });
          }}>
          <option value={-1}>Selon les questions (sous-thème, sinon thème)</option>
          {chapters.map((c) => (
            <option key={c.number} value={c.number} disabled={!c.available}>Chapitre {c.number} — {c.title}</option>
          ))}
          <option value={0}>Ne pas utiliser le manuel</option>
        </select>
        <a href="/manual" target="_blank" className="text-[13px] text-accent hover:underline">Ouvrir le manuel ↗</a>
      </div>
      {!none && shown.length > 0 && (
        <div className="space-y-2">
          <div className="text-[13px] text-muted">
            Sous-thèmes {chosenSections.length ? "choisis" : fromQuestions.length ? "(ceux des questions sont cochés ; cliquez pour changer)" : "(cliquez pour n'envoyer que leurs exercices)"} :
          </div>
          {chapters.filter((c) => shown.includes(c.number)).map((c) => (
            <div key={c.number} className="flex flex-wrap items-center gap-1.5">
              <span className="text-[12.5px] text-faint w-24 shrink-0">Chapitre {c.number}</span>
              {c.sections.flatMap((s) => [s, ...s.subsections]).filter((h) => h.n > 0).map((h) => (
                <button key={h.id} className={chip(basis.includes(h.id))} onClick={() => toggleSection(h.id)}
                  title={`${h.n} exercice(s)`} aria-pressed={basis.includes(h.id)}>
                  <span className="num">{h.id}</span> {h.title} <span className="opacity-70 num">· {h.n}</span>
                </button>
              ))}
            </div>
          ))}
          {chosenSections.length > 0 && (
            <button className="text-[12.5px] text-accent hover:underline" onClick={() => set({ manual_sections: undefined })}>
              Revenir aux sous-thèmes des questions
            </button>
          )}
        </div>
      )}
      {!none && (
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-[12.5px] text-muted">{summary}</span>
          {m && candidates.length > 0 && (
            <Button variant="secondary" onClick={() => setPicking((p) => !p)}>
              {picking ? "Fermer" : chosenExercises.length ? `Exercices choisis (${chosenExercises.length})` : "Choisir les exercices…"}
            </Button>
          )}
          {chosenExercises.length > 0 && (
            <button className="text-[12.5px] text-accent hover:underline" onClick={() => set({ manual_exercises: undefined })}>Tout désélectionner</button>
          )}
        </div>
      )}
      {picking && m && !none && (
        <div>
          <p className="text-[12.5px] text-muted mb-2">
            Cochez les exercices à joindre (au plus {max}) : seuls les exercices cochés seront envoyés, à la place de tout le sous-thème.
          </p>
          <div className="grid md:grid-cols-2 gap-3 max-h-[70vh] overflow-y-auto pr-1">
            {candidates.map((e) => (
              <ExerciseCard key={e.id} e={e} scale={0.42} selected={chosenExercises.includes(e.id)} onToggle={() => toggleExercise(e.id)} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
