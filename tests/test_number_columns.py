"""Read invented tables with aligned numbers in test names."""

import pytest

from lab_reader.geo.reader import _Geometry, _read_pages, _Word
from lab_reader.hybrid import pipeline
from lab_reader.hybrid.types import S4_VALUE_SHAPE


def words(cells, y):
    line = []
    for x, text in cells:
        for token in text.split():
            end = x + 5 * len(token)
            line.append(_Word(x, y, end, y + 10, token))
            x = end + 3
    return line


def printed(row, x=220):
    return [(pos, text) for pos, text in zip((40, x, max(310, x + 90), max(390, x + 170)), row[:4], strict=True)
            if text]


def expected(rows, marked=False):
    return [(*row, None, marked) for row in rows]


VITAMINS = [
    (f"Vitamin B {n}", str(value), "ug/L", "3 - 90", None)
    for n, value in [(12, 41), (6, 9), (1, 60), (2, 8), (3, 10), (5, 15)]
]
ORDINARY = [
    (name, "10", "mg/L", "3 - 20", None)
    for name in ("Albumin", "Sodium", "Glucose", "Calcium", "Potassium", "Chloride", "Magnesium", "Phosphate")
]
SHORT_TABLE = [*VITAMINS[:3], *ORDINARY[:4]]
COMPARATOR = ("Vitamin B 12", "< 150", "-", "3 - 90", None)
TIGHT_NAMES = ("Synthetic MarkerAlpha", "Synthetic MarkerGamma", "Synthetic MarkerDelta")


def tight_case(rng):
    tight = [(name, "10", None, rng, None) for name in TIGHT_NAMES]
    rows = [*tight, *ORDINARY[:4]]
    return [[printed(row, 146) for row in rows]], None, expected(rows)


def displaced_page(prefix, x):
    numbered = [(f"{prefix} {n}", *row[1:]) for n, row in enumerate(VITAMINS, 1)]
    return [printed(row, x) for row in [*numbered, ORDINARY[0]]]


def read(monkeypatch, tmp_path, pages, scanned, target_page, **options):
    """The rows of one page, or of all, with their section title and whether the choice of the column marks them."""
    geometry = _Geometry.for_width(595)
    positioned = [(geometry, [words(cells, 100 + i * 20) for i, cells in enumerate(page)]) for page in pages]
    doc = _read_pages(positioned, scanned)
    monkeypatch.setattr(pipeline, "read_pdf", lambda _: doc)
    output, trace, _ = pipeline.run_document(tmp_path / "invented.pdf", "none", None, None, row_provenance=True,
                                             **options)

    fields = ("analyte", "value", "unit", "reference_range", "flag", "panel")
    statuses = {outcome["row_id"]: outcome["status"] for outcome in trace["outcomes"]}
    actual = []
    for row, source in zip(output["results"], trace["output_rows"], strict=True):
        if target_page is not None and not source["line_ids"][0].startswith(f"p{target_page}-"):
            continue
        row_id = source["row_id"]
        marked = any(
            (signal["code"], signal["detail"]) == (S4_VALUE_SHAPE, "column_doubt")
            for signal in trace["signals"].get(row_id, [])
        )
        assert statuses[row_id] == ("unresolved" if marked else "kept")
        actual.append((*[row[field] for field in fields], marked))
    return actual


# With the first column (125) the first CHEMISTRY line is a title and the second a row. With the results at 220 it is
# the opposite, so the rows of the next page lose their title.
PANEL_PAGE = [
    *(printed((f"Synthetic marker {n}", *row[1:])) for n, row in enumerate(VITAMINS, 1)),
    *map(printed, ORDINARY[:7]),
    [(40, "CHEMISTRY"), (220, "SERUM")],
    [(40, "CHEMISTRY"), (125, "SERUM")],
]


KETONES = [(40, "Ketones"), (165, "Positive"), (320, "Negative")]
KETONES_MARKED = ("Ketones Positive", "Negative", None, None, None, None, True)


