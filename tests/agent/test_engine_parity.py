# -*- coding: utf-8 -*-
"""
C++-grounded parity tests for the model-shift engine (``code/modshift_page.py``).

Ground truth is the C++ model-shift (``code/modshift.cpp``).  These tests pin
the engine to C++-derived values on a small, deterministic, *well-posed* input,
so a future refactor cannot silently regress the pieces that were deviating
from C++ before the parity fixes:

  * **DMM** = ``mean(per-event depths) / median(per-event depths)``
      (C++ ``DMM()``, ``modshift.cpp`` L269-327).  The pre-fix engine instead
      took the *maximum* per-event depth -- a different quantity.
  * **FA1 / FA2** (first/second-harmonic signal), which run through the
    ``DO_SHIFT`` chi-square decomposition (the ``startti``/``endti`` S1/S2/S3
    vectorisation, incl. the one-sided ``startti == -1`` / empty-inside path
    the TAT test exercises).

The committed goldens (``CPP_DMM``/``CPP_FA1``/``CPP_FA2``) were produced by
compiling the real C++ (``g++ -std=c++14 -O2 -include cmath``) and running it on
the *identical* input.  ``test_dmm_matches_cxx_live`` recompiles the C++ in the
test (skipped when no C++ toolchain/source is present) and asserts the engine
matches a fresh C++ run -- the strongest check.

The input is a uniform-depth multi-transit trapezoid *model* (depth 1.0 at every
transit, the realistic case) with a per-event *data*-depth variation
([0.9, 1.0, 1.15] cycled).  That keeps the reference-transit depth
(``fullmoddepth``) unambiguous while giving DMM a non-trivial mean/median
signal (a max-based engine would be measurably wrong).
"""
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np
import pytest

# --- make code/ importable regardless of pytest's rootdir ------------------
_HERE = os.path.abspath(os.path.dirname(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, os.pardir, os.pardir))
_CODE = os.path.join(_ROOT, "code")
if _CODE not in sys.path:
    sys.path.insert(0, _CODE)
import modshift_page as mp  # noqa: E402


# ---------------------------------------------------------------------------
# Deterministic, well-posed input (uniform-depth model + per-event data change)
# ---------------------------------------------------------------------------
P = 3.7
T_MIN, T_MAX, N = 0.0, 40.0, 5000
EPOCH_IN = 2.0          # C++ shifts the epoch to 2.0 - 3.7 = -1.7 (both do the same)
T14 = 0.2               # full transit width (time units)
INGRESS = 0.5
MODEL_DEPTH = 1.0       # uniform model depth at every transit
DEPS_CYCLE = [0.9, 1.0, 1.15]   # per-event DATA depth (the DMM signal)
N_EVENTS = 11          # transits strictly inside [0, 40] on the epoch lattice


def _build_input():
    t = np.linspace(T_MIN, T_MAX, N)
    epoch = EPOCH_IN
    while epoch > t.min():
        epoch -= P

    events = []
    c = epoch
    while c <= t.max():
        if (c - T14 / 2.0) > 0.0 and (c + T14 / 2.0) < t.max():
            events.append(c)
        c += P

    def trap(x, cc, T14, ing, depth):
        h = T14 / 2.0
        hi = ing * T14 / 2.0
        d = np.abs(x - cc)
        m = np.zeros_like(x)
        m[d <= hi] = depth
        ro = (d > hi) & (d <= h)
        m[ro] = depth * (h - d[ro]) / (h - hi)
        return m

    model = np.zeros_like(t)
    for cc in events:
        model += -trap(t, cc, T14, INGRESS, MODEL_DEPTH)

    flux = np.zeros_like(t)
    for k, cc in enumerate(events):
        dep = DEPS_CYCLE[k % len(DEPS_CYCLE)]
        m = np.abs(t - cc) <= T14 / 2.0
        flux[m] = model[m] * dep
    flux[np.abs(model) < 1e-12] = 0.0
    return t, flux, model


# --- C++-derived goldens (real C++ binary on the SAME input) ---------------
# mean/median of per-event depths =
# mean([0.9,1,1.15,0.9,1,1.15,0.9,1,1.15,0.9,1]) / median(...) = 1.004545...
CPP_DMM = 1.0045454545
CPP_FA1 = 4.6921684998
CPP_FA2 = 1.9263164950
_BASENAME = "parity_dmm"   # token C++ prints first on its stat line


def test_events_count_sane():
    t, flux, model = _build_input()
    assert model.min() <= -MODEL_DEPTH * (1 - 1e-9)
    # uniform model: every transit dips to the same depth (no flat phase-0 points)
    assert abs(model.min() - (-MODEL_DEPTH)) < 1e-9


