#!/usr/bin/env python
"""Per-row root-cause attribution for the SME-50 residual divergences.

For every batch row that shows at least one stat out of tolerance, this
determines *why*, by analysing the target's folded dip structure (from the TEC
produced trapezoid / the in-house fitted anchor) and classifying the row into
one of the root-cause families established during the campaign:

* ``edge-class (C++ mirror/gate defect; documented, NOT ported)`` -- the folded
  dipping feature does NOT straddle phase 0 relative to the DV anchor, so the
  C++ tool's L219-222 one-sided mirror window and the gate-scan interaction
  (the reported defect) change its effective ``duration``/event anchoring.
  The in-house engine uses the well-posed duration and therefore computes
  DMM/TAT/OE on a different (correct) geometry.
* ``well-posed (genuine in-house gap -> investigate/fix)`` -- the folded
  feature IS centred near phase 0 yet the stat still differs; this is a true
  port gap, not the defect class.
* ``tec-degenerate`` -- the TEC value is exactly 0.0 (C++ zero-guard left the
  field initialised) while in-house is finite.
* ``clean-but-marginal`` -- within a hair of tolerance / single-stat noise.

This is diagnostic: it reads the TEC trpzdfit files, the in-house run logs
(anchor epoch + period) and the already-produced stats comparison, and writes a
per-row classification table (CSV + printed) that the SME report can embed.

Usage::

    ./.venv/bin/python tests/agent/sme50/sme50_residual_rootcause.py \
        --tec-workdir runs/analysis/tec_chain_sme50_20261029/tec \
        --inhouse-workdir runs/analysis/tec_chain_sme50_20261029/inhouse \
        --comparison runs/analysis/tec_chain_sme50_20261029/comparison/sme50_full_comparison.txt \
        --batch-csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
        --out runs/analysis/tec_chain_sme50_20261029/comparison/sme50_residual_rootcause.csv
"""
from __future__ import annotations

import argparse
import csv
import glob
import math
import os
import re
from typing import Dict, List, Optional, Tuple

import numpy as np

_JOB = re.compile(r"^\[(\d+)/(\d+)\]\s+ok\s+TIC(\d+)\s+p(\d+)", re.MULTILINE)
_PERIOD = re.compile(r"period\s*=\s*([0-9.eE+-]+)")
_EPOCH = re.compile(r"epoch\s*=\s*([0-9.eE+-]+)")
_DMM = re.compile(r"\b(dmm)\b", re.IGNORECASE)


def _tic16(tic: str) -> str:
    return tic.zfill(16)


def load_differing(comparison_path: str) -> Dict[Tuple[str, int], List[Tuple[str, float]]]:
    """Parse the comparison txt -> {(tic16, planet): [(stat, rel_pct), ...]}."""
    rows: Dict[Tuple[str, int], List[Tuple[str, float]]] = {}
    cur: Optional[Tuple[str, int]] = None
    for line in open(comparison_path, encoding="utf-8", errors="replace"):
        m = re.match(r"^(\d+)\s+p(\d+)\s*$", line)
        if m:
            cur = (_tic16(m.group(1)), int(m.group(2)))
            rows.setdefault(cur, [])
            continue
        m = re.match(
            r"^\s+(\S+)\s+DIFF\s+ih=(-?[0-9.eE+-]+)\s+tec=(-?[0-9.eE+-]+)\s+"
            r"\(d=(-?[0-9.eE+-]+),\s+(-?[0-9.]+)%\)", line)
        if m and cur:
            stat = m.group(1)
            ih, tec = float(m.group(2)), float(m.group(3))
            pct = abs(float(m.group(5)))
            rows[cur].append((stat, pct, ih, tec))
    return {k: v for k, v in rows.items() if v}


def tec_anchor(inhouse_workdir: str, tic16: str, planet: int) -> Tuple[float, float]:
    """Return (period, epoch) from the in-house run log for a (TIC, planet)."""
    folder = glob.glob(os.path.join(inhouse_workdir, "%s_*_2min" % tic16))
    if not folder:
        return (float("nan"), float("nan"))
    folder = folder[0]
    log = os.path.join(folder, "run_*_p%d.log" % planet)
    cands = sorted(glob.glob(os.path.join(folder, "run_*_p%d.log" % planet))) or \
        sorted(glob.glob(os.path.join(folder, "run_*_p*.log")))
    if not cands:
        return (float("nan"), float("nan"))
    txt = open(cands[0], encoding="utf-8", errors="replace").read()
    p = _PERIOD.search(txt)
    e = _EPOCH.search(txt)
    period = float(p.group(1)) if p else float("nan")
    epoch = float(e.group(1)) if e else float("nan")
    return period, epoch


def tec_file(tec_workdir: str, tic16: str, planet: int, branch: int) -> Optional[str]:
    """Locate the TEC-produced trapezoid table ``tess_trpzdfit_<tic>_<pp>_1|2.txt``
    under the jobdir (branch 1 = med, 2 = alt)."""
    pat = os.path.join(tec_workdir, "%s_p%d_*" % (tic16, planet),
                       "**",
                       "tess_trpzdfit_%s_%02d_%d.txt" % (tic16, planet, branch))
    cands = glob.glob(pat, recursive=True)
    return cands[0] if cands else None


