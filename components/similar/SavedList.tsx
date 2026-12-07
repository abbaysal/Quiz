"use client";
// Saved generated quizzes: where they were planned, whether results came in,
// and the Rasch comparison of each version with the original quiz.
import { useState } from "react";
import { postJSON } from "@/lib/api";
import { dateFr, num } from "@/lib/format";
import { Button, Tag } from "@/components/ui";
import type { Saved } from "./types";

export default function SavedList({
  saved,
  onReload,
  onOpen,
}: {
  saved: Saved[];
  onReload: () => void;
  onOpen: (s: Saved) => void;
}) {
  const [busy, setBusy] = useState<number | null>(null);
  if (saved.length === 0) return <p className="text-muted text-sm">Aucun quiz généré enregistré pour l&apos;instant.</p>;

  async function remove(s: Saved) {
    if (!window.confirm(`Supprimer « ${s.title} » ? Les quiz prévus sans notes seront aussi supprimés.`)) return;
    setBusy(s.id);
    try {
      await postJSON(`generator/saved/${s.id}`, {}, "DELETE");
      onReload();
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-4">
      {saved.map((s) => (
        <div key={s.id} className="border border-line rounded p-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{s.title}</span>
            <span className="text-muted text-[13px]">
              créé le {dateFr(s.created_at.slice(0, 10))}
              {s.original_title && <> · à partir de « {s.original_title} »</>}
            </span>
            <div className="ml-auto flex gap-2 no-print">
              <Button variant="secondary" onClick={() => onOpen(s)}>Rouvrir</Button>
              <Button variant="quiet" disabled={busy === s.id} onClick={() => remove(s)}>Supprimer</Button>
            </div>
          </div>
          {s.quizzes.length > 0 && (
            <ul className="mt-2 text-[13px] flex flex-wrap gap-x-4 gap-y-1">
              {s.quizzes.map((q) => (
                <li key={q.quiz_id}>
                  {q.class_name} · {q.title} :{" "}
                  {q.n_scores > 0 ? <Tag tone="good">résultats importés</Tag> : <Tag>en attente des notes</Tag>}
                </li>
              ))}
            </ul>
          )}
          {s.rasch.length === 0 ? (
            s.quizzes.some((q) => q.n_scores > 0) && (
              <p className="text-[13px] text-muted mt-2">
                Comparaison de Rasch indisponible (pas assez de données, ou quiz non relié à son original).
              </p>
            )
          ) : (
            s.rasch.map((e) => (
              <div key={e.rattrapage_title} className="mt-3">
                <p className="text-[14px]">{e.headline}</p>
                <table className="mt-1 text-[13px] num">
                  <thead className="text-muted">
                    <tr>
                      <th className="text-left pr-4 font-normal">Question</th>
                      <th className="text-right pr-4 font-normal">Difficulté original</th>
                      <th className="text-right pr-4 font-normal">Difficulté variante</th>
                      <th className="text-right pr-4 font-normal">Écart (IC 95 %)</th>
                      <th className="text-left font-normal">Verdict</th>
                    </tr>
                  </thead>
                  <tbody>
                    {e.items.map((it) => (
                      <tr key={it.position} className="border-t border-line">
                        <td className="pr-4">{it.original_label}{it.topic ? ` · ${it.topic}` : ""}</td>
                        <td className="text-right pr-4">{num(it.b_original, 2)}</td>
                        <td className="text-right pr-4">{num(it.b_rattrapage, 2)}</td>
                        <td className="text-right pr-4 whitespace-nowrap">
                          {num(it.difference, 2)} ({num(it.ci95[0], 2)} ; {num(it.ci95[1], 2)})
                        </td>
                        <td>{it.flag ? <Tag tone="warn">{it.flag}</Tag> : <span className="text-muted">comparable</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="text-[12px] text-faint mt-1">
                  Difficultés en logits sur l&apos;échelle commune. Une question est signalée si l&apos;écart dépasse
                  0,5 logit et que son intervalle de confiance exclut 0.
                </p>
              </div>
            ))
          )}
        </div>
      ))}
    </div>
  );
}
