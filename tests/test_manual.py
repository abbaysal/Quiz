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


# --------------------------------------------------------------------------
# LaTeX habits in statements become the app's markup (no raw code on screen)
# --------------------------------------------------------------------------

def test_latex_statement_becomes_markup():
    from api.generator.markup import normalize
    cases = {
        r"Calculer \(\lim_{x\to 1}\frac{\sqrt{x+3}-2}{x-1}\).": r"Calculer $\lim_{x\to 1}\frac{\sqrt{x+3}-2}{x-1}$.",
        r"\textbf{Exercice 1} Soit $f$ définie sur \R par \[f(x)=\e^{2x}\]":
            r"Exercice 1 Soit $f$ définie sur $\mathbb{R}$ par $$f(x)=\mathrm{e}^{2x}$$",
        "\\begin{enumerate}\n\\item Calculer $f'(x)$.\n\\item En déduire~les variations.\n\\end{enumerate}\nFin.":
            "- Calculer $f'(x)$.\n- En déduire les variations.\n\nFin.",
        r"\question{a}{Résoudre $x^2=4$} \\ \vspace{2cm}": "a Résoudre $x^2=4$",
        r"30 \% des élèves \og réussissent \fg{} sur \R_+": "30 % des élèves « réussissent » sur $\\mathbb{R}_+$",
        r"$u_{{{n}}} = {{a}}$ et {{f}}": r"$u_{{{n}}} = {{a}}$ et {{f}}",  # template placeholders untouched
        "Déjà propre : $x^2$, 30 % des élèves.\n\n- un\n- deux": "Déjà propre : $x^2$, 30 % des élèves.\n\n- un\n- deux",
    }
    for raw, expected in cases.items():
        assert normalize(raw) == expected, raw
        assert normalize(expected) == expected  # idempotent


def test_extracted_quiz_is_normalised(monkeypatch):
    from api.generator.markup import normalize_quiz
    quiz = normalize_quiz({"title": r"\textbf{Quiz 2}", "subtitle": "", "instructions": r"\large Justifier\\",
                           "questions": [{"title": "", "intro": r"Soit \(f\)", "parts": [{"text": r"\emph{Calculer} \(f'\)"}]}]})
    assert quiz["title"] == "Quiz 2" and quiz["instructions"] == "Justifier"
    assert quiz["questions"][0]["intro"] == "Soit $f$" and quiz["questions"][0]["parts"][0]["text"] == "Calculer $f'$"


# --------------------------------------------------------------------------
# The manual split into sub-topics and exercises (scripts/index_manual.py)
# --------------------------------------------------------------------------

def test_manual_is_split_into_subtopics_and_exercises():
    idx = manual.index()
    assert [c["number"] for c in idx["chapters"]] == list(range(1, 9))
    ids = [e["id"] for e in idx["exercises"]]
    assert len(ids) == len(set(ids)) > 300
    for c in idx["chapters"]:
        nums = [e["number"] for e in idx["exercises"] if e["chapter"] == c["number"]]
        assert sorted(nums) == list(range(1, len(nums) + 1)), c["number"]  # numbering runs on, none lost
    for e in idx["exercises"]:
        assert manual.image_file(e["image"]) is not None, e["id"]
        assert e["section"] and e["section"].split(".")[0] == str(e["chapter"])
        assert e["subsection"] is None or e["subsection"].startswith(e["section"] + ".")
    total = sum(f.stat().st_size for f in (manual.MANUAL_DIR / "ex").glob("*.png"))
    assert total < 6_000_000
    assert manual.heading("1.4.2")["title"] == "Équations avec logarithmes"
    assert [e["number"] for e in manual.exercises_of("1.4.2")] == [12, 13]
    assert "Simplifier" in manual.exercise("1-1")["text"]
    assert "1.4.2 Équations avec logarithmes" in manual.subtopic_choices()


def test_image_paths_are_checked():
    assert manual.image_file("ex/1-1.png") is not None
    assert manual.image_file("intro/1.4.png") is not None
    for bad in ("../index.json", "ex/../../manual.py", "ex/1-1.pdf", "chapitre-1.pdf", "ex/9-999.png", ""):
        assert manual.image_file(bad) is None


