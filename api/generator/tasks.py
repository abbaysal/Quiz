r"""The catalogue of tasks SymPy knows how to solve, with worked solutions.

Each part of a template names ONE task, e.g.
    {"type": "solve_equation", "lhs": "f", "rhs": "0", "var": "x"}
The fields are expressions in the template's parameters, variables and
definitions (read safely by templates.Namespace).

`compute(template, values, task)` returns a Result:
* answer      the SymPy object (number, expression, set, list...)
* answer_text the answer in the text markup (math between $...$)
* steps       the worked solution, one line per step, written by this code
* profile     a structural signature (method used, number of solutions...):
              a variant must have the same profile as the original question,
              so that it has the same type, the same number of steps and the
              same kind of reasoning
* checked     the expressions whose "cleanliness" is checked (verify.py)

The AI never gives an answer: everything here is computed by SymPy.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import sympy as sp

from .latex import SEP, fr, fr_decimal, fr_number, m
from .templates import Template, TemplateError


class TaskError(ValueError):
    """These parameter values give a task SymPy cannot solve cleanly."""


@dataclass
class Result:
    answer: object
    answer_text: str
    steps: list[str]
    profile: tuple
    checked: list = field(default_factory=list)
    rounded: bool = False


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

class Context:
    """Parameter values substituted into the template's expressions."""

    def __init__(self, t: Template, values: dict):
        self.t = t
        self.values = values
        self.subs = {t.ns.params[k]: v for k, v in values.items()}

    def expr(self, text) -> sp.Expr:
        if text is None or str(text).strip() == "":
            raise TemplateError("Champ de calcul manquant.")
        e = self.t.ns.expr(str(text)).subs(self.subs)
        if e.has(sp.zoo, sp.nan):
            raise TaskError("Division par zéro.")
        return e

    def var(self, task) -> sp.Symbol:
        name = task.get("var") or "x"
        if name not in self.t.ns.variables:
            raise TemplateError(f"Variable inconnue « {name} ».")
        return self.t.ns.variables[name]

    def domain(self, task, f: sp.Expr | None = None) -> sp.Interval:
        lo = self.expr(task["lower"]) if task.get("lower") not in (None, "") else -sp.oo
        hi = self.expr(task["upper"]) if task.get("upper") not in (None, "") else sp.oo
        if not (lo < hi):
            raise TaskError("Intervalle vide.")
        # Finite bounds are included, unless f is not defined there (ln x at 0).
        x = self.var(task)

        def defined(b):
            if b.is_infinite:
                return False
            if f is None:
                return True
            v = sp.simplify(f.subs(x, b))
            return bool(v.is_real and v.is_finite)
        return sp.Interval(lo, hi, left_open=not defined(lo), right_open=not defined(hi))


def name_of(task, default="f") -> str:
    text = str(task.get("name") or task.get("expr") or "")
    return text if text.isidentifier() and len(text) <= 3 else default


def kind_of(v) -> str:
    v = sp.nsimplify(v) if isinstance(v, sp.Float) else v
    if v.is_Integer:
        return "entier"
    if v.is_Rational:
        return "fraction"
    if v in (sp.oo, -sp.oo):
        return "infini"
    return "exact"


def nicest(e: sp.Expr, x: sp.Symbol) -> sp.Expr:
    """The most readable equivalent form: expanded for polynomials, else the
    shortest of simplify/factor."""
    if e.is_polynomial(x):
        return sp.expand(e)
    candidates = [e, sp.simplify(e), sp.factor(e)]
    return min(candidates, key=lambda c: (sp.count_ops(c), len(str(c))))


def sign_of(v) -> int:
    v = sp.nsimplify(v)
    if v.is_positive:
        return 1
    if v.is_negative:
        return -1
    if v.is_zero:
        return 0
    f = float(sp.N(v, 30))
    return (f > 0) - (f < 0)


# --------------------------------------------------------------------------
# Tasks
# --------------------------------------------------------------------------

def t_evaluate(c: Context, task) -> Result:
    e = c.expr(task.get("expr"))
    if task.get("at") not in (None, ""):
        x = c.var(task)
        point = c.expr(task["at"])
        name = name_of(task)
        shown = e.subs(x, sp.UnevaluatedExpr(point))
        value = sp.simplify(e.subs(x, point))
        steps = [f"${name}({fr(point)}) = {fr(shown)}$", f"$= {fr(value)}$"]
        text = f"${name}({fr(point)}) = {fr(value)}$"
    else:
        value = sp.simplify(e)
        steps = [f"${fr(value)}$"]
        text = m(value)
    if value.free_symbols:
        raise TaskError("La valeur dépend encore d'une variable.")
    return Result(value, text, steps, ("evaluate", kind_of(value)), [value])


def t_transform(c: Context, task) -> Result:
    x = c.var(task)
    e = c.expr(task.get("expr"))
    form = task.get("form") or "expand"
    if form == "expand":
        r = sp.expand(e)
        n = len(sp.Add.make_args(r))
        steps = [f"On développe : ${fr(e)} = {fr(r)}$"]
    elif form == "factor":
        r = sp.factor(e)
        n = len([f for f in sp.Mul.make_args(r) if f.has(x)])
        steps = [f"On factorise : ${fr(sp.expand(e))} = {fr(r)}$"]
    elif form == "simplify":
        r = sp.simplify(e)
        n = sp.count_ops(r)
        steps = [f"On simplifie : ${fr(e)} = {fr(r)}$"]
    else:
        raise TemplateError(f"Transformation inconnue « {form} ».")
    return Result(r, m(r), steps, ("transform", form, n), [r])


