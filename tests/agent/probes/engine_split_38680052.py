#!/usr/bin/env python
"""Engine-vs-fit split for 38680052 MED: run the (now-fixed) in-house DO_SHIFT
on the TEC trpzdfit datafile.  If it reproduces TEC's row, the residual gap is
the fit basin; if not, an engine difference remains."""
import sys, os
import numpy as np
REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
sys.path.insert(0, os.path.join(REPO, "inhouse"))
TRPZ = (REPO + "/runs/archive/tec_chain_15tce_seeded_2026-10-26/0000000038680052_p1_S1-69_2min/"
        "artifacts/spocvet/sector1-69/S-1/38680/"
        "tess_trpzdfit_0000000038680052_01_2.txt")

import json
ihfit = json.load(open(REPO + "/runs/archive/inhouse_15tce_2026-10-26_seedfix/"
                       "0000000038680052_S1-69_2min/"
                       "modshift_0000000038680052_01_S1-69_2min_med.stats.json"))
per = float(ihfit["period_days"]); epc = float(ihfit["epoch_days"])
print("in-house fit: period=%r epoch=%r" % (per, epc))

a = np.loadtxt(TRPZ)
t, f, m = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
print("n=%d  span=%.2f d" % (len(t), t.max() - t.min()))

import modshift_page as mp
g = mp._center_and_geometry(t, f, m, per, epc)

# full statistics path (do_shift + tat + oe + dmm, as the driver does)
r = mp._do_shift(t, g["flux_rel"], g["model_rel"], g)
tat = mp._tat(t, g["flux_rel"], g["model_rel"], g)
oe = mp._oe(t, g["flux_rel"], g["model_rel"], g)
dmm = mp._dmm(t, g["flux_rel"], g["model_rel"], g)
shape = float(np.ptp([v for v in r["conv_ppm"] if np.isfinite(v)]) / (abs(r["conv_ppm"]).max() + 1e-30))
print("in-house fixed engine, TEC datafile, 38680052 med:")
print("  pri  %14.9f  (TEC 243.6952174307)" % r["sigpri"])
print("  sec  %14.9f  (TEC   2.9892139669)" % r["sigsec"])
print("  ter  %14.9f  (TEC   2.8127154028)" % r["sigter"])
print("  pos  %14.9f  (TEC   4.7425742590)" % r["sigpos"])
print("  oe   %14.9f  (TEC   7.2154208825)" % oe["sigoe"])
print("  dmm  %14.9f  (TEC   1.0255100329)" % dmm)
print("  fred %14.9f  (TEC   1.7281400085)" % r["fred"])
print("  siglr %10.7f (TEC 0.7393119794)" % tat["siglr"])
print("  depsig %.4f ppm (TEC 423.3880 ppm); tdepth %.3f ppm; nintrans %d"
      % (r["depsig_ppm"], r["tdepth_ppm"], r["nintrans"]))
