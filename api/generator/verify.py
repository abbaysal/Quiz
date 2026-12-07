"""Independent checks of every computed answer, and the "clean answer" and
difficulty comparisons.

Why check again? tasks.py computes answers with SymPy; a bug there, or a
corner case SymPy mishandles, must not reach the students. So each answer is
checked by a DIFFERENT route: substituting solutions back, differentiating a
primitive, numerical differentiation and integration (mpmath), brute-force
summation, scipy's binomial law, test points for inequalities. A variant is
kept only if every check passes.
"""

from __future__ import annotations

import math
import random
from fractions import Fraction

import mpmath
import sympy as sp
from scipy import stats

from .tasks import Context, Result, TaskError
from .templates import Template

mpmath.mp.dps = 40
TOL = 1e-8
TEST_POINTS = [-3.7, -2.3, -1.4, -0.6, 0.3, 0.8, 1.3, 2.1, 2.9, 4.4, 6.2]


class VerificationError(ValueError):
    pass


def _num(f, x, point):
    """Numerical value of f at a point (mpmath, high precision), or None."""
    try:
        v = complex(sp.N(f.subs(x, sp.nsimplify(point)), 30))
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if not math.isfinite(v.real) or abs(v.imag) > 1e-12:
        return None
    return v.real


def _close(a, b, tol=TOL) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def _fn(f, x):
    lam = sp.lambdify(x, f, modules="mpmath")

    def g(t):
        v = lam(mpmath.mpf(t))
        if isinstance(v, mpmath.mpc):
            if abs(v.imag) > 1e-20:
                raise ValueError("complex")
            v = v.real
        return v
    return g


def _points_in(dom: sp.Interval):
    pts = [p for p in TEST_POINTS if dom.contains(sp.nsimplify(p)) == sp.true]
    if dom.inf.is_finite and dom.sup.is_finite:
        lo, hi = float(dom.inf), float(dom.sup)
        pts += [lo + (hi - lo) * k / 7 for k in range(1, 7)]
    return pts


def _deriv_matches(f, d, x, points, minimum=2) -> bool:
    g, ok = _fn(f, x), 0
    for p in points:
        try:
            numeric = float(mpmath.diff(g, p))
        except (ValueError, ZeroDivisionError, TypeError):
            continue
        exact = _num(d, x, p)
        if exact is None:
            continue
        if not _close(numeric, exact, 1e-6):
            return False
        ok += 1
    return ok >= minimum


# --------------------------------------------------------------------------
# Per-task checks
# --------------------------------------------------------------------------

def check(t: Template, values: dict, task: dict, r: Result) -> None:
    """Raise VerificationError if the answer does not pass its independent check."""
    c = Context(t, values)
    kind = task["type"]
    if kind == "none":
        return
    try:
        CHECKS[kind](c, task, r)
    except VerificationError:
        raise
    except (TaskError, Exception) as exc:
        raise VerificationError(f"Vérification impossible ({exc.__class__.__name__}).") from None


def _evaluate(c, task, r):
    e = c.expr(task["expr"])
    if task.get("at") not in (None, ""):
        x = c.var(task)
        e = e.subs(x, c.expr(task["at"]))
    if not _close(float(sp.N(e, 30)), float(sp.N(r.answer, 30))):
        raise VerificationError("Valeur incorrecte.")


def _transform(c, task, r):
    x = c.var(task)
    e = c.expr(task["expr"])
    if sp.simplify(e - r.answer) != 0:
        raise VerificationError("Expression transformée non équivalente.")
    for p in TEST_POINTS[:5]:
        if not _close(_num(e, x, p), _num(r.answer, x, p)):
            raise VerificationError("Expression transformée non équivalente (test numérique).")


def _derivative(c, task, r):
    x = c.var(task)
    f = c.expr(task["expr"])
    d = sp.diff(f, x)
    if task.get("at") not in (None, ""):
        a = float(sp.N(c.expr(task["at"])))
        if not _close(float(mpmath.diff(_fn(f, x), a)), float(sp.N(r.answer)), 1e-6):
            raise VerificationError("Nombre dérivé incorrect.")
        return
    if not _deriv_matches(f, r.answer, x, TEST_POINTS):
        raise VerificationError("Dérivée incorrecte (test numérique).")
    if sp.simplify(d - r.answer) != 0:
        raise VerificationError("Dérivée incorrecte.")


def _tangent(c, task, r):
    x = c.var(task)
    f = c.expr(task["expr"])
    a = float(sp.N(c.expr(task["at"])))
    y = r.answer
    if not _close(_num(y, x, a), _num(f, x, a)):
        raise VerificationError("La tangente ne passe pas par le point.")
    slope = float(sp.N(sp.diff(y, x)))
    if not _close(slope, float(mpmath.diff(_fn(f, x), a)), 1e-6):
        raise VerificationError("Coefficient directeur incorrect.")


