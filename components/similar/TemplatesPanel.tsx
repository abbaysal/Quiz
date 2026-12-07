"use client";
// Step 3: what the program understood of each question, and which
// questions to vary.
import { useState } from "react";
import { postJSON } from "@/lib/api";
import { Button, Tag } from "@/components/ui";
import Markup from "./Markup";
import type { QuizQuestion, TemplateRow } from "./types";

const STATUS: Record<TemplateRow["status"], { label: string; tone: "good" | "warn" | "bad" | "neutral" }> = {
  ok: { label: "Paramétrable", tone: "good" },
  to_check: { label: "À vérifier", tone: "warn" },
  not_templatable: { label: "Non paramétrable", tone: "neutral" },
  error: { label: "Modèle refusé", tone: "bad" },
};

export function usable(r: TemplateRow | undefined): boolean {
  return !!r && (r.status === "ok" || r.status === "to_check");
}

function Row({
  q,
  row,
  vary,
  weak,
  onVary,
  onRow,
}: {
  q: QuizQuestion;
  row: TemplateRow | undefined;
  vary: boolean;
  weak: boolean;
  onVary: (v: boolean) => void;
  onRow: (r: TemplateRow) => void;
}) {
  const [open, setOpen] = useState(false);
  const [json, setJson] = useState("");
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const status = row ? STATUS[row.status] : STATUS.error;

  async function recheck() {
    setChecking(true);
    setError(null);
    try {
      const template = JSON.parse(json);
      onRow(await postJSON<TemplateRow>("generator/check", { quiz_question: q, template }));
    } catch (e) {
      setError(e instanceof SyntaxError ? "JSON invalide." : (e as Error).message);
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="border border-line rounded p-3 mb-2">
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={vary} disabled={!usable(row)} onChange={(e) => onVary(e.target.checked)} />
          <span className="font-medium">{q.title || `Question ${q.number}`}</span>
        </label>
        {q.topic && <Tag>{q.topic}</Tag>}
        {weak && <Tag tone="warn">thème faible</Tag>}
        <Tag tone={status.tone}>{status.label}</Tag>
        <button className="ml-auto text-accent text-[13px]" onClick={() => {
          setOpen(!open);
          if (!json && row?.template) setJson(JSON.stringify(row.template, null, 2));
        }}>
          {open ? "Masquer le détail" : "Voir le détail"}
        </button>
      </div>
      {row?.message && <p className="text-[13px] text-muted mt-1">{row.message}</p>}
      {open && (
        <div className="mt-3 space-y-3">
          <div className="grid md:grid-cols-2 gap-3 text-[14px]">
            <div className="bg-paper rounded p-3">
              <div className="text-[12px] text-muted mb-1">Énoncé d&apos;origine</div>
              {q.intro && <Markup text={q.intro} />}
              {q.parts.map((p, j) => (
                <div key={j} className="flex gap-2 mt-1">
                  {p.label && <span>{p.label})</span>}
                  <Markup text={p.text} />
                </div>
              ))}
            </div>
            <div className="bg-paper rounded p-3">
              <div className="text-[12px] text-muted mb-1">
                Relu par le programme (modèle + valeurs d&apos;origine), avec les réponses calculées par SymPy
              </div>
              {row?.original ? (
                <>
                  {row.original.intro && <Markup text={row.original.intro} />}
                  {row.original.parts.map((p, j) => (
                    <div key={j} className="mt-1">
                      <div className="flex gap-2">
                        {p.label && <span>{p.label})</span>}
                        <Markup text={p.text} />
                      </div>
                      <div className="flex gap-2 text-good text-[13px] pl-4">
                        → <Markup text={p.answer || "À rédiger."} />
                      </div>
                    </div>
                  ))}
                </>
              ) : (
                <p className="text-muted text-[13px]">Pas de relecture possible.</p>
              )}
            </div>
          </div>
          {row?.template && (
            <details>
              <summary className="text-[13px] text-accent cursor-pointer">Modifier le modèle (avancé)</summary>
              <p className="text-[12px] text-muted my-1">
                Paramètres, contraintes et calculs demandés à SymPy. Après modification, le modèle est revérifié
                (aucun appel à l&apos;IA).
              </p>
              <textarea className="w-full border border-line rounded p-2 font-mono text-[12px]" rows={14} value={json}
                onChange={(e) => setJson(e.target.value)} />
              <div className="flex items-center gap-3">
                <Button variant="secondary" disabled={checking} onClick={recheck}>
                  {checking ? "Vérification…" : "Revérifier le modèle"}
                </Button>
                {error && <span className="text-bad text-[13px]">{error}</span>}
              </div>
            </details>
          )}
        </div>
      )}
    </div>
  );
}

export default function TemplatesPanel({
  questions,
  rows,
  vary,
  weakTopics,
  onVary,
  onRow,
}: {
  questions: QuizQuestion[];
  rows: TemplateRow[];
  vary: Record<string, boolean>;
  weakTopics: string[];
  onVary: (number: string, v: boolean) => void;
  onRow: (i: number, r: TemplateRow) => void;
}) {
  const weak = new Set(weakTopics.map((t) => t.toLowerCase()));
  return (
    <div>
      {questions.map((q, i) => (
        <Row key={i} q={q} row={rows[i]} vary={!!vary[q.number]} weak={!!q.topic && weak.has(q.topic.toLowerCase())}
          onVary={(v) => onVary(q.number, v)} onRow={(r) => onRow(i, r)} />
      ))}
    </div>
  );
}
