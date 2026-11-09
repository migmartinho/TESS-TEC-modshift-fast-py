#!/usr/bin/env python
"""E1 fit-basin diagnostic: 417646390 p1 (Tier-1 anomaly row, 2026-11-08).

Context: the saved batch flux carries 3.6-sigma/ transit consensus dips at
the SPOC geometry (25/26 transits), yet the in-house engine's 6-start
Nelder-Mead trapezoid fit settled at depth 0 on both the 'alt' and '_med'
pages -> "no in-transit signal" -> no page.  This script asks, using
exactly the engine's own fit machinery (ioblk + pgmcmc minimiser, seeded
20261026 as the batch did):

  A. reproduce the batch result (all-free, 6 starts)  -> expect depth ~ 0
  B. single model evaluations: flat vs the SPOC trapezoid at the SPOC
     epoch -> delta-chi2 (is the transit basin preferred AT ALL?)
  C. chi2 profile vs PINNED depth (To and depth fixed; BigT and the
     littleT/BigT ratio free, 6 starts) -> the depth-shaped landscape
  D. all-free with 200 random starts -> is the basin findable from many
     starts (search failure) or genuinely absent (landscape problem)?

Everything here is read-only on the pipeline code (imports only); no
configuration, flux or engine change is made.
"""

from __future__ import annotations

import glob
import os
import sys
import warnings

import numpy as np

warnings.filterwarnings("ignore")

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
sys.path.insert(0, os.path.join(_ROOT, "inhouse"))

import config  # noqa: E402
import trpz_fit as _mt  # noqa: E402
from modshift_tess import _median_condition, parse_dvxml  # noqa: E402
from statsmodels import robust  # noqa: E402

TIC, PLANET = 417646390, 1
WORKDIR = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_2026-11-05")
XML_DIR = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/"
           "data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/"
           "multi-sector/multisector_s0014-s0086")

cfg = config.load_config(os.path.join(_ROOT, "inhouse", "config.yaml"))
fc = cfg["fit"]
med_cfg = cfg["median_conditioning"]


def build_bl(t: np.ndarray, y: np.ndarray, per: float, seed_to: float,
             durday: float, d0: float, fixed: np.ndarray,
             seed: int = 20261026) -> object:
    """Build the ioblk exactly as modshift_page.trpz_fit does (batch path),
    with a caller-chosen fixed-parameter mask."""
    bl = _mt.pgmcmc_ioblk()
    bl.parm.samplen = int(config.cfgget(fc, "cadence_subsample", 15))
    bl.parm.cadlen = float(np.abs(np.median(np.diff(t))))
    bl.parm.fitregion = float(config.cfgget(fc, "fit_region_dur_fac", 4.0))
    bl.parm.debugLevel = 0
    bl.normlc = y
    bl.normes = robust.mad(y)
    bl.normts = t
    bl.modellc = np.copy(y)
    bl.yData = np.copy(y)
    bl.errData = np.full_like(y, bl.normes)
    durH = float(durday) * 24.0
    durday = durH / 24.0
    phidur = durday / per
    phi = _mt.phaseData(bl.normts, per, seed_to)
    sub_fac = float(config.cfgget(fc, "subsample_window_dur_fac", 1.5))
    bl.sampleit = np.where(np.abs(phi) < phidur * sub_fac, bl.parm.samplen, 1)
    bl.fitdata = np.where(np.abs(phi) < phidur * bl.parm.fitregion, True, False)
    oot_cut = float(config.cfgget(fc, "oot_exclude_phase", 0.25))
    bl.fitdata = np.where(np.abs(phi) > oot_cut, False, bl.fitdata)
    bl.physval_names = ["Per", "To", "Depth", "BigT", "littlet"]
    bl.calcval_names = ["Per_c", "To_c", "Depth_c", "BigT_c", "lilBigRatio"]
    lil_frac = float(config.cfgget(fc, "littleT_seed_frac", 0.3))
    bl.origests = np.array([per, seed_to, d0, durday, durday * lil_frac])
    bl.fixed = np.array(fixed, float)
    per_b = float(config.cfgget(fc, "period_bound_days", 0.1))
    to_b = durday * float(config.cfgget(fc, "epoch_bound_dur_fac", 1.0))
    dep_b = d0 * float(config.cfgget(fc, "depth_bound_max_seed_fac", 10.0))
    big_b_lo = durday * float(config.cfgget(fc, "bigT_bound_min_dur_fac", 0.1))
    big_b_hi = durday * float(config.cfgget(fc, "bigT_bound_max_dur_fac", 3.0))
    bl.physval_mins = np.array([per - per_b, seed_to - to_b, 0.0, big_b_lo, 0.0])
    bl.physval_maxs = np.array([per + per_b, seed_to + to_b, dep_b, big_b_hi,
                                big_b_hi])
    bl.calcval_mins = np.copy(bl.physval_mins)
    bl.calcval_maxs = np.copy(bl.physval_maxs)
    bl.calcval_maxs[4] = 1.0
    bl.func_physvals = _mt.pgmcmc_physvals
    bl.func_calcvals = _mt.pgmcmc_calcvals
    bl.func_prior = _mt.pgmcmc_prior
    bl.func_likehood = _mt.pgmcmc_likehood
    bl.func_showmodel = []
    bl.parm.likehoodmoddisplay = 100
    bl.parm.outPrefix = "modshift_2"
    bl.likecount = 0
    np.random.seed(seed)
    bl = _mt.pgmcmc_setup(bl)
    return bl


