#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
modshift_page.py
================
Portable, self-contained generator for the **model-shift report page** that the
TESS-ExoClass (TEC) pipeline embeds in its PDF report.

The page (exactly as TEC renders it, cf. modshift.cpp PLOT L902-1217) contains:
  1. A statistics table (top):
       Pri  Sec  Ter  Pos  FA1  FA2  FRed |
       Pri-Ter  Pri-Pos  Sec-Ter  Sec-Pos  Odd-Evn  DMM  Shape  TAT
     values colored red when "flagged", black otherwise.
  2. Full-phase panel: detrended data points + binned curve + model,
     spanning a little more than one phase.
  3. Full-phase panel WITHOUT the raw points: the average of the
     phase-folded light curve (rolling median) + 0 line and the
     +/- FA1*depsig lines.
  4. Zoom row:  Primary | Odd | Even
  5. Zoom row:  Secondary | Tertiary | Positive
     (each = binned data with error bars + the transit model scaled to that
      event's depth and centered on that event)

Implemented with numpy+matplotlib only (no C++ binary, no gnuplot, no ghostscript).
The numerical core is a faithful port of model-shift (code/modshift.cpp):
DO_SHIFT, TAT, OE, DMM, model scaling, MAD outlier rejection, INVERFC, binning.

Required inputs (pipeline agnostic)
-----------------------------------
  time      1-D array, days
  flux      1-D array, detrended relative flux (baseline ~ 1.0)
  model     1-D array, transit model (baseline ~ 1.0)   -- OR --
            depth_ppm (ppm) + duration_days (days) to synthesize a trapezoid
  period    period, days
  epoch     transit mid-time, days (same reference as time)

Run  python modshift_page.py --demo  for a synthetic example.
"""

import argparse
import math
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import ticker

# The transit light-curve model: a faithful, dependency-free re-host of the
# transitleastsquares (TESS SPOC / TEC) model, i.e. the flat-bottomed,
# limb-darkened light curve TEC/SPOC fits and draws (see tlc_model.py header).
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import tlc_model


# ============================================================================
#  Low-level numerical helpers (faithful ports from modshift.cpp)
# ============================================================================
def _inverfc(p):
    """INVERFC (L1278): solve erfc(x)=p."""
    if p >= 2.0:
        return -100.0
    if p <= 0.0:
        return 100.0
    pp = p if p < 1.0 else 2.0 - p
    t = math.sqrt(-2.0 * math.log(pp / 2.0))
    x = -0.70711 * ((2.30753 + t * 0.27061) / (1.0 + t * (0.99229 + t * 0.04481)) - t)
    for _ in range(2):
        err = math.erfc(x) - pp
        x += err / (1.12837916709551257 * math.exp(-x * x) - x * err)
    return x if p < 1.0 else -x


def _mad(x):
    med = np.median(x)
    return float(np.median(np.abs(x - med)))


def _mode(x):
    x = np.asarray(x)
    vals, counts = np.unique(x, return_counts=True)
    return float(vals[np.argmax(counts)])


def _phase_c_unit(t, period, epoch):
    """Centered phase in [-0.5, 0.5) with 0 at the epoch."""
    ph = ((t - epoch) / period) % 1.0
    return np.where(ph > 0.5, ph - 1.0, ph)


def _scale(flux_rel, model_rel):
    """MODSCALE (L471): RMS-optimal scale  argmin_s sum((flux - s*model)^2)
    = sum(flux*model)/sum(model^2), where flux/model sit in the SAME
    zero-baseline representation as the C++ (model normalised to its own
    out-of-transit level via baseflux = MODE(model), flux offset by that
    same baseflux -- NOT by the flux median; a different flux offset
    biases the numerator by  offset*sum(model), a ~3% scale error here).
    The closed form equals the C++'s search to its 1e-8 convergence."""
    fx = np.asarray(flux_rel, float); mo = np.asarray(model_rel, float)
    den = float(np.sum(mo * mo))
    if den <= 0.0:
        return 1.0
    return float(np.sum(fx * mo) / den)


def _outlier_keep(resid, phase, window):
    """Per-point local-median MAD rejection (DO_SHIFT L604-651). phase/window in same units."""
    n = resid.size
    if n < 3:
        return np.ones(n, dtype=bool)
    sigma = 1.4826 * _mad(resid)
    if sigma <= 0.0:
        return np.ones(n, dtype=bool)
    sigreject = math.sqrt(2.0) * _inverfc(1.0 / n)
    order = np.argsort(phase)
    resid_s = resid[order]; phase_s = phase[order]
    lo = np.searchsorted(phase_s, phase_s - window)
    hi = np.searchsorted(phase_s, phase_s + window)

    def _loc(i):
        seg = resid_s[lo[i]:hi[i]]
        return float(np.median(seg)) if seg.size else float(resid_s[i])

    local = np.array([_loc(i) for i in range(n)])
    keep_s = np.abs(resid_s - local) <= sigreject * sigma
    keep = np.empty(n, dtype=bool)
    keep[order] = keep_s
    return keep


# ============================================================================
#  Geometry (main L179-234).  All returned phase quantities are in DAYS.
# ============================================================================
def _center_and_geometry(t, flux, model, period, epoch):
    t = np.asarray(t, float); flux = np.asarray(flux, float); model = np.asarray(model, float)
    # C++ MAIN L165-167: the epoch is stepped back by whole periods until it
    # does not precede the first data point.  This does not move any transit
    # relative to phase 0, but it DEFINES THE ODD/EVEN PARITY of the OE
    # subtest ("odd" = the transit riding the normalized epoch), so it must
    # be reproduced to keep the engine's odd/even depths aligned with the
    # C++ output.
    nstep = math.ceil((float(epoch) - float(np.min(t))) / period)
    if nstep > 0:
        epoch = float(epoch) - nstep * period
    baseflux = _mode(model)                                 # L182
    model_rel = model - baseflux
    # C++ reads flux and model on the SAME zero baseline -- the model's own
    # out-of-transit level (baseflux = MODE(model), so model oot == 0.0 and
    # flux oot keeps its offset, e.g. +56ppm here).  MODSCALE then computes
    # sum(flux*model)/sum(model^2) on THOSE values; offsetting the flux by
    # anything else (e.g. the flux median) biases the numerator by
    # offset*sum(model) -- a ~3% scale error corrupting tdepth, the TAT/OE
    # depth tests and FRed.  Display re-centres on the OOT median in _render.
    flux_ref = float(baseflux)
    flux_rel = flux - flux_ref
    oot = np.abs(model_rel) < 1e-12

    phase_d = period * _phase_c_unit(t, period, epoch)      # DAYS, [-0.5P,0.5P)
    cadence = float(np.median(np.diff(t))) if t.size > 1 else 0.0
    dev = np.abs(model_rel) > 1e-12

    if int(np.sum(dev)) > 1:                                 # L193
        # C++ (MAIN L195-228) takes the FIRST/LAST deviating point in PHASE
        # order -- i.e. from the single transit that surrounds phase 0 in
        # its phase frame.  (Taking them in TIME order can land on a
        # different transit, whose sample grid shifts tstart/tend by up to
        # a cadence -- ~18 in-transit points for the nintrans count.)
        dev_ph = phase_d[np.where(dev)[0]]
        near = np.abs(dev_ph) < 0.25 * period
        dev_ph = dev_ph[near] if near.any() else dev_ph
        tstart = float(dev_ph.min()); tend = float(dev_ph.max())
        if tstart > 0:
            tstart = -tend
        if tend < 0:
            tend = -tstart
        duration = tend - tstart
    else:                                                    # L224-228
        half = 0.0208333
        tstart, tend, duration = -half, half, 2 * half

    mid_all = int(np.argmin(np.abs(phase_d)))
    fullmoddepth = float(model_rel[mid_all])                 # SIGNED (L234 uses fabs)

    return dict(t=t, flux_rel=flux_rel, model_rel=model_rel, baseflux=baseflux,
                flux_ref=flux_ref, period=period, epoch=epoch,
                tstart=tstart, tend=tend, duration=duration,
                fullmoddepth=fullmoddepth, cadence=cadence)


# ============================================================================
#  DO_SHIFT (L529-897)
# ============================================================================
def _do_shift(t, flux_rel, model_rel, geom):
    period = geom["period"]; epoch = geom["epoch"]; dur = geom["duration"]
    window = max(geom["cadence"], dur / 200.0)               # days
    R = {"ok": False}
    t = np.asarray(t, float); flux_rel = np.asarray(flux_rel, float); model_rel = np.asarray(model_rel, float)
    if t.size < 3 or dur <= 0:
        return R

    # phase + sort (L540-549)  [phase in DAYS]
    phase = period * _phase_c_unit(t, period, epoch)
    order = np.argsort(phase)
    t = t[order]; flux_rel = flux_rel[order]; model_rel = model_rel[order]; phase = phase[order]

    midti = int(np.argmin(np.abs(phase)))                    # L551-560
    if not np.any(np.abs(model_rel) > 1e-10):                # L562-583 no in-transit model
        R.update(ok=True, kept_phase=phase, kept_flux=flux_rel, kept_model=model_rel)
        return R

    model_rel = model_rel * _scale(flux_rel, model_rel)      # L586-596
    resid = flux_rel - model_rel
    keep = _outlier_keep(resid, phase, window)               # L604-651
    t = t[keep]; flux_rel = flux_rel[keep]; model_rel = model_rel[keep]; phase = phase[keep]
    n = phase.size
    if n < 2:
        return R
    midti = int(np.argmin(np.abs(phase)))
    model_rel = model_rel * _scale(flux_rel, model_rel)      # L653-662

    tdepth = float(model_rel[midti])                          # L667 (baseflux=0 rel.)
    halfwidth = 0.5 * dur                                     # days

    # transit start/end indices (C++ L683-700): a SINGLE gated scan in
    # ascending phase -- startti is the point just before phase crosses
    # -halfwidth, and endti is the FIRST point AFTER that with |phase| >
    # halfwidth (the egress edge).  Scanning endti from index 0 instead
    # picks the head of the array (phase head) and collapses the window to 1.
    startti = endti = 0
    sw1 = 0
    for j in range(n):
        if sw1 == 0 and phase[j] > -halfwidth:
            startti = max(0, j - 1)
            sw1 = 1
        if sw1 == 1 and abs(phase[j]) > halfwidth:
            endti = j
            sw1 = 2
    if endti <= startti:
        startti, endti = midti, min(n, midti + 1)
    W = max(1, endti - startti)

    # ---- vectorized shift permutation (L702-726) ----
    A2 = np.concatenate([flux_rel, flux_rel])                # len 2n
    B2 = A2 * A2
    F2 = flux_rel * flux_rel
    F2 = np.concatenate([F2, F2])                            # flat = (flux-baseflux)^2, len 2n
    Mseg = model_rel[startti:endti]

    csF = np.concatenate([[0.0], np.cumsum(F2)])             # len 2n+1
    csB = np.concatenate([[0.0], np.cumsum(B2)])
    outC = np.correlate(A2, Mseg, "valid")                   # outC[k]=sum A2[k+m]*Mseg[m]

    i = np.arange(n)
    before = csF[i + startti] - csF[i]
    after = csF[i + n] - csF[i + endti]
    q = csB[i + startti + W] - csB[i + startti]
    cross = outC[i + startti]
    Rconst = W * float(np.dot(Mseg, Mseg))
    middle = q - 2.0 * cross + Rconst
    rms = np.sqrt(np.maximum(before + middle + after, 0.0) / n)
    rmsmin = float(rms.min())

    chi2 = n * rms * rms / (rmsmin * rmsmin)                 # L733-741
    shph = phase[(np.arange(n) + midti) % n]                 # data[midti+i].phase (days)
    nintrans = int(np.sum((shph > geom["tstart"]) & (shph < geom["tend"])))
    if nintrans == 0:
        nintrans = max(1, W)
        R.update(ok=True, kept_phase=phase, kept_flux=flux_rel, kept_model=model_rel)
        return R

    P = period
    tstart_p = geom["tstart"]; tend_p = geom["tend"]
    wf = 4.0

    def inside(pr, a, b):
        return ((a <= pr <= b) or (a - P <= pr <= b - P) or (a + P <= pr <= b + P))

    BIG = 1e20
    inlo = np.full(n, BIG); outlo = np.full(n, BIG)
    for k in range(n):
        pr = shph[k]
        if not inside(pr, wf * tstart_p, wf * tend_p):
            outlo[k] = chi2[k]
        else:
            inlo[k] = chi2[k]

    if inlo.min() < BIG:
        ipri = int(np.argmin(inlo)); chi2inlow = float(inlo.min()); prlo = float(shph[ipri])
    else:
        ipri = -1; chi2inlow = BIG; prlo = -2.0 * P
    if outlo.min() < BIG:
        isec = int(np.argmin(outlo)); chi2outlow = float(outlo.min()); seclo = float(shph[isec])
    else:
        isec = -1; chi2outlow = BIG; seclo = -2.0 * P
    if isec == -1:                                           # L772 fallback
        cand = np.where((shph > 0.4 * P) & (shph < 0.6 * P))[0]
        if cand.size:
            isec = int(cand[np.argmin(chi2[cand])]); chi2outlow = float(chi2[isec]); seclo = float(shph[isec])

    # Tertiary (L784-795) and positive peak (L798-809): best chi2 point
    # OUTSIDE the widened windows around primary AND secondary.  The C++
    # windows are  centre + widthfac*half-width  (NOT widthfac*(centre +
    # half-width) -- scaling the centre would move the excluded region to a
    # wrong phase and let the tertiary re-land on the secondary).  C++ uses
    # widthfac = 4 for the tertiary and widthfac = 6 for the positive peak.
    def off_prisec(pr, wf_):
        return (not inside(pr, prlo + wf_ * tstart_p, prlo + wf_ * tend_p) and
                not inside(pr, seclo + wf_ * tstart_p, seclo + wf_ * tend_p))

    terbest = BIG; ter_ph = -2.0 * P                          # tertiary (L784-795)
    for k in range(n):
        pr = shph[k]
        if off_prisec(pr, 4.0) and chi2[k] < terbest:
            terbest = chi2[k]; ter_ph = pr
    chi2terlow = terbest

    chiouthigh = -BIG; sechigh = -2.0 * P                     # positive peak (L798-809)
    for k in range(n):
        pr = shph[k]
        if off_prisec(pr, 6.0) and chi2[k] > chiouthigh:
            chiouthigh = chi2[k]; sechigh = pr

    # chi2med + FRed pool (C++ L811-843): a "outside primary & secondary"
    # selection with widthfac starting at 2.  NOTE THE C++ SYNTAX: the
    # for-loop body is the single `if (...) { ... }` statement; the
    # `widthfac -= 0.01;` on the following line (cosmetically indented as
    # if, but a SIBLING after the loop) runs ONCE PER WHILE-PASS, i.e. the
    # band width is FIXED within a pass.  Pass 1 (band = 2x the transit
    # width around the primary and secondary phases) already collects
    # >= 0.1*ndat points (8107/10436 here), so the while loop STOPS at
    # widthfac == 2.  The pool is therefore everything OUTSIDE two fixed
    # 2x-transit bands -- NOT all points and NOT a per-index shrinking
    # scan.  (Both the chi2med loop and the FRed loop do exactly this;
    # they produce identical index sets.)
    #  Also: the C++ secondary "+period" clause is a C-precedence
    #  tautology --  (A||B)+period  is always nonzero  -- so the
    #  secondary contributes only its base and -period window tests.
    def _pool_mask(wf_):
        a1 = prlo + wf_ * tstart_p; b1 = prlo + wf_ * tend_p
        a2 = seclo + wf_ * tstart_p; b2 = seclo + wf_ * tend_p
        # NOTE: the C++ secondary "+period" clause is a C-precedence
        # tautology  ((A||B)+period, always nonzero)  in THEIR phase frame
        # (−0.25, 0.75]*P, where the sec band [0.61, 0.76] sits fully
        # in-range and the +P copy is out of range.  In OUR centred frame
        # (−0.5, 0.5]*P that same physical band is the base copy OR the
        # +P copy (whichever wraps in-range) -- so we MUST keep a real +P
        # clause for the secondary, exactly like the primary's.
        return (((shph < a1) | (shph > b1)) &
                ((shph < a1 + P) | (shph > b1 + P)) &
                ((shph < a1 - P) | (shph > b1 - P)) &
                ((shph < a2) | (shph > b2)) &
                ((shph < a2 + P) | (shph > b2 + P)) &
                ((shph < a2 - P) | (shph > b2 - P)))
    wf0 = 2.0                                     # C++: widthfac = 2 at start
    pool = _pool_mask(wf0)
    ntmp = int(pool.sum())
    while ntmp < 0.1 * n and wf0 > -1.0e3:        # C++ while; cap = safety
        wf0 -= 0.01                               # once per pass (after the for)
        pool = _pool_mask(wf0)
        ntmp = int(pool.sum())
    if ntmp == 0:
        pool = np.ones(n, dtype=bool); ntmp = n

    chi2med = float(np.median(chi2[pool]))       # L825: median of the pool

    # FRed (C++ L831-843): SAME index pool -> rms of the residuals
    # (flux - model with the FINAL scaled model, L836) and the stdev of
    # the convolved depths  tdepth*(chi2-chi2med)/(chi2inlow-chi2med).
    #  C++ OVERWRITES rmsmin at L842, and depsig (L863) uses that value.
    all_resid = flux_rel - model_rel
    denmed = (chi2inlow - chi2med)
    conv_pool = tdepth * (chi2[pool] - chi2med) / denmed if denmed != 0 else np.zeros(ntmp)
    rms_oot = float(math.sqrt(np.mean(all_resid[pool] ** 2)))
    stdev_d = float(math.sqrt(np.mean((conv_pool - conv_pool.mean()) ** 2))) if ntmp > 1 else 0.0
    fred = float(math.sqrt(nintrans) * stdev_d / rms_oot) if rms_oot > 0 else 0.0
    rmsmin = rms_oot                                      # C++ L842: overwritten

    # FA thresholds (L846-847)
    sigfa1 = math.sqrt(2.0) * _inverfc(dur / (period * 20000.0))
    sigfa2 = math.sqrt(2.0) * _inverfc(dur / period)

    den = chi2inlow - chi2med
    def fac(c):
        if c >= BIG or c <= -BIG:
            c = chi2med
        return (c - chi2med) / den if den != 0 else 0.0
    depfacsec, depfacter, depfacpos = fac(chi2outlow), fac(chi2terlow), fac(chiouthigh)

    depsig = rmsmin / math.sqrt(nintrans) if nintrans > 0 else 0.0   # L863
    def sig(c):
        if c >= BIG or c <= -BIG:
            c = chi2med
        # Guard both divisors: a exactly-flat residual (depsig == 0) means no
        # shift signal can be defined (matches the C++ den-guards).
        return (-tdepth * (c - chi2med) / den / depsig
                if den != 0 and depsig != 0 else 0.0)
    sigpri = sig(chi2inlow); sigsec = sig(chi2outlow)
    sigter = sig(chi2terlow); sigpos = sig(2.0 * chi2med - chiouthigh)

    def norm(ph):
        if ph < -0.25 * period:
            ph += period
        return float(ph) / period
    prilowtime = norm(prlo) if prlo != -2.0 * P else -0.25
    seclowtime = norm(seclo) if seclo != -2.0 * P else -0.25
    terlowtime = norm(ter_ph) if ter_ph != -2.0 * P else -0.25
    sechightime = norm(sechigh) if sechigh != -2.0 * P else -0.25

    conv = tdepth * (chi2 - chi2med) / den if den != 0 else np.zeros(n)
    conv_phase = shph / period

    R.update(ok=True,
             kept_phase=phase, kept_flux=flux_rel, kept_model=model_rel,
             tdepth_ppm=tdepth * 1e6, depsig_ppm=depsig * 1e6,
             sigpri=sigpri, sigsec=sigsec, sigter=sigter, sigpos=sigpos,
             sigfa1=sigfa1, sigfa2=sigfa2, fred=fred,
             depfacsec=depfacsec, depfacter=depfacter, depfacpos=depfacpos,
             prilowtime=prilowtime, seclowtime=seclowtime,
             terlowtime=terlowtime, sechightime=sechightime,
             # whether each non-primary event was FOUND (C++ sentinels
             # -2*period / zeroed depfacs).  Used by the render: when an
             # event is absent, TEC omits its top-fold marker and its
             # Ter/Pos zoom panel (modshift.cpp: `if(terlowtime/period >
             # -0.25)` / `if(sechightime/period > -0.25)` panels; the markers
             # sit at phase -2, off the [-0.25, 1.25] axis, hence invisible).
             sec_found=(seclo != -2.0 * P),
             ter_found=(ter_ph != -2.0 * P),
             pos_found=(sechigh != -2.0 * P),
             nintrans=nintrans, chi2med=chi2med, chi2inlow=chi2inlow, rmsmin=rmsmin,
             pool_ntmp=ntmp, pool_rms=rms_oot, pool_stdev=stdev_d,
             conv_phase=conv_phase, conv_ppm=conv * 1e6)
    return R


# ============================================================================
#  TAT / OE / DMM
# ============================================================================
def _tat(t, flux_rel, model_rel, geom):
    period = geom["period"]; epoch = geom["epoch"]
    phase = _phase_c_unit(t, period, epoch)
    left = (phase <= 0.0) | (phase > 0.5)
    right = (phase > 0.0) & (phase <= 0.5)
    L = _do_shift(t[left], flux_rel[left], model_rel[left], geom)
    Rt = _do_shift(t[right], flux_rel[right], model_rel[right], geom)
    ld, le = L.get("tdepth_ppm", 0.0), L.get("depsig_ppm", 1e9)
    rd, re = Rt.get("tdepth_ppm", 0.0), Rt.get("depsig_ppm", 1e9)
    siglr = 0.0
    if L.get("ok") and Rt.get("ok") and abs(ld) > 0 and abs(rd) > 0 and le and re:
        siglr = abs(ld - rd) / math.sqrt(le * le + re * re)     # all in ppm -> unit free
    return {"siglr": siglr, "left": L, "right": Rt}


def _oe(t, flux_rel, model_rel, geom):
    period = geom["period"]; epoch = geom["epoch"]; P2 = 2.0 * period

    def subset(ep2):
        # TEC selection (L404-416): fold to the 2*period grid, then WRAP phase>0.75
        # down by 1 so the phase sits in [-0.25,0.75), and keep phase<0.25 ->
        # [-0.25,0.25) of every transit in this parity class.  The wrap is what
        # keeps BOTH halves of each transit; without it (raw % 1) the negative
        # half lives in [0.75,1) and is silently dropped, leaving only egress.
        ph = (((t - ep2) / P2) % 1.0)
        ph = np.where(ph > 0.75, ph - 1.0, ph)
        m = ph < 0.25
        return t[m], flux_rel[m], model_rel[m]

    to, fo, mo = subset(epoch)          # odd
    te, fe, me = subset(epoch - period)  # even
    Odd = _do_shift(to, fo, mo, geom)
    Evn = _do_shift(te, fe, me, geom)
    od, og = Odd.get("tdepth_ppm", 0.0), Odd.get("depsig_ppm", 1e9)
    ed, eg = Evn.get("tdepth_ppm", 0.0), Evn.get("depsig_ppm", 1e9)
    sigoe = 0.0
    if Odd.get("ok") and Evn.get("ok") and abs(od) > 0 and abs(ed) > 0 and og and eg:
        sigoe = abs(od - ed) / math.sqrt(og * og + eg * eg)    # both in ppm -> unit free
    return {"sigoe": sigoe, "odd": Odd, "even": Evn,
            "odddepth_ppm": od, "evndepth_ppm": ed}


def _dmm(t, flux_rel, model_rel, geom):
    period = geom["period"]; epoch = geom["epoch"]
    dmw = 1.5 * geom["duration"]
    depths = []
    ep = epoch - period
    guard = 0
    while ep <= t.max() + period and guard < 5000:
        m = (t > ep - dmw) & (t < ep + dmw)
        if m.sum() >= 5:
            s = _do_shift(t[m], flux_rel[m], model_rel[m], geom)
            if s.get("ok"):
                depths.append(abs(s.get("tdepth_ppm", 0.0)))
        ep += period
        guard += 1
    if len(depths) >= 2:
        med = float(np.median(depths))
        if med != 0:
            return float(np.mean(depths) / med)
    return 0.0


# ============================================================================
#  Binning (BIN_NOERR, L1444)
# ============================================================================
def _bin(phase_unit, flux_ppm, binsize):
    if flux_ppm.size == 0:
        return (np.array([]), np.array([]), np.array([]))
    nbin = int(np.ceil((phase_unit.max() - phase_unit.min()) / binsize)) + 1
    lo = phase_unit.min()
    edge = np.linspace(lo, lo + nbin * binsize, nbin + 1)
    idx = np.clip(np.digitize(phase_unit, edge) - 1, 0, nbin - 1)
    bph, bfl, ber = [], [], []
    for b in range(nbin):
        msk = idx == b
        if not msk.any():
            continue
        v = flux_ppm[msk]
        bph.append(lo + (b + 0.5) * binsize)
        bfl.append(float(np.mean(v)))
        ber.append(float(np.std(v) / math.sqrt(msk.sum())) if msk.sum() > 1 else 0.0)
    return np.array(bph), np.array(bfl), np.array(ber)


def make_modshift_page(time, flux, model=None, period=None, epoch=None,
                       depth_ppm=None, duration_days=None, shape="trapezoid",
                       ingress_frac=0.3, label="", out_pdf="modshift_page.pdf",
                       bins_per_transit=10, figsize=(8.5, 12.8), dpi=150,
                       b=None, rp=None, u=None, law=None):
    time = np.asarray(time, float)

    if model is None:
        if duration_days is None or period is None or epoch is None:
            raise ValueError("provide model, or (duration_days, period, epoch)")
        if b is not None and rp is not None:
            # Use the SPOC/TLS limb-darkened model with the *actual* discovery
            # parameters (impact parameter b, radius ratio rp, limb darkening u)
            # read from the DV XML -- the same model TEC draws -- instead of
            # refitting a different (b, rp) to the noisy data.
            um = tuple(float(x) for x in u) if u is not None else (0.5, 0.35)
            lw = law if law is not None else "quadratic"
            model = _tls_lightcurve(time, period, epoch, duration_days,
                                    float(b), float(rp), um, lw)
        else:
            # No SPOC shape given: fit (b, rp) to the folded data (the class of
            # model TEC/TESS uses); fall back to the analytic trapezoid.
            try:
                model, _lcp = _fit_limb(time, flux, period, epoch, duration_days)
            except Exception:
                if depth_ppm is None:
                    raise ValueError("provide depth_ppm for the trapezoid fallback")
                model = _trapezoid(time, period, epoch, duration_days, depth_ppm / 1e6,
                                   shape, ingress_frac)

    g = _center_and_geometry(time, flux, model, period, epoch)
    period, epoch = g["period"], g["epoch"]
    binsize_unit = max(g["duration"] / period / bins_per_transit, 1e-4)   # in period units

    # sub-tests
    Tat = _tat(g["t"], g["flux_rel"], g["model_rel"], g)
    Oe = _oe(g["t"], g["flux_rel"], g["model_rel"], g)
    dmm = _dmm(g["t"], g["flux_rel"], g["model_rel"], g)

    # main DO_SHIFT on the full data
    M = _do_shift(g["t"], g["flux_rel"], g["model_rel"], g)
    if not M.get("ok"):
        raise ValueError("model-shift failed (no in-transit points?)")

    shape_metric = 0.0
    conv = M["conv_ppm"]
    if conv.size and (conv.max() - conv.min()) != 0:
        shape_metric = float(conv.max() / (conv.max() - conv.min()))

    full = dict(
        sigpri=M["sigpri"], sigsec=M["sigsec"], sigter=M["sigter"], sigpos=M["sigpos"],
        sigfa1=M["sigfa1"], sigfa2=M["sigfa2"], fred=M["fred"] if np.isfinite(M["fred"]) else 0.0,
        sigpri_sigter=M["sigpri"] - M["sigter"], sigpri_sigpos=M["sigpri"] - M["sigpos"],
        sigsec_sigter=M["sigsec"] - M["sigter"], sigsec_sigpos=M["sigsec"] - M["sigpos"],
        sigoe=Oe["sigoe"], dmm=dmm, shape=shape_metric, siglr=Tat["siglr"],
        tdepth_ppm=M["tdepth_ppm"], depsig_ppm=M["depsig_ppm"],
        prilowtime=M["prilowtime"], seclowtime=M["seclowtime"],
        terlowtime=M["terlowtime"], sechightime=M["sechightime"],
        depfacsec=M["depfacsec"], depfacter=M["depfacter"], depfacpos=M["depfacpos"],
        # event presence (render: hide absent Ter/Pos panels + markers)
        sec_found=M.get("sec_found", True), ter_found=M.get("ter_found", True),
        pos_found=M.get("pos_found", True),
        # prefer an explicitly given duration (the fitted T14) over the
        # sampled-model width, so the header / zooms / reported T14 agree
        duration_days=duration_days if duration_days is not None else g["duration"],
        # --- sub-test detail (for the stats-JSON / downstream consumers; the
        #     page rendering itself only uses the keys above) ---
        nintrans=M["nintrans"], chi2med=M["chi2med"], chi2inlow=M["chi2inlow"],
        rmsmin=M["rmsmin"],
        pool_ntmp=M["pool_ntmp"], pool_rms=M["pool_rms"], pool_stdev=M["pool_stdev"],
        odddepth_ppm=Oe.get("odddepth_ppm"), evndepth_ppm=Oe.get("evndepth_ppm"),
        leftdepth_ppm=(Tat["left"].get("tdepth_ppm") if Tat.get("left") else None),
        leftdepth_err_ppm=(Tat["left"].get("depsig_ppm") if Tat.get("left") else None),
        rightdepth_ppm=(Tat["right"].get("tdepth_ppm") if Tat.get("right") else None),
        rightdepth_err_ppm=(Tat["right"].get("depsig_ppm") if Tat.get("right") else None),
    )

    full["_durophase"] = full["duration_days"] / period          # transit width in period units
    full["_tdepth_abs"] = abs(full["tdepth_ppm"])

    _render(full, M, Tat, Oe, g, time, period, epoch, binsize_unit, label, out_pdf,
            figsize, dpi)
    full["pdf"] = out_pdf
    return full


# ============================================================================
#  Transit light-curve model
#
#  PRIMARY -- the model the TEC/SPOC pipeline actually runs and plots:
#  the trapezoid fit of ``modshift_test.py`` (flat 1.0 out of transit,
#  straight ingress/egress ramps, flat in-transit bottom; free parameters
#  To, Depth, BigT=T14, littleT=T23; period fixed).  `trpz_fit` ports that
#  fit; the driver feeds its result as the page model, so both the plots AND
#  the model-shift statistics use the same model TEC does.
#
#  FALLBACK -- when no trapezoid fit is available (no duration/depth seeds,
#  or the fit fails): an exact limb-darkened occultation (TEC/SPOC class),
#  the MIT-licensed dependency-free ``tlc_model`` (a re-host of
#  transitleastsquares' transit_model.py), fit to the folded data near the
#  primary and read on the page with the flat bottom seen in the TEC pages.
# ============================================================================
def _tls_lightcurve(t, period, epoch, duration_days, b, rp, u=(0.5, 0.35),
                    law="quadratic"):
    """Relative flux of the TLS/SPOC transit model with mid-transit at epoch."""
    a, inc = tlc_model.solve_a_inc(rp, float(abs(b)), period, duration_days)
    return tlc_model.light_curve(t, epoch, period, float(abs(rp)), a, inc,
                                 0.0, 90.0, u, law)


def _fit_limb(t, flux, period, epoch, duration_days, u=None, law="quadratic"):
    """Fit (impact parameter b, radius ratio rp) of the TLS/SPOC limb-darkened
    transit to the folded data near the primary; return
    (model_flux_over_time, {params}).  Raises when there is not enough data
    near the primary (the caller then falls back to the trapezoid)."""
    if u is None:
        u = [0.5, 0.35]                    # generic TESS quadratic limb darkening
    T = duration_days
    half = 0.5 * T / period                # half 4th-4th duration, phase cycles
    ph = _phase_c_unit(t, period, epoch)
    near = np.abs(ph) < 3.0 * half
    if near.sum() < 8:
        near = np.abs(ph) < 6.0 * half
    if near.sum() < 8:
        raise RuntimeError("not enough data near the primary to fit the LC model")
    ff = np.asarray(flux[near], float)
    oot_in_win = ff[np.abs(ph[near]) > half]
    base = float(np.median(oot_in_win)) if oot_in_win.size else 1.0
    if abs(base) < 1e-12:
        base = 1.0
    data_frac = 1.0 - ff / base            # fractional depth (0 oot, ~depth in transit)

    def model_frac(b, rp):
        m = _tls_lightcurve(t[near], period, epoch, T, b, rp, u, law)
        return 1.0 - m

    def loss(p):
        b = max(abs(float(p[0])), 1e-4)
        rp = max(abs(float(p[1])), 1e-4)
        m = model_frac(b, rp)
        return float(np.mean((m - data_frac) ** 2))

    # b and rp are degenerate; multi-start Nelder-Mead and keep the best minimum.
    starts = [(0.20, 0.030), (0.35, 0.040), (0.50, 0.045), (0.70, 0.050),
              (0.85, 0.055)]
    best = (np.inf, 0.5, 0.045)
    try:
        import scipy.optimize as _so
        for b0, rp0 in starts:
            res = _so.minimize(loss, np.array([b0, rp0]), method="Nelder-Mead",
                               options={"xatol": 5e-4, "fatol": 1e-9,
                                        "maxiter": 250, "adaptive": True})
            b = max(abs(float(res.x[0])), 1e-4)
            rp = max(abs(float(res.x[1])), 1e-4)
            if float(res.fun) < best[0]:
                best = (float(res.fun), b, rp)
    except Exception:
        for b0 in (0.2, 0.4, 0.6, 0.8, 1.0):
            for rp0 in (0.02, 0.035, 0.05, 0.07):
                L = loss([b0, rp0])
                if L < best[0]:
                    best = (L, b0, rp0)
    b = float(np.clip(best[1], 0.02, 1.6))
    rp = float(np.clip(best[2], 0.01, 0.12))
    model = _tls_lightcurve(t, period, epoch, T, b, rp, u, law)
    a, inc = tlc_model.solve_a_inc(rp, b, period, T)
    return model, dict(b=b, rp=rp, a=a, inc=inc, u=list(u), law=law)


def _trapezoid(t, period, epoch, duration_days, depth_rel, shape, ingress_frac):
    phase_d = period * _phase_c_unit(t, period, epoch)
    z = np.abs(phase_d)
    bigT = duration_days
    littleT = ingress_frac * duration_days if shape == "trapezoid" else duration_days
    out = np.full_like(t, 1.0, float)
    out = np.where(z <= littleT / 2.0, 1.0 - depth_rel, out)
    if shape == "trapezoid" and bigT > littleT:
        slope = depth_rel / ((bigT - littleT) / 2.0)
        out = np.where((z > littleT / 2.0) & (z <= bigT / 2.0),
                       1.0 - depth_rel + slope * (z - littleT / 2.0), out)
    return out


def trpz_fit(time, flux, period, epoch_seed, dur_seed, depth_seed_rel=None):
    """Fit the TEC trapezoid model -- the exact model the TEC chain computes.

    Self-contained in-house port of the TEC chain's trapezoid minimiser
    (``pgmcmc_run_minimizer`` + the ioblk the chain builds in
    ``modshift_test.py`` L421-486 + the chain's model/likelihood/physvals/
    calcvals).  Only the minimiser code path is kept (no MCMC / parallel
    tempering / state saving).  The algorithm matches the chain: 6 random
    starts of Nelder-Mead in the bounded (logistic) space over the free
    parameters (To, Depth, BigT, littleT/BigT), period fixed; the model is
    the same subsampled trapezoid and the likelihood is the same
    ``robust.mad``-weighted chi-square over ``fitdata``.  The RNG is seeded
    deterministically from the inputs so the outcome is reproducible (the
    chain itself is non-deterministic here; this does not change the optimum).

    Seeded values and bounds mirror the chain's ioblk (modshift_test.py
    L455-463):  To=epoch, Depth=seed, BigT=dur, littleT=0.3*dur;  the period
    is fixed and the search bounds are To +/- dur, Depth 0..10*seed,
    BigT 0.1..3*dur, and littleT/BigT in [0, 1] (the last is 1.0 in the
    chain's ``calcval_maxs[4]``).

    Returns dict(epoch, depth, bigT, littleT, sigmadat, chi2, model) or None.
    ``depth`` = fitted depth ratio (x 1e6 = ppm); ``bigT`` / ``littleT`` =
    days; ``sigmadat`` = robust.mad of the fit flux; ``chi2`` = best chi2;
    ``model`` = baseline-1.0 flux (the in-house page engine subtracts
    MODE(model); the C++ reference subtracts 1.0 explicitly).
    """
    from statsmodels import robust
    from trpz_fit import pgmcmc_ioblk, pgmcmc_setup, pgmcmc_run_minimizer
    import trpz_fit as _mt

    t = np.asarray(time, float); y = np.asarray(flux, float)
    ok = np.isfinite(t) & np.isfinite(y)
    t, y = t[ok], y[ok]
    per = float(period)
    durH = float(dur_seed) * 24.0
    if t.size < 20 or not (np.isfinite(dur_seed) and dur_seed > 0.0) or per <= 0.0:
        return None

    # seed depth (ratio): the TCE discovery value, else the dip at the seed epoch
    if depth_seed_rel is None or not (np.isfinite(depth_seed_rel) and depth_seed_rel > 0.0):
        med = float(np.median(y)); yr = y - med
        to = float(epoch_seed)
        ph = np.mod(t - to, per) / per
        ph = np.where(ph > 0.5, ph - 1.0, ph)
        phabs = np.abs(ph)
        s_in = phabs < 0.5 * durH / 24.0 / per
        s_out = (phabs > 0.1) & (phabs < 0.25)
        d0 = float(np.median(yr[s_out]) - np.median(yr[s_in])) if s_in.any() and s_out.any() else 0.0
        if not np.isfinite(d0) or d0 < 1e-5:
            d0 = 2e-3
    else:
        d0 = float(depth_seed_rel)

    # ---- build the ioblk exactly as the chain does (modshift_test.py L421-486)
    bl = pgmcmc_ioblk()
    bl.parm.samplen = 15
    bl.parm.cadlen = float(np.abs(np.median(np.diff(t))))
    bl.parm.fitregion = 4.0
    bl.parm.debugLevel = 0
    bl.normlc = y
    bl.normes = robust.mad(y)
    bl.normts = t
    bl.modellc = np.copy(y)
    bl.yData = np.copy(y)
    bl.errData = np.full_like(y, bl.normes)
    durday = durH / 24.0
    phidur = durday / per
    seed_to = float(epoch_seed)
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
    bl.parm.outPrefix = 'modshift_2'
    bl.likecount = 0

    bl = pgmcmc_setup(bl)
    # Deterministic RNG so the multi-start result is reproducible.  The chain
    # does not seed ``np.random`` here (non-deterministic), but the anchor's
    # chi2 landscape has a clear global minimum, so the optimum is unchanged.
    np.random.seed(20261016)
    bl = pgmcmc_run_minimizer(bl, 6)
    bl.physvals = np.copy(bl.bestphysvals)
    bl.calcvals = np.copy(bl.bestcalcvals)
    bl, err = _mt.pgmcmc_model(bl)
    if err or not np.all(np.isfinite(bl.modellc)):
        return None

    to = float(bl.bestphysvals[1])
    depth = float(bl.bestphysvals[2])
    bigT = float(bl.bestphysvals[3])
    littleT = float(bl.bestphysvals[4])
    return dict(epoch=to, depth=depth, bigT=bigT, littleT=littleT,
                sigmadat=float(bl.normes), chi2=float(bl.chi2min), model=bl.modellc)


# ============================================================================
#  Table cell "flagged" rules (PLOT L984-1024)
# ============================================================================
def _flags(full):
    f = {}
    f["Pri"] = full["sigpri"] / (full["fred"] or 1e-9) < full["sigfa1"]
    f["Sec"] = full["sigsec"] / (full["fred"] or 1e-9) > full["sigfa1"]
    f["Ter"] = full["sigter"] / (full["fred"] or 1e-9) > full["sigfa1"]
    f["Pos"] = full["sigpos"] / (full["fred"] or 1e-9) > full["sigfa1"]
    f["Pri-Ter"] = full["sigpri_sigter"] < full["sigfa2"]
    f["Pri-Pos"] = full["sigpri_sigpos"] < full["sigfa2"]
    f["Sec-Ter"] = full["sigsec_sigter"] > full["sigfa2"]
    f["Sec-Pos"] = full["sigsec_sigpos"] > full["sigfa2"]
    f["Odd-Evn"] = full["sigoe"] > full["sigfa1"]
    f["DMM"] = full["dmm"] > 1.5
    f["Shape"] = full["shape"] > 0.3
    f["TAT"] = full["siglr"] > full["sigfa1"]
    return f


def _fmt(v):
    if v == 0:
        return "0"
    a = abs(v)
    if a < 100:
        return "%.2f" % v
    if a < 10000:
        return "%.1f" % v
    if a < 1e6:
        return "%.0f" % v
    return "%.1fE" % v


# ============================================================================
#  Render
# ============================================================================
def _render(full, M, Tat, Oe, g, time, period, epoch, binsize_unit, label,
            out_pdf, figsize, dpi):
    # full-phase data: kept points (phase unit, flux ppm) + binned; the plot
    # model (flat-bottom trapezoid) is built below from the kept model curve
    kp = M["kept_phase"] / period
    # The kept flux sits on the C++ baseline (flux offset by MODE(model), so
    # out-of-transit ~ +56ppm here, NOT zero).  Statistics are computed on
    # that baseline (MODSCALE/chi2/FRed must match the C++); the DISPLAY is
    # re-centred so the OOT median rides the red 0 line, as on the TEC pages.
    _ootm = np.abs(M["kept_model"]) < 1e-12
    fbase_ppm = float(np.median(M["kept_flux"][_ootm])) * 1e6 if _ootm.any() else 0.0
    kf = M["kept_flux"] * 1e6 - fbase_ppm

    def _wrap(x):
        x = np.asarray(x, float)
        out = np.where(x < -0.25, x + 1.0, x)
        return np.where(out < -0.5, out + 1.0, out)

    kp = _wrap(kp)
    bins_full = _bin(_wrap(M["kept_phase"] / period), M["kept_flux"] * 1e6 - fbase_ppm, binsize_unit)

    # per-event binned curves + model scale (relative to primary tdepth)
    def event_binned(sub):
        if sub.get("ok") and sub["kept_phase"].size:
            return _bin(_wrap(sub["kept_phase"] / period), sub["kept_flux"] * 1e6 - fbase_ppm, binsize_unit)
        return (np.array([]), np.array([]), np.array([]))

    b_odd = event_binned(Oe["odd"])
    b_even = event_binned(Oe["even"])

    tdepth = M["tdepth_ppm"]
    scale_odd = (Oe["odddepth_ppm"] / tdepth) if tdepth else 1.0
    scale_even = (Oe["evndepth_ppm"] / tdepth) if tdepth else 1.0

    # ---------------- figure ----------------
    fig = plt.figure(figsize=figsize)
    # rows: table | full+pts | conv | spacer | Pri/Odd/Even | spacer | Sec/Ter/Pos
    # Zoom panels (rows 4 and 6) are made portrait -- taller than they are wide
    # -- so the (potentially shallow) transit dip reads as a strong vertical
    # feature.  The full-phase / convolved rows keep the full width.
    # Rows 1-2 (full phase + model) are the tall full-width plots; the zoom rows
    # stay portrait.  Generous hspace keeps the x tick labels / y labels from
    # colliding with the titles below (point: "taller, no axis-label overlap").
    gs = fig.add_gridspec(7, 3, hspace=0.78, wspace=0.9,
                          left=0.12, right=0.95, top=0.9, bottom=0.04,
                          height_ratios=[0.6, 2.7, 2.7, 0.28, 2.7, 0.28, 2.7])
    ax_table = fig.add_subplot(gs[0, :])
    ax_p2 = fig.add_subplot(gs[1, :])
    ax_p3 = fig.add_subplot(gs[2, :])
    ax_pri = fig.add_subplot(gs[4, 0]); ax_odd = fig.add_subplot(gs[4, 1]); ax_even = fig.add_subplot(gs[4, 2])
    ax_sec = fig.add_subplot(gs[6, 0]); ax_ter = fig.add_subplot(gs[6, 1]); ax_pos = fig.add_subplot(gs[6, 2])

    model_p = M["kept_phase"] / period                    # primary model (phase units, ~pri)
    model_mm = M["kept_model"] * 1e6                       # ppm

    # Plot model (rows 1 + zooms): the TEC trapezoid fit (or the limb-darkened
    # fallback read with the flat-bottom knee).  TEC draws the model over the
    # FULL phase: flat (0 ppm) out of transit AND the transit dip -- the line
    # follows the model, never straight across a transit.
    tr_p, tr_mm, tr_c = _roundflat_model(model_p, model_mm)
    tr_p = np.asarray(tr_p, float); tr_mm = np.asarray(tr_mm, float)
    # Row 2: the AVERAGE of the phase-folded curve, smoothed with TEC's own
    # robust-GCV smoother (smoothn) -- a clean single transit dip, no per-point
    # noise.  The smoother rings slightly ABOVE the baseline just outside the
    # steep transit edges (Gibbs plateaus, +50..+110 ppm here), which reads in
    # the render as a horizontal line just over the red 0-line; the TEC row-2
    # curve instead reads as "no fluctuation in transit and only smooth
    # variability out of transit".  So: soft-compress the positive excursions
    # (the ringing) toward the baseline while keeping the dip sharp and the
    # out-of-transit wobble (both signs) intact.
    # Build the fold on a line cut at physical phase 0.75 (pri = 0) -- the
    # centre of the LONGEST gap between the features (pri 0.00 / pos ~0.21 /
    # sec ~0.49) -- instead of the default +-0.5, where the sec dip sits 0.01
    # from the seam: a dip cut across the fold seam renders as a vertical jump
    # where the two curve copies meet (x = 0.5).  On the [−0.25, 0.75) line
    # the dip is at 0 and the seam is 0.25+ away from every feature.
    fold_ph = M["kept_phase"] / period
    fold_ph = np.where(fold_ph < -0.25, fold_ph + 1.0, fold_ph)
    fold_x, fold_y = _folded_smooth(fold_ph, M["kept_flux"] * 1e6 - fbase_ppm)
    if fold_x.size:
        # The robust-GCV smoother rings just outside the steep transit edges
        # (Gibbs plateaus, +50..+110 ppm one side, -80..-130 the other); a
        # plateau renders as a SECOND nearly-flat black line beside the red
        # baseline -- the page must show ONE smooth curve and ONE red line.
        # So: keep the sharp curve for the transit dip (the dip core ends at
        # ~1x the half-duration) and blend outward to a broad-window smooth
        # version of the same curve, where the ringing is absent and the
        # out-of-transit part stays a small smooth wobble about the baseline
        # (TEC row 2: "no fluctuation in transit, only smooth variability
        # out of transit").
        dph = max(float(full["_durophase"]), 1e-6)
        wide = _moving_smooth(fold_x, fold_y, 0.05)
        ph_u = np.mod(fold_x, 1.0)
        w = np.zeros_like(ph_u)
        r1, r2 = 1.0 * dph, 2.0 * dph
        _found = {"prilowtime": True,
                  "seclowtime": full.get("sec_found", True),
                  "terlowtime": full.get("ter_found", True),
                  "sechightime": full.get("pos_found", True)}
        for key in ("prilowtime", "seclowtime", "terlowtime", "sechightime"):
            c = full.get(key)
            if not _found[key] or c is None or not np.isfinite(c):
                continue
            d = np.minimum.reduce(np.abs(ph_u[:, None] - (float(c) + np.array([-1.0, 0.0, 1.0]))),
                                  axis=1)
            w = np.fmax(w, np.where(d <= r1, 1.0,
                       np.where(d >= r2, 0.0,
                                0.5 * (1.0 + np.cos(np.pi * (d - r1) / (r2 - r1))))))
        fold_y = w * fold_y + (1.0 - w) * wide
        # Stitch the two ends of the line (the same physical phase 0.75):
        # remove their residual level difference with a linear ramp so the
        # wrapped curve is mathematically seamless -- no vertical jump where
        # the two copies meet at x = 0.75 (or at the x = -0.25 axis edge).
        d_end = float(fold_y[-1] - fold_y[0])
        if d_end != 0.0:
            span = max(float(fold_x[-1] - fold_x[0]), 1e-9)
            fold_y = fold_y - d_end * (fold_x - fold_x[0]) / span
    conv_x = _wrap(fold_x) if fold_x.size else fold_x
    conv_y = fold_y

    _draw_table(ax_table, full, label)
    _draw_full(ax_p2, kp, kf, tr_mm, tr_p, bins_full, period, full)
    _draw_conv(ax_p3, conv_x, conv_y, full)

    d = max(abs(full["tdepth_ppm"]), 1e-6)
    dph = full["_durophase"]

    # Dip centre of the (centresymmetric) plot model for shifting the
    # reference transit onto each zoom panel's measured feature.
    mc = tr_c

    # Sec/Ter/Pos: locate the visible dip/peak in the binned curve near the
    # engine's detected (chi2) phase, and centre the panel + model on that
    # binned feature so the model sits ON the data.  The search window is
    # kept tight (half a T14) so a noise bin a long way off cannot capture
    # the centre when the true feature sits elsewhere.
    frad = 0.5 * dph
    sec_f = _feature_phase(bins_full[0], bins_full[1], full["seclowtime"], False, frad)
    ter_f = _feature_phase(bins_full[0], bins_full[1], full["terlowtime"], False, frad)
    pos_f = _feature_phase(bins_full[0], bins_full[1], full["sechightime"], True, frad)

    # Scale the Sec/Ter/Pos reference transit to the ACTUAL dip/peak depth in the
    # binned curve at each feature (not the chi2 depth-factor) so the model hugs
    # the data instead of overshooting it several-fold (the depth-factor is a
    # chi2 *strength*, not a depth -- it drew all three at ~full transit depth).
    base = float(np.median(bins_full[1])) if bins_full[1].size else 0.0
    feat_rad = 0.6 * dph
    ad = max(abs(tdepth), 1e-6)
    sec_mag = _feature_depth(bins_full[0], bins_full[1], sec_f, False, feat_rad, base)
    ter_mag = _feature_depth(bins_full[0], bins_full[1], ter_f, False, feat_rad, base)
    pos_mag = _feature_depth(bins_full[0], bins_full[1], pos_f, True, feat_rad, base)
    sec_scale = (sec_mag / ad) if sec_mag > 1 else full["depfacsec"]
    ter_scale = (ter_mag / ad) if ter_mag > 1 else full["depfacter"]
    pos_scale = (-pos_mag / ad) if pos_mag > 1 else full["depfacpos"]

    # TEC (modshift.cpp L1075): every zoom is centred on the feature itself
    # (xrange = feat + 3*tstart/period .. feat + 3*tend/period, symmetric) --
    # the dip / positive peak sits at the panel centre.
    # Primary zoom: the TAT ingress/egress half-models (red/green) scaled to
    # the left/right-only depths (modshift.cpp L1087).
    halves = None
    tref = abs(tdepth)
    if (tref > 0 and np.isfinite(Tat.get("left", {}).get("tdepth_ppm", np.nan))
            and np.isfinite(Tat.get("right", {}).get("tdepth_ppm", np.nan))):
        halves = (abs(Tat["left"]["tdepth_ppm"]) / tref,
                  abs(Tat["right"]["tdepth_ppm"]) / tref)
    # Pri/Odd/Even: the reference transit sits at folded phase 0 (the
    # fitted transit time), so centre the panel EXACTLY there -- the
    # middle axis tick reads 0.000 -- and place the model's true dip
    # centre (midpoint of its flat bottom) on it.  The data are already
    # folded around the same transit (dip within a bin of 0).
    _zoom(ax_pri, "Primary", 0.0, bins_full, tr_p, tr_mm,
          [0.0], 0.0 - mc, 1.0, d, dph, halves=halves)
    _zoom(ax_odd, "Odd", 0.0, b_odd, tr_p, tr_mm,
          [0.0], 0.0 - mc, scale_odd, d, dph)
    _zoom(ax_even, "Even", 0.0, b_even, tr_p, tr_mm,
          [0.0], 0.0 - mc, scale_even, d, dph)
    _zoom(ax_sec, "Secondary", sec_f, bins_full, tr_p, tr_mm,
          [-1.0, 0.0, 1.0], sec_f - mc, sec_scale, d, dph)
    if full.get("ter_found", True):
        _zoom(ax_ter, "Tertiary", ter_f, bins_full, tr_p, tr_mm,
              [-1.0, 0.0, 1.0], ter_f - mc, ter_scale, d, dph)
    else:
        # No tertiary event found (sigter = 0): TEC omits this panel entirely
        # (modshift.cpp: `if(results.terlowtime/period > -0.25)` guards the
        # Ter Zoom) -- so leave the cell blank instead of centring on an
        # arbitrary binned bump.
        ax_ter.axis("off")
    if full.get("pos_found", True):
        _zoom(ax_pos, "Positive", pos_f, bins_full, tr_p, tr_mm,
              [-1.0, 0.0, 1.0], pos_f - mc, pos_scale, d, dph)
    else:
        # No positive peak found (sigpos = 0): same as the tertiary panel
        # (modshift.cpp: `if(results.sechightime/period > -0.25)` guards the
        # Pos Zoom).
        ax_pos.axis("off")

    # Header: two lines -- TCE/target name on top, ephemerides below.
    # The font shrinks to fit if the ephemeris line would run past the
    # page margins.
    eph = "P = %.6f Days, E = %.9f Days, Duration = %.6f Days" % (
        period, epoch, full["duration_days"])
    avail_pt = max(float(figsize[0]) - 0.5, 3.0) * 72.0
    fs = min(12.5, avail_pt / (0.52 * max(len(label), len(eph))))
    fig.suptitle("%s\n%s" % (label, eph), fontsize=max(fs, 8.0))
    fig.savefig(out_pdf, dpi=dpi)
    plt.close(fig)


def _draw_table(ax, full, label):
    """TEC's statistics box (PLOT L936-1024): outer border, one horizontal
    separator between the statistics NAMES (top row) and their VALUES (bottom
    row), and a vertical divider between every column.  Flagged values are red."""
    ax.axis("off")
    cols = ["Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed",
            "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn", "DMM", "Shape", "TAT"]
    vals = [full["sigpri"], full["sigsec"], full["sigter"], full["sigpos"],
            full["sigfa1"], full["sigfa2"], full["fred"],
            full["sigpri_sigter"], full["sigpri_sigpos"], full["sigsec_sigter"],
            full["sigsec_sigpos"], full["sigoe"], full["dmm"], full["shape"], full["siglr"]]
    flags = _flags(full)
    n = len(cols)
    LW = 1.1                                    # TEC draws the borders lw 2
    ax.add_patch(plt.Rectangle((0.0, 0.0), 1.0, 1.0, transform=ax.transAxes,
                               fill=False, edgecolor="k", lw=LW))      # outer box
    for c in range(1, n):                       # vertical column dividers
        ax.plot([c / n, c / n], [0.0, 1.0], transform=ax.transAxes,
                color="k", lw=LW, clip_on=False)
    ax.plot([0.0, 1.0], [0.5, 0.5], transform=ax.transAxes,
            color="k", lw=LW, clip_on=False)    # name/value separator
    for c in range(n):
        x0 = c / n
        col = "red" if flags.get(cols[c], False) else "k"
        ax.text(x0 + 0.5 / n, 0.75, cols[c], transform=ax.transAxes, fontsize=8.5,
                ha="center", va="center")
        ax.text(x0 + 0.5 / n, 0.25, _fmt(vals[c]), transform=ax.transAxes,
                fontsize=9.5, ha="center", va="center", color=col)
    ax.text(1.0, 1.02, "red = flagged", transform=ax.transAxes, fontsize=8,
            ha="right", va="bottom", color="dimgray")


def _draw_full(ax, kp, kf, km, kmp, bins, period, full):
    """TEC's first plot (PLOT L1026-1043):
      * detrended data as RED points            (gnuplot lc 1, ps 0.1 -> faint haze)
      * binned light curve as BLUE points       (lc 3)
      * the transit model as ONE black line     (lc 7, lw 2): the FULL curve --
        flat out-of-transit baseline + ingress/egress ramps + flat bottom.
        (With the TEC trapezoid fit the ramps are straight; the knee read
        "rounded" in the pages for limb-darkened fallback models.)
      * y-range from the BINNED curve +/- 0.5 x its span (L1040-1041)
      * the grey wrap-around box (L1035) and the feature markers (L1036-1039)
    There is exactly ONE line on this plot -- the model -- and the data are
    points, as in TEC.  No 0/baseline reference line: the out-of-transit
    baseline is the model itself (TEC shows both in-transit and out-of-transit).
    """
    for dx in (0.0, 1.0):
        # raw detrended data: a faint red *haze* (TEC draws these at ps 0.1), not a
        # solid block -- especially important for noisy TOIs where the per-point
        # noise is comparable to the transit depth.
        ax.plot(kp + dx, kf, ".", ms=0.9, color="firebrick", lw=0, alpha=0.40,
                zorder=1, label="detrended data" if dx == 0 else None)
        if bins[0].size:
            ax.plot(bins[0] + dx, bins[1], ".", ms=3.2, color="steelblue",
                    lw=0, zorder=3, label="binned" if dx == 0 else None)
        ax.plot(np.asarray(kmp, float) + dx, np.asarray(km, float), "-", color="k", lw=1.8,
                zorder=4, label="transit model" if dx == 0 else None)
    ax.set_xlim(-0.25, 1.25)
    ax.set_xticks([-0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.25])
    ax.set_xticklabels(["-0.25", "0", "0.25", "0.5", "0.75", "1", "1.25"])
    # y-range (C++ L1039-1042): binned curve min/max +/- 0.5 x its span, THEN
    # `set autoscale y` -- the range is widened so it also covers ALL the
    # plotted data points (that is why the TEC page's range spans the full
    # data, e.g. [-5000, 4000] ppm rather than just the binned dip).
    lo = hi = None
    if bins[0].size:
        lo_b, hi_b = float(np.min(bins[1])), float(np.max(bins[1]))
        span = max(hi_b - lo_b, 200.0)
        lo = lo_b - 0.5 * span
        hi = hi_b + 0.5 * span
    if np.any(np.isfinite(kf)):
        dlo, dhi = float(np.nanmin(kf)), float(np.nanmax(kf))
        lo = dlo if lo is None else min(lo, dlo)
        hi = dhi if hi is None else max(hi, dhi)
    km = np.asarray(km, float)
    if km.size and np.any(km < 0):
        lo = min(lo, float(np.min(km)))
        hi = max(hi, 0.0)
    lo = lo if lo is not None else -1000.0
    hi = hi if hi is not None else 1000.0
    ax.set_ylim(lo, hi)
    ax.yaxis.set_major_locator(ticker.MaxNLocator(nbins=9, integer=True))
    ax.set_xlabel("Phase")
    ax.set_ylabel("Flux (ppm)")
    ax.set_title("Full phase: data (points) + model fit", fontsize=10)
    ax.legend(loc="upper right", fontsize=8, ncol=3, framealpha=0.85)

    # Grey wrap-around box (L1035) + feature markers (L1036-1039):
    # bottom triangles point UP at primary/secondary (black) and tertiary
    # (white-filled); the top triangle points DOWN at the positive.
    lo, hi = ax.get_ylim()
    ax.add_patch(plt.Rectangle((0.75, lo), 0.5, hi - lo, facecolor="#D3D3D3",
                               edgecolor="none", alpha=0.35, zorder=0))
    mkr = dict(markersize=6.5, zorder=9)
    ax.plot(full["prilowtime"], lo, marker="^", color="k", ls="none", **mkr)
    # Absent events (sec/ter/pos significance = 0): TEC's markers sit at
    # phase -2*period -- outside the [-0.25, 1.25] axis -- hence invisible;
    # so we simply omit them (no marker at the -0.25 edge).
    if full.get("sec_found", True):
        ax.plot(full["seclowtime"], lo, marker="^", color="k", ls="none", **mkr)
    if full.get("ter_found", True):
        ax.plot(full["terlowtime"], lo, marker="^", mfc="white", mec="k", mew=1.1,
                ls="none", markersize=6.5, zorder=9)
    if full.get("pos_found", True):
        ax.plot(full["sechightime"], hi, marker="v", color="k", ls="none", **mkr)


def _draw_conv(ax, x, y, full):
    """TEC's second plot: the AVERAGE of the phase-folded light curve
    (smoothed with the pipeline's own robust GCV smoother ``smoothn``,
    C.J. Burke) -- a clean transit-shaped curve (black), centred so its
    out-of-transit baseline sits ON the red flux-0 baseline line (modshift.cpp
    2nd plot: `0 with lines lt 2 lc 1`), with the solid blue +/- FA1
    (1-sigma) lines, the grey wrap-around box and the same feature markers
    as row 1."""
    if x.size:
        # Center the folded curve on the flux-0 baseline: its OUT-OF-TRANSIT
        # level otherwise sits tens of ppm off 0 and reads as a second flat
        # line just above the red 0-line.  (Centre on the OOT median, not the
        # whole-curve median: the transit dip pulls the latter down, which
        # shifts the OOT band UP, above the red line.)
        y = np.asarray(y, float)
        ph = np.mod(np.asarray(x, float), 1.0)
        dph = float(full.get("_durophase") or 0.04)
        oot = np.ones_like(ph, bool)
        _found = {"prilowtime": True,
                  "seclowtime": full.get("sec_found", True),
                  "terlowtime": full.get("ter_found", True),
                  "sechightime": full.get("pos_found", True)}
        for key in ("prilowtime", "seclowtime", "terlowtime", "sechightime"):
            c = full.get(key)
            if not _found[key] or c is None or not np.isfinite(c):
                continue
            d = np.minimum.reduce(np.abs(ph[:, None] - (float(c) + np.array([-1.0, 0.0, 1.0]))),
                                  axis=1)
            oot &= d > 3.5 * dph
        if oot.any():
            y = y - float(np.median(y[oot]))
        # TEC (2nd plot): the flux-0 baseline line is a single RED SOLID
        # horizontal line; the folded-average curve is the black solid line.
        # The curve is drawn first and the red 0-line on top, so the baseline
        # stays visible even where the out-of-transit band is dense.
        for dx in (0.0, 1.0):
            ax.plot(x + dx, y, "-", color="k", lw=1.6,
                    label="folded average" if dx == 0 else None)
        ax.axhline(0.0, color="r", lw=1.8, ls="-")
        lo = full["sigfa1"] * full["depsig_ppm"]            # ppm
        ax.axhline(lo, color="steelblue", lw=1.4,
                   label="+/- FA1 (1-sigma level)")
        ax.axhline(-lo, color="steelblue", lw=1.4)
    ax.set_xlim(-0.25, 1.25)
    ax.set_xticks([-0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.25])
    ax.set_xticklabels(["-0.25", "0", "0.25", "0.5", "0.75", "1", "1.25"])
    if x.size:
        fa = full["sigfa1"] * full["depsig_ppm"]
        lo = min(float(np.nanmin(y)), -fa)
        hi = max(float(np.nanmax(y)), fa)
        span = max(hi - lo, 200.0)
        ax.set_ylim(lo - 0.12 * span, hi + 0.12 * span)
    ax.yaxis.set_major_locator(ticker.MaxNLocator(nbins=9, integer=True))
    ax.set_xlabel("Phase")
    ax.set_ylabel("Flux (ppm)")
    ax.set_title("Phase-folded average + FA1 significance", fontsize=10)
    ax.legend(loc="center right", fontsize=8, framealpha=0.85)
    # grey wrap-around box (L1061) + feature markers, as in row 1:
    # bottom ^ at pri/sec (black) + ter (white), top v at the positive
    lo, hi = ax.get_ylim()
    ax.add_patch(plt.Rectangle((0.75, lo), 0.5, hi - lo, facecolor="#D3D3D3",
                               edgecolor="none", alpha=0.35, zorder=0))
    mkr = dict(markersize=6.5, zorder=9)
    ax.plot(full["prilowtime"], lo, marker="^", color="k", ls="none", **mkr)
    # Absent events (sec/ter/pos significance = 0): TEC's markers sit at
    # phase -2*period -- outside the [-0.25, 1.25] axis -- hence invisible;
    # so we simply omit them (no marker at the -0.25 edge).
    if full.get("sec_found", True):
        ax.plot(full["seclowtime"], lo, marker="^", color="k", ls="none", **mkr)
    if full.get("ter_found", True):
        ax.plot(full["terlowtime"], lo, marker="^", mfc="white", mec="k", mew=1.1,
                ls="none", markersize=6.5, zorder=9)
    if full.get("pos_found", True):
        ax.plot(full["sechightime"], hi, marker="v", color="k", ls="none", **mkr)


def _feature_phase(bx, by, ref, positive=False, radius=0.25):
    """Phase of the binned extremum (argmin of a dip / argmax of a positive
    peak) nearest the reference phase `ref`.  Wrap-aware: also inspects the
    ref-P and ref+P copies so a dip sitting near 0 is found even if the
    reference is near -0.1.  Returns `ref` when there is no data."""
    bx = np.asarray(bx, float); by = np.asarray(by, float)
    if not by.size or not np.all(np.isfinite(by)):
        return float(ref)
    best = (float(ref), None)
    for c in (0.0, -1.0, 1.0):
        d = np.abs(bx - (ref + c))
        sel = d < radius
        if not sel.any():
            continue
        yy = by[sel]; xx = bx[sel]
        i = int(np.argmax(yy) if positive else np.argmin(yy))
        cand = float(xx[i] - c)
        dist = abs(cand - ref)
        if best[1] is None or dist < best[1]:
            best = (cand, dist)
    return best[0]


def _roundflat_model(ph_unit, model_ppm, knee_frac=0.90):
    """The plotted model.  If the model already has a flat bottom (the TEC
    trapezoid: a substantial share of its in-transit points sit at the full
    depth) it is plotted AS-IS -- that *is* the model TEC runs.  Otherwise
    (limb-darkened flanks) it is read as TEC's draws in the pages: rounded
    ingress/egress going to a flat bottom at ~knee_frac of the full depth.
    Same dip centre and full depth either way; exactly flat out of transit.
    Returns (phase, model_ppm, dip_centre_phase)."""
    ph = np.asarray(ph_unit, float)
    mm = np.asarray(model_ppm, float)
    depth = float(-np.nanmin(mm))
    if not np.isfinite(depth) or depth <= 0:
        return ph, np.zeros_like(ph), float(np.nanmedian(ph))
    d = np.clip(-mm, 0.0, None)                            # 0..depth profile
    # Dip centre = MIDPOINT of the flat-bottom region.  np.argmin of a
    # trapezoid would land on the *left edge* of the flat bottom (the first
    # minimum point), which visually shifts the plotted model half a bottom
    # width to the right of where the dip actually is.
    mn = float(np.nanmin(mm))
    flat = np.abs(mm - mn) <= max(0.001 * abs(depth), 1e-12)
    c = float(np.mean(ph[flat])) if np.any(flat) else float(ph[int(np.nanargmin(mm))])
    intrans = d > 1e-9
    flatfrac = float(np.mean(d[intrans] >= 0.999 * depth)) if intrans.any() else 0.0
    if flatfrac >= 0.25:                                   # flat-bottom model (TEC trapezoid)
        return ph, mm.astype(float, copy=True), c
    normdepth = np.clip(d / (knee_frac * depth), 0.0, 1.0)  # rounded flanks, flat top
    return ph, (-normdepth * depth).astype(float), c


def _folded_average(ph_unit, flux_ppm, half_phase, ngrid=2001):
    """TEC's second-row curve: the AVERAGE of the phase-folded light curve --
    a rolling median evaluated on a coarse phase grid, so the panel reads as
    a clean transit-shaped curve (the dip, and any sec/ter/pos structure)
    sitting on a low-noise baseline instead of the raw scatter.
    Returns (phase_grid, avg_ppm) over one full period span."""
    ph = np.asarray(ph_unit, float)
    y = np.asarray(flux_ppm, float)
    n = ph.size
    if n < 8:
        return np.array([]), np.array([])
    order = np.argsort(ph)
    ph = ph[order]; y = y[order]
    lo, hi = float(ph.min()), float(ph.max())
    grid = np.linspace(lo, hi, ngrid)
    out = np.empty(ngrid)
    for k, p in enumerate(grid):
        a = np.searchsorted(ph, p - half_phase, side="left")
        b = np.searchsorted(ph, p + half_phase, side="right")
        out[k] = float(np.median(y[a:b])) if b > a else np.nan
    return grid, out


def _moving_smooth(x, z, wphase):
    """Windowed moving average (|x - xi| < wphase) on a sorted phase grid --
    O(n) with a prefix sum.  A light final pass over the smoothn output so the
    in-transit dip reads with no fluctuations (the TEC row-2 signal) while the
    slow out-of-transit variability is kept."""
    lo = np.searchsorted(x, x - wphase, side="left")
    hi = np.searchsorted(x, x + wphase, side="right")
    cs = np.concatenate([[0.0], np.cumsum(z, dtype=float)])
    n = np.maximum(hi - lo, 1)
    return (cs[hi] - cs[lo]) / n


def _folded_smooth(ph_unit, flux_ppm, ma_phase=0.012):
    """TEC's second-row curve: the phase-folded light curve smoothed with the
    pipeline's OWN robust GCV smoother -- ``smoothn`` (Garcia 2010 port,
    C.J. Burke, in this repo's code/), the same tool the TEC flux
    conditioning uses -- followed by a light windowed moving average so the
    result reads as ONE clean transit dip with no in-transit fluctuations and
    only slow, smooth variability out of transit (the TEC row-2 signal).
    Returns (phase, smoothed_ppm)."""
    ph = np.asarray(ph_unit, float)
    y = np.asarray(flux_ppm, float)
    ok = np.isfinite(ph) & np.isfinite(y)
    ph = ph[ok]; y = y[ok]
    if ph.size < 16:
        return np.array([]), np.array([])
    order = np.argsort(ph)
    ph = ph[order]; y = y[order]
    try:
        import smoothn as _smth                               # TEC pipeline smoother
        z = np.asarray(_smth.smoothn(y, robust=True)[0], float)
        if ma_phase and ma_phase > 0:
            z = _moving_smooth(ph, z, float(ma_phase))
        return ph, z
    except Exception:
        # no smoothn available: fall back to a rolling median (~0.4 transit width)
        return _folded_average(ph, y, max(0.005, (ph.max() - ph.min()) / 72.0))


def _model_dip_center(x, y):
    """Phase of a model transit dip's CENTRE.  The transit is a flat-bottom
    trapezoid, so argmin would land on one EDGE of the floor -- using the mean
    of the whole floor (the deepest 5% of the model) gives the true centre
    that a single-point argmin would miss."""
    x = np.asarray(x, float); y = np.asarray(y, float)
    if not y.size or not np.all(np.isfinite(y)):
        return 0.0
    lo, hi = float(np.nanmin(y)), float(np.nanmax(y))
    span = max(hi - lo, 1e-12)
    bot = y <= lo + 0.10 * span
    if not np.any(bot):
        return 0.0
    bx = x[bot]
    # centre of the floor, folded around its own median so a floor that wraps
    # the 0/1 boundary still averages to its true centre (primary sits near 0)
    c = float(np.median(bx))
    return float(np.mean(bx - np.round(bx - c)))


def _detail_yaxis(ax):
    """Give the y-axis more (ppm) detail: finer major steps + minor ticks so
    the depth scale is actually readable rather than just 0 and -2000."""
    import matplotlib.ticker as ticker
    lo, hi = ax.get_ylim()
    if (hi - lo) <= 0:
        return
    ax.yaxis.set_major_locator(ticker.MaxNLocator(nbins=10, integer=True))
    ax.yaxis.set_minor_locator(ticker.AutoMinorLocator(2))
    ax.tick_params(axis="y", which="major", pad=3, labelsize=8)
    ax.tick_params(axis="y", which="minor", labelsize=6)
    ax.tick_params(axis="x", labelsize=8)


def _feature_depth(bx, by, ph, positive, radius, base):
    """Magnitude of the dip/peak in the binned curve nearest `ph` (relative to
    baseline `base`).  0 when there is no signal there."""
    bx = np.asarray(bx, float); by = np.asarray(by, float)
    if by.size == 0:
        return 0.0
    win = np.abs(bx - ph) < radius
    if not win.any():
        return 0.0
    yy = by[win]
    val = float(np.max(yy) if positive else np.min(yy))
    mag = (val - base) if positive else (base - val)
    return max(mag, 0.0)


def _zoom(ax, title, center, bins, model_phase, model_ppm, bins_dx, model_dx,
          scale, depth, durophase, halves=None):
    """Zoom panel centred on the measured feature phase `center`.

    The binned data (error bars, folded curve via `bins_dx` offsets) and the
    transit model (shifted by `model_dx`, scaled by `scale`) are drawn so that
    the dip / positive peak lands at the horizontal centre of the panel.  The
    y-axis autoscales to the window content (baseline kept in view) and has fine
    ppm ticks so more depth values show."""
    half = 1.5 * durophase
    xlo, xhi = center - half, center + half
    yvals = [np.array([0.0])]                       # always keep the baseline in view
    if bins[0].size:
        bx, by, be = np.asarray(bins[0]), np.asarray(bins[1]), np.asarray(bins[2])
        for dx in bins_dx:
            xx = bx + dx
            win = (xx >= xlo) & (xx <= xhi)
            if not win.any():
                continue
            ax.errorbar(xx[win], by[win], yerr=be[win], fmt="none",
                        ecolor="steelblue", capsize=1, lw=0.8)
            ax.plot(xx[win], by[win], ".", ms=4, color="steelblue")
            yvals += [by[win], by[win] + be[win], by[win] - be[win]]
    if model_phase is not None and model_ppm is not None:
        # Full model (flat out-of-transit baseline + dip), as in rows 1-2.
        mp = np.asarray(model_ppm, float)
        mx, my = np.asarray(model_phase) + model_dx, mp * scale
        win = (mx >= xlo) & (mx <= xhi)
        if win.any():
            ax.plot(mx[win], my[win], "-", color="k", lw=1.6)   # TEC: model = lc 7 (black)
            yvals.append(my[win])
        # TEC Primary zoom (modshift.cpp L1087): the ingress ("left") half
        # model in RED and the egress ("right") half model in GREEN -- each
        # the same shape scaled to the TAT-measured ingress/egress depth and
        # clipped to its own side of the dip -- so an ingress/egress depth
        # (shape) asymmetry is directly visible (the TAT / siglr test).
        if halves is not None:
            lscale, rscale = halves
            wl = win & (mx < center)
            wr = win & (mx > center)
            if wl.any():
                yv = mp[wl] * scale * lscale
                ax.plot(mx[wl], yv, "-", color="r", lw=1.6)
                yvals.append(yv)
            if wr.any():
                yv = mp[wr] * scale * rscale
                ax.plot(mx[wr], yv, "-", color="g", lw=1.6)
                yvals.append(yv)
    ax.set_xlim(xlo, xhi)
    # exactly three x ticks: centre and centre +- T14/P
    # (modshift.cpp L1076: xtics spacing = (3*tend - 3*tstart)/3 / period,
    # with tstart/-tend = the model half-width -> spacing = T14/P);
    # angled + small so the tight labels do not overlap
    t3 = [center - durophase, center, center + durophase]
    ax.set_xticks(t3)
    ax.set_xticklabels(["%.3f" % v for v in t3], fontsize=6.8, rotation=25,
                       ha="right")
    ymin = min(float(np.nanmin(v)) for v in yvals if v.size and np.any(np.isfinite(v)))
    ymax = max(float(np.nanmax(v)) for v in yvals if v.size and np.any(np.isfinite(v)))
    ymin = min(ymin, 0.0); ymax = max(ymax, 0.0)     # keep 0 in frame
    span = max(abs(ymin), abs(ymax), abs(depth), 1e-6)
    pad = 0.14 * span
    ax.set_ylim(ymin - pad, ymax + pad)
    ax.set_xlabel("Phase")
    ax.set_ylabel("Flux (ppm)")
    ax.set_title("%s" % title, fontsize=11)
    _detail_yaxis(ax)


def _demo_inputs(noise_ppm=25.0, sec_amp_ppm=None, seed=1):
    """~12 transits over 60 days; optional secondary signal for the table."""
    rng = np.random.default_rng(seed)
    cadence = 120.0 / 86400.0
    t = np.arange(0.0, 60.0, cadence)
    period = 5.0
    epoch = 2.5
    duration = 0.0625              # ~1.5 h
    depth_rel = 250e-6
    phase_d = period * _phase_c_unit(t, period, epoch)
    z = np.abs(phase_d)
    model = np.full_like(t, 1.0)
    model[z <= duration / 2.0] = 1.0 - depth_rel
    flux = model + rng.normal(0.0, noise_ppm / 1e6, size=t.size)
    if sec_amp_ppm:
        secph = period * _phase_c_unit(t, period, epoch + 0.5 * period)
        secmodel = np.where(np.abs(secph) <= duration / 2.0, -sec_amp_ppm / 1e6, 0.0)
        flux = flux + secmodel
    return t, flux, period, epoch, duration, depth_rel * 1e6


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate the TEC model-shift page (standalone).")
    ap.add_argument("--time")
    ap.add_argument("--flux")
    ap.add_argument("--model")
    ap.add_argument("--data", help="single file: 2 col (time flux) or 3 col (time flux model)")
    ap.add_argument("--period", type=float, default=None, help="period (days)")
    ap.add_argument("--epoch", type=float, default=None, help="transit mid-time (days)")
    ap.add_argument("--depth-ppm", type=float, default=None)
    ap.add_argument("--duration", type=float, default=None, help="full transit duration (days)")
    ap.add_argument("--shape", choices=["trapezoid", "box"], default="trapezoid")
    ap.add_argument("--label", default="")
    ap.add_argument("-o", "--out", default="modshift_page.pdf")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--demo-secondary", type=float, default=None,
                    help="add a secondary signal (ppm) for the demo table")
    args = ap.parse_args(argv)

    if args.demo:
        if args.period is None: args.period = 5.0
        if args.epoch is None: args.epoch = 2.5
        t, flux, period, epoch, dur, dep = _demo_inputs(sec_amp_ppm=args.demo_secondary)
        full = make_modshift_page(t, flux, model=None, period=period, epoch=epoch,
                                  depth_ppm=dep, duration_days=dur, shape=args.shape,
                                  label=args.label or "DEMO", out_pdf=args.out)
    else:
        if args.data:
            arr = np.atleast_2d(np.loadtxt(args.data))
            if arr.ndim == 1:
                arr = arr.T
            t, flux = arr[:, 0], arr[:, 1]
            model = arr[:, 2] if arr.shape[1] > 2 else None
        elif args.time and args.flux:
            t = np.loadtxt(args.time); flux = np.loadtxt(args.flux)
            model = np.loadtxt(args.model) if args.model else None
        else:
            ap.error("provide --data, or --time/--flux [and --model], or --demo")
        if args.period is None or args.epoch is None or (model is None and (args.depth_ppm is None or args.duration is None)):
            ap.error("non-demo run needs --period, --epoch, and (model file or --depth-ppm/--duration)")
        full = make_modshift_page(t, flux, model=model, period=args.period, epoch=args.epoch,
                                  depth_ppm=args.depth_ppm, duration_days=args.duration,
                                  shape=args.shape, label=args.label, out_pdf=args.out)

    print("Wrote: %s" % args.out)
    for k in ("sigpri", "sigsec", "sigter", "sigpos", "sigfa1", "sigfa2", "fred",
              "sigoe", "dmm", "shape", "siglr"):
        print("  %-8s = %.4g" % (k, full[k]))
    print("  flags  :", {k: v for k, v in _flags(full).items() if v})
    return 0


if __name__ == "__main__":
    sys.exit(main())
