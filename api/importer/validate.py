"""Apply a mapping to the parsed tables and check everything, deterministically.

Nothing coming from the AI is trusted: whatever the mapping says, every
score, maximum, total, student, class and date is checked here.

Output: blocks (one per class, ready for db.save_import), the list of
problems ("issues") and a preview tree for the teacher.
Issue levels: "error" blocks the import, "warning" must be read, "info".
"""

from __future__ import annotations

import math
import re
from datetime import date

from ..db import normalize_name
from .parse import to_number

ABSENT_WORDS = {"abs", "abs.", "absent", "absente", "a", "-", "–", "x"}
TOTAL_TOLERANCE = 0.05   # exact match (floating point)
ROUNDING_TOLERANCE = 0.5  # teachers often round totals to the half point


def _issue(issues, level, message, sheet=None, row=None, column=None, student=None):
    issues.append({"level": level, "message": message, "sheet": sheet, "row": row,
                   "column": column, "student": student})


def parse_date(value) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return None


def _cell(table, row, column):
    if column is None or column not in table["header"]:
        return ""
    idx = table["header"].index(column)
    return row[idx] if idx < len(row) else ""


def _parse_score(text: str):
    """Returns (value, kind): kind is "ok", "empty", "absent" or "invalid"."""
    t = str(text).strip()
    if t == "":
        return None, "empty"
    if t.lower() in ABSENT_WORDS:
        return None, "absent"
    try:
        return to_number(t), "ok"
    except ValueError:
        return None, "invalid"


def _student_key(code, name):
    return ("code", str(code).strip().lower()) if code else ("name", normalize_name(name))


def collect_students(tables: list[dict], mapping: dict, issues: list) -> list[dict]:
    """Read every included sheet into student records (one per student and class)."""
    questions = mapping.get("questions") or []
    sheet_cfg = {s["sheet"]: s for s in mapping.get("sheets") or []}
    records: dict[tuple, dict] = {}
    order = []

    for table in tables:
        cfg = sheet_cfg.get(table["sheet"], {"include": True, "class_name": None})
        if not cfg.get("include", True):
            continue
        sheet = table["sheet"]
        for row, row_number in zip(table["rows"], table["row_numbers"]):
            code = _cell(table, row, mapping.get("student_id_column")).strip() or None
            name = " ".join(_cell(table, row, c).strip() for c in mapping.get("student_name_columns") or []).strip() or None
            class_name = (_cell(table, row, mapping.get("class_column")).strip() if mapping.get("class_column") else "") \
                or cfg.get("class_name") or None
            if not code and not name:
                if any(_cell(table, row, q["source"]) for q in questions) or mapping.get("layout") == "long":
                    _issue(issues, "error", "Ligne sans identifiant d'élève (ni code ni nom).", sheet, row_number)
                continue
            if not class_name:
                _issue(issues, "error", "Classe inconnue : indiquez la classe de cette feuille ou une colonne Classe.",
                       sheet, row_number, student=code or name)
                continue
            key = (class_name,) + _student_key(code, name)

            if mapping.get("layout") == "long":
                rec = records.get(key)
                if rec is None:
                    rec = {"class_name": class_name, "code": code, "name": name, "cells": {}, "maxes": {},
                           "total_text": "", "sheet": sheet, "row": row_number, "rows": [], "duplicate": False}
                    records[key] = rec
                    order.append(key)
                q_value = _cell(table, row, mapping.get("long_question_column")).strip()
                if q_value in rec["cells"]:
                    _issue(issues, "error", f"Question « {q_value} » notée deux fois pour cet élève.",
                           sheet, row_number, q_value, code or name)
                rec["cells"][q_value] = _cell(table, row, mapping.get("long_score_column"))
                if mapping.get("long_max_column"):
                    rec["maxes"][q_value] = _cell(table, row, mapping["long_max_column"])
                rec["rows"].append(row_number)
            else:
                if key in records:
                    records[key]["duplicate"] = True
                    _issue(issues, "error", "Élève en double dans la même classe.", sheet, row_number,
                           student=code or name)
                    continue
                records[key] = {
                    "class_name": class_name, "code": code, "name": name, "sheet": sheet, "row": row_number,
                    "cells": {q["source"]: _cell(table, row, q["source"]) for q in questions},
                    "maxes": {}, "total_text": _cell(table, row, mapping.get("total_column")),
                    "rows": [row_number], "duplicate": False,
                }
                order.append(key)
    return [records[k] for k in order]


