"""Tests of the similar-question generator (api/generator).

* 20 variants of each of 5 sample lycée questions: every constraint holds,
  every answer is recomputed and re-verified here, answers are clean, the
  structure and number of steps are those of the original.
* The independent checks catch wrong answers.
* Unsafe expressions are refused; LaTeX output is sanitised.
* The API workflow with Claude mocked (and on a real database if
  TEST_DATABASE_URL is set).
"""

import copy
import json
import os
import re

import pytest
import sympy as sp

from api.generator import pipeline
from api.generator.latex import build_documents, fr, fr_decimal, markup_to_latex, sheet_title
from api.generator.sample import analyse_original, sample_variants, solve_all
from api.generator.tasks import Result, compute
from api.generator.templates import TemplateError, Namespace, parse_template, satisfies, tokenize
from api.generator.verify import VerificationError, check, clean_problem
from tests.fixtures.generator_samples import EXTRA, MANUAL, SAMPLES

N_VARIANTS = 20


def values_of(t, variant):
    return {k: sp.Rational(v) for k, v in variant["values"].items()}


@pytest.fixture(scope="module", params=list(SAMPLES))
def sampled(request):
    t = parse_template(SAMPLES[request.param])
    analysis = analyse_original(t)
    variants, report = sample_variants(t, analysis, N_VARIANTS, seed=7, time_budget=60)
    return request.param, t, analysis, variants, report


def test_twenty_variants_each(sampled):
    name, _, _, variants, report = sampled
    assert len(variants) == N_VARIANTS, (name, report.rejected)
    keys = {tuple(sorted(v["values"].items())) for v in variants}
    assert len(keys) == N_VARIANTS  # all different


def test_constraints_and_domains_respected(sampled):
    _, t, _, variants, _ = sampled
    for v in variants:
        values = values_of(t, v)
        assert satisfies(t, values)
        for p in t.parameters:
            assert values[p.name] in p.values


def test_every_answer_recomputed_and_verified(sampled):
    """Recompute each part from the values alone and run the independent
    check again: the stored answer text must be exactly what SymPy gives."""
    _, t, analysis, variants, _ = sampled
    for v in variants:
        values = values_of(t, v)
        results = solve_all(t, values)            # raises if any check fails
        for part, r, shown in zip(t.parts, results, v["question"]["parts"]):
            check(t, values, part.task, r)
            assert clean_problem(r, t.clean) is None
            assert shown["answer"] == r.answer_text
            assert shown["verified"] is True
        assert tuple(r.profile for r in results) == analysis.profile
        assert v["steps"] == analysis.steps


def test_variants_are_not_the_original(sampled):
    _, t, _, variants, _ = sampled
    original = {k: str(v) for k, v in t.original_values.items()}
    assert all(v["values"] != original for v in variants)


def test_numbers_stay_comparable(sampled):
    _, _, analysis, variants, _ = sampled
    assert all(v["size"] <= max(2 * analysis.size, analysis.size + 10) for v in variants)


def test_original_reproduces_text():
    """With its original values, a template gives back the original text."""
    t = parse_template(SAMPLES["trinome"])
    q = analyse_original(t).question
    assert "x^{2} - 4 x + 3" in q["intro"]
    assert q["parts"][1]["answer"] == "Minimum $-1$ atteint en $x = 2$"


@pytest.mark.parametrize("name", list(EXTRA))
def test_other_task_types(name):
    t = parse_template(EXTRA[name])
    analysis = analyse_original(t)
    variants, report = sample_variants(t, analysis, 5, seed=3, time_budget=30)
    assert len(variants) == 5, report.rejected
    for v in variants:
        solve_all(t, values_of(t, v))


# --------------------------------------------------------------------------
# Question types of the class manual (domain, inverse, primitive with a
# condition, area, circles, isometries, intersections)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(MANUAL))
def test_manual_question_types(name):
    t = parse_template(MANUAL[name])
    analysis = analyse_original(t)
    assert all(p["verified"] for p in analysis.question["parts"]), name
    variants, report = sample_variants(t, analysis, 5, seed=3, time_budget=30)
    assert len(variants) >= 1, report.rejected
    for v in variants:
        values = values_of(t, v)
        assert satisfies(t, values)
        for part, task_part in zip(solve_all(t, values), t.parts):
            check(t, values, task_part.task, part)  # raises if wrong


