"""All calls to the Claude API (Anthropic Python SDK). Server-side only.

Rules enforced here:
* The key comes from the ANTHROPIC_API_KEY environment variable; without it
  every function raises AIUnavailable and the app keeps working without AI.
* Claude never computes statistics: it only reads numbers computed in Python
  and writes text, or proposes a column mapping that Python then validates.
* Students are only ever identified by their anonymous code. Callers pass
  aggregated JSON built from the responses table, which has no names.
* Every call is rate-limited (AI_CALLS_PER_HOUR, counted in the database)
  and has a capped max_tokens.
"""

from __future__ import annotations

import base64
import json
import os
import time
from collections import deque

import anthropic

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")
CALLS_PER_HOUR = int(os.environ.get("AI_CALLS_PER_HOUR", "30"))

# max_tokens caps (they include the model's internal reasoning tokens).
MAX_TOKENS_TEXT = 4000
MAX_TOKENS_MAPPING = 8000
MAX_TOKENS_EXTRACTION = 16000

_client = None
_memory_calls: deque = deque()  # fallback rate limit when no database is configured


class AIUnavailable(RuntimeError):
    """AI cannot be used right now (no key, rate limit, API error). Message in French."""


def ai_enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def _get_client() -> anthropic.Anthropic:
    global _client
    if not ai_enabled():
        raise AIUnavailable("Fonctions IA désactivées : la clé ANTHROPIC_API_KEY n'est pas configurée.")
    if _client is None:
        _client = anthropic.Anthropic(timeout=120.0, max_retries=2)
    return _client


def _check_rate_limit(endpoint: str) -> None:
    """At most CALLS_PER_HOUR AI calls per hour (all users together)."""
    try:
        from . import db
        with db.connect() as conn:
            if db.ai_calls_last_hour(conn) >= CALLS_PER_HOUR:
                raise AIUnavailable(f"Limite atteinte ({CALLS_PER_HOUR} appels IA par heure). Réessayez plus tard.")
            db.record_ai_call(conn, endpoint)
    except AIUnavailable:
        raise
    except Exception:
        # No database: count calls in memory (per server instance).
        now = time.time()
        while _memory_calls and now - _memory_calls[0] > 3600:
            _memory_calls.popleft()
        if len(_memory_calls) >= CALLS_PER_HOUR:
            raise AIUnavailable(f"Limite atteinte ({CALLS_PER_HOUR} appels IA par heure). Réessayez plus tard.")
        _memory_calls.append(now)


def _call(endpoint: str, system: str, content: list[dict], max_tokens: int,
          schema: dict | None = None, effort: str = "low"):
    """One request to Claude. Returns the text, or the parsed JSON if `schema` is given.

    * output_config.format with a JSON schema makes the answer strictly
      follow the schema (structured outputs).
    * The server-side fallback (beta) lets the API retry on another model if
      the main model declines the request for safety reasons.
    """
    client = _get_client()
    _check_rate_limit(endpoint)
    output_config: dict = {"effort": effort}
    if schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
            output_config=output_config,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        raise AIUnavailable("Clé API Anthropic invalide.")
    except anthropic.RateLimitError:
        raise AIUnavailable("Le service IA est saturé (limite de débit). Réessayez dans une minute.")
    except anthropic.BadRequestError as e:
        raise AIUnavailable(f"Requête IA refusée : {e.message}")
    except anthropic.APIStatusError as e:
        raise AIUnavailable(f"Erreur du service IA ({e.status_code}). Réessayez plus tard.")
    except anthropic.APIConnectionError:
        raise AIUnavailable("Impossible de joindre le service IA (réseau).")

    if response.stop_reason == "refusal":
        raise AIUnavailable("L'IA a refusé de traiter cette demande.")
    if response.stop_reason == "max_tokens":
        raise AIUnavailable("Réponse IA tronquée (limite de longueur atteinte).")
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if schema is None:
        return text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise AIUnavailable("Réponse IA mal formée.")


def _nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


# --------------------------------------------------------------------------
# Import: table extraction (vision) and column mapping
# --------------------------------------------------------------------------

EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "sheets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
                },
                "required": ["name", "rows"],
                "additionalProperties": False,
            },
        },
        "notes": {"type": "string"},
    },
    "required": ["sheets", "notes"],
    "additionalProperties": False,
}


def extract_table(content: bytes, media_type: str, filename: str) -> dict:
    """Transcribe the grade table(s) of a PDF or photo into raw grids of text."""
    data = base64.standard_b64encode(content).decode("ascii")
    block_type = "document" if media_type == "application/pdf" else "image"
    system = (
        "You transcribe grade sheets for a math teacher. Copy the table(s) exactly as written: "
        "one grid per table, one inner list per row, one string per cell, including the header "
        "row(s) and any title line above the table. Keep numbers exactly as written (keep decimal "
        "commas). Use an empty string for empty cells. If a cell is unreadable write '?'. "
        "Do not compute anything, do not fix anything, do not add rows. "
        "In 'notes', mention in French anything uncertain."
    )
    return _call("extract", system, [
        {"type": block_type, "source": {"type": "base64", "media_type": media_type, "data": data}},
        {"type": "text", "text": f"Fichier : {filename}. Transcris le ou les tableaux de notes."},
    ], MAX_TOKENS_EXTRACTION, schema=EXTRACTION_SCHEMA, effort="medium")


