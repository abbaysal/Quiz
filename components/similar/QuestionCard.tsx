"use client";
// One question of one generated version: text, answer, worked solution,
// verification status, difficulty compared with the original, and the
// teacher's actions (regenerate, lock, edit the text).
import { useState } from "react";
import { Button, Tag } from "@/components/ui";
import Markup from "./Markup";
import type { VersionQuestion } from "./types";

export default function QuestionCard({
  q,
  canRegenerate,
  busy,
  onRegenerate,
  onChange,
}: {
  q: VersionQuestion;
  canRegenerate: boolean;
  busy: boolean;
  onRegenerate: () => void;
  onChange: (q: VersionQuestion) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [showSteps, setShowSteps] = useState(false);
  const area = "w-full border border-line rounded px-2 py-1 text-[13px] font-mono";
  const allVerified = q.parts.every((p) => p.verified);
  const d = q.difficulty;

  return (
    <div className={`border rounded p-4 mb-3 ${q.locked ? "border-accent bg-accent-soft/40" : "border-line"}`}>
      <div className="flex flex-wrap items-center gap-2 mb-2">
        <span className="font-semibold">{q.title || `Exercice ${q.number}`}</span>
        {q.points !== null && <span className="text-muted text-[13px]">{q.points} pt</span>}
        {q.topic && <Tag>{q.topic}</Tag>}
        {q.source === "variant" ? <Tag tone="good">Nouvelle variante</Tag> : <Tag>Question d&apos;origine</Tag>}
        {q.edited ? (
          <Tag tone="warn">Texte modifié : réponse non revérifiée</Tag>
        ) : allVerified ? (
          <Tag tone="good">Réponses vérifiées par SymPy</Tag>
        ) : (
          <Tag tone="warn">Réponse(s) à rédiger</Tag>
        )}
        {q.locked && <Tag tone="good">Verrouillée</Tag>}
        <div className="ml-auto flex gap-1 no-print">
          {canRegenerate && (
            <Button variant="secondary" disabled={busy || q.locked} onClick={onRegenerate}>
              {busy ? "…" : "Régénérer"}
            </Button>
          )}
          <Button variant="secondary" onClick={() => onChange({ ...q, locked: !q.locked })}>
            {q.locked ? "Déverrouiller" : "Verrouiller"}
          </Button>
          <Button variant="secondary" onClick={() => setEditing(!editing)}>
            {editing ? "Terminer" : "Modifier le texte"}
          </Button>
        </div>
      </div>
      {q.note && <p className="text-[13px] text-warn mb-2">{q.note}</p>}

      {editing ? (
        <div className="space-y-2">
          <label className="block text-[12px] text-muted">
            Introduction
            <textarea className={area} rows={2} value={q.intro}
              onChange={(e) => onChange({ ...q, intro: e.target.value, edited: true })} />
          </label>
          {q.parts.map((p, j) => (
            <div key={j} className="grid grid-cols-2 gap-2">
              <label className="text-[12px] text-muted">
                {p.label ? `${p.label})` : "Énoncé"}
                <textarea className={area} rows={2} value={p.text}
                  onChange={(e) => {
                    const parts = q.parts.map((x, k) => (k === j ? { ...x, text: e.target.value } : x));
                    onChange({ ...q, parts, edited: true });
                  }} />
              </label>
              <label className="text-[12px] text-muted">
                Réponse
                <textarea className={area} rows={2} value={p.answer}
                  onChange={(e) => {
                    const parts = q.parts.map((x, k) => (k === j ? { ...x, answer: e.target.value } : x));
                    onChange({ ...q, parts, edited: true });
                  }} />
              </label>
            </div>
          ))}
          <p className="text-[12px] text-muted">Mathématiques entre $…$ (LaTeX). Une ligne vide sépare les paragraphes.</p>
        </div>
      ) : (
        <div className="grid md:grid-cols-[3fr_2fr] gap-4">
          <div>
            {q.intro && <Markup text={q.intro} className="mb-1" />}
            {q.parts.map((p, j) => (
              <div key={j} className="flex gap-2 mt-1">
                {p.label && <span className="shrink-0">{p.label})</span>}
                <Markup text={p.text} />
              </div>
            ))}
          </div>
          <div className="text-[14px] border-l border-line pl-4">
            <div className="text-[12px] text-muted mb-1">Réponses</div>
            {q.parts.map((p, j) => (
              <div key={j} className="flex gap-2">
                {p.label && <span className="shrink-0 text-muted">{p.label})</span>}
                <Markup text={p.answer || "À rédiger."} />
              </div>
            ))}
            {q.parts.some((p) => p.steps.length > 0) && (
              <button className="text-accent text-[13px] mt-1 no-print" onClick={() => setShowSteps(!showSteps)}>
                {showSteps ? "Masquer la solution détaillée" : "Voir la solution détaillée"}
              </button>
            )}
            {showSteps &&
              q.parts.map((p, j) => (
                <div key={j} className="mt-1 text-[13px]">
                  {p.label && q.parts.length > 1 && <div className="text-muted">{p.label})</div>}
                  <ul className="list-[circle] pl-5">
                    {p.steps.map((s, k) => (
                      <li key={k}>
                        <Markup text={s} />
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
          </div>
        </div>
      )}

      {d && (
        <p className="text-[12px] text-muted mt-2 num">
          Difficulté : {d.steps} étape(s) de résolution (original : {d.original_steps}) · taille des nombres{" "}
          {d.size} (original : {d.original_size})
          {d.flag && <span className="text-warn"> — {d.flag}</span>}
          {q.values && (
            <span className="text-faint">
              {" "}
              · paramètres {Object.entries(q.values).map(([k, v]) => `${k} = ${v}`).join(", ")}
            </span>
          )}
        </p>
      )}
    </div>
  );
}
