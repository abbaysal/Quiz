"""Split the class manual into sub-topics and exercises.

Reads the full manual PDF and writes, in api/generator/manual/:
  * index.json: chapters -> sections (1.4) -> sub-sections (1.4.2) -> exercises,
    with the page and the text of each exercise (for the search and the lists);
  * ex/<chapter>-<number>.png: one image per exercise, cut out of its page(s);
  * intro/<section id>.png: the text between a heading and its first exercise
    (a theorem, a reminder), when there is one.

Run again when the manual changes (dev tool, needs poppler-utils and Pillow):
    python scripts/index_manual.py "Maths 12 OPE 2025-2026 (2).pdf"
The layout rules below fit this manual (LaTeX, A4): headings "1.4" at the
left margin, "Exercice N." at the left margin or at the start of one of the
two columns of the "Pour s'entraîner" pages. Look at the images after a run.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops

OUT = Path(__file__).resolve().parent.parent / "api" / "generator" / "manual"
FIRST_PAGE = 5            # chapter 1 starts here (pages before: cover and contents)
DPI = 144                 # 2 pixels per PDF point
SCALE = DPI / 72
TOP, BOTTOM = 46, 787     # body of a page, without running head and page number
LEFT, RIGHT, MID = 38, 577, 316   # page body and the gap between the two columns
MARGIN = 2.5              # points kept above a block

WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>')
# Headings whose text layer lost a superscript or a space.
TITLE_FIX = {
    "3.3": "La fonction exponentielle eˣ et la fonction logarithme népérien ln(x)",
    "3.5": "Étude de fonctions (problèmes de synthèse)",
    "3.6.1": "En géométrie",
    "3.6.2": "En physique",
    "3.6.3": "En économie",
    "2.5.1": "Définition formelle d’une limite en un point",
}
HEADING = re.compile(r"^(\d)\.(\d+)(?:\.(\d+))?$")


@dataclass
class Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str


@dataclass
class Marker:
    kind: str           # chapter | section | subsection | exercise
    page: int
    y: float
    x: float
    column: str         # full | left | right
    chapter: int
    label: str = ""     # heading number ("1.4") or exercise number
    title: str = ""
    number: int | None = None
    y1: float = 0       # bottom of the marker's line


@dataclass
class Block:
    page: int
    y0: float
    y1: float
    x0: float
    x1: float


@dataclass
class Item:
    marker: Marker
    blocks: list[Block] = field(default_factory=list)


def read_words(pdf: Path) -> list[list[Word]]:
    raw = subprocess.run(["pdftotext", "-bbox-layout", str(pdf), "-"], capture_output=True, check=True).stdout
    pages = re.split(r"<page ", raw.decode("utf-8", errors="replace"))[1:]
    return [[Word(float(a), float(b), float(c), float(d), html.unescape(e).strip()) for a, b, c, d, e in WORD.findall(p)]
            for p in pages]


def lines_of(words: list[Word]) -> list[list[Word]]:
    """Words grouped into lines (same baseline within 3 points), left to right."""
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (round(w.y1), w.x0)):
        for line in lines:
            if abs(line[0].y1 - w.y1) < 3 and abs(line[0].y0 - w.y0) < 8:
                line.append(w)
                break
        else:
            lines.append([w])
    for line in lines:
        line.sort(key=lambda w: w.x0)
    return sorted(lines, key=lambda line: min(w.y0 for w in line))


def column_of(x: float) -> str:
    if abs(x - 51) < 3:
        return "left"
    if abs(x - 322) < 3:
        return "right"
    return "full"


def find_markers(pages: list[list[Word]]) -> list[Marker]:
    markers: list[Marker] = []
    chapter = 0
    for index in range(FIRST_PAGE - 1, len(pages)):
        page = index + 1
        lines = lines_of([w for w in pages[index] if TOP - 6 < w.y0 < BOTTOM + 2])
        for k, line in enumerate(lines):
            first = line[0]
            texts = [w.text for w in line]
            if first.text == "Chapitre" and len(line) == 2 and line[1].text.isdigit():
                chapter = int(line[1].text)
                title = " ".join(w.text for w in lines[k + 1]) if k + 1 < len(lines) else ""
                markers.append(Marker("chapter", page, first.y0, first.x0, "full", chapter, str(chapter), title))
                continue
            m = HEADING.match(first.text)
            if m and abs(first.x0 - 44.6) < 2 and int(m.group(1)) == chapter and len(line) > 1:
                kind = "subsection" if m.group(3) else "section"
                title = " ".join(texts[1:]).strip()
                title = TITLE_FIX.get(first.text, title)
                markers.append(Marker(kind, page, first.y0, first.x0, "full", chapter, first.text, title,
                                      y1=max(w.y1 for w in line)))
                continue
            # "Exercice N." may sit in the middle of a line (two columns): look at every word.
            for j, w in enumerate(line):
                if w.text != "Exercice" or column_of(w.x0) == "full" and abs(w.x0 - 44.6) > 2:
                    continue
                nxt = line[j + 1].text if j + 1 < len(line) else ""
                num = re.match(r"^(\d+)", nxt)
                markers.append(Marker("exercise", page, min(x.y0 for x in line if x.x0 >= w.x0 - 1 and
                                                             (column_of(w.x0) != "left" or x.x1 < MID)),
                                      w.x0, column_of(w.x0), chapter, nxt,
                                      number=int(num.group(1)) if num else None))
    # Exercise numbers that the text layer lost ("Exercice A)", a glyph): the
    # numbering runs on within a chapter, in reading order.
    last: dict[int, int] = {}
    ordered = sorted(markers, key=lambda m: (m.page, round(m.y / 6), m.x))
    for m in ordered:
        if m.kind == "chapter":
            last[m.chapter] = 0
        if m.kind != "exercise":
            continue
        expected = last.get(m.chapter, 0) + 1
        if m.number is None or m.number != expected and abs(m.number - expected) > 3:
            m.number = expected
        last[m.chapter] = m.number
    return ordered


def blocks_for(m: Marker, markers: list[Marker], pages: list[list[Word]]) -> list[Block]:
    """The area of the page(s) from a marker down to the next one that closes it."""
    def closes(o: Marker) -> bool:
        if (o.page, o.y) <= (m.page, m.y + 1) or o is m:
            return False
        if o.kind != "exercise":
            return True
        return m.column == "full" or o.column == "full" or o.column == m.column
    nxt = next((o for o in markers if closes(o)), None)
    if m.column == "left":
        x0, x1 = LEFT, MID
    elif m.column == "right":
        x0, x1 = MID, RIGHT
    else:
        x0, x1 = LEFT, RIGHT
    end_page = nxt.page if nxt else len(pages)
    if m.column != "full" and end_page > m.page:
        end_page = m.page  # a column block never runs onto the next page
    blocks = []
    for p in range(m.page, end_page + 1):
        y0 = m.y - MARGIN if p == m.page else TOP
        y1 = nxt.y - MARGIN if nxt and p == nxt.page else BOTTOM
        if m.column != "full":
            inside = [w for w in pages[p - 1] if y0 - 1 <= w.y0 and w.y1 <= y1 + 1 and x0 - 1 <= w.x0 and w.x1 <= x1 + 2]
            if inside:
                y1 = min(y1, max(w.y1 for w in inside) + 3)
        if y1 - y0 > 4:
            blocks.append(Block(p, y0, y1, x0, x1))
    return blocks


def text_in(blocks: list[Block], pages: list[list[Word]]) -> str:
    out = []
    for b in blocks:
        words = [w for w in pages[b.page - 1] if b.y0 - 1 <= w.y0 and w.y1 <= b.y1 + 2 and
                 b.x0 - 1 <= w.x0 and w.x1 <= b.x1 + 4]
        out.extend(" ".join(w.text for w in line) for line in lines_of(words))
    text = " ".join(out)
    return re.sub(r"\s+", " ", text).strip()


def render(pdf: Path, tmp: Path) -> dict[int, Image.Image]:
    subprocess.run(["pdftoppm", "-r", str(DPI), "-gray", "-png", "-f", str(FIRST_PAGE), str(pdf), str(tmp / "p")],
                   check=True)
    images = {}
    for f in sorted(tmp.glob("p-*.png")):
        images[int(f.stem.split("-")[1])] = Image.open(f).convert("L")
    return images


def drop_lone_rules(im: Image.Image) -> Image.Image:
    """Remove a thin horizontal line left alone at the bottom (end of a box,
    footnote rule), far below the last line of the exercise."""
    ink = ImageChops.invert(im).point(lambda v: 255 if v > 24 else 0)
    rows = [ink.crop((0, y, im.width, y + 1)).getbbox() is not None for y in range(im.height)]
    while True:
        filled = [y for y, r in enumerate(rows) if r]
        if not filled:
            return im
        bottom = filled[-1]
        top = bottom
        while top > 0 and rows[top - 1]:
            top -= 1
        above = [y for y in filled if y < top]
        if bottom - top > 5 or not above or top - above[-1] < 30:
            return im
        im = im.crop((0, 0, im.width, above[-1] + 1))
        rows = rows[: above[-1] + 1]


def trim(im: Image.Image) -> Image.Image:
    """Cut the white space around the ink, keeping a small border."""
    im = drop_lone_rules(im)
    box = ImageChops.invert(im).point(lambda v: 255 if v > 24 else 0).getbbox()
    if not box:
        return im
    pad = 10
    return im.crop((max(box[0] - pad, 0), max(box[1] - pad, 0), min(box[2] + pad, im.width), min(box[3] + pad, im.height)))


def cut(blocks: list[Block], images: dict[int, Image.Image]) -> Image.Image:
    parts = []
    for b in blocks:
        page = images[b.page]
        parts.append(page.crop((int(b.x0 * SCALE), int(b.y0 * SCALE), int(b.x1 * SCALE), int(b.y1 * SCALE))))
    # Same left edge for every part (pages of one exercise), then trim the whole.
    width = max(p.width for p in parts)
    out = Image.new("L", (width, sum(p.height for p in parts)), 255)
    y = 0
    for p in parts:
        out.paste(p, (0, y))
        y += p.height
    return trim(out)


def save(im: Image.Image, path: Path) -> None:
    # 16 grey levels (white stays white) are plenty for printed text and keep the files small.
    im.point(lambda v: min(255, round(v / 17) * 17)).save(path, optimize=True)


def main(src: str) -> None:
    pdf = Path(src)
    pages = read_words(pdf)
    markers = find_markers(pages)
    for d in ("ex", "intro"):
        shutil.rmtree(OUT / d, ignore_errors=True)
        (OUT / d).mkdir(parents=True)
    with tempfile.TemporaryDirectory() as t:
        images = render(pdf, Path(t))
        chapters: list[dict] = []
        exercises: list[dict] = []
        section = subsection = None
        for m in markers:
            if m.kind == "chapter":
                chapters.append({"number": m.chapter, "title": m.title, "page": m.page, "sections": []})
                section = subsection = None
                continue
            ch = chapters[-1]
            if m.kind in ("section", "subsection"):
                entry = {"id": m.label, "title": m.title, "page": m.page, "intro": None}
                # The text before the first exercise (theorem, reminder): kept when it is more than a line.
                blocks = blocks_for(m, markers, pages)
                body = [Block(b.page, m.y1 + 2 if i == 0 else b.y0, b.y1, b.x0, b.x1) for i, b in enumerate(blocks)]
                body = [b for b in body if b.y1 - b.y0 > 4]
                text = text_in(body, pages)
                if len(text) > 25:
                    name = f"{m.label}.png"
                    save(cut(body, images), OUT / "intro" / name)
                    entry["intro"] = {"image": f"intro/{name}", "text": text[:600]}
                if m.kind == "section":
                    section = {**entry, "subsections": []}
                    ch["sections"].append(section)
                    subsection = None
                else:
                    subsection = entry
                    if section is None or not m.label.startswith(section["id"] + "."):
                        section = {"id": m.label.rsplit(".", 1)[0], "title": "", "page": m.page, "intro": None,
                                   "subsections": []}
                        ch["sections"].append(section)
                    section["subsections"].append(subsection)
                continue
            blocks = blocks_for(m, markers, pages)
            name = f"{m.chapter}-{m.number}.png"
            im = cut(blocks, images)
            save(im, OUT / "ex" / name)
            text = text_in(blocks, pages)
            text = re.sub(r"^Exercice\s+\S+\s*", "", text)
            exercises.append({
                "id": f"{m.chapter}-{m.number}", "chapter": m.chapter, "number": m.number,
                "section": section["id"] if section else None,
                "subsection": subsection["id"] if subsection else None,
                "page": m.page, "pages": sorted({b.page for b in blocks}),
                "image": f"ex/{name}", "width": im.width, "height": im.height,
                "text": text[:1500],
            })
    ids = [e["id"] for e in exercises]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        print("Numéros en double :", dupes)
    index = {"manual": "Maths 12 OPE 2025-2026", "dpi": DPI, "chapters": chapters, "exercises": exercises}
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    size = sum(f.stat().st_size for f in (OUT / "ex").glob("*.png")) + sum(f.stat().st_size for f in (OUT / "intro").glob("*.png"))
    print(f"{len(chapters)} chapitres, {sum(len(c['sections']) for c in chapters)} sections, "
          f"{len(exercises)} exercices, images : {size // 1024} Ko")
    for c in chapters:
        nums = [e["number"] for e in exercises if e["chapter"] == c["number"]]
        missing = sorted(set(range(1, max(nums) + 1)) - set(nums)) if nums else []
        print(f"  chapitre {c['number']} : {len(nums)} exercices" + (f", manquants {missing}" if missing else ""))


if __name__ == "__main__":
    main(sys.argv[1])