def resolve_max_points(mapping: dict, tables: list[dict], students: list[dict], issues: list) -> list[float | None]:
    """Maximum points of each question: mapping, else barème/long max column, else guessed."""
    maxes = []
    bareme = {}
    for t in tables:
        bareme.update(t.get("bareme") or {})
    for q in mapping.get("questions") or []:
        m = q.get("max_points")
        source = "mapping"
        if m in (None, ""):
            m, source = None, None
            if q["source"] in bareme:
                m, source = to_number(bareme[q["source"]]), "barème"
            else:
                declared = [st["maxes"].get(q["source"]) for st in students if st["maxes"].get(q["source"])]
                try:
                    values = {to_number(v) for v in declared}
                except ValueError:
                    values = set()
                if len(values) == 1:
                    m, source = values.pop(), "colonne max"
        if m is None:
            observed = []
            for st in students:
                v, kind = _parse_score(st["cells"].get(q["source"], ""))
                if kind == "ok":
                    observed.append(v)
            if observed:
                m = float(math.ceil(max(observed)))
                _issue(issues, "warning", f"Barème de « {q['label']} » inconnu : {m:g} pt retenu "
                       "(note maximale observée). À confirmer.", column=q["label"])
            else:
                _issue(issues, "error", f"Barème de « {q['label']} » inconnu et aucune note.", column=q["label"])
        elif m <= 0:
            _issue(issues, "error", f"Barème de « {q['label']} » invalide ({m:g}).", column=q["label"])
            m = None
        maxes.append(float(m) if m is not None else None)
    return maxes


def check_total(st: dict, scores: list[float | None], maxes: list[float | None], mapping: dict, issues: list):
    """Compare the total written in the file with the sum of the question scores."""
    value, kind = _parse_score(st["total_text"])
    if kind != "ok":
        if kind == "invalid":
            _issue(issues, "error", f"Total illisible : « {st['total_text']} ».", st["sheet"], st["row"],
                   "Total", st["code"] or st["name"])
        return None
    points = sum(s for s in scores if s is not None)
    max_sum = sum(m for m in maxes if m)
    out_of = mapping.get("total_out_of")
    candidates = [("points", points)]
    if max_sum:
        candidates.append((f"/{out_of:g}" if out_of else "/20", points / max_sum * (out_of or 20)))
    best = min(candidates, key=lambda c: abs(c[1] - value))
    gap = abs(best[1] - value)
    if gap > ROUNDING_TOLERANCE:
        _issue(issues, "error", f"Total écrit {value:g} ≠ somme des questions {best[1]:.2f}.",
               st["sheet"], st["row"], "Total", st["code"] or st["name"])
    elif gap > TOTAL_TOLERANCE:
        _issue(issues, "warning", f"Total écrit {value:g} ≈ somme {best[1]:.2f} (arrondi ?).",
               st["sheet"], st["row"], "Total", st["code"] or st["name"])
    return value


def suggest_original(settings: dict, quizzes_meta: list[dict]) -> str | None:
    """For a rattrapage: the original quiz it most probably retakes.

    Prefer an earlier original quiz whose title shares a word with the
    rattrapage title (e.g. "Dérivation"), otherwise the most recent one.
    """
    when = parse_date(settings.get("quiz_date")) or "9999-12-31"
    originals = [q for q in quizzes_meta if q["kind"] == "original" and q["quiz_date"] <= when]
    if not originals:
        return None
    words = {w for w in re.findall(r"\w{4,}", (settings.get("quiz_title") or "").lower())
             if w not in ("quiz", "rattrapage", "test")}
    matching = [q for q in originals if words & set(re.findall(r"\w{4,}", q["title"].lower()))]
    best = max(matching or originals, key=lambda q: q["quiz_date"])
    return best["title"]


