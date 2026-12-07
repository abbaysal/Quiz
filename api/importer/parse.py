"""Read an uploaded file into raw grids, then find the table in each grid.

Supported directly: .csv / .txt (any delimiter, decimal comma), .xlsx / .xlsm
(several sheets, merged cells). PDFs and images are not read here: they go
to Claude's vision (api/ai.py: extract_table) which returns the same raw grids.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime

from openpyxl import load_workbook

TABLE_EXTENSIONS = {".csv", ".txt", ".tsv", ".xlsx", ".xlsm"}
DOCUMENT_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
MAX_UPLOAD_BYTES = 4 * 1024 * 1024  # Vercel functions accept ~4.5 MB request bodies

BAREME_PATTERN = re.compile(r"^\s*(bar[eè]me|max(imum)?|points?\s*max|sur|/)\b", re.IGNORECASE)
FOOTER_PATTERN = re.compile(r"^\s*(moyenne|moy\.?|m[ée]diane|[ée]cart[- ]type|min(imum)?|max(imum)?|total classe)\b",
                            re.IGNORECASE)


class ImportError_(ValueError):
    """A file we cannot read (message in French, shown to the teacher)."""


def extension(filename: str) -> str:
    m = re.search(r"\.[A-Za-z0-9]+$", filename or "")
    return m.group(0).lower() if m else ""


def cell_to_text(value) -> str:
    """Every cell becomes a string; numbers keep a dot decimal; dates ISO."""
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, float):
        return f"{value:g}" if value == value else ""
    return str(value).strip()


def to_number(text: str) -> float | None:
    """'2,5' -> 2.5, '3' -> 3.0, '' -> None, 'abs' -> None. Raises ValueError for other text."""
    s = str(text).strip().replace(" ", "").replace(" ", "")
    if s == "":
        return None
    s = s.replace(",", ".")
    return float(s)


def is_number(text: str) -> bool:
    try:
        return to_number(text) is not None
    except ValueError:
        return False


# --------------------------------------------------------------------------
# File -> raw grids  (list of sheets, each a list of rows of strings)
# --------------------------------------------------------------------------

def read_csv(content: bytes) -> list[dict]:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:5000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    return [{"name": "Feuille 1", "rows": rows}]


def read_xlsx(content: bytes) -> list[dict]:
    """Read every visible sheet; merged cells get the value of their top-left cell
    in every cell they cover (so a merged header "Exercice 1" spans its columns)."""
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True)
    except Exception as exc:  # corrupted or not really an Excel file
        raise ImportError_(f"Fichier Excel illisible ({exc.__class__.__name__}).") from exc
    sheets = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        grid = [[cell_to_text(c) for c in row] for row in ws.iter_rows(values_only=True)]
        for merged in ws.merged_cells.ranges:
            top_left = cell_to_text(ws.cell(merged.min_row, merged.min_col).value)
            for r in range(merged.min_row, merged.max_row + 1):
                for c in range(merged.min_col, merged.max_col + 1):
                    if r - 1 < len(grid) and c - 1 < len(grid[r - 1]):
                        grid[r - 1][c - 1] = top_left
        sheets.append({"name": ws.title, "rows": grid})
    return sheets


def read_file(filename: str, content: bytes) -> dict:
    """Return {"kind": "table", "sheets": [...]} or {"kind": "document", "media_type": ...}."""
    if len(content) > MAX_UPLOAD_BYTES:
        raise ImportError_("Fichier trop volumineux (4 Mo maximum).")
    ext = extension(filename)
    if ext in (".csv", ".txt", ".tsv"):
        return {"kind": "table", "sheets": read_csv(content)}
    if ext in (".xlsx", ".xlsm"):
        return {"kind": "table", "sheets": read_xlsx(content)}
    if ext in DOCUMENT_TYPES:
        return {"kind": "document", "media_type": DOCUMENT_TYPES[ext]}
    if ext == ".xls":
        raise ImportError_("Ancien format .xls : enregistrez le fichier en .xlsx puis réessayez.")
    raise ImportError_(f"Format non pris en charge ({ext or 'inconnu'}). "
                       "Formats acceptés : Excel (.xlsx), CSV, PDF, photo (PNG, JPG).")


# --------------------------------------------------------------------------
# Raw grid -> table (header, data rows, preamble, barème)
# --------------------------------------------------------------------------

def _trim(rows: list[list[str]]) -> list[list[str]]:
    """Pad rows to the same width and drop empty trailing columns."""
    width = max((len(r) for r in rows), default=0)
    rows = [r + [""] * (width - len(r)) for r in rows]
    while width and all(r[width - 1] == "" for r in rows):
        width -= 1
        rows = [r[:width] for r in rows]
    return rows


def _non_empty(row: list[str]) -> int:
    return sum(1 for c in row if c != "")


ABSENT_MARKS = {"abs", "abs.", "absent", "absente"}


def is_absent_mark(text: str) -> bool:
    """'abs' in a mark cell: the student was absent (a mark, not a header)."""
    return str(text).strip().lower() in ABSENT_MARKS


def _numeric(row: list[str]) -> int:
    return sum(1 for c in row if c != "" and (is_number(c) or is_absent_mark(c)))


def detect_table(sheet: dict) -> dict | None:
    """Find header rows, data rows, a barème row and preamble lines in a grid.

    * A data row has at least 2 numeric cells.
    * A barème row is a numeric row whose first text says "barème", "max", "sur"...
    * The header is the block of (up to 3) rows just above the first data row;
      multi-row headers (merged "Exercice 1" over "a | b") are joined: "Exercice 1 a".
    * Rows above the header are the preamble (title, class, date...).
    * Footer rows ("Moyenne", "Écart-type"...) at the bottom are dropped.
    """
    rows = _trim([list(r) for r in sheet["rows"]])
    if not rows:
        return None
    first_text = lambda r: next((c for c in r if c != "" and not is_number(c)), "")

    def numbered_header(r):
        # "Nom | 1 | 2 | 3 | 4": questions numbered 1, 2, 3... is a header, not data.
        nums = [to_number(c) for c in r if c != "" and is_number(c)]
        return len(nums) >= 3 and nums == list(range(1, len(nums) + 1))

    bareme_idx, first_data = None, None
    for i, r in enumerate(rows):
        if _numeric(r) >= 2 and not (first_data is None and numbered_header(r)):
            if BAREME_PATTERN.match(first_text(r)) and first_data is None:
                bareme_idx = i
                continue
            first_data = i
            break
    if first_data is None:
        return None

    # Header block: non-empty rows directly above the data (skipping the barème).
    header_idx = []
    i = (bareme_idx if bareme_idx is not None and bareme_idx < first_data else first_data) - 1
    def merged_title(r):
        # A title merged across the whole width repeats one value in every cell.
        return len({c for c in r if c != ""}) == 1

    while i >= 0 and len(header_idx) < 3 and _non_empty(rows[i]) >= 2 and not merged_title(rows[i]) and (
            _numeric(rows[i]) < _non_empty(rows[i]) or numbered_header(rows[i])):
        header_idx.insert(0, i)
        i -= 1
    preamble = [" ".join(dict.fromkeys(c for c in rows[j] if c))  # dict.fromkeys: merged cells once
                for j in range(0, (header_idx[0] if header_idx else first_data)) if _non_empty(rows[j])]

    width = len(rows[0])
    header_rows = [rows[j] for j in header_idx]
    # Forward-fill upper header rows to the right (CSV files lose merged cells).
    filled = []
    for k, hr in enumerate(header_rows):
        hr = list(hr)
        if k < len(header_rows) - 1:
            for c in range(1, width):
                if hr[c] == "" and header_rows[-1][c] != "":
                    hr[c] = hr[c - 1]
        filled.append(hr)
    names = []
    for c in range(width):
        parts = []
        for hr in filled:
            if hr[c] and hr[c] not in parts:
                parts.append(hr[c])
        names.append(" ".join(parts) if parts else f"Colonne {c + 1}")
    seen = {}
    for c, n in enumerate(names):  # make names unique
        if n in seen:
            seen[n] += 1
            names[c] = f"{n} ({seen[n]})"
        else:
            seen[n] = 1

    data, row_numbers, footer = [], [], []
    for j in range(first_data, len(rows)):
        r = rows[j]
        if _non_empty(r) == 0:
            continue
        if FOOTER_PATTERN.match(first_text(r)):
            footer.append(j + 1)
            continue
        data.append(r)
        row_numbers.append(j + 1)  # 1-based row number in the original sheet

    bareme = None
    if bareme_idx is not None:
        bareme = {names[c]: rows[bareme_idx][c] for c in range(width) if is_number(rows[bareme_idx][c])}
    return {
        "sheet": sheet["name"],
        "header": names,
        "header_rows": header_rows,
        "preamble": preamble,
        "rows": data,
        "row_numbers": row_numbers,
        "bareme": bareme,
        "dropped_footer_rows": footer,
    }


def build_tables(sheets: list[dict]) -> list[dict]:
    """Detect a table in every sheet; sheets without a table are ignored."""
    tables = [t for t in (detect_table(s) for s in sheets) if t is not None]
    if not tables:
        raise ImportError_("Aucun tableau de notes trouvé (il faut au moins une ligne avec deux nombres).")
    return tables
