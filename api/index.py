"""FastAPI application: every /api/* route of the site.

On Vercel this file is the single Python serverless function; the Next.js
config rewrites /api/* to it. Locally: `uvicorn api.index:app --port 8000`.

Each route loads the data it needs from Postgres, calls the statistics
functions (api/stats/*) and returns JSON. The AI routes first compute the
statistics, then send only aggregated, anonymous JSON to Claude.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import sys
from pathlib import Path

# Make "api" and "data" importable when Vercel runs this file directly.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from api import ai, db  # noqa: E402
from api.importer import prepare_import  # noqa: E402
from api.importer.mapping import mapping_to_remember  # noqa: E402
from api.importer.parse import ImportError_  # noqa: E402
from api.importer.validate import validate  # noqa: E402
from api.stats import descriptive, distributions, frames, items, rasch, tests, trends  # noqa: E402
from api.stats.frames import clean_number, jsonable  # noqa: E402

app = FastAPI(title="Quiz analytics API", docs_url="/api/docs", openapi_url="/api/openapi.json")


# --------------------------------------------------------------------------
# Access control (defence in depth: the Next.js middleware checks first)
# --------------------------------------------------------------------------

AUTH_COOKIE = "quiz_auth"


def expected_token(password: str) -> str:
    """The cookie value: HMAC-SHA256 of a fixed message, keyed by APP_PASSWORD.
    The same computation is done in middleware.ts (Web Crypto)."""
    return hmac.new(password.encode(), b"quiz-analytics-session-v1", hashlib.sha256).hexdigest()


def require_auth(request: Request) -> None:
    password = os.environ.get("APP_PASSWORD", "")
    if not password:
        if os.environ.get("VERCEL"):
            raise HTTPException(503, "APP_PASSWORD n'est pas configuré sur le serveur.")
        return  # local development without a password
    token = request.cookies.get(AUTH_COOKIE, "")
    if not hmac.compare_digest(token, expected_token(password)):
        raise HTTPException(401, "Non authentifié.")


@app.exception_handler(db.DatabaseNotConfigured)
def _no_db(_, exc):
    return JSONResponse({"detail": "Base de données non configurée (DATABASE_URL)."}, status_code=503)


@app.exception_handler(ai.AIUnavailable)
def _no_ai(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.exception_handler(ImportError_)
def _bad_file(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


def load() -> tuple[pd.DataFrame, dict]:
    """All responses + metadata (classes, quizzes)."""
    db.ensure_schema()
    with db.connect() as conn:
        return db.load_responses(conn), db.load_meta(conn)


def select(responses: pd.DataFrame, class_id: int | None, quiz_title: str | None = None) -> pd.DataFrame:
    return frames.filter_responses(responses, class_id=class_id, quiz_title=quiz_title)


def latest_title(responses: pd.DataFrame, kind: str = "original") -> str | None:
    r = responses[responses["quiz_kind"] == kind]
    return None if r.empty else r.sort_values("quiz_date")["quiz_title"].iloc[-1]


# --------------------------------------------------------------------------
# General
# --------------------------------------------------------------------------

@app.get("/api/health")
def health():
    """Public route (no auth): is the backend up, is the DB reachable, is AI on?"""
    status = {"ok": True, "ai_enabled": ai.ai_enabled(), "database": False}
    try:
        db.ensure_schema()
        status["database"] = True
    except Exception as exc:  # report, do not crash
        status["database_error"] = exc.__class__.__name__
    return status


@app.get("/api/meta", dependencies=[Depends(require_auth)])
def meta():
    db.ensure_schema()
    with db.connect() as conn:
        m = db.load_meta(conn)
    m["ai_enabled"] = ai.ai_enabled()
    return jsonable(m)


@app.get("/api/students", dependencies=[Depends(require_auth)])
def students(class_id: int | None = None):
    """Codes with display names, for the teacher's screens (never sent to the AI)."""
    db.ensure_schema()
    with db.connect() as conn:
        return db.load_students(conn, class_id)


@app.post("/api/demo", dependencies=[Depends(require_auth)])
def load_demo():
    from data.simulate import generate_demo_data
    db.ensure_schema()
    with db.connect() as conn:
        return db.load_demo(conn, generate_demo_data())


@app.delete("/api/data", dependencies=[Depends(require_auth)])
def clear_data():
    db.ensure_schema()
    with db.connect() as conn:
        db.clear_all(conn)
    return {"ok": True}