def test_dmm_matches_cxx_golden():
    t, flux, model = _build_input()
    g = mp._center_and_geometry(t, flux, model, P, EPOCH_IN)
    dmm = mp._dmm(g["t"], g["flux_rel"], g["model_rel"], g)

    # Pin to the C++ mean/median golden (catches a max-based or mis-averaged DMM).
    assert abs(dmm - CPP_DMM) < 1e-6, "DMM engine %r vs C++ %r" % (dmm, CPP_DMM)

    # And to the analytic mean/median of the per-event depths, independently.
    depk = [DEPS_CYCLE[k % len(DEPS_CYCLE)] for k in range(N_EVENTS)]
    expected = float(np.mean(depk) / np.median(depk))
    assert abs(dmm - expected) < 1e-9
    # Guard against the historical MAX-based bug (would give ~ the largest
    # single depth relative to the median, i.e. clearly != 1.0045).
    assert dmm < 1.02 and dmm > 1.0, "DMM should be a mean/median ratio near ~1"


def test_fa_terms_near_cxx_golden():
    t, flux, model = _build_input()
    full = mp.make_modshift_page(
        time=t, flux=flux, model=model, period=P, epoch=EPOCH_IN,
        label="parity", out_pdf="/tmp/opencode/parity_dmm.pdf",
        bins_per_transit=10)
    assert abs(full["sigfa1"] - CPP_FA1) / CPP_FA1 < 1.0e-2
    assert abs(full["sigfa2"] - CPP_FA2) / CPP_FA2 < 1.0e-2
    # Both finite (the chi2/FA machinery ran to completion on real numbers).
    assert np.isfinite(full["sigfa1"]) and np.isfinite(full["sigfa2"])


def _cxx_dmm_live():
    """Compile the repo C++ and read its DMM on the same input.

    Returns the DMM float, or ``None`` when there is no C++ toolchain/source.
    The C++ prints its stat line and then aborts on a cosmetic basename/plot
    quirk (out_of_range) -- that is unrelated to the stats, so we parse stdout
    regardless of the return code.
    """
    if shutil.which("g++") is None:
        return None
    cpp = os.path.join(_CODE, "modshift.cpp")
    if not os.path.exists(cpp):
        return None
    with tempfile.TemporaryDirectory() as d:
        binp = os.path.join(d, "modshift")
        r = subprocess.run(
            ["g++", "-std=c++14", "-O2", "-include", "cmath", cpp, "-o", binp],
            capture_output=True, text=True, timeout=180)
        if r.returncode != 0:
            return None
        t, flux, model = _build_input()
        fin = os.path.join(d, "in.txt")
        with open(fin, "w") as fh:
            fh.write("".join("%g %g %g\n" % (t[i], flux[i], model[i])
                             for i in range(len(t))))
        r2 = subprocess.run(
            [binp, fin, _BASENAME, "pc", "%g" % P, "%g" % EPOCH_IN, "0"],
            capture_output=True, text=True, timeout=180, cwd=d)
        for line in (r2.stdout or "").splitlines():
            toks = line.split()
            if len(toks) >= 7 and toks[0] == _BASENAME:
                try:
                    v = float(toks[6])   # 6th stat = depthmedmeanrat (DMM)
                    if np.isfinite(v):
                        return v
                except ValueError:
                    continue
    return None


def test_dmm_matches_cxx_live():
    ref = _cxx_dmm_live()
    if ref is None:
        pytest.skip("no C++ toolchain/source to compile modshift.cpp")
    t, flux, model = _build_input()
    g = mp._center_and_geometry(t, flux, model, P, EPOCH_IN)
    dmm = mp._dmm(g["t"], g["flux_rel"], g["model_rel"], g)
    assert abs(dmm - ref) < 1e-6, "engine DMM %r != live C++ DMM %r" % (dmm, ref)


def test_tat_runs_both_sides_without_error():
    """TAT runs ``_do_shift`` on the left half and right half of the data; the
    right half is the one-sided case that exercises the C++ ``startti == -1`` /
    empty-inside-loop chi2 path (the path that was deviating pre-fix).  It must
    run to completion and return a finite, non-negative ``siglr``."""
    t, flux, model = _build_input()
    g = mp._center_and_geometry(t, flux, model, P, EPOCH_IN)
    Tat = mp._tat(g["t"], g["flux_rel"], g["model_rel"], g)
    assert np.isfinite(Tat["siglr"])
    assert Tat["siglr"] >= 0.0
