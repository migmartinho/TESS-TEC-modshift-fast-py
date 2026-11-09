"""Parity check: trapezoid-fit speedup (2026-11-01) is bit-exact.

The fit stage was made faster without changing numerics:

* ``trpz_fit._perf_precompute`` evaluates the trapezoid/likelihood only on
  the points that can ever be in support for any Nelder-Mead iterate
  (all other points' model value is exactly 1.0 in BOTH the original and
  the reduced code, so every model value, every chi2, and therefore the
  whole NM trajectory and the selected basin are unchanged), and
* the per-evaluation ``np.where(fitdata)`` mask / normlc / errData slices
  are precomputed once (same values, same sum order).

This script proves the claim on real rows:

* ``run --mode new|ref <driver args...>`` runs the modshift_tess driver
  once for one row.  Mode ``ref`` monkey-patches the two fit functions
  with verbatim copies of the pre-2026-11-01 code; mode ``new`` leaves
  the new code in place.  In both modes a chi2-per-call recorder (on the
  active likelihood) dumps the objective sequence to ``--seq-out``.
* ``check --rows TIC:planet ... --cache DIR`` runs BOTH modes per row in
  subprocesses and asserts: identical objective call count, bit-identical
  chi2 sequence, and bit-identical stats.json between the two modes.

Run:
    .venv/bin/python tests/agent/probes/perf_fit_equiv_check.py check \
        --rows 427240420:1 441808642:1 219099369:1 198281011:1 171201989:1 \
        --cache /tmp/opencode/sme_batch/cache
Exits 0 with "ALL FIT EQUIV CHECKS PASSED" on success.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "inhouse"))


# ---------------------------------------------------------------------------
# reference (pre-2026-11-01) fit functions -- verbatim copies
# ---------------------------------------------------------------------------

def _ref_model(ioblk) -> tuple:
    """Verbatim pre-speedup pgmcmc_model (full-LC phaseData + np.where scans)."""
    import trpz_fit as M
    err = 0
    per = ioblk.physvals[0]
    to = ioblk.physvals[1]
    depth = ioblk.physvals[2]
    bigT = ioblk.physvals[3]
    littleT = ioblk.physvals[4]

    ts = ioblk.normts
    phi = M.phaseData(ts, per, to)
    lc = np.ones_like(ioblk.normts)
    cadlen = ioblk.parm.cadlen
    samplen = ioblk.parm.samplen
    idx = np.where(np.logical_and(ioblk.fitdata, ioblk.sampleit == 1))[0]
    if idx.size > 0:
        ztmp = phi[idx] * per
        lctmp = M.trapezoid(ztmp, depth, bigT, littleT)
        lc[idx] = lctmp
    idx = np.where(np.logical_and(ioblk.fitdata, ioblk.sampleit > 1))[0]
    if idx.size > 0:
        ztmp = phi[idx] * per
        deltaXSmall = cadlen / float(samplen)
        smallBlock = np.linspace(-cadlen / 2.0 + deltaXSmall / 2.0,
                                 cadlen / 2.0 - deltaXSmall / 2.0, samplen)
        oN = ztmp.size
        ztmp_highres = np.tile(ztmp, samplen)
        ztmp_highres = np.reshape(ztmp_highres, (samplen, oN))
        smallBlock_highres = np.tile(smallBlock, oN)
        smallBlock_highres = np.reshape(smallBlock_highres, (oN, samplen))
        smallBlock_highres = np.transpose(smallBlock_highres)
        ztmp_highres = ztmp_highres + smallBlock_highres
        ztmp_highres = ztmp_highres.ravel(order='F')
        lctmp_highres = M.trapezoid(ztmp_highres, depth, bigT, littleT)
        nN = ztmp_highres.size
        lctmp = lctmp_highres.reshape([oN, nN // oN]).mean(1)
        lc[idx] = lctmp

    ioblk.modellc = lc
    if np.sum(np.isfinite(lc)) != lc.size:
        err = 1
    return ioblk, err


def _ref_likehood(ioblk) -> tuple:
    """Verbatim pre-speedup pgmcmc_likehood (per-call np.where + slices)."""
    err = 0
    ioblk.likecount += 1
    ioblk, err = _ref_model(ioblk)
    if (err == 0):
        idx = np.where(ioblk.fitdata)[0]
        residuals = (ioblk.normlc[idx] - ioblk.modellc[idx]) / (ioblk.errData[idx])
        ioblk.mcmc.chi2 = np.sum(residuals ** 2)
        ioblk.mcmc.like = np.log10(ioblk.mcmc.chi2)
        if (ioblk.mcmc.chi2 < ioblk.chi2min):
            ioblk.chi2min = ioblk.mcmc.chi2
            ioblk.bestphysvals = ioblk.physvals
            ioblk.bestcalcvals = ioblk.calcvals
    return ioblk, err


def _install_recorder(likehood):
    """Wrap a likehood so each chi2 call is dumped to PERF_FIT_EQ_SEQ."""
    seq_path = os.environ.get("PERF_FIT_EQ_SEQ")
    buf: list[float] = []

    def wrapped(ioblk):
        ioblk, err = likehood(ioblk)
        if isinstance(ioblk.mcmc.chi2, (int, float, np.floating)):
            buf.append(float(ioblk.mcmc.chi2))
        return ioblk, err

    if seq_path:
        import atexit
        atexit.register(lambda p=seq_path, b=buf:
                        Path(p).write_text(json.dumps(b) + "\n"))
    return wrapped


# ---------------------------------------------------------------------------
# run: one row, one mode
# ---------------------------------------------------------------------------

def _driver_args(tic: str, planet: int, cache: str, out_dir: str) -> list[str]:
    tic16 = tic.zfill(16)
    base = os.path.join(cache, f"tess2019199201929-s0014-s0086-{tic16}-00971")
    dvt = os.path.join(cache, "tess_phot_" + tic16,
                       f"tess2019199201929-s0014-s0086-{tic16}-00971_dvt.fits")
    return ["--dvxml", base + "_dvr.xml",
            "--dvt", dvt,
            "--planet", str(planet),
            "--config", str(REPO / "inhouse" / "config.yaml"),
            "-o", os.path.join(out_dir,
                               f"modshift_{tic16}_p{planet:02d}_S14-86_2min_alt.pdf")]


def cmd_run(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["new", "ref"])
    ap.add_argument("--seq-out", default=None)
    a, driver_argv = ap.parse_known_args(argv)
    if a.seq_out:
        os.environ["PERF_FIT_EQ_SEQ"] = a.seq_out

    import trpz_fit as M
    if a.mode == "ref":
        M.pgmcmc_likehood = _install_recorder(_ref_likehood)
        M.pgmcmc_model = _ref_model
    else:
        M.pgmcmc_likehood = _install_recorder(M.pgmcmc_likehood)

    import modshift_tess as mt
    rc = mt.main(driver_argv)
    return int(rc) if rc is not None else 0


# ---------------------------------------------------------------------------
# check: both modes per row, assert bit-identity
# ---------------------------------------------------------------------------

def cmd_check(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True, nargs="+",
                    help="TIC:planet pairs, e.g. 427240420:1")
    ap.add_argument("--cache", required=True)
    args = ap.parse_args(argv)

    tmp = Path(tempfile.mkdtemp(prefix="perf_fit_equiv_"))
    fail = False
    for spec in args.rows:
        tic, planet = spec.split(":")
        tic16, planet = tic.zfill(16), int(planet)
        for mode in ("new", "ref"):
            out_dir = tmp / f"{tic16}_p{planet}_{mode}"
            seq = str(out_dir / "chi2seq.json")
            out_dir.mkdir(parents=True, exist_ok=True)
            cmd = [str(sys.executable), str(Path(__file__).resolve()), "run",
                   "--mode", mode, "--seq-out", seq]
            cmd += _driver_args(tic16, planet, args.cache, str(out_dir))
            r = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
            if r.returncode != 0:
                print(f"[{spec} {mode}] driver failed rc={r.returncode}")
                print(r.stdout[-2000:])
                print(r.stderr[-2000:])
                fail = True
                break
        if fail:
            continue
        base = f"modshift_{tic16}_p{planet:02d}_S14-86_2min"
        s_new = json.loads((tmp / f"{tic16}_p{planet}_new" / (base + "_alt.stats.json")).read_text())
        s_ref = json.loads((tmp / f"{tic16}_p{planet}_ref" / (base + "_alt.stats.json")).read_text())
        seq_new = json.loads((tmp / f"{tic16}_p{planet}_new" / "chi2seq.json").read_text())
        seq_ref = json.loads((tmp / f"{tic16}_p{planet}_ref" / "chi2seq.json").read_text())
        ok_seq = (len(seq_new) == len(seq_ref)
                  and np.array_equal(np.asarray(seq_new, float),
                                     np.asarray(seq_ref, float)))
        keys = [k for k in s_new if k not in ("pdf", "timestamp_utc")]
        ok_stats = all(s_new.get(k) == s_ref.get(k) for k in keys)
        print(f"== TIC {tic16} p{planet}: "
              f"obj-calls new/ref = {len(seq_new)}/{len(seq_ref)}  "
              f"seq-bit-identical={ok_seq}  stats-identical={ok_stats}")
        if not ok_stats:
            bad = [k for k in keys if s_new.get(k) != s_ref.get(k)]
            print("   differing stats keys:", bad)
        fail = fail or not (ok_seq and ok_stats)
    print("ALL FIT EQUIV CHECKS PASSED" if not fail else "FIT EQUIV CHECKS FAILED")
    return 0 if not fail else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check"])
    ap.add_argument("rest", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    rest = [x for x in a.rest if x != "--"]
    if a.cmd == "run":
        return cmd_run(rest)
    return cmd_check(rest)


if __name__ == "__main__":
    raise SystemExit(main())
