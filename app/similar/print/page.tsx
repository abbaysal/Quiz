"use client";
// Printable view of one generated version (opened from "Questions
// similaires"): the browser's "Save as PDF" makes the PDF. The content is
// passed through localStorage by the page that opened this one.
import { useEffect, useState } from "react";
import QuizDocument, { type DocKind } from "@/components/similar/QuizDocument";
import type { Quiz, VersionQuestion } from "@/components/similar/types";

type Payload = { quiz: Quiz; title: string; questions: VersionQuestion[]; kind: DocKind };

export default function PrintPage() {
  const [data, setData] = useState<Payload | null>(null);
  useEffect(() => {
    try {
      const raw = localStorage.getItem("similar-print");
      if (raw) setData(JSON.parse(raw));
    } catch {
      /* ignore */
    }
  }, []);
  useEffect(() => {
    if (!data) return;
    document.title = data.title;
    // Wait for the KaTeX fonts before opening the print dialog.
    const t = setTimeout(() => document.fonts.ready.then(() => window.print()), 300);
    return () => clearTimeout(t);
  }, [data]);

  if (!data) return <p className="p-8 text-muted">Rien à imprimer : ouvrez cette page depuis « Questions similaires ».</p>;
  return (
    <div className="max-w-[780px] mx-auto p-10 bg-white text-black min-h-screen print:p-0 print:max-w-none">
      {/* The class quiz sheet is laid out for A4 with 1.5 cm margins, like the LaTeX template. */}
      <style>{"@page { size: A4; margin: 1.5cm; }"}</style>
      <div className="no-print mb-6 flex gap-3 text-[13px]">
        <button className="px-3 py-1.5 rounded-lg bg-accent text-on-accent" onClick={() => window.print()}>Imprimer / PDF</button>
        <span className="text-muted self-center">Choisir « Enregistrer au format PDF » comme imprimante.</span>
      </div>
      <QuizDocument quiz={data.quiz} title={data.title} questions={data.questions} kind={data.kind} />
    </div>
  );
}
