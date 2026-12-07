"""The class manual ("Maths 12 OPE 2025-2026"), kept in the app as the
source for rattrapage questions.

The manual is stored split by chapter (api/generator/manual/chapitre-N.pdf,
made from the full PDF with scripts/split_manual.py). Each chapter has a
topic name: the teacher marks each quiz with one of them ("Quiz et thèmes"
page), and the questions similar to a quiz are written with the pages of
its chapter in front of Claude (same notation, same kinds of exercises).
"""

from __future__ import annotations

import base64
import unicodedata
from dataclasses import dataclass
from pathlib import Path

MANUAL_DIR = Path(__file__).parent / "manual"
MANUAL_NAME = "Maths 12 OPE 2025-2026"


@dataclass(frozen=True)
class Chapter:
    number: int
    title: str        # as written in the manual
    topic: str        # the topic name used in the app (lower case)
    sections: tuple[str, ...]
    keywords: tuple[str, ...]  # other topic names that mean this chapter

    @property
    def path(self) -> Path:
        return MANUAL_DIR / f"chapitre-{self.number}.pdf"


CHAPTERS: tuple[Chapter, ...] = (
    Chapter(1, "Exponentielles et logarithmes", "exponentielles et logarithmes",
            ("Logarithmes", "Fonctions exponentielles et logarithmes", "Ensemble de définition",
             "Équations avec exponentielles et logarithmes", "Inéquations avec exponentielles et logarithmes",
             "Problèmes"),
            ("logarithme", "exponentielle")),
    Chapter(2, "Limite et continuité", "limites et continuité",
            ("Limite", "Limites des fonctions exponentielles et logarithmes", "Continuité"),
            ("limite", "continuite", "asymptote")),
    Chapter(3, "Dérivation", "dérivation",
            ("Nombre dérivé", "Fonction dérivée", "La fonction exponentielle et le logarithme népérien",
             "Variations et extrema", "Étude de fonctions", "Problèmes d'optimisation"),
            ("derivation", "derivee", "tangente", "variation", "extremum", "optimisation", "etude de fonction",
             "convexite")),
    Chapter(4, "Suites", "suites",
            ("Notions de base", "Le principe de récurrence", "Suites arithmétiques et géométriques", "Sommes",
             "Limite", "Étude d'une suite", "Modélisation"),
            ("suite", "recurrence", "arithmetique", "geometrique")),
    Chapter(5, "Intégration", "intégration",
            ("Intégrale", "Primitive", "Intégration par parties"),
            ("integration", "integrale", "primitive", "aire")),
    Chapter(6, "Trigonométrie", "trigonométrie",
            ("Rappels", "Formules d'addition", "Formules de duplication", "Équations trigonométriques"),
            ("trigonometrie", "trigo", "cosinus", "sinus")),
    Chapter(7, "Isométries du plan", "isométries du plan",
            ("Les différents types d'isométries du plan", "Composition d'isométries du plan"),
            ("isometrie", "translation", "rotation", "symetrie")),
    Chapter(8, "Équations de cercles", "cercles",
            ("Distance et milieu", "Équation d'un cercle", "Intersections de cercles", "Cercles et droites",
             "Cercles tangents et cercles perpendiculaires"),
            ("cercle", "geometrie analytique")),
)

BY_NUMBER = {c.number: c for c in CHAPTERS}


def _plain(text: str) -> str:
    """Lower case, no accents: 'Dérivée' -> 'derivee'."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return " ".join(text.lower().split())


def chapter_for_topic(topic: str | None) -> Chapter | None:
    """The chapter a topic name refers to ('limites' -> chapter 2), or None."""
    t = _plain(topic or "")
    if not t:
        return None
    for c in CHAPTERS:
        if t in (_plain(c.topic), _plain(c.title)):
            return c
    for c in CHAPTERS:
        if any(k in t for k in c.keywords) or _plain(c.topic) in t:
            return c
    return None


def chapters_for_quiz(quiz: dict, chosen: list[int] | None = None) -> list[Chapter]:
    """Chapters to show Claude for a quiz: those the teacher chose, else those
    of the questions' topics (at most 2, the most frequent first)."""
    if chosen:
        return [BY_NUMBER[n] for n in chosen if n in BY_NUMBER][:2]
    counts: dict[int, int] = {}
    for q in quiz.get("questions") or []:
        c = chapter_for_topic(q.get("topic"))
        if c:
            counts[c.number] = counts.get(c.number, 0) + 1
    return [BY_NUMBER[n] for n, _ in sorted(counts.items(), key=lambda kv: -kv[1])][:2]


def chapter_blocks(chapters: list[Chapter]) -> list[dict]:
    """The chapters' pages as document blocks for the Messages API."""
    blocks = []
    for c in chapters:
        if not c.path.exists():
            continue
        data = base64.standard_b64encode(c.path.read_bytes()).decode("ascii")
        blocks.append({"type": "document", "title": f"{MANUAL_NAME}, chapitre {c.number} : {c.title}",
                       "source": {"type": "base64", "media_type": "application/pdf", "data": data}})
    return blocks


def catalogue() -> list[dict]:
    """The chapter list for the interface."""
    return [{"number": c.number, "title": c.title, "topic": c.topic, "sections": list(c.sections),
             "available": c.path.exists()} for c in CHAPTERS]
