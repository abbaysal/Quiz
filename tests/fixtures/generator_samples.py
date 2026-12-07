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


def vals(name, values, exclude=()):
    return {"name": name, "min": None, "max": None, "values": [str(v) for v in values], "exclude": list(exclude)}


SYMB = {"max_denominator": 12, "max_abs": 1000, "allow_symbolic": True, "rounding": None}

# Question types of the class manual (Maths 12 OPE 2025-2026) that needed new
# tasks; each is modelled on an exercise of the manual (chapter.exercise).
MANUAL = {
    # 1.6.3  Déterminer l'ensemble de définition de h(x) = log(x^2 - 5x + 6).
    "domaine": {
        "number": "1", "points": 2, "topic": "logarithme", "templatable": True, "intro": "",
        "parameters": [param("r", -6, 6), param("s", -6, 6)],
        "definitions": [{"name": "h", "expr": "ln(x^2 - (r + s)*x + r*s)"}],
        "variables": ["x"], "constraints": ["r < s", "r + s != 0", "r*s != 0"], "clean": INT,
        "original_values": {"r": "2", "s": "3"},
        "parts": [{"label": "", "points": 2,
                   "text": "Déterminer l'ensemble de définition de la fonction $h(x) = {{h}}$.",
                   "task": {"type": "domain", "expr": "h", "var": "x", "name": "h"}}],
    },
    # 1.8.6  Déterminer la réciproque de f(x) = log_2(x + 7).
    "reciproque": {
        "number": "2", "points": 2, "topic": "logarithme", "templatable": True, "intro": "",
        "parameters": [vals("b", [2, 3, 5, 7]), param("a", 1, 9)],
        "definitions": [{"name": "f", "expr": "log(x + a, b)"}],
        "variables": ["x"], "constraints": [], "clean": SYMB,
        "original_values": {"b": "2", "a": "7"},
        "parts": [{"label": "", "points": 2,
                   "text": "Déterminer la réciproque de la fonction $f(x) = \\log_{{{b}}}(x + {{a}})$.",
                   "task": {"type": "inverse", "expr": "f", "var": "x", "name": "f"}}],
    },
    # 5.33  f'(x) = 4x + 5 et la courbe de f passe par (1 ; 4) : f(x) = ?
    "primitive": {
        "number": "3", "points": 2, "topic": "intégrales", "templatable": True, "intro": "",
        "parameters": [param("a", 2, 9), param("b", -9, 9, [0]), param("p", -3, 3), param("q", -9, 9)],
        "definitions": [{"name": "g", "expr": "a*x + b"}],
        "variables": ["x"], "constraints": ["Mod(a, 2) == 0"], "clean": INT,
        "original_values": {"a": "4", "b": "5", "p": "1", "q": "4"},
        "parts": [{"label": "", "points": 2,
                   "text": "Soit $f$ la fonction telle que $f'(x) = {{g}}$ et dont la courbe passe par le point "
                           "$({{p}} ; {{q}})$. Déterminer $f(x)$.",
                   "task": {"type": "primitive_condition", "expr": "g", "var": "x", "at": "p", "rhs": "q"}}],
    },
    # 5.63  Aire de la surface bornée entre y = 4 - x^2 et l'axe des abscisses.
    "aire": {
        "number": "4", "points": 2, "topic": "intégrales", "templatable": True, "intro": "",
        "parameters": [param("m", 1, 6)],
        "definitions": [{"name": "f", "expr": "m^2 - x^2"}],
        "variables": ["x"], "constraints": [], "clean": {**INT, "max_denominator": 3},
        "original_values": {"m": "2"},
        "parts": [{"label": "", "points": 2,
                   "text": "Quelle est l'aire de la surface bornée comprise entre la courbe d'équation "
                           "$y = {{f}}$ et l'axe des abscisses ?",
                   "task": {"type": "area", "expr": "f", "var": "x"}}],
    },
    # 8.4  x^2 + y^2 - 6x + 4y - 12 = 0 : centre et rayon.
    "cercle": {
        "number": "5", "points": 2, "topic": "cercles", "templatable": True, "intro": "",
        "parameters": [param("a", -6, 6, [0]), param("b", -6, 6, [0]), param("r", 2, 9)],
        "definitions": [{"name": "g", "expr": "x^2 + y^2 - 2*a*x - 2*b*y + a^2 + b^2 - r^2"}],
        "variables": ["x", "y"], "constraints": [], "clean": INT,
        "original_values": {"a": "3", "b": "-2", "r": "5"},
        "parts": [{"label": "", "points": 2,
                   "text": "L'équation ${{g}} = 0$ est-elle celle d'un cercle ? Si oui, déterminer son centre "
                           "et son rayon.",
                   "task": {"type": "circle", "kind": "center_radius", "expr": "g"}}],
    },
    # 8.3.1  C a pour centre T(5 ; 1) et pour rayon 3 : équation.
    "cercle_equation": {
        "number": "6", "points": 1, "topic": "cercles", "templatable": True, "intro": "",
        "parameters": [param("a", -9, 9, [0]), param("b", -9, 9, [0]), param("r", 1, 9)],
        "definitions": [], "variables": ["x", "y"], "constraints": [], "clean": INT,
        "original_values": {"a": "5", "b": "1", "r": "3"},
        "parts": [{"label": "", "points": 1,
                   "text": "Déterminer une équation du cercle de centre $T({{a}} ; {{b}})$ et de rayon ${{r}}$.",
                   "task": {"type": "circle", "kind": "equation", "cx": "a", "cy": "b", "radius": "r"}}],
    },
    # 7.4 / 7.11  Image d'un point par une rotation de centre C et d'angle pi/2.
    "rotation": {
        "number": "7", "points": 1, "topic": "isométries", "templatable": True, "intro": "",
        "parameters": [param("u", -6, 6), param("v", -6, 6), param("p", -6, 6), param("q", -6, 6),
                       vals("t", ["1/2", "1", "3/2"])],
        "definitions": [], "variables": ["x", "y"], "constraints": ["(u - p)^2 + (v - q)^2 > 0"], "clean": INT,
        "original_values": {"u": "2", "v": "1", "p": "1", "q": "1", "t": "1/2"},
        "parts": [{"label": "", "points": 1,
                   "text": "Soit $r$ la rotation de centre $C({{u}} ; {{v}})$ et d'angle ${{t*pi}}$. "
                           "Déterminer les coordonnées de l'image de $A({{p}} ; {{q}})$ par $r$.",
                   "task": {"type": "isometry", "kind": "rotation", "x0": "p", "y0": "q", "cx": "u", "cy": "v",
                            "angle": "t*pi"}}],
    },
    # 7.8  Image d'un point par la symétrie d'axe d.
    "symetrie": {
        "number": "8", "points": 1, "topic": "isométries", "templatable": True, "intro": "",
        "parameters": [param("k", -5, 5), param("p", -6, 6), param("q", -6, 6)],
        "definitions": [{"name": "d", "expr": "x - y + k"}], "variables": ["x", "y"],
        "constraints": ["p - q + k != 0"], "clean": INT,
        "original_values": {"k": "1", "p": "3", "q": "-2"},
        "parts": [{"label": "", "points": 1,
                   "text": "Soit $s$ la symétrie d'axe $d : {{d}} = 0$. Déterminer les coordonnées de "
                           "l'image de $A({{p}} ; {{q}})$ par $s$.",
                   "task": {"type": "isometry", "kind": "axial_symmetry", "x0": "p", "y0": "q", "expr": "d"}}],
    },
    # 8.5 / 8.6  Points d'intersection d'un cercle et d'une droite.
    "intersection": {
        "number": "9", "points": 2, "topic": "cercles", "templatable": True, "intro": "",
        "parameters": [param("r", 2, 13), param("k", -9, 9, [0])],
        "definitions": [], "variables": ["x", "y"],
        "constraints": ["2*r^2 - k^2 > 0", "is_square(2*r^2 - k^2)", "Mod(k + sqrt(2*r^2 - k^2), 2) == 0"],
        "clean": INT, "original_values": {"r": "5", "k": "1"},
        "parts": [{"label": "", "points": 2,
                   "text": "Déterminer les points d'intersection du cercle d'équation $x^2 + y^2 = {{r^2}}$ et "
                           "de la droite d'équation $y = x + {{k}}$.",
                   "task": {"type": "intersection", "equations": ["x^2 + y^2 = r^2", "y = x + k"],
                            "unknowns": ["x", "y"]}}],
    },
    # 6.7.1  sin(x) = -1/2 sur [-pi ; pi] (already supported: solve_equation on an interval).
    "trigo": {
        "number": "10", "points": 2, "topic": "trigonométrie", "templatable": True, "intro": "",
        "parameters": [vals("c", ["1/2", "-1/2"])],
        "definitions": [], "variables": ["x"], "constraints": [], "clean": SYMB,
        "original_values": {"c": "-1/2"},
        "parts": [{"label": "", "points": 2,
                   "text": "Résoudre l'équation $\\sin(x) = {{c}}$ sur $[-\\pi ; \\pi]$.",
                   "task": {"type": "solve_equation", "lhs": "sin(x)", "rhs": "c", "var": "x",
                            "lower": "-pi", "upper": "pi"}}],
    },
}
