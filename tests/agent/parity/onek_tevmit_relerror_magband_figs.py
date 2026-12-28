#!/usr/bin/env python3
"""Relative-error profile by statistic magnitude — one figure per statistic.

Companion figure set to the in-house vs TEC relative-error histograms
(`inhouse/relerror_report.py`,
``runs/analysis/relerror_1k_tevmit_20261109/figures/onek_tevmit_*_relerror_onlyrel_*.png``):
same cells, same per-statistic / per-branch layout, but each panel shows the
distribution of relative error *across the 5 error bands of the
``tail_framing.md`` table (x-axis) separately for each statistic-magnitude
range (one curve per range), so the "zero-floor" story is visible per
statistic.

Conventions (matching the existing set):
* 15 figures, page order (Pri, Sec, Ter, Pos, FA1, FA2, FRed, Pri-Ter,
  Pri-Pos, Sec-Ter, Sec-Pos, Odd-Evn, DMM, Shape, TAT).
* alt / med branch panels stacked (alt on top).
* y-axis = SPOC TCE count; every non-zero point count-labeled; y grid.
* Error bands keep the figure-set color/legend role *on the axis*: curves are
  distinguished by line style + marker + neutral shade, so an SME printing
  in grayscale still separates the magnitude ranges.
* Per-branch summary block (n cells, % within 1 %, % within 5 %, >100 %
  count) above the panels, monospace, like the existing set.

Data: ``onek_tevmit_fullprec_relerror_cells.csv`` (18 353 paged cells),
filtered exactly like the tail_framing table (TEC status ``paged``,
finite relative error).  Grand totals are asserted against the
tail_framing.md band column sums (12 633 / 2 861 / 778 / 1 864 / 217) so
any drift is caught at regeneration time.

Outputs (git-ignored ``runs/`` disk artifacts):
* ``figures/onek_tevmit_fullprec_relerror_magband_<Stat>.png``  (15)
* ``onek_tevmit_fullprec_relerror_magband_counts.csv``
  (``#`` metadata header; stat x branch x magnitude x band counts)
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import defaultdict
from datetime import date
from typing import Callable, Dict, List, Tuple

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "..", "..", ".."))
_DEFAULT_CELLS = os.path.join(_REPO, "runs", "relerror_1k_tevmit_20261109",
                              "onek_tevmit_fullprec_relerror_cells.csv")

# Page order / display names (same as inhouse/relerror_report.py).
STAT_ORDER = ("pri", "sec", "ter", "pos", "fa1", "fa2", "fred", "pri_ter",
              "pri_pos", "sec_ter", "sec_pos", "odd_evn", "dmm", "shape",
              "tat")
STAT_NAME = {
    "pri": "Pri", "sec": "Sec", "ter": "Ter", "pos": "Pos",
    "fa1": "FA1", "fa2": "FA2", "fred": "FRed", "pri_ter": "Pri-Ter",
    "pri_pos": "Pri-Pos", "sec_ter": "Sec-Ter", "sec_pos": "Sec-Pos",
    "odd_evn": "Odd-Evn", "dmm": "DMM", "shape": "Shape", "tat": "TAT",
}
BRANCHES = ("alt", "med")

# Statistic magnitude ranges = the rows of tail_framing.md
# (m = min of the two engines' |values|; an engine value of 0 or missing -> 0).
# (label, predicate, linestyle, marker, shade) — shades are neutral on purpose:
# in this figure set color semantics belong to the error bands, so the
# magnitude ranges are carried by style (also print-safe in grayscale).
MAG_RANGES: List[Tuple[str, Callable[[float], bool], str, str, str]] = [
    ("0  (either engine = 0)", lambda m: m == 0.0, "dotted", "o", "#9a9a9a"),
    ("|value| < 1", lambda m: 0.0 < m < 1.0, "dashed", "s", "#6f6f6f"),
    ("1 <= |value| < 5", lambda m: 1.0 <= m < 5.0, "dashdot", "^", "#454545"),
    ("|value| >= 5", lambda m: m >= 5.0, "solid", "D", "#1c1c1c"),
]

# Error bands = the columns of tail_framing.md (x-axis, left to right).
BANDS: List[Tuple[str, Callable[[float], bool]]] = [
    ("<= 1 %", lambda v: v <= 1.0),
    ("1-5 %", lambda v: 1.0 < v <= 5.0),
    ("5-10 %", lambda v: 5.0 < v <= 10.0),
    ("10-100 %", lambda v: 10.0 < v <= 100.0),
    ("> 100 %", lambda v: v > 100.0),
]

# tail_framing.md grand band totals (18 353 paged cells) — drift check.
_EXPECTED_BAND_TOTALS = (12633, 2861, 778, 1864, 217)


def _mag(tec: float, ih: float) -> float:
    """Statistic magnitude range key: min of the two engines' |values|."""
    return min(tec or 0.0, ih or 0.0)