def _result_of(name, part=0):
    t = parse_template(MANUAL[name])
    return t, t.original_values, t.parts[part].task, solve_all(t, t.original_values)[part]


@pytest.mark.parametrize("name,wrong", [
    ("domaine", sp.Union(sp.Interval.open(-sp.oo, 2), sp.Interval.open(4, sp.oo))),
    ("domaine", sp.Union(sp.Interval(-sp.oo, 2), sp.Interval.open(3, sp.oo))),   # 2 included
    ("reciproque", None),
    ("primitive", None),
    ("aire", sp.Rational(16, 3)),
    ("cercle", (sp.Integer(3), sp.Integer(2), sp.Integer(5))),
    ("cercle", (sp.Integer(3), sp.Integer(-2), sp.Integer(4))),
    ("rotation", (sp.Integer(2), sp.Integer(2))),
    ("symetrie", (sp.Integer(-3), sp.Integer(3))),
    ("intersection", [(sp.Integer(3), sp.Integer(4))]),                          # a point missing
    ("intersection", [(sp.Integer(-4), sp.Integer(-3)), (sp.Integer(4), sp.Integer(3))]),
])
def test_manual_checks_reject_wrong_answers(name, wrong):
    t, values, task, r = _result_of(name)
    x = t.ns.variables["x"]
    if wrong is None:  # a wrong expression: shifted by 1
        wrong = r.answer + 1
    with pytest.raises(VerificationError):
        check(t, values, task, _tamper(r, wrong))
    assert x is not None


def test_not_a_circle_is_detected():
    raw = copy.deepcopy(MANUAL["cercle"])
    raw["definitions"] = [{"name": "g", "expr": "x^2 + y^2 - 2*a*x - 2*b*y + a^2 + b^2 + r^2"}]
    t = parse_template(raw)
    r = solve_all(t, t.original_values)[0]
    assert r.answer is None and "pas l'équation d'un cercle" in r.answer_text


def test_negative_value_after_plus_sign():
    t = parse_template(MANUAL["intersection"])
    values = {**t.original_values, "k": sp.Integer(-2), "r": sp.Integer(2)}
    from api.generator.sample import render_text
    assert render_text(t, values, "$y = x + {{k}}$") == "$y = x - 2$"
    assert render_text(t, values, "$y = x - {{k}}$") == "$y = x + 2$"
    assert render_text(t, values, "$y = {{k}} + x$") == "$y = -2 + x$"


# --------------------------------------------------------------------------
# The checks catch wrong answers
# --------------------------------------------------------------------------

def _tamper(r: Result, answer) -> Result:
    return Result(answer, r.answer_text, r.steps, r.profile, [answer] if not isinstance(answer, list) else answer,
                  r.rounded)


@pytest.mark.parametrize("name,part,wrong", [
    ("trinome", 0, lambda x: 2 * x - 3),                             # wrong derivative
    ("equation", 0, lambda x: [sp.Integer(-1), sp.Integer(4)]),      # wrong root
    ("equation", 0, lambda x: [sp.Integer(-1)]),                     # missing root
    ("integrale", 1, lambda x: sp.Integer(13)),                      # wrong integral
    ("suite", 1, lambda x: sp.Integer(190)),                         # wrong sum
    ("binomiale", 0, lambda x: sp.Rational(29, 100)),                # wrong probability
])
def test_verification_rejects_wrong_answers(name, part, wrong):
    t = parse_template(SAMPLES[name])
    task = t.parts[part].task
    r = compute(t, t.original_values, task)
    check(t, t.original_values, task, r)  # the right answer passes
    x = sp.Symbol("x", real=True)
    with pytest.raises(VerificationError):
        check(t, t.original_values, task, _tamper(r, wrong(x)))


def test_extremum_check_rejects_wrong_nature():
    t = parse_template(SAMPLES["trinome"])
    task = t.parts[1].task
    r = compute(t, t.original_values, task)
    bad = [(p, "maximum", v) for p, _, v in r.answer]
    with pytest.raises(VerificationError):
        check(t, t.original_values, task, Result(bad, "", [], r.profile, r.checked))


