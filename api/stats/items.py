"""Item (question) analysis from classical test theory.

Input: a students x questions matrix of points (frames.item_matrix) and the
maximum points of every question. Only students who have a score on every
question of the quiz are used (complete cases), because alpha and the
item-total correlation need the same students for every question.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .frames import clean_number

WEAK_DISCRIMINATION = 0.2   # D below this: the question separates students badly
WEAK_CORRELATION = 0.2      # corrected item-total r below this: same idea
GROUP_FRACTION = 0.27       # Kelley's classic 27% upper/lower groups


def cronbach_alpha(matrix: pd.DataFrame) -> float | None:
    """Cronbach's alpha (internal consistency).

    alpha = k / (k - 1) * (1 - sum(var_i) / var_total)

    k = number of questions, var_i = variance of question i, var_total =
    variance of the total score (all with ddof = 1). alpha is close to 1 when
    the questions "agree" (students who do well on one do well on the others).
    """
    m = matrix.dropna()
    k = m.shape[1]
    if k < 2 or len(m) < 3:
        return None
    item_vars = m.var(axis=0, ddof=1)
    total_var = m.sum(axis=1).var(ddof=1)
    if total_var == 0:
        return None
    return float(k / (k - 1) * (1 - item_vars.sum() / total_var))


def difficulty_index(matrix: pd.DataFrame, max_points: pd.Series) -> pd.Series:
    """p = mean score / maximum points, between 0 (nobody) and 1 (everybody).

    Despite its name, a HIGH p means an EASY question.
    """
    return matrix.mean(axis=0) / max_points


def discrimination_index(matrix: pd.DataFrame, max_points: pd.Series,
                         fraction: float = GROUP_FRACTION) -> pd.Series:
    """D = (mean of the top group - mean of the bottom group) / max points.

    For each question, students are ranked by their score on the OTHER
    questions (the "rest score"); the top group is the best 27%, the bottom
    group the weakest 27%. D near 0 (or negative) means good and weak
    students score the same on this question: it does not discriminate.

    Why the rest score: with only 5-6 questions, a question's own points
    weigh a lot in the total, so ranking by the total would make even a
    question answered at random look discriminating. Ties at the group
    boundary are broken by student id (stable sort, deterministic).
    """
    m = matrix.dropna()
    n_group = max(1, int(round(fraction * len(m))))
    total = m.sum(axis=1)
    result = {}
    for col in m.columns:
        rest = (total - m[col]).sort_values(kind="mergesort")  # stable sort
        bottom = m.loc[rest.index[:n_group], col]
        top = m.loc[rest.index[-n_group:], col]
        result[col] = (top.mean() - bottom.mean()) / max_points[col]
    return pd.Series(result)


def corrected_item_total(matrix: pd.DataFrame) -> pd.Series:
    """Correlation between each question and the total of the OTHER questions.

    "Corrected" means the question itself is removed from the total, otherwise
    it would correlate with itself. For a 0/1 question this Pearson
    correlation is exactly the point-biserial correlation; for partial credit
    it is the usual polytomous generalisation.
    """
    m = matrix.dropna()
    total = m.sum(axis=1)
    result = {}
    for col in m.columns:
        rest = total - m[col]
        if m[col].std(ddof=1) == 0 or rest.std(ddof=1) == 0:
            result[col] = np.nan
        else:
            result[col] = float(np.corrcoef(m[col], rest)[0, 1])
    return pd.Series(result)


def alpha_if_deleted(matrix: pd.DataFrame) -> pd.Series:
    """Cronbach's alpha recomputed without each question in turn.

    If alpha goes UP when a question is removed, that question is not
    measuring the same thing as the others.
    """
    return pd.Series({col: cronbach_alpha(matrix.drop(columns=col)) for col in matrix.columns},
                     dtype=float)


def item_analysis(matrix: pd.DataFrame, max_points: pd.Series, topics: pd.Series) -> dict:
    """Full item analysis of one quiz: one row per question plus alpha."""
    complete = matrix.dropna()
    n = len(complete)
    if matrix.shape[1] < 2:
        # Gradebook import: the quiz has a single overall mark.
        return {"n_students": n, "alpha": None, "alpha_label": "non calculable", "items": [],
                "single_mark": True,
                "warning": "Ce quiz n'a qu'une note globale (import « une colonne par quiz ») : l'analyse "
                           "question par question et l'alpha de Cronbach ne sont pas possibles. Les autres "
                           "pages (vue d'ensemble, comparaisons, évolution, Rasch) utilisent bien ces notes."}
    if n < 5:
        return {"n_students": n, "alpha": None, "alpha_label": "non calculable", "items": [],
                "warning": "Pas assez de données (au moins 5 élèves et 2 questions)."}

    p = difficulty_index(complete, max_points)
    d = discrimination_index(complete, max_points)
    r = corrected_item_total(complete)
    a_del = alpha_if_deleted(complete)
    alpha = cronbach_alpha(complete)

    items = []
    for label in matrix.columns:
        flags = []
        if clean_number(d[label]) is not None and d[label] < WEAK_DISCRIMINATION:
            flags.append("discrimination faible (D < 0,2)")
        if clean_number(r[label]) is not None and r[label] < WEAK_CORRELATION:
            flags.append("corrélation item-total faible (r < 0,2)")
        if alpha is not None and clean_number(a_del[label]) is not None and a_del[label] > alpha + 0.01:
            flags.append("alpha augmente sans cette question")
        if p[label] > 0.9:
            flags.append("très facile (p > 0,9)")
        if p[label] < 0.2:
            flags.append("très difficile (p < 0,2)")
        items.append({
            "label": label,
            "topic": topics.get(label),
            "max_points": clean_number(max_points[label]),
            "mean_points": clean_number(complete[label].mean()),
            "p": clean_number(p[label]),
            "D": clean_number(d[label]),
            "r_it": clean_number(r[label]),
            "alpha_if_deleted": clean_number(a_del[label]),
            "weak": bool(clean_number(d[label]) is not None and d[label] < WEAK_DISCRIMINATION),
            "flags": flags,
        })
    return {
        "n_students": n,
        "n_excluded": int(len(matrix) - n),
        "alpha": clean_number(alpha),
        "alpha_label": alpha_label(alpha),
        "items": items,
    }


def alpha_label(alpha: float | None) -> str:
    """Conventional (rough) reading of alpha; thresholds are only guides."""
    if alpha is None or math.isnan(alpha):
        return "non calculable"
    if alpha >= 0.8:
        return "bonne cohérence"
    if alpha >= 0.7:
        return "cohérence acceptable"
    if alpha >= 0.6:
        return "cohérence limite"
    return "cohérence faible"


def topic_student_heatmap(responses: pd.DataFrame) -> dict:
    """Success rate (points / max) for every student x topic.

    Used for the topic x student heatmap (sequential colour scale, 0 to 1).
    """
    if responses.empty:
        return {"students": [], "topics": [], "values": []}
    g = responses.groupby(["student_code", "topic"]).agg(pts=("score", "sum"), mx=("max_points", "sum"))
    rate = (g["pts"] / g["mx"]).unstack("topic")
    rate = rate.loc[rate.mean(axis=1).sort_values().index]  # weakest students first
    topics = rate.mean(axis=0).sort_values().index.tolist()  # hardest topics first
    rate = rate[topics]
    return {
        "students": rate.index.tolist(),
        "topics": topics,
        "values": [[clean_number(v) for v in row] for row in rate.values],
    }


def topic_success(responses: pd.DataFrame) -> list[dict]:
    """Success rate of each topic with a 95% confidence interval.

    For each student we compute their rate on the topic (points / max); the
    topic rate is the mean of these student rates, and its CI is
    mean ± t(0.975, n-1) · sd / √n (students are the independent units).
    """
    from scipy import stats as st
    rows = []
    g = responses.groupby(["topic", "student_id"]).agg(pts=("score", "sum"), mx=("max_points", "sum"))
    per_student = (g["pts"] / g["mx"]).reset_index(name="rate")
    for topic, grp in per_student.groupby("topic"):
        x = grp["rate"].to_numpy(float)
        n = len(x)
        mean = x.mean()
        half = st.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n) if n > 1 else np.nan
        rows.append({"topic": topic, "rate": clean_number(mean), "low": clean_number(mean - half),
                     "high": clean_number(mean + half), "n_students": n,
                     "n_questions": int(responses[responses["topic"] == topic]["question_id"].nunique())})
    rows.sort(key=lambda r: r["rate"])
    return rows


def weakest_topics(responses: pd.DataFrame, n_topics: int = 3, n_questions: int = 3) -> dict:
    """The n weakest topics (lowest success rate) and, in each, the questions
    with the lowest difficulty index p: the ones to revisit before a rattrapage.
    Also lists the students below 50% on each of these topics (codes only)."""
    topics = topic_success(responses)
    chosen = topics[:n_topics]
    out = []
    for t in chosen:
        sub = responses[responses["topic"] == t["topic"]]
        q = sub.groupby(["quiz_title", "label", "quiz_date"]).agg(
            pts=("score", "mean"), mx=("max_points", "first"), n=("score", "size")).reset_index()
        q["p"] = q["pts"] / q["mx"]
        q = q.sort_values("p").head(n_questions)
        s = sub.groupby("student_code").agg(pts=("score", "sum"), mx=("max_points", "sum"))
        s = (s["pts"] / s["mx"]).sort_values()
        out.append({**t,
                    "questions": [{"quiz_title": r.quiz_title, "label": r.label, "p": clean_number(r.p),
                                   "n": int(r.n)} for r in q.itertuples()],
                    "students_below_50": [{"student_code": c, "rate": clean_number(v)}
                                          for c, v in s[s < 0.5].items()]})
    return {"topics": out, "all_topics": topics}
