#!/usr/bin/env python
"""Diff the in-house DO_SHIFT port vs the instrumented C++ (dbg copy) on the
identical input (347538174 MED trpzdfit), to localize the 7608 vs 7609 kept
points, the sec-argmin flip, and the pool rms gap (862.24 vs 854.75 ppm).
Read-only; reproduces the in-house path exactly (modshift_page internals)."""
import sys, os
import numpy as np

REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
sys.path.insert(0, os.path.join(REPO, "inhouse"))
DBG = "/tmp/opencode/modshift_asrun"
TRPZ = os.path.join(REPO, "runs/archive/tec_chain_15tce_seeded_2026-10-26/"
                    "0000000347538174_p1_S14-86_2min/artifacts/spocvet/"
                    "sector14-86/S-1/347538/tess_trpzdfit_0000000347538174_01_1.txt")

import modshift_page as mp

a = np.loadtxt(TRPZ)
t, f, m = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
per = 6.802646185857878
epc = 2698.971705940887          # seed_to (epoch passed to case A)
P = per

g = mp._center_and_geometry(t, f, m, per, epc)
flux_rel, model_rel = g["flux_rel"], g["model_rel"]
epoch = g["epoch"]; period = per; dur = g["duration"]
window = 0.02043981

phase = period * mp._phase_c_unit(t, period, epoch)
order = np.argsort(phase)
t, flux_rel, model_rel, phase = (x[order] for x in (t, flux_rel, model_rel, phase))
midti = int(np.argmin(np.abs(phase)))
model_rel = model_rel * mp._scale(flux_rel, model_rel)      # scale 1 (pre-rejection)
resid = flux_rel - model_rel
keep = mp._outlier_keep(resid, phase, window)
t_k, fr_k, mo_k, ph_k = t[keep], flux_rel[keep], model_rel[keep], phase[keep]
n = ph_k.size
midti2 = int(np.argmin(np.abs(ph_k)))
scale2 = float(mp._scale(fr_k, mo_k))
mo_k = mo_k * scale2
resid_k = fr_k - mo_k
print("in-house kept n = %d  (C++ kept = 7609)" % n)
print("in-house scale2 = %.12f  (C++ = 1.002571950000)" % scale2)
print("in-house midti2 = %d phase=%.12f  (C++ midti=1738 phase=0.000003080427)"
      % (midti2, ph_k[midti2]))

startti = endti = 0
halfwidth = 0.5 * dur
sw1 = 0
for j in range(n):
    if sw1 == 0 and ph_k[j] > -halfwidth:
        startti = j - 1; sw1 = 1
    if sw1 == 1 and abs(ph_k[j]) > halfwidth:
        endti = j; sw1 = 2

A2 = np.concatenate([fr_k, fr_k]); B2 = A2 * A2
F2 = fr_k * fr_k; F2 = np.concatenate([F2, F2])
csF = np.concatenate([[0.0], np.cumsum(F2)]); csB = np.concatenate([[0.0], np.cumsum(B2)])
s, e = startti, endti
i = np.arange(n)
S1 = csF[i + max(s, 0)] - csF[i] if s > 0 else 0.0
S3 = csF[i + n] - csF[i + max(e, 0)]
if 0 <= s < e:
    Mseg = mo_k[s:e]; Wseg = e - s
    outC = np.correlate(A2, Mseg, "valid")
    S2 = (csB[i + s + Wseg] - csB[i + s]) - 2.0 * outC[i + s] + float(np.dot(Mseg, Mseg))
elif s < e:
    S2 = np.concatenate([[0.0], B2[:n - 1]])
else:
    S2 = 0.0
rms = np.sqrt(np.maximum(S1 + S2 + S3, 0.0) / n)
rmsmin = float(rms.min())
chi2 = n * rms * rms / (rmsmin * rmsmin)
print("in-house chi2min index: rmsmin=%.10e (C++ rmsmin=8.547470461e-04)" % rmsmin)

# ---- C++ kept set + chi2 ----
ck = np.loadtxt(os.path.join(DBG, "dbg_kept.dat"))     # ph/P, flux(file), model(file*scale2)
cchi2 = np.loadtxt(os.path.join(DBG, "dbg_chi2.dat"))
print("C++ kept n = %d" % len(ck))

# merge on normalized phase: phases are in different frames -> reduce to modulo-1
def mod1(x):
    x = np.mod(x, 1.0)
    return np.where(x > 0.5, x - 1.0, x)          # centered [-0.5,0.5)
ih_ph = mod1(ph_k / period)
ck_ph = mod1(ck[:, 0])
print("phase frames reduced to centered; comparing kept sets by phase...")
# find phase in one but not the other (tol 1e-9)
from bisect import bisect_left