MAPPING_SCHEMA = {
    "type": "object",
    "properties": {
        "layout": {"type": "string", "enum": ["wide", "long"]},
        "student_id_column": _nullable({"type": "string"}),
        "student_name_columns": {"type": "array", "items": {"type": "string"}},
        "class_column": _nullable({"type": "string"}),
        "total_column": _nullable({"type": "string"}),
        "total_out_of": _nullable({"type": "number"}),
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "label": {"type": "string"},
                    "max_points": _nullable({"type": "number"}),
                    "topic": _nullable({"type": "string"}),
                },
                "required": ["source", "label", "max_points", "topic"],
                "additionalProperties": False,
            },
        },
        "long_question_column": _nullable({"type": "string"}),
        "long_score_column": _nullable({"type": "string"}),
        "long_max_column": _nullable({"type": "string"}),
        "sheets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "sheet": {"type": "string"},
                    "include": {"type": "boolean"},
                    "class_name": _nullable({"type": "string"}),
                },
                "required": ["sheet", "include", "class_name"],
                "additionalProperties": False,
            },
        },
        "quiz_title": _nullable({"type": "string"}),
        "quiz_date": _nullable({"type": "string"}),
        "quiz_kind": _nullable({"type": "string", "enum": ["original", "rattrapage"]}),
        "notes": {"type": "string"},
    },
    "required": ["layout", "student_id_column", "student_name_columns", "class_column", "total_column",
                 "total_out_of", "questions", "long_question_column", "long_score_column", "long_max_column",
                 "sheets", "quiz_title", "quiz_date", "quiz_kind", "notes"],
    "additionalProperties": False,
}


def suggest_mapping(description: dict) -> dict:
    """Ask Claude which column is what. `description` contains only headers,
    sheet names, the file name, preamble lines and ~5 sample rows in which
    every name-like text has been replaced by a placeholder (see mapping.py)."""
    system = (
        "You map the columns of a teacher's grade file to a fixed structure. "
        "Columns are referred to by their exact header string. "
        "layout 'wide' = one row per student and one column per question; "
        "'long' = one row per (student, question) with a question column and a score column. "
        "In wide layout, each question's 'source' is its column header; in long layout it is a value "
        "of the question column. Never list the student, class or total columns as questions. "
        "Use the barème or headers like '(/4)' for max_points, else null. "
        "Suggest a topic per question only from the given list of known topics or obvious header words "
        "(French, lower case, e.g. 'dérivation'), else null. "
        "sheets: one entry per sheet; class_name from the sheet name, preamble or file name if clear. "
        "quiz_date as YYYY-MM-DD if written somewhere, else null. quiz_kind 'rattrapage' only if the "
        "file says so. Placeholders like [TEXTE 3] stand for hidden names. Write 'notes' in French."
    )
    return _call("mapping", system, [{"type": "text", "text": json.dumps(description, ensure_ascii=False)}],
                 MAX_TOKENS_MAPPING, schema=MAPPING_SCHEMA, effort="medium")


# --------------------------------------------------------------------------
# Interpretation of computed results (text only)
# --------------------------------------------------------------------------

INTERPRETER_RULES = (
    "You help a French high-school math teacher read statistics that were computed by code. "
    "Use ONLY the numbers in the JSON you receive; never compute new statistics, never invent data. "
    "Students appear only as anonymous codes. Write in French, plain language, short sentences, "
    "no headings with emojis, no marketing tone. Numbers with a decimal comma. "
    "The text is a draft the teacher will review."
)


def weekly_summary(stats_json: dict) -> str:
    system = INTERPRETER_RULES + (
        " Write a short weekly report (120 to 200 words) as 3 or 4 short paragraphs: overall level, "
        "differences between classes worth noticing (only if the test says so), weak questions or "
        "topics, students to watch (codes only). Mention uncertainty when samples are small.")
    return _call("summary", system, [{"type": "text", "text": json.dumps(stats_json, ensure_ascii=False)}],
                 MAX_TOKENS_TEXT)


ASK_SCHEMA = {
    "type": "object",
    "properties": {
        "answerable": {"type": "boolean"},
        "answer": {"type": "string"},
        "tables_used": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["answerable", "answer", "tables_used"],
    "additionalProperties": False,
}


def ask_data(question: str, tables: dict) -> dict:
    system = INTERPRETER_RULES + (
        " Answer the teacher's question using ONLY the tables provided. If the tables do not contain "
        "the information, set answerable to false and say clearly in French that the data does not "
        "contain the answer (and what would be needed). List the names of the tables you used.")
    content = [{"type": "text", "text": "Tables :\n" + json.dumps(tables, ensure_ascii=False)},
               {"type": "text", "text": "Question de l'enseignante : " + question[:1000]}]
    return _call("ask", system, content, MAX_TOKENS_TEXT, schema=ASK_SCHEMA)


def rattrapage_rationale(stats_json: dict) -> str:
    system = INTERPRETER_RULES + (
        " The JSON lists the 3 weakest topics and the questions to revisit, chosen by code. For each "
        "topic, write 2 or 3 sentences explaining why it was chosen (cite the success rates) and what "
        "to revisit in class. Do not change the selection.")
    return _call("rattrapage", system, [{"type": "text", "text": json.dumps(stats_json, ensure_ascii=False)}],
                 MAX_TOKENS_TEXT)


def explain_test(result_json: dict) -> str:
    system = INTERPRETER_RULES + (
        " Explain this statistical test result to the teacher in 100 to 160 words: what was compared, "
        "what the p-value means here (probability of a difference at least this large if there were "
        "no real difference), what the effect size means concretely, what the confidence interval "
        "says, and one limitation (sample size, assumptions). Do not use jargon without explaining it.")
    return _call("explain", system, [{"type": "text", "text": json.dumps(result_json, ensure_ascii=False)}],
                 MAX_TOKENS_TEXT)
