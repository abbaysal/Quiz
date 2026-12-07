"""Column mapping: which column holds the student, the class, each question...

Three sources, tried in this order by the API:
1. a mapping remembered for the same file layout (no AI call),
2. Claude (only headers + masked sample rows are sent),
3. deterministic heuristics (always available, also without an API key).
The teacher can then correct any mapping by hand in the preview screen.

Mapping format (a plain dict, the same for all three sources):
    layout: "wide" | "long" | "per_quiz"
    student_id_column, student_name_columns, class_column, total_column, total_out_of
    questions: [{source, label, max_points, topic}]
        source = column header (wide) or value of the question column (long)
        per_quiz layout (a gradebook: one column per quiz, one overall mark per
        quiz): each entry is a whole quiz and also has date, kind and
        original_title; label is the quiz title, max_points what it is marked out of
    long_question_column, long_score_column, long_max_column   (long layout only)
    sheets: [{sheet, include, class_name}]
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date

from .parse import extension, is_absent_mark, is_number, to_number

ID_HEADER = re.compile(r"^(id|code|n°|no\.?|num(é|e)ro|matricule|identifiant|ine)(?!\w)", re.IGNORECASE)
NAME_HEADER = re.compile(r"(nom|pr[ée]nom|[ée]l[èe]ve|name|student|[ée]tudiant)", re.IGNORECASE)
CLASS_HEADER = re.compile(r"^(classe|class|groupe|division)\b", re.IGNORECASE)
TOTAL_HEADER = re.compile(r"(total|note finale|note globale|/\s*20|sur 20|moyenne)", re.IGNORECASE)
LONG_QUESTION_HEADER = re.compile(r"^(question|exercice|item|ex\.?|q)\b", re.IGNORECASE)
LONG_SCORE_HEADER = re.compile(r"^(note|score|points?|pts|r[ée]sultat)\b", re.IGNORECASE)
LONG_MAX_HEADER = re.compile(r"(max|bar[èe]me|sur)", re.IGNORECASE)
# Column headers that name a whole quiz (gradebook), not a question.
QUIZ_HEADER = re.compile(r"(quiz|interro|\bds\b|\bdm\b|devoir|contr[ôo]le|\btest|[ée]val|rattrapage|bac blanc)",
                         re.IGNORECASE)
MAX_IN_HEADER = re.compile(r"(?:/\s*|sur\s*|\()\s*(\d+(?:[.,]\d+)?)\s*(?:pts?|points?)?\s*\)?\s*$", re.IGNORECASE)
CLASS_VALUE = re.compile(r"^\s*(1[0-2]\s?[A-Za-z]\d?|T(?:le|erm(?:inale)?)?\s?[A-Za-z0-9]{1,2})\s*$")
CODE_VALUE = re.compile(r"^[A-Za-z]{0,4}[-_ ]?\d{1,6}$|^\d{1,2}[A-Za-z]-\d{1,3}$")

MONTHS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
          "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}

TOPIC_WORDS = {
    "dériv": "dérivation", "deriv": "dérivation", "limite": "limites", "intégr": "intégrales",
    "integr": "intégrales", "primitive": "intégrales", "suite": "suites", "récurrence": "suites",
    "proba": "probabilités", "binomial": "probabilités", "log": "logarithme", "ln": "logarithme",
    "exp": "exponentielle", "convex": "convexité", "géom": "géométrie dans l'espace",
    "espace": "géométrie dans l'espace", "vecteur": "géométrie dans l'espace", "complexe": "nombres complexes",
    "continu": "continuité", "trigo": "trigonométrie", "dénombr": "dénombrement", "équation diff": "équations différentielles",
}


# --------------------------------------------------------------------------
# Helpers on table columns
# --------------------------------------------------------------------------

def column_values(table: dict, name: str) -> list[str]:
    idx = table["header"].index(name)
    return [row[idx] if idx < len(row) else "" for row in table["rows"]]


def column_profile(table: dict, name: str) -> dict:
    """Share of numeric cells and of distinct values in a column."""
    values = [v for v in column_values(table, name) if v != "" and not is_absent_mark(v)]
    if not values:
        return {"numeric": 0.0, "distinct": 0.0, "n": 0}
    numeric = sum(is_number(v) for v in values) / len(values)
    return {"numeric": numeric, "distinct": len(set(values)) / len(values), "n": len(values)}


def guess_topic(text: str, known_topics: list[str] | None = None) -> str | None:
    low = text.lower()
    for topic in known_topics or []:
        if topic.lower() in low:
            return topic
    for word, topic in TOPIC_WORDS.items():
        if re.search(r"\b" + re.escape(word), low):
            return topic
    return None


def max_from_header(header: str) -> float | None:
    m = MAX_IN_HEADER.search(header)
    return float(m.group(1).replace(",", ".")) if m else None


def clean_label(header: str) -> str:
    """'Q1 (/4)' -> 'Q1'."""
    label = MAX_IN_HEADER.sub("", header).strip(" -–:(")
    return label or header


# --------------------------------------------------------------------------
# Deterministic guess
# --------------------------------------------------------------------------

def guess_mapping(tables: list[dict], filename: str, known_topics: list[str] | None = None,
                  known_classes: list[str] | None = None) -> dict:
    """Best guess from header words and column contents (no AI)."""
    first = tables[0]
    header = first["header"]
    profiles = {h: column_profile(first, h) for h in header}
    used: set[str] = set()

    def pick(pattern, numeric_max=1.0, numeric_min=0.0):
        for h in header:
            if h not in used and pattern.search(h) and numeric_min <= profiles[h]["numeric"] <= numeric_max:
                used.add(h)
                return h
        return None

    class_col = pick(CLASS_HEADER, numeric_max=0.5)
    id_col = pick(ID_HEADER)
    name_cols = []
    while (h := pick(NAME_HEADER, numeric_max=0.2)) is not None:
        name_cols.append(h)

    # Long layout: a question column with repeated values and a score column.
    q_col = next((h for h in header if h not in used and LONG_QUESTION_HEADER.search(h)
                  and profiles[h]["distinct"] < 0.5 and profiles[h]["n"] >= 4), None)
    s_col = next((h for h in header if h not in used and h != q_col and LONG_SCORE_HEADER.search(h)
                  and profiles[h]["numeric"] > 0.8), None)
    # Numeric columns (>= 60% numbers: "abs" or a typo must not hide a column).
    numeric_cols = [h for h in header if h not in used and profiles[h]["numeric"] >= 0.6]

    mapping: dict = {
        "layout": "wide", "student_id_column": id_col, "student_name_columns": name_cols,
        "class_column": class_col, "total_column": None, "total_out_of": None, "questions": [],
        "long_question_column": None, "long_score_column": None, "long_max_column": None,
        "sheets": [], "notes": "Correspondance devinée automatiquement (sans IA).",
    }

    if q_col and s_col and len(numeric_cols) <= 3:
        used.update([q_col, s_col])
        mapping.update(layout="long", long_question_column=q_col, long_score_column=s_col)
        max_col = next((h for h in header if h not in used and LONG_MAX_HEADER.search(h)
                        and profiles[h]["numeric"] > 0.8), None)
        mapping["long_max_column"] = max_col
        seen = []
        for t in tables:
            if q_col in t["header"]:
                for v in column_values(t, q_col):
                    if v and v not in seen:
                        seen.append(v)
        mapping["questions"] = [{"source": v, "label": v, "max_points": None,
                                 "topic": guess_topic(v, known_topics)} for v in seen]
    elif looks_like_gradebook(numeric_cols, id_col):
        total_col = next((h for h in reversed(header) if h in numeric_cols and TOTAL_HEADER.search(undated(h))
                          and not QUIZ_HEADER.search(h)), None)
        mapping.update(layout="per_quiz",
                       notes="Une colonne par quiz (une seule note par quiz) : correspondance devinée sans IA.")
        mapping["questions"] = [quiz_column(h, first.get("bareme"), known_topics)
                                for h in numeric_cols if h not in (total_col, id_col)]
    else:
        total_col = next((h for h in reversed(header) if h in numeric_cols and TOTAL_HEADER.search(h)), None)
        mapping["total_column"] = total_col
        if total_col:
            mapping["total_out_of"] = max_from_header(total_col) or (20.0 if "20" in total_col else None)
        for h in numeric_cols:
            if h == total_col or h == id_col:
                continue
            bareme = (first.get("bareme") or {}).get(h)
            mapping["questions"].append({
                "source": h, "label": clean_label(h),
                "max_points": to_number(bareme) if bareme else max_from_header(h),
                "topic": guess_topic(h, known_topics),
            })

    for t in tables:
        # Class of the sheet: from its name, else (if there is no Classe column)
        # from its title lines, else from the file name.
        found = class_from_text(t["sheet"], known_classes)
        if not found and not class_col:
            found = class_from_text(" ".join(t.get("preamble", [])), known_classes) \
                or class_from_text(filename, known_classes)
        mapping["sheets"].append({"sheet": t["sheet"], "include": True, "class_name": found})
    return mapping


def undated(header: str) -> str:
    """Header without its dates: in "Quiz 1 12/09/2026", "/2026" is not "out of 2026"."""
    return re.sub(r"\s{2,}", " ", DATE_IN_TITLE.sub(" ", header)).strip()


def looks_like_gradebook(numeric_cols: list[str], id_col: str | None) -> bool:
    """A gradebook has one column per quiz: most numeric headers name a quiz
    ("Quiz 3", "Interro 12/09", "DS 2") or carry a date."""
    cols = [h for h in numeric_cols if h != id_col and (QUIZ_HEADER.search(h) or not TOTAL_HEADER.search(undated(h)))]
    quizlike = [h for h in cols if QUIZ_HEADER.search(h) or find_date(h)]
    return len(quizlike) >= 2 and len(quizlike) >= 0.6 * len(cols)


def quiz_column(header: str, bareme: dict | None = None, known_topics: list[str] | None = None) -> dict:
    """One quiz of a gradebook, guessed from its column header:
    'Quiz 3 – Dérivation 12/09/2026 (/20)' -> title, date, out of, topic, kind."""
    raw = (bareme or {}).get(header)
    plain = undated(header)
    out_of = to_number(raw) if raw else max_from_header(plain)
    label = clean_title(clean_label(plain)) or header
    rattrapage = bool(re.search(r"rattrapage|\bratt\b", header, re.IGNORECASE))
    return {"source": header, "label": label, "max_points": out_of, "topic": guess_topic(header, known_topics),
            "date": find_date(header), "kind": "rattrapage" if rattrapage else "original", "original_title": None}


RATTRAPAGE_WORD = re.compile(r"\b(?:rattrapage|ratt)\b\.?|\b(?:de|du)\b", re.IGNORECASE)


def link_rattrapages(quizzes: list[dict]) -> None:
    """'Rattrapage Quiz 1' retakes 'Quiz 1' when both columns are in the file."""
    def core(label):
        return re.sub(r"[\s–—:-]+", " ", RATTRAPAGE_WORD.sub(" ", label)).strip().lower()
    originals = {core(q["label"]): q["label"] for q in quizzes if q.get("kind") != "rattrapage"}
    for q in quizzes:
        if q.get("kind") == "rattrapage" and not q.get("original_title"):
            q["original_title"] = originals.get(core(q["label"]))


def class_from_text(text: str, known_classes: list[str] | None = None) -> str | None:
    """'Notes 12B.xlsx' -> '12B'; a sheet named 'TB' -> 'TB'."""
    if not text:
        return None
    for c in known_classes or []:
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(c) + r"(?![A-Za-z0-9])", text, re.IGNORECASE):
            return c
    if CLASS_VALUE.match(text):
        return text.strip().upper().replace(" ", "")
    m = re.search(r"(?<![A-Za-z0-9])(1[0-2]\s?[A-Z])(?![A-Za-z0-9])", text)
    return m.group(1).replace(" ", "") if m else None


# --------------------------------------------------------------------------
# Quiz settings inferred from the file name and preamble
# --------------------------------------------------------------------------

def find_date(text: str) -> str | None:
    """Find a date written as 14/11/2026, 2026-11-14 or 14 novembre 2026."""
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})", text)
        if m:
            d, mo, y = map(int, m.groups())
            y = y + 2000 if y < 100 else y
        else:
            m = re.search(r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(\d{4})", text, re.IGNORECASE)
            if not m:
                return None
            d, mo, y = int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3))
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


DATE_IN_TITLE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}|\d{1,2}(?:er)?\s+(?:" + "|".join(MONTHS) + r")\s+\d{4}",
    re.IGNORECASE)
CLASS_IN_TITLE = re.compile(r"\(?\b(?:1[0-2]\s?[A-Z]\d?|T(?:le|erm(?:inale)?)\s?[A-Z0-9]{1,2})\b\)?")


def clean_title(title: str) -> str:
    """Remove the date and the class from a title line, because the SAME quiz
    title must be used by every class ("Quiz 4 – Convexité – 12B – 09/10/2026"
    -> "Quiz 4 – Convexité")."""
    t = DATE_IN_TITLE.sub(" ", title)
    t = CLASS_IN_TITLE.sub(" ", t)
    t = re.sub(r"\s*[–—-]\s*(?:[–—-]\s*)*$", "", re.sub(r"(\s*[–—-]\s*){2,}", " – ", t).strip())
    t = re.sub(r"\s{2,}", " ", t).strip(" –—-;,")
    return t or title.strip()


def infer_settings(tables: list[dict], filename: str) -> dict:
    """Quiz title, date and kind guessed from the file name and preamble lines."""
    text = " ".join([filename] + [t["sheet"] for t in tables] + [line for t in tables for line in t.get("preamble", [])])
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", filename).replace("_", " ").strip()
    title = next((line for t in tables for line in t.get("preamble", [])
                  if re.search(r"quiz|interro|devoir|contr[ôo]le|test|rattrapage", line, re.IGNORECASE)), stem)
    return {
        "quiz_title": clean_title(title)[:120],
        "quiz_date": find_date(text),
        "quiz_kind": "rattrapage" if re.search(r"rattrapage|retake|\bratt\b", text, re.IGNORECASE) else "original",
        "original_title": None,
    }


# --------------------------------------------------------------------------
# What is sent to the AI (privacy) and the layout signature
# --------------------------------------------------------------------------

NAME_SEQUENCE = re.compile(r"\b[A-ZÀ-Ý][a-zà-ÿ'’-]+(?:\s+[A-ZÀ-Ý][A-Za-zÀ-ÿ'’-]+)+\b")


def mask_rows(table: dict, n: int = 5) -> list[list[str]]:
    """First n data rows with every possible name replaced by a placeholder.

    A text cell is kept only if it is a number, a short code (E017, 12A-03)
    or a class-like value (12A); any other text becomes [TEXTE k]. The same
    text gets the same placeholder, so the AI can still see repetitions.
    """
    placeholders: dict[str, str] = {}
    out = []
    for row in table["rows"][:n]:
        masked = []
        for cell in row:
            if cell == "" or is_number(cell) or CODE_VALUE.match(cell) or CLASS_VALUE.match(cell) \
                    or cell.lower() in ("abs", "absent", "abs.", "-", "?"):
                masked.append(cell)
            else:
                placeholders.setdefault(cell, f"[TEXTE {len(placeholders) + 1}]")
                masked.append(placeholders[cell])
        out.append(masked)
    return out


def mask_text(line: str) -> str:
    """Hide sequences of capitalised words (likely names) in preamble lines."""
    return NAME_SEQUENCE.sub("[NOM]", line)


def ai_description(tables: list[dict], filename: str, known_topics: list[str],
                   known_classes: list[str]) -> dict:
    """The ONLY information about a file that is sent to Claude for mapping."""
    return {
        "filename": filename,
        "known_topics": known_topics,
        "known_classes": known_classes,
        "sheets": [{
            "sheet": t["sheet"],
            "header": t["header"],
            "header_rows": t["header_rows"],
            "preamble": [mask_text(line) for line in t.get("preamble", [])],
            "bareme": t.get("bareme"),
            "n_rows": len(t["rows"]),
            "sample_rows": mask_rows(t),
        } for t in tables],
    }


def layout_signature(tables: list[dict], filename: str) -> str:
    """Fingerprint of a file layout: file type + sheet names + headers.

    Two uploads with the same signature can reuse the same mapping.
    """
    parts = {"type": extension(filename),
             "sheets": [[t["sheet"].strip().lower(), [h.strip().lower() for h in t["header"]]] for t in tables]}
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:32]


def sanitize_mapping(mapping: dict, tables: list[dict]) -> tuple[dict, list[str]]:
    """Keep only references to columns/sheets that exist (never trust the AI blindly)."""
    notes = []
    headers = set(h for t in tables for h in t["header"])
    clean = dict(mapping)
    for key in ("student_id_column", "class_column", "total_column",
                "long_question_column", "long_score_column", "long_max_column"):
        if clean.get(key) and clean[key] not in headers:
            notes.append(f"Colonne « {clean[key]} » introuvable : ignorée.")
            clean[key] = None
    clean["student_name_columns"] = [c for c in clean.get("student_name_columns") or [] if c in headers]
    if clean.get("layout") not in ("wide", "long", "per_quiz"):
        clean["layout"] = "wide"
    per_quiz = clean["layout"] == "per_quiz"
    questions = []
    for q in clean.get("questions") or []:
        if clean["layout"] != "long" and q.get("source") not in headers:
            notes.append(f"{'Quiz' if per_quiz else 'Question'} « {q.get('source')} » introuvable : ignoré(e).")
            continue
        item = {"source": q["source"], "label": q.get("label") or q["source"],
                "max_points": q.get("max_points"), "topic": q.get("topic")}
        if per_quiz:
            guess = quiz_column(q["source"])
            item["date"] = q.get("date") or guess["date"]
            item["kind"] = q.get("kind") if q.get("kind") in ("original", "rattrapage") else guess["kind"]
            item["original_title"] = q.get("original_title") or None
        questions.append(item)
    if per_quiz:
        link_rattrapages(questions)
    clean["questions"] = questions
    sheet_names = {t["sheet"] for t in tables}
    known = {s["sheet"]: s for s in clean.get("sheets") or [] if s.get("sheet") in sheet_names}
    clean["sheets"] = [known.get(t["sheet"], {"sheet": t["sheet"], "include": True, "class_name": None})
                       for t in tables]
    return clean, notes


def mapping_to_remember(mapping: dict) -> dict:
    """The part of a mapping that depends on the file layout only.

    Quiz title/date/kind change every week, and so do the topics and often
    the points of each question: those are not remembered.
    """
    kept = {k: v for k, v in mapping.items() if k not in ("quiz_title", "quiz_date", "quiz_kind", "notes")}
    if mapping.get("layout") == "per_quiz":
        # Same headers = the same quizzes: their dates, kinds and links are kept too.
        keys = ("source", "label", "date", "kind", "original_title")
    else:
        keys = ("source", "label")
    kept["questions"] = [{k: q.get(k) for k in keys} for q in mapping.get("questions", [])]
    return kept


def apply_remembered(remembered: dict, guess: dict) -> dict:
    """Reuse a remembered layout; points and topics come from this file's own guess."""
    by_source = {q["source"]: q for q in guess.get("questions", [])}
    mapping = dict(remembered)
    mapping["questions"] = [{**q,  # per_quiz: date, kind and original_title are remembered
                             "max_points": by_source.get(q["source"], {}).get("max_points"),
                             "topic": by_source.get(q["source"], {}).get("topic")}
                            for q in remembered.get("questions", [])]
    if remembered.get("layout") == "long":  # new question values may appear in a long file
        known = {q["source"] for q in mapping["questions"]}
        mapping["questions"] += [q for q in guess.get("questions", []) if q["source"] not in known]
    mapping["notes"] = "Correspondance mémorisée pour ce format de fichier (aucun appel à l'IA)."
    return mapping
