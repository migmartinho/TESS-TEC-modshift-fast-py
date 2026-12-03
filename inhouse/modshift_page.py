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

from __future__ import annotations

import argparse
import datetime
import math
import os
import subprocess
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import ticker  # noqa: E402

# The transit light-curve model: a faithful, dependency-free re-host of the
# transitleastsquares (TESS SPOC / TEC) model, i.e. the flat-bottomed,
# limb-darkened light curve TEC/SPOC fits and draws (see tlc_model.py header).
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import tlc_model  # noqa: E402
import config  # noqa: E402  (cfgget: read a config section with parity fallback)


# ============================================================================
#  Optional sub-step timing sinks (purely additive; None = no timing, zero
#  overhead).  A sink is a plain dict; `_sink(times, key)` creates a fresh
#  sub-dict `times[key]` for a sub-step to fill.  The sinks never touch the
#  statistics (they only read n/wmax-style sizes the code already computes),
#  so every path with `times=None` is byte-identical to before.
# ============================================================================
def _pc() -> float:
    """High-resolution monotonic clock (module scope on purpose: the public
    functions below take an array argument named `time`, which would shadow
    the `time` module inside their bodies)."""
    return time.perf_counter()


def _sink(times: dict | None, key: str) -> dict | None:
    """Fresh sub-sink ``times[key]`` for one sub-step (None when ``times`` is).

    Callers pass the returned dict on as the `times=` sink of the sub-step
    they timed, so the sub-step's keys land under ``times[key]``.
    """
    if times is None:
        return None
    sub: dict[str, Any] = {}
    times[key] = sub
    return sub


def _pass_postprocess(sink: dict | None) -> None:
    """Fill the derived fields of a `_do_shift` pass sink (dt / other).

    `other` = pass wall time minus the two instrumented hot calls
    (outlier-keep rejection and the correlation shift scan) -- the phase/sort
    bookkeeping, the gated start/end scan, the cumsum shift permutation and
    the peak/FA/FRed/DMM-pool logic.
    """
    if sink is None:
        return
    sink["other"] = max(
        0.0, sink.get("dt", 0.0)
        - sink.get("outlier_keep", 0.0) - sink.get("correlate", 0.0))


class ModshiftDeclined(ValueError):
    """A clean, *expected* "nothing to report" for this TCE -- NOT an error.

    Raised by the modshift engine when the stage legitimately cannot produce
    statistics for the given input: no usable trapezoid fit (no valid depth
    seed, or the minimiser did not converge) or a flat/no-signal model (no
    in-transit structure). The driver treats this as a *decline* (a distinct
    status, reported and explained) rather than a crash, and it never
    fabricates a substitute model to force a page.

    It is a ``ValueError`` subclass for backward compatibility (existing
    ``except ValueError`` handlers and ``tests/agent/probes/degenerate_sweep.py``
    keep catching it), but the driver catches it specifically to emit the
    distinct "declined" status (the F4 fix).
    """


# ============================================================================
#  Low-level numerical helpers (faithful ports from modshift.cpp)
# ============================================================================
def _inverfc(p: float) -> float:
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


def _mad(x: np.ndarray) -> float:
    """Median absolute deviation (MAD) of the array x."""
    med = np.median(x)
    return float(np.median(np.abs(x - med)))


def _mode(x: np.ndarray) -> float:
    """Most frequent value (mode) of the array x."""
    x = np.asarray(x)
    vals, counts = np.unique(x, return_counts=True)
    return float(vals[np.argmax(counts)])


def _phase_c_unit(t: np.ndarray, period: float, epoch: float) -> np.ndarray:
    """C++ phase frame [-0.25, 0.75) with 0 at the epoch (modshift.cpp L540-546),
    NOT the centred [-0.5, 0.5) frame.  The frame is load-bearing:
    (a) the DO_SHIFT outlier-rejection neighbourhood is a raw
    |phase_i - phase_j| < window test that has a discontinuity at the frame
    wrap, and C++'s wrap sits at 0.75P (in-house used to put it at 0.5P,
    i.e. on top of the secondary, breaking local medians there), and
    (b) the TAT left/right split (phase <= 0 || phase > 0.5) is defined in
    C++ terms.  Both must use this frame for parity."""
    ph = ((t - epoch) / period) % 1.0
    return np.where(ph > 0.75, ph - 1.0, ph)


def _scale(flux_rel: np.ndarray, model_rel: np.ndarray) -> float:
    """MODSCALE (L471): RMS-optimal scale  argmin_s sum((flux - s*model)^2)
    = sum(flux*model)/sum(model^2), where flux/model sit in the SAME
    zero-baseline representation as the C++ (model normalised to its own
    out-of-transit level via baseflux = MODE(model), flux offset by that
    same baseflux -- NOT by the flux median; a different flux offset
    biases the numerator by  offset*sum(model), a ~3% scale error here).
    The closed form equals the C++'s search to its 1e-8 convergence."""
    fx = np.asarray(flux_rel, float)
    mo = np.asarray(model_rel, float)
    den = float(np.sum(mo * mo))
    if den <= 0.0:
        return 1.0
    return float(np.sum(fx * mo) / den)


# Memory ceiling (in band x wmax elements) for the per-window work in
# _outlier_keep.  The results are EXACT order statistics computed per row, so
# they are independent of the band size (verified:
# tests/agent/probes/band_outlier_keep_check.py); the band only bounds peak memory for
# very long federated light curves.  Rationale (2026-11-06): the old single
# (n x wmax) gather/sort materialized n x wmax floats at once -- e.g. 629 925
# points with max window 103 621 = 486 GiB, which crashed TIC383648251 p4 and
# would be far beyond a 16-32 GiB workstation for the same TCE.  At the 32 M
# element ceiling the peak working set is ~3 x 32 M x 8 B ~= 0.8 GiB (gather +
# one partition copy + the bool mask), safe on a 16 GiB machine.  This is a
# resource policy, not a parity knob: the emitted keep set is identical for
# any band size.
_OUTLIER_KEEP_MAX_ELMS = 32_000_000
# Concurrent bands: at most this many bands' scratch (~0.8 GiB each at the
# 32 M-element ceiling) may be in flight at once while _outlier_keep works.
# Bands are independent (exact per-row order statistics; disjoint local
# slices; the gather/partition C kernels release the GIL), so the result is
# bit-identical for any concurrency -- this is throughput policy, not a
# parity knob, and deliberately has no config.yaml entry (2026-11-06,
# user-approved: default 2, hard-capped at 4 in the code).  Memory: K=2
# adds ~1.6 GiB in flight -> a heavy job peaks ~3 GiB, comfortable on a
# 16 GiB workstation with several jobs; K=1 gives ~2 GiB.  This also
# removes a whole crash class: the old unbounded single gather requested
# 486 GiB for TIC383648251 p4 (numpy _ArrayMemoryError / kernel OOM); the
# banded+bounded path bounds peak memory for any curve length.
_OUTLIER_KEEP_CONCURRENT_BANDS = 2