def test_unclean_answers_rejected():
    raw = copy.deepcopy(SAMPLES["trinome"])
    raw["constraints"] = []          # vertex b/(2a) no longer an integer
    raw["original_values"] = {"a": "2", "b": "3", "c": "1"}
    with pytest.raises(TemplateError):
        analyse_original(parse_template(raw))


def test_original_failing_constraints_is_reported():
    raw = copy.deepcopy(SAMPLES["equation"])
    raw["original_values"] = {"k": "2", "r": "3", "s": "-1"}  # violates r < s
    with pytest.raises(TemplateError, match="contraintes"):
        analyse_original(parse_template(raw))


# --------------------------------------------------------------------------
# Safety of expressions and of the LaTeX output
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "__import__('os').system('ls')", "a.__class__", "lambda: 1", "eval('1')", "open('f')",
    "x; import os", "a[0]", "exec", "getattr(a, 'b')", "x^1000", "factorial(500)", "1" * 12,
    "(" * 5 + "x",
])
def test_unsafe_expressions_refused(text):
    ns = Namespace(["a", "b"], ["x"])
    with pytest.raises(TemplateError):
        ns.expr(text)


def test_unknown_names_refused():
    with pytest.raises(TemplateError):
        tokenize("a*y + q", {"a", "x"})
    with pytest.raises(TemplateError):
        Namespace(["pi"], ["x"])
    with pytest.raises(TemplateError):
        Namespace(["x"], ["x"])


def test_latex_markup_sanitised():
    out = markup_to_latex(r"Coût 50 % & plus_1 {x} $\input{/etc/passwd}$ et $x^2$")
    assert r"\input" not in out
    assert r"50 \% \& plus\_1 x" in out  # braces in text are LaTeX grouping: dropped
    assert "$x^2$" in out
    assert markup_to_latex("- a\n- b").startswith(r"\begin{itemize}")


def test_french_formatting():
    assert fr(sp.Interval.open(1, 4)) == r"\left]1 \,;\, 4\right["
    assert fr(sp.FiniteSet(3, -1)) == r"\left\{-1 \,;\, 3\right\}"
    assert fr(sp.Float(0.5)) == "0{,}5"
    assert fr_decimal(sp.Rational(5, 2)) == "2{,}5" and fr_decimal(sp.Rational(1, 3)) == r"\frac{1}{3}"


def test_documents_structure():
    t = parse_template(SAMPLES["trinome"])
    q = analyse_original(t).question
    docs = build_documents({"title": "Rattrapage 1", "subtitle": "Terminale"}, [q])
    assert set(docs) == {"sujet", "corrige", "solutions"}
    for d in docs.values():
        assert d.startswith(r"\documentclass") and d.rstrip().endswith(r"\end{document}")
        assert d.count("{") == d.count("}")
    assert "Réponse" not in docs["sujet"] and "Nom :" in docs["sujet"] and "Numéro :" in docs["sujet"]
    assert "Minimum $-1$" in docs["corrige"]
    assert r"\begin{itemize}" in docs["solutions"]


def test_class_sheet_layout():
    """Student version and answer key follow the class template: 11 cm boxes,
    two per row, four per page, labelled a, b, c..."""
    qs = []
    for i, name in enumerate(["domaine", "primitive", "aire", "cercle", "rotation"]):
        q = dict(analyse_original(parse_template(MANUAL[name])).question)
        q["number"] = str(i + 1)
        qs.append(q)
    docs = build_documents({"title": "Quiz 7 – Révisions", "instructions": "Justifier."}, qs)
    sujet, corrige = docs["sujet"], docs["corrige"]
    assert r"\underline{Quiz 7 : Révisions}" in sujet
    assert all(f"]{{{c}}}{{" in sujet for c in "abcde")
    assert sujet.count(r"\begin{tabular}{|c|c|}") == 2 and sujet.count(r"\newpage") == 1
    assert r"\boiteVide" in sujet.split(r"\newpage")[1]           # 5th box alone on page 2
    assert "Nom :" not in corrige and corrige.count(r"\textit{Réponse :}") == 5
    # One exercise split into parts: one box per part, its intro above the boxes.
    q = dict(analyse_original(parse_template(SAMPLES["trinome"])).question)
    one = build_documents({"title": "Quiz 2 : Dérivation"}, [q])["sujet"]
    assert "]{a}{Calculer" in one and "]{b}{En déduire" in one
    assert one.index(r"\sbox{\consigne}") < one.index(r"\begin{tabular}")


