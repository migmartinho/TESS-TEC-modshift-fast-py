#!/usr/bin/env python
"""Repair the duplicated ``pages`` entries in ``summary.json`` + regenerate
the run report (``summary.md``) and the new ``jobs.csv`` listing from the
repaired record.

Background (root cause: tests/agent/testing/test_resume_pages_sideeffect.py):
``_resume_result_from_disk`` used to append already-settled pages to the
CALLER's result before the completeness check, so a ``--resume`` job that
was interrupted between its alt and med page was re-run and then double-
listed its alt page in ``summary.json`` (``[alt, alt, med]``), inflating
"Pages produced" by 5 in each affected run.  The pages on disk are correct
in every case (each TCE has at most its two pages); only the record's
``pages`` list (and the derived ``n_pages`` tally) was wrong.

Affected runs (the only two with the dup-pages signature, found 2026-12-28
by scanning every run's summary.json):
  runs/tec-modshift-fast-py_tess-spoc-2min-tces_S14-S86_12-15-2026_1421
      5 jobs (233689439 p3, 233798897 p3, 407515765 p1, 441715039 p1,
      75784209 p2); n_pages 38647 -> 38642
  runs/tec-modshift-fast-py_tess-spoc-2min-tces_S1-S96_12-15-2027_1401
      5 jobs (179586885 p2, 231088597 p4, 272429196 p1, 293973218 p2,
      300447314 p1); n_pages 39964 -> 39959

Steps per run:
  1. back up summary.json -> summary.json.bak-pagesfix-20261228
  2. dedupe each result's ``pages`` (first-seen order preserved) and
     recompute ``run.tally.n_pages`` from the deduped lists
  3. rewrite summary.json (same indent=2 style)
  4. regenerate summary.md (the new slim Jobs layout) + jobs.csv from the
     repaired record, using the current inhouse/modshift_run_report.py

Offline; the engine driver is not run.

Run: ``python tests/agent/report_jobs_csv_20261228/repair_and_regen.py``
"""

import json
import os
import shutil
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   os.pardir, os.pardir, os.pardir))
sys.path.insert(0, os.path.join(ROOT, "inhouse"))

import modshift_run_report as rr  # noqa: E402

RUNS = [
    "runs/tec-modshift-fast-py_tess-spoc-2min-tces_S14-S86_12-15-2026_1421",
    "runs/tec-modshift-fast-py_tess-spoc-2min-tces_S1-S96_12-15-2027_1401",
]
BAK_SUFFIX = ".bak-pagesfix-20261228"


def main() -> int:
    rc = 0
    for rel in RUNS:
        workdir = os.path.join(ROOT, rel)
        sp = os.path.join(workdir, "summary.json")
        if not os.path.isfile(sp):
            print("SKIP  %s (no summary.json)" % rel)
            continue
        print("== %s" % rel)
        with open(sp) as fh:
            data = json.load(fh)
        results = data.get("results", [])
        fixed = []
        for r in results:
            if r.get("pages") and len(r["pages"]) != len(set(r["pages"])):
                before = len(r["pages"])
                r["pages"] = list(dict.fromkeys(r["pages"]))
                fixed.append((r["tic"], r["planet"], before, len(r["pages"])))
        old_npages = data.get("run", {}).get("tally", {}).get("n_pages")
        new_npages = sum(len(dict.fromkeys(r.get("pages") or []))
                         for r in results)
        # cross-check against the pages actually on disk (the ground truth)
        on_disk = sum(1 for r in results for p in r.get("pages", [])
                      if os.path.isfile(p))
        mdp = os.path.join(workdir, "summary.md")
        if fixed:
            bak = sp + BAK_SUFFIX
            shutil.copy2(sp, bak)
            print("  backed up summary.json -> %s" % os.path.basename(bak))
            if os.path.isfile(mdp):
                shutil.copy2(mdp, mdp + BAK_SUFFIX)
                print("  backed up summary.md   -> %s" % os.path.basename(mdp + BAK_SUFFIX))
            if data.get("run", {}).get("tally", {}).get("n_pages") is not None:
                data["run"]["tally"]["n_pages"] = new_npages
            with open(sp, "w") as fh:
                json.dump(data, fh, indent=2)
            print("  deduped %d job(s): %s"
                  % (len(fixed),
                     ", ".join("%s p%s (%d->%d)" % (t, p, b, a)
                               for t, p, b, a in fixed)))
            print("  n_pages: %s -> %s (pages on disk: %d)"
                  % (old_npages, new_npages, on_disk))
            if on_disk != new_npages:
                print("  WARNING: record page count != pages on disk -- "
                      "review before trusting the report")
                rc = 1
        else:
            print("  no duplicated pages entries found (already clean); "
                  "record n_pages=%s, pages on disk=%d"
                  % (old_npages, on_disk))
            if old_npages is not None and on_disk != old_npages:
                print("  WARNING: tally != pages on disk")
                rc = 1

        # regenerate the human-readable report pair from the repaired record
        md = rr.write_run_report(workdir, results, data.get("run"))
        csvp = rr.write_jobs_csv(workdir, results, data.get("run"))
        for p in (md, csvp):
            with open(p) as fh:
                n = sum(1 for _ in fh)
            print("  wrote %-12s %8.1f KB, %6d lines"
                  % (os.path.basename(p), os.path.getsize(p) / 1024, n))
        print()
    return rc


if __name__ == "__main__":
    sys.exit(main())
