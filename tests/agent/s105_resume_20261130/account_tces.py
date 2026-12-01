#!/usr/bin/env python3
"""Clean (tic,planet) accounting for the interrupted 2026-11-30 S105 run.

Read-only. Compares the source TCE list (data/tess-spoc-2min-tces_s105.csv,
762 TCEs) against the artifact set on disk under
runs/tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-30-2026_1435/targets/:
a TCE counts as DONE when it has either a page (_alt.pdf / _med.pdf) or a
per-page decline record (_alt.declined.json / _med.declined.json).
"""
from __future__ import annotations

import csv
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
RUN = os.path.join(ROOT, "runs",
                   "tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-30-2026_1435")
CSV = os.path.join(ROOT, "data", "tess-spoc-2min-tces_s105.csv")
ART_SUFFIXES = ("_alt.pdf", "_med.pdf", "_alt.declined.json", "_med.declined.json")


def planet_of(fname: str) -> int | None:
    m = re.search(r"modshift_\d+_(\d\d)_", fname)
    return int(m.group(1)) if m else None


def main() -> None:
    tgt = os.path.join(RUN, "targets")
    done: set[tuple[str, int]] = set()
    states: dict[tuple[str, int], dict] = {}
    for d in sorted(os.listdir(tgt)):
        tic16 = d.split("_S")[0]
        fn = os.listdir(os.path.join(tgt, d))
        for f in fn:
            if f.endswith(ART_SUFFIXES):
                pl = planet_of(f)
                if pl is None:
                    continue
                key = (tic16, pl)
                st = states.setdefault(key, {"alt_ok": False, "med_ok": False,
                                             "alt_dcl": False, "med_dcl": False})
                if f.endswith("_alt.pdf"):
                    st["alt_ok"] = True
                elif f.endswith("_med.pdf"):
                    st["med_ok"] = True
                elif f.endswith("_alt.declined.json"):
                    st["alt_dcl"] = True
                elif f.endswith("_med.declined.json"):
                    st["med_dcl"] = True
                done.add(key)
    exp: set[tuple[str, int]] = set()
    for row in csv.DictReader(open(CSV)):
        tic = str(int(row["target_id"])).zfill(16)
        pl = int(row["uid"].split("-")[1])
        exp.add((tic, pl))
    missing = sorted(exp - done)
    extra = sorted(done - exp)
    print("expected pairs : %d (distinct TICs %d)"
          % (len(exp), len({t for t, _ in exp})))
    print("done pairs     : %d" % len(done))
    print("MISSING pairs  : %d" % len(missing))
    for m in missing:
        print("   %s p%d" % (m[0], m[1]))
    print("extra pairs    : %s" % (extra or "none"))
    from collections import Counter
    c = Counter()
    for st in states.values():
        if st["alt_ok"] and st["med_ok"]:
            c["both ok"] += 1
        elif st["alt_ok"] and st["med_dcl"]:
            c["alt ok / med declined"] += 1
        elif st["med_ok"] and st["alt_dcl"]:
            c["med ok / alt declined"] += 1
        elif st["alt_dcl"] and st["med_dcl"]:
            c["both declined"] += 1
        else:
            c["INCOMPLETE (page absent, no decline record)"] += 1
    for k, v in c.most_common():
        print("  %-45s %d" % (k, v))


if __name__ == "__main__":
    main()
