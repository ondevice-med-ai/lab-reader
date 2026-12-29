"""``scan-pages-1``: words of the scanned pages, from an OCR engine chosen by the caller.

Each page is classified on its own from the objects of the PDF, before any OCR. A page without readable text of its
own is drawn as an image and read by the OCR. Text that a scanner added behind the image is never used: its origin
and quality are unknown. The words then go through the same column and row rules as native text.

The OCR is a function: a page image in, the printed pieces of text out. This module does not import an OCR engine,
so another engine can replace it without changing the rules. :mod:`lab_reader.ocr` provides one.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

if TYPE_CHECKING:
    from PIL import Image

SCAN_ID = "scan-pages-1"
RENDER_DPI = 200                 # every scanned page is drawn at this resolution, whatever the scanner used
LOW_RESOLUTION_DPI = 150         # below this, a lost decimal separator can go unnoticed
_MIN_IMAGE_SHARE = 0.5           # an image covering this share of the page is the page itself
_MIN_VISIBLE_CHARS = 200         # less printed text than this on such a page is a stamp or a footer
_MIN_HIDDEN_CHARS = 50           # more invisible text than this over an image was added by a scanner
_RESULT = re.compile(r"\d\s+(?:%|(?:10\S{0,3}/)?[^\W\d_]+/[^\W\d_]+)")          # "95 mg/dL", "4,2 10^3/uL"
_TEXT_HEIGHT = 0.7               # OCR boxes are drawn wider than the text they hold
_MAX_SKEW_DEG = 8
_SKEW_SEARCH_DEG = 1.0        # around the angle of the text
_TURNED_SHARE = 0.5              # share of pieces taller than wide on a page turned by 90 degrees
_UPRIGHT_SCORE = 0.85            # below this mean score, the page is also tried upside down

Quad = list[tuple[float, float]]


@dataclass(frozen=True)
class OcrWord:
    text: str
    score: float                 # 0-1, as given by the engine
    quad: Quad                   # corners in image pixels: top left, top right, bottom right, bottom left


@dataclass(frozen=True)
class OcrPiece:
    """Text found in one place of the image, with its words."""

    score: float
    quad: Quad
    words: list[OcrWord]


Ocr = Callable[["Image.Image"], list[OcrPiece]]


@dataclass
class PageInfo:
    page: int                    # 1-based
    source: str                  # "native" | "ocr"
    dpi: int | None = None       # resolution of the scanned image, None when the page holds no image
    hidden_text: bool = False    # the PDF also held text that was not used
    low_resolution: bool = False
    turned: int = 0              # degrees the page was turned to be read
    skew: float = 0.0            # degrees corrected
    n_words: int = 0

    def to_dict(self) -> dict:
        return dict(vars(self))


@dataclass(frozen=True)
class ScanWord:
    """Position on the straightened page (for the rules) and on the page as printed (to show it)."""

    text: str
    score: float
    place: tuple[float, float, float, float]
    box: tuple[float, float, float, float]


@dataclass
class ScanPage:
    width: float                 # of the straightened page, in points
    words: list[ScanWord] = field(default_factory=list)


# --------------------------------------------------------------------------- what kind of page is it

def classify(page: pdfium.PdfPage, number: int) -> PageInfo:
    """Native or scanned, from the objects of the page. Text drawn under the image counts as hidden."""
    width, height = page.get_size()
    left, bottom, right, top = page.get_bbox()
    area = max((right - left) * (top - bottom), 1.0)
    share, resolutions, visible, hidden, drawn = 0.0, [], 0, 0, False
    text = page.get_textpage()
    try:
        for obj in page.get_objects(max_depth=5):
            if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
                x0, y0, x1, y1 = obj.get_bounds()
                covered = max(0.0, min(x1, right) - max(x0, left)) * max(0.0, min(y1, top) - max(y0, bottom)) / area
                share += covered
                drawn = True
                if covered > 0 and x1 > x0 and y1 > y0:
                    px = obj.get_px_size()
                    # The weaker side counts. An image turned with the page has its sides swapped: long goes with long.
                    sides = zip(sorted(px), sorted((x1 - x0, y1 - y0)), strict=True)
                    resolutions.append((covered, 72 * min(pixels / points for pixels, points in sides)))
                if covered >= _MIN_IMAGE_SHARE:
                    hidden, visible = hidden + visible, 0
            elif obj.type == pdfium_c.FPDF_PAGEOBJ_TEXT:
                n = max(pdfium_c.FPDFTextObj_GetText(obj.raw, text.raw, None, 0) // 2 - 1, 0)
                if pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw) == pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE:
                    hidden += n
                else:
                    visible += n
            else:
                drawn = True
        readable = text.count_chars() > 0
        # A few results printed over a letterhead image are native text.
        results = not hidden and 0 < visible < _MIN_VISIBLE_CHARS and len(_RESULT.findall(text.get_text_range())) >= 2
    finally:
        text.close()
    scanned = ((share >= _MIN_IMAGE_SHARE and (visible < _MIN_VISIBLE_CHARS or hidden >= _MIN_HIDDEN_CHARS))
               or (share > 0 and visible < _MIN_VISIBLE_CHARS and hidden >= _MIN_HIDDEN_CHARS)
               or (drawn and not visible and (hidden > 0 or not readable)))
    if not scanned or results or width <= 0 or height <= 0:
        return PageInfo(number, "native")
    # Scanners may store a coarse background and a sharp layer with the text: the sharpest large image counts.
    large = [dpi for covered, dpi in resolutions if covered >= 0.3] or [dpi for _, dpi in resolutions]
    dpi = max(large) if large else None
    return PageInfo(number, "ocr", dpi=dpi and round(dpi), hidden_text=hidden + visible > 0,
                    low_resolution=dpi is not None and dpi < LOW_RESOLUTION_DPI - 0.5)


# --------------------------------------------------------------------------- turned and tilted pages

def baseline_degrees(pieces: list[OcrPiece]) -> float:
    """The middle angle of the text itself, by length. Rough, but it never confuses one row with the next."""
    angles = []
    for (ax, ay), (bx, by), (cx, cy), (dx, dy) in (p.quad for p in pieces):
        length = math.dist((ax, ay), (bx, by))
        if length > 4 * math.dist((ax, ay), (dx, dy)):
            angles.append((math.degrees(math.atan2(by - ay + cy - dy, bx - ax + cx - dx)), length))
    half = sum(length for _, length in angles) / 2
    for angle, length in sorted(angles):
        half -= length
        if half <= 0:
            return max(-_MAX_SKEW_DEG, min(_MAX_SKEW_DEG, angle))
    return 0.0


def skew_degrees(centres: list[tuple[float, float]], around: float = 0.0) -> float:
    """The angle that puts the centres of the text on the fewest, fullest horizontal lines. It is searched close to the
    angle of the text: farther away, a whole column can line up with the row above or below."""
    def fullness(degrees: float) -> float:
        a = math.radians(degrees)
        lines: Counter[int] = Counter()
        for x, y in centres:
            v = (y * math.cos(a) - x * math.sin(a)) / 2       # lines two points high
            low = math.floor(v)
            lines[low] += low + 1 - v
            lines[low + 1] += v - low
        return sum(n * n for n in lines.values())

    if len(centres) < 3:
        return around
    steps = range(-round(_SKEW_SEARCH_DEG * 20), round(_SKEW_SEARCH_DEG * 20) + 1)
    return max((around + k / 20 for k in steps), key=lambda d: (fullness(d), -abs(d - around)))


def _mean_score(pieces: list[OcrPiece]) -> float:
    """Weighted by length, so that a few short pieces do not decide."""
    total = sum(len(w.text) for p in pieces for w in p.words)
    return sum(p.score * len(w.text) for p in pieces for w in p.words) / total if total else 0.0


def _is_turned(pieces: list[OcrPiece]) -> bool:
    long = [p for p in pieces if sum(len(w.text) for w in p.words) > 2]
    tall = sum(math.dist(p.quad[0], p.quad[3]) > math.dist(p.quad[0], p.quad[1]) for p in long)
    return bool(long) and tall / len(long) > _TURNED_SHARE


def _read_upright(image: Image.Image, ocr: Ocr) -> tuple[list[OcrPiece], int]:
    """OCR of the page, turned when the text is sideways or upside down. The extra passes run only when needed."""
    pieces = ocr(image)
    if not pieces:
        turns = (90, 270, 180)
    elif _is_turned(pieces):
        turns = (90, 270)
    elif _mean_score(pieces) < _UPRIGHT_SCORE:
        turns = (180,)
    else:
        return pieces, 0
    options = [(_mean_score(pieces) if turns == (180,) else 0.0, 0, pieces)]
    for turn in turns:
        turned = ocr(image.rotate(turn, expand=True))         # counter-clockwise
        if not _is_turned(turned):
            options.append((_mean_score(turned), turn, turned))
    _, turn, pieces = max(options, key=lambda o: o[0])
    return pieces, turn


def _unturn(x: float, y: float, turn: int, width: int, height: int) -> tuple[float, float]:
    """A pixel of the turned image on the image as drawn (``width`` x ``height``)."""
    if turn == 90:
        return width - y, x
    if turn == 180:
        return width - x, height - y
    if turn == 270:
        return y, height - x
    return x, y


def scan_page(page: pdfium.PdfPage, info: PageInfo, ocr: Ocr) -> ScanPage:
    """Read one scanned page and complete ``info``."""
    scale = RENDER_DPI / 72
    bitmap = page.render(scale=scale)
    try:
        image = bitmap.to_pil().convert("RGB")
        to_page = bitmap.get_posconv(page).to_page
        pieces, info.turned = _read_upright(image, ocr)
        page_height = page.get_height()
        upright_width, upright_height = image.size if info.turned in (0, 180) else image.size[::-1]
        centres = [(sum(x for x, _ in p.quad) / 4 / scale, sum(y for _, y in p.quad) / 4 / scale) for p in pieces]
        info.skew = round(skew_degrees(centres, baseline_degrees(pieces)), 2)
        cos, sin = math.cos(math.radians(info.skew)), math.sin(math.radians(info.skew))

        def straight(x: float, y: float) -> tuple[float, float]:
            dx, dy = x - upright_width / 2, y - upright_height / 2             # around the centre: nothing leaves the page
            return ((upright_width / 2 + dx * cos + dy * sin) / scale,
                    (upright_height / 2 + dy * cos - dx * sin) / scale)

        def printed(quad: Quad) -> tuple[float, float, float, float]:
            points = [to_page(*map(round, _unturn(x, y, info.turned, image.width, image.height))) for x, y in quad]
            xs, ys = [x for x, _ in points], [page_height - y for _, y in points]
            return min(xs), min(ys), max(xs), max(ys)

        out = ScanPage(upright_width / scale)
        for piece in pieces:
            corners = [straight(x, y) for x, y in piece.quad]
            centre = sum(y for _, y in corners) / 4            # one line height for all the words of a piece
            half = _TEXT_HEIGHT * (corners[3][1] + corners[2][1] - corners[0][1] - corners[1][1]) / 4
            for word in piece.words:
                if not word.text.strip():
                    continue
                xs = [straight(x, y)[0] for x, y in word.quad]
                out.words.append(ScanWord(word.text.strip(), min(word.score, piece.score),
                                          (min(xs), centre - half, max(xs), centre + half), printed(word.quad)))
        info.n_words = len(out.words)
        return out
    finally:
        bitmap.close()
