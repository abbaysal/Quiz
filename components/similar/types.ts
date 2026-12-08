// Shapes exchanged with /api/generator/* (see api/generator/pipeline.py).

export type QuizPart = { label: string; text: string; points: number | null };
export type QuizQuestion = {
  number: string;
  title: string;
  points: number | null;
  topic: string | null;
  subtopic?: string | null; // sub-topic of the class manual ("1.4.2"), read by the AI with the statement
  intro: string;
  parts: QuizPart[];
};
export type Quiz = {
  title: string;
  subtitle: string;
  instructions: string;
  questions: QuizQuestion[];
  notes?: string;
  stored_title?: string | null;
  manual_chapters?: number[]; // chapters of the class manual used as the source; [0] = none, absent = from the topics
  manual_sections?: string[]; // sub-topics chosen by the teacher ("1.4", "1.4.2"): their exercises are the source
  manual_exercises?: string[]; // exercises chosen one by one ("1-12")
  from_manual?: boolean; // a new quiz written from the manual (saved as an original quiz)
};

export type RenderedPart = {
  label: string;
  points: number | null;
  text: string;
  answer: string;
  steps: string[];
  verified: boolean;
};
export type Difficulty = { steps: number; original_steps: number; size: number; original_size: number; flag: string };
export type VersionQuestion = {
  number: string;
  title: string;
  points: number | null;
  topic: string | null;
  intro: string;
  parts: RenderedPart[];
  source: "variant" | "original";
  note: string;
  values: Record<string, string> | null;
  difficulty: Difficulty | null;
  // Set in the browser only:
  locked?: boolean;
  edited?: boolean;
};
export type Version = { questions: VersionQuestion[] };

export type TemplateRow = {
  number: string;
  status: "ok" | "to_check" | "not_templatable" | "error";
  message: string;
  template: Record<string, unknown> | null;
  original: VersionQuestion | null;
  similarity: number | null;
  steps?: number;
  size?: number;
};

export type ManualHeading = { id: string; title: string; n: number };
export type ManualChapter = {
  number: number; title: string; topic: string; available: boolean;
  sections: (ManualHeading & { subsections: ManualHeading[] })[];
};
export type Sources = { stored: string[]; weak_topics: string[]; ai_enabled: boolean; classes: string[]; manual: ManualChapter[] };

export type ItemPair = {
  position: number;
  original_label: string;
  rattrapage_label: string;
  topic: string | null;
  b_original: number;
  b_rattrapage: number;
  difference: number;
  se: number;
  ci95: [number, number];
  flag: string;
};
export type Equivalence = {
  original_title: string;
  rattrapage_title: string;
  difference: number;
  verdict: string;
  headline: string;
  items: ItemPair[];
};
export type Saved = {
  id: number;
  title: string;
  original_title: string | null;
  created_at: string;
  document: { quiz: Quiz; versions: Version[]; version_titles: string[] };
  quizzes: { quiz_id: number; title: string; class_name: string; n_scores: number }[];
  rasch: Equivalence[];
};
