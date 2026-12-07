"""Trends over the term: regression of class means on weeks, student
trajectories, "at risk" flags, quiz-to-quiz correlations, and a multiple
regression that predicts the end-of-term average from the first quizzes.

Only ORIGINAL quizzes are used here (rattrapages are taken by a selected
subgroup, which would bias the curves).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .frames import clean_number
from .tests import fmt

AT_RISK_THRESHOLD = 10.0  # /20


def add_week(totals: pd.DataFrame) -> pd.DataFrame:
    """Week number of each quiz, counted from the first original quiz (week 1)."""
    t = totals.copy()
    dates = pd.to_datetime(t["quiz_date"])
    t["week"] = ((dates - dates.min()).dt.days // 7 + 1).astype(int)
    return t


def linear_trend(x, y) -> dict:
    """Least-squares line y = a + b x with a 95% CI for the slope b.

    b = sum((x - x̄)(y - ȳ)) / sum((x - x̄)²), SE(b) from scipy.linregress,
    CI = b ± t(0.975, n - 2) * SE(b).
    """
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    n = len(x)
    if n < 3 or np.ptp(x) == 0:
        return {"n": n, "slope": None, "intercept": None, "slope_low": None, "slope_high": None,
                "p_value": None, "r2": None}
    res = stats.linregress(x, y)
    t_crit = stats.t.ppf(0.975, n - 2)
    return {
        "n": n,
        "slope": clean_number(res.slope),
        "intercept": clean_number(res.intercept),
        "slope_low": clean_number(res.slope - t_crit * res.stderr),
        "slope_high": clean_number(res.slope + t_crit * res.stderr),
        "p_value": clean_number(res.pvalue),
        "r2": clean_number(res.rvalue ** 2),
    }


def class_trends(totals: pd.DataFrame) -> list[dict]:
    """For each class: mean /20 per week and the fitted regression line."""
    t = add_week(totals)
    out = []
    for name, g in t.groupby("class_name"):
        weekly = g.groupby(["week", "quiz_title"])["score20"].agg(["mean", "count"]).reset_index()
        weekly = weekly.sort_values("week")
        fit = linear_trend(weekly["week"], weekly["mean"])
        if fit["slope"] is None:
            headline = f"{name} : pas assez de quiz pour une tendance"
        elif fit["slope_low"] > 0:
            headline = f"{name} progresse de {fmt(fit['slope'], 2)} pt/semaine"
        elif fit["slope_high"] < 0:
            headline = f"{name} recule de {fmt(abs(fit['slope']), 2)} pt/semaine"
        else:
            headline = f"{name} : pas de tendance nette ({fmt(fit['slope'], 2)} pt/semaine)"
        out.append({
            "class_name": name,
            "weeks": weekly["week"].tolist(),
            "titles": weekly["quiz_title"].tolist(),
            "means": [clean_number(v) for v in weekly["mean"]],
            "counts": weekly["count"].tolist(),
            "fit": fit,
            "headline": headline,
        })
    return out


def student_trajectories(totals: pd.DataFrame) -> list[dict]:
    """Each student's sequence of /20 scores, in date order."""
    t = add_week(totals).sort_values("quiz_date")
    return [{"student_code": code, "class_name": g["class_name"].iloc[0],
             "weeks": g["week"].tolist(), "scores": [clean_number(v) for v in g["score20"]]}
            for code, g in t.groupby("student_code")]


def at_risk(totals: pd.DataFrame, threshold: float = AT_RISK_THRESHOLD) -> list[dict]:
    """Flag students below `threshold` on 2 consecutive quizzes.

    * "à risque" (current): the two MOST RECENT quizzes taken are both below.
    * "a été en difficulté": it happened earlier in the term, but not now.
    Absences are skipped: "consecutive" means consecutive quizzes taken.
    """
    rows = []
    for code, g in totals.sort_values("quiz_date").groupby("student_code"):
        below = (g["score20"] < threshold).tolist()
        streaks = [i for i in range(1, len(below)) if below[i] and below[i - 1]]
        if not streaks:
            continue
        current = len(below) >= 2 and below[-1] and below[-2]
        rows.append({
            "student_code": code,
            "class_name": g["class_name"].iloc[0],
            "status": "à risque" if current else "a été en difficulté",
            "current": bool(current),
            "last_scores": [clean_number(v) for v in g["score20"].tail(3)],
            "mean": clean_number(g["score20"].mean()),
            "n_below": int(sum(below)),
        })
    rows.sort(key=lambda r: (not r["current"], r["mean"]))
    return rows