def _derivative_steps(f: sp.Expr, x: sp.Symbol, name: str) -> tuple[list[str], str]:
    """Explain which rule is used, from the structure of f."""
    d = sp.diff(f, x)
    if f.is_polynomial(x):
        return [f"${name}$ est une fonction polynôme, dérivable sur $\\mathbb{{R}}$."], "polynome"
    num, den = sp.fraction(sp.together(f))
    if den.has(x) and num.has(x):
        du, dv = sp.diff(num, x), sp.diff(den, x)
        return [
            f"${name} = \\dfrac{{u}}{{v}}$ avec $u(x) = {fr(num)}$ et $v(x) = {fr(den)}$.",
            f"$u'(x) = {fr(du)}$ et $v'(x) = {fr(dv)}$.",
            f"${name}'(x) = \\dfrac{{u'(x)v(x) - u(x)v'(x)}}{{v(x)^2}} = "
            f"\\dfrac{{{fr(du)} \\times ({fr(den)}) - ({fr(num)}) \\times {fr(dv)}}}{{({fr(den)})^2}}$",
        ], "quotient"
    factors = [a for a in sp.Mul.make_args(f) if a.has(x)]
    if len(factors) >= 2:
        u = factors[0]
        v = sp.Mul(*[a for a in sp.Mul.make_args(f) if a is not u])
        du, dv = sp.diff(u, x), sp.diff(v, x)
        return [
            f"${name} = uv$ avec $u(x) = {fr(u)}$ et $v(x) = {fr(v)}$.",
            f"$u'(x) = {fr(du)}$ et $v'(x) = {fr(dv)}$.",
            f"${name}'(x) = u'(x)v(x) + u(x)v'(x) = {fr(du * v)} + {fr(u * dv)}$",
        ], "produit"
    core = factors[0] if factors else f
    if isinstance(core, sp.exp):
        u = core.args[0]
        return [f"$({fr(core)})' = u'e^{{u}}$ avec $u(x) = {fr(u)}$, $u'(x) = {fr(sp.diff(u, x))}$."], "exp"
    if isinstance(core, sp.log):
        u = core.args[0]
        return [f"$(\\ln u)' = \\dfrac{{u'}}{{u}}$ avec $u(x) = {fr(u)}$, $u'(x) = {fr(sp.diff(u, x))}$."], "ln"
    if isinstance(core, sp.Pow) and core.base.has(x) and not core.exp.has(x):
        u, n = core.base, core.exp
        return [f"$(u^{{n}})' = n\\,u'\\,u^{{n-1}}$ avec $u(x) = {fr(u)}$ et $n = {fr(n)}$."], "puissance"
    return [f"Par les formules de dérivation usuelles : ${name}'(x) = {fr(d)}$."], "usuelle"


def t_derivative(c: Context, task) -> Result:
    x = c.var(task)
    f = c.expr(task.get("expr"))
    name = name_of(task)
    steps, rule = _derivative_steps(f, x, name)
    d = nicest(sp.diff(f, x), x)
    steps.append(f"${name}'(x) = {fr(d)}$")
    if task.get("at") not in (None, ""):
        a = c.expr(task["at"])
        value = sp.simplify(d.subs(x, a))
        steps.append(f"${name}'({fr(a)}) = {fr(value)}$")
        return Result(value, f"${name}'({fr(a)}) = {fr(value)}$", steps, ("derivative", rule, "at"), [value])
    return Result(d, f"${name}'(x) = {fr(d)}$", steps, ("derivative", rule), [d])


def t_tangent(c: Context, task) -> Result:
    x = c.var(task)
    f = c.expr(task.get("expr"))
    a = c.expr(task.get("at"))
    name = name_of(task)
    fa = sp.simplify(f.subs(x, a))
    d = nicest(sp.diff(f, x), x)
    da = sp.simplify(d.subs(x, a))
    y = sp.expand(da * (x - a) + fa)
    steps = [
        f"${name}({fr(a)}) = {fr(fa)}$",
        f"${name}'(x) = {fr(d)}$ donc ${name}'({fr(a)}) = {fr(da)}$",
        f"$y = {name}'({fr(a)})(x - {fr(a)}) + {name}({fr(a)})$, soit $y = {fr(y)}$",
    ]
    return Result(y, f"$y = {fr(y)}$", steps, ("tangent", "horizontale" if da == 0 else "oblique"), [fa, da, y])


def _critical_points(d, x, dom) -> list:
    sols = sp.solveset(sp.simplify(d), x, dom)
    if not isinstance(sols, sp.FiniteSet) and sols is not sp.S.EmptySet:
        raise TaskError("Points critiques non dénombrables.")
    return sorted(sols, key=float) if sols is not sp.S.EmptySet else []


