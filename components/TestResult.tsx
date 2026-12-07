"use client";
// Displays any hypothesis-test result computed by api/stats/tests.py:
// statistic, p-value, effect size with its CI, confidence interval,
// assumption checks and post-hoc comparisons.
import { useState } from "react";
import { postJSON } from "@/lib/api";
import { interval, num, pValue } from "@/lib/format";
import { useSelection } from "./Selection";
import { Button, Draft, Notice, Tag } from "./ui";

export type Check = { name: string; statistic: number | null; p_value: number | null; ok: boolean; note?: string };
export type TestResultData = {
  test: string;
  statistic_name: string;
  statistic: number | null;
  df: number | number[] | null;
  p_value: number | null;
  effect_size: { name: string; value: number | null; ci: (number | null)[]; magnitude: string | null };
  ci: { label: string; estimate: number | null; low: number | null; high: number | null };
  assumptions: Check[];
  fallback_used: boolean;
  conclusion: string;
  warning?: string;
  posthoc?: { pair: string; difference: number | null; low: number | null; high: number | null; p_value: number | null; method: string }[];
  groups?: { name: string; n: number; mean: number | null; sd: number | null; median: number | null; ci_low?: number | null; ci_high?: number | null }[];
};

function dfText(df: TestResultData["df"]) {
  if (df === null || df === undefined) return "";
  return Array.isArray(df) ? ` (ddl = ${df.join(" ; ")})` : ` (ddl = ${num(df, Number.isInteger(df) ? 0 : 1)})`;
}

/** Button that asks the AI to explain a result, and shows the draft. */
export function AiAction({ label, endpoint, body }: { label: string; endpoint: string; body: unknown }) {
  const { meta } = useSelection();
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const enabled = meta?.ai_enabled ?? false;
  return (
    <div className="no-print-draft">
      <Button
        variant="secondary"
        disabled={!enabled || busy}
        title={enabled ? undefined : "Indisponible : clé API non configurée"}
        onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            const r = await postJSON<{ text: string }>(endpoint, body);
            setText(r.text);
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "Rédaction…" : label}
      </Button>
      {error && <p className="text-[13px] text-bad mt-2">{error}</p>}
      {text && <Draft text={text} onClose={() => setText(null)} />}
    </div>
  );
}

export default function TestResult({ r, explain }: { r: TestResultData; explain?: { endpoint: string; body: unknown } }) {
  return (
    <div className="text-[14px]">
      <p className="font-medium mb-3">{r.conclusion}</p>
      {r.warning && <Notice tone="warn">{r.warning}</Notice>}
      <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1.5">
        <dt className="text-muted">Test</dt>
        <dd>
          {r.test}
          {r.fallback_used && <span className="text-muted"> (test non paramétrique : normalité rejetée)</span>}
        </dd>
        <dt className="text-muted">Statistique</dt>
        <dd className="num">
          {r.statistic_name} = {num(r.statistic, 2)}
          {dfText(r.df)}
        </dd>
        <dt className="text-muted">p-valeur</dt>
        <dd className="num">{pValue(r.p_value)}</dd>
        <dt className="text-muted">Taille d&apos;effet</dt>
        <dd className="num">
          {r.effect_size.name} = {num(r.effect_size.value, 2)}, IC 95 % {interval(r.effect_size.ci[0], r.effect_size.ci[1], 2)}
          {r.effect_size.magnitude && <span className="text-muted"> — effet {r.effect_size.magnitude}</span>}
        </dd>
        <dt className="text-muted">Intervalle de confiance</dt>
        <dd className="num">
          {r.ci.label} : {num(r.ci.estimate, 2)}, IC 95 % {interval(r.ci.low, r.ci.high, 2)}
        </dd>
      </dl>

      <h3 className="text-[13px] font-medium text-muted mt-5 mb-1.5">Conditions d&apos;application</h3>
      <ul className="space-y-1">
        {r.assumptions.map((a) => (
          <li key={a.name} className="num">
            <Tag tone={a.ok ? "good" : "warn"}>{a.ok ? "vérifiée" : "non vérifiée"}</Tag>
            {a.name}
            {a.statistic !== null && <span className="text-muted"> — stat. {num(a.statistic, 3)}</span>}
            {a.p_value !== null && <span className="text-muted">, p = {pValue(a.p_value)}</span>}
            {a.note && <span className="text-muted"> — {a.note}</span>}
          </li>
        ))}
      </ul>

      {r.posthoc && r.posthoc.length > 0 && (
        <>
          <h3 className="text-[13px] font-medium text-muted mt-5 mb-1.5">Comparaisons deux à deux ({r.posthoc[0].method})</h3>
          <table className="text-[13.5px]">
            <thead>
              <tr className="text-muted border-b border-line">
                <th className="text-left pr-6 py-1 font-medium">Paire</th>
                <th className="text-right pr-6 font-medium">Écart (pts /20)</th>
                <th className="text-right pr-6 font-medium">IC 95 %</th>
                <th className="text-right font-medium">p ajustée</th>
              </tr>
            </thead>
            <tbody>
              {r.posthoc.map((p) => (
                <tr key={p.pair} className="border-b border-line/60">
                  <td className="pr-6 py-1">{p.pair}</td>
                  <td className="text-right pr-6 num">{num(p.difference, 2)}</td>
                  <td className="text-right pr-6 num">{interval(p.low, p.high, 2)}</td>
                  <td className="text-right num">{pValue(p.p_value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {explain && (
        <div className="mt-5">
          <AiAction label="Expliquer ce résultat" endpoint={explain.endpoint} body={explain.body} />
        </div>
      )}
    </div>
  );
}
