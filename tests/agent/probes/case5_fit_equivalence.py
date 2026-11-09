"""Case-5 per-row fit-equivalence check (in-house vs TEC trapezoid fits).

For every "Case-5" residual row of the SME-50 batch (fit-level residuals on
well-posed targets, see ``inhouse/docs/iterations/sme50_discrepancy_cases.md``)
and for both pages (alt, med), this compares the **trapezoid dip geometry** the
two engines consumed, from stored artifacts only (no re-runs):

  * TEC side  -- ``<row>/spocvet/sector14-86/S-1/<dd>/tess_trpzdfit_<tic>_<pl>_<1|2>.txt``
    (columns: time, flux-1, model-1).  This is decisive, not just convenient:
    ``modshift_test.py`` writes ``ioblk.modellc - 1`` into the model column and
    feeds the file straight to the C++ tool, and the C++ tool (``code/
    modshift.cpp`` L182, L667) computes ``baseflux = MODE(model)`` and
    ``tdepth = data[midti].model - baseflux`` -- i.e. the primary depth it
    reports is read directly from this model column, and its in-transit mask
    is ``model != baseflux`` (L565/L754).  So the model column IS the TEC-side
    trapezoid fit (epoch = flat-bottom location, depth = dip of the model,
    duration = extent of the ``model != baseflux`` window).
  * in-house -- ``<row>/modshift_<tic>_<pl>_S14-86_2min_<page>.stats.json``
    ``fit`` block (To_days, depth_ppm, T14_days=BigT, T23_days=littleT).

Verdict per row/page (robust quantities only):
  FIT-SAME       primary depth within max(2 ppm, 2 %) AND epoch within 0.1 h
                 (phase-folded mod period) -> the residual stats live in the
                 stats/feature-selection stage (tie-break / gate / clause /
                 bookkeeping class), not in the primary dip geometry.
  FIT-DIFFERENT  otherwise -> a genuine fit-level divergence remains
                 (basin choice or fit-implementation gap) -> real open work.

BigT/littleT are reported informationally: with ~10-min sampling a duration
carries ~2 sample-step edge error, so it is flagged (not verdicted) unless the
disagreement is large (> 30 %).  Quantization floor: the model column is
written with 6 decimals of the flux *fraction* (~1 ppm on this batch).

Usage::

    ./.venv/bin/python tests/agent/probes/case5_fit_equivalence.py
"""

from __future__ import annotations

import csv
import glob
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
os.chdir(REPO)

RUN = os.path.join(REPO, "runs", "tec_chain_sme50_20261029")
OUT_CSV = os.path.join(RUN, "comparison", "case5", "case5_fit_equivalence.csv")

# (tic16, planet) -- the Case-5 rows (small-amplitude tier + larger cluster),
# per inhouse/docs/iterations/sme50_discrepancy_cases.md (2026-11-02).
ROWS: List[Tuple[str, int]] = [
    ("0000000149235282", 1),
    ("0000000346302587", 1),
    ("0000000158387021", 1),
    ("0000000176058371", 1),
    ("0000000298787492", 1),
    ("0000000219099369", 1),
    ("0000000230088977", 1),
    ("0000000302386283", 1),
    ("0000000063126950", 3),
    ("0000000171201989", 1),
    ("0000000417663178", 1),
    ("0000000198384864", 2),
    ("0000000160618495", 2),
    ("0000000441808642", 1),
    ("0000000137205922", 2),
    ("0000000003462120", 1),
]

PAGES = (("alt", 2), ("med", 1))  # tess file suffix: _0<p>_<k> (k=2 alt, k=1 med)

