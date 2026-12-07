"""Create messy grade files, like the ones a teacher really has, to test the import.

Run:  python -m tests.fixtures.make_messy_files   (writes into tests/fixtures/files/)

1. wide_semicolon.csv      one row per student, ';' separator, decimal commas,
                           title line, "(/4)" in headers, a total /20, a footer
                           "Moyenne" row, an absent student, a blank cell, a wrong
                           total and a score above the maximum.
2. long_format.xlsx        one row per (student, question), several classes in one sheet.
3. one_sheet_per_class.xlsx  sheets 12A / 12B / 12C, a "Barème" row, a duplicate student.
4. merged_headers.xlsx     two-row header with merged "Exercice 1" / "Exercice 2" cells,
                           a merged title line with a written date, a rattrapage.
5. scanned_sheet.pdf       a photographed-looking paper sheet (rotated, noisy image in a PDF).
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

HERE = Path(__file__).resolve().parent / "files"

NAMES = ["Elif Kaya", "Hugo Martin", "Léa Dubois", "Mert Yılmaz", "Inès Petit", "Can Demir",
         "Nora Laurent", "Tom Roux", "Selin Aydın", "Paul Simon", "Zeynep Çelik", "Jules Faure"]


def wide_csv(path: Path) -> None:
    rng = np.random.default_rng(1)
    lines = ["Quiz 4 – Convexité – 12B – 09/10/2026;;;;;;;;",
             "N°;Nom;Prénom;Ex1 (/4);Ex2 (/4);Ex3 (/4);Ex4 (/4);Ex5 (/4);Total /20"]
    for i, full in enumerate(NAMES[:10]):
        first, last = full.split(" ")
        scores = rng.integers(0, 9, 5) / 2  # half points
        cells = [f"{s:g}".replace(".", ",") for s in scores]
        total = f"{scores.sum():g}".replace(".", ",")
        if i == 2:
            cells[1] = ""            # blank cell
            total = f"{scores.sum() - scores[1]:g}".replace(".", ",")
        if i == 4:
            total = "15"             # wrong total
            cells = ["3", "3", "3", "3", "1,5"]   # sum = 13.5
        if i == 6:
            cells[3] = "5"           # above the maximum (4)
            total = "x"
        if i == 8:
            cells, total = ["abs"] * 5, "abs"
        lines.append(";".join([str(i + 1), last.upper(), first] + cells + [total]))
    lines.append(";Moyenne;;2,1;2,3;1,9;2,0;2,2;10,5")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def long_xlsx(path: Path) -> None:
    rng = np.random.default_rng(2)
    wb = Workbook()
    ws = wb.active
    ws.title = "Résultats"
    ws.append(["Élève", "Classe", "Question", "Note", "Max"])
    for c, cls in enumerate(["12A", "12B"]):
        for full in NAMES[c * 5:(c + 1) * 5]:
            for q, mx in zip(["Q1", "Q2", "Q3", "Q4"], [5, 5, 4, 6]):
                ws.append([full, cls, q, float(rng.integers(0, mx + 1)), mx])
    wb.save(path)


def one_sheet_per_class(path: Path) -> None:
    rng = np.random.default_rng(3)
    wb = Workbook()
    wb.remove(wb.active)
    maxes = [3, 4, 4, 3, 6]
    for c, cls in enumerate(["12A", "12B", "12C"]):
        ws = wb.create_sheet(cls)
        ws.append(["Nom", "Q1", "Q2", "Q3", "Q4", "Q5", "Total"])
        ws.append(["Barème"] + maxes + [20])
        names = NAMES[c * 4:(c + 1) * 4]
        if cls == "12C":
            names = names + [names[0]]   # duplicate student
        for full in names:
            scores = [int(rng.integers(0, m + 1)) for m in maxes]
            ws.append([full] + scores + [sum(scores)])
    wb.save(path)


def merged_headers(path: Path) -> None:
    rng = np.random.default_rng(4)
    wb = Workbook()
    ws = wb.active
    ws.title = "Rattrapage"
    ws.append(["Rattrapage – Dérivation (12A) – 14 novembre 2026"])
    ws.merge_cells("A1:G1")
    ws.append(["Élève", "Exercice 1", None, "Exercice 2", None, None, "Note /20"])
    ws.merge_cells("B2:C2")
    ws.merge_cells("D2:F2")
    ws.merge_cells("A2:A3")
    ws.merge_cells("G2:G3")
    ws.append([None, "a", "b", "a", "b", "c", None])
    for cell in ws[2] + ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")
    maxes = [4, 4, 4, 4, 4]
    for full in NAMES[:6]:
        scores = [int(rng.integers(0, m + 1)) for m in maxes]
        ws.append([full] + scores + [sum(scores)])
    wb.save(path)


SCANNED_ROWS = [["Nom", "Q1", "Q2", "Q3", "Q4", "Total"],
                ["Elif Kaya", "3", "2,5", "4", "1", "10,5"],
                ["Hugo Martin", "4", "4", "3", "2", "13"],
                ["Léa Dubois", "1", "2", "0", "1,5", "4,5"],
                ["Mert Yılmaz", "4", "3", "4", "4", "15"]]


def scanned_pdf(path: Path) -> None:
    """Draw the table like a handwritten sheet, then rotate and add noise."""
    from PIL import Image, ImageDraw, ImageFilter

    img = Image.new("L", (1100, 520), 245)
    draw = ImageDraw.Draw(img)
    draw.text((40, 20), "Quiz 2 - Limites - 12C - 02/10/2026", fill=30)
    col_x = [40, 330, 470, 610, 750, 890, 1060]
    for r, row in enumerate(SCANNED_ROWS):
        y = 80 + r * 80
        draw.line([(40, y), (1060, y)], fill=60, width=2)
        for c, text in enumerate(row):
            draw.text((col_x[c] + 15, y + 30), text, fill=20)
    for x in col_x:
        draw.line([(x, 80), (x, 80 + 80 * len(SCANNED_ROWS))], fill=60, width=2)
    rng = np.random.default_rng(5)
    noise = rng.normal(0, 18, (img.height, img.width))
    img = Image.fromarray(np.clip(np.asarray(img, float) + noise, 0, 255).astype("uint8"))
    img = img.rotate(2.5, expand=True, fillcolor=235).filter(ImageFilter.GaussianBlur(0.8))
    img.convert("RGB").save(path, "PDF", resolution=150)


def make_all(folder: Path = HERE) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "wide": folder / "wide_semicolon.csv",
        "long": folder / "long_format.xlsx",
        "sheets": folder / "one_sheet_per_class.xlsx",
        "merged": folder / "merged_headers.xlsx",
        "scanned": folder / "scanned_sheet.pdf",
    }
    wide_csv(files["wide"])
    long_xlsx(files["long"])
    one_sheet_per_class(files["sheets"])
    merged_headers(files["merged"])
    scanned_pdf(files["scanned"])
    return files


if __name__ == "__main__":
    for kind, p in make_all().items():
        print(kind, p)
