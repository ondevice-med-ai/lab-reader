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
pip install "lab-reader @ git+https://github.com/ondevice-med-ai/lab-reader@v0.3.0"
```

To read scanned pages, add the OCR (about 250 MB):

```sh
pip install "lab-reader[scan] @ git+https://github.com/ondevice-med-ai/lab-reader@v0.3.0"
```

## Limits

- Scans must be PDFs. Photos are not read. Scanned pages were tested only with simulated scans of synthetic reports.
- An OCR error can still go unmarked. Ask a person to confirm the values read from a scan.
- Tested on synthetic reports, mostly in English and in four layouts. Expect more errors on others.
- Short sentences and page headers can still be returned as rows, marked for a check.
- It is research software, not a medical device. A person must check the result.

## Evidence

The method was measured in [EXP-001](https://github.com/ondevice-med-ai/bench-lab-reports/blob/7575555834165d964a7c73de9722f77cab7280c0/experiments/EXP-001/reports/2026-12-12_exp001-hybrid-fresh/analysis.md), before it became a package. The [design document](https://github.com/ondevice-med-ai/bench-lab-reports/blob/7575555834165d964a7c73de9722f77cab7280c0/experiments/EXP-001/D-DESIGN.md) explains each step.

Version 0.2 sets sentences aside with one rule: in a table the value is separated from the name by a gap, in a sentence it is not. On the two LabSynth sets, false rows fell from 226 to 64 (64 reports) and from 129 to 25 (32 reports), and no result was lost. The rule was written while looking at the first set.

## Contribute

- **Found a report that is read badly?** Open an issue with a synthetic example that shows the same problem, or describe the layout in words. Never attach or copy a real report.
- **With code:** open an issue first for a large change. Add a test that fails without your change, then run `python -m pytest tests`. Coding agents start from [AGENTS.md](AGENTS.md).
- **To compare another method or model:** go to [`bench-lab-reports`](https://github.com/ondevice-med-ai/bench-lab-reports#contribute).

A merge does not change the app: it installs one exact version, chosen by the maintainer.

## Contact

Questions or ideas: [matteo.lai.97@gmail.com](mailto:matteo.lai.97@gmail.com). For errors and proposals, please open an issue, so that others can see it. **Never send patient data**, by email or in an issue.

---

Code is under [Apache-2.0](LICENSE). The shared [rules](https://github.com/ondevice-med-ai/methodology/blob/main/RULES.md) apply.