def correlation_matrix(totals: pd.DataFrame) -> dict:
    """Pearson correlation between every pair of quizzes (students as cases).

    Each coefficient uses the students who took both quizzes (pairwise
    complete). High r: the two quizzes rank students similarly.
    """
    t = totals.sort_values("quiz_date")
    order = t.drop_duplicates("quiz_title")["quiz_title"].tolist()
    wide = t.pivot_table(index="student_id", columns="quiz_title", values="score20")[order]
    corr = wide.corr(method="pearson", min_periods=5)
    return {"titles": order, "values": [[clean_number(v) for v in row] for row in corr.values]}


def ols(X: np.ndarray, y: np.ndarray, names: list[str]) -> dict:
    """Ordinary least squares with an intercept, written out explicitly.

    beta = (XᵀX)⁻¹ Xᵀy, residual variance s² = RSS / (n - p),
    Cov(beta) = s² (XᵀX)⁻¹, t = beta / SE, 95% CI = beta ± t(0.975, n-p) SE.
    Leave-one-out error uses the hat matrix: e_i / (1 - h_ii).
    """
    n = len(y)
    Xc = np.column_stack([np.ones(n), X])
    p = Xc.shape[1]
    xtx_inv = np.linalg.pinv(Xc.T @ Xc)
    beta = xtx_inv @ Xc.T @ y
    fitted = Xc @ beta
    resid = y - fitted
    rss = float(resid @ resid)
    tss = float(((y - y.mean()) ** 2).sum())
    s2 = rss / (n - p)
    se = np.sqrt(np.diag(xtx_inv) * s2)
    t_stat = beta / se
    p_values = 2 * stats.t.sf(np.abs(t_stat), n - p)
    t_crit = stats.t.ppf(0.975, n - p)
    hat = np.einsum("ij,jk,ik->i", Xc, xtx_inv, Xc)
    loo = resid / (1 - hat)
    r2 = 1 - rss / tss
    coefs = []
    for i, name in enumerate(["(constante)"] + names):
        coefs.append({"name": name, "estimate": clean_number(beta[i]), "se": clean_number(se[i]),
                      "t": clean_number(t_stat[i]), "p_value": clean_number(p_values[i]),
                      "low": clean_number(beta[i] - t_crit * se[i]),
                      "high": clean_number(beta[i] + t_crit * se[i])})
    return {
        "n": n, "coefficients": coefs,
        "r2": clean_number(r2),
        "adj_r2": clean_number(1 - (1 - r2) * (n - 1) / (n - p)),
        "rmse": clean_number(np.sqrt(rss / n)),
        "loo_rmse": clean_number(np.sqrt(np.mean(loo ** 2))),
        "fitted": fitted, "observed": y,
    }


def predict_term_average(totals: pd.DataFrame, n_predictors: int | None = None) -> dict:
    """Predict the average of the LATER quizzes of the term from the scores
    on the FIRST quizzes (multiple linear regression).

    Without a separate term grade in the database, the "term average" is the
    mean /20 over the second half of the original quizzes; predictors are
    the individual first-half quizzes. Students missing any of them are left out.
    """
    t = totals.sort_values("quiz_date")
    order = t.drop_duplicates("quiz_title")["quiz_title"].tolist()
    if len(order) < 4:
        return {"error": "Il faut au moins 4 quiz pour construire cette régression."}
    k = n_predictors or len(order) // 2
    early, late = order[:k], order[k:]
    wide = t.pivot_table(index="student_code", columns="quiz_title", values="score20")
    data = pd.DataFrame({"target": wide[late].mean(axis=1)}).join(wide[early]).dropna()
    if len(data) < k + 5:
        return {"error": "Pas assez d'élèves avec tous les quiz pour cette régression."}
    fit = ols(data[early].to_numpy(float), data["target"].to_numpy(float), early)
    fit["predictors"] = early
    fit["target"] = f"Moyenne des quiz {len(early) + 1} à {len(order)}"
    fit["points"] = [{"student_code": s, "observed": clean_number(o), "fitted": clean_number(f)}
                     for s, o, f in zip(data.index, fit.pop("observed"), fit.pop("fitted"))]
    return fit
