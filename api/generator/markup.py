"""Bring a text written in LaTeX back to the app's markup: $...$ / $$...$$
for mathematics, blank lines between paragraphs, "- " list items, and no
other LaTeX command outside mathematics.

Statements come from the teacher's .tex files or from Claude's reading of a
PDF; both can keep LaTeX habits (\\( \\), \\[ \\], \\textbf, \\\\, \\item, the
class's own macros such as \\R or \\question) that the interface would show as
raw code and that the generated .tex would not compile.
"""

from __future__ import annotations

import re

MATH_RE = re.compile(r"(\$\$[\s\S]+?\$\$|\$[^$]+?\$)")

# Macros of French maths preambles -> standard LaTeX (KaTeX and pdflatex know these).
MATH_MACROS = [
    (re.compile(r"\\R(?![a-zA-Z])"), r"\\mathbb{R}"),
    (re.compile(r"\\N(?![a-zA-Z])"), r"\\mathbb{N}"),
    (re.compile(r"\\Z(?![a-zA-Z])"), r"\\mathbb{Z}"),
    (re.compile(r"\\Q(?![a-zA-Z])"), r"\\mathbb{Q}"),
    (re.compile(r"\\C(?![a-zA-Z])"), r"\\mathbb{C}"),
    (re.compile(r"\\e(?![a-zA-Z])"), r"\\mathrm{e}"),
    (re.compile(r"\\ds(?![a-zA-Z])"), r"\\displaystyle"),
    (re.compile(r"\\vect(?![a-zA-Z])"), r"\\overrightarrow"),
    (re.compile(r"\\ensuremath(?![a-zA-Z])"), ""),
]

# Text commands whose argument is kept as plain text.
KEEP_ARGUMENT = r"textbf|textit|textrm|textsf|texttt|emph|underline|text|mbox|textup|textnormal|uline"
# Commands dropped with their argument(s).
DROP_WITH_ARGUMENTS = re.compile(r"\\(?:vspace|hspace|rule|setlength|label|ref|pagestyle|thispagestyle)\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})*")
# Commands dropped alone.
DROP_ALONE = re.compile(
    r"\\(?:large|Large|LARGE|huge|Huge|small|footnotesize|scriptsize|tiny|normalsize|bfseries|itshape|mdseries|"
    r"rmfamily|centering|noindent|hfill|vfill|medskip|bigskip|smallskip|par|newpage|clearpage|pagebreak|"
    r"maketitle|indent|raggedright|raggedleft|selectfont)(?![a-zA-Z])\s*")
SYMBOLS = [
    (re.compile(r"\\(?:ldots|dots)(?![a-zA-Z])"), "…"),
    (re.compile(r"\\og(?![a-zA-Z])\s*"), "« "),
    (re.compile(r"\s*\\fg(?![a-zA-Z])(?:\{\})?"), " »"),
    (re.compile(r"\\([%&_#])"), r"\1"),
    (re.compile(r"\\\$"), "＄"),  # a literal dollar must not open mathematics
    (re.compile(r"\\[,;:! ]"), " "),
    (re.compile(r"~"), " "),
]


SET_MACRO = re.compile(r"\\([RNZQC])(?![a-zA-Z])(\^\*|\^\+|\^-|_\+|_-)?")


def _math_delimiters(text: str) -> str:
    """\\( \\) -> $ $; \\[ \\] and display environments -> $$ $$."""
    text = re.sub(r"\\\[([\s\S]+?)\\\]", lambda m: f"$${m.group(1).strip()}$$", text)
    text = re.sub(r"\\begin\{(equation|displaymath|math)\*?\}([\s\S]+?)\\end\{\1\*?\}",
                  lambda m: f"$${m.group(2).strip()}$$", text)
    text = re.sub(r"\\begin\{(align|eqnarray|gather)\*?\}([\s\S]+?)\\end\{\1\*?\}",
                  lambda m: "$$\\begin{aligned}" + m.group(2).strip().replace("&=&", "&=") + "\\end{aligned}$$", text)
    return re.sub(r"\\\(([\s\S]+?)\\\)", lambda m: f"${m.group(1).strip()}$", text)