def _extremum(c, task, r):
    x = c.var(task)
    f = c.expr(task["expr"])
    g = _fn(f, x)
    for p, nature, value in r.answer:
        pf = float(sp.N(p))
        if abs(float(mpmath.diff(g, pf))) > 1e-6:
            raise VerificationError("La dérivée ne s'annule pas au point annoncé.")
        if not _close(float(g(pf)), float(sp.N(value))):
            raise VerificationError("Valeur de l'extremum incorrecte.")
        h = 1e-3
        left, right, mid = float(g(pf - h)), float(g(pf + h)), float(g(pf))
        if nature == "maximum" and not (left < mid and right < mid):
            raise VerificationError("Ce n'est pas un maximum.")
        if nature == "minimum" and not (left > mid and right > mid):
            raise VerificationError("Ce n'est pas un minimum.")


def _solve_equation(c, task, r):
    x = c.var(task)
    g = sp.simplify(c.expr(task["lhs"]) - c.expr(task.get("rhs") or "0"))
    dom = c.domain(task, g)
    for s in r.answer:
        if sp.simplify(g.subs(x, s)) != 0 or dom.contains(s) != sp.true:
            raise VerificationError("Une solution annoncée ne vérifie pas l'équation.")
    # No missing solution: exact root count for polynomials (Sturm), sign
    # changes on a fine grid otherwise.
    if g.is_polynomial(x):
        # Every announced solution satisfies the equation (checked above), so
        # it is enough that the number of distinct real roots in the domain,
        # computed exactly by real_roots, is the number announced.
        roots = {s for s in sp.real_roots(sp.Poly(g, x)) if dom.contains(s) == sp.true}
        if len(roots) != len(r.answer):
            raise VerificationError("Nombre de solutions incorrect.")
        return
    lo = float(dom.inf) if dom.inf.is_finite else -50.0
    hi = float(dom.sup) if dom.sup.is_finite else 50.0
    fn, prev, sols = _fn(g, x), None, [float(sp.N(s)) for s in r.answer]
    for k in range(2001):
        t = lo + (hi - lo) * k / 2000
        try:
            v = float(fn(t))
        except (ValueError, ZeroDivisionError, TypeError):
            prev = None
            continue
        if prev is not None and prev[1] * v < 0 and not any(prev[0] - 1e-9 <= s <= t + 1e-9 for s in sols):
            raise VerificationError("Une solution semble manquer.")
        prev = (t, v)


def _pieces(sol) -> list[tuple[float, float, bool, bool]]:
    """A union of intervals as floats (lo, hi, lo_closed, hi_closed), to test
    membership quickly (SymPy's contains() is slow)."""
    if sol is sp.S.EmptySet:
        return []
    if sol is sp.S.Reals:
        return [(-math.inf, math.inf, False, False)]
    items = sol.args if isinstance(sol, sp.Union) else (sol,)
    out = []
    for it in items:
        if isinstance(it, sp.FiniteSet):  # isolated points: measure zero, skip
            continue
        if not isinstance(it, sp.Interval):
            raise VerificationError("Ensemble solution inattendu.")
        out.append((float(it.inf), float(it.sup), not it.left_open, not it.right_open))
    return out


def _member(pieces, t: float) -> bool:
    return any((lo < t or (lc and lo == t)) and (t < hi or (hc and t == hi)) for lo, hi, lc, hc in pieces)


def _solve_inequality(c, task, r):
    x = c.var(task)
    op = task.get("op") or ">"
    g = sp.simplify(c.expr(task["lhs"]) - c.expr(task.get("rhs") or "0"))
    dom = c.domain(task, g)
    fn = _fn(g, x)
    rng = random.Random(0)
    lo = float(dom.inf) if dom.inf.is_finite else -30.0
    hi = float(dom.sup) if dom.sup.is_finite else 30.0
    pieces = _pieces(r.answer)
    tested = 0
    for _ in range(300):
        t = rng.uniform(lo, hi)
        try:
            v = float(fn(t))
        except (ValueError, ZeroDivisionError, TypeError):
            continue
        if abs(v) < 1e-9:
            continue
        truth = {"<": v < 0, "<=": v <= 0, ">": v > 0, ">=": v >= 0}[op]
        member = _member(pieces, t)
        if truth != member:
            raise VerificationError("Ensemble solution incorrect (point test).")
        tested += 1
    if tested < 50:
        raise VerificationError("Pas assez de points testables.")


def _limit(c, task, r):
    x = c.var(task)
    f = c.expr(task["expr"])
    to = c.expr(str(task.get("to") or "oo"))
    fn = _fn(f, x)
    if to.is_infinite:
        s = 1 if to == sp.oo else -1
        pts = [s * 10**k for k in (4, 6, 8)]
    else:
        side = -1 if task.get("side") == "-" else 1
        pts = [float(to) + side * 10**-k for k in (5, 7, 9)]
    vals = [float(fn(p)) for p in pts]
    L = r.answer
    if L.is_finite:
        if abs(vals[-1] - float(L)) > 1e-3 * max(1, abs(float(L))):
            raise VerificationError("Limite incorrecte (test numérique).")
    else:
        s = 1 if L == sp.oo else -1
        if not (s * vals[-1] > 1e3 and s * vals[-1] >= s * vals[0]):
            raise VerificationError("Limite infinie incorrecte (test numérique).")