@app.get("/api/quizzes/topics", dependencies=[Depends(require_auth)])
def get_quiz_topics():
    """Quizzes in order with their topics, and the manual's chapters to choose from."""
    db.ensure_schema()
    with db.connect() as conn:
        return {"quizzes": db.quiz_topics(conn), "chapters": manual.catalogue(),
                "topics": db.load_meta(conn)["topics"]}


class TopicBody(BaseModel):
    title: str
    topic: str | None = None
    position: int | None = None  # one question only; None = the whole quiz


@app.put("/api/quizzes/topic", dependencies=[Depends(require_auth)])
def put_quiz_topic(body: TopicBody):
    if body.topic and len(body.topic) > 80:
        raise HTTPException(400, "Thème trop long (80 caractères au plus).")
    db.ensure_schema()
    with db.connect() as conn:
        n = db.set_quiz_topic(conn, body.title, body.topic, body.position)
    if n == 0:
        raise HTTPException(404, "Quiz introuvable.")
    return {"ok": True, "updated": n}


@app.delete("/api/quizzes/{quiz_id}", dependencies=[Depends(require_auth)])
def delete_quiz(quiz_id: int):
    db.ensure_schema()
    with db.connect() as conn:
        db.delete_quiz(conn, quiz_id)
    return {"ok": True}


# --------------------------------------------------------------------------
# Import
# --------------------------------------------------------------------------

class ImportState(BaseModel):
    """What the browser sends back at each step (the server keeps no state)."""
    filename: str
    tables: list[dict]
    mapping: dict
    settings: dict
    signature: str | None = None
    remember: bool = True


def _known(conn) -> tuple[list[str], list[str], list[dict]]:
    m = db.load_meta(conn)
    # Planned quizzes (has_scores false) are included so that validation can
    # say that the import will fill them.
    return [c["name"] for c in m["classes"]], m["topics"], m["quizzes"] + m["planned"]


@app.post("/api/import/parse", dependencies=[Depends(require_auth)])
async def import_parse(file: UploadFile = File(...), use_ai: bool = Form(True),
                       documents_ok: bool = Form(False)):
    content = await file.read()
    db.ensure_schema()
    with db.connect() as conn:
        classes, topics, quizzes = _known(conn)
        result = prepare_import(file.filename or "fichier", content, classes, topics,
                                find_remembered=lambda sig: db.get_mapping(conn, sig),
                                use_ai=use_ai, documents_allowed=documents_ok)
    result["validation"] = validate(result["tables"], result["mapping"], result["settings"], classes, quizzes)
    result["known_classes"], result["known_topics"] = classes, topics
    result["original_titles"] = sorted({q["title"] for q in quizzes if q["kind"] == "original"})
    return jsonable(result)


@app.post("/api/import/validate", dependencies=[Depends(require_auth)])
def import_validate(state: ImportState):
    db.ensure_schema()
    with db.connect() as conn:
        classes, _, quizzes = _known(conn)
    return jsonable(validate(state.tables, state.mapping, state.settings, classes, quizzes))


@app.post("/api/import/commit", dependencies=[Depends(require_auth)])
def import_commit(state: ImportState):
    """Validate again (never trust the browser) and save. Nothing is saved if
    there is any error."""
    db.ensure_schema()
    with db.connect() as conn:
        classes, _, quizzes = _known(conn)
        result = validate(state.tables, state.mapping, state.settings, classes, quizzes)
        if not result["can_commit"]:
            raise HTTPException(422, "Des erreurs restent à corriger avant l'enregistrement.")
        summary = db.save_import(conn, result["blocks"])
        if state.remember and state.signature:
            db.save_mapping(conn, state.signature, mapping_to_remember(state.mapping), state.filename)
    return summary


# --------------------------------------------------------------------------
# Statistics
# --------------------------------------------------------------------------

