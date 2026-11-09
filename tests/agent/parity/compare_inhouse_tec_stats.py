#!/usr/bin/env python3
"""Head-to-head comparison of the in-house vs TEC modshift statistics tables.

Joins two same-layout tables (the in-house ``modshift_stats.csv`` and the
TEC-side ``tec_stats.csv`` produced by ``tec_stats_table.py``) on
(tic, planet) and reports, per statistic (15 alt + 15 med), the absolute
and relative differences.  A statistic is "close" when |d| <= abs_tol or
|d| <= rel_tol * max(|ih|, |tec|, tiny).

Run:
    .venv/bin/python tests/agent/parity/compare_inhouse_tec_stats.py \
        --inhouse <workdir>/modshift_stats.csv \
        --tec <workdir>/tec_stats.csv

Exit code 0 when every statistic of every joined row is within tolerance,
1 when any differ beyond tolerance (or rows are missing on one side).
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from typing import Dict, List, Optional, Tuple


def _load(path: str) -> Dict[Tuple[str, str], Dict[str, str]]:
    """Load a stats table keyed by (16-digit tic, 2-digit planet).

    The in-house writer prepends a ``#``-comment header block (metadata);
    ``csv.DictReader`` would otherwise take the first comment line as the
    column names and load nothing.  Comment lines are skipped here so both
    table styles (with/without the block) load identically.
    """
    with open(path) as fh:
        lines = [ln for ln in fh if not ln.lstrip().startswith("#")]
    out: Dict[Tuple[str, str], Dict[str, str]] = {}
    for r in csv.DictReader(lines):
        tic = (r.get("tic") or "").zfill(16)
        plan = (r.get("planet") or "1").zfill(2)
        if tic:
            out[(tic, plan)] = r
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inhouse", required=True)
    ap.add_argument("--tec", required=True)
    ap.add_argument("--abs-tol", type=float, default=0.05,
                    help="absolute tolerance (sigma units) [default 0.05]")
    ap.add_argument("--rel-tol", type=float, default=0.01,
                    help="relative tolerance [default 0.01]")
    args = ap.parse_args(argv)

    ih = _load(args.inhouse)
    tc = _load(args.tec)
    stats = ["alt_pri", "alt_sec", "alt_ter", "alt_pos", "alt_fa1", "alt_fa2",
             "alt_fred", "alt_pri_ter", "alt_pri_pos", "alt_sec_ter",
             "alt_sec_pos", "alt_odd_evn", "alt_dmm", "alt_shape", "alt_tat",
             "med_pri", "med_sec", "med_ter", "med_pos", "med_fa1", "med_fa2",
             "med_fred", "med_pri_ter", "med_pri_pos", "med_sec_ter",
             "med_sec_pos", "med_odd_evn", "med_dmm", "med_shape", "med_tat"]

    keys = sorted(set(ih) | set(tc))
    bad = 0
    missing = []
    print("%-20s %-3s %-11s %8s %8s" % ("tic", "pn", "stat", "inhouse", "TEC"))
    for k in keys:
        if k not in ih:
            missing.append("inhouse-missing %s p%s" % k); continue
        if k not in tc:
            missing.append("tec-missing %s p%s" % k); continue
        a, b = ih[k], tc[k]
        # Display: strip the leading zero-padding only.  (An earlier version
        # used rstrip("0"), which mangled TICs ending in 0, e.g.
        # 0000000003462120 -> "...346212".)
        print("%-20s p%s" % (k[0].lstrip("0") or "0", k[1]))
        for s in stats:
            va, vb = a.get(s, ""), b.get(s, "")
            try:
                fa, fb = float(va), float(vb)
            except (ValueError, TypeError):
                print("   %-11s  (missing: ih=%r tec=%r)" % (s, va, vb))
                bad += 1
                continue
            d = fa - fb
            scale = max(abs(fa), abs(fb), 1e-12)
            if not (abs(d) <= args.abs_tol or abs(d) <= args.rel_tol * scale):
                print("   %-11s  DIFF ih=%g tec=%g (d=%+.4f, %.2f%%)"
                      % (s, fa, fb, d, 100.0 * d / scale))
                bad += 1
    if missing:
        print("\nMISSING ROWS:")
        for m in missing:
            print("  " + m)
    print("\nRESULT: %s (%d stat diffs, %d missing rows)"
          % ("PASS" if (bad == 0 and not missing) else "FAIL", bad, len(missing)))
    return 0 if (bad == 0 and not missing) else 1


if __name__ == "__main__":
    sys.exit(main())
