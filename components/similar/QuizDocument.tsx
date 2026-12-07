"use client";
// One version of a generated quiz laid out like the LaTeX documents
// (api/generator/latex.py): the student version and the answer key on the
// class quiz sheet (boxes a, b, c, d), the worked solutions as a list.
import Markup from "./Markup";
import type { Quiz, VersionQuestion } from "./types";

export type DocKind = "sujet" | "corrige" | "solutions";

function points(p: number | null | undefined): string {
  if (p === null || p === undefined) return "";
  return `${String(p).replace(".", ",")} point${p >= 2 ? "s" : ""}`;
}

const LETTERS = "abcdefghijklmnopqrstuvwxyz";

/** 'Quiz 4 – Dérivation' -> 'Quiz 4 : Dérivation'; 'Quiz 4' + topic 'dérivation' -> 'Quiz 4 : Dérivation'
 *  (as api/generator/latex.py: sheet_title). */
export function sheetTitle(title: string, topic = ""): string {
  const m = (title || "").match(/^\s*(.*?\d+)\s*[–—:-]\s*(.+?)\s*$/);
  if (m) return `${m[1]} : ${m[2]}`;
  const t = (title || "Quiz").trim();
  return topic && /\d\s*$/.test(t) ? `${t} : ${topic[0].toUpperCase()}${topic.slice(1)}` : t;
}

/** The most frequent topic of the questions (as api/generator/latex.py: main_topic). */
function mainTopic(questions: VersionQuestion[]): string {
  const counts = new Map<string, number>();
  for (const q of questions) if (q.topic) counts.set(q.topic, (counts.get(q.topic) ?? 0) + 1);
  let best = "";
  for (const [t, n] of counts) if (!best || n > (counts.get(best) ?? 0)) best = t;
  return best;
}

type Box = { letter: string; blocks: { label: string; text: string; answer: string }[]; intro: string };

/** Same boxes as the LaTeX class sheet (api/generator/latex.py: sheet_boxes). */
function sheetBoxes(questions: VersionQuestion[]): { head: string; boxes: Box[] } {
  if (questions.length === 1 && questions[0].parts.length > 1) {
    const q = questions[0];
    return {
      head: q.intro,
      boxes: q.parts.map((p, i) => ({ letter: p.label || LETTERS[i % 26], intro: "", blocks: [{ label: "", text: p.text, answer: p.answer }] })),
    };
  }
  return {
    head: "",
    boxes: questions.map((q, i) => ({
      letter: LETTERS[i % 26],
      intro: q.intro,
      blocks: q.parts.map((p) => ({ label: q.parts.length > 1 ? p.label : "", text: p.text, answer: p.answer })),
    })),
  };
}

/** Student version and answer key on the class quiz sheet: name line, title,
 *  instructions, then 11 cm boxes, two per row and four per page. */
function ClassSheet({ quiz, title, questions, kind }: { quiz: Quiz; title: string; questions: VersionQuestion[]; kind: DocKind }) {
  const { head, boxes } = sheetBoxes(questions);
  const pages: Box[][] = [];
  for (let i = 0; i < boxes.length; i += 4) pages.push(boxes.slice(i, i + 4));
  return (
    <article className="quiz-doc bg-white text-black text-[14px] leading-snug">
      {kind === "sujet" && (
        <div className="flex justify-between mb-7">
          <span>Nom : <span className="inline-block w-[2.8cm] border-b border-black" /></span>
          <span>Prénom : <span className="inline-block w-[2.8cm] border-b border-black" /></span>
          <span>Numéro : <span className="inline-block w-[1.4cm] border-b border-black" /></span>
          <span>Classe : <span className="inline-block w-[1.4cm] border-b border-black" /></span>
        </div>
      )}
      <div className="flex justify-between mb-6">
        <span className="text-[17px] font-bold underline">{sheetTitle(title || quiz.title, mainTopic(questions))}</span>
        {kind === "corrige" && <em>Corrigé</em>}
      </div>
      {quiz.instructions && <Markup text={quiz.instructions} className="mb-1" />}
      {head && <Markup text={head} className="mb-1" />}
      <hr className="border-black mb-4 mt-2" />
      {pages.map((page, k) => (
        <div key={k} className={k < pages.length - 1 ? "break-after-page" : ""}>
          <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] border-t border-l border-black mr-[2px]">
            {[...page, ...(page.length % 2 ? [null] : [])].map((b, j) => (
              <div key={j} className="border-r border-b border-black h-[11cm] p-[0.4cm] overflow-hidden">
                {b && (
                  <>
                    <div className="flex gap-1">
                      <span className="shrink-0">{b.letter}.</span>
                      <div className="flex-1 space-y-1">
                        {b.intro && <Markup text={b.intro} />}
                        {b.blocks.map((x, i) => (
                          <div key={i}>
                            <div className="flex gap-1">
                              {x.label && <span className="shrink-0">{x.label})</span>}
                              <Markup text={x.text} />
                            </div>
                            {kind === "corrige" && (
                              <div className="flex gap-1">
                                <em className="shrink-0">Réponse :</em>
                                <Markup text={x.answer || "À rédiger."} />
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
          {k < pages.length - 1 && <div className="h-8 no-print" />}
        </div>
      ))}
    </article>
  );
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
  if (kind !== "solutions") return <ClassSheet quiz={quiz} title={title} questions={questions} kind={kind} />;
  const subtitle = "Solutions détaillées";
  return (
    <article className="quiz-doc bg-white text-black text-[15px] leading-relaxed">
      <header className="text-center mb-4">
        <h1 className="text-[20px] font-semibold">{title || quiz.title || "Évaluation"}</h1>
        {subtitle && <p className="text-[16px]">{subtitle}</p>}
      </header>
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
                      {p.steps.length > 0 && (
                        <ul className="mt-1 pl-4 list-[circle] text-[14px]">
                          {p.steps.map((s, k) => (
                            <li key={k}>
                              <Markup text={s} />
                            </li>
                          ))}
                        </ul>
                      )}
                      <div className="mt-1 flex gap-1">
                        <em className="shrink-0">Réponse :</em>
                        <Markup text={p.answer || "À rédiger."} />
                      </div>
                    </div>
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