@pytest.mark.parametrize("pages, target_page, wanted", [
    pytest.param(
        [list(map(printed, SHORT_TABLE))], None,
        [*expected(VITAMINS[:3], True), *expected(ORDINARY[:4])], id="numbered-first",
    ),
    pytest.param(
        [list(map(printed, [*ORDINARY[:4], *VITAMINS[:3]]))], None,
        [*expected(ORDINARY[:4]), *expected(VITAMINS[:3], True)], id="numbered-last",
    ),
    pytest.param(
        [list(map(printed, [COMPARATOR, *SHORT_TABLE[1:]]))], None,
        [*expected([COMPARATOR, *VITAMINS[1:3]], True), *expected(ORDINARY[:4])], id="comparator-and-dash",
    ),
    pytest.param(*tight_case("3 - 20"), id="tight-table"),
    pytest.param(*tight_case("<20"), id="tight-table-one-sided-range"),
    pytest.param(
        [[*map(printed, SHORT_TABLE), [(40, "Ketones"), (100, "Positive"), (220, "Negative")]]], None,
        [*expected(VITAMINS[:3], True), *expected(ORDINARY[:4]),
         ("Ketones Positive", "Negative", None, None, None, None, True)], id="qualitative-row-changes",
    ),
    pytest.param(
        [[*map(printed, SHORT_TABLE), [(40, "Ketones"), (100, "Positive")]]], None,
        [*expected(VITAMINS[:3], True), *expected(ORDINARY[:4]),
         ("Ketones", "Positive", None, None, None, None, True)], id="qualitative-row-kept",
    ),
    pytest.param(
        [list(map(printed, VITAMINS)), list(map(printed, ORDINARY))], None,
        [*expected(VITAMINS, True), *expected(ORDINARY)], id="learn-column-from-next-page",
    ),
    pytest.param(
        [displaced_page("Vitamin B", 165), displaced_page("Synthetic Vitamin Complex", 320),
         [[(40, "Ketones"), (165, "Positive"), (320, "Negative")]]], 3,
        [("Ketones Positive", "Negative", None, None, None, None, True)], id="inherit-displaced-column",
    ),
    pytest.param(
        [PANEL_PAGE, list(map(printed, ORDINARY))], 2,
        expected(ORDINARY, True), id="section-title-changes-on-next-page",
    ),
    pytest.param(
        [displaced_page("Synthetic Vitamin Complex", 320)[:6],
         [*(printed(row, 320) for row in ORDINARY[:3]), KETONES]], 2,
        [*expected(ORDINARY[:3]), KETONES_MARKED], id="first-page-no-longer-guides",
    ),
    pytest.param(
        [displaced_page("Vitamin B", 320)[3:], displaced_page("Synthetic Vitamin Complex", 320)[3:], [KETONES]], 3,
        [KETONES_MARKED], id="column-seen-on-weak-pages",
    ),
])
def test_number_columns(monkeypatch, tmp_path, pages, target_page, wanted):
    assert read(monkeypatch, tmp_path, pages, [False] * len(pages), target_page) == wanted


def test_a_scanned_page_never_changes_a_native_one(monkeypatch, tmp_path):
    scanned = [*displaced_page("Vitamin B", 320)[:6], printed(ORDINARY[7], 320)]
    native = [printed(row, 165) for row in ORDINARY[:3]]
    alone = read(monkeypatch, tmp_path, [native], [False], 1)
    assert alone == expected(ORDINARY[:3])
    assert read(monkeypatch, tmp_path, [native, scanned], [False, True], 1) == alone
    assert read(monkeypatch, tmp_path, [scanned, native], [True, False], 2) == alone


def test_a_range_on_the_next_line_is_attached_to_a_marked_row(monkeypatch, tmp_path):
    page = []
    for row in SHORT_TABLE:
        page += [printed((*row[:3], None)), [(390, row[3])]]
    rows = read(monkeypatch, tmp_path, [page], [False], None, wrapped_ranges=True)
    assert rows == [*expected(VITAMINS[:3], True), *expected(ORDINARY[:4])]
