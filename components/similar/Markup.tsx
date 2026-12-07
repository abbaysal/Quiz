"use client";
// Shows the text markup shared with the server (api/generator/latex.py):
// $...$ inline math, $$...$$ displayed math (rendered by KaTeX), paragraphs
// separated by a blank line, list items on lines starting with "- ".
// Plain text is rendered as React text (escaped); only KaTeX's own output
// is inserted as HTML, with trust disabled (no \href, \url, \html...).
import katex from "katex";
import "katex/dist/katex.min.css";

const MATH = /(\$\$[\s\S]+?\$\$|\$[^$]+?\$)/g;

function Math({ tex, display }: { tex: string; display: boolean }) {
  const html = katex.renderToString(tex, {
    displayMode: display,
    throwOnError: false,
    trust: false,
    strict: "ignore",
    output: "html",
  });
  return <span className={display ? "block my-1" : ""} dangerouslySetInnerHTML={{ __html: html }} />;
}

function Inline({ text }: { text: string }) {
  const pieces = text.split(MATH);
  return (
    <>
      {pieces.map((p, i) => {
        if (p.startsWith("$$") && p.endsWith("$$") && p.length > 4) return <Math key={i} tex={p.slice(2, -2)} display />;
        if (p.startsWith("$") && p.endsWith("$") && p.length > 2) return <Math key={i} tex={p.slice(1, -1)} display={false} />;
        return <span key={i}>{p}</span>;
      })}
    </>
  );
}

export default function Markup({ text, className = "" }: { text: string; className?: string }) {
  const blocks = (text || "").trim().split(/\n\s*\n/).filter((b) => b.trim());
  return (
    <div className={`space-y-2 ${className}`}>
      {blocks.map((block, i) => {
        const lines = block.split("\n").filter((l) => l.trim());
        if (lines.length > 0 && lines.every((l) => l.trim().startsWith("- "))) {
          return (
            <ul key={i} className="list-disc pl-5">
              {lines.map((l, j) => (
                <li key={j}>
                  <Inline text={l.trim().slice(2)} />
                </li>
              ))}
            </ul>
          );
        }
        return (
          <p key={i}>
            <Inline text={lines.map((l) => l.trim()).join(" ")} />
          </p>
        );
      })}
    </div>
  );
}