def _integral(c, task, r):
    x = c.var(task)
    f = c.expr(task["expr"])
    if task.get("lower") in (None, "") or task.get("upper") in (None, ""):
        if sp.simplify(sp.diff(r.answer, x) - f) != 0:
            raise VerificationError("La dérivée de la primitive n'est pas la fonction.")
        if not _deriv_matches(r.answer, f, x, TEST_POINTS):
            raise VerificationError("Primitive incorrecte (test numérique).")
        return
    a, b = float(sp.N(c.expr(task["lower"]))), float(sp.N(c.expr(task["upper"])))
    numeric = float(mpmath.quad(_fn(f, x), [a, b]))
    if not _close(numeric, float(sp.N(r.answer, 30)), 1e-7):
        raise VerificationError("Intégrale incorrecte (calcul numérique).")


def _sequence(c, task, r):
    p = int(c.expr(task.get("first_index") or "0"))
    n = int(c.expr(task["index"]))
    u = Fraction(str(c.expr(task["first"])))
    step = Fraction(str(c.expr(task["step"])))
    terms = [u]
    for _ in range(n - p):
        u = u + step if task.get("kind", "arithmetic") == "arithmetic" else u * step
        terms.append(u)
    expected = terms[-1] if (task.get("op") or "term") == "term" else sum(terms)
    if Fraction(str(sp.nsimplify(r.answer))) != expected:
        raise VerificationError("Terme ou somme incorrect (calcul terme à terme).")


def _binomial(c, task, r):
    n, p = int(c.expr(task["n"])), float(c.expr(task["p"]))
    event = task.get("event") or "eq"
    law = stats.binom(n, p)
    if event == "mean":
        expected = law.mean()
    elif event == "variance":
        expected = law.var()
    else:
        k = int(c.expr(task["k"]))
        expected = {"eq": law.pmf(k), "le": law.cdf(k), "lt": law.cdf(k - 1),
                    "ge": law.sf(k - 1), "gt": law.sf(k)}[event]
    if not _close(float(expected), float(r.answer), 1e-9):
        raise VerificationError("Probabilité incorrecte (comparée à scipy).")


def _system(c, task, r):
    unknowns = [c.t.ns.variables[u] for u in task["unknowns"]]
    subs = dict(zip(unknowns, r.answer))
    for text in task["equations"]:
        lhs, rhs = str(text).split("=")
        if sp.simplify((c.expr(lhs) - c.expr(rhs)).subs(subs)) != 0:
            raise VerificationError("La solution ne vérifie pas le système.")


CHECKS = {"evaluate": _evaluate, "transform": _transform, "derivative": _derivative, "tangent": _tangent,
          "extremum": _extremum, "solve_equation": _solve_equation, "solve_inequality": _solve_inequality,
          "limit": _limit, "integral": _integral, "sequence": _sequence, "binomial": _binomial,
          "system": _system}


# --------------------------------------------------------------------------
# Clean answers
# --------------------------------------------------------------------------

ALLOWED_HEADS = (sp.Add, sp.Mul, sp.Pow, sp.log, sp.exp, sp.Rational, sp.Integer, sp.Symbol,
                 sp.core.numbers.Exp1, sp.core.numbers.Pi, sp.core.numbers.NegativeOne,
                 sp.core.numbers.Half, sp.core.numbers.One, sp.core.numbers.Zero)


def clean_problem(r: Result, clean: dict) -> str | None:
    """None if every checked value is "clean", else the reason (French)."""
    if r.rounded:
        return None
    for e in r.checked:
        e = sp.sympify(e)
        if e.has(sp.Float):
            return "valeur décimale non exacte"
        if e.has(sp.I, sp.nan, sp.zoo, sp.Integral, sp.Limit, sp.Derivative):
            return "valeur non calculée exactement"
        exponents = {a.exp for a in e.atoms(sp.Pow)}
        for q in e.atoms(sp.Rational):
            if q in exponents and (q.is_Integer or q == sp.Rational(1, 2) or q == -sp.Rational(1, 2)):
                continue
            if q.q > clean["max_denominator"]:
                return f"dénominateur {q.q} trop grand"
            if abs(q) > clean["max_abs"]:
                return f"nombre {q} trop grand"
        if not e.free_symbols and not e.is_Rational:
            if not clean.get("allow_symbolic"):
                return "valeur irrationnelle"
            if any(not isinstance(node, ALLOWED_HEADS) for node in sp.preorder_traversal(e)):
                return "valeur trop compliquée"
    return None


# --------------------------------------------------------------------------
# Difficulty: size of the numbers, number of steps
# --------------------------------------------------------------------------

def number_size(values: dict, results: list[Result]) -> int:
    """Largest numerator or denominator among the parameters and the answers."""
    size = 1
    items = list(values.values())
    for r in results:
        items += [sp.sympify(e) for e in r.checked]
    for e in items:
        for q in sp.sympify(e).atoms(sp.Rational):
            size = max(size, abs(int(q.p)), int(q.q))
    return size


def step_count(results: list[Result]) -> int:
    return sum(len(r.steps) for r in results)
