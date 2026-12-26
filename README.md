# Lab reader

Reads the results printed in a PDF laboratory report and says which rows need a check. It works on the device, and it never interprets or corrects a value.

It is part of [OnDevice Med AI](https://github.com/ondevice-med-ai). The app and the benchmark install the same version, so what is measured is what people use.

## What it does

1. Reads the text and its position in the PDF.
2. Builds the table: test, value, unit, reference range and flag, as printed.
3. Checks every row against the printed text.
4. Optionally asks a local model to review the doubtful rows. A correction is accepted only if its words are printed in the report.
5. Returns the rows, where each one was printed, and which ones a person should check.

The package contains no model and does not start one. The program that uses it passes a function that calls the model, so changing the model does not change the reader.

## Use it

```python
from pathlib import Path
from lab_reader import run_document

output, trace, timings = run_document(
    Path("report.pdf"), "none", None, None, wrapped_ranges=True, row_provenance=True
)
```

`output` follows [`extraction-1`](src/lab_reader/extraction-1.schema.json). `trace["outcomes"]` gives the state of every row.

To add a reviewer, use the mode `"on_demand"`, the text from `review_prompt()` and a function that receives the messages and returns `status`, `finish_reason` and `raw_output`. The model must answer in the format of `load_schema("d-delta-1")`.

## Limits

- Only PDFs with selectable text. Scans and photos are not read.
- Tested on synthetic reports, mostly in English and in four layouts. Expect more errors on others.
- Without a reviewer, sentences in the header or footer can be returned as rows.
- It is research software, not a medical device. A person must check the result.

## Evidence

The method was measured in [EXP-001](https://github.com/ondevice-med-ai/bench-lab-reports/blob/7575555834165d964a7c73de9722f77cab7280c0/experiments/EXP-001/reports/2026-12-12_exp001-hybrid-fresh/analysis.md), before it became a package. The [design document](https://github.com/ondevice-med-ai/bench-lab-reports/blob/7575555834165d964a7c73de9722f77cab7280c0/experiments/EXP-001/D-DESIGN.md) explains each step.

Code is under [Apache-2.0](LICENSE).
