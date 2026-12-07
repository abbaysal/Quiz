"""Hypothesis tests and trends, checked against scipy and known data."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from api.stats import tests as T
from api.stats import trends
from api.stats.frames import filter_responses, quiz_totals


def normal(seed, n, mean, sd=3.0):
    """A sample that is exactly normal-shaped (normal quantiles, shuffled),
    so Shapiro-Wilk accepts it and the parametric branch is tested."""
    q = stats.norm.ppf((np.arange(n) + 0.5) / n)
    return mean + sd * np.random.default_rng(seed).permutation(q)


# ---------------------------------------------------------------- two groups

def test_welch_matches_scipy():
    a, b = normal(1, 30, 12), normal(2, 28, 10)
    r = T.compare_two_groups(a, b, "A", "B")
    ref = stats.ttest_ind(a, b, equal_var=False)
    assert r["test"] == "Test t de Welch" and not r["fallback_used"]
    assert r["statistic"] == pytest.approx(ref.statistic)
    assert r["p_value"] == pytest.approx(ref.pvalue)
    ci = ref.confidence_interval()
    assert (r["ci"]["low"], r["ci"]["high"]) == pytest.approx((ci.low, ci.high))
    sp = np.sqrt(((29) * a.var(ddof=1) + 27 * b.var(ddof=1)) / 56)
    assert r["effect_size"]["value"] == pytest.approx((a.mean() - b.mean()) / sp)
    lo, hi = r["effect_size"]["ci"]
    assert lo < r["effect_size"]["value"] < hi


def test_mann_whitney_fallback_when_not_normal():
    rng = np.random.default_rng(5)
    a = rng.exponential(2, 40)
    b = rng.exponential(2, 40) + 1.5
    r = T.compare_two_groups(a, b, "A", "B")
    assert r["fallback_used"] and r["test"] == "Test de Mann–Whitney"
    ref = stats.mannwhitneyu(a, b, alternative="two-sided")
    assert r["statistic"] == pytest.approx(ref.statistic)
    assert r["p_value"] == pytest.approx(ref.pvalue)
    assert r["effect_size"]["value"] == pytest.approx(2 * ref.statistic / 1600 - 1)
    assert r["ci"]["low"] <= r["ci"]["estimate"] <= r["ci"]["high"]


# ---------------------------------------------------------------- 3+ groups

def test_anova_and_tukey_match_scipy():
    g = {"A": normal(1, 30, 12), "B": normal(2, 30, 12.5), "C": normal(3, 30, 9)}
    r = T.compare_many_groups(g)
    ref = stats.f_oneway(*g.values())
    assert r["test"] == "ANOVA à un facteur"
    assert r["statistic"] == pytest.approx(ref.statistic)
    assert r["p_value"] == pytest.approx(ref.pvalue)
    tukey = stats.tukey_hsd(*g.values())
    ac = next(p for p in r["posthoc"] if p["pair"] == "A − C")
    assert ac["p_value"] == pytest.approx(tukey.pvalue[0, 2])
    allx = np.concatenate(list(g.values()))
    ss_b = sum(len(x) * (x.mean() - allx.mean()) ** 2 for x in g.values())
    assert r["effect_size"]["value"] == pytest.approx(ss_b / ((allx - allx.mean()) ** 2).sum())
    assert "A − C" in r["conclusion"]


def test_kruskal_fallback():
    rng = np.random.default_rng(9)
    g = {k: rng.exponential(2, 30) + shift for k, shift in [("A", 0), ("B", 0), ("C", 2)]}
    r = T.compare_many_groups(g)
    assert r["fallback_used"]
    ref = stats.kruskal(*g.values())
    assert r["statistic"] == pytest.approx(ref.statistic)
    assert r["p_value"] == pytest.approx(ref.pvalue)


def test_holm_correction():
    assert T.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


# ---------------------------------------------------------------- chi-square

def test_chi_square_matches_scipy(responses):
    r = filter_responses(responses, kind="original")
    out = T.topic_class_chi2(r)
    table = np.array(out["errors"])
    chi2, p, dof, _ = stats.chi2_contingency(table, correction=False)
    assert out["statistic"] == pytest.approx(chi2)
    assert out["p_value"] == pytest.approx(p)
    assert out["df"] == dof
    assert out["effect_size"]["value"] == pytest.approx(np.sqrt(chi2 / (table.sum() * (min(table.shape) - 1))))


# ---------------------------------------------------------------- paired

def test_paired_t_matches_scipy():
    before = normal(1, 25, 9)
    after = before + np.random.default_rng(2).normal(1.5, 2, 25)
    r = T.paired_comparison(before, after)
    ref = stats.ttest_rel(after, before)
    assert r["test"] == "Test t apparié"
    assert r["statistic"] == pytest.approx(ref.statistic)
    assert r["p_value"] == pytest.approx(ref.pvalue)
    d = after - before
    assert r["effect_size"]["value"] == pytest.approx(d.mean() / d.std(ddof=1))
    assert "progressent" in r["conclusion"]


def test_wilcoxon_fallback():
    rng = np.random.default_rng(4)
    before = rng.uniform(0, 20, 30)
    after = before + rng.exponential(2, 30) - 0.3
    r = T.paired_comparison(before, after)
    assert r["fallback_used"]
    ref = stats.wilcoxon(after, before)
    assert r["p_value"] == pytest.approx(ref.pvalue)


def test_paired_needs_three_students():
    assert "error" in T.paired_comparison([1, 2], [3, 4])


def test_harder_simulated_rattrapage_lowers_scores(responses):
    """Rattrapage 2 is harder by design: the paired test should see a drop."""
    totals = quiz_totals(responses)
    ids = totals.loc[totals["quiz_title"] == "Rattrapage 2 – Intégrales", "quiz_id"].unique().tolist()
    r = T.original_vs_rattrapage(totals, ids)
    assert r["original_title"] == "Quiz 6 – Intégrales"
    assert r["ci"]["estimate"] < 0 and r["p_value"] < 0.05


# ---------------------------------------------------------------- trends

def test_linear_trend_matches_linregress():
    x = np.arange(1, 9)
    y = 10 + 0.5 * x + np.random.default_rng(0).normal(0, 0.3, 8)
    r = trends.linear_trend(x, y)
    ref = stats.linregress(x, y)
    assert r["slope"] == pytest.approx(ref.slope)
    t = stats.t.ppf(0.975, 6)
    assert r["slope_low"] == pytest.approx(ref.slope - t * ref.stderr)
    assert r["slope_low"] > 0


def test_at_risk_rules():
    rows = []
    for code, scores in {"risk": [12, 11, 8, 7], "past": [8, 7, 12, 13], "ok": [9, 12, 8, 14]}.items():
        for i, s in enumerate(scores):
            rows.append({"student_code": code, "class_name": "A", "quiz_date": f"2026-09-0{i + 1}", "score20": s})
    out = {r["student_code"]: r for r in trends.at_risk(pd.DataFrame(rows))}
    assert out["risk"]["current"] and out["risk"]["status"] == "à risque"
    assert not out["past"]["current"]
    assert "ok" not in out


def test_ols_matches_lstsq():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(50, 2))
    y = 1 + X @ np.array([2.0, -1.0]) + rng.normal(0, 0.5, 50)
    r = trends.ols(X, y, ["x1", "x2"])
    beta = np.linalg.lstsq(np.column_stack([np.ones(50), X]), y, rcond=None)[0]
    assert [c["estimate"] for c in r["coefficients"]] == pytest.approx(beta.tolist())
    assert 0 < r["r2"] <= 1 and r["loo_rmse"] >= r["rmse"]


def test_simulated_trends(responses):
    """12B has the strongest simulated learning trend."""
    totals = quiz_totals(filter_responses(responses, kind="original"))
    by_class = {c["class_name"]: c for c in trends.class_trends(totals)}
    assert by_class["12B"]["fit"]["slope"] > by_class["12A"]["fit"]["slope"]
    assert by_class["12B"]["fit"]["slope_low"] > 0
    corr = trends.correlation_matrix(totals)
    assert len(corr["titles"]) == 8
    pred = trends.predict_term_average(totals)
    assert pred["r2"] > 0.5
