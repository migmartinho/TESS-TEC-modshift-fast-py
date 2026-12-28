#!/usr/bin/env python
"""Time comparison: in-house engine vs TEC chain, per TCE (SME-50 batch).

Answers the SME question *"for a similar amount of resources, how much time
does each pipeline take to produce the modshift page + results, per TCE?"*

Metrics, per (TIC, planet) row:

* ``inhouse_s``  -- wall time of the in-house per-row job (the driver log's
  ``[i/50] ok ... Xs`` line).  This is one Python process doing conditioning
  (detrend of alt+med) + two trpezoid fits + two modshift pages/stats.  Data
  are read from a warm local MAST cache (no network).
* ``tec_core_s`` -- sum of the *required* TEC chain steps that are actually
  needed to produce the modshift page + results (``gather, dvts, ses_mes,
  flux_triage, modshift1, modshift2``).  This is pure chain compute (excludes
  product download and the optional report/federation steps), taken from the
  TEC wrapper's per-step ``wall_s`` in ``summary.json``.
* ``tec_full_s`` -- the TEC job's total ``wall_s`` (includes product
  resolution/staging and the optional steps such as the federation lookups and
  their timeouts).
* ``n_sectors``  -- number of TESS sector blocks the target was actually
  observed in (parsed from the in-house ``dvt_fluxes`` "sector blocks from DV
  XML" line; identical on the TEC side since both consume the same DV XML).

Outputs a CSV (``--out``) and prints a human summary with mean/median,
median speedup (``tec_core_s / inhouse_s``) and per-sector normalised totals.

Usage::

    ./.venv/bin/python tests/agent/sme50/sme50_time_comparison.py \
        --inhouse-log <driver log of the official in-house pass> \
        --inhouse-workdir runs/analysis/tec_chain_sme50_20261029/inhouse \
        --tec-summary runs/analysis/tec_chain_sme50_20261029/tec/summary.json \
        --tec-summary-extra runs/analysis/tec_chain_sme50_20261029/tec/summary_230013820_p2.json \
        --batch-csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
        --out runs/analysis/tec_chain_sme50_20261029/comparison/sme50_time_comparison.csv
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import re
import statistics
from typing import Dict, List, Optional, Tuple


# Required TEC chain steps that are needed to produce the modshift page and
# its statistics (the CHAIN tuple in code/tec_chain_wrapper.py marks these
# required=True).  Optional steps (federation/TOI lookups, TPF, sweet, twexo,
# dv_report, ...) are excluded from ``tec_core_s``.
TEC_REQUIRED_MODSHIFT_STEPS = (
    "gather", "dvts", "ses_mes", "flux_triage", "modshift1", "modshift2",
)

_JOB_LINE = re.compile(
    r"^\[(\d+)/(\d+)\]\s+(ok|FAIL|skip\S*)\s+TIC(\d+)\s+p(\d+)\s+\S+\s+"
    r"\S+\s+([0-9.]+)s\b", re.MULTILINE)

# Descriptive "#"-comment header written before the CSV header row
# (style matches inhouse_50_stats.csv; documents every column; paths
# relative to the codebase root).
CSV_HEADER_COMMENT = """# =====================================================================
# TESS-ExoClass SME-50 batch -- time comparison: in-house pipeline vs
# TEC pipeline, ONE RUN PER PIPELINE PER (TIC, planet) ROW
#
# Question answered: for the same target, how long does each pipeline
# take to produce the modshift page + its statistics?
#
# Identity / context columns:
#   tic                 : TIC ID, zero-padded to 16 digits
#   planet              : TCE planet number (1-based)
#   n_sectors           : number of TESS sector blocks the target was
#                         observed in (DV-XML sector blocks; identical on
#                         both pipelines -- same input file)
#   span_days           : time span (days) of the valid data
#   tec_status          : status of this row in the TEC chain run
#                         (ok / ok-vetted-out / error)
#
# In-house pipeline -- one run (the official 2026-11-02 pass, the same
# pass that produced the official inhouse_50_stats.csv):
#   inhouse_s           : wall time (seconds) of one in-house per-row job:
#                         conditioning (alt + med) + two trapezoid fits +
#                         two modshift pages/stats; warm local MAST cache,
#                         no network. The 6 rows that hit the driver
#                         timeout in that pass carry their same-pass
#                         completion re-run time (pending logs), not the
#                         timeout.
#   inhouse_s_per_sector: inhouse_s / n_sectors
#
# TEC pipeline -- one run (the 2026-10-29 chain run; per-step wall_s
# from the wrapper's summary.json):
#   tec_core_s          : sum of the REQUIRED chain steps needed for the
#                         modshift page + statistics (gather, dvts,
#                         ses_mes, flux_triage, modshift1, modshift2)
#   tec_full_s          : total job wall time (includes product
#                         resolution/staging plus the optional report /
#                         federation steps)
#   tec_ses_mes_s       : wall time of the ses_mes step (reference)
#   tec_core_s_per_sector: tec_core_s / n_sectors
#
# Derived:
#   speedup_core        : tec_core_s / inhouse_s
#
# Provenance (paths RELATIVE TO THE CODEBASE ROOT):
#   batch_csv           : data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv
#   inhouse_run         : runs/analysis/tec_chain_sme50_20261029/inhouse/workdir_midtifix_batch.log
#                         + workdir_midtifix_pending1.log +
#                         workdir_midtifix_pending5.log (official 2026-11-02
#                         driver pass; the pending logs carry the same-pass
#                         completion re-runs of the 6 timed-out rows)
#   inhouse_jobs        : runs/analysis/tec_chain_sme50_20261029/inhouse/<tic>_S14-86_2min/
#                         (per-job run logs: source of n_sectors / span_days)
#   tec_run             : runs/analysis/tec_chain_sme50_20261029/tec/summary.json
#                         (chain run of 2026-10-29; row 230013820 p2 from
#                         tec/summary_230013820_p2.json)
#   generated_by        : tests/agent/sme50/sme50_time_comparison.py (moved from
#                         tests/agent/, 2026-11-02)
#   regenerate          : ./.venv/bin/python tests/agent/sme50/sme50_time_comparison.py \\
#                             --inhouse-log <cat of the three inhouse_run logs> \\
#                             --inhouse-workdir runs/analysis/tec_chain_sme50_20261029/inhouse \\
#                             --tec-summary runs/analysis/tec_chain_sme50_20261029/tec/summary.json \\
#                             --tec-summary-extra runs/analysis/tec_chain_sme50_20261029/tec/summary_230013820_p2.json \\
#                             --batch-csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \\
#                             --out runs/analysis/tec_chain_sme50_20261029/comparison/sme50_time_comparison.csv
#   batch_50_stats      : tec_stats_50.csv / inhouse_50_stats.csv (this directory)
# =====================================================================
"""
_SECTOR_BLOCKS = re.compile(
    r"sector blocks from DV XML:\s*\[(?P<blocks>[^\]]*)\]")
_SPAN = re.compile(r"n=(\d+)\s+span=([0-9.]+)\s+d\s+valid=(\d+)")


def _tic16(tic: str) -> str:
    return tic.zfill(16)


def parse_inhouse_wall(log_path: str) -> Dict[Tuple[str, int], float]:
    """Return ``{(tic16, planet): wall_seconds}`` from the driver log."""
    out: Dict[Tuple[str, int], float] = {}
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        txt = fh.read()
    for m in _JOB_LINE.finditer(txt):
        tic = _tic16(m.group(4))
        planet = int(m.group(5))
        wall = float(m.group(6))
        key = (tic, planet)
        # keep the best (last) ok-ish record for a key if it repeats
        out[key] = wall
    return out


def parse_inhouse_sectors(workdir: str, tcic16: str, planet: int) -> Optional[Tuple[float, int]]:
    """Return ``(span_days, n_sector_blocks)`` for a TIC from its run log.

    The run log is per (TIC, planet) but the sector blocks / span are a
    property of the target, so any planet log for the TIC works.
    """
    folder = glob.glob(os.path.join(workdir, "%s_*_2min" % tcic16))
    if not folder:
        return None
    folder = folder[0]
    log = os.path.join(folder, "run_*_p%d.log" % planet)
    cands = sorted(glob.glob(os.path.join(folder, "run_*_p*.log")))
    if not cands:
        return None
    log = cands[0]
    with open(log, encoding="utf-8", errors="replace") as fh:
        txt = fh.read()
    span: Optional[float] = None
    nsec = 0
    m = _SECTOR_BLOCKS.search(txt)
    if m:
        nsec = m.group("blocks").count("cad")
    m = _SPAN.search(txt)
    if m:
        span = float(m.group(2))
    return (span or 0.0, nsec)


def parse_tec(summary_path: str) -> Dict[Tuple[str, int], Dict[str, float]]:
    """Return ``{(tic16, planet): {'core_s','full_s','ses_mes_s',...}}``."""
    import json
    with open(summary_path, encoding="utf-8") as fh:
        d = json.load(fh)
    out: Dict[Tuple[str, int], Dict[str, float]] = {}
    for job in d.get("jobs", []):
        tic = _tic16(str(job.get("tic", "")))
        planet = int(job.get("planet", 1))
        steps = {s.get("step"): s for s in job.get("steps", [])}
        core = sum(steps[s].get("wall_s", 0.0) for s in TEC_REQUIRED_MODSHIFT_STEPS
                   if s in steps)
        info = {
            "core_s": round(core, 2),
            "full_s": round(float(job.get("wall_s", 0.0)), 2),
            "ses_mes_s": round(steps.get("ses_mes", {}).get("wall_s", 0.0), 2),
            "modshift1_s": round(steps.get("modshift1", {}).get("wall_s", 0.0), 2),
            "modshift2_s": round(steps.get("modshift2", {}).get("wall_s", 0.0), 2),
            "dvts_s": round(steps.get("dvts", {}).get("wall_s", 0.0), 2),
            "status": job.get("status", ""),
        }
        out[(tic, planet)] = info
    return out


def load_batch_csv(csv_path: str) -> List[Tuple[str, int]]:
    """Return the authoritative ``[(tic16, planet), ...]`` batch rows."""
    rows: List[Tuple[str, int]] = []
    with open(csv_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("uid"):
                continue
            parts = line.split(",")
            uid = parts[0]
            m = re.match(r"^(\d+)-(\d+)-", uid)
            if not m:
                continue
            rows.append((_tic16(m.group(1)), int(m.group(2))))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inhouse-log", required=True)
    ap.add_argument("--inhouse-workdir", required=True)
    ap.add_argument("--tec-summary", required=True)
    ap.add_argument("--tec-summary-extra", default=None,
                    help="extra TEC summary (retry files), e.g. 230013820 p2")
    ap.add_argument("--batch-csv", required=True,
                    help="authoritative 50-row batch CSV (drives the join)")
    ap.add_argument("--out", required=True, help="output CSV path")
    args = ap.parse_args(argv)

    batch = load_batch_csv(args.batch_csv)
    ih_wall = parse_inhouse_wall(args.inhouse_log)
    tec = parse_tec(args.tec_summary)
    if args.tec_summary_extra:
        tec.update(parse_tec(args.tec_summary_extra))

    rows = []
    for (tic, planet) in sorted(set(batch)):
        ih = ih_wall.get((tic, planet), 0.0)
        t = tec.get((tic, planet), {})
        sec = parse_inhouse_sectors(args.inhouse_workdir, tic, planet)
        span, nsec = sec if sec else (0.0, 0)
        core = t.get("core_s", 0.0)
        speedup = (core / ih) if ih else 0.0
        rows.append({
            "tic": tic, "planet": planet,
            "inhouse_s": round(ih, 1),
            "tec_core_s": round(core, 1),
            "tec_full_s": t.get("full_s", 0.0),
            "tec_ses_mes_s": t.get("ses_mes_s", 0.0),
            "speedup_core": round(speedup, 1),
            "n_sectors": nsec,
            "span_days": round(span, 1),
            "inhouse_s_per_sector": round(ih / nsec, 2) if nsec else "",
            "tec_core_s_per_sector": round(core / nsec, 2) if nsec else "",
            "tec_status": t.get("status", ""),
        })

    cols = list(rows[0].keys())
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        fh.write(CSV_HEADER_COMMENT)
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    # ---- summary statistics ----
    ih_vals = [r["inhouse_s"] for r in rows if r["inhouse_s"] > 0]
    core_vals = [r["tec_core_s"] for r in rows if r["tec_core_s"] > 0]
    full_vals = [r["tec_full_s"] for r in rows if r["tec_full_s"] > 0]
    spu = [r["speedup_core"] for r in rows if r["speedup_core"] > 0]
    sector_pairs = [(r["inhouse_s"], r["tec_core_s"], r["n_sectors"])
                    for r in rows if r["n_sectors"] > 0]

    def med(xs: List[float]) -> float:
        return round(statistics.median(xs), 2) if xs else 0.0

    def mean(xs: List[float]) -> float:
        return round(statistics.fmean(xs), 2) if xs else 0.0

    ih_per_sec = [a / c for a, b, c in sector_pairs]
    core_per_sec = [b / c for a, b, c in sector_pairs]

    print("=" * 72)
    print("SME-50 time comparison  (in-house engine vs TEC chain)")
    print("  metric: time to produce the modshift page + results, per TCE")
    print("=" * 72)
    print(f"rows compared            : {len(rows)}")
    print(f"in-house  mean / median  : {mean(ih_vals)}s / {med(ih_vals)}s")
    print(f"TEC core  mean / median  : {mean(core_vals)}s / {med(core_vals)}s   "
          f"(required steps only = dvts+ses_mes+modshift1+modshift2+...)")
    print(f"TEC full  mean / median  : {mean(full_vals)}s / {med(full_vals)}s   "
          f"(job wall incl. product resolve + optional steps)")
    print(f"median speedup TEC/inhouse (core): {med(spu)}x")
    print(f"  -> in-house is ~{med(spu)}x FASTER per TCE (median)")
    print()
    print("--- per-sector normalised (n_sectors = sectors observed per target) ---")
    print(f"in-house  mean / median  : {mean(ih_per_sec)}s / {med(ih_per_sec)}s  per sector")
    print(f"TEC core  mean / median  : {mean(core_per_sec)}s / {med(core_per_sec)}s  per sector")
    print(f"  median sectors observed : "
          f"{med([c for a, b, c in sector_pairs])}")
    print()
    print("CSV written to:", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
