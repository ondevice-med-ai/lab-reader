"""Scanned pages with an invented OCR: which pages are read, where the words go, which rows are marked."""

import ctypes
import math

import pypdfium2 as pdfium
import pypdfium2.raw as c
import pytest

import lab_reader
from lab_reader import OcrPiece, OcrWord
from lab_reader.geo.scan import baseline_degrees, classify, skew_degrees
from lab_reader.hybrid.scan_checks import run_scan_checks

pytest.importorskip("PIL", reason="needs the optional extra 'scan'")
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

SIZE = (1654, 2339)              # A4 at 200 dpi
X = (100, 600, 850, 1150)
ROWS = [("Glucosio", "95", "mg/dL", "70 - 110"), ("Créatinine", "0,84", "mg/dL", "0,55 - 1,02"),
        ("Sodio", "141", "mmol/L", "136 - 145"), ("Potasio", "4,2", "mmol/L", "3,5 - 5,1")]


def pieces(rows=ROWS, degrees=0.0, score=0.99, place=lambda x, y: (x, y)):
    a = math.radians(degrees)

    def at(x, y):
        return place(x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))

    out = []
    for i, cells in enumerate(rows):
        y = 300 + 45 * i
        for x, text in zip(X, cells, strict=False):
            words = []
            for word in text.split():
                end = x + 15 * len(word)
                words.append(OcrWord(word, score, [at(x, y), at(end, y), at(end, y + 30), at(x, y + 30)]))
                x = end + 10
            if words:
                first, last = words[0].quad, words[-1].quad
                out.append(OcrPiece(score, [first[0], last[1], last[2], first[3]], words))
    return out


def upright_corners(found):
    """An OCR gives the corners from the top left of the image, also when the text is sideways."""
    def box(quad):
        xs, ys = [x for x, _ in quad], [y for _, y in quad]
        return [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]
    return [OcrPiece(p.score, box(p.quad), [OcrWord(w.text, w.score, box(w.quad)) for w in p.words]) for p in found]


def scan(path, pages=1, dpi=200):
    image = Image.new("L", (round(SIZE[0] * dpi / 200), round(SIZE[1] * dpi / 200)), 255)
    ImageDraw.Draw(image).rectangle((50, 50, 400, 55), fill=0)
    image.save(path, "PDF", resolution=dpi, save_all=True, append_images=[image] * (pages - 1))
    return path


def add_text(path, text, hidden, page=0, new_page=False):
    """Text over a page, or on a new one, as a scanner or another program would add it."""
    pdf = pdfium.PdfDocument(path.read_bytes())
    target = pdf.new_page(595, 842) if new_page else pdf[page]
    font = c.FPDFText_LoadStandardFont(pdf.raw, b"Helvetica")
    for i, line in enumerate(text):
        for x, cell in zip(X, line, strict=False):
            obj = c.FPDFPageObj_CreateTextObj(pdf.raw, font, 10)
            encoded = ctypes.create_string_buffer(cell.encode("utf-16-le") + b"\0\0")
            c.FPDFText_SetText(obj, ctypes.cast(encoded, c.FPDF_WIDESTRING))
            c.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x * 0.36, 700 - 16 * i)
            if hidden:
                c.FPDFTextObj_SetTextRenderMode(obj, c.FPDF_TEXTRENDERMODE_INVISIBLE)
            c.FPDFPage_InsertObject(target.raw, obj)
    target.gen_content()
    pdf.save(path)
    return path


def run(path, ocr):
    return lab_reader.run_document(path, "none", None, None, wrapped_ranges=True, row_provenance=True, ocr=ocr)[:2]


def test_scan_goes_through_the_same_rules(tmp_path):
    output, trace = run(scan(tmp_path / "a.pdf"), lambda image: pieces())
    assert [(r["analyte"], r["value"], r["unit"], r["reference_range"]) for r in output["results"]] == ROWS
    assert trace["status_counts"]["kept"] == 4
    page = trace["scan"]["pages"][0]
    assert (page["source"], page["dpi"], page["low_resolution"], page["hidden_text"]) == ("ocr", 200, False, False)


