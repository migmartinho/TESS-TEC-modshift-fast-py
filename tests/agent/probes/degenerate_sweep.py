#!/usr/bin/env python
"""Degenerate-input sweep for the in-house modshift engine (2026-10-27).

Hardening check #3 before sharing with the SPOC/TESS-MIT SMEs: inputs that
legitimately occur in the wild (or that a reviewer will poke at) must not
crash the engine, and their behavior should be defensible -- ideally the
same degenerate behavior the C++ reference would produce (NaN comparisons
false in both, all-reject in both).

Two tiers:

  U (unit, on mp._outlier_keep directly):
    n<3; sigma=0 (flat residuals); wmax=1 (no window overlap, spaced
    phases); phase ties (permutation invariance of the keep set); a dense
    single-cluster (wmax=n, every window is the whole array); NaN input
    (NaN-safe fallback; expect the same all-reject a true C++ NaN
    comparison would give, since |r-s| <= c*NaN is false for every point).
  E (engine, synthetic light curves through mp.make_modshift_page):
    single-transit; near-zero depth (depth < noise); extreme duration
    (0.35 P); a very short light curve (40 pts); a flat (depth=0) curve.
    Each must run to completion; pri>0 is required on the clean
    single-transit case only.

Read-only apart from scratch PDFs under the TEC_SCRATCH dir
(default ``/tmp/opencode``).
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
SCRATCH = agent_env.scratch()
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import modshift_page as mp  # noqa: E402

WINDOW = 0.02043981   # fixed detrend window (days) the engine uses
T0 = 2459000.0
FAILS: list[str] = []


def check(name: str, ok: bool, note: str = "") -> None:
    print("%-4s %-28s %s" % ("OK" if ok else "FAIL", name, note))
    if not ok:
        FAILS.append(name)


def synth(n: int = 2000, p: float = 3.0, dur: float = 0.12,
          depth: float = 2000.0, b: float = 0.3, seed: int = 7
          ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(time, flux 1+rel, model 1+rel) synthetic trapezoid light curve.

    Flat-bottomed trapezoid in phase around 0 (the TEC model shape),
    b is accepted for signature symmetry with the TEC model but the
    in-house engine consumes only the model array.
    """
    rng = np.random.default_rng(seed)
    span = 60.0
    t = T0 + np.linspace(0.0, span, n)
    # transits centered exactly on t = T0, T0 + p, ... (the epoch passed
    # to the engine is T0; the engine assumes an epoch-centered trapezoid)
    ph = ((t - T0) / p) % 1.0
    ph = np.where(ph > 0.75, ph - 1.0, ph)
    half = dur / 2.0 / p
    core = dur / 4.0 / p
    model = np.zeros(n)
    inb = np.abs(ph) < half
    core_mask = np.abs(ph) < core
    model[core_mask] = -depth * 1e-6
    ramp = np.logical_and(inb, ~core_mask)
    xr = (np.abs(ph)[ramp] - core) / (half - core)   # 0 core edge, 1 in-edge
    model[ramp] = -depth * 1e-6 * (1.0 - xr)
    flux = 1.0 + model + rng.normal(0.0, 3e-5, n)
    return t, flux, 1.0 + model


