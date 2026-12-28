"""A/B basin diagnostic: which side's arrays/code pick the TEC vs in-house basin.

Context (SME-50, row 427240420 p1 alt): the TEC chain's published fit is
exactly the TCE ephemeris seed (``bestphysvals == origests``), while the
in-house engine converges to an improved basin (To +7 min, depth 118 k vs
162 k ppm).  Both sides were already proven to be:

  * the same 6-start Nelder-Mead with identical options
    (code/pgmcmc.py L848 == inhouse/trpz_fit.py L580),
  * the same seed (``np.random.seed(20261026)`` -- code/modshift_test.py
    L428, added 2026-10-26; the in-house driver mirrors it),
  * the same per-start RNG draw (5 ``np.random.rand`` then the fixed-
    parameter replace).

The only free inputs left are the fit ARRAYS (normlc/normts/normes/
fitdata/sampleit/cadlen).  This script runs the disambiguating cells:

  A    chain code  + chain(pkl) arrays   -> expect: seed basin (TEC published)
  C'   in-house code + chain(pkl) arrays -> the cell under test

  * If A == published-TEC and C' == A -> identical arrays + verbatim
    minimizer agree; the in-house published (improved) basin must then come
    from DIFFERENT FLUX (flux-parity class: seed/minimizer are already
    shared, flux is the residual).
  * If A == published-TEC but C' is the improved basin -> same arrays,
    verbatim minimizer, different basin => an unfaithful mirror in the
    in-house setup/draws/likehood -- a concrete in-house defect to find.

Per run it records (via a scipy.optimize.minimize wrapper) the 6
Nelder-Mead start points (x0), per-start final x/fun, and reports whether
the selected basin is the TCE seed, so any RNG-stream misalignment between
the two codebases is visible at the draw level.

Run:
    .venv/bin/python tests/agent/probes/ab_basin_diag.py \
        [--pkl runs/analysis/tec_chain_sme50_20261029/tec/.../modshift_1_runstart.pkl]
Diagnostic: reports, does not assert.  Exits 0 on completion.
"""

from __future__ import annotations

import argparse
import pickle
import sys
from pathlib import Path

import numpy as np
import scipy.optimize

REPO = Path(__file__).resolve().parents[3]
DEFAULT_PKL = (REPO / "runs" / "tec_chain_sme50_20261029"
               / "0000000427240420_p1_S14-86_2min" / "modshift_1_runstart.pkl")


class _MinRecorder:
    """Context manager recording (x0, x, fun) of every opt.minimize call."""

    def __init__(self) -> None:
        self.records: list[dict] = []
        self._orig = None

    def __enter__(self) -> "_MinRecorder":
        self._orig = scipy.optimize.minimize
        rec = self

        def recorded(func, x0, *a, **kw):
            out = self._orig(func, x0, *a, **kw)
            rec.records.append(dict(x0=np.asarray(x0, float).copy(),
                                    x=np.asarray(out.x, float).copy(),
                                    fun=float(out.fun)))
            return out

        scipy.optimize.minimize = recorded
        return self

    def __exit__(self, *exc) -> bool:
        scipy.optimize.minimize = self._orig
        return False


def _reset_prefit_state(ioblk) -> None:
    """Restore ioblk to the pre-fit state (physvals = origests, counters 0)."""
    ioblk.physvals = np.copy(ioblk.origests)
    ioblk.calcvals = np.copy(ioblk.origests)
    ioblk.bestphysvals = np.zeros_like(ioblk.physvals)
    ioblk.bestcalcvals = np.zeros_like(ioblk.calcvals)
    ioblk.chi2min = 0.0
    ioblk.likecount = 0
    ioblk.mcmc.pos = 0
    ioblk.mcmc.curpar = 0


def _report(tag: str, ioblk, rec: _MinRecorder) -> None:
    n = len(rec.records)
    bp = np.asarray(ioblk.bestphysvals, float)
    oe = np.asarray(ioblk.origests, float)
    print(f"--- {tag}")
    print(f"    bestphysvals = [{', '.join(f'{v:.7g}' for v in bp)}]")
    print(f"    origests     = [{', '.join(f'{v:.7g}' for v in oe)}]  "
          f"chi2min = {float(ioblk.chi2min):.7g}   minimizer calls = {n}")
    print(f"    basin == TCE seed : {bool(np.array_equal(bp, oe))}")
    for i, r in enumerate(rec.records[:6]):
        print(f"    start{i + 1}: x0 = [{', '.join(f'{v:.6g}' for v in r['x0'])}]")
        print(f"           -> x  = [{', '.join(f'{v:.6g}' for v in r['x'])}]"
              f"  fun(log10 chi2) = {r['fun']:.6g}")