def test_sheet_title():
    assert sheet_title("Quiz 4 – Dérivation") == "Quiz 4 : Dérivation"
    assert sheet_title("Quiz 4: Dérivation") == "Quiz 4 : Dérivation"
    assert sheet_title("Rattrapage 2 - Limites") == "Rattrapage 2 : Limites"
    assert sheet_title("Évaluation") == "Évaluation"


# --------------------------------------------------------------------------
# Pipeline (no AI, no database)
# --------------------------------------------------------------------------

def ai_shape(raw: dict) -> dict:
    """A fixture template written the way TEMPLATE_SCHEMA makes Claude write it."""
    from api.ai import TASK_FIELDS
    out = copy.deepcopy(raw)
    out["reason"] = ""
    for p in out["parameters"]:
        p["min"] = "" if p.get("min") is None else str(p["min"])
        p["max"] = "" if p.get("max") is None else str(p["max"])
        p["values"] = p.get("values") or []
    out["clean"]["rounding"] = -1 if out["clean"].get("rounding") is None else out["clean"]["rounding"]
    out["original_values"] = [{"name": k, "value": v} for k, v in raw["original_values"].items()]
    for part in out["parts"]:
        task = part["task"]
        part["task"] = {"type": task["type"],
                        "args": [{"key": f, "value": str(task[f])} for f in TASK_FIELDS if task.get(f) not in (None, "")],
                        "equations": task.get("equations") or [], "unknowns": task.get("unknowns") or []}
        part.pop("points", None)
    for k in ("points", "topic", "title"):
        out.pop(k, None)
    return out


def quiz_of(raws: dict) -> dict:
    questions = []
    for raw in raws.values():
        t = parse_template(raw)
        q = analyse_original(t).question
        questions.append({"number": raw["number"], "title": raw.get("title", ""), "points": raw["points"],
                          "topic": raw["topic"], "intro": q["intro"],
                          "parts": [{"label": p["label"], "text": p["text"], "points": p["points"]}
                                    for p in q["parts"]]})
    return {"title": "Devoir test", "subtitle": "", "instructions": "", "questions": questions}


@pytest.fixture(scope="module")
def prepared():
    quiz = quiz_of(SAMPLES)
    ai_result = {"questions": [ai_shape(r) for r in SAMPLES.values()], "notes": ""}
    return quiz, pipeline.prepare_templates(quiz, ai_result)


def test_prepare_templates(prepared):
    _, rows = prepared
    statuses = [r["status"] for r in rows["questions"]]
    assert statuses == ["ok"] * len(SAMPLES), [(r["number"], r["message"]) for r in rows["questions"]]
    assert all(r["similarity"] > 0.99 for r in rows["questions"])


def test_prepare_flags_bad_templates():
    quiz = quiz_of({"trinome": SAMPLES["trinome"]})
    bad = ai_shape(SAMPLES["trinome"])
    bad["definitions"][0]["expr"] = "a*x^2 + b*x + c + os.system"
    rows = pipeline.prepare_templates(quiz, {"questions": [bad], "notes": ""})["questions"]
    assert rows[0]["status"] == "error"
    not_tpl = {**ai_shape(SAMPLES["trinome"]), "templatable": False, "reason": "Démonstration."}
    rows = pipeline.prepare_templates(quiz, {"questions": [not_tpl], "notes": ""})["questions"]
    assert rows[0]["status"] == "not_templatable"


