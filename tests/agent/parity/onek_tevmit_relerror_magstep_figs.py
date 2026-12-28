#!/usr/bin/env python3
"""Relative-error share curves by statistic magnitude band — one figure
per statistic + page (alt/med).  v3, 2026-11-16.

User-requested third rendering of the 1k relative-error cells; supersedes
the layout of the two earlier sets (data identical):

* ``relerror_onlyrel_*.png`` (``inhouse/relerror_report.py``) — full
  histogram per branch;
* ``relerror_magband_*.png`` (``onek_tevmit_relerror_magband_figs.py``) —
  the 5 error bands per magnitude range.

Here: **one figure per (statistic, branch)** — 15 stats x 2 pages = 30
figures — holding **all** statistic-magnitude bands in the SAME panel.

Design (v3, per 2026-11-16 feedback): the figure must read as
"large relative errors concentrate in the small-magnitude range" without
explanatory chrome.  It does so by **share-normalizing** each band: every
band's histogram is expressed as the **share of that band's own defined
cells** (0-100 %) in each relative-error bin, so

* the near-zero-magnitude bands (``mag < 1``, ``mag 1-5``) visibly split
  their cells across the wide |rel| tails, while
* the large-magnitude bands (``|value| >= 5``) concentrate nearly all of
  their cells in the central <=1 % / <=10 % bins,

i.e. the same relative-error axis, but each band on its own 100 % scale --
the dominance shift between bins is exactly the story, and nothing needs
to be explained.  Conventions:

* magnitude band  = min of the two engines' |values| (0 / <1 / 1--5 / >=5,
  the ``tail_framing.md`` rows; an engine value of 0 or missing -> band 0).
  Band 0 carries two defined sub-populations (measured 2026-11-17 on the
  cells CSV; 589 + 85 of its 674 defined cells): the both-zero cells (TEC
  and in-house both print 0; ``relerror_report.py`` defines their relative
  error as exactly 0.0 -> the central bin) and the in-house = 0 / TEC > 0
  cells (relative error = (0 - TEC)/TEC -> exactly -100 % -> the
  (-inf, -50] bin) -- so band 0 shows TWO spikes: a dominant one at 0 %
  (trivial agreement, ~87 %) and a smaller one at -100 % (~13 %).  The 7
  cells where TEC itself prints 0 are the denom-zero class (relative error
  undefined) and never enter band 0's histogram;
* curves are *histogram step outlines* (no filled bars) on the shared
  ``REL_EDGES`` (inf ... +inf) of ``inhouse/relerror_report.py``; x-axis
  zoomed to the occupied bins plus one empty neighbor of headroom;
* severity structure: light-shaded regions + vertical guides mark the
  |rel| = 1 % and 10 % boundaries (and a 100 % guide line): |rel| <= 1 %
  unshaded, 1 % < |rel| <= 10 % light amber, |rel| > 10 % light red;
* bands are carried by color AND line style (print-safe in grayscale):
  0 dotted, <1 dashed, 1--5 dash-dotted, >=5 solid; markers on every
  non-empty bin;
* chrome kept to a one-line title and a 4-item legend above the axis;
  no per-band stats text and no footnote explanations;
* y-axis is auto-fitted to the tallest band share (100 % = "all of that
  band's cells in one bin"), with a 5 % floor, so every figure fills its
  panel regardless of amplitude.

Data: ``onek_tevmit_fullprec_relerror_cells.csv`` (paged rows), exactly as
the two earlier sets.  The **absolute** bin x band counts live in
``onek_tevmit_fullprec_relerror_magband_fullhist_counts.csv`` (shared
companion CSV; this figure set adds no new table and discards no cell --
the shares only rescale each band's row of that CSV).

Integrity checks (always run, on the shares' denominators = raw cell
counts):
* per (statistic, branch): defined + both-zero + denom-zero = 612 paged
  cells;
* severity-class totals over the 30 figures = 12 633 / 3 639 / 2 081
  (the ``tail_framing.md`` grand band sums 12 633 / 2 861 / 778 / 1 864
  / 217 remapped onto <=1 % / (1, 10] % / >10 %).

Outputs (git-ignored ``runs/`` disk artifacts in
``runs/analysis/relerror_1k_tevmit_20261109/``):
* ``figures/onek_tevmit_fullprec_relerror_magstep_<Stat>_<alt|med>.png``
  (30).

Usage:
    ./.venv/bin/python tests/agent/parity/onek_tevmit_relerror_magstep_figs.py
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from typing import Callable, Dict, List, Tuple

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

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

_INF = float("inf")

# Relative-% histogram edges -- IDENTICAL to inhouse/relerror_report.py, so
# the step curves sit on the same bins as the onlyrel set's bars.
REL_EDGES: Tuple[float, ...] = (
    -_INF, -50.0, -20.0, -10.0, -5.0, -2.0, -1.0, -0.5, -0.1, 0.1,
    0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, _INF,
)

# Severity guide boundaries (the onlyrel set's <=1 % / <=10 % / >10 % split).
_SEV_MID = "#d9a441"   # 1 % < |rel| <= 10 % (same hex as the onlyrel set)
_SEV_TAIL = "#c25b4e"  # |rel| > 10 %

# Statistic magnitude bands = rows of tail_framing.md (same predicates as
# the magband companion set), ordered small -> large.  Each band carries a
# color AND a line style so the set survives grayscale printing.
# (label, predicate, color, linestyle)
MAG_BANDS: List[Tuple[str, Callable[[float], bool], str, str]] = [
    ("0 (either engine = 0)", lambda m: m == 0.0, "#000000", "dotted"),
    ("0 < |value| < 1", lambda m: 0.0 < m < 1.0, "#1f77b4", "dashed"),
    ("1 <= |value| < 5", lambda m: 1.0 <= m < 5.0, "#2ca02c", "dashdot"),
    ("|value| >= 5", lambda m: m >= 5.0, "#d62728", "solid"),
]
MAG_SHORT = ("either = 0", "mag < 1", "mag 1-5", "mag >= 5")

# tail_framing.md grand band totals (18 353 paged cells) remapped onto the
# 3 severity classes -- drift check at regeneration time.
_EXPECTED_SEV_TOTALS = (12633, 2861 + 778, 1864 + 217)
_PAGED_PER_CELL = 612  # paged TCEs of the 1k set (same for every stat/branch)


def _fmt_edge(v: float) -> str:
    """Compact bin-edge label (infinities kept as-is; as in relerror_report)."""
    if not np.isfinite(v):
        return "-inf" if v < 0 else "inf"
    a = abs(v)
    if 0 < a < 1e-3 or a >= 1e5:
        return f"{v:.1e}"
    return f"{v:g}"


def load_cells(path: str) -> List[Dict[str, str]]:
    """Read the cells CSV (skip the ``#`` header block); rows as dicts."""
    with open(path, encoding="utf-8") as f:
        lines = [l for l in f if not l.startswith("#") and l.strip()]
    hdr = lines[0].rstrip("\r\n").split(",")
    return [{c: v for c, v in zip(hdr, r)}
            for r in csv.reader(lines[1:]) if len(r) == len(hdr)]


def _band_index(m: float) -> int:
    """Index of the magnitude band containing magnitude ``m``."""
    for i, (_lab, f, *_r) in enumerate(MAG_BANDS):
        if f(m):
            return i
    raise ValueError(f"magnitude {m} matches no band")


def collect(rows: List[Dict[str, str]]
            ) -> Dict[str, Dict[str, Dict[str, object]]]:
    """Bucket the paged cells per (stat, branch, magnitude band).

    Returns ``data[stat][branch] = {"v": [rel_pct lists per band],
    "bz": [both-zero counts per band], "dz": [denom-zero counts per band]}``.
    """
    data = {s: {b: {"v": [[] for _ in MAG_BANDS],
                    "bz": [0] * len(MAG_BANDS),
                    "dz": [0] * len(MAG_BANDS)}
              for b in BRANCHES} for s in STAT_ORDER}
    for r in rows:
        s = r["stat"]
        if s not in data:
            continue
        b = r["branch"]
        if b not in BRANCHES:
            continue
        if r.get("tec_status", "paged").strip() != "paged":
            continue

        def _val(key: str) -> float:
            raw = r.get(key, "").strip()
            if not raw:
                return 0.0
            try:
                return float(raw)
            except ValueError:
                return 0.0

        tec = _val("tec")
        ih = _val("ih")
        bi = _band_index(min(abs(tec), abs(ih)))
        raw_rel = r.get("rel_err_pct", "").strip()
        if raw_rel:
            try:
                rel = float(raw_rel)
            except ValueError:
                rel = float("nan")
            if np.isfinite(rel):
                data[s][b]["v"][bi].append(rel)
                continue
        if tec == 0.0 and ih == 0.0:
            data[s][b]["bz"][bi] += 1
        elif tec == 0.0:
            data[s][b]["dz"][bi] += 1
    return data


def make_figure(s: str, b: str, data_sb: Dict[str, object],
                outdir: str) -> str:
    """One figure: all magnitude bands as **share-normalized** step curves.

    Each band's histogram is divided by its own number of defined cells, so
    every band reads on a 0-100 % axis: the near-zero-magnitude bands'
    spread into the tails vs. the large-magnitude bands' concentration in
    the core is directly visible, which is the point of the figure.
    """
    name = STAT_NAME[s]
    fig = plt.figure(figsize=(8.4, 6.0))
    fig.suptitle(f"{name} ({b} page) — relative error by "
                 "statistic-magnitude band", fontsize=12.5, y=0.985)
    handles = [
        Line2D([], [], color=c, ls=ls, lw=1.9, label=MAG_SHORT[i])
        for i, (_lab, _f, c, ls) in enumerate(MAG_BANDS)
    ]
    ax = fig.add_axes([0.075, 0.13, 0.895, 0.72])
    ax.legend(handles=handles, loc="lower center",
              bbox_to_anchor=(0.5, 1.015), ncol=4, frameon=False,
              fontsize=9, handletextpad=0.4, columnspacing=1.4)

    vals_all = [v for bi in range(len(MAG_BANDS)) for v in
                data_sb["v"][bi]]
    if not vals_all:
        ax.text(0.5, 0.5, "no defined relative-error cells",
                ha="center", va="center")
        path = os.path.join(outdir, f"onek_tevmit_fullprec_relerror_magstep_"
                                  f"{name}_{b}.png")
        fig.savefig(path, dpi=150)
        plt.close(fig)
        return path

    allv = np.asarray(vals_all, dtype=float)
    k = len(REL_EDGES) - 1
    cnt_all = np.histogram(allv, bins=list(REL_EDGES))[0]
    nz = np.nonzero(cnt_all)[0]
    lo_b = max(int(np.min(nz)) - 1, 0)
    hi_b = min(int(np.max(nz)) + 1, k - 1)
    sel_edges = list(REL_EDGES[lo_b:hi_b + 2])
    m = len(sel_edges) - 1
    xc = np.arange(1, m + 1)  # bin centers (1..m)

    # severity regions + guides, mapped onto the bin-index axis: bin k
    # spans boundaries k-1..k, and sel_edges[i] sits at boundary index i.
    def _edge_index(v: float) -> int | None:
        """Boundary index of edge value ``v`` in the visible window."""
        try:
            return int(sel_edges.index(v))
        except ValueError:
            return None

    p1, p10 = _edge_index(1.0), _edge_index(10.0)
    n1, n10 = _edge_index(-1.0), _edge_index(-10.0)
    if p1 is not None and p10 is None:      # window top inside (1, 10] %
        ax.axvspan(p1, m, color=_SEV_MID, alpha=0.10, zorder=0)
    elif p1 is not None:
        ax.axvspan(p1, p10, color=_SEV_MID, alpha=0.10, zorder=0)
        ax.axvspan(p10, m, color=_SEV_TAIL, alpha=0.07, zorder=0)
    # (p1 is None -> every visible positive value is inside <= 1 %)
    if n1 is not None and n10 is None:
        ax.axvspan(0.0, n1, color=_SEV_MID, alpha=0.10, zorder=0)
    elif n1 is not None:
        ax.axvspan(n10, n1, color=_SEV_MID, alpha=0.10, zorder=0)
        ax.axvspan(0.0, n10, color=_SEV_TAIL, alpha=0.07, zorder=0)

    guides: List[Tuple[float, str]] = []
    if p1 is not None:
        guides.append((float(p1), "1 %"))
    if n1 is not None:
        guides.append((float(n1), "1 %"))
    if p10 is not None:
        guides.append((float(p10), "10 %"))
    if n10 is not None:
        guides.append((float(n10), "10 %"))
    # 100 % is not a REL_EDGES edge: it sits inside the [50, inf) tail bin,
    # ~0.6 bin-width in from the 50 boundary (symmetric on the -inf side).
    b50, bn50 = _edge_index(50.0), _edge_index(-50.0)
    if b50 is not None and sel_edges[-1] == float("inf"):
        guides.append((float(b50) + 0.6, "100 %"))
    if bn50 is not None and sel_edges[0] == float("-inf"):
        guides.append((max(float(bn50) - 0.6, 0.05), "100 %"))
    guides.sort(key=lambda t: t[0])
    for pos, lab in guides:
        ax.axvline(pos, color="#555555", lw=0.8, alpha=0.5, zorder=1)
        ax.text(pos, 0.985, lab, transform=ax.get_xaxis_transform(),
                ha="center", va="top", fontsize=7.5, color="#555555")

    # draw small magnitudes under large ones so the >=5 curve stays readable
    peak = 0.0
    for bi in (0, 1, 2, 3):
        vals = data_sb["v"][bi]
        if not vals:
            continue
        _lab, _f, color, ls = MAG_BANDS[bi]
        cnt = np.histogram(np.asarray(vals, dtype=float),
                           bins=list(REL_EDGES))[0][lo_b:hi_b + 1]
        share = 100.0 * cnt / len(vals)
        peak = max(peak, float(share.max()))
        ax.step(xc, share, where="mid", color=color, ls=ls, lw=1.9, zorder=3)
        nzb = np.nonzero(cnt)[0]
        if len(nzb):
            ax.plot(xc[nzb], share[nzb], ls="none", marker="o", ms=3.2,
                    color=color, zorder=4)
    ax.set_xlim(0.0, float(m))
    tick_skip = 2 if m > 9 else 1
    tick_idx = list(range(0, m + 1, tick_skip))
    if tick_idx[-1] != m:
        tick_idx.append(m)
    ax.set_xticks(tick_idx)
    ax.set_xticklabels([_fmt_edge(sel_edges[i]) for i in tick_idx],
                       rotation=45, ha="right", fontsize=7.5)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    # auto-fit to the tallest band share (5 % floor) so low-amplitude stats
    # don't sit tiny at the bottom of a fixed 0-100 % axis
    ax.set_ylim(0.0, max(1.18 * peak, 5.0))
    ax.set_ylabel("TCE fraction in magnitude band (%)", fontsize=9)
    ax.set_xlabel("relative error on TEC, (ih − tec) / tec, in %",
                  fontsize=9)
    ax.tick_params(axis="y", labelsize=8)
    ax.grid(axis="y", alpha=0.25, zorder=0)
    ax.axhline(0.0, color="#cccccc", lw=0.8, zorder=1)

    path = os.path.join(outdir, f"onek_tevmit_fullprec_relerror_magstep_"
                                f"{name}_{b}.png")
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
    data = collect(rows)

    # Integrity check 1: per (stat, branch) the cell accounting closes at the
    # paged population (defined + both-zero + denom-zero = 612).
    bad = []
    for s in STAT_ORDER:
        for b in BRANCHES:
            d = data[s][b]
            tot = (sum(len(v) for v in d["v"]) + sum(d["bz"]) + sum(d["dz"]))
            if tot != _PAGED_PER_CELL:
                bad.append((s, b, tot))
    if bad:
        print("WARNING: cell accounting off for "
              f"{bad[:4]}{' ...' if len(bad) > 4 else ''} "
              f"(expected {_PAGED_PER_CELL} per stat/branch)", file=sys.stderr)

    # Integrity check 2: severity-class totals vs the tail_framing.md sums.
    sev = [0, 0, 0]
    for s in STAT_ORDER:
        for b in BRANCHES:
            for bi in range(len(MAG_BANDS)):
                for v in data[s][b]["v"][bi]:
                    a = abs(v)
                    sev[0 if a <= 1.0 else 1 if a <= 10.0 else 2] += 1
    if tuple(sev) != _EXPECTED_SEV_TOTALS:
        print(f"WARNING: severity totals {sev} != tail_framing.md "
              f"{list(_EXPECTED_SEV_TOTALS)}", file=sys.stderr)
    zero_cls = sum(sum(data[s][b]["bz"]) + sum(data[s][b]["dz"])
                   for s in STAT_ORDER for b in BRANCHES)
    print(f"cells: {sum(sev)} with defined rel + {zero_cls} in the zero "
          f"classes (both/denom-zero)\n      severity <=1 % / (1, 10] % / "
          f">10 %: {sev}   (tail_framing.md: {list(_EXPECTED_SEV_TOTALS)})")

    figdir = os.path.join(args.outdir, "figures")
    os.makedirs(figdir, exist_ok=True)
    paths = [make_figure(s, b, data[s][b], figdir)
             for s in STAT_ORDER for b in BRANCHES]
    print(f"wrote {len(paths)} figures in {figdir}\n      "
          f"onek_tevmit_fullprec_relerror_magstep_<Stat>_<alt|med>.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
