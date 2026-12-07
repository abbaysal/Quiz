"use client";
// Quick search (Ctrl K, ⌘ K or "/"): jump to a page, a quiz or a student's
// sheet by typing a few letters. Accents and case are ignored.
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSelection } from "./Selection";
import { dateFr } from "@/lib/format";

type NavItem = { href: string; label: string; hint: string };
type Result = { kind: "Page" | "Quiz" | "Élève"; label: string; detail: string; run: () => void };

const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export default function QuickSearch({ nav }: { nav: NavItem[] }) {
  const router = useRouter();
  const { students, quizTitles, setQuizTitle, showNames } = useSelection();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const [mac, setMac] = useState(false);

  useEffect(() => {
    setMac(/Mac|iPhone|iPad/.test(navigator.platform));
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && (e.target.closest("input, textarea, select, [contenteditable=true]") !== null);
      if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
      setTimeout(() => input.current?.focus(), 0);
    }
  }, [open]);

  const results = useMemo<Result[]>(() => {
    const q = fold(query.trim());
    const go = (href: string) => () => router.push(href);
    const pages: Result[] = nav.map((n) => ({ kind: "Page", label: n.label, detail: n.hint, run: go(n.href) }));
    const quizzes: Result[] = quizTitles.map((t) => ({
      kind: "Quiz", label: t.title, detail: `${t.kind === "original" ? "quiz" : "rattrapage"} du ${dateFr(t.date)} · vue d'ensemble`,
      run: () => { setQuizTitle(t.title); router.push("/overview"); },
    }));
    const people: Result[] = students.map((s) => ({
      kind: "Élève",
      label: showNames && s.display_name ? s.display_name : s.code,
      detail: `${showNames && s.display_name ? s.code + " · " : ""}${s.class_name} · fiche de l'élève`,
      run: go(`/students?code=${encodeURIComponent(s.code)}`),
    }));
    if (!q) return [...pages, ...quizzes.slice(-3)];
    const words = q.split(/\s+/);
    const match = (r: Result) => {
      const hay = fold(`${r.label} ${r.kind === "Page" ? "" : r.detail}`);
      return words.every((w) => hay.includes(w));
    };
    // Students searched by name only when names are shown (projector safety).
    return [...pages.filter(match), ...quizzes.filter(match), ...people.filter(match)].slice(0, 30);
  }, [query, nav, quizTitles, students, showNames, router, setQuizTitle]);

  useEffect(() => setActive(0), [query]);

  const choose = (r?: Result) => {
    if (!r) return;
    setOpen(false);
    r.run();
  };

  return (
    <>
      <button
        onClick={() => setOpen(true)}
        className="flex items-center gap-2 h-8 pl-2.5 pr-1.5 rounded-lg border border-line bg-surface text-[13px] text-muted hover:text-ink hover:border-faint"
        title="Rechercher un élève, un quiz ou une page"
      >
        <svg viewBox="0 0 24 24" className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" aria-hidden>
          <path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4" />
        </svg>
        <span className="hidden lg:inline">Rechercher</span>
        <kbd className="hidden lg:inline text-[11px] font-sans border border-line rounded px-1 py-px bg-paper">{mac ? "⌘" : "Ctrl"} K</kbd>
      </button>
      {open && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4 bg-black/35" onMouseDown={() => setOpen(false)}>
          <div
            role="dialog"
            aria-label="Recherche rapide"
            className="w-full max-w-xl rounded-xl border border-line bg-surface shadow-2xl overflow-hidden"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <input
              ref={input}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") setOpen(false);
                else if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, results.length - 1)); }
                else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
                else if (e.key === "Enter") { e.preventDefault(); choose(results[active]); }
              }}
              placeholder={showNames ? "Nom d'un élève, code, quiz ou page…" : "Code d'un élève, quiz ou page…"}
              className="w-full px-4 py-3.5 text-[15px] bg-transparent border-b border-line outline-none"
              role="combobox"
              aria-expanded
              aria-controls="quick-results"
              aria-activedescendant={results[active] ? `qr-${active}` : undefined}
            />
            <ul id="quick-results" role="listbox" className="max-h-[50vh] overflow-y-auto py-1.5">
              {results.map((r, i) => (
                <li
                  key={`${r.kind}-${r.label}-${r.detail}`}
                  id={`qr-${i}`}
                  role="option"
                  aria-selected={i === active}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => choose(r)}
                  ref={i === active ? (el) => el?.scrollIntoView({ block: "nearest" }) : undefined}
                  className={`mx-1.5 px-3 py-2 rounded-lg cursor-pointer flex items-center gap-3 ${i === active ? "bg-accent-soft" : ""}`}
                >
                  <span className="text-[11px] uppercase tracking-wide text-faint w-12 shrink-0">{r.kind}</span>
                  <span className="min-w-0">
                    <span className={`block text-[14px] ${i === active ? "text-accent font-medium" : "text-ink"}`}>{r.label}</span>
                    <span className="block text-[12px] text-muted truncate">{r.detail}</span>
                  </span>
                </li>
              ))}
              {results.length === 0 && <li className="px-4 py-6 text-center text-[14px] text-muted">Aucun résultat.</li>}
            </ul>
            <div className="px-4 py-2 border-t border-line text-[12px] text-faint flex gap-4">
              <span>↑ ↓ choisir</span>
              <span>Entrée ouvrir</span>
              <span>Échap fermer</span>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
