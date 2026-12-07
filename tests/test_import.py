"""Smart import on messy files: wide CSV with a title line, long format,
one sheet per class with a points row, merged headers, scanned PDF (AI
mocked). The AI is never called in these tests, except the optional live
test at the end (skipped without ANTHROPIC_API_KEY)."""

import json
import os

import pytest

from api import ai
from api.importer import mapping as M
from api.importer import prepare_import
from api.importer.validate import validate
from tests.fixtures.make_messy_files import NAMES, SCANNED_ROWS, make_all

CLASSES = ["12A", "12B", "12C"]
QUIZZES = [{"id": 7, "class_name": "12A", "title": "Quiz 3 – Dérivation", "kind": "original",
            "quiz_date": "2026-10-02"}]


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    # Keyed by file name (make_all keys them by kind).
    return {p.name: p for p in make_all(tmp_path_factory.mktemp("messy")).values()}


def run(path, find_remembered=lambda s: None):
    r = prepare_import(path.name, path.read_bytes(), CLASSES, [], find_remembered=find_remembered, use_ai=False)
    return r, validate(r["tables"], r["mapping"], r["settings"], CLASSES, QUIZZES)


def by_message(v, text):
    return [i for i in v["issues"] if text in i["message"]]


def test_wide_csv_with_title_line_and_problems(files):
    r, v = run(files["wide_semicolon.csv"])
    m = r["mapping"]
    assert m["layout"] == "wide"
    assert m["student_id_column"] == "N°"
    assert m["student_name_columns"] == ["Nom", "Prénom"]
    assert [q["label"] for q in m["questions"]] == ["Ex1", "Ex2", "Ex3", "Ex4", "Ex5"]
    assert all(q["max_points"] == 4 for q in m["questions"])
    assert m["total_column"] == "Total /20"
    assert r["settings"] == {"quiz_title": "Quiz 4 – Convexité", "quiz_date": "2026-10-09",
                             "quiz_kind": "original", "original_title": None}
    assert m["sheets"][0]["class_name"] == "12B"
    # Every planted problem is flagged, at the right place:
    blank = by_message(v, "Case vide")
    assert len(blank) == 1 and blank[0]["column"] == "Ex2" and blank[0]["level"] == "warning"
    wrong_total = by_message(v, "Total écrit 15")
    assert len(wrong_total) == 1 and wrong_total[0]["level"] == "error"
    over = by_message(v, "supérieure au barème")
    assert len(over) == 1 and over[0]["column"] == "Ex4"
    assert v["summary"]["absent"] == 1                 # the "abs" row
    assert v["summary"]["students"] == 9               # footer "Moyenne" row dropped
    assert not v["can_commit"]
    # Half points with decimal commas are read correctly.
    st = v["blocks"][0]["students"][0]
    assert st["code"] == "1"          # becomes "12B-01" when saved (api/db.py)
    assert all(s * 2 == int(s * 2) for s in st["scores"])


def test_long_format(files):
    r, v = run(files["long_format.xlsx"])
    m = r["mapping"]
    assert m["layout"] == "long"
    assert (m["long_question_column"], m["long_score_column"], m["long_max_column"]) == ("Question", "Note", "Max")
    assert m["class_column"] == "Classe"
    assert v["max_points"] == [5, 5, 4, 6]
    assert {b["class_name"] for b in v["blocks"]} == {"12A", "12B"}
    # No date anywhere in this file: the teacher must give one.
    assert by_message(v, "Date du quiz manquante")
    r["settings"]["quiz_date"] = "2026-10-16"
    r["settings"]["quiz_title"] = "Quiz 5 – Logarithme"
    v = validate(r["tables"], r["mapping"], r["settings"], CLASSES, QUIZZES)
    assert v["can_commit"]
    assert v["summary"]["students"] == 10


def test_one_sheet_per_class_with_points_row_and_duplicate(files):
    r, v = run(files["one_sheet_per_class.xlsx"])
    assert [s["class_name"] for s in r["mapping"]["sheets"]] == CLASSES
    assert v["max_points"] == [3, 4, 4, 3, 6]            # from the "Barème" row
    dup = by_message(v, "Élève en double")
    assert len(dup) == 1 and dup[0]["sheet"] == "12C"
    assert not by_message(v, "Total écrit")             # totals all correct


def test_merged_headers_rattrapage(files):
    r, v = run(files["merged_headers.xlsx"])
    assert [q["label"] for q in r["mapping"]["questions"]] == [
        "Exercice 1 a", "Exercice 1 b", "Exercice 2 a", "Exercice 2 b", "Exercice 2 c"]
    assert r["settings"]["quiz_kind"] == "rattrapage"
    assert r["settings"]["quiz_date"] == "2026-11-14"
    assert r["settings"]["quiz_title"] == "Rattrapage – Dérivation"
    assert r["mapping"]["sheets"][0]["class_name"] == "12A"
    assert v["suggested_original_title"] == "Quiz 3 – Dérivation"
    # Unknown points per question: guessed from the maximum observed, as a warning only.
    assert len(by_message(v, "Barème de")) == 5
    assert v["can_commit"]
    r["settings"]["original_title"] = v["suggested_original_title"]
    v = validate(r["tables"], r["mapping"], r["settings"], CLASSES, QUIZZES)
    assert v["blocks"][0]["quiz"]["original_quiz_id"] == 7


