"""The "Questions similaires" workflow, from the reviewed quiz to the versions.

1. `prepare_templates(quiz, ai_result)`: read Claude's templates, check each
   one (safe parsing, the original values reproduce the original question
   and pass every check) and say for each question whether it can be varied.
2. `generate_versions(...)`: for each question to vary, draw as many
   verified variants as there are versions; other questions are copied.
3. `regenerate(...)`: one new variant for one question of one version.

Everything is stateless: the browser keeps the quiz, the templates and the
versions and sends back what is needed. Templates coming back from the
browser are parsed and checked again like the AI's.
"""

from __future__ import annotations

import re
import time

from .latex import build_documents
from .markup import normalize
from .sample import TIME_BUDGET, analyse_original, sample_variants, similarity
from .templates import TemplateError, parse_template

TOTAL_BUDGET = 40.0     # seconds of sampling per request, all questions together
SIMILARITY_WARNING = 0.9


# --------------------------------------------------------------------------
# The class quiz sheet: one instruction, then boxes a, b, c, d
# --------------------------------------------------------------------------

# An intro that defines something the parts use ("Soit f ...", "f(x) = ...").
_DEFINES = re.compile(r"=|\bsoit\b|\bon (consid|d[ée]finit|note|pose)|\ben d[ée]duire\b", re.I)


def split_lettered_items(quiz: dict) -> dict:
    """A quiz read as ONE question whose parts are independent items (an
    instruction such as "Calculer les limites suivantes" then a) b) c) d)) is
    the class quiz sheet: each item becomes its own question, lettered, and the
    instruction goes with the quiz instructions. Parts that depend on a common
    statement (a function defined in the intro, "en déduire") stay together."""
    questions = quiz.get("questions") or []
    if len(questions) != 1:
        return quiz
    q = questions[0]
    parts = q.get("parts") or []
    if len(parts) < 2 or _DEFINES.search(q.get("intro") or "") or any(
            re.search(r"d[ée]duire|pr[ée]c[ée]dent", p.get("text") or "", re.I) for p in parts):
        return quiz
    letters = "abcdefghijklmnopqrstuvwxyz"
    new_questions = []
    for i, p in enumerate(parts):
        number = (p.get("label") or "").strip(" .)") or letters[i % 26]
        new_questions.append({"number": number, "title": "", "points": p.get("points"), "topic": q.get("topic"),
                              "subtopic": q.get("subtopic"),
                              "intro": "", "parts": [{"label": "", "text": p.get("text") or "", "points": p.get("points")}]})
    instructions = " ".join(t for t in ((quiz.get("instructions") or "").strip(), (q.get("intro") or "").strip()) if t)
    return {**quiz, "instructions": instructions, "questions": new_questions}


# --------------------------------------------------------------------------
# Normalising Claude's answer (see TEMPLATE_SCHEMA in api/ai.py)
# --------------------------------------------------------------------------

def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def normalize_template(ai_q: dict, quiz_q: dict) -> dict:
    """Turn one template of Claude's answer into the dict parse_template
    reads. The teacher's reviewed structure (number, title, points, topic,
    part labels and points) wins over what the AI repeated."""
    params = []
    for p in ai_q.get("parameters") or []:
        values = [str(v) for v in p.get("values") or [] if not _blank(v)]
        params.append({
            "name": str(p.get("name") or "").strip(),
            "min": None if values or _blank(p.get("min")) else int(float(str(p["min"]).replace(",", "."))),
            "max": None if values or _blank(p.get("max")) else int(float(str(p["max"]).replace(",", "."))),
            "values": values or None,
            "exclude": [str(v) for v in p.get("exclude") or [] if not _blank(v)],
        })
    clean = dict(ai_q.get("clean") or {})
    if clean.get("rounding") is not None and int(clean["rounding"]) < 0:
        clean["rounding"] = None
    original = ai_q.get("original_values") or {}
    if isinstance(original, list):
        original = {str(o.get("name")): str(o.get("value")) for o in original}
    quiz_parts = quiz_q.get("parts") or []
    parts = []
    for i, part in enumerate(ai_q.get("parts") or []):
        task = dict(part.get("task") or {})
        # The AI gives the task's fields as key/value pairs (see TEMPLATE_SCHEMA).
        for arg in task.pop("args", None) or []:
            if isinstance(arg, dict) and isinstance(arg.get("key"), str):
                task.setdefault(arg["key"], arg.get("value", ""))
        task = {k: v for k, v in task.items() if not _blank(v) and v != []}
        task.setdefault("type", "none")
        qp = quiz_parts[i] if i < len(quiz_parts) else {}
        parts.append({"label": qp.get("label", part.get("label") or ""), "points": qp.get("points"),
                      "text": normalize(part.get("text") or ""), "task": task})
    return {
        "number": quiz_q.get("number") or ai_q.get("number") or "",
        "title": quiz_q.get("title") or "",
        "points": quiz_q.get("points"),
        "topic": quiz_q.get("topic"),
        "templatable": bool(ai_q.get("templatable", True)),
        "reason": ai_q.get("reason") or "",
        "intro": normalize(ai_q.get("intro") or ""),
        "parameters": params,
        "definitions": [d for d in ai_q.get("definitions") or [] if not _blank(d.get("name"))],
        "variables": ai_q.get("variables") or ["x"],
        "constraints": [c for c in ai_q.get("constraints") or [] if not _blank(c)],
        "clean": clean,
        "original_values": original,
        "parts": parts,
    }