def find_missing(a_sorted, b_set):
    missing = []
    for v in a_sorted:
        if v not in b_set:
            missing.append(v)
    return missing

ih_set = set(np.round(ih_ph, 9).tolist())
ck_set = set(np.round(ck_ph, 9).tolist())
only_c = sorted(ck_set - ih_set)
only_i = sorted(ih_set - ck_set)
print("phases in C++-kept but NOT in-house-kept: %s" % only_c)
print("phases in in-house-kept but NOT C++-kept: %s" % only_i)
for p in only_c + only_i:
    j = int(np.argmin(np.abs(ck_ph - p)))
    i2 = int(np.argmin(np.abs(ih_ph - p)))
    print("  ph=%.9f  C++: flux=%.6e resid=%.6e   IH: flux=%.6e resid=%.6e"
          % (p, ck[j, 1], ck[j, 1] - ck[j, 2],
             fr_k[i2] if p not in only_c else float("nan"),
             resid_k[i2] if p not in only_c else float("nan")))

# ---- chi2 vector around the secondary ----
def around(ph, cchi2_v, lo, hi, k=14):
    idx = np.where((ph >= lo) & (ph <= hi))[0]
    o = np.argsort(cchi2_v[idx])[:k]
    for j in o:
        ii = idx[j]
        yield ph[ii], cchi2_v[ii]

print("\nlowest chi2 in [0.45,0.55] (secondary region), in-house:")
for p, c in sorted(around(ih_ph, chi2, 0.45, 0.55))[:12]:
    print("   ph=%.9f  chi2=%.4f" % (p, c))
print("lowest chi2 in [0.45,0.55] (secondary region), C++:")
for p, c in sorted(around(ck_ph, cchi2, 0.45, 0.55))[:12]:
    print("   ph=%.9f  chi2=%.4f" % (p, c))

# ---- pool membership diff (widthfac=2) ----
# in-house
tstart_p, tend_p = g["tstart"], g["tend"]
# recompute seclo (in-house): argmin of chi2 outside primary wf=4 band (port L297-316)
def inside(pr, a, b):
    return ((a <= pr <= b) or (a - P <= pr <= b - P) or (a + P <= pr <= b + P))
BIG = 1e20
shph = ph_k
prlo = 0.0
outlo = np.full(n, BIG)
for k2 in range(n):
    pr = shph[k2]
    if not inside(pr, 4.0 * tstart_p, 4.0 * tend_p):
        outlo[k2] = chi2[k2]
isec = int(np.argmin(outlo)); seclo = float(shph[isec])
print("\nin-house: tstart=%.9f tend=%.9f seclo=%.9f  (C++ tstart=%.9f tend=%.9f seclo(P)=0.4970006532)"
      % (tstart_p, tend_p, seclo, -0.061417363940 / 1.0, 0.061306708711))
seclo_c = 0.4977006532 * P          # from C++ dbg (seclowtime = 3.38568145 d)
a1 = prlo + 2.0 * tstart_p; b1 = prlo + 2.0 * tend_p


def pool_mask(seclo_):
    a2 = seclo_ + 2.0 * tstart_p; b2 = seclo_ + 2.0 * tend_p
    return (((shph < a1) | (shph > b1)) & ((shph < a1 + P) | (shph > b1 + P)) & ((shph < a1 - P) | (shph > b1 - P)) &
            ((shph < a2) | (shph > b2)) & ((shph < a2 + P) | (shph > b2 + P)) & ((shph < a2 - P) | (shph > b2 - P)))


mask_i = pool_mask(seclo)
mask_c_local = pool_mask(mod1(seclo_c))   # C++ seclo mapped into in-house frame; same physical band
n_i = int(mask_i.sum()); n_c = int(mask_c_local.sum())
rms_i = float(np.sqrt(np.mean(resid_k[mask_i] ** 2)))
rms_c_local = float(np.sqrt(np.mean(resid_k[mask_c_local] ** 2)))
print("in-house pool: n=%d n(sec_I)=%d n(sec_C_band)=%d  rms(sec_I)=%.4f rms(sec_C)=%.4f  (C++ true: n~7058 rms=854.747)"
      % (n_i, n_c, n_c_local, rms_i * 1e6, rms_c_local * 1e6))
# which points swap between the two masks?
swap = mask_i ^ mask_c_local
print("swapped points (in one pool not the other): %d" % int(swap.sum()))
for p, r, mi, mc in zip(shph, resid_k, mask_i, mask_c_local):
    if mi != mc:
        print("   ph=%.9f  resid=%.4f ppm  in_pool(sec_I)=%d  in_pool(sec_C)=%d"
              % (p / P, r * 1e6, mi, mc))