def t_extremum(c: Context, task) -> Result:
    x = c.var(task)
    f = c.expr(task.get("expr"))
    name = name_of(task)
    dom = c.domain(task, f)
    d = nicest(sp.diff(f, x), x)
    crit = _critical_points(d, x, sp.Interval.open(dom.inf, dom.sup))
    # Sign of f' on each interval between critical points (test value inside).
    bounds = [dom.inf] + crit + [dom.sup]
    signs = []
    for lo, hi in zip(bounds[:-1], bounds[1:]):
        if lo == -sp.oo and hi == sp.oo:
            p = sp.Integer(0)
        elif lo == -sp.oo:
            p = hi - 1
        elif hi == sp.oo:
            p = lo + 1
        else:
            p = (lo + hi) / 2
        signs.append(sign_of(d.subs(x, p)))
    found = []
    for i, cpt in enumerate(crit):
        left, right = signs[i], signs[i + 1]
        if left > 0 > right:
            found.append((cpt, "maximum", sp.simplify(f.subs(x, cpt))))
        elif left < 0 < right:
            found.append((cpt, "minimum", sp.simplify(f.subs(x, cpt))))
    sign_text = " ; ".join(f"{'positive' if s > 0 else 'négative' if s < 0 else 'nulle'} sur "
                           f"${fr(sp.Interval(lo, hi, True, True))}$"
                           for s, lo, hi in zip(signs, bounds[:-1], bounds[1:]))
    steps = [f"${name}'(x) = {fr(d)}$"]
    if crit:
        steps.append(f"${name}'(x) = 0 \\iff " + " \\text{ ou } ".join(f"x = {fr(p)}" for p in crit) + "$")
    else:
        steps.append(f"${name}'(x)$ ne s'annule pas sur ${fr(dom)}$.")
    steps.append(f"${name}'(x)$ est {sign_text}.")
    if found:
        text = " ; ".join(f"{nature} ${fr(val)}$ atteint en $x = {fr(p)}$" for p, nature, val in found)
        steps.append(f"Donc ${name}$ admet un " + text + ".")
    else:
        text = f"${name}$ n'admet pas d'extremum sur ${fr(dom)}$"
        steps.append(text + ".")
    checked = [p for p, _, _ in found] + [v for _, _, v in found]
    return Result(found, text[0].upper() + text[1:], steps,
                  ("extremum", tuple(n for _, n, _ in found)), checked)


def poly_shape(g: sp.Expr, x: sp.Symbol) -> tuple:
    """Which terms of a polynomial are present (x² - 5x versus x² - 5x + 6
    are not solved the same way), from the highest degree down."""
    return tuple(coef != 0 for coef in sp.Poly(sp.expand(g), x).all_coeffs())


def t_solve_equation(c: Context, task) -> Result:
    x = c.var(task)
    lhs, rhs = c.expr(task.get("lhs")), c.expr(task.get("rhs") or "0")
    g = sp.simplify(lhs - rhs)
    dom = c.domain(task, g)
    sols = sp.solveset(g, x, dom)
    if sols is sp.S.EmptySet:
        sol_list = []
    elif isinstance(sols, sp.FiniteSet):
        sol_list = sorted(sols, key=float)
    else:
        raise TaskError("Ensemble de solutions non fini.")
    steps = [] if rhs == 0 and sp.expand(lhs) == sp.expand(g) else [
        f"${fr(lhs)} = {fr(rhs)} \\iff {fr(sp.expand(g))} = 0$"]
    profile: tuple
    if g.is_polynomial(x) and sp.degree(g, x) == 2:
        a, b, cc = sp.Poly(g, x).all_coeffs()
        delta = sp.expand(b**2 - 4 * a * cc)
        steps.append(f"$\\Delta = b^2 - 4ac = {fr(delta)}$")
        if delta > 0:
            steps.append(f"$\\Delta > 0$ : deux solutions $x_1 = \\dfrac{{-b - \\sqrt{{\\Delta}}}}{{2a}}$ "
                         f"et $x_2 = \\dfrac{{-b + \\sqrt{{\\Delta}}}}{{2a}}$")
        elif delta == 0:
            steps.append("$\\Delta = 0$ : une seule solution $x_0 = -\\dfrac{b}{2a}$")
        else:
            steps.append("$\\Delta < 0$ : pas de solution réelle")
        profile = ("equation", "second degré", sign_of(delta), len(sol_list), poly_shape(g, x))
    elif g.is_polynomial(x) and sp.degree(g, x) == 1:
        profile = ("equation", "premier degré", len(sol_list), poly_shape(g, x))
    else:
        profile = ("equation", "autre", len(sol_list))
    set_text = fr(sp.FiniteSet(*sol_list)) if sol_list else r"\varnothing"
    steps.append(f"$\\mathcal{{S}} = {set_text}$")
    return Result(sol_list, f"$\\mathcal{{S}} = {set_text}$", steps, profile, sol_list)


RELATIONS = {"<": sp.Lt, "<=": sp.Le, ">": sp.Gt, ">=": sp.Ge}
REL_TEX = {"<": "<", "<=": r"\leqslant", ">": ">", ">=": r"\geqslant"}


def t_solve_inequality(c: Context, task) -> Result:
    x = c.var(task)
    op = task.get("op") or ">"
    if op not in RELATIONS:
        raise TemplateError(f"Comparaison inconnue « {op} ».")
    lhs, rhs = c.expr(task.get("lhs")), c.expr(task.get("rhs") or "0")
    g = sp.simplify(lhs - rhs)
    dom = c.domain(task, g)
    sol = sp.solveset(RELATIONS[op](g, 0), x, dom)
    if not isinstance(sol, (sp.Interval, sp.Union)) and sol not in (sp.S.EmptySet, sp.S.Reals):
        raise TaskError("Ensemble solution inattendu.")
    steps = [] if rhs == 0 and sp.expand(lhs) == sp.expand(g) else [
        f"${fr(lhs)} {REL_TEX[op]} {fr(rhs)} \\iff {fr(sp.expand(g))} {REL_TEX[op]} 0$"]
    roots = []
    if g.is_polynomial(x) and sp.degree(g, x) == 2:
        a, b, cc = sp.Poly(g, x).all_coeffs()
        delta = sp.expand(b**2 - 4 * a * cc)
        roots = sorted(sp.solveset(g, x, sp.S.Reals), key=float) if delta >= 0 else []
        steps.append(f"$\\Delta = {fr(delta)}$" + (f", racines : {', '.join(m(r) for r in roots)}" if roots else ""))
        steps.append(f"Un trinôme est du signe de $a = {fr(a)}$ à l'extérieur de ses racines"
                     + (" (et partout s'il n'en a pas)." if not roots else "."))
        kind = ("second degré", poly_shape(g, x))
    elif g.is_polynomial(x) and sp.degree(g, x) == 1:
        kind = "premier degré"
    else:
        kind = "autre"
    steps.append(f"$\\mathcal{{S}} = {fr(sol)}$")
    n_pieces = len(sol.args) if isinstance(sol, sp.Union) else (0 if sol is sp.S.EmptySet else 1)
    checked = [sol.inf, sol.sup] if sol not in (sp.S.EmptySet,) else []
    checked = [v for v in checked if v.is_finite] + roots
    return Result(sol, f"$\\mathcal{{S}} = {fr(sol)}$", steps, ("inequality", kind, n_pieces, len(roots)), checked)