@app.get("/api/stats/home", dependencies=[Depends(require_auth)])
def stats_home():
    """The home dashboard: latest quiz, the term so far, students to watch,
    weakest topics and planned quizzes (all classes). Names for the teacher's screen."""
    responses, m = load()
    planned = sorted({(q["title"], q["quiz_date"], q["kind"]) for q in m["planned"]}, key=lambda t: t[1])
    base = {"ai_enabled": ai.ai_enabled(),
            "planned": [{"title": t, "date": d, "kind": k,
                         "classes": sorted(q["class_name"] for q in m["planned"] if q["title"] == t)}
                        for t, d, k in planned]}
    if responses.empty:
        return jsonable({**base, "empty": True})
    totals = frames.quiz_totals(responses)
    orig = totals[totals["quiz_kind"] == "original"]
    order = orig.groupby("quiz_title")["quiz_date"].min().sort_values()
    titles = list(order.index)
    term = []
    for t in titles:
        g = orig[orig["quiz_title"] == t]
        term.append({"quiz_title": t, "date": str(pd.Timestamp(order[t]).date()),
                     "mean": clean_number(g["score20"].mean()),
                     "pct_below_10": clean_number(100 * (g["score20"] < 10).mean()),
                     "by_class": {c: clean_number(x["score20"].mean()) for c, x in g.groupby("class_name")}})
    latest = term[-1] if term else None
    previous = term[-2] if len(term) > 1 else None
    if latest:
        g = orig[orig["quiz_title"] == latest["quiz_title"]]
        latest = {**latest, "n": int(len(g)), "median": clean_number(g["score20"].median()),
                  "delta": clean_number(latest["mean"] - previous["mean"]) if previous else None,
                  "previous_title": previous["quiz_title"] if previous else None}
    names = _names()
    risk = [{**r, "name": names.get(r["student_code"])} for r in trends.at_risk(orig) if r["current"]]
    weak = items.weakest_topics(responses[responses["quiz_kind"] == "original"], n_topics=3, n_questions=1)["topics"]
    rattrapages = sorted({t for t in totals[totals["quiz_kind"] == "rattrapage"]["quiz_title"]})
    return jsonable({
        **base, "empty": False,
        "counts": {"classes": len(m["classes"]), "students": int(responses["student_code"].nunique()),
                   "quizzes": len(titles), "rattrapages": len(rattrapages)},
        "classes": sorted(orig["class_name"].unique().tolist()),
        "latest": latest, "term": term,
        "at_risk": risk[:12], "n_at_risk": len(risk),
        "weak_topics": [{"topic": w["topic"], "rate": w["rate"], "n_students_below_50": len(w["students_below_50"]),
                         "chapter": getattr(manual.chapter_for_topic(w["topic"]), "number", None)} for w in weak],
    })


@app.get("/api/stats/overview", dependencies=[Depends(require_auth)])
def stats_overview(class_id: int | None = None, quiz_title: str | None = None):
    responses, _ = load()
    if responses.empty:
        return {"empty": True}
    title = quiz_title or latest_title(responses)
    sel = select(responses, class_id)
    totals = frames.quiz_totals(sel)
    quiz_totals = totals[totals["quiz_title"] == title]
    ov = descriptive.overview(quiz_totals)
    matrix, mx, topics = frames.item_matrix(select(sel, None, title))
    ia = items.item_analysis(matrix, mx, topics)
    risk = trends.at_risk(totals[totals["quiz_kind"] == "original"])
    by_class_quiz = descriptive.describe_groups(totals, ["class_name", "quiz_title", "quiz_kind"])
    return jsonable({
        "quiz_title": title, **ov,
        "kpi": {"mean": ov["overall"]["mean"], "median": ov["overall"]["median"],
                "pct_below_10": ov["overall"]["pct_below_10"], "n": ov["overall"]["n"],
                "alpha": ia.get("alpha"), "at_risk": sum(r["current"] for r in risk)},
        "at_risk": risk,
        "table": by_class_quiz,
    })


@app.get("/api/stats/items", dependencies=[Depends(require_auth)])
def stats_items(class_id: int | None = None, quiz_title: str | None = None):
    responses, _ = load()
    if responses.empty:
        return {"empty": True}
    title = quiz_title or latest_title(responses)
    sel = select(responses, class_id, title)
    matrix, mx, topics = frames.item_matrix(sel)
    result = items.item_analysis(matrix, mx, topics)
    originals = select(responses, class_id)
    originals = originals[originals["quiz_kind"] == "original"]
    result["heatmap"] = items.topic_student_heatmap(originals)
    result["quiz_title"] = title
    return jsonable(result)


@app.get("/api/stats/compare", dependencies=[Depends(require_auth)])
def stats_compare(quiz_title: str | None = None):
    """Classes compared on one quiz (all classes, whatever the class selector)."""
    responses, _ = load()
    if responses.empty:
        return {"empty": True}
    title = quiz_title or latest_title(responses)
    totals = frames.quiz_totals(select(responses, None, title))
    result = tests.compare_classes(totals)
    result["quiz_title"] = title
    return jsonable(result)