# FIT-SAME thresholds (robust quantities only).
# Depth: the model column is written at 6 decimals of the flux *fraction*
# (~1 ppm), so allow max(2 ppm, 2 %) against the in-house depth.
DEPTH_TOL_PPM = 2.0
DEPTH_TOL_PCT = 2.0
# Epoch: phase-folded (mod period); 0.1 h ~= one 10-min sampling step.
TO_TOL_HOURS = 0.1
# Duration is sample-step noisy (edge quantisation on ~10-min grids) so it is
# reported as a FLAG, not part of the verdict, unless the gap is large.
DUR_FLAG_PCT = 30.0


def _find_tess(tic16: str, planet: int, page_k: int) -> Optional[str]:
    """Locate the chain-published periodic trapezoid fit file (if present)."""
    pat = os.path.join(
        RUN, "tec", f"{tic16}_p{planet}_S14-86_2min", "spocvet", "**",
        f"tess_trpzdfit_{tic16}_0{planet}_{page_k}.txt")
    hits = sorted(glob.glob(pat, recursive=True))
    return hits[0] if hits else None


def _inh_stats_json(tic16: str, planet: int, page: str) -> Optional[dict]:
    """in-house per-page stats json (fit block), if present."""
    pat = os.path.join(
        RUN, "inhouse", f"{tic16}_S14-86_2min",
        f"modshift_{tic16}_0{planet}_S14-86_2min_{page}.stats.json")
    if not os.path.isfile(pat):
        return None
    with open(pat, encoding="utf-8") as fh:
        return json.load(fh)


def _extract_tess_fit(
        path: str, period: float,
        anchor: Optional[float] = None
) -> Optional[Dict[str, float]]:
    """Recover (To, depth_ppm, BigT_h, littleT_h) of one isolated trapezoid
    from the periodic model column.

    ``anchor`` (BJD, e.g. the in-house epoch) only selects *which* transit
    occurrence the fitted To is reported for (nearest to the anchor mod P);
    the geometry (depth, BigT, littleT) is the same for every transit.
    """
    a = np.loadtxt(path)
    t, m = a[:, 0], a[:, 2]
    base = float(np.median(m))                 # baseline (model column ~= 0 off-transit)
    depth = float(base - m.min())              # robust: the trapezoid bottom (C++ tdepth source)
    if depth <= 1e-9:
        return None
    ci = int(np.argmin(m))                      # an in-dip point (seed for the centre scan)

    def _contig(idx_mask: np.ndarray) -> Tuple[float, float]:
        """Contiguous span (days) and centre time (days) of ``idx_mask`` around ``ci``."""
        L = R = ci
        while L - 1 >= 0 and idx_mask[L - 1]:
            L -= 1
        while R + 1 < len(m) and idx_mask[R + 1]:
            R += 1
        return float(t[R] - t[L]), float(0.5 * (t[L] + t[R]))   # (span, centre)

    # BigT: full in-dip extent (model below baseline). Centre = the trapezoid
    # transit centre (robust to flat-bottom argmin ambiguity).
    in_dip = (base - m) > 1e-9
    bigT, to = _contig(in_dip)
    # littleT: flat-bottom extent (model at full depth within ~2 ppm quantisation).
    q = max(2e-6, 1e-4 * depth)                 # ~2 ppm quantisation floor
    flat = (base - m) > (depth - q)
    litT, _ = _contig(flat)

    # Report the transit occurrence nearest the anchor (same geometry; this
    # only disambiguates *which* transit, not the shape).
    if anchor is not None and period > 0:
        shift = int(round((anchor - to) / period)) * period
        to += shift
    return {
        "To_days": to,
        "depth_ppm": depth * 1e6,
        "BigT_h": bigT * 24.0,
        "littleT_h": litT * 24.0,
        "n_dip_pts": int(in_dip.sum()),
    }


