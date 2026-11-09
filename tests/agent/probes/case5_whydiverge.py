"""Case-5: WHY do the two engines' trapezoids differ on the divergent rows?

For every "divergent" Case-5 row (fit geometry genuinely differs, see
``case5_fit_equivalence.csv``) and each page, this isolates the *cause* of the
fit difference -- the three hypotheses on the table -- with a single robust,
data-direct measurement that needs no re-run:

    fit each engine's own trapezoid to the SAME shared flux at that row and
    compare the in-transit (primary-dip) RMS residual.

  * in-house residual ~= chain residual          -> two legitimate minima of
                                                   the same (shallow / multi-dip)
                                                   landscape -> "basin choice",
                                                   NOT an in-house defect.
  * in-house residual >> chain residual          -> in-house's search converged
                                                   to a worse local minimum ->
                                                   a real convergence / windowing
                                                   gap (genuine open work).

The shape difference (BigT / littleT) is reported alongside so the "shape
parameters" hypothesis is visible too.

Sources (stored artifacts only):
  * TEC  fit  -- the `tess_trpzdfit` *model* column (= the MCMC/pgmcmc model
                 that modshift.cpp reads directly; modshift.cpp L182/L667).
  * in-house fit -- ``<row>/modshift_<tic>_<pl>_S14-86_2min_<page>.stats.json``
                 ``fit`` block (To, depth_ppm, T14=BigT, T23=littleT) + the
                 top-level ``period_days``.
  * shared flux  -- the `tess_trpzdfit` flux column (normlc - 1).

Usage::

    ./.venv/bin/python tests/agent/probes/case5_whydiverge.py
"""

from __future__ import annotations

import glob
import json
import os
from typing import Dict, List, Optional

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
os.chdir(REPO)
RUN = os.path.join(REPO, "runs", "tec_chain_sme50_20261029")

# The divergent Case-5 rows (fit geometry differs) + two sanity rows where the
# fits are known to agree (should show comparable residuals).
ROWS: List[tuple[str, int]] = [
    ("0000000441808642", 1),
    ("0000000171201989", 1),
    ("0000000137205922", 2),
    ("0000000230088977", 1),
    ("0000000176058371", 1),
    ("0000000149235282", 1),   # sanity: fits agree
    ("00000003462120", 1),     # sanity: fits agree
]
PAGES = (("alt", 2), ("med", 1))   # tess suffix: _0<p>_<k> (k=2 alt, k=1 med)

BASE_TOL = 1e-9
FLAT_FRAC = 1.05                  # "worse" if IH in-transit rms > 5% of chain's


def _find_tess(tic16: str, planet: int, k: int) -> Optional[str]:
    pat = os.path.join(RUN, "tec", f"{tic16}_p{planet}_S14-86_2min", "spocvet", "**",
                       f"tess_trpzdfit_{tic16}_0{planet}_{k}.txt")
    hits = sorted(glob.glob(pat, recursive=True))
    return hits[0] if hits else None


def _inh_fit(tic16: str, planet: int, page: str) -> Optional[dict]:
    pat = os.path.join(RUN, "inhouse", f"{tic16}_S14-86_2min",
                       f"modshift_{tic16}_0{planet}_S14-86_2min_{page}.stats.json")
    if not os.path.isfile(pat):
        return None
    with open(pat, encoding="utf-8") as fh:
        d = json.load(fh)
    return d if "fit" in d else None


def _trapezoid(t: np.ndarray, P: float, E: float, depth: float,
               bigT: float, litT: float) -> np.ndarray:
    """Trapezoid model (baseline 0, dip negative) with flat bottom `litT` and
    full width `bigT` centred on `E`, period `P`. Shape-matched to the C++
    trapezoid (tdepth at the bottom, linear slopes to the edges)."""
    x = (((t - E) / P + 0.5) % 1.0 - 0.5) * P
    ax = np.abs(x)
    y = np.where(ax <= litT / 2.0, -depth,
                 np.where(ax <= bigT / 2.0,
                          -depth * (bigT / 2.0 - ax) / max(bigT / 2.0 - litT / 2.0, 1e-15),
                          0.0))
    return y