@app.get("/api/stats/topics", dependencies=[Depends(require_auth)])
def stats_topics(threshold: float = 0.5, quiz_title: str | None = None):
    responses, _ = load()
    if responses.empty:
        return {"empty": True}
    sel = responses[responses["quiz_kind"] == "original"]
    if quiz_title:
        sel = sel[sel["quiz_title"] == quiz_title]
    return jsonable(tests.topic_class_chi2(sel, threshold))


@app.get("/api/stats/paired", dependencies=[Depends(require_auth)])
def stats_paired(rattrapage_title: str | None = None, class_id: int | None = None):
    responses, meta_ = load()
    ratt = [q for q in meta_["quizzes"] if q["kind"] == "rattrapage"
            and (class_id is None or q["class_id"] == class_id)]
    titles = sorted({q["title"] for q in ratt})
    if not titles:
        return {"error": "Aucun rattrapage enregistré.", "titles": []}
    title = rattrapage_title if rattrapage_title in titles else titles[-1]
    ids = [q["id"] for q in ratt if q["title"] == title]
    totals = frames.quiz_totals(select(responses, class_id))
    result = tests.original_vs_rattrapage(totals, ids)
    result["titles"] = titles
    result["selected"] = title
    return jsonable(result)


@app.get("/api/stats/trends", dependencies=[Depends(require_auth)])
def stats_trends(class_id: int | None = None, threshold: float = trends.AT_RISK_THRESHOLD):
    responses, _ = load()
    if responses.empty:
        return {"empty": True}
    sel = select(responses, class_id)
    totals = frames.quiz_totals(sel[sel["quiz_kind"] == "original"])
    return jsonable({
        "classes": trends.class_trends(totals),
        "trajectories": trends.student_trajectories(totals),
        "at_risk": trends.at_risk(totals, threshold),
        "correlations": trends.correlation_matrix(totals),
        "prediction": trends.predict_term_average(totals),
        "threshold": threshold,
    })


@app.get("/api/stats/distributions", dependencies=[Depends(require_auth)])
def stats_distributions(class_id: int | None = None, quiz_title: str | None = None):
    """Shape of the marks: the chosen quiz (all classes and class by class),
    every quiz of the term, and the students' averages."""
    responses, _ = load()
    if responses.empty:
        return {"empty": True}
    title = quiz_title or latest_title(responses)
    totals = frames.quiz_totals(select(responses, class_id))
    quiz = distributions.quiz_distributions(totals, title)
    names = _names(class_id)
    for p in quiz["points"]:
        p["name"] = names.get(p["code"])
    return jsonable({
        "quiz": quiz,
        "quizzes": distributions.all_quizzes(totals),
        "averages": distributions.averages(totals),
        "grid": distributions.GRID.tolist(),
    })


def _names(class_id: int | None = None) -> dict[str, str | None]:
    """Display names by code, for the teacher's screens only (never sent to the AI)."""
    with db.connect() as conn:
        return {s["code"]: s["display_name"] for s in db.load_students(conn, class_id)}


@app.get("/api/stats/students", dependencies=[Depends(require_auth)])
def stats_students(class_id: int | None = None):
    """Gradebook: every student's marks with names, average, rank and trend."""
    responses, _ = load()
    if responses.empty:
        return {"empty": True}
    book = distributions.gradebook(frames.quiz_totals(select(responses, class_id)))
    names = _names(class_id)
    for s in book["students"]:
        s["name"] = names.get(s["code"])
    return jsonable(book)


@app.get("/api/stats/student", dependencies=[Depends(require_auth)])
def stats_student(code: str):
    """One student against their class, quiz by quiz and topic by topic."""
    responses, _ = load()
    detail = distributions.student_detail(frames.quiz_totals(responses), responses, code)
    if detail is None:
        raise HTTPException(404, "Élève introuvable.")
    detail["name"] = _names().get(code)
    return jsonable(detail)


@app.get("/api/stats/rasch", dependencies=[Depends(require_auth)])
def stats_rasch():
    """Pooled over all classes and quizzes on purpose (n≈30 per class is small)."""
    responses, _ = load()
    return jsonable(rasch.rasch_analysis(responses))


@app.get("/api/stats/rattrapage", dependencies=[Depends(require_auth)])
def stats_rattrapage(class_id: int | None = None):
    responses, _ = load()
    if responses.empty:
        return {"empty": True}
    sel = select(responses, class_id)
    return jsonable(items.weakest_topics(sel[sel["quiz_kind"] == "original"]))


