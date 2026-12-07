"""Reshaping helpers shared by all statistics modules.

The database gives us one row per (student, question): the "responses" table.
Columns (see api/db.py, load_responses):

    student_id, student_code, class_id, class_name,
    quiz_id, quiz_title, quiz_date, quiz_kind, original_quiz_id,
    question_id, position, label, topic, max_points, score

A quiz "title" identifies the same test across classes: all 12th-grade
classes take "Quiz 3 – Dérivation", but each class has its own quiz row.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

RESPONSE_COLUMNS = [
    "student_id", "student_code", "class_id", "class_name",
    "quiz_id", "quiz_title", "quiz_date", "quiz_kind", "original_quiz_id",
    "question_id", "position", "label", "topic", "max_points", "score",
]


def empty_responses() -> pd.DataFrame:
    """An empty responses table with the right columns."""
    return pd.DataFrame(columns=RESPONSE_COLUMNS)


def filter_responses(responses: pd.DataFrame, class_id: int | None = None,
                     quiz_title: str | None = None, kind: str | None = None) -> pd.DataFrame:
    """Keep only one class and/or one quiz title and/or one kind of quiz."""
    out = responses
    if class_id is not None:
        out = out[out["class_id"] == class_id]
    if quiz_title is not None:
        out = out[out["quiz_title"] == quiz_title]
    if kind is not None:
        out = out[out["quiz_kind"] == kind]
    return out


def quiz_totals(responses: pd.DataFrame) -> pd.DataFrame:
    """One row per (student, quiz) with the total score converted to /20.

    score20 = (points obtained / points available) x 20, so quizzes with a
    different number of points can be compared.
    """
    if responses.empty:
        return pd.DataFrame(columns=[
            "student_id", "student_code", "class_id", "class_name", "quiz_id",
            "quiz_title", "quiz_date", "quiz_kind", "original_quiz_id",
            "points", "max_points", "score20",
        ])
    keys = ["student_id", "student_code", "class_id", "class_name", "quiz_id",
            "quiz_title", "quiz_date", "quiz_kind"]
    grouped = responses.groupby(keys, dropna=False).agg(
        points=("score", "sum"),
        max_points=("max_points", "sum"),
        original_quiz_id=("original_quiz_id", "first"),
    ).reset_index()
    grouped["score20"] = grouped["points"] / grouped["max_points"] * 20
    return grouped


def item_matrix(responses: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Students x questions matrix for ONE quiz title (possibly several classes).

    Returns (matrix, max_points, topics). Columns are the question labels in
    order of position; rows are student ids. Missing scores stay NaN.
    """
    if responses.empty:
        return pd.DataFrame(), pd.Series(dtype=float), pd.Series(dtype=object)
    ordered = responses.sort_values("position")
    labels = ordered.drop_duplicates("position")[["position", "label", "max_points", "topic"]]
    matrix = responses.pivot_table(index="student_id", columns="position",
                                   values="score", aggfunc="mean")
    matrix = matrix[labels["position"].tolist()]
    matrix.columns = labels["label"].tolist()
    max_points = pd.Series(labels["max_points"].astype(float).values, index=labels["label"].values)
    topics = pd.Series(labels["topic"].values, index=labels["label"].values)
    return matrix, max_points, topics


def clean_number(value) -> float | None:
    """Convert numpy/pandas numbers to plain floats; NaN/inf become None (valid JSON)."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def jsonable(obj):
    """Recursively convert a result structure into JSON-safe Python types."""
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        return clean_number(obj)
    if isinstance(obj, (pd.Timestamp,)):
        return obj.date().isoformat()
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj
