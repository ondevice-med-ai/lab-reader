"""Sentences are set aside, results are not. The lines are invented and use several languages on purpose."""

import pytest

from lab_reader.geo.reader import _Column, _infer_row, _Layout, _Word
from lab_reader.geo.types import GeoDocument, GeoLine, GeoRow, GeoWord
from lab_reader.hybrid import pipeline
from lab_reader.hybrid.mapper import map_document
from lab_reader.hybrid.running_text import set_aside


def words(cells, y=100.0):
    """Cells as (x, text): words inside a cell follow each other at normal spacing."""
    out = []
    for x, text in cells:
        for token in text.split():
            out.append((token, x, y, x + 5.0 * len(token), y + 10.0))
            x += 5.0 * len(token) + 3.0
    return out


def document(*rows):
    """Rows as (cells, analyte, value, unit, range)."""
    lines, geo = [], []
    for i, (cells, *fields) in enumerate(rows):
        ws = [GeoWord(*w) for w in words(cells, 100.0 + 14 * i)]
        text = " ".join(w.text for w in ws)
        lines.append(GeoLine(f"p1-l{i}", 1, 105.0 + 14 * i, ws, text, text))
        geo.append(GeoRow(f"r{i + 1}", "analyte", *fields, 1.0, False, [f"p1-l{i}"], True))
    return GeoDocument("geo-reader-1", "test", 1, lines, geo, True)


RESULT = ([(40, "Glucose"), (220, "95"), (330, "mg/dL"), (420, "70 - 110")], "Glucose", "95", "mg/dL", "70 - 110")


@pytest.mark.parametrize("sentence, analyte, value, unit, rng", [
    ("Critical values were communicated to the clinician", "Critical values were", "communicated", None, "to the clinician"),
    ("I risultati vanno valutati dal medico curante", "I risultati vanno", "valutati", None, "dal medico curante"),
    ("Les valeurs dépendent de la méthode utilisée", "Les valeurs", "de", None, "la méthode utilisée"),
    ("Calculated using the 2021 equation for adult patients.", "Calculated using the", "2021", "equation for", "adult patients."),
])
def test_sentences_are_set_aside(sentence, analyte, value, unit, rng):
    doc = document(RESULT, ([(40, sentence)], analyte, value, unit, rng))
    marked, rows, aside = set_aside(doc, map_document(doc))
    assert [r.analyte for r in rows] == ["Glucose"]
    assert [a["text"] for a in aside] == [sentence]
    assert [r.row_type for r in marked.rows] == ["analyte", "running_text"]


@pytest.mark.parametrize("cells, analyte, value, unit, rng", [
    # an unusual word printed in the value column
    ([(40, "Cylinders in the urine sediment"), (260, "hyaline")], "Cylinders in the urine sediment", "hyaline", None, None),
    # a result written without columns
    ([(40, "Ricerca sangue occulto nelle feci negativa")], "Ricerca sangue occulto nelle", "feci", None, "negativa"),
    ([(40, "Free T4 by immunoassay 14.2 pmol/L")], "Free T4 by immunoassay", "14.2", "pmol/L", None),
    # the value is in another cell of the line
    ([(40, "Cholesterol measured by enzymatic method"), (330, "185")], "Cholesterol measured by", "enzymatic", None, "method 185"),
    # too short to tell
    ([(40, "Colore giallo paglierino")], "Colore", "giallo", None, "paglierino"),
])
def test_possible_results_stay(cells, analyte, value, unit, rng):
    doc = document(RESULT, (cells, analyte, value, unit, rng))
    same, rows, aside = set_aside(doc, map_document(doc))
    assert same is doc and len(rows) == 2 and aside == []


def test_trace_lists_what_was_set_aside(monkeypatch, tmp_path):
    sentence = "Critical values were communicated to the clinician"
    doc = document(RESULT, ([(40, sentence)], "Critical values were", "communicated", None, "to the clinician"))
    monkeypatch.setattr(pipeline, "read_pdf", lambda _: doc)
    output, trace, _ = pipeline.run_document(tmp_path / "fake.pdf", "none", None, None, row_provenance=True)
    assert [r["analyte"] for r in output["results"]] == ["Glucose"]
    assert trace["set_aside"] == [{"row_id": "r2", "line_ids": ["p1-l1"], "text": sentence}]
    assert [o["status"] for o in trace["outcomes"]] == ["kept"]


LAYOUT = _Layout(value_col=_Column(200, 260, 9), analyte_col=_Column(60, 110, 0), unit_col=_Column(300, 360, 0))


def read(*cells):
    row = _infer_row([_Word(x0, y0, x1, y1, t) for t, x0, y0, x1, y1 in words(cells)], LAYOUT, 0.0)
    return row.row_type, row.analyte, row.value, row.unit, row.range


@pytest.mark.parametrize("sign", ["<", ">", "≤", "≥"])
def test_comparator_before_the_value_is_kept(sign):
    assert read((70, "CRP"), (215, f"{sign} 0.6"), (310, "mg/L"), (400, "< 5.0")) == \
        ("analyte", "CRP", f"{sign} 0.6", "mg/L", "< 5.0")


def test_distant_symbol_is_not_a_comparator():
    assert read((70, "CRP"), (180, "<"), (215, "0.6"), (310, "mg/L"))[2] == "0.6"


def test_row_number_column_is_not_part_of_the_name():
    assert read((40, "07"), (70, "Glucose"), (215, "94"), (310, "mg/dL"))[1:3] == ("Glucose", "94")
    assert read((70, "25 OH Vitamin D"), (215, "31"), (310, "ng/mL"))[1] == "25 OH Vitamin D"
