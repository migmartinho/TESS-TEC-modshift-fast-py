#!/usr/bin/env python3
"""Relative-error table + per-stat histograms: in-house vs TEC statistics.

Purpose
-------
For the official SME-50 head-to-head run (or any batch in the same two-table
layout, e.g. a future ``bench_*`` run), make the in-house-vs-TEC comparison
easy to read:

1. a **per-cell deviation table** — one row per TCE x branch x statistic
   (50 x 30 = 1500 cells by default) with the TEC value, the in-house value,
   the absolute error, and the **relative error normalized on TEC's output**
   — reported both as a plain fraction (``rel_err``) and as a percentage
   (``rel_err_pct``) — plus a per-cell flag and the 1%/5% gates;
2. **per-statistic histograms** of those deviations, both normalized
   (relative %, fixed log-scale bins) and un-normalized (absolute error,
   per-family quantile bins) — as CSV tables and a single panel figure.

Layout convention
-----------------
Both input tables have one row per TCE with the 15 statistics as ``alt_<s>``
(alt page) and ``med_<s>`` (med page) columns, in the same order:

    pri sec ter pos fa1 fa2 fred pri_ter pri_pos sec_ter
    sec_pos odd_evn dmm shape tat

Inputs (defaults: the official SME-50 comparison tables)
--------------------------------------------------------
- ``runs/analysis/tec_chain_sme50_20261029/comparison/inhouse_50_stats.csv``
    (generator: ``inhouse/batch_stats_csv.py``)
- ``runs/analysis/tec_chain_sme50_20261029/comparison/tec_stats_50.csv``
    (generator: ``inhouse/tec_stats_table.py`` — TEC-published values)

The join key is ``(tic, planet)``; the 3 TEC gate (vetted-out) rows carry
empty TEC statistics and land in the table as ``no_tec`` cells.

Outputs (``--outdir``, default: the same comparison directory; the
per-statistic figures go into ``<outdir>/figures/``)
---------------------------------------------------------------
- ``sme50_relerror_cells.csv``    — the per-cell deviation table (``#`` block)
- ``sme50_relerror_families.csv`` — per (branch, stat) summary + gates (``#`` block)
- ``sme50_relerror_hist.csv``     — histogram bin counts per family/metric (``#`` block)
- **one figure per statistic**, ``sme50_relerror_<Stat>.png`` (in
  ``<outdir>/figures/``) — at the top:
  the mean, std, median, MAD, min and max of the relative error, one block
  per page (alt | med); below: a 2x2 grid of histogram panels
  (top row alt / bottom row med; left column relative-error %, right column
  absolute error ih − tec).  Every panel carries x/y axis labels, and the
  x-axis is zoomed to the range the data actually spans, with the bin-edge
  values as tick labels.

Relative-error convention (TEC = reference, per project policy):

    abs_err     = ih - tec
    rel_err     = (ih - tec) / tec            (fraction)
    rel_err_pct = rel_err * 100               (percent)

Cell flags
----------
- ``ok``         TEC value defined and non-zero; rel_err defined
- ``both_zero``  TEC == 0 and ih == 0 (e.g. no secondary/positive event on
                 either side); rel_err defined as 0.0
- ``denom_zero`` TEC == 0, ih != 0; rel_err undefined (division by zero),
                 abs_err = ih        (e.g. ``441808642 med_dmm``)
- ``no_tec``     TEC statistics empty (gate / vetted-out rows)
- ``no_ih``      in-house value empty (variant block not produced)

Usage
-----
    ./.venv/bin/python inhouse/relerror_report.py
    # (defaults target the official SME-50 comparison tables)
    # or, for another batch:
    ./.venv/bin/python inhouse/relerror_report.py \
        --inhouse runs/<batch>/comparison/inhouse_stats.csv \
        --tec runs/<batch>/comparison/tec_stats.csv \
        --outdir runs/<batch>/comparison/
    # or, for the 1k vs TEV/MIT production batch (2026-11-09):
    ./.venv/bin/python inhouse/relerror_report.py \
        --inhouse runs/analysis/relerror_1k_tevmit_20261109/inhouse_1k_stats.csv \
        --tec runs/analysis/relerror_1k_tevmit_20261109/tecprod_1k_stats.csv \
        --outdir runs/analysis/relerror_1k_tevmit_20261109 --stem onek_tevmit
    # (the two tables are built by
    # tests/agent/parity/tevmit_1k_relerror_tables.py; the "--tec" table
    # holds the TEV/MIT production page values as the reference)
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from typing import Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402
from matplotlib.patches import Patch      # noqa: E402
import numpy as np                       # noqa: E402
import pandas as pd                      # noqa: E402

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_HERE, ".."))
_DEFAULT_CMP = "runs/analysis/tec_chain_sme50_20261029/comparison"

STATS: Sequence[str] = (
    "pri", "sec", "ter", "pos", "fa1", "fa2", "fred",
    "pri_ter", "pri_pos", "sec_ter", "sec_pos", "odd_evn",
    "dmm", "shape", "tat",
)
BRANCHES: Sequence[str] = ("alt", "med")
STAT_NAME = {  # display names (as on the page / in stat_tests.md)
    "pri": "Pri", "sec": "Sec", "ter": "Ter", "pos": "Pos",
    "fa1": "FA1", "fa2": "FA2", "fred": "FRed", "pri_ter": "Pri-Ter",
    "pri_pos": "Pri-Pos", "sec_ter": "Sec-Ter", "sec_pos": "Sec-Pos",
    "odd_evn": "Odd-Evn", "dmm": "DMM", "shape": "Shape", "tat": "TAT",
}
# Relative-% histogram edges (shared by all families; log-ish, symmetric).
REL_EDGES: Sequence[float] = (
    -np.inf, -50, -20, -10, -5, -2, -1, -0.5, -0.1, 0.1, 0.5, 1, 2, 5,
    10, 20, 50, np.inf,
)


def _header_block(what: str, regen_cmd: str,
                 docs: Sequence[Tuple[str, str]]) -> str:
    """The ``#`` comment block written at the top of each generated CSV."""
    lines = [
        "# =====================================================================",
        f"# {what}",
        f"# generator: inhouse/relerror_report.py ({date.today().isoformat()})",
        "# regenerate: " + regen_cmd,
    ]
    for name, desc in docs:
        lines.append(f"#   {name:16s}: {desc}")
    lines.append("# =====================================================================")
    return "\n".join(lines) + "\n"