def validate(tables: list[dict], mapping: dict, settings: dict,
             known_classes: list[str], quizzes_meta: list[dict]) -> dict:
    """Run every check and build the preview and the blocks to save."""
    if mapping.get("layout") == "per_quiz":
        return validate_per_quiz(tables, mapping, known_classes, quizzes_meta)
    issues: list[dict] = []
    questions = mapping.get("questions") or []
    if not questions:
        _issue(issues, "error", "Aucune colonne de question n'est sélectionnée.")
    if mapping.get("layout") == "long" and not (mapping.get("long_question_column") and mapping.get("long_score_column")):
        _issue(issues, "error", "Format long : choisissez la colonne Question et la colonne Note.")
    if not mapping.get("student_id_column") and not mapping.get("student_name_columns"):
        _issue(issues, "error", "Choisissez la colonne qui identifie l'élève (code ou nom).")

    # ---- quiz settings ---------------------------------------------------
    quiz_date = parse_date(settings.get("quiz_date"))
    if not quiz_date:
        _issue(issues, "error", "Date du quiz manquante ou invalide (format AAAA-MM-JJ).")
    title = (settings.get("quiz_title") or "").strip()
    if not title:
        _issue(issues, "error", "Titre du quiz manquant.")
    kind = settings.get("quiz_kind") if settings.get("quiz_kind") in ("original", "rattrapage") else "original"
    suggestion = suggest_original(settings, quizzes_meta) if kind == "rattrapage" else None
    original_title = settings.get("original_title") or None
    planned_linked = any(q["title"] == title and q.get("has_scores") is False and q.get("original_quiz_id")
                         for q in quizzes_meta)
    if kind == "rattrapage" and not original_title and not planned_linked:
        _issue(issues, "warning", "Rattrapage non relié à un quiz original"
               + (f" (suggestion : « {suggestion} »)." if suggestion else "."))

    students = collect_students(tables, mapping, issues)
    maxes = resolve_max_points(mapping, tables, students, issues)

    # ---- per student checks ------------------------------------------------
    by_class: dict[str, list] = {}
    for st in students:
        scores, cell_issues = [], []
        statuses = []
        for q, m in zip(questions, maxes):
            value, status = _parse_score(st["cells"].get(q["source"], ""))
            statuses.append(status)
            where = dict(sheet=st["sheet"], row=st["row"], column=q["label"], student=st["code"] or st["name"])
            if status == "invalid":
                _issue(issues, "error", f"« {st['cells'][q['source']]} » n'est pas une note.", **where)
            elif status == "ok" and value < 0:
                _issue(issues, "error", f"Note négative ({value:g}).", **where)
            elif status == "ok" and m is not None and value > m + 1e-9:
                _issue(issues, "error", f"Note {value:g} supérieure au barème ({m:g}).", **where)
            scores.append(value)
        present = [s for s in statuses if s == "ok"]
        if not present:
            st["absent"] = True
            st["scores"] = [None] * len(questions)
            continue
        st["absent"] = False
        for i, status in enumerate(statuses):
            if status in ("empty", "absent"):
                scores[i] = 0.0
                _issue(issues, "warning", "Case vide : comptée 0.", st["sheet"], st["row"],
                       questions[i]["label"], st["code"] or st["name"])
        st["scores"] = scores
        st["total_reported"] = check_total(st, scores, maxes, mapping, issues) if mapping.get("total_column") else None
        by_class.setdefault(st["class_name"], []).append(st)

    # ---- classes, existing quizzes, rattrapage links ---------------------
    blocks = []
    for class_name, sts in by_class.items():
        if class_name not in known_classes:
            _issue(issues, "warning", f"Nouvelle classe « {class_name} » : elle sera créée.")
        original_id = None
        if kind == "rattrapage" and original_title:
            match = [q for q in quizzes_meta if q["class_name"] == class_name and q["title"] == original_title
                     and q["kind"] == "original"]
            if match:
                original_id = match[0]["id"]
            else:
                _issue(issues, "warning", f"Pas de quiz « {original_title} » en {class_name} : rattrapage non relié.")
        planned = [q for q in quizzes_meta if q["class_name"] == class_name and q["title"] == title
                   and q.get("has_scores") is False]
        if planned:
            _issue(issues, "info", f"« {title} » était prévu en {class_name} (page Questions similaires) : "
                   "les notes seront ajoutées à ce quiz"
                   + (", déjà relié à son quiz original." if planned[0].get("original_quiz_id") else "."))
        elif any(q["class_name"] == class_name and q["title"] == title and q["quiz_date"] == quiz_date
                 for q in quizzes_meta):
            _issue(issues, "warning", f"Un quiz « {title} » du {quiz_date} existe déjà en {class_name} "
                   "(import en double ?).")
        blocks.append({
            "class_name": class_name,
            "quiz": {"title": title, "date": quiz_date, "kind": kind,
                     "original_quiz_id": original_id, "original_title": original_title},
            "questions": [{"label": q["label"], "max_points": m, "topic": q.get("topic")}
                          for q, m in zip(questions, maxes)],
            "students": [{"code": s["code"], "name": s["name"], "scores": s["scores"],
                          "total": sum(x for x in s["scores"] if x is not None),
                          "total_reported": s.get("total_reported"),
                          "sheet": s["sheet"], "row": s["row"]} for s in sts],
        })

    n_absent = sum(1 for s in students if s.get("absent"))
    if n_absent:
        _issue(issues, "info", f"{n_absent} élève(s) sans aucune note : considéré(s) absent(s), non importé(s).")
    errors = sum(1 for i in issues if i["level"] == "error")
    return {
        "blocks": blocks,
        "issues": issues,
        "max_points": maxes,
        "can_commit": errors == 0 and bool(blocks),
        "summary": {"classes": len(blocks), "students": sum(len(b["students"]) for b in blocks),
                    "questions": len(questions), "errors": errors,
                    "warnings": sum(1 for i in issues if i["level"] == "warning"), "absent": n_absent},
        "suggested_original_title": suggestion,
    }


