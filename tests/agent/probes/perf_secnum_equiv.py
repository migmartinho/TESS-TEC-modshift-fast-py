"""Parity check: vectorized ``dvt_fluxes._secnum_for`` vs the former loop.

The 2026-11-01 speedup replaced the per-resample-group
``for i in range(len(g)): np.unique(g[i], return_counts=True)`` loop with a
bincount table.  Since ``np.unique`` returns values in ascending order and
``np.argmax`` takes the FIRST maximum, each row's mode is the *smallest*
sector ID among the tied max-count sectors; the bincount table is indexed
by the same ascending uniques and uses the same argmax, so the result must
be bit-identical.

This script asserts that on:
  * synthetic grids (resamp in {1, 3, 15}, adversarial tie blocks,
    out-of-sector fallback rows, first-group validity trim, large n), and
  * a realistic-size grid (285 044 rows @ resamp 1 with 22 sector blocks),
the vectorized function returns an array equal to a verbatim copy of the
old loop (kept here as the reference and not imported, so the check stays
valid after the module change).

Run:
    .venv/bin/python tests/agent/probes/perf_secnum_equiv.py
Exits 0 with "ALL SECNUM EQUIV CHECKS PASSED" on success.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "inhouse"))

import dvt_fluxes  # noqa: E402


def _secnum_for_old(cad: np.ndarray, time: np.ndarray, lc_init: np.ndarray,
                    pdc: np.ndarray, resamp: int,
                    blocks: tuple[tuple[int, int, int], ...]) -> np.ndarray:
    """Verbatim copy of the pre-2026-11-01 loop (reference)."""
    n0 = len(cad)
    newN = int(n0 // resamp)
    oldN = newN * resamp
    if oldN <= 0:
        return np.empty(0, dtype=int)
    secraw = np.ones(n0, dtype=int)
    for s, a, b in blocks:
        secraw[np.where((cad >= a) & (cad <= b))[0]] = s
    g = np.reshape(secraw[:oldN], (newN, resamp))
    valid = ((np.isfinite(time[:oldN])
              & np.isfinite(lc_init[:oldN])
              & np.isfinite(pdc[:oldN])).reshape(newN, resamp).all(axis=1))
    if not valid[0]:
        g = g[int(np.argmax(valid)):]
    secnum = np.empty(len(g), dtype=int)
    for i in range(len(g)):
        uvc = np.unique(g[i], return_counts=True)
        secnum[i] = uvc[0][np.argmax(uvc[1])]
    return secnum


def _check(tag: str, cad: np.ndarray, time: np.ndarray, lc: np.ndarray,
           pdc: np.ndarray, resamp: int,
           blocks: tuple[tuple[int, int, int], ...]) -> None:
    new = dvt_fluxes._secnum_for(cad, time, lc, pdc, resamp, blocks)
    old = _secnum_for_old(cad, time, lc, pdc, resamp, blocks)
    assert new.dtype == old.dtype, (tag, new.dtype, old.dtype)
    assert new.shape == old.shape, (tag, new.shape, old.shape)
    assert np.array_equal(new, old), (tag,
                                      (new != old).sum(), "differing rows")


def main() -> int:
    rng = np.random.default_rng(20261101)

    # 10 sector blocks with deliberate tie/edge cases (split sectors,
    # interleaved fallbacks, wide/narrow spans)
    blocks = ((1, 0, 50), (2, 51, 120), (2, 121, 200),   # sector 2 split
              (3, 201, 260), (1, 261, 300), (4, 301, 400),
              (2, 401, 420), (5, 500, 600))

    # 1) small adversarial grids, several resamples
    for resamp in (1, 3, 15):
        for n in (233, 1000):
            cad = rng.integers(0, 900, n)
            t = np.full(n, 1700.0)
            lc = np.full(n, 1.0)
            pdc = np.full(n, 1.0)
            _check(f"syn n={n} resamp={resamp}", cad, t, lc, pdc, resamp, blocks)

    # 2) NaN contamination -> first-group trim path
    n = 400
    cad = np.arange(n)
    t = np.full(n, 1700.0); lc = np.full(n, 1.0); pdc = np.full(n, 1.0)
    for bad in (0, 1, 3):
        t2 = t.copy(); t2[bad] = np.nan
        _check(f"nantrim bad={bad} r1", cad, t2, lc, pdc, 1, blocks)
        _check(f"nantrim bad={bad} r3", cad, t2, lc, pdc, 3, blocks)

    # 3) realistic 2-min SPOC grid: 285044 rows, 22 sector cadence blocks
    n = 285044
    cad = np.arange(n)
    t = np.full(n, 1700.0)
    lc = np.full(n, 1.0)
    pdc = np.full(n, 1.0)
    big = tuple((int(s + 3), start, start + int(rng.integers(9000, 14000)))
                for s, start in enumerate(
                    int(x) for x in np.linspace(0, n - 9000, 22)))
    _check("realistic 285044 r1", cad, t, lc, pdc, 1, big)

    print("ALL SECNUM EQUIV CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
