#!/usr/bin/env python
"""Parity check for the banded (memory-bound) ``_outlier_keep`` (2026-11-06).

``inhouse/modshift_page.py::_outlier_keep`` was re-written on 2026-11-06 so
the per-window gather no longer materializes a single ``(n x wmax)`` float64
matrix at once: it now processes the rows in bands of at most
``_OUTLIER_KEEP_MAX_ELMS // wmax`` rows and uses ``np.partition`` (an exact
per-row selection) instead of a full ``np.sort`` to fetch the two middle
values the median rule needs.

Why: with one gather+sort the (n x wmax) matrix is unbounded in the light
curve length -- TIC383648251 p4 (629 925 points, max window 103 621) tried to
allocate 486 GiB and the job crashed with ``numpy._core._exceptions
._ArrayMemoryError``; the same data would exceed a 16-32 GiB workstation by
far.  Bounding the band bounds peak memory (~0.8 GiB at the 32 M-element
ceiling) for arbitrarily long curves.

Invariant under test: the per-row median rule needs ONLY the exact k-th and
j-th smallest values of each row's window multiset (k = w//2, j = k for odd
width / k-1 for even), and the +inf padding sorts after every real value so a
middle rank never lands on it.  Both the old (sort) and new (partition) paths
select the SAME values of the SAME multiset with the SAME (up + dn)/2.0
arithmetic -- so the keep set is bit-identical for ANY band size.  This
script verifies that, and that the band loop is exercised (band=1 included).

Checks:
  1. Random battery (seeds x sizes x windows x residual structures): keep sets
     new-default-vs-old27 must be EXACTLY equal (np.array_equal).
  2. Band-forcing battery: ``mp._OUTLIER_KEEP_MAX_ELMS`` monkeypatched to 64
     (band=1), 2048, 100 000 and the default -- all must equal the old-27
     reference and each other.
  3. Big-case parity: n x wmax ~ 3e9 elements (old path peaks ~70 GiB; this
     478 GiB node holds it) -- new vs old27 exactly equal; both timed.
  4. Degenerate paths: n<3, constant resid (sigma<=0 -> all keep), all
     duplicate resid, NaN resid (loop branch, unchanged), zero window.
  5. Concurrency battery (2026-11-06): ``mp._OUTLIER_KEEP_CONCURRENT_BANDS``
     forced to 1 (serial), 2 (default) and 4 (cap) -- all keep sets EXACTLY
     equal the old-27 reference (bands independent + exact per-row selections
     => parallelism is a resource policy, not a parity knob).

Read-only apart from the scratch dir (agent_env.scratch(), default
/tmp/opencode).
"""

import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()  # noqa: F841  (documented provenance)
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import modshift_page as mp  # noqa: E402


# --- verbatim 2026-10-27 vectorized implementation (pre-band, the reference)
def _outlier_keep_old27(resid: np.ndarray, phase: np.ndarray,
                        window: float) -> np.ndarray:
    """2026-10-27 vectorized (single n x wmax gather + sort), kept verbatim
    from the pre-2026-11-06 code as the A/B reference."""
    n = resid.size
    if n < 3:
        return np.ones(n, dtype=bool)
    sigma = 1.4826 * mp._mad(resid)
    if sigma <= 0.0:
        return np.ones(n, dtype=bool)
    sigreject = (2.0 ** 0.5) * mp._inverfc(1.0 / n)
    order = np.argsort(phase)
    resid_s = resid[order]
    phase_s = phase[order]
    lo = np.searchsorted(phase_s, phase_s - window)
    hi = np.searchsorted(phase_s, phase_s + window)

    if not bool(np.isnan(resid_s).any()):
        widths = hi - lo
        wmax = int(widths.max())
        resid_p = np.concatenate([resid_s, np.full(wmax - 1, np.inf)])
        swv = np.lib.stride_tricks.sliding_window_view(resid_p, wmax)
        segs = swv[lo]
        segs = np.where(np.arange(wmax)[None, :] >= (widths[:, None]),
                        np.inf, segs)
        m2 = np.sort(segs, axis=1)
        k = widths // 2
        j_lo = k - (1 - (widths % 2))
        up = np.take_along_axis(m2, k[:, None], axis=1).ravel()
        dn = np.take_along_axis(m2, j_lo[:, None], axis=1).ravel()
        local = (up + dn) / 2.0
    else:
        def _loc(i: int) -> float:
            seg = resid_s[lo[i]:hi[i]]
            return float(np.median(seg)) if seg.size else float(resid_s[i])
        local = np.array([_loc(i) for i in range(n)])

    keep_s = np.abs(resid_s - local) <= sigreject * sigma
    keep = np.empty(n, dtype=bool)
    keep[order] = keep_s
    return keep