def _load(path: str) -> pd.DataFrame:
    """Read a stats table, skipping the ``#`` provenance block."""
    df = pd.read_csv(path, comment="#", low_memory=False)
    df["tic"] = df["tic"].astype(str)
    return df


def _cell(tec: float, ih: float) -> Tuple[str, Optional[float], float]:
    """Classify one cell: (flag, rel_pct_or_None, abs_err)."""
    tec_nan, ih_nan = pd.isna(tec), pd.isna(ih)
    if tec_nan and ih_nan:
        return "no_tec_no_ih", None, float("nan")
    if tec_nan:
        return "no_tec", None, float("nan")
    if ih_nan:
        return "no_ih", None, float("nan")
    abs_err = float(ih) - float(tec)
    if tec == 0:
        if ih == 0:
            return "both_zero", 0.0, 0.0
        return "denom_zero", None, abs_err
    return "ok", 100.0 * abs_err / float(tec), abs_err


def build_cells(ih: pd.DataFrame, tc: pd.DataFrame) -> pd.DataFrame:
    """Join the tables and melt to one row per TCE x branch x stat."""
    m = ih.merge(tc, on=["tic", "planet"], how="inner", validate="1:1",
                 suffixes=("_ih", "_tc"))
    if (m["sector_run_ih"] != m["sector_run_tc"]).any():
        raise SystemExit("sector_run mismatch between the two tables on at "
                         "least one row -- check the inputs")
    rows: List[Dict[str, object]] = []
    for _, r in m.iterrows():
        for b in BRANCHES:
            for s in STATS:
                col = f"{b}_{s}"
                flag, rel_pct, abs_err = _cell(r[col + "_tc"], r[col + "_ih"])
                rows.append({
                    "tic": r["tic"], "planet": int(r["planet"]),
                    "sector_run": r["sector_run_ih"],
                    "stat": s, "stat_name": STAT_NAME[s], "branch": b,
                    "tec": r[col + "_tc"], "ih": r[col + "_ih"],
                    "abs_err": abs_err,
                    "rel_err": np.nan if rel_pct is None else rel_pct / 100.0,
                    "rel_err_pct": rel_pct,
                    "within_1pct": (abs(rel_pct) <= 1.0) if rel_pct is not None else "",
                    "within_5pct": (abs(rel_pct) <= 5.0) if rel_pct is not None else "",
                    "flag": flag,
                    "tec_status": r.get("status", ""),
                    "ih_failures": r.get("failures", ""),
                })
    return pd.DataFrame(rows)


