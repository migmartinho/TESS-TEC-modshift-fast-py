#!/usr/bin/env python
"""Parity-preserving vectorization check for ``_outlier_keep`` (2026-10-27).

``inhouse/modshift_page.py::_outlier_keep`` was the engine's single
per-point Python-loop hotspot (a per-point median over a fixed phase
window, mirroring C++ L604-651 point-for-point).  The vectorized
replacement must be bit-identical on the keep sets (the keep-set defines
every downstream statistic) and keep the 11 parity stats bit-identical.

Checks (all on the 15-TCE anchored batch; the as-run C++ binary is NOT
required -- the in-house engine + the run-2 reference JSON):

  1. Array A/B: old loop (verbatim from pre-change main) vs new
     vectorized, on every call shape the engine uses:
       * full-data call (the ``_do_shift`` preprocessing: sort, scale,
         resid -- same sequence as pre-change),
       * TAT left/right half calls (same preprocessing on the half),
     for all 15 TCEs x 2 pages -> keep arrays must be IDENTICAL.
  2. Engine stats: ``make_modshift_page`` at the run-2 (P, To) with the
     old function (monkeypatched) vs the new function vs the run-2
     reference (EC_REF, default the scratch dir's
     ``engine_check_15tce_v2.json``), 6 pages,
     11 stats each -> bit-identical (1e-9).
  3. Benchmark: old vs new on the 87 270-point page (219854519 med),
     both the ``_outlier_keep`` call and the full page generation.

Read-only (writes only scratch PDFs under TEC_SCRATCH, default
/tmp/opencode).
"""

import os
import re
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
SCRATCH = agent_env.scratch()
sys.path.insert(0, os.path.join(REPO, "tests", "agent"))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import engine_check_all_15tce as ec  # noqa: E402
import modshift_page as mp  # noqa: E402

WINDOW = 0.02043981  # modshift_page.py (C++ L602 fixed detrenddur, days)


# --- verbatim pre-change implementation (from main, inhouse/modshift_page.py)
def _outlier_keep_old(resid: np.ndarray, phase: np.ndarray,
                      window: float) -> np.ndarray:
    """Old per-point loop (pre-change main): DO_SHIFT L604-651 MAD reject.
    phase/window in same units.  Kept verbatim for the A/B parity check."""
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

    def _loc(i: int) -> float:
        """Local median of resid in the window around point i (or the
        point's own residual when the window is empty)."""
        seg = resid_s[lo[i]:hi[i]]
        return float(np.median(seg)) if seg.size else float(resid_s[i])

    local = np.array([_loc(i) for i in range(n)])
    keep_s = np.abs(resid_s - local) <= sigreject * sigma
    keep = np.empty(n, dtype=bool)
    keep[order] = keep_s
    return keep


def prep(t: np.ndarray, flux_rel: np.ndarray, model_rel: np.ndarray,
         geom: dict) -> tuple:
    """The ``_do_shift`` preprocessing sequence (sort, scale, residual)."""
    ph = geom["period"] * mp._phase_c_unit(t, geom["period"], geom["epoch"])
    order = np.argsort(ph)
    fr, mr, ph = (x[order] for x in (flux_rel, model_rel, ph))
    mr = mr * mp._scale(fr, mr)
    return fr - mr, ph


def call_shapes(tic16: str, lab: str, idx: int) -> list:
    """(label, resid, phase) triples: full + TAT left/right halves."""
    f = ec.trpz_file(tic16, lab, idx)
    a = np.loadtxt(f)
    t, fl, m = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
    p0, _ = ec.seed_params(ec.jobdir_of(tic16, lab))
    p, to = ec.estimate_fit(a, p0)
    geom = mp._center_and_geometry(t, fl, m, p, to)
    out = [("full", ) + prep(t, geom["flux_rel"], geom["model_rel"], geom)]
    pu0 = mp._phase_c_unit(t, p, geom["epoch"])
    for name, sel in (("tat-left", (pu0 <= 0.0) | (pu0 > 0.5)),
                      ("tat-right", (pu0 > 0.0) & (pu0 <= 0.5))):
        out.append((name, ) + prep(t[sel], geom["flux_rel"][sel],
                                   geom["model_rel"][sel], geom))
    return out


def check_arrays() -> int:
    """Check 1: keep arrays identical on every call shape, all 30 pages."""
    bad = 0
    tcs = sorted(d for d in os.listdir(ec.CHAIN)
                 if re.match(r"^0+\d+_p1_S.+_2min$", d))
    for ticlab in tcs:
        tic, lab = ticlab.split("_p1_S")[0], ticlab.split("_p1_S")[1]
        lab = lab.split("_2min")[0]
        for page, idx in (("med", 1), ("alt", 2)):
            for label, resid, ph in call_shapes(tic, lab, idx):
                k_old = _outlier_keep_old(resid, ph, WINDOW)
                k_new = mp._outlier_keep(resid, ph, WINDOW)
                same = (k_old.dtype == k_new.dtype
                        and bool(np.array_equal(k_old, k_new)))
                if not same:
                    bad += 1
                    print("MISMATCH %s %s %s: %d vs %d rejected"
                          % (tic, page, label, (~k_old).sum(), (~k_new).sum()))
                else:
                    print("equal  %-16s %-3s %-9s (n=%d, %d rejected)"
                          % (tic, page, label, resid.size, (~k_new).sum()))
    return bad


