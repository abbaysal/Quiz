"use client";
// "Questions similaires": new versions of a quiz (e.g. two rattrapages)
// with the same types of questions, the same number of steps and the same
// difficulty. The AI reads the statement and writes parametric templates;
// every answer and worked solution is computed and verified by SymPy.
import { useEffect, useMemo, useRef, useState } from "react";
import { getJSON, postForm, postJSON } from "@/lib/api";
import { Button, ErrorBox, Notice, PageHeader, Section, useApi } from "@/components/ui";
import QuestionCard from "@/components/similar/QuestionCard";
import QuizEditor from "@/components/similar/QuizEditor";
import SavedList from "@/components/similar/SavedList";
import TemplatesPanel, { usable } from "@/components/similar/TemplatesPanel";
import ManualSource from "@/components/similar/ManualSource";
import ManualQuizForm, { type ManualQuizRequest } from "@/components/similar/ManualQuizForm";
import type { Quiz, Saved, Sources, TemplateRow, Version, VersionQuestion } from "@/components/similar/types";

const STORE = "similar-state-v1";
const input = "border border-line rounded px-2 py-1 bg-surface text-[14px]";

type State = {
  quiz: Quiz | null;
  rows: TemplateRow[];
  vary: Record<string, boolean>;
  versions: Version[];
  nVersions: number;
  seed: number;
  titles: string[];
};
const EMPTY: State = { quiz: null, rows: [], vary: {}, versions: [], nVersions: 2, seed: 1, titles: [] };

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/x-tex;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function slug(s: string) {
  return s.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "").toLowerCase() || "quiz";
}