def test_versions_locks_and_regenerate(prepared):
    quiz, rows = prepared
    out = pipeline.generate_versions(quiz, rows["questions"], n_versions=2, seed=5, vary=["1", "2", "4"])
    v1, v2 = out["versions"]
    assert [q["source"] for q in v1["questions"]] == ["variant", "variant", "original", "variant", "original"]
    assert v1["questions"][0]["values"] != v2["questions"][0]["values"]
    assert v1["questions"][2]["parts"][0]["answer"]  # copied questions keep their computed answers
    # Regenerate question 1 of version 1, avoiding both current variants.
    used = [v1["questions"][0]["values"], v2["questions"][0]["values"]]
    new = pipeline.regenerate(quiz["questions"][0], rows["questions"][0], seed=99, exclude=used)
    assert new["values"] not in used and new["difficulty"]["steps"] == new["difficulty"]["original_steps"]


def test_scored_items(prepared):
    quiz, _ = prepared
    items = pipeline.scored_items(quiz)
    assert items[0] == {"label": "1a", "max_points": 2.0, "topic": "dérivation"}
    assert sum(i["max_points"] for i in items) == sum(q["points"] for q in quiz["questions"])


# --------------------------------------------------------------------------
# API with Claude mocked, on the test database
# --------------------------------------------------------------------------

TEST_DB = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="module")
def client():
    if not TEST_DB:
        pytest.skip("set TEST_DATABASE_URL to run the API tests")
    os.environ["DATABASE_URL"] = TEST_DB
    os.environ.pop("APP_PASSWORD", None)
    os.environ.pop("VERCEL", None)
    from fastapi.testclient import TestClient

    from api import db
    from api.index import app
    c = TestClient(app)
    assert c.post("/api/demo").status_code == 200
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("TRUNCATE ai_calls")
        cur.execute("DELETE FROM generated_quizzes")  # (TRUNCATE CASCADE would empty quizzes)
    return c


@pytest.fixture
def fake_ai(monkeypatch):
    from api import ai
    sent = []
    quiz = quiz_of(SAMPLES)

    def fake_call(endpoint, system, content, max_tokens, schema=None, effort="low", timeout=None):
        sent.append((endpoint, json.dumps(content, ensure_ascii=False)))
        if schema is ai.QUIZ_SCHEMA:
            return {**copy.deepcopy(quiz), "notes": ""}
        if schema is ai.TEMPLATE_SCHEMA:
            return {"questions": [ai_shape(r) for r in SAMPLES.values()], "notes": ""}
        raise AssertionError(endpoint)

    monkeypatch.setattr(ai, "ai_enabled", lambda: True)
    monkeypatch.setattr(ai, "_call", fake_call)
    return sent


def test_api_full_workflow(client, fake_ai):
    from api import db
    r = client.post("/api/generator/extract", data={"text": "Exercice 1 ...", "stored_title": ""})
    assert r.status_code == 200, r.text
    quiz = r.json()
    tpl = client.post("/api/generator/templates", json={"quiz": quiz}).json()
    assert [q["status"] for q in tpl["questions"]] == ["ok"] * 5
    versions = client.post("/api/generator/variants", json={
        "quiz": quiz, "templates": tpl["questions"], "n_versions": 2, "seed": 3}).json()["versions"]
    assert len(versions) == 2 and all(q["source"] == "variant" for q in versions[0]["questions"])
    docs = client.post("/api/generator/latex", json={"quiz": quiz, "questions": versions[0]["questions"]}).json()
    assert r"\begin{document}" in docs["sujet"]
    # The template schema sent to Claude: no student data, only the statement.
    assert all("12A-" not in content for _, content in fake_ai)

    saved = client.post("/api/generator/save", json={
        "title": "Rattrapages dérivation", "quiz": quiz, "versions": versions,
        "version_titles": ["Rattrapage A – test", "Rattrapage B – test"],
        "stored_title": "Quiz 3", "classes": ["12A", "12B"], "date": "2026-12-10"}).json()
    assert len(saved["quizzes"]) == 4
    meta = client.get("/api/meta").json()
    planned = [q for q in meta["planned"] if q["title"] == "Rattrapage A – test"]
    assert len(planned) == 2 and all(q["original_quiz_id"] for q in planned)
    assert not any(q["title"] == "Rattrapage A – test" for q in meta["quizzes"])  # stats ignore it
    listing = client.get("/api/generator/saved").json()
    assert listing[0]["title"] == "Rattrapages dérivation" and len(listing[0]["quizzes"]) == 4

    # Importing results with the same title fills the planned quiz.
    with db.connect() as conn:
        n_before = len(db.load_meta(conn)["planned"])
        db.save_import(conn, [{
            "class_name": "12A",
            "quiz": {"title": "Rattrapage A – test", "date": "2026-12-10", "kind": "original",
                     "original_quiz_id": None},
            "questions": [{"label": f"Q{i}", "max_points": 3, "topic": None} for i in range(1, 7)],
            "students": [{"code": "12A-01", "name": None, "scores": [1, 2, 3, 0, 1, 2]}]}])
        m = db.load_meta(conn)
    filled = [q for q in m["quizzes"] if q["title"] == "Rattrapage A – test"]
    assert len(filled) == 1 and filled[0]["kind"] == "rattrapage" and filled[0]["original_quiz_id"]
    assert len(m["planned"]) == n_before - 1

    assert client.delete(f"/api/generator/saved/{saved['id']}").status_code == 200
    m = client.get("/api/meta").json()
    assert not any(q["title"].startswith("Rattrapage B – test") for q in m["planned"])
    assert any(q["title"] == "Rattrapage A – test" for q in m["quizzes"])  # with scores: kept


