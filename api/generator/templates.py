"""Parametric question templates: their format, and how they are read SAFELY.

A template is written by Claude from an original question (see api/ai.py,
make_templates). It never contains answers: only the text with placeholders,
the parameters, their constraints and the mathematical task to solve. The
answers are computed later by SymPy (tasks.py) and checked (verify.py).

Example (one exercise with two parts):

    {
      "number": "1", "points": 4, "topic": "dérivation", "templatable": true,
      "intro": "Soit $f$ la fonction définie sur $\\mathbb{R}$ par $f(x) = {{f}}$.",
      "parameters": [{"name": "a", "min": 1, "max": 5, "exclude": [], "values": null}, ...],
      "definitions": [{"name": "f", "expr": "a*x**2 + b*x + c"}],
      "variables": ["x"],
      "constraints": ["Mod(b, 2*a) == 0"],
      "clean": {"max_denominator": 1, "max_abs": 100, "allow_symbolic": false, "rounding": null},
      "original_values": {"a": "1", "b": "-4", "c": "3"},
      "parts": [{"label": "a", "points": 2, "text": "Calculer $f'(x)$.",
                 "task": {"type": "derivative", "expr": "f", "var": "x", ...}}]
    }

Security: the expressions come from an AI that read a document supplied by a
user, so they are untrusted. SymPy's parser uses Python's eval internally,
so every expression is first checked token by token against a whitelist
(numbers, operators, known names only) before SymPy sees it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import sympy as sp
from sympy.parsing.sympy_parser import (auto_number, auto_symbol, convert_xor, factorial_notation,
                                        parse_expr, rationalize)


class TemplateError(ValueError):
    """The template cannot be used (bad expression, unknown name, ...)."""


# --------------------------------------------------------------------------
# Safe expression parsing
# --------------------------------------------------------------------------

MAX_FACTORIAL = 100
MAX_PARAMETER_VALUE = 10000


class _SafeFactorial(sp.factorial):
    """factorial that refuses huge arguments (it is evaluated at parse time)."""
    @classmethod
    def eval(cls, n):
        if n.is_Number and abs(n) > MAX_FACTORIAL:
            raise TemplateError("Factorielle trop grande.")
        return super().eval(n)


class _SafeBinomial(sp.binomial):
    @classmethod
    def eval(cls, n, k):
        if any(a.is_Number and abs(a) > MAX_PARAMETER_VALUE for a in (n, k)):
            raise TemplateError("Coefficient binomial trop grand.")
        return super().eval(n, k)


FUNCTIONS = {
    "sqrt": sp.sqrt, "exp": sp.exp, "ln": sp.log, "log": sp.log,
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan,
    "Abs": sp.Abs, "abs": sp.Abs, "Mod": sp.Mod, "gcd": sp.gcd,
    "binomial": _SafeBinomial, "factorial": _SafeFactorial, "floor": sp.floor, "ceiling": sp.ceiling,
}
CONSTANTS = {"pi": sp.pi, "e": sp.E, "E": sp.E, "oo": sp.oo, "inf": sp.oo}
VARIABLE_NAMES = {"x", "t", "n", "k", "y", "z"}
# n and k are common parameter names (binomial law, sequences): a name in
# VARIABLE_NAMES is reserved only when the template declares it as a variable.
RESERVED = set(FUNCTIONS) | set(CONSTANTS) | {"I", "S", "N", "O", "Q"}
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,7}$")

TOKEN_RE = re.compile(r"\s+|\d+(?:\.\d+)?|[A-Za-z][A-Za-z0-9_]*|\*\*|<=|>=|==|!=|[+\-*/^(),<>]")
COMPARISONS = {"==": sp.Eq, "!=": sp.Ne, "<": sp.Lt, "<=": sp.Le, ">": sp.Gt, ">=": sp.Ge}
MAX_LENGTH = 300

# Without implicit multiplication on purpose: "ab" is a name, never a*b.
TRANSFORMATIONS = (auto_symbol, auto_number, rationalize, factorial_notation, convert_xor)


def tokenize(text: str, allowed_names: set[str]) -> list[str]:
    """Split into tokens; reject anything that is not a number, an operator
    or a whitelisted name."""
    if not isinstance(text, str) or not text.strip():
        raise TemplateError("Expression vide.")
    if len(text) > MAX_LENGTH:
        raise TemplateError("Expression trop longue.")
    tokens, pos = [], 0
    for m in TOKEN_RE.finditer(text):
        if m.start() != pos:
            raise TemplateError(f"Caractère non autorisé dans « {text} ».")
        pos = m.end()
        tok = m.group()
        if tok.isspace():
            continue
        if tok[0].isalpha() and tok not in allowed_names:
            raise TemplateError(f"Nom inconnu « {tok} » dans « {text} ».")
        tokens.append(tok)
    if pos != len(text):
        raise TemplateError(f"Caractère non autorisé dans « {text} ».")
    depth = 0
    for tok in tokens:
        depth += tok == "("
        depth -= tok == ")"
        if depth < 0:
            raise TemplateError(f"Parenthèses mal placées dans « {text} ».")
    if depth:
        raise TemplateError(f"Parenthèses mal placées dans « {text} ».")
    return tokens


def _parse_tokens(text: str, local: dict) -> sp.Expr:
    global_dict = {"Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational,
                   "Symbol": sp.Symbol, "Function": sp.Function, "factorial": sp.factorial,
                   "__builtins__": {}}
    try:
        return parse_expr(text, local_dict=dict(local), global_dict=global_dict,
                          transformations=TRANSFORMATIONS, evaluate=True)
    except TemplateError:
        raise
    except Exception as exc:  # syntax errors, unknown constructs
        raise TemplateError(f"Expression illisible « {text} » ({exc.__class__.__name__}).") from None


MAX_EXPONENT = 50


def _check_size(expr, text) -> None:
    """Refuse expressions SymPy could take forever on (x^(10^8), 10^9!...):
    lycée exercises never need them, and a hostile document could ask."""
    if not isinstance(expr, sp.Basic):
        return
    for node in sp.preorder_traversal(expr):
        if isinstance(node, sp.Pow) and node.exp.is_Number and abs(node.exp) > MAX_EXPONENT:
            raise TemplateError(f"Exposant trop grand dans « {text} ».")


class Namespace:
    """The names an expression may use: parameters, definitions, variables,
    functions and constants. Definitions are substituted by their expression."""

    def __init__(self, parameters: list[str], variables: list[str]):
        for v in variables:
            if v not in VARIABLE_NAMES:
                raise TemplateError(f"Variable non autorisée : « {v} ».")
        self.reserved = RESERVED | set(variables)
        for name in parameters:
            if not NAME_RE.match(name) or name in self.reserved:
                raise TemplateError(f"Nom de paramètre non autorisé : « {name} ».")
        if len(set(parameters)) != len(parameters):
            raise TemplateError("Deux paramètres portent le même nom.")
        self.params = {p: sp.Symbol(p) for p in parameters}
        self.variables = {v: sp.Symbol(v, real=True) for v in variables}
        self.definitions: dict[str, sp.Expr] = {}

    def local(self) -> dict:
        return {**FUNCTIONS, **CONSTANTS, **self.params, **self.variables, **self.definitions}

    def names(self) -> set[str]:
        return set(self.local())

    def define(self, name: str, text: str) -> None:
        if not NAME_RE.match(name) or name in self.reserved or name in self.params or name in self.definitions:
            raise TemplateError(f"Nom de définition non autorisé : « {name} ».")
        self.definitions[name] = self.expr(text)

    def expr(self, text: str) -> sp.Expr:
        """Parse an expression (no comparison) in terms of params and variables."""
        tokens = tokenize(str(text), self.names())
        if any(t in COMPARISONS for t in tokens):
            raise TemplateError(f"Comparaison inattendue dans « {text} ».")
        if any(t.isdigit() and len(t) > 9 for t in tokens):
            raise TemplateError(f"Nombre trop grand dans « {text} ».")
        result = _parse_tokens(str(text), self.local())
        _check_size(result, text)
        return result

    def relation(self, text: str):
        """Parse a constraint "lhs OP rhs" (exactly one comparison)."""
        tokens = tokenize(str(text), self.names())
        ops = [t for t in tokens if t in COMPARISONS]
        if len(ops) != 1:
            raise TemplateError(f"Une contrainte doit contenir exactement une comparaison : « {text} ».")
        lhs, rhs = str(text).split(ops[0], 1)
        return ops[0], self.expr(lhs), self.expr(rhs)


# --------------------------------------------------------------------------
# Template structure
# --------------------------------------------------------------------------

TASK_TYPES = {"evaluate", "transform", "derivative", "tangent", "extremum", "solve_equation",
              "solve_inequality", "limit", "integral", "sequence", "binomial", "system", "domain", "inverse",
              "primitive_condition", "area", "circle", "isometry", "intersection", "none"}
PREDICATES = ("is_integer", "is_square", "is_positive")
PREDICATE_RE = re.compile(r"^\s*(is_integer|is_square|is_positive)\((.*)\)\s*$")
MAX_PARAMETERS = 12
MAX_RANGE = 60


@dataclass
class Parameter:
    name: str
    values: list  # list of sympy Rationals (the domain)
    decimal: bool = False  # values written as decimals (0.25): shown as 0,25


@dataclass
class Constraint:
    text: str
    kind: str        # "relation" or a predicate name
    op: str | None
    lhs: sp.Expr
    rhs: sp.Expr | None


@dataclass
class Part:
    label: str
    points: float | None
    text: str
    task: dict


@dataclass
class Template:
    raw: dict
    number: str
    points: float | None
    topic: str | None
    intro: str
    ns: Namespace
    parameters: list[Parameter]
    constraints: list[Constraint]
    clean: dict
    original_values: dict
    parts: list[Part] = field(default_factory=list)

    @property
    def param_symbols(self):
        return [self.ns.params[p.name] for p in self.parameters]


def _number(value) -> sp.Rational:
    """A parameter value: integer, decimal or fraction written as a string."""
    text = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"-?\d+(?:\.\d+)?(?:/\d+)?", text):
        raise TemplateError(f"Valeur de paramètre illisible : « {value} ».")
    r = sp.Rational(text)
    if abs(r) > 10**6:
        raise TemplateError(f"Valeur de paramètre trop grande : « {value} ».")
    return r


def _domain(spec: dict) -> list:
    if spec.get("values"):
        vals = [_number(v) for v in spec["values"]]
    else:
        lo, hi = spec.get("min"), spec.get("max")
        if lo is None or hi is None:
            raise TemplateError(f"Paramètre « {spec.get('name')} » sans valeurs ni bornes.")
        lo, hi = int(lo), int(hi)
        if hi < lo or hi - lo > MAX_RANGE:
            raise TemplateError(f"Bornes du paramètre « {spec.get('name')} » invalides.")
        vals = [sp.Integer(v) for v in range(lo, hi + 1)]
    if any(abs(v) > MAX_PARAMETER_VALUE for v in vals):
        raise TemplateError(f"Valeurs du paramètre « {spec.get('name')} » trop grandes.")
    exclude = {_number(v) for v in spec.get("exclude") or []}
    vals = [v for v in dict.fromkeys(vals) if v not in exclude]
    if not vals:
        raise TemplateError(f"Le paramètre « {spec.get('name')} » n'a aucune valeur possible.")
    return vals


DEFAULT_CLEAN = {"max_denominator": 10, "max_abs": 1000, "allow_symbolic": False, "rounding": None}


def parse_template(raw: dict) -> Template:
    """Check and read a template. Raises TemplateError with a French message."""
    if not raw.get("templatable", True):
        raise TemplateError(raw.get("reason") or "Question non paramétrable.")
    params_raw = raw.get("parameters") or []
    if len(params_raw) > MAX_PARAMETERS:
        raise TemplateError(f"Trop de paramètres ({len(params_raw)} ; {MAX_PARAMETERS} au plus).")
    ns = Namespace([p["name"] for p in params_raw], raw.get("variables") or ["x"])
    parameters = [Parameter(p["name"], _domain(p),
                            any(re.search(r"\d[.,]\d", str(v)) for v in (p.get("values") or [])))
                  for p in params_raw]
    for d in raw.get("definitions") or []:
        ns.define(d["name"], d["expr"])

    constraints = []
    for text in raw.get("constraints") or []:
        m = PREDICATE_RE.match(text)
        if m:
            constraints.append(Constraint(text, m.group(1), None, ns.expr(m.group(2)), None))
        else:
            op, lhs, rhs = ns.relation(text)
            constraints.append(Constraint(text, "relation", op, lhs, rhs))

    clean = {**DEFAULT_CLEAN, **{k: v for k, v in (raw.get("clean") or {}).items() if v is not None}}
    clean["max_denominator"] = int(clean["max_denominator"])
    clean["max_abs"] = float(clean["max_abs"])
    if clean.get("rounding") is not None:
        clean["rounding"] = int(clean["rounding"])

    original = {}
    for p in parameters:
        if p.name not in (raw.get("original_values") or {}):
            raise TemplateError(f"Valeur d'origine manquante pour « {p.name} ».")
        original[p.name] = _number(raw["original_values"][p.name])

    parts = []
    for part in raw.get("parts") or []:
        task = dict(part.get("task") or {"type": "none"})
        if task.get("type") not in TASK_TYPES:
            raise TemplateError(f"Type de calcul inconnu : « {task.get('type')} ».")
        parts.append(Part(str(part.get("label") or ""), part.get("points"), part.get("text") or "", task))
    if not parts:
        raise TemplateError("Le modèle ne contient aucune question.")

    t = Template(raw=raw, number=str(raw.get("number") or ""), points=raw.get("points"),
                 topic=raw.get("topic"), intro=raw.get("intro") or "", ns=ns, parameters=parameters,
                 constraints=constraints, clean=clean, original_values=original, parts=parts)
    # Every placeholder of the texts must be readable now, not at sampling time.
    for text in [t.intro] + [p.text for p in parts]:
        for expr_text in placeholders(text):
            ns.expr(expr_text)
    return t


# The innermost {{...}}: in "u_{{{n}}}" the placeholder is "n" and the outer
# braces are LaTeX grouping.
PLACEHOLDER_RE = re.compile(r"\{\{([^{}]*?)\}\}")


def placeholders(text: str) -> list[str]:
    return [m.strip() for m in PLACEHOLDER_RE.findall(text or "")]


# --------------------------------------------------------------------------
# Constraints
# --------------------------------------------------------------------------

def _is_square(v) -> bool:
    v = sp.nsimplify(v)
    if not v.is_Rational or v < 0:
        return False
    p, q = sp.fraction(v)
    return sp.sqrt(p).is_Integer and sp.sqrt(q).is_Integer


def satisfies(t: Template, values: dict[str, sp.Rational]) -> bool:
    """Do these parameter values respect every constraint? (exact arithmetic)"""
    subs = {t.ns.params[k]: v for k, v in values.items()}
    for c in t.constraints:
        try:
            lhs = sp.simplify(c.lhs.subs(subs))
            if c.kind == "is_integer":
                ok = bool(lhs.is_Integer)
            elif c.kind == "is_square":
                ok = _is_square(lhs)
            elif c.kind == "is_positive":
                ok = bool(lhs.is_positive)
            else:
                rhs = sp.simplify(c.rhs.subs(subs))
                if lhs.has(sp.zoo, sp.nan) or rhs.has(sp.zoo, sp.nan):
                    return False
                ok = bool(COMPARISONS[c.op](lhs, rhs))
        except (TypeError, ZeroDivisionError):
            return False  # e.g. a comparison that cannot be decided
        if not ok:
            return False
    return True
