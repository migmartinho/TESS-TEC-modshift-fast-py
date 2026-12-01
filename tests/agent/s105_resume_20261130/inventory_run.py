#!/usr/bin/env python3
"""Inventory the interrupted S105 run (2026-11-30 14:35) for a resume.

Read-only census of ``runs/tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-30-2026_1435``:

1. Run-level artifacts present at the workdir root (summary.json, summary.md,
   run.config.yaml, modshift_stats.csv) -- absent if the batch was
   interrupted before the finalisation step.
2. Per-job classification (pages / declines / logs / timing) from disk
   facts, mirroring the wrapper's own disk-based status model.
3. Comparison against the source TCE list (same CSV as the previous,
   completed S105 run) to identify which TCEs completed vs are missing
   (never started / killed mid-flight) -- the resume work list.

Usage: ``.venv/bin/python tests/agent/s105_resume_20261130/inventory_run.py``
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
RUN = os.path.join(ROOT, "runs",
                   "tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-30-2026_1435")
PREV = os.path.join(ROOT, "runs",
                    "tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-24-2026_1620")


def job_state(jdir: str) -> dict:
    """Classify one job folder from disk facts (the wrapper's model)."""
    files = set(os.listdir(jdir))
    name = os.path.basename(jdir)
    alt_pdf = any(f.startswith("modshift_") and f.endswith("_alt.pdf")
                  for f in files)
    med_pdf = any(f.startswith("modshift_") and f.endswith("_med.pdf")
                  for f in files)
    alt_decl = any(f.endswith("_alt.declined.json") for f in files)
    med_decl = any(f.endswith("_med.declined.json") for f in files)
    logs = sorted(f for f in files if f.startswith("run_") and f.endswith(".log"))
    timing = any(f.startswith("timing_") and f.endswith(".json") for f in files)
    state = {"alt_pdf": alt_pdf, "med_pdf": med_pdf,
             "alt_declined": alt_decl, "med_declined": med_decl,
             "logs": len(logs), "timing": timing}
    if alt_pdf and med_pdf:
        state["cls"] = "OK both pages"
    elif (alt_pdf or med_pdf):
        state["cls"] = "OK (one page: %s)" % ("alt" if alt_pdf else "med")
    elif alt_decl or med_decl:
        state["cls"] = "DECLINED (alt=%s med=%s)" % (alt_decl, med_decl)
    elif logs:
        state["cls"] = "PARTIAL/ERROR (log only, no page/decline)"
    else:
        state["cls"] = "EMPTY (folder created, nothing landed)"
    return state


def main() -> int:
    tgt = os.path.join(RUN, "targets")
    print("== run root ==")
    for f in sorted(os.listdir(RUN)):
        p = os.path.join(RUN, f)
        print("  %s %s" % ("dir" if os.path.isdir(p) else "file", f))
    jobs = sorted(d for d in os.listdir(tgt) if os.path.isdir(os.path.join(tgt, d)))
    print("\n== %d job folders under targets/ ==" % len(jobs))
    cls: Counter = Counter()
    detail: dict = {}
    for d in jobs:
        st = job_state(os.path.join(tgt, d))
        cls[st["cls"]] += 1
        detail[d] = st
    for c, n in cls.most_common():
        print("  %-45s %d" % (c, n))

    # the source TCE list -- the previous (completed) S105 run records it
    prev_summ = os.path.join(PREV, "summary.json")
    print("\n== source TCE list ==")
    expect: set = set()
    if os.path.isfile(prev_summ):
        with open(prev_summ) as fh:
            pm = json.load(fh)
        csvpath = (pm.get("run", {}).get("inputs", {}) or {}).get("csv")
        print("  previous run's CSV: %s" % csvpath)
        print("  previous run's n_tasks: %s" %
              (pm.get("run", {}).get("tally", {}) or {}).get("n_tasks"))
        expect = {(r["tic"] for r in pm["results"]) if False else
                          set((str(int(r["tic"])), int(r["planet"]))
                              for r in pm["results"])}
    done_by_tic = {}
    for d in jobs:
        # folder name: <tic16>_S<run>_<mode>  -- planet comes from its files
        tic16 = d.split("_S")[0]
        st = detail[d]
        any_art = (st["alt_pdf"] or st["med_pdf"] or st["alt_declined"]
                   or st["med_declined"])
        # planet: from a page/decline filename modshift_<tic16>_NN_<run>_<det>
        import re  # noqa: PLC0415 - local
        m = re.search(r"modshift_%s_(\d\d)_" % tic16, " ".join(
            os.listdir(os.path.join(tgt, d))))
        pnum = int(m.group(1)) if m else None
        done_by_tic.setdefault((tic16, pnum), []).append((d, any_art))

    missing = sorted(e for e in expect
                     if tuple((e[0], e[1])) not in done_by_tic)
    extra = sorted(set((k[0], k[1]) for k in done_by_tic) - expect)
    print("  expected TCEs (prev S105 run): %d" % len(expect))
    print("  job folders seen           : %d (distinct TCEs: %d)"
          % (len(jobs), len(done_by_tic)))
    print("  TCEs in folder set but not expected (sanity): %s" % extra)
    print("  TCEs MISSING (no folder -> resume work): %d" % len(missing))
    for t in missing:
        print("    %s p%s" % (t[0], t[1]))

    # the incomplete folders (no page and no decline) are the other half
    incomplete = [(d, detail[d]["cls"]) for d in jobs
                  if not (detail[d]["alt_pdf"] or detail[d]["med_pdf"]
                          or detail[d]["alt_declined"]
                          or detail[d]["med_declined"])]
    print("\n  folders WITHOUT a page/decline artifact (re-run or inspect): %d"
          % len(incomplete))
    for d, c in incomplete:
        print("    %s  %s" % (d, c))
    print("\n== previous run per-TCE status for cross-reference ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())