export default function SimilarPage() {
  const sources = useApi(() => getJSON<Sources>("generator/sources"), []);
  const saved = useApi(() => getJSON<Saved[]>("generator/saved"), []);
  const [state, setState] = useState<State>(EMPTY);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  // Source form
  const [mode, setMode] = useState<"file" | "text" | "manual">("file");
  const [manualStart, setManualStart] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [storedTitle, setStoredTitle] = useState("");
  const [consent, setConsent] = useState(false);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const [weakFirst, setWeakFirst] = useState(false);

  // Versions / saving
  const [tab, setTab] = useState(0);
  const [regenerating, setRegenerating] = useState<string | null>(null);
  const [saveTitle, setSaveTitle] = useState("");
  const [saveClasses, setSaveClasses] = useState<string[]>([]);
  const [saveDate, setSaveDate] = useState(new Date().toISOString().slice(0, 10));

  // Keep the work across reloads (AI calls cost time and money).
  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORE);
      if (raw) setState({ ...EMPTY, ...JSON.parse(raw) });
    } catch {
      /* ignore */
    }
    setLoaded(true);
    // Opened from the Manuel page: /similar?from=manual&s=1.4.2
    const params = new URLSearchParams(window.location.search);
    if (params.get("from") === "manual") {
      setMode("manual");
      setManualStart(params.get("s"));
    }
  }, []);
  useEffect(() => {
    if (loaded) localStorage.setItem(STORE, JSON.stringify(state));
  }, [state, loaded]);

  const { quiz, rows, vary, versions } = state;
  const weakTopics = useMemo(() => sources.data?.weak_topics ?? [], [sources.data]);
  const update = (patch: Partial<State>) => setState((s) => ({ ...s, ...patch }));

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label);
    setError(null);
    setMessage(null);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  function defaultVary(q: Quiz, r: TemplateRow[], weakOnly: boolean): Record<string, boolean> {
    const weak = new Set(weakTopics.map((t) => t.toLowerCase()));
    const out: Record<string, boolean> = {};
    q.questions.forEach((qq, i) => {
      const isWeak = !!qq.topic && weak.has(qq.topic.toLowerCase());
      out[qq.number] = usable(r[i]) && (!weakOnly || isWeak);
    });
    return out;
  }

  const extract = () =>
    run("extract", async () => {
      const form = new FormData();
      if (mode === "file" && file) form.append("file", file);
      if (mode === "text") form.append("text", text);
      form.append("stored_title", storedTitle);
      form.append("documents_ok", consent ? "true" : "false");
      const q = await postForm<Quiz>("generator/extract", form);
      setState({ ...EMPTY, quiz: q, nVersions: state.nVersions });
    });

  const fromManual = (r: ManualQuizRequest) =>
    run("manual", async () => {
      const q = await postJSON<Quiz>("generator/from-manual", r);
      setState({ ...EMPTY, quiz: q, nVersions: state.nVersions });
    });

  const makeTemplates = () =>
    run("templates", async () => {
      if (!quiz) return;
      const r = await postJSON<{
        questions: TemplateRow[]; notes: string; manual_chapters: { number: number; title: string }[];
        manual_exercises: string[]; manual_sections: string[]; manual_truncated: number;
      }>("generator/templates", { quiz });
      update({ rows: r.questions, vary: defaultVary(quiz, r.questions, weakFirst), versions: [] });
      const exNames = (r.manual_exercises ?? []).map((id) => id.split("-")[1]);
      const used = exNames.length
        ? `Source : manuel, ${exNames.length} exercice(s) (chapitre ${r.manual_exercises[0].split("-")[0]}${r.manual_sections?.length ? `, sous-thème(s) ${r.manual_sections.join(", ")}` : ""} : exercices ${exNames.join(", ")}).`
        : r.manual_chapters?.length
          ? `Source : manuel, ${r.manual_chapters.map((c) => `chapitre ${c.number} (${c.title})`).join(" et ")} en entier.`
          : quiz.manual_chapters?.[0] === 0 ? "Manuel non utilisé." : "Aucun chapitre du manuel utilisé (thème non reconnu : choisissez le chapitre ou un sous-thème).";
      setMessage([used, r.notes].filter(Boolean).join(" "));
    });

  const lockedExclude = (vs: Version[]) => {
    const ex: Record<string, Record<string, string>[]> = {};
    vs.forEach((v) => v.questions.forEach((q) => {
      if (q.locked && q.values) (ex[q.number] ??= []).push(q.values);
    }));
    return ex;
  };

  const generate = () =>
    run("generate", async () => {
      if (!quiz) return;
      const seed = versions.length ? state.seed + 1 : state.seed;
      const out = await postJSON<{ versions: Version[] }>("generator/variants", {
        quiz,
        templates: rows,
        n_versions: state.nVersions,
        seed,
        vary: Object.keys(vary).filter((k) => vary[k]),
        exclude: lockedExclude(versions),
      });
      // Keep locked (or edited and locked) questions where they are.
      const merged = out.versions.map((v, k) => ({
        questions: v.questions.map((q, i) => {
          const old = versions[k]?.questions[i];
          return old?.locked ? old : q;
        }),
      }));
      const titles = merged.map((_, k) => state.titles[k] || `${quiz.title || "Quiz"} – rattrapage ${String.fromCharCode(65 + k)}`);
      update({ versions: merged, seed, titles });
      setTab((t) => Math.min(t, merged.length - 1));
    });

  async function regenerate(k: number, i: number) {
    if (!quiz) return;
    const q = versions[k].questions[i];
    setRegenerating(`${k}-${i}`);
    setError(null);
    try {
      const used = versions.map((v) => v.questions[i]?.values).filter((v): v is Record<string, string> => !!v);
      const fresh = await postJSON<VersionQuestion>("generator/regenerate", {
        quiz_question: quiz.questions[i],
        template_row: rows[i],
        seed: Math.floor(Math.random() * 1e9),
        exclude: used,
      });
      setQuestion(k, i, { ...fresh, locked: false });
    } catch (e) {
      setError(`${q.title || `Question ${q.number}`} : ${(e as Error).message}`);
    } finally {
      setRegenerating(null);
    }
  }

  function setQuestion(k: number, i: number, q: VersionQuestion) {
    setState((s) => ({
      ...s,
      versions: s.versions.map((v, kk) => (kk === k ? { questions: v.questions.map((x, ii) => (ii === i ? q : x)) } : v)),
    }));
  }

  const downloadTex = (k: number, kind: "sujet" | "corrige" | "solutions") =>
    run("latex", async () => {
      if (!quiz) return;
      const title = state.titles[k] || quiz.title;
      const docs = await postJSON<Record<string, string>>("generator/latex", {
        quiz: { ...quiz, title },
        questions: versions[k].questions,
      });
      download(`${slug(title)}-${kind}.tex`, docs[kind]);
    });

  function printView(k: number, kind: "sujet" | "corrige" | "solutions") {
    if (!quiz) return;
    localStorage.setItem("similar-print", JSON.stringify({ quiz, title: state.titles[k] || quiz.title, questions: versions[k].questions, kind }));
    window.open("/similar/print", "_blank");
  }

  const save = () =>
    run("save", async () => {
      if (!quiz) return;
      const r = await postJSON<{ id: number; quizzes: unknown[]; kind: string }>("generator/save", {
        title: saveTitle || quiz.title || "Quiz généré",
        quiz,
        versions,
        version_titles: state.titles,
        stored_title: quiz.stored_title || null,
        classes: saveClasses,
        date: saveDate,
      });
      setMessage(
        `Enregistré. ${r.quizzes.length} ${r.kind === "original" ? "quiz" : "quiz de rattrapage"} prévu(s)` +
          (r.quizzes.length ? " : importez leurs notes avec le même titre, elles s'y ajouteront." : "."),
      );
      saved.reload();
    });

  function reopen(s: Saved) {
    setState({ ...EMPTY, quiz: s.document.quiz, versions: s.document.versions, titles: s.document.version_titles, nVersions: s.document.versions.length });
    setMessage("Quiz rouvert : les modèles ne sont pas conservés, relancez l'étape 3 pour régénérer des questions.");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  const aiOff = sources.data && !sources.data.ai_enabled;
  const isTextFile = !!file && /\.(tex|txt|md)$/i.test(file.name);
  const canExtract = mode === "file" ? !!file && (consent || isTextFile) : text.trim().length > 0;
  // Why "Lire l'énoncé" is disabled, said next to the button.
  const extractHint = aiOff ? "Clé API absente : lecture impossible."
    : mode === "file" && !file ? "Choisissez d'abord un fichier."
    : mode === "file" && !canExtract ? "Cochez la case de confirmation (énoncé vierge)."
    : mode === "text" && !canExtract ? "Collez d'abord le texte de l'énoncé." : "";

  return (
    <div>
      <PageHeader
        printable={false} title="Créer un quiz"
        subtitle="De nouvelles versions d'un quiz pour un rattrapage (mêmes types de questions, même nombre d'étapes, difficulté comparable), ou un nouveau quiz écrit à partir des exercices du manuel. L'IA propose des modèles ; chaque réponse est calculée et vérifiée par le programme (SymPy), jamais par l'IA."
      >
        {(quiz || versions.length > 0) && (
          <Button variant="secondary" onClick={() => { setState(EMPTY); setTab(0); }}>Recommencer</Button>
        )}
      </PageHeader>

      {aiOff && <Notice tone="warn">Les fonctions IA sont désactivées (clé ANTHROPIC_API_KEY absente) : la lecture de l&apos;énoncé et la création des modèles sont impossibles.</Notice>}
      {error && <ErrorBox message={error} />}
      {message && <Notice>{message}</Notice>}

      <Section title={mode === "manual" ? "1. Sous-thèmes du manuel" : "1. Énoncé du quiz"}
        note={mode === "manual" ? "L'IA lit des exercices du manuel (images) et écrit un nouveau quiz dans leur style. Aucune donnée d'élève n'est envoyée." : "Fichier PDF, photo, LaTeX ou texte. Seul l'énoncé est envoyé à l'IA (aucune donnée d'élève)."}>
        <div className="flex flex-wrap gap-2 mb-3">
          {/* "Fichier" opens the file picker at once (it used to only switch the mode). */}
          <Button variant={mode === "file" ? "primary" : "secondary"} onClick={() => { setMode("file"); fileInput.current?.click(); }}>Fichier</Button>
          <Button variant={mode === "text" ? "primary" : "secondary"} onClick={() => setMode("text")}>Coller le texte</Button>
          <Button variant={mode === "manual" ? "primary" : "secondary"} onClick={() => setMode("manual")}
            title="Un nouveau quiz écrit à partir des exercices du manuel">Nouveau quiz depuis le manuel</Button>
        </div>
        <input
          ref={fileInput} type="file" className="hidden" accept=".pdf,.png,.jpg,.jpeg,.webp,.tex,.txt,.md"
          onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = ""; }}
        />
        {mode === "manual" ? (
          <ManualQuizForm key={manualStart ?? ""} initialSection={manualStart} busy={busy === "manual"} disabled={!!busy || !!aiOff} onSubmit={fromManual} />
        ) : (<>
        {mode === "file" ? (
          <div className="space-y-2">
            <div
              role="button" tabIndex={0}
              onClick={() => fileInput.current?.click()}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") fileInput.current?.click(); }}
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => { e.preventDefault(); setDragging(false); setFile(e.dataTransfer.files[0] ?? null); }}
              className={`border border-dashed rounded px-6 py-8 text-center cursor-pointer ${dragging ? "border-accent bg-accent-soft" : "border-line bg-paper"}`}
            >
              {file ? (
                <p className="text-[14px]"><b>{file.name}</b> <span className="text-muted">({Math.round(file.size / 1024)} Ko) — cliquez pour en choisir un autre</span></p>
              ) : (
                <p className="text-[14px] text-muted">Déposez l&apos;énoncé ici ou cliquez pour le choisir (PDF, photo, .tex, .txt — 4 Mo au plus).</p>
              )}
            </div>
            <p className="text-[12px] text-muted">PDF ou photo : lus par l&apos;IA (vision). Fichier .tex ou .txt : lu comme texte.</p>
            {(!file || !isTextFile) && (
              <label className="flex items-start gap-2 text-[14px]">
                <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                Je confirme que ce document est un énoncé vierge : il ne contient ni nom ni copie d&apos;élève.
              </label>
            )}
          </div>
        ) : (
          <textarea className="w-full border border-line rounded p-2 font-mono text-[13px]" rows={8} value={text}
            placeholder={"Exercice 1 (4 points)\nSoit f la fonction définie sur R par f(x) = x^2 - 4x + 3.\na) Calculer f'(x).\nb) En déduire l'extremum de f."}
            onChange={(e) => setText(e.target.value)} />
        )}
        <div className="flex flex-wrap items-end gap-4 mt-3">
          <label className="text-[13px] text-muted flex flex-col gap-1">
            Quiz enregistré correspondant (facultatif)
            <select className={input} value={storedTitle} onChange={(e) => setStoredTitle(e.target.value)}>
              <option value="">Aucun</option>
              {sources.data?.stored.map((t) => <option key={t}>{t}</option>)}
            </select>
          </label>
          <Button disabled={!canExtract || !!busy || !!aiOff} onClick={extract}>
            {busy === "extract" ? "Lecture en cours…" : "Lire l'énoncé (IA)"}
          </Button>
          {extractHint && <span className="text-[13px] text-muted self-center">{extractHint}</span>}
        </div>
        <p className="text-[12px] text-muted mt-2">
          La base ne contient que les notes des quiz, pas leurs énoncés : choisir un quiz enregistré relie les nouvelles
          versions à ce quiz (comparaison de Rasch, rattrapages) et reprend son barème et ses thèmes, mais il faut
          quand même fournir l&apos;énoncé.
        </p>
        </>)}
      </Section>

      {quiz && (
        <Section
          title="2. Relecture de l'énoncé"
          note={quiz.notes ? `Remarques de l'IA : ${quiz.notes}` : "Corrigez si besoin le texte lu par l'IA avant de créer les modèles."}
          actions={
            <Button disabled={!!busy || quiz.questions.length === 0} onClick={makeTemplates}>
              {busy === "templates" ? "Création des modèles… (jusqu'à 2 min)" : rows.length ? "Recréer les modèles (IA)" : "Créer les modèles (IA)"}
            </Button>
          }
        >
          <ManualSource quiz={quiz} chapters={sources.data?.manual ?? []} onChange={(q) => update({ quiz: q })} />
          <QuizEditor quiz={quiz} onChange={(q) => update({ quiz: q })} manual={sources.data?.manual ?? []}
            topics={[...new Set([...(sources.data?.manual ?? []).map((c) => c.topic), ...(sources.data?.weak_topics ?? [])])]} />
        </Section>
      )}

      {quiz && rows.length > 0 && (
        <Section
          title="3. Modèles paramétrés"
          note="Pour chaque question : un modèle (paramètres, contraintes, calculs demandés à SymPy). Cochez les questions à faire varier ; les autres sont recopiées telles quelles."
          actions={
            <label className="flex items-center gap-2 text-[13px]">
              <input type="checkbox" checked={weakFirst} onChange={(e) => {
                setWeakFirst(e.target.checked);
                update({ vary: defaultVary(quiz, rows, e.target.checked) });
              }} />
              Prioriser les thèmes faibles{weakTopics.length ? ` (${weakTopics.join(", ")})` : ""}
            </label>
          }
        >
          <TemplatesPanel
            questions={quiz.questions}
            rows={rows}
            vary={vary}
            weakTopics={weakTopics}
            onVary={(n, v) => update({ vary: { ...vary, [n]: v } })}
            onRow={(i, r) => {
              const next = rows.map((x, k) => (k === i ? r : x));
              update({ rows: next, vary: { ...vary, [quiz.questions[i].number]: usable(r) } });
            }}
          />
          <div className="flex flex-wrap items-end gap-4 mt-4">
            <label className="text-[13px] text-muted flex flex-col gap-1">
              Nombre de versions
              <select className={input} value={state.nVersions} onChange={(e) => update({ nVersions: Number(e.target.value) })}>
                {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
            <Button disabled={!!busy || !Object.values(vary).some(Boolean)} onClick={generate}>
              {busy === "generate" ? "Calcul et vérification…" : versions.length ? "Tout régénérer (sauf verrouillées)" : "Générer les versions"}
            </Button>
          </div>
        </Section>
      )}

      {quiz && versions.length > 0 && (
        <Section
          title="4. Versions"
          note="Chaque variante a été calculée et vérifiée par SymPy, avec des réponses « propres ». Verrouillez celles qui vous conviennent avant de tout régénérer."
        >
          <div className="flex gap-2 mb-4 border-b border-line">
            {versions.map((_, k) => (
              <button key={k} onClick={() => setTab(k)}
                className={`px-3 py-2 text-[14px] -mb-px border-b-2 ${tab === k ? "border-accent text-accent font-medium" : "border-transparent text-muted"}`}>
                Version {String.fromCharCode(65 + k)}
              </button>
            ))}
          </div>
          <label className="text-[13px] text-muted flex items-center gap-2 mb-3">
            Titre de la version
            <input className={`${input} w-96`} value={state.titles[tab] ?? ""}
              onChange={(e) => update({ titles: state.titles.map((t, k) => (k === tab ? e.target.value : t)) })} />
          </label>
          {versions[tab]?.questions.map((q, i) => (
            <QuestionCard key={`${tab}-${i}`} q={q}
              canRegenerate={usable(rows[i]) && !!vary[q.number]}
              busy={regenerating === `${tab}-${i}`}
              onRegenerate={() => regenerate(tab, i)}
              onChange={(nq) => setQuestion(tab, i, nq)} />
          ))}
          <div className="border-t border-line pt-4 mt-2">
            <div className="text-[14px] font-medium mb-2">Exporter la version {String.fromCharCode(65 + tab)}</div>
            <div className="flex flex-wrap gap-2">
              {(["sujet", "corrige", "solutions"] as const).map((kind) => {
                const label = { sujet: "Sujet élève", corrige: "Corrigé", solutions: "Solutions détaillées" }[kind];
                return (
                  <div key={kind} className="flex gap-1 items-center border border-line rounded px-2 py-1">
                    <span className="text-[13px] mr-1">{label}</span>
                    <Button variant="quiet" onClick={() => printView(tab, kind)}>PDF</Button>
                    <Button variant="quiet" disabled={!!busy} onClick={() => downloadTex(tab, kind)}>.tex</Button>
                  </div>
                );
              })}
            </div>
            <p className="text-[12px] text-muted mt-2">
              PDF : ouvre une page imprimable (choisir « Enregistrer au format PDF »). .tex : document LaTeX à
              compiler (pdflatex, Overleaf) pour la mise en page LaTeX.
            </p>
          </div>
        </Section>
      )}

      {quiz && versions.length > 0 && (
        <Section title="5. Enregistrer comme rattrapage"
          note="Le quiz généré est conservé. Pour chaque version et chaque classe cochée, un quiz de rattrapage vide (questions et barème, sans notes) est créé et relié au quiz d'origine de la classe.">
          <div className="flex flex-wrap items-end gap-4">
            <label className="text-[13px] text-muted flex flex-col gap-1">
              Nom
              <input className={`${input} w-72`} value={saveTitle} placeholder={quiz.title} onChange={(e) => setSaveTitle(e.target.value)} />
            </label>
            <label className="text-[13px] text-muted flex flex-col gap-1">
              Date prévue
              <input type="date" className={input} value={saveDate} onChange={(e) => setSaveDate(e.target.value)} />
            </label>
            <div className="text-[13px] text-muted">
              Classes
              <div className="flex gap-3 mt-1 text-ink">
                {sources.data?.classes.map((c) => (
                  <label key={c} className="flex items-center gap-1">
                    <input type="checkbox" checked={saveClasses.includes(c)}
                      onChange={(e) => setSaveClasses(e.target.checked ? [...saveClasses, c] : saveClasses.filter((x) => x !== c))} />
                    {c}
                  </label>
                ))}
              </div>
            </div>
            <Button disabled={!!busy} onClick={save}>{busy === "save" ? "Enregistrement…" : "Enregistrer"}</Button>
          </div>
          {!quiz.stored_title && saveClasses.length > 0 && (
            <p className="text-[12px] text-warn mt-2">
              Aucun quiz enregistré n&apos;a été choisi à l&apos;étape 1 : les rattrapages ne seront pas reliés à un quiz
              original (pas de comparaison appariée ni de Rasch original / rattrapage).
            </p>
          )}
        </Section>
      )}

      <Section title="Quiz générés enregistrés"
        note="Une fois les notes d'un rattrapage importées (même titre), chaque question est comparée à la question d'origine avec le modèle de Rasch.">
        {saved.error ? <ErrorBox message={saved.error} /> : <SavedList saved={saved.data ?? []} onReload={saved.reload} onOpen={reopen} />}
      </Section>
    </div>
  );
}
