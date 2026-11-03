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
- ``runs/tec_chain_sme50_20261029/comparison/inhouse_50_stats.csv``
    (generator: ``inhouse/batch_stats_csv.py``)
- ``runs/tec_chain_sme50_20261029/comparison/tec_stats_50.csv``
    (generator: ``inhouse/tec_stats_table.py`` — TEC-published values)

The join key is ``(tic, planet)``; the 3 TEC gate (vetted-out) rows carry
empty TEC statistics and land in the table as ``no_tec`` cells.

Outputs (``--outdir``, default: the same comparison directory)
---------------------------------------------------------------
- ``sme50_relerror_cells.csv``    — the per-cell deviation table (``#`` block)
- ``sme50_relerror_families.csv`` — per (branch, stat) summary + gates (``#`` block)
- ``sme50_relerror_hist.csv``     — histogram bin counts per family/metric (``#`` block)
- ``sme50_relerror_hist.png``     — 15 stats x 2 metrics panel figure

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
import numpy as np               # noqa: E402
import pandas as pd              # noqa: E402

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_HERE, ".."))
_DEFAULT_CMP = "runs/tec_chain_sme50_20261029/comparison"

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


def _edge_label(edges: Sequence[float], i: int) -> str:
    """Human-readable ``[lo,hi]`` label of bin ``i`` (inf shown as inf)."""
    def f(v: float) -> str:
        if not np.isfinite(v):
            return "-inf" if v < 0 else "inf"
        return f"{v:.3g}"

    return f"[{f(edges[i])},{f(edges[i + 1])}]"


def make_figure(fig_data: Dict[str, Dict[str, Tuple[Sequence[float], np.ndarray]]],
                summary: pd.DataFrame, path: str, title: str) -> None:
    """15 stat columns x 2 metric rows (rel% on top, abs below) panel figure.

    Bars are drawn at unit spacing (bin counts only — the exact bin edges and
    counts are in the CSV); the x ticks show the bin edge ranges.
    """
    fig, axes = plt.subplots(2, len(STATS), figsize=(1.9 * len(STATS), 7.6),
                             squeeze=False)
    for j, s in enumerate(STATS):
        for i, metric in enumerate(("rel", "abs")):
            ax = axes[i, j]
            b = BRANCHES[i]
            family = f"{b}_{s}"
            rows = summary[summary.family == family].iloc[0]
            if metric not in fig_data[family]:
                ax.text(0.5, 0.5, "n/a", ha="center", va="center")
                ax.set_title(f"{STAT_NAME[s]} - {b}", fontsize=8)
                continue
            edges, cnt = fig_data[family][metric]
            k = int(len(cnt))
            x = np.arange(1, k + 1)
            if metric == "rel":
                mids = []
                for m in range(k):
                    lo, hi = float(edges[m]), float(edges[m + 1])
                    fl = 0.0 if not np.isfinite(lo) else lo
                    fh = 0.0 if not np.isfinite(hi) else hi
                    mids.append(0.5 * (fl + fh) if np.isfinite(lo) and np.isfinite(hi)
                                else fh if fl == 0.0 else fl)
                colors = np.where(np.abs(mids) <= 1.0, "#3d8b5f",
                                  np.where(np.abs(mids) <= 10, "#d9a441", "#c25b4e"))
            else:
                colors = "#5b7fb0"
            ax.bar(x, cnt, width=0.75,
                   color=colors if isinstance(colors, str) else colors.tolist(),
                   edgecolor="none")
            for m, c in enumerate(cnt):
                if c:
                    ax.text(x[m], c, str(int(c)), ha="center", va="bottom",
                            fontsize=6)
            pick = [0, k // 2, k - 1] if k >= 3 else [0, k - 1]
            ax.set_xticks([1 + p for p in pick])
            ax.set_xticklabels([_edge_label(edges, p) for p in pick],
                               rotation=45, fontsize=5.5, ha="right")
            if metric == "rel":
                lab = (f"n={int(rows.n_ok) + int(rows.n_both_zero)} | "
                       f"med|rel|={rows.median_abs_rel_pct:.2f}% | "
                       f"<=1%: {int(round(100 * rows.frac_within_1pct))}%")
            else:
                lab = (f"n={int(rows.n_cells) - int(rows.n_no_tec)} | "
                       f"max|abs|="
                       + (f"{rows.max_abs_rel_pct:.4g}" if pd.notna(rows.max_abs_rel_pct)
                          else "n/a"))
            ax.text(0.5, -0.45, lab, transform=ax.transAxes,
                    ha="center", fontsize=6.5)
            ax.set_title(f"{STAT_NAME[s]} - {b}", fontsize=8)
            ax.tick_params(labelsize=6)
    fig.suptitle(title, fontsize=12, y=0.985)
    fig.tight_layout(rect=(0, 0.01, 1, 0.96))
    fig.savefig(path, dpi=150)
    plt.close(fig)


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
    ap.add_argument("--title", default="SME-50 in-house vs TEC — per-stat deviation "
                                       "(top: relative on TEC, %; bottom: absolute)")
    args = ap.parse_args(argv)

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
           f"--inhouse {args.inhouse} --tec {args.tec} --outdir {args.outdir}")
    os.makedirs(args.outdir, exist_ok=True)

    cell_path = os.path.join(args.outdir, f"{base}_relerror_cells.csv")
    fam_path = os.path.join(args.outdir, f"{base}_relerror_families.csv")
    hist_path = os.path.join(args.outdir, f"{base}_relerror_hist.csv")
    png_path = os.path.join(args.outdir, f"{base}_relerror_hist.png")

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

    make_figure(fig_data, summary, png_path, args.title)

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
    for p in (cell_path, fam_path, hist_path, png_path):
        print("  " + os.path.relpath(p, _REPO))
    return 0


if __name__ == "__main__":
    sys.exit(main())