# --------------------------------------------------------------------------
# AI features: interpret computed results only
# --------------------------------------------------------------------------

class SummaryRequest(BaseModel):
    class_id: int | None = None
    quiz_title: str | None = None


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    class_id: int | None = None


class ExplainRequest(BaseModel):
    kind: str  # "classes" | "topics" | "paired"
    quiz_title: str | None = None
    rattrapage_title: str | None = None
    class_id: int | None = None


def _slim_test(result: dict) -> dict:
    """Keep the statistical content of a test result, drop long arrays."""
    drop = {"differences", "pairs", "residuals", "errors", "error_rates", "titles"}
    return {k: v for k, v in result.items() if k not in drop}


@app.post("/api/ai/summary", dependencies=[Depends(require_auth)])
def ai_summary(req: SummaryRequest):
    ov = stats_overview(req.class_id, req.quiz_title)
    if ov.get("empty"):
        raise HTTPException(400, "Aucune donnée.")
    it = stats_items(req.class_id, ov["quiz_title"])
    comp = stats_compare(ov["quiz_title"]) if req.class_id is None else None
    payload = {
        "quiz": ov["quiz_title"],
        "overall": ov["overall"], "per_class": ov["per_class"],
        "alpha": it.get("alpha"),
        "weak_questions": [{k: i[k] for k in ("label", "topic", "p", "D", "flags")}
                           for i in it.get("items", []) if i["flags"]],
        "class_comparison": _slim_test(comp) if comp else None,
        "students_at_risk": [{k: r[k] for k in ("student_code", "class_name", "last_scores")}
                             for r in ov["at_risk"] if r["current"]],
        "outliers": ov["outliers"],
    }
    return {"text": ai.weekly_summary(jsonable(payload)), "draft": True, "input": payload}


@app.post("/api/ai/ask", dependencies=[Depends(require_auth)])
def ai_ask(req: AskRequest):
    responses, _ = load()
    if responses.empty:
        raise HTTPException(400, "Aucune donnée.")
    sel = select(responses, req.class_id)
    totals = frames.quiz_totals(sel)
    originals = totals[totals["quiz_kind"] == "original"]
    item_tables = {}
    for title in sel.sort_values("quiz_date")["quiz_title"].unique():
        m, mx, tp = frames.item_matrix(select(sel, None, title))
        ia = items.item_analysis(m, mx, tp)
        item_tables[title] = {"alpha": ia.get("alpha"),
                              "questions": [{k: i[k] for k in ("label", "topic", "p", "D", "r_it")}
                                            for i in ia.get("items", [])]}
    per_student = originals.sort_values("quiz_date").groupby(["student_code", "class_name"])["score20"].agg(["mean", "count", "last"])
    tables = {
        "moyennes_par_classe_et_quiz": descriptive.describe_groups(totals, ["class_name", "quiz_title", "quiz_kind"]),
        "analyse_des_questions": item_tables,
        "reussite_par_theme": items.topic_success(sel[sel["quiz_kind"] == "original"]),
        "tendances": [{k: c[k] for k in ("class_name", "fit", "headline")} for c in trends.class_trends(originals)],
        "eleves_a_risque": trends.at_risk(originals),
        "eleves": [{"code": c, "classe": k, "moyenne": m, "nb_quiz": n, "dernier": l}
                   for (c, k), (m, n, l) in per_student.iterrows()],
    }
    result = ai.ask_data(req.question, jsonable(tables))
    return {**result, "draft": True}


@app.post("/api/ai/rattrapage", dependencies=[Depends(require_auth)])
def ai_rattrapage(req: SummaryRequest):
    weak = stats_rattrapage(req.class_id)
    if weak.get("empty"):
        raise HTTPException(400, "Aucune donnée.")
    payload = {"topics": [{k: t[k] for k in ("topic", "rate", "low", "high", "questions")} for t in weak["topics"]],
               "all_topics": weak["all_topics"]}
    return {"text": ai.rattrapage_rationale(payload), "draft": True}


@app.post("/api/ai/explain", dependencies=[Depends(require_auth)])
def ai_explain(req: ExplainRequest):
    if req.kind == "classes":
        result = stats_compare(req.quiz_title)
    elif req.kind == "topics":
        result = stats_topics(quiz_title=req.quiz_title)
    elif req.kind == "paired":
        result = stats_paired(req.rattrapage_title, req.class_id)
    else:
        raise HTTPException(400, "Type de test inconnu.")
    if result.get("error") or result.get("empty"):
        raise HTTPException(400, result.get("error", "Aucune donnée."))
    return {"text": ai.explain_test(_slim_test(result)), "draft": True}