def _outlier_keep(resid: np.ndarray, phase: np.ndarray,
                  window: float, times: dict | None = None) -> np.ndarray:
    """Per-point local-median MAD rejection (DO_SHIFT L604-651). phase/window in same units.

    `times` (optional) is a sub-step timing sink.  When given, it receives
    the sizes the rejection is run at (n, wmax, band) and which branch ran
    ('banded' or 'nan-fallback') -- metadata only, the keep set is unchanged.

    Vectorized 2026-10-27 (parity-preserving): each point's window
    segment resid_s[lo[i]:hi[i]] is gathered with a sliding-window view
    (padding outside the segment masked to +inf), and the per-row median
    uses exactly np.median's even rule (v[k-1] + v[k])/2.  Medians of the
    same value sets are order-independent, so this is bit-identical to
    the former per-point np.median loop (verified:
    tests/agent/probes/vectorize_outlier_keep_check.py -- keep sets identical on
    all 30 anchored-batch calls, and 11 parity stats x 6 pages
    bit-identical; measured 0.71 s -> 0.16 s (4.3x) on the 87 270-point
    page, full page 3.87 s -> 2.24 s).

    Banded 2026-11-06 (memory-bound, still bit-identical): the per-row median
    needs only the exact k-th and (k-th or (k-1)-th) smallest values of that
    row's window multiset, so the (n x wmax) gather is processed in bands of
    at most _OUTLIER_KEEP_MAX_ELMS / wmax rows and np.partition (an exact
    selection, O(w) per row) supplies the two middle values -- the same
    values the old full np.sort produced, with the same (up + dn)/2 arithmetic.
    This caps peak working memory at ~O(band x wmax) for arbitrarily long
    light curves (a single (629 925 x 103 621) float64 matrix -- 486 GiB --
    previously crashed TIC383648251 p4, and would exceed a 16-32 GiB
    workstation for the same data) while the output keep set stays
    bit-identical for any band size (tests/agent/probes/band_outlier_keep_check.py).

    Concurrency (2026-11-06): at most _OUTLIER_KEEP_CONCURRENT_BANDS bands
    (hard-capped at 4) are worked at once; bands are independent and write
    disjoint slices, so the keep set stays bit-identical for any
    concurrency.  This caps scratch at ~K x 0.8 GiB while parallelizing
    the C work (gather/partition release the GIL).

    NaN inputs fall back to the loop, since selection-based medians do not
    propagate NaN the way np.median does.

    Contract: window > 0.  With window <= 0 every window is 0-wide, and this
    function is undefined (the 2026-10-27 reference crashed as well, in
    numpy's "negative dimensions" allocation; the C++ original's MEDIAN of an
    empty set is likewise undefined).  The engine never reaches this:
    outlier_rejection_window_days is pinned to 0.02043981 (mirroring C++ L602
    detrenddur), so this guard only turns a misconfiguration into a clear
    error.
    """
    if window <= 0.0:
        raise ValueError("window must be > 0 (engine pins "
                         "outlier_rejection_window_days > 0)")
    n = resid.size
    if n < 3:
        return np.ones(n, dtype=bool)
    sigma = 1.4826 * _mad(resid)
    if sigma <= 0.0:
        return np.ones(n, dtype=bool)
    sigreject = math.sqrt(2.0) * _inverfc(1.0 / n)
    order = np.argsort(phase)
    resid_s = resid[order]
    phase_s = phase[order]
    lo = np.searchsorted(phase_s, phase_s - window)
    hi = np.searchsorted(phase_s, phase_s + window)

    if not bool(np.isnan(resid_s).any()):
        widths = hi - lo                                  # >= 1: every window contains i
        wmax = int(widths.max())
        if times is not None:
            times["branch"] = "banded"
            times["n"] = int(n)
            times["wmax"] = int(wmax)
        k = widths // 2
        j_lo = k - (1 - (widths % 2))                       # odd: == k; even: k-1
        # Tail-pad so every window row [lo[i], lo[i]+wmax) is in range (a view;
        # per-row padding past the true segment is masked to +inf below, so it
        # sorts after every real value and can never occupy a middle rank).
        resid_p = np.concatenate([resid_s, np.full(wmax - 1, np.inf)])
        swv = np.lib.stride_tricks.sliding_window_view(resid_p, wmax)
        # Banded gather: at most band x wmax floats in flight (see
        # _OUTLIER_KEEP_MAX_ELMS) instead of the old single n x wmax matrix.
        band = max(1, min(int(n), _OUTLIER_KEEP_MAX_ELMS // max(1, wmax)))
        if times is not None:
            times["band"] = int(band)
        local = np.empty(n)
        spans = [(s, min(n, s + band)) for s in range(0, n, band)]

        def _band(s0: int, e0: int) -> None:
            """One band: gather, mask true padding, exact k/j selections, write.

            Bands are independent: the k-th / j-th smallest of each row's
            multiset is exact (ties can't move it) and each band writes only
            its own disjoint slice of `local`.  So any order or degree of
            parallelism yields a bit-identical result.
            """
            row_ar = np.arange(e0 - s0)
            segs = swv[lo[s0:e0]]                           # (B, wmax) gather copy
            segs = np.where(np.arange(wmax)[None, :] >= (widths[s0:e0][:, None]),
                            np.inf, segs)                   # mask true padding
            # Exact per-row order statistics (partition is an exact selection:
            # the k-th / j-th smallest of each row's multiset, the same values
            # the old m2[k] / m2[j] sort produced) with the same arithmetic.
            up = np.partition(segs, kth=k[s0:e0], axis=1)[row_ar, k[s0:e0]]
            dn = np.partition(segs, kth=j_lo[s0:e0], axis=1)[row_ar, j_lo[s0:e0]]
            local[s0:e0] = (up + dn) / 2.0

        if _OUTLIER_KEEP_CONCURRENT_BANDS > 1 and len(spans) > 1:
            # Bounded concurrency (see _OUTLIER_KEEP_CONCURRENT_BANDS): at
            # most K bands' scratch in flight (~0.8 GiB each), hard-capped at
            # 4 bands' worth.  The gather/partition C kernels release the GIL,
            # so threads parallelize the CPU work without extra memory.
            workers = min(_OUTLIER_KEEP_CONCURRENT_BANDS, 4, len(spans))
            with ThreadPoolExecutor(max_workers=workers) as ex:
                list(ex.map(lambda se: _band(*se), spans))
        else:
            for s0, e0 in spans:
                _band(s0, e0)
    else:
        # NaN-safe fallback: np.median propagates NaN; the original loop.
        if times is not None:
            times["branch"] = "nan-fallback"
            times["n"] = int(n)
        def _loc(i: int) -> float:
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
def _center_and_geometry(t: np.ndarray, flux: np.ndarray, model: np.ndarray,
                         period: float, epoch: float,
                         st: dict | None = None) -> dict[str, Any]:
    """Step the epoch back into the data span and derive the shared
    transit-geometry dict: relative flux/model arrays (C++ zero
    baseline), tstart/tend in days, duration, fullmoddepth and cadence.

    `st` is the (optional) `stats` config section (inhouse/config.py); the
    only key read here is `fallback_half_duration_days` (the geometry
    fallback when the model has no in-transit width).
    """
    t = np.asarray(t, float)
    flux = np.asarray(flux, float)
    model = np.asarray(model, float)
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
        tstart = float(dev_ph.min())
        tend = float(dev_ph.max())
        # NOTE (2026-10-26 edge-behavior audit): C++ mirrors the window when
        # the deviant blob is found on one side (modshift.cpp L219-222);
        # that fallback is part of the reported gate-scan defect and was
        # removed here (see inhouse/docs/iterations/decision_inhouse_vs_tec.md, "Edge-behavior
        # audit").  It is also unreachable for this engine -- the
        # trapezoid is centered on the epoch, so the deviant blob always
        # surrounds phase 0 and the gate satisfies tstart < 0 < tend
        # (all 30 anchored-batch pages; see tests/agent/probes/gate_branch_probe.py).
        duration = tend - tstart
    else:                                                    # L224-228
        half = config.cfgget(st, "fallback_half_duration_days", 0.0208333)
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
def _do_shift(t: np.ndarray, flux_rel: np.ndarray, model_rel: np.ndarray,
              geom: dict[str, Any], st: dict | None = None,
              times: dict | None = None) -> dict[str, Any]:
    """DO_SHIFT (modshift.cpp L529-897) port: MAD-reject outliers, scale the
    model, then scan all phase shifts for the best chi2 at the primary,
    secondary, tertiary and positive peak.

    `st` is the (optional) `stats` config section (inhouse/config.py); the
    keys read here are the outlier-rejection window, the no-signal gate,
    the event-finding band width factors, the chi2med/FRed pool parameters
    and the FA1/FA2 trial counts.  All fall back to the parity values.

    `times` (optional) is a sub-step timing sink for one DO_SHIFT pass; it
    receives the wall of the outlier-keep rejection and the correlation
    shift scan (plus outlier-keep size metadata).  The caller fills `dt`;
    `other` is then derived by `_pass_postprocess`.  Statistics unchanged.

    Returns a result dict (ok, kept arrays, sigpri/sigsec/sigter/sigpos,
    depfacs, event phase times, FRed, depsig, the convolved-depth profile
    and the pooled statistics).
    """
    period = geom["period"]
    epoch = geom["epoch"]
    dur = geom["duration"]
    window = config.cfgget(st, "outlier_rejection_window_days", 0.02043981)  # C++ L602: FIXED detrenddur (days)
    R = {"ok": False}
    t = np.asarray(t, float)
    flux_rel = np.asarray(flux_rel, float)
    model_rel = np.asarray(model_rel, float)
    if t.size < 3 or dur <= 0:
        return R

    # phase + sort (L540-549)  [phase in DAYS]
    phase = period * _phase_c_unit(t, period, epoch)
    order = np.argsort(phase)
    t = t[order]
    flux_rel = flux_rel[order]
    model_rel = model_rel[order]
    phase = phase[order]

    midti = int(np.argmin(np.abs(phase)))                    # L551-560
    if not np.any(np.abs(model_rel) > config.cfgget(st, "flat_model_gate", 1e-10)):    # L562-583 no in-transit model
        R.update(ok=True, kept_phase=phase, kept_flux=flux_rel, kept_model=model_rel)
        return R

    model_rel = model_rel * _scale(flux_rel, model_rel)      # L586-596
    resid = flux_rel - model_rel
    if times is not None:
        _t_ok = _pc()
    keep = _outlier_keep(resid, phase, window, times)         # L604-651
    if times is not None:
        times["outlier_keep"] = _pc() - _t_ok
    t = t[keep]
    flux_rel = flux_rel[keep]
    model_rel = model_rel[keep]
    phase = phase[keep]
    n = phase.size
    if n < 2:
        return R
    # C++ L636-650 (midti bookkeeping): the pre-rejection midti index is
    # COMPACTED in place -- every removed point that precedes it shifts one
    # kept point into its position -- it is NOT recomputed as an argmin over
    # the kept array.  The two rules agree whenever the original midti
    # point survives rejection (the normal single-transit case), but on
    # multi-dip light curves every transit folds to phase ~0, so if the
    # original anchor is rejected the C++ rule lands on its immediate kept
    # successor in phase order, while a fresh argmin lands on the globally
    # closest kept point (any transit).  0000000427240420 p1 is the
    # measured case: anchor t=1758.860 (|ph|=2.4e-5) is rejected; C++
    # successor t=1761.659 (model -51391 ppm) -> tdepth -52706 ppm ->
    # Pri 927.09 (published); fresh argmin t=3566.561 (model -75763 ppm)
    # -> tdepth -77699 ppm -> Pri 1386.66.  Provenance:
    # tests/agent/probes/s1_flux_parity_427240420.py.
    removed_before = int(np.sum(~keep[:midti]))
    midti = min(midti - removed_before, n - 1)
    model_rel = model_rel * _scale(flux_rel, model_rel)      # L653-662

    tdepth = float(model_rel[midti])                          # L667 (baseflux=0 rel.)
    halfwidth = 0.5 * dur                                     # days

    # transit start/end indices (C++ L683-700): a SINGLE gated scan in
    # ascending phase -- startti is the point just before phase crosses
    # -halfwidth (j-1, so it CAN be -1 when the first point is already past
    # the gate), and endti is the FIRST point AFTER that with |phase| >
    # halfwidth (the egress edge).
    #
    # PARITY CRITICAL -- the one-sided TAT halves (left = phase<=0 or >0.5,
    # right = 0<phase<=0.5; the model trapezoid stays epoch-centered).
    # LEFT half: the entry gate fires at the first in-transit point
    # (startti=S>=0) and the egress gate at the first OOT point (endti=E)
    # -> normal in-transit model terms j=S..E-1 (the 0<=s<e branch).
    # RIGHT half: the first sorted point is already in-transit, so the
    # entry gate fires at j=0 -> startti=-1, and the egress gate fires at
    # the first OOT point -> endti=E>0 (measured on all 30 anchored-batch
    # pages: tests/agent/probes/gate_branch_probe.py).  C++'s inner loop
    # for(j=-1; j<E; j++) then contains a j=-1 term reading data[-1]
    # (an out-of-bounds global that is zero in practice -> it contributes
    # data[i-1].flux^2) plus the j=0..E-1 in-transit model terms.
    # In-house reproduces the j=-1 term as its deterministic equivalent
    # (no OOB read) in the s<e branch below and intentionally takes only
    # that term: including vs omitting the j=0..E-1 terms moves TAT by
    # <=~0.1 (251878904 med: TAT 3.00 omit vs 2.98 include; C++ oracle
    # 3.014), in-house stays within the batch parity band (TAT gaps
    # <=0.065).  Co-response check under right-in-transit flux
    # perturbations: tests/agent/probes/tat_sminus1_perturb.py.  Disposition
    # (keep the ported behavior, 2026-10-26 audit):
    # inhouse/docs/iterations/decision_inhouse_vs_tec.md.
    startti = endti = 0
    sw1 = 0
    for j in range(n):
        if sw1 == 0 and phase[j] > -halfwidth:
            startti = j - 1                       # matches C++ `j-1` (may be -1)
            sw1 = 1
        if sw1 == 1 and abs(phase[j]) > halfwidth:
            endti = j
            sw1 = 2

    # ---- vectorized shift permutation (L702-726) ----
    A2 = np.concatenate([flux_rel, flux_rel])                # len 2n
    B2 = A2 * A2
    F2 = flux_rel * flux_rel
    F2 = np.concatenate([F2, F2])                            # flat = (flux-baseflux)^2, len 2n

    csF = np.concatenate([[0.0], np.cumsum(F2)])             # len 2n+1
    csB = np.concatenate([[0.0], np.cumsum(B2)])

    s, e = startti, endti
    i = np.arange(n)
    S1 = csF[i + max(s, 0)] - csF[i] if s > 0 else 0.0       # before (j < startti)
    S3 = csF[i + n] - csF[i + max(e, 0)]                      # after  (j >= endti)
    if 0 <= s < e:
        # normal path: inside-transit (data[i+j].flux - model[j])^2, j in [s,e)
        Mseg = model_rel[s:e]
        Wseg = e - s
        if times is not None:
            _t_co = _pc()
        outC = np.correlate(A2, Mseg, "valid")               # outC[k]=sum A2[k+m]*Mseg[m]
        if times is not None:
            times["correlate"] = _pc() - _t_co
            times["correlate_sizes"] = [int(A2.size), int(Mseg.size)]
        S2 = (csB[i + s + Wseg] - csB[i + s]) - 2.0 * outC[i + s] + float(np.dot(Mseg, Mseg))
    elif s < e:
        # s = -1 (one-sided TAT half): C++'s j=-1 term reads data[-1]
        # (OOB global, zero in practice) -> (flux[i-1] - 0)^2, zero at
        # i=0.  In-house uses that deterministic equivalent (no OOB read);
        # by parity it is the only term taken here (see the PARITY
        # CRITICAL block above for the measured impact of the literal
        # C++ j=0..e-1 model terms).
        S2 = np.concatenate([[0.0], B2[:n - 1]])
    else:
        S2 = 0.0                                              # empty inside loop (endti < startti)
    rms = np.sqrt(np.maximum(S1 + S2 + S3, 0.0) / n)
    rmsmin = float(rms.min())

    chi2 = n * rms * rms / (rmsmin * rmsmin)                 # L733-741
    shph = phase[(np.arange(n) + midti) % n]                 # data[midti+i].phase (days)
    nintrans = int(np.sum((shph > geom["tstart"]) & (shph < geom["tend"])))
    if nintrans == 0:
        # C++ L744-745: `if(nintrans==0) return;` -- clean early exit,
        # the statistics stay at their initial (zero) values and the
        # caller's row is all-zero.  (The previous in-house line
        # `nintrans = max(1, W)` referenced an undefined W and could only
        # raise NameError; the clamp was also dead -- the value is unused
        # before the return.  Restored to the literal C++ behavior,
        # 2026-10-27, tests/agent/probes/degenerate_sweep.py.)
        R.update(ok=True, kept_phase=phase, kept_flux=flux_rel, kept_model=model_rel)
        return R

    P = period
    tstart_p = geom["tstart"]
    tend_p = geom["tend"]
    wf = config.cfgget(st, "scan_pri_sec_width_fac", 4.0)

    def inside(pr: float, a: float, b: float) -> bool:
        """True when pr lies inside band [a, b] within +/- one period."""
        return ((a <= pr <= b) or (a - P <= pr <= b - P) or (a + P <= pr <= b + P))

    BIG = 1e20
    inlo = np.full(n, BIG)
    outlo = np.full(n, BIG)
    for k in range(n):
        pr = shph[k]
        if not inside(pr, wf * tstart_p, wf * tend_p):
            outlo[k] = chi2[k]
        else:
            inlo[k] = chi2[k]

    if inlo.min() < BIG:
        ipri = int(np.argmin(inlo))
        chi2inlow = float(inlo.min())
        prlo = float(shph[ipri])
    else:
        ipri = -1
        chi2inlow = BIG
        prlo = -2.0 * P
    if outlo.min() < BIG:
        isec = int(np.argmin(outlo))
        chi2outlow = float(outlo.min())
        seclo = float(shph[isec])
    else:
        isec = -1
        chi2outlow = BIG
        seclo = -2.0 * P
    if isec == -1:                                           # L772 fallback
        cand = np.where((shph > 0.4 * P) & (shph < 0.6 * P))[0]
        if cand.size:
            isec = int(cand[np.argmin(chi2[cand])])
            chi2outlow = float(chi2[isec])
            seclo = float(shph[isec])

    # Tertiary (L784-795) and positive peak (L798-809): best chi2 point
    # OUTSIDE the widened windows around primary AND secondary.  The C++
    # windows are  centre + widthfac*half-width  (NOT widthfac*(centre +
    # half-width) -- scaling the centre would move the excluded region to a
    # wrong phase and let the tertiary re-land on the secondary).  C++ uses
    # widthfac = 4 for the tertiary and widthfac = 6 for the positive peak.
    def off_prisec(pr: float, wf_: float) -> bool:
        """True when pr lies outside both the widened primary and the
        widened secondary band."""
        return (not inside(pr, prlo + wf_ * tstart_p, prlo + wf_ * tend_p) and
                not inside(pr, seclo + wf_ * tstart_p, seclo + wf_ * tend_p))

    terbest = BIG
    ter_ph = -2.0 * P                          # tertiary (L784-795)
    termfac = config.cfgget(st, "scan_tertiary_width_fac", 4.0)
    for k in range(n):
        pr = shph[k]
        if off_prisec(pr, termfac) and chi2[k] < terbest:
            terbest = chi2[k]
            ter_ph = pr
    chi2terlow = terbest

    chiouthigh = -BIG
    sechigh = -2.0 * P                     # positive peak (L798-809)
    posfac = config.cfgget(st, "scan_positive_width_fac", 6.0)
    for k in range(n):
        pr = shph[k]
        if off_prisec(pr, posfac) and chi2[k] > chiouthigh:
            chiouthigh = chi2[k]
            sechigh = pr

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
    def _pool_mask(wf_: float) -> np.ndarray:
        """Boolean mask of pool points: outside the primary and secondary
        bands (each including its +/- one-period copies)."""
        a1 = prlo + wf_ * tstart_p
        b1 = prlo + wf_ * tend_p
        a2 = seclo + wf_ * tstart_p
        b2 = seclo + wf_ * tend_p
        # NOTE: the C++ secondary "+period" clause (and the -period one) are
        # well-formed  (phase < a+P || phase > b+P)  -- NOT a tautology as a
        # stale comment once claimed -- but in the C++ phase frame
        # ([-0.25,0.75)P) the secondary band [sec+2tstart, sec+2tend] sits
        # fully inside the frame, so its +/-P copies are out-of-range and the
        # clauses are vacuous.  We keep real copies anyway so the mask stays
        # correct under any band/frame position.
        return (((shph < a1) | (shph > b1)) &
                ((shph < a1 + P) | (shph > b1 + P)) &
                ((shph < a1 - P) | (shph > b1 - P)) &
                ((shph < a2) | (shph > b2)) &
                ((shph < a2 + P) | (shph > b2 + P)) &
                ((shph < a2 - P) | (shph > b2 - P)))
    wf0 = config.cfgget(st, "pool_width_fac_start", 2.0)   # C++: widthfac = 2 at start
    pool_step = config.cfgget(st, "pool_width_fac_step", 0.01)
    pool_min_frac = config.cfgget(st, "pool_min_data_fraction", 0.1)
    pool = _pool_mask(wf0)
    ntmp = int(pool.sum())
    while ntmp < pool_min_frac * n and wf0 > -1.0e3:        # C++ while; cap = safety
        wf0 -= pool_step                              # once per pass (after the for)
        pool = _pool_mask(wf0)
        ntmp = int(pool.sum())
    if ntmp == 0:
        pool = np.ones(n, dtype=bool)
        ntmp = n

    chi2med = float(np.median(chi2[pool]))       # L825: median of the pool

    # FRed (C++ L831-843): SAME index pool -> rms of the residuals
    # (flux - model with the FINAL scaled model, L836) and the stdev of
    # the convolved depths  tdepth*(chi2-chi2med)/(chi2inlow-chi2med).
    #  C++ OVERWRITES rmsmin at L842, and depsig (L863) uses that value.
    all_resid = flux_rel - model_rel
    # C++ L831-843: the pooled value is the residual of the SAME point whose
    # phase passed the band test -- C++ collects  data[i+midti].flux -
    # data[i+midti].model  for the index i with  data[i+midti].phase  outside
    # the bands.  The in-house band test runs on shph[k] = phase[k+midti], so
    # the value at pool-index k is the residual of point (k+midti) -- NOT of k.
    resid_pool = all_resid[(np.arange(n) + midti) % n]
    denmed = (chi2inlow - chi2med)
    conv_pool = tdepth * (chi2[pool] - chi2med) / denmed if denmed != 0 else np.zeros(ntmp)
    rms_oot = float(math.sqrt(np.mean(resid_pool[pool] ** 2)))
    stdev_d = float(math.sqrt(np.mean((conv_pool - conv_pool.mean()) ** 2))) if ntmp > 1 else 0.0
    fred = float(math.sqrt(nintrans) * stdev_d / rms_oot) if rms_oot > 0 else 0.0
    rmsmin = rms_oot                                      # C++ L842: overwritten

    # FA thresholds (L846-847)
    fa1_trials = config.cfgget(st, "fa1_trials", 20000.0)
    fa2_trials = config.cfgget(st, "fa2_trials", 1.0)
    sigfa1 = math.sqrt(2.0) * _inverfc(dur / (period * fa1_trials))
    sigfa2 = math.sqrt(2.0) * _inverfc(dur / (period * fa2_trials))

    den = chi2inlow - chi2med

    def fac(c: float) -> float:
        """Depth factor (c - chi2med) / den for a chi2 value c."""
        if c >= BIG or c <= -BIG:
            c = chi2med
        return (c - chi2med) / den if den != 0 else 0.0
    depfacsec, depfacter, depfacpos = fac(chi2outlow), fac(chi2terlow), fac(chiouthigh)

    depsig = rmsmin / math.sqrt(nintrans) if nintrans > 0 else 0.0   # L863

    def sig(c: float) -> tuple[float, bool]:
        """Normalized significance of a chi2 value c (-tdepth weighting).

        Returns ``(value, not_applicable)``.

        * ``value`` is the C-faithful significance (UNCHANGED from the
          reference engine's behaviour -- do not alter for parity).
        * ``not_applicable`` is True when the 0.0 means "no computable shift
          signal" (the event's chi2 was a not-found sentinel, or the residual
          baseline was flat so no z-score is defined); False when a real
          shift was measured (a measured 0 is then a valid "no deviation"
          result).  This separates "test did not run" from a genuine 0 without
          changing any printed value.
        """
        not_applicable = c >= BIG or c <= -BIG      # event/chi2 not found
        if not_applicable:
            c = chi2med
        # Guard both divisors: a exactly-flat residual (depsig == 0) means no
        # shift signal can be defined (matches the C++ den-guards).
        if den != 0 and depsig != 0:
            return -tdepth * (c - chi2med) / den / depsig, not_applicable
        return 0.0, True
    sigpri,   n_pri = sig(chi2inlow)
    sigsec,   n_sec = sig(chi2outlow)
    sigter,   n_ter = sig(chi2terlow)
    sigpos,   n_pos = sig(2.0 * chi2med - chiouthigh)

    def norm(ph: float) -> float:
        """Normalize a phase (days) to period units in the C++ frame."""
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
             # not-applicable per significance stat (value 0.0 = "did not
             # run", NOT a measured 0 -- see sig()).  Additive field: never
             # alters the C-faithful values above.
             na_sigpri=bool(n_pri), na_sigsec=bool(n_sec),
             na_sigter=bool(n_ter), na_sigpos=bool(n_pos),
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
def _tat(t: np.ndarray, flux_rel: np.ndarray, model_rel: np.ndarray,
         geom: dict[str, Any], st: dict | None = None,
         times: dict | None = None) -> dict[str, Any]:
    """TAT (transit asymmetry test): compare the best-fit depths of the two
    halves of the phase curve (phase <= 0 vs 0 < phase <= 0.5).

    `times` (optional) sink receives the two half passes under `left` /
    `right` (each a `_do_shift` pass sink).

    Returns dict(siglr, siglr_na, left, right) with the per-half _do_shift
    results; ``siglr_na`` is True when the statistic was not computable
    (so a 0.0 there means "did not run", not a measured zero).
    """
    period = geom["period"]
    epoch = geom["epoch"]
    phase = _phase_c_unit(t, period, epoch)
    left = (phase <= 0.0) | (phase > 0.5)
    right = (phase > 0.0) & (phase <= 0.5)
    if times is not None:
        _t_l = _pc()
    L = _do_shift(t[left], flux_rel[left], model_rel[left], geom, st,
                  times=_sink(times, "left"))
    if times is not None:
        times["left"]["dt"] = _pc() - _t_l
        _pass_postprocess(times["left"])
    if times is not None:
        _t_r = _pc()
    Rt = _do_shift(t[right], flux_rel[right], model_rel[right], geom, st,
                   times=_sink(times, "right"))
    if times is not None:
        times["right"]["dt"] = _pc() - _t_r
        _pass_postprocess(times["right"])
    ld, le = L.get("tdepth_ppm", 0.0), L.get("depsig_ppm", 1e9)
    rd, re = Rt.get("tdepth_ppm", 0.0), Rt.get("depsig_ppm", 1e9)
    siglr = 0.0
    # not_applicable: True when the left/right sub-fold could not be formed
    # (a half is absent/flat) so siglr left its initial 0.0 -- a "did not
    # run" that must be told apart from a measured 0 (see sig() in _do_shift).
    siglr_na = not (L.get("ok") and Rt.get("ok") and abs(ld) > 0
                    and abs(rd) > 0 and le and re)
    if not siglr_na:
        siglr = abs(ld - rd) / math.sqrt(le * le + re * re)     # all in ppm -> unit free
    return {"siglr": siglr, "siglr_na": bool(siglr_na), "left": L, "right": Rt}


def _oe(t: np.ndarray, flux_rel: np.ndarray, model_rel: np.ndarray,
        geom: dict[str, Any], st: dict | None = None,
        times: dict | None = None) -> dict[str, Any]:
    """OE (odd/even test): compare the depths of consecutive transits via
    2-period sub-folding.

    `times` (optional) sink receives the two parity passes under `odd` /
    `even` (each a `_do_shift` pass sink).

    Returns dict(sigoe, sigoe_na, odd, even, odddepth_ppm, evndepth_ppm);
    ``sigoe_na`` is True when the parity sub-folding was not computable
    (so a 0.0 there means "did not run", not a measured zero).
    """
    period = geom["period"]
    epoch = geom["epoch"]
    P2 = 2.0 * period

    def subset(ep2: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Select the (phase < 0.25) slice of every transit in the
        odd/even parity class of ep2, folded on the 2*period grid."""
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
    if times is not None:
        _t_o = _pc()
    Odd = _do_shift(to, fo, mo, geom, st, times=_sink(times, "odd"))
    if times is not None:
        times["odd"]["dt"] = _pc() - _t_o
        _pass_postprocess(times["odd"])
    if times is not None:
        _t_e = _pc()
    Evn = _do_shift(te, fe, me, geom, st, times=_sink(times, "even"))
    if times is not None:
        times["even"]["dt"] = _pc() - _t_e
        _pass_postprocess(times["even"])
    od, og = Odd.get("tdepth_ppm", 0.0), Odd.get("depsig_ppm", 1e9)
    ed, eg = Evn.get("tdepth_ppm", 0.0), Evn.get("depsig_ppm", 1e9)
    sigoe = 0.0
    # not_applicable: True when the odd/even parity sub-folding could not be
    # formed (a parity class absent/flat) so sigoe left its 0.0 -- a "did not
    # run" to tell apart from a measured 0 (see sig() in _do_shift).
    sigoe_na = not (Odd.get("ok") and Evn.get("ok") and abs(od) > 0
                    and abs(ed) > 0 and og and eg)
    if not sigoe_na:
        sigoe = abs(od - ed) / math.sqrt(og * og + eg * eg)    # both in ppm -> unit free
    return {"sigoe": sigoe, "sigoe_na": bool(sigoe_na), "odd": Odd, "even": Evn,
            "odddepth_ppm": od, "evndepth_ppm": ed}


def _dmm(t: np.ndarray, flux_rel: np.ndarray, model_rel: np.ndarray,
         geom: dict[str, Any], st: dict | None = None) -> float:
    """DMM: mean / median of the per-event MODSCALE depths of the transits
    after the epoch; 0.0 when no event has enough in-transit points.

    `st` is the (optional) `stats` config section; the keys read here are
    `dmm_width_dur_fac` (per-event window) and `dmm_min_in_transit_points`.
    """
    # C++ DMM() (modshift.cpp L269-327), transcribed exactly:
    #  * events at epoch + k*period (k = 0,1,2,...) while that event time is
    #    <= last data time;
    #  * per-event window:  t > event - 1.5*duration && t < event + 1.5*duration
    #    (duration = tend - tstart, i.e. the transit width);
    #  * an event counts iff it has data AND > 1 in-transit model points;
    #  * per-event depth = MODSCALE(flux, model) * fullmoddepth, where MODSCALE
    #    is the (unweighted) RMS-minimizing scale of model onto flux = the
    #    closed form dot(flux,model)/dot(model,model) over the raw window --
    #    NOT the full shifted-chi2 depth (no MAD rejection on this path);
    #    the per-event depth keeps the SIGN of the scale (C++ L316:
    #    `indivdepths[nindb] = tmpdob1*results.fullmoddepth` with
    #    fullmoddepth = fabs(...)) -- an event whose flux is anti-correlated
    #    with the model (negative scale) contributes a NEGATIVE depth, which
    #    is what the C++ mean/median over the signed array sees;
    #  * statistic = mean(indivdepths) / median(indivdepths) (0 when median is 0).
    period = geom["period"]
    epoch = geom["epoch"]
    dmmwidth = config.cfgget(st, "dmm_width_dur_fac", 1.5) * geom["duration"]
    min_pts = int(config.cfgget(st, "dmm_min_in_transit_points", 2))
    fullmd = abs(float(geom["fullmoddepth"]))          # C++ L234 uses fabs
    tmax = float(np.max(t))
    depths = []
    ninda = 0
    while epoch + ninda * period <= tmax:
        ev = epoch + ninda * period
        w = (t > ev - dmmwidth) & (t < ev + dmmwidth)
        if w.any():
            j = int(np.sum(np.abs(model_rel[w]) > 1e-10))
            if j >= min_pts:
                fw = flux_rel[w]
                mw = model_rel[w]
                s = float(np.dot(fw, mw)) / float(np.dot(mw, mw))
                depths.append(s * fullmd)               # SIGNED, as in C++
        ninda += 1
    if depths:
        med = float(np.median(depths))
        if med != 0:
            return float(np.mean(depths) / med)
    return 0.0


# ============================================================================
#  Binning (BIN_NOERR, L1444)
# ============================================================================
def _bin(phase_unit: np.ndarray, flux_ppm: np.ndarray,
         binsize: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bin phase/flux into uniform-width bins.

    Returns (bin centres, bin-mean flux, bin-mean flux error).
    """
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


def make_modshift_page(time: np.ndarray, flux: np.ndarray,
                       model: np.ndarray | None = None,
                       period: float | None = None,
                       epoch: float | None = None,
                       depth_ppm: float | None = None,
                       duration_days: float | None = None,
                       shape: str = "trapezoid",
                       ingress_frac: float | None = None,
                       label: str = "",
                       out_pdf: str = "modshift_page.pdf",
                       bins_per_transit: int | None = None,
                       figsize: tuple[float, float] | None = None,
                       dpi: int | None = None,
                       b: float | None = None,
                       rp: float | None = None,
                       u: Sequence[float] | None = None,
                       law: str | None = None,
                       cfg: dict | None = None,
                       times: dict | None = None) -> dict[str, Any]:
    """Run the full model-shift engine and render the report page.

    Computes the DO_SHIFT stats (Pri/Sec/Ter/Pos, FA1/FA2, FRed, Pri-Ter,
    Pri-Pos, Sec-Ter, Sec-Pos), the TAT, OE, DMM and Shape sub-tests,
    writes the PDF page to out_pdf, and returns the complete statistics
    dict (with a 'pdf' key naming the written file).

    ``cfg`` is the (optional) fully-resolved configuration from
    ``inhouse.config.load_config`` (or None for pure builtins): its
    ``stats`` / ``model`` / ``page`` sections supply the threshold and
    window parameters; explicit keyword arguments (``ingress_frac``,
    ``bins_per_transit``, ``figsize``, ``dpi``) win when set.

    ``times`` (optional) is a sub-step timing sink the driver passes for
    ``--timing`` runs; it receives the wall of the model build (when built
    here), ``center_and_geometry``, the five DO_SHIFT passes under
    ``main`` / ``tat.left`` / ``tat.right`` / ``oe.odd`` / ``oe.even``
    (each with the outlier-keep / correlation split), ``tat`` / ``oe`` /
    ``dmm`` and the PDF ``render``.  Purely additive: with ``times=None``
    nothing here is measured and the statistics are unchanged.

    Page layout (SME direction, 2026-10-27): the Primary/Odd/Even zoom
    panels share one common y-range; the ``Phase`` axis label is printed
    only on the bottom row and the ``Flux (ppm)`` label only on the
    leftmost panel of each zoom row; the freed label space is used to
    enlarge the two zoom rows.
    """
    # ---- configuration sections (parity values are the fallbacks) ----
    cfg = cfg or {}
    st = cfg.get("stats")
    mc = cfg.get("model")
    pg = cfg.get("page")
    if ingress_frac is None:
        ingress_frac = float(config.cfgget(mc, "trapezoid_ingress_frac", 0.3))
    if bins_per_transit is None:
        bins_per_transit = int(config.cfgget(pg, "bins_per_transit", 10))
    if figsize is None:
        figsize = tuple(config.cfgget(pg, "figsize", [8.5, 13.8]))
    if dpi is None:
        dpi = int(config.cfgget(pg, "dpi", 150))
    if law is None:
        law = str(config.cfgget(mc, "limb_law_default", "quadratic"))

    time = np.asarray(time, float)

    if model is None:
        if times is not None:
            _t_mb = _pc()
        if duration_days is None or period is None or epoch is None:
            raise ValueError("provide model, or (duration_days, period, epoch)")
        if b is not None and rp is not None:
            # Use the SPOC/TLS limb-darkened model with the *actual* discovery
            # parameters (impact parameter b, radius ratio rp, limb darkening u)
            # read from the DV XML -- the same model TEC draws -- instead of
            # refitting a different (b, rp) to the noisy data.
            um = tuple(float(x) for x in u) if u is not None else \
                tuple(config.cfgget(mc, "limb_u_default", [0.5, 0.35]))
            model = _tls_lightcurve(time, period, epoch, duration_days,
                                    float(b), float(rp), um, law)
        else:
            # No SPOC shape given: fit (b, rp) to the folded data (the class of
            # model TEC/TESS uses); fall back to the analytic trapezoid.
            try:
                model, _lcp = _fit_limb(time, flux, period, epoch, duration_days,
                                        u=u, law=law, mc=mc)
            except Exception:
                if depth_ppm is None:
                    raise ValueError("provide depth_ppm for the trapezoid fallback")
                model = _trapezoid(time, period, epoch, duration_days, depth_ppm / 1e6,
                                   shape, ingress_frac)
        if times is not None:
            times["model_build"] = _pc() - _t_mb

    # The C++ tool's constants: the chain invokes the C++ binary with
    # period and epoch in Python's `{:f}` format (6 decimal places --
    # teccode/modshift_test.py L528-529), and the C++ uses those ROUNDED
    # values for ALL phasing (geometry, TAT/OE/DMM, DO_SHIFT, the page).
    # The in-house fit writes the model at full precision (the tess-file
    # model column), exactly as the chain does; only the phasing
    # constants are truncated, as the C++ invocation received them.
    #  427240420 p1 (multi-dip): with the midti fix on top, `{:.6f}`
    #  constants give sigpri 953.81 (alt) / 784.04 (med) in-house -- a
    #  C++-faithful replay at those constants reproduces the published
    #  927.0887 / depsig 56.8493 ppm exactly, so the remaining 2.8 %/1.4 %
    #  is the reported gate class (provenance:
    #  tests/agent/probes/s1_flux_parity_427240420.py).
    period = float("%.6f" % float(period))
    epoch = float("%.6f" % float(epoch))

    if times is not None:
        _t_geo = _pc()
    g = _center_and_geometry(time, flux, model, period, epoch, st)
    if times is not None:
        times["center_and_geometry"] = _pc() - _t_geo
    period, epoch = g["period"], g["epoch"]
    binsize_unit = max(g["duration"] / period / bins_per_transit,
                       float(config.cfgget(st, "bin_min_width_phase", 1e-4)))

    # Flat/zero-depth model: no in-transit signal -> every statistic is
    # undefined.  The C++ reference emits an all-zero stat line here and a
    # NaN convolved profile that breaks its own gnuplot script (measured
    # 2026-10-27: "line 127: undefined variable: nan"); the in-house
    # engine raises a clean, explicit error instead -- strictly better,
    # and unreachable for real flux-triaged TCEs (the 1e-10 gate below
    # is the same "no in-transit model" test C++ L562-583 applies, i.e.
    # a 1e-4 ppm floor that no detected transit falls below).
    if not np.any(np.abs(g["model_rel"]) > config.cfgget(st, "flat_model_gate", 1e-10)):
        raise ModshiftDeclined(
            "flat/zero-depth model: no in-transit signal; modshift "
            "statistics are undefined (the C++ reference emits zeros "
            "plus a NaN convolved profile here; evidence: "
            "tests/agent/probes/degenerate_sweep.py)")

    # sub-tests
    # (the main DO_SHIFT runs FIRST: a degenerate main -- no in-transit
    # points for the fitted trapezoid -- implies degenerate halves too,
    # so one clean error is raised before any sub-test can KeyError)
    if times is not None:
        _t_main = _pc()
    M = _do_shift(g["t"], g["flux_rel"], g["model_rel"], g, st,
                  times=_sink(times, "main"))
    if times is not None:
        times["main"]["dt"] = _pc() - _t_main
        _pass_postprocess(times["main"])
    stat_keys = ("sigpri", "sigsec", "sigter", "sigpos", "sigfa1",
                 "sigfa2", "fred", "tdepth_ppm", "depsig_ppm", "conv_ppm")
    if not M.get("ok") or any(k not in M for k in stat_keys):
        raise ModshiftDeclined(
            "model-shift failed: no in-transit points for the fitted "
            "trapezoid; statistics undefined (the C++ reference returns "
            "early here and its stat row is all-zero)")

    if times is not None:
        _t_tat = _pc()
    Tat = _tat(g["t"], g["flux_rel"], g["model_rel"], g, st, times=_sink(times, "tat"))
    if times is not None:
        times["tat"]["dt"] = _pc() - _t_tat
    if times is not None:
        _t_oe = _pc()
    Oe = _oe(g["t"], g["flux_rel"], g["model_rel"], g, st, times=_sink(times, "oe"))
    if times is not None:
        times["oe"]["dt"] = _pc() - _t_oe
    if times is not None:
        _t_dmm = _pc()
    dmm = _dmm(g["t"], g["flux_rel"], g["model_rel"], g, st)
    if times is not None:
        times["dmm"] = _pc() - _t_dmm

    shape_metric = 0.0
    conv = M["conv_ppm"]
    if conv.size and (conv.max() - conv.min()) != 0:
        shape_metric = float(conv.max() / (conv.max() - conv.min()))

    full = dict(
        sigpri=M["sigpri"], sigsec=M["sigsec"], sigter=M["sigter"], sigpos=M["sigpos"],
        # not-applicable flags (value 0.0 = "did not run", not a measured 0):
        na_sigpri=M.get("na_sigpri", False), na_sigsec=M.get("na_sigsec", False),
        na_sigter=M.get("na_sigter", False), na_sigpos=M.get("na_sigpos", False),
        sigfa1=M["sigfa1"], sigfa2=M["sigfa2"], fred=M["fred"] if np.isfinite(M["fred"]) else 0.0,
        sigpri_sigter=M["sigpri"] - M["sigter"], sigpri_sigpos=M["sigpri"] - M["sigpos"],
        sigsec_sigter=M["sigsec"] - M["sigter"], sigsec_sigpos=M["sigsec"] - M["sigpos"],
        sigoe=Oe["sigoe"], dmm=dmm, shape=shape_metric, siglr=Tat["siglr"],
        na_sigoe=Oe.get("sigoe_na", False), na_siglr=Tat.get("siglr_na", False),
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

    # C++ (modshift.cpp L230-231) sets its "duration" to tend-tstart -- the
    # first/last model points that deviate from the baseflux (L197-206) -- and
    # uses THAT width, not the fitted T14, for the zoom panels:
    #   xrange = prilowtime/period + 3*tstart/period .. +3*tend/period  (L1075)
    #   xtics  = (3*tend/period - 3*tstart/period)/3  (L1076)
    # Note this width is legitimately WIDER than the nominal T14: the chain
    # model is subsampled over cadence cells (pgmcmc_model), so cells that
    # straddle the ingress/egress ramps average to intermediate values and the
    # model deviates up to half a cadence beyond the geometric contact points.
    # g["duration"] is the in-house equivalent (same first/last-deviating
    # model points, see _center_and_geometry L164-180), so the zoom tick
    # spacing and half-window reproduce the C++ exactly for the same input --
    # on the anchor: 0.07789 d / P = 0.05740 -> "0.057", as the TEC page shows
    # (the fitted T14 alone would give 0.0528 -> "0.053").
    # (The header / stats "duration_days" stays the fitted T14.)
    full["_durophase"] = g["duration"] / period             # transit width in period units
    full["_tdepth_abs"] = abs(full["tdepth_ppm"])
    full["_stats_cfg"] = st                                 # flag thresholds for _flags (render)

    if times is not None:
        _t_rnd = _pc()
    _render(full, M, Tat, Oe, g, time, period, epoch, binsize_unit, label, out_pdf,
            figsize, dpi)
    if times is not None:
        times["render"] = _pc() - _t_rnd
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
def _tls_lightcurve(t: np.ndarray, period: float, epoch: float,
                    duration_days: float, b: float, rp: float,
                    u: Sequence[float] = (0.5, 0.35),
                    law: str = "quadratic") -> np.ndarray:
    """Relative flux of the TLS/SPOC transit model with mid-transit at epoch."""
    a, inc = tlc_model.solve_a_inc(rp, float(abs(b)), period, duration_days)
    return tlc_model.light_curve(t, epoch, period, float(abs(rp)), a, inc,
                                 0.0, 90.0, u, law)


def _fit_limb(t: np.ndarray, flux: np.ndarray, period: float, epoch: float,
              duration_days: float, u: Sequence[float] | None = None,
              law: str = "quadratic",
              mc: dict | None = None) -> tuple[np.ndarray, dict[str, Any]]:
    """Fit (impact parameter b, radius ratio rp) of the TLS/SPOC limb-darkened
    transit to the folded data near the primary; return
    (model_flux_over_time, {params}).  Raises when there is not enough data
    near the primary (the caller then falls back to the trapezoid).

    `mc` is the (optional) `model` config section (inhouse/config.py); the
    window/point-count/range/start-point/tolerance knobs are read from it
    and fall back to the parity values when absent.
    """
    if u is None:
        u = list(config.cfgget(mc, "limb_u_default", [0.5, 0.35]))
    T = duration_days
    half = 0.5 * T / period                # half 4th-4th duration, phase cycles
    ph = _phase_c_unit(t, period, epoch)
    near = np.abs(ph) < config.cfgget(mc, "fit_window_half_dur_fac", 3.0) * half
    min_pts = int(config.cfgget(mc, "fit_min_points", 8))
    if near.sum() < min_pts:
        near = np.abs(ph) < config.cfgget(mc, "fit_window_half_dur_fac_wide", 6.0) * half
    if near.sum() < min_pts:
        raise RuntimeError("not enough data near the primary to fit the LC model")
    ff = np.asarray(flux[near], float)
    oot_in_win = ff[np.abs(ph[near]) > half]
    base = float(np.median(oot_in_win)) if oot_in_win.size else 1.0
    if abs(base) < 1e-12:
        base = 1.0
    data_frac = 1.0 - ff / base            # fractional depth (0 oot, ~depth in transit)

    def model_frac(b: float, rp: float) -> np.ndarray:
        """Fractional depth (1 - flux) of the limb-darkened model at (b, rp)."""
        m = _tls_lightcurve(t[near], period, epoch, T, b, rp, u, law)
        return 1.0 - m

    def loss(p: Sequence[float]) -> float:
        """Mean squared fractional-depth residual at the (b, rp) point p."""
        b = max(abs(float(p[0])), 1e-4)
        rp = max(abs(float(p[1])), 1e-4)
        m = model_frac(b, rp)
        return float(np.mean((m - data_frac) ** 2))

    # b and rp are degenerate; multi-start Nelder-Mead and keep the best minimum.
    starts = [tuple(s) for s in
              config.cfgget(mc, "starts_b_rp",
                            [[0.20, 0.030], [0.35, 0.040], [0.50, 0.045],
                             [0.70, 0.050], [0.85, 0.055]])]
    best = (np.inf, 0.5, 0.045)
    try:
        import scipy.optimize as _so
        for b0, rp0 in starts:
            res = _so.minimize(loss, np.array([b0, rp0]), method="Nelder-Mead",
                               options={"xatol": config.cfgget(mc, "fit_xtol", 5e-4),
                                        "fatol": config.cfgget(mc, "fit_fatol", 1e-9),
                                        "maxiter": int(config.cfgget(mc, "fit_maxiter", 250)),
                                        "adaptive": True})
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
    b_rng = config.cfgget(mc, "b_range", [0.02, 1.6])
    rp_rng = config.cfgget(mc, "rp_range", [0.01, 0.12])
    b = float(np.clip(best[1], b_rng[0], b_rng[1]))
    rp = float(np.clip(best[2], rp_rng[0], rp_rng[1]))
    model = _tls_lightcurve(t, period, epoch, T, b, rp, u, law)
    a, inc = tlc_model.solve_a_inc(rp, b, period, T)
    return model, dict(b=b, rp=rp, a=a, inc=inc, u=list(u), law=law)


def _trapezoid(t: np.ndarray, period: float, epoch: float,
               duration_days: float, depth_rel: float, shape: str,
               ingress_frac: float) -> np.ndarray:
    """Analytic trapezoid/box transit model: baseline 1.0 with ramps to a
    flat bottom at 1.0 - depth_rel (a pure box when shape != trapezoid)."""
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


def trpz_fit(time: np.ndarray, flux: np.ndarray, period: float,
             epoch_seed: float, dur_seed: float,
             depth_seed_rel: float | None = None,
             fc: dict | None = None,
             times: dict | None = None) -> dict[str, Any] | None:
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

    ``fc`` is the (optional) ``fit`` config section (inhouse/config.py):
    the multi-start count, determinism seed, subsampling, fit region,
    oot exclusion, seeds/bounds and minimiser tolerances.  All fall back to
    the parity (chain) values when absent; changing them moves the in-house
    fit away from the TEC oracle (see the config file comments).

    Returns dict(epoch, depth, bigT, littleT, sigmadat, chi2, model) or None.
    ``depth`` = fitted depth ratio (x 1e6 = ppm); ``bigT`` / ``littleT`` =
    days; ``sigmadat`` = robust.mad of the fit flux; ``chi2`` = best chi2;
    ``model`` = baseline-1.0 flux (the in-house page engine subtracts
    MODE(model); the C++ reference subtracts 1.0 explicitly).

    ``times`` (optional) is a sub-step timing sink: ``setup`` (input
    seeding, ioblk build, minimiser initialisation), ``minimizer`` (the
    multi-start Nelder-Mead) and ``model`` (final model evaluation), plus
    the metadata ``n_random_starts`` and -- when the minimiser reports it --
    ``likecount``.  Purely additive; the fit result is unchanged.
    """
    from statsmodels import robust
    from trpz_fit import pgmcmc_ioblk, pgmcmc_setup, pgmcmc_run_minimizer
    import trpz_fit as _mt

    if times is not None:
        _t_setup = _pc()
    t = np.asarray(time, float)
    y = np.asarray(flux, float)
    ok = np.isfinite(t) & np.isfinite(y)
    t, y = t[ok], y[ok]
    per = float(period)
    durH = float(dur_seed) * 24.0
    min_pts = int(config.cfgget(fc, "min_points", 20))
    if t.size < min_pts or not (np.isfinite(dur_seed) and dur_seed > 0.0) or per <= 0.0:
        return None

    # seed depth (ratio): the TCE discovery value ONLY.
    # A TCE with no valid positive discovery depth is DECLINED, not fitted: the
    # former "else the dip at the seed epoch" estimator and its ``depth_seed_
    # fallback_frac`` (2e-3) fallback were a PORT-side addition not present in
    # the TEC pipeline, which only runs TCEs that already carry a valid
    # trapezoid fit (modshift_test.py). Returning None signals the driver to
    # decline (F1/F19) instead of fabricating a depth.
    if depth_seed_rel is None or not (np.isfinite(depth_seed_rel) and depth_seed_rel > 0.0):
        return None
    d0 = float(depth_seed_rel)

    # ---- build the ioblk exactly as the chain does (modshift_test.py L421-486)
    bl = pgmcmc_ioblk()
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
    durday = durH / 24.0
    phidur = durday / per
    seed_to = float(epoch_seed)
    phi = _mt.phaseData(bl.normts, per, seed_to)
    sub_fac = float(config.cfgget(fc, "subsample_window_dur_fac", 1.5))
    bl.sampleit = np.where(np.abs(phi) < phidur * sub_fac, bl.parm.samplen, 1)
    bl.fitdata = np.where(np.abs(phi) < phidur * bl.parm.fitregion, True, False)
    oot_cut = float(config.cfgget(fc, "oot_exclude_phase", 0.25))
    bl.fitdata = np.where(np.abs(phi) > oot_cut, False, bl.fitdata)
    bl.physval_names = ['Per', 'To', 'Depth', 'BigT', 'littlet']
    bl.calcval_names = ['Per_c', 'To_c', 'Depth_c', 'BigT_c', 'lilBigRatio']
    lil_frac = float(config.cfgget(fc, "littleT_seed_frac", 0.3))
    bl.origests = np.array([per, seed_to, d0, durday, durday * lil_frac])
    bl.fixed = np.array([1, 0, 0, 0, 0])
    per_b = float(config.cfgget(fc, "period_bound_days", 0.1))
    to_b = durday * float(config.cfgget(fc, "epoch_bound_dur_fac", 1.0))
    dep_b = d0 * float(config.cfgget(fc, "depth_bound_max_seed_fac", 10.0))
    big_b_lo = durday * float(config.cfgget(fc, "bigT_bound_min_dur_fac", 0.1))
    big_b_hi = durday * float(config.cfgget(fc, "bigT_bound_max_dur_fac", 3.0))
    bl.physval_mins = np.array([per - per_b, seed_to - to_b, 0.0, big_b_lo, 0.0])
    bl.physval_maxs = np.array([per + per_b, seed_to + to_b, dep_b, big_b_hi, big_b_hi])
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

    # Deterministic RNG, seeded BEFORE pgmcmc_setup: the chain's order is
    # seed -> ioblk -> pgmcmc_setup (whose "test mcmc step" consumes
    # RNG) -> 6-start minimizer (modshift_test.py L428/L495/L497; the seed
    # was added by user-approved commit 0cec43e).  The minimizer's 6
    # starts come from the random stream AFTER the setup's test step, so
    # the seed must be set before the setup -- and the setup must replay
    # that step (see trpz_fit.pgmcmc_setup) -- for both sides to draw the
    # same starts and select the same trapezoid basin.  (Skipping the
    # test step -- as this driver briefly did -- shifts every start and
    # flips the basin on multi-minima landscapes, e.g. 198281011 alt:
    # 611 ppm trapezoid in the TEC oracle vs a 506 ppm box.)
    np.random.seed(int(config.cfgget(fc, "rng_seed", 20261026)))
    bl = pgmcmc_setup(bl)
    n_starts = int(config.cfgget(fc, "n_random_starts", 6))
    if times is not None:
        times["setup"] = _pc() - _t_setup
        _t_min = _pc()
    bl = pgmcmc_run_minimizer(
        bl, n_starts,
        xtol=float(config.cfgget(fc, "minimizer_xtol", 1e-5)),
        ftol=float(config.cfgget(fc, "minimizer_ftol", 1e-5)),
        maxiter=int(config.cfgget(fc, "minimizer_maxiter", 2000)),
        maxfev=int(config.cfgget(fc, "minimizer_maxfev", 2000)))
    bl.physvals = np.copy(bl.bestphysvals)
    bl.calcvals = np.copy(bl.bestcalcvals)
    if times is not None:
        times["minimizer"] = _pc() - _t_min
        times["n_random_starts"] = n_starts
        _like = getattr(bl, "likecount", None)
        if _like is not None:
            times["likecount"] = int(_like)
        _t_model = _pc()
    bl, err = _mt.pgmcmc_model(bl)
    if err or not np.all(np.isfinite(bl.modellc)):
        return None
    if times is not None:
        times["model"] = _pc() - _t_model

    to = float(bl.bestphysvals[1])
    depth = float(bl.bestphysvals[2])
    bigT = float(bl.bestphysvals[3])
    littleT = float(bl.bestphysvals[4])
    return dict(epoch=to, depth=depth, bigT=bigT, littleT=littleT,
                sigmadat=float(bl.normes), chi2=float(bl.chi2min), model=bl.modellc)


# ============================================================================
#  Table cell "flagged" rules (PLOT L984-1024)
# ============================================================================
def _flags(full: dict[str, Any], st: dict | None = None) -> dict[str, bool]:
    """Per-cell "flagged" rules from TEC (PLOT L984-1024).

    ``st`` is the (optional) ``stats`` config section; the DMM and Shape
    thresholds are read from it (parity values are the fallbacks).  When
    omitted, the section stored in ``full['_stats_cfg']`` (set by
    ``make_modshift_page``) is used, so page rendering honours the run's
    config.  The FA1/FA2 rules use the page's own FA thresholds
    (data-derived).
    """
    if st is None:
        st = full.get("_stats_cfg")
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
    f["DMM"] = full["dmm"] > config.cfgget(st, "flag_dmm_max", 1.5)
    f["Shape"] = full["shape"] > config.cfgget(st, "flag_shape_max", 0.3)
    f["TAT"] = full["siglr"] > full["sigfa1"]
    return f


def _fmt(v: float | int) -> str:
    """Format a statistic for the report table (TEC's %g-style rules)."""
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


def _provenance_lines() -> list[str]:
    """The provenance header block printed on the report page.

    Five lines: project + repo URL, author, port credit, generation
    timestamp (UTC), and the git commit of the port pipeline (the version).
    The commit is resolved from the checkout at render time; ``unknown``
    when the file is not part of a git checkout.
    """
    ts = datetime.datetime.now(datetime.timezone.utc) \
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    commit = "unknown"
    try:
        p = subprocess.run(["git", "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=10,
                           cwd=_HERE, check=False)
        if p.returncode == 0 and p.stdout.strip():
            commit = p.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return [
        "results generated by TESS-TEC-modshift-fast-py "
        "(https://github.com/migmartinho/TESS-TEC-modshift-fast-py)",
        "Author: Miguel Martinho (miguel.martinho@nasa.gov)",
        "Port of TESS-ExoClass (TEC)'s modshift pipeline "
        "developed by Christopher Burke",
        "Generated: %s" % ts,
        "Version: %s" % commit,
    ]


# ============================================================================
#  Render
# ============================================================================
def _render(full: dict[str, Any], M: dict[str, Any], Tat: dict[str, Any],
            Oe: dict[str, Any], g: dict[str, Any], time: np.ndarray,
            period: float, epoch: float, binsize_unit: float, label: str,
            out_pdf: str, figsize: tuple[float, float], dpi: int) -> None:
    """Render the five-row model-shift report page (stats table, full phase,
    convolved depth, Pri/Odd/Even zooms, Sec/Ter/Pos zooms) to out_pdf."""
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

    def _wrap(x: np.ndarray) -> np.ndarray:
        """Wrap phase values up into the (−0.25, 0.75) report frame."""
        x = np.asarray(x, float)
        out = np.where(x < -0.25, x + 1.0, x)
        return np.where(out < -0.5, out + 1.0, out)

    kp = _wrap(kp)
    bins_full = _bin(_wrap(M["kept_phase"] / period), kf, binsize_unit)

    # per-event binned curves + model scale (relative to primary tdepth)
    def event_binned(sub: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Per-event binned curve for a _do_shift result dict (empty bins
        when the event or its kept points are absent)."""
        if sub.get("ok") and sub["kept_phase"].size:
            sub_flux = sub["kept_flux"] * 1e6 - fbase_ppm
            return _bin(_wrap(sub["kept_phase"] / period), sub_flux, binsize_unit)
        return (np.array([]), np.array([]), np.array([]))

    b_odd = event_binned(Oe["odd"])
    b_even = event_binned(Oe["even"])

    tdepth = M["tdepth_ppm"]
    scale_odd = (Oe["odddepth_ppm"] / tdepth) if tdepth else 1.0
    scale_even = (Oe["evndepth_ppm"] / tdepth) if tdepth else 1.0

    # ---------------- figure ----------------
    # A provenance header (project/author/port-credit + Generated/Version) is
    # printed in a reserved band at the top of the page (SME direction,
    # 2026-11-12: "provenance block at the top, reads first").  The band adds
    # height to the figure and the five plot rows keep their current absolute
    # size (their top/bottom, in inches, are unchanged).
    prov = _provenance_lines()
    in_per_pt = 1.0 / 72.0
    title_pt = 11.0
    prov_pt = 8.5
    band_in = (2 * title_pt + (len(prov) + 1.5) * prov_pt) * in_per_pt + 0.3
    total_h = figsize[1] + band_in
    top_frac = 0.92 * figsize[1] / total_h
    bot_frac = 0.06 * figsize[1] / total_h
    fig = plt.figure(figsize=(figsize[0], total_h))
    # rows: table | full+pts | conv | Pri/Odd/Even | Sec/Ter/Pos
    # Zoom panels (rows 3 and 4) are made portrait -- taller than they are wide
    # -- so the (potentially shallow) transit dip reads as a strong vertical
    # feature.  The full-phase / convolved rows keep the full width.
    # Layout (SME 2026-10-27): the "Phase" x-label is now printed only on the
    # bottom row and "Flux (ppm)" only on the leftmost panel of each row, so
    # the row gaps no longer reserve label space -- hspace shrank from 0.62 to
    # 0.50, the wspace gutter shrank from 0.90 to 0.60 (no middle-panel
    # y-labels to hold), and the two zoom rows got extra height ratio (3.0 ->
    # 3.3) on a taller figure (12.8 -> 13.8 in): the freed real-estate goes
    # to the plots themselves, as requested.
    gs = fig.add_gridspec(5, 3, hspace=0.50, wspace=0.60,
                          left=0.12, right=0.95, top=top_frac, bottom=bot_frac,
                          height_ratios=[0.55, 2.7, 2.7, 3.3, 3.3])
    ax_table = fig.add_subplot(gs[0, :])
    ax_p2 = fig.add_subplot(gs[1, :])
    ax_p3 = fig.add_subplot(gs[2, :])
    ax_pri = fig.add_subplot(gs[3, 0])
    ax_odd = fig.add_subplot(gs[3, 1])
    ax_even = fig.add_subplot(gs[3, 2])
    ax_sec = fig.add_subplot(gs[4, 0])
    ax_ter = fig.add_subplot(gs[4, 1])
    ax_pos = fig.add_subplot(gs[4, 2])

    model_p = M["kept_phase"] / period                    # primary model (phase units, ~pri)
    model_mm = M["kept_model"] * 1e6                       # ppm

    # Plot model (rows 1 + zooms): the TEC trapezoid fit (or the limb-darkened
    # fallback read with the flat-bottom knee).  TEC draws the model over the
    # FULL phase: flat (0 ppm) out of transit AND the transit dip -- the line
    # follows the model, never straight across a transit.
    tr_p, tr_mm, tr_c = _roundflat_model(model_p, model_mm)
    tr_p = np.asarray(tr_p, float)
    tr_mm = np.asarray(tr_mm, float)
    # Row 2: TEC's second plot is the convolved-depth (model-shift) profile
    # -- NOT a smoothed phase-folded flux average:
    #       conv[i] = tdepth · (chi2[i] − chi2med) / (chi2inlow − chi2med)   [ppm]
    #   plotted against phase.  It sits ≈ 0 out of transit (chi2 ≈ chi2med)
    #   and dips to −tdepth at the primary, −tdepth·depfacsec at the
    #   secondary (plus the small +Pos peak and the low wobble that real
    #   stellar variability leaves in the global chi2 surface).  Ground
    #   truth: modshift.cpp writes  convolveddepth  to the 4th column of the
    #   plot files (L892‑894) and the produced gnuplot draws exactly that
    #   (e.g. pp1‑ModShift.gnu L91:  `plot 'outfile3.dat' u 1:(1E6*$4)`);
    #   the per-shift chi2 is a global sum (before/middle/after, L702‑726),
    #   so the row‑2 curve is smooth by construction.
    #   `_do_shift` already computes this —  M["conv_ppm"] / M["conv_phase"]
    #   (the Shape metric at L572 uses conv_ppm).  conv_phase is in ROTATED
    #   order (starts at midti ⇒ phase ~0), so fold to (−0.25, 0.75] and
    #   SORT — the C++ does the same after the shift (sort outfile2 →
    #   outfile3, L905‑906); left unsorted the line zig‑zags at the wrap and
    #   reads as "high frequency".
    _cpx = np.asarray(M["conv_phase"], float)
    _cpy = np.asarray(M["conv_ppm"], float)
    _cpx = _cpx - np.round(_cpx)                             # centred (−0.5, 0.5]
    _cpx = np.where(_cpx < -0.25, _cpx + 1.0, _cpx)         # → (−0.25, 0.75]
    _o = np.argsort(_cpx)
    conv_x = _cpx[_o]
    conv_y = _cpy[_o]

    _draw_table(ax_table, full, label)
    _draw_full(ax_p2, kp, kf, tr_mm, tr_p, bins_full, period, full)
    _draw_conv(ax_p3, conv_x, conv_y, full)

    dph = full["_durophase"]

    # Zoom-panel MODEL PLACEMENT follows the C++ construction VERBATIM
    # (modshift.cpp L1087/L1108/L1128 for Pri/Odd/Even, L1150/L1172/L1194
    # for Sec/Ter/Pos): the main-run model column is drawn at its NATIVE
    # phase (`plot 'outfile1.dat' u 1`) on Pri/Odd/Even and shifted by
    # exactly the feature phase (`u ($1 + lowtime/period)`) on Sec/Ter/Pos.
    # The model dip sits at folded phase 0 BY CONSTRUCTION (the frame epoch
    # is the fitted transit, stepped whole periods), so the panels NEVER
    # re-centre the model on an array-measured dip centre: when the
    # retained pool's dip floor was MAD-rejected (two mutually-contaminating
    # dip families, 427240420 p1 S14-86) the array "dip centre" degenerates
    # to the innermost retained sample (~25 min off the transit) and a
    # `0 - mc` / `feat - mc` shift displaced the drawn model off the
    # retained data it is supposed to ride -- the model/data phase
    # deviation on that page.  TEC never shows it because it never shifts
    # by a measured dip centre.

    # Sec/Ter/Pos zoom panels -- faithful to TEC (modshift.cpp L1149/L1172/L1195):
    # the stats dict already stores the C++-normalised PHASE --
    # lowtime wrapped to (-0.25, 0.75], then divided by the period (see
    # norm() at L418, mirroring the C++ row output's `lowtime/phase`), -- so
    # use the values DIRECTLY as the axis centre (do NOT divide by the period
    # again).  The reference transit is drawn with the chi2 depth-factor
    # (modshift.cpp: `baseflux + depfac*(model - baseflux)`); our model ppm
    # vector is 0 at the out-of-transit baseline, so the drawn dip depth is
    # depfac * tdepth -- the statistical STRENGTH of the event, NOT the local
    # binned dip (TEC's page shows a ~130-ppm drawn tertiary dip where the
    # binned data run to ~400 ppm).  The sign matters: the Positive panel's
    # depfacpos is NEGATIVE, flipping the dip into a peak above the baseline.
    sec_f = full["seclowtime"]
    ter_f = full["terlowtime"]
    pos_f = full["sechightime"]
    sec_scale = full["depfacsec"]
    ter_scale = full["depfacter"]
    pos_scale = full["depfacpos"]

    # TEC (modshift.cpp L1075/1096/1116/1136/1162/1185): every zoom window is
    # feat/period + 3*tstart/period .. feat/period + 3*tend/period, where
    # tstart/tend are the first/last in-transit points of the REFERENCE
    # transit (the C++ `data[i].phase` in days, L201/L206; may be slightly
    # asymmetric).  g["tstart"]/g["tend"] are the in-house equivalent.
    zwin = (3.0 * g["tstart"] / period, 3.0 * g["tend"] / period)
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
    # middle axis tick reads 0.000.  The data are folded around the same
    # transit (dip within a bin of 0) and the model is drawn at its
    # NATIVE phase (C++ `u 1`, model_dx = 0.0) so its x positions ARE the
    # retained data's x positions: the model rides the data exactly as on
    # the TEC pages (see the placement note above -- 427240420 p1).
    # Label rule (SME 2026-10-27): "Phase" only on the bottom row,
    # "Flux (ppm)" only on the leftmost panel of each row.
    _zoom(ax_pri, "Primary", 0.0, bins_full, tr_p, tr_mm,
          [0.0], 0.0, 1.0, dph, halves=halves, window=zwin,
          xlab=False, ylab=True)
    _zoom(ax_odd, "Odd", 0.0, b_odd, tr_p, tr_mm,
          [0.0], 0.0, scale_odd, dph, window=zwin,
          xlab=False, ylab=False)
    _zoom(ax_even, "Even", 0.0, b_even, tr_p, tr_mm,
          [0.0], 0.0, scale_even, dph, window=zwin,
          xlab=False, ylab=False)
    # SME (2026-10-27): the Primary/Odd/Even flux panels share one common
    # y-range (the union of the three per-panel autoscaled ranges), so the
    # three curves compare directly instead of each being rescaled to its
    # own extremes (TEC autoscales per panel; that visually exaggerates or
    # hides the odd/even depth asymmetry the OE statistic measures).
    _lo = min(ax.get_ylim()[0] for ax in (ax_pri, ax_odd, ax_even))
    _hi = max(ax.get_ylim()[1] for ax in (ax_pri, ax_odd, ax_even))
    if not (_hi > _lo):
        _lo, _hi = _lo - 1.0, _lo + 1.0
    for _ax in (ax_pri, ax_odd, ax_even):
        _ax.set_ylim(_lo, _hi)
    _zoom(ax_sec, "Secondary", sec_f, bins_full, tr_p, tr_mm,
          [-1.0, 0.0, 1.0], sec_f, sec_scale, dph, window=zwin,
          xlab=True, ylab=True)
    if full.get("ter_found", True):
        _zoom(ax_ter, "Tertiary", ter_f, bins_full, tr_p, tr_mm,
              [-1.0, 0.0, 1.0], ter_f, ter_scale, dph, window=zwin,
              xlab=True, ylab=False)
    else:
        # No tertiary event found (sigter = 0): TEC omits this panel entirely
        # (modshift.cpp: `if(results.terlowtime/period > -0.25)` guards the
        # Ter Zoom) -- so leave the cell blank instead of centring on an
        # arbitrary binned bump.
        ax_ter.axis("off")
    if full.get("pos_found", True):
        _zoom(ax_pos, "Positive", pos_f, bins_full, tr_p, tr_mm,
              [-1.0, 0.0, 1.0], pos_f, pos_scale, dph, window=zwin,
              xlab=True, ylab=False)
    else:
        # No positive peak found (sigpos = 0): same as the tertiary panel
        # (modshift.cpp: `if(results.sechightime/period > -0.25)` guards the
        # Pos Zoom).
        ax_pos.axis("off")

    # Header (SME 2026-11-12): title (TCE/target name + ephemerides) then the
    # provenance block (project/author/port-credit + Generated/Version), all
    # centred in the reserved top band, above the top plot row.  The font
    # shrinks to fit if the ephemeris line would run past the page margins.
    eph = "P = %.6f Days, E = %.9f Days, Duration = %.6f Days" % (
        period, epoch, full["duration_days"])
    avail_pt = max(float(figsize[0]) - 0.5, 3.0) * 72.0
    fs = min(12.5, avail_pt / (0.52 * max(len(label), len(eph))))
    fs_title = max(fs, 8.0)
    # Vertical placement, in inches from the top edge of the taller figure.
    pad_in = 0.18
    title_block_in = 2 * (fs_title * 1.5) * in_per_pt
    gap_in = 0.10
    prov_top_in = pad_in + title_block_in + gap_in
    fig.text(0.5, 1.0 - pad_in / total_h, "%s\n%s" % (label, eph),
             ha="center", va="top", fontsize=fs_title)
    fig.text(0.5, 1.0 - prov_top_in / total_h, "\n".join(prov),
             ha="center", va="top", fontsize=prov_pt)
    fig.savefig(out_pdf, dpi=dpi)
    plt.close(fig)


def _degenerate_difference_note(full: dict[str, Any]) -> tuple[str, str] | None:
    """Two-line legend note for difference cells computed with a "not found"
    (daggered) partner, or None when no difference cell is in that state.

    The difference cells are plain subtractions of the noise-normalised
    significances, e.g. ``Sec-Ter = SIG(sec) - SIG(ter)``.  When a partner
    was never found, its SIG is the zero that carries the dagger (not a
    measured zero), so the cell is just the other value alone:

    - ``na_sigter`` -> ``Pri-Ter = SIG(pri)``, ``Sec-Ter = SIG(sec)``
    - ``na_sigpos`` -> ``Pri-Pos = SIG(pri)``, ``Sec-Pos = SIG(sec)``
    - ``na_sigsec`` -> ``Sec-Ter = -SIG(ter)``, ``Sec-Pos = -SIG(pos)``
    - both partners daggered -> ``0 - 0 = 0`` (nothing to explain; skipped)

    Returns ``(explanation, reduction)`` as two separate legend lines
    (kept short so neither line overruns the page width).
    """
    na = {k: bool(full.get(k, False))
          for k in ("na_sigpri", "na_sigsec", "na_sigter", "na_sigpos")}
    if not any(na.values()):
        return None
    terms = {
        "Pri-Ter": ("na_sigpri", "na_sigter"),
        "Pri-Pos": ("na_sigpri", "na_sigpos"),
        "Sec-Ter": ("na_sigsec", "na_sigter"),
        "Sec-Pos": ("na_sigsec", "na_sigpos"),
    }
    name = {"na_sigpri": "SIG(pri)", "na_sigsec": "SIG(sec)",
            "na_sigter": "SIG(ter)", "na_sigpos": "SIG(pos)"}
    cells: list[tuple[str, str]] = []
    for cell, (a, b) in terms.items():
        if na[a] and na[b]:
            continue                              # 0 - 0 = 0: trivial
        if na[a] and not na[b]:
            cells.append((cell, "-" + name[b]))
        elif na[b]:
            cells.append((cell, name[a]))
    if not cells:
        return None
    explanation = ("Some difference statistics were computed with daggered "
                   "(0\u2020, not-run) partners, so each equals the other "
                   "value alone:")
    return explanation, "    ".join("%s = %s" % cl for cl in cells)


def _fit_font(fig: plt.Figure, text: str, base: float,
              maxw: float, floor: float = 5.0) -> float:
    """Largest font size (at most ``base``) at which ``text`` fits within
    ``maxw`` display pixels.

    Text width scales linearly with font size, so the answer is
    ``base * maxw / width_at_base`` (clamped to ``floor`` when even the floor
    is wider -- in practice unreachable for the short table cells).
    Used so no table label can spill into the neighbouring column and touch
    the dividers (the tight 15-column layout, e.g. "Odd-Evn" is wider
    than its column at the base font size; TEC avoids it with wider
    right-half columns, modshift.cpp a/b/c/d geometry).

    Measured with the Agg canvas's (cached) renderer directly -- NOT via
    ``draw_idle`` (a full canvas draw) and NOT with ``visible=False``
    (invisible text reports a degenerate ~1px extent in this matplotlib).
    """
    renderer = fig.canvas.get_renderer()
    t = fig.text(0.0, 0.0, text, fontsize=base)
    w = t.get_window_extent(renderer).width
    t.remove()
    if w <= maxw:
        return base
    return max(base * maxw / w, floor)


def _draw_table(ax: plt.Axes, full: dict[str, Any], label: str) -> None:
    """TEC's statistics box (PLOT L936-1024): outer border, one horizontal
    separator between the statistics NAMES (top row) and their VALUES (bottom
    row), and a vertical divider between every column.  Flagged values are red.

    A significance test that did not run (its 0.0 is "not applicable", not a
    measured zero) is rendered as ``0`` with a dagger ``†``; the meaning of the
    dagger is a second legend entry alongside ``red = flagged`` (the value is
    left unchanged -- the dagger only overlays a meaning, like the red colour).
    """
    ax.axis("off")
    cols = ["Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed",
            "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn", "DMM", "Shape", "TAT"]
    # page column -> full-dict key holding the stat's not-applicable flag
    na_by_col = {"Pri": "na_sigpri", "Sec": "na_sigsec", "Ter": "na_sigter",
                 "Pos": "na_sigpos", "Odd-Evn": "na_sigoe", "TAT": "na_siglr"}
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
    box = ax.get_window_extent()
    col_w = box.width / n
    margin = max(1.5, 0.04 * col_w)       # clearance from the column dividers
    maxw = col_w - 2.0 * margin
    fig = ax.figure
    for c in range(n):
        x0 = c / n
        col = "red" if flags.get(cols[c], False) else "k"
        txt = _fmt(vals[c])
        # dagger: this significance test did not run for this candidate, so its
        # 0.0 means "not applicable", not a measured zero (value unchanged).
        if vals[c] == 0 and full.get(na_by_col.get(cols[c], ""), False):
            txt = txt + " \u2020"
        # auto-fit the cell font so no label spills into the neighbouring
        # column (the 15 equal columns are tight -- e.g. "Odd-Evn" is wider
        # than its column at the base font size; TEC avoids it with wider
        # right-half columns, modshift.cpp a/b/c/d geometry).
        ax.text(x0 + 0.5 / n, 0.75, cols[c], transform=ax.transAxes,
                fontsize=_fit_font(fig, cols[c], 8.5, maxw),
                ha="center", va="center")
        ax.text(x0 + 0.5 / n, 0.25, txt, transform=ax.transAxes,
                fontsize=_fit_font(fig, txt, 9.5, maxw),
                ha="center", va="center", color=col)
    base_legend = ("red = flagged    \u2020 = not run "
                   "(0.0 shown; stat did not apply here)")
    ax.text(1.0, 1.02, base_legend,
            transform=ax.transAxes, fontsize=8,
            ha="right", va="bottom", color="dimgray")
    # The degenerate-difference note sits on ITS OWN two lines above the base
    # legend: a joined single line is wider than the page and its left end
    # (which would include "red = flagged") clips off the left page edge
    # (discovered by span extraction on the TIC 61724376 S105 re-renders,
    # 2026-12-02).
    deg = _degenerate_difference_note(full)
    if deg is not None:
        explanation, reduction = deg
        # Offset of one text line of the 8pt font, expressed in axes
        # fractions (NOT display points -- composing an offset in display
        # space onto transAxes applies it in axes units and flies off-page).
        line_px = 1.2 * 8 * ax.figure.dpi / 72.0
        dy_frac = line_px / box.height if box.height > 0 else 0.3
        # Reading order top -> bottom: explanation, its reduction, base legend.
        ax.text(1.0, 1.02 + 2.0 * dy_frac, explanation,
                transform=ax.transAxes, fontsize=8,
                ha="right", va="bottom", color="dimgray")
        ax.text(1.0, 1.02 + dy_frac, reduction,
                transform=ax.transAxes, fontsize=8,
                ha="right", va="bottom", color="dimgray")


def _draw_full(ax: plt.Axes, kp: np.ndarray, kf: np.ndarray,
               km: np.ndarray, kmp: np.ndarray,
               bins: tuple[np.ndarray, np.ndarray, np.ndarray],
               period: float, full: dict[str, Any]) -> None:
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
    # No x-label here (SME 2026-10-27): the "Phase" axis label is drawn only
    # on the bottom row of the page; the tick numbers carry the scale.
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


def _draw_conv(ax: plt.Axes, x: np.ndarray, y: np.ndarray,
               full: dict[str, Any]) -> None:
    """TEC's second plot: the CONVOLVED-DEPTH (model-shift) chi² profile --
    conv = tdepth·(chi2−chi2med)/(chi2inlow−chi2med) in ppm vs phase -- NOT a
    smoothed phase-folded flux average.  It sits ≈ 0 out of transit and dips
    to −tdepth at the primary, to −tdepth·depfacsec at the secondary (plus the
    small +Pos peak and the low OOT wobble real variability leaves in the global
    chi² surface).  C++ draws exactly this: modshift.cpp writes `convolveddepth`
    to the 4th plot column (L892‑894) and the produced gnuplot line is
    `plot 'outfile3.dat' u 1:(1E6*$4)` (per-shift chi2 is a global sum, so it's
    smooth).  Drawn as a black line centred so the OOT band sits ON the red
    flux-0 baseline (modshift.cpp 2nd plot: `0 with lines lt 2 lc 1`), with the
    solid blue +/- FA1 (1-sigma) lines, the grey wrap-around box and the same
    feature markers as row 1."""
    if x.size:
        # Center the conv curve on the flux-0 baseline: it already reads ≈ 0
        # out of transit (conv == 0 at chi2 == chi2med), but the OOT band can
        # drift a few ppm off 0 from the real-variability residual in the chi2
        # sum, so re-centre on the OOT median (not the whole-curve median: the
        # transit dip pulls the latter down, which shifts the OOT band UP).
        # For the conv this is a small ~|depsig| correction; the primary dip
        # sits a full tdepth below and is preserved.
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
        # Convolved-depth curve is the BLACK solid line (matching the model /
        # data family on the rest of the page); the red solid horizontal line is
        # the flux-0 baseline; the steelblue lines are the +/- FA1 (1-sigma)
        # significance levels.  The curve is drawn first and the red 0-line on
        # top so the baseline stays visible where the OOT band is dense.
        for dx in (0.0, 1.0):
            ax.plot(x + dx, y, "-", color="k", lw=1.8,
                    label="convolved depth" if dx == 0 else None)
        ax.axhline(0.0, color="r", lw=1.6, ls="-")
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
    # No x-label here (SME 2026-10-27): "Phase" is printed only on the bottom
    # row of the page; the tick numbers carry the scale on this row.
    ax.set_ylabel("Flux (ppm)")
    ax.set_title("Convolved depth + FA1 significance", fontsize=10)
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


def _roundflat_model(ph_unit: np.ndarray, model_ppm: np.ndarray,
                     knee_frac: float = 0.90) -> tuple[np.ndarray, np.ndarray, float]:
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


def _model_dip_center(x: np.ndarray, y: np.ndarray) -> float:
    """Phase of a model transit dip's CENTRE.  The transit is a flat-bottom
    trapezoid, so argmin would land on one EDGE of the floor -- using the mean
    of the whole floor (the deepest 5% of the model) gives the true centre
    that a single-point argmin would miss."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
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


def _detail_yaxis(ax: plt.Axes) -> None:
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


def _zoom(ax: plt.Axes, title: str, center: float,
          bins: tuple[np.ndarray, np.ndarray, np.ndarray],
          model_phase: np.ndarray, model_ppm: np.ndarray,
          bins_dx: Sequence[float], model_dx: float,
          scale: float, durophase: float,
          halves: tuple[float, float] | None = None,
          window: tuple[float, float] | None = None,
          xlab: bool = True, ylab: bool = True) -> None:
    """Zoom panel centred on the engine-detected feature phase `center`
    (feature time / period, exactly as TEC builds `lowtime/period` -- the
    model is NOT snapped to any local data extremum or array dip centre).

    The binned data (error bars, folded curve via `bins_dx` offsets) and the
    transit model (drawn at `model_phase + model_dx`, scaled by `scale` =
    the chi2 depth-factor) are drawn as in TEC: Pri/Odd/Even pass
    model_dx = 0.0 (native phase, C++ `u 1`) and Sec/Ter/Pos pass the
    feature phase (C++ `u ($1 + lowtime/period)`); the model dip sits at
    folded phase 0 by construction, so no measured-dip re-centring is
    applied (see the _render placement note -- 427240420 p1).
    The panel window defaults to `center +- 1.5*durophase`; if `window`
    = (lo, hi) offsets are given (C++ L1075: xrange = feat + 3*tstart/period
    .. feat + 3*tend/period, where tstart/tend need not be symmetric) those
    are used instead.
    The y-axis autoscales to the WINDOW content (baseline kept in view),
    matching TEC's `set autoscale y`, with fine ppm ticks."""
    if window is not None:
        xlo, xhi = center + window[0], center + window[1]
    else:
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
    # X ticks -- gnuplot-faithful placement, exactly as TEC renders it.
    # modshift.cpp emits `set xtics <spacing>` with spacing = (tend-tstart)/period
    # (C++ L1076/1097/1117/1137/1160/1183, one per zoom panel); gnuplot places
    # those ticks at INTEGER MULTIPLES of the spacing anchored at phase 0,
    # clipped to the panel window -- NOT centered on the feature.  Hence a
    # Secondary panel centred
    # at 0.5041 shows ticks 0.458/0.515/0.572 (8w,9w,10w of w=0.0572), not
    # 0.447/0.504/0.561 (c-w, c, c+w).  Verified against the 10-16 anchor
    # reference page (all four zoom panels reproduce to the printed decimals:
    # pri -0.057/0.000/0.057 = -1w,0,+1w; sec 8w,9w,10w; ter -5w,-4w,-3w;
    # pos 2w,3w,4w).  Labels are 3-decimal like TEC's '%5.3f'.
    w = float(durophase)
    if not (w > 0):
        t3 = [center - max(xhi - xlo, 1e-9) / 3, center, center + max(xhi - xlo, 1e-9) / 3]
    else:
        eps = 1e-9
        kmin = int(np.ceil((xlo - eps) / w))
        kmax = int(np.floor((xhi + eps) / w))
        t3 = [k * w for k in range(kmin, kmax + 1)]
        if not t3:
            t3 = [center - w, center, center + w]
    ax.set_xticks(t3)
    ax.set_xticklabels(["%.3f" % v for v in t3], fontsize=6.8, rotation=25,
                       ha="right")
    ymin = min(float(np.nanmin(v)) for v in yvals if v.size and np.any(np.isfinite(v)))
    ymax = max(float(np.nanmax(v)) for v in yvals if v.size and np.any(np.isfinite(v)))
    ymin = min(ymin, 0.0)
    ymax = max(ymax, 0.0)     # keep 0 in frame
    span = max(abs(ymin), abs(ymax), 1e-6)
    pad = 0.14 * span
    ax.set_ylim(ymin - pad, ymax + pad)
    # Axis labels (SME 2026-10-27): the "Phase" x-label is printed only on
    # the bottom row of the page, and the "Flux (ppm)" y-label only on the
    # LEFTMOST panel of each zoom row; the y-TICK NUMBERS stay on every
    # panel (SME re-check 2026-10-27) so each per-panel window still reads
    # standalone.
    if xlab:
        ax.set_xlabel("Phase")
    if ylab:
        ax.set_ylabel("Flux (ppm)")
    _detail_yaxis(ax)
    ax.set_title("%s" % title, fontsize=11)


def _demo_inputs(noise_ppm: float = 25.0,
                 sec_amp_ppm: float | None = None,
                 seed: int = 1) -> tuple[np.ndarray, np.ndarray, float, float, float, float]:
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


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: parse the arguments and build the page."""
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
        if args.period is None:
            args.period = 5.0
        if args.epoch is None:
            args.epoch = 2.5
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
            t = np.loadtxt(args.time)
            flux = np.loadtxt(args.flux)
            model = np.loadtxt(args.model) if args.model else None
        else:
            ap.error("provide --data, or --time/--flux [and --model], or --demo")
        need_depth_args = model is None and (args.depth_ppm is None or args.duration is None)
        if args.period is None or args.epoch is None or need_depth_args:
            ap.error("non-demo run needs --period, --epoch, and "
                     "(model file or --depth-ppm/--duration)")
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
