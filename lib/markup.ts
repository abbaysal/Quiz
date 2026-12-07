// Same rules as api/generator/markup.py: text that still holds LaTeX habits
// (\( \), \[ \], \textbf, \\, \item, \R...) is brought back to the app's
// markup before display, so no raw LaTeX code shows on screen.

const MATH = /(\$\$[\s\S]+?\$\$|\$[^$]+?\$)/g;
const isMath = (p: string) => /^(\$\$[\s\S]+?\$\$|\$[^$]+?\$)$/.test(p);

const MATH_MACROS: [RegExp, string][] = [
  [/\\R(?![a-zA-Z])/g, "\\mathbb{R}"],
  [/\\N(?![a-zA-Z])/g, "\\mathbb{N}"],
  [/\\Z(?![a-zA-Z])/g, "\\mathbb{Z}"],
  [/\\Q(?![a-zA-Z])/g, "\\mathbb{Q}"],
  [/\\C(?![a-zA-Z])/g, "\\mathbb{C}"],
  [/\\e(?![a-zA-Z])/g, "\\mathrm{e}"],
  [/\\ds(?![a-zA-Z])/g, "\\displaystyle"],
  [/\\vect(?![a-zA-Z])/g, "\\overrightarrow"],
  [/\\ensuremath(?![a-zA-Z])/g, ""],
];
const KEEP = "textbf|textit|textrm|textsf|texttt|emph|underline|text|mbox|textup|textnormal|uline";
const DROP_ALONE =
  /\\(?:large|Large|LARGE|huge|Huge|small|footnotesize|scriptsize|tiny|normalsize|bfseries|itshape|mdseries|rmfamily|centering|noindent|hfill|vfill|medskip|bigskip|smallskip|par|newpage|clearpage|pagebreak|maketitle|indent|raggedright|raggedleft|selectfont)(?![a-zA-Z])\s*/g;

function delimiters(t: string): string {
  return t
    .replace(/\\\[([\s\S]+?)\\\]/g, (_, m: string) => "$$" + m.trim() + "$$")
    .replace(/\\begin\{(equation|displaymath|math)\*?\}([\s\S]+?)\\end\{\1\*?\}/g, (_, __, m: string) => "$$" + m.trim() + "$$")
    .replace(/\\begin\{(align|eqnarray|gather)\*?\}([\s\S]+?)\\end\{\1\*?\}/g,
      (_, __, m: string) => "$$\\begin{aligned}" + m.trim().replace(/&=&/g, "&=") + "\\end{aligned}$$")
    .replace(/\\\(([\s\S]+?)\\\)/g, (_, m: string) => "$" + m.trim() + "$");
}

function plainText(t: string): string {
  t = t
    .replace(/\\begin\{(?:enumerate|itemize|description)\}(?:\[[^\]]*\])?/g, "\n\n")
    .replace(/\\end\{(?:enumerate|itemize|description)\}/g, "\n\n")
    .replace(/\\item(?:\[([^\]]*)\])?\s*/g, (_, l?: string) => "\n- " + (l ? l + " " : ""))
    .replace(/\\begin\{(?:center|flushleft|flushright|minipage|quote)\}(?:\[[^\]]*\])?(?:\{[^{}]*\})?/g, "\n")
    .replace(/\\end\{(?:center|flushleft|flushright|minipage|quote)\}/g, "\n")
    .replace(/\\\\(?:\[[^\]]*\])?|\\newline(?![a-zA-Z])/g, "\n")
    .replace(/\\(?:vspace|hspace|rule|setlength|label|ref|pagestyle|thispagestyle)\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})*/g, "")
    .replace(DROP_ALONE, "");
  const keep = new RegExp("\\\\(?:" + KEEP + ")\\{([^{}]*)\\}", "g");
  for (let i = 0; i < 3; i++) t = t.replace(keep, "$1");
  return t
    .replace(/\\(?:ldots|dots)(?![a-zA-Z])/g, "…")
    .replace(/\\og(?![a-zA-Z])\s*/g, "« ")
    .replace(/\s*\\fg(?![a-zA-Z])(?:\{\})?/g, " »")
    .replace(/\\([%&_#])/g, "$1")
    .replace(/\\\$/g, "＄")
    .replace(/\\[,;:! ]/g, " ")
    .replace(/~/g, " ")
    .replace(/\\[a-zA-Z]+\*?(?:\[[^\]]*\])?((?:\{[^{}]*\})*)/g, (_, args: string) =>
      Array.from(args.matchAll(/\{([^{}]*)\}/g)).map((m) => m[1] + " ").join(""))
    .replace(/(?<!\\)[{}]/g, "");
}

/** The text in the app's markup (only does work when the text holds a backslash). */
export function normalizeMarkup(raw: string): string {
  if (!raw || !raw.includes("\\")) return raw || "";
  const holders: string[] = [];
  let t = raw.replace(/\r\n/g, "\n").replace(/\{\{.+?\}\}(?!\})/g, (m) => "\u0000" + (holders.push(m) - 1) + "\u0000");
  t = delimiters(t);
  t = t.split(MATH).map((p) => (isMath(p) ? p : p.replace(/\\([RNZQC])(?![a-zA-Z])(\^\*|\^\+|\^-|_\+|_-)?/g,
    (_, s: string, e?: string) => "$\\mathbb{" + s + "}" + (e ?? "") + "$"))).join("");
  t = t.split(MATH).map((p) => (isMath(p) ? MATH_MACROS.reduce((acc, [re, r]) => acc.replace(re, r), p) : plainText(p))).join("");
  const out: string[] = [];
  for (const line of t.split("\n").map((l) => l.replace(/[ \t]+/g, " ").trim())) {
    const prev = out.length ? out[out.length - 1] : "";
    if (out.length && prev && line && line.startsWith("- ") !== prev.startsWith("- ")) out.push("");
    out.push(line);
  }
  t = out.join("\n").replace(/\n{3,}/g, "\n\n").trim();
  for (let i = 0; i < 2; i++) t = t.replace(/^(- .*)\n\n(?=- )/gm, "$1\n");
  return t.replace(/\u0000(\d+)\u0000/g, (_, i: string) => holders[Number(i)]);
}
