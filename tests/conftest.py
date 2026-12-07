"""Shared fixtures: the simulated demo data as a "responses" table, exactly
as api/db.py would return it, but built in memory (no database needed)."""

import pandas as pd
import pytest

from api.stats.frames import RESPONSE_COLUMNS
from data.simulate import generate_demo_data


def demo_to_responses(demo) -> pd.DataFrame:
    classes = demo.classes.rename(columns={"key": "class_id", "name": "class_name"})
    students = demo.students.rename(columns={"key": "student_id", "code": "student_code", "class_key": "class_id"})
    quizzes = demo.quizzes.rename(columns={
        "key": "quiz_id", "title": "quiz_title", "kind": "quiz_kind",
        "original_key": "original_quiz_id", "class_key": "class_id"})
    questions = demo.questions.rename(columns={"key": "question_id", "quiz_key": "quiz_id"})
    r = (demo.scores.rename(columns={"student_key": "student_id", "question_key": "question_id"})
         .merge(questions, on="question_id")
         .merge(quizzes, on="quiz_id")
         .merge(students[["student_id", "student_code"]], on="student_id")
         .merge(classes[["class_id", "class_name"]], on="class_id"))
    r["quiz_date"] = pd.to_datetime(r["quiz_date"]).dt.date
    return r[RESPONSE_COLUMNS]


@pytest.fixture(scope="session")
def demo():
    return generate_demo_data(seed=2026)


@pytest.fixture(scope="session")
def responses(demo):
    return demo_to_responses(demo)
