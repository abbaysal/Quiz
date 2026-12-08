"""Distributions of the marks and the students' gradebook (api/stats/distributions.py)."""

import os

import numpy as np
import pytest

from api.stats import distributions as D
from api.stats import frames


@pytest.fixture(scope="module")
def totals(responses):
    return frames.quiz_totals(responses)


def test_distribution_shape_and_curves():
    rng = np.random.default_rng(0)
    x = np.clip(rng.normal(12, 3, 300), 0, 20)
    d = D.distribution(x)
    assert d["n"] == 300 and sum(d["histogram"]) == 300 and len(d["histogram"]) == 20
    assert sum(b["n"] for b in d["bands"]) == 300
    assert abs(sum(b["pct"] for b in d["bands"]) - 100) < 1e-6
    assert len(d["kde"]) == len(D.GRID) == len(d["normal"])
    # The density, in students per point, integrates to about n over [0 ; 20].
    assert abs(np.trapezoid(d["kde"], D.GRID) - 300) < 10
    assert abs(d["skewness"]) < 0.5 and "symétrique" in d["shape"]
    assert d["p10"] < d["q1"] < d["median"] < d["q3"] < d["p90"]


def test_skewed_marks_are_described():
    rng = np.random.default_rng(1)
    x = 20 - rng.exponential(3, 200).clip(0, 20)  # many high marks, a tail of low ones
    d = D.distribution(x)
    assert d["skewness"] < -0.5 and "gauche" in d["shape"]


def test_tiny_samples_do_not_crash():
    d = D.distribution([12.0, 12.0])
    assert d["kde"] is None and d["skewness"] is None and d["normal"] is None
    assert D.distribution([])["n"] == 0


def test_percentile_rank_midrank():
    assert D.percentile_rank(10, [5, 10, 15]) == 50
    assert D.percentile_rank(20, [5, 10, 15]) == 100


def test_gradebook(totals):
    book = D.gradebook(totals)
    titles = [q["title"] for q in book["quizzes"]]
    assert titles.index("Quiz 1") < titles.index("Quiz 8")
    s = book["students"][0]
    assert {"code", "class_name", "marks", "average", "rank", "class_size", "percentile", "trend"} <= set(s)
    # Ranks inside a class are 1..n with the best average first.
    cls = [x for x in book["students"] if x["class_name"] == s["class_name"] and x["rank"]]
    cls.sort(key=lambda x: x["rank"])
    assert [x["rank"] for x in cls] == list(range(1, len(cls) + 1))
    assert all(a["average"] >= b["average"] for a, b in zip(cls, cls[1:]))
    # The average is the mean of the original quizzes only.
    orig = [q["title"] for q in book["quizzes"] if q["kind"] == "original"]
    marks = [s["marks"][t]["score20"] for t in orig if t in s["marks"]]
    assert abs(np.mean(marks) - s["average"]) < 1e-6


def test_student_detail(totals, responses):
    code = totals["student_code"].iloc[0]
    d = D.student_detail(totals, responses, code)
    assert d["quizzes"] and d["topics"]
    q = d["quizzes"][0]
    assert q["class_min"] <= q["score20"] <= q["class_max"] and 0 <= q["percentile"] <= 100
    assert D.student_detail(totals, responses, "NOPE") is None


TEST_DB = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")
def test_api_routes():
    os.environ["DATABASE_URL"] = TEST_DB
    os.environ.pop("APP_PASSWORD", None)
    from fastapi.testclient import TestClient

    from api.index import app
    c = TestClient(app)
    assert c.post("/api/demo").status_code == 200
    d = c.get("/api/stats/distributions?quiz_title=Quiz 3").json()
    assert d["quiz"]["quiz_title"] == "Quiz 3" and len(d["quiz"]["by_class"]) == 3
    assert len(d["grid"]) == len(d["quiz"]["overall"]["kde"])
    book = c.get("/api/stats/students?class_id=1").json()
    assert book["students"] and all(s["name"] for s in book["students"])
    assert len({s["class_name"] for s in book["students"]}) == 1
    code = book["students"][0]["code"]
    one = c.get(f"/api/stats/student?code={code}").json()
    assert one["name"] == book["students"][0]["name"] and one["quizzes"]
    assert c.get("/api/stats/student?code=NOPE").status_code == 404


@pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")
def test_home_dashboard():
    os.environ["DATABASE_URL"] = TEST_DB
    os.environ.pop("APP_PASSWORD", None)
    from fastapi.testclient import TestClient

    from api.index import app
    c = TestClient(app)
    assert c.post("/api/demo").status_code == 200
    h = c.get("/api/stats/home").json()
    assert h["empty"] is False and h["counts"]["classes"] == 3 and h["counts"]["quizzes"] == len(h["term"])
    assert [t["quiz_title"] for t in h["term"]][:2] == ["Quiz 1", "Quiz 2"]
    last = h["term"][-1]
    assert h["latest"]["quiz_title"] == last["quiz_title"] and h["latest"]["previous_title"] == h["term"][-2]["quiz_title"]
    assert abs(h["latest"]["delta"] - (last["mean"] - h["term"][-2]["mean"])) < 1e-6
    assert set(last["by_class"]) == set(h["classes"])
    assert len(h["weak_topics"]) == 3 and h["weak_topics"][0]["rate"] <= h["weak_topics"][1]["rate"]
    assert all(r["current"] and r["name"] for r in h["at_risk"]) and h["n_at_risk"] >= len(h["at_risk"])
    c.delete("/api/data")
    h = c.get("/api/stats/home").json()
    assert h["empty"] is True and "planned" in h
    assert c.post("/api/demo").status_code == 200
