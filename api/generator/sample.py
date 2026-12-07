"""Draw parameter values, compute, verify, and keep only good variants.

For one template:
1. `analyse_original` computes the original question with its own values:
   this gives the reference profile (method, number of solutions...), the
   number of solution steps and the size of the numbers. If the original
   itself fails the checks, the template is inconsistent and is not used.
2. `sample_variants` draws parameter values (all combinations in random
   order when there are few, random draws otherwise), and keeps a candidate
   only if:
     * every constraint holds (exact arithmetic),
     * SymPy solves every part (tasks.py),
     * every answer passes its independent check (verify.py),
     * every answer is "clean" (integers or simple fractions, as the
       template asks),
     * the profile and the number of steps are the same as the original's,
     * the numbers are not much bigger than the original's,
     * it is not the original or an already chosen variant.
"""

from __future__ import annotations

import difflib
import itertools
import re
import time
from dataclasses import dataclass, field

import numpy as np
import sympy as sp

from .latex import fr, fr_decimal
from .tasks import Result, TaskError, compute
from .templates import PLACEHOLDER_RE, Template, TemplateError, satisfies
from .verify import VerificationError, check, clean_problem, number_size, step_count

MAX_EXHAUSTIVE = 20000
MAX_DRAWS = 20000
TIME_BUDGET = 6.0  # seconds per question and per request (serverless time limit)


def size_limit(original_size: int) -> int:
    """Variants may use numbers up to twice as big as the original's (or +10)."""
    return max(2 * original_size, original_size + 10)


@dataclass
class Analysis:
    profile: tuple
    steps: int
    size: int
    question: dict


@dataclass
class Report:
    tried: int = 0
    rejected: dict = field(default_factory=dict)

    def reject(self, reason: str) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

def render_text(t: Template, values: dict, text: str) -> str:
    """Replace each {{expression}} by its value, in LaTeX. A placeholder written
    outside $...$ is put between $ signs."""
    subs = {t.ns.params[k]: v for k, v in values.items()}
    decimal = {p.name for p in t.parameters if p.decimal}
    out, last = [], 0
    for mt in PLACEHOLDER_RE.finditer(text or ""):
        before = text[last:mt.start()]
        out.append(before)
        inside_math = "".join(out).count("$") % 2 == 1
        inner = mt.group(1).strip()
        value = t.ns.expr(inner).subs(subs)
        # "x + {{k}}" with k = -2 is written "x - 2", not "x + -2".
        sign = re.search(r"([+-])\s*$", out[-1]) if inside_math else None
        if sign and value.is_number and value.is_negative:
            out[-1] = out[-1][:sign.start(1)] + ("-" if sign.group(1) == "+" else "+") + out[-1][sign.end(1):]
            value = -value
        if inner in decimal:
            latex = fr_decimal(value)
        else:
            latex = fr(sp.expand(value) if value.is_polynomial() and value.free_symbols else value)
        out.append(latex if inside_math else f"${latex}$")
        last = mt.end()
    out.append((text or "")[last:])
    return "".join(out)


def render_question(t: Template, values: dict, results: list[Result]) -> dict:
    return {
        "number": t.number,
        "title": t.raw.get("title"),
        "points": t.points,
        "topic": t.topic,
        "intro": render_text(t, values, t.intro),
        "parts": [{"label": p.label, "points": p.points, "text": render_text(t, values, p.text),
                   "answer": r.answer_text, "steps": r.steps, "verified": p.task["type"] != "none"}
                  for p, r in zip(t.parts, results)],
    }


def similarity(rendered: dict, original_text: str) -> float:
    """How close the template, filled with the original values, is to the
    original question text (1 = identical once spaces and braces are removed)."""
    def norm(s):
        return re.sub(r"[\s{}$\\]", "", s or "").lower()
    text = rendered["intro"] + " " + " ".join(p["text"] for p in rendered["parts"])
    return difflib.SequenceMatcher(None, norm(text), norm(original_text)).ratio()


# --------------------------------------------------------------------------
# Solving one set of values
# --------------------------------------------------------------------------

def solve_all(t: Template, values: dict) -> list[Result]:
    """Compute and verify every part. Raises TaskError / VerificationError."""
    results = []
    for part in t.parts:
        r = compute(t, values, part.task)
        check(t, values, part.task, r)
        problem = clean_problem(r, t.clean)
        if problem:
            raise VerificationError(f"réponse non « propre » : {problem}")
        results.append(r)
    return results


def analyse_original(t: Template) -> Analysis:
    if not satisfies(t, t.original_values):
        raise TemplateError("Les valeurs de la question d'origine ne respectent pas les contraintes du modèle.")
    try:
        results = solve_all(t, t.original_values)
    except (TaskError, VerificationError) as exc:
        raise TemplateError(f"La question d'origine ne passe pas les vérifications : {exc}") from None
    return Analysis(profile=tuple(r.profile for r in results), steps=step_count(results),
                    size=number_size(t.original_values, results),
                    question=render_question(t, t.original_values, results))


def values_key(values: dict) -> tuple:
    return tuple(sorted((k, str(v)) for k, v in values.items()))


# --------------------------------------------------------------------------
# Sampling
# --------------------------------------------------------------------------

def _candidates(t: Template, rng: np.random.Generator):
    domains = [p.values for p in t.parameters]
    names = [p.name for p in t.parameters]
    total = int(np.prod([len(d) for d in domains])) if domains else 1
    if total <= MAX_EXHAUSTIVE:
        combos = list(itertools.product(*domains))
        for i in rng.permutation(len(combos)):
            yield dict(zip(names, combos[i]))
    else:
        for _ in range(MAX_DRAWS):
            yield {n: d[int(rng.integers(len(d)))] for n, d in zip(names, domains)}


def sample_variants(t: Template, original: Analysis, n: int, seed: int,
                    exclude: list[dict] | None = None, time_budget: float = TIME_BUDGET):
    """Up to n new verified variants. Returns (variants, report)."""
    rng = np.random.default_rng(seed)
    seen = {values_key(t.original_values)} | {values_key({k: sp.Rational(str(v)) for k, v in e.items()})
                                              for e in exclude or []}
    limit = size_limit(original.size)
    variants, report, start = [], Report(), time.monotonic()
    for values in _candidates(t, rng):
        if len(variants) >= n or time.monotonic() - start > time_budget:
            break
        key = values_key(values)
        if key in seen:
            continue
        seen.add(key)
        report.tried += 1
        try:
            if not satisfies(t, values):
                report.reject("contraintes non respectées")
                continue
            results = solve_all(t, values)
        except (TaskError, TemplateError):
            report.reject("calcul impossible")
            continue
        except VerificationError as exc:
            report.reject("réponse non propre" if "propre" in str(exc) else "vérification échouée")
            continue
        profile = tuple(r.profile for r in results)
        steps = step_count(results)
        if profile != original.profile or steps != original.steps:
            report.reject("structure différente de l'original")
            continue
        size = number_size(values, results)
        if size > limit:
            report.reject("nombres trop grands")
            continue
        variants.append({
            "values": {k: str(v) for k, v in values.items()},
            "question": render_question(t, values, results),
            "steps": steps,
            "size": size,
            "original_steps": original.steps,
            "original_size": original.size,
        })
    return variants, report
