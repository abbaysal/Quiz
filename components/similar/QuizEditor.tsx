"use client";
// Step 2: the teacher checks and corrects the statement read by the AI.
import { Button } from "@/components/ui";
import Markup from "./Markup";
import type { Quiz, QuizQuestion } from "./types";

const input = "border border-line rounded px-2 py-1 bg-surface text-[14px]";
const area = "w-full border border-line rounded px-2 py-1 text-[13px] font-mono bg-surface";

function toNumber(v: string): number | null {
  const n = Number(v.replace(",", "."));
  return v.trim() === "" || Number.isNaN(n) ? null : n;
}

export default function QuizEditor({ quiz, onChange }: { quiz: Quiz; onChange: (q: Quiz) => void }) {
  const setQ = (i: number, q: QuizQuestion) => onChange({ ...quiz, questions: quiz.questions.map((x, k) => (k === i ? q : x)) });
  return (
    <div className="space-y-4">
      <div className="grid md:grid-cols-3 gap-3">
        <label className="text-[13px] text-muted flex flex-col gap-1">
          Titre
          <input className={input} value={quiz.title} onChange={(e) => onChange({ ...quiz, title: e.target.value })} />
        </label>
        <label className="text-[13px] text-muted flex flex-col gap-1">
          Sous-titre (classe, durée…)
          <input className={input} value={quiz.subtitle} onChange={(e) => onChange({ ...quiz, subtitle: e.target.value })} />
        </label>
        <label className="text-[13px] text-muted flex flex-col gap-1">
          Consignes
          <input className={input} value={quiz.instructions} onChange={(e) => onChange({ ...quiz, instructions: e.target.value })} />
        </label>
      </div>
      {quiz.questions.map((q, i) => (
        <div key={i} className="border border-line rounded p-3">
          <div className="flex flex-wrap gap-2 items-center mb-2">
            <input className={`${input} w-16`} value={q.number} title="Numéro" onChange={(e) => setQ(i, { ...q, number: e.target.value })} />
            <input className={`${input} w-40`} value={q.title} placeholder="Titre" onChange={(e) => setQ(i, { ...q, title: e.target.value })} />
            <label className="text-[13px] text-muted flex items-center gap-1">
              Points
              <input className={`${input} w-16 num`} value={q.points ?? ""} onChange={(e) => setQ(i, { ...q, points: toNumber(e.target.value) })} />
            </label>
            <label className="text-[13px] text-muted flex items-center gap-1">
              Thème
              <input className={`${input} w-40`} value={q.topic ?? ""} onChange={(e) => setQ(i, { ...q, topic: e.target.value || null })} />
            </label>
            <Button variant="quiet" className="ml-auto" onClick={() => onChange({ ...quiz, questions: quiz.questions.filter((_, k) => k !== i) })}>
              Supprimer la question
            </Button>
          </div>
          <div className="grid md:grid-cols-2 gap-3">
            <div className="space-y-2">
              <textarea className={area} rows={2} placeholder="Texte commun (introduction)" value={q.intro}
                onChange={(e) => setQ(i, { ...q, intro: e.target.value })} />
              {q.parts.map((p, j) => (
                <div key={j} className="flex gap-2">
                  <input className={`${input} w-12`} value={p.label} title="Repère (a, b…)"
                    onChange={(e) => setQ(i, { ...q, parts: q.parts.map((x, k) => (k === j ? { ...x, label: e.target.value } : x)) })} />
                  <textarea className={area} rows={2} value={p.text}
                    onChange={(e) => setQ(i, { ...q, parts: q.parts.map((x, k) => (k === j ? { ...x, text: e.target.value } : x)) })} />
                  <input className={`${input} w-14 num`} value={p.points ?? ""} title="Points"
                    onChange={(e) => setQ(i, { ...q, parts: q.parts.map((x, k) => (k === j ? { ...x, points: toNumber(e.target.value) } : x)) })} />
                </div>
              ))}
              <div className="flex gap-3">
                <Button variant="quiet" className="px-0" onClick={() => setQ(i, { ...q, parts: [...q.parts, { label: "", text: "", points: null }] })}>
                  + Sous-question
                </Button>
                {q.parts.length > 1 && (
                  <Button variant="quiet" className="px-0" onClick={() => setQ(i, { ...q, parts: q.parts.slice(0, -1) })}>
                    − Dernière sous-question
                  </Button>
                )}
              </div>
            </div>
            <div className="text-[14px] bg-paper rounded p-3">
              <div className="text-[12px] text-muted mb-1">Aperçu</div>
              {q.intro && <Markup text={q.intro} />}
              {q.parts.map((p, j) => (
                <div key={j} className="flex gap-2 mt-1">
                  {p.label && <span>{p.label})</span>}
                  <Markup text={p.text} />
                </div>
              ))}
            </div>
          </div>
        </div>
      ))}
      <Button variant="secondary" onClick={() => onChange({
        ...quiz,
        questions: [...quiz.questions, { number: String(quiz.questions.length + 1), title: "", points: null, topic: null, intro: "", parts: [{ label: "", text: "", points: null }] }],
      })}>
        + Ajouter une question
      </Button>
    </div>
  );
}
