"use client";
// Lets the teacher correct how the file's columns are read: one dropdown per
// column (its role), then the points and topic of each question, then which
// sheets to import and for which class.
import type { Mapping, MappingQuestion, Table } from "./types";

type Role = "ignore" | "id" | "name" | "class" | "total" | "question" | "long_question" | "long_score" | "long_max";

const WIDE_ROLES: [Role, string][] = [
  ["ignore", "Ignorer"],
  ["id", "Code élève"],
  ["name", "Nom de l'élève"],
  ["class", "Classe"],
  ["question", "Question"],
  ["total", "Total"],
];
const LONG_ROLES: [Role, string][] = [
  ["ignore", "Ignorer"],
  ["id", "Code élève"],
  ["name", "Nom de l'élève"],
  ["class", "Classe"],
  ["long_question", "Nom de la question"],
  ["long_score", "Note obtenue"],
  ["long_max", "Barème"],
];

const input = "border border-line rounded px-2 py-1 text-[13px] bg-surface";

function roleOf(m: Mapping, col: string): Role {
  if (m.student_id_column === col) return "id";
  if (m.student_name_columns.includes(col)) return "name";
  if (m.class_column === col) return "class";
  if (m.layout === "wide") {
    if (m.total_column === col) return "total";
    if (m.questions.some((q) => q.source === col)) return "question";
  } else {
    if (m.long_question_column === col) return "long_question";
    if (m.long_score_column === col) return "long_score";
    if (m.long_max_column === col) return "long_max";
  }
  return "ignore";
}

/** Distinct values of a column (in order of appearance): the questions of a long-format file. */
function distinctValues(tables: Table[], col: string | null): string[] {
  if (!col) return [];
  const seen: string[] = [];
  for (const t of tables) {
    const j = t.header.indexOf(col);
    if (j < 0) continue;
    for (const row of t.rows) {
      const v = (row[j] ?? "").trim();
      if (v && !seen.includes(v)) seen.push(v);
    }
  }
  return seen;
}

/** Returns a new mapping where `col` has role `role` (and no other role). */
function setRole(m: Mapping, tables: Table[], col: string, role: Role): Mapping {
  const next: Mapping = {
    ...m,
    student_id_column: m.student_id_column === col ? null : m.student_id_column,
    student_name_columns: m.student_name_columns.filter((c) => c !== col),
    class_column: m.class_column === col ? null : m.class_column,
    total_column: m.total_column === col ? null : m.total_column,
    long_question_column: m.long_question_column === col ? null : m.long_question_column,
    long_score_column: m.long_score_column === col ? null : m.long_score_column,
    long_max_column: m.long_max_column === col ? null : m.long_max_column,
    questions: m.layout === "wide" ? m.questions.filter((q) => q.source !== col) : m.questions,
  };
  if (role === "id") next.student_id_column = col;
  if (role === "name") next.student_name_columns = [...next.student_name_columns, col];
  if (role === "class") next.class_column = col;
  if (role === "total") next.total_column = col;
  if (role === "question") {
    // Keep the file's column order for the questions.
    const order = tables[0]?.header ?? [];
    next.questions = [...next.questions, { source: col, label: col, max_points: null, topic: null }].sort(
      (a, b) => order.indexOf(a.source) - order.indexOf(b.source),
    );
  }
  if (role === "long_question") {
    next.long_question_column = col;
    next.questions = distinctValues(tables, col).map((v) => ({ source: v, label: v, max_points: null, topic: null }));
  }
  if (role === "long_score") next.long_score_column = col;
  if (role === "long_max") next.long_max_column = col;
  return next;
}

