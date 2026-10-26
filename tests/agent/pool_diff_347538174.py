#!/usr/bin/env python
"""Pool-membership diff for 347538174 (C++-frame, kept sets now identical).

Replicates both pool-multiset constructions over the C++ kept array:
  C++   : { resid[j] : phase[j] outside bands }
  in-hs : { resid[i] : phase[(i+midti)%n] outside bands }
and compares against C++'s dumped POOLM list (ground truth).
"""
import numpy as np

K = "/tmp/opencode/modshift_asrun"
per = 6.802646185857878
P = per

# C++ kept array (post-rejection, post-scale2), phase-sorted (C++ frame)
# NOTE: col0 = data[i].phase/period (periods!) -> convert to days
ck = np.loadtxt("%s/dbg_kept.dat" % K)          # ph(P), flux(file), model(file*s1*s2)
ph = ck[:, 0] * P; flux = ck[:, 1]; model = ck[:, 2]
resid = flux - model
n = len(ph)
midti = 1738
prlo = 0.000003080427; seclo = 3.385681450202
tstart = -0.061417363940; tend = 0.061306708711
wf = 2.0

def outside_band(p):
    for center, a, b in ((prlo, wf * tstart, wf * tend), (seclo, wf * tstart, wf * tend)):
        for c in (center, center + P, center - P):
            if a <= p <= b:
                return False
    return True

bands = [[prlo + wf * tstart, prlo + wf * tend], [seclo + wf * tstart, seclo + wf * tend]]
print("bands (days):", bands)

def outmask(phs):
    m = np.ones(len(phs), bool)
    for a, b in bands:
        for c in (0.0, P, -P):
            m &= ~((phs >= a + c) & (phs <= b + c))
    return m

cpp_mask = outmask(ph)                      # resid[j] where phase[j] outside
ih_mask = outmask(np.roll(ph, -midti))      # resid[i] where phase[i+midti] outside

cpp_pool = resid[cpp_mask]
ih_pool = resid[ih_mask]
print("C++  pool: n=%d  rms=%.4f ppm" % (cpp_pool.size, np.sqrt(np.mean(cpp_pool ** 2)) * 1e6))
print("IH   pool: n=%d  rms=%.4f ppm" % (ih_pool.size, np.sqrt(np.mean(ih_pool ** 2)) * 1e6))

# C++ ground-truth pool from POOLM dump
lines = open("%s/pools.txt" % K).read().splitlines()
start = max(i for i, l in enumerate(lines) if l.startswith("POOLSTART"))
gt = {}
for l in lines[start + 1:]:
    if not l.startswith("POOLM"):
        continue
    p = dict(kv.split("=") for kv in l.split()[1:])
    tt = float(p["t"]); r = float(p["flux"]) - float(p["model"])
    gt[tt] = r
print("C++ GT pool: n=%d  rms=%.4f ppm" % (len(gt), np.sqrt(np.mean(np.array(list(gt.values())) ** 2)) * 1e6))

# compare GT vs my C++-replica and vs IH replica (by time)
t_arr = None
# recover times: the kept points' times are not in dbg_kept.dat; use residual matching is fragile instead.
# Compare the two multisets value-count-wise
def signature(v, tol=1e-12):
    s, counts = np.unique(np.round(v, 12), return_counts=True)
    return dict(zip(s.tolist(), counts.tolist()))
sc, si = signature(cpp_pool), signature(ih_pool)
diff = {k: (sc.get(k, 0), si.get(k, 0)) for k in set(sc) | set(si) if sc.get(k, 0) != si.get(k, 0)}
print("value-count differences (value: C++count vs IHcount): %d distinct values" % len(diff))
tot_removed_c = sum(v for k, (v, w) in diff.items() if v > w)
tot_added_c = sum(w for k, (v, w) in diff.items() if w > v)
print("  |multiset| C%% = %d, IH = %d; net moves C->0: %d, 0->IH: %d" %
      (cpp_pool.size, ih_pool.size, tot_removed_c, tot_added_c))
top = sorted(diff.items(), key=lambda kv: -abs(kv[1][0] - kv[1][1]))[:10]
for v, (a, b) in top:
    print("   resid=%.5f ppm  C++%d  IH%d" % (v * 1e6, a, b))