# --------------------------------------------------------------------------
# Questions similaires (generator)
# --------------------------------------------------------------------------

from api.generator import manual, markup, pipeline  # noqa: E402
from api.generator.templates import TemplateError  # noqa: E402
from api.importer.parse import DOCUMENT_TYPES  # noqa: E402

TEXT_TYPES = {".tex", ".txt", ".md"}
MAX_STATEMENT_BYTES = 4_000_000  # Vercel refuses request bodies above 4.5 MB


@app.exception_handler(TemplateError)
def _bad_template(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=422)


def _stored_questions(conn, quiz_title: str) -> list[dict]:
    """Questions (label, points, topic) of a stored quiz, from its first class."""
    with conn.cursor() as cur:
        cur.execute("""SELECT qu.label, qu.max_points::float AS max_points, qu.topic
                       FROM questions qu JOIN quizzes q ON q.id = qu.quiz_id
                       WHERE q.id = (SELECT min(id) FROM quizzes WHERE title = %s)
                       ORDER BY qu.position""", (quiz_title,))
        return cur.fetchall()


@app.post("/api/generator/extract", dependencies=[Depends(require_auth)])
async def generator_extract(file: UploadFile | None = File(None), text: str = Form(""),
                            stored_title: str = Form(""), documents_ok: bool = Form(False)):
    """Read the quiz statement into questions (Claude; vision for PDF/photo).
    Only the statement is sent: no student data."""
    db.ensure_schema()
    with db.connect() as conn:
        topics = db.load_meta(conn)["topics"]
        stored = _stored_questions(conn, stored_title) if stored_title else []
    content, media_type = None, None
    if file is not None and file.filename:
        data = await file.read()
        if len(data) > MAX_STATEMENT_BYTES:
            raise HTTPException(413, "Fichier trop volumineux (4 Mo au plus).")
        ext = Path(file.filename).suffix.lower()
        if ext in TEXT_TYPES:
            text = (text + "\n\n" if text else "") + data.decode("utf-8", errors="replace")
        elif ext in DOCUMENT_TYPES:
            if not documents_ok:
                raise HTTPException(400, "Cochez la case confirmant que le document est un énoncé vierge "
                                         "(sans nom ni copie d'élève) avant de l'envoyer à l'IA.")
            content, media_type = data, DOCUMENT_TYPES[ext]
        else:
            raise HTTPException(400, "Format non pris en charge : PDF, image, .tex ou .txt.")
    if not text.strip() and content is None:
        raise HTTPException(400, "Collez l'énoncé ou choisissez un fichier.")
    known = list(dict.fromkeys([c.topic for c in manual.CHAPTERS] + topics))
    quiz = pipeline.split_lettered_items(markup.normalize_quiz(
        ai.extract_quiz(text=text or None, content=content, media_type=media_type, known_topics=known,
                        subtopics=manual.subtopic_choices())))
    for q in quiz["questions"]:
        # Keep only a sub-topic number of the manual ("1.4.2"), else none.
        sub = (q.get("subtopic") or "").split(" ")[0]
        q["subtopic"] = sub if manual.heading(sub) else None
    notes = [quiz.get("notes") or ""]
    if len(stored) == 1 and len(quiz["questions"]) > 1:
        # A quiz imported with one overall mark (gradebook): its topic applies to every question.
        for q in quiz["questions"]:
            q["topic"] = q.get("topic") or stored[0]["topic"]
    elif stored:
        # Fill missing points and topics from the stored quiz, by position
        # (only when the statement has one question per stored question).
        if len(stored) == len(quiz["questions"]):
            for q, s in zip(quiz["questions"], stored):
                q["points"] = q.get("points") if q.get("points") is not None else s["max_points"]
                q["topic"] = q.get("topic") or s["topic"]
        else:
            notes.append(f"Le quiz enregistré « {stored_title} » a {len(stored)} question(s) notée(s) et "
                         f"l'énoncé en a {len(quiz['questions'])} : barème et thèmes non recopiés.")
    quiz["notes"] = " ".join(n for n in notes if n).strip()
    quiz["stored_title"] = stored_title or None
    return quiz


class FromManualBody(BaseModel):
    sections: list[str] = Field(default_factory=list, max_length=20)
    exercises: list[str] = Field(default_factory=list, max_length=40)
    n_questions: int = Field(4, ge=1, le=10)
    wishes: str = Field("", max_length=400)


