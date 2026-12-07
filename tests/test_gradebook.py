"""Gradebook import ("per_quiz" layout): one row per student, one column per
quiz holding a single overall mark. Unit tests need no database; the API
round trip runs only with TEST_DATABASE_URL (like tests/test_api.py)."""

import io
import os
import random

import pytest
from openpyxl import Workbook

from api.importer import prepare_import
from api.importer import mapping as M
from api.importer.validate import validate

QUIZ_HEADERS = ["Quiz 1 12/09/2026", "Quiz 2 19/09/2026", "Interro 3 (/10) 26/09/2026",
                "Quiz 4 – Dérivation 03/10/2026", "Rattrapage Quiz 2 08/10/2026"]


def gradebook(classes=("12A", "12B"), headers=QUIZ_HEADERS, n=24, seed=1) -> bytes:
    """One sheet per class: title line, Nom | Prénom | quiz columns | Moyenne."""
    rng = random.Random(seed)
    wb = Workbook()
    wb.remove(wb.active)
    for c in classes:
        ws = wb.create_sheet(c)
        ws.append([f"Carnet de notes – {c}"])
        ws.append(["Nom", "Prénom"] + list(headers) + ["Moyenne"])
        for i in range(n):
            ability = rng.gauss(0, 1)
            marks = []
            for h in headers:
                out_of = 10 if "/10" in h else 20
                if rng.random() < 0.08:
                    marks.append("abs" if rng.random() < 0.5 else None)
                    continue
                p = 1 / (1 + 2.718 ** -(ability + rng.gauss(0, 0.7)))
                marks.append(round(p * out_of * 2) / 2)
            ws.append([f"Nom{c}{i}", f"Prénom{i}"] + marks + [10])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def parse(content, filename="carnet.xlsx", known=("12A", "12B"), quizzes=()):
    r = prepare_import(filename, content, list(known), [], use_ai=False)
    return r, validate(r["tables"], r["mapping"], r["settings"], list(known), list(quizzes))


def messages(v, level=None):
    return [i["message"] for i in v["issues"] if level is None or i["level"] == level]


def test_gradebook_is_detected_and_each_column_is_a_quiz():
    r, v = parse(gradebook())
    m = r["mapping"]
    assert m["layout"] == "per_quiz"
    assert m["student_name_columns"] == ["Nom", "Prénom"]
    assert [q["source"] for q in m["questions"]] == QUIZ_HEADERS  # "Moyenne" is not a quiz
    q = {x["label"]: x for x in m["questions"]}
    assert set(q) == {"Quiz 1", "Quiz 2", "Interro 3", "Quiz 4 – Dérivation", "Rattrapage Quiz 2"}
    assert q["Quiz 1"]["date"] == "2026-09-12" and q["Quiz 1"]["max_points"] is None  # "/2026" is a year
    assert q["Interro 3"]["max_points"] == 10
    assert q["Quiz 4 – Dérivation"]["topic"] == "dérivation"
    assert q["Rattrapage Quiz 2"]["kind"] == "rattrapage"
    assert q["Rattrapage Quiz 2"]["original_title"] == "Quiz 2"
    assert v["can_commit"], messages(v, "error")


def test_blocks_one_quiz_one_question_per_class():
    _, v = parse(gradebook())
    assert len(v["blocks"]) == 2 * len(QUIZ_HEADERS)
    assert v["summary"]["quizzes"] == 10 and v["summary"]["classes"] == 2
    for b in v["blocks"]:
        assert b["questions"][0]["label"] == "Note globale" and len(b["questions"]) == 1
        assert all(len(s["scores"]) == 1 and s["scores"][0] is not None for s in b["students"])
    # Originals are saved before rattrapages so that the link can be made.
    kinds = [b["quiz"]["kind"] for b in v["blocks"]]
    assert kinds == sorted(kinds, key=lambda k: k == "rattrapage")
    out_of = {b["quiz"]["title"]: b["questions"][0]["max_points"] for b in v["blocks"]}
    assert out_of["Interro 3"] == 10 and out_of["Quiz 1"] == 20  # 20 supposed, with a warning
    assert sum("notes sur 20 supposées" in t for t in messages(v, "warning")) == 1


def test_empty_cell_means_absent_not_zero():
    wb = Workbook()
    ws = wb.active
    ws.title = "12A"
    ws.append(["Nom", "Quiz 1 2026-09-12", "Quiz 2 2026-09-19"])
    ws.append(["Cem", 9, 11])
    ws.append(["Ali", 12, None])
    ws.append(["Bea", "abs", 15])
    b = io.BytesIO()
    wb.save(b)
    _, v = parse(b.getvalue())
    by_title = {x["quiz"]["title"]: x for x in v["blocks"]}
    assert [s["name"] for s in by_title["Quiz 1"]["students"]] == ["Cem", "Ali"]
    assert [s["name"] for s in by_title["Quiz 2"]["students"]] == ["Cem", "Bea"]
    assert not any("comptée 0" in t for t in messages(v))


def test_errors_are_caught():
    wb = Workbook()
    ws = wb.active
    ws.title = "12A"
    ws.append(["Nom", "Quiz 1 (/20) 2026-09-12", "Quiz 2", "DS 1 2026-09-30"])
    ws.append(["Ali", 25, 12, "douze"])
    ws.append(["Bea", 14, 15, 8])
    ws.append(["Cem", 11, 9, 13])
    ws.append(["Didem", 16, 10, 12.5])
    b = io.BytesIO()
    wb.save(b)
    r, v = parse(b.getvalue())
    errors = messages(v, "error")
    assert any("supérieure au barème" in t for t in errors)
    assert any("Quiz 2" in t and "date manquante" in t for t in errors)
    assert any("« douze » n'est pas une note" in t for t in errors)
    assert not v["can_commit"]
    # Two columns with the same title.
    m = dict(r["mapping"])
    m["questions"] = [dict(q, label="Quiz 1") for q in m["questions"]]
    v2 = validate(r["tables"], m, r["settings"], ["12A"], [])
    assert any("même titre" in t for t in messages(v2, "error"))


