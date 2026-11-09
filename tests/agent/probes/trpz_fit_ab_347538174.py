#!/usr/bin/env python
"""A/B diagnosis: TIC 347538174 MED trapezoid fit, in-house vs TEC inputs.

Question: with identical algorithm/seeds, why does the in-house 6-start
Nelder-Mead settle in a different local minimum than the seeded TEC chain?

This script (read-only diagnostics; no repo code changes):
  1. builds the ioblk exactly as inhouse/modshift_page.trpz_fit does,
  2. runs the 6 starts (seed 20261026) with the IN-HOUSE flux and with the
     TEC flux (from the trpzdfit record: t, normlc = 1 + col2),
  3. reports the 6 starts, the basin reached by each, and their chi2,
  4. evaluates the in-house likelihood at BOTH the in-house best solution
     and the TEC fit solution (extracted from the trpzdfit model curve),
     on BOTH flux sets, to rank the minima.
"""
import sys, glob, os, numpy as np
import scipy.optimize as opt

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "inhouse"))

TIC = "0000000347538174"
DVT = ("/tmp/opencode/mastcache/tess_phot_0000000347538174/"
       "tess2019199201929-s0014-s0086-0000000347538174-00971_dvt.fits")
XML = ("/u/msaragoc/work_dir/Kepler-TESS_exoplanet/data/FITS_files/TESS/"
       "spoc_2min/dv/xml_files/sector_runs/multi-sector/multisector_s0014-s0086/"
       "tess2019199201929-s0014-s0086-0000000347538174-00971_dvr.xml")
TRPZ = ("runs/archive/tec_chain_15tce_seeded_2026-10-26/0000000347538174_p1_S14-86_2min/"
        "artifacts/spocvet/sector14-86/S-1/347538/"
        "tess_trpzdfit_0000000347538174_01_1.txt")

import modshift_tess as mt
import dvt_fluxes as dvtf
import trpz_fit as _mt
from statsmodels import robust

ep = mt.parse_dvxml(XML)
per = float(ep["period"]); seed_to = float(ep["epoch_reduced"])
durday = float(ep["duration_hours"]) / 24.0
d0 = float(ep.get("depth_ppm") or 0.0) / 1e6
if not (d0 > 0 and np.isfinite(d0)):
    raise SystemExit("no depth seed in XML? ep=%s" % {k: ep[k] for k in ep if not isinstance(ep[k], (list, np.ndarray))})

def build_ioblk(t, y):
    bl = _mt.pgmcmc_ioblk()
    bl.parm.samplen = 15
    bl.parm.cadlen = float(abs(np.median(np.diff(t))))
    bl.parm.fitregion = 4.0
    bl.parm.debugLevel = 0
    ok = np.isfinite(t) & np.isfinite(y)
    t, y = t[ok], y[ok]
    bl.normlc = y
    bl.normes = robust.mad(y)
    bl.normts = t
    bl.modellc = np.copy(y)
    bl.yData = np.copy(y)
    bl.errData = np.full_like(y, bl.normes)
    phidur = durday / per
    phi = _mt.phaseData(bl.normts, per, seed_to)
    bl.sampleit = np.where(np.abs(phi) < phidur * 1.5, bl.parm.samplen, 1)
    bl.fitdata = np.where(np.abs(phi) < phidur * bl.parm.fitregion, True, False)
    bl.fitdata = np.where(np.abs(phi) > 0.25, False, bl.fitdata)
    bl.physval_names = ['Per', 'To', 'Depth', 'BigT', 'littlet']
    bl.calcval_names = ['Per_c', 'To_c', 'Depth_c', 'BigT_c', 'lilBigRatio']
    bl.origests = np.array([per, seed_to, d0, durday, durday * 0.3])
    bl.fixed = np.array([1, 0, 0, 0, 0])
    delto = durday
    bl.physval_mins = np.array([per - 0.1, seed_to - delto, 0.0, durday * 0.1, 0.0])
    bl.physval_maxs = np.array([per + 0.1, seed_to + delto, d0 * 10.0, durday * 3.0, durday * 3.0])
    bl.calcval_mins = np.copy(bl.physval_mins)
    bl.calcval_maxs = np.copy(bl.physval_maxs)
    bl.calcval_maxs[4] = 1.0
    bl.func_physvals = _mt.pgmcmc_physvals
    bl.func_calcvals = _mt.pgmcmc_calcvals
    bl.func_prior = _mt.pgmcmc_prior
    bl.func_likehood = _mt.pgmcmc_likehood
    bl.func_showmodel = []
    bl.parm.likehoodmoddisplay = 100
    bl.likecount = 0
    bl = _mt.pgmcmc_setup(bl)
    return bl

