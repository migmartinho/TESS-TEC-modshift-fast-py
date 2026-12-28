#!/usr/bin/env python
"""Regression: --resume must not pre-populate a re-run job's ``pages`` list.

The 1k S14-S86 run (Dec 2026) surfaced 5 TCEs whose ``summary.json`` record
listed the same ``_alt.pdf`` twice (``[alt, alt, med]``), inflating the
"Pages produced" tally by 5.  Root cause: ``_resume_result_from_disk``
appended the already-settled page(s) to the CALLER's result dict BEFORE
deciding the job incomplete, so when the job was then re-run live the
re-run appended the same page again.

A job is incomplete when exactly one detrend is settled (alt page on disk,
med neither paged nor declined) -- the interruption point between the two
independent pages.  After the fix, an incomplete check must leave the
caller's ``result`` completely untouched (in particular ``pages`` empty),
while a COMPLETE check (both settled) fills the record from disk.

All offline; no engine driver is run.

Run: ``python tests/agent/testing/test_resume_pages_sideeffect.py``
"""

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   os.pardir, os.pardir, os.pardir))
sys.path.insert(0, os.path.join(ROOT, "inhouse"))

import inhouse_page_wrapper as w  # noqa: E402

FAILS: list = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print(("PASS" if ok else "FAIL") + "  " + label +
          ("" if ok else "   -> %s" % (detail or "")))
    if not ok:
        FAILS.append(label)


TIC16 = "0000000123456789"
PLANET = 2
TAG = "S14-86_2min"
ALT = "modshift_%s_%02d_%s_alt.pdf" % (TIC16, PLANET, TAG)
MED = "modshift_%s_%02d_%s_med.pdf" % (TIC16, PLANET, TAG)
MED_DECL = "modshift_%s_%02d_%s_med.declined.json" % (TIC16, PLANET, TAG)


def fresh_result(out_dir: str) -> dict:
    """A pre-initialised result dict exactly as run_one_page creates it."""
    return {"tic": "123456789", "planet": PLANET, "run": "14-86",
            "mode": "2min", "status": "error", "out_dir": out_dir,
            "pages": [], "wall_s": 0.0, "exit_code": None, "error": None}


def main() -> int:
    wd = tempfile.mkdtemp(prefix="resume_sideeffect_")
    try:
        # ------------------------------------------------------------------
        # CASE 1 -- incomplete: alt page settled, med absent (the S14-S86
        # signature: interrupted between the two independent pages).
        out1 = os.path.join(wd, "targets", "%s_%s" % (TIC16, TAG))
        os.makedirs(out1)
        with open(os.path.join(out1, ALT), "w") as fh:
            fh.write("pdf")
        result = fresh_result(out1)
        out = w._resume_result_from_disk(result, TIC16, PLANET, TAG)
        check("incomplete job -> returns None (re-run falls through)",
              out is None)
        check("incomplete job -> caller's pages list stays EMPTY (the fix)",
              result.get("pages") == [], result.get("pages"))
        check("incomplete job -> result dict otherwise untouched",
              result["status"] == "error" and result.get("wall_s") == 0.0)
        # simulate the live re-run that follows: it appends both pages; with
        # an untouched record the final list is exactly [alt, med] (no dup).
        result["pages"].append(os.path.join(out1, ALT))
        result["pages"].append(os.path.join(out1, MED))
        check("re-run of an incomplete job ends with [alt, med] -- no dup",
              [os.path.basename(p) for p in result["pages"]] == [ALT, MED],
              result["pages"])

        # ------------------------------------------------------------------
        # CASE 2 -- complete: both detrends settled (alt page + med decline).
        # The record is re-derived from disk, pages filled, resumed flag set.
        out2 = os.path.join(wd, "targets", "%s_%s" % (TIC16, TAG))
        with open(os.path.join(out2, MED_DECL), "w") as fh:
            json.dump({"reason": "flat/zero-depth model: no in-transit "
                                 "signal"}, fh)
        result2 = fresh_result(out2)
        out = w._resume_result_from_disk(result2, TIC16, PLANET, TAG)
        check("complete job (alt ok + med declined) -> record re-derived",
              out is not None and out["status"] == "ok",
              out and out.get("status"))
        check("complete job -> pages filled exactly once (no dup)",
              out is not None
              and [os.path.basename(p) for p in out["pages"]] == [ALT],
              out and out.get("pages"))
        check("complete job -> page_status alt ok / med declined + reason",
              out is not None and out.get("page_status")
              == {"alt": "ok", "med": "declined"}
              and "flat/zero-depth" in str(out.get("page_reasons", {}).get("med")))
        check("complete job -> resumed_from_disk + wall_s None",
              out is not None and out.get("resumed_from_disk") is True
              and out.get("wall_s") is None)

        # ------------------------------------------------------------------
        # CASE 3 -- complete: both pages produced (alt + med on disk).
        out3 = os.path.join(wd, "targets", "%s_%s" % (TIC16, TAG))
        with open(os.path.join(out3, MED), "w") as fh:
            fh.write("pdf")
        result3 = fresh_result(out3)
        out = w._resume_result_from_disk(result3, TIC16, PLANET, TAG)
        check("complete job (alt + med paged) -> pages [alt, med], no dup",
              out is not None
              and [os.path.basename(p) for p in out["pages"]] == [ALT, MED],
              out and out.get("pages"))
    finally:
        shutil.rmtree(wd, ignore_errors=True)

    print()
    if FAILS:
        print("%d CHECK(S) FAILED" % len(FAILS))
        return 1
    print("ALL OK: --resume leaves incomplete-job records untouched")
    return 0


if __name__ == "__main__":
    sys.exit(main())
