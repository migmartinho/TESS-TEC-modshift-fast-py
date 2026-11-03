#!/usr/bin/env python
"""Per-point outlier-rejection diff: in-house _outlier_keep vs C++ (dbg copy).

Same input (347538174 MED trpzdfit), epoch = fitted To (matching C++).
Joins the two accept/reject tables on TIME (frame-independent) and prints
every point whose flag, neighborhood count, or local median differs."""
import sys, os
import numpy as np
import math

REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
sys.path.insert(0, os.path.join(REPO, "inhouse"))
TRPZ = os.path.join(REPO, "runs/archive/tec_chain_15tce_seeded_2026-10-26",
                    "0000000347538174_p1_S14-86_2min/artifacts/spocvet/",
                    "sector14-86/S-1/347538/tess_trpzdfit_0000000347538174_01_1.txt")
REJC = "/tmp/opencode/modshift_asrun/rej_all.txt"

import modshift_page as mp

# C++ frame convention (modshift.cpp L540-546): [−0.25P, 0.75P)
def _phase_cpp_unit(t, period, epoch):
    ph = ((t - epoch) / period) % 1.0
    return np.where(ph > 0.75, ph - 1.0, ph)
mp._phase_c_unit = _phase_cpp_unit

a = np.loadtxt(TRPZ)
t, f, m = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
per = 6.802646185857878
epc = 2698.972023362                    # fitted To, same epoch C++ was given
window = 0.02043981
n = t.size

flux_rel = f - 1.0                      # baseflux = MODE(model) = 1.0
model_rel = (m - 1.0) * float(mp._scale(f - 1.0, m - 1.0))     # scale1 (pre-rejection)
resid = flux_rel - model_rel

phase = per * mp._phase_c_unit(t, per, epc)          # centred frame
order = np.argsort(phase)
t_s, ph_s, r_s = t[order], phase[order], resid[order]

lo = np.searchsorted(ph_s, ph_s - window)            # half-open [ph-w, ph+w)
hi = np.searchsorted(ph_s, ph_s + window)
med_i = np.array([np.median(r_s[lo[i]:hi[i]]) for i in range(n)])
k_i = hi - lo

sigma = 1.4826 * mp._mad(resid)
thr = math.sqrt(2.0) * mp._inverfc(1.0 / n) * sigma
dev_i = np.abs(r_s - med_i)
rej_i = dev_i > thr
rows = [(int(rej_i[i]), int(k_i[i]), float(med_i[i]), float(dev_i[i])) for i in range(n)]
rej_map = dict(zip(t_s.tolist(), rows))
ih_removed = int(rej_i.sum())
print("in-house: removed=%d  thr=%.12e  sigma=%.12e" % (ih_removed, thr, sigma))

# ---- C++ table (last REJSTART ndat=7908 block) ----
lines = open(REJC).read().splitlines()
start = max(i for i, l in enumerate(lines) if l.startswith("REJSTART"))
cmap = {}
cpp_removed = 0
thr_c = None
for l in lines[start + 1:]:
    if not l.startswith("REJ "):
        continue
    p = l.split()
    flag = int(p[1]); tt = float(p[2].split("=")[1])
    k = int(p[4].split("=")[1]); med = float(p[5].split("=")[1])
    dev = float(p[7].split("=")[1]); thr_c = float(p[8].split("=")[1])
    cmap[tt] = (flag, k, med, dev)
    cpp_removed += flag
print("C++:      removed=%d  thr=%.12e" % (cpp_removed, thr_c))

only_c = [tt for tt in cmap if tt not in rej_map]
only_i = [tt for tt in rej_map if tt not in cmap]
print("time keys: only-C++=%d only-IH=%d (expect 0/0)" % (len(only_c), len(only_i)))

diff = []
for tt, (fi, ki, mdi, devi) in sorted(rej_map.items()):
    fc, kc, mc, dc = cmap[tt]
    if fi != fc:
        diff.append((tt, "FLAG", fi, fc))
    if abs(fi - fc) == 0 and (ki != kc or abs(mdi - mc) > 1e-15):
        diff.append((tt, "NBH/med", (ki, mdi), (kc, mc)))
print("\npoints that differ in flag or neighborhood:")
for tt, kind, vi, vc in diff:
    i = int(np.argmin(np.abs(t_s - tt)))
    ph = ph_s[i] / per
    print("  t=%.6f  ph(P,centred)=%.6f  %s  IH=%r  C++=%r" % (tt, ph, kind, vi, vc))