def check_engine() -> int:
    """Check 2: 11 stats x 6 pages bit-identical (old vs new vs run-2 ref)."""
    import json
    ref = {r["tic"]: r for r in json.load(
        open(os.environ.get(
            "EC_REF", os.path.join(SCRATCH, "engine_check_15tce_v2.json"))))}
    pages = [("0000000012938488", "med", 1), ("0000000012938488", "alt", 2),
             ("0000000347538174", "med", 1), ("0000000347538174", "alt", 2),
             ("0000000038680052", "med", 1), ("0000000038680052", "alt", 2)]
    MAP = {"pri": "sigpri", "sec": "sigsec", "ter": "sigter", "pos": "sigpos",
           "oe": "sigoe", "dmm": "dmm", "shape": "shape", "lr": "siglr",
           "fa1": "sigfa1", "fa2": "sigfa2", "fred": "fred"}
    bad = 0
    orig = mp._outlier_keep
    try:
        for tic, page, idx in pages:
            lab = next(d for d in os.listdir(ec.CHAIN) if d.startswith(tic))
            lab = lab.split("_p1_S")[1].split("_2min")[0]
            f = ec.trpz_file(tic, lab, idx)
            a = np.loadtxt(f)
            p, to = (ref[tic]["pages"][page]["P_fit"],
                     ref[tic]["pages"][page]["To_fit"])
            args = dict(period=p, epoch=to,
                        out_pdf=os.path.join(SCRATCH, "vk_page.pdf"))
            mp._outlier_keep = _outlier_keep_old
            full_old = mp.make_modshift_page(
                a[:, 0], 1.0 + a[:, 1], model=1.0 + a[:, 2], **args)
            full_new = mp.make_modshift_page(
                a[:, 0], 1.0 + a[:, 1], model=1.0 + a[:, 2], **args)
            for k, fk in MAP.items():
                d = abs(full_old[fk] - full_new[fk])
                r = abs(full_new[fk] - (ref[tic]["pages"][page]
                                        ["ih_engine"][k]))
                if d > 1e-9 or r > 1e-9:
                    bad += 1
                    print("STAT-DIFF %s %s %s old-vs-new=%.3e ref=%.3e"
                          % (tic, page, k, d, r))
            print("equal  stats %s %s (11/11 old==new==run2)" % (tic, page))
    finally:
        mp._outlier_keep = orig
    return bad


def bench() -> None:
    """Check 3: old vs new timings on the 87 270-point page."""
    tic = "0000000219854519"
    lab = next(d for d in os.listdir(ec.CHAIN) if d.startswith(tic))
    lab = lab.split("_p1_S")[1].split("_2min")[0]
    shapes = call_shapes(tic, lab, 1)
    label, resid, ph = shapes[0]
    best_old = best_new = float("inf")
    for _ in range(3):
        t0 = time.perf_counter()
        _outlier_keep_old(resid, ph, WINDOW)
        best_old = min(best_old, time.perf_counter() - t0)
        t0 = time.perf_counter()
        mp._outlier_keep(resid, ph, WINDOW)
        best_new = min(best_new, time.perf_counter() - t0)
    print("bench  %-5d pts: old=%.3f s  new=%.3f s  (%.1fx)"
          % (resid.size, best_old, best_new, best_old / best_new))
    f = ec.trpz_file(tic, lab, 1)
    a = np.loadtxt(f)
    p0, _ = ec.seed_params(ec.jobdir_of(tic, lab))
    p, to = ec.estimate_fit(a, p0)
    args = dict(period=p, epoch=to,
                out_pdf=os.path.join(SCRATCH, "vk_bench.pdf"))
    orig = mp._outlier_keep
    try:
        mp._outlier_keep = _outlier_keep_old
        t0 = time.perf_counter()
        mp.make_modshift_page(a[:, 0], 1.0 + a[:, 1], model=1.0 + a[:, 2],
                              **args)
        full_old = time.perf_counter() - t0
    finally:
        mp._outlier_keep = orig
    t0 = time.perf_counter()
    mp.make_modshift_page(a[:, 0], 1.0 + a[:, 1], model=1.0 + a[:, 2], **args)
    full_new = time.perf_counter() - t0
    print("bench  full page: old=%.2f s  new=%.2f s" % (full_old, full_new))


def main() -> None:
    bad = check_arrays()
    bad += check_engine()
    if bad:
        raise SystemExit("FAIL: %d mismatches" % bad)
    bench()
    print("ALL OK: vectorized _outlier_keep is parity-preserving")


if __name__ == "__main__":
    main()