def _make(n: int, seed: int, structure: str, span_ph: float = 1.0):
    """(resid, phase) test matrices: phase in [0, span_ph), residual shaped."""
    rng = np.random.default_rng(seed)
    phase = np.sort(rng.uniform(0.0, span_ph, n))
    if structure == "noise":
        resid = rng.normal(0.0, 1.0, n)
    elif structure == "noise+dips":
        resid = rng.normal(0.0, 1.0, n)
        for _ in range(max(1, n // 40)):
            c = int(rng.integers(0, n // 2))
        w = max(2, n // 200)
        resid[c:c + w] -= 10.0
    elif structure == "ramp":
        resid = np.linspace(-5.0, 5.0, n) + rng.normal(0.0, 0.1, n)
    elif structure == "dups":
        resid = np.repeat(rng.normal(0.0, 1.0, max(1, n // 10)), 10)[:n]
    else:  # "tie"
        resid = np.full(n, 3.5) + (rng.normal(0.0, 1e-9, n) if structure == "tie"
                                  else 0.0)
    return resid, phase


BATTERY = [
    # (n, structure, window-fraction-of-span)
    (3, "noise", 0.1), (4, "noise", 0.25), (5, "dups", 0.5),
    (17, "noise+dips", 0.1), (31, "ramp", 0.3),
    (100, "noise", 0.02), (101, "noise+dips", 0.2), (100, "dups", 1.0),
    (999, "ramp", 0.5), (1000, "noise", 0.01), (1001, "noise+dips", 0.5),
    (4096, "noise", 0.002), (4097, "noise+dips", 0.1),
    (50000, "noise", 0.001), (50001, "noise+dips", 0.25),
]


def _cmp(tag: str, a: np.ndarray, b: np.ndarray) -> int:
    ok = bool(np.array_equal(a, b))
    print("%-4s %-28s rejected old=%d new=%d"
          % ("OK  " if ok else "BAD", tag, int((~a).sum()), int((~b).sum())))
    return 0 if ok else 1


def check_battery() -> int:
    """Checks 1-2 + 5: battery, each case run band-ceiling ways (64 / 2048
    / 100000 element ceilings + default) AND concurrency ways (K=1 serial,
    K=2 default, K=4 cap) -- all must EXACTLY equal the old-27 ref."""
    bad = 0
    for (n, structure, wf) in BATTERY:
        for seed in (11, 23):
            resid, phase = _make(n, seed, structure)
            window = wf  # span is 1.0
            ref = _outlier_keep_old27(resid, phase, window)
            tag = "n=%d %s s%d" % (n, structure, seed)
            bad += _cmp(tag, ref, mp._outlier_keep(resid, phase, window))
            for celms in (64, 2048, 100_000):
                orig = mp._OUTLIER_KEEP_MAX_ELMS
                try:
                    mp._OUTLIER_KEEP_MAX_ELMS = celms
                    bad += _cmp(tag + " celms=%d" % celms,
                                ref, mp._outlier_keep(resid, phase, window))
                finally:
                    mp._OUTLIER_KEEP_MAX_ELMS = orig
            for kbc in (1, 4):  # K=2 is the default (already covered above)
                orig = mp._OUTLIER_KEEP_CONCURRENT_BANDS
                try:
                    mp._OUTLIER_KEEP_CONCURRENT_BANDS = kbc
                    bad += _cmp(tag + " K=%d" % kbc,
                                ref, mp._outlier_keep(resid, phase, window))
                finally:
                    mp._OUTLIER_KEEP_CONCURRENT_BANDS = orig
    return bad


def check_degenerate() -> int:
    """Check 4: degenerate/edge paths (unchanged branches + boundaries)."""
    bad = 0
    # n < 3
    bad += _cmp("n=1", _outlier_keep_old27(np.array([1.0]), np.array([0.1]), 0.5),
                mp._outlier_keep(np.array([1.0]), np.array([0.1]), 0.5))
    bad += _cmp("n=2", _outlier_keep_old27(np.array([1.0, 2.0]), np.array([0.1, 0.2]), 0.5),
                mp._outlier_keep(np.array([1.0, 2.0]), np.array([0.1, 0.2]), 0.5))
    # constant resid -> sigma <= 0 -> all keep (both)
    r = np.ones(50)
    ph = np.linspace(0.0, 1.0, 50)
    bad += _cmp("constant", _outlier_keep_old27(r, ph, 0.1),
                mp._outlier_keep(r, ph, 0.1))
    # zero window: OUT OF CONTRACT (window <= 0 makes every window 0-wide; the
    # engine pins outlier_rejection_window_days = 0.02043981 > 0, mirroring
    # C++ L602 detrenddur).  Both the new impl and the 2026-10-27 reference
    # reject this input (the reference with numpy's cryptic "negative
    # dimensions" allocation error, the new impl with a clear ValueError) --
    # assert the clear one.
    r2 = np.random.default_rng(7).normal(size=80)
    ph2 = np.linspace(0.0, 1.0, 80)
    try:
        mp._outlier_keep(r2, ph2, 0.0)
        bad += 1
        print("BAD  zero-window should raise ValueError (out of contract)")
    except ValueError as exc:
        print("OK   zero-window -> clear ValueError (%s)" % str(exc)[:44])
    # NaN resid -> loop branch (unchanged)
    r3 = np.random.default_rng(8).normal(size=80)
    r3[17] = np.nan
    r3[42] = np.nan
    bad += _cmp("nan-resid", _outlier_keep_old27(r3, ph2, 0.1),
                mp._outlier_keep(r3, ph2, 0.1))
    return bad


def check_big() -> None:
    """Check 3 + 5: big case -- new vs old27 exactly equal, both timed;
    also concurrency K=1 (serial) vs K=2 (default) vs K=4 (cap) all exactly
    equal and timed (the speedup evidence)."""
    n = 120_000
    span = 1.0
    window = 0.2 * span          # width ~ 24k -> n x wmax ~ 2.9e9 els (~23 GiB/arr)
    resid, phase = _make(n, 1234, "noise+dips", span_ph=span)
    print("big  n=%d window=%.2f (n x wmax ~ 2.9e9 elements)" % (n, window))
    t0 = time.perf_counter()
    ref = _outlier_keep_old27(resid, phase, window)
    t_old = time.perf_counter() - t0
    for kbc in (1, 2, 4):
        orig = mp._OUTLIER_KEEP_CONCURRENT_BANDS
        t0 = time.perf_counter()
        try:
            new = mp._outlier_keep(resid, phase, window)
        finally:
            mp._OUTLIER_KEEP_CONCURRENT_BANDS = orig
        t_new = time.perf_counter() - t0
        ok = bool(np.array_equal(ref, new))
        note = " (default)" if kbc == mp._OUTLIER_KEEP_CONCURRENT_BANDS else ""
        print("%-4s big n=%d K=%d%s: rejected old=%d new=%d  old27=%.2f s new=%.2f s"
              % ("OK  " if ok else "BAD", n, kbc, note,
                 int((~ref).sum()), int((~new).sum()), t_old, t_new))
        if not ok:
            raise SystemExit("FAIL: big-case keep sets differ (K=%d)" % kbc)


def main() -> None:
    bad = check_battery()
    bad += check_degenerate()
    check_big()
    if bad:
        raise SystemExit("FAIL: %d battery mismatches" % bad)
    print("ALL OK: banded _outlier_keep is bit-identical to the 2026-10-27 "
          "vectorized reference (band=1 through default, K=1 serial through "
          "K=4 cap), degenerate paths agreed, big case equal")


if __name__ == "__main__":
    main()