# --------------------------------------------------------------------------
# Gradebook: one column per quiz, one overall mark per quiz
# --------------------------------------------------------------------------

DEFAULT_OUT_OF = 20.0
OVERALL_LABEL = "Note globale"


def _quiz_out_of(q: dict, tables: list[dict], students: list[dict], issues: list,
                 assumed: list[str]) -> float | None:
    """What a gradebook quiz is marked out of: mapping, else barème row, else
    20 if every mark fits (French marks are /20), else the highest mark."""
    m = q.get("max_points")
    if m in (None, ""):
        bareme = {}
        for t in tables:
            bareme.update(t.get("bareme") or {})
        m = to_number(bareme[q["source"]]) if bareme.get(q["source"]) else None
    if m is None:
        observed = [v for v, kind in (_parse_score(st["cells"].get(q["source"], "")) for st in students)
                    if kind == "ok"]
        if not observed:
            return None
        top = max(observed)
        m = DEFAULT_OUT_OF if top <= DEFAULT_OUT_OF else float(math.ceil(top))
        if m == DEFAULT_OUT_OF:
            assumed.append(q["label"])  # one message for all of them (validate_per_quiz)
        else:
            _issue(issues, "warning", f"« {q['label']} » : note sur {m:g} supposée (note maximale observée). "
                   "À confirmer.", column=q["label"])
    elif m <= 0:
        _issue(issues, "error", f"« {q['label']} » : barème invalide ({m:g}).", column=q["label"])
        return None
    return float(m)


