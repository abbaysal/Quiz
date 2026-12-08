"use client";
// One exercise (or the theorem of a sub-topic) of the class manual, as cut
// out of its page: shown at the size of the printed page.
import { imageUrl, type Exercise } from "./data";

export function ManualImage({ path, width, alt, scale = 0.5 }: { path: string; width?: number; alt: string; scale?: number }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={imageUrl(path)} alt={alt} loading="lazy" className="manual-img block max-w-full h-auto rounded"
      style={width ? { width: Math.round(width * scale) } : undefined} />
  );
}

export function ExerciseCard({ e, caption, selected, onToggle, scale }: {
  e: Exercise;
  caption?: string;
  selected?: boolean;
  onToggle?: () => void;
  scale?: number;
}) {
  const body = (
    <>
      <div className="flex items-center gap-2 mb-2 text-[13px]">
        {onToggle && <input type="checkbox" checked={!!selected} onChange={onToggle} onClick={(ev) => ev.stopPropagation()} aria-label={`Choisir l'exercice ${e.number}`} />}
        <span className="font-medium text-ink">Exercice {e.number}</span>
        <span className="text-muted">{caption ?? `${e.subsection ?? e.section} · p. ${e.page}`}</span>
      </div>
      <div className="overflow-x-auto">
        <ManualImage path={e.image} width={e.width} scale={scale} alt={`Exercice ${e.number} : ${e.text.slice(0, 160)}`} />
      </div>
    </>
  );
  const cls = `rounded-lg border p-3 bg-surface ${selected ? "border-accent ring-1 ring-accent" : "border-line"}`;
  return onToggle ? (
    <div className={`${cls} cursor-pointer`} onClick={onToggle} role="button" aria-pressed={!!selected}>{body}</div>
  ) : (
    <div id={`ex-${e.id}`} className={`${cls} scroll-mt-20`}>{body}</div>
  );
}