@app.post("/api/generator/from-manual", dependencies=[Depends(require_auth)])
def generator_from_manual(body: FromManualBody):
    """A new quiz written from exercises of the manual (no student data).
    It comes back like a statement read by the AI: the teacher reviews it,
    then the templates are made from the same exercises."""
    source = manual.resolve_source({"manual_sections": body.sections, "manual_exercises": body.exercises})
    if not source["exercises"]:
        raise HTTPException(400, "Choisissez au moins un sous-thème ou un exercice du manuel.")
    quiz = markup.normalize_quiz(ai.draft_quiz_from_manual(
        manual.exercise_blocks(source["exercises"]), body.n_questions, body.wishes, manual.subtopic_choices()))
    chapters = sorted({e["chapter"] for e in source["exercises"]})
    for q in quiz["questions"]:
        sub = (q.get("subtopic") or "").split(" ")[0]
        q["subtopic"] = sub if manual.heading(sub) else None
        if not q.get("topic"):
            c = manual.BY_NUMBER.get(int(sub.split(".")[0])) if q["subtopic"] else manual.BY_NUMBER.get(chapters[0])
            q["topic"] = c.topic if c else None
    quiz["manual_sections"] = body.sections or None
    quiz["manual_exercises"] = body.exercises or None
    quiz["stored_title"] = None
    quiz["from_manual"] = True
    ex_names = ", ".join(e["id"].split("-")[1] for e in source["exercises"])
    quiz["notes"] = (quiz.get("notes") or "") + (f" Écrit à partir des exercices {ex_names} du chapitre "
                                                  f"{'/'.join(map(str, chapters))}"
                                                  + (f" ({source['truncated']} exercice(s) non joints)" if source["truncated"] else "")
                                                  + ".")
    quiz["notes"] = quiz["notes"].strip()
    return quiz


@app.get("/api/manual", dependencies=[Depends(require_auth)])
def get_manual():
    """The class manual split into chapters, sub-topics and exercises."""
    idx = manual.index()
    return {"manual": manual.MANUAL_NAME, "chapters": idx["chapters"], "exercises": idx["exercises"],
            "max_exercises": manual.MAX_EXERCISES}


@app.get("/api/manual/image/{kind}/{name}", dependencies=[Depends(require_auth)])
def get_manual_image(kind: str, name: str):
    f = manual.image_file(f"{kind}/{name}")
    if f is None:
        raise HTTPException(404, "Image introuvable.")
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/generator/sources", dependencies=[Depends(require_auth)])
def generator_sources():
    """Stored quizzes to start from, and the weakest topics (Phase 1)."""
    responses, m = load()
    originals = sorted({q["title"] for q in m["quizzes"] if q["kind"] == "original"})
    weak = [] if responses.empty else [t["topic"] for t in
                                       items.weakest_topics(responses[responses["quiz_kind"] == "original"])["topics"]]
    return {"stored": originals, "weak_topics": weak, "ai_enabled": ai.ai_enabled(),
            "classes": [c["name"] for c in m["classes"]], "manual": manual.catalogue()}


class QuizBody(BaseModel):
    quiz: dict


@app.post("/api/generator/templates", dependencies=[Depends(require_auth)])
def generator_templates(body: QuizBody):
    quiz = body.quiz
    if not quiz.get("questions"):
        raise HTTPException(400, "Le quiz ne contient aucune question.")
    slim = {"title": quiz.get("title"), "instructions": quiz.get("instructions") or "", "questions": [
        {k: q.get(k) for k in ("number", "title", "points", "topic", "intro", "parts")}
        for q in quiz["questions"]]}
    # The manual: chosen exercises or sub-topics, else the questions' sub-topics,
    # else whole chapters (see manual.resolve_source).
    source = manual.resolve_source(quiz)
    chapters = source["chapters"]
    blocks = manual.exercise_blocks(source["exercises"]) if source["exercises"] else manual.chapter_blocks(chapters)
    result = pipeline.prepare_templates(quiz, ai.make_templates(slim, blocks, by_exercise=bool(source["exercises"])))
    result["manual_chapters"] = [{"number": c.number, "title": c.title} for c in chapters]
    result["manual_exercises"] = [e["id"] for e in source["exercises"]]
    result["manual_sections"] = source["sections"]
    result["manual_truncated"] = source["truncated"]
    return result


