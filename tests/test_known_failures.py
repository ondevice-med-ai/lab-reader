"""Known reading failures, shown on invented pages.

``FAILS_TODAY`` holds pages that the reader gets wrong: the rows it should return (``expected``) and the wrong rows it
returns now (``today``). ``MUST_STAY_RIGHT`` holds similar pages that it reads well and that a careless fix would break.
``not_results`` are printed lines that must be listed in ``trace["set_aside"]``: no line may disappear in silence.

Run one cause with ``-k KF05``. When a fix works, the test of its page fails and says to move the page to
``MUST_STAY_RIGHT``. Do not change a page to make its test pass.
"""

import pytest

from lab_reader import run_document


def make_pdf(path, lines):
    """Write one page of positioned WinAnsi text, without PDF dependencies."""
    commands = []
    for i, cells in enumerate(lines):
        for x, text in cells:
            raw = text.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            commands.append(b"BT /F1 10 Tf %d %d Td (" % (x, 750 - 20 * i) + raw + b") Tj ET")
    stream = b"\n".join(commands)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]"
        b" /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    data = b"%PDF-1.4\n"
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n"
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets[1:])
    data += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start
    path.write_bytes(data)


HEADER = [(40, "Test"), (220, "Result"), (310, "Unit"), (390, "Reference"), (515, "Flag")]
GOOD = [
    ("Sodium", "140", "mmol/L", "135 - 145", None),
    ("Potassium", "4.2", "mmol/L", "3.5 - 5.0", None),
    ("Calcium", "2.3", "mmol/L", "2.1 - 2.6", None),
    ("Glucose", "5.1", "mmol/L", "3.9 - 6.0", None),
]


def cells(row, xs=(40, 220, 310, 390, 515)):
    """A row (analyte, value, unit, range, flag) as printed cells."""
    return [(x, text) for x, text in zip(xs, row, strict=True) if text]


TABLE = [HEADER, *map(cells, GOOD)]


def page(lines, expected, today=None, not_results=()):
    return {"lines": lines, "expected": expected, "today": today, "not_results": list(not_results)}


def above(line, *, result=None, today=None):
    """The usual table with one more line above it: a ``result``, or text that is read as the row ``today``."""
    text = [] if result else [" ".join(cell for _, cell in line)]
    return page([line, *TABLE], [result, *GOOD] if result else GOOD, today and [today, *GOOD], text)


def below(line, *, result=None, today=None):
    """The same with the line at the end of the table."""
    text = [] if result else [" ".join(cell for _, cell in line)]
    return page([*TABLE, line], [*GOOD, result] if result else GOOD, today and [*GOOD, today], text)


# KF05: every range is printed on the line below its row.
def wrapped(*rows):
    return [HEADER, *(line for name, value, unit, reference, flag in rows
                      for line in (cells((name, value, unit, None, flag)), [(390, reference)]))]


PLATELETS = ("Platelet count", "112", "10^9/L", "150 - 450", "L")


# KF06: a column with earlier results between the result and the unit.
def with_history(*heading):
    xs = (40, 220, 270, 330, 390)
    earlier = ("138", "4.1", "2.2", "5.0")
    return [list(zip(xs, heading, strict=True)),
            *(cells((name, value, old, unit, reference), xs)
              for (name, value, unit, reference, _), old in zip(GOOD, earlier, strict=True))]


# KF09: the flag is printed between the result and the unit.
def flag_first(*rows):
    xs = (40, 220, 290, 340, 420)
    return [list(zip(xs, ("Test", "Result", "Flag", "Unit", "Reference"), strict=True)),
            *(cells((name, value, flag, unit, reference), xs) for name, value, unit, reference, flag in rows)]


FLAGGED = [
    ("Sodium", "130", "mmol/L", "135 - 145", "L"),
    ("Potassium", "5.8", "mmol/L", "3.5 - 5.0", "H"),
    ("Calcium", "1.9", "mmol/L", "2.1 - 2.6", "L"),
    ("Glucose", "7.2", "mmol/L", "3.9 - 6.0", "H"),
    ("Magnesium", "0.5", "mmol/L", "0.7 - 1.0", "L"),
]
CELL_VOLUME = ("Mean cell volume", "87", "fL", "80 - 98", None)
VOLUMES = [
    ("Urine volume", "1.4", "L", "0.8 - 2.0", None),
    ("Vital capacity", "4.8", "L", "3.5 - 5.5", None),
    ("Residual volume", "1.2", "L", "0.8 - 1.8", None),
    ("Total lung capacity", "6.0", "L", "5.0 - 7.5", None),
]

