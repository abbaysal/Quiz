"use client";
// Lets the teacher correct how the file's columns are read: one dropdown per
// column (its role), then the points and topic of each question (or, for a
// gradebook with one mark per quiz, the title, date and scale of each quiz),
// then which sheets to import and for which class.
import type { Mapping, MappingQuestion, Table } from "./types";

type Role = "ignore" | "id" | "name" | "class" | "total" | "question" | "quiz" | "long_question" | "long_score" | "long_max";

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

const QUIZ_ROLES: [Role, string][] = [
  ["ignore", "Ignorer"],
  ["id", "Code élève"],
  ["name", "Nom de l'élève"],
  ["class", "Classe"],
  ["quiz", "Note d'un quiz"],
];

const input = "border border-line rounded px-2 py-1 text-[13px] bg-surface";

/** A gradebook column read as a quiz: date, scale and kind guessed from its header
 *  (the server does the same in api/importer/mapping.py: quiz_column). */
export function guessQuiz(col: string): MappingQuestion {
  let date: string | null = null;
  const iso = col.match(/(\d{4})-(\d{1,2})-(\d{1,2})/);
  const fr = col.match(/(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})/);
  if (iso) date = `${iso[1]}-${iso[2].padStart(2, "0")}-${iso[3].padStart(2, "0")}`;
  else if (fr) date = `${fr[3].length === 2 ? "20" + fr[3] : fr[3]}-${fr[2].padStart(2, "0")}-${fr[1].padStart(2, "0")}`;
  const undated = col.replace(/\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}/g, " ");
  const scale = undated.match(/(?:\/\s*|sur\s*|\()\s*(\d+(?:[.,]\d+)?)\s*(?:pts?|points?)?\s*\)?\s*$/i);
  const label = undated.replace(/(?:\/\s*|sur\s*|\()\s*(\d+(?:[.,]\d+)?)\s*(?:pts?|points?)?\s*\)?\s*$/i, "").replace(/\s+/g, " ").trim().replace(/[\s–—-]+$/, "");
  return {
    source: col, label: label || col, max_points: scale ? Number(scale[1].replace(",", ".")) : null, topic: null,
    date, kind: /rattrapage|\bratt\b/i.test(col) ? "rattrapage" : "original", original_title: null,
  };
}

