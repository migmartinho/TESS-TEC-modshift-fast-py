"""branch_flux_diff.py

Element-by-element diff of the per-branch conditioned flux arrays that the
in-house engine and the TEC chain each feed to their modshift (chi-square
model-shift) fit, for the mirror-image batch rows where one branch diverges
while the other matches.

For each target it compares two things:

* the TEC chain's exact fit inputs, preserved in the job dir as
  ``modshift_{1,2}_runstart.pkl`` (``pgmcmc_ioblk`` objects carrying
  ``normts`` / ``normlc`` / ``normes``; iteration 1 = DV-median 'med'
  branch, iteration 2 = alternate-smoothn 'alt' branch, per
  ``modshift_test.py``), and

* the in-house re-derivation through ``inhouse/dvt_fluxes.make_fluxes``
  with exactly the arguments the batch wrapper uses (the ``--dvt`` path),
  i.e. ``flux_med`` = 1 + TCE_pn/LC_DETREND (med) and ``flux_alt`` =
  smoothn edge-detrended PDCSAP (alt), restricted to the same valid
  mask (``vd``).

The report covers: point counts, time-grid identity, relative flux
agreement (max / p99 / p95 / mean) after normalising each side to its own
unit median, and the per-branch noise scale (TEC ``normes`` vs the
in-house MAD).  The four flux vectors are also saved to a ``.npz`` for
later plotting.

Usage::

    .venv/bin/python tests/agent/probes/branch_flux_diff.py
"""

from __future__ import annotations

import os
import pickle
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
INHOUSE = os.path.join(ROOT, "inhouse")
CACHE = "/tmp/opencode/sme_batch/cache"
TEC_RUN = os.path.join(ROOT, "runs", "tec_chain_sme50_20261029")
OUT_DIR = "/tmp/opencode/sme_batch/branch_diff"

# (tic16, planet, TEC job dir)
TARGETS = [
    ("0000000063126950", 3, "0000000063126950_p3_S14-86_2min"),
    ("0000000198281011", 1, "0000000198281011_p1_S14-86_2min"),
]

sys.path.insert(0, INHOUSE)


def _tec_arrays(jobdir: str, iteration: int) -> dict[str, object]:
    """Load one iteration's pgmcmc_ioblk pickle; return (t, lc, err, per)."""
    teccode = os.path.join(jobdir, "teccode")
    if teccode not in sys.path:
        sys.path.insert(0, teccode)
    p = os.path.join(jobdir, f"modshift_{iteration}_runstart.pkl")
    obj = pickle.load(open(p, "rb"))
    names = list(obj.physval_names)
    per = None
    for i, nm in enumerate(names):
        if str(nm).lower().startswith("per"):
            per = float(obj.physvals[i])
            break
    return {
        "t": np.asarray(obj.normts, dtype=np.float64),
        "lc": np.asarray(obj.normlc, dtype=np.float64),
        "err": float(obj.normes),
        "per": per,
    }


def _inhouse_arrays(tic16: str, planet: int) -> dict[str, np.ndarray]:
    """Re-derive the in-house med/alt flux with the wrapper's exact call."""
    import config as in_cfg
    import dvt_fluxes as dvtf
    import modshift_tess as mtess

    dvt = (f"tess2019199201929-s0014-s0086-{tic16}-00971_dvt.fits")
    dvt_file = os.path.join(CACHE, f"tess_phot_{tic16}", dvt)
    dvxml = os.path.join(CACHE, f"tess2019199201929-s0014-s0086-{tic16}-00971_dvr.xml")

    ep = mtess.parse_dvxml(dvxml, planet)
    cfg = in_cfg.load_config(os.path.join(INHOUSE, "config.yaml"))
    cond_cfg = cfg["conditioning"]

    d = dvtf.make_fluxes(
        dvt_file,
        ep["period"],
        ep["epoch_reduced"],
        ep["duration_days"] * 24.0,
        resamp=cond_cfg.get("resamp"),
        cadPerHr=int(cond_cfg.get("cad_per_hour", 6)),
        dvxml=dvxml,
        planet=planet,
        pulse_dur_hours=ep.get("pulse_dur_hours"),
        cond_cfg=cond_cfg,
    )
    vd = d["vd"]
    return {
        "t": np.asarray(d["time"][vd], dtype=np.float64),
        "med": np.asarray(d["flux_med"][vd], dtype=np.float64),
        "alt": np.asarray(d["flux_alt"][vd], dtype=np.float64),
    }