def test_quizzes_already_imported_are_skipped():
    done = [{"id": 1, "class_name": "12A", "title": "Quiz 1", "kind": "original",
             "quiz_date": "2026-09-12", "has_scores": True}]
    _, v = parse(gradebook(), quizzes=done)
    titles = [(b["class_name"], b["quiz"]["title"]) for b in v["blocks"]]
    assert ("12A", "Quiz 1") not in titles and ("12B", "Quiz 1") in titles
    assert v["summary"]["skipped"] == 1
    assert any("déjà importé en 12A" in t for t in messages(v, "info"))


def test_planned_quiz_is_filled_not_skipped():
    planned = [{"id": 1, "class_name": "12A", "title": "Quiz 1", "kind": "original",
                "quiz_date": "2026-09-12", "has_scores": False}]
    _, v = parse(gradebook(), quizzes=planned)
    assert ("12A", "Quiz 1") in [(b["class_name"], b["quiz"]["title"]) for b in v["blocks"]]


def test_question_files_are_not_mistaken_for_gradebooks():
    assert not M.looks_like_gradebook(["Q1", "Q2", "Q3", "Ex 4 a", "Total /20"], None)
    assert not M.looks_like_gradebook(["Exercice 1", "Exercice 2", "Note /20"], None)
    assert M.looks_like_gradebook(["DS 1", "DS 2", "Interro 3 (/10)", "Moyenne"], None)
    assert M.looks_like_gradebook(["12/09/2026", "19/09/2026", "26/09/2026"], None)


def test_quiz_column_reading():
    q = M.quiz_column("Quiz 4 – Dérivation – 12B – 09/10/2026 (/20)")
    assert (q["label"], q["date"], q["max_points"], q["topic"]) == ("Quiz 4 – Dérivation", "2026-10-09", 20, "dérivation")
    q = M.quiz_column("Ratt. Quiz 2")
    assert q["kind"] == "rattrapage"
    qs = [M.quiz_column("Quiz 2"), q]
    M.link_rattrapages(qs)
    assert qs[1]["original_title"] == "Quiz 2"


def test_remembered_gradebook_keeps_dates():
    r, _ = parse(gradebook())
    r["mapping"]["questions"][2]["date"] = "2026-09-27"  # corrected by hand
    kept = M.mapping_to_remember(r["mapping"])
    again = prepare_import("carnet.xlsx", gradebook(), ["12A", "12B"], [],
                           find_remembered=lambda sig: kept, use_ai=False)
    assert again["mapping_source"] == "remembered"
    assert again["mapping"]["questions"][2]["date"] == "2026-09-27"


# --------------------------------------------------------------------------
# API round trip (real database)
# --------------------------------------------------------------------------

TEST_DB = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="module")
def client():
    if not TEST_DB:
        pytest.skip("set TEST_DATABASE_URL to run the API tests")
    os.environ["DATABASE_URL"] = TEST_DB
    os.environ.pop("APP_PASSWORD", None)
    from fastapi.testclient import TestClient

    from api import db
    from api.index import app
    c = TestClient(app)
    assert c.delete("/api/data").status_code == 200
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("TRUNCATE import_mappings, ai_calls")
    return c


def _import(client, content):
    r = client.post("/api/import/parse", files={"file": ("carnet.xlsx", content)}, data={"use_ai": "false"})
    assert r.status_code == 200, r.text
    p = r.json()
    state = {k: p[k] for k in ("filename", "tables", "mapping", "settings", "signature")}
    return p, client.post("/api/import/commit", json=state)


def test_api_gradebook_roundtrip_and_reimport(client):
    p, r = _import(client, gradebook(headers=QUIZ_HEADERS[:3]))
    assert p["mapping"]["layout"] == "per_quiz"
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["quizzes"] == 6 and s["students_created"] == 48 and s["students_matched"] == 0

    # The same gradebook a few weeks later, with two more columns: only the new quizzes are saved.
    p, r = _import(client, gradebook(headers=QUIZ_HEADERS))
    assert p["validation"]["summary"]["skipped"] == 6
    s = r.json()
    assert s["quizzes"] == 4 and s["students_created"] == 0 and s["students_matched"] == 48

    meta = client.get("/api/meta").json()
    assert len(meta["quizzes"]) == 10
    ratt = [q for q in meta["quizzes"] if q["kind"] == "rattrapage"]
    assert len(ratt) == 2 and all(q["original_quiz_id"] for q in ratt)
    assert all(q["n_questions"] == 1 for q in meta["quizzes"])


@pytest.mark.parametrize("path", [
    "/api/stats/overview", "/api/stats/items", "/api/stats/compare", "/api/stats/topics",
    "/api/stats/paired", "/api/stats/trends", "/api/stats/rasch", "/api/stats/rattrapage",
    "/api/stats/overview?class_id=1", "/api/stats/items?quiz_title=Quiz 1",
    "/api/stats/paired?rattrapage_title=Rattrapage Quiz 2",
])
def test_every_stats_endpoint_works_with_single_mark_quizzes(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
