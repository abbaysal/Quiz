r"""French mathematical formatting and the LaTeX documents of a generated quiz.

Texts use a tiny markup, the same everywhere (AI output, web preview, LaTeX):
* math between $...$ (inline) or $$...$$ (displayed), written in LaTeX;
* paragraphs separated by a blank line;
* list items on lines starting with "- ".
No other LaTeX command is allowed in the text itself, so the same text can
be shown in the browser (KaTeX) and compiled by LaTeX.
"""

from __future__ import annotations

import re

import sympy as sp

# --------------------------------------------------------------------------
# Formatting SymPy objects the French way
# --------------------------------------------------------------------------


SEP = r" \,;\, "  # the French ";" separator, with its spaces kept in math mode


def fr(obj) -> str:
    """LaTeX of a SymPy object in French conventions: decimal comma, ln,
    intervals ]a ; b[, sets {a ; b}, +∞."""
    if isinstance(obj, (list, tuple)):
        return SEP.join(fr(o) for o in obj)
    if isinstance(obj, (int, float)):
        obj = sp.nsimplify(obj)
    if obj is sp.S.EmptySet:
        return r"\varnothing"
    if isinstance(obj, sp.FiniteSet):
        return r"\left\{" + SEP.join(fr(e) for e in sorted(obj, key=_sort_key)) + r"\right\}"
    if isinstance(obj, sp.Interval):
        left = "[" if not obj.left_open and obj.start.is_finite else "]"
        right = "]" if not obj.right_open and obj.end.is_finite else "["
        return rf"\left{left}{fr(obj.start)}{SEP}{fr(obj.end)}\right{right}"
    if isinstance(obj, sp.Union):
        return r" \cup ".join(fr(a) for a in sorted(obj.args, key=lambda s: _sort_key(s.inf)))
    if obj is sp.S.Reals:
        return r"\mathbb{R}"
    if obj == sp.oo:
        return r"+\infty"
    if obj == -sp.oo:
        return r"-\infty"
    # SymPy writes 2 x for a product with a letter and 2 \cdot 3 between numbers,
    # as in French; decimal_separator gives 0{,}5 and ln_notation gives \ln.
    return sp.latex(obj, ln_notation=True, decimal_separator="comma")


def _sort_key(v):
    try:
        return float(v)
    except TypeError:
        return 0.0


def fr_decimal(obj) -> str:
    """A rational with a short decimal expansion (5/2, 1/4, 3/10) written as a
    decimal (2,5 ; 0,25 ; 0,3); anything else as fr()."""
    if isinstance(obj, sp.Rational) and not obj.is_Integer:
        den = int(obj.q)
        twos = fives = 0
        while den % 2 == 0:
            den //= 2; twos += 1
        while den % 5 == 0:
            den //= 5; fives += 1
        digits = max(twos, fives)
        if den == 1 and digits <= 4:
            return fr_number(obj, digits)
    return fr(obj)


def fr_number(value, digits: int) -> str:
    """A decimal value rounded to `digits` places, with a decimal comma."""
    return f"{float(value):.{digits}f}".replace(".", "{,}")


def m(obj) -> str:
    """Inline math in the markup."""
    return f"${fr(obj)}$"


# --------------------------------------------------------------------------
# Markup -> LaTeX
# --------------------------------------------------------------------------

MATH_RE = re.compile(r"(\$\$.+?\$\$|\$.+?\$)", re.DOTALL)
TEXT_ESCAPES = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_",
                "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
FORBIDDEN_IN_MATH = re.compile(r"\\(input|include|write|immediate|openout|read|def|catcode|csname|"
                               r"usepackage|documentclass|begin\{document|end\{document|newcommand|"
                               r"renewcommand|let|special|directlua)\b", re.IGNORECASE)


def escape_text(text: str) -> str:
    return "".join(TEXT_ESCAPES.get(c, c) for c in text)


def clean_math(math: str) -> str:
    """Math comes from the AI or the teacher: refuse commands that could read
    or write files when the .tex is compiled."""
    if FORBIDDEN_IN_MATH.search(math):
        return r"\text{[formule retirée]}"
    return math


def markup_to_latex(text: str) -> str:
    """Convert the markup to LaTeX (text escaped, math kept)."""
    blocks = re.split(r"\n\s*\n", (text or "").strip())
    out = []
    for block in blocks:
        lines = block.split("\n")
        if all(line.strip().startswith("- ") for line in lines if line.strip()):
            items = [r"  \item " + _inline(line.strip()[2:]) for line in lines if line.strip()]
            out.append("\\begin{itemize}\n" + "\n".join(items) + "\n\\end{itemize}")
        else:
            out.append(_inline(" ".join(line.strip() for line in lines)))
    return "\n\n".join(out)