def _report(tag: str, ih: np.ndarray, tec: np.ndarray) -> None:
    """Print relative-agreement stats for two (unit-baselined) flux vectors."""
    if ih.shape != tec.shape:
        print(f"  {tag:6s}: LENGTH MISMATCH ih={ih.size} tec={tec.size}: "
              f"cannot do point-by-point diff")
        return
    a = ih / float(np.median(ih[~np.isnan(ih)]))
    b = tec / float(np.median(tec[~np.isnan(tec)]))
    ok = np.isfinite(a) & np.isfinite(b)
    rel = np.abs(a[ok] - b[ok]) / np.maximum(np.abs(a[ok]), 1e-12)
    print(f"  {tag:6s}: n={ih.size}  max={rel.max():.5f}  p99={np.percentile(rel, 99):.5f}"
          f"  p95={np.percentile(rel, 95):.5f}  mean={rel.mean():.5f}"
          f"  frac>1%={float((rel > 0.01).mean()):.4f}")
    # where are the big diffs?  report the worst point's day
    i = int(np.argmax(rel))
    print(f"          worst at index {i} (relative diff {rel[i]:.2e})")


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    for tic16, planet, jobdir_rel in TARGETS:
        jobdir = os.path.join(TEC_RUN, jobdir_rel)
        print("=" * 76)
        print(f"TIC {tic16}  TCE p{planet}   (TEC job dir: {jobdir_rel})")
        t1 = _tec_arrays(jobdir, 1)
        t2 = _tec_arrays(jobdir, 2)
        print(f"  TEC pkl: iter1 period~{t1['per']}  n={t1['t'].size}  "
              f"t {t1['t'].min():.2f}..{t1['t'].max():.2f}  err={t1['err']:.6g}")
        print(f"            iter2 period~{t2['per']}  n={t2['t'].size}  "
              f"t {t2['t'].min():.2f}..{t2['t'].max():.2f}  err={t2['err']:.6g}")

        ih = _inhouse_arrays(tic16, planet)
        print(f"  in-house: n={ih['t'].size}  t {ih['t'].min():.2f}..{ih['t'].max():.2f}")

        for tag, tec in (("med", t1), ("alt", t2)):
            print(f" --- branch {tag} (in-house vs TEC iter {1 if tag == 'med' else 2}) ---")
            same_len = ih["t"].size == tec["t"].size
            print(f"  points: ih={ih['t'].size}  tec={tec['t'].size}"
                  f"  (same count: {same_len})")
            if same_len:
                dt = np.abs(ih["t"] - tec["t"])
                print(f"  time grid: max|dt|={dt.max():.3e} d, "
                      f"points exactly equal: {int((dt == 0.0).sum())}/{dt.size}"
          )
            _report(tag, ih[tag], tec["lc"])
            mad = _mad(ih[tag])  # same MAD estimator the driver prints
            print(f"  noise:   tec err={tec['err']:.6g}  ih MAD={mad:.6g}  "
                  f"ratio={tec['err'] / mad:.4f}")
            np.savez_compressed(
                os.path.join(OUT_DIR, f"{tic16}_p{planet:02d}_{tag}.npz"),
                t_ih=ih["t"], flux_ih=ih[tag],
                t_tec=tec["t"], flux_tec=tec["lc"],
            )
    print("=" * 76)
    print(f"saved {len(TARGETS) * 2} npz files to {OUT_DIR}")


def _mad(v: np.ndarray) -> float:
    """Median absolute deviation, 1.4826 x (same estimator as the driver)."""
    m = np.median(v[~np.isnan(v)])
    return float(1.4826 * np.median(np.abs(v[~np.isnan(v)] - m)))


if __name__ == "__main__":
    main()
