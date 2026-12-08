"""The class manual ("Maths 12 OPE 2025-2026"), kept in the app as the
source for rattrapage questions.

The manual is stored split by chapter (api/generator/manual/chapitre-N.pdf,
made from the full PDF with scripts/split_manual.py), and split again into
sub-topics and exercises (index.json and one image per exercise, made with
scripts/index_manual.py). Each chapter has a
topic name: the teacher marks each quiz with one of them ("Quiz et thèmes"
page), and the questions similar to a quiz are written with the pages of
its chapter in front of Claude (same notation, same kinds of exercises).
"""

from __future__ import annotations

import base64
import json
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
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
    """The chapter list for the interface, with the sub-topics of each chapter."""
    idx = index()
    by_chapter = {c["number"]: c for c in idx["chapters"]}
    out = []
    for c in CHAPTERS:
        sections = []
        for s in by_chapter.get(c.number, {}).get("sections", []):
            sections.append({"id": s["id"], "title": s["title"], "n": len(exercises_of(s["id"])),
                             "subsections": [{"id": x["id"], "title": x["title"], "n": len(exercises_of(x["id"]))}
                                             for x in s["subsections"]]})
        out.append({"number": c.number, "title": c.title, "topic": c.topic, "sections": sections,
                    "available": c.path.exists()})
    return out


# --------------------------------------------------------------------------
# Sub-topics and exercises (index.json, images ex/<chapter>-<number>.png)
# --------------------------------------------------------------------------

MAX_EXERCISES = 16          # images joined to one request (cost and size)
IMAGE_PATH = re.compile(r"^(ex/\d+-\d+|intro/\d+(\.\d+){1,2})\.png$")


@cache
def index() -> dict:
    path = MANUAL_DIR / "index.json"
    if not path.exists():
        return {"chapters": [], "exercises": []}
    return json.loads(path.read_text(encoding="utf-8"))


def exercise(ex_id: str) -> dict | None:
    return next((e for e in index()["exercises"] if e["id"] == ex_id), None)


def heading(section_id: str) -> dict | None:
    """A section ("1.4") or a sub-section ("1.4.2") of the index."""
    for c in index()["chapters"]:
        for s in c["sections"]:
            if s["id"] == section_id:
                return s
            for x in s["subsections"]:
                if x["id"] == section_id:
                    return x
    return None


def exercises_of(section_id: str) -> list[dict]:
    """The exercises under a section or a sub-section, in order."""
    return [e for e in index()["exercises"] if section_id in (e["section"], e["subsection"])]


def subtopic_choices() -> list[str]:
    """'1.4.2 Équations avec logarithmes' lines, for the AI reading a quiz."""
    out = []
    for c in index()["chapters"]:
        for s in c["sections"]:
            out.append(f"{s['id']} {s['title']}")
            out.extend(f"{x['id']} {x['title']}" for x in s["subsections"])
    return out


def image_file(path: str) -> Path | None:
    """The file of an exercise or intro image, or None for any other path."""
    if not IMAGE_PATH.match(path or ""):
        return None
    f = MANUAL_DIR / path
    return f if f.is_file() else None


def resolve_source(quiz: dict) -> dict:
    """What the AI reads from the manual for a quiz, in this order:
    exercises chosen by the teacher; sub-topics chosen by the teacher;
    sub-topics of the questions; else whole chapters (chosen, or from the
    topics). quiz["manual_chapters"] == [0] means: no manual.

    Returns {"exercises": [...], "sections": [ids], "chapters": [Chapter], "truncated": n}."""
    out = {"exercises": [], "sections": [], "chapters": [], "truncated": 0}
    chosen = quiz.get("manual_chapters")
    if chosen == [0]:
        return out
    ex_ids = [i for i in quiz.get("manual_exercises") or [] if exercise(i)]
    sections = [s for s in quiz.get("manual_sections") or [] if heading(s)]
    if not ex_ids and not sections:
        sections = list(dict.fromkeys(q.get("subtopic") for q in quiz.get("questions") or []
                                      if q.get("subtopic") and heading(q["subtopic"])))
        # Sub-topics of the questions only when they belong to the chosen chapter (if any).
        if isinstance(chosen, list) and chosen:
            sections = [s for s in sections if int(s.split(".")[0]) in chosen]
    if ex_ids or sections:
        picked = [exercise(i) for i in ex_ids]
        for s in sections:
            picked.extend(exercises_of(s))
        picked = list({e["id"]: e for e in picked}.values())
        out["truncated"] = max(0, len(picked) - MAX_EXERCISES)
        if out["truncated"]:
            # Keep the exercises spread over the whole selection.
            step = len(picked) / MAX_EXERCISES
            picked = [picked[int(i * step)] for i in range(MAX_EXERCISES)]
        out["exercises"] = picked
        out["sections"] = sections
        return out
    out["chapters"] = chapters_for_quiz(quiz, chosen if isinstance(chosen, list) else None)
    return out


def exercise_blocks(exercises: list[dict]) -> list[dict]:
    """The exercises as image blocks for the Messages API, each after a
    short caption (chapter, sub-topic, number)."""
    blocks = []
    intros_done = set()
    for e in exercises:
        sub = e["subsection"] or e["section"]
        h = heading(sub) if sub else None
        # The theorem or method at the top of the sub-topic, once.
        for sid in (e["section"], e["subsection"]):
            hh = heading(sid) if sid else None
            if hh and hh.get("intro") and sid not in intros_done:
                intros_done.add(sid)
                f = image_file(hh["intro"]["image"])
                if f:
                    blocks.append({"type": "text", "text": f"{MANUAL_NAME}, {sid} {hh['title']} : rappel du cours"})
                    blocks.append(_image(f))
        f = image_file(e["image"])
        if not f:
            continue
        blocks.append({"type": "text", "text": f"{MANUAL_NAME}, chapitre {e['chapter']}, "
                                               f"{sub} {h['title'] if h else ''}, exercice {e['number']} :"})
        blocks.append(_image(f))
    return blocks


def _image(f: Path) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                        "data": base64.standard_b64encode(f.read_bytes()).decode("ascii")}}
