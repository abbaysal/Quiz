"""Distributions of the marks (/20): shape, density, mention bands, and the
students' gradebook with each student's position in the class.

All marks are on the /20 scale (see frames.quiz_totals).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st

from .descriptive import summarize
from .frames import clean_number
from .tests import shapiro_check

GRID = np.linspace(0, 20, 81)  # density curves are drawn on [0 ; 20], step 0.25
BIN_EDGES = np.arange(0, 21, 1.0)  # one bar per point: [0;1[, [1;2[ ... [19;20]

# French mention bands (the usual reading of a mark /20).
BANDS = [
    ("< 8", 0, 8),
    ("8 – 10", 8, 10),
    ("10 – 12", 10, 12),
    ("12 – 14", 12, 14),
    ("14 – 16", 14, 16),
    ("≥ 16", 16, 20.0001),
]


def histogram(x: np.ndarray) -> list[int]:
    counts, _ = np.histogram(np.clip(x, 0, 20), bins=BIN_EDGES)
    return [int(c) for c in counts]


def kde_curve(x: np.ndarray) -> list[float] | None:
    """Gaussian kernel density (Silverman bandwidth), reflected at 0 and 20 so
    that marks near the bounds are not pushed outside [0 ; 20]. Scaled to
    "students per point", like the histogram bars."""
    if len(x) < 5 or np.std(x) == 0:
        return None
    kde = st.gaussian_kde(x, bw_method="silverman")
    density = kde(GRID) + kde(-GRID) + kde(40 - GRID)
    return [clean_number(v) for v in density * len(x)]


def normal_curve(mean: float | None, sd: float | None, n: int) -> list[float] | None:
    """The normal law with the same mean and standard deviation (reference)."""
    if mean is None or not sd:
        return None
    return [clean_number(v) for v in st.norm.pdf(GRID, mean, sd) * n]


def bands(x: np.ndarray) -> list[dict]:
    n = len(x)
    out = []
    for label, lo, hi in BANDS:
        c = int(np.sum((x >= lo) & (x < hi)))
        out.append({"band": label, "n": c, "pct": clean_number(100 * c / n) if n else None})
    return out


def shape_text(skew: float | None, kurt: float | None) -> str:
    """A plain French reading of the skewness and excess kurtosis."""
    if skew is None:
        return "Trop peu de notes pour décrire la forme."
    if skew <= -0.5:
        s = "asymétrique vers la gauche : la plupart des notes sont hautes, quelques notes très basses tirent la moyenne vers le bas"
    elif skew >= 0.5:
        s = "asymétrique vers la droite : la plupart des notes sont basses, quelques bonnes notes tirent la moyenne vers le haut"
    else:
        s = "à peu près symétrique"
    if kurt is not None and kurt >= 1:
        s += " ; notes concentrées autour du centre avec quelques valeurs extrêmes"
    elif kurt is not None and kurt <= -1:
        s += " ; notes très étalées (pas de valeur dominante)"
    return s[0].upper() + s[1:] + "."


def distribution(values) -> dict:
    """Everything needed to draw and read one distribution of marks /20.

    * skewness g1 (scipy, bias-corrected): < 0 = long tail of low marks;
    * excess kurtosis g2 (bias-corrected): 0 for a normal law, > 0 = peaked
      with heavy tails, < 0 = flat;
    * Shapiro–Wilk normality test (see tests.shapiro_check);
    * histogram (one bar per point), density curve, normal curve of same
      mean and SD, mention bands, P10 and P90.
    """
    x = np.asarray(pd.Series(values, dtype=float).dropna())
    s = summarize(x)
    n = len(x)
    skew = clean_number(st.skew(x, bias=False)) if n >= 3 and np.std(x) > 0 else None
    kurt = clean_number(st.kurtosis(x, bias=False)) if n >= 4 and np.std(x) > 0 else None
    return {
        **s,
        "p10": clean_number(np.percentile(x, 10)) if n else None,
        "p90": clean_number(np.percentile(x, 90)) if n else None,
        "skewness": skew,
        "kurtosis": kurt,
        "shape": shape_text(skew, kurt),
        "normality": shapiro_check(x, "notes") if n >= 3 else None,
        "histogram": histogram(x) if n else [0] * 20,
        "kde": kde_curve(x),
        "normal": normal_curve(s["mean"], s["sd"], n),
        "bands": bands(x),
        "values": [clean_number(v) for v in x],
    }


def quiz_distributions(totals: pd.DataFrame, quiz_title: str) -> dict:
    """One quiz: all classes together, then class by class."""
    q = totals[totals["quiz_title"] == quiz_title]
    return {
        "quiz_title": quiz_title,
        "overall": distribution(q["score20"]),
        "by_class": [{"class_name": c, **distribution(g["score20"])} for c, g in q.groupby("class_name", sort=True)],
        # Each student's mark (codes only here; the route adds the names for the teacher's screen).
        "points": [{"code": r.student_code, "class_name": r.class_name, "score20": clean_number(r.score20),
                    "points": clean_number(r.points), "max_points": clean_number(r.max_points)}
                   for r in q.sort_values("score20").itertuples()],
    }


def all_quizzes(totals: pd.DataFrame) -> list[dict]:
    """Every quiz in date order (for the distributions over the term)."""
    out = []
    order = totals.groupby(["quiz_title", "quiz_kind"])["quiz_date"].min().sort_values()
    for (title, kind), date in order.items():
        g = totals[totals["quiz_title"] == title]
        d = distribution(g["score20"])
        out.append({"quiz_title": title, "quiz_kind": kind, "date": str(pd.Timestamp(date).date()),
                    **{k: d[k] for k in ("n", "mean", "sd", "median", "q1", "q3", "min", "max", "p10", "p90",
                                         "skewness", "kurtosis", "pct_below_10", "kde", "bands")}})
    return out


def averages(totals: pd.DataFrame) -> dict:
    """Distribution of the students' averages over the original quizzes."""
    orig = totals[totals["quiz_kind"] == "original"]
    avg = orig.groupby(["student_code", "class_name"])["score20"].mean().reset_index()
    return {
        "overall": distribution(avg["score20"]),
        "by_class": [{"class_name": c, **distribution(g["score20"])} for c, g in avg.groupby("class_name", sort=True)],
    }


