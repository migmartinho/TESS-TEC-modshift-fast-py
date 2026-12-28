#!/usr/bin/env python3
"""Compare the AS-IS TEC chain (run on the SAME SPOC products the in-house
port used) against the in-house port and the TEV/MIT production statistics.

Purpose
-------
The 1k parity residual for the flip families was decomposed (SUMMARY.md 4.5)
into engine fidelity (proven: the C++ oracle agrees with in-house to
floating point on identical input) and input/fit provenance.  This script
tests the provenance hypothesis directly: the as-is TEC chain
(``code/tec_chain_wrapper.py``, reference condition ``--no-skyline``,
production multi-sector params) is run over the *same* ``_dvt.fits`` / DV-XML
products the port used, and we then compare

  1. the chain's (time, flux, model) input — its ``tess_trpzdfit_*`` file —
     against the port's (time, flux, model) arrays, elementwise;
  2. the chain's trapezoid-fit basin (transit center, depth, deviant extent)
     against the port's;
  3. the chain's published-precision statistics against the port's and the
     production published statistics.

Decision fork
-------------
* as-is  ~== port  and both ~ !=  production  => production's pages were
  generated on different inputs (file snapshot / run state); the port is
  exonerated, the residual is input provenance (strong sense).
* as-is  ~==  production  and  port ~ !=  as-is => a concrete port-level
  deviation (conditioning or trapezoid-fit state) to investigate.
* flux/model arrays differ between the two runs on the same file => an
  un-ported conditioning step (a concrete bug to chase).

Usage
-----
    ./.venv/bin/python tests/agent/parity/tec_asis_2tce_compare.py \
        --jobs-root runs/tec/tec_asis_2tce_20261113/jobs \
        --ih-input /tmp/cpp_oracle/scratch \
        --ih-stats-root runs/archive/inhouse_1k_s14_86_dvt_2026-11-08 \
        --prod-csv runs/analysis/relerror_1k_tevmit_20261109/tecprod_1k_stats_fullprec.csv \
        --outdir runs/tec/tec_asis_2tce_20261113
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import glob
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_INHOUSE = os.path.join(_ROOT, "inhouse")
if _INHOUSE not in sys.path:
    sys.path.insert(0, _INHOUSE)

# Reuse the battle-tested as-is stat-row parser (SME-50 proven).
import tec_stats_table as tstab  # noqa: E402

#: Gate-relevant statistics compared (port stats-JSON key -> as-is name ->
#: production column suffix).
GATE_STATS: List[tuple] = [
    ("sigpri", "pri", "pri"),
    ("sigsec", "sec", "sec"),
    ("sigter", "ter", "ter"),
    ("sigpos", "pos", "pos"),
    ("sigfa1", "fa1", "fa1"),
    ("sigfa2", "fa2", "fa2"),
    ("fred", "fred", "fred"),
    ("sigoe", "odd_evn", "oe"),
]


def _rel(a: float, b: float) -> float:
    """Relative difference (b - a) / max(|a|, |b|, 1e-300)."""
    denom = max(abs(a), abs(b), 1e-300)
    return (b - a) / denom


def _fmt(v: Any) -> str:
    if v is None:
        return "-"
    try:
        if np.isnan(v):
            return "-"
    except (TypeError, ValueError):
        return str(v)
    return "%g" % float(v)


def find_jobdir(jobs_root: str, tic: int, planet: Optional[int] = None) -> Optional[str]:
    """One as-is job dir for this (TIC[, planet]) among the batch job dirs."""
    for d in sorted(os.listdir(jobs_root)):
        p = os.path.join(jobs_root, d)
        if not os.path.isdir(p):
            continue
        if ("%016d" % tic) not in d and str(tic) not in d:
            continue
        if planet is not None and ("_p%d_" % planet) not in d:
            continue
        return p
    return None


def find_trpzdfit(jobdir: str, tic: int, planet: int, it: int) -> Optional[str]:
    """Locate the as-is chain's (time, flux, model) C++ input for (tic, pn,
    iteration 1|2): ``tess_trpzdfit_<tic16>_<pn:02d>_<it>`` under the job dir."""
    tic16 = "%016d" % tic
    pat = os.path.join(jobdir, "**", "tess_trpzdfit_%s_%02d_%d*" % (tic16, planet, it))
    hits = sorted(glob.glob(pat, recursive=True))
    if not hits:
        hits = sorted(h for h in glob.glob(
            os.path.join(jobdir, "**", "tess_trpzdfit_%s*" % tic16),
            recursive=True) if re.search(r"_p?%d[_.]|_%02d[_.]|_%d$" % (planet, planet, it),
                                        h))
    return hits[0] if hits else None


def _mode(v: np.ndarray) -> float:
    """Modal (most common) value of a float array, at 1e-12 rounding."""
    key = np.round(v, 12).astype("i8")
    counts = np.bincount(key)
    best = int(np.argmax(counts))
    sel = v[key == best]
    return float(np.median(sel)) if sel.size else float(np.median(v))


def fit_basin(t: np.ndarray, m0: np.ndarray) -> Dict[str, float]:
    """Describe the model's transit basin (m0 = model minus baseline)."""
    dip = int(np.argmin(m0))
    dev = m0 < -1e-12
    d_dev = t[dev]
    return {
        "To": float(t[dip]),
        "depth": float(-m0[dip]),
        "dev_min_t": float(d_dev.min()) if dev.any() else float("nan"),
        "dev_max_t": float(d_dev.max()) if dev.any() else float("nan"),
        "duration": float(d_dev.max() - d_dev.min()) if dev.any() else float("nan"),
        "n_dev": int(dev.sum()),
    }