def t_limit(c: Context, task) -> Result:
    x = c.var(task)
    f = c.expr(task.get("expr"))
    to_text = str(task.get("to") or "oo")
    to = c.expr(to_text)
    side = task.get("side") if task.get("side") in ("+", "-") else "+-"
    if to.is_infinite:
        side = "-" if to == sp.oo else "+"
    L = sp.limit(f, x, to, dir=side)
    if L.has(sp.AccumBounds, sp.nan, sp.zoo, sp.Limit) or L.has(x):
        raise TaskError("Limite indéterminée pour SymPy.")
    name = name_of(task)
    arrow = fr(to) + ("^{+}" if side == "+" and to.is_finite else "^{-}" if side == "-" and to.is_finite else "")
    steps = []
    num, den = sp.fraction(sp.together(f))
    if to.is_infinite and num.is_polynomial(x) and den.is_polynomial(x):
        lead = sp.LT(sp.expand(num), x) / sp.LT(sp.expand(den), x)
        steps.append(f"En $\\pm\\infty$, une fonction rationnelle a la même limite que le quotient "
                     f"de ses termes de plus haut degré : ${fr(sp.simplify(lead))}$.")
        rule = "termes dominants"
    elif to.is_finite and den.has(x) and sp.simplify(den.subs(x, to)) == 0:
        steps.append(f"Le dénominateur ${fr(den)}$ tend vers $0$ : on étudie son signe.")
        rule = "dénominateur nul"
    else:
        steps.append("Par opérations sur les limites (et croissances comparées si besoin).")
        rule = "opérations"
    steps.append(f"$\\lim\\limits_{{x \\to {arrow}}} {fr(f)} = {fr(L)}$")
    text = f"$\\lim\\limits_{{x \\to {arrow}}} {name}(x) = {fr(L)}$"
    return Result(L, text, steps, ("limit", rule, kind_of(L) if L.is_finite else str(L)),
                  [L] if L.is_finite else [])


def t_integral(c: Context, task) -> Result:
    x = c.var(task)
    f = c.expr(task.get("expr"))
    F = sp.integrate(f, x)
    if F.has(sp.Integral):
        raise TaskError("Primitive introuvable.")
    F = nicest(F, x)
    name = name_of(task)
    steps = [f"Une primitive de ${name}$ est $F(x) = {fr(F)}$"]
    if task.get("lower") in (None, "") or task.get("upper") in (None, ""):
        return Result(F, f"$F(x) = {fr(F)}$ (à une constante près)", steps, ("integral", "primitive"), [F])
    a, b = c.expr(task["lower"]), c.expr(task["upper"])
    Fa, Fb = sp.simplify(F.subs(x, a)), sp.simplify(F.subs(x, b))
    value = sp.simplify(Fb - Fa)
    body = f"\\left({fr(f)}\\right)" if isinstance(f, sp.Add) else fr(f)
    integral = f"\\int_{{{fr(a)}}}^{{{fr(b)}}} {body} \\, \\mathrm{{d}}x"
    steps.append(f"${integral} = F({fr(b)}) - F({fr(a)}) = {fr(Fb)} - {_minus(Fa)}$")
    steps.append(f"$= {fr(value)}$")
    return Result(value, f"${integral} = {fr(value)}$", steps, ("integral", "définie", kind_of(value)), [value])


def _shift(p, bare: bool = False) -> str:
    """n - p for the general term: "n" when p = 0."""
    if p == 0:
        return "n"
    return f"n - {fr(p)}" if bare else f"(n - {fr(p)})"


def t_sequence(c: Context, task) -> Result:
    kind = task.get("kind") or "arithmetic"
    p = c.expr(task.get("first_index") or "0")
    u_p = c.expr(task.get("first"))
    r = c.expr(task.get("step"))
    n = c.expr(task.get("index"))
    op = task.get("op") or "term"
    if not (p.is_Integer and n.is_Integer and n >= p):
        raise TaskError("Indices invalides.")
    if kind == "arithmetic":
        term = u_p + (n - p) * r
        steps = [f"$(u_n)$ est arithmétique de raison $r = {fr(r)}$ : $u_n = u_{{{fr(p)}}} + {_shift(p)}r$"]
        if op == "term":
            steps.append(f"$u_{{{fr(n)}}} = {fr(u_p)} + {fr(n - p)} \\times {fr(r)} = {fr(term)}$")
            return Result(term, f"$u_{{{fr(n)}}} = {fr(term)}$", steps, ("sequence", kind, op), [term])
        count = n - p + 1
        total = count * (u_p + term) / 2
        steps.append(f"$u_{{{fr(n)}}} = {fr(term)}$ ; il y a ${fr(count)}$ termes.")
        steps.append(f"$S = {fr(count)} \\times \\dfrac{{{fr(u_p)} + {fr(term)}}}{{2}} = {fr(total)}$")
        return Result(total, f"$S = {fr(total)}$", steps, ("sequence", kind, op), [total])
    if kind == "geometric":
        if r == 0 or r == 1:
            raise TaskError("Raison dégénérée.")
        term = u_p * r ** (n - p)
        steps = [f"$(u_n)$ est géométrique de raison $q = {fr(r)}$ : $u_n = u_{{{fr(p)}}} \\times q^{{{_shift(p, bare=True)}}}$"]
        if op == "term":
            steps.append(f"$u_{{{fr(n)}}} = {fr(u_p)} \\times ({fr(r)})^{{{fr(n - p)}}} = {fr(term)}$")
            return Result(term, f"$u_{{{fr(n)}}} = {fr(term)}$", steps, ("sequence", kind, op), [term])
        count = n - p + 1
        total = sp.simplify(u_p * (1 - r**count) / (1 - r))
        steps.append(f"Il y a ${fr(count)}$ termes : $S = u_{{{fr(p)}}} \\times \\dfrac{{1 - q^{{{fr(count)}}}}}{{1 - q}}$")
        steps.append(f"$S = {fr(total)}$")
        return Result(total, f"$S = {fr(total)}$", steps, ("sequence", kind, op), [total])
    raise TemplateError(f"Type de suite inconnu « {kind} ».")


