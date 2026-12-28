#!/usr/bin/env python3
"""Full relative-error histograms, banded by statistic magnitude.

Combines the two existing 1k figure sets in one:

* the *full-histogram* style of
  ``runs/analysis/relerror_1k_tevmit_20261109/figures/onek_tevmit_fullprec_relerror_onlyrel_*.png``
  (generator ``inhouse/relerror_report.py``): fine relative-error
  distributions on the shared log-ish bin edges (−inf … inf), bins colored
  green ≤1 % / amber ≤10 % / red >10 %, every non-empty bin count-labeled,
  x-axis zoomed to the occupied bins plus one empty neighbor of headroom;
* the statistic-magnitude breakdown of
  ``tests/agent/parity/onek_tevmit_relerror_magband_figs.py``
  (magnitude = min of the two engines' |values|; banded by the
  ``tail_framing.md`` rows: 0 / <1 / 1–5 / ≥5).

Each figure holds the full relative-error distributions for one statistic,
one panel per (magnitude band, branch): **rows = magnitude band** (top row:
either engine exactly 0; the bands get larger going down) ×
**columns = page** (alt | med).  Reading top row → bottom row shows
directly the zero-floor story: the large-|relative error| tails live in the
bands where the statistic itself is close to zero (division over a nearly
vanishing denominator — unstable, not a meaningful disagreement), while the
large-magnitude bands stay tight.

Conventions (both existing figure sets honored exactly):
* 15 figures, page order (Pri, Sec, Ter, Pos, FA1, FA2, FRed, Pri-Ter,
  Pri-Pos, Sec-Ter, Sec-Pos, Odd-Evn, DMM, Shape, TAT);
* bar colors by bin-midpoint |value|: green ≤1 %, amber ≤10 %, red >10 %
  (same hex codes as ``inhouse/relerror_report.py``);
* per-panel stats line: n = cells with a defined relative error, counts +
  shares within ≤1 % / ≤10 % / >10 %;  the '0 (either engine = 0)' band row
  also lists its both-zero (plotted at 0 %) and denominator-zero (relative
  error undefined by construction, excluded from the bins) cells;
* drift check: the ≤1 % / (1, 10] % / >10 % cell totals must equal the
  grand sums of the ``tail_framing.md`` band columns
  (12 633 / 2 861 / 778 / 1 864 / 217 → 12 633 / 3 639 / 2 081).

Data: ``onek_tevmit_fullprec_relerror_cells.csv`` per-cell table; only the
rows with TEC status ``paged`` are used (same filter as the magband
companion set).

Outputs (git-ignored ``runs/`` disk artifacts):
* ``figures/onek_tevmit_fullprec_relerror_magband_fullhist_<Stat>.png`` (15)
* ``onek_tevmit_fullprec_relerror_magband_fullhist_counts.csv``
  (``#`` metadata header + one row per (stat, branch, band, bin) with the
  flag counts appended per (stat, branch, band))
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import date
from typing import Callable, Dict, List, Tuple

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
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

# Relative-% histogram edges — IDENTICAL to inhouse/relerror_report.py, so
# the panels here are the onlyrel set's panels cut by magnitude band.
REL_EDGES: Tuple[float, ...] = (
    -_INF, -50.0, -20.0, -10.0, -5.0, -2.0, -1.0, -0.5, -0.1, 0.1,
    0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, _INF,
)

# Severity colors — IDENTICAL hex codes to inhouse/relerror_report.py.
_SEV_LE1 = "#3d8b5f"    # |bin midpoint| <= 1 %
_SEV_LE10 = "#d9a441"   # |bin midpoint| <= 10 %
_SEV_GT10 = "#c25b4e"   # |bin midpoint| > 10 %

# Statistic magnitude ranges = the rows of tail_framing.md (same as the
# magband companion set): m = min of the two engines' |values|; an engine
# value of 0 or missing -> m = 0.  Ordered small -> large (figure rows go
# top -> bottom).
MAG_BANDS: List[Tuple[str, Callable[[float], bool]]] = [
    ("0 (either engine = 0)", lambda m: m == 0.0),
    ("0 < |value| < 1", lambda m: 0.0 < m < 1.0),
    ("1 <= |value| < 5", lambda m: 1.0 <= m < 5.0),
    ("|value| >= 5", lambda m: m >= 5.0),
]

# tail_framing.md grand band totals (18 353 paged cells:
# 12 633 / 2 861 / 778 / 1 864 / 217) mapped onto the 3 severity classes —
# drift check at regeneration time.
_EXPECTED_SEV_TOTALS = (12633, 2861 + 778, 1864 + 217)


def _fmt_edge(v: float) -> str:
    """Compact bin-edge label (infinities kept as-is; as in relerror_report)."""
    if not np.isfinite(v):
        return "-inf" if v < 0 else "inf"
    a = abs(v)
    if 0 < a < 1e-3 or a >= 1e5:
        return f"{v:.1e}"
    return f"{v:g}"


def _sev_color(mid: float) -> str:
    """Bar color of a bin, from its midpoint (same rules as the onlyrel set)."""
    a = abs(mid)
    if a <= 1.0:
        return _SEV_LE1
    if a <= 10.0:
        return _SEV_LE10
    return _SEV_GT10


def load_cells(path: str) -> List[Dict[str, str]]:
    """Read the cells CSV (skip the ``#`` header block); rows as dicts."""
    with open(path, encoding="utf-8") as f:
        lines = [l for l in f if not l.startswith("#") and l.strip()]
    hdr = lines[0].rstrip("\r\n").split(",")
    rows = [{c: v for c, v in zip(hdr, r)}
            for r in csv.reader(lines[1:]) if len(r) == len(hdr)]
    return rows


def _band_index(m: float) -> int:
    """Index of the magnitude band containing magnitude ``m``."""
    for i, (_lab, f) in enumerate(MAG_BANDS):
        if f(m):
            return i
    raise ValueError(f"magnitude {m} matches no band")


def collect(rows: List[Dict[str, str]]
            ) -> Dict[str, Dict[str, Dict[str, object]]]:
    """Bucket the paged cells per (stat, branch, magnitude band).

    Returns ``data[stat][branch] = {"v": [rel_pct lists per band],
    "bz": [both-zero counts per band], "dz": [denom-zero counts per band]}``
    (both-zero: TEC == ih == 0, relative error defined as 0;  denom-zero:
    TEC == 0, ih != 0, relative error undefined).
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
        m = min(abs(tec), abs(ih))
        bi = _band_index(m)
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


def _stats_line(vals: List[float], bz: int, dz: int) -> str:
    """Per-panel compact stats line (n, <=1 %, <=10 %, >10 % shares, flags)."""
    n = len(vals)
    if n == 0:
        return "no defined relative-error cells"
    a = np.abs(np.asarray(vals, dtype=float))
    le1 = int((a <= 1.0).sum())
    le10 = int((a <= 10.0).sum())
    gt10 = n - le10
    parts = [
        f"n={n}",
        f"<=1% {le1} ({100.0 * le1 / n:.0f}%)",
        f"<=10% {le10} ({100.0 * le10 / n:.0f}%)",
        f">10% {gt10} ({100.0 * gt10 / n:.0f}%)",
    ]
    if bz:
        parts.append(f"both-zero {bz} (plotted at 0%)")
    if dz:
        parts.append(f"denom-zero {dz}")
    return "  |  ".join(parts)


def _panel(ax: plt.Axes, vals: List[float], branch: str, band: str,
           bz: int, dz: int, y_label: bool, x_label: bool) -> None:
    """One histogram panel, same zoom/ticking as inhouse/relerror_report.py."""
    ax.set_title(f"{branch} — mag {band}", fontsize=10)
    if not vals:
        ax.set_axis_off()
        msg = "no defined relative-error cells"
        if bz or dz:
            msg += f"   (both-zero: {bz}, denom-zero: {dz})"
        ax.text(0.5, 0.5, msg, ha="center", va="center", fontsize=8.5,
                color="#555555")
        return
    ax.text(0.015, 0.99, _stats_line(vals, bz, dz), transform=ax.transAxes,
            ha="left", va="top", fontsize=7, color="#333333",
            bbox=dict(facecolor="white", edgecolor="none", alpha=0.85,
                      pad=1.0))
    k = len(REL_EDGES) - 1
    cnt = np.histogram(np.asarray(vals, dtype=float), bins=list(REL_EDGES))[0]
    nz = np.nonzero(cnt)[0]
    lo_b = max(int(np.min(nz)) - 1, 0)
    hi_b = min(int(np.max(nz)) + 1, k - 1)
    sel_edges = list(REL_EDGES[lo_b:hi_b + 2])
    sel_cnt = cnt[lo_b:hi_b + 1]
    m = len(sel_cnt)
    x = np.arange(1, m + 1)
    mids: List[float] = []
    for i in range(m):
        lo, hi = float(sel_edges[i]), float(sel_edges[i + 1])
        if np.isfinite(lo) and np.isfinite(hi):
            mids.append(0.5 * (lo + hi))
        else:
            mids.append(hi if np.isfinite(hi) else lo)
    colors = [_sev_color(mid) for mid in mids]
    ax.bar(x, sel_cnt, width=0.8, color=colors, edgecolor="none")
    for i, c in enumerate(sel_cnt):
        if c:
            ax.text(x[i], int(c), str(int(c)), ha="center", va="bottom",
                    fontsize=7, zorder=3)
    ax.set_xticks(np.arange(0, m + 1))
    ax.set_xticklabels([_fmt_edge(sel_edges[i]) for i in range(m + 1)],
                       rotation=45, ha="right", fontsize=7.5)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    if y_label:
        ax.set_ylabel("SPOC TCE Count", fontsize=9)
    if x_label:
        ax.set_xlabel("relative error on TEC, (ih − tec) / tec, in %",
                      fontsize=9)
    ax.tick_params(axis="y", labelsize=8)
    ax.grid(axis="y", alpha=0.25)
    ax.set_ylim(0.0, max(float(cnt.max()) * 1.28, 1.0))
    ax.axhline(0.0, color="#cccccc", lw=0.8, zorder=1)


def make_figure(s: str, data: Dict[str, Dict[str, object]],
                outdir: str) -> str:
    """One figure (4 magnitude bands x alt|med) for one statistic."""
    name = STAT_NAME[s]
    fig = plt.figure(figsize=(8.8, 14.6))
    fig.suptitle(
        f"{name} — relative-error distributions banded by statistic "
        "magnitude", fontsize=13, y=0.988)
    fig.text(
        0.5, 0.967,
        "in-house vs TEC (normalized on TEC).  Rows = statistic magnitude "
        "= min(|TEC|, |in-house|); top row: either engine exactly 0.  "
        "Columns = page (alt | med).",
        ha="center", va="top", fontsize=9, style="italic", color="#444444")
    fig.text(
        0.5, 0.952,
        "Same bins/colors as the onlyrel set: green |value| <= 1 %, "
        "amber <= 10 %, red > 10 %.  Denominator-zero cells (TEC = 0, in-"
        "house != 0) have no defined relative error and sit outside the "
        "bins (counted in the panel stats line); both-zero cells plot at 0 %.",
        ha="center", va="top", fontsize=9, style="italic", color="#444444")
    handles = [
        Patch(facecolor=_SEV_LE1, edgecolor="none", label="|relative| ≤ 1 %"),
        Patch(facecolor=_SEV_LE10, edgecolor="none", label="≤ 10 %"),
        Patch(facecolor=_SEV_GT10, edgecolor="none", label="> 10 %"),
    ]
    fig.legend(handles=handles, loc="upper center",
               bbox_to_anchor=(0.5, 0.928), ncol=3, frameon=False,
               fontsize=9.5, handletextpad=0.4, columnspacing=1.4)
    gs = fig.add_gridspec(len(MAG_BANDS), len(BRANCHES), left=0.055,
                          right=0.985, top=0.897, bottom=0.05,
                          wspace=0.30, hspace=0.62)
    for bi, (band, _f) in enumerate(MAG_BANDS):
        for ci, b in enumerate(BRANCHES):
            ax = fig.add_subplot(gs[bi, ci])
            _panel(ax, data[s][b]["v"][bi], b, band,
                   int(data[s][b]["bz"][bi]), int(data[s][b]["dz"][bi]),
                   y_label=(ci == 0), x_label=(bi == len(MAG_BANDS) - 1))
    path = os.path.join(outdir,
                        f"onek_tevmit_fullprec_relerror_magband_fullhist_"
                        f"{name}.png")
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

    # Drift check: severity-class totals vs the tail_framing.md grand sums.
    sev = [0, 0, 0]
    n_def = 0
    for s in STAT_ORDER:
        for b in BRANCHES:
            for bi in range(len(MAG_BANDS)):
                for v in data[s][b]["v"][bi]:
                    a = abs(v)
                    sev[0 if a <= 1.0 else 1 if a <= 10.0 else 2] += 1
                    n_def += 1
    if tuple(sev) != _EXPECTED_SEV_TOTALS:
        print(f"WARNING: severity totals {sev} != tail_framing.md "
              f"{list(_EXPECTED_SEV_TOTALS)} — the cells CSV or the bin/"
              f"band definitions have drifted", file=sys.stderr)
    print(f"paged defined cells: {n_def}   severity totals <=1% / (1,10] "
          f"/ >10%: {sev}   (tail_framing.md: {list(_EXPECTED_SEV_TOTALS)})")

    figdir = os.path.join(args.outdir, "figures")
    os.makedirs(figdir, exist_ok=True)
    paths = [make_figure(s, data, figdir) for s in STAT_ORDER]

    # Counts CSV (AGENTS.md: header metadata block starting with '#').
    stamp = date.today().isoformat()
    csv_path = os.path.join(args.outdir,
                            "onek_tevmit_fullprec_relerror_magband_fullhist_"
                            "counts.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        f.write("# onek_tevmit_fullprec_relerror_magband_fullhist_counts\n")
        f.write(f"# timestamp: {stamp}\n")
        f.write("# generated_by: tests/agent/parity/"
                "onek_tevmit_relerror_magband_fullhist.py\n")
        f.write("# parameters: cells = paged rows of\n")
        f.write(f"#             {os.path.relpath(args.cells, _REPO)};\n")
        f.write("#             magnitude = min(|TEC value|, |in-house value|)"
                "\n")
        f.write("#             (0/missing -> 0); bands = tail_framing.md rows"
                "\n")
        f.write("#             (0 / <1 / 1-5 / >=5); bins = REL_EDGES of\n")
        f.write("#             inhouse/relerror_report.py "
                "(-inf..50, +/-inf tails).\n")
        f.write("#       kind: rel_bin = defined relative-error cells in the "
                "bin;\n")
        f.write("#             both_zero = TEC == in-house == 0 (rel plotted "
                "at 0%);\n")
        f.write("#             denom_zero = TEC == 0, in-house != 0 (rel "
                "undefined).  bucket: '[lo..hi)' (no commas in fields);"
                " '-'\n")
        f.write("#             for flag rows.\n")
        f.write("# columns: stat_name,stat,branch,mag_band,kind,bucket,co"
                "unt\n")
        f.write("stat_name,stat,branch,mag_band,kind,bucket,count\n")
        for s in STAT_ORDER:
            for b in BRANCHES:
                for bi, (band, _f) in enumerate(MAG_BANDS):
                    vals = np.array(data[s][b]["v"][bi], dtype=float)
                    if len(vals):
                        cnt = np.histogram(vals, bins=list(REL_EDGES))[0]
                    else:
                        cnt = np.zeros(len(REL_EDGES) - 1, dtype=int)
                    for i, c in enumerate(cnt):
                        f.write(f"{STAT_NAME[s]},{s},{b},{band},rel_bin,["
                                f"{_fmt_edge(REL_EDGES[i])}.."
                                f"{_fmt_edge(REL_EDGES[i + 1])}),"
                                f"{int(c)}\n")
                    f.write(f"{STAT_NAME[s]},{s},{b},{band},both_zero,-,"
                            f"{int(data[s][b]['bz'][bi])}\n")
                    f.write(f"{STAT_NAME[s]},{s},{b},{band},denom_zero,-,"
                            f"{int(data[s][b]['dz'][bi])}\n")
    print(f"wrote {len(paths)} figures in {figdir}\n      {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
