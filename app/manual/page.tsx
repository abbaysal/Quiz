"use client";
// "Manuel": the class manual split into chapters, sub-topics and exercises.
// Browse a sub-topic, or search the text of every exercise. The rattrapage
// page uses the same split to send Claude only the exercises of a sub-topic.
import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { ErrorBox, PageHeader } from "@/components/ui";
import { ExerciseCard, ManualImage } from "@/components/manual/ExerciseImage";
import { exercisesOf, fold, useManual, type Chapter, type Exercise, type Heading, type Manual, type Section } from "@/components/manual/data";

const input = "border border-line rounded-lg px-3 py-1.5 bg-surface text-[14px]";

/** Where the selection sits: "c3" (a chapter), "3.6" or "3.6.1". */
function chapterOf(sel: string) {
  return Number(sel.startsWith("c") ? sel.slice(1) : sel.split(".")[0]);
}

function Tree({ m, sel, onSelect }: { m: Manual; sel: string; onSelect: (s: string) => void }) {
  const open = chapterOf(sel);
  const item = (active: boolean) =>
    `w-full text-left px-2 py-1 rounded-md flex items-baseline gap-2 ${active ? "bg-accent-soft text-accent font-medium" : "hover:bg-raised text-ink"}`;
  return (
    <nav aria-label="Chapitres du manuel" className="text-[13.5px] space-y-0.5">
      {m.chapters.map((c) => (
        <div key={c.number}>
          <button className={item(sel === `c${c.number}`)} onClick={() => onSelect(`c${c.number}`)} aria-expanded={open === c.number}>
            <span className="text-faint w-4 shrink-0 num">{c.number}</span>
            <span className="flex-1">{c.title}</span>
            <span className="text-faint text-[12px] num">{m.exercises.filter((e) => e.chapter === c.number).length}</span>
          </button>
          {open === c.number && (
            <ul className="ml-4 border-l border-line pl-2 my-1 space-y-0.5">
              {c.sections.map((s) => (
                <li key={s.id}>
                  <button className={item(sel === s.id)} onClick={() => onSelect(s.id)}>
                    <span className="text-faint shrink-0 num">{s.id}</span>
                    <span className="flex-1">{s.title}</span>
                    <span className="text-faint text-[12px] num">{exercisesOf(m, s.id).length}</span>
                  </button>
                  {s.subsections.length > 0 && (
                    <ul className="ml-4 space-y-0.5">
                      {s.subsections.map((x) => (
                        <li key={x.id}>
                          <button className={`${item(sel === x.id)} text-[13px]`} onClick={() => onSelect(x.id)}>
                            <span className="text-faint shrink-0 num">{x.id}</span>
                            <span className="flex-1">{x.title}</span>
                            <span className="text-faint text-[12px] num">{exercisesOf(m, x.id).length}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </nav>
  );
}

function HeadingBlock({ m, h, level, children }: { m: Manual; h: Heading; level: 2 | 3; children?: React.ReactNode }) {
  const own = m.exercises.filter((e) => (level === 2 ? e.section === h.id && !e.subsection : e.subsection === h.id));
  const Tag = level === 2 ? "h2" : "h3";
  return (
    <section className="mb-8">
      <Tag className={`${level === 2 ? "text-[18px]" : "text-[15.5px]"} font-semibold mb-3 flex items-baseline gap-2`}>
        <span className="text-faint num">{h.id}</span> {h.title}
        <span className="text-[12.5px] font-normal text-muted">p. {h.page}</span>
        <Link href={`/similar?from=manual&s=${h.id}`} className="ml-auto text-[12.5px] font-normal text-accent hover:underline whitespace-nowrap no-print"
          title="Un nouveau quiz écrit par l'IA dans le style de ces exercices, réponses vérifiées par SymPy">
          Créer un quiz sur ce sous-thème →
        </Link>
      </Tag>
      {h.intro && (
        <div className="mb-3 rounded-lg border border-line bg-surface p-3">
          <div className="text-[12px] uppercase tracking-wide text-faint mb-2">Rappel du cours</div>
          <ManualImage path={h.intro.image} alt={h.intro.text} />
        </div>
      )}
      <div className="space-y-3">
        {own.map((e) => <ExerciseCard key={e.id} e={e} caption={`p. ${e.pages.join("–")}`} />)}
      </div>
      {children}
    </section>
  );
}

function SectionView({ m, s }: { m: Manual; s: Section }) {
  return (
    <HeadingBlock m={m} h={s} level={2}>
      {s.subsections.map((x) => <div key={x.id} className="mt-6 ml-0 sm:ml-4"><HeadingBlock m={m} h={x} level={3} /></div>)}
    </HeadingBlock>
  );
}

function Results({ m, query }: { m: Manual; query: string }) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  const hits = m.exercises.filter((e) => {
    const hay = fold(`exercice ${e.number} ${e.subsection ?? ""} ${e.section} ${e.text}`);
    return words.every((w) => hay.includes(w));
  });
  const title = (e: Exercise) => {
    const c = m.chapters.find((c) => c.number === e.chapter);
    const s = c?.sections.find((s) => s.id === e.section);
    const x = s?.subsections.find((x) => x.id === e.subsection);
    return `Chapitre ${e.chapter} · ${x ? `${x.id} ${x.title}` : `${s?.id} ${s?.title}`} · p. ${e.page}`;
  };
  return (
    <div>
      <p className="text-[14px] text-muted mb-4">
        {hits.length === 0 ? "Aucun exercice ne contient ces mots." : `${hits.length} exercice(s)${hits.length > 40 ? " ; les 40 premiers :" : ""}`}
      </p>
      <div className="space-y-3">
        {hits.slice(0, 40).map((e) => <ExerciseCard key={e.id} e={e} caption={title(e)} />)}
      </div>
      {words.length > 0 && <p className="text-[12.5px] text-faint mt-4">La recherche porte sur le texte des énoncés : les formules y sont lues sans mise en forme (par exemple « log2 » pour log₂).</p>}
    </div>
  );
}

function ManualBrowser() {
  const params = useSearchParams();
  const { data: m, error } = useManual();
  const [sel, setSel] = useState(params.get("s") || "c1");
  const [query, setQuery] = useState(params.get("q") || "");

  useEffect(() => {
    const url = new URL(window.location.href);
    url.searchParams.set("s", sel);
    if (query) url.searchParams.set("q", query);
    else url.searchParams.delete("q");
    history.replaceState(null, "", url);
  }, [sel, query]);

  const chapter: Chapter | undefined = useMemo(() => m?.chapters.find((c) => c.number === chapterOf(sel)), [m, sel]);

  if (error) return <ErrorBox message={error} />;
  if (!m) return <p className="text-muted">Chargement du manuel…</p>;
  if (m.exercises.length === 0) return <ErrorBox message="Le manuel découpé est absent (api/generator/manual/index.json) : lancez scripts/index_manual.py." />;

  const select = (s: string) => {
    setSel(s);
    setQuery("");
    window.scrollTo({ top: 0 });
  };
  const section = chapter?.sections.find((s) => s.id === sel);
  const parent = chapter?.sections.find((s) => s.subsections.some((x) => x.id === sel));
  const sub = parent?.subsections.find((x) => x.id === sel);

  return (
    <div className="grid lg:grid-cols-[300px_1fr] gap-8 items-start">
      <aside className="lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:overflow-y-auto pr-1">
        <input className={`${input} w-full mb-3`} type="search" value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder="Chercher dans les énoncés…" aria-label="Chercher un exercice" />
        <Tree m={m} sel={sel} onSelect={select} />
      </aside>
      <div className="min-w-0">
        {query.trim() ? (
          <Results m={m} query={query} />
        ) : (
          <>
            <div className="text-[13px] text-muted mb-1 flex flex-wrap gap-1 items-center">
              <button className="hover:text-accent" onClick={() => select(`c${chapter?.number}`)}>Chapitre {chapter?.number} — {chapter?.title}</button>
              {parent && <><span>›</span><button className="hover:text-accent" onClick={() => select(parent.id)}>{parent.id} {parent.title}</button></>}
            </div>
            {sel.startsWith("c") && chapter ? (
              <>
                <h2 className="text-[22px] font-semibold mb-1">{chapter.title}</h2>
                <p className="text-[14px] text-muted mb-6">
                  {chapter.sections.length} sous-thèmes, {m.exercises.filter((e) => e.chapter === chapter.number).length} exercices (p. {chapter.page}).
                  Choisissez un sous-thème à gauche pour n&apos;afficher que ses exercices.
                </p>
                {chapter.sections.map((s) => <SectionView key={s.id} m={m} s={s} />)}
              </>
            ) : section ? (
              <SectionView m={m} s={section} />
            ) : sub ? (
              <HeadingBlock m={m} h={sub} level={2} />
            ) : (
              <p className="text-muted">Sous-thème introuvable.</p>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export default function ManualPage() {
  return (
    <>
      <PageHeader title="Manuel" printable={false}
        subtitle="Le manuel de la classe découpé en chapitres, sous-thèmes et exercices. Pour un rattrapage, l'IA ne reçoit que les exercices du sous-thème des questions (ou ceux que vous choisissez dans « Créer un quiz »). Vous pouvez aussi écrire un nouveau quiz à partir d'un sous-thème." />
      <Suspense fallback={<p className="text-muted">Chargement…</p>}>
        <ManualBrowser />
      </Suspense>
      <p className="mt-10 text-[12.5px] text-faint">
        Les images sont découpées automatiquement dans le PDF du manuel (<code>scripts/index_manual.py</code>). <Link href="/similar" className="text-accent hover:underline">Créer un quiz →</Link>
      </p>
    </>
  );
}