def test_without_ocr_nothing_changes(tmp_path):
    output, trace = run(scan(tmp_path / "a.pdf"), None)
    assert output["results"] == [] and "scan" not in trace and not trace["reader"]["has_text_layer"]


@pytest.mark.parametrize("degrees", [-4.0, 1.3, 5.0])
def test_tilted_page(tmp_path, degrees):
    output, trace = run(scan(tmp_path / "a.pdf"), lambda image: pieces(degrees=degrees))
    assert [r["value"] for r in output["results"]] == ["95", "0,84", "141", "4,2"]
    assert trace["scan"]["pages"][0]["skew"] == pytest.approx(degrees, abs=0.15)


def test_evidence_points_at_the_page_as_printed(tmp_path):
    _, trace = run(scan(tmp_path / "a.pdf"), lambda image: pieces(degrees=3))
    word = trace["scan"]["fields"]["r1"]["value"][0]
    a = math.radians(3)
    left = min(x * math.cos(a) - y * math.sin(a) for x, y in ((600, 300), (600, 330))) * 0.36
    assert (word["text"], word["score"], word["page"]) == ("95", 0.99, 1)
    assert word["box"][0] == pytest.approx(left, abs=0.5)


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_turned_page(tmp_path, turn):
    """The page is stored turned: the OCR reads it well only after turning it back."""
    w, h = SIZE
    onto = {90: lambda x, y: (w - y, x), 180: lambda x, y: (w - x, h - y), 270: lambda x, y: (y, h - x)}[turn]
    calls = []

    def ocr(image):
        calls.append(image.size)
        if len(calls) == 1:
            return upright_corners(pieces(score=0.6 if turn == 180 else 0.95, place=onto))
        wanted = {90: 2, 180: 2, 270: 3}[turn]
        return pieces() if len(calls) == wanted else pieces(score=0.5)

    output, trace = run(scan(tmp_path / "a.pdf"), ocr)
    assert [r["value"] for r in output["results"]] == ["95", "0,84", "141", "4,2"]
    assert trace["scan"]["pages"][0]["turned"] == turn
    box = trace["scan"]["fields"]["r1"]["value"][0]["box"]
    corners = [onto(x, y) for x, y in ((600, 300), (630, 330))]
    assert box[0] == pytest.approx(min(x for x, _ in corners) * 0.36, abs=0.5)
    assert box[1] == pytest.approx(min(y for _, y in corners) * 0.36, abs=0.5)


def test_text_added_by_the_scanner_is_not_used(tmp_path):
    path = add_text(scan(tmp_path / "a.pdf"), [("Glucosio", "9999", "mg/dL", "70 - 110")] * 4, hidden=True)
    output, trace = run(path, lambda image: pieces())
    assert [r["value"] for r in output["results"]] == ["95", "0,84", "141", "4,2"]
    assert trace["scan"]["pages"][0]["hidden_text"]


def test_native_and_scanned_pages_together(tmp_path):
    native = [("Calcium", "9.4", "mg/dL", "8.6 - 10.2"), ("Chloride", "101", "mmol/L", "98 - 107"),
              ("Iron", "88", "ug/dL", "50 - 170"), ("Urea", "31", "mg/dL", "17 - 43")]
    path = add_text(scan(tmp_path / "a.pdf"), native, hidden=False, new_page=True)
    calls = []
    output, trace = run(path, lambda image: calls.append(1) or pieces())
    assert [r["value"] for r in output["results"]] == ["95", "0,84", "141", "4,2", "9.4", "101", "88", "31"]
    assert len(calls) == 1
    assert [p["source"] for p in trace["scan"]["pages"]] == ["ocr", "native"]
    assert len(trace["scan"]["fields"]) == 4


def test_empty_page_is_reported(tmp_path):
    _, trace = run(scan(tmp_path / "a.pdf", pages=2), lambda image: [])
    assert [p["n_words"] for p in trace["scan"]["pages"]] == [0, 0]


def test_low_resolution_marks_every_row(tmp_path):
    _, trace = run(scan(tmp_path / "a.pdf", dpi=100), lambda image: pieces())
    assert trace["status_counts"]["unresolved"] == 4


