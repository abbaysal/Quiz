"""Database access (Neon Postgres through psycopg 3).

Every request opens a short-lived connection: this suits serverless
functions. Use Neon's *pooled* connection string in production.

Command line:  python -m api.db migrate     (apply migrations/*.sql)
"""

from __future__ import annotations

import os
import re
import sys
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .stats.frames import RESPONSE_COLUMNS

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
_schema_ready = False  # cached per serverless instance


class DatabaseNotConfigured(RuntimeError):
    pass


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise DatabaseNotConfigured("DATABASE_URL n'est pas défini.")
    return url


@contextmanager
def connect():
    """Open a connection, commit on success, roll back on error, always close."""
    conn = psycopg.connect(database_url(), row_factory=dict_row, connect_timeout=10)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Migrations
# --------------------------------------------------------------------------

def apply_migrations(conn) -> list[str]:
    """Run every migrations/NNN_*.sql file not applied yet, in name order.

    A Postgres advisory lock makes this safe if two serverless instances
    start at the same time.
    """
    applied_now = []
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(424242)")
        cur.execute("CREATE TABLE IF NOT EXISTS schema_migrations ("
                    "version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        cur.execute("SELECT version FROM schema_migrations")
        done = {row["version"] for row in cur.fetchall()}
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in done:
                continue
            cur.execute(path.read_text(encoding="utf-8"))
            cur.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))
            applied_now.append(path.name)
    return applied_now


def ensure_schema() -> None:
    """Apply migrations once per process (called by the API on first use)."""
    global _schema_ready
    if _schema_ready:
        return
    with connect() as conn:
        apply_migrations(conn)
    _schema_ready = True


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------

RESPONSES_SQL = """
SELECT s.id AS student_id, s.code AS student_code, c.id AS class_id, c.name AS class_name,
       q.id AS quiz_id, q.title AS quiz_title, q.quiz_date, q.kind AS quiz_kind,
       q.original_quiz_id, qu.id AS question_id, qu.position, qu.label, qu.topic,
       qu.max_points::float AS max_points, sc.score::float AS score
FROM scores sc
JOIN students s   ON s.id = sc.student_id
JOIN questions qu ON qu.id = sc.question_id
JOIN quizzes q    ON q.id = qu.quiz_id
JOIN classes c    ON c.id = q.class_id
ORDER BY q.quiz_date, c.name, s.code, qu.position
"""


def load_responses(conn) -> pd.DataFrame:
    """All scores as one long table (see api/stats/frames.py). No names."""
    with conn.cursor() as cur:
        cur.execute(RESPONSES_SQL)
        rows = cur.fetchall()
    df = pd.DataFrame(rows, columns=RESPONSE_COLUMNS)
    if not df.empty:
        df["quiz_date"] = pd.to_datetime(df["quiz_date"])
        df["original_quiz_id"] = df["original_quiz_id"].astype("Int64")
        df["topic"] = df["topic"].fillna("(sans thème)")
    return df


def load_meta(conn) -> dict:
    """Classes, quizzes and topics for the selectors of the interface."""
    with conn.cursor() as cur:
        cur.execute("SELECT c.id, c.name, c.level, count(s.id) AS n_students FROM classes c "
                    "LEFT JOIN students s ON s.class_id = c.id GROUP BY c.id ORDER BY c.name")
        classes = cur.fetchall()
        cur.execute("""
            SELECT q.id, q.class_id, c.name AS class_name, q.title, q.quiz_date, q.kind,
                   q.original_quiz_id, q.generated_quiz_id, count(qu.id) AS n_questions,
                   coalesce(sum(qu.max_points), 0)::float AS max_total,
                   EXISTS (SELECT 1 FROM scores sc JOIN questions q2 ON q2.id = sc.question_id
                           WHERE q2.quiz_id = q.id) AS has_scores
            FROM quizzes q JOIN classes c ON c.id = q.class_id
            LEFT JOIN questions qu ON qu.quiz_id = q.id
            GROUP BY q.id, c.name ORDER BY q.quiz_date, c.name""")
        rows = cur.fetchall()
        cur.execute("SELECT DISTINCT topic FROM questions WHERE topic IS NOT NULL ORDER BY topic")
        topics = [r["topic"] for r in cur.fetchall()]
    for q in rows:
        q["quiz_date"] = q["quiz_date"].isoformat()
    # Quizzes planned on the "Questions similaires" page have no scores yet:
    # they are listed apart so that the statistics pages ignore them.
    quizzes = [q for q in rows if q["has_scores"]]
    planned = [q for q in rows if not q["has_scores"]]
    return {"classes": classes, "quizzes": quizzes, "planned": planned, "topics": topics}