# KF10: names that end with a number.
VITAMINS = [
    ("Vitamin B 12", "410", "ng/L", "200 - 900", None),
    ("Vitamin B 6", "9", "ug/L", "5 - 50", None),
    ("Vitamin B 1", "60", "ug/L", "40 - 80", None),
]
VITAMINS_TODAY = [
    ("Vitamin", "12", "ng/L", "410 200 - 900", None),
    ("Vitamin", "6", "ug/L", "9 5 - 50", None),
    ("Vitamin", "1", "ug/L", "60 40 - 80", None),
]
WORD_RESULT = ("Vitamin B 12", "low", None, None, None)
VITAMIN_B2 = ("Vitamin B 2", "8", "ug/L", "3 - 9", None)
VITAMINS_WITH_WORD_RESULT = [WORD_RESULT, *VITAMINS[1:], VITAMIN_B2, *GOOD]


FAILS_TODAY = {
    # A date line above the table. The first page is the worse one: its row is not marked for a check.
    "KF01": [
        above([(40, "Collected"), (110, "2024-06-03"), (220, "09:14"), (330, "X827451")],
              today=("Collected 2024-06-03", "09:14", "X827451", None, None)),
        above([(40, "Collected"), (110, "2024-06-03"), (220, "09:14"), (390, "X827451")],
              today=("Collected 2024-06-03", "09:14", None, "X827451", None)),
    ],
    # The name of a person above the table.
    "KF02": [
        above([(40, "Patient"), (140, "VALE,"), (220, "Mira")],
              today=("Patient", "Mira", None, None, None)),
        above([(40, "Paziente"), (140, "VALE,"), (220, "Mira"), (310, "Codice"), (390, "K55120")],
              today=("Paziente", "Mira", "Codice", "K55120", None)),
    ],
    # A letterhead or a page footer.
    "KF03": [
        above([(40, "Willow Medical"), (220, "Services"), (390, "7 Linden Road")],
              today=("Willow Medical", "Services", None, "7 Linden Road", None)),
        below([(40, "Results by appointment"), (220, "open every day"), (390, "Page 1 of 2")],
              today=("Results by appointment", "open", None, "every day Page 1 of 2", None)),
    ],
    # A short note under a result.
    "KF04": [
        below([(40, ">> Result confirmed by repeat analysis.")],
              today=("Result confirmed by", "analysis.", None, None, None)),
        below([(40, ">> Second tube requested;"), (225, "sample too old.")],
              today=("Second tube requested;", "sample", None, "too old.", None)),
    ],
    # A flag hides the range printed on the line below.
    "KF05": [
        page(wrapped(*GOOD, PLATELETS), [*GOOD, PLATELETS], [*GOOD, ("Platelet count", "112", "10^9/L", "L", None)]),
    ],
    # A heading in an unknown language: the earlier result enters the range.
    "KF06": [
        page(with_history("Bepaling", "Uitslag", "Eerder", "Eenheid", "Referentie"), GOOD,
             [("Bepaling", "Uitslag", "Eenheid", "Eerder Referentie", None),
              ("Sodium", "140", "mmol/L", "138 135 - 145", None),
              ("Potassium", "4.2", "mmol/L", "4.1 3.5 - 5.0", None),
              ("Calcium", "2.3", "mmol/L", "2.2 2.1 - 2.6", None),
              ("Glucose", "5.1", "mmol/L", "5.0 3.9 - 6.0", None)]),
    ],
    # A result of two words.
    "KF07": [
        below([(40, "Appearance"), (220, "Dark yellow")], result=("Appearance", "Dark yellow", None, None, None),
              today=("Appearance", "Dark", None, "yellow", None)),
        below([(40, "Parasites"), (220, "Not detected")], result=("Parasites", "Not detected", None, None, None),
              today=("Parasites", "Not", None, "detected", None)),
    ],
    # A flag of two words.
    "KF08": [
        below(cells(("Ferritin", "9", "ug/L", "(30 - 150)", "Critical Low")),
              result=("Ferritin", "9", "ug/L", "(30 - 150)", "Critical Low"),
              today=("Ferritin", "9", "ug/L", "(30 - 150) Critical", "Low")),
    ],
    # The unit of the only row without a flag enters the range.
    "KF09": [
        page(flag_first(*FLAGGED, CELL_VOLUME), [*FLAGGED, CELL_VOLUME],
             [*FLAGGED, ("Mean cell volume", "87", None, "fL 80 - 98", None)]),
    ],
    # No ordinary name confirms the later column, or one numbered name has a result in words.
    "KF10": [
        page([HEADER, *map(cells, VITAMINS)], VITAMINS, VITAMINS_TODAY),
        page([HEADER, *map(cells, VITAMINS_WITH_WORD_RESULT)], VITAMINS_WITH_WORD_RESULT,
             [("Vitamin", "12", None, "low", None), *VITAMINS_TODAY[1:],
              ("Vitamin", "2", "ug/L", "8 3 - 9", None)]),
    ],
}