def runs6(bl_tag):
    t, y = bl_tag
    bl = build_ioblk(t, y)
    np.random.seed(20261026)
    orig = _mt.opt.minimize
    rec = []
    def wrap(fun, x0, *args, **kw):
        out = orig(fun, x0, *args, **kw)
        rec.append((np.copy(x0), out))
        return out
    _mt.opt.minimize = wrap
    try:
        bl = _mt.pgmcmc_run_minimizer(bl, 6)
    finally:
        _mt.opt.minimize = orig
    outs = []
    for x0, out in rec:
        xf = out["x"]
        free = bl.calcval_mins[1:] + (bl.calcval_maxs[1:] - bl.calcval_mins[1:]) / (1.0 + np.exp(-xf))
        to_f, dep_f, big_f, rat_f = free
        outs.append(dict(start_bound=x0, to=to_f, depth=dep_f * 1e6, bigT=big_f * 1440,
                         littleT=rat_f * big_f * 1440,
                         chi2lg=out["fun"], chi2=10 ** out["fun"]))
    return outs

def chi2_at(t, y, err_data, phys):
    """in-house likelihood value at a given physvals (per,to,depth,bigT,littleT)."""
    bl = _mt.pgmcmc_ioblk()
    bl.parm.samplen = 15
    bl.parm.cadlen = float(abs(np.median(np.diff(t))))
    bl.parm.fitregion = 4.0
    bl.normlc = y; bl.normts = t
    bl.yData = np.copy(y); bl.errData = np.full_like(y, err_data)
    bl.physvals = np.array(phys)
    bl.func_likehood = _mt.pgmcmc_likehood
    phi = _mt.phaseData(bl.normts, phys[0], phys[1])
    bl.sampleit = np.where(np.abs(phi) < (durday / per) * 1.5, bl.parm.samplen, 1)
    bl.fitdata = np.where(np.abs(phi) < (durday / per) * 4.0, True, False)
    bl.fitdata = np.where(np.abs(phi) > 0.25, False, bl.fitdata)
    bl.calcvals = np.copy(phys)
    bl, err = _mt.pgmcmc_model(bl)
    idx = np.where(bl.fitdata)[0]
    return float(np.sum(((bl.normlc[idx] - bl.modellc[idx]) / err_data[idx]) ** 2))

def tec_fit_from_curve(fname):
    a = np.loadtxt(fname)
    T, F, M = a[:, 0], a[:, 1], a[:, 2]
    depth0 = -float(M.min())
    i = int(np.argmin(M))
    # sanity profile around the fit minimum
    sel = np.where(np.abs(T - T[i]) < 0.6)[0]
    print("  model profile near min (t, model-1 in ppm):")
    for k in sel[::5]:
        print("    %12.5f  %10.3f" % (T[k], (M[k] - 1.0) * 1e6))
    from scipy.optimize import least_squares
    tr = _mt.trapezoid
    def resid(p):
        to, dep, big, s = p
        z = _mt.phaseData(T, per, to) * per
        return tr(z, dep, big, big * max(s, 1e-9)) - M
    sol = least_squares(resid,
                        x0=[T[i], depth0, 0.05, 0.25],
                        bounds=([2000.0, 0.0, 0.005, 0.0], [120000.0, 5.0, 0.5, 1.0]),
                        method='trf', xtol=1e-15, ftol=1e-15, gtol=1e-15)
    to_f, dep_f, big_f, s_f = sol.x
    rms = float(np.sqrt(np.mean(resid(sol.x) ** 2)))
    print("  lsq trapezoid fit: to=%.6f depth=%.3f ppm bigT=%.2f min littleT=%.2f min  resid_rms=%.3g"
          % (to_f, dep_f * 1e6, big_f * 1440, s_f * big_f * 1440, rms))
    return [per, to_f, dep_f, big_f, s_f * big_f]

