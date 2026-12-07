// Shapes exchanged with /api/import/* (see api/importer/*.py).

export type Table = {
  sheet: string;
  header: string[];
  header_rows: string[][];
  preamble: string[];
  rows: string[][];
  row_numbers: number[];
  bareme: (number | null)[] | null;
  dropped_footer_rows: number[];
};

export type MappingQuestion = {
  source: string;
  label: string;
  max_points: number | null;
  topic: string | null;
  // Gradebook layout ("per_quiz") only: each entry is a whole quiz.
  date?: string | null;
  kind?: "original" | "rattrapage";
  original_title?: string | null;
};

export type Mapping = {
  layout: "wide" | "long" | "per_quiz";
  student_id_column: string | null;
  student_name_columns: string[];
  class_column: string | null;
  total_column: string | null;
  total_out_of: number | null;
  questions: MappingQuestion[];
  long_question_column: string | null;
  long_score_column: string | null;
  long_max_column: string | null;
  sheets: { sheet: string; include: boolean; class_name: string | null }[];
  notes?: string;
};

export type Settings = {
  quiz_title: string | null;
  quiz_date: string | null;
  quiz_kind: "original" | "rattrapage";
  original_title: string | null;
};

export type Issue = {
  level: "error" | "warning" | "info";
  message: string;
  sheet: string | null;
  row: number | null;
  column: string | null;
  student: string | null;
};

export type Block = {
  class_name: string;
  quiz: { title: string; date: string; kind: string; original_title: string | null; original_quiz_id: number | null };
  questions: { label: string; max_points: number | null; topic: string | null }[];
  students: {
    code: string | null; name: string | null; scores: (number | null)[]; total: number;
    total_reported: number | null; sheet: string; row: number;
  }[];
};

export type Validation = {
  blocks: Block[];
  issues: Issue[];
  max_points: (number | null)[];
  can_commit: boolean;
  summary: {
    classes: number; students: number; questions: number; errors: number; warnings: number; absent: number;
    quizzes?: number; skipped?: number; // gradebook layout
  };
  suggested_original_title: string | null;
};

export type ParseResult = {
  filename: string;
  tables: Table[];
  signature: string | null;
  mapping: Mapping;
  mapping_source: "remembered" | "ai" | "heuristic";
  settings: Settings;
  notes: string[];
  validation: Validation;
  known_classes: string[];
  known_topics: string[];
  original_titles: string[];
};

/** Key used to find the issue attached to one cell of the preview. */
export const cellKey = (sheet: string | null, row: number | null, column: string | null) => `${sheet}|${row}|${column}`;