BINOMIAL_EVENTS = {"eq": "=", "le": r"\leqslant", "lt": "<", "ge": r"\geqslant", "gt": ">"}


def _power(base, exp) -> str:
    """(0,2)^{3} with parentheses, so that 1/5^2 cannot be misread."""
    return f"\\left({fr_decimal(base)}\\right)^{{{fr(exp)}}}"


def _minus(v) -> str:
    """" - 3", or " - (-3)" when the value is negative or a sum."""
    return f"({fr(v)})" if (v.is_negative or isinstance(v, sp.Add)) else fr(v)


def t_binomial(c: Context, task) -> Result:
    n, p = c.expr(task.get("n")), c.expr(task.get("p"))
    if not (n.is_Integer and n > 0 and p.is_Rational and 0 < p < 1):
        raise TaskError("Paramètres de loi binomiale invalides.")
    event = task.get("event") or "eq"
    steps = [f"$X$ suit la loi binomiale $\\mathcal{{B}}({fr(n)}{SEP}{fr_decimal(p)})$."]
    digits = c.t.clean.get("rounding")
    if event == "mean":
        value = n * p
        steps.append(f"$E(X) = np = {fr(n)} \\times {fr_decimal(p)} = {fr_decimal(value)}$")
        return Result(value, f"$E(X) = {fr_decimal(value)}$", steps, ("binomial", event), [value])
    if event == "variance":
        value = n * p * (1 - p)
        steps.append(f"$V(X) = np(1-p) = {fr_decimal(value)}$")
        return Result(value, f"$V(X) = {fr_decimal(value)}$", steps, ("binomial", event), [value])
    k = c.expr(task.get("k"))
    if not (k.is_Integer and 0 <= k <= n):
        raise TaskError("k hors de [0 ; n].")
    pmf = lambda i: sp.binomial(n, i) * p**i * (1 - p) ** (n - i)  # noqa: E731
    ranges = {"eq": [k], "le": range(0, k + 1), "lt": range(0, k), "ge": range(k, n + 1), "gt": range(k + 1, n + 1)}
    if event not in ranges:
        raise TemplateError(f"Événement inconnu « {event} ».")
    value = sp.nsimplify(sum(pmf(sp.Integer(i)) for i in ranges[event]))
    if event == "eq":
        steps.append(f"$P(X = {fr(k)}) = \\binom{{{fr(n)}}}{{{fr(k)}}} \\times {_power(p, k)} "
                     f"\\times {_power(1 - p, n - k)}$")
    else:
        steps.append(f"$P(X {BINOMIAL_EVENTS[event]} {fr(k)})$ : somme des probabilités "
                     f"$P(X = i)$ correspondantes (calculatrice).")
    label = f"P(X {BINOMIAL_EVENTS[event]} {fr(k)})"
    if digits is not None:
        steps.append(f"${label} \\approx {fr_number(value, digits)}$")
        return Result(value, f"${label} \\approx {fr_number(value, digits)}$", steps,
                      ("binomial", event), [], rounded=True)
    steps.append(f"${label} = {fr(value)}$")
    return Result(value, f"${label} = {fr(value)}$", steps, ("binomial", event), [value])


def t_system(c: Context, task) -> Result:
    unknowns = [c.t.ns.variables.get(u) for u in task.get("unknowns") or []]
    if not unknowns or None in unknowns:
        raise TemplateError("Inconnues du système invalides.")
    eqs = []
    for text in task.get("equations") or []:
        if str(text).count("=") != 1 or any(op in text for op in ("<", ">", "!")):
            raise TemplateError(f"Équation de système illisible « {text} ».")
        lhs, rhs = str(text).split("=")
        eqs.append(sp.Eq(c.expr(lhs), c.expr(rhs)))
    if len(eqs) != len(unknowns):
        raise TemplateError("Autant d'équations que d'inconnues sont nécessaires.")
    sol = sp.linsolve(eqs, unknowns)
    if not isinstance(sol, sp.FiniteSet) or len(sol) != 1:
        raise TaskError("Le système n'a pas une solution unique.")
    values = list(next(iter(sol)))
    if any(v.free_symbols for v in values):
        raise TaskError("Le système n'a pas une solution unique.")
    system = r"\begin{cases} " + r" \\ ".join(f"{fr(e.lhs)} = {fr(e.rhs)}" for e in eqs) + r" \end{cases}"
    sol_text = SEP.join(f"{fr(u)} = {fr(v)}" for u, v in zip(unknowns, values))
    steps = [f"$${system}$$", "On résout par substitution ou par combinaison.", f"${sol_text}$"]
    return Result(values, f"${sol_text}$", steps, ("system", len(unknowns)), values)