# ---------------- fluxes ----------------
d = dvtf.make_fluxes(DVT, per, seed_to, durday * 24.0, resamp=1, dvxml=XML)
vd = d["vd"]
t_ih, f_ih = d["time"][vd], d["flux_med"][vd]
a = np.loadtxt(os.path.join(REPO, TRPZ))
t_tec, f_tec = a[:, 0], 1.0 + a[:, 1]
err_ih = float(robust.mad(f_ih))
err_tec = float(robust.mad(f_tec))
print("flux sets:  inhouse n=%d mad=%.6g   TEC n=%d mad=%.6g" % (len(t_ih), err_ih, len(t_tec), err_tec))
print("depth seed d0 = %.6f (%.1f ppm)  durday=%s d  seed_to=%s" % (d0, d0*1e6, durday, seed_to))
print("bounds: To [%.6f %.6f]  Depth [0 %.6f]  BigT [%.6f %.6f]  ratio [0 1]" %
      (seed_to - durday, seed_to + durday, d0 * 10, durday * 0.1, durday * 3))

tec_fit = tec_fit_from_curve(os.path.join(REPO, TRPZ))
print("TEC fit (extracted): To=%.6f depth=%.2f ppm bigT=%.2f min littleT=%.2f min" %
      (tec_fit[1], tec_fit[2]*1e6, tec_fit[3]*1440, tec_fit[4]*1440))

print("\n=== in-house flux, seed 20261026, 6 starts ===")
r_ih = runs6((t_ih, f_ih))
for k, r in enumerate(r_ih):
    print(" start %d: To=%.6f depth=%8.1f bigT=%7.2f littleT=%7.2f min  chi2=%.4f (10^%s)" %
          (k, r["to"], r["depth"], r["bigT"], r["littleT"], r["chi2"], round(r["chi2lg"], 5)))

print("\n=== TEC flux (trpzdfit), seed 20261026, 6 starts ===")
r_tc = runs6((t_tec, f_tec))
for k, r in enumerate(r_tc):
    print(" start %d: To=%.6f depth=%8.1f bigT=%7.2f littleT=%7.2f min  chi2=%.4f (10^%s)" %
          (k, r["to"], r["depth"], r["bigT"], r["littleT"], r["chi2"], round(r["chi2lg"], 5)))
start_same = all(np.array_equal(r_ih[k]["start_bound"], r_tc[k]["start_bound"]) for k in range(6))
print("starting points identical across the two flux sets: %s" % start_same)
print("  start 1 (bounded): %s" % np.round(r_ih[0]["start_bound"], 5))

# rank the two minima on each flux
best_ih = min(r_ih, key=lambda r: r["chi2"])
print("\n=== cross-evaluation (in-house likelihood engine) ===")
c_ih_at_ih  = chi2_at(t_ih, f_ih, err_ih, np.array([per, best_ih["to"], best_ih["depth"]/1e6, best_ih["bigT"]/1440, best_ih["littleT"]/1440]))
c_ih_at_tec = chi2_at(t_ih, f_ih, err_ih, np.array(tec_fit))
c_tc_at_ih  = chi2_at(t_tec, f_tec, err_tec, np.array([per, best_ih["to"], best_ih["depth"]/1e6, best_ih["bigT"]/1440, best_ih["littleT"]/1440]))
c_tc_at_tec = chi2_at(t_tec, f_tec, err_tec, np.array(tec_fit))
print("in-house flux: chi2(wide)=%.3f  chi2(TEC)=%.3f  -> winner: %s" % (c_ih_at_ih, c_ih_at_tec, "wide" if c_ih_at_ih < c_ih_at_tec else "TEC"))
print("TEC flux:      chi2(wide)=%.3f  chi2(TEC)=%.3f  -> winner: %s" % (c_tc_at_ih, c_tc_at_tec, "wide" if c_tc_at_ih < c_tc_at_tec else "TEC"))
