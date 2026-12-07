"use client";
// Global state shared by every page: the class and quiz chosen in the top
// bar, the list of classes/quizzes (from /api/meta), whether AI is enabled,
// and the students' display names (shown to the teacher only).
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { getJSON } from "@/lib/api";

export type ClassInfo = { id: number; name: string; level: string | null; n_students: number };
export type QuizInfo = {
  id: number;
  class_id: number;
  class_name: string;
  title: string;
  quiz_date: string;
  kind: "original" | "rattrapage";
  original_quiz_id: number | null;
  n_questions: number;
  max_total: number;
};
export type StudentInfo = { code: string; display_name: string | null; class_name: string };
export type Meta = { classes: ClassInfo[]; quizzes: QuizInfo[]; topics: string[]; ai_enabled: boolean };

type SelectionState = {
  meta: Meta | null;
  metaError: string | null;
  reloadMeta: () => Promise<void>;
  classId: number | null; // null = all classes
  setClassId: (id: number | null) => void;
  quizTitle: string | null; // null = most recent quiz
  setQuizTitle: (t: string | null) => void;
  quizTitles: { title: string; date: string; kind: string }[];
  classNames: string[]; // all class names, sorted: fixes each class's colour
  names: Record<string, string>; // student code -> display name
  students: StudentInfo[]; // every student (code, name, class), for the quick search
  showNames: boolean;
  setShowNames: (v: boolean) => void;
  label: (code: string) => string; // code, or "code · name" when names are shown
};

const Ctx = createContext<SelectionState | null>(null);

export function SelectionProvider({ children }: { children: React.ReactNode }) {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [classId, setClassIdState] = useState<number | null>(null);
  const [quizTitle, setQuizTitleState] = useState<string | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [students, setStudents] = useState<StudentInfo[]>([]);
  const [showNames, setShowNamesState] = useState(true);

  const reloadMeta = useCallback(async () => {
    try {
      const m = await getJSON<Meta>("meta");
      setMeta(m);
      setMetaError(null);
      const students = await getJSON<StudentInfo[]>("students");
      setStudents(students);
      setNames(Object.fromEntries(students.filter((s) => s.display_name).map((s) => [s.code, s.display_name!])));
    } catch (e) {
      setMetaError((e as Error).message);
    }
  }, []);

  // Restore the previous choices (kept in the browser only).
  useEffect(() => {
    const c = localStorage.getItem("classId");
    const q = localStorage.getItem("quizTitle");
    if (c) setClassIdState(Number(c));
    if (q) setQuizTitleState(q);
    // Names are shown by default (the site is for the teacher only); "0" hides them.
    setShowNamesState(localStorage.getItem("showNamesV2") !== "0");
    reloadMeta();
  }, [reloadMeta]);

  const setClassId = (id: number | null) => {
    setClassIdState(id);
    if (id === null) localStorage.removeItem("classId");
    else localStorage.setItem("classId", String(id));
  };
  const setQuizTitle = (t: string | null) => {
    setQuizTitleState(t);
    if (t === null) localStorage.removeItem("quizTitle");
    else localStorage.setItem("quizTitle", t);
  };
  const setShowNames = (v: boolean) => {
    setShowNamesState(v);
    localStorage.setItem("showNamesV2", v ? "1" : "0");
  };

  // Quiz titles available for the chosen class, in date order.
  const quizTitles = useMemo(() => {
    if (!meta) return [];
    const seen = new Map<string, { title: string; date: string; kind: string }>();
    for (const q of meta.quizzes) {
      if (classId !== null && q.class_id !== classId) continue;
      if (!seen.has(q.title)) seen.set(q.title, { title: q.title, date: q.quiz_date, kind: q.kind });
    }
    return [...seen.values()].sort((a, b) => a.date.localeCompare(b.date));
  }, [meta, classId]);

  // Forget choices that no longer exist (after deleting data, for instance).
  useEffect(() => {
    if (!meta) return;
    if (classId !== null && !meta.classes.some((c) => c.id === classId)) setClassId(null);
    if (quizTitle !== null && !meta.quizzes.some((q) => q.title === quizTitle)) setQuizTitle(null);
  }, [meta, classId, quizTitle]);

  const classNames = useMemo(() => (meta ? meta.classes.map((c) => c.name).sort() : []), [meta]);
  const label = useCallback(
    (code: string) => (showNames && names[code] ? `${code} · ${names[code]}` : code),
    [showNames, names],
  );

  return (
    <Ctx.Provider
      value={{
        meta, metaError, reloadMeta, classId, setClassId, quizTitle, setQuizTitle, quizTitles,
        classNames, names, students, showNames, setShowNames, label,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export function useSelection(): SelectionState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useSelection must be used inside SelectionProvider");
  return ctx;
}
