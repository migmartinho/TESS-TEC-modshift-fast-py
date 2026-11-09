#!/usr/bin/env python
"""Pri decomp, TIC 347538174 MED (IH 207.96 vs TEC 209.76).

Runs the in-house C++-stats port (_center_and_geometry + _do_shift) on:
  A: TEC's own trpzdfit data file  (expect pri ~= 209.76)
  B: in-house flux + in-house fit model  (expect pri ~= 207.96)
  C: TEC flux/model inputs, IH model re-evaluated on the TEC grid
  D: IH flux inputs, TEC flux values, IH model
and prints the intermediate quantities (tdepth, depsig, nintrans, pool n/rms,
prlo/seclo) so the 1.8-sigma gap can be localized to a single term.
"""
import sys, os
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "inhouse"))

TIC = "347538174"
DVT = ("/tmp/opencode/mastcache/tess_phot_0000000347538174/"
       "tess2019199201929-s0014-s0086-0000000347538174-00971_dvt.fits")
XML = ("/u/msaragoc/work_dir/Kepler-TESS_exoplanet/data/FITS_files/TESS/"
       "spoc_2min/dv/xml_files/sector_runs/multi-sector/multisector_s0014-s0086/"
       "tess2019199201929-s0014-s0086-0000000347538174-00971_dvr.xml")
TRPZ = os.path.join(REPO, "runs/archive/tec_chain_15tce_seeded_2026-10-26/"
                    "0000000347538174_p1_S14-86_2min/artifacts/spocvet/"
                    "sector14-86/S-1/347538/tess_trpzdfit_0000000347538174_01_1.txt")

import modshift_tess as mt
import dvt_fluxes as dvtf
import trpz_fit as _mt
import modshift_page as mp

ep = mt.parse_dvxml(XML)
per = float(ep["period"]); seed_to = float(ep["epoch_reduced"])
durday = float(ep["duration_hours"]) / 24.0
d0 = float(ep["depth_ppm"]) / 1e6

# ---------------- in-house flux + fit ----------------
d = dvtf.make_fluxes(DVT, per, seed_to, durday * 24.0, resamp=1, dvxml=XML)
vd = d["vd"]
t_ih, f_ih = d["time"][vd], d["flux_med"][vd]
print("in-house flux: n=%d" % len(t_ih))

print("running in-house trapezoid fit (seed 20261026, ~6-10 min)...")
fit = mp.trpz_fit(t_ih, f_ih, per, seed_to, durday, d0)
to_ih, dep_ih, big_ih, lit_ih = fit["epoch"], fit["depth"], fit["bigT"], fit["littleT"]
model_ih = fit["model"]
print("IH fit: To=%.9f depth=%.3f ppm bigT=%.3f min littleT=%.3f min chi2(lg)=%.6f"
      % (to_ih, dep_ih * 1e6, big_ih * 1440, lit_ih * 1440, fit["chi2"]))

# ---------------- TEC data file ----------------
a = np.loadtxt(TRPZ)
t_tc, f_tc, m_tc = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
print("TEC data file: n=%d  | t aligned with IH max|dt|=%.3g d, flux max|df|=%.3g"
      % (len(t_tc), np.abs(t_ih - t_tc).max(), np.abs(f_ih - f_tc).max()))


def conv_model_on(t, y, phys):
    """in-house pgmcmc_model convolved trapezoid on grid t (params from phys)."""
    bl = _mt.pgmcmc_ioblk()
    bl.parm.samplen = 15
    bl.parm.cadlen = float(abs(np.median(np.diff(t))))
    bl.parm.fitregion = 4.0
    bl.normlc = y; bl.normts = t
    bl.yData = np.copy(y)
    bl.errData = np.full_like(y, float(np.median(y)))
    phidur = durday / per
    phi = _mt.phaseData(t, per, seed_to)
    bl.sampleit = np.where(np.abs(phi) < phidur * 1.5, bl.parm.samplen, 1)
    bl.fitdata = np.where(np.abs(phi) < phidur * bl.parm.fitregion, True, False)
    bl.fitdata = np.where(np.abs(phi) > 0.25, False, bl.fitdata)
    bl.physvals = np.array(phys)
    bl, err = _mt.pgmcmc_model(bl)
    return bl.modellc


phys_ih = [per, to_ih, dep_ih, big_ih, lit_ih]
m_ih_on_tc = conv_model_on(t_tc, f_tc, phys_ih)   # IH shape on TEC grid
m_ih_on_ih_flux_tc = conv_model_on(t_ih, f_tc, phys_ih)  # IH shape, IH grid


def run(tag, t, f, m, epc):
    g = mp._center_and_geometry(t, f, m, per, epc)
    r = mp._do_shift(t, g["flux_rel"], g["model_rel"], g)
    if not r.get("ok"):
        print("%s: FAILED %r" % (tag, r)); return None
    pri = r["tdepth_ppm"] and r["depsig_ppm"]
    out = dict(tag=tag,
               pri=round(r["sigpri"], 4),
               tdepth_ppm=round(r["tdepth_ppm"], 3),
               depsig_ppm=round(r["depsig_ppm"], 4),
               nintrans=r["nintrans"],
               pool_ntmp=r["pool_ntmp"],
               pool_rms_ppm=round(r["pool_rms"] * 1e6, 3),
               chi2inlow=round(r["chi2inlow"], 3),
               chi2med=round(r["chi2med"], 3),
               prilowtime=round(r["prilowtime"], 7),
               seclowtime=round(r["seclowtime"], 7),
               terlowtime=round(r["terlowtime"], 7),
               sechightime=round(r["sechightime"], 7),
               tstart_d=g["tstart"], tend_d=g["tend"], dur_d=g["duration"])
    print("%s: pri=%8.4f  tdepth=%9.3f ppm  depsig=%8.4f ppm  nintrans=%4d  "
          "pool_n=%5d  pool_rms=%8.3f ppm | chi2inlow=%9.3f chi2med=%8.3f "
          "prlo=%.6g seclo=%.6g  tstart=%.6f tend=%.6f"
          % (tag, out["pri"], out["tdepth_ppm"], out["depsig_ppm"],
             out["nintrans"], out["pool_ntmp"], out["pool_rms_ppm"],
             out["chi2inlow"], out["chi2med"], out["prilowtime"], out["seclowtime"],
             out["tstart_d"], out["tend_d"]))
    return out


resA = run("A  TEC in/TEC out     ", t_tc, f_tc, m_tc, seed_to)
resB = run("B  IH  in/IH  out     ", t_ih, f_ih, model_ih, to_ih)
resC = run("C  TEC in, IH model   ", t_tc, f_tc, m_ih_on_tc, to_ih)
resD = run("D  IH  in, TEC flux   ", t_ih, f_tc, m_ih_on_ih_flux_tc, to_ih)

print()
if resA and resB:
    print("=== gap localization (B - A) ===")
    for k in ("pri", "tdepth_ppm", "depsig_ppm", "nintrans", "pool_ntmp",
              "pool_rms_ppm", "chi2inlow", "chi2med", "prilowtime", "seclowtime"):
        if isinstance(resA[k], (int,)) and k in ("nintrans", "pool_ntmp"):
            print("  %s: A=%s B=%s  (d=%+d)" % (k, resA[k], resB[k], resB[k] - resA[k]))
        else:
            print("  %s: A=%s B=%s  (d=%+.4g)" % (k, resA[k], resB[k],
                                                   float(resB[k]) - float(resA[k])))
