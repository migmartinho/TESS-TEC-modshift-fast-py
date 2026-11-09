"""Case-5 A/B (decisive): in-house stats stage run on the CHAIN's own fit.

For each divergent Case-5 row/page this feeds the in-house engine
(`inhouse/modshift_page.make_modshift_page`) the *exact* array the C++ tool
consumed -- the `tess_trpzdfit` (time, flux-1, model-1) columns -- plus that
row's period and the chain's trapezoid centre, and compares the in-house
15-stat output to TEC's *published* stats (which are C++ stats on that same fit).

    in-house(chain-fit) ~= TEC published   ->  the stats stage is faithful; the
                                               whole published residual is
                                               basin/fit CHOICE, not a port bug.
    in-house(chain-fit) != TEC published   ->  a stats-stage (bookkeeping) gap
                                               remains on that row beyond the fit.

This is the "A/B replay against the published tess_trpzdfit" next step.

Usage::

    ./.venv/bin/python tests/agent/probes/case5_ab_chainfit.py
"""

from __future__ import annotations

import glob
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
os.chdir(REPO)
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import modshift_page as ms  # noqa: E402

RUN = os.path.join(REPO, "runs", "tec_chain_sme50_20261029")
TEC_CSV = os.path.join(RUN, "comparison", "tec_stats_50.csv")
TMP = "/tmp/opencode/case5_ab"
os.makedirs(TMP, exist_ok=True)

# Divergent Case-5 rows (fit geometry differs) + one sanity row that agrees.
ROWS: List[Tuple[str, int]] = [
    ("0000000441808642", 1),
    ("0000000171201989", 1),
    ("0000000137205922", 2),
    ("0000000149235282", 1),   # sanity: fits agree
]
PAGES = (("alt", 2), ("med", 1))   # tess suffix _0<p>_<k> (k=2 alt, k=1 med)

# in-house stat key -> TEC csv suffix (pri/sec/...)
KEY2STAT = {
    "sigpri": "pri", "sigsec": "sec", "sigter": "ter", "sigpos": "pos",
    "sigfa1": "fa1", "sigfa2": "fa2", "fred": "fred",
    "sigpri_sigter": "pri_ter", "sigpri_sigpos": "pri_pos",
    "sigsec_sigter": "sec_ter", "sigsec_sigpos": "sec_pos",
    "sigoe": "odd_evn", "dmm": "dmm", "shape": "shape", "siglr": "tat",
}


def _tess(tic16: str, planet: int, k: int) -> Optional[str]:
    pat = os.path.join(RUN, "tec", f"{tic16}_p{planet}_S14-86_2min", "spocvet", "**",
                       f"tess_trpzdfit_{tic16}_0{planet}_{k}.txt")
    hits = sorted(glob.glob(pat, recursive=True))
    return hits[0] if hits else None


def _period(tic16: str, planet: int) -> float:
    pat = os.path.join(RUN, "inhouse", f"{tic16}_S14-86_2min",
                       f"modshift_{tic16}_0{planet}_S14-86_2min_alt.stats.json")
    with open(pat, encoding="utf-8") as fh:
        return float(json.load(fh)["period_days"])


def _tec_row(tic16: str, planet: int) -> Optional[Dict[str, float]]:
    import pandas as pd
    df = pd.read_csv(TEC_CSV, comment="#", low_memory=False)
    df["tic"] = df["tic"].astype(str).str.zfill(16)
    row = df[(df.tic == tic16) & (df.planet == planet)]
    if not len(row):
        return None
    r = row.iloc[0]
    return {f"{page}_{k}": float(r[f"{page}_{k}"])
            for page in ("alt", "med") for k in
            ("pri", "sec", "ter", "pos", "fa1", "fa2", "fred", "pri_ter",
             "pri_pos", "sec_ter", "sec_pos", "odd_evn", "dmm", "shape", "tat")}


def main() -> int:
    for tic16, planet in ROWS:
        P = _period(tic16, planet)
        tec = _tec_row(tic16, planet)
        if tec is None:
            print(f"\n{tic16[6:]} p{planet}: no TEC row -- skip")
            continue
        print(f"\n=== {tic16[6:]} p{planet}  (period={P}) ===")
        print(f"{'stat':10s} {'TEC-pub':>10s} {'IH-on-chainfit':>15s} "
              f"{'d':>10s} {'|d|/max':>9s}  verdict")
        for page, k in PAGES:
            path = _tess(tic16, planet, k)
            if path is None:
                print(f"  ({page}: tess file missing)")
                continue
            a = np.loadtxt(path)
            t, flux, model = a[:, 0], a[:, 1], a[:, 2]
            m = model - float(np.median(model))
            ci = int(np.argmin(m))
            in_dip = np.abs(m) > 1e-9
            L = R = ci
            while L - 1 >= 0 and in_dip[L - 1]:
                L -= 1
            while R + 1 < len(m) and in_dip[R + 1]:
                R += 1
            epoch = float(0.5 * (t[L] + t[R]))
            bigT = float(t[R] - t[L])
            full = ms.make_modshift_page(
                t, flux, model=model, period=P, epoch=epoch,
                duration_days=bigT, shape="trapezoid",
                label=f"A/B {tic16[6:]} {page}",
                out_pdf=os.path.join(TMP, f"{tic16[6:]}_{page}.pdf"), cfg=None)
            for key, stat in KEY2STAT.items():
                tec_v = tec.get(f"{page}_{stat}", float("nan"))
                ih_v = float(full.get(key, float("nan")))
                d = ih_v - tec_v
                denom = max(abs(ih_v), abs(tec_v), 1e-9)
                rel = abs(d) / denom
                verdict = "MATCH" if (abs(d) <= 0.05 or rel <= 0.01) else "DIFF"
                print(f"  {page + '_' + stat:9s} {tec_v:10.4f} {ih_v:15.4f} "
                      f"{d:10.4f} {rel:9.3f}  {verdict}")
    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