export default function MappingEditor({
  mapping,
  tables,
  knownClasses,
  knownTopics,
  observedMax,
  onChange,
}: {
  mapping: Mapping;
  tables: Table[];
  knownClasses: string[];
  knownTopics: string[];
  observedMax: (number | null)[];
  onChange: (m: Mapping) => void;
}) {
  // Union of the column names of all sheets, in order.
  const columns = tables.flatMap((t) => t.header).filter((c, i, a) => a.indexOf(c) === i);
  const samples = (col: string) => {
    const t = tables.find((x) => x.header.includes(col))!;
    const j = t.header.indexOf(col);
    return t.rows.slice(0, 3).map((r) => r[j]).filter(Boolean).join(" · ");
  };
  const roles = mapping.layout === "wide" ? WIDE_ROLES : LONG_ROLES;
  const updateQuestion = (i: number, patch: Partial<MappingQuestion>) =>
    onChange({ ...mapping, questions: mapping.questions.map((q, k) => (k === i ? { ...q, ...patch } : q)) });

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3 text-[13.5px]">
        <span className="text-muted">Disposition du fichier :</span>
        <select
          className={input}
          value={mapping.layout}
          onChange={(e) => {
            const layout = e.target.value as Mapping["layout"];
            onChange({ ...mapping, layout, questions: [], total_column: null, long_question_column: null, long_score_column: null, long_max_column: null });
          }}
        >
          <option value="wide">une ligne par élève, une colonne par question</option>
          <option value="long">une ligne par élève et par question</option>
        </select>
      </div>

      <div>
        <h3 className="text-[13px] font-medium text-muted mb-2">Rôle de chaque colonne</h3>
        <table className="w-full text-[13.5px] border-collapse">
          <thead>
            <tr className="border-b border-line text-left text-muted">
              <th className="py-1.5 px-2 font-medium">Colonne du fichier</th>
              <th className="py-1.5 px-2 font-medium">Exemples</th>
              <th className="py-1.5 px-2 font-medium">Rôle</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((col) => (
              <tr key={col} className="border-b border-line/70">
                <td className="py-1 px-2">{col}</td>
                <td className="py-1 px-2 text-faint truncate max-w-[280px]">{samples(col)}</td>
                <td className="py-1 px-2">
                  <select className={input} value={roleOf(mapping, col)} onChange={(e) => onChange(setRole(mapping, tables, col, e.target.value as Role))}>
                    {roles.map(([r, l]) => <option key={r} value={r}>{l}</option>)}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {mapping.layout === "wide" && mapping.total_column && (
          <label className="flex items-center gap-2 mt-3 text-[13.5px]">
            <span className="text-muted">Le total est noté sur</span>
            <input
              type="number" min={1} step="any" className={`${input} w-20 num`}
              value={mapping.total_out_of ?? ""}
              onChange={(e) => onChange({ ...mapping, total_out_of: e.target.value ? Number(e.target.value) : null })}
            />
            <span className="text-faint">(vide = total en points)</span>
          </label>
        )}
      </div>

      <div>
        <h3 className="text-[13px] font-medium text-muted mb-2">Questions ({mapping.questions.length})</h3>
        <datalist id="known-topics">{knownTopics.map((t) => <option key={t} value={t} />)}</datalist>
        {mapping.questions.length === 0 ? (
          <p className="text-sm text-faint">Aucune question : donnez le rôle « Question » aux colonnes de notes.</p>
        ) : (
          <table className="w-full text-[13.5px] border-collapse">
            <thead>
              <tr className="border-b border-line text-left text-muted">
                <th className="py-1.5 px-2 font-medium">Source</th>
                <th className="py-1.5 px-2 font-medium">Nom affiché</th>
                <th className="py-1.5 px-2 font-medium">Barème (pt)</th>
                <th className="py-1.5 px-2 font-medium">Thème</th>
              </tr>
            </thead>
            <tbody>
              {mapping.questions.map((q, i) => (
                <tr key={q.source} className="border-b border-line/70">
                  <td className="py-1 px-2 text-faint">{q.source}</td>
                  <td className="py-1 px-2"><input className={`${input} w-40`} value={q.label} onChange={(e) => updateQuestion(i, { label: e.target.value })} /></td>
                  <td className="py-1 px-2">
                    <input
                      type="number" min={0} step="any" className={`${input} w-20 num`}
                      value={q.max_points ?? ""}
                      placeholder={observedMax[i] !== null && observedMax[i] !== undefined ? String(observedMax[i]) : ""}
                      onChange={(e) => updateQuestion(i, { max_points: e.target.value ? Number(e.target.value) : null })}
                    />
                  </td>
                  <td className="py-1 px-2">
                    <input list="known-topics" className={`${input} w-48`} value={q.topic ?? ""} onChange={(e) => updateQuestion(i, { topic: e.target.value || null })} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div>
        <h3 className="text-[13px] font-medium text-muted mb-2">Feuilles et classes</h3>
        <datalist id="known-classes">{knownClasses.map((c) => <option key={c} value={c} />)}</datalist>
        <table className="w-full text-[13.5px] border-collapse">
          <tbody>
            {mapping.sheets.map((s, i) => (
              <tr key={s.sheet} className="border-b border-line/70">
                <td className="py-1 px-2">
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox" checked={s.include}
                      onChange={(e) => onChange({ ...mapping, sheets: mapping.sheets.map((x, k) => (k === i ? { ...x, include: e.target.checked } : x)) })}
                    />
                    {s.sheet}
                  </label>
                </td>
                <td className="py-1 px-2">
                  {mapping.class_column ? (
                    <span className="text-faint">classe lue dans la colonne « {mapping.class_column} »</span>
                  ) : (
                    <label className="flex items-center gap-2">
                      <span className="text-muted">Classe :</span>
                      <input
                        list="known-classes" className={`${input} w-28`} value={s.class_name ?? ""}
                        onChange={(e) => onChange({ ...mapping, sheets: mapping.sheets.map((x, k) => (k === i ? { ...x, class_name: e.target.value || null } : x)) })}
                      />
                    </label>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
