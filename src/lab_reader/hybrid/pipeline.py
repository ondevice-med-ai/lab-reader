"""Pipeline D for one native PDF:
reader -> mapper -> running text -> checks -> route -> (refiner) -> merge -> extraction-1.

``refiner`` is a callable ``messages -> response dict`` (the runner's persisted request), or None for C-geo.
Everything except the refiner call is deterministic.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, replace
from pathlib import Path

from ..geo import read_pdf
from ..geo.scan import Ocr
from .checks import DEFAULT_THETA, run_checks
from .continuations import PREFACE_TIMESTAMP, attach_wrapped_ranges, preface_timestamps
from .mapper import map_document, to_result
from .merge import MERGE_ID, merge, outcome_dict
from .refine import REFINE_ID, build_messages, parse_edits, render_input
from .route import ROUTE_ID, decide
from .running_text import RUNNING_TEXT_ID, set_aside
from .scan_checks import SCAN_CHECKS_ID, run_scan_checks, scan_evidence

D_TRACE_VERSION = "d-trace-1"


def empty_output() -> dict:
    return {"document": {"lab_name": None, "collection_date": None, "report_date": None},
            "results": [], "notes": [], "inconsistencies": []}


def run_document(pdf: Path, mode: str, prompt: str | None, refiner: Callable[[list[dict]], dict] | None,
                 theta: float = DEFAULT_THETA, *, wrapped_ranges: bool = False,
                 reader_lock: AbstractContextManager | None = None,
                 row_provenance: bool = False, ocr: Ocr | None = None) -> tuple[dict, dict, dict]:
    """Return (extraction-1 output, D trace, timings).

    ``row_provenance`` adds ``trace["output_rows"]``: the row id and text-line ids of every output row, in the order
    of ``output["results"]`` (repaired and added rows included). Off by default, so existing traces are unchanged.

    ``ocr`` reads the scanned pages (see :mod:`lab_reader.geo.scan`). Their rows get extra checks, and
    ``trace["scan"]`` says for every field what the OCR read and where. A document with scanned pages is not sent to
    the refiner: it sees only text, so it cannot tell a misread character from a printed one.
    """
    t0 = time.perf_counter()
    with reader_lock if reader_lock is not None else nullcontext():
        doc = read_pdf(pdf) if ocr is None else read_pdf(pdf, ocr=ocr)
    t_read = time.perf_counter()
    doc, rows, aside = set_aside(doc, map_document(doc))
    attachments = []
    if wrapped_ranges:
        rows, attachments = attach_wrapped_ranges(doc, rows)
    row_sig, extra = run_checks(doc, rows, theta)
    scanned = any(p.source == "ocr" for p in doc.pages)
    if scanned:
        for row_id, signals in run_scan_checks(doc, rows, doc.pages).items():
            row_sig[row_id].extend(signals)
        if any(p.n_words for p in doc.pages):         # a page with only a drawing does not stop the reviewer
            mode = "none"
    decision = decide(mode, rows, row_sig, extra, doc)
    t_checks = time.perf_counter()

    trace: dict = {"trace_version": D_TRACE_VERSION, "route_id": ROUTE_ID, "refine_id": REFINE_ID,
                   "merge_id": MERGE_ID, "running_text_id": RUNNING_TEXT_ID, "mode": mode, "theta": theta,
                   "reader": {"reader_id": doc.reader_id, "reader_version": doc.reader_version,
                              "n_pages": doc.n_pages, "n_lines": len(doc.lines),
                              "has_text_layer": doc.has_text_layer, "diagnostics": doc.diagnostics},
                   "set_aside": aside,
                   "candidates": [asdict(r) for r in rows],
                   "signals": {rid: [asdict(s) for s in sig] for rid, sig in row_sig.items() if sig},
                   "extra_signals": [asdict(s) for s in extra],
                   "route": decision.to_dict(), "refiner": None}
    if wrapped_ranges:
        trace["range_attachments"] = attachments
    edits: list | None = []
    llm_s = 0.0
    if decision.call:
        if refiner is None or prompt is None:
            raise RuntimeError(f"routing mode {mode!r} requested a refiner call but no refiner is configured")
        user_text = render_input(doc, rows, row_sig, decision)
        response = refiner(build_messages(prompt, user_text))
        llm_s = response.get("wall_s") or 0.0
        if response.get("status") != "ok":
            edits, reason = None, f"request_{response.get('status')}"
        elif response.get("finish_reason") != "stop":     # only a completed answer is used
            edits, reason = None, f"finish_{response.get('finish_reason')}"
        else:
            edits, reason = parse_edits(response.get("raw_output"))
        trace["refiner"] = {"status": response.get("status"), "finish_reason": response.get("finish_reason"),
                            "parse_error": reason, "n_edits": None if edits is None else len(edits),
                            "edits": None if edits is None else [asdict(e) for e in edits],
                            "usage": response.get("usage"), "wall_s": response.get("wall_s"),
                            "input_chars": len(user_text)}
    t_llm = time.perf_counter()
    out_rows, outcomes, rejected = merge(doc, rows, row_sig, edits,
                                         decision.row_ids if decision.call else [],
                                         decision.line_ids if decision.call else [])
    if attachments and decision.scope != "document":
        timestamps = preface_timestamps(doc, out_rows)
        outcomes = [
            replace(o, status="unresolved", signals_after=[*o.signals_after, PREFACE_TIMESTAMP])
            if o.status == "kept" and o.row_id in timestamps else o
            for o in outcomes
        ]
    t_merge = time.perf_counter()
    trace["rejected_edits"] = rejected
    if scanned:
        trace["scan"] = {"checks_id": SCAN_CHECKS_ID, "pages": [p.to_dict() for p in doc.pages],
                         "fields": scan_evidence(doc, out_rows, doc.pages)}
    if row_provenance:
        trace["output_rows"] = [{"row_id": r.row_id, "line_ids": list(r.line_ids)} for r in out_rows]
    trace["outcomes"] = [outcome_dict(o) for o in outcomes]
    trace["refiner_failed"] = bool(decision.call and edits is None)
    trace["status_counts"] = {s: sum(o.status == s for o in outcomes)
                              for s in ("kept", "repaired", "conflict", "unresolved", "added", "dropped")}
    output = empty_output()
    output["results"] = [to_result(r) for r in out_rows]
    timings = {"reader_s": t_read - t0, "checks_s": t_checks - t_read, "llm_s": llm_s,
               "llm_wall_s": t_llm - t_checks, "merge_s": t_merge - t_llm, "end_to_end_s": t_merge - t0,
               "n_requests": 1 if decision.call else 0,
               "refiner_failed": bool(decision.call and edits is None),
               "completion_tokens": ((trace["refiner"] or {}).get("usage") or {}).get("completion_tokens") or 0}
    return output, trace, timings