def quiz_topics(conn) -> list[dict]:
    """Every quiz title in date order, with its classes and the topic of each
    question (from the first class: the same quiz has the same questions)."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT q.title, q.kind, min(q.quiz_date) AS quiz_date, array_agg(DISTINCT c.name) AS classes,
                   min(q.id) AS first_id, bool_or(EXISTS (SELECT 1 FROM scores sc JOIN questions q2
                       ON q2.id = sc.question_id WHERE q2.quiz_id = q.id)) AS has_scores
            FROM quizzes q JOIN classes c ON c.id = q.class_id
            GROUP BY q.title, q.kind ORDER BY min(q.quiz_date), q.title""")
        quizzes = cur.fetchall()
        cur.execute("SELECT quiz_id, position, label, max_points::float AS max_points, topic FROM questions "
                    "WHERE quiz_id = ANY(%s) ORDER BY quiz_id, position", ([q["first_id"] for q in quizzes],))
        questions: dict[int, list] = {}
        for r in cur.fetchall():
            questions.setdefault(r.pop("quiz_id"), []).append(r)
    out = []
    for q in quizzes:
        qs = questions.get(q["first_id"], [])
        counts: dict[str | None, int] = {}
        for x in qs:
            counts[x["topic"]] = counts.get(x["topic"], 0) + 1
        main = max(counts, key=lambda t: (t is not None, counts[t])) if counts else None
        out.append({"title": q["title"], "kind": q["kind"], "date": q["quiz_date"].isoformat(),
                    "classes": sorted(q["classes"]), "has_scores": q["has_scores"], "questions": qs,
                    "topic": main,  # the most frequent topic
                    "mixed": len(counts) > 1})
    return out


def set_quiz_topic(conn, title: str, topic: str | None, position: int | None = None) -> int:
    """Set the topic of a quiz (all its questions, or one) in every class. Returns the rows changed."""
    topic = (topic or "").strip() or None
    with conn.cursor() as cur:
        cur.execute("UPDATE questions SET topic = %s WHERE quiz_id IN (SELECT id FROM quizzes WHERE title = %s)"
                    + (" AND position = %s" if position is not None else ""),
                    (topic, title) + ((position,) if position is not None else ()))
        return cur.rowcount


def load_students(conn, class_id: int | None = None) -> list[dict]:
    """Students with their display names: for the teacher's own screens only."""
    with conn.cursor() as cur:
        if class_id is None:
            cur.execute("SELECT s.id, s.code, s.display_name, c.name AS class_name FROM students s "
                        "JOIN classes c ON c.id = s.class_id ORDER BY c.name, s.code")
        else:
            cur.execute("SELECT s.id, s.code, s.display_name, c.name AS class_name FROM students s "
                        "JOIN classes c ON c.id = s.class_id WHERE c.id = %s ORDER BY s.code", (class_id,))
        return cur.fetchall()


# --------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------

def clear_all(conn) -> None:
    """Delete every class, student, quiz and score (keeps saved mappings)."""
    with conn.cursor() as cur:
        cur.execute("TRUNCATE scores, questions, quizzes, students, classes RESTART IDENTITY CASCADE")


