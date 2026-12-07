"use client";
// One version of a generated quiz laid out like the LaTeX documents
// (api/generator/latex.py): student version, answer key or worked solutions.
import Markup from "./Markup";
import type { Quiz, VersionQuestion } from "./types";

export type DocKind = "sujet" | "corrige" | "solutions";

function points(p: number | null | undefined): string {
  if (p === null || p === undefined) return "";
  return `${String(p).replace(".", ",")} point${p >= 2 ? "s" : ""}`;
}

export default function QuizDocument({
  quiz,
  title,
  questions,
  kind,
}: {
  quiz: Quiz;
  title: string;
  questions: VersionQuestion[];
  kind: DocKind;
}) {
  const subtitle = kind === "sujet" ? quiz.subtitle : kind === "corrige" ? "Corrigé" : "Solutions détaillées";
  return (
    <article className="quiz-doc bg-white text-[15px] leading-relaxed">
      <header className="text-center mb-4">
        <h1 className="text-[20px] font-semibold">{title || quiz.title || "Évaluation"}</h1>
        {subtitle && <p className="text-[16px]">{subtitle}</p>}
      </header>
      {kind === "sujet" && (
        <>
          <p className="mb-3">Nom : ………………………… Prénom : ………………………… Classe : …………</p>
          {quiz.instructions && <Markup text={quiz.instructions} className="mb-3" />}
        </>
      )}
      {questions.map((q, i) => {
        const labelled = q.parts.some((p) => p.label);
        const plain = q.parts.length === 1 && !labelled;
        return (
          <section key={i} className="mt-5 break-inside-avoid">
            <div className="flex justify-between font-semibold">
              <span>{q.title || `Exercice ${q.number}`}</span>
              {q.points !== null && <span className="font-normal">({points(q.points)})</span>}
            </div>
            {q.intro && <Markup text={q.intro} className="mt-1" />}
            <ol className={`mt-1 ${plain ? "list-none" : labelled ? "list-none pl-6" : "list-decimal pl-6"}`}>
              {q.parts.map((p, j) => (
                <li key={j} className="mt-1">
                  <div className="flex gap-2">
                    {labelled && <span className="shrink-0">{p.label})</span>}
                    <div className="flex-1">
                      <Markup text={p.text} />
                      {kind === "solutions" && p.steps.length > 0 && (
                        <ul className="mt-1 pl-4 list-[circle] text-[14px]">
                          {p.steps.map((s, k) => (
                            <li key={k}>
                              <Markup text={s} />
                            </li>
                          ))}
                        </ul>
                      )}
                      {kind !== "sujet" && (
                        <div className="mt-1 flex gap-1">
                          <em className="shrink-0">Réponse :</em>
                          <Markup text={p.answer || "À rédiger."} />
                        </div>
                      )}
                    </div>
                    {kind === "sujet" && q.parts.length > 1 && p.points !== null && (
                      <span className="text-[13px] shrink-0">({points(p.points)})</span>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          </section>
        );
      })}
    </article>
  );
}