function roleOf(m: Mapping, col: string): Role {
  if (m.student_id_column === col) return "id";
  if (m.student_name_columns.includes(col)) return "name";
  if (m.class_column === col) return "class";
  if (m.layout === "wide") {
    if (m.total_column === col) return "total";
    if (m.questions.some((q) => q.source === col)) return "question";
  } else if (m.layout === "per_quiz") {
    if (m.questions.some((q) => q.source === col)) return "quiz";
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
    questions: m.layout !== "long" ? m.questions.filter((q) => q.source !== col) : m.questions,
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
  if (role === "quiz") {
    const order = tables[0]?.header ?? [];
    next.questions = [...next.questions, guessQuiz(col)].sort((a, b) => order.indexOf(a.source) - order.indexOf(b.source));
  }
  if (role === "long_question") {
    next.long_question_column = col;
    next.questions = distinctValues(tables, col).map((v) => ({ source: v, label: v, max_points: null, topic: null }));
  }
  if (role === "long_score") next.long_score_column = col;
  if (role === "long_max") next.long_max_column = col;
  return next;
}

/** Columns kept when switching between the two "one row per student" layouts. */
function switchLayout(m: Mapping, layout: Mapping["layout"]): Mapping {
  const cleared = { ...m, layout, total_column: null, long_question_column: null, long_score_column: null, long_max_column: null };
  if (m.layout === "wide" && layout === "per_quiz") return { ...cleared, questions: m.questions.map((q) => guessQuiz(q.source)) };
  if (m.layout === "per_quiz" && layout === "wide")
    return { ...cleared, questions: m.questions.map((q) => ({ source: q.source, label: q.source, max_points: null, topic: q.topic })) };
  return { ...cleared, questions: [] };
}

export default function MappingEditor({
  mapping,
  tables,
  knownClasses,
  knownTopics,
  originalTitles,
  observedMax,
  onChange,
}: {
  mapping: Mapping;
  tables: Table[];
  knownClasses: string[];
  knownTopics: string[];
  originalTitles: string[];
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
  const perQuiz = mapping.layout === "per_quiz";
  const roles = mapping.layout === "wide" ? WIDE_ROLES : perQuiz ? QUIZ_ROLES : LONG_ROLES;
  // A rattrapage can retake a quiz already saved or another column of this file.
  const linkable = [...new Set([...originalTitles, ...mapping.questions.filter((q) => q.kind !== "rattrapage").map((q) => q.label)])];
  const updateQuestion = (i: number, patch: Partial<MappingQuestion>) =>
    onChange({ ...mapping, questions: mapping.questions.map((q, k) => (k === i ? { ...q, ...patch } : q)) });

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3 text-[13.5px]">
        <span className="text-muted">Disposition du fichier :</span>
        <select
          className={input}
          value={mapping.layout}
          onChange={(e) => onChange(switchLayout(mapping, e.target.value as Mapping["layout"]))}
        >
          <option value="wide">une ligne par élève, une colonne par question</option>
          <option value="per_quiz">une ligne par élève, une colonne par quiz (une seule note par quiz)</option>
          <option value="long">une ligne par élève et par question</option>
        </select>
      </div>
      {perQuiz && (
        <p className="text-[13px] text-muted -mt-3">
          Chaque colonne « Note d&apos;un quiz » devient un quiz avec une seule note (« Note globale »). Une case vide
          signifie que l&apos;élève était absent. Les quiz déjà importés pour une classe sont ignorés : le même carnet de
          notes peut être réimporté après chaque nouveau quiz.
        </p>
      )}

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

      {perQuiz ? (
        <div>
          <h3 className="text-[13px] font-medium text-muted mb-2">Quiz ({mapping.questions.length})</h3>
          <datalist id="known-topics">{knownTopics.map((t) => <option key={t} value={t} />)}</datalist>
          {mapping.questions.length === 0 ? (
            <p className="text-sm text-faint">Aucun quiz : donnez le rôle « Note d&apos;un quiz » aux colonnes de notes.</p>
          ) : (
            <table className="w-full text-[13.5px] border-collapse">
              <thead>
                <tr className="border-b border-line text-left text-muted">
                  <th className="py-1.5 px-2 font-medium">Colonne</th>
                  <th className="py-1.5 px-2 font-medium">Titre du quiz</th>
                  <th className="py-1.5 px-2 font-medium">Date</th>
                  <th className="py-1.5 px-2 font-medium">Noté sur</th>
                  <th className="py-1.5 px-2 font-medium">Thème</th>
                  <th className="py-1.5 px-2 font-medium">Type</th>
                </tr>
              </thead>
              <tbody>
                {mapping.questions.map((q, i) => (
                  <tr key={q.source} className="border-b border-line/70 align-top">
                    <td className="py-1 px-2 text-faint">{q.source}</td>
                    <td className="py-1 px-2"><input className={`${input} w-44`} value={q.label} onChange={(e) => updateQuestion(i, { label: e.target.value })} /></td>
                    <td className="py-1 px-2">
                      <input type="date" className={`${input} ${q.date ? "" : "border-bad"}`} value={q.date ?? ""} onChange={(e) => updateQuestion(i, { date: e.target.value || null })} />
                    </td>
                    <td className="py-1 px-2">
                      <input
                        type="number" min={0} step="any" className={`${input} w-20 num`}
                        value={q.max_points ?? ""}
                        placeholder={observedMax[i] !== null && observedMax[i] !== undefined ? String(observedMax[i]) : "20"}
                        onChange={(e) => updateQuestion(i, { max_points: e.target.value ? Number(e.target.value) : null })}
                      />
                    </td>
                    <td className="py-1 px-2">
                      <input list="known-topics" className={`${input} w-40`} value={q.topic ?? ""} onChange={(e) => updateQuestion(i, { topic: e.target.value || null })} />
                    </td>
                    <td className="py-1 px-2">
                      <select className={input} value={q.kind ?? "original"} onChange={(e) => updateQuestion(i, { kind: e.target.value as "original" | "rattrapage", original_title: null })}>
                        <option value="original">Quiz</option>
                        <option value="rattrapage">Rattrapage</option>
                      </select>
                      {q.kind === "rattrapage" && (
                        <select className={`${input} block mt-1 max-w-[220px]`} value={q.original_title ?? ""} onChange={(e) => updateQuestion(i, { original_title: e.target.value || null })}>
                          <option value="">— rattrapage de… —</option>
                          {linkable.filter((t) => t !== q.label).map((t) => <option key={t}>{t}</option>)}
                        </select>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : (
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
      )}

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
