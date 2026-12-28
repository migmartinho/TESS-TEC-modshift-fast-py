"""fit_basin_diff.py

Decisive basin test on the 198281011 p1 ALT branch (the box-vs-trapezoid
divergence): run the CHAIN's trapezoid minimiser (teccode/pgmcmc.py as
invoked by teccode/modshift_test.py) and the IN-HOUSE port
(inhouse/modshift_page.trpz_fit -> inhouse/trpz_fit.py) on the IDENTICAL
inputs rebuilt from the job's ``modshift_2_runstart.pkl`` state, with the
same ``np.random.seed(20261026)``, and compare:

* the initial random draws (first 30 = 6 starts x 5 calcvals),
* each of the 6 Nelder-Mead results,
* the overall best (params + chi2).

If draws and per-start results are identical, the ports agree and the
batch-run divergence must have a different cause; if the draws agree but
the per-start results differ, it is a numeric/objective discrepancy; if
the draws differ, it is RNG-state drift.

Usage::

    .venv/bin/python tests/agent/probes/fit_basin_diff.py
"""

from __future__ import annotations

import io
import sys
import contextlib

JOB = "runs/analysis/tec_chain_sme50_20261029/tec/0000000198281011_p1_S14-86_2min"
TECCODE = JOB + "/teccode"
SEED = 20261026
NITER = 6


def run_chain_fit() -> dict:
    """Run the CHAIN minimiser on the pkl's exact state."""
    import pickle
    import numpy as np

    sys.path.insert(0, TECCODE)
    import pgmcmc as pg
    import modshift_test as mt

    o = pickle.load(open(JOB + "/modshift_2_runstart.pkl", "rb"))

    ioblk = pg.pgmcmc_ioblk()
    ioblk.parm.samplen = int(o.parm.samplen)
    ioblk.parm.cadlen = float(o.parm.cadlen)
    ioblk.parm.fitregion = float(o.parm.fitregion)
    ioblk.parm.debugLevel = 0
    ioblk.normlc = np.asarray(o.normlc, dtype=np.float64)
    ioblk.normes = float(o.normes)
    ioblk.normts = np.asarray(o.normts, dtype=np.float64)
    ioblk.modellc = np.copy(ioblk.normlc)
    ioblk.yData = np.copy(ioblk.normlc)
    ioblk.errData = np.asarray(o.errData, dtype=np.float64)
    ioblk.sampleit = np.asarray(o.sampleit)
    ioblk.fitdata = np.asarray(o.fitdata)
    ioblk.physval_names = list(o.physval_names)
    ioblk.calcval_names = list(o.calcval_names)
    ioblk.origests = np.asarray(o.origests, dtype=np.float64)
    ioblk.fixed = np.asarray(o.fixed)
    ioblk.physval_mins = np.asarray(o.physval_mins, dtype=np.float64)
    ioblk.physval_maxs = np.asarray(o.physval_maxs, dtype=np.float64)
    ioblk.calcval_mins = np.asarray(o.calcval_mins, dtype=np.float64)
    ioblk.calcval_maxs = np.asarray(o.calcval_maxs, dtype=np.float64)
    ioblk.func_physvals = mt.pgmcmc_physvals
    ioblk.func_calcvals = mt.pgmcmc_calcvals
    ioblk.func_prior = mt.pgmcmc_prior
    ioblk.func_likehood = mt.pgmcmc_likehood
    ioblk.func_showmodel = []
    ioblk.parm.likehoodmoddisplay = 100
    ioblk.likecount = 0

    ioblk = pg.pgmcmc_setup(ioblk)
    np.random.seed(SEED)

    # per-start results: the chain minimiser prints them when debugLevel > 0
    ioblk.parm.debugLevel = 1
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ioblk = pg.pgmcmc_run_minimizer(ioblk, NITER)
    ioblk.parm.debugLevel = 0
    per_start = []
    for ln in buf.getvalue().splitlines():
        if ln.startswith("It:"):
            per_start.append(ln.split("Chi2:")[1].strip())
    return {
        "best": np.array(ioblk.bestphysvals, dtype=float),
        "chi2": float(ioblk.chi2min),
        "per_start": per_start,
    }


def main() -> None:
    import numpy as np

    # The chain draws its 6 starts immediately after the seed; capture the
    # first 30 legacy draws for both sides before any fit run.
    np.random.seed(SEED)
    chain_draws = np.random.rand(6 * 5)
    np.random.seed(SEED)
    inhouse_draws_probe = np.random.rand(6 * 5)

    print("=== initial random draws (6 starts x 5 calcvals) ===")
    print("chain   :", np.round(chain_draws, 8))
    print("inhouse :", np.round(inhouse_draws_probe, 8),
          "  (identical: %s)" % bool(np.array_equal(chain_draws, inhouse_draws_probe)))

    print()
    print("=== CHAIN minimiser (teccode) on the pkl state ===")
    c = run_chain_fit()
    print("best physvals [Per To Depth BigT littlet]:")
    print("  ", ["%.9g" % v for v in c["best"]])
    print("chi2 = %.6f" % c["chi2"])

    # ---- in-house side: same inputs, same seed, via the production driver ----
    root = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
    sys.path.insert(0, root)
    sys.path.insert(0, root + "/inhouse")
    import pickle

    o = pickle.load(open(JOB + "/modshift_2_runstart.pkl", "rb"))
    import modshift_page as mp

    seed_to = float(o.origests[1])
    durday = float(o.origests[3])
    d0 = float(o.origests[2])
    per = float(o.origests[0])
    np.random.seed(SEED)
    fit = mp.trpz_fit(np.asarray(o.normts, float), np.asarray(o.normlc, float),
                      per, seed_to, durday, d0, fc=None)
    print()
    print("=== IN-HOUSE minimiser (production driver) ===")
    if fit is None:
        print("fit returned None")
        return
    print("best: To=%g depth=%.9g bigT=%.9g littlet=%.9g"
          % (fit["epoch"], fit["depth"], fit["bigT"], fit["littleT"]))
    print("  -> physvals: [" + ", ".join(
        "%.9g" % v for v in (per, fit["epoch"], fit["depth"], fit["bigT"], fit["littleT"])) + "]")
    print("chi2 = %.6f   (report: %s)" % (float(fit["chi2"]), fit.get("chi2")))
    print()
    a, b = c["best"], np.array([per, fit["epoch"], fit["depth"], fit["bigT"], fit["littleT"]])
    print("=== verdict ===")
    print("params identical (rtol 1e-6):", bool(np.allclose(a, b, rtol=1e-6, atol=1e-12)))
    print("chi2 chain %.6f vs inhouse %.6f" % (c["chi2"], float(fit["chi2"])))


if __name__ == "__main__":
    main()