def analyze_dips(path: str, period: float, epoch: float) -> Dict[str, float]:
    """Fold the produced trapezoid's dipping feature to the anchor frame and
    report the edge-class signature.

    Returns dict with:
      n_dips       : number of distinct dip clusters (in time)
      min_off_d    : min |offset| (days) of any deviating point from phase 0
      straddles    : True if deviating points lie on both sides of phase 0
                     within +/- 0.25*period (well-posed) else False
      dip_spacing  : median spacing (days) between consecutive dip centres
    """
    a = np.loadtxt(path)
    t, model = a[:, 0].astype(float), a[:, 2].astype(float)
    un, inv = np.unique(model, return_inverse=True)
    base = float(un[np.argmax(np.bincount(inv))])
    dev = np.where(model != base)[0]

    # step the epoch back into the data span (C++ main L161-162)
    ep = epoch
    if np.isfinite(ep) and np.isfinite(t[0]):
        while ep > t[0]:
            ep -= period

    ph = (t[dev] - ep) / period
    ph = (ph - np.floor(ph))            # [0,1)
    phd = np.where(ph > 0.75, ph - 1.0, ph) * period   # days, [-P/4, 3P/4)

    # distinct dip clusters in TIME
    ts = np.sort(t[dev])
    gaps = np.diff(ts)
    # a new cluster when the gap is larger than ~3x the median in-dip cadence
    cad = float(np.median(np.diff(t))) if t.size > 1 else 1e-3
    breaks = np.where(gaps > max(10 * cad, 0.5 * 24 * 0.02))[0] + 1
    n_dips = int(breaks.size + 1)
    # dip cluster centres
    clusters = np.split(ts, breaks)
    centres = np.array([float(np.mean(c)) for c in clusters if c.size])
    spacing = float(np.median(np.diff(centres))) if centres.size > 1 else float("nan")

    # off-anchor signature: distance (days) from phase 0 to the NEAREST
    # deviating point.  A well-posed target has its dipping feature centred
    # on phase 0 -> min_off ~= 0 (a few minutes at ~10-min cadence).  An
    # off-anchor target (EB-like / multi-dip) has its nearest dip some
    # fraction of the period away -> min_off >> 0.
    min_off = float(np.min(np.abs(phd))) if phd.size else float("nan")
    # dips-per-period: one dip per period is a normal single transit; > ~1.5
    # distinct dip phases per period is a multi-dip (EB-like) structure.
    dpp = float("nan")
    if np.isfinite(spacing) and spacing > 0 and np.isfinite(period) and period > 0:
        dpp = period / spacing

    return {"n_dips": n_dips, "min_off_d": min_off,
            "dip_spacing_d": spacing, "dips_per_period": dpp,
            "n_dev": int(dev.size)}


OFF_ANCHOR_D = 0.05       # nearest dip > ~75 min from phase 0 => off-anchor

# "#"-comment header written before the CSV header row (documents the
# file, its generator, and every column).
CSV_HEADER_COMMENT = """# ======================================================================
# TESS-ExoClass SME-50 batch -- per-row root-cause attribution of the
# residual stat divergences (rows with >= 1 statistic out of tolerance
# in the official sme50_full_comparison.txt)
#
# What this is: for each divergent row, the folded dip structure of the
# target (TEC-produced trapezoid folded about the in-house anchor) is
# analysed and the row classified into a root-cause family: the documented
# TEC edge class (mirror/gate territory -- reported, NOT ported), genuine
# in-house gaps on well-posed targets, or TEC zero-guard degeneracies.
#
# generated_by : tests/agent/sme50/sme50_residual_rootcause.py (moved from
#                tests/agent/sme50/sme50_residual_rootcause.py, 2026-11-02)
# regenerate   : ./.venv/bin/python tests/agent/sme50/sme50_residual_rootcause.py \\
#                    --tec-workdir runs/analysis/tec_chain_sme50_20261029/tec \\
#                    --inhouse-workdir runs/analysis/tec_chain_sme50_20261029/inhouse \\
#                    --comparison runs/analysis/tec_chain_sme50_20261029/comparison/sme50_full_comparison.txt \\
#                    --batch-csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \\
#                    --out runs/analysis/tec_chain_sme50_20261029/comparison/sme50_residual_rootcause.csv
#
# Columns:
#   tic             : TIC ID, zero-padded to 16 digits
#   planet          : TCE planet number (1-based)
#   n_diff          : number of statistics out of tolerance for the row
#   worst_stat      : the statistic with the largest relative difference
#   worst_pct       : that largest relative difference (percent)
#   stats           : comma-joined list of the differing statistics
#   min_off_d       : minimum offset (days) of any dipping point from
#                     phase 0 in the folded TEC trapezoid (~0 = centred on
#                     phase 0, the well-posed case)
#   dips_per_period : transit period / median dip spacing (> ~1.5 signals a
#                     multi-dip / EB-like structure)
#   dip_spacing_d   : median spacing (days) between consecutive dip centres
#   category        : root-cause family (edge-class = documented TEC
#                     defect territory, not ported; well-posed = genuine
#                     in-house gap to investigate; TEC-degenerate = TEC
#                     zero-guard left the field at 0)
#   note            : human-readable explanation of the classification
# ======================================================================
"""


