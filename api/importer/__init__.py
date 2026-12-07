"""Smart import: parse any grade file, map its columns, validate, save.

Pipeline:  parse.py    (file -> raw grids -> tables)
        -> mapping.py  (which column is what: remembered, AI, or heuristic)
        -> validate.py (deterministic checks, preview, blocks to save)

`prepare_import` chains the first two steps; the API then calls validate.
"""

from __future__ import annotations

from typing import Callable

from .. import ai
from . import mapping as mapping_mod
from .parse import ImportError_, build_tables, read_file


def prepare_import(filename: str, content: bytes, known_classes: list[str], known_topics: list[str],
                   find_remembered: Callable[[str], dict | None] = lambda sig: None,
                   use_ai: bool = True, documents_allowed: bool = False) -> dict:
    """Read the file and propose a mapping.

    Returns tables (sent back by the browser at each later step, so the server
    keeps no state), the layout signature, the mapping, where it came from,
    and the quiz settings guessed from the file name / title lines.
    """
    notes: list[str] = []
    parsed = read_file(filename, content)
    if parsed["kind"] == "document":
        if not ai.ai_enabled():
            raise ImportError_("Les PDF et les photos ne peuvent être lus que par l'IA, "
                               "qui est désactivée (pas de clé API). Utilisez un fichier Excel ou CSV.")
        if not documents_allowed:
            raise ImportError_("Confirmez l'envoi du document à l'IA (case à cocher) avant l'import.")
        extracted = ai.extract_table(content, parsed["media_type"], filename)
        if extracted.get("notes"):
            notes.append("Lecture du document : " + extracted["notes"])
        sheets = extracted["sheets"]
    else:
        sheets = parsed["sheets"]

    tables = build_tables(sheets)
    signature = mapping_mod.layout_signature(tables, filename)
    guess = mapping_mod.guess_mapping(tables, filename, known_topics, known_classes)
    settings = mapping_mod.infer_settings(tables, filename)

    remembered = find_remembered(signature)
    source = "heuristic"
    mapping = guess
    if remembered:
        mapping, source = mapping_mod.apply_remembered(remembered, guess), "remembered"
    elif use_ai and ai.ai_enabled():
        try:
            proposal = ai.suggest_mapping(mapping_mod.ai_description(tables, filename, known_topics, known_classes))
            mapping, sanitize_notes = mapping_mod.sanitize_mapping(proposal, tables)
            notes += sanitize_notes
            source = "ai"
            # The AI may have read a date/kind/title in the file: use it if found.
            for key in ("quiz_title", "quiz_date", "quiz_kind"):
                if proposal.get(key):
                    settings[key] = proposal[key]
        except ai.AIUnavailable as exc:
            notes.append(f"IA indisponible ({exc}) : correspondance devinée sans IA.")

    mapping, sanitize_notes = mapping_mod.sanitize_mapping(mapping, tables)
    notes += sanitize_notes
    return {"filename": filename, "tables": tables, "signature": signature, "mapping": mapping,
            "mapping_source": source, "settings": settings, "notes": notes}