def unit_sweeps() -> None:
    print("\n-- unit: _outlier_keep --")
    ph3 = np.array([0.1, 0.3, 0.5])
    r = mp._outlier_keep(np.ones(1), ph3[:1], WINDOW)
    check("n=1 all-keep", bool(r.all()))
    r = mp._outlier_keep(np.ones(2), ph3[:2], WINDOW)
    check("n=2 all-keep", bool(r.all()))
    r = mp._outlier_keep(np.array([1.0, 2.0, 3.0]), ph3, WINDOW)
    check("n=3 all-keep", bool(r.all()))

    ph10 = np.linspace(0.05, 0.95, 10)
    r = mp._outlier_keep(np.full(10, 123.0), ph10, WINDOW)
    check("sigma=0 all-keep", bool(r.all()))

    spaced = np.array([0.05, 0.5, 0.9])            # no window overlap
    r = mp._outlier_keep(np.array([1.0, 9.0, -3.0]), spaced, WINDOW)
    check("wmax=1 all-keep", bool(r.all()))

    # Phase ties: keep set must be identical under a phase permutation
    # (neighbor SETS are order-independent, so per-point keep must be too).
    ph_ties = np.array([0.2, 0.2, 0.2, 0.5, 0.8, 0.8, 0.8, 0.9])
    res_ties = np.array([1.0, 2.0, 2.5, -4.0, 0.5, 0.5, 7.0, 3.0])
    k1 = mp._outlier_keep(res_ties, ph_ties, WINDOW)
    perm = np.array([7, 6, 5, 4, 3, 2, 1, 0])
    k2 = mp._outlier_keep(res_ties[perm], ph_ties[perm], WINDOW)
    same = bool(np.array_equal(k1, k2[perm]))
    check("phase-ties permutation-invariant", same,
          "keep1=%s keep2=%s" % (k1.tolist(), k2[perm].tolist()))

    dense = np.linspace(0.49, 0.51, 60)            # everything in one window
    r = mp._outlier_keep(np.abs(np.arange(60) - 30), dense, WINDOW)
    check("dense cluster (wmax=n) no-crash", r.dtype == bool)

    # NaN: fallback path; C++ NaN comparisons are all false -> all-reject
    res_nan = np.full(10, 0.001)
    res_nan[5] = np.nan
    r = mp._outlier_keep(res_nan, ph10, WINDOW)
    check("NaN input all-reject (C++ parity)", bool((~r).all()),
          "kept=%d" % int(r.sum()))


def engine_sweeps() -> None:
    print("\n-- engine: make_modshift_page --")
    pdf = os.path.join(SCRATCH, "degen_%s.pdf")
    cases = (
        # (name, synth kw, pri_expected) -- pri_expected: True = clean run
        # with pri>0; False = clean run (no pri requirement); None = the
        # documented clean ValueError (flat model: stats undefined; the
        # C++ reference emits zeros + a NaN profile that breaks gnuplot).
        ("single-transit", dict(n=1600, p=3.0, dur=0.12, depth=2000.0,
                                b=0.3), True),
        ("near-zero-depth", dict(n=1600, p=3.0, dur=0.12, depth=8.0,
                                 b=0.3), False),
        ("extreme-duration", dict(n=1600, p=3.0, dur=1.05, depth=1500.0,
                                  b=0.5), False),
        ("very-short-lc", dict(n=40, p=1.0, dur=0.30, depth=2500.0,
                               b=0.2), None),
        ("flat-depth-0", dict(n=1200, p=3.0, dur=0.12, depth=0.0,
                              b=0.3), None),
    )
    for name, kw, pri in cases:
        try:
            t, flux, model = synth(**kw)
            full = mp.make_modshift_page(t, flux, model=model,
                                         period=kw["p"], epoch=T0,
                                         out_pdf=pdf % name)
        except ValueError as e:
            want_err = (pri is None
                        and ("flat" in str(e) or "no in-transit" in str(e)))
            check("engine %s" % name, bool(want_err),
                  ("documented clean error: %s" % str(e)[:90])
                  if want_err else "unexpected ValueError: %s" % str(e)[:90])
            continue
        except Exception as e:      # noqa: BLE001
            check("engine %s" % name, False, "%s: %s" % (type(e).__name__,
                                                         str(e)[:80]))
            continue
        ok = bool(np.isfinite(
            [full[k] for k in ("sigpri", "sigoe", "dmm", "shape")]).all())
        if pri is True:
            ok = ok and full["sigpri"] > 0.0
        check("engine %s" % name, ok,
              "pri=%.4g oe=%.4g dmm=%.4g shape=%.4g"
              % (full["sigpri"], full["sigoe"], full["dmm"], full["shape"]))


def main() -> int:
    unit_sweeps()
    engine_sweeps()
    print()
    if FAILS:
        print("FAIL: %d case(s): %s" % (len(FAILS), ", ".join(FAILS)))
        return 1
    print("ALL OK: degenerate inputs handled (no crashes; defined behavior)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
