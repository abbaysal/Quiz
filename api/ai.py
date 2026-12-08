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

from .generator.templates import TASK_TYPES

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")
CALLS_PER_HOUR = int(os.environ.get("AI_CALLS_PER_HOUR", "30"))

# max_tokens caps (they include the model's internal reasoning tokens).
MAX_TOKENS_TEXT = 4000
MAX_TOKENS_MAPPING = 8000
MAX_TOKENS_EXTRACTION = 16000
MAX_TOKENS_QUIZ = 16000
MAX_TOKENS_TEMPLATES = 24000
TEMPLATE_TIMEOUT = 240.0  # seconds; vercel.json allows the function 300 s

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
          schema: dict | None = None, effort: str = "low", timeout: float | None = None):
    """One request to Claude. Returns the text, or the parsed JSON if `schema` is given.

    * output_config.format with a JSON schema makes the answer strictly
      follow the schema (structured outputs).
    * The server-side fallback (beta) lets the API retry on another model if
      the main model declines the request for safety reasons.
    * If the API finds the schema too complex to enforce, the request is sent
      once more without strict decoding, with the schema in the instructions.
    """
    client = _get_client()
    _check_rate_limit(endpoint)
    output_config: dict = {"effort": effort}
    if schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": schema}

    def send(system_text: str, config: dict):
        return client.beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system_text,
            messages=[{"role": "user", "content": content}],
            output_config=config,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            **({"timeout": timeout} if timeout else {}),
        )

    strict = schema is not None
    try:
        try:
            response = send(system, output_config)
        except anthropic.BadRequestError as e:
            # A schema the API finds too complex to enforce ("compiled grammar is
            # too large"): ask once more for the same JSON without strict
            # decoding. The answer is still validated by the code that uses it.
            # No stable error_code exists for this case, hence the message test.
            if schema is None or "grammar" not in str(e.api_message or e.message).lower():
                raise
            strict = False
            response = send(system + "\n\nAnswer with ONE JSON object, nothing else, valid against this JSON "
                             "schema:\n" + json.dumps(schema, ensure_ascii=False), {"effort": effort})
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
    if not strict:  # tolerate a code fence or a sentence around the object
        start, end = text.find("{"), text.rfind("}")
        text = text[start:end + 1] if start >= 0 and end > start else text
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
        "layout": {"type": "string", "enum": ["wide", "long", "per_quiz"]},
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
        "'per_quiz' = a gradebook: one row per student and one column per QUIZ holding a single overall "
        "mark (e.g. columns 'Quiz 1', 'Interro 12/09', 'DS 2', each marked /20); there 'questions' lists "
        "the quiz columns, label = the quiz title, max_points = what the quiz is marked out of. "
        "In wide and per_quiz layouts, each entry's 'source' is its column header; in long layout it is a "
        "value of the question column. Never list the student, class or total/average columns as questions. "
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


# --------------------------------------------------------------------------
# Questions similaires: quiz extraction and parametric templates
# --------------------------------------------------------------------------

MARKUP_RULES = (
    "Text markup (the same everywhere): mathematics between $...$ (inline) or $$...$$ (displayed), "
    "written in LaTeX (\\frac, \\sqrt, \\mathbb{R}, \\int_a^b, \\lim, \\ln, \\left( \\right) ...); "
    "paragraphs separated by a blank line; list items on lines starting with '- '. No other LaTeX "
    "command outside $...$ (no \\begin, no \\textbf, no tables): describe tables and figures in words."
)

QUIZ_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "subtitle": {"type": "string"},
        "instructions": {"type": "string"},
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "number": {"type": "string"},
                    "title": {"type": "string"},
                    "points": _nullable({"type": "number"}),
                    "topic": _nullable({"type": "string"}),
                    "subtopic": _nullable({"type": "string"}),
                    "intro": {"type": "string"},
                    "parts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "text": {"type": "string"},
                                "points": _nullable({"type": "number"}),
                            },
                            "required": ["label", "text", "points"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["number", "title", "points", "topic", "subtopic", "intro", "parts"],
                "additionalProperties": False,
            },
        },
        "notes": {"type": "string"},
    },
    "required": ["title", "subtitle", "instructions", "questions", "notes"],
    "additionalProperties": False,
}