class CheckBody(BaseModel):
    quiz_question: dict
    template: dict


@app.post("/api/generator/check", dependencies=[Depends(require_auth)])
def generator_check(body: CheckBody):
    """Re-check one template after the teacher edited it (no AI)."""
    return pipeline.check_template(body.template, body.quiz_question)


class VariantsBody(BaseModel):
    quiz: dict
    templates: list[dict]
    n_versions: int = Field(2, ge=1, le=6)
    seed: int = 1
    vary: list[str] | None = None
    exclude: dict[str, list[dict]] | None = None


@app.post("/api/generator/variants", dependencies=[Depends(require_auth)])
def generator_variants(body: VariantsBody):
    return pipeline.generate_versions(body.quiz, body.templates, body.n_versions, body.seed,
                                      body.vary, body.exclude)


class RegenerateBody(BaseModel):
    quiz_question: dict
    template_row: dict
    seed: int = 1
    exclude: list[dict] = []


@app.post("/api/generator/regenerate", dependencies=[Depends(require_auth)])
def generator_regenerate(body: RegenerateBody):
    return pipeline.regenerate(body.quiz_question, body.template_row, body.seed, body.exclude)


class LatexBody(BaseModel):
    quiz: dict
    questions: list[dict]


@app.post("/api/generator/latex", dependencies=[Depends(require_auth)])
def generator_latex(body: LatexBody):
    return pipeline.documents(body.quiz, body.questions)


class SaveBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    quiz: dict
    versions: list[dict]
    version_titles: list[str]
    stored_title: str | None = None
    classes: list[str] = []
    date: str


@app.post("/api/generator/save", dependencies=[Depends(require_auth)])
def generator_save(body: SaveBody):
    """Store the generated quiz; plan one rattrapage quiz per version and
    class, linked to the original quiz of that class."""
    from api.importer.validate import parse_date
    when = parse_date(body.date)
    if not when:
        raise HTTPException(400, "Date invalide (AAAA-MM-JJ).")
    if len(body.version_titles) != len(body.versions) or len(set(body.version_titles)) != len(body.versions):
        raise HTTPException(400, "Chaque version doit avoir un titre différent.")
    db.ensure_schema()
    with db.connect() as conn:
        m = db.load_meta(conn)
        stored = _stored_questions(conn, body.stored_title) if body.stored_title else []
        if stored:
            item_list = [{"label": s["label"], "max_points": s["max_points"], "topic": s["topic"]} for s in stored]
        else:
            item_list = pipeline.scored_items(body.quiz)
        if body.classes and not item_list:
            raise HTTPException(400, "Barème manquant : indiquez les points de chaque question pour créer les quiz.")
        # A new quiz written from the manual (not linked to a stored quiz) is an original quiz.
        kind = "original" if body.quiz.get("from_manual") and not body.stored_title else "rattrapage"
        planned = []
        for title in body.version_titles:
            for class_name in body.classes:
                original = next((q["id"] for q in m["quizzes"] if q["class_name"] == class_name
                                 and q["title"] == body.stored_title and q["kind"] == "original"), None)
                planned.append({"class_name": class_name, "title": title, "date": when, "kind": kind,
                                "original_quiz_id": original, "questions": item_list})
        document = {"quiz": body.quiz, "versions": body.versions, "version_titles": body.version_titles,
                    "items": item_list}
        try:
            return {**db.save_generated(conn, body.title, body.stored_title, document, planned), "kind": kind}
        except ValueError as exc:
            raise HTTPException(409, str(exc))


@app.get("/api/generator/saved", dependencies=[Depends(require_auth)])
def generator_saved():
    """Saved generated quizzes, with the Rasch comparison of each version with
    the original once results have been imported."""
    responses, _ = load()
    with db.connect() as conn:
        saved = db.list_generated(conn)
    equivalence = []
    if any(q["n_scores"] for g in saved for q in g["quizzes"]):
        r = rasch.rasch_analysis(responses)
        equivalence = r.get("equivalence", []) if not r.get("error") else []
    for g in saved:
        titles = set(g["document"].get("version_titles") or [])
        g["rasch"] = [e for e in equivalence if e["rattrapage_title"] in titles]
    return jsonable(saved)


@app.delete("/api/generator/saved/{gen_id}", dependencies=[Depends(require_auth)])
def generator_delete(gen_id: int):
    db.ensure_schema()
    with db.connect() as conn:
        db.delete_generated(conn, gen_id)
    return {"ok": True}