# --------------------------------------------------------------------------
# Gradebook: every student's marks, and their position in the class
# --------------------------------------------------------------------------

def percentile_rank(value: float, group: np.ndarray) -> float:
    """Share of the group (in %) strictly below the mark, plus half of the ties
    ("mid-rank" percentile): 50 for the median student."""
    group = np.asarray(group, dtype=float)
    if len(group) == 0:
        return float("nan")
    below = np.sum(group < value)
    equal = np.sum(group == value)
    return 100 * (below + 0.5 * equal) / len(group)


def gradebook(totals: pd.DataFrame) -> dict:
    """Students x quizzes (marks /20 and raw points), with averages, rank and trend."""
    if totals.empty:
        return {"quizzes": [], "students": [], "class_means": []}
    quiz_order = (totals.groupby(["quiz_title", "quiz_kind"])
                  .agg(date=("quiz_date", "min"), max_points=("max_points", "max")).reset_index()
                  .sort_values("date"))
    quizzes = [{"title": r.quiz_title, "kind": r.quiz_kind, "date": str(pd.Timestamp(r.date).date()),
                "max_points": clean_number(r.max_points)} for r in quiz_order.itertuples()]
    orig_titles = [q["title"] for q in quizzes if q["kind"] == "original"]
    rank_of = {t: i for i, t in enumerate(orig_titles)}

    orig = totals[totals["quiz_kind"] == "original"]
    avg = orig.groupby("student_code")["score20"].mean()
    class_of = totals.groupby("student_code")["class_name"].first()
    # Rank within the class by the average of the original quizzes (1 = best).
    ranks = {}
    for c, codes in class_of.groupby(class_of).groups.items():
        a = avg.reindex(list(codes)).dropna().sort_values(ascending=False)
        ranks.update({code: (i + 1, len(a)) for i, code in enumerate(a.index)})

    students = []
    for code, g in totals.groupby("student_code", sort=True):
        marks = {r.quiz_title: {"score20": clean_number(r.score20), "points": clean_number(r.points),
                                "max_points": clean_number(r.max_points)} for r in g.itertuples()}
        o = g[g["quiz_kind"] == "original"].sort_values("quiz_date")
        slope = None
        if len(o) >= 3:
            x = np.array([rank_of[t] for t in o["quiz_title"]], dtype=float)
            slope = clean_number(np.polyfit(x, o["score20"].to_numpy(float), 1)[0])
        class_avgs = avg.reindex([c for c in class_of.index if class_of[c] == class_of[code]]).dropna()
        a = avg.get(code)
        rank = ranks.get(code)
        students.append({
            "code": code,
            "class_name": class_of[code],
            "marks": marks,
            "average": clean_number(a) if a is not None else None,
            "n_quizzes": int(len(o)),
            "absences": int(len(orig_titles) - len(o)),
            "below_10": int((o["score20"] < 10).sum()),
            "rank": rank[0] if rank else None,
            "class_size": rank[1] if rank else None,
            "percentile": clean_number(percentile_rank(a, class_avgs.to_numpy())) if a is not None else None,
            "trend": slope,  # points /20 per quiz, least squares over the original quizzes
        })
    class_means = [{"class_name": c, **{t: clean_number(v) for t, v in g.groupby("quiz_title")["score20"].mean().items()}}
                   for c, g in totals.groupby("class_name", sort=True)]
    return {"quizzes": quizzes, "students": students, "class_means": class_means}