def _quantile_edges(vals: np.ndarray, n: int = 7) -> List[float]:
    """Signed quantile edges (incl. min/max, unique) for an abs-error axis."""
    qs = np.linspace(0.0, 1.0, n)
    edges = [float(vals.min())] + [
        float(np.quantile(vals, q)) for q in qs[1:-1]] + [float(vals.max())]
    out: List[float] = []
    for e in edges:
        if not out or abs(e - out[-1]) > 1e-12:
            out.append(e)
    if len(out) < 2:
        out = [out[0] - 1e-9, out[0] + 1e-9]
    return out


def family_summary(cells: pd.DataFrame) -> pd.DataFrame:
    """Per (branch, stat) summary rows, sorted like the page."""
    fams: List[Dict[str, object]] = []
    order = {s: i for i, s in enumerate(STATS)}
    for (b, s), g in cells.groupby(["branch", "stat"], observed=True):
        defined = g["rel_err_pct"].dropna()
        worst = (g.loc[g["rel_err_pct"].abs().idxmax()]
                 if len(g["rel_err_pct"].dropna()) else None)
        fams.append({
            "family": f"{b}_{s}", "stat": s, "branch": b,
            "n_cells": len(g),
            "n_ok": int((g.flag == "ok").sum()),
            "n_both_zero": int((g.flag == "both_zero").sum()),
            "n_denom_zero": int((g.flag == "denom_zero").sum()),
            "n_no_tec": int(g.flag.str.startswith("no_tec").sum()),
            "n_no_ih": int((g.flag == "no_ih").sum()),
            "n_with_rel": len(defined),
            "median_abs_rel_pct": float(defined.abs().median()) if len(defined) else np.nan,
            "p90_abs_rel_pct": (float(defined.abs().quantile(0.90))
                                if len(defined) else np.nan),
            "signed_median_rel_pct": float(defined.median()) if len(defined) else np.nan,
            "max_abs_rel_pct": float(defined.abs().max()) if len(defined) else np.nan,
            "max_abs_rel_cell": ("0" if worst is None else
                                 f"{int(worst['tic'])}-{int(worst['planet'])}"),
            "frac_within_1pct": (float((defined.abs() <= 1.0).mean())
                                 if len(defined) else np.nan),
            "frac_within_5pct": (float((defined.abs() <= 5.0).mean())
                                 if len(defined) else np.nan),
            "_order": (order[s], BRANCHES.index(b)),
        })
    fams.sort(key=lambda f: f.pop("_order"))
    return pd.DataFrame(fams)