def test_scanned_pdf_requires_ai_and_consent(files, monkeypatch):
    pdf = files["scanned_sheet.pdf"]
    monkeypatch.setattr(ai, "ai_enabled", lambda: False)
    with pytest.raises(Exception, match="IA"):
        prepare_import(pdf.name, pdf.read_bytes(), CLASSES, [], documents_allowed=True)
    monkeypatch.setattr(ai, "ai_enabled", lambda: True)
    with pytest.raises(Exception, match="Confirmez"):
        prepare_import(pdf.name, pdf.read_bytes(), CLASSES, [], documents_allowed=False)


def test_scanned_pdf_with_mocked_transcription(files, monkeypatch):
    """Claude's transcription is mocked; everything after it is our own code."""
    pdf = files["scanned_sheet.pdf"]
    monkeypatch.setattr(ai, "ai_enabled", lambda: True)
    monkeypatch.setattr(ai, "extract_table", lambda content, media_type, filename: {
        "sheets": [{"name": "Page 1", "rows": [["Quiz 2 - Limites - 12C - 02/10/2026"]] + SCANNED_ROWS}],
        "notes": ""})
    r = prepare_import(pdf.name, pdf.read_bytes(), CLASSES, [], use_ai=False, documents_allowed=True)
    v = validate(r["tables"], r["mapping"], r["settings"], CLASSES, QUIZZES)
    assert r["settings"]["quiz_title"] == "Quiz 2 - Limites"
    assert r["settings"]["quiz_date"] == "2026-10-02"
    assert r["mapping"]["sheets"][0]["class_name"] == "12C"
    assert [q["label"] for q in r["mapping"]["questions"]] == ["Q1", "Q2", "Q3", "Q4"]
    assert v["summary"]["students"] == 4
    assert v["blocks"][0]["students"][0]["scores"] == [3, 2.5, 4, 1]
    assert not by_message(v, "Total écrit")


def test_text_sent_to_ai_contains_no_student_name(files):
    for path in files.values():
        if path.suffix == ".pdf":
            continue
        r, _ = run(path)
        sent = json.dumps(M.ai_description(r["tables"], path.name, [], CLASSES), ensure_ascii=False)
        for full in NAMES:
            for part in full.split(" "):
                assert part not in sent and part.upper() not in sent, (path.name, part)


def test_ai_mapping_is_sanitized(files):
    """A mapping proposed by the AI that names columns that do not exist is cleaned."""
    r, _ = run(files["wide_semicolon.csv"])
    proposal = dict(r["mapping"], student_id_column="Matricule", total_column="Total /20",
                    questions=r["mapping"]["questions"] + [{"source": "Ex9", "label": "Ex9",
                                                           "max_points": 4, "topic": None}])
    clean, notes = M.sanitize_mapping(proposal, r["tables"])
    assert clean["student_id_column"] is None
    assert "Ex9" not in [q["source"] for q in clean["questions"]]
    assert len(notes) == 2


def test_remembered_mapping_reused_without_ai(files, monkeypatch):
    path = files["wide_semicolon.csv"]
    r, _ = run(path)
    corrected = dict(r["mapping"], questions=[dict(q, label=f"Exercice {i + 1}")
                                              for i, q in enumerate(r["mapping"]["questions"])])
    store = {r["signature"]: M.mapping_to_remember(corrected)}
    monkeypatch.setattr(ai, "ai_enabled", lambda: True)
    monkeypatch.setattr(ai, "suggest_mapping", lambda *a: pytest.fail("the AI must not be called"))
    r2 = prepare_import(path.name, path.read_bytes(), CLASSES, [], find_remembered=store.get, use_ai=True)
    assert r2["mapping_source"] == "remembered"
    assert [q["label"] for q in r2["mapping"]["questions"]][0] == "Exercice 1"
    assert r2["mapping"]["questions"][0]["max_points"] == 4   # points still read from this file
    # The quiz-specific fields are not remembered.
    assert "quiz_title" not in store[r["signature"]]


def test_unknown_class_and_not_a_number(files):
    r, _ = run(files["wide_semicolon.csv"])
    tables = r["tables"]
    tables[0]["rows"][0][3] = "trois"
    r["mapping"]["sheets"][0]["class_name"] = "12Z"
    v = validate(tables, r["mapping"], r["settings"], CLASSES, QUIZZES)
    assert by_message(v, "n'est pas une note")
    assert by_message(v, "Nouvelle classe « 12Z »")


@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY (live API call)")
def test_live_ai_mapping(files):
    path = files["merged_headers.xlsx"]
    r = prepare_import(path.name, path.read_bytes(), CLASSES, [], use_ai=True)
    assert r["mapping_source"] == "ai"
    assert len(r["mapping"]["questions"]) == 5
