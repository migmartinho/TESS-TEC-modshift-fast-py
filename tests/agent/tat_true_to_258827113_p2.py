#!/usr/bin/env python
"""Clean same-(P,To) TAT port check for 258827113 p2, at the chain's
TRUE ephemeris.

estimate_fit already recovered To=2393.053297 == the recorded trapezoid
center (the chain's actual fit epoch), P=2.48134.  This runs BOTH the
instrumented C++ (TATCOMP) and the in-house engine at that exact (P, To)
for med+alt and compares the TAT left/right per-half components directly
-- no LOCK scan (we are already on the chain's ephemeris, not chasing pri).

Goal: at the identical (P, To) and identical input file, do the two
engines' TAT left/right tdepth & depsig agree, and does their combined
siglr agree with the recorded oracle lr?
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

import numpy as np

REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
TIC = "0000000258827113"
os.environ["EC_CHAIN"] = "/tmp/opencode/chain_s14_86_strata"
os.environ["EC_ARTS"] = os.path.join(
    REPO, "runs", "archive", "tec_chain_s14_86_strata_2026-10-27")
sys.path.insert(0, os.path.join(REPO, "tests", "agent"))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import engine_check_all_15tce as ec  # noqa: E402
import modshift_page as mp  # noqa: E402

JOBNAME = f"{TIC}_p2_S14-86_2min"
CHAIN_JD = os.path.join(ec.CHAIN, JOBNAME)
ART_JD = os.path.join(ec.ARTS, JOBNAME)
DBG = "/tmp/opencode/tatdbg/modshift_tatdbg"
ORACLE = {"med": 1.1097858907, "alt": 1.0928270882}
# The chain's true fitted ephemeris (estimate_fit output = trapezoid centers)
FIT = {"med": (2.481339951298701, 2393.053296999999930),
       "alt": (2.481339821100921, 2393.053296999999930)}


def trpz(idx: int) -> str:
    d = os.path.join(ART_JD, "artifacts", "spocvet",
                     "sector14-86", "S-1", "258827")
    return os.path.join(d, f"tess_trpzdfit_{TIC}_01_{idx}.txt")


def cpp_tc(tfile: str, tag: str, p: float, to: float) -> dict:
    cwd = f"/tmp/opencode/tatdbg/par/true_{tag}"
    os.makedirs(cwd, exist_ok=True)
    r = subprocess.run([DBG, tfile, "asrun", f"{TIC}_01",
                        "%.15f" % p, "%.15f" % to, "0"],
                       capture_output=True, text=True, timeout=7200, cwd=cwd)
    m = re.search(r"TATCOMP (.*)", r.stderr)
    assert m, f"no TATCOMP:\n{r.stderr[-600:]}"
    return {k: float(v) for k, v in
            (kv.split("=") for kv in m.group(1).split())}


def ih_halves(a: np.ndarray, p: float, to: float) -> dict:
    t, f = a[:, 0], np.asarray(a[:, 1], float)
    m = np.asarray(a[:, 2], float)
    geom = mp._center_and_geometry(t, 1.0 + f, 1.0 + m, p, to)
    pu0 = mp._phase_c_unit(t, p, geom["epoch"])
    left = (pu0 <= 0.0) | (pu0 > 0.5)
    right = (pu0 > 0.0) & (pu0 <= 0.5)
    L = mp._do_shift(t[left], geom["flux_rel"][left],
                     geom["model_rel"][left], geom)
    R = mp._do_shift(t[right], geom["flux_rel"][right],
                     geom["model_rel"][right], geom)
    return {"L": L, "R": R}


import concurrent.futures as cf  # noqa: E402


def run_page(idx: int) -> None:
    tag = "med" if idx == 1 else "alt"
    p, to = FIT[tag]
    a = np.loadtxt(trpz(idx))
    tc = cpp_tc(trpz(idx), tag, p, to)
    ih = ih_halves(a, p, to)
    L, R = ih["L"], ih["R"]
    ih_siglr = (abs(L["tdepth_ppm"] - R["tdepth_ppm"])
                / (L["depsig_ppm"] ** 2 + R["depsig_ppm"] ** 2) ** 0.5)
    ld = tc["leftdepth"] * 1e6
    le = tc["leftdeptherr"] * 1e6
    rn = tc["nintransL"]
    rd = tc["rightdepth"] * 1e6
    re = tc["rightdeptherr"] * 1e6
    rnn = tc["nintransR"]
    print(f"===== {TIC} p2 {tag.upper()}  TRUE chain (P={p:.15f}, "
          f"To={to:.15f})  oracle_lr={ORACLE[tag]:.4f}  (n={len(a)})")
    print(f"  C++   left  tdepth={ld:9.2f} ppm  err={le:7.2f} ppm "
          f"nin={rn:5.0f}")
    print(f"  C++   right tdepth={rd:9.2f} ppm  err={re:7.2f} ppm "
          f"nin={rnn:5.0f}")
    print(f"  C++   siglr = {tc['siglr']:.4f}")
    print(f"  IH    left  tdepth={L['tdepth_ppm']:9.2f} ppm "
          f"err={L['depsig_ppm']:7.2f} ppm  nin={L['nintrans']:5d}")
    print(f"  IH    right tdepth={R['tdepth_ppm']:9.2f} ppm "
          f"err={R['depsig_ppm']:7.2f} ppm  nin={R['nintrans']:5d}")
    print(f"  IH    siglr = {ih_siglr:.4f}")
    dl = (L["tdepth_ppm"] - tc["leftdepth"] * 1e6)
    dr = (R["tdepth_ppm"] - tc["rightdepth"] * 1e6)
    print(f"  d(left)  = {dl:+.2f} ppm   d(right) = {dr:+.2f} ppm   "
          f"d(siglr) = {ih_siglr - tc['siglr']:+.4f}")


with cf.ThreadPoolExecutor(max_workers=2) as ex:
    f1 = ex.submit(run_page, 1)
    f2 = ex.submit(run_page, 2)
    f1.result()
    f2.result()