# --------------------------------------------------------------------------
# Tasks added from the class manual (Maths 12 OPE): domain, inverse function,
# primitive with a condition, area, circles, isometries, intersections
# --------------------------------------------------------------------------

def _conditions(f: sp.Expr, x: sp.Symbol) -> list[tuple[sp.Expr, str]]:
    """Conditions for f(x) to exist, read from its structure: arguments of ln
    and log are > 0, a log base is > 0 and != 1, square roots are >= 0,
    denominators are != 0. Returned as (expression, relation)."""
    out: list[tuple[sp.Expr, str]] = []

    def add(e, rel):
        e = sp.simplify(e)
        if e.has(x) and (e, rel) not in out:
            out.append((e, rel))

    for node in sp.preorder_traversal(f):
        if isinstance(node, sp.log):
            add(node.args[0], ">")
        elif isinstance(node, sp.Pow):
            if node.exp == sp.Rational(1, 2) or (node.exp.is_Rational and node.exp.q % 2 == 0):
                add(node.base, ">=")
            if node.exp.is_negative:
                if node.exp.is_Rational and node.exp.q % 2 == 0:
                    add(node.base, ">")
                elif isinstance(node.base, sp.log):  # log base b = ln(x) / ln(b)
                    add(node.base.args[0], "!=1")
                else:
                    add(node.base, "!=")
    return out


REL_COND = {">": "> 0", ">=": r"\geqslant 0", "!=": r"\neq 0", "!=1": r"\neq 1"}


def t_domain(c: Context, task) -> Result:
    """Ensemble de définition of f (a union of intervals)."""
    x = c.var(task)
    f = c.expr(task.get("expr"))
    name = name_of(task)
    from sympy.calculus.util import continuous_domain
    dom = continuous_domain(f, x, sp.S.Reals)
    if not isinstance(dom, (sp.Interval, sp.Union)) and dom is not sp.S.Reals:
        raise TaskError("Ensemble de définition inattendu.")
    conds = _conditions(f, x)
    steps = []
    if conds:
        steps.append(f"${name}(x)$ existe si et seulement si : "
                     + " et ".join(f"${fr(e)} {REL_COND[rel]}$" for e, rel in conds) + ".")
    else:
        steps.append(f"${name}$ est définie pour tout réel.")
    steps.append(f"$\\mathcal{{D}}_{{{name}}} = {fr(dom)}$")
    pieces = len(dom.args) if isinstance(dom, sp.Union) else 1
    bounds = [b for b in ([dom.inf, dom.sup] if dom is not sp.S.Reals else []) if b.is_finite]
    if isinstance(dom, sp.Union):
        bounds = [b for a in dom.args for b in (a.inf, a.sup) if b.is_finite]
    kinds = tuple(sorted({rel for _, rel in conds}))
    return Result(dom, f"$\\mathcal{{D}}_{{{name}}} = {fr(dom)}$", steps, ("domain", pieces, kinds), bounds)


def t_inverse(c: Context, task) -> Result:
    """Réciproque of a bijection given by an expression in x."""
    x = c.var(task)
    f = c.expr(task.get("expr"))
    name = name_of(task)
    y = sp.Symbol("y", real=True)
    sols = [s for s in sp.solve(sp.Eq(y, f), x) if not s.has(sp.I)]
    if len(sols) != 1:
        raise TaskError("Réciproque non unique.")
    g = nicest(sols[0].subs(y, x), x)
    steps = [f"On résout $y = {name}(x)$ en $x$ : $x = {fr(sols[0])}$.",
             f"${name}^{{-1}}(x) = {fr(g)}$"]
    return Result(g, f"${name}^{{-1}}(x) = {fr(g)}$", steps, ("inverse", _shape_of(f)), [g])


def _shape_of(f: sp.Expr) -> str:
    """Which kind of function (for the profile of a variant)."""
    if f.has(sp.log):
        return "log"
    if f.has(sp.exp) or any(isinstance(p, sp.Pow) and p.exp.free_symbols for p in sp.preorder_traversal(f)):
        return "exp"
    if any(isinstance(p, sp.Pow) and not p.exp.is_Integer for p in sp.preorder_traversal(f)):
        return "racine"
    num, den = sp.fraction(sp.together(f))
    return "rationnelle" if den.free_symbols else "polynôme"


def t_primitive_condition(c: Context, task) -> Result:
    """The primitive F of f with F(at) = rhs."""
    x = c.var(task)
    f = c.expr(task.get("expr"))
    a, value = c.expr(task.get("at")), c.expr(task.get("rhs"))
    F0 = sp.integrate(f, x)
    if F0.has(sp.Integral):
        raise TaskError("Primitive introuvable.")
    F0 = nicest(F0, x)
    k = sp.simplify(value - F0.subs(x, a))
    F = nicest(F0 + k, x)
    steps = [f"Les primitives de $f$ sont $F(x) = {fr(F0)} + k$, $k \\in \\mathbb{{R}}$.",
             f"$F({fr(a)}) = {fr(value)} \\iff {fr(sp.simplify(F0.subs(x, a)))} + k = {fr(value)} "
             f"\\iff k = {fr(k)}$",
             f"$F(x) = {fr(F)}$"]
    return Result(F, f"$F(x) = {fr(F)}$", steps, ("primitive", "condition", _shape_of(f)), [k, F])


