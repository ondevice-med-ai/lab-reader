# Agent instructions

Read [README.md](README.md) first.

- This package only reads reports. Recognising which test a name refers to belongs to [`lab-normaliser`](https://github.com/ondevice-med-ai/lab-normaliser). Comparing methods and models belongs to [`bench-lab-reports`](https://github.com/ondevice-med-ai/bench-lab-reports). Starting a model, storage and screens belong to the app.
- Copy what is printed. Never convert, correct or complete a value. When unsure, mark the row for a check.
- Do not write rules for one laboratory or one report.
- Any change to the output needs a new `VERSION`, and a new `READER_VERSION` if the reading of the PDF changes.
- Synthetic data only, also in tests and issues.

To fix a reading problem, start from the [known reading failures](README.md#known-reading-failures). No false result may disappear in silence: a rule that leaves out a line must list it in `trace["set_aside"]`. Recognised table headings and ranges on their own line are handled separately.

Check your work with `python -m pytest tests`.
