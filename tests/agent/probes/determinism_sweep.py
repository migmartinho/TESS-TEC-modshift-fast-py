#!/usr/bin/env python
"""Determinism stress sweep for the in-house modshift engine (2026-10-27).

Hardening check #2 before sharing with the SPOC/TESS-MIT SMEs: the engine
must be bit-deterministic in (a) repeated in-process runs and (b) under
BLAS/OpenMP thread-count variation (reduction-order non-determinism is the
classic silent source of "mostly identical" stats).

For the same 6 anchored-batch pages as the previous invariance checks, at
the run-2 (P, To) from /tmp/opencode/engine_check_15tce_v2.json:

  A. 3 in-process runs each -> all 11 stats bit-identical (IEEE ==);
  B. subprocess runs with OMP/OPENBLAS/VECLIB threads = 1 and = 4
     -> all 11 stats bit-identical to the in-process baseline.

NaN stats are explicitly flagged (float(==) is False for NaN), so a
degenerate page cannot hide as "equal".

Read-only apart from scratch PDFs under /tmp/opencode.

Usage:
    python determinism_sweep.py            # full sweep
    python determinism_sweep.py --run-page <tic> <med|alt>   # one page,
        prints JSON stats on stdout (used by the thread-variant subprocess)
"""

import argparse
import json
import os
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
SCRATCH = agent_env.scratch()
sys.path.insert(0, os.path.join(REPO, "tests", "agent"))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import engine_check_all_15tce as ec  # noqa: E402
import modshift_page as mp  # noqa: E402

# Run-2 (P, To) reference produced by the parity harness (EC_OUT of the
# anchored batch); override with EC_REF on a node that has it elsewhere.
REF = os.environ.get(
    "EC_REF", os.path.join(SCRATCH, "engine_check_15tce_v2.json"))
STATS = ("sigpri", "sigsec", "sigter", "sigpos", "sigoe", "dmm",
         "shape", "siglr", "sigfa1", "sigfa2", "fred")
PAGES = (("0000000012938488", "med", 1), ("0000000012938488", "alt", 2),
         ("0000000347538174", "med", 1), ("0000000347538174", "alt", 2),
         ("0000000038680052", "med", 1), ("0000000038680052", "alt", 2))


def lab_of(tic: str) -> str:
    d = next(x for x in os.listdir(ec.CHAIN) if x.startswith(tic))
    return d.split("_p1_S")[1].split("_2min")[0]


def run_page(tic: str, page: str, idx: int,
             out_pdf: str) -> dict:
    """One make_modshift_page run; (P, To) from the run-2 reference."""
    ref = {r["tic"]: r for r in json.load(open(REF))}
    a = np.loadtxt(ec.trpz_file(tic, lab_of(tic), idx))
    p, to = ref[tic]["pages"][page]["P_fit"], ref[tic]["pages"][page]["To_fit"]
    full = mp.make_modshift_page(a[:, 0], 1.0 + a[:, 1],
                                 model=1.0 + a[:, 2], period=p, epoch=to,
                                 out_pdf=out_pdf)
    return {k: float(full[k]) for k in STATS}


def bit_equal(a: dict, b: dict) -> tuple[bool, list]:
    """IEEE equality on every stat (NaN != NaN -> flagged, not hidden)."""
    diffs = [k for k in STATS if not (a[k] == b[k])]
    return (not diffs, diffs)


def run_thread_variant(tic: str, page: str, nthreads: int
                       ) -> dict:
    """Subprocess page run with a fixed BLAS/OpenMP thread budget."""
    env = dict(os.environ, OMP_NUM_THREADS=str(nthreads),
               OPENBLAS_NUM_THREADS=str(nthreads),
               VECLIB_MAXIMUM_THREADS=str(nthreads),
               MKL_NUM_THREADS=str(nthreads))
    out = subprocess.run(
        [sys.executable, os.path.abspath(__file__),
         "--run-page", tic, page,
         "--pdf", os.path.join(SCRATCH, "det_thr%d.pdf" % nthreads)],
        env=env, capture_output=True, text=True, timeout=600)
    if out.returncode != 0:
        raise RuntimeError("thread-variant run failed:\n" + out.stderr[-400:])
    return json.loads(out.stdout.strip().splitlines()[-1])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-page", nargs=2, metavar=("TIC", "med|alt"),
                    help="subprocess mode: run one page, print JSON stats")
    ap.add_argument("--pdf", default=os.path.join(SCRATCH, "det_page.pdf"))
    args = ap.parse_args()
    if args.run_page:
        tic, page = args.run_page
        idx = 1 if page == "med" else 2
        print(json.dumps(run_page(tic, page, idx, args.pdf)))
        return 0

    bad = 0
    base: dict = {}
    for tic, page, idx in PAGES:
        # A: 3 in-process runs
        runs = [run_page(tic, page, idx, os.path.join(
                     SCRATCH, "det_%s_%s_%d.pdf" % (tic, page, i + 1)))
                for i in range(3)]
        ok_ab, diff_ab = bit_equal(runs[0], runs[1])
        ok_bc, diff_bc = bit_equal(runs[1], runs[2])
        if not (ok_ab and ok_bc):
            bad += 1
            print("INPROC-DIFF %s %s: run01=%s run12=%s"
                  % (tic, page, diff_ab, diff_bc))
            continue
        # B: thread-budget variants vs baseline
        for nt in (1, 4):
            var = run_thread_variant(tic, page, nt)
            ok_v, diff_v = bit_equal(runs[0], var)
            if not ok_v:
                bad += 1
                print("THREAD-DIFF %s %s threads=%d: %s"
                      % (tic, page, nt, diff_v))
        print("equal  %s %s  (3 in-proc runs + threads 1,4 all bit-identical)"
              % (tic, page))
        base[tic] = runs[0]
    if bad:
        print("FAIL: %d mismatches" % bad)
        return 1
    print("ALL OK: engine is bit-deterministic (runs + thread budgets)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
