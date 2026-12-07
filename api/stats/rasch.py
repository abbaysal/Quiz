r"""Rasch Partial Credit Model (PCM), estimated by Joint Maximum Likelihood.

The model
---------
Person n has an ability theta_n. Question (item) i can be scored in
categories x = 0, 1, ..., m_i. Moving from category k-1 to k is a "step"
with difficulty delta_ik. The PCM says

    P(X_ni = x) = exp( sum_{k=1..x} (theta_n - delta_ik) ) / Z_ni

where the empty sum (x = 0) is 0 and Z_ni is the sum of the numerators over
x = 0..m_i, so that the probabilities add up to 1. Abilities and step
difficulties live on the same "logit" scale: when theta_n = delta_ik,
categories k-1 and k are equally likely.

The item location (overall difficulty) is b_i = mean_k delta_ik.

Estimation (Joint Maximum Likelihood, JML)
------------------------------------------
We maximise the log-likelihood of all observed answers at once, over every
theta and every delta:

    log L = sum_{(n,i) observed} [ x_ni theta_n - sum_{k<=x_ni} delta_ik - log Z_ni ]

Its derivatives are simple because the PCM is an exponential family:

    d logL / d theta_n   = sum_i ( x_ni - E[X_ni] )
    d logL / d delta_ik  = sum_n ( P(X_ni >= k) - 1[x_ni >= k] )

i.e. "observed minus expected". We give -logL and its gradient to
scipy.optimize.minimize (L-BFGS-B). The scale has no natural origin (adding
the same constant to every theta and delta changes nothing), so we fix it by
requiring the mean step difficulty to be 0 (small penalty on mean(delta)²).

Known limits: JML estimates are slightly too spread out when persons answer
few items, persons/items with an extreme score (all zero or all maximum) have
infinite estimates and must be set aside, and the standard errors below are
the usual "model" standard errors (from the Fisher information of each
parameter, other parameters treated as known).

Fit statistics (mean squares)
-----------------------------
With E_ni = E[X_ni] and W_ni = Var(X_ni) under the model:

    outfit_i = mean_n  (x_ni - E_ni)² / W_ni          (sensitive to outliers)
    infit_i  = sum_n (x_ni - E_ni)² / sum_n W_ni      (information-weighted)

Both are 1 when the data fit the model. Values above 1.3 mean more noise than
expected (e.g. a question answered at random), below 0.7 more predictable
than expected (redundancy).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import logsumexp

from .frames import clean_number
from .tests import fmt

MISFIT_LOW, MISFIT_HIGH = 0.7, 1.3
EQUIVALENCE_MARGIN = 0.5  # logits: rattrapage counted "equivalent" if |difference| < 0.5
BOUND = 10.0              # parameters kept within [-10, 10] logits


# --------------------------------------------------------------------------
# Core model: probabilities, likelihood, gradient
# --------------------------------------------------------------------------

@dataclass
class PCMFit:
    theta: np.ndarray          # (P,) person abilities
    deltas: list[np.ndarray]   # per item, step difficulties delta_i1..delta_im
    theta_se: np.ndarray
    b: np.ndarray              # (I,) item locations
    b_se: np.ndarray
    step_se: list[np.ndarray]
    item_infit: np.ndarray
    item_outfit: np.ndarray
    person_infit: np.ndarray
    person_outfit: np.ndarray
    converged: bool
    iterations: int
    log_likelihood: float


def _cumulative_deltas(deltas: list[np.ndarray], max_cat: int) -> tuple[np.ndarray, np.ndarray]:
    """C[i, x] = sum_{k<=x} delta_ik (C[i,0] = 0) and a mask of valid categories."""
    n_items = len(deltas)
    C = np.zeros((n_items, max_cat + 1))
    valid = np.zeros((n_items, max_cat + 1), dtype=bool)
    for i, d in enumerate(deltas):
        C[i, 1:len(d) + 1] = np.cumsum(d)
        valid[i, :len(d) + 1] = True
    return C, valid


def category_log_probs(theta: np.ndarray, deltas: list[np.ndarray]) -> np.ndarray:
    """log P(X_ni = x) for every person n, item i and category x.

    Shape (P, I, M+1) where M is the largest m_i; impossible categories get -inf.
    eta[n, i, x] = x * theta_n - C[i, x]; log P = eta - logsumexp_x(eta).
    """
    max_cat = max(len(d) for d in deltas)
    C, valid = _cumulative_deltas(deltas, max_cat)
    x = np.arange(max_cat + 1)
    eta = theta[:, None, None] * x[None, None, :] - C[None, :, :]
    eta = np.where(valid[None, :, :], eta, -np.inf)
    return eta - logsumexp(eta, axis=2, keepdims=True)


def _unpack(params: np.ndarray, n_persons: int, m: np.ndarray) -> tuple[np.ndarray, list[np.ndarray]]:
    theta = params[:n_persons]
    splits = np.cumsum(m)[:-1]
    deltas = np.split(params[n_persons:], splits)
    return theta, deltas


def negative_log_likelihood(params: np.ndarray, X: np.ndarray, m: np.ndarray,
                            penalty: float = 10.0) -> tuple[float, np.ndarray]:
    """-log L and its gradient (see module docstring). X: (P, I), NaN = missing."""
    n_persons = X.shape[0]
    theta, deltas = _unpack(params, n_persons, m)
    observed = ~np.isnan(X)
    Xi = np.where(observed, X, 0).astype(int)

    logp = category_log_probs(theta, deltas)                      # (P, I, M+1)
    probs = np.exp(logp)
    max_cat = logp.shape[2] - 1
    picked = np.take_along_axis(logp, Xi[:, :, None], axis=2)[:, :, 0]
    nll = -picked[observed].sum()

    # Gradient for theta: -(observed - expected)
    expected = (probs * np.arange(max_cat + 1)).sum(axis=2)       # E[X_ni]
    grad_theta = -np.where(observed, Xi - expected, 0).sum(axis=1)

    # Gradient for delta_ik: sum_n (1[x >= k] - P(X >= k))
    p_at_least = np.flip(np.cumsum(np.flip(probs, axis=2), axis=2), axis=2)  # P(X >= x)
    grad_deltas = []
    for i, d in enumerate(deltas):
        k = np.arange(1, len(d) + 1)
        indicator = (Xi[:, i][:, None] >= k[None, :]).astype(float)
        g = (indicator - p_at_least[:, i, 1:len(d) + 1]) * observed[:, i][:, None]
        grad_deltas.append(g.sum(axis=0))
    grad = np.concatenate([grad_theta] + grad_deltas)

    # Identification: penalty * mean(delta)^2 / 2 pushes the mean step to 0.
    all_d = params[n_persons:]
    mean_d = all_d.mean()
    nll += 0.5 * penalty * mean_d ** 2
    grad[n_persons:] += penalty * mean_d / len(all_d)
    return float(nll), grad


def fit_pcm(X: np.ndarray, m: np.ndarray, max_iter: int = 3000) -> PCMFit:
    """Fit the PCM by JML. X: (persons, items) category indices with NaN for
    missing answers; m: number of steps of each item."""
    n_persons, n_items = X.shape
    observed = ~np.isnan(X)

    # Starting values: log-odds of the raw proportion scores (a classic start).
    person_prop = np.nansum(X, axis=1) / (observed * m[None, :]).sum(axis=1)
    item_prop = np.nansum(X, axis=0) / (observed.sum(axis=0) * m)
    clip = lambda p: np.clip(p, 0.02, 0.98)
    theta0 = np.log(clip(person_prop) / (1 - clip(person_prop)))
    item0 = -np.log(clip(item_prop) / (1 - clip(item_prop)))
    delta0 = np.concatenate([item0[i] + np.linspace(-0.5, 0.5, m[i]) if m[i] > 1 else [item0[i]]
                             for i in range(n_items)])
    params0 = np.concatenate([theta0, delta0])

    res = minimize(negative_log_likelihood, params0, args=(X, m), jac=True, method="L-BFGS-B",
                   bounds=[(-BOUND, BOUND)] * len(params0),
                   options={"maxiter": max_iter, "gtol": 1e-6, "ftol": 1e-12})
    theta, deltas = _unpack(res.x, n_persons, m)
    # Exact centring (the penalty leaves mean(delta) at ~1e-6).
    shift = np.concatenate(deltas).mean()
    theta = theta - shift
    deltas = [d - shift for d in deltas]

    # ---- standard errors and fit -------------------------------------------
    logp = category_log_probs(theta, deltas)
    probs = np.exp(logp)
    x = np.arange(probs.shape[2])
    E = (probs * x).sum(axis=2)
    W = (probs * x ** 2).sum(axis=2) - E ** 2          # model variance of X_ni
    W_obs = np.where(observed, W, 0.0)
    theta_se = 1 / np.sqrt(W_obs.sum(axis=1))          # information for theta
    b_se = 1 / np.sqrt(W_obs.sum(axis=0))              # information for a shift of item i
    p_at_least = np.flip(np.cumsum(np.flip(probs, axis=2), axis=2), axis=2)
    step_se = []
    for i, d in enumerate(deltas):
        pk = p_at_least[:, i, 1:len(d) + 1]
        info = (pk * (1 - pk) * observed[:, i][:, None]).sum(axis=0)
        step_se.append(1 / np.sqrt(info))

    resid2 = np.where(observed, (np.nan_to_num(X) - E) ** 2, 0.0)
    z2 = np.where(observed, resid2 / np.where(W > 0, W, np.nan), np.nan)
    item_outfit = np.nanmean(z2, axis=0)
    item_infit = resid2.sum(axis=0) / W_obs.sum(axis=0)
    person_outfit = np.nanmean(z2, axis=1)
    person_infit = resid2.sum(axis=1) / W_obs.sum(axis=1)

    return PCMFit(
        theta=theta, deltas=deltas, theta_se=theta_se,
        b=np.array([d.mean() for d in deltas]), b_se=b_se, step_se=step_se,
        item_infit=item_infit, item_outfit=item_outfit,
        person_infit=person_infit, person_outfit=person_outfit,
        converged=bool(res.success), iterations=int(res.nit), log_likelihood=float(-res.fun),
    )


# --------------------------------------------------------------------------
# From the responses table to the model's data
# --------------------------------------------------------------------------

@dataclass
class PCMData:
    X: np.ndarray                  # (P, I) category indices, NaN = not answered
    m: np.ndarray                  # (I,) number of steps per item
    person_ids: list
    item_keys: list[str]
    item_values: list[np.ndarray]  # category index -> points actually scored
    excluded_persons: list
    excluded_items: list[str]


SINGLE_MARK_LEVELS = 4  # a single overall mark is grouped into 0..4 quarters of the scale


def build_pcm_data(responses: pd.DataFrame) -> PCMData:
    """Pool every class and every quiz into one persons x items matrix.

    * An item is (quiz title, question label): all classes that took
      "Quiz 3 – Dérivation" answered the same items, which links the classes.
    * Persons who took both an original quiz and its rattrapage link the two
      quizzes on the same scale.
    * Quizzes with a single overall mark (gradebook import) are grouped into
      5 levels first (see SINGLE_MARK_LEVELS).
    * Scores are recoded per item into consecutive categories 0..m using the
      values actually observed (e.g. 0, 1, 2.5, 4 -> 0, 1, 2, 3): unobserved
      scores would have no information to estimate their step.
    * Persons and items with an extreme score are set aside, repeatedly,
      because their JML estimate would be infinite.
    """
    r = responses.copy()
    # A quiz imported from a gradebook has a single overall mark (e.g. /20 with
    # half points: ~40 possible values). One step per value would give dozens
    # of steps estimated from a handful of answers each, so these marks are
    # grouped into 5 levels: 0, 1/4, 1/2, 3/4 and all of the points.
    single = r.groupby("quiz_id")["question_id"].transform("nunique") == 1
    r.loc[single, "score"] = (r.loc[single, "score"] / r.loc[single, "max_points"] * SINGLE_MARK_LEVELS).round() \
        / SINGLE_MARK_LEVELS * r.loc[single, "max_points"]
    r["item_key"] = r["quiz_title"] + " · " + r["label"].astype(str)
    wide = r.pivot_table(index="student_id", columns="item_key", values="score", aggfunc="mean")

    excluded_persons, excluded_items = [], []
    while True:
        changed = False
        # Recode each item into consecutive categories.
        cats = {}
        for col in wide.columns:
            values = np.sort(wide[col].dropna().unique())
            cats[col] = values
        bad_items = [c for c in wide.columns if len(cats[c]) < 2]
        if bad_items:
            excluded_items += bad_items
            wide = wide.drop(columns=bad_items)
            changed = True
        coded = pd.DataFrame({c: wide[c].map({v: k for k, v in enumerate(cats[c])}) for c in wide.columns},
                             index=wide.index)
        maxcat = pd.Series({c: len(cats[c]) - 1 for c in wide.columns})
        answered = coded.notna()
        raw = coded.sum(axis=1)
        possible = (answered * maxcat).sum(axis=1)
        extreme = (raw == 0) | (raw == possible) | (answered.sum(axis=1) < 2)
        if extreme.any():
            excluded_persons += extreme[extreme].index.tolist()
            wide = wide.loc[~extreme]
            changed = True
        if not changed:
            break

    return PCMData(
        X=coded.to_numpy(float), m=maxcat.to_numpy(int),
        person_ids=coded.index.tolist(), item_keys=coded.columns.tolist(),
        item_values=[cats[c] for c in coded.columns],
        excluded_persons=excluded_persons, excluded_items=excluded_items,
    )


# --------------------------------------------------------------------------
# Test characteristic curve and equivalence of original vs rattrapage
# --------------------------------------------------------------------------

def expected_points(theta_grid: np.ndarray, deltas: list[np.ndarray], values: list[np.ndarray]) -> np.ndarray:
    """Expected total points at each theta: sum_i sum_x points_i(x) P_i(x | theta)."""
    probs = np.exp(category_log_probs(theta_grid, deltas))   # (G, I, M+1)
    total = np.zeros(len(theta_grid))
    for i, v in enumerate(values):
        total += (probs[:, i, :len(v)] * v[None, :]).sum(axis=1)
    return total


def equivalence_check(fit: PCMFit, data: PCMData, items: pd.DataFrame,
                      responses: pd.DataFrame) -> list[dict]:
    """Compare each rattrapage with its original quiz on the common logit scale.

    difference = mean b(rattrapage) - mean b(original), with
    SE = sqrt( sum SE_o² / k_o² + sum SE_r² / k_r² ).
    Equivalence test (TOST): "equivalent" if the 90% CI of the difference lies
    entirely inside ±0.5 logit; otherwise "harder"/"easier" if the 95% CI
    excludes 0; otherwise "indeterminate" (not enough precision).
    """
    quiz_title = responses.drop_duplicates("quiz_id").set_index("quiz_id")["quiz_title"]
    ratt = responses[responses["quiz_kind"] == "rattrapage"].drop_duplicates("quiz_title")
    max_by_item = responses.assign(item_key=responses["quiz_title"] + " · " + responses["label"].astype(str)) \
        .groupby("item_key")["max_points"].max()
    out = []
    for _, row in ratt.iterrows():
        if pd.isna(row["original_quiz_id"]) or int(row["original_quiz_id"]) not in quiz_title.index:
            continue
        o_title, r_title = quiz_title[int(row["original_quiz_id"])], row["quiz_title"]
        o = items[items["quiz_title"] == o_title]
        r = items[items["quiz_title"] == r_title]
        if o.empty or r.empty:
            continue
        diff = r["b"].mean() - o["b"].mean()
        se = np.sqrt((o["b_se"] ** 2).sum() / len(o) ** 2 + (r["b_se"] ** 2).sum() / len(r) ** 2)
        lo90, hi90 = diff - 1.645 * se, diff + 1.645 * se
        lo95, hi95 = diff - 1.96 * se, diff + 1.96 * se
        if -EQUIVALENCE_MARGIN < lo90 and hi90 < EQUIVALENCE_MARGIN:
            verdict = "équivalent"          # any difference is smaller than the margin
        elif lo95 > 0 or hi95 < 0:
            verdict = "plus difficile" if diff > 0 else "plus facile"
        else:
            verdict = "indéterminé"         # too uncertain to conclude either way

        # Test characteristic curves on /20, and expected score of the
        # students who actually took the rattrapage.
        grid = np.linspace(-4, 4, 81)
        idx_o = [data.item_keys.index(k) for k in o["item_key"]]
        idx_r = [data.item_keys.index(k) for k in r["item_key"]]
        tcc_o = expected_points(grid, [fit.deltas[i] for i in idx_o], [data.item_values[i] for i in idx_o])
        tcc_r = expected_points(grid, [fit.deltas[i] for i in idx_r], [data.item_values[i] for i in idx_r])
        tcc_o *= 20 / max_by_item[o["item_key"]].sum()
        tcc_r *= 20 / max_by_item[r["item_key"]].sum()
        takers = responses[responses["quiz_title"] == r_title]["student_id"].unique()
        pos = [data.person_ids.index(s) for s in takers if s in data.person_ids]
        theta_bar = float(fit.theta[pos].mean()) if pos else 0.0
        at = np.array([theta_bar])
        e_o = float(expected_points(at, [fit.deltas[i] for i in idx_o], [data.item_values[i] for i in idx_o])[0]
                    * 20 / max_by_item[o["item_key"]].sum())
        e_r = float(expected_points(at, [fit.deltas[i] for i in idx_r], [data.item_values[i] for i in idx_r])[0]
                    * 20 / max_by_item[r["item_key"]].sum())
        out.append({
            "original_title": o_title, "rattrapage_title": r_title,
            "items": item_pairs(o, r),
            "mean_b_original": clean_number(o["b"].mean()), "mean_b_rattrapage": clean_number(r["b"].mean()),
            "difference": clean_number(diff), "se": clean_number(se),
            "ci90": [clean_number(lo90), clean_number(hi90)], "ci95": [clean_number(lo95), clean_number(hi95)],
            "margin": EQUIVALENCE_MARGIN, "verdict": verdict,
            "theta_takers": clean_number(theta_bar),
            "expected_original": clean_number(e_o), "expected_rattrapage": clean_number(e_r),
            "headline": (f"{r_title} : {verdict} à {o_title} "
                         f"(écart {fmt(diff, 2)} logit ; pour un élève moyen du rattrapage, "
                         f"{fmt(e_o)} → {fmt(e_r)} /20)"),
            "tcc": {"theta": grid.tolist(), "original": [clean_number(v) for v in tcc_o],
                    "rattrapage": [clean_number(v) for v in tcc_r]},
        })
    return out


ITEM_MARGIN = 0.5  # logits: a question-level difference worth flagging


def item_pairs(o: pd.DataFrame, r: pd.DataFrame) -> list[dict]:
    """Question-by-question comparison of a rattrapage with its original,
    paired by position (question 1 with question 1...). This is how a
    generated variant is checked against the question it comes from.

    A pair is flagged when the difference is larger than ITEM_MARGIN logit
    AND its 95% CI excludes 0 (each item is estimated with few students, so
    a large difference alone is often noise)."""
    out = []
    by_pos = r.set_index("position")
    for row in o.sort_values("position").itertuples():
        if row.position not in by_pos.index:
            continue
        rr = by_pos.loc[row.position]
        if isinstance(rr, pd.DataFrame):
            rr = rr.iloc[0]
        diff = float(rr["b"] - row.b)
        se = float(np.sqrt(row.b_se ** 2 + rr["b_se"] ** 2))
        significant = abs(diff) > 1.96 * se
        flag = ""
        if abs(diff) > ITEM_MARGIN and significant:
            flag = "plus difficile" if diff > 0 else "plus facile"
        out.append({
            "position": int(row.position), "original_label": row.label, "rattrapage_label": str(rr["label"]),
            "topic": row.topic, "b_original": clean_number(row.b), "b_rattrapage": clean_number(rr["b"]),
            "difference": clean_number(diff), "se": clean_number(se),
            "ci95": [clean_number(diff - 1.96 * se), clean_number(diff + 1.96 * se)], "flag": flag,
        })
    return out


# --------------------------------------------------------------------------
# Full analysis for the API
# --------------------------------------------------------------------------

def rasch_analysis(responses: pd.DataFrame) -> dict:
    """Pooled PCM over all classes and quizzes, ready for the Rasch page."""
    if responses.empty:
        return {"error": "Aucune donnée."}
    data = build_pcm_data(responses)
    if len(data.person_ids) < 10 or len(data.item_keys) < 3:
        return {"error": "Pas assez de données pour le modèle de Rasch (≥ 10 élèves, ≥ 3 questions)."}
    fit = fit_pcm(data.X, data.m)

    meta = responses.assign(item_key=responses["quiz_title"] + " · " + responses["label"].astype(str)) \
        .drop_duplicates("item_key").set_index("item_key")
    observed = ~np.isnan(data.X)
    items = pd.DataFrame({
        "item_key": data.item_keys,
        "quiz_title": [meta.loc[k, "quiz_title"] for k in data.item_keys],
        "label": [str(meta.loc[k, "label"]) for k in data.item_keys],
        "topic": [meta.loc[k, "topic"] for k in data.item_keys],
        "kind": [meta.loc[k, "quiz_kind"] for k in data.item_keys],
        "quiz_date": [meta.loc[k, "quiz_date"] for k in data.item_keys],
        "position": [int(meta.loc[k, "position"]) for k in data.item_keys],
        "b": fit.b, "b_se": fit.b_se, "infit": fit.item_infit, "outfit": fit.item_outfit,
        "n": observed.sum(axis=0),
    })

    def flag(infit, outfit):
        if infit > MISFIT_HIGH or outfit > MISFIT_HIGH:
            return "bruité (réponses peu prévisibles)"
        if infit < MISFIT_LOW or outfit < MISFIT_LOW:
            return "trop prévisible (redondant)"
        return ""

    item_rows = [{
        "item_key": row.item_key, "quiz_title": row.quiz_title, "label": row.label, "topic": row.topic,
        "kind": row.kind, "b": clean_number(row.b), "b_se": clean_number(row.b_se),
        "b_low": clean_number(row.b - 1.96 * row.b_se), "b_high": clean_number(row.b + 1.96 * row.b_se),
        "steps": [clean_number(v) for v in fit.deltas[i]],
        "steps_se": [clean_number(v) for v in fit.step_se[i]],
        "categories": [clean_number(v) for v in data.item_values[i]],
        "infit": clean_number(row.infit), "outfit": clean_number(row.outfit),
        "n": int(row.n), "flag": flag(row.infit, row.outfit),
    } for i, row in enumerate(items.itertuples())]
    item_rows.sort(key=lambda r: (str(items.set_index("item_key").loc[r["item_key"], "quiz_date"]), r["label"]))

    persons = responses.drop_duplicates("student_id").set_index("student_id")
    person_rows = [{
        "student_code": persons.loc[pid, "student_code"], "class_name": persons.loc[pid, "class_name"],
        "theta": clean_number(fit.theta[n]), "se": clean_number(fit.theta_se[n]),
        "infit": clean_number(fit.person_infit[n]), "outfit": clean_number(fit.person_outfit[n]),
        "n_items": int(observed[n].sum()),
    } for n, pid in enumerate(data.person_ids)]

    # Person separation reliability: share of the observed variance of theta
    # that is not measurement error (similar in spirit to Cronbach's alpha).
    var_theta = fit.theta.var(ddof=1)
    reliability = (var_theta - np.mean(fit.theta_se ** 2)) / var_theta if var_theta > 0 else None

    return {
        "n_persons": len(data.person_ids),
        "n_items": len(data.item_keys),
        "n_responses": int(observed.sum()),
        "converged": fit.converged,
        "iterations": fit.iterations,
        "log_likelihood": clean_number(fit.log_likelihood),
        "person_reliability": clean_number(reliability),
        "excluded_persons": [persons.loc[p, "student_code"] for p in data.excluded_persons if p in persons.index],
        "excluded_items": data.excluded_items,
        "items": item_rows,
        "persons": person_rows,
        "equivalence": equivalence_check(fit, data, items, responses),
        "misfit_bounds": [MISFIT_LOW, MISFIT_HIGH],
    }