def test_the_reviewer_is_not_asked_about_a_scan(tmp_path):
    def refiner(messages):
        raise AssertionError("called")
    lab_reader.run_document(scan(tmp_path / "a.pdf", dpi=100), "on_demand", "prompt", refiner, ocr=lambda image: pieces())


@pytest.mark.parametrize("cells, code", [
    (("Potassium", "42", "mmol/L", "3.5 - 5.1"), "S9_decimals"),
    (("Neutrophils", "58", "%", "2 - 7"), "S9_far_from_range"),
    (("Leucociti", "6,31", "103/µL", "4,00 - 10,00"), "S9_unit"),
    (("Glucose", "95", "mgdL", "70 - 110"), "S9_unit"),
    (("Hematocrit", "41.0", "", "38.0 - 52.0"), "S9_unit"),
    (("TSH", "2,08", "µUl/mL", "0,40 - 4,00"), "S9_unit"),
    (("Platelets", "250", "n°%µL", "150 - 400"), "S9_unit"),
    (("Ferritin", "4.10↓", "ng/mL", "5.00 - 9.00"), "S9_flag"),
    (("Calcium", "9.4.2", "mg/dL", "8.6 - 10.2"), "S4_value_shape"),
    (("Calcium", "11,9H", "mg/dL", "8,6 - 10,2"), "S4_value_shape"),
])
def test_suspicious_rows_are_marked(tmp_path, cells, code):
    output, trace = run(scan(tmp_path / "a.pdf"), lambda image: pieces([*ROWS, cells]))
    assert code in {s["code"] for s in trace["signals"]["r5"]}
    assert output["results"][4]["value"] == cells[1]          # marked, never corrected
    assert trace["status_counts"]["kept"] == 4


def test_flags_are_compared_only_when_the_report_prints_them(tmp_path):
    high = ("Calcium", "11,9", "mg/dL", "8,6 - 10,2")
    _, trace = run(scan(tmp_path / "a.pdf"), lambda image: pieces([*ROWS, high]))
    assert "r5" not in trace["signals"]
    flagged = [*ROWS, high, ("Iron", "190 H", "µg/dL", "50 - 170")]
    doc = lab_reader.read_pdf(scan(tmp_path / "b.pdf"), ocr=lambda image: pieces(flagged))
    from lab_reader.hybrid.mapper import map_document
    rows = map_document(doc)
    rows[5].flag = "H"
    assert [s.code for s in run_scan_checks(doc, rows, doc.pages).get("r5", [])] == ["S9_flag"]


def test_low_score_marks_the_row(tmp_path):
    _, trace = run(scan(tmp_path / "a.pdf"), lambda image: pieces(ROWS[:3]) + pieces([("", "", "", "")] * 3 + ROWS[3:], score=0.6))
    assert {s["code"] for s in trace["signals"]["r4"]} == {"S9_low_confidence"}


def test_native_page_with_a_logo_stays_native(tmp_path):
    path = add_text(scan(tmp_path / "a.pdf"), ROWS, hidden=False, new_page=True)
    pdf = pdfium.PdfDocument(path)
    assert [classify(pdf[i], i + 1).source for i in range(2)] == ["ocr", "native"]


def test_skew_of_a_straight_page_is_zero():
    assert skew_degrees([(x, y) for y in range(100, 600, 20) for x in (40, 200, 300)]) == 0


def test_a_column_is_not_moved_to_the_next_row():
    """Two columns with even rows also line up at an angle that joins each name to the value below."""
    slope = math.tan(math.radians(1))
    names = [OcrPiece(0.99, [(40, y), (120, y + 80 * slope), (120, y + 8 + 80 * slope), (40, y + 8)], []) for y in range(100, 600, 14)]
    centres = [(80, y + 40 * slope) for y in range(100, 600, 14)] + [(300, y + 260 * slope) for y in range(86, 614, 14)]
    around = baseline_degrees(names)
    assert around == pytest.approx(1, abs=0.01)
    assert skew_degrees(centres, around) == pytest.approx(1, abs=0.2)


