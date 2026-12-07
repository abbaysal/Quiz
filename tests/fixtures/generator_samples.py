"""Five sample lycée questions as templates, written the way Claude is asked
to write them (api/ai.py, TEMPLATE_SCHEMA). Used by tests/test_generator.py."""

INT = {"max_denominator": 1, "max_abs": 200, "allow_symbolic": False, "rounding": None}


def param(name, lo, hi, exclude=()):
    return {"name": name, "min": lo, "max": hi, "exclude": list(exclude), "values": None}


SAMPLES = {
    # 1. Second-degree function: derivative and extremum (integer vertex).
    "trinome": {
        "number": "1", "title": "Exercice 1", "points": 4, "topic": "dérivation", "templatable": True,
        "intro": "Soit $f$ la fonction définie sur $\\mathbb{R}$ par $f(x) = {{f}}$.",
        "parameters": [param("a", -4, 4, [0]), param("b", -12, 12), param("c", -9, 9)],
        "definitions": [{"name": "f", "expr": "a*x^2 + b*x + c"}],
        "variables": ["x"],
        "constraints": ["Mod(b, 2*a) == 0", "b != 0"],
        "clean": INT,
        "original_values": {"a": "1", "b": "-4", "c": "3"},
        "parts": [
            {"label": "a", "points": 2, "text": "Calculer $f'(x)$.",
             "task": {"type": "derivative", "expr": "f", "var": "x"}},
            {"label": "b", "points": 2, "text": "En déduire l'extremum de $f$ sur $\\mathbb{R}$.",
             "task": {"type": "extremum", "expr": "f", "var": "x"}},
        ],
    },
    # 2. Quadratic equation with two integer roots (parametrised by its roots).
    "equation": {
        "number": "2", "title": "Exercice 2", "points": 3, "topic": "second degré", "templatable": True,
        "intro": "",
        "parameters": [param("k", -3, 3, [0]), param("r", -6, 6), param("s", -6, 6)],
        "definitions": [{"name": "g", "expr": "k*(x - r)*(x - s)"}],
        "variables": ["x"],
        "constraints": ["r < s", "r + s != 0"],
        "clean": INT,
        "original_values": {"k": "2", "r": "-1", "s": "3"},
        "parts": [{"label": "", "points": 3, "text": "Résoudre dans $\\mathbb{R}$ l'équation ${{g}} = 0$.",
                   "task": {"type": "solve_equation", "lhs": "g", "rhs": "0", "var": "x"}}],
    },
    # 3. Primitive and definite integral of a polynomial.
    "integrale": {
        "number": "3", "title": "Exercice 3", "points": 4, "topic": "intégrales", "templatable": True,
        "intro": "On considère la fonction $f$ définie sur $\\mathbb{R}$ par $f(x) = {{f}}$.",
        "parameters": [param("a", 1, 9), param("b", -6, 6, [0]), param("m", 1, 4)],
        "definitions": [{"name": "f", "expr": "a*x^2 + b"}],
        "variables": ["x"],
        "constraints": ["Mod(a*m^3, 3) == 0"],
        "clean": INT,
        "original_values": {"a": "3", "b": "2", "m": "2"},
        "parts": [
            {"label": "a", "points": 2, "text": "Déterminer une primitive $F$ de $f$ sur $\\mathbb{R}$.",
             "task": {"type": "integral", "expr": "f", "var": "x"}},
            {"label": "b", "points": 2, "text": "Calculer $\\displaystyle\\int_0^{{{m}}} f(x)\\,\\mathrm{d}x$.",
             "task": {"type": "integral", "expr": "f", "var": "x", "lower": "0", "upper": "m"}},
        ],
    },
    # 4. Geometric sequence: a term and a sum.
    "suite": {
        "number": "4", "title": "Exercice 4", "points": 4, "topic": "suites", "templatable": True,
        "intro": "$(u_n)$ est la suite géométrique de premier terme $u_0 = {{u}}$ et de raison $q = {{q}}$.",
        "parameters": [param("u", 1, 6), param("q", 2, 3), param("n", 3, 6)],
        "definitions": [],
        "variables": ["x"],
        "constraints": [],
        "clean": {"max_denominator": 1, "max_abs": 5000, "allow_symbolic": False, "rounding": None},
        "original_values": {"u": "3", "q": "2", "n": "5"},
        "parts": [
            {"label": "a", "points": 2, "text": "Calculer $u_{{{n}}}$.",
             "task": {"type": "sequence", "kind": "geometric", "first": "u", "first_index": "0",
                      "step": "q", "index": "n", "op": "term"}},
            {"label": "b", "points": 2, "text": "Calculer $S = u_0 + u_1 + \\dots + u_{{{n}}}$.",
             "task": {"type": "sequence", "kind": "geometric", "first": "u", "first_index": "0",
                      "step": "q", "index": "n", "op": "sum"}},
        ],
    },
    # 5. Binomial law: a probability (rounded to 10^-3) and the expectation.
    "binomiale": {
        "number": "5", "title": "Exercice 5", "points": 3, "topic": "probabilités", "templatable": True,
        "intro": "Un QCM comporte ${{n}}$ questions. Pour chacune, la probabilité de répondre juste au hasard "
                 "est ${{p}}$. On note $X$ le nombre de bonnes réponses.",
        "parameters": [param("n", 5, 12), {"name": "p", "min": None, "max": None, "exclude": [],
                                            "values": ["0.2", "0.25", "0.4", "0.5"]}, param("k", 1, 4)],
        "definitions": [],
        "variables": ["x"],
        "constraints": ["k < n"],
        "clean": {"max_denominator": 4, "max_abs": 100, "allow_symbolic": False, "rounding": 3},
        "original_values": {"n": "10", "p": "0.25", "k": "2"},
        "parts": [
            {"label": "a", "points": 2, "text": "Calculer $P(X = {{k}})$ (arrondir à $10^{-3}$).",
             "task": {"type": "binomial", "n": "n", "p": "p", "k": "k", "event": "eq"}},
            {"label": "b", "points": 1, "text": "Calculer l'espérance $E(X)$.",
             "task": {"type": "binomial", "n": "n", "p": "p", "event": "mean"}},
        ],
    },
}