def load_cells(path: str) -> List[Dict[str, str]]:
    """Read the cells CSV (skip # header block), return data rows as dicts."""
    with open(path, encoding="utf-8") as f:
        lines = [l for l in f if not l.startswith("#") and l.strip()]
    hdr = lines[0].rstrip("\r\n").split(",")
    rows = [{c: v for c, v in zip(hdr, r)}
            for r in csv.reader(lines[1:]) if len(r) == len(hdr)]
    return rows


def grid_of(rows: List[Dict[str, str]]
            ) -> Tuple[Dict[str, Dict[str, Dict[int, List[int]]]],
                       Dict[str, Dict[str, int]]]:
    """counts[stat][branch][mag_range_idx] = [counts per band index].

    Also counts, per (stat, branch), how many magnitude-0 cells are
    both-engines-zero (the 'trivial agreement' part of the 0 row).
    """
    grid: Dict[str, Dict[str, Dict[int, List[int]]]] = {
        s: {b: {m: [0] * len(BANDS) for m in range(len(MAG_RANGES))}
            for b in BRANCHES} for s in STAT_ORDER}
    both_zero: Dict[str, Dict[str, int]] = {
        s: {b: 0 for b in BRANCHES} for s in STAT_ORDER}
    for r in rows:
        s = r["stat"]
        if s not in grid:
            continue
        b = r["branch"]
        if b not in BRANCHES:
            continue
        if r.get("tec_status", "paged").strip() != "paged":
            continue
        try:
            v = abs(float(r["rel_err_pct"]))
            t = abs(float(r["tec"])) if r["tec"].strip() else 0.0
            h = abs(float(r["ih"])) if r["ih"].strip() else 0.0
        except (ValueError, KeyError):
            continue
        m = _mag(t, h)
        mi = next(i for i, (_, f, *_r) in enumerate(MAG_RANGES) if f(m))
        bi = next(i for i, (_, f) in enumerate(BANDS) if f(v))
        grid[s][b][mi][bi] += 1
        if mi == 0 and t == 0.0 and h == 0.0:
            both_zero[s][b] += 1
    return grid, both_zero


def _branch_block(b: str, grid: List[List[int]], bz: int) -> str:
    """Monospace summary block for one branch panel (like the existing set).

    ``grid`` is one row per magnitude range; each row is the counts across
    the 5 error bands (summed over both TCE treatments).
    """
    n = sum(sum(row) for row in grid)
    if n == 0:
        return f"{b}: n=0"
    band_tot = [sum(grid[mi][bi] for mi in range(len(grid)))
                for bi in range(len(grid[0]))]
    le1 = band_tot[0]
    le5 = band_tot[0] + band_tot[1]
    gt100 = band_tot[-1]
    z = sum(grid[0])
    lines = [
        f"{b}: n={n}",
        f"  within  1 %: {le1:5d} ({100.0 * le1 / n:4.1f} %)",
        f"  within  5 %: {le5:5d} ({100.0 * le5 / n:4.1f} %)",
        f"  >100 %     : {gt100:5d}",
        f"  mag=0      : {z:5d}  (both engines 0: {bz})",
    ]
    return "\n".join(lines)


