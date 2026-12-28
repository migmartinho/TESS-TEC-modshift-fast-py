# Probe: does the C++ vacuous "+period" secondary clause explain the
# 219777401 med pos discrepancy (TEC sechigh=0.65256 vs in-house 0.49614)?
#
# C++ (code/modshift.cpp L744-810):
#   sec band for ter/pos/pool is centred on seclowtime with widthfac 4/6/2;
#   its "+period" clause is written  (<A+P || >B)+period  -- a C-precedence
#   tautology (always true) -- so C++ excludes only the base and -period
#   copies of the secondary band.  In-house implements all three copies.
#   If TEC's chosen pos/ter phase sits inside the +period copy of the
#   secondary band, that asymmetry is the carrier.
import sys
sys.path.insert(0, "tests/agent"); sys.path.insert(0, "inhouse")
import glob
import json
import numpy as np
from scipy.optimize import least_squares
import s1_flux_parity_427240420 as b  # noqa:  reuse loader only

RUN = "runs/analysis/tec_chain_sme50_20261029/tec/0000000219777401_p1_S14-86_2min"
TIC = "0000000219777401"
fmed = glob.glob(RUN + "/spocvet/sector14-86/S-1/*/%s*01_1*.txt" %
                 ("tess_trpzdfit_" + TIC))[0]
tt, ff, mm = b._load_tess(fmed)

# period: from the in-house run (TCE period, both engines agree)
sj = json.load(open("/tmp/opencode/sme_batch/workdir_midtifix/"
                    "0000000219777401_S14-86_2min/"
                    "modshift_0000000219777401_01_S14-86_2min_alt.stats.json"))
per_full = float(sj["period_days"])
per6 = float("%.6f" % per_full)
print("period = %.12f  -> 6dec %s" % (per_full, per6))

# chain's med To from the curve (To is flat to ~1e-6; we only need the bin)
it = np.abs(mm) > 1e-9
def trap(t, to, depth, bigT, littleT, per):
    z = np.abs(((t - to) % per) / per)
    z = np.minimum(z, 1 - z) * per
    out = np.zeros_like(z)
    out[z <= littleT / 2] = depth
    sh = (z > littleT / 2) & (z <= bigT / 2)
    out[sh] = depth * (1 - (z[sh] - littleT / 2) / ((bigT - littleT) / 2))
    return out
sol = least_squares(lambda p: trap(tt[it], *p, per_full) + mm[it],
                    [float(tt[int(np.argmin(mm))]), 0.1, 0.1, 0.04],
                    bounds=([tt.min() + 1, 1e-3, 1e-3, 1e-3],
                            [tt.max() - 1, 1.0, 0.5, 0.5]))
to_chain = float(sol.x[0])
print("curve-fit chain med To = %.9f -> '{:f}' = %s (cost %.2e)" %
      (to_chain, to_chain, 0.5 * np.sum(sol.fun**2)))

from math import sqrt, log, exp, erfc

def INVERFC(p):
    if p <= 0.0: return 100.0
    if p >= 2.0: return -100.0
    pp = p if p < 1.0 else 2.0 - p
    tv = sqrt(-2.0 * log(pp / 2.0))
    x = -0.70711 * ((2.30753 + tv * 0.27061) /
                    (1.0 + tv * (0.99229 + tv * 0.04481)) - tv)
    for _ in range(2):
        err = erfc(x) - pp
        x += err / ((2.0 / sqrt(np.pi)) * exp(-x * x) - x * err)
    return x

def MODSCALE(fl, mo):
    ms = mt = 1.0; dinc = 1.0; sw = 0
    rms_ = float(np.sqrt(np.mean((fl - ms * mo)**2)))
    while dinc > 1e-8:
        if sw == 0: mt = ms + dinc
        elif sw == 1: mt = ms - dinc
        r = float(np.sqrt(np.mean((fl - mt * mo)**2)))
        if r < rms_:
            ms, rms_ = mt, r
            sw = -1 if sw == 0 else 0
        else:
            mt = ms - dinc if sw == 0 else ms + dinc
        sw += 1
        if sw == 2: dinc /= 10.0; sw = 0
    return ms