def extract_quiz(*, text: str | None = None, content: bytes | None = None, media_type: str | None = None,
                 known_topics: list[str] | None = None, subtopics: list[str] | None = None) -> dict:
    """Read a quiz statement (PDF or photo with vision, or LaTeX / plain text)
    into a structure of questions. No student data is involved."""
    system = (
        "You transcribe a French high-school mathematics test (lycée) into a structure, for its teacher. "
        "Copy the statement faithfully, in French, without solving anything and without adding or "
        "removing questions. One entry per numbered exercise or question ('Exercice 2', 'Question 3', "
        "'3.'). The class quiz sheet is a common instruction (e.g. 'Calculer les limites suivantes') "
        "followed by boxes or items a, b, c, d: there EACH lettered item is a separate question "
        "('number' = its letter, empty 'intro', one part with an empty label) and the common instruction "
        "goes in 'instructions'. Keep sub-questions inside one question only when they depend on a common "
        "statement (a function or a sequence defined in the intro, 'en déduire'...). 'number' is its number as written ('1', '2', 'A'...), 'title' its heading as written "
        "(e.g. 'Exercice 1') or an empty string. 'intro' is the common text before the sub-questions; "
        "'parts' are its sub-questions in order, 'label' as written ('a', '1.', 'b)') without the "
        "punctuation, or an empty string. A question without sub-questions has one part with an empty "
        "label and its whole text, and an empty intro. 'points' from the barème if written, else null. "
        "'topic' (lower case, French) chosen from the known topics when one fits, else a short usual "
        "name ('dérivation', 'suites', 'probabilités'...), else null. 'subtopic' = the number ('1.4.2') "
        "of the sub-topic of the class manual that the question practises, chosen from the given list "
        "(the most precise one that fits: a sub-section rather than its section; never a 'Pour "
        "s'entraîner' or 'Vers l'université' heading), else null. 'title' of the quiz and 'subtitle' "
        "(class, date, duration...) from the header; 'instructions' = general instructions (calculator "
        "allowed...). " + MARKUP_RULES + " Write 'notes' in French: anything unreadable or uncertain, "
        "and figures or tables that could not be transcribed."
    )
    content_blocks: list[dict] = []
    if content is not None:
        data = base64.standard_b64encode(content).decode("ascii")
        block_type = "document" if media_type == "application/pdf" else "image"
        content_blocks.append({"type": block_type, "source": {"type": "base64", "media_type": media_type,
                                                               "data": data}})
    if text:
        content_blocks.append({"type": "text", "text": "Énoncé :\n" + text[:60000]})
    content_blocks.append({"type": "text", "text": "Thèmes connus : " + json.dumps(known_topics or [],
                                                                                  ensure_ascii=False)})
    if subtopics:
        content_blocks.append({"type": "text", "text": "Sous-thèmes du manuel :\n" + "\n".join(subtopics)})
    return _call("quiz_extract", system, content_blocks, MAX_TOKENS_QUIZ, schema=QUIZ_SCHEMA, effort="medium")


def draft_quiz_from_manual(manual_blocks: list[dict], n_questions: int, wishes: str = "",
                           subtopics: list[str] | None = None) -> dict:
    """Write a new short quiz in the style of the given manual exercises (images).
    The quiz then goes through the usual steps (review, templates, SymPy)."""
    system = (
        "You write a short mathematics quiz for a French lycée class (Terminale), for its teacher. "
        "The attached images are exercises of the class manual (each after a caption naming its "
        "sub-topic and number), with the theorem of the sub-topic when there is one. Write exactly "
        f"{n_questions} question(s) that practise the same skills, in the same notation and wording "
        "style, with NEW numbers and functions of the same kind and difficulty: never copy a manual "
        "exercise or one of its items. Each question is short, like a class quiz item (one computation "
        "or one short chain of steps: solve, simplify, compute a limit, a derivative, a primitive, an "
        "integral, an ensemble de définition, a term of a sequence...), with a single exact answer that "
        "a computer algebra system can check; no proof, no graph reading, no multiple choice. Spread "
        "the questions over the sub-topics shown, in their order. 'number' = '1', '2'...; 'title' = "
        "''; 'points' = null unless the teacher asks for a barème; 'topic' = the chapter's topic from "
        "the known topics; 'subtopic' = the number ('1.4.2') of the sub-topic it practises; 'intro' = "
        "'' unless several parts share a definition; 'parts' as for a transcribed quiz. 'title' of the "
        "quiz: 'Quiz' followed by the sub-topic names in short; 'subtitle' = ''; 'instructions' = a "
        "common instruction if the questions share one (e.g. 'Résoudre dans R les équations "
        "suivantes.'), else ''. Write everything in French. " + MARKUP_RULES +
        " Write 'notes' in French: one line on what the quiz covers."
    )
    content = list(manual_blocks)
    if subtopics:
        content.append({"type": "text", "text": "Sous-thèmes du manuel :\n" + "\n".join(subtopics)})
    content.append({"type": "text", "text": f"Nombre de questions : {n_questions}."
                    + (f"\nSouhaits de l'enseignant : {wishes}" if wishes.strip() else "")})
    return _call("quiz_from_manual", system, content, MAX_TOKENS_QUIZ, schema=QUIZ_SCHEMA, effort="medium")