def question_text(q: dict) -> str:
    return (q.get("intro") or "") + " " + " ".join(p.get("text") or "" for p in q.get("parts") or [])


def copy_question(quiz_q: dict, note: str = "") -> dict:
    """A question kept as in the original quiz (no computed answer)."""
    return {
        "number": quiz_q.get("number") or "", "title": quiz_q.get("title") or "",
        "points": quiz_q.get("points"), "topic": quiz_q.get("topic"), "intro": quiz_q.get("intro") or "",
        "parts": [{"label": p.get("label") or "", "points": p.get("points"), "text": p.get("text") or "",
                   "answer": "", "steps": [], "verified": False} for p in quiz_q.get("parts") or []],
        "source": "original", "note": note, "values": None, "difficulty": None,
    }


# --------------------------------------------------------------------------
# 1. Templates
# --------------------------------------------------------------------------

def check_template(raw: dict, quiz_q: dict) -> dict:
    """Status of one template: ok (can be varied), to_check (works but does
    not reproduce the original text exactly), not_templatable, error."""
    out = {"number": quiz_q.get("number") or raw.get("number"), "template": raw,
           "original": None, "similarity": None, "message": ""}
    if not raw.get("templatable", True):
        return {**out, "status": "not_templatable",
                "message": raw.get("reason") or "Question non paramétrable."}
    if len(raw.get("parts") or []) != max(1, len(quiz_q.get("parts") or [])):
        return {**out, "status": "error",
                "message": "Le modèle n'a pas le même nombre de sous-questions que l'énoncé."}
    try:
        t = parse_template(raw)
        if not t.parameters:
            raise TemplateError("Aucun paramètre ne varie.")
        analysis = analyse_original(t)
    except TemplateError as exc:
        return {**out, "status": "error", "message": str(exc)}
    sim = similarity(analysis.question, question_text(quiz_q))
    status, message = "ok", ""
    if sim < SIMILARITY_WARNING:
        status = "to_check"
        message = "Avec ses valeurs d'origine, le modèle ne redonne pas exactement l'énoncé : comparez les deux textes."
    unverified = [p.label or str(i + 1) for i, p in enumerate(t.parts) if p.task["type"] == "none"]
    if unverified:
        message = (message + " " if message else "") + (
            "Sous-question(s) " + ", ".join(unverified) + " : réponse non calculée (à rédiger).")
    return {**out, "status": status, "message": message, "original": analysis.question,
            "similarity": round(sim, 3), "steps": analysis.steps, "size": analysis.size}


def prepare_templates(quiz: dict, ai_result: dict) -> dict:
    ai_questions = ai_result.get("questions") or []
    by_number = {str(q.get("number")): q for q in ai_questions}
    rows = []
    for i, quiz_q in enumerate(quiz.get("questions") or []):
        ai_q = by_number.get(str(quiz_q.get("number"))) or (ai_questions[i] if i < len(ai_questions) else None)
        if ai_q is None:
            rows.append({"number": quiz_q.get("number"), "status": "error", "template": None, "original": None,
                         "similarity": None, "message": "L'IA n'a pas proposé de modèle pour cette question."})
            continue
        try:
            raw = normalize_template(ai_q, quiz_q)
        except (TypeError, ValueError, AttributeError):
            rows.append({"number": quiz_q.get("number"), "status": "error", "template": None, "original": None,
                         "similarity": None, "message": "Modèle illisible."})
            continue
        rows.append(check_template(raw, quiz_q))
    return {"questions": rows, "notes": ai_result.get("notes") or ""}


# --------------------------------------------------------------------------
# 2. Versions
# --------------------------------------------------------------------------