# ---------------- phase frame (C++ main) ----------------
t, f, m = tt.copy(), ff.copy(), mm.copy()
ep = to_chain
while ep > t.min():
    ep -= per6
phase = per6 * ((t - ep) / per6 - np.floor((t - ep) / per6))
phase[phase > 0.75 * per6] -= per6
o = np.argsort(phase, kind="stable")
t, f, m, phase = t[o], f[o], m[o], phase[o]
n0 = t.size
baseflux = float(np.median(m))
fr, mr = f - baseflux, m - baseflux

# ---------------- C++ MAIN gate (stride-2 + mirror) ----------------
sw1 = 0; i = 0; tstart = tend = 0.0
while i < n0 and sw1 < 2:
    if sw1 == 0 and m[i] != baseflux:
        tstart = phase[i]; sw1 = 1
    elif sw1 == 1 and m[i] == baseflux:
        tend = phase[i - 1]; sw1 = 2
    i += 2
if tstart > 0: tstart = -tend
if tend < 0: tend = -tstart
print("C++ gate: tstart=%+.6fP tend=%+.6fP" % (tstart / per6, tend / per6))

# ---------------- DO_SHIFT up to chi2 (identical machinery) ---------------
midti = int(np.argmin(np.abs(phase)))
s1 = MODSCALE(fr, mr); mr = mr * s1
resid = fr - mr
sigma = 1.4826 * float(np.median(np.abs(resid - np.median(resid))))
sigreject = sqrt(2) * INVERFC(1.0 / n0)
w = 0.02043981
lo = np.searchsorted(phase, phase - w, side="left")
hi = np.searchsorted(phase, phase + w, side="left")
local = np.array([float(np.median(resid[lo[k]:hi[k]])) for k in range(n0)])
rem = np.abs(resid - local) > sigreject * sigma
t, fr, mr, phase = t[~rem], fr[~rem], mr[~rem], phase[~rem]
n = t.size
midti = min(midti - int(rem.sum()), n - 1)
s2 = MODSCALE(fr, mr); mr = mr * s2
tdepth = float(mr[midti])
i_ = np.arange(n)
shph = phase[(i_ + midti) % n]

hw = 0.5 * (tend - tstart)
sw_ = 0; s_ = e_ = 0
for j in range(n):
    if sw_ == 0 and phase[j] > -hw: s_ = j - 1; sw_ = 1
    if sw_ == 1 and abs(phase[j]) > hw: e_ = j; sw_ = 2
F2 = np.concatenate([fr * fr, fr * fr])
csF = np.concatenate([[0.0], np.cumsum(F2)])
S1 = csF[i_ + max(s_, 0)] - csF[i_]
S3 = csF[i_ + n] - csF[i_ + max(e_, 0)]
Mseg = mr[s_:e_]; Wseg = e_ - s_
outC = np.correlate(np.concatenate([fr, fr]), Mseg, "valid")
S2 = (csF[i_ + s_ + Wseg] - csF[i_ + s_]) - 2.0 * outC[i_ + s_] + float(Mseg @ Mseg)
rms = np.sqrt(np.maximum(S1 + S2 + S3, 0.0) / n)
rmsmin0 = float(rms.min())
chi2 = n * rms * rms / (rmsmin0 * rmsmin0)
nintrans = int(np.sum((shph > tstart) & (shph < tend)))
print("nintrans=%d  tdepth=%.1f ppm" % (nintrans, tdepth * 1e6))