def run_min(bl: object, n_starts: int) -> object:
    return _mt.pgmcmc_run_minimizer(
        bl, n_starts,
        xtol=float(config.cfgget(fc, "minimizer_xtol", 1e-5)),
        ftol=float(config.cfgget(fc, "minimizer_ftol", 1e-5)),
        maxiter=int(config.cfgget(fc, "minimizer_maxiter", 2000)),
        maxfev=int(config.cfgget(fc, "minimizer_maxfev", 2000)))


def chi2_at(bl: object, physvals: np.ndarray) -> float:
    """Single-engine-likelihood evaluation of a pinned trapezoid."""
    bl.physvals = np.array(physvals, float)
    bl, err = bl.func_likehood(bl)
    if err:
        return float("nan")
    return float(bl.mcmc.chi2)


def main() -> int:
    d = "%s/%016d_S14-86_2min" % (WORKDIR, TIC)
    lc = glob.glob(os.path.join(d, "lc_*.npy"))[0]
    xmls = glob.glob(os.path.join(XML_DIR, "*%016d*_dvr.xml" % TIC))
    ep = parse_dvxml(xmls[0], PLANET)
    per = float(ep["period"])
    seed_to = float(ep["epoch_reduced"])
    durday = float(ep["duration_days"])
    d0 = float(ep["depth_ppm"]) / 1e6

    a = np.load(lc)
    t = a[:, 0].astype(float)
    y = a[:, 1].astype(float) / float(np.nanmedian(a[:, 1]))
    width_phase = (med_cfg.get("width_phase_dur_factor", 1.5)
                   * durday / per)
    med_y = _median_condition(
        t, y, per, seed_to, width_phase,
        half=int(med_cfg.get("window_half_points", 2)),
        nsig=float(med_cfg.get("outlier_sigma", 4.0)),
        protect_fac=float(med_cfg.get("protect_width_factor", 2.5)))

    print("TIC %016d p%d   period=%.4f d  epoch=%.6f  dur=%.4f d  "
          "seed depth=%.0f ppm   points=%d  cadence=%.1f min" %
          (TIC, PLANET, per, seed_to, durday, d0 * 1e6, t.size,
           float(np.median(np.diff(t))) * 1440.0))

    for tag, yy in (("alt", y), ("med", med_y)):
        print("=" * 72)
        print("FLUX: %s  (normlc mean=%.6f, robust.mad=%.2e)" %
              (tag, float(np.mean(yy)), float(robust.mad(yy))))

        # B: flat vs SPOC trapezoid at the SPOC epoch (widths at the chain
        # seed values) -- raw likelihood preference question
        bl0 = build_bl(t, yy, per, seed_to, durday, d0, [1, 0, 0, 0, 0])
        nf = int(np.sum(bl0.fitdata))
        n_in = int(np.sum(np.abs(
            _mt.phaseData(t, per, seed_to)) < durday * 0.55 / per))
        c_flat = chi2_at(bl0, [per, seed_to, 0.0, durday, 0.3 * durday])
        c_trp = chi2_at(bl0, [per, seed_to, d0, durday, 0.3 * durday])
        print("  fitdata points=%d  (|ph|<0.25 window)   in-window(<=dur/2*1.1)=%d"
              % (nf, n_in))
        print("  [B] chi2 flat=%.6e   chi2 SPOC-trapezoid=%.6e   dChi2=%+.3e\n  "
              % (c_flat, c_trp, c_flat - c_trp))

        # C: pinned-depth chi2 profile (To pinned at SPOC epoch)
        prof = []
        for dppm in (0.0, 1000.0, 2500.0, 4000.0, 5500.0, d0 * 1e6,
                     10000.0, 15000.0):
            dp = dppm / 1e6
            blp = build_bl(t, yy, per, seed_to, durday, d0,
                           np.array([1.0, 1.0, 1.0, 0.0, 0.0]))
            blp.origests = np.array([per, seed_to, dp, durday, 0.3 * durday])
            blp.physvals = np.copy(blp.origests)
            blp = run_min(blp, 6)
            prof.append((dppm, float(blp.bestphysvals[1]),
                         float(blp.bestphysvals[3]),
                         float(blp.chi2min)))
        best = min(prof, key=lambda r: r[3])
        print("  [C] pinned-depth profile (best over 6 starts; To pinned):")
        for dppm, to, bigt, c in prof:
            mark = "*" if (best[3] == c) else " "
            print("     %s depth=%6.0f ppm  chi2=%.6e  (To dSPOC=%+.4f d, "
                  "BigT=%.4f d)" % (mark, dppm, c, to - seed_to, bigt))

        # A: reproduce the batch fit (all-free, 6 starts, seed 20261026)
        bla = build_bl(t, yy, per, seed_to, durday, d0, [1, 0, 0, 0, 0])
        bla = run_min(bla, 6)
        pa = bla.bestphysvals
        print("\n  [A] batch-equivalent fit: depth=%9.3f ppm  To dSPOC=%+.4f d"
              "  BigT=%.4f d  lil=%+.2f%%  chi2=%.6e  likes=%d" %
              (pa[2] * 1e6, pa[1] - seed_to, pa[3],
               (pa[4] / pa[3] - 1.0) * 100.0, bla.chi2min, bla.likecount))

        # D: all-free, 200 starts -- is the basin findable at all?
        bld = build_bl(t, yy, per, seed_to, durday, d0, [1, 0, 0, 0, 0])
        bld = run_min(bld, 200)
        pd = bld.bestphysvals
        print("  [D] 200 starts: depth=%9.3f ppm  To dSPOC=%+.4f d  BigT=%.4f d"
              "  chi2=%.6e  likes=%d" %
              (pd[2] * 1e6, pd[1] - seed_to, pd[3], bld.chi2min,
               bld.likecount))
    return 0


if __name__ == "__main__":
    sys.exit(main())