def run_cell_A(pkl_path: str) -> list[np.ndarray]:
    """A: chain code + chain pkl arrays."""
    old_path = sys.path[:]
    for m in [m for m in list(sys.modules)
              if m.split(".")[0] in ("pgmcmc", "modshift_test")]:
        del sys.modules[m]
    sys.path.insert(0, str(REPO / "code"))
    try:
        import modshift_test as T                    # hooks (L91-251) + import-safe main guard
        import pgmcmc as C                           # setup + run_minimizer
        with open(pkl_path, "rb") as f:
            ioblk = pickle.load(f)
    finally:
        sys.path[:] = old_path

    # the pkl is the chain's saved run state: func_* hooks were cleared to
    # plain lists before pickling -- restore the chain's own functions
    ioblk.func_physvals = T.pgmcmc_physvals
    ioblk.func_calcvals = T.pgmcmc_calcvals
    ioblk.func_prior = T.pgmcmc_prior
    ioblk.func_likehood = T.pgmcmc_likehood
    ioblk.func_showmodel = []
    print(f"    [A] arrays: normlc={ioblk.normlc.size} normts={ioblk.normts.size} "
          f"fitdata={int(np.sum(ioblk.fitdata))} sampleit>1={int(np.sum(ioblk.sampleit > 1))} "
          f"cadlen={float(ioblk.parm.cadlen):.7g} normes={float(ioblk.normes):.7g}")
    _reset_prefit_state(ioblk)
    ioblk.parm.outPrefix = "diagA"
    np.random.seed(20261026)
    with _MinRecorder() as rec:
        ioblk = C.pgmcmc_setup(ioblk)
        ioblk = C.pgmcmc_run_minimizer(ioblk, 6)
    _report("A    chain code + chain (pkl) arrays", ioblk, rec)
    return [r["x0"].copy() for r in rec.records[:6]]


def _build_inhouse_ioblk(pkl_path: str):
    """In-house ioblk carrying the CHAIN pkl arrays (fields 1:1)."""
    import trpz_fit as I
    with open(pkl_path, "rb") as f:
        p = pickle.load(f)
    bl = I.pgmcmc_ioblk()
    bl.parm.samplen = int(p.parm.samplen)
    bl.parm.cadlen = float(p.parm.cadlen)
    bl.parm.fitregion = float(p.parm.fitregion)
    bl.parm.debugLevel = 0
    bl.normlc = np.asarray(p.normlc, float).copy()
    bl.normes = float(p.normes)
    bl.normts = np.asarray(p.normts, float).copy()
    bl.modellc = np.copy(bl.normlc)
    bl.yData = np.copy(bl.normlc)
    bl.errData = np.full_like(bl.normlc, bl.normes)
    bl.fitdata = np.asarray(p.fitdata, bool).copy()
    bl.sampleit = np.asarray(p.sampleit, int).copy()
    bl.physval_names = ['Per', 'To', 'Depth', 'BigT', 'littlet']
    bl.calcval_names = ['Per_c', 'To_c', 'Depth_c', 'BigT_c', 'lilBigRatio']
    bl.origests = np.asarray(p.origests, float).copy()
    bl.fixed = np.asarray(p.fixed, int).copy()
    bl.physval_mins = np.asarray(p.physval_mins, float).copy()
    bl.physval_maxs = np.asarray(p.physval_maxs, float).copy()
    bl.calcval_mins = np.copy(bl.physval_mins)
    bl.calcval_maxs = np.copy(bl.physval_maxs)
    bl.calcval_maxs[4] = 1.0
    bl.func_physvals = I.pgmcmc_physvals
    bl.func_calcvals = I.pgmcmc_calcvals
    bl.func_prior = I.pgmcmc_prior
    bl.func_likehood = I.pgmcmc_likehood
    bl.func_showmodel = []
    bl.parm.outPrefix = 'diagC'
    bl.likecount = 0
    return bl


def run_cell_Cprime(pkl_path: str, xs_A: list[np.ndarray]) -> None:
    """C': in-house code + chain pkl arrays; compare starts to A."""
    import trpz_fit as I
    bl = _build_inhouse_ioblk(pkl_path)
    np.random.seed(20261026)
    with _MinRecorder() as rec:
        bl = I.pgmcmc_setup(bl)
        bl = I.pgmcmc_run_minimizer(bl, 6)
    _report("C'  in-house code + chain (pkl) arrays", bl, rec)
    starts_c = [r["x0"].copy() for r in rec.records[:6]]
    ok = len(starts_c) == len(xs_A) and all(
        np.array_equal(a, b) for a, b in zip(xs_A, starts_c))
    print(f"    6 NM start points identical to A (chain): {ok}")
    if not ok:
        for i, (a, b) in enumerate(zip(xs_A, starts_c)):
            if not np.array_equal(a, b):
                print(f"      start{i + 1} differs:\n        A = {a}\n        C' = {b}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkl", default=str(DEFAULT_PKL),
                    help="TEC chain runstate pkl (modshift_1_runstart.pkl = alt page)")
    args = ap.parse_args(argv)

    sys.path.insert(0, str(REPO / "inhouse"))
    xs_A = run_cell_A(args.pkl)
    run_cell_Cprime(args.pkl, xs_A)

    print("\nHow to read this (diagnostic, no asserts):")
    print("  A = TCE-seed basin  -> faithful replay of the TEC published fit.")
    print("  C' == A and the in-house DRIVER run converges differently -> the")
    print("      engines fitted DIFFERENT FLUX (flux-parity class; seed and")
    print("      minimizer already shared and identical).")
    print("  C' != A but C' starts == A starts -> verbatim-minimizer discrepancy")
    print("      on identical arrays (an unfaithful mirror to locate in the")
    print("      in-house setup/draws/likehood).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
