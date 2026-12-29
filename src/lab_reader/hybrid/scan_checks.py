"""``scan-checks-1``: extra checks for rows read by OCR.

An OCR error can look like a valid value: "2.6" read as "26" has a high score. These checks compare the printed fields
of a row with each other. They only mark the row for a check, they never correct it. They run on scanned pages only,
because on native text the same oddities are what the laboratory printed.
"""

from __future__ import annotations

import re

from ..geo.scan import PageInfo
from ..geo.types import GeoDocument, GeoWord
from . import spans
from .types import FIELDS, CandidateRow, Signal

SCAN_CHECKS_ID = "scan-checks-1"
S4_VALUE_SHAPE = "S4_value_shape"          # same code as in checks-1
S9_LOW_RESOLUTION = "S9_low_resolution"
S9_LOW_CONFIDENCE = "S9_low_confidence"
S9_DECIMALS = "S9_decimals"
S9_FAR_FROM_RANGE = "S9_far_from_range"
S9_UNIT = "S9_unit"
S9_FLAG = "S9_flag"

_MIN_SCORE = 0.8
_FAR = 3                         # times above the upper or below the lower limit
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_N = r"\d+(?:[.,]\d+)?"
_VALUE = re.compile(rf"[<>≤≥=]*[+-]?{_N}(?:[-–:/]{_N})?\+?")           # "4.2", "<0,6", "1:160", "0-2", "1+"
_RANGE = re.compile(rf"\(?([+-]?{_N})[-–−]([+-]?{_N})\)?")
_POWER = re.compile(r"x?10[°º\d]*/", re.I)                  # "10³/µL" read as "103/µL"
_NO_SLASH = re.compile(r"[mµμunpfk]?(?:g|mol|iu|ui|u|eq|k)[dmcµμu]?l", re.I)        # "mg/dL" read as "mgdL"


def _numbers(text: str | None) -> list[str]:
    return _NUMBER.findall((text or "").replace(" ", ""))


def _float(number: str) -> float:
    return float(number.replace(",", "."))


def _limits(text: str | None) -> tuple[float | None, float | None]:
    both = _RANGE.fullmatch((text or "").replace(" ", ""))
    if both:
        return _float(both[1]), _float(both[2])
    numbers = [_float(n) for n in _numbers(text)]
    if len(numbers) == 2:
        return numbers[0], numbers[1]
    if len(numbers) == 1 and re.search(r"[<≤]", text or ""):
        return None, numbers[0]
    if len(numbers) == 1 and re.search(r"[>≥]", text or ""):
        return numbers[0], None
    return None, None


def field_words(doc: GeoDocument, row: CandidateRow) -> dict[str, list[tuple[str, GeoWord]]]:
    """The words each field was read from, with their line. Empty when the fields cannot be placed on the lines."""
    tokens = spans.tokens_of(doc, row.line_ids)
    words = [(t.line_id, w) for t, w in zip(tokens, (w for ln in doc.lines if ln.line_id in set(row.line_ids)
                                                     for w in ln.words), strict=True)]
    fields = row.fields()
    runs = spans.assign(fields, tokens)
    if runs is None:             # one field was rebuilt by the rules: place the others
        rest = ({f: v for f, v in fields.items() if f != left} for left in ("analyte", "reference_range", "unit", "flag"))
        runs = next((r for r in (spans.assign(some, tokens) for some in rest) if r), {})
    return {f: words[a:b] for f, (a, b) in runs.items()}