def _inline(text: str) -> str:
    parts = MATH_RE.split(text)
    res = []
    for p in parts:
        if p.startswith("$$"):
            res.append(r"\[" + clean_math(p[2:-2]) + r"\]")
        elif p.startswith("$") and p.endswith("$") and len(p) > 1:
            res.append("$" + clean_math(p[1:-1]) + "$")
        else:
            res.append(escape_text(p))
    return "".join(res)


# --------------------------------------------------------------------------
# Documents
# --------------------------------------------------------------------------

PREAMBLE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[french]{babel}
\usepackage{amsmath,amssymb}
\usepackage{enumitem}
\usepackage[margin=2cm]{geometry}
\setlength{\parindent}{0pt}
\setlength{\parskip}{0.5em}
\begin{document}
"""


def _points(points) -> str:
    if points in (None, ""):
        return ""
    p = float(points)
    text = f"{p:g}".replace(".", ",")
    return f"{text} point" + ("s" if p >= 2 else "")


def _header(quiz: dict, subtitle: str, with_name_line: bool) -> list[str]:
    lines = [r"\begin{center}", r"{\Large\bfseries " + escape_text(quiz.get("title") or "Évaluation") + r"}\\[0.3em]"]
    if subtitle:
        lines.append(r"{\large " + escape_text(subtitle) + r"}")
    lines.append(r"\end{center}")
    if with_name_line:
        lines.append(r"Nom : \dotfill\ Prénom : \dotfill\ Classe : \makebox[3cm]{\dotfill}")
        lines.append("")
    if quiz.get("instructions") and with_name_line:
        lines.append(markup_to_latex(quiz["instructions"]))
        lines.append("")
    return lines


def _question_heading(q: dict) -> str:
    title = q.get("title") or (f"Exercice {q['number']}" if q.get("number") else "Exercice")
    pts = _points(q.get("points"))
    return r"\textbf{" + escape_text(title) + "}" + (r"\hfill(" + pts + ")" if pts else "")


def build_documents(quiz: dict, questions: list[dict]) -> dict[str, str]:
    """Three .tex documents: the student version, the answer key and the
    worked solutions. `questions` are the rendered questions of ONE version:
    {number, title, points, intro, parts: [{label, points, text, answer, steps}]}."""
    docs = {}
    for kind, subtitle in (("sujet", quiz.get("subtitle") or ""), ("corrige", "Corrigé"),
                           ("solutions", "Solutions détaillées")):
        body = _header(quiz, subtitle, with_name_line=(kind == "sujet"))
        for q in questions:
            body.append(r"\medskip")
            body.append(_question_heading(q))
            body.append("")
            if q.get("intro"):
                body.append(markup_to_latex(q["intro"]))
            parts = q.get("parts") or []
            if len(parts) == 1 and not parts[0].get("label"):
                p = parts[0]
                body.append(markup_to_latex(p.get("text") or ""))
                if kind == "solutions" and p.get("steps"):
                    body.append("\\begin{itemize}[label=--]\n" + "\n".join(
                        r"  \item " + markup_to_latex(st) for st in p["steps"]) + "\n\\end{itemize}")
                if kind != "sujet":
                    body.append(r"\textit{Réponse :} " + markup_to_latex(p.get("answer") or ""))
                body.append("")  # end the paragraph before the next exercise
            elif parts:
                body.append(r"\begin{enumerate}[label=\alph*)]" if any(p.get("label") for p in parts)
                            else r"\begin{enumerate}")
                for p in parts:
                    item = r"\item " + markup_to_latex(p.get("text") or "")
                    if p.get("points") not in (None, "") and kind == "sujet" and len(parts) > 1:
                        item += r" \hfill{\small(" + _points(p["points"]) + ")}"
                    if kind == "corrige":
                        item += "\n\n" + r"\textit{Réponse :} " + markup_to_latex(p.get("answer") or "")
                    if kind == "solutions":
                        steps = p.get("steps") or []
                        if steps:
                            item += "\n\\begin{itemize}[label=--]\n" + "\n".join(
                                r"  \item " + markup_to_latex(s) for s in steps) + "\n\\end{itemize}"
                        item += "\n" + r"\textit{Réponse :} " + markup_to_latex(p.get("answer") or "")
                    body.append(item)
                body.append(r"\end{enumerate}")
        docs[kind] = PREAMBLE + "\n".join(body) + "\n\\end{document}\n"
    return docs