def test_a_weak_comparison_sign_marks_the_row(tmp_path):
    found = pieces(ROWS + [("Ferritin", "20", "ng/mL", "> 30")])
    sign = found[-1].words[0]
    found[-1].words[0] = OcrWord(sign.text, 0.45, sign.quad)
    _, trace = run(scan(tmp_path / "a.pdf"), lambda image: found)
    assert "S9_low_confidence" in {s["code"] for s in trace["signals"]["r5"]}


def test_negative_values_are_compared_with_their_sign(tmp_path):
    rows = ROWS + [("Base excess", "-3,0", "mmol/L", "-5,0 - 5,0")]
    _, trace = run(scan(tmp_path / "a.pdf"), lambda image: pieces(rows))
    assert not trace["signals"].get("r5")


@pytest.mark.parametrize("degrees", [-7, 7])
def test_a_strongly_tilted_page_keeps_every_row(tmp_path, degrees):
    a, (cx, cy) = math.radians(degrees), (SIZE[0] / 2, SIZE[1] / 2)

    def around_centre(x, y):
        x, y = x - cx, y - 250 - cy                 # the table starts near the top edge
        return cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)

    rows = ROWS * 2
    output, _ = run(scan(tmp_path / "a.pdf"), lambda image: pieces(rows, place=around_centre))
    assert [r["value"] for r in output["results"]] == [r[1] for r in rows]


def test_results_printed_over_a_letterhead_stay_native(tmp_path):
    path = add_text(scan(tmp_path / "a.pdf"), ROWS, hidden=False)
    output, _ = run(path, lambda image: [])
    assert [r["value"] for r in output["results"]] == [r[1] for r in ROWS]


def test_scanner_text_is_not_used_when_the_page_prints_a_long_note(tmp_path):
    path = add_text(scan(tmp_path / "a.pdf"), [("Glucosio", "9999", "mg/dL", "70 - 110")] * 3, hidden=True)
    add_text(path, [("a certified copy of the original document",)] * 8, hidden=False)
    output, trace = run(path, lambda image: pieces())
    assert trace["scan"]["pages"][0]["hidden_text"]
    assert [r["value"] for r in output["results"]] == [r[1] for r in ROWS]


def test_native_pages_do_not_learn_from_scanned_ones(tmp_path):
    path = add_text(scan(tmp_path / "a.pdf"), ROWS, hidden=False, new_page=True)
    moved = [OcrPiece(p.score, [(x + 250, y) for x, y in p.quad],
                      [OcrWord(w.text, w.score, [(x + 250, y) for x, y in w.quad]) for w in p.words]) for p in pieces()]
    both, alone = lab_reader.read_pdf(path, ocr=lambda image: moved), lab_reader.read_pdf(path)
    assert both.diagnostics["layouts"][1] == alone.diagnostics["layouts"][1]


def test_a_page_with_only_a_drawing_does_not_stop_the_reviewer(tmp_path):
    path = add_text(scan(tmp_path / "a.pdf"), ROWS, hidden=False, new_page=True)
    _, trace, _ = lab_reader.run_document(path, "on_demand", None, None,
                                          row_provenance=True, ocr=lambda image: [])
    assert trace["mode"] == "on_demand"


def test_an_unreadable_first_try_is_turned(tmp_path):
    def ocr(image):
        return [] if image.width < image.height else upright_corners(pieces())
    assert run(scan(tmp_path / "a.pdf"), ocr)[1]["scan"]["pages"][0]["turned"] in (90, 270)


def test_the_weaker_side_decides_the_resolution(tmp_path):
    image = Image.new("L", (827, 3508), 255)         # A4 at 100 x 300 dpi
    ImageDraw.Draw(image).rectangle((50, 50, 400, 55), fill=0)
    image.save(tmp_path / "a.pdf", "PDF", dpi=(100, 300))
    assert classify(pdfium.PdfDocument(tmp_path / "a.pdf")[0], 1).low_resolution


@pytest.mark.skipif(not lab_reader.ocr_available(), reason="needs the optional extra 'scan'")
def test_the_real_ocr_reads_a_printed_line():
    image = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(image).text((40, 70), "Glucose 95 mg/dL", fill="black", font=ImageFont.load_default(48))
    words = [w.text for piece in lab_reader.create_ocr()(image) for w in piece.words]
    assert "".join(words).replace(" ", "") == "Glucose95mg/dL"