def test_quiz_from_manual_is_saved_as_an_original_quiz(client, fake_ai):
    r = client.post("/api/generator/extract", data={"text": "Exercice 1 ...", "stored_title": ""})
    quiz = {**r.json(), "from_manual": True}
    tpl = client.post("/api/generator/templates", json={"quiz": quiz}).json()
    versions = client.post("/api/generator/variants", json={
        "quiz": quiz, "templates": tpl["questions"], "n_versions": 1, "seed": 4}).json()["versions"]
    for q in quiz["questions"]:
        q["points"] = q.get("points") or 2
    saved = client.post("/api/generator/save", json={
        "title": "Quiz manuel", "quiz": quiz, "versions": versions, "version_titles": ["Quiz 9 – test"],
        "stored_title": None, "classes": ["12A"], "date": "2026-12-15"}).json()
    assert saved["kind"] == "original" and len(saved["quizzes"]) == 1
    planned = [q for q in client.get("/api/meta").json()["planned"] if q["title"] == "Quiz 9 – test"]
    assert len(planned) == 1 and planned[0]["kind"] == "original" and planned[0]["original_quiz_id"] is None


def test_api_refuses_document_without_consent(client, fake_ai):
    r = client.post("/api/generator/extract", files={"file": ("enonce.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 400 and "énoncé vierge" in r.json()["detail"]


def test_api_rejects_hostile_template(client):
    quiz = quiz_of({"trinome": SAMPLES["trinome"]})
    raw = pipeline.normalize_template(ai_shape(SAMPLES["trinome"]), quiz["questions"][0])
    raw["definitions"][0]["expr"] = "__import__('os')"
    r = client.post("/api/generator/check", json={"quiz_question": quiz["questions"][0], "template": raw})
    assert r.json()["status"] == "error"


def test_ai_template_answers_go_through_the_pipeline():
    """Templates written in the schema's shape (args as key/value pairs), for
    every task type, are flattened and accepted by the generator."""
    raws = {k: {**r, "number": str(i + 1)} for i, (k, r) in enumerate({**SAMPLES, **MANUAL}.items())}
    quiz = quiz_of(raws)
    answer = {"questions": [ai_shape(r) for r in raws.values()], "notes": ""}
    rows = pipeline.prepare_templates(quiz, answer)["questions"]
    assert [r["status"] for r in rows] == ["ok"] * len(raws), [r.get("message") for r in rows]


def _schema_size(node) -> int:
    """Number of object properties in a JSON schema, counted through arrays."""
    if isinstance(node, dict):
        return len(node.get("properties", {})) + sum(_schema_size(v) for v in node.values())
    if isinstance(node, list):
        return sum(_schema_size(v) for v in node)
    return 0


def test_template_schema_stays_small():
    """The API refuses a strict schema whose compiled grammar is too large
    ("The compiled grammar is too large"): keep the template schema compact
    and in step with the generator's task types."""
    from api import ai
    from api.generator.templates import TASK_TYPES
    assert _schema_size(ai.TEMPLATE_SCHEMA) <= 40
    task = ai.TEMPLATE_SCHEMA["properties"]["questions"]["items"]["properties"]["parts"]["items"]["properties"]["task"]
    assert set(task["properties"]["type"]["enum"]) == TASK_TYPES


def test_schema_too_complex_falls_back_to_plain_json(monkeypatch):
    import anthropic
    import httpx2 as httpx  # the HTTP library of the installed SDK
    from api import ai
    calls = []

    class Messages:
        def create(self, **kw):
            calls.append(kw)
            if len(calls) == 1:
                req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
                raise anthropic.BadRequestError(
                    "The compiled grammar is too large", response=httpx.Response(400, request=req),
                    body={"error": {"message": "The compiled grammar is too large"}})
            block = type("B", (), {"type": "text", "text": 'Voici :\n```json\n{"questions": [], "notes": "ok"}\n```'})
            return type("R", (), {"stop_reason": "end_turn", "content": [block]})

    client = type("C", (), {"beta": type("Beta", (), {"messages": Messages()})()})()
    monkeypatch.setattr(ai, "_get_client", lambda: client)
    monkeypatch.setattr(ai, "_check_rate_limit", lambda endpoint: None)
    out = ai._call("templates", "guide", [{"type": "text", "text": "q"}], 100, schema=ai.TEMPLATE_SCHEMA)
    assert out == {"questions": [], "notes": "ok"}
    assert "format" in calls[0]["output_config"] and "format" not in calls[1]["output_config"]
    assert "JSON schema" in calls[1]["system"]


@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="live AI test needs ANTHROPIC_API_KEY")
def test_live_templates_from_text():
    """Real call: Claude writes templates for a short quiz; SymPy must accept
    at least most of them."""
    from api import ai
    quiz = quiz_of({"trinome": SAMPLES["trinome"], "equation": SAMPLES["equation"]})
    rows = pipeline.prepare_templates(quiz, ai.make_templates(quiz))["questions"]
    assert sum(r["status"] in ("ok", "to_check") for r in rows) >= 1, rows
    assert all(re.search(r"\d", json.dumps(r["template"])) for r in rows if r["template"])


def test_rasch_item_pairs(responses):
    """Each rattrapage is compared with its original question by question."""
    from api.stats.rasch import rasch_analysis
    eq = rasch_analysis(responses)["equivalence"]
    assert eq
    for e in eq:
        assert [p["position"] for p in e["items"]] == sorted(p["position"] for p in e["items"])
        for p in e["items"]:
            assert abs(p["difference"] - (p["b_rattrapage"] - p["b_original"])) < 1e-9
            assert p["ci95"][0] < p["difference"] < p["ci95"][1]
            if p["flag"]:
                assert abs(p["difference"]) > 0.5 and (p["ci95"][0] > 0 or p["ci95"][1] < 0)


@pytest.mark.skipif(not __import__("shutil").which("pdflatex"), reason="pdflatex not installed")
def test_latex_compiles(tmp_path):
    """The three .tex documents compile with pdflatex, for every sample
    question type (originals and variants), including a hostile text."""
    import subprocess
    questions = []
    for raw in {**SAMPLES, **EXTRA, **MANUAL}.values():
        t = parse_template(raw)
        analysis = analyse_original(t)
        questions.append(analysis.question)
        variants, _ = sample_variants(t, analysis, 2, seed=11, time_budget=20)
        questions += [v["question"] for v in variants]
    questions[0] = {**questions[0], "intro": questions[0]["intro"] + r" 100 % & _ # ~ ^ \ $\input{/etc/passwd}$"}
    docs = build_documents({"title": "Test & co", "subtitle": "Terminale", "instructions": "- a\n- b"}, questions)
    for kind, tex in docs.items():
        (tmp_path / f"{kind}.tex").write_text(tex, encoding="utf-8")
        r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape",
                            f"{kind}.tex"], cwd=tmp_path, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout[-2000:]
        assert (tmp_path / f"{kind}.pdf").exists()