TASK_FIELDS = ["expr", "lhs", "rhs", "var", "at", "to", "side", "lower", "upper", "op", "form", "kind",
               "first", "first_index", "step", "index", "n", "p", "k", "event", "name",
               "x0", "y0", "dx", "dy", "cx", "cy", "angle", "radius"]

# No nullable (anyOf) field here: structured outputs accept at most 16
# union-typed parameters per request. Unused values are "" / [] / -1 and
# api/generator/pipeline.py normalises them.
TEMPLATE_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "number": {"type": "string"},
                    "templatable": {"type": "boolean"},
                    "reason": {"type": "string"},
                    "parameters": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "min": {"type": "string"},
                                "max": {"type": "string"},
                                "values": {"type": "array", "items": {"type": "string"}},
                                "exclude": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["name", "min", "max", "values", "exclude"],
                            "additionalProperties": False,
                        },
                    },
                    "definitions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"name": {"type": "string"}, "expr": {"type": "string"}},
                            "required": ["name", "expr"],
                            "additionalProperties": False,
                        },
                    },
                    "variables": {"type": "array", "items": {"type": "string", "enum": ["x", "t", "n", "k", "y", "z"]}},
                    "constraints": {"type": "array", "items": {"type": "string"}},
                    "clean": {
                        "type": "object",
                        "properties": {
                            "max_denominator": {"type": "integer"},
                            "max_abs": {"type": "number"},
                            "allow_symbolic": {"type": "boolean"},
                            "rounding": {"type": "integer"},
                        },
                        "required": ["max_denominator", "max_abs", "allow_symbolic", "rounding"],
                        "additionalProperties": False,
                    },
                    "original_values": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"name": {"type": "string"}, "value": {"type": "string"}},
                            "required": ["name", "value"],
                            "additionalProperties": False,
                        },
                    },
                    "intro": {"type": "string"},
                    "parts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "text": {"type": "string"},
                                "task": {
                                    "type": "object",
                                    "properties": {
                                        "type": {"type": "string", "enum": sorted(TASK_TYPES)},
                                        # Only the fields the task uses, as key/value pairs: a
                                        # fixed object with every field required made the
                                        # compiled grammar too large for the API.
                                        "args": {
                                            "type": "array",
                                            "items": {
                                                "type": "object",
                                                "properties": {
                                                    "key": {"type": "string", "enum": TASK_FIELDS},
                                                    "value": {"type": "string"},
                                                },
                                                "required": ["key", "value"],
                                                "additionalProperties": False,
                                            },
                                        },
                                        "equations": {"type": "array", "items": {"type": "string"}},
                                        "unknowns": {"type": "array", "items": {"type": "string"}},
                                    },
                                    "required": ["type", "args", "equations", "unknowns"],
                                    "additionalProperties": False,
                                },
                            },
                            "required": ["label", "text", "task"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["number", "templatable", "reason", "parameters", "definitions", "variables",
                             "constraints", "clean", "original_values", "intro", "parts"],
                "additionalProperties": False,
            },
        },
        "notes": {"type": "string"},
    },
    "required": ["questions", "notes"],
    "additionalProperties": False,
}

