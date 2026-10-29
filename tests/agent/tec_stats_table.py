#!/usr/bin/env python3
"""Collect TEC-chain modshift statistics into the in-house table layout.

The TEC chain (``code/tec_chain_wrapper.py`` jobs) writes, per job, the
production modshift statistic tables in ``artifacts/``:

* ``spoc_modshift_med_<tecfile>.txt``  -- iteration 1, DV-median flux (MED page)
* ``spoc_modshift_<tecfile>.txt``      -- iteration 2, alt-detrended flux (ALT page)

Each row is ``tic pn <17 stats floats> <6 int flags> <2 float extras>``
(column layout from ``code/modshift_test.py``: ``['i4','i4'] + 17*f8 + 6*i4
+ 2*f8``).  The FIRST 15 stat floats are, in order (verified on the 64214215
anchor against ``inhouse/docs/stat_tests.md``):

    Pri, Sec, Ter, Pos, FA1, FA2, FRed,
    Pri-Ter, Pri-Pos, Sec-Ter, Sec-Pos, Odd-Evn, DMM, Shape, TAT

which is exactly the in-house ``modshift_stats.csv`` 15-stat block (names
``pri, sec, ter, pos, fa1, fa2, fred, pri_ter, pri_pos, sec_ter, sec_pos,
odd_evn, dmm, shape, tat``), so both tables line up column-for-column.

This script builds a ``tec_stats.csv`` with the SAME identity columns and
``alt_*``/``med_*`` stat blocks as the in-house ``modshift_stats.csv`` (minus
the in-house-only ``dvt_fits``/``dv_xml``/``failures`` columns), ready to be
joined on (tic, planet) for head-to-head comparison.  Jobs where the chain
legitimately vetoed the TCE (flux triage FAIL -> no modshift row) are listed
with a ``status`` of ``vetted-out`` and empty stat blocks.

Run (after a ``tec_chain_wrapper.py`` batch):
    .venv/bin/python tests/agent/tec_stats_table.py \
        --tec-workdir runs/tec_chain_sme_50_<date> \
        --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
        --out /path/to/tec_stats.csv

Optionally compare against the in-house table:
        --inhouse stats_csv_from_sme_batch
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from typing import Dict, List, Optional, Sequence

# The 15 statistics, in the shared table order (TEC float order == in-house).
STATS: List[str] = [
    "pri", "sec", "ter", "pos", "fa1", "fa2", "fred",
    "pri_ter", "pri_pos", "sec_ter", "sec_pos",
    "odd_evn", "dmm", "shape", "tat",
]

TEC_ROW_RE = re.compile(r"^\s*(\d{6,16})\s+(\d+)\s+(-?\S+)\s+")


def _find_alt_and_med(jobdir: str) -> Dict[str, Optional[str]]:
    """Locate the alt/med modshift stat-table files inside one TEC job dir.

    Search order: the job dir itself, its ``artifacts/`` subdir, and the
    ``spocvet/`` tree (the C++ chain's working area).
    """
    alt: Optional[str] = None
    med: Optional[str] = None
    roots = [jobdir]
    for sub in ("artifacts", "spocvet"):
        p = os.path.join(jobdir, sub)
        if os.path.isdir(p):
            roots.append(p)
    for base in roots:
        for root, _dirs, files in os.walk(base):
            for f in sorted(files):
                if not (f.startswith("spoc_modshift") and f.endswith(".txt")):
                    continue
                p = os.path.join(root, f)
                if f.startswith("spoc_modshift_med_"):
                    med = med or p
                elif f.startswith("spoc_modshift_"):
                    alt = alt or p
        if alt and med:
            break
    return {"alt": alt, "med": med}


def _extract_stat_row(path: Optional[str], tic: int, planet: int) -> Optional[List[str]]:
    """Return the 15 stat tokens for (tic, planet) from one stat-table file."""
    if not path or not os.path.isfile(path):
        return None
    try:
        text = open(path, "r", errors="replace").read()
    except OSError:
        return None
    target = str(int(tic)).zfill(16)
    for line in text.splitlines():
        m = TEC_ROW_RE.match(line)
        if not m:
            continue
        row_tic = m.group(1).zfill(16)
        row_pn = int(m.group(2))
        if row_tic == target and row_pn == planet:
            toks = line.split()
            # toks[0]=tic, toks[1]=pn, toks[2:17]=the 15 stats
            if len(toks) >= 17:
                return toks[2:17]
            return None
    return None


def _collect_row(tec_workdir: str, tic: int, planet: int,
                 sector_run: str) -> Dict[str, object]:
    """Build one output row for a (tic, planet) from a TEC run workdir."""
    tic16 = str(int(tic)).zfill(16)
    # Job dirs are named like <tic16>[_pn_<runlabel>]_<runlabel>_<mode>...
    jobdir: Optional[str] = None
    for d in sorted(os.listdir(tec_workdir)):
        p = os.path.join(tec_workdir, d)
        if not os.path.isdir(p) or not d.startswith(tic16):
            continue
        # require the planet token when present (multi-planet batches)
        if re.match(rf"^{tic16}_p(\d+)_", d):
            if int(d.split("_p")[1].split("_")[0]) != planet:
                continue
        jobdir = p
        break
    row: Dict[str, object] = {
        "tic": tic16, "planet": planet, "sector_run": sector_run, "status": "",
    }
    if jobdir is None:
        row["status"] = "no-tec-job-dir"
        for blk in ("alt", "med"):
            for s in STATS:
                row[f"{blk}_{s}"] = ""
        return row

    fm = _find_alt_and_med(jobdir)
    vet = ""
    for f in os.listdir(jobdir):
        if f.startswith("spoc_fluxtriage_") and f.endswith(".txt"):
            try:
                vet = " | ".join(open(os.path.join(jobdir, f)).read().split())
            except OSError:
                vet = ""
            break

    status = "ok"
    for blk in ("alt", "med"):
        stats = _extract_stat_row(fm[blk], tic, planet)
        if stats:
            for name, val in zip(STATS, stats):
                row[f"{blk}_{name}"] = val
        else:
            if status == "ok":
                status = "vetted-out" if vet else "missing-stats"
            for name in STATS:
                row[f"{blk}_{name}"] = ""
    row["status"] = status
    if vet:
        row["flux_triage"] = vet
    return row


def build_tec_table(tec_workdir: str, rows: Sequence[Dict[str, str]],
                    out_path: str) -> List[Dict[str, object]]:
    """Collect TEC stats for every CSV row; write out_path; return rows."""
    out: List[Dict[str, object]] = []
    for r in rows:
        try:
            tic = int(r["target_id"])
        except (KeyError, ValueError, TypeError):
            continue
        try:
            planet = int(r["uid"].split("-")[1])
        except (IndexError, ValueError):
            planet = 1
        out.append(_collect_row(tec_workdir, tic, planet, r.get("sector_run", "")))
    cols = ["tic", "planet", "sector_run", "status"]
    for blk in ("alt", "med"):
        cols += [f"{blk}_{s}" for s in STATS]
    cols += ["flux_triage"]
    with open(out_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in out:
            w.writerow(row)
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tec-workdir", required=True,
                    help="tec_chain_wrapper --workdir output directory")
    ap.add_argument("--csv", required=True,
                    help="TCE list CSV (uid,target_id,sector_run,mode)")
    ap.add_argument("--out", required=True, help="output tec_stats.csv path")
    args = ap.parse_args(argv)

    rows = list(csv.DictReader(open(args.csv)))
    out = build_tec_table(args.tec_workdir, rows, args.out)
    n_ok = sum(1 for r in out if r["status"] == "ok")
    print("wrote %s" % args.out)
    print("  rows=%d  ok=%d  %s" % (len(out), n_ok,
          " / ".join("%d=%s" % (sum(1 for x in out if x["status"] == s), s)
                     for s in sorted({str(r["status"]) for r in out} - {"ok"}))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
