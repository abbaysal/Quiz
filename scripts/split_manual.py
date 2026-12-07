"""Split the class manual into one PDF per chapter (api/generator/manual/).

Run again when the manual changes (dev tool, needs pypdf):
    pip install pypdf
    python scripts/split_manual.py "Maths 12 OPE 2025-2026 (2).pdf" 5 11 19 33 47 59 61 69 72
The numbers are the first page (1-based) of each chapter, then the last page + 1.
Update CHAPTERS in api/generator/manual.py if the chapters change.
"""

import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

OUT = Path(__file__).resolve().parent.parent / "api" / "generator" / "manual"


def main(src: str, starts: list[int]) -> None:
    reader = PdfReader(src)
    OUT.mkdir(parents=True, exist_ok=True)
    for i in range(len(starts) - 1):
        writer = PdfWriter()
        for p in range(starts[i] - 1, starts[i + 1] - 1):
            writer.add_page(reader.pages[p])
        # Pages share fonts and images: keep one copy of each (8x smaller).
        writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
        for page in writer.pages:
            page.compress_content_streams()
        path = OUT / f"chapitre-{i + 1}.pdf"
        with open(path, "wb") as f:
            writer.write(f)
        print(path.name, path.stat().st_size // 1024, "Ko")


if __name__ == "__main__":
    main(sys.argv[1], [int(a) for a in sys.argv[2:]])
