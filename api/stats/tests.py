"""Hypothesis tests. Every result reports: the test statistic, the p-value,
an effect size, and a 95% confidence interval, plus the assumption checks.

Decision rule used everywhere: if Shapiro–Wilk rejects normality (p < 0.05)
in any group (or for the paired differences), we switch to the rank-based
test (Mann–Whitney, Kruskal–Wallis, Wilcoxon). Bootstrap confidence
intervals use a fixed seed so results are reproducible.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

from .frames import clean_number

ALPHA = 0.05          # significance level
N_BOOT = 2000         # bootstrap resamples
SEED = 12345          # fixed seed: same data -> same confidence interval


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def shapiro_check(values, name: str) -> dict:
    """Shapiro–Wilk normality test. H0: the data come from a normal law.

    With fewer than 3 values the test cannot run; we then treat normality as
    "not verifiable" and prefer the rank-based test.
    """
    x = np.asarray(values, dtype=float)
    if len(x) < 3 or np.ptp(x) == 0:
        return {"name": f"Normalité (Shapiro–Wilk) – {name}", "statistic": None,
                "p_value": None, "ok": False, "note": "non vérifiable (trop peu de valeurs)"}
    w, p = stats.shapiro(x)
    return {"name": f"Normalité (Shapiro–Wilk) – {name}", "statistic": clean_number(w),
            "p_value": clean_number(p), "ok": bool(p >= ALPHA)}


def group_summary(name: str, x) -> dict:
    """n, mean, sd, median and the 95% CI of the mean: mean ± t(0.975, n-1)·sd/√n."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    out = {"name": name, "n": int(n), "mean": clean_number(x.mean()) if n else None,
           "sd": clean_number(x.std(ddof=1)) if n > 1 else None,
           "median": clean_number(np.median(x)) if n else None, "ci_low": None, "ci_high": None}
    if n > 1:
        half = stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n)
        out["ci_low"], out["ci_high"] = clean_number(x.mean() - half), clean_number(x.mean() + half)
    return out


def bootstrap_ci(func, samples: list[np.ndarray], n_boot: int = N_BOOT, level: float = 0.95):
    """Percentile bootstrap CI: resample each sample with replacement, recompute
    the statistic, take the 2.5% and 97.5% quantiles of the results."""
    rng = np.random.default_rng(SEED)
    values = []
    for _ in range(n_boot):
        resampled = [s[rng.integers(0, len(s), len(s))] for s in samples]
        v = func(*resampled)
        if v is not None and np.isfinite(v):
            values.append(v)
    if not values:
        return None, None
    lo, hi = np.percentile(values, [100 * (1 - level) / 2, 100 * (1 + level) / 2])
    return float(lo), float(hi)


def p_text(p: float | None) -> str:
    if p is None:
        return "p non calculable"
    return "p < 0,001" if p < 0.001 else f"p = {p:.3f}".replace(".", ",")


def magnitude_d(d: float) -> str:
    """Cohen's conventional labels for |d| (only a rough guide)."""
    a = abs(d)
    if a < 0.2:
        return "négligeable"
    if a < 0.5:
        return "petit"
    if a < 0.8:
        return "moyen"
    return "grand"


# --------------------------------------------------------------------------
# Two independent groups: Welch t-test, or Mann–Whitney
# --------------------------------------------------------------------------