def histograms(cells: pd.DataFrame) -> Tuple[
        pd.DataFrame, Dict[str, Dict[str, Tuple[Sequence[float], np.ndarray]]]]:
    """Per-family histograms (rel% + abs) as a long CSV frame + arrays.

    Returns ``(hist_csv, {family: {"rel": (edges, counts), "abs": (edges, counts)}})``.
    """
    hist_rows: List[Dict[str, object]] = []
    fig_data: Dict[str, Dict[str, Tuple[List[float], np.ndarray]]] = {}
    for (b, s), g in cells.groupby(["branch", "stat"], observed=True):
        family = f"{b}_{s}"
        fig_data[family] = {}
        # relative % (fixed shared edges)
        rel = g["rel_err_pct"].dropna().to_numpy(float)
        r_cnt, _ = np.histogram(rel, bins=list(REL_EDGES))
        fig_data[family]["rel"] = (list(REL_EDGES), r_cnt)
        for i in range(len(r_cnt)):
            hist_rows.append({"family": family, "metric": "rel_pct",
                              "bin_lo": REL_EDGES[i], "bin_hi": REL_EDGES[i + 1],
                              "count": int(r_cnt[i])})
        # absolute (signed quantile edges)
        a = g["abs_err"].dropna().to_numpy(float)
        if len(a):
            a_edges = _quantile_edges(a)
            a_cnt, a_e = np.histogram(a, bins=a_edges)
            fig_data[family]["abs"] = (a_edges, a_cnt)
            for i in range(len(a_cnt)):
                hist_rows.append({"family": family, "metric": "abs",
                                  "bin_lo": a_e[i], "bin_hi": a_e[i + 1],
                                  "count": int(a_cnt[i])})
    return pd.DataFrame(hist_rows), fig_data


def _fmt_edge(v: float) -> str:
    """Compact tick label for a bin edge (infinities kept as-is)."""
    if not np.isfinite(v):
        return "-inf" if v < 0 else "inf"
    a = abs(v)
    if 0 < a < 1e-3 or a >= 1e5:
        return f"{v:.1e}"
    return f"{v:g}"


def _rel_stats(vals: np.ndarray) -> Optional[Dict[str, float]]:
    """mean / std / median / MAD / min / max of relative-error % values."""
    if not len(vals):
        return None
    med = float(np.median(vals))
    return {"n": len(vals),
            "mean": float(np.mean(vals)),
            "std": float(np.std(vals)),
            "median": med,
            "mad": float(np.median(np.abs(vals - med))),
            "min": float(np.min(vals)),
            "max": float(np.max(vals))}


def _stats_block(label: str, st: Optional[Dict[str, float]]) -> str:
    """Monospace text block: the six relative-error summaries (percent units)."""
    head = f"{label} (n={st['n']})" if st else f"{label} (n=0)"
    if st is None:
        body = [f"{k:<9s}n/a" for k in ("mean", "std", "median", "mad",
                                        "min", "max")]
    else:
        body = [
            f"{'mean':<9s}{st['mean']:+.3g} %",
            f"{'std':<9s}{st['std']:.3g} %",
            f"{'median':<9s}{st['median']:+.3g} %",
            f"{'mad':<9s}{st['mad']:.3g} %",
            f"{'min':<9s}{st['min']:+.4g} %",
            f"{'max':<9s}{st['max']:+.4g} %",
        ]
    return head + "\n" + "\n".join(body)