def load_demo(conn, demo) -> dict:
    """Replace all data by the simulated demo data (data/simulate.py)."""
    clear_all(conn)
    ids = {"class": {}, "student": {}, "quiz": {}, "question": {}}
    with conn.cursor() as cur:
        for r in demo.classes.itertuples():
            cur.execute("INSERT INTO classes (name, level) VALUES (%s, %s) RETURNING id", (r.name, r.level))
            ids["class"][r.key] = cur.fetchone()["id"]
        for r in demo.students.itertuples():
            cur.execute("INSERT INTO students (class_id, code, display_name) VALUES (%s, %s, %s) RETURNING id",
                        (ids["class"][r.class_key], r.code, r.display_name))
            ids["student"][r.key] = cur.fetchone()["id"]
        for r in demo.quizzes.sort_values("key").itertuples():
            original = ids["quiz"].get(r.original_key) if pd.notna(r.original_key) else None
            cur.execute("INSERT INTO quizzes (class_id, title, quiz_date, kind, original_quiz_id) "
                        "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                        (ids["class"][r.class_key], r.title, r.quiz_date, r.kind, original))
            ids["quiz"][r.key] = cur.fetchone()["id"]
        for r in demo.questions.itertuples():
            cur.execute("INSERT INTO questions (quiz_id, position, label, max_points, topic) "
                        "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                        (ids["quiz"][r.quiz_key], r.position, r.label, r.max_points, r.topic))
            ids["question"][r.key] = cur.fetchone()["id"]
        cur.executemany("INSERT INTO scores (student_id, question_id, score) VALUES (%s, %s, %s)",
                        [(ids["student"][r.student_key], ids["question"][r.question_key], r.score)
                         for r in demo.scores.itertuples()])
    return {"classes": len(demo.classes), "students": len(demo.students),
            "quizzes": len(demo.quizzes), "scores": len(demo.scores)}


def normalize_name(name: str | None) -> str:
    """Lower case, no accents, single spaces: 'Élif  Kaya' -> 'elif kaya'."""
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", str(name))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip().lower()


def _get_or_create_class(cur, name: str) -> int:
    cur.execute("SELECT id FROM classes WHERE name = %s", (name,))
    row = cur.fetchone()
    if row:
        return row["id"]
    cur.execute("INSERT INTO classes (name, level) VALUES (%s, 'Terminale') RETURNING id", (name,))
    return cur.fetchone()["id"]


def _match_or_create_student(cur, class_id: int, class_name: str, code: str | None,
                             name: str | None, existing: list[dict]) -> tuple[int, bool]:
    """Find a student of the class by code, then by (normalized) name; else create.

    Returns (student id, created?).
    """
    if code and str(code).strip().isdigit():
        # A plain class-list number ("7") becomes a class-scoped code ("12B-07").
        code = f"{class_name}-{int(str(code).strip()):02d}"
    if code:
        for s in existing:
            if s["code"].lower() == str(code).strip().lower():
                return s["id"], False
    if name:
        target = normalize_name(name)
        for s in existing:
            if s["display_name"] and normalize_name(s["display_name"]) == target:
                return s["id"], False
    if not code:
        used = {s["code"] for s in existing}
        n = len(existing) + 1
        while f"{class_name}-{n:02d}" in used:
            n += 1
        code = f"{class_name}-{n:02d}"
    cur.execute("INSERT INTO students (class_id, code, display_name) VALUES (%s, %s, %s) RETURNING id",
                (class_id, str(code).strip(), name))
    new_id = cur.fetchone()["id"]
    existing.append({"id": new_id, "code": str(code).strip(), "display_name": name})
    return new_id, True


def _reuse_empty_quiz(cur, class_id: int, quiz: dict, original: int | None,
                      questions: list[dict]) -> tuple[int | None, bool]:
    """A quiz planned on the "Questions similaires" page (same class and title,
    no scores yet) is filled instead of creating a duplicate. Its questions
    are replaced by the imported ones, keeping the planned topics when the
    import has none; its link to the original quiz is kept."""
    cur.execute("""SELECT q.id, q.kind, q.original_quiz_id FROM quizzes q
                   WHERE q.class_id = %s AND q.title = %s
                     AND NOT EXISTS (SELECT 1 FROM scores sc JOIN questions qu ON qu.id = sc.question_id
                                     WHERE qu.quiz_id = q.id)
                   ORDER BY q.id LIMIT 1""", (class_id, quiz["title"]))
    row = cur.fetchone()
    if row is None:
        return None, False
    cur.execute("SELECT position, topic FROM questions WHERE quiz_id = %s", (row["id"],))
    planned_topics = {r["position"]: r["topic"] for r in cur.fetchall()}
    for pos, q in enumerate(questions, start=1):
        if not q.get("topic") and planned_topics.get(pos):
            q["topic"] = planned_topics[pos]
    kind = quiz["kind"] if quiz["kind"] == "rattrapage" or row["kind"] == "original" else row["kind"]
    link = (original or row["original_quiz_id"]) if kind == "rattrapage" else None
    cur.execute("DELETE FROM questions WHERE quiz_id = %s", (row["id"],))
    cur.execute("UPDATE quizzes SET quiz_date = %s, kind = %s, original_quiz_id = %s WHERE id = %s",
                (quiz["date"], kind, link, row["id"]))
    return row["id"], True


def save_import(conn, blocks: list[dict]) -> dict:
    """Save validated import blocks (see api/importer/validate.py).

    Each block = one quiz of one class: class name, quiz info, questions,
    students with one score per question (None = no score stored).
    """
    summary = {"quizzes": 0, "students_created": 0, "students_matched": 0, "scores": 0}
    created_ids, matched_ids = set(), set()  # a student appears in several blocks of a gradebook
    with conn.cursor() as cur:
        for block in blocks:
            class_id = _get_or_create_class(cur, block["class_name"])
            cur.execute("SELECT id, code, display_name FROM students WHERE class_id = %s", (class_id,))
            existing = cur.fetchall()
            quiz = block["quiz"]
            original = quiz.get("original_quiz_id") if quiz["kind"] == "rattrapage" else None
            if quiz["kind"] == "rattrapage" and original is None and quiz.get("original_title"):
                # The original may have been saved by an earlier block of the
                # same import (gradebook with both columns).
                cur.execute("SELECT id FROM quizzes WHERE class_id = %s AND title = %s AND kind = 'original' "
                            "ORDER BY quiz_date DESC, id DESC LIMIT 1", (class_id, quiz["original_title"]))
                row = cur.fetchone()
                original = row["id"] if row else None
            quiz_id, reused = _reuse_empty_quiz(cur, class_id, quiz, original, block["questions"])
            if quiz_id is None:
                cur.execute("INSERT INTO quizzes (class_id, title, quiz_date, kind, original_quiz_id) "
                            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                            (class_id, quiz["title"], quiz["date"], quiz["kind"], original))
                quiz_id = cur.fetchone()["id"]
            summary["quizzes"] += 1
            summary.setdefault("filled_planned", 0)
            summary["filled_planned"] += int(reused)
            question_ids = []
            for pos, q in enumerate(block["questions"], start=1):
                cur.execute("INSERT INTO questions (quiz_id, position, label, max_points, topic) "
                            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                            (quiz_id, pos, q["label"], q["max_points"], q.get("topic") or None))
                question_ids.append(cur.fetchone()["id"])
            rows = []
            for st in block["students"]:
                if all(s is None for s in st["scores"]):
                    continue  # absent
                sid, created = _match_or_create_student(cur, class_id, block["class_name"],
                                                        st.get("code"), st.get("name"), existing)
                (created_ids if created else matched_ids).add(sid)
                rows += [(sid, qid, s) for qid, s in zip(question_ids, st["scores"]) if s is not None]
            cur.executemany("INSERT INTO scores (student_id, question_id, score) VALUES (%s, %s, %s)", rows)
            summary["scores"] += len(rows)
    summary["students_created"] = len(created_ids)
    summary["students_matched"] = len(matched_ids - created_ids)
    return summary


def delete_quiz(conn, quiz_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM quizzes WHERE id = %s", (quiz_id,))


# --------------------------------------------------------------------------
# Generated quizzes ("Questions similaires")
# --------------------------------------------------------------------------

def save_generated(conn, title: str, original_title: str | None, document: dict,
                   planned: list[dict]) -> dict:
    """Store a generated quiz and create the planned rattrapage quizzes.

    `planned` = [{class_name, title, date, original_quiz_id, kind, questions:
    [{label, max_points, topic}]}]: one empty quiz per class and version
    (kind "rattrapage" by default; "original" for a new quiz written from the manual)."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO generated_quizzes (title, original_title, document) "
                    "VALUES (%s, %s, %s) RETURNING id", (title, original_title, Jsonb(document)))
        gen_id = cur.fetchone()["id"]
        created = []
        for p in planned:
            class_id = _get_or_create_class(cur, p["class_name"])
            cur.execute("SELECT id FROM quizzes WHERE class_id = %s AND title = %s", (class_id, p["title"]))
            if cur.fetchone():
                raise ValueError(f"La classe {p['class_name']} a déjà un quiz intitulé « {p['title']} ».")
            cur.execute("INSERT INTO quizzes (class_id, title, quiz_date, kind, original_quiz_id, generated_quiz_id) "
                        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                        (class_id, p["title"], p["date"], p.get("kind", "rattrapage"),
                         p.get("original_quiz_id") if p.get("kind", "rattrapage") == "rattrapage" else None, gen_id))
            quiz_id = cur.fetchone()["id"]
            for pos, q in enumerate(p["questions"], start=1):
                cur.execute("INSERT INTO questions (quiz_id, position, label, max_points, topic) "
                            "VALUES (%s, %s, %s, %s, %s)",
                            (quiz_id, pos, q["label"], q["max_points"], q.get("topic") or None))
            created.append({"class_name": p["class_name"], "title": p["title"], "quiz_id": quiz_id})
    return {"id": gen_id, "quizzes": created}


def list_generated(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT g.id, g.title, g.original_title, g.created_at, g.document,
                   coalesce(json_agg(json_build_object(
                       'quiz_id', q.id, 'title', q.title, 'class_name', c.name,
                       'n_scores', (SELECT count(*) FROM scores sc JOIN questions qu ON qu.id = sc.question_id
                                    WHERE qu.quiz_id = q.id)))
                       FILTER (WHERE q.id IS NOT NULL), '[]') AS quizzes
            FROM generated_quizzes g
            LEFT JOIN quizzes q ON q.generated_quiz_id = g.id
            LEFT JOIN classes c ON c.id = q.class_id
            GROUP BY g.id ORDER BY g.created_at DESC""")
        rows = cur.fetchall()
    for r in rows:
        r["created_at"] = r["created_at"].isoformat()
    return rows


def delete_generated(conn, gen_id: int) -> None:
    """Delete a generated quiz and the planned quizzes that have no scores yet
    (quizzes with imported results are kept)."""
    with conn.cursor() as cur:
        cur.execute("""DELETE FROM quizzes q WHERE q.generated_quiz_id = %s
                       AND NOT EXISTS (SELECT 1 FROM scores sc JOIN questions qu ON qu.id = sc.question_id
                                       WHERE qu.quiz_id = q.id)""", (gen_id,))
        cur.execute("DELETE FROM generated_quizzes WHERE id = %s", (gen_id,))


# --------------------------------------------------------------------------
# Remembered import mappings and AI rate limiting
# --------------------------------------------------------------------------

def get_mapping(conn, signature: str) -> dict | None:
    with conn.cursor() as cur:
        cur.execute("UPDATE import_mappings SET last_used_at = now(), use_count = use_count + 1 "
                    "WHERE signature = %s RETURNING mapping", (signature,))
        row = cur.fetchone()
    return row["mapping"] if row else None


def save_mapping(conn, signature: str, mapping: dict, description: str) -> None:
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO import_mappings (signature, mapping, description) VALUES (%s, %s, %s)
                       ON CONFLICT (signature) DO UPDATE SET mapping = EXCLUDED.mapping,
                       description = EXCLUDED.description, last_used_at = now()""",
                    (signature, Jsonb(mapping), description))


def ai_calls_last_hour(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM ai_calls WHERE created_at > now() - interval '1 hour'")
        return cur.fetchone()["n"]


def record_ai_call(conn, endpoint: str) -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO ai_calls (endpoint) VALUES (%s)", (endpoint,))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "migrate":
        with connect() as c:
            done = apply_migrations(c)
        print("Migrations appliquées :", ", ".join(done) if done else "aucune (base à jour)")
    else:
        print("Usage : python -m api.db migrate")
