"""Descriptive statistics and item analysis, checked against hand
calculations, numpy/scipy, and the simulated data (whose truth we know)."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from api.stats import descriptive, items
from api.stats.frames import filter_responses, item_matrix, quiz_totals


# ---------------------------------------------------------------- descriptive

def test_summarize_matches_numpy_and_hand_values():
    x = [4, 8, 10, 12, 15, 16, 19]
    s = descriptive.summarize(x)
    assert s["n"] == 7
    assert s["mean"] == pytest.approx(np.mean(x))
    assert s["sd"] == pytest.approx(np.std(x, ddof=1))
    assert s["median"] == 12
    # Linear-interpolation quartiles (Excel QUARTILE.INC): Q1 = 9, Q3 = 15.5
    assert s["q1"] == pytest.approx(9.0)
    assert s["q3"] == pytest.approx(15.5)
    assert s["min"] == 4 and s["max"] == 19
    assert s["pct_below_10"] == pytest.approx(100 * 2 / 7)


def test_summarize_handles_empty_and_single_values():
    assert descriptive.summarize([])["mean"] is None
    one = descriptive.summarize([12])
    assert one["mean"] == 12 and one["sd"] is None


def test_zscores_flag_outliers():
    df = pd.DataFrame({
        "student_code": [f"S{i}" for i in range(12)],
        "class_name": ["A"] * 12, "quiz_title": ["Q"] * 12,
        "score20": [12, 13, 12, 14, 13, 12, 13, 14, 12, 13, 13, 1],
    })
    flagged = descriptive.zscores(df, ["class_name"])
    codes = [r["student_code"] for r in flagged]
    assert codes == ["S11"]
    x = df["score20"].to_numpy(float)
    assert flagged[0]["z"] == pytest.approx((1 - x.mean()) / x.std(ddof=1))


def test_quiz_totals_rescale_to_20():
    r = pd.DataFrame({
        "student_id": [1, 1], "student_code": ["a", "a"], "class_id": [1, 1], "class_name": ["A", "A"],
        "quiz_id": [1, 1], "quiz_title": ["Q", "Q"], "quiz_date": ["2026-09-01"] * 2,
        "quiz_kind": ["original"] * 2, "original_quiz_id": [None, None],
        "question_id": [1, 2], "position": [1, 2], "label": ["Q1", "Q2"], "topic": ["t", "t"],
        "max_points": [4.0, 6.0], "score": [3.0, 2.0],
    })
    t = quiz_totals(r)
    assert t["score20"].iloc[0] == pytest.approx(5 / 10 * 20)


# ---------------------------------------------------------------- items

def test_cronbach_alpha_matches_formula():
    rng = np.random.default_rng(1)
    ability = rng.normal(size=200)
    m = pd.DataFrame({f"Q{i}": ability + rng.normal(scale=1.0, size=200) for i in range(5)})
    k = m.shape[1]
    expected = k / (k - 1) * (1 - m.var(ddof=1).sum() / m.sum(axis=1).var(ddof=1))
    assert items.cronbach_alpha(m) == pytest.approx(expected)
    # Five parallel items with reliability 0.5 each: Spearman-Brown gives 5*0.5/(1+4*0.5) = 0.833
    assert items.cronbach_alpha(m) == pytest.approx(0.833, abs=0.05)


def test_alpha_known_small_example():
    # Classic textbook example (3 items, 5 persons); value computed by hand.
    m = pd.DataFrame({"a": [1, 2, 3, 4, 5], "b": [2, 2, 3, 5, 5], "c": [1, 3, 3, 4, 4]})
    item_var = m.var(ddof=1).sum()      # 2.5 + 2.3 + 1.3 = 6.1
    total_var = m.sum(axis=1).var(ddof=1)  # totals 4,7,9,13,14 -> 17.3
    assert items.cronbach_alpha(m) == pytest.approx(1.5 * (1 - item_var / total_var))


def test_difficulty_and_discrimination():
    # Q1 follows the total (discriminates), Q2 is identical for everybody.
    rest = np.arange(30)
    m = pd.DataFrame({"Q1": (rest > 14).astype(float) * 4, "Q2": np.full(30, 2.0), "Q3": rest / 29 * 4})
    maxp = pd.Series({"Q1": 4.0, "Q2": 4.0, "Q3": 4.0})
    p = items.difficulty_index(m, maxp)
    assert p["Q2"] == pytest.approx(0.5)
    d = items.discrimination_index(m, maxp)
    assert d["Q1"] > 0.8
    assert d["Q2"] == pytest.approx(0.0)


def test_corrected_item_total_matches_pearson():
    rng = np.random.default_rng(3)
    m = pd.DataFrame(rng.integers(0, 5, size=(40, 4)).astype(float), columns=list("abcd"))
    r = items.corrected_item_total(m)
    rest = m.drop(columns="a").sum(axis=1)
    assert r["a"] == pytest.approx(stats.pearsonr(m["a"], rest)[0])


def test_bad_simulated_question_is_flagged(responses):
    """Quiz 5 Q3 is pure noise in the simulator: low D, flagged."""
    quiz = filter_responses(responses, quiz_title="Quiz 5 – Logarithme")
    matrix, maxp, topics = item_matrix(quiz)
    result = items.item_analysis(matrix, maxp, topics)
    by_label = {i["label"]: i for i in result["items"]}
    assert by_label["Q3"]["weak"]
    assert by_label["Q3"]["D"] < 0.2
    good = [i for i in result["items"] if i["label"] != "Q3"]
    assert np.mean([i["D"] for i in good]) > 0.25


def test_weakest_topics_are_the_hardest_simulated_topics(responses):
    """'intégrales' is the hardest topic in the simulator."""
    r = filter_responses(responses, kind="original")
    out = items.weakest_topics(r)
    assert len(out["topics"]) == 3
    assert out["topics"][0]["topic"] == "intégrales"
    rates = [t["rate"] for t in out["all_topics"]]
    assert rates == sorted(rates)
    for t in out["topics"]:
        assert t["low"] <= t["rate"] <= t["high"]
        assert len(t["questions"]) <= 3
