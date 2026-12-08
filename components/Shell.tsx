"use client";
// Page frame: sidebar navigation (grouped by task) on the left, the class /
// quiz filters on top of the analysis pages only, and the theme toggle.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { SelectionProvider, useSelection } from "./Selection";
import { dateFr } from "@/lib/format";
import { useThemeMode, type ThemeMode } from "@/lib/theme";
import QuickSearch from "./QuickSearch";

// Simple 24x24 stroke icons (drawn here, no icon library).
const ICONS: Record<string, React.ReactNode> = {
  upload: <path d="M12 15V4m0 0L7.5 8.5M12 4l4.5 4.5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />,
  overview: <path d="M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z" />,
  questions: <path d="M9.1 9a3 3 0 1 1 4.2 2.7c-.8.4-1.3 1.1-1.3 2v.3M12 17.5v.01M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18z" />,
  compare: <path d="M5 20V10M10 20V4M15 20v-7M20 20V8" />,
  trend: <path d="M3 17l6-6 4 4 8-8M15 7h6v6" />,
  rasch: <path d="M3 20c3 0 4-3 5-7s2-9 4-9 3 5 4 9 2 7 5 7" />,
  retake: <path d="M4 12a8 8 0 0 1 13.7-5.6L20 9M20 4v5h-5M20 12a8 8 0 0 1-13.7 5.6L4 15M4 20v-5h5" />,
  create: <path d="M12 3l1.9 4.6L18.5 9l-4.6 1.9L12 15.5l-1.9-4.6L5.5 9l4.6-1.4zM18 15l.9 2.1L21 18l-2.1.9L18 21l-.9-2.1L15 18l2.1-.9z" />,
  sun: <path d="M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />,
  moon: <path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" />,
  auto: <path d="M4 5h16v11H4zM8 20h8M12 16v4" />,
  logout: <path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10" />,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  students: <path d="M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1M16 3.5a4 4 0 0 1 0 7.5M22 21v-1a6 6 0 0 0-4-5.6" />,
  distribution: <path d="M3 20h18M5 20v-4M8 20v-8M11 20V7M14 20V5M17 20v-7M20 20v-3" />,
  home: <path d="M4 11l8-7 8 7M6 9.5V20h4.5v-5.5h3V20H18V9.5" />,
  book: <path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5zM5 19.5A1.5 1.5 0 0 0 6.5 21H19M9 7h6M9 10.5h4" />,
  list: <path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01" />,
};

export function Icon({ name, className = "w-[18px] h-[18px]" }: { name: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      {ICONS[name]}
    </svg>
  );
}

type NavItem = { href: string; label: string; icon: string; hint: string };
const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Données",
    items: [
      { href: "/", label: "Accueil", icon: "home", hint: "Le dernier quiz, les élèves à surveiller, les thèmes à revoir" },
      { href: "/import", label: "Importer des notes", icon: "upload", hint: "Fichier Excel, CSV ou PDF des notes" },
      { href: "/quizzes", label: "Quiz et thèmes", icon: "list", hint: "Les quiz dans l'ordre et le thème (chapitre du manuel) de chacun" },
    ],
  },
  {
    group: "Analyse",
    items: [
      { href: "/overview", label: "Vue d'ensemble", icon: "overview", hint: "Résultats d'un quiz, élèves à risque" },
      { href: "/students", label: "Élèves et notes", icon: "students", hint: "Les notes de chaque élève, son rang et sa progression" },
      { href: "/distributions", label: "Distributions", icon: "distribution", hint: "Répartition des notes : histogrammes, densité, mentions" },
      { href: "/questions", label: "Questions", icon: "questions", hint: "Difficulté et qualité de chaque question" },
      { href: "/comparisons", label: "Comparaisons", icon: "compare", hint: "Classes et thèmes comparés" },
      { href: "/evolution", label: "Évolution", icon: "trend", hint: "Progression au fil des quiz" },
      { href: "/rasch", label: "Modèle de Rasch", icon: "rasch", hint: "Niveau des élèves et des questions sur une même échelle" },
    ],
  },
  {
    group: "Rattrapage",
    items: [
      { href: "/rattrapage", label: "Thèmes à retravailler", icon: "retake", hint: "Les thèmes les moins réussis et les élèves concernés" },
      { href: "/similar", label: "Créer un quiz", icon: "create", hint: "Rattrapage d'un quiz (questions similaires) ou nouveau quiz depuis le manuel" },
      { href: "/manual", label: "Manuel", icon: "book", hint: "Le manuel découpé en sous-thèmes et exercices" },
    ],
  },
];

