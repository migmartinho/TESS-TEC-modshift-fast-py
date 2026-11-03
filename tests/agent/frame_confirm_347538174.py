#!/usr/bin/env python
"""Confirm the phase-frame hypothesis: patch _phase_c_unit to the C++ frame
([-0.25, 0.75)P) and re-run the in-house DO_SHIFT port on the TEC trpzdfit
datafile.  Expect pri -> 209.7608... (C++ gives 209.7608361940 on this file),
kept -> 7609, pool rms -> 854.75 ppm."""
import sys, os
import numpy as np

REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
sys.path.insert(0, os.path.join(REPO, "inhouse"))
TRPZ = os.path.join(REPO, "runs/archive/tec_chain_15tce_seeded_2026-10-26",
                    "0000000347538174_p1_S14-86_2min/artifacts/spocvet/",
                    "sector14-86/S-1/347538/tess_trpzdfit_0000000347538174_01_1.txt")

import modshift_page as mp

# ---- the C++ frame (modshift.cpp L540-546), verbatim semantics ----
def _phase_cpp_unit(t, period, epoch):
    ph = ((t - epoch) / period) % 1.0
    return np.where(ph > 0.75, ph - 1.0, ph)

mp._phase_c_unit = _phase_cpp_unit     # monkey-patch: stats + TAT split + geometry

a = np.loadtxt(TRPZ)
t, f, m = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
per = 6.802646185857878
epc = 2698.972023362                    # epoch C++ was given

g = mp._center_and_geometry(t, f, m, per, epc)
r = mp._do_shift(t, g["flux_rel"], g["model_rel"], g)
print("C++ frame, in-house port, TEC datafile:")
print("  pri      = %16.10f   (C++ = 209.7608361940)" % r["sigpri"])
print("  sec      = %16.10f   (C++ = 18.7859299027)" % r["sigsec"])
print("  ter      = %16.10f   (C++ =  9.7117204137)" % r["sigter"])
print("  pos      = %16.10f   (C++ =  4.6289449516)" % r["sigpos"])
print("  fred     = %16.10f   (C++ =  2.1907590001)" % r["fred"])
print("  tdepth   = %12.4f ppm (C++ = 16036.4)" % r["tdepth_ppm"])
print("  depsig   = %12.5f ppm (C++ = 76.4509)" % r["depsig_ppm"])
print("  nintrans = %d         (C++ = 125)" % r["nintrans"])
print("  chi2inlow= %.1f       (C++ = 7609 = kept n)" % r["chi2inlow"])
print("  seclo    = %.9f  terlo=%.9f sechigh=%.9f" % (r["seclowtime"], r["terlowtime"], r["sechightime"]))
print("  pool n= %d  pool rms = %.4f ppm (C++ rms = 854.747)" % (r["pool_ntmp"], r["pool_rms"] * 1e6))
