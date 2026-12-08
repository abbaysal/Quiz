// The class manual split into chapters, sub-topics and exercises
// (GET /api/manual, made by scripts/index_manual.py).
import { useEffect, useState } from "react";
import { getJSON } from "@/lib/api";

export type Intro = { image: string; text: string };
export type Heading = { id: string; title: string; page: number; intro: Intro | null };
export type Section = Heading & { subsections: Heading[] };
export type Chapter = { number: number; title: string; page: number; sections: Section[] };
export type Exercise = {
  id: string; chapter: number; number: number; section: string; subsection: string | null;
  page: number; pages: number[]; image: string; width: number; height: number; text: string;
};
export type Manual = { manual: string; chapters: Chapter[]; exercises: Exercise[]; max_exercises: number };

let cached: Promise<Manual> | null = null;

/** The manual index, loaded once per page view. */
export function useManual() {
  const [data, setData] = useState<Manual | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    cached ??= getJSON<Manual>("manual");
    cached.then(setData).catch((e) => {
      cached = null;
      setError((e as Error).message);
    });
  }, []);
  return { data, error };
}

export const imageUrl = (path: string) => `/api/manual/image/${path}`;

/** Exercises under a section ("1.4") or a sub-section ("1.4.2"). */
export const exercisesOf = (m: Manual, id: string) => m.exercises.filter((e) => e.section === id || e.subsection === id);

export function headingOf(m: Manual, id: string): Heading | null {
  for (const c of m.chapters)
    for (const s of c.sections) {
      if (s.id === id) return s;
      const x = s.subsections.find((x) => x.id === id);
      if (x) return x;
    }
  return null;
}

export const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