def _row_signals(row: CandidateRow, doc: GeoDocument, prints_flags: bool) -> list[tuple[str, str]]:
    out = []
    # A weak dash in the range does not make the row doubtful.
    placed = field_words(doc, row)
    if all(f in placed for f, v in row.fields().items() if v):
        words = [w for f, ws in placed.items() for _, w in ws if f != "reference_range" or w.text not in ("-", "–", "−")]
    else:
        words = [w for lid in row.line_ids for w in doc.line(lid).words]
    if min((w.score for w in words if w.score is not None), default=1.0) < _MIN_SCORE:
        out.append((S9_LOW_CONFIDENCE, "ocr_score"))
    unit = (row.unit or "").replace(" ", "")
    if _POWER.match(unit):
        out.append((S9_UNIT, "exponent"))
    elif _NO_SLASH.fullmatch(unit):
        out.append((S9_UNIT, "slash"))
    elif re.fullmatch(r"[HL]PF", unit, re.I):
        out.append((S9_UNIT, "slash"))
    elif "Ul" in unit:           # "UI" read with a small L
        out.append((S9_UNIT, "letter"))
    elif re.search(r"%[^\W\d_]", row.unit or ""):          # "n°/µL" read as "n°%µL"
        out.append((S9_UNIT, "percent"))
    if re.search(r"[↑↓⇑⇓▲▼]", row.value or ""):              # an arrow stuck to the number is a flag
        out.append((S9_FLAG, "stuck_to_value"))
    elif re.search(r"\d", row.value or "") and not _VALUE.fullmatch(row.value.replace(" ", "")):
        out.append((S4_VALUE_SHAPE, "scan"))                  # "9.4.2", "11,9H"
    values = _numbers(row.value)
    if len(values) != 1:
        return out
    if not unit and _limits(row.reference_range) != (None, None):        # a small "%" is easily lost
        out.append((S9_UNIT, "missing"))
    if not re.search(r"[.,]", values[0]) and any(re.search(r"[.,]", n) for n in _numbers(row.reference_range)):
        out.append((S9_DECIMALS, "range_has_decimals"))
    value, (low, high) = _float(values[0]), _limits(row.reference_range)
    if re.match(r"[<>≤≥=\s]*-", row.value or ""):
        value = -value
    if (high and high > 0 and value > _FAR * high) or (low and low > 0 and value < low / _FAR):
        out.append((S9_FAR_FROM_RANGE, "times_limit"))
    if prints_flags and (low is not None or high is not None) and not re.search(r"[<>≤≥]", row.value or ""):
        outside = (low is not None and value < low) or (high is not None and value > high)
        if outside != bool(row.flag):
            out.append((S9_FLAG, "missing" if outside else "unexpected"))
    return out


def run_scan_checks(doc: GeoDocument, rows: list[CandidateRow], pages: list[PageInfo]) -> dict[str, list[Signal]]:
    """Signals by row id, for the rows of the scanned pages."""
    scanned = {p.page: p for p in pages if p.source == "ocr"}
    prints_flags = any(r.flag for r in rows)
    out: dict[str, list[Signal]] = {}
    for row in rows:
        page = next((scanned.get(doc.line(lid).page) for lid in row.line_ids), None)
        if page is None:
            continue
        found = _row_signals(row, doc, prints_flags)
        if page.low_resolution:
            found.insert(0, (S9_LOW_RESOLUTION, f"dpi={page.dpi}"))
        if found:
            out[row.row_id] = [Signal(code, row.row_id, detail, list(row.line_ids)) for code, detail in found]
    return out


def scan_evidence(doc: GeoDocument, rows: list[CandidateRow], pages: list[PageInfo]) -> dict[str, dict]:
    """For every row of a scanned page and every field: the text the OCR read, its score and its place on the page."""
    scanned = {p.page for p in pages if p.source == "ocr"}
    out = {}
    for row in rows:
        if not any(doc.line(lid).page in scanned for lid in row.line_ids):
            continue
        placed = field_words(doc, row)
        out[row.row_id] = {f: [{"text": w.text, "score": None if w.score is None else round(w.score, 3),
                                "page": doc.line(lid).page, "box": [round(v, 2) for v in w.box or (w.x0, w.y0, w.x1, w.y1)]}
                               for lid, w in placed[f]] for f in FIELDS if f in placed}
    return out
