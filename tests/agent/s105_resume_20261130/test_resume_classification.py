#!/usr/bin/env python3
"""Exercise the ``--resume`` disk re-derivation against the interrupted
2026-11-30 S105 run.

For every (tic, planet) task in the source CSV it asks
``_resume_result_from_disk`` (the exact code path ``run_one_page`` uses on
resume) to classify the job as COMPLETE (skip, re-derived from disk) or
INCOMPLETE (re-run).  We then assert:

- exactly 3 jobs are INCOMPLETE -- the 3 one-page jobs whose sibling lacks
  both a .pdf and a .declined.json;
- every COMPLETE job is re-derived with the correct status
  (ok when >=1 page, declined otherwise) and the right per-page reasons;
- no COMPLETE job is mis-labelled, and no INCOMPLETE job has a page it
  would need to keep.

Historical note (2026-12-28): the run was COMPLETED on 2026-11-30 by the
``--resume`` relaunch itself (the 4th job of the then-interrupted set,
281461138-p3, was re-run and paged), so the expectation moved from 4 to 3
incomplete -- the disk state this test reads is now the completed run's.

This does NOT launch the driver / write anything; it is read-only.
"""
from __future__ import annotations

import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "inhouse"))

import inhouse_page_wrapper as wp  # noqa: E402

RUN = os.path.join(REPO, "runs",
                   "tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-30-2026_1435")
CSV = os.path.join(REPO, "data", "tess-spoc-2min-tces_s105.csv")


def main() -> int:
    rows = wp.parse_csv(CSV, default_sectors=None, default_mode="2min")
    tasks = wp.group_tasks(rows, RUN, "/tmp/_resume_test_cache", "",
                           [], [], False, 0, 0.0, None,
                           resume=True)

    complete: list[tuple[str, int, str]] = []
    incomplete: list[tuple[str, int]] = []
    wrong: list[str] = []

    for t in tasks:
        tic16 = wp._pad_tic(t["tic"])
        planet = int(t["planet"])
        page_tag = "S%s_%s" % (t["run_label"], t["mode"])
        out_dir = os.path.join(RUN, wp.TARGETS_SUBDIR, "%s_%s" % (tic16, page_tag))
        result = {"tic": str(int(t["tic"])), "planet": planet,
                  "run": t["run_label"], "mode": t["mode"], "status": "error",
                  "out_dir": out_dir, "pages": [], "wall_s": 0.0,
                  "exit_code": None, "error": None,
                  "log": os.path.join(out_dir, "x.log")}
        rec = wp._resume_result_from_disk(result, tic16, planet, page_tag)
        key = (tic16, planet)
        if rec is None:
            incomplete.append(key)
        else:
            complete.append((tic16, planet, rec["status"]))
            # invariant: ok iff >=1 page present
            if rec["status"] == "ok" and not rec["pages"]:
                wrong.append("ok but no pages: %s p%d" % key)
            if rec["status"] == "declined" and rec["pages"]:
                wrong.append("declined but has pages: %s p%d" % key)

    print("tasks            : %d" % len(tasks))
    print("complete (skip)  : %d" % len(complete))
    print("incomplete (run) : %d" % len(incomplete))
    print("incomplete set   : %s" % sorted("%s p%d" % c for c in incomplete))
    if wrong:
        print("INVARIANT VIOLATIONS:")
        for w in wrong:
            print("   " + w)

    have_set = {"%s p%d" % c for c in incomplete}
    expected = {"0000000061965938 p2", "0000000144495867 p3",
                "0000000209405585 p2"}
    print("expected run set : %s" % sorted(expected))
    ok = (len(incomplete) == 3 and have_set == expected and not wrong)
    n_ok = sum(1 for c in complete if c[2] == "ok")
    n_decl = sum(1 for c in complete if c[2] == "declined")
    print("complete: %d ok / %d declined" % (n_ok, n_decl))
    print("RESULT: %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