def cohens_d(a: np.ndarray, b: np.ndarray) -> float:
    """d = (mean_a - mean_b) / pooled SD, pooled SD = sqrt(((na-1)sa² + (nb-1)sb²)/(na+nb-2))."""
    na, nb = len(a), len(b)
    sp = math.sqrt(((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2))
    return float((a.mean() - b.mean()) / sp) if sp > 0 else 0.0


def d_ci(d: float, na: int, nb: int) -> tuple[float, float]:
    """Approximate 95% CI for d: d ± 1.96 * sqrt((na+nb)/(na nb) + d²/(2(na+nb)))."""
    se = math.sqrt((na + nb) / (na * nb) + d * d / (2 * (na + nb)))
    return d - 1.96 * se, d + 1.96 * se


def hodges_lehmann(a: np.ndarray, b: np.ndarray) -> float:
    """Median of all pairwise differences a_i - b_j (robust "shift" estimate)."""
    return float(np.median(np.subtract.outer(a, b)))


def compare_two_groups(a, b, name_a: str, name_b: str) -> dict:
    """Welch t-test (unequal variances allowed), or Mann–Whitney U if a
    sample does not look normal."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    checks = [shapiro_check(a, name_a), shapiro_check(b, name_b)]
    normal = all(c["ok"] for c in checks)
    groups = [group_summary(name_a, a), group_summary(name_b, b)]

    if normal:
        res = stats.ttest_ind(a, b, equal_var=False)
        ci = res.confidence_interval(0.95)
        d = cohens_d(a, b)
        d_lo, d_hi = d_ci(d, len(a), len(b))
        diff = a.mean() - b.mean()
        result = {
            "test": "Test t de Welch", "statistic_name": "t",
            "statistic": clean_number(res.statistic), "df": clean_number(res.df),
            "p_value": clean_number(res.pvalue),
            "effect_size": {"name": "d de Cohen", "value": clean_number(d),
                            "ci": [clean_number(d_lo), clean_number(d_hi)], "magnitude": magnitude_d(d)},
            "ci": {"label": f"Différence des moyennes {name_a} − {name_b} (pts /20)",
                   "estimate": clean_number(diff), "low": clean_number(ci.low), "high": clean_number(ci.high)},
            "fallback_used": False,
        }
    else:
        res = stats.mannwhitneyu(a, b, alternative="two-sided")
        # Rank-biserial correlation r = 2 U_a / (na nb) - 1, from -1 to 1:
        # P(a > b) - P(a < b) for a random pair.
        r = 2 * res.statistic / (len(a) * len(b)) - 1
        r_lo, r_hi = bootstrap_ci(lambda x, y: 2 * stats.mannwhitneyu(x, y).statistic / (len(x) * len(y)) - 1, [a, b])
        hl = hodges_lehmann(a, b)
        hl_lo, hl_hi = bootstrap_ci(hodges_lehmann, [a, b])
        result = {
            "test": "Test de Mann–Whitney", "statistic_name": "U",
            "statistic": clean_number(res.statistic), "df": None,
            "p_value": clean_number(res.pvalue),
            "effect_size": {"name": "corrélation bisériale de rang r", "value": clean_number(r),
                            "ci": [clean_number(r_lo), clean_number(r_hi)], "magnitude": None},
            "ci": {"label": f"Décalage de Hodges–Lehmann {name_a} − {name_b} (pts /20, IC bootstrap)",
                   "estimate": clean_number(hl), "low": clean_number(hl_lo), "high": clean_number(hl_hi)},
            "fallback_used": True,
        }
    result["groups"] = groups
    result["assumptions"] = checks
    result["conclusion"] = _two_group_sentence(result, name_a, name_b)
    return result


def _two_group_sentence(r: dict, name_a: str, name_b: str) -> str:
    est = r["ci"]["estimate"]
    sig = r["p_value"] is not None and r["p_value"] < ALPHA
    direction = f"{name_a} est au-dessus de {name_b}" if est > 0 else f"{name_a} est en dessous de {name_b}"
    if sig:
        return (f"Différence significative ({p_text(r['p_value'])}) : {direction} de {fmt(abs(est))} pt "
                f"(IC 95 % : {fmt(r['ci']['low'])} à {fmt(r['ci']['high'])}).")
    return (f"Pas de différence significative ({p_text(r['p_value'])}). L'écart observé est de {fmt(est)} pt, "
            f"et l'IC 95 % ({fmt(r['ci']['low'])} à {fmt(r['ci']['high'])}) contient 0.")


def fmt(x: float | None, digits: int = 1) -> str:
    """French number formatting with a decimal comma."""
    if x is None:
        return "–"
    return f"{x:.{digits}f}".replace(".", ",")


# --------------------------------------------------------------------------
# Three or more groups: one-way ANOVA + Tukey HSD, or Kruskal–Wallis
# --------------------------------------------------------------------------

def eta_squared(*groups) -> float:
    """eta² = SS_between / SS_total: share of the variance explained by the group."""
    allx = np.concatenate(groups)
    grand = allx.mean()
    ss_total = ((allx - grand) ** 2).sum()
    ss_between = sum(len(g) * (g.mean() - grand) ** 2 for g in groups)
    return float(ss_between / ss_total) if ss_total > 0 else 0.0


def holm(pvalues: list[float]) -> list[float]:
    """Holm's step-down correction for multiple comparisons."""
    m = len(pvalues)
    order = np.argsort(pvalues)
    adjusted = np.empty(m)
    running = 0.0
    for rank, idx in enumerate(order):
        running = max(running, (m - rank) * pvalues[idx])
        adjusted[idx] = min(1.0, running)
    return adjusted.tolist()


def compare_many_groups(groups: dict[str, np.ndarray]) -> dict:
    """One-way ANOVA with Tukey HSD post-hoc tests, or Kruskal–Wallis with
    pairwise Mann–Whitney tests (Holm-corrected) if normality fails."""
    names = list(groups)
    arrays = [np.asarray(groups[n], dtype=float) for n in names]
    checks = [shapiro_check(arr, n) for n, arr in zip(names, arrays)]
    lev = stats.levene(*arrays, center="median")  # Brown–Forsythe variant
    checks.append({"name": "Égalité des variances (Levene)", "statistic": clean_number(lev.statistic),
                   "p_value": clean_number(lev.pvalue), "ok": bool(lev.pvalue >= ALPHA)})
    normal = all(c["ok"] for c in checks[:-1])
    n_total = sum(len(a) for a in arrays)
    posthoc = []

    if normal:
        res = stats.f_oneway(*arrays)
        eta2 = eta_squared(*arrays)
        e_lo, e_hi = bootstrap_ci(eta_squared, arrays)
        tukey = stats.tukey_hsd(*arrays)
        tci = tukey.confidence_interval(0.95)
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                posthoc.append({
                    "pair": f"{names[i]} − {names[j]}",
                    "difference": clean_number(tukey.statistic[i, j]),
                    "low": clean_number(tci.low[i, j]), "high": clean_number(tci.high[i, j]),
                    "p_value": clean_number(tukey.pvalue[i, j]), "method": "Tukey HSD",
                })
        result = {
            "test": "ANOVA à un facteur", "statistic_name": "F",
            "statistic": clean_number(res.statistic),
            "df": [len(arrays) - 1, n_total - len(arrays)],
            "p_value": clean_number(res.pvalue),
            "effect_size": {"name": "η² (êta carré)", "value": clean_number(eta2),
                            "ci": [clean_number(e_lo), clean_number(e_hi)], "magnitude": None},
            "fallback_used": False,
        }
    else:
        res = stats.kruskal(*arrays)
        eps2 = float(res.statistic / (n_total - 1))  # epsilon² = H / (n - 1)
        e_lo, e_hi = bootstrap_ci(lambda *g: stats.kruskal(*g).statistic / (sum(map(len, g)) - 1), arrays)
        raw = []
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                mw = stats.mannwhitneyu(arrays[i], arrays[j], alternative="two-sided")
                hl = hodges_lehmann(arrays[i], arrays[j])
                lo, hi = bootstrap_ci(hodges_lehmann, [arrays[i], arrays[j]], n_boot=1000)
                raw.append(mw.pvalue)
                posthoc.append({"pair": f"{names[i]} − {names[j]}", "difference": clean_number(hl),
                                "low": clean_number(lo), "high": clean_number(hi),
                                "method": "Mann–Whitney (Holm)"})
        for row, p_adj in zip(posthoc, holm(raw)):
            row["p_value"] = clean_number(p_adj)
        result = {
            "test": "Test de Kruskal–Wallis", "statistic_name": "H",
            "statistic": clean_number(res.statistic), "df": [len(arrays) - 1],
            "p_value": clean_number(res.pvalue),
            "effect_size": {"name": "ε² (epsilon carré)", "value": clean_number(eps2),
                            "ci": [clean_number(e_lo), clean_number(e_hi)], "magnitude": None},
            "fallback_used": True,
        }

    # The CI reported for the global test: difference between the best and the
    # worst group, taken from the post-hoc comparisons.
    biggest = max(posthoc, key=lambda r: abs(r["difference"] or 0))
    result["ci"] = {"label": f"Plus grand écart : {biggest['pair']} (pts /20)",
                    "estimate": biggest["difference"], "low": biggest["low"], "high": biggest["high"]}
    result["groups"] = [group_summary(n, a) for n, a in zip(names, arrays)]
    result["assumptions"] = checks
    result["posthoc"] = posthoc
    if not checks[-1]["ok"]:
        result["warning"] = "Les variances diffèrent entre classes (Levene) : interpréter avec prudence."
    sig = result["p_value"] is not None and result["p_value"] < ALPHA
    sig_pairs = [r["pair"] for r in posthoc if r["p_value"] is not None and r["p_value"] < ALPHA]
    if sig:
        result["conclusion"] = (f"Les classes diffèrent ({p_text(result['p_value'])}). "
                                + (f"Écarts significatifs : {', '.join(sig_pairs)}." if sig_pairs
                                   else "Aucune paire ne ressort individuellement après correction."))
    else:
        result["conclusion"] = f"Pas de différence significative entre les classes ({p_text(result['p_value'])})."
    return result


def compare_classes(totals_quiz: pd.DataFrame) -> dict:
    """Compare the classes on one quiz: 2 classes -> Welch / Mann–Whitney,
    3+ classes -> ANOVA + Tukey / Kruskal–Wallis."""
    groups = {name: g["score20"].to_numpy(float) for name, g in totals_quiz.groupby("class_name")}
    groups = {k: v for k, v in groups.items() if len(v) >= 2}
    if len(groups) < 2:
        return {"error": "Il faut au moins deux classes ayant passé ce quiz."}
    if len(groups) == 2:
        (na, a), (nb, b) = groups.items()
        return compare_two_groups(a, b, na, nb)
    return compare_many_groups(groups)


# --------------------------------------------------------------------------
# Topic x class error rates: chi-square test of independence
# --------------------------------------------------------------------------

def error_table(responses: pd.DataFrame, threshold: float = 0.5) -> pd.DataFrame:
    """Mark each answer as an error when the student got less than `threshold`
    of the points, then count errors per class x topic."""
    r = responses.copy()
    r["error"] = (r["score"] / r["max_points"]) < threshold
    return r


def cramers_v(table: np.ndarray) -> float:
    """Cramér's V = sqrt(chi² / (n * (min(rows, cols) - 1))), between 0 and 1."""
    chi2 = stats.chi2_contingency(table, correction=False)[0]
    n = table.sum()
    k = min(table.shape) - 1
    return float(math.sqrt(chi2 / (n * k))) if n > 0 and k > 0 else 0.0


def topic_class_chi2(responses: pd.DataFrame, threshold: float = 0.5) -> dict:
    """Is the distribution of errors across topics the same in every class?

    Table: rows = classes, columns = topics, cells = number of errors.
    H0: topic and class are independent (each class's errors are spread over
    the topics in the same proportions).
    """
    r = error_table(responses, threshold)
    errors = r[r["error"]]
    table = pd.crosstab(errors["class_name"], errors["topic"])
    table = table.loc[:, table.sum(axis=0) > 0]
    if table.shape[0] < 2 or table.shape[1] < 2:
        return {"error": "Il faut au moins deux classes et deux thèmes avec des erreurs."}

    chi2, p, dof, expected = stats.chi2_contingency(table.values, correction=False)
    n = table.values.sum()
    v = cramers_v(table.values)

    # Cluster bootstrap over students: the answers of one student are not
    # independent, so we resample whole students (within each class).
    rng = np.random.default_rng(SEED)
    by_student = {sid: g for sid, g in errors.groupby("student_id")}
    students_by_class = {c: g["student_id"].unique() for c, g in r.groupby("class_name")}
    boot = []
    for _ in range(500):
        parts = []
        for c, ids in students_by_class.items():
            pick = rng.choice(ids, len(ids), replace=True)
            parts.extend(by_student[s] for s in pick if s in by_student)
        if not parts:
            continue
        sample = pd.concat(parts)
        t = pd.crosstab(sample["class_name"], sample["topic"]).reindex(
            index=table.index, columns=table.columns, fill_value=0)
        t = t.loc[t.sum(axis=1) > 0, t.sum(axis=0) > 0]
        if t.shape[0] >= 2 and t.shape[1] >= 2:
            boot.append(cramers_v(t.values))
    v_lo, v_hi = (np.percentile(boot, [2.5, 97.5]) if boot else (None, None))

    # Adjusted standardized residuals: which cells are far from independence.
    row_p = table.values.sum(axis=1, keepdims=True) / n
    col_p = table.values.sum(axis=0, keepdims=True) / n
    adj_res = (table.values - expected) / np.sqrt(expected * (1 - row_p) * (1 - col_p))

    # Error rates (errors / answers) for display.
    attempts = pd.crosstab(r["class_name"], r["topic"]).reindex(index=table.index, columns=table.columns)
    rates = table / attempts

    small = int((expected < 5).sum())
    checks = [{"name": "Effectifs attendus ≥ 5", "statistic": clean_number(expected.min()),
               "p_value": None, "ok": small == 0,
               "note": f"{small} case(s) sous 5" if small else "toutes les cases ≥ 5"},
              {"name": "Indépendance des réponses", "statistic": None, "p_value": None, "ok": False,
               "note": "les réponses d'un même élève sont liées : IC de V calculé par bootstrap par élève"}]
    sig = p < ALPHA
    return {
        "test": "Test du khi-deux d'indépendance", "statistic_name": "χ²",
        "statistic": clean_number(chi2), "df": int(dof), "p_value": clean_number(p),
        "effect_size": {"name": "V de Cramér", "value": clean_number(v),
                        "ci": [clean_number(v_lo), clean_number(v_hi)], "magnitude": None},
        "ci": {"label": "V de Cramér (IC bootstrap par élève)", "estimate": clean_number(v),
               "low": clean_number(v_lo), "high": clean_number(v_hi)},
        "classes": table.index.tolist(),
        "topics": table.columns.tolist(),
        "errors": table.values.tolist(),
        "error_rates": [[clean_number(x) for x in row] for row in rates.values],
        "residuals": [[clean_number(x) for x in row] for row in adj_res],
        "assumptions": checks,
        "threshold": threshold,
        "fallback_used": False,
        "conclusion": (f"La répartition des erreurs par thème dépend de la classe ({p_text(p)}, V = {fmt(v, 2)})."
                       if sig else
                       f"Pas de différence significative de profil d'erreurs entre classes ({p_text(p)})."),
    }


# --------------------------------------------------------------------------
# Original vs rattrapage, same students: paired t-test or Wilcoxon
# --------------------------------------------------------------------------

def walsh_median(d: np.ndarray) -> float:
    """Hodges–Lehmann pseudo-median: median of all averages (d_i + d_j)/2, i <= j."""
    i, j = np.triu_indices(len(d))
    return float(np.median((d[i] + d[j]) / 2))


def paired_comparison(before, after, name_before: str = "original",
                      name_after: str = "rattrapage") -> dict:
    """Compare the same students on two quizzes (after - before)."""
    before = np.asarray(before, dtype=float)
    after = np.asarray(after, dtype=float)
    diff = after - before
    n = len(diff)
    if n < 3:
        return {"error": "Il faut au moins 3 élèves ayant passé les deux quiz."}
    checks = [shapiro_check(diff, "différences")]
    groups = [group_summary(name_before, before), group_summary(name_after, after)]

    if checks[0]["ok"]:
        res = stats.ttest_rel(after, before)
        ci = res.confidence_interval(0.95)
        sd = diff.std(ddof=1)
        dz = float(diff.mean() / sd) if sd > 0 else 0.0  # Cohen's d_z
        se = math.sqrt(1 / n + dz * dz / (2 * n))
        result = {
            "test": "Test t apparié", "statistic_name": "t",
            "statistic": clean_number(res.statistic), "df": n - 1,
            "p_value": clean_number(res.pvalue),
            "effect_size": {"name": "d de Cohen (d_z, apparié)", "value": clean_number(dz),
                            "ci": [clean_number(dz - 1.96 * se), clean_number(dz + 1.96 * se)],
                            "magnitude": magnitude_d(dz)},
            "ci": {"label": f"Différence moyenne {name_after} − {name_before} (pts /20)",
                   "estimate": clean_number(diff.mean()), "low": clean_number(ci.low),
                   "high": clean_number(ci.high)},
            "fallback_used": False,
        }
    else:
        res = stats.wilcoxon(after, before, zero_method="wilcox")
        nz = diff[diff != 0]
        ranks = stats.rankdata(np.abs(nz))
        w_plus, w_minus = ranks[nz > 0].sum(), ranks[nz < 0].sum()
        r = float((w_plus - w_minus) / (w_plus + w_minus)) if len(nz) else 0.0
        r_lo, r_hi = bootstrap_ci(_matched_rank_biserial, [diff])
        hl = walsh_median(diff)
        lo, hi = bootstrap_ci(walsh_median, [diff])
        result = {
            "test": "Test de Wilcoxon (rangs signés)", "statistic_name": "W",
            "statistic": clean_number(res.statistic), "df": None,
            "p_value": clean_number(res.pvalue),
            "effect_size": {"name": "corrélation bisériale de rang appariée r", "value": clean_number(r),
                            "ci": [clean_number(r_lo), clean_number(r_hi)], "magnitude": None},
            "ci": {"label": f"Pseudo-médiane des différences {name_after} − {name_before} (pts /20, IC bootstrap)",
                   "estimate": clean_number(hl), "low": clean_number(lo), "high": clean_number(hi)},
            "fallback_used": True,
        }
    result["n_pairs"] = n
    result["groups"] = groups
    result["assumptions"] = checks
    result["differences"] = [clean_number(x) for x in diff]
    est = result["ci"]["estimate"]
    sig = result["p_value"] is not None and result["p_value"] < ALPHA
    word = "progressent" if est > 0 else "baissent"
    result["conclusion"] = (
        (f"Les élèves {word} de {fmt(abs(est))} pt au rattrapage ({p_text(result['p_value'])}, "
         f"IC 95 % : {fmt(result['ci']['low'])} à {fmt(result['ci']['high'])}).")
        if sig else
        f"Pas de changement significatif entre l'original et le rattrapage ({p_text(result['p_value'])}).")
    result["warning"] = ("Attention à la régression vers la moyenne : si seuls les élèves faibles passent "
                         "le rattrapage, une partie de leur « progrès » est attendue même sans apprentissage.")
    return result


def _matched_rank_biserial(d: np.ndarray) -> float | None:
    nz = d[d != 0]
    if len(nz) == 0:
        return None
    ranks = stats.rankdata(np.abs(nz))
    return float((ranks[nz > 0].sum() - ranks[nz < 0].sum()) / ranks.sum())


def original_vs_rattrapage(totals: pd.DataFrame, rattrapage_quiz_ids: list[int]) -> dict:
    """Pair each student's rattrapage score with their score on the linked
    original quiz (same class), and run paired_comparison."""
    ratt = totals[totals["quiz_id"].isin(rattrapage_quiz_ids)]
    if ratt.empty:
        return {"error": "Aucun résultat pour ce rattrapage."}
    orig = totals[totals["quiz_id"].isin(ratt["original_quiz_id"].dropna().astype(int).unique())]
    pairs = ratt.merge(orig, left_on=["student_id", "original_quiz_id"],
                       right_on=["student_id", "quiz_id"], suffixes=("_r", "_o"))
    if pairs.empty:
        return {"error": "Ce rattrapage n'est relié à aucun quiz original (ou aucun élève commun)."}
    result = paired_comparison(pairs["score20_o"].to_numpy(), pairs["score20_r"].to_numpy())
    result["original_title"] = pairs["quiz_title_o"].iloc[0]
    result["rattrapage_title"] = pairs["quiz_title_r"].iloc[0]
    result["pairs"] = [{"student_code": s, "class_name": c, "original": clean_number(o), "rattrapage": clean_number(r)}
                       for s, c, o, r in zip(pairs["student_code_r"], pairs["class_name_r"],
                                             pairs["score20_o"], pairs["score20_r"])]
    return result
