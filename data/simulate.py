"""Simulated quiz data for the demo and the tests.

The simulation draws every score from the Partial Credit Model (PCM), the same
model that api/stats/rasch.py estimates. This lets us check later that the
estimation recovers the parameters we used to generate the data.

What is simulated
-----------------
* 3 classes (12A, 12B, 12C) x 30 students.
* 8 weekly "original" quizzes, the same quiz for every class (same title),
  each with 5 or 6 questions whose points add up to 20.
* 2 "rattrapage" (retake) quizzes per class, taken by the students who scored
  below 12/20 on the original quiz (plus a few volunteers).
* Topic-dependent difficulty (trigonométrie is the hardest, exponentielles et logarithmes the easiest).
* A small weekly learning trend that differs between classes.
* 3 struggling students per class (low ability that slowly declines).
* One deliberately bad question: its score is pure noise, unrelated to
  ability, so it does not discriminate between strong and weak students.
* Rattrapage 2 is deliberately a little harder than its original quiz
  (+0.7 logit), so that the Rasch equivalence check has something to detect.

Run `python -m data.simulate` to print a short summary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------
# Fixed design of the demo term
# --------------------------------------------------------------------------

# Average difficulty of each topic on the logit scale (higher = harder).
TOPIC_DIFFICULTY = {
    "exponentielles et logarithmes": -0.6,
    "limites et continuité": 0.0,
    "dérivation": -0.3,
    "suites": 0.1,
    "intégration": 0.2,
    "trigonométrie": 0.5,
    "isométries du plan": 0.0,
    "cercles": 0.2,
}

# The 8 weekly quizzes, in the order of the class manual's chapters (one
# chapter per quiz, with a question or two on the previous one). Titles carry
# no topic: the teacher marks it on the "Quiz et thèmes" page. Points add up to 20.
QUIZ_PLAN = [
    ("Quiz 1", [("exponentielles et logarithmes", 4)] * 5),
    ("Quiz 2", [("limites et continuité", 3), ("limites et continuité", 4), ("limites et continuité", 3),
                ("exponentielles et logarithmes", 4), ("limites et continuité", 6)]),
    ("Quiz 3", [("dérivation", 3), ("dérivation", 3), ("dérivation", 4), ("limites et continuité", 3),
                ("dérivation", 3), ("dérivation", 4)]),
    ("Quiz 4", [("suites", 4), ("dérivation", 4), ("suites", 4), ("suites", 4), ("dérivation", 4)]),
    ("Quiz 5", [("intégration", 4), ("intégration", 3), ("intégration", 4), ("suites", 3), ("intégration", 3),
                ("intégration", 3)]),
    ("Quiz 6", [("trigonométrie", 4), ("trigonométrie", 4), ("trigonométrie", 4), ("intégration", 4),
                ("trigonométrie", 4)]),
    ("Quiz 7", [("isométries du plan", 4), ("isométries du plan", 3), ("isométries du plan", 4),
                ("isométries du plan", 3), ("isométries du plan", 3), ("trigonométrie", 3)]),
    ("Quiz 8", [("cercles", 4), ("cercles", 4), ("cercles", 4), ("isométries du plan", 4), ("cercles", 4)]),
]

# Which original quizzes get a rattrapage, and how much harder it is (logits).
RATTRAPAGE_PLAN = {
    2: 0.0,   # index in QUIZ_PLAN -> Quiz 3: equivalent difficulty
    5: 0.7,   # Quiz 6: deliberately harder
}

# The non-discriminating question: (quiz index, question index).
BAD_QUESTION = (4, 2)  # Quiz 5, question 3

# Class-level settings: mean ability (logits) and learning trend (logits/week).
CLASS_SETTINGS = {
    "12A": {"ability": 1.1, "trend": 0.06},
    "12B": {"ability": 0.5, "trend": 0.24},
    "12C": {"ability": 0.8, "trend": 0.04},
}

FIRST_QUIZ_DATE = date(2026, 9, 18)  # a Friday
STUDENTS_PER_CLASS = 30
N_STRUGGLING = 3
ABSENCE_RATE = 0.03
STUDENT_SD = 0.5    # spread of abilities inside a class (logits)
DAY_SD = 0.4        # day-to-day form: each quiz adds N(0, DAY_SD) to theta

FIRST_NAMES = [
    "Ada", "Ali", "Alice", "Arda", "Aylin", "Baran", "Camille", "Can", "Clara", "Defne",
    "Deniz", "Ece", "Elif", "Emma", "Emre", "Hugo", "Inès", "Jules", "Kerem", "Léa",
    "Lina", "Louis", "Lucas", "Maya", "Mert", "Nathan", "Nora", "Ozan", "Paul", "Selin",
    "Sarah", "Tom", "Yasmine", "Zeynep", "Mila", "Adam", "Chloé", "Eren", "Iris", "Leo",
]
LAST_NAMES = [
    "Aydın", "Bernard", "Çelik", "Dubois", "Demir", "Durand", "Erdem", "Faure", "Garnier", "Kaya",
    "Lambert", "Laurent", "Martin", "Moreau", "Öztürk", "Petit", "Roux", "Şahin", "Simon", "Yılmaz",
]


# --------------------------------------------------------------------------
# The Partial Credit Model as a generator
# --------------------------------------------------------------------------

def pcm_probabilities(theta: float, deltas: np.ndarray) -> np.ndarray:
    """Probabilities of scoring 0, 1, ..., m on one item under the PCM.

    P(X = x) is proportional to exp( sum_{k=1..x} (theta - delta_k) ),
    with the empty sum (x = 0) equal to 0.
    """
    cumulative = np.concatenate([[0.0], np.cumsum(theta - deltas)])
    cumulative -= cumulative.max()  # numerical safety before exp
    weights = np.exp(cumulative)
    return weights / weights.sum()


def sample_pcm(theta: float, deltas: np.ndarray, rng: np.random.Generator) -> int:
    """Draw one score (0..m) for a person of ability theta on an item."""
    probs = pcm_probabilities(theta, deltas)
    return int(rng.choice(len(probs), p=probs))


def make_step_difficulties(location: float, max_points: int, rng: np.random.Generator) -> np.ndarray:
    """Step difficulties delta_1..delta_m around an item location.

    The steps are spread from about -1 to +1 logit around the location, so that
    the middle scores are reachable (realistic partial credit).
    """
    if max_points == 1:
        return np.array([location])
    spread = np.linspace(-1.0, 1.0, max_points)
    return location + spread + rng.normal(0, 0.15, max_points)


# --------------------------------------------------------------------------
# Demo data set
# --------------------------------------------------------------------------

@dataclass
class DemoData:
    """Tables shaped like the database, plus the true parameters."""

    classes: pd.DataFrame
    students: pd.DataFrame
    quizzes: pd.DataFrame
    questions: pd.DataFrame
    scores: pd.DataFrame
    true_item_steps: dict = field(default_factory=dict)  # question key -> deltas


def _fake_name(rng: np.random.Generator, used: set[str]) -> str:
    while True:
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        if name not in used:
            used.add(name)
            return name


def generate_demo_data(seed: int = 2026) -> DemoData:
    """Build the full demo data set (deterministic for a given seed)."""
    rng = np.random.default_rng(seed)

    # ---- classes and students ------------------------------------------
    class_rows, student_rows = [], []
    base_ability = {}  # student key -> ability at week 0
    decline = {}       # student key -> extra weekly change (struggling students)
    used_names: set[str] = set()
    for class_key, (class_name, settings) in enumerate(CLASS_SETTINGS.items(), start=1):
        class_rows.append({"key": class_key, "name": class_name, "level": "Terminale"})
        struggling = set(rng.choice(STUDENTS_PER_CLASS, N_STRUGGLING, replace=False))
        for i in range(STUDENTS_PER_CLASS):
            student_key = f"{class_name}-{i + 1:02d}"
            ability = settings["ability"] + rng.normal(0, STUDENT_SD)
            weekly = settings["trend"]
            if i in struggling:
                ability = settings["ability"] - 2.0 + rng.normal(0, 0.3)
                weekly = -0.05
            base_ability[student_key] = ability
            decline[student_key] = weekly
            student_rows.append({
                "key": student_key,
                "class_key": class_key,
                "code": student_key,  # anonymous identifier
                "display_name": _fake_name(rng, used_names),
            })

    # ---- items (shared by all classes for the same quiz title) ---------
    item_steps = {}  # (quiz index, question index, is_rattrapage) -> deltas
    for qi, (_, plan) in enumerate(QUIZ_PLAN):
        for pos, (topic, max_points) in enumerate(plan):
            location = TOPIC_DIFFICULTY[topic] + rng.normal(0, 0.3)
            item_steps[(qi, pos, False)] = make_step_difficulties(location, max_points, rng)
            if qi in RATTRAPAGE_PLAN:
                # Rattrapage item: same topic and points, new question of
                # similar difficulty (plus the planned shift).
                r_location = location + RATTRAPAGE_PLAN[qi] + rng.normal(0, 0.15)
                item_steps[(qi, pos, True)] = make_step_difficulties(r_location, max_points, rng)

    # ---- quizzes, questions and scores, class by class ------------------
    quiz_rows, question_rows, score_rows = [], [], []
    true_steps = {}
    quiz_key = 0
    question_key = 0
    students = pd.DataFrame(student_rows)

    for class_row in class_rows:
        class_students = students[students["class_key"] == class_row["key"]]
        original_keys = {}
        original_totals = {}  # (quiz index) -> {student key: score /20}

        for qi, (title, plan) in enumerate(QUIZ_PLAN):
            quiz_key += 1
            quiz_date = FIRST_QUIZ_DATE + timedelta(weeks=qi)
            quiz_rows.append({
                "key": quiz_key, "class_key": class_row["key"], "title": title,
                "quiz_date": quiz_date, "kind": "original", "original_key": None,
            })
            original_keys[qi] = quiz_key
            totals = {}
            q_keys = []
            for pos, (topic, max_points) in enumerate(plan):
                question_key += 1
                q_keys.append(question_key)
                question_rows.append({
                    "key": question_key, "quiz_key": quiz_key, "position": pos + 1,
                    "label": f"Q{pos + 1}", "max_points": float(max_points), "topic": topic,
                })
                true_steps[question_key] = item_steps[(qi, pos, False)]

            for _, st in class_students.iterrows():
                if rng.random() < ABSENCE_RATE:
                    continue  # absent: no score rows at all
                # Ability that week + a random "form of the day", so that two
                # quizzes are correlated (same student) but not perfectly.
                theta = base_ability[st["key"]] + decline[st["key"]] * qi + rng.normal(0, DAY_SD)
                total = 0.0
                for pos, (topic, max_points) in enumerate(plan):
                    if (qi, pos) == BAD_QUESTION:
                        # Pure noise: every score is equally likely, whatever theta.
                        score = int(rng.integers(0, max_points + 1))
                    else:
                        score = sample_pcm(theta, item_steps[(qi, pos, False)], rng)
                    total += score
                    score_rows.append({"student_key": st["key"], "question_key": q_keys[pos], "score": float(score)})
                totals[st["key"]] = total  # points add up to 20 by design
            original_totals[qi] = totals

        # ---- rattrapages ------------------------------------------------
        for number, (qi, _) in enumerate(RATTRAPAGE_PLAN.items(), start=1):
            title, plan = QUIZ_PLAN[qi]
            quiz_key += 1
            quiz_rows.append({
                "key": quiz_key, "class_key": class_row["key"],
                "title": f"Rattrapage {number} – {title}",
                "quiz_date": FIRST_QUIZ_DATE + timedelta(weeks=qi, days=5),
                "kind": "rattrapage", "original_key": original_keys[qi],
            })
            q_keys = []
            for pos, (topic, max_points) in enumerate(plan):
                question_key += 1
                q_keys.append(question_key)
                question_rows.append({
                    "key": question_key, "quiz_key": quiz_key, "position": pos + 1,
                    "label": f"Q{pos + 1}", "max_points": float(max_points), "topic": topic,
                })
                true_steps[question_key] = item_steps[(qi, pos, True)]

            for student_key, total in original_totals[qi].items():
                # Students below 12/20 take the retake, plus ~15% volunteers.
                if total >= 12 and rng.random() > 0.15:
                    continue
                # Same week as the original: same ability (no extra learning),
                # but a new "form of the day".
                theta = base_ability[student_key] + decline[student_key] * qi + rng.normal(0, DAY_SD)
                for pos, (_, max_points) in enumerate(plan):
                    score = sample_pcm(theta, item_steps[(qi, pos, True)], rng)
                    score_rows.append({"student_key": student_key, "question_key": q_keys[pos], "score": float(score)})

    return DemoData(
        classes=pd.DataFrame(class_rows),
        students=students,
        quizzes=pd.DataFrame(quiz_rows),
        questions=pd.DataFrame(question_rows),
        scores=pd.DataFrame(score_rows),
        true_item_steps=true_steps,
    )


if __name__ == "__main__":
    demo = generate_demo_data()
    print(f"{len(demo.classes)} classes, {len(demo.students)} students, "
          f"{len(demo.quizzes)} quizzes, {len(demo.questions)} questions, "
          f"{len(demo.scores)} scores")
    merged = demo.scores.merge(demo.questions, left_on="question_key", right_on="key")
    print(merged.groupby("topic")["score"].sum() / merged.groupby("topic")["max_points"].sum())