MUST_STAY_RIGHT = {
    # A time or a duration can be a result.
    "KF01": [
        above([(40, "Bleeding time"), (220, "4:30"), (310, "min")],
              result=("Bleeding time", "4:30", "min", None, None)),
        above([(40, "Bleeding time"), (220, "09:14"), (310, "min")],
              result=("Bleeding time", "09:14", "min", None, None)),
    ],
    # A word above the heading can be a result, also an unusual one.
    "KF02": [
        above([(40, "Rh factor"), (220, "Positive")], result=("Rh factor", "Positive", None, None, None)),
        above([(40, "Urine colour"), (220, "Mauve")], result=("Urine colour", "Mauve", None, None, None)),
    ],
    # The last line can be a result with a long name, or in words.
    "KF03": [
        below([(40, "Red cells in the sediment"), (220, "7"), (310, "/HPF")],
              result=("Red cells in the sediment", "7", "/HPF", None, None)),
        below([(40, "Crystals"), (220, "hyaline")], result=("Crystals", "hyaline", None, None, None)),
    ],
    # A long name with a result in words, and a result printed after ">>".
    "KF04": [
        below([(40, "Malaria parasites in blood"), (220, "absent")],
              result=("Malaria parasites in blood", "absent", None, None, None)),
        below([(40, ">> Chloride"), (220, "101"), (310, "mmol/L"), (390, "98 - 107")],
              result=("Chloride", "101", "mmol/L", "98 - 107", None)),
    ],
    # The same page without a flag.
    "KF05": [page(wrapped(*GOOD), GOOD)],
    # A known heading, and a range printed before the unit.
    "KF06": [
        page(with_history("Test", "Result", "Previous", "Unit", "Reference"), GOOD),
        page([[(40, "Test"), (220, "Result"), (290, "Reference"), (420, "Unit")],
              *([(40, name), (220, value), (290, reference), (420, unit)] for name, value, unit, reference, _ in GOOD)],
             GOOD),
    ],
    # The second word is printed in the range column.
    "KF07": [
        below([(40, "Appearance"), (220, "cloudy"), (390, "clear")],
              result=("Appearance", "cloudy", None, "clear", None)),
        below([(40, "Appearance"), (220, "dark"), (390, "yellow")],
              result=("Appearance", "dark", None, "yellow", None)),
    ],
    # A flag of one word, also after a range in words.
    "KF08": [
        below(cells(("Ferritin", "9", "ug/L", "(30 - 150)", "Low")),
              result=("Ferritin", "9", "ug/L", "(30 - 150)", "Low")),
        below(cells(("Parasites", "positive", None, "not detected", "High")),
              result=("Parasites", "positive", None, "not detected", "High")),
    ],
    # The same flags without the last row, and L as litres.
    "KF09": [
        page(flag_first(*FLAGGED), FLAGGED),
        page([HEADER, *map(cells, VOLUMES)], VOLUMES),
    ],
    # Ordinary names confirm the value column. Narrow tables must also keep their results.
    "KF10": [
        page([HEADER, *map(cells, [*VITAMINS, *GOOD])], [*VITAMINS, *GOOD]),
        page([HEADER, *map(cells, [*VITAMINS[:2], *GOOD])], [*VITAMINS[:2], *GOOD]),
        page([cells(row, (40, 110, 160, 230, 320)) for row in (("Test", "Result", "Unit", "Reference", None), *GOOD)],
             GOOD),
    ],
}


def cases(pages):
    return [pytest.param(cause, case, id=f"{cause}-{i}")
            for cause, group in pages.items() for i, case in enumerate(group, 1)]


def read(tmp_path, lines):
    """The rows returned for a page, and the text of the lines set aside."""
    make_pdf(tmp_path / "invented.pdf", lines)
    output, trace, _ = run_document(tmp_path / "invented.pdf", "none", None, None, wrapped_ranges=True)
    fields = ("analyte", "value", "unit", "reference_range", "flag")
    return [tuple(row[field] for field in fields) for row in output["results"]], [a["text"] for a in trace["set_aside"]]


@pytest.mark.parametrize("cause, case", cases(FAILS_TODAY))
def test_known_failure(tmp_path, cause, case):
    rows, aside = read(tmp_path, case["lines"])
    if rows == case["today"]:
        pytest.xfail(f"{cause}: known reading failure")
    assert rows == case["expected"], f"{cause}: the output changed. Update 'today' only if it is better."
    assert aside == case["not_results"], "A line disappeared: list it in trace['set_aside']."
    pytest.fail(f"{cause}: this page is now read correctly. Move it to MUST_STAY_RIGHT.")


@pytest.mark.parametrize("cause, case", cases(MUST_STAY_RIGHT))
def test_similar_page_stays_right(tmp_path, cause, case):
    rows, aside = read(tmp_path, case["lines"])
    assert rows == case["expected"]
    assert aside == case["not_results"]