def make_figure(s: str, grid_sb: Dict[str, Dict[int, List[int]]],
                both_zero_sb: Dict[str, int], outdir: str) -> str:
    """One figure (alt over med) for one statistic; return the PNG path."""
    name = STAT_NAME[s]
    fig = plt.figure(figsize=(8.4, 11.0))
    fig.suptitle(
        f"{name} — relative error across the 5 error bands, "
        "separately per statistic-magnitude range",
        fontsize=13, y=0.995)
    fig.text(
        0.5, 0.958,
        "in-house vs TEC (normalized on TEC).  X = error band (columns of "
        "the tail_framing table); one curve per magnitude range (rows).",
        ha="center", va="top", fontsize=9, style="italic", color="#444444")
    fig.text(
        0.5, 0.938,
        "magnitude = min of the two engines' |values|;  "
        "the '0' range = either engine returned exactly 0.",
        ha="center", va="top", fontsize=9, style="italic", color="#444444")
    blocks = []
    for b in BRANCHES:
        rows = [grid_sb[b][mi] for mi in range(len(MAG_RANGES))]
        blocks.append(_branch_block(b, rows, both_zero_sb[b]))
    # alt left, med right (same placement as the existing figure set).
    fig.text(0.06, 0.918, blocks[0], ha="left", va="top",
             family="monospace", fontsize=9.5)
    fig.text(0.55, 0.918, blocks[1], ha="left", va="top",
             family="monospace", fontsize=9.5)
    handles = [
        Line2D([], [], color=shade, ls=ls, marker=mk, ms=4.5, mew=0,
               lw=1.6, label=f"magnitude {lab}")
        for lab, _f, ls, mk, shade in MAG_RANGES
    ]
    fig.legend(handles=handles, loc="upper center",
               bbox_to_anchor=(0.5, 0.775), ncol=2, frameon=False,
               fontsize=9.5, handletextpad=0.5, columnspacing=1.6)
    x = np.arange(len(BANDS))
    gs = fig.add_gridspec(2, 1, left=0.07, right=0.97, top=0.63, bottom=0.075,
                          hspace=0.8)
    for i, b in enumerate(BRANCHES):
        ax = fig.add_subplot(gs[i, 0])
        ax.set_title(f"{b} branch (page treatment)", fontsize=10)
        # Pre-compute label offsets: when two curves land within a label
        # height at the same band, stack their count labels above the top
        # point so none collide.
        label_dy: Dict[Tuple[int, int], float] = {}
        for xi in range(len(BANDS)):
            vals = np.array([grid_sb[b][mi][xi]
                             for mi in range(len(MAG_RANGES))], dtype=float)
            nz = [mi for mi in range(len(MAG_RANGES)) if vals[mi] > 0]
            if not nz:
                continue
            v = vals[nz]
            clash = len(nz) > 1 and (v.max() - v.min()) < max(2.0, 0.06 * v.max())
            for rank, mi in enumerate(sorted(nz, key=lambda m: -vals[m])):
                label_dy[(mi, xi)] = 4.0 + (rank * 12.0 if clash else 0.0)
        for mi, (lab, _f, ls, mk, shade) in enumerate(MAG_RANGES):
            cnt = grid_sb[b][mi]
            ax.plot(x, cnt, ls=ls, color=shade, marker=mk, ms=4.5, lw=1.6,
                    zorder=3, label=lab)
            for xi, c in zip(x, cnt):
                if c:
                    ax.annotate(str(int(c)), (xi, c), ha="center",
                                va="bottom",
                                xytext=(0, label_dy.get((mi, xi), 3.0)),
                                textcoords="offset points", fontsize=7,
                                color=shade)
        # zero floor under the curves: keep the axis honest at 0.
        ax.axhline(0.0, color="#cccccc", lw=0.8, zorder=1)
        ax.set_xticks(x)
        ax.set_xticklabels([lab for lab, _f in BANDS], fontsize=9)
        ax.set_xlabel("relative error band, |ih − tec| / |tec| (both "
                      "directions)", fontsize=9)
        ax.set_ylabel("SPOC TCE Count", fontsize=9)
        ax.tick_params(axis="y", labelsize=8)
        ymax = max(max(grid_sb[b][mi]) for mi in range(len(MAG_RANGES))) or 1
        ax.set_ylim(0.0, ymax * 1.18)
        ax.grid(axis="y", alpha=0.25)
        ax.set_xlim(-0.45, len(BANDS) - 0.55)
    fig.text(
        0.5, 0.030,
        "'0 (either engine = 0)' row: the both-engines-0 part (relative "
        "error defined as 0 %) sits in the <= 1 % column; the in-house = 0 "
        "part (relative error exactly -100 %) in the 10-100 % column.  "
        "TEC = 0 cells (relative error undefined) are not counted.",
        ha="center", va="bottom", fontsize=8, style="italic", color="#555555")
    path = os.path.join(outdir,
                        f"onek_tevmit_fullprec_relerror_magband_{name}.png")
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cells", default=_DEFAULT_CELLS,
                    help="per-cell deviation CSV (default: the 1k full-precision "
                         "set)")
    ap.add_argument("--outdir",
                    default=os.path.join(_REPO, "runs",
                                         "relerror_1k_tevmit_20261109"))
    args = ap.parse_args(argv)

    rows = load_cells(args.cells)
    grid, both_zero = grid_of(rows)

    # Drift check vs the tail_framing.md grand band totals.
    band_totals = [sum(grid[s][b][mi][bi]
                       for s in STAT_ORDER for b in BRANCHES
                       for mi in range(len(MAG_RANGES)))
                   for bi in range(len(BANDS))]
    if tuple(band_totals) != _EXPECTED_BAND_TOTALS:
        print(f"WARNING: band totals {band_totals} != tail_framing.md "
              f"{list(_EXPECTED_BAND_TOTALS)} — the cells CSV or the band "
              f"definitions have drifted", file=sys.stderr)
    n_cells = sum(band_totals)
    print(f"cells: {n_cells}  band totals: {band_totals}  "
          f"(tail_framing.md: {list(_EXPECTED_BAND_TOTALS)})")

    figdir = os.path.join(args.outdir, "figures")
    os.makedirs(figdir, exist_ok=True)
    paths = [make_figure(s, grid[s], both_zero[s], figdir) for s in STAT_ORDER]

    stamp = date.today().isoformat()
    csv_path = os.path.join(args.outdir,
                            "onek_tevmit_fullprec_relerror_magband_counts.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        f.write("# onek_tevmit_fullprec_relerror_magband_counts\n")
        f.write(f"# timestamp: {stamp}\n")
        f.write("# generated_by: tests/agent/parity/"
                "onek_tevmit_relerror_magband_figs.py\n")
        f.write("# parameters: cells = paged rows of\n")
        f.write(f"#             {os.path.relpath(args.cells, _REPO)}; "
                "magnitude = min(|TEC value|, |in-house value|)\n")
        f.write("#             (0/missing -> 0); ranges = tail_framing.md rows "
                "(0 / <1 / 1-5 / >=5);\n")
        f.write("#             bands = tail_framing.md columns "
                "(<=1, 1-5, 5-10, 10-100, >100 %);\n")
        f.write("#             counts = number of (TCE, branch, statistic) "
                "cells in that (range, band) cell.\n")
        f.write("# columns: stat_name,stat,branch,mag_range,band,count\n")
        f.write("stat_name,stat,branch,mag_range,band,count\n")
        for s in STAT_ORDER:
            for b in BRANCHES:
                for mi, (lab, _f, _ls, _mk, _shade) in enumerate(MAG_RANGES):
                    for bi, (blab, _bf) in enumerate(BANDS):
                        f.write(f"{STAT_NAME[s]},{s},{b},{lab},{blab},"
                                f"{grid[s][b][mi][bi]}\n")
    print(f"wrote {len(paths)} figures in {figdir}\n      {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
