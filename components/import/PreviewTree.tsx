"use client";
// What will be saved, as a tree: class -> quiz -> questions -> students.
// Cells with a problem are highlighted (red: error, amber: warning) and
// carry the message as a tooltip.
import { num } from "@/lib/format";
import { cellKey, type Issue, type Validation } from "./types";

export default function PreviewTree({ validation }: { validation: Validation }) {
  const byCell = new Map<string, Issue>();
  for (const issue of validation.issues) {
    if (issue.row === null) continue;
    const key = cellKey(issue.sheet, issue.row, issue.column);
    // Keep the most serious issue of a cell.
    if (!byCell.has(key) || issue.level === "error") byCell.set(key, issue);
  }
  const tone = (i?: Issue) => (!i ? "" : i.level === "error" ? "bg-bad-soft text-bad font-medium" : i.level === "warning" ? "bg-warn-soft" : "");

  if (validation.blocks.length === 0) return <p className="text-sm text-faint">Rien à enregistrer pour l&apos;instant.</p>;

  return (
    <div className="space-y-3">
      {validation.blocks.map((b) => (
        <details key={b.class_name} open={validation.blocks.length <= 3} className="border border-line rounded">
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