/** Which filters change what each page shows (the others are hidden there). */
const PAGE_FILTERS: Record<string, { cls: boolean; quiz: boolean; note?: string }> = {
  "/overview": { cls: true, quiz: true },
  "/students": { cls: true, quiz: false },
  "/distributions": { cls: true, quiz: true },
  "/questions": { cls: true, quiz: true },
  "/comparisons": { cls: true, quiz: true },
  "/evolution": { cls: true, quiz: false, note: "Tous les quiz originaux du trimestre" },
  "/rasch": { cls: false, quiz: false, note: "Toutes les classes et tous les quiz ensemble (le modèle a besoin de beaucoup de réponses)." },
  "/rattrapage": { cls: true, quiz: false },
};
const FILTERED = Object.keys(PAGE_FILTERS);

function ThemeToggle() {
  const [mode, setMode] = useThemeMode();
  const options: { value: ThemeMode; icon: string; label: string }[] = [
    { value: "light", icon: "sun", label: "Clair" },
    { value: "dark", icon: "moon", label: "Sombre" },
    { value: "auto", icon: "auto", label: "Auto" },
  ];
  return (
    <div className="flex rounded-lg bg-paper p-0.5 border border-line" role="radiogroup" aria-label="Thème">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={mode === o.value}
          title={o.value === "auto" ? "Suivre le réglage de l'ordinateur" : `Thème ${o.label.toLowerCase()}`}
          onClick={() => setMode(o.value)}
          className={`flex-1 flex items-center justify-center gap-1 rounded-md py-1 text-[12px] transition-colors ${
            mode === o.value ? "bg-surface text-ink shadow-[var(--shadow-card)]" : "text-muted hover:text-ink"
          }`}
        >
          <Icon name={o.icon} className="w-[14px] h-[14px]" />
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Sidebar({ open, onNavigate }: { open: boolean; onNavigate: () => void }) {
  const path = usePathname();
  return (
    <nav
      className={`no-print w-60 shrink-0 border-r border-line bg-surface h-screen flex flex-col fixed md:sticky top-0 z-30 transition-transform md:translate-x-0 ${
        open ? "translate-x-0 shadow-xl" : "-translate-x-full"
      }`}
    >
      <div className="px-5 pt-5 pb-4 flex items-center gap-3">
        <div className="w-9 h-9 rounded-lg bg-accent text-on-accent flex items-center justify-center font-semibold text-[15px]">∑</div>
        <div>
          <div className="text-[15px] font-semibold text-ink leading-tight">Analyse des quiz</div>
          <div className="text-[12px] text-muted">Mathématiques · Terminale</div>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto px-3 pb-3">
        {NAV.map((g) => (
          <div key={g.group} className="mt-4">
            <div className="px-3 mb-1 text-[11px] font-medium uppercase tracking-wider text-faint">{g.group}</div>
            <ul className="space-y-0.5">
              {g.items.map((item) => {
                const active = path === item.href || path.startsWith(item.href + "/");
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      title={item.hint}
                      onClick={onNavigate}
                      className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-[14px] transition-colors ${
                        active ? "bg-accent-soft text-accent font-medium" : "text-ink/85 hover:bg-paper hover:text-ink"
                      }`}
                    >
                      <Icon name={item.icon} className={`w-[18px] h-[18px] ${active ? "" : "text-muted"}`} />
                      {item.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      <div className="px-4 py-4 border-t border-line space-y-3">
        <ThemeToggle />
        <form action="/auth/logout" method="post">
          <button className="flex items-center gap-2 text-[13px] text-muted hover:text-ink">
            <Icon name="logout" className="w-[16px] h-[16px]" />
            Se déconnecter
          </button>
        </form>
      </div>
    </nav>
  );
}

function Filters({ cls, quiz, note }: { cls: boolean; quiz: boolean; note?: string }) {
  const { meta, classId, setClassId, quizTitle, setQuizTitle, quizTitles, showNames, setShowNames } = useSelection();
  const originals = quizTitles.filter((q) => q.kind === "original");
  const retakes = quizTitles.filter((q) => q.kind === "rattrapage");
  const select = "border rounded-lg px-2.5 py-1.5 text-[13.5px]";
  // Step through the quizzes in date order ("le plus récent" = the last original quiz).
  const ordered = quizTitles.map((q) => q.title);
  const current = quizTitle ?? originals[originals.length - 1]?.title ?? null;
  const i = current ? ordered.indexOf(current) : -1;
  const step = (d: number) => {
    const t = ordered[i + d];
    if (t) setQuizTitle(t);
  };
  const stepBtn = "w-8 h-8 rounded-lg border border-line text-muted hover:text-ink hover:bg-paper disabled:opacity-35 disabled:hover:bg-transparent";
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
      {cls && (
        <label className="flex items-center gap-2">
          <span className="text-muted">Classe</span>
          <select className={select} value={classId ?? ""} onChange={(e) => setClassId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Toutes les classes</option>
            {meta?.classes.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {quiz && (
        <div className="flex items-center gap-1.5">
          <label htmlFor="quiz-filter" className="text-muted mr-0.5">Quiz</label>
          <button className={stepBtn} onClick={() => step(-1)} disabled={i <= 0} title="Quiz précédent" aria-label="Quiz précédent">‹</button>
          <select id="quiz-filter" className={`${select} max-w-[22rem]`} value={quizTitle ?? ""} onChange={(e) => setQuizTitle(e.target.value || null)}>
            <option value="">Le plus récent{originals.length ? ` (${originals[originals.length - 1].title})` : ""}</option>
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
          <button className={stepBtn} onClick={() => step(1)} disabled={i < 0 || i >= ordered.length - 1} title="Quiz suivant" aria-label="Quiz suivant">›</button>
        </div>
      )}
      {note && <span className="text-[13px] text-muted">{note}</span>}
      <label className="flex items-center gap-2 text-muted cursor-pointer select-none">
        <input type="checkbox" checked={showNames} onChange={(e) => setShowNames(e.target.checked)} />
        Afficher les noms
      </label>
    </div>
  );
}

function TopBar({ onMenu }: { onMenu: () => void }) {
  const path = usePathname();
  const key = FILTERED.find((p) => path === p || path.startsWith(p + "/"));
  return (
    <div className="no-print sticky top-0 z-20 border-b border-line bg-surface/85 backdrop-blur px-4 md:px-8 py-2.5 flex items-center gap-4 min-h-[52px]">
      <button className="md:hidden text-muted hover:text-ink" onClick={onMenu} aria-label="Menu">
        <Icon name="menu" className="w-[22px] h-[22px]" />
      </button>
      {key ? (
        <Filters {...PAGE_FILTERS[key]} />
      ) : (
        <span className="text-[13px] text-muted hidden md:inline">
          {path === "/"
            ? "L'essentiel du trimestre en un coup d'œil."
            : path.startsWith("/import")
            ? "Ajoutez les notes d'un quiz : elles alimentent toutes les pages d'analyse."
            : path.startsWith("/quizzes")
              ? "Le thème de chaque quiz sert aux statistiques par thème et à la création des rattrapages."
              : path.startsWith("/manual")
                ? "Le manuel de la classe, sous-thème par sous-thème : ce que l'IA lit pour écrire un rattrapage."
                : "Un rattrapage ou un nouveau quiz depuis le manuel, avec réponses vérifiées."}
        </span>
      )}
      <div className="ml-auto shrink-0">
        <QuickSearch nav={NAV.flatMap((g) => g.items)} />
      </div>
    </div>
  );
}

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [path]);
  if (path.startsWith("/login") || path.startsWith("/similar/print")) return <>{children}</>;
  return (
    <SelectionProvider>
      <div className="flex min-h-screen">
        <Sidebar open={menuOpen} onNavigate={() => setMenuOpen(false)} />
        {menuOpen && <div className="no-print fixed inset-0 z-[25] bg-black/40 md:hidden" onClick={() => setMenuOpen(false)} />}
        <div className="flex-1 min-w-0">
          <TopBar onMenu={() => setMenuOpen(true)} />
          <main className="print-full px-4 md:px-8 py-8 max-w-[1240px]">{children}</main>
        </div>
      </div>
    </SelectionProvider>
  );
}