def _panel(ax: plt.Axes, family: str, metric: str, branch: str,
           fig_data: Dict[str, Dict[str, Tuple[Sequence[float], np.ndarray]]]
           ) -> None:
    """One histogram panel.

    The x-axis spans only the bins the data occupies plus one empty neighbor
    bin of headroom on each side ("zoom to the data"); ticks sit on the bin
    *edges* with the edge values as labels; every non-empty bin is count-
    labeled; both axes carry labels.
    """
    if metric == "rel":
        title = f"{branch} — relative (%)"
        xlabel = "relative error on TEC, (ih − tec) / tec, in %"
    else:
        title = f"{branch} — absolute"
        xlabel = "absolute error, ih − tec"
    ax.set_title(title, fontsize=9.5)
    spec = fig_data[family].get(metric)
    if spec is None:
        ax.text(0.5, 0.5, "no values", ha="center", va="center")
        return
    edges, cnt = spec
    k = int(len(cnt))
    nz = np.nonzero(cnt)[0]
    lo_b = max(int(np.min(nz)) - 1, 0) if len(nz) else 0
    hi_b = min(int(np.max(nz)) + 1, k - 1) if len(nz) else k - 1
    sel_edges = list(edges[lo_b:hi_b + 2])
    sel_cnt = cnt[lo_b:hi_b + 1]
    m = len(sel_cnt)
    x = np.arange(1, m + 1)
    if metric == "rel":
        mids = []
        for e in range(m):
            lo, hi = float(sel_edges[e]), float(sel_edges[e + 1])
            if np.isfinite(lo) and np.isfinite(hi):
                mids.append(0.5 * (lo + hi))
            else:
                mids.append(hi if np.isfinite(hi) else lo)
        colors = (np.where(np.abs(mids) <= 1.0, "#3d8b5f",
                           np.where(np.abs(mids) <= 10, "#d9a441", "#c25b4e"))
                  ).tolist()
    else:
        colors = "#5b7fb0"
    ax.bar(x, sel_cnt, width=0.8, color=colors, edgecolor="none")
    for i, c in enumerate(sel_cnt):
        if c:
            ax.text(x[i], c, str(int(c)), ha="center", va="bottom", fontsize=7)
    ax.set_xticks(np.arange(0, m + 1))
    ax.set_xticklabels([_fmt_edge(sel_edges[i]) for i in range(m + 1)],
                       rotation=45, ha="right", fontsize=7.5)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylabel("SPOC TCE Count", fontsize=9)
    ax.set_xlabel(xlabel, fontsize=9)
    ax.tick_params(axis="y", labelsize=8)
    ax.grid(axis="y", alpha=0.25)