# Extra templates covering the other task types (tangent, limit, inequality,
# system, transform, evaluate).
EXTRA = {
    "exponentielle": {
        "number": "6", "points": 5, "topic": "dérivation", "templatable": True,
        "intro": "Soit $g$ définie sur $\\mathbb{R}$ par $g(x) = {{g}}$.",
        "parameters": [param("a", 1, 5), param("b", -5, 5, [0])],
        "definitions": [{"name": "g", "expr": "(a*x + b)*exp(x)"}],
        "variables": ["x"], "constraints": [],
        "clean": {"max_denominator": 1, "max_abs": 100, "allow_symbolic": True, "rounding": None},
        "original_values": {"a": "2", "b": "-1"},
        "parts": [
            {"label": "a", "points": 2, "text": "Calculer $g'(x)$.",
             "task": {"type": "derivative", "expr": "g", "var": "x", "name": "g"}},
            {"label": "b", "points": 2, "text": "Déterminer la tangente à la courbe de $g$ en $0$.",
             "task": {"type": "tangent", "expr": "g", "var": "x", "at": "0", "name": "g"}},
            {"label": "c", "points": 1, "text": "Déterminer la limite de $g$ en $-\\infty$.",
             "task": {"type": "limit", "expr": "g", "var": "x", "to": "-oo", "name": "g"}},
        ],
    },
    "inequation": {
        "number": "7", "points": 2, "topic": "second degré", "templatable": True, "intro": "",
        "parameters": [param("r", -5, 5), param("s", -5, 5)],
        "definitions": [{"name": "h", "expr": "(x - r)*(x - s)"}],
        "variables": ["x"], "constraints": ["r < s"], "clean": INT,
        "original_values": {"r": "1", "s": "4"},
        "parts": [{"label": "", "points": 2, "text": "Résoudre ${{h}} < 0$.",
                   "task": {"type": "solve_inequality", "lhs": "h", "op": "<", "rhs": "0", "var": "x"}}],
    },
    "systeme": {
        "number": "8", "points": 2, "topic": "systèmes", "templatable": True, "intro": "",
        "parameters": [param("p", -5, 5), param("q", -5, 5)],
        "definitions": [], "variables": ["x", "y"], "constraints": [], "clean": INT,
        "original_values": {"p": "2", "q": "-1"},
        "parts": [{"label": "", "points": 2,
                   "text": "Résoudre le système $x + y = {{p + q}}$ et $2x - y = {{2*p - q}}$.",
                   "task": {"type": "system", "equations": ["x + y = p + q", "2*x - y = 2*p - q"],
                            "unknowns": ["x", "y"]}}],
    },
    "developpement": {
        "number": "9", "points": 2, "topic": "calcul", "templatable": True, "intro": "",
        "parameters": [param("a", 2, 6), param("b", 1, 7)],
        "definitions": [{"name": "A", "expr": "(a*x + b)^2"}],
        "variables": ["x"], "constraints": [], "clean": INT,
        "original_values": {"a": "3", "b": "2"},
        "parts": [
            {"label": "a", "points": 1, "text": "Développer $({{a}}x + {{b}})^2$.",
             "task": {"type": "transform", "expr": "(a*x + b)^2", "form": "expand", "var": "x"}},
            {"label": "b", "points": 1, "text": "Calculer cette expression pour $x = 1$.",
             "task": {"type": "evaluate", "expr": "(a*x + b)^2", "var": "x", "at": "1", "name": "A"}},
        ],
    },
}