def student_detail(totals: pd.DataFrame, responses: pd.DataFrame, code: str) -> dict | None:
    """One student: each quiz against their class (mean, quartiles, percentile,
    z-score) and the success rate by topic against the class."""
    me = totals[totals["student_code"] == code]
    if me.empty:
        return None
    class_name = me["class_name"].iloc[0]
    cls = totals[totals["class_name"] == class_name]
    rows = []
    for r in me.sort_values("quiz_date").itertuples():
        g = cls[cls["quiz_title"] == r.quiz_title]["score20"].to_numpy(float)
        sd = g.std(ddof=1) if len(g) > 1 else 0
        q1, med, q3 = np.percentile(g, [25, 50, 75])
        rows.append({
            "quiz_title": r.quiz_title, "quiz_kind": r.quiz_kind, "date": str(pd.Timestamp(r.quiz_date).date()),
            "score20": clean_number(r.score20), "points": clean_number(r.points), "max_points": clean_number(r.max_points),
            "class_mean": clean_number(g.mean()), "class_q1": clean_number(q1), "class_median": clean_number(med),
            "class_q3": clean_number(q3), "class_min": clean_number(g.min()), "class_max": clean_number(g.max()),
            "percentile": clean_number(percentile_rank(r.score20, g)),
            "z": clean_number((r.score20 - g.mean()) / sd) if sd else None,
            "class_values": [clean_number(v) for v in g],
        })
    topics = []
    resp = responses[(responses["class_name"] == class_name) & (responses["quiz_kind"] == "original")]
    if not resp.empty:
        by_student = resp.groupby(["student_code", "topic"]).agg(s=("score", "sum"), m=("max_points", "sum")).reset_index()
        by_student["rate"] = 100 * by_student["s"] / by_student["m"]
        for topic, g in by_student.groupby("topic", sort=True):
            mine = g[g["student_code"] == code]["rate"]
            if mine.empty:
                continue
            topics.append({"topic": topic, "rate": clean_number(mine.iloc[0]), "class_rate": clean_number(g["rate"].mean()),
                           "percentile": clean_number(percentile_rank(mine.iloc[0], g["rate"].to_numpy()))})
    return {"code": code, "class_name": class_name, "quizzes": rows, "topics": topics}