def classify(row_diffs: List[Tuple[str, float, float, float]],
             dip_sig: Dict[str, float]) -> Tuple[str, str]:
    """Return (category, note) from the dip-structure signature."""
    stats = [s for (s, _p, _ih, _te) in row_diffs]
    dmm_diff = any(s.endswith("dmm") for s in stats)
    tat_diff = any(s.endswith("tat") for s in stats)
    oe_diff = any(s.endswith("odd_evn") for s in stats)
    tec_zero = [s for (s, _p, ihv, tev) in row_diffs if tev == 0.0 and ihv != 0.0]

    min_off = dip_sig.get("min_off_d", float("nan"))
    dpp = dip_sig.get("dips_per_period", float("nan"))
    off_anchor = (not math.isnan(min_off)) and (min_off > OFF_ANCHOR_D)
    multi_dip = (not math.isnan(dpp)) and (dpp >= 1.5)

    if off_anchor or multi_dip:
        cats = []
        if off_anchor:
            cats.append("off-anchor dip (nearest dip %.2f d from phase 0; "
                        "C++ L219-222 mirror / gate-scan edge)" % min_off)
        if multi_dip:
            cats.append("multi-dip (%.1f dips/period)" % dpp)
        if dmm_diff or tat_diff or oe_diff:
            cats.append("DMM/TAT/OE per-event geometry")
        if tec_zero:
            cats.append("TEC value = 0 (zero-guard) on " + ",".join(tec_zero))
        return ("edge-class (documented, not ported)", "; ".join(cats))

    # well-posed: dip at phase 0, single dip per period
    if tec_zero:
        return ("TEC-degenerate (zero-guard; report, not port)",
                "phase-centred target; TEC = 0 on " + ",".join(tec_zero) +
                " while in-house finite")
    if dmm_diff or tat_diff or oe_diff:
        return ("well-posed single-dip -> genuine in-house gap (investigate)",
                "phase-centred, single dip/period, yet differs on " +
                ",".join(s for s in stats
                         if s.endswith(("dmm", "tat", "odd_evn"))))
    return ("well-posed multi-stat (feature-pairing / fit residue)",
            "phase-centred single-dip; residual in pri/sec/ter/pos family")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tec-workdir", required=True)
    ap.add_argument("--inhouse-workdir", required=True)
    ap.add_argument("--comparison", required=True)
    ap.add_argument("--batch-csv", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    batch = []
    with open(args.batch_csv, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("uid"):
                continue
            m = re.match(r"^(\d+)-(\d+)-", line.split(",")[0])
            if m:
                batch.append((_tic16(m.group(1)), int(m.group(2))))

    differing = load_differing(args.comparison)
    rows = []
    for (tic16, planet) in batch:
        diffs = differing.get((tic16, planet), [])
        if not diffs:
            continue
        period, epoch = tec_anchor(args.inhouse_workdir, tic16, planet)
        # analyse the alt (branch 2) produced trapezoid
        f = tec_file(args.tec_workdir, tic16, planet, 2) or \
            tec_file(args.tec_workdir, tic16, planet, 1)
        dip_sig = {"n_dips": float("nan"), "min_off_d": float("nan"),
                   "dip_spacing_d": float("nan"),
                   "dips_per_period": float("nan"), "n_dev": 0}
        if f and np.isfinite(period):
            dip_sig = analyze_dips(f, period, epoch)
        cat, note = classify(diffs, dip_sig)
        statlist = ",".join(s for (s, _p, _ih, _te) in diffs)
        worst = max(diffs, key=lambda x: x[1])

        def _r(x, nd=2):
            return ("nan" if (isinstance(x, float) and math.isnan(x))
                    else round(x, nd))
        rows.append({
            "tic": tic16, "planet": planet,
            "n_diff": len(diffs), "worst_stat": worst[0],
            "worst_pct": round(worst[1], 1),
            "stats": statlist,
            "min_off_d": _r(dip_sig["min_off_d"], 3),
            "dips_per_period": _r(dip_sig["dips_per_period"]),
            "dip_spacing_d": _r(dip_sig["dip_spacing_d"]),
            "category": cat, "note": note,
        })

    cols = list(rows[0].keys())
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        fh.write(CSV_HEADER_COMMENT)
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    print("residual rows: %d" % len(rows))
    from collections import Counter
    c = Counter(r["category"] for r in rows)
    print("--- category counts ---")
    for k, v in c.most_common():
        print("  %-45s %d" % (k, v))
    print("\n--- per-row ---")
    for r in rows:
        print("%s p%d  n=%d worst=%s(%.0f%%)  min_off=%sd dips/period=%s  :: %s"
              % (r["tic"], r["planet"], r["n_diff"], r["worst_stat"], r["worst_pct"],
                 r["min_off_d"], r["dips_per_period"], r["category"]))
    print("\nCSV ->", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