def t_area(c: Context, task) -> Result:
    """Area between the curve of expr and the curve of rhs (default: the x
    axis), on [lower ; upper] or on the bounded region between their
    intersection points."""
    x = c.var(task)
    f = c.expr(task.get("expr"))
    g = c.expr(task.get("rhs") or "0")
    h = sp.simplify(f - g)
    roots = sp.solveset(h, x, sp.S.Reals)
    if not isinstance(roots, sp.FiniteSet) and roots is not sp.S.EmptySet:
        raise TaskError("Points d'intersection non dénombrables.")
    roots = sorted(roots, key=float) if roots is not sp.S.EmptySet else []
    given = task.get("lower") not in (None, "") and task.get("upper") not in (None, "")
    if given:
        a, b = c.expr(task["lower"]), c.expr(task["upper"])
        if not a < b:
            raise TaskError("Bornes dans le mauvais ordre.")
        cuts = [a] + [r for r in roots if a < r < b] + [b]
    else:
        if len(roots) < 2:
            raise TaskError("Pas de région bornée.")
        cuts = roots
    H = sp.integrate(h, x)
    if H.has(sp.Integral):
        raise TaskError("Primitive introuvable.")
    pieces = [sp.simplify(H.subs(x, hi) - H.subs(x, lo)) for lo, hi in zip(cuts[:-1], cuts[1:])]
    area = sp.simplify(sum(sp.Abs(p) for p in pieces))
    other = "l'axe des abscisses" if g == 0 else f"la courbe d'équation $y = {fr(g)}$"
    steps = []
    if roots:
        steps.append(f"Intersections avec {other} : $" + SEP.join(f"x = {fr(r)}" for r in roots) + "$.")
    steps.append("Sur chaque intervalle, on intègre la différence et on prend la valeur absolue : "
                 + SEP.join(f"$\\int_{{{fr(lo)}}}^{{{fr(hi)}}} ({fr(h)})\\,\\mathrm{{d}}x = {fr(p)}$"
                            for lo, hi, p in zip(cuts[:-1], cuts[1:], pieces)) + ".")
    steps.append(f"$\\mathcal{{A}} = {fr(area)}$ u.a.")
    return Result(area, f"$\\mathcal{{A}} = {fr(area)}$ u.a.", steps,
                  ("area", "bornes" if given else "intersections", len(pieces), g == 0), [area] + pieces)


def _xy(c: Context) -> tuple[sp.Symbol, sp.Symbol]:
    v = c.t.ns.variables
    if "x" not in v or "y" not in v:
        raise TemplateError("Déclarez les variables x et y.")
    return v["x"], v["y"]


def t_circle(c: Context, task) -> Result:
    """Circles: kind "center_radius" (from the equation expr = 0, or
    lhs = rhs) or "equation" (from the center cx, cy and the radius)."""
    x, y = _xy(c)
    kind = task.get("kind") or "center_radius"
    if kind == "equation":
        a, b, r = c.expr(task.get("cx")), c.expr(task.get("cy")), c.expr(task.get("radius"))
        if not r.is_positive:
            raise TaskError("Rayon non positif.")
        reduced = f"{fr((x - a) ** 2)} + {fr((y - b) ** 2)} = {fr(r ** 2)}"
        developed = sp.expand((x - a) ** 2 + (y - b) ** 2 - r**2)
        steps = [f"Un cercle de centre $(a{SEP}b)$ et de rayon $r$ a pour équation $(x - a)^2 + (y - b)^2 = r^2$.",
                 f"${reduced}$", f"soit, développée : ${fr(developed)} = 0$"]
        text = f"${reduced}$" if (task.get("form") or "reduced") == "reduced" else f"${fr(developed)} = 0$"
        return Result((a, b, r), text, steps, ("circle", kind, task.get("form") or "reduced"), [a, b, r**2])
    if kind != "center_radius":
        raise TemplateError(f"Question de cercle inconnue « {kind} ».")
    e = sp.expand(c.expr(task.get("expr") or task.get("lhs")) - c.expr(task.get("rhs") or "0"))
    p = sp.Poly(e, x, y)
    A = p.coeff_monomial(x**2)
    if A == 0 or p.coeff_monomial(y**2) != A or p.coeff_monomial(x * y) != 0 or p.total_degree() != 2:
        raise TaskError("Ce n'est pas une équation de cercle.")
    e = sp.expand(e / A)
    p = sp.Poly(e, x, y)
    D, E, F = p.coeff_monomial(x), p.coeff_monomial(y), p.coeff_monomial(1)
    a, b = -D / 2, -E / 2
    r2 = sp.simplify(a**2 + b**2 - F)
    steps = []
    if A != 1:
        steps.append(f"On divise par ${fr(A)}$ : ${fr(e)} = 0$.")
    steps.append(f"On complète les carrés : ${fr((x - a) ** 2)} + {fr((y - b) ** 2)} = {fr(r2)}$.")
    if not r2.is_positive:
        steps.append(f"${fr(r2)} {'= 0' if r2 == 0 else '< 0'}$ : ce n'est pas un cercle.")
        return Result(None, "Ce n'est pas l'équation d'un cercle.", steps, ("circle", kind, "non"), [r2])
    r = sp.sqrt(r2)
    steps.append(f"Centre $\\Omega({fr(a)}{SEP}{fr(b)})$, rayon $r = {fr(r)}$.")
    return Result((a, b, r), f"Centre $\\Omega({fr(a)}{SEP}{fr(b)})$, rayon $r = {fr(r)}$", steps,
                  ("circle", kind, "oui", r.is_Rational), [a, b, r])