def _difficulty(v: dict) -> dict:
    """Variant vs original: number of solution steps and size of the numbers
    (largest numerator/denominator in the data and the answers)."""
    flag = ""
    if v["steps"] != v["original_steps"]:
        flag = "nombre d'étapes différent"
    elif v["size"] > 1.5 * v["original_size"] and v["size"] - v["original_size"] >= 5:
        flag = "nombres plus grands que dans l'original"
    elif v["size"] * 2 < v["original_size"] and v["original_size"] - v["size"] >= 5:
        flag = "nombres plus petits que dans l'original"
    return {"steps": v["steps"], "original_steps": v["original_steps"], "size": v["size"],
            "original_size": v["original_size"], "flag": flag}


def _variant_question(v: dict) -> dict:
    return {**v["question"], "source": "variant", "note": "", "values": v["values"], "difficulty": _difficulty(v)}


def generate_versions(quiz: dict, templates: list[dict], n_versions: int, seed: int,
                      vary: list[str] | None = None, exclude: dict | None = None) -> dict:
    """`templates` = the rows of prepare_templates (possibly edited);
    `vary` = numbers of the questions to vary (default: all usable);
    `exclude` = {number: [values already used]} (locked variants)."""
    n_versions = max(1, min(int(n_versions), 6))
    rows = {str(r.get("number")): r for r in templates}
    questions = quiz.get("questions") or []
    to_vary = [str(q.get("number")) for q in questions
               if rows.get(str(q.get("number")), {}).get("status") in ("ok", "to_check")
               and (vary is None or str(q.get("number")) in vary)]
    budget = min(TIME_BUDGET * 2, TOTAL_BUDGET / max(1, len(to_vary)))
    versions = [{"questions": []} for _ in range(n_versions)]
    report = {}
    for qi, quiz_q in enumerate(questions):
        number = str(quiz_q.get("number"))
        row = rows.get(number)
        variants, original = [], None
        if row and row.get("template") and row.get("status") in ("ok", "to_check"):
            try:
                t = parse_template(row["template"])
                analysis = analyse_original(t)
                original = {**analysis.question, "source": "original", "note": "", "values": None,
                            "difficulty": None}
                if number in to_vary:
                    variants, rep = sample_variants(t, analysis, n_versions, seed=seed * 1000 + qi,
                                                    exclude=(exclude or {}).get(number), time_budget=budget)
                    report[number] = {"found": len(variants), "tried": rep.tried, "rejected": rep.rejected}
            except TemplateError as exc:
                report[number] = {"found": 0, "error": str(exc)}
        for k in range(n_versions):
            if k < len(variants):
                versions[k]["questions"].append(_variant_question(variants[k]))
            elif number in to_vary:
                note = "Pas assez de variantes vérifiées : question d'origine conservée."
                versions[k]["questions"].append({**(original or copy_question(quiz_q)), "note": note})
            else:
                versions[k]["questions"].append(original or copy_question(quiz_q))
    return {"versions": versions, "report": report}


def regenerate(quiz_q: dict, row: dict, seed: int, exclude: list[dict] | None = None) -> dict:
    """One new variant of one question (different from `exclude`)."""
    if not row or row.get("status") not in ("ok", "to_check") or not row.get("template"):
        raise TemplateError("Cette question n'a pas de modèle utilisable.")
    t = parse_template(row["template"])
    analysis = analyse_original(t)
    variants, rep = sample_variants(t, analysis, 1, seed=seed, exclude=exclude, time_budget=TIME_BUDGET * 2)
    if not variants:
        raise TemplateError("Aucune nouvelle variante vérifiée n'a été trouvée"
                            + (f" ({rep.tried} essais)." if rep.tried else " : toutes les valeurs ont été utilisées."))
    return _variant_question(variants[0])


def documents(quiz: dict, questions: list[dict]) -> dict:
    return build_documents(quiz, questions)


def scored_items(quiz: dict) -> list[dict]:
    """The graded items of a quiz, for planning the rattrapage quizzes in the
    database: one per sub-question when every sub-question has its points,
    else one per question. [] if points are missing."""
    out = []
    for q in quiz.get("questions") or []:
        parts = q.get("parts") or []
        number = str(q.get("number") or len(out) + 1)
        if len(parts) > 1 and all(p.get("points") not in (None, "") for p in parts):
            for p in parts:
                out.append({"label": f"{number}{p.get('label') or ''}", "max_points": float(p["points"]),
                            "topic": q.get("topic")})
        elif q.get("points") not in (None, "") and float(q["points"]) > 0:
            out.append({"label": f"Q{number}", "max_points": float(q["points"]), "topic": q.get("topic")})
        else:
            return []
    return out
