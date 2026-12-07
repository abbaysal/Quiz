"""Descriptive statistics: centre, spread, five-number summary, outliers.

All scores are on the /20 scale (see frames.quiz_totals).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .frames import clean_number

PASS_MARK = 10.0  # "below 10/20" is the usual French threshold


def summarize(values) -> dict:
    """Summary of one group of scores.

    * mean   = sum(x) / n
    * sd     = sample standard deviation, sqrt( sum (x - mean)^2 / (n - 1) )
    * five-number summary: min, Q1, median, Q3, max. Quartiles use linear
      interpolation between order statistics (numpy's default, also Excel's
      QUARTILE.INC), so results match a spreadsheet.
    """
    x = np.asarray(pd.Series(values, dtype=float).dropna())
    n = len(x)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "min": None, "q1": None,
                "median": None, "q3": None, "max": None, "iqr": None, "pct_below_10": None}
    q1, median, q3 = np.percentile(x, [25, 50, 75])
    return {
        "n": n,
        "mean": clean_number(x.mean()),
        "sd": clean_number(x.std(ddof=1)) if n > 1 else None,
        "min": clean_number(x.min()),
        "q1": clean_number(q1),
        "median": clean_number(median),
        "q3": clean_number(q3),
        "max": clean_number(x.max()),
        "iqr": clean_number(q3 - q1),
        "pct_below_10": clean_number(100 * np.mean(x < PASS_MARK)),
    }


def describe_groups(totals: pd.DataFrame, by: list[str]) -> list[dict]:
    """summarize() for each group (e.g. by class, or by class and quiz)."""
    rows = []
    for keys, group in totals.groupby(by, sort=True):
        keys = keys if isinstance(keys, tuple) else (keys,)
        row = dict(zip(by, keys))
        row.update(summarize(group["score20"]))
        rows.append(row)
    return rows


def zscores(totals: pd.DataFrame, by: list[str], threshold: float = 2.0) -> list[dict]:
    """z-score of every student within their group, and the flagged ones.

    z = (x - mean) / sd tells how many standard deviations a score is from
    the group mean. |z| >= 2 is flagged "atypique" (about 5% of a normal
    population), |z| >= 3 "très atypique".
    """
    flagged = []
    for _, group in totals.groupby(by):
        x = group["score20"].astype(float)
        if len(x) < 3 or x.std(ddof=1) == 0:
            continue
        z = (x - x.mean()) / x.std(ddof=1)
        for idx in z[np.abs(z) >= threshold].index:
            row = group.loc[idx]
            flagged.append({
                "student_code": row["student_code"],
                "class_name": row["class_name"],
                "quiz_title": row["quiz_title"],
                "score20": clean_number(row["score20"]),
                "z": clean_number(z[idx]),
                "level": "très atypique" if abs(z[idx]) >= 3 else "atypique",
            })
    flagged.sort(key=lambda r: -abs(r["z"]))
    return flagged


def overview(totals_quiz: pd.DataFrame) -> dict:
    """Everything the overview page needs for one quiz (one or several classes).

    `totals_quiz` holds the /20 totals of a single quiz title.
    """
    per_class = describe_groups(totals_quiz, ["class_name"])
    overall = summarize(totals_quiz["score20"]) if not totals_quiz.empty else summarize([])
    values_by_class = {
        name: [clean_number(v) for v in grp["score20"].tolist()]
        for name, grp in totals_quiz.groupby("class_name")
    }
    return {
        "overall": overall,
        "per_class": per_class,
        "values_by_class": values_by_class,  # raw values for boxplots / histograms
        "outliers": zscores(totals_quiz, ["class_name"]),
    }