def _image(kind: str, c: Context, task, px, py):
    """Coordinates of the image of (px, py) by the isometry of the task."""
    if kind == "translation":
        return px + c.expr(task.get("dx")), py + c.expr(task.get("dy"))
    cx = c.expr(task.get("cx") or "0")
    cy = c.expr(task.get("cy") or "0")
    if kind == "central_symmetry":
        return 2 * cx - px, 2 * cy - py
    if kind == "rotation":
        t = c.expr(task.get("angle"))
        cos, sin = sp.cos(t), sp.sin(t)
        return (sp.simplify(cx + (px - cx) * cos - (py - cy) * sin),
                sp.simplify(cy + (px - cx) * sin + (py - cy) * cos))
    if kind == "axial_symmetry":
        x, y = _xy(c)
        line = sp.expand(c.expr(task.get("expr")))
        A, B, C = (sp.Poly(line, x, y).coeff_monomial(m) for m in (x, y, 1))
        if A == 0 and B == 0:
            raise TaskError("Droite invalide.")
        k = (A * px + B * py + C) / (A**2 + B**2)
        return sp.simplify(px - 2 * A * k), sp.simplify(py - 2 * B * k)
    raise TemplateError(f"Isométrie inconnue « {kind} ».")


ISO_TEXT = {
    "translation": "Translation de vecteur $\\vec{{u}}({dx}{sep}{dy})$ : on ajoute les coordonnées du vecteur.",
    "central_symmetry": "Symétrie de centre $C({cx}{sep}{cy})$ : $C$ est le milieu de $[AA']$, donc "
                        "$x' = 2x_C - x_A$ et $y' = 2y_C - y_A$.",
    "rotation": "Rotation de centre $C({cx}{sep}{cy})$ et d'angle ${angle}$ : "
                "$x' - x_C = (x_A - x_C)\\cos\\theta - (y_A - y_C)\\sin\\theta$, "
                "$y' - y_C = (x_A - x_C)\\sin\\theta + (y_A - y_C)\\cos\\theta$.",
    "axial_symmetry": "Symétrie d'axe $d : {line} = 0$ : $A'$ est tel que $d$ est la médiatrice de $[AA']$.",
}


def t_isometry(c: Context, task) -> Result:
    """Image A' of the point A(x0 ; y0) by a translation, rotation, central or axial symmetry."""
    kind = task.get("kind") or "translation"
    px, py = c.expr(task.get("x0")), c.expr(task.get("y0"))
    ix, iy = _image(kind, c, task, px, py)
    g = lambda k: fr(c.expr(task.get(k) or "0"))  # noqa: E731
    explain = ISO_TEXT.get(kind, "").format(
        dx=g("dx"), dy=g("dy"), cx=g("cx"), cy=g("cy"), sep=SEP,
        angle=g("angle") if kind == "rotation" else "",
        line=fr(c.expr(task.get("expr"))) if kind == "axial_symmetry" else "")
    pt = f"A'({fr(ix)}{SEP}{fr(iy)})"
    steps = [explain, f"$A({fr(px)}{SEP}{fr(py)}) \\mapsto {pt}$"]
    return Result((ix, iy), f"${pt}$", steps, ("isometry", kind), [ix, iy])


def t_intersection(c: Context, task) -> Result:
    """All real solutions of a (non linear) system: intersection of two
    circles, of a circle and a line, of two curves."""
    unknowns = [c.t.ns.variables.get(u) for u in task.get("unknowns") or []]
    if not unknowns or None in unknowns:
        raise TemplateError("Inconnues du système invalides.")
    exprs = []
    for text in task.get("equations") or []:
        if str(text).count("=") != 1:
            raise TemplateError(f"Équation illisible « {text} ».")
        lhs, rhs = str(text).split("=")
        exprs.append(sp.expand(c.expr(lhs) - c.expr(rhs)))
    sols = sp.solve(exprs, unknowns, dict=True)
    points = []
    for s in sols:
        vals = tuple(sp.simplify(s.get(u, u)) for u in unknowns)
        if any(v.free_symbols or not v.is_real for v in vals):
            if any(v.free_symbols for v in vals):
                raise TaskError("Infinité de solutions.")
            continue
        if vals not in points:
            points.append(vals)
    points.sort(key=lambda p: tuple(float(v) for v in p))
    names = [fr(u) for u in unknowns]
    shown = [f"({SEP.join(fr(v) for v in p)})" for p in points]
    steps = ["On isole une inconnue dans l'équation la plus simple (ou on soustrait les deux équations "
             "de cercles pour obtenir une équation de droite), puis on substitue.",
             (f"Solutions $({SEP.join(names)})$ : $" + SEP.join(shown) + "$") if points
             else "Aucune solution réelle : pas de point d'intersection."]
    text = ("$\\mathcal{S} = \\left\\{" + SEP.join(shown) + "\\right\\}$") if points else "$\\mathcal{S} = \\varnothing$"
    return Result(points, text, steps, ("intersection", len(points)), [v for p in points for v in p])


def t_none(c: Context, task) -> Result:
    return Result(None, "Réponse à rédiger (non calculée automatiquement).", [], ("none",), [])


TASKS = {"evaluate": t_evaluate, "transform": t_transform, "derivative": t_derivative, "tangent": t_tangent,
         "extremum": t_extremum, "solve_equation": t_solve_equation, "solve_inequality": t_solve_inequality,
         "limit": t_limit, "integral": t_integral, "sequence": t_sequence, "binomial": t_binomial,
         "system": t_system, "domain": t_domain, "inverse": t_inverse,
         "primitive_condition": t_primitive_condition, "area": t_area, "circle": t_circle,
         "isometry": t_isometry, "intersection": t_intersection, "none": t_none}


def compute(t: Template, values: dict, task: dict) -> Result:
    """Solve one task for these parameter values (SymPy only)."""
    try:
        return TASKS[task["type"]](Context(t, values), task)
    except (TaskError, TemplateError):
        raise
    except Exception as exc:  # SymPy could not do it: the variant is rejected
        raise TaskError(f"Calcul impossible ({exc.__class__.__name__}).") from None