def test_source_by_subtopic_exercise_and_chapter():
    q = {"questions": [{"topic": "exponentielles et logarithmes", "subtopic": "1.4.2"}]}
    src = manual.resolve_source(q)
    assert [e["id"] for e in src["exercises"]] == ["1-12", "1-13"] and src["chapters"] == []
    src = manual.resolve_source({**q, "manual_exercises": ["2-3", "nope"]})
    assert [e["id"] for e in src["exercises"]] == ["2-3"]
    src = manual.resolve_source({**q, "manual_sections": ["3.8"]})  # 62 exercises: spread, capped
    assert len(src["exercises"]) == manual.MAX_EXERCISES and src["truncated"] == 62 - manual.MAX_EXERCISES
    assert src["exercises"][0]["id"] == "3-37"
    # A sub-topic outside the chosen chapter falls back to the chapter itself.
    src = manual.resolve_source({**q, "manual_chapters": [5]})
    assert src["exercises"] == [] and [c.number for c in src["chapters"]] == [5]
    assert manual.resolve_source({**q, "manual_chapters": [0]}) == {"exercises": [], "sections": [], "chapters": [], "truncated": 0}
    assert [c.number for c in manual.resolve_source({"questions": [{"topic": "limites"}]})["chapters"]] == [2]


def test_exercise_blocks_are_captioned_images(monkeypatch):
    from api import ai
    blocks = manual.exercise_blocks(manual.exercises_of("1.4"))
    images = [b for b in blocks if b["type"] == "image"]
    assert len(images) == 5 + 1  # 5 exercises and the theorem of 1.4
    assert all(b["source"]["media_type"] == "image/png" for b in images)
    assert blocks[0]["text"].endswith("rappel du cours")
    assert any("exercice 12" in b.get("text", "") and "1.4.2" in b.get("text", "") for b in blocks)
    sent = {}
    monkeypatch.setattr(ai, "_call", lambda endpoint, system, content, *a, **k: sent.update(system=system) or {"questions": [], "notes": ""})
    ai.make_templates(LIMITS, blocks, by_exercise=True)
    assert "exercises of the class manual" in sent["system"]


def test_manual_routes(monkeypatch):
    from fastapi.testclient import TestClient
    from api.index import app
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    c = TestClient(app)
    r = c.get("/api/manual")
    assert r.status_code == 200 and len(r.json()["exercises"]) > 300
    r = c.get("/api/manual/image/ex/1-1.png")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert c.get("/api/manual/image/ex/..%2Findex.json").status_code == 404
    assert c.get("/api/manual/image/chapitre-1.pdf/x").status_code == 404


def test_lettered_items_keep_the_subtopic():
    quiz = json.loads(json.dumps(LIMITS))
    quiz["questions"][0]["subtopic"] = "2.1.2"
    assert {q["subtopic"] for q in split_lettered_items(quiz)["questions"]} == {"2.1.2"}


def test_quiz_written_from_the_manual(monkeypatch):
    """A new quiz from manual exercises: only exercise images go to Claude,
    the answer comes back as a quiz to review, with its sub-topics."""
    from fastapi.testclient import TestClient
    from api import ai
    from api.index import app
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    sent = {}

    def fake_call(endpoint, system, content, max_tokens, schema=None, effort="low", timeout=None):
        sent.update(endpoint=endpoint, system=system, content=content)
        return {"title": "Quiz équations", "subtitle": "", "instructions": "Résoudre \\(x\\).", "notes": "Équations.",
                "questions": [{"number": "1", "title": "", "points": None, "topic": None, "subtopic": "1.4.2 Équations",
                               "intro": "", "parts": [{"label": "", "text": "$\\log_3(x) = 4$", "points": None}]},
                              {"number": "2", "title": "", "points": None, "topic": None, "subtopic": "9.9",
                               "intro": "", "parts": [{"label": "", "text": "$2^x = 5$", "points": None}]}]}

    monkeypatch.setattr(ai, "_call", fake_call)
    c = TestClient(app)
    r = c.post("/api/generator/from-manual", json={"sections": ["1.4.2"], "n_questions": 2, "wishes": "facile"})
    assert r.status_code == 200, r.text
    quiz = r.json()
    assert sent["endpoint"] == "quiz_from_manual" and "Nombre de questions : 2" in sent["content"][-1]["text"]
    assert {b["type"] for b in sent["content"]} == {"text", "image"}
    assert [q["subtopic"] for q in quiz["questions"]] == ["1.4.2", None]
    assert quiz["questions"][0]["topic"] == "exponentielles et logarithmes"
    assert quiz["instructions"] == "Résoudre $x$." and quiz["manual_sections"] == ["1.4.2"]
    assert "exercices 12, 13" in quiz["notes"]
    assert c.post("/api/generator/from-manual", json={"sections": []}).status_code == 400
    assert c.post("/api/generator/from-manual", json={"sections": ["1.4"], "n_questions": 50}).status_code == 422