def make_figure(cells: pd.DataFrame,
                fig_data: Dict[str, Dict[str, Tuple[Sequence[float], np.ndarray]]],
                outdir: str, stem: str,
                metrics: Sequence[str] = ("rel", "abs")) -> List[str]:
    """Write one figure per statistic (15 PNGs); return their paths.

    ``metrics`` chooses the panel column(s):

    * ``("rel", "abs")`` (default) — 2×2 grid, top row ``alt`` / bottom row
      ``med``, left column relative %, right column absolute.  Filename
      ``{stem}_relerror_{name}.png``.
    * ``("rel",)`` (the SME deliverable: relative error only, no absolute) —
      2×1 stack, ``alt`` over ``med``.  Filename
      ``{stem}_relerror_onlyrel_{name}.png``.
    * ``("abs",)`` — absolute only, analogous layout with the
      ``_onlyabs_`` stem.

    In all cases the per-branch mean / std / median / MAD / min / max of the
    *relative* error is shown as a monospace stats block at the top (alt left,
    med right), so the numeric tail statistics travel with the figure.
    """
    metrics = tuple(metrics)
    ncol = len(metrics)
    if ncol == 2:
        suffix, ncols_legend, abs_label = "", 4, None
    elif ncol == 1 and metrics[0] == "rel":
        suffix, ncols_legend, abs_label = "_onlyrel", 3, None
    else:
        suffix, ncols_legend, abs_label = "_onlyabs", 1, "absolute (no gate)"

    width = 11.8 if ncol == 2 else (7.6)
    paths: List[str] = []
    for s in STATS:
        name = STAT_NAME[s]
        fig = plt.figure(figsize=(width, 10.0))
        title = (f"{name} — in-house vs TEC deviation "
                 f"({'relative' if 'rel' in metrics else 'absolute'} error) "
                 f"(normalized on TEC)" if metrics == ("rel",)
                 else f"{name} — in-house vs TEC deviation "
                      f"(relative error normalized on TEC)")
        fig.suptitle(title, fontsize=13, y=0.99)
        legend_handles = [
            Patch(facecolor="#3d8b5f", edgecolor="none", label="≤ 1 %"),
            Patch(facecolor="#d9a441", edgecolor="none", label="≤ 10 %"),
            Patch(facecolor="#c25b4e", edgecolor="none", label="> 10 %"),
        ]
        if abs_label:
            legend_handles.append(Patch(facecolor="#5b7fb0", edgecolor="none",
                                        label=abs_label))
        fig.legend(handles=legend_handles, loc="upper center",
                   bbox_to_anchor=(0.5, 0.962), ncol=ncols_legend, frameon=False,
                   fontsize=9.5, handletextpad=0.4, columnspacing=1.4)
        blocks = []
        for b in BRANCHES:
            vals = cells.loc[(cells.stat == s) & (cells.branch == b),
                             "rel_err_pct"].dropna().to_numpy(float)
            blocks.append(_stats_block(b, _rel_stats(vals)))
        # alt left, med right (both branch blocks sit side-by-side regardless
        # of the panel layout, so the numeric stats always travel with the
        # histogram panels).
        fig.text(0.06, 0.915, blocks[0], ha="left", va="top",
                 family="monospace", fontsize=9.5)
        fig.text(0.55, 0.915, blocks[1], ha="left", va="top",
                 family="monospace", fontsize=9.5)
        gs = fig.add_gridspec(2, ncol, left=0.06, right=0.98, top=0.755,
                              bottom=0.09, wspace=0.34, hspace=0.66)
        for i, b in enumerate(BRANCHES):
            for j, metric in enumerate(metrics):
                _panel(fig.add_subplot(gs[i, j]), f"{b}_{s}", metric, b,
                       fig_data)
        path = os.path.join(outdir, f"{stem}_relerror{suffix}_{name}.png")
        fig.savefig(path, dpi=150)
        plt.close(fig)
        paths.append(path)
    return paths


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inhouse",
                    default=os.path.join(_REPO, _DEFAULT_CMP,
                                         "inhouse_50_stats.csv"))
    ap.add_argument("--tec",
                    default=os.path.join(_REPO, _DEFAULT_CMP, "tec_stats_50.csv"))
    ap.add_argument("--outdir", default=os.path.join(_REPO, _DEFAULT_CMP))
    ap.add_argument("--stem", default="sme50",
                    help="output file stem (default: sme50 — the official batch)")
    ap.add_argument("--metric", default="both", choices=("both", "rel", "abs"),
                    help="histogram metric(s) in the figure panels: "
                         "both = rel + abs (default), rel = relative only "
                         "(the SME deliverable), abs = absolute only.  "
                         "CSV tables always carry both.  File name suffix: "
                         "rel / abs figures use _onlyrel_ / _onlyabs_.")
    args = ap.parse_args(argv)
    _METRICS = {"both": ("rel", "abs"), "rel": ("rel",), "abs": ("abs",)}
    metrics = _METRICS[args.metric]

    base = args.stem
    ih = _load(args.inhouse)
    tc = _load(args.tec)
    cells = build_cells(ih, tc)
    summary = family_summary(cells)
    hist, fig_data = histograms(cells)

    rel_def = cells.loc[cells["rel_err_pct"].notna(), "rel_err_pct"]
    n_rel = len(rel_def)
    in1 = float((rel_def.abs() <= 1.0).mean()) if n_rel else float("nan")
    in5 = float((rel_def.abs() <= 5.0).mean()) if n_rel else float("nan")

    cmd = (f"./.venv/bin/python inhouse/relerror_report.py "
           f"--inhouse {args.inhouse} --tec {args.tec} --outdir {args.outdir}"
           f" --metric {args.metric}")
    os.makedirs(args.outdir, exist_ok=True)

    cell_path = os.path.join(args.outdir, f"{base}_relerror_cells.csv")
    fam_path = os.path.join(args.outdir, f"{base}_relerror_families.csv")
    hist_path = os.path.join(args.outdir, f"{base}_relerror_hist.csv")

    cell_docs = [
        ("tic/planet/sector_run", "TCE identity (join key of the two input tables)"),
        ("stat/branch", "statistic (page order) and page: alt (as-delivered) / med (median)"),
        ("tec / ih", "TEC-published value (reference) / in-house value, full precision"),
        ("abs_err", "ih - tec (un-normalized deviation)"),
        ("rel_err", "(ih - tec) / tec  — RELATIVE ON TEC, as a fraction"),
        ("rel_err_pct", "rel_err x 100 — the same relative error as a percentage"),
        ("within_1pct/5pct", "is |rel_err_pct| <= 1 / <= 5 (empty = rel undefined)"),
        ("flag", "ok / both_zero / denom_zero (TEC=0) / no_tec (gate rows) / no_ih"),
        ("tec_status / ih_failures", "row-level context from the input tables (repeated per cell)"),
    ]
    with open(cell_path, "w", encoding="utf-8") as fh:
        fh.write(_header_block(
            f"Per-cell in-house vs TEC deviation table "
            f"({len(cells)} cells = {len(ih)} TCEs x 2 branches x 15 stats)",
            cmd, cell_docs))
        fh.write(cells.to_csv(index=False))

    fam_docs = [
        ("family", "branch_stat (e.g. alt_pri) — one summary row per statistic branch"),
        ("n_*", "cell classification counts (ok / both_zero / denom_zero / no_tec / no_ih)"),
        ("median_abs_rel_pct", "median |rel_err_pct| over cells with a defined relative error"),
        ("p90_abs_rel_pct / max_abs_rel_pct / max cell", "tail of the |relative error| distribution"),
        ("frac_within_1pct / 5pct", "share of rel-defined cells inside the 1% / 5% gates"),
    ]
    with open(fam_path, "w", encoding="utf-8") as fh:
        fh.write(_header_block(
            f"Per-statistic (branch x stat) deviation summary ({len(summary)} families)",
            cmd, fam_docs))
        fh.write(summary.to_csv(index=False))

    hist_docs = [
        ("family", "branch_stat (matches the columns of the *_stats.csv tables)"),
        ("metric", "rel_pct = relative error on TEC in % (edges shared by all families) | abs = ih - tec (edges are per-family 7-quantiles of the signed values)"),
        ("bin_lo / bin_hi", "half-open bin edges; 'inf' / '-inf' = open end"),
        ("count", "number of cells in the bin (rel rows: all rel-defined cells, both_zero counted at 0%; cells with in-house=0 / TEC>0 appear at -100%)"),
    ]
    with open(hist_path, "w", encoding="utf-8") as fh:
        fh.write(_header_block(
            f"Per-statistic histograms of the deviations ({len(hist)} bin rows)",
            cmd, hist_docs))
        fh.write(hist.to_csv(index=False))

    figdir = os.path.join(args.outdir, "figures")
    os.makedirs(figdir, exist_ok=True)
    pngs = make_figure(cells, fig_data, figdir, base, metrics=metrics)

    # ---- console summary ----------------------------------------------------
    print(f"TCEs joined: {len(ih)} | cells: {len(cells)}")
    print("flags:", cells.flag.value_counts().to_dict())
    print(f"rel-defined cells: {n_rel} | within 1%: {100 * in1:.1f}% | "
          f"within 5%: {100 * in5:.1f}%")
    show = summary[["family", "n_ok", "n_both_zero", "n_denom_zero", "n_no_tec",
                    "median_abs_rel_pct", "p90_abs_rel_pct", "max_abs_rel_pct",
                    "max_abs_rel_cell", "frac_within_1pct", "frac_within_5pct"]].copy()
    for c in ("median_abs_rel_pct", "p90_abs_rel_pct", "max_abs_rel_pct"):
        show[c] = show[c].map(lambda v: f"{v:.2f}" if pd.notna(v) else "-")
    for c in ("frac_within_1pct", "frac_within_5pct"):
        show[c] = show[c].map(lambda v: f"{100 * v:.0f}%" if pd.notna(v) else "-")
    print("\n" + show.to_string(index=False))
    print("\nwrote:")
    for p in (cell_path, fam_path, hist_path):
        print("  " + os.path.relpath(p, _REPO))
    print("  " + os.path.relpath(os.path.join(figdir,
                                              f"{base}_relerror_<Stat>.png"), _REPO)
        + f"   (one figure per statistic: {len(pngs)} files, e.g. "
        + os.path.basename(pngs[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
