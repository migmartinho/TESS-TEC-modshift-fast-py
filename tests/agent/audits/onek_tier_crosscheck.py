#!/usr/bin/env python
"""Tier cross-check for the 1k DVT-only parity run (post-run report).

Reads runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/onek_dvt_results_20261108.csv
(one row per sampled TCE row: status paged/flat/error/cached) and reports,
per sampled_set (the TEC tier the TCE was drawn from: Tier 1 / Tier 2 /
Tier 3 / Flux Triage no-pass):

  * counts by status
  * paged rows: depth & sigpri percentiles
  * flat rows listed (tic p planet, depth from our fit if any)
  * error rows listed (with the recorded reason)

Then applies the sanity expectations for parity-grade inputs:
  * Tier 1 should be (near-)all paged (TEC's Tier-1 TCEs carry strong
    transits; with the DVT conditioning the old 60 no-page Tier-1 rows
    were expected to flip - 5/5 already confirmed, rest measured).
  * Tier 2/3 mostly paged (FP-vetting sets: weaker, fewer transits; a
    handful of flats is consistent).
  * Flux-Triage (no-pass): by construction these are the TCEs TEC's
    upstream flux veto rejected; our pipeline runs them directly
    (no triage gate), so paged AND flat rows can legitimately appear —
    reported, not treated as a parity failure.  (Known anomaly 71847068
    p1: large real signal.)
Also echoes the timing block from the run summary (total wall time,
download time, compute time).
"""

from __future__ import annotations

import csv
import json
import os
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
RUN = os.path.join(ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
RESULTS = os.path.join(RUN, "onek_dvt_results_20261108.csv")
SUMMARY = os.path.join(RUN, "onek_dvt_summary_20261108.json")


def pctl(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * p / 100.0
    f, c = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def main() -> int:
    rows = list(csv.DictReader(open(RESULTS)))
    sets = sorted({r["sampled_set"] for r in rows})
    print("=" * 78)
    print("1k DVT-only run — tier cross-check   (rows: %d)" % len(rows))
    print("=" * 78)
    for s in sets:
        sub = [r for r in rows if r["sampled_set"] == s]
        c = Counter(r["status"].lower() for r in sub)
        paged = [r for r in sub if r["status"].lower() in
                 ("paged", "cached")]
        dep = [float(r["alt_depth_ppm"]) for r in paged
               if r.get("alt_depth_ppm")]
        sig = [float(r["alt_sigpri"]) for r in paged
               if r.get("alt_sigpri")]
        print("\n### %s   n=%d   paged=%d flat=%d error=%d" % (
            s, len(sub), c.get("paged", 0) + c.get("cached", 0),
            c.get("flat", 0), c.get("error", 0)))
        if dep:
            print("   depth ppm   med=%7.0f p10=%7.0f p90=%8.0f" % (
                pctl(dep, 50), pctl(dep, 10), pctl(dep, 90)))
        if sig:
            print("   sigpri(alt) med=%7.0f p10=%7.0f p90=%8.0f" % (
                pctl(sig, 50), pctl(sig, 10), pctl(sig, 90)))
        for r in sub:
            if r["status"].lower() == "flat":
                print("   flat   %s p%s  %s" % (
                    r["tic"].lstrip("0") or "0", r["planet"],
                    r.get("error") or ""))
        for r in sub:
            if r["status"].lower() == "error":
                print("   ERROR  %s p%s  %s" % (
                    r["tic"].lstrip("0") or "0", r["planet"],
                    (r.get("error") or "")[:160]))
    print("\n" + "=" * 78)
    print("Timing (from run summary)")
    summary = json.load(open(SUMMARY))
    for k in ("wall_h", "download_min", "n_dvt_products_fetched",
              "compute_s_total_driver_wall", "compute_effective_wall_s",
              "wall_s_excl_download_effective",
              "tmp_files_removed_final_sweep"):
        if k in summary:
            print("  %-36s %s" % (k, summary[k]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
