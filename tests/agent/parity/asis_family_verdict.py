#!/usr/bin/env python3
"""Classify the as-is flip-family comparison output.

Reads the three-way artifact (as-is TEC chain vs in-house port vs TEV/MIT
production) produced by ``tec_asis_2tce_compare.py`` and classifies each
(TCE, branch) row by which side the as-is chain tracks:

* PROVENANCE   -- as-is ~ port, production is the outlier.  The production
  page could not have come from this SPOC file/state; the port is faithful.
* ENGINE-SIDE  -- as-is ~ production, the port is the outlier.  A genuine
  port-vs-TEC engine discrepancy (candidate: the reported Issue-1
  transit-window family); needs the C++ oracle, not a provenance call.
* BORDERLINE   -- all three within the band; the flag flip was a near-
  threshold straddle within noise of any of the three runs.

Usage
-----
    ./.venv/bin/python tests/agent/parity/asis_family_verdict.py \
        --csv runs/tec/tec_asis_flips_20261112/tec_asis_vs_port_vs_prod.csv \
        [--band 0.03]
"""
from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from typing import Dict, Optional, Sequence, Tuple

# The statistics whose relative spread carries the Uniq/HasSec gates.
STATS = ("pri", "sec", "ter", "pos", "fa1", "fa2", "fred")
#: (TIC, branch) verdict priority for the per-TCE roll-up.
ORDER = {"ENGINE-SIDE": 0, "NO-ASIS": 1, "PROVENANCE": 2,
         "BORDERLINE": 3, "NO-DATA": 4}


def _f(row: Dict[str, str], key: str) -> Optional[float]:
    """Float cell or None (empty / '-' / NaN / non-numeric)."""
    v = row.get(key)
    if v is None or v in ("", "-"):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def classify(r_aih: Optional[float], r_aprod: Optional[float],
             band: float) -> str:
    """Verdict from the two signed relative spreads (abs-taken here)."""
    if r_aih is None and r_aprod is None:
        return "NO-ASIS"
    a = abs(r_aih) if r_aih is not None else 0.0
    b = abs(r_aprod) if r_aprod is not None else 0.0
    if a < band and b < band:
        return "BORDERLINE"
    if b > max(band, a):
        return "PROVENANCE"
    if a > max(band, b):
        return "ENGINE-SIDE"
    return "BORDERLINE"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--flip-csv", default=None,
                    help="optional flip table (onek_tevmit_vetting_flips.csv)"
                         " — per-TCE roll-up then uses ONLY the branches "
                         "whose Uniq/HasSec bits actually flipped")
    ap.add_argument("--band", type=float, default=0.03,
                    help="relative band for BORDERLINE (default 3 %)")
    args = ap.parse_args(argv)

    # Flip branches per TCE (med = DV branch, alt = Alt branch).
    flip_blocks: Dict[int, set] = {}
    if args.flip_csv:
        with open(args.flip_csv, newline="", errors="ignore") as fh:
            lines = (ln for ln in fh
                     if not ln.lstrip().lstrip('"').lstrip().startswith("#"))
            for row in csv.DictReader(lines):
                try:
                    tic = int(row.get("tic"))
                except (TypeError, ValueError):
                    continue
                bs = set()
                if (str(row.get("hassec_flip_Alt")) in ("True", "1")
                        or str(row.get("uniq_flip_Alt")) in ("True", "1")):
                    bs.add("alt")
                if (str(row.get("hassec_flip_DV")) in ("True", "1")
                        or str(row.get("uniq_flip_DV")) in ("True", "1")):
                    bs.add("med")
                if bs:
                    flip_blocks[tic] = flip_blocks.get(tic, set()) | bs

    per: Dict[Tuple[int, str], Dict[str, dict]] = defaultdict(dict)
    with open(args.csv, newline="") as fh:
        lines = (ln for ln in fh
                 if not ln.lstrip().lstrip('"').lstrip().startswith("#"))
        for row in csv.DictReader(lines):
            q = (row.get("quant") or "").strip()
            m = re.match(r"^\[(\d+) (med|alt)\] stat (\w+)$", q)
            if not m:
                continue
            tic, block, stat = int(m.group(1)), m.group(2), m.group(3)
            if stat not in STATS:
                continue
            per[(tic, block)][stat] = {
                "asis": _f(row, "asis"), "ih": _f(row, "inhouse"),
                "prod": _f(row, "production"),
                "r_aih": _f(row, "rel asis-vs-ih"),
                "r_aprod": _f(row, "rel asis-vs-prod"),
            }

    print("TIC/block   verdict       worst-stat  r(asis-ih)  r(asis-prod)")
    branch_info: Dict[Tuple[int, str], Tuple[str, str]] = {}
    branch_tics = set()
    for (tic, block) in sorted(per):
        row = per[(tic, block)]
        best = None        # (priority, spread, stat, ra, rp)
        labels = [None]
        for s in STATS:
            cell = row.get(s)
            if not cell:
                continue
            lab = classify(cell["r_aih"], cell["r_aprod"], args.band)
            labels.append((ORDER.get(lab, 9), lab))
            spread = max(abs(cell["r_aih"] or 0.0),
                         abs(cell["r_aprod"] or 0.0))
            if best is None or spread > best[1]:
                best = (ORDER.get(lab, 9), spread, s,
                        cell["r_aih"], cell["r_aprod"])
        # label = most-decisive verdict among the row's stats
        label = min(labels[1:], key=lambda t: t[0])[1] if labels[1:] \
            else "NO-DATA"
        branch_info[(tic, block)] = (label, best[2] if best else "")
        branch_tics.add(tic)
        ra = best[3] if best else None
        rp = best[4] if best else None
        bs = best[2] if best else "-"
        print("%-10s %s   %-12s  %s         %10.4f  %12.4f" % (
            tic, block, label, bs,
            ra if ra is not None else float("nan"),
            rp if rp is not None else float("nan")))
    counts: Dict[str, int] = defaultdict(int)
    # Per-TCE roll-up: use ONLY the branches that actually flipped (when the
    # flip table is supplied); decisive = lowest ORDER rank among them.
    def _tce_label(tic: int) -> Tuple[str, str]:
        blocks = flip_blocks.get(tic)
        cands = [(b, v, ws) for (t, b), (v, ws) in branch_info.items()
                 if t == tic and (blocks is None or b in blocks)]
        if not cands:  # no flip table, or no matching branch row
            cands = [(b, v, ws) for (t, b), (v, ws) in branch_info.items()
                     if t == tic]
        if not cands:
            return ("NO-ASIS", "")
        return min(cands, key=lambda c: ORDER.get(c[1], 9))[1:]

    print("\nTCE roll-up (decisive flipped branch governs):")
    for tic in sorted(branch_tics):
        v, ws = _tce_label(tic)
        print("  %-16d %s   (branch stat: %s)" % (tic, v, ws))
        counts[v] += 1
    print("\nTCE counts: " + "  ".join(
        "%s=%d" % (k, counts[k])
        for k in sorted(counts, key=lambda x: ORDER.get(x, 9))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