def _math(tex: str) -> str:
    for pattern, repl in MATH_MACROS:
        tex = pattern.sub(repl, tex)
    return tex


def _text(text: str) -> str:
    text = re.sub(r"\\begin\{(?:enumerate|itemize|description)\}(?:\[[^\]]*\])?", "\n\n", text)
    text = re.sub(r"\\end\{(?:enumerate|itemize|description)\}", "\n\n", text)
    text = re.sub(r"\\item(?:\[([^\]]*)\])?\s*", lambda m: f"\n- {m.group(1) + ' ' if m.group(1) else ''}", text)
    text = re.sub(r"\\begin\{(?:center|flushleft|flushright|minipage|quote)\}(?:\[[^\]]*\])?(?:\{[^{}]*\})?", "\n", text)
    text = re.sub(r"\\end\{(?:center|flushleft|flushright|minipage|quote)\}", "\n", text)
    text = re.sub(r"\\\\(?:\[[^\]]*\])?|\\newline(?![a-zA-Z])", "\n", text)
    text = DROP_WITH_ARGUMENTS.sub("", text)
    text = DROP_ALONE.sub("", text)
    for _ in range(3):  # nested \textbf{\emph{...}}
        text = re.sub(r"\\(?:" + KEEP_ARGUMENT + r")\{([^{}]*)\}", r"\1", text)
    for pattern, repl in SYMBOLS:
        text = pattern.sub(repl, text)
    # Any other command (e.g. the class's \question{a}{...}): keep its arguments' text.
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?((?:\{[^{}]*\})*)",
                  lambda m: "".join(a + " " for a in re.findall(r"\{([^{}]*)\}", m.group(1))), text)
    text = re.sub(r"(?<!\\)[{}]", "", text)  # braces of groups such as {\bf ...}
    return text


def normalize(text: str | None) -> str:
    """The text in the app's markup (idempotent: normalize(normalize(t)) == normalize(t))."""
    if not text:
        return text or ""
    # Template placeholders {{expression}} pass through untouched.
    holders: list[str] = []

    def hold(m: re.Match) -> str:
        holders.append(m.group(0))
        return f"\x00{len(holders) - 1}\x00"

    text = re.sub(r"\{\{.+?\}\}(?!\})", hold, str(text).replace("\r\n", "\n"))
    text = _math_delimiters(text)
    # Set symbols written as text macros, outside mathematics: \R -> $\mathbb{R}$.
    text = "".join(p if MATH_RE.fullmatch(p) else SET_MACRO.sub(
        lambda m: f"$\\mathbb{{{m.group(1)}}}{m.group(2) or ''}$", p) for p in MATH_RE.split(text))
    pieces = MATH_RE.split(text)
    out = []
    for p in pieces:
        if MATH_RE.fullmatch(p):
            out.append(_math(p))
        else:
            out.append(_text(p))
    text = "".join(out)
    # Tidy spaces and blank lines; a list starts a new paragraph.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    out_lines: list[str] = []
    for line in lines:
        prev = out_lines[-1] if out_lines else ""
        if out_lines and prev and (line.startswith("- ") != prev.startswith("- ")) and line:
            out_lines.append("")  # a list is a paragraph of its own
        out_lines.append(line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    text = re.sub(r"^(- .*)\n\n(?=- )", r"\1\n", text, flags=re.M)  # items of one list stay together
    text = re.sub(r"^(- .*)\n\n(?=- )", r"\1\n", text, flags=re.M)
    return re.sub(r"\x00(\d+)\x00", lambda m: holders[int(m.group(1))], text)


def normalize_quiz(quiz: dict) -> dict:
    """Every text of a quiz read from a statement (see api/ai.py: QUIZ_SCHEMA)."""
    for k in ("title", "subtitle", "instructions"):
        if isinstance(quiz.get(k), str):
            quiz[k] = normalize(quiz[k])
    for q in quiz.get("questions") or []:
        q["title"] = normalize(q.get("title"))
        q["intro"] = normalize(q.get("intro"))
        for p in q.get("parts") or []:
            p["text"] = normalize(p.get("text"))
    return quiz