TEMPLATE_GUIDE = r"""
You turn each question of a French lycée mathematics test into a PARAMETRIC TEMPLATE, so that a
program can generate new versions of the same exercise (for a "rattrapage"). The program (SymPy)
draws the parameter values, computes every answer and worked solution itself and verifies them.
You NEVER compute or write answers, solutions, or results: only the template.

For each question:
- templatable: false when the question cannot be varied with numbers (proof, open question,
  graph or figure reading, geometry construction, vocabulary...). Then give a short French
  'reason' and leave the other lists empty (copy intro and parts texts with task type "none").
- parameters: the numbers that vary (at most 12 per question, about 3 per part: a number that does
  not need to vary for the question to be new can stay fixed). Integer range: "min" and "max" as integer strings (at most
  60 apart, e.g. "-9" and "9") with "values" empty. Or an explicit list "values" (strings: "3",
  "-1/2", "0.25" — write decimals with a point when the original writes a decimal) with min and
  max "". "exclude": values to skip (e.g. "0").
  Names: letters (a, b, c, m, p, q, r, s, u, alpha, n0...). Not allowed as names: e, E, pi, I, S,
  N, O, Q, oo, inf, function names, or a declared variable. n and k may be parameters (binomial
  law, sequences) when they are not declared as variables.
- variables: the free variables of the exercise (usually ["x"]; ["x","y"] for a 2x2 system).
- definitions: named expressions in terms of parameters and variables, e.g.
  {"name": "f", "expr": "a*x^2 + b*x + c"}. Usable in texts, tasks and later definitions.
- Expression syntax (STRICT): numbers, + - * / ^ (or **), parentheses, parameter, variable and
  definition names, functions sqrt exp ln log sin cos tan abs Mod gcd binomial factorial floor
  ceiling, constants pi e oo. Multiplication must be written: 2*a*x, not 2ax; exp(x) for e^x.
- constraints: what keeps every version of the SAME TYPE, SAME NUMBER OF STEPS and SAME
  DIFFICULTY as the original. Each is "lhs OP rhs" with exactly one of == != < <= > >=, or
  is_integer(expr), is_square(expr), is_positive(expr). Divisibility: "Mod(b, 2*a) == 0".
  Think about: a != 0 for a degree-2 term; a positive or perfect-square discriminant
  is_square(b^2 - 4*a*c) when the original has rational roots; distinct roots; integer extremum
  (Mod(b, 2*a) == 0); avoid degenerate values (0, 1, -1) when they would remove a step or make
  the question trivial; keep the same signs when the method depends on them. Prefer
  parametrising by the result (roots r, s with k*(x - r)*(x - s); vertex alpha, beta) when that
  guarantees clean answers.
- clean: what a "clean" answer is for this question: max_denominator (1 = integers only,
  e.g. 4 allows quarters), max_abs (largest absolute value allowed in answers), allow_symbolic
  (true if answers like sqrt(2), ln(3), e^2 are normal for this question), rounding (number of
  decimals asked for, e.g. 3 for "arrondir à 10^-3"; -1 when nothing is rounded).
- original_values: the parameter values that reproduce the ORIGINAL question exactly (every
  parameter). The program checks this: the template filled with these values must give back the
  original text.
- intro and parts[].text: the original text, in the same words, where every number or
  expression that varies is replaced by a placeholder {{expression}} (an expression in the same
  syntax, e.g. {{a}}, {{f}}, {{2*m}}). A placeholder inside $...$ is written in LaTeX by the
  program: "$f(x) = {{f}}$", "$u_{{{n}}}$", "$\int_0^{{{m}}} f(x)\,dx$". Keep everything else
  identical (wording, notation, the markup). Keep the same number of parts, in the same order,
  with the same labels.
- parts[].task: what the program must compute for this part. Use expressions in the template
  syntax (names, not LaTeX). Give only the fields the type uses, in 'args' as key/value pairs
  (e.g. [{"key": "expr", "value": "f"}, {"key": "var", "value": "x"}]); equations and unknowns
  are [] unless the type uses them. Types:
  * evaluate: expr, var (if expr has one) and at → value of expr at var = at; name = function
    name for display.
  * transform: expr, form ("expand" | "factor" | "simplify"), var.
  * derivative: expr, var, name (e.g. "f"); optional at (value of the derivative at a point).
  * tangent: expr, var, at, name → equation of the tangent line at x = at.
  * extremum: expr, var, name; optional lower/upper (interval, e.g. lower "0" for ]0;+oo[).
  * solve_equation: lhs, rhs, var; optional lower/upper.
  * solve_inequality: lhs, op ("<" "<=" ">" ">="), rhs, var; optional lower/upper.
  * limit: expr, var, to ("oo", "-oo" or an expression), side ("+" or "-" for one-sided
    limits at a point, else ""), name.
  * integral: expr, var; lower and upper for a definite integral, "" for a primitive.
  * sequence: kind ("arithmetic" | "geometric"), first (first term value), first_index
    (index of the first term, usually "0"), step (common difference or ratio), index,
    op ("term" = u_index | "sum" = sum from first_index to index).
  * binomial: n, p, k, event ("eq" | "le" | "lt" | "ge" | "gt" | "mean" | "variance").
  * system: equations (list of "lhs = rhs" strings), unknowns (list of variable names); LINEAR
    systems with one solution.
  * domain: expr, var, name → ensemble de définition (ln/log arguments > 0, square roots >= 0,
    denominators != 0, log base > 0 and != 1).
  * inverse: expr, var, name → expression of the reciproque f^-1(x).
  * primitive_condition: expr (the function f, or f' when the text gives f'), var, at, rhs →
    the primitive F with F(at) = rhs ("la courbe passe par le point (at ; rhs)").
  * area: expr, var, optional rhs (second curve; "" = the x axis), optional lower/upper → area
    between the two curves (on [lower ; upper], or of the bounded region between their
    intersection points when lower/upper are "").
  * circle: kind "center_radius" with expr (the equation is expr = 0, in x and y) → centre and
    radius, or "not a circle"; kind "equation" with cx, cy, radius and form ("reduced" |
    "developed") → an equation. Variables ["x", "y"].
  * isometry: kind ("translation" | "rotation" | "central_symmetry" | "axial_symmetry"), x0, y0
    (the point A) → coordinates of its image; translation: dx, dy (vector); rotation: cx, cy
    (centre, "0" for O), angle (e.g. "pi/2"); central_symmetry: cx, cy; axial_symmetry: expr
    (the line is expr = 0, in x and y). Variables ["x", "y"].
  * intersection: equations, unknowns → ALL real solutions of a non-linear system (two
    circles, a circle and a line, two curves). Variables ["x", "y"].
  * none: anything else (explain, justify, conclude, read a graph): the program generates no
    answer for this part and the teacher writes it. Use it when no type above computes exactly
    what is asked; do not force a type.
A part that reuses a result of a previous part (e.g. "en déduire") still gets its own task.
Notation of the class (French Terminale, manual "Maths 12 OPE"): ln = natural logarithm; log_b(x)
is written log(x, b) in expressions and \log_{b}(x) in the text; the decimal logarithm log(x) is
log(x, 10). A whole term that varies goes in ONE placeholder with its sign handled by the
program: write "$y = {{x + k}}$" rather than "$y = x + {{k}}$". Points are written
$A(x ; y)$, intervals ]a ; b[. Typical quiz questions of this class are short: simplify a
logarithm, ensemble de définition, solve an exp/ln equation or inequation, a limit, a
derivative, a tangent, extrema, a term or sum of a sequence, a primitive or an integral, an
area, a trigonometric equation on an interval, the image of a point by an isometry, the centre
and radius of a circle, the intersection of a circle and a line.
Write 'notes' in French: anything the teacher should check.
""" + MARKUP_RULES


