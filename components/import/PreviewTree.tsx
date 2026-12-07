"use client";
// What will be saved, as a tree: class -> quiz -> questions -> students.
// Cells with a problem are highlighted (red: error, amber: warning) and
// carry the message as a tooltip.
import { num } from "@/lib/format";
import { cellKey, type Block, type Issue, type Validation } from "./types";

type Tone = (i?: Issue) => string;

/** Gradebook layout: one table per class, students x quizzes (one mark each). */
function GradebookPreview({ blocks, byCell, tone }: { blocks: Block[]; byCell: Map<string, Issue>; tone: Tone }) {
  const classes = [...new Set(blocks.map((b) => b.class_name))];
  return (
    <div className="space-y-3">
      {classes.map((c) => {
        const quizzes = blocks.filter((b) => b.class_name === c);
        // Every student of the class who has at least one mark, in file order.
        const students = new Map<string, Block["students"][number]>();
        for (const b of quizzes) for (const s of b.students) if (!students.has(`${s.sheet}|${s.row}`)) students.set(`${s.sheet}|${s.row}`, s);
        const rows = [...students.values()].sort((a, b) => a.sheet.localeCompare(b.sheet) || a.row - b.row);
        const mark = (b: Block, sheet: string, row: number) => b.students.find((s) => s.sheet === sheet && s.row === row)?.scores[0] ?? null;
        return (
          <details key={c} open={classes.length <= 3} className="border border-line rounded">
            <summary className="cursor-pointer px-4 py-2 text-[14px]">
              <b>Classe {c}</b>
              <span className="text-faint"> · {quizzes.length} quiz · {rows.length} élèves</span>
            </summary>
            <div className="overflow-auto max-h-[420px] px-2 pb-2">
              <table className="text-[13px] border-collapse w-full">
                <thead className="sticky top-0 bg-surface">
                  <tr className="border-b border-line text-muted">
                    <th className="text-left py-1.5 px-2 font-medium">Élève</th>
                    <th className="text-right py-1.5 px-2 font-medium text-faint">Ligne</th>
                    {quizzes.map((b) => (
                      <th key={b.quiz.title} className="text-right py-1.5 px-2 font-medium" title={b.questions[0]?.topic ?? "thème non précisé"}>
                        {b.quiz.title}
                        <div className="text-[11px] text-faint font-normal num">
                          /{num(b.questions[0]?.max_points ?? null, 0)} · {b.quiz.date ?? "date ?"}
                          {b.quiz.kind === "rattrapage" ? ` · ratt. de ${b.quiz.original_title ?? "?"}` : ""}
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((s) => {
                    const rowIssue = byCell.get(cellKey(s.sheet, s.row, null));
                    return (
                      <tr key={`${s.sheet}-${s.row}`} className={`border-b border-line/60 ${tone(rowIssue)}`} title={rowIssue?.message}>
                        <td className="py-1 px-2">{[s.code, s.name].filter(Boolean).join(" · ")}</td>
                        <td className="py-1 px-2 text-right text-faint num">{s.row}</td>
                        {quizzes.map((b) => {
                          const v = mark(b, s.sheet, s.row);
                          const issue = byCell.get(cellKey(s.sheet, s.row, b.quiz.title));
                          return (
                            <td key={b.quiz.title} className={`py-1 px-2 text-right num ${tone(issue)}`} title={issue?.message ?? (v === null ? "absent" : undefined)}>
                              {v === null ? <span className="text-faint">abs.</span> : num(v, v % 1 ? 1 : 0)}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </details>
        );
      })}
    </div>
  );
}

export default function PreviewTree({ validation, perQuiz = false }: { validation: Validation; perQuiz?: boolean }) {
  const byCell = new Map<string, Issue>();
  for (const issue of validation.issues) {
    if (issue.row === null) continue;
    const key = cellKey(issue.sheet, issue.row, issue.column);
    // Keep the most serious issue of a cell.
    if (!byCell.has(key) || issue.level === "error") byCell.set(key, issue);
  }
  const tone = (i?: Issue) => (!i ? "" : i.level === "error" ? "bg-bad-soft text-bad font-medium" : i.level === "warning" ? "bg-warn-soft" : "");

  if (validation.blocks.length === 0) return <p className="text-sm text-faint">Rien à enregistrer pour l&apos;instant.</p>;
  if (perQuiz) return <GradebookPreview blocks={validation.blocks} byCell={byCell} tone={tone} />;

  return (
    <div className="space-y-3">
      {validation.blocks.map((b) => (
        <details key={`${b.class_name}|${b.quiz.title}`} open={validation.blocks.length <= 3} className="border border-line rounded">
          <summary className="cursor-pointer px-4 py-2 text-[14px]">
            <b>Classe {b.class_name}</b>
            <span className="text-muted"> — {b.quiz.title} ({b.quiz.kind === "rattrapage" ? "rattrapage" : "quiz"}, {b.quiz.date ?? "date ?"})</span>
            <span className="text-faint"> · {b.questions.length} questions · {b.students.length} élèves</span>
            {b.quiz.kind === "rattrapage" && (
              <span className="text-faint"> · relié à : {b.quiz.original_title ?? "aucun quiz"}</span>
            )}
          </summary>
          <div className="overflow-auto max-h-[420px] px-2 pb-2">
            <table className="text-[13px] border-collapse w-full">
              <thead className="sticky top-0 bg-surface">
                <tr className="border-b border-line text-muted">
                  <th className="text-left py-1.5 px-2 font-medium">Élève</th>
                  <th className="text-right py-1.5 px-2 font-medium text-faint">Ligne</th>
                  {b.questions.map((q) => (
                    <th key={q.label} className="text-right py-1.5 px-2 font-medium" title={q.topic ?? "thème non précisé"}>
                      {q.label}
                      <div className="text-[11px] text-faint font-normal num">/{num(q.max_points, 0)}{q.topic ? ` · ${q.topic}` : ""}</div>
                    </th>
                  ))}
                  <th className="text-right py-1.5 px-2 font-medium">Total</th>
                </tr>
              </thead>
              <tbody>
                {b.students.map((s) => {
                  const totalIssue = byCell.get(cellKey(s.sheet, s.row, "Total"));
                  const rowIssue = byCell.get(cellKey(s.sheet, s.row, null));
                  return (
                    <tr key={`${s.sheet}-${s.row}`} className={`border-b border-line/60 ${tone(rowIssue)}`} title={rowIssue?.message}>
                      <td className="py-1 px-2">{[s.code, s.name].filter(Boolean).join(" · ")}</td>
                      <td className="py-1 px-2 text-right text-faint num">{s.row}</td>
                      {s.scores.map((v, j) => {
                        const issue = byCell.get(cellKey(s.sheet, s.row, b.questions[j].label));
                        return (
                          <td key={j} className={`py-1 px-2 text-right num ${tone(issue)}`} title={issue?.message}>
                            {v === null ? "?" : num(v, v % 1 ? 1 : 0)}
                          </td>
                        );
                      })}
                      <td className={`py-1 px-2 text-right num ${tone(totalIssue)}`} title={totalIssue?.message}>
                        {num(s.total, 1)}
                        {totalIssue && s.total_reported !== null && (
                          <span className="text-faint"> (écrit {num(s.total_reported, 1)})</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </details>
      ))}
    </div>
  );
}
