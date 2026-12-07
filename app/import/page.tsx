"use client";
// Import page: drop any file -> the server reads it and proposes how to read
// its columns -> the teacher checks the preview and fixes the mapping ->
// nothing is saved until "Enregistrer" is clicked.
import { useEffect, useRef, useState } from "react";
import MappingEditor from "@/components/import/MappingEditor";
import PreviewTree from "@/components/import/PreviewTree";
import type { Mapping, ParseResult, Settings, Validation } from "@/components/import/types";
import { useSelection } from "@/components/Selection";
import { Button, ErrorBox, Notice, PageHeader, Section } from "@/components/ui";
import { postForm, postJSON } from "@/lib/api";

const DOCUMENT_EXT = /\.(pdf|png|jpe?g|webp|gif)$/i;
const input = "border border-line rounded px-2 py-1 text-[13.5px] bg-surface";

const SOURCE_TEXT: Record<ParseResult["mapping_source"], string> = {
  remembered: "Correspondance mémorisée pour ce format de fichier (aucun appel à l'IA).",
  ai: "Correspondance proposée automatiquement : vérifiez chaque colonne avant d'enregistrer.",
  heuristic: "Correspondance devinée par des règles simples : vérifiez chaque colonne avant d'enregistrer.",
};

function DemoAndReset() {
  const { reloadMeta, meta } = useSelection();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const hasData = (meta?.quizzes.length ?? 0) > 0;
  const run = async (fn: () => Promise<string>) => {
    setBusy(true); setError(null); setMessage(null);
    try { setMessage(await fn()); reloadMeta(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Section title="Données de démonstration" note="3 classes de 30 élèves, 8 quiz hebdomadaires et 2 rattrapages, simulés. Les élèves et les notes sont fictifs.">
      <div className="flex flex-wrap gap-3 items-center">
        <Button
          disabled={busy}
          onClick={() => {
            if (hasData && !confirm("Les données actuelles seront remplacées par les données de démonstration. Continuer ?")) return;
            run(async () => {
              const r = await postJSON<{ classes: number; students: number; quizzes: number }>("demo");
              return `Données de démonstration chargées : ${r.classes} classes, ${r.students} élèves, ${r.quizzes} quiz.`;
            });
          }}
        >
          Charger les données de démonstration
        </Button>
        <Button
          variant="secondary"
          disabled={busy || !hasData}
          onClick={() => {
            if (!confirm("Supprimer définitivement toutes les classes, tous les élèves et toutes les notes ?")) return;
            run(async () => { await postJSON("data", {}, "DELETE"); return "Toutes les données ont été supprimées."; });
          }}
        >
          Supprimer toutes les données
        </Button>
        {busy && <span className="text-sm text-muted">En cours…</span>}
      </div>
      {message && <p className="text-[13.5px] text-good mt-3">{message}</p>}
      {error && <p className="text-[13.5px] text-bad mt-3">{error}</p>}
    </Section>
  );
}

export default function ImportPage() {
  const { meta, reloadMeta } = useSelection();
  const aiEnabled = meta?.ai_enabled ?? false;
  const fileInput = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [useAi, setUseAi] = useState(true);
  const [documentsOk, setDocumentsOk] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [parsed, setParsed] = useState<ParseResult | null>(null);
  const [mapping, setMapping] = useState<Mapping | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [validation, setValidation] = useState<Validation | null>(null);
  const [remember, setRemember] = useState(true);
  const [saved, setSaved] = useState<string | null>(null);
  const isDocument = !!file && DOCUMENT_EXT.test(file.name);

  const state = () => ({ filename: parsed!.filename, tables: parsed!.tables, mapping, settings, signature: parsed!.signature, remember });

  // Re-run the (deterministic, Python) checks each time the teacher changes something.
  useEffect(() => {
    if (!parsed || !mapping || !settings) return;
    const timer = setTimeout(() => {
      postJSON<Validation>("import/validate", state()).then(setValidation).catch((e: Error) => setError(e.message));
    }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mapping, settings]);

  const analyse = async () => {
    if (!file) return;
    setBusy("Lecture du fichier…"); setError(null); setSaved(null); setParsed(null); setValidation(null);
    const form = new FormData();
    form.append("file", file);
    form.append("use_ai", String(aiEnabled && useAi));
    form.append("documents_ok", String(documentsOk));
    try {
      const r = await postForm<ParseResult>("import/parse", form);
      setParsed(r); setMapping(r.mapping); setSettings(r.settings); setValidation(r.validation);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const commit = async () => {
    setBusy("Enregistrement…"); setError(null);
    try {
      const r = await postJSON<{ quizzes: number; students_created: number; students_matched: number; scores: number }>("import/commit", state());
      const skipped = validation?.summary.skipped ?? 0;
      setSaved(`Enregistré : ${r.quizzes} quiz, ${r.scores} notes, ${r.students_matched} élève(s) reconnu(s), ${r.students_created} nouvel(s) élève(s).`
        + (skipped ? ` ${skipped} quiz déjà importé(s) ignoré(s).` : ""));
      setParsed(null); setMapping(null); setSettings(null); setValidation(null); setFile(null);
      reloadMeta();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const pick = (f: File | null) => { setFile(f); setParsed(null); setValidation(null); setSaved(null); setError(null); };
  const issues = validation?.issues ?? [];
  const general = issues.filter((i) => i.row === null);
  const cellIssues = issues.filter((i) => i.row !== null);

  return (
    <>
      <PageHeader printable={false} title="Importer des notes" subtitle="Un seul dépôt pour tous les fichiers : Excel ou CSV (toute disposition, plusieurs feuilles), PDF ou photo d'une feuille de notes." />
      {saved && <Notice>{saved}</Notice>}
      {error && <ErrorBox message={error} />}

      <Section title="1. Choisir le fichier">
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); pick(e.dataTransfer.files[0] ?? null); }}
          onClick={() => fileInput.current?.click()}
          className={`border border-dashed rounded px-6 py-10 text-center cursor-pointer ${dragging ? "border-accent bg-accent-soft" : "border-line bg-paper"}`}
        >
          <input
            ref={fileInput} type="file" className="hidden"
            accept=".xlsx,.xlsm,.csv,.txt,.pdf,.png,.jpg,.jpeg,.webp,.gif"
            onChange={(e) => pick(e.target.files?.[0] ?? null)}
          />
          {file ? (
            <p className="text-[14px]"><b>{file.name}</b> <span className="text-muted">({Math.round(file.size / 1024)} Ko) — cliquez pour en choisir un autre</span></p>
          ) : (
            <p className="text-[14px] text-muted">Déposez un fichier ici ou cliquez pour le choisir (4 Mo maximum).</p>
          )}
        </div>

        <div className="mt-4 space-y-2 text-[13.5px]">
          <label className={`flex items-start gap-2 ${aiEnabled ? "" : "text-faint"}`}>
            <input type="checkbox" className="mt-1" disabled={!aiEnabled} checked={aiEnabled && useAi} onChange={(e) => setUseAi(e.target.checked)} />
            <span>
              Proposer la correspondance des colonnes avec Claude.{" "}
              <span className="text-muted">
                Seuls les en-têtes et quelques lignes sont envoyés, les noms d&apos;élèves remplacés par des étiquettes.
                {aiEnabled ? "" : " (Indisponible : clé API non configurée ; la correspondance est devinée par règles simples.)"}
              </span>
            </span>
          </label>
          {isDocument && (
            <label className="flex items-start gap-2">
              <input type="checkbox" className="mt-1" checked={documentsOk} onChange={(e) => setDocumentsOk(e.target.checked)} disabled={!aiEnabled} />
              <span>
                Pour lire un PDF ou une photo, l&apos;image entière est envoyée à Claude, <b>y compris les noms visibles</b>. Je l&apos;accepte pour ce fichier.
                {!aiEnabled && <span className="text-bad"> Lecture des PDF et photos indisponible sans clé API : saisissez les notes dans un tableur.</span>}
              </span>
            </label>
          )}
        </div>
        <div className="mt-4 flex items-center gap-3">
          <Button disabled={!file || !!busy || (isDocument && !(aiEnabled && documentsOk))} onClick={analyse}>Importer</Button>
          {busy && <span className="text-sm text-muted">{busy}</span>}
        </div>
      </Section>

      {parsed && mapping && settings && validation && (
        <>
          <Notice tone={parsed.mapping_source === "remembered" ? "info" : "warn"}>
            {SOURCE_TEXT[parsed.mapping_source]}
            {parsed.notes.map((n) => <span key={n} className="block mt-1">{n}</span>)}
          </Notice>

          {mapping.layout === "per_quiz" ? (
            <Section title="2. Les quiz">
              <p className="text-[13.5px] text-muted">
                Carnet de notes : chaque colonne de notes est un quiz. Leur titre, leur date et leur barème se règlent à
                l&apos;étape 3.
              </p>
            </Section>
          ) : (
          <Section title="2. Le quiz">
            <div className="grid md:grid-cols-4 gap-4 text-[13.5px]">
              <label className="flex flex-col gap-1 md:col-span-2">
                <span className="text-muted">Titre (identique pour toutes les classes qui ont passé ce quiz)</span>
                <input className={input} value={settings.quiz_title ?? ""} onChange={(e) => setSettings({ ...settings, quiz_title: e.target.value || null })} />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-muted">Date</span>
                <input type="date" className={input} value={settings.quiz_date ?? ""} onChange={(e) => setSettings({ ...settings, quiz_date: e.target.value || null })} />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-muted">Type</span>
                <select className={input} value={settings.quiz_kind} onChange={(e) => setSettings({ ...settings, quiz_kind: e.target.value as Settings["quiz_kind"] })}>
                  <option value="original">Quiz</option>
                  <option value="rattrapage">Rattrapage</option>
                </select>
              </label>
              {settings.quiz_kind === "rattrapage" && (
                <label className="flex flex-col gap-1 md:col-span-2">
                  <span className="text-muted">Rattrapage du quiz</span>
                  <select className={input} value={settings.original_title ?? ""} onChange={(e) => setSettings({ ...settings, original_title: e.target.value || null })}>
                    <option value="">— non relié —</option>
                    {parsed.original_titles.map((t) => <option key={t}>{t}</option>)}
                  </select>
                  {validation.suggested_original_title && !settings.original_title && (
                    <Button variant="quiet" className="self-start px-0" onClick={() => setSettings({ ...settings, original_title: validation.suggested_original_title })}>
                      Suggestion : « {validation.suggested_original_title} » — utiliser
                    </Button>
                  )}
                </label>
              )}
            </div>
          </Section>
          )}

          <Section title="3. Lecture des colonnes" note="Chaque modification relance les vérifications.">
            <MappingEditor
              mapping={mapping} tables={parsed.tables}
              knownClasses={parsed.known_classes} knownTopics={parsed.known_topics}
              originalTitles={parsed.original_titles}
              observedMax={validation.max_points}
              onChange={setMapping}
            />
          </Section>

          <Section
            title="4. Vérifications"
            note={`${validation.summary.errors} erreur(s), ${validation.summary.warnings} avertissement(s). Les erreurs empêchent l'enregistrement ; les avertissements sont à confirmer.`}
          >
            {issues.length === 0 && <p className="text-[13.5px] text-good">Aucun problème détecté.</p>}
            <ul className="space-y-1 text-[13.5px]">
              {general.map((i, k) => (
                <li key={k} className={i.level === "error" ? "text-bad" : i.level === "warning" ? "text-warn" : "text-muted"}>
                  {i.level === "error" ? "Erreur" : i.level === "warning" ? "À vérifier" : "Info"} — {i.message}
                </li>
              ))}
            </ul>
            {cellIssues.length > 0 && (
              <details className="mt-3 text-[13.5px]" open={cellIssues.length <= 12}>
                <summary className="cursor-pointer text-muted">{cellIssues.length} problème(s) sur des cases précises (surlignées dans l&apos;aperçu)</summary>
                <ul className="mt-2 space-y-1">
                  {cellIssues.map((i, k) => (
                    <li key={k} className={i.level === "error" ? "text-bad" : "text-warn"}>
                      Feuille « {i.sheet} », ligne {i.row}{i.column ? `, ${i.column}` : ""}
                      {i.student ? ` (${i.student})` : ""} : {i.message}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </Section>

          <Section
            title="5. Aperçu de ce qui sera enregistré"
            note={mapping.layout === "per_quiz"
              ? "Classe → élèves × quiz. Survolez une case surlignée pour voir le problème."
              : "Classe → quiz → questions → élèves. Survolez une case surlignée pour voir le problème."}
          >
            {/* Names from the teacher's own file are shown here so the reading can be checked; they never go to the AI. */}
            <PreviewTree validation={validation} perQuiz={mapping.layout === "per_quiz"} />
            <div className="mt-5 flex flex-wrap items-center gap-4 border-t border-line pt-4">
              <Button disabled={!validation.can_commit || !!busy} onClick={commit}>Enregistrer</Button>
              <label className="flex items-center gap-2 text-[13.5px]">
                <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} disabled={!parsed.signature} />
                Mémoriser cette lecture pour les prochains fichiers de même format
              </label>
              {!validation.can_commit && <span className="text-[13px] text-bad">Corrigez les erreurs pour pouvoir enregistrer.</span>}
            </div>
          </Section>
        </>
      )}

      <DemoAndReset />
    </>
  );
}