# ---------------- sec/ter/pos with PARAMETRISED sec-band copies -----------
# band_in(a, A, B, mode): inside [A,B] with the C++ copy set.
#   mode "all":  base, +P, -P        (in-house today; C++ "intended")
#   mode "c++":  base, -P only       (C++ actual: +P clause is (||)+period)
def band_mask(A, B, mode):
    base = (shph < A) | (shph > B)
    if mode == "all":
        return base & ((shph < A + per6) | (shph > B + per6)) & ((shph < A - per6) | (shph > B - per6))
    return base & ((shph < A - per6) | (shph > B - per6))

for mode, lbl in (("all", "IH  (sec band: base,+P,-P)"),
                  ("c++", "C++ (sec band: base,-P only)")):
    # -- sec (L749-782): outside 4x band centred on 0 (all copies well-formed)
    pri4 = band_mask(4 * tstart, 4 * tend, "all")
    in_p = ~pri4
    chi2inlow = float(chi2[in_p].min())
    prlo = float(shph[int(np.where(in_p)[0][np.argmin(chi2[in_p])])])
    off_prisec_base = band_mask(4 * tstart, 4 * tend, "all")
    sec_pool = off_prisec_base
    chi2outlow = float(chi2[sec_pool].min())
    seclo = float(shph[int(np.where(sec_pool)[0][np.argmin(chi2[sec_pool])])])
    # -- ter (L784-795): argmin outside pri(4x @prlo) & sec(4x @seclo)
    ter_pool = band_mask(prlo + 4 * tstart, prlo + 4 * tend, "all") & \
               band_mask(seclo + 4 * tstart, seclo + 4 * tend, mode)
    chi2terlow = float(chi2[ter_pool].min())
    terlo = float(shph[int(np.where(ter_pool)[0][np.argmin(chi2[ter_pool])])])
    # -- pos (L798-809): argmax outside pri(6x @prlo) & sec(6x @seclo)
    pos_pool = band_mask(prlo + 6 * tstart, prlo + 6 * tend, "all") & \
               band_mask(seclo + 6 * tstart, seclo + 6 * tend, mode)
    chiouthigh = float(chi2[pos_pool].max())
    sechigh = float(shph[int(np.where(pos_pool)[0][np.argmax(chi2[pos_pool])])])
    # -- chi2med pool (L811-825): 2x @prlo (all) & 2x @seclo (variant),
    #    shrink wf until >=0.1*ndat
    wf = 2.0
    while True:
        pool = band_mask(prlo + wf * tstart, prlo + wf * tend, "all") & \
               band_mask(seclo + wf * tstart, seclo + wf * tend, mode)
        if int(pool.sum()) >= 0.1 * n:
            break
        wf -= 0.01
    chi2med = float(np.median(chi2[pool]))
    # -- depsig (L834-843): pool rms / sqrt(nintrans), same selection
    respool = (fr - mr)[(i_ + midti) % n]
    rms_oot = float(np.sqrt(np.mean(respool[pool]**2)))
    depsig = rms_oot / sqrt(nintrans)
    den = chi2inlow - chi2med
    sig = lambda c: -tdepth * (c - chi2med) / den / depsig
    print("\n[%s]" % lbl)
    print("  seclo=%+.6f  terlo=%+.6f  sechigh=%+.6f  (P units)" %
          (seclo / per6, terlo / per6, sechigh / per6))
    print("  sigpri=%.4f sigsec=%.4f sigter=%.4f sigpos=%.4f  depsig=%.4f ppm" %
          (sig(chi2inlow), sig(chi2outlow), sig(chi2terlow), sig(chiouthigh),
           depsig * 1e6))

print("\nPUBLISHED med : sec=4.88557 ter=4.64553 pos=4.04336   "
      "phases seclo=-0.235876 terlo=+0.552853 sechigh=+0.652564")
print("IN-HOUSE  med : sec=4.98341 ter=4.74389 pos=2.13489   "
      "phases seclo=-0.235876 terlo=+0.552853 sechigh=+0.496141")
