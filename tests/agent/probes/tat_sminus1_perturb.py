#!/usr/bin/env python
"""Perturbation test for the TAT right-half (s=-1) chi2 path.

On a representative page (251878904 med by default; the standalone
in-house pipeline reproduces the production TAT there exactly:
baseline ih TAT 3.0027 vs C++ 3.0141, both reproduced to 1e-4 below),
perturb the FLUX of the right-half in-transit points only (phase in
(0, +hw]) by a chosen amplitude, leave everything else untouched, and
compare the C++ (as-run, executed from the chain jobdir) vs in-house
TAT responses:

  * If the two engines use the same chi2 surface for the right half,
    their TAT values must co-move by the same amount under the
    perturbation (the dominant channel is MODSCALE -> tdepth, which
    both share).
  * A divergence would expose a surface mismatch between the engines
    in the s=-1 branch.

Result on the anchored batch (2026-10-26): co-motion within 0.08
(amp +2780 ppm: cpp 3.0141 -> 2.4996, ih 3.0027 -> 2.4901;
amp +8339 ppm: cpp -> 13.4019, ih -> 13.4817), i.e. consistent with
the engines sharing the surface at the batch parity precision.

Runs the as-is C++ binary (executed, not modified). Writes the
perturbed input files under the TEC_SCRATCH dir only (default
/tmp/opencode).

Usage:
    python tests/agent/probes/tat_sminus1_perturb.py [tic16] [1|2]
    (tic16 default 0000000251878904; 1 = med page, 2 = alt page)
"""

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

TIC_DEFAULT = "0000000251878904"
PDIR = os.path.join(SCRATCH, "tat_perturb")


def cpp_row(jobdir: str, tfile: str, p: float, to: float,
            tic: str) -> dict | None:
    """Run the as-is jobdir C++ binary on a file; return the stat row."""
    cmd = [os.path.join(jobdir, "modshift"), tfile, "asrun",
           "%s_01" % tic, "%.15f" % p, "%.15f" % to, "0"]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=3600, cwd=ec.WORKDIR)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("asrun")]
    if not lines:
        return None
    tok = lines[-1].split()
    return dict(zip(ec.ROW_ORDER, tok[1:1 + len(ec.ROW_ORDER)]))


def ih_tat(t: np.ndarray, f: np.ndarray, m: np.ndarray,
           p: float, to: float) -> float:
    """In-house TAT on the same page (halves _do_shift, like _tat)."""
    geom = mp._center_and_geometry(t, 1.0 + f, 1.0 + m, p, to)
    pu0 = mp._phase_c_unit(t, p, geom["epoch"])
    left = (pu0 <= 0.0) | (pu0 > 0.5)
    right = (pu0 > 0.0) & (pu0 <= 0.5)
    L = mp._do_shift(t[left], geom["flux_rel"][left],
                     geom["model_rel"][left], geom)
    R = mp._do_shift(t[right], geom["flux_rel"][right],
                     geom["model_rel"][right], geom)
    tat = abs(L["tdepth_ppm"] - R["tdepth_ppm"]) / \
        (np.sqrt(L["depsig_ppm"] ** 2 + R["depsig_ppm"] ** 2))
    return float(tat)


def main() -> None:
    tic = sys.argv[1] if len(sys.argv) > 1 else TIC_DEFAULT
    idx = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    os.makedirs(PDIR, exist_ok=True)
    lab = re_match_lab(tic)
    jobdir = ec.jobdir_of(tic, lab)
    tfile0 = ec.trpz_file(tic, lab, idx)

    a = np.loadtxt(tfile0)
    t, f = a[:, 0], np.asarray(a[:, 1], float)
    m = np.asarray(a[:, 2], float)
    p0, _ = ec.seed_params(jobdir)
    p, to = ec.estimate_fit(a, p0)

    geom = mp._center_and_geometry(t, 1.0 + f, 1.0 + m, p, to)
    hw = 0.5 * geom["duration"]
    pu = mp._phase_c_unit(t, p, geom["epoch"])
    right_it = (pu > 0.0) & (pu <= hw)
    base = (1.0 + f)[right_it]
    resid = base - (1.0 + m)[right_it]
    sig = float(resid.std())
    page = "med" if idx == 1 else "alt"
    print("%s %s: P=%.9f To=%.9f hw=%.6f d n_right_iters=%d "
          "resid_std=%.3e" % (tic, page, p, to, hw, int(right_it.sum()), sig))

    r0 = cpp_row(jobdir, tfile0, p, to, tic)
    tat0 = ih_tat(t, f, m, p, to)
    print("BASELINE  cpp lr=%.6f   ih  lr=%.6f" % (float(r0["lr"]), tat0))

    for k, frac in enumerate((0.5, 1.5)):
        amp = frac * sig
        a2 = a.copy()
        a2[right_it, 1] = a[right_it, 1] + amp
        tfile2 = os.path.join(PDIR, "perturb_%s_%d_%d.txt"
                              % (tic, idx, k))
        np.savetxt(tfile2, a2, fmt="%.15e")
        f2 = a2[:, 1]
        r1 = cpp_row(jobdir, tfile2, p, to, tic)
        tat1 = ih_tat(t, f2, m, p, to)
        print("AMP %.2e (+%.0f ppm): cpp lr=%.6f (d=%+.4f)   "
              "ih lr=%.6f (d=%+.4f)"
              % (amp, 1e6 * amp, float(r1["lr"]),
                 float(r1["lr"]) - float(r0["lr"]), tat1, tat1 - tat0))


def re_match_lab(tic: str) -> str:
    """Sector label from the chain directory name (e.g. '1-69')."""
    m = [d for d in os.listdir(ec.CHAIN) if d.startswith(tic)]
    assert len(m) == 1, m
    s = m[0].rsplit("_2min", 1)[0]
    return s.split("_p1_S")[1]


if __name__ == "__main__":
    main()