def main() -> int:
    rows_out: List[Dict[str, object]] = []
    print(f"{'row':22s} {'page':4s}  "
          f"{'TEC To':>12s} {'IH To':>12s} {'dTo(h)':>8s}  "
          f"{'TEC dep':>9s} {'IH dep':>9s} {'dDep%':>7s}  "
          f"{'dBigT%':>7s} {'dLitT%':>7s}  verdict")
    for tic16, planet in ROWS:
        for page, k in PAGES:
            ih = _inh_stats_json(tic16, planet, page)
            tess = _find_tess(tic16, planet, k)
            rec: Dict[str, object] = {
                "tic": tic16, "planet": planet, "page": page,
                "tess_file": os.path.basename(tess) if tess else "",
            }
            if ih is None or tess is None or "fit" not in ih:
                rec.update(verdict="NO-DATA (ih=%s tess=%s)" % (ih is not None, tess is not None))
                rows_out.append(rec)
                print(f"{tic16[6:]} p{planet} {page:4s}  MISSING (ih={ih is not None} tess={tess is not None})")
                continue
            f = ih["fit"]
            period = float(ih.get("period_days") or f.get("period_days") or 0.0)
            if period <= 0:
                rec.update(verdict="NO-PERIOD")
                rows_out.append(rec)
                continue
            tf = _extract_tess_fit(tess, period, anchor=f["To_days"])
            if tf is None:
                rec.update(verdict="TESS-EXTRACT-FAIL")
                rows_out.append(rec)
                continue
            d_to_h = ((tf["To_days"] - f["To_days"]) % period)
            d_to_h = min(d_to_h, period - d_to_h) * 24.0
            d_dep_ppm = tf["depth_ppm"] - f["depth_ppm"]
            d_dep_pct = 100.0 * d_dep_ppm / f["depth_ppm"]
            d_big_pct = 100.0 * (tf["BigT_h"] - f["T14_days"] * 24.0) / (f["T14_days"] * 24.0)
            d_lit_pct = 100.0 * (tf["littleT_h"] - f["T23_days"] * 24.0) / (f["T23_days"] * 24.0)
            depth_ok = abs(d_dep_ppm) <= max(DEPTH_TOL_PPM, DEPTH_TOL_PCT / 100.0 * f["depth_ppm"])
            epoch_ok = d_to_h <= TO_TOL_HOURS
            verdict = "FIT-SAME" if (depth_ok and epoch_ok) else "FIT-DIFFERENT"
            dur_flag = ""
            if not (abs(d_big_pct) <= DUR_FLAG_PCT and abs(d_lit_pct) <= DUR_FLAG_PCT):
                dur_flag = "DUR-FLAG"
            if verdict == "FIT-SAME" and dur_flag:
                verdict = "FIT-SAME*"     # core fit agrees; duration shape flagged
            rec.update(
                tec_To=tf["To_days"], ih_To=f["To_days"], dTo_h=d_to_h,
                tec_depth=tf["depth_ppm"], ih_depth=f["depth_ppm"],
                dDepth_ppm=d_dep_ppm, dDepth_pct=d_dep_pct,
                tec_BigT=tf["BigT_h"], ih_BigT=f["T14_days"] * 24.0, dBigT_pct=d_big_pct,
                tec_littleT=tf["littleT_h"], ih_littleT=f["T23_days"] * 24.0, dLittleT_pct=d_lit_pct,
                tess_n_dip=tf["n_dip_pts"], dur_flag=dur_flag, verdict=verdict,
            )
            rows_out.append(rec)
            print(f"{tic16[6:]} p{planet} {page:4s}  "
                  f"{tf['To_days']:12.5f} {f['To_days']:12.5f} {d_to_h:8.4f}  "
                  f"{tf['depth_ppm']:9.3f} {f['depth_ppm']:9.3f} {d_dep_pct:7.2f}  "
                  f"{d_big_pct:7.2f} {d_lit_pct:7.2f}  {verdict}")
    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
        keys = sorted({k for r in rows_out for k in r})
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows_out:
            w.writerow(r)
    from collections import Counter
    tally = Counter(str(r.get("verdict", "NONE")) for r in rows_out)
    print(f"\nverdict tally: {dict(tally)}\nCSV -> {OUT_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
