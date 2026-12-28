"""``running-text-1``: set aside sentences that the reader took for result rows.

In a table the value is separated from the name by a column gap. In a sentence every word follows the previous one
at normal spacing. The rule uses this property of printed text, not the words of a laboratory, layout or language.
It is deliberately narrow: when a line may hold a result it stays, and the checks mark it. Lines set aside are never
lost: the trace lists them.
"""

from __future__ import annotations

from dataclasses import replace
from statistics import median

from ..geo.types import GeoDocument, GeoWord
from . import vocab
from .checks import check_row
from .types import S6_NON_RESULT, CandidateRow

RUNNING_TEXT_ID = "running-text-1"
_MIN_WORDS = 5             # shorter lines may be a name with an unusual printed result
_COLUMN_GAP = 0.6          # share of the text height; the reader splits words at the same distance


def _cells(words: list[GeoWord]) -> list[list[GeoWord]]:
    """Words grouped by normal spacing: a wider gap starts a new cell."""
    height = median(w.y1 - w.y0 for w in words)
    cells = [[words[0]]]
    for previous, word in zip(words, words[1:], strict=False):
        if word.x0 - previous.x1 > _COLUMN_GAP * height:
            cells.append([])
        cells[-1].append(word)
    return cells


def is_running_text(row: CandidateRow, doc: GeoDocument) -> bool:
    if len(row.line_ids) != 1 or not row.value or not row.analyte:
        return False
    line = doc.line(row.line_ids[0])
    if line is None or len(line.words) < _MIN_WORDS:
        return False
    first, *others = _cells(line.words)
    texts = [w.text for w in first]
    # The name and the value must be in one sentence, and no other cell may hold a result.
    # The reader may skip words between them, when the sentence crosses the space between two columns.
    name, value = row.analyte.split(), row.value.split()[0]
    if len(first) < _MIN_WORDS or texts[:len(name)] != name or value not in texts[len(name):]:
        return False
    if any(vocab.is_valid_value(" ".join(w.text for w in cell)) for cell in others) or vocab.is_valid_value(texts[-1]):
        return False
    if not vocab.is_valid_value(row.value):
        return True
    # A number or a result word inside a sentence: the line must also be recognised as text, and what follows the
    # value must be neither a unit nor a range.
    reasons = {r for s in check_row(row, doc) if s.code == S6_NON_RESULT for r in s.detail.split("+")}
    after = bool(row.unit and vocab.unit_problems(row.unit)) or bool(
        row.reference_range and not vocab.is_valid_range(row.reference_range))
    return after and bool(reasons & {"sentence", "non_result_cue"})


def set_aside(doc: GeoDocument, rows: list[CandidateRow]) -> tuple[GeoDocument, list[CandidateRow], list[dict]]:
    """Return the document with those lines marked, the remaining rows, and the lines set aside."""
    removed = {r.row_id: r for r in rows if is_running_text(r, doc)}
    if not removed:
        return doc, rows, []
    marked = [replace(r, row_type="running_text", emitted=False) if r.row_id in removed else r for r in doc.rows]
    lines = [{"row_id": r.row_id, "line_ids": list(r.line_ids), "text": doc.line(r.line_ids[0]).text}
             for r in removed.values()]
    return replace(doc, rows=marked), [r for r in rows if r.row_id not in removed], lines
