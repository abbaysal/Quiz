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
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from api import ai, db  # noqa: E402
from api.importer import prepare_import  # noqa: E402
from api.importer.mapping import mapping_to_remember  # noqa: E402
from api.importer.parse import ImportError_  # noqa: E402
from api.importer.validate import validate  # noqa: E402
from api.stats import descriptive, frames, items, rasch, tests, trends  # noqa: E402
from api.stats.frames import jsonable  # noqa: E402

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
    return [c["name"] for c in m["classes"]], m["topics"], m["quizzes"]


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
