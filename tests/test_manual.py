"""The class manual as the source of rattrapage questions, the class quiz
sheet (items a, b, c, d are separate questions) and the quiz topics."""

import json

from api.generator import manual
from api.generator.latex import sheet_title
from api.generator.pipeline import split_lettered_items


def test_every_chapter_is_shipped_and_small():
    assert [c.number for c in manual.CHAPTERS] == list(range(1, 9))
    for c in manual.CHAPTERS:
        assert c.path.exists(), c.path
        assert c.path.read_bytes()[:5] == b"%PDF-"
        assert c.path.stat().st_size < 1_500_000  # a few pages, shared fonts kept once
    assert sum(c.path.stat().st_size for c in manual.CHAPTERS) < 6_000_000


def test_topics_point_to_chapters():
    chapter = lambda t: getattr(manual.chapter_for_topic(t), "number", None)  # noqa: E731
    assert chapter("limites") == 2
    assert chapter("Limites et continuité") == 2
    assert chapter("dérivée") == 3
    assert chapter("Suites") == 4
    assert chapter("intégrales") == 5
    assert chapter("logarithme") == 1
    assert chapter("équations de cercles") == 8
    assert chapter("probabilités") is None and chapter("") is None and chapter(None) is None


def test_chapters_for_a_quiz():
    quiz = {"questions": [{"topic": "limites"}, {"topic": "limites"}, {"topic": "dérivation"}, {"topic": None}]}
    assert [c.number for c in manual.chapters_for_quiz(quiz)] == [2, 3]
    assert [c.number for c in manual.chapters_for_quiz(quiz, [5])] == [5]
    blocks = manual.chapter_blocks(manual.chapters_for_quiz(quiz, [2]))
    assert blocks[0]["type"] == "document" and blocks[0]["source"]["media_type"] == "application/pdf"
    assert "chapitre 2" in blocks[0]["title"]


LIMITS = {"title": "Quiz 2", "subtitle": "", "instructions": "", "questions": [{
    "number": "1", "title": "Question 1", "points": None, "topic": "limites",
    "intro": "Calculer les limites suivantes en détaillant votre raisonnement. Toute réponse doit être justifiée.",
    "parts": [{"label": l, "text": f"$\\lim_{{x \\to {i}}} x^2$", "points": None} for i, l in enumerate("abcd")]}]}


def test_lettered_items_become_questions():
    out = split_lettered_items(LIMITS)
    assert [q["number"] for q in out["questions"]] == ["a", "b", "c", "d"]
    assert all(len(q["parts"]) == 1 and q["intro"] == "" and q["topic"] == "limites" for q in out["questions"])
    assert out["instructions"].startswith("Calculer les limites suivantes")


def test_an_exercise_with_dependent_parts_stays_whole():
    soit = {"questions": [{"intro": "Soit $f(x) = x^2 - 3x$.", "parts": [
        {"label": "1", "text": "Calculer $f'(x)$."}, {"label": "2", "text": "Dresser le tableau de variations."}]}]}
    assert split_lettered_items(soit) is soit
    deduire = {"questions": [{"intro": "", "parts": [
        {"label": "a", "text": "Résoudre $x^2 = 4$."}, {"label": "b", "text": "En déduire les solutions de $x^4 = 16$."}]}]}
    assert split_lettered_items(deduire) is deduire
    two = {"questions": [{"intro": "", "parts": [{"text": "a"}, {"text": "b"}]}, {"intro": "", "parts": [{"text": "c"}]}]}
    assert split_lettered_items(two) is two


def test_sheet_title_takes_the_marked_topic():
    assert sheet_title("Quiz 3", "dérivation") == "Quiz 3 : Dérivation"
    assert sheet_title("Quiz 3") == "Quiz 3"
    assert sheet_title("Quiz 4 – Suites", "dérivation") == "Quiz 4 : Suites"
    assert sheet_title("Évaluation", "dérivation") == "Évaluation"


def test_template_request_carries_the_manual(monkeypatch):
    """The chapter's pages go to Claude with the quiz (no student data)."""
    from api import ai
    sent = {}

    def fake_call(endpoint, system, content, max_tokens, schema=None, effort="low", timeout=None):
        sent.update(system=system, content=content)
        return {"questions": [], "notes": ""}

    monkeypatch.setattr(ai, "_call", fake_call)
    ai.make_templates(LIMITS, manual.chapter_blocks(manual.chapters_for_quiz(LIMITS)))
    assert sent["content"][0]["type"] == "document" and "Limite et continuité" in sent["content"][0]["title"]
    assert "class manual" in sent["system"]
    assert json.dumps(LIMITS["questions"][0]["intro"], ensure_ascii=False)[1:20] in sent["content"][-1]["text"]
