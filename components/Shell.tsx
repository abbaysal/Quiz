"use client";
// Page frame: sidebar navigation on the left, global class/quiz selectors on top.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { SelectionProvider, useSelection } from "./Selection";
import { dateFr } from "@/lib/format";

const NAV = [
  { href: "/import", label: "Importer" },
  { href: "/overview", label: "Vue d'ensemble" },
  { href: "/questions", label: "Questions" },
  { href: "/comparisons", label: "Comparaisons" },
  { href: "/evolution", label: "Évolution" },
  { href: "/rasch", label: "Modèle de Rasch" },
  { href: "/rattrapage", label: "Rattrapage" },
];

function Sidebar() {
  const path = usePathname();
  return (
    <nav className="no-print w-56 shrink-0 border-r border-line bg-surface min-h-screen sticky top-0 self-start h-screen flex flex-col">
      <div className="px-5 pt-6 pb-5 border-b border-line">
        <div className="text-[15px] font-semibold text-ink">Analyse des quiz</div>
        <div className="text-xs text-muted mt-0.5">Mathématiques · Terminale</div>
      </div>
      <ul className="py-3 flex-1">
        {NAV.map((item) => {
          const active = path === item.href || path.startsWith(item.href + "/");
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                className={`block px-5 py-2 text-[14px] border-l-2 ${
                  active
                    ? "border-accent text-accent font-medium bg-accent-soft"
                    : "border-transparent text-ink hover:bg-paper"
                }`}
              >
                {item.label}
              </Link>
            </li>
          );
        })}
        <li>
          <span
            className="block px-5 py-2 text-[14px] text-faint cursor-not-allowed border-l-2 border-transparent"
            title="Disponible en phase 2"
            aria-disabled="true"
          >
            Questions similaires
            <span className="block text-[11px]">phase 2</span>
          </span>
        </li>
      </ul>
      <form action="/auth/logout" method="post" className="px-5 py-4 border-t border-line">
        <button className="text-xs text-muted hover:text-ink">Se déconnecter</button>
      </form>
    </nav>
  );
}

function TopBar() {
  const { meta, classId, setClassId, quizTitle, setQuizTitle, quizTitles, showNames, setShowNames } = useSelection();
  const originals = quizTitles.filter((q) => q.kind === "original");
  const retakes = quizTitles.filter((q) => q.kind === "rattrapage");
  return (
    <div className="no-print border-b border-line bg-surface px-8 py-3 flex flex-wrap items-center gap-6 text-sm">
      <label className="flex items-center gap-2">
        <span className="text-muted">Classe</span>
        <select
          className="border border-line rounded px-2 py-1 bg-surface"
          value={classId ?? ""}
          onChange={(e) => setClassId(e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">Toutes les classes</option>
          {meta?.classes.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <label className="flex items-center gap-2">
        <span className="text-muted">Quiz</span>
        <select
          className="border border-line rounded px-2 py-1 bg-surface max-w-[22rem]"
          value={quizTitle ?? ""}
          onChange={(e) => setQuizTitle(e.target.value || null)}
        >
          <option value="">Le plus récent</option>
          {originals.length > 0 && (
            <optgroup label="Quiz">
              {originals.map((q) => (
                <option key={q.title} value={q.title}>
                  {q.title} ({dateFr(q.date)})
                </option>
              ))}
            </optgroup>
          )}
          {retakes.length > 0 && (
            <optgroup label="Rattrapages">
              {retakes.map((q) => (
                <option key={q.title} value={q.title}>
                  {q.title} ({dateFr(q.date)})
                </option>
              ))}
            </optgroup>
          )}
        </select>
      </label>
      <label className="flex items-center gap-2 ml-auto text-muted">
        <input type="checkbox" checked={showNames} onChange={(e) => setShowNames(e.target.checked)} />
        Afficher les noms
      </label>
    </div>
  );
}

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  if (path.startsWith("/login")) return <>{children}</>;
  return (
    <SelectionProvider>
      <div className="flex min-h-screen">
        <Sidebar />
        <div className="flex-1 min-w-0">
          <TopBar />
          <main className="print-full px-8 py-8 max-w-[1200px]">{children}</main>
        </div>
      </div>
    </SelectionProvider>
  );
}
