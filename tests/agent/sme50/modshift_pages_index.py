"""modshift_pages_index.py -- modshift page-PDF index for the SME-50 batch.

Maps every (tic, planet) row of the 50-row SME parity batch to the
modshift page PDFs BOTH pipelines produced for that row (the TEC spocvet
pages and the in-house pages, alt + med each), one CSV row per TCE.
Paths are written RELATIVE TO THE CODEBASE ROOT; an empty cell means
that pipeline produced no page for the row (the 3 rows TEC vetted out
have in-house pages only).

Usage::

    ./.venv/bin/python tests/agent/sme50/modshift_pages_index.py \
        --tec-dir runs/analysis/tec_chain_sme50_20261029/tec \
        --inhouse-dir runs/analysis/tec_chain_sme50_20261029/inhouse \
        --batch-csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
        --tec-stats runs/analysis/tec_chain_sme50_20261029/comparison/tec_stats_50.csv \
        --out runs/analysis/tec_chain_sme50_20261029/comparison/pages_index_50.csv
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import sys
from typing import Optional, Tuple

# This file lives in tests/agent/sme50/; the codebase (repo) root is three
# levels up.
_REPO = os.path.abspath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))

# "#"-comment header written before the CSV header row (documents the
# file, its generator, and every column).
CSV_HEADER_COMMENT = """# ======================================================================
# TESS-ExoClass SME-50 batch -- modshift page index (one row per TCE)
#
# What this is: for every (tic, planet) row of the 50-row SME parity
# batch, the modshift page PDFs BOTH pipelines produced for that row --
# the TEC spocvet pages and the in-house pages, alt + med each -- so a
# reviewer can open the four pages side by side.  Paths are RELATIVE TO
# THE CODEBASE ROOT; an empty cell means that pipeline produced no page
# for the row (the 3 rows TEC vetted out have in-house pages only).
# Note: for TIC 230013820 the published TEC row is candidate 02; its TEC
# page lives in the _p2 job dir (the _p1 dir is an earlier attempt).
#
# generated_by : tests/agent/sme50/modshift_pages_index.py (new 2026-11-02; the
#                earlier CSV was produced by an ad-hoc script)
# regenerate   : ./.venv/bin/python tests/agent/sme50/modshift_pages_index.py \\
#                    --tec-dir runs/analysis/tec_chain_sme50_20261029/tec \\
#                    --inhouse-dir runs/analysis/tec_chain_sme50_20261029/inhouse \\
#                    --batch-csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \\
#                    --tec-stats runs/analysis/tec_chain_sme50_20261029/comparison/tec_stats_50.csv \\
#                    --out runs/analysis/tec_chain_sme50_20261029/comparison/pages_index_50.csv
#
# Columns:
#   tic              : TIC ID, zero-padded to 16 digits
#   planet           : TCE planet number (1-based)
#   status_tec       : row status in the TEC stats table (ok / vetted-out)
#   tec_alt_page     : TEC ALT-page modshift PDF (spocvet), codebase-relative
#   tec_med_page     : TEC MED-page modshift PDF (spocvet), codebase-relative
#   inhouse_alt_page : in-house ALT-page modshift PDF, codebase-relative
#   inhouse_med_page : in-house MED-page modshift PDF, codebase-relative
# ======================================================================
"""


def _rel(path: Optional[str]) -> str:
    """Codebase-root-relative path (empty string for empty input)."""
    if not path:
        return ""
    return os.path.relpath(path, _REPO)


def _tec_pages(tec_dir: str, tic16: str, planet: int) -> Tuple[str, str]:
    """Find the TEC spocvet alt/med page PDFs for one (tic, planet).

    Prefers the exact job dir ``<tic16>_p<planet>_S*`` (relevant for
    230013820, where both a _p1 attempt and the published _p2 exist);
    falls back to any ``<tic16>_p*_*`` job dir that holds the page.
    """
    pp = str(planet).zfill(2)
    dirs = sorted(glob.glob(os.path.join(tec_dir, f"{tic16}_p{planet}_S*")))
    others = sorted(glob.glob(os.path.join(tec_dir, f"{tic16}_p*_S*")))
    for d in dirs + [x for x in others if x not in dirs]:
        if not os.path.isdir(d):
            continue
        alt = glob.glob(os.path.join(
            d, "spocvet", "**", f"tess_{tic16}_{pp}-modshift.pdf"),
            recursive=True)
        med = glob.glob(os.path.join(
            d, "spocvet", "**", f"tess_{tic16}_{pp}_med-modshift.pdf"),
            recursive=True)
        if alt or med:
            return (alt[0] if alt else "", med[0] if med else "")
    return "", ""


def _inhouse_pages(inhouse_dir: str, tic16: str, planet: int,
                   sector_run: str, mode: str) -> Tuple[str, str]:
    """Find the in-house alt/med page PDFs for one (tic, planet)."""
    pp = str(planet).zfill(2)
    label = "S%s_%s" % (sector_run, mode)
    d = os.path.join(inhouse_dir, f"{tic16}_{label}")
    if not os.path.isdir(d):
        return "", ""
    alt = os.path.join(d, f"modshift_{tic16}_{pp}_{label}_alt.pdf")
    med = os.path.join(d, f"modshift_{tic16}_{pp}_{label}_med.pdf")
    return ((alt if os.path.exists(alt) else ""),
            (med if os.path.exists(med) else ""))


def _tec_status(tec_stats: str, tic16: str, planet: int) -> str:
    """The ``status`` column of the TEC stats CSV for one row."""
    try:
        with open(tec_stats, encoding="utf-8") as fh:
            lines = [ln for ln in fh if not ln.lstrip().startswith("#")]
        for r in csv.DictReader(lines):
            if (r.get("tic", "").strip().zfill(16) == tic16
                    and int(r.get("planet", 0)) == planet):
                return (r.get("status") or "").strip()
    except (OSError, ValueError):
        pass
    return ""


def main(argv: Optional[list] = None) -> int:
    """CLI entry point (see module docstring)."""
    ap = argparse.ArgumentParser(
        description="Write the modshift page-PDF index CSV "
                    "(both pipelines, one row per TCE).")
    ap.add_argument("--tec-dir", required=True,
                    help="dir of the TEC chain job dirs (e.g. runs/.../tec)")
    ap.add_argument("--inhouse-dir", required=True,
                    help="dir of the in-house job dirs (e.g. runs/.../inhouse)")
    ap.add_argument("--batch-csv", required=True,
                    help="TCE list CSV (uid,target_id,sector_run,mode)")
    ap.add_argument("--tec-stats", required=True,
                    help="TEC stats CSV (source of the status_tec column)")
    ap.add_argument("--out", required=True, help="output CSV path")
    args = ap.parse_args(argv)

    batch = []
    with open(args.batch_csv, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            uid = (r.get("uid") or "").strip()
            parts = uid.split("-")
            planet = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() \
                else 1
            batch.append((
                f"{int(r['target_id']):016d}",
                planet,
                (r.get("sector_run") or "14-86").strip(),
                (r.get("mode") or "2min").strip(),
            ))

    rows = []
    n_missing = 0
    for (tic16, planet, sector_run, mode) in batch:
        ta, tm = _tec_pages(args.tec_dir, tic16, planet)
        ia, im = _inhouse_pages(
            args.inhouse_dir, tic16, planet, sector_run, mode)
        n_missing += sum(not x for x in (ta, tm, ia, im))
        rows.append({
            "tic": tic16, "planet": planet,
            "status_tec": _tec_status(args.tec_stats, tic16, planet),
            "tec_alt_page": _rel(ta), "tec_med_page": _rel(tm),
            "inhouse_alt_page": _rel(ia), "inhouse_med_page": _rel(im),
        })

    cols = list(rows[0].keys())
    with open(args.out, "w", newline="") as fh:
        fh.write(CSV_HEADER_COMMENT)
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print("wrote %d rows (%d missing page cells) -> %s"
          % (len(rows), n_missing, args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
