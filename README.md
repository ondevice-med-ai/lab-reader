# Lab reader

Reads the results printed in a PDF laboratory report and says which rows need a check. It works on the device, and it never interprets or corrects a value.

It is part of [OnDevice Med AI](https://github.com/ondevice-med-ai). The app installs this package directly, and [`bench-lab-reports`](https://github.com/ondevice-med-ai/bench-lab-reports) will measure the same code. It does not recognise which test a name refers to: that is the task of [`lab-normaliser`](https://github.com/ondevice-med-ai/lab-normaliser).

## What it does

1. Reads the text and its position in the PDF. Scanned pages are read with an OCR, if one is given.
2. Builds the table: test, value, unit, reference range and flag, as printed.
3. Sets aside sentences, such as footers and notes, and lists them in the trace.
4. Checks every remaining row against the printed text.
5. On scanned pages, compares the fields of a row with each other, to find OCR errors that look like valid values.
6. Optionally asks a local model to review the doubtful rows. A correction is accepted only if its words are printed in the report.
7. Returns the rows, where each one was printed, and which ones a person should check.

When a name ends with a number, the reader may have to choose between two columns. An existing result that changes with the choice is marked for a check. A result found only with the new column gets the usual checks.

The package contains no model and does not start one. The program that uses it passes a function that calls the model, so changing the model does not change the reader.

## Use it

```python
from pathlib import Path
from lab_reader import run_document

output, trace, timings = run_document(
    Path("report.pdf"), "none", None, None, wrapped_ranges=True, row_provenance=True
)
```

`output` follows [`extraction-1`](src/lab_reader/extraction-1.schema.json). `trace["outcomes"]` gives the state of every row, and `trace["set_aside"]` the lines read as sentences.

To add a reviewer, use the mode `"on_demand"`, the text from `review_prompt()` and a function that receives the messages and returns `status`, `finish_reason` and `raw_output`. The model must answer in the format of `load_schema("d-delta-1")`.

### Scanned pages

```python
from pathlib import Path

from lab_reader import create_ocr, run_document

ocr = create_ocr()  # load it once
output, trace, timings = run_document(Path("scan.pdf"), "none", None, None, row_provenance=True, ocr=ocr)
```

- Each page is judged on its own, so a PDF can mix native and scanned pages. A page counts as scanned when an image covers it and it prints little text of its own. A native page under a full-page image, such as a watermark, can also be read by OCR; its rows then get the checks for scans.
- Text that a scanner added behind the image is not used, and `trace["scan"]["pages"]` says so.
- Pages turned by 90 or 180 degrees, or tilted by up to 8, are straightened. Below about 150 dpi every row is marked for a check.
- `trace["scan"]["fields"]` gives, for each field, the text read by the OCR, its score and its place on the page, in PDF points from the top left. A field that the rules rebuilt from several places can be missing.
- A document with scanned pages is not sent to the reviewer, which sees only text.

`ocr` can be any function that receives a page image and returns a list of `OcrPiece`, so another engine can be used on another device without changing the rules (it still needs `pillow`). The one included is [RapidOCR](https://github.com/RapidAI/RapidOCR) with the PP-OCRv6 small models. It runs on the processor and downloads nothing.

## Install

```sh
pip install "lab-reader @ git+https://github.com/ondevice-med-ai/lab-reader@v0.4.0"
```

To read scanned pages, add the OCR (about 250 MB):

```sh
pip install "lab-reader[scan] @ git+https://github.com/ondevice-med-ai/lab-reader@v0.4.0"
```

## Limits

- Scans must be PDFs. Photos are not read. Scanned pages were tested only with simulated scans of synthetic reports.
- An OCR error can still go unmarked. Ask a person to confirm the values read from a scan.
- Tested on synthetic reports, mostly in English and in four layouts. Expect more errors on others.
- Short sentences and page headers can still be returned as rows, usually marked for a check, but not always.
- It is research software, not a medical device. A person must check the result.

## Evidence

The method was measured in [EXP-001](https://github.com/ondevice-med-ai/bench-lab-reports/blob/7575555834165d964a7c73de9722f77cab7280c0/experiments/EXP-001/reports/2026-12-12_exp001-hybrid-fresh/analysis.md), before it became a package. The [design document](https://github.com/ondevice-med-ai/bench-lab-reports/blob/7575555834165d964a7c73de9722f77cab7280c0/experiments/EXP-001/D-DESIGN.md) explains each step.

Version 0.2 sets sentences aside with one rule: in a table the value is separated from the name by a gap, in a sentence it is not. On the two LabSynth sets, false rows fell from 226 to 64 (64 reports) and from 129 to 25 (32 reports), and no result was lost. The rule was written while looking at the first set.

## Known reading failures

These counts are an internal measurement from 179 synthetic reports in three sets, not published in full, read with version 0.3.0. Many rows repeat the same defect; they are not an estimate for real reports. The most serious are KF10, which can still lose results when every name on the page ends with a number or one of those names has a result in words, KF01, because some of its rows are not marked for a check, and KF07, because `Not detected` becomes the value `Not`.

| ID | What goes wrong | Rows |
| --- | --- | ---: |
| KF01 | A date line becomes a result: `Collected – 2024-06-03 – 09:14 – X827451` | 166 |
| KF02 | A person line becomes a result: `Patient – VALE, – Mira` | 73 |
| KF03 | A letterhead or a page footer becomes a result: `Willow Medical Services – 7 Linden Road` | 73 |
| KF04 | A short note becomes a result: `Result confirmed by repeat analysis.` | 30 |
| KF05 | A flag hides a range on the next line: `L` and `150 - 450` | 45 |
| KF06 | An unknown previous-value heading puts `138` into the range `135 - 145` | 22 |
| KF07 | A two-word value is split: `Not detected` | 12 |
| KF08 | A two-word flag is split: `Critical Low` | 6 |
| KF09 | A flag column before the unit puts `fL` in the range `80 - 98` | 6 |
| KF10 | Three or more names end with aligned numbers, as in `Vitamin B 12`. The reader can take those numbers as results if every name ends with a number or one of the numbered names has a result in words. | found later |

Seven other rows were correct but marked for a check.

[`tests/test_known_failures.py`](tests/test_known_failures.py) has, for each cause, invented pages that fail today and similar ones that must stay right. To fix one:

1. Clone the repository and open its folder. With Python 3.12 or later, run `python -m pip install -e . pytest`. The scan tests also need `python -m pip install -e ".[scan]"`.
2. Run one cause, for example `python -m pytest tests -k KF05`. A known failure is reported as `xfailed`.
3. Change a general rule, never one for a single layout. When a rule leaves out a line because it is not a result, it must list it in `trace["set_aside"]`. Table headings and ranges printed on their own line are handled separately.
4. When the page is read correctly, its test fails and says so. Move the page from `FAILS_TODAY` to `MUST_STAY_RIGHT` and run all the tests.

## Contribute

- **Found a reading problem?** Use the [issue form](https://github.com/ondevice-med-ai/lab-reader/issues/new?template=reading-problem.yml). Never attach or copy a real report. See [known reading failures](#known-reading-failures) to help fix one.
- **With code:** open an issue first for a large change. Add a test that fails without your change, then run `python -m pytest tests`. Coding agents start from [AGENTS.md](AGENTS.md).
- **To compare another method or model:** go to [`bench-lab-reports`](https://github.com/ondevice-med-ai/bench-lab-reports#contribute).

A merge does not change the app: it installs one exact version, chosen by the maintainer.

## Contact

Questions or ideas: [matteo.lai.97@gmail.com](mailto:matteo.lai.97@gmail.com). For errors and proposals, please open an issue, so that others can see it. **Never send patient data**, by email or in an issue.

---

Code is under [Apache-2.0](LICENSE). The shared [rules](https://github.com/ondevice-med-ai/methodology/blob/main/RULES.md) apply.