def compare_inputs(asis_path: str, ih_path: str) -> List[List[Any]]:
    """Compare two (time, flux, model) inputs.

    The as-is chain hands its C++ engine a %.6f-formatted copy of the arrays
    (time to ~0.09 ms, flux to 1 ppm), so pairing is done by NEAREST time
    within a sub-cadence tolerance (1e-4 d ~ 9 s), not exact equality.
    Both sides are baseline-normalised on their OWN model mode first.
    """
    a = np.loadtxt(asis_path)
    i = np.loadtxt(ih_path)
    ta, fa, ma = a[:, 0], a[:, 1], a[:, 2]
    ti, fi, mi = i[:, 0], i[:, 1], i[:, 2]
    base_a, base_i = _mode(ma), _mode(mi)
    fa0, ma0 = fa - base_a, ma - base_a
    fi0, mi0 = fi - base_i, mi - base_i
    order_a = np.argsort(ta, kind="stable")
    order_i = np.argsort(ti, kind="stable")
    ta, fa0, ma0 = ta[order_a], fa0[order_a], ma0[order_a]
    ti, fi0, mi0 = ti[order_i], fi0[order_i], mi0[order_i]
    tol = 1e-4  # d; ~9 s, far below the half-cadence
    idx = np.searchsorted(ti, ta)
    ok = np.zeros(len(ta), bool)
    dl = dr = np.full(len(ta), np.inf)
    j = np.clip(idx - 1, 0, len(ti) - 1)
    dl = np.abs(ta - ti[j])
    j = np.clip(idx, 0, len(ti) - 1)
    dr = np.abs(ta - ti[j])
    take = np.where(dl <= dr, j - (dl <= dr), j)  # nearest-side index
    dmax = np.minimum(dl, dr)
    ok = dmax < tol
    take = take[ok]
    n = int(ok.sum())
    if n:
        df = np.abs(fa0[ok] - fi0[take])
        dm = np.abs(ma0[ok] - mi0[take])
        scale_f = max(float(np.max(np.abs(fi0[take]))), 1e-300)
        rows: List[List[Any]] = [
            ["n_points asis / ih / matched", "%d / %d / %d" % (len(a), len(i), n), "", None],
            ["max pair |dt| (d)", float(np.max(dmax[ok])) if n else float("nan"), "", None],
            ["max |d flux| (rel to max|flux|)",
             float(np.max(df) / scale_f) if n else float("nan"), "", None],
            ["flux fraction > 1e-6 rel",
             float(np.mean(df > 1e-6 * scale_f)) if n else float("nan"), "", None],
            ["max |d model| (abs)", float(np.max(dm)) if n else float("nan"), "", None],
            ["model fraction > 1e-9 abs", float(np.mean(dm > 1e-9)) if n else float("nan"), "", None],
        ]
    else:
        rows = [["n_points asis / ih / matched",
                 "%d / %d / 0" % (len(a), len(i)), "", None]]
    ba = fit_basin(ta, (ma - base_a))
    bi = fit_basin(ti, (mi - base_i))
    for k in ("To", "depth", "duration", "n_dev"):
        rel = None if k == "n_dev" else _rel(ba[k], bi[k])
        rows.append(["fit basin %s asis / ih" % k,
                     "%s / %s" % (_fmt(ba[k]), _fmt(bi[k])), "", rel])
    rows.append(["time reference To asis raw / ih raw",
                 "%g / %g" % (ba["To"], bi["To"]), "", None])
    return rows


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jobs-root", required=True)
    ap.add_argument("--ih-input", default=None,
                    help="in-house (t,f,m) input root "
                         "(<tid16>_p1_<block>/inp_main.txt); input-level "
                         "comparison is skipped for any TCE lacking it")
    ap.add_argument("--ih-stats-root", required=True,
                    help="in-house stats root (<tid>_S14-86_2min/"
                         "dvt_<tid>_p1_<block>.stats.json)")
    ap.add_argument("--prod-csv", required=True)
    ap.add_argument("--tces", default="288347732:1,102161004:1",
                    help="comma-separated tic:planet pairs to compare")
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args(argv)

    tces: List[Tuple[int, int]] = []
    for tok in args.tces.split(","):
        tok = tok.strip()
        if not tok:
            continue
        t, p = tok.split(":")
        tces.append((int(t), int(p)))
    blocks = [("med", 1), ("alt", 2)]  # as-is iteration 1 = med, 2 = alt
    prod_csv = args.prod_csv
    out_rows: List[List[Any]] = []

    for tic, pn in tces:
        jobdir = find_jobdir(args.jobs_root, tic, pn)
        if jobdir is None:
            print("!! no as-is job dir for TIC %s p%d" % (tic, pn))
            continue
        fm = tstab._find_alt_and_med(jobdir)  # type: ignore[attr-defined]
        for block, it in blocks:
            asis_stats_raw = tstab._extract_stat_row(  # type: ignore[attr-defined]
                fm["med" if block == "med" else "alt"], tic, pn
            )
            asis_stats = (tstab._map_row_floats(asis_stats_raw)  # type: ignore[attr-defined]
                          if asis_stats_raw else {})
            # in-house stats
            ih_json = os.path.join(
                args.ih_stats_root, "%016d_S14-86_2min" % tic,
                "dvt_%016d_p%d_%s.stats.json" % (tic, pn, block))
            ih_stats: Dict[str, Any] = {}
            if os.path.isfile(ih_json):
                ih_stats = json.load(open(ih_json)).get("stats", {})
            # production stats
            try:
                df = pd_read_first(prod_csv)
                row = df[(df["tic"].astype(str).str.zfill(16) == "%016d" % tic)
                         & (df["planet"] == pn)]
                prod = row.iloc[0].to_dict() if not row.empty else {}
            except Exception:
                prod = {}
            # input arrays (anchor TCEs only, where the port's (t,f,m) was
            # staged for the C++ oracle)
            asis_in = find_trpzdfit(jobdir, tic, pn, it)
            ih_in = (os.path.join(args.ih_input, "%016d_p%d_%s" % (tic, pn, block),
                                  "inp_main.txt")
                     if args.ih_input else None)
            in_rows = []
            if asis_in and ih_in and os.path.isfile(ih_in):
                in_rows = compare_inputs(asis_in, ih_in)
            out_rows.append({"tic": tic, "block": block, "pn": pn,
                             "asis_stats": asis_stats, "ih_stats": ih_stats,
                             "prod": prod, "in_rows": in_rows,
                             "asis_in": asis_in, "fm": fm})

    # Write the artifact CSV.
    os.makedirs(args.outdir, exist_ok=True)
    out_csv = os.path.join(args.outdir, "tec_asis_vs_port_vs_prod.csv")
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    with open(out_csv, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["# as-is TEC chain (same DVT/DV-XML) vs in-house port vs TEV/MIT production"])
        w.writerow(["# TCEs: %s (S14-86 2-min), blocks med (iter1) / alt (iter2)" %
                    ", ".join("%d p%d" % (t, p) for t, p in tces)])
        w.writerow(["# generated: %s  by tests/agent/parity/tec_asis_2tce_compare.py" % now])
        w.writerow(["# sections: (1) input (t,f,m) diff + fit basin; (2) gate statistics"])
        w.writerow(["# asis = as-is TEC chain; ih = in-house port; prod = TEV/MIT published"])
        w.writerow(["quant", "asis", "inhouse", "production",
                    "rel asis-vs-ih", "rel asis-vs-prod", "rel ih-vs-prod"])
        for e in out_rows:
            tic, block = e["tic"], e["block"]
            for q, a, b, r in e["in_rows"]:
                w.writerow(["[%s] %s" % (block, q),
                            a if not isinstance(a, str) else a,
                            b if b not in (None, "") else "",
                            "",
                            ("%.3e" % r) if r is not None else "",
                            "", ""])
            for ihk, asisk, prodsk in GATE_STATS:
                a = e["asis_stats"].get(asisk)
                b = e["ih_stats"].get(ihk)
                c = e["prod"].get("%s_%s" % (block, prodsk))
                try:
                    af, bf, cf = float(a), float(b), float(c)
                    ra = _rel(af, bf) if a not in (None, "") else None
                    rp = _rel(af, cf) if (a not in (None, "") and c not in (None, "")) else None
                    ri = _rel(bf, cf) if (b is not None and c not in (None, "")) else None
                except (TypeError, ValueError):
                    ra = rp = ri = None
                w.writerow(["[%s %s] stat %s" % (tic, block, asisk),
                            a if a is not None else "", _fmt(b),
                            c if c is not None else "",
                            "%.3e" % ra if ra is not None else "",
                            "%.3e" % rp if rp is not None else "",
                            "%.3e" % ri if ri is not None else ""])
    print("\nartifact: %s" % out_csv)
    # Human summary
    for e in out_rows:
        tic, block = e["tic"], e["block"]
        a, b, p = e["asis_stats"], e["ih_stats"], e["prod"]
        line = "TIC %s %s: " % (tic, block)
        for ihk, asisk, prodsk in GATE_STATS[:7]:
            line += "%s asis=%s ih=%s prod=%s | " % (
                asisk,
                a.get(asisk, ""),
                _fmt(b.get(ihk)),
                p.get("%s_%s" % (block, prodsk), ""))
        print(line)
    return 0


# Minimal reader for the production CSV (avoid importing a heavy module in the
# comparison hot path; pandas is available in the venv).
def pd_read_first(path: str):
    import pandas as pd
    return pd.read_csv(path, comment="#")


if __name__ == "__main__":
    raise SystemExit(main())