MANUAL_GUIDE = """
The attached PDF pages are the chapter(s) of the class manual this quiz comes from. Use them as the
source: the new versions must look like the exercises of the quiz AND of the manual (same notation,
same wording style, same kinds of functions and numbers). When you choose the parameter ranges and
constraints, keep the values of the kind the manual uses for this type of exercise. Never copy a
manual exercise in place of a quiz question: each template stays the quiz question with numbers
that vary.
"""


MANUAL_EXERCISES_GUIDE = """
The attached images are exercises of the class manual, from the sub-topics this quiz practises
(each after a caption naming its chapter, sub-topic and number; a "rappel du cours" image is the
theorem or method of that sub-topic). Use them as the source: the new versions must look like the
exercises of the quiz AND of these manual exercises (same notation, same wording style, same kinds
of functions and numbers). When you choose the parameter ranges and constraints, keep the values of
the kind these exercises use. Never copy a manual exercise in place of a quiz question: each template
stays the quiz question with numbers that vary.
"""


def make_templates(quiz: dict, manual_blocks: list[dict] | None = None, by_exercise: bool = False) -> dict:
    """Ask Claude for one parametric template per question of the quiz (the
    structure the teacher reviewed), with the manual's chapter pages as the
    source. Answers are computed later by SymPy."""
    blocks = list(manual_blocks or [])
    system = TEMPLATE_GUIDE + ((MANUAL_EXERCISES_GUIDE if by_exercise else MANUAL_GUIDE) if blocks else "")
    return _call("templates", system,
                 blocks + [{"type": "text", "text": "Quiz (JSON) :\n" + json.dumps(quiz, ensure_ascii=False)[:60000]}],
                 MAX_TOKENS_TEMPLATES, schema=TEMPLATE_SCHEMA, effort="medium", timeout=TEMPLATE_TIMEOUT)