def _primary_resid(t: np.ndarray, flux: np.ndarray, m: np.ndarray,
                   ci: int) -> tuple[np.ndarray, float]:
    """In-transit points of the dip containing `ci` and the RMS residual there."""
    in_dip = np.abs(m) > BASE_TOL
    L = R = ci
    while L - 1 >= 0 and in_dip[L - 1]:
        L -= 1
    while R + 1 < len(m) and in_dip[R + 1]:
        R += 1
    pts = slice(L, R + 1)
    res = flux[pts] - m[pts]
    return res, float(np.sqrt(np.mean(res ** 2)))


def main() -> int:
    print(f"{'row':14s} {'pg':4s} {'To(d,chain)':>13s} {'To(d,IH)':>12s} "
          f"{'dep_c':>8s} {'dep_ih':>8s} {'rms_chain(σ)':>13s} {'rms_IH(σ)':>11s} "
          f"{'IH/chain':>9s}  verdict")
    out: List[Dict[str, object]] = []
    for tic16, planet in ROWS:
        for page, k in PAGES:
            tess = _find_tess(tic16, planet, k)
            ih = _inh_fit(tic16, planet, page)
            rec: Dict[str, object] = {"tic": tic16, "planet": planet, "page": page}
            if tess is None or ih is None or "fit" not in ih:
                rec["verdict"] = f"NO-DATA (tess={tess is not None} ih={ih is not None})"
                out.append(rec)
                print(f"{tic16[6:]} p{planet} {page:4s}  MISSING (ih={ih is not None})")
                continue
            a = np.loadtxt(tess)
            t, flux, model = a[:, 0], a[:, 1], a[:, 2]
            base = float(np.median(model))
            model = model - base
            c_depth = float(base - (a[:, 2].min()))
            ci = int(np.argmin(model))
            _, rms_chain = _primary_resid(t, flux, model, ci)
            # chain trapezoid geometry (for the shape comparison)
            in_dip = np.abs(model) > BASE_TOL
            L = R = ci
            while L - 1 >= 0 and in_dip[L - 1]:
                L -= 1
            while R + 1 < len(model) and in_dip[R + 1]:
                R += 1
            c_bigT = float(t[R] - t[L])
            # in-house trapezoid, built analytically on the SAME time grid
            f = ih["fit"]
            P = float(ih.get("period_days") or 1.0)
            depth_ih = float(f["depth_ppm"]) / 1e6
            bigT_ih = float(f["T14_days"])
            litT_ih = float(f["T23_days"])
            E_ih = float(f["To_days"])
            m_ih = _trapezoid(t, P, E_ih, depth_ih, bigT_ih, litT_ih)
            ci_ih = int(np.argmin(m_ih))
            _, rms_ih = _primary_resid(t, flux, m_ih, ci_ih)
            ratio = rms_ih / rms_chain if rms_chain > 0 else float("nan")
            if not np.isfinite(ratio):
                verdict = "N/A (chain rms ~0)"
            elif ratio <= FLAT_FRAC:
                verdict = "basin-choice (both fit the flux comparably)"
            else:
                verdict = f"IN-HOUSE-WORSE FIT ({ratio:.2f}x chain residual)"
            rec.update(
                To_chain=float(t[ci]), To_ih=E_ih, dTo_h=abs((t[ci] - E_ih) % P) * 24.0,
                depth_chain_ppm=c_depth * 1e6, depth_ih_ppm=f["depth_ppm"],
                chain_BigT_h=c_bigT * 24.0, ih_BigT_h=bigT_ih * 24.0,
                ih_littleT_h=litT_ih * 24.0,
                rms_chain=rms_chain, rms_ih=rms_ih, ratio=ratio, verdict=verdict,
            )
            out.append(rec)
            print(f"{tic16[6:]} p{planet} {page:4s} {t[ci]:13.5f} {E_ih:12.5f} "
                  f"{c_depth*1e6:8.1f} {f['depth_ppm']:8.1f} "
                  f"{rms_chain:13.5f} {rms_ih:11.5f} {ratio:9.2f}  {verdict}")
    print(f"\nrows analysed: {len(out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
