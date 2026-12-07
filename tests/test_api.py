"""End-to-end API tests on a real Postgres test database.

Run with:  TEST_DATABASE_URL=postgresql://user:pass@localhost/quiz_test pytest tests/test_api.py
(skipped otherwise). The database is emptied by these tests.
"""

import json
import os

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="set TEST_DATABASE_URL to run the API tests")


@pytest.fixture(scope="module")
def client():
    os.environ["DATABASE_URL"] = TEST_DB
    os.environ.pop("APP_PASSWORD", None)
    os.environ.pop("VERCEL", None)
    from fastapi.testclient import TestClient

    from api.index import app
    from api import db
    c = TestClient(app)
    assert c.post("/api/demo").status_code == 200
    with db.connect() as conn, conn.cursor() as cur:   # forget mappings saved by earlier runs
        cur.execute("TRUNCATE import_mappings, ai_calls")
    return c


@pytest.fixture
def captured(monkeypatch):
    """Replace the single function that talks to Claude: record what would be sent."""
    from api import ai
    sent = []

    def fake_call(endpoint, system, content, max_tokens, schema=None, effort="low"):
        sent.append(json.dumps(content, ensure_ascii=False))
        if schema is ai.ASK_SCHEMA:
            return {"answerable": True, "answer": "Réponse.", "tables_used": ["eleves"]}
        return "Texte."

    monkeypatch.setattr(ai, "ai_enabled", lambda: True)
    monkeypatch.setattr(ai, "_call", fake_call)
    return sent


def test_health_and_meta(client):
    h = client.get("/api/health").json()
    assert h["ok"] and h["database"]
    meta = client.get("/api/meta").json()
    assert len(meta["classes"]) == 3 and len(meta["quizzes"]) == 30


@pytest.mark.parametrize("path", [
    "/api/stats/overview", "/api/stats/items", "/api/stats/compare", "/api/stats/topics",
    "/api/stats/paired", "/api/stats/trends", "/api/stats/rasch", "/api/stats/rattrapage",
    "/api/stats/overview?class_id=1", "/api/stats/items?quiz_title=Quiz 5",
])
def test_every_stats_endpoint_answers(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
    assert "error" not in r.json() or path.endswith("paired")


def test_ai_disabled_without_key(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = client.post("/api/ai/summary", json={})
    assert r.status_code == 503
    assert "clé" in r.json()["detail"].lower() or "ia" in r.json()["detail"].lower()


def test_no_student_name_is_ever_sent_to_the_ai(client, captured):
    names = [s["display_name"] for s in client.get("/api/students").json() if s.get("display_name")]
    assert len(names) == 90
    assert client.post("/api/ai/summary", json={}).status_code == 200
    assert client.post("/api/ai/ask", json={"question": "Quels élèves de 12B ont baissé ?"}).status_code == 200
    assert client.post("/api/ai/rattrapage", json={}).status_code == 200
    for kind in ("classes", "topics", "paired"):
        assert client.post("/api/ai/explain", json={"kind": kind}).status_code == 200
    assert len(captured) == 6
    everything = "\n".join(captured)
    assert "12B-" in everything                      # anonymous codes are used
    for full in names:
        for part in full.split():
            assert part not in everything, part


def test_import_roundtrip_and_mapping_memory(client, tmp_path):
    from tests.fixtures.make_messy_files import make_all
    files = {p.name: p for p in make_all(tmp_path).values()}
    path = files["one_sheet_per_class.xlsx"]

    def parse():
        with path.open("rb") as f:
            return client.post("/api/import/parse", files={"file": (path.name, f)},
                               data={"use_ai": "false"}).json()

    p = parse()
    assert p["mapping_source"] == "heuristic"
    assert not p["validation"]["can_commit"]          # missing date + duplicate student
    state = {"filename": p["filename"], "tables": p["tables"], "mapping": p["mapping"],
             "settings": dict(p["settings"], quiz_title="Quiz 9 – Révisions", quiz_date="2026-11-20"),
             "signature": p["signature"], "remember": True}
    # Committing with errors is refused by the server, whatever the browser says.
    assert client.post("/api/import/commit", json=state).status_code == 422
    # Fix: leave out the 12C sheet (it has the duplicate student).
    state["mapping"]["sheets"][2]["include"] = False
    v = client.post("/api/import/validate", json=state).json()
    assert v["can_commit"], v["issues"]
    saved = client.post("/api/import/commit", json=state).json()
    assert saved["quizzes"] == 2 and saved["scores"] == 8 * 5
    meta = client.get("/api/meta").json()
    assert sum(q["title"] == "Quiz 9 – Révisions" for q in meta["quizzes"]) == 2
    # Same layout again: the mapping is reused without any AI call.
    assert parse()["mapping_source"] == "remembered"


def test_password_protection(client, monkeypatch):
    from api.index import expected_token
    monkeypatch.setenv("APP_PASSWORD", "secret-test")
    assert client.get("/api/meta").status_code == 401
    assert client.get("/api/health").status_code == 200          # public
    client.cookies.set("quiz_auth", "wrong")
    assert client.get("/api/meta").status_code == 401
    client.cookies.set("quiz_auth", expected_token("secret-test"))
    assert client.get("/api/meta").status_code == 200
    client.cookies.clear()
    monkeypatch.delenv("APP_PASSWORD")
    monkeypatch.setenv("VERCEL", "1")                              # deployed without a password
    assert client.get("/api/meta").status_code == 503


def test_quiz_topics_in_order_and_editable(client):
    data = client.get("/api/quizzes/topics").json()
    titles = [q["title"] for q in data["quizzes"] if q["kind"] == "original"]
    assert titles[:8] == [f"Quiz {i}" for i in range(1, 9)]  # in date order, no topic in the titles
    assert [c["topic"] for c in data["chapters"]][:2] == ["exponentielles et logarithmes", "limites et continuité"]
    q3 = next(q for q in data["quizzes"] if q["title"] == "Quiz 3")
    assert q3["topic"] == "dérivation" and q3["mixed"] and q3["classes"] == ["12A", "12B", "12C"]

    # The whole quiz, in every class.
    assert client.put("/api/quizzes/topic", json={"title": "Quiz 3", "topic": "dérivation"}).json()["updated"] == 18
    q3 = next(q for q in client.get("/api/quizzes/topics").json()["quizzes"] if q["title"] == "Quiz 3")
    assert not q3["mixed"]
    # One question only, then no topic at all.
    client.put("/api/quizzes/topic", json={"title": "Quiz 3", "topic": "limites et continuité", "position": 4})
    q3 = next(q for q in client.get("/api/quizzes/topics").json()["quizzes"] if q["title"] == "Quiz 3")
    assert q3["mixed"] and q3["questions"][3]["topic"] == "limites et continuité"
    client.put("/api/quizzes/topic", json={"title": "Quiz 3", "topic": ""})
    q3 = next(q for q in client.get("/api/quizzes/topics").json()["quizzes"] if q["title"] == "Quiz 3")
    assert q3["topic"] is None
    assert client.put("/api/quizzes/topic", json={"title": "Quiz 99", "topic": "x"}).status_code == 404
    # Restore the demo topics for the other tests.
    assert client.post("/api/demo").status_code == 200