def validate_per_quiz(tables: list[dict], mapping: dict, known_classes: list[str],
                      quizzes_meta: list[dict]) -> dict:
    """Validate a gradebook. Each selected column is a whole quiz, stored as a
    quiz with a single question ("Note globale"). An empty cell means the
    student did not take that quiz (no score stored, not 0). A quiz already
    imported for a class (same title, with marks) is skipped, so the same
    gradebook can be imported again each time a column is added."""
    issues: list[dict] = []
    quizzes = mapping.get("questions") or []
    if not quizzes:
        _issue(issues, "error", "Aucune colonne de quiz n'est sélectionnée.")
    if not mapping.get("student_id_column") and not mapping.get("student_name_columns"):
        _issue(issues, "error", "Choisissez la colonne qui identifie l'élève (code ou nom).")
    titles = [(q.get("label") or "").strip() for q in quizzes]
    for t in sorted({t for t in titles if titles.count(t) > 1}):
        _issue(issues, "error", f"Deux colonnes portent le même titre de quiz « {t} » : renommez-en une.")
    if any(not t for t in titles):
        _issue(issues, "error", "Un quiz n'a pas de titre.")

    students = collect_students(tables, mapping, issues)
    labels = {q["source"]: (q.get("label") or q["source"]).strip() for q in quizzes}
    present: dict[str, set] = {}  # class -> student keys with at least one mark
    blocks, maxes, assumed = [], [], []
    n_skipped = 0
    for q in quizzes:
        title = labels[q["source"]]
        out_of = _quiz_out_of({**q, "label": title}, tables, students, issues, assumed)
        maxes.append(out_of)
        quiz_date = parse_date(q.get("date"))
        kind = q.get("kind") if q.get("kind") in ("original", "rattrapage") else "original"
        original_title = (q.get("original_title") or None) if kind == "rattrapage" else None
        by_class: dict[str, list] = {}
        for st in students:
            value, status = _parse_score(st["cells"].get(q["source"], ""))
            where = dict(sheet=st["sheet"], row=st["row"], column=title, student=st["code"] or st["name"])
            if status == "invalid":
                _issue(issues, "error", f"« {st['cells'][q['source']]} » n'est pas une note.", **where)
            elif status == "ok" and value < 0:
                _issue(issues, "error", f"Note négative ({value:g}).", **where)
            elif status == "ok" and out_of is not None and value > out_of + 1e-9:
                _issue(issues, "error", f"Note {value:g} supérieure au barème ({out_of:g}).", **where)
            if status != "ok":
                continue
            by_class.setdefault(st["class_name"], []).append((st, value))
        if not by_class:
            _issue(issues, "info", f"« {title} » : aucune note, colonne ignorée.", column=title)
            continue
        if out_of is None:
            continue
        for class_name, rows in by_class.items():
            done = [m for m in quizzes_meta if m["class_name"] == class_name and m["title"] == title
                    and m.get("has_scores", True)]
            if done:
                n_skipped += 1
                _issue(issues, "info", f"« {title} » est déjà importé en {class_name} : ignoré "
                       "(pour le remplacer, supprimez d'abord ce quiz).", column=title)
                continue
            if not quiz_date:
                _issue(issues, "error", f"« {title} » : date manquante ou invalide (indiquez-la à l'étape 3).",
                       column=title)
            if class_name not in known_classes and class_name not in present:
                _issue(issues, "warning", f"Nouvelle classe « {class_name} » : elle sera créée.")
            original_id = None
            if kind == "rattrapage" and original_title:
                match = [m for m in quizzes_meta if m["class_name"] == class_name
                         and m["title"] == original_title and m["kind"] == "original"]
                if match:
                    original_id = match[0]["id"]
                elif original_title not in titles:
                    _issue(issues, "warning", f"Pas de quiz « {original_title} » en {class_name} : "
                           f"rattrapage « {title} » non relié.")
            elif kind == "rattrapage":
                _issue(issues, "warning", f"Rattrapage « {title} » non relié à un quiz original.", column=title)
            present.setdefault(class_name, set()).update(
                _student_key(st["code"], st["name"]) for st, _ in rows)
            blocks.append({
                "class_name": class_name,
                "quiz": {"title": title, "date": quiz_date, "kind": kind,
                         "original_quiz_id": original_id, "original_title": original_title},
                "questions": [{"label": OVERALL_LABEL, "max_points": out_of, "topic": q.get("topic") or None}],
                "students": [{"code": st["code"], "name": st["name"], "scores": [v], "total": v,
                              "total_reported": None, "sheet": st["sheet"], "row": st["row"]}
                             for st, v in rows],
            })

    if assumed:
        _issue(issues, "warning", "Barème non indiqué : notes sur 20 supposées pour "
               + ", ".join(f"« {t} »" for t in assumed) + ". À confirmer (colonne « Noté sur »).")
    # Originals first, so that a rattrapage can be linked to an original
    # quiz of the same file when saving (db.save_import).
    blocks.sort(key=lambda b: b["quiz"]["kind"] == "rattrapage")
    # Students with no mark at all in the quizzes to import.
    keys = {(st["class_name"],) + _student_key(st["code"], st["name"]) for st in students}
    with_marks = {(c,) + k for c, ks in present.items() for k in ks}
    n_absent = len(keys - with_marks) if blocks else 0
    if n_absent:
        _issue(issues, "info", f"{n_absent} élève(s) sans aucune note dans les quiz à importer : non importé(s).")
    _issue(issues, "info", "Une case vide = élève absent à ce quiz (aucune note enregistrée, pas 0).")
    errors = sum(1 for i in issues if i["level"] == "error")
    return {
        "blocks": blocks,
        "issues": issues,
        "max_points": maxes,
        "can_commit": errors == 0 and bool(blocks),
        "summary": {"classes": len({b["class_name"] for b in blocks}), "students": len(with_marks),
                    "questions": len(quizzes), "quizzes": len(blocks), "skipped": n_skipped,
                    "errors": errors, "warnings": sum(1 for i in issues if i["level"] == "warning"),
                    "absent": n_absent},
        "suggested_original_title": None,
    }
