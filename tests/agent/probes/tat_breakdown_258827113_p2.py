#!/usr/bin/env python
"""Per-component TAT (left/right half) breakdown for TIC 258827113 p2.

Background (2026-10-27): the in-house p2 page (EB secondary candidate,
the file the user is reviewing: new_0000000258827113_p2*.pdf) shows
siglr = 2.095 (alt) / 0.879 (med) while the TEC oracle rows for the
same p2 job carry lr = 1.093 / 1.110 -- and the two runs differ by
>10x on BOTH pri and sec (in-house pri ~76-80 sigma with tdepth ~1156
ppm; TEC pri ~1563-1640 sigma; in-house sec ~1300-1500 sigma vs TEC
sec ~57-88 sigma).  The signature says the two runs fold the same data
with a half-period phase-offset (classical EB primary/secondary
ambiguity): each engine's "primary" is the other engine's "secondary"
eclipse.  This script settles it with a component-by-component TAT
half comparison:

  * C++ side: a debug working copy of the unmodified source
    (``/tmp/opencode/tatdbg/modshift_tatdbg.cpp`` -- byte-identical
    except four clearly marked DEBUG print/capture blocks in TAT()
    and one mirrored global in DO_SHIFT(); build with the chain's
    exact flags: g++ -std=c++11 -Wno-unused-result -O3 -include cmath,
    tec_chain_wrapper.py L362-367) is executed as-asrun on the
    recorded trpzdfit file at the harness-extracted (P_fit, To_fit).
    It prints ndat / nintrans / tdepth / depsig for the LEFT and
    RIGHT TAT halves (C++ relative-flux units).
  * In-house side: ``modshift_page._do_shift`` on the same file and
    (P_fit, To_fit), with the same left/right split as ``_tat``.
  * Verification: the instrumented run's own asrun row must sit on the
    recorded oracle row's plateau (pri within 1.0, ideally <<0.25);
    a LOCK1/LOCK2 To scan (ec.lock_to) is used on mismatch.

The in-house PRODUCTION page values (from the stats JSONs of the
rendered p2 page) are printed for reference so both (P, To) frames
can be compared at a glance.

Read-only elsewhere: TEC oracle files are only read; the unmodified
binary is only executed if a LOCK scan is needed; no TEC production
code is modified.

Runtime note: each C++ asrun on the 80k-point p2 file takes a while
(O(ndat^2) shift scan); both pages run in parallel.

Usage:
    python tests/agent/probes/tat_breakdown_258827113_p2.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

import numpy as np

REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
TIC = "0000000258827113"
PAGENO = 2  # the "p2" candidate row in the strata sample
os.environ["EC_CHAIN"] = "/tmp/opencode/chain_s14_86_strata"
os.environ["EC_ARTS"] = os.path.join(
    REPO, "runs", "archive", "tec_chain_s14_86_strata_2026-10-27")
sys.path.insert(0, os.path.join(REPO, "tests", "agent"))
sys.path.insert(0, os.path.join(REPO, "inhouse"))

import engine_check_all_15tce as ec  # noqa: E402  (env above takes effect)
import modshift_page as mp  # noqa: E402

JOBNAME = f"{TIC}_p{PAGENO}_S14-86_2min"
CHAIN_JD = os.path.join(ec.CHAIN, JOBNAME)
ART_JD = os.path.join(ec.ARTS, JOBNAME)
DBG = "/tmp/opencode/tatdbg/modshift_tatdbg"

# Recorded oracle rows (artifacts/spoc_modshift[ _med ]_*.txt):
ORACLE = {
    "med": {"pri": 1562.8945321602, "sec": 88.3695109334,
            "lr": 1.1097858907, "fred": 9.1520802429},
    "alt": {"pri": 1640.4016392974, "sec": 56.8788774741,
            "lr": 1.0928270882, "fred": 3.6199056359},
}


def trpz(idx: int) -> str:
    d = os.path.join(ART_JD, "artifacts", "spocvet", "sector14-86",
                     "S-1", "258827")
    return os.path.join(d, f"tess_trpzdfit_{TIC}_01_{idx}.txt")


def ih_halves(a: np.ndarray, p: float, to: float) -> dict:
    """In-house TAT halves on the file (same split as modshift_page._tat)."""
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
    return {"L": L, "R": R, "nL": int(left.sum()), "nR": int(right.sum())}


def parse_tatcomp(err: str) -> dict:
    m = re.search(r"TATCOMP (.*)", err)
    assert m, f"no TATCOMP line in stderr:\n{err[-800:]}"
    kv = dict(kv.split("=") for kv in m.group(1).split())
    return {k: float(v) for k, v in kv.items()}


def cpp_run(tfile: str, p: float, to: float, page: str,
            label: str) -> tuple[dict, dict | None]:
    """Run the instrumented copy; return (TATCOMP dict, asrun row)."""
    cwd = f"/tmp/opencode/tatdbg/par/par_{label}"
    os.makedirs(cwd, exist_ok=True)
    cmd = [DBG, tfile, "asrun", f"{TIC}_01", "%.15f" % p, "%.15f" % to, "0"]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=7200, cwd=cwd)
    tc = parse_tatcomp(r.stderr)
    row = None
    for ln in reversed(r.stdout.splitlines()):
        if ln.startswith("asrun"):
            tok = ln.split()
            row = {k: float(v) for k, v in
                   zip(ec.ROW_ORDER, tok[1:1 + len(ec.ROW_ORDER)])}
            break
    # verification against the recorded oracle plateau
    if row is not None and \
            abs(row["pri"] - ORACLE[page]["pri"]) > ec.LOCK_TOL:
        print(f"   [verify] pri {row['pri']:.4f} off oracle "
              f"{ORACLE[page]['pri']:.4f} -> LOCK To scan ...")
        to2, _, log = ec.lock_to(CHAIN_JD, tfile, p, to,
                                 ORACLE[page]["pri"], TIC)
        for ln in log[-4:]:
            print("   " + ln)
        if abs(to2 - to) > 1e-9:
            to = to2
            r = subprocess.run(
                [DBG, tfile, "asrun", f"{TIC}_01",
                 "%.15f" % p, "%.15f" % to, "0"],
                capture_output=True, text=True, timeout=7200, cwd=cwd)
            tc = parse_tatcomp(r.stderr)
            for ln in reversed(r.stdout.splitlines()):
                if ln.startswith("asrun"):
                    tok = ln.split()
                    row = {k: float(v) for k, v in
                           zip(ec.ROW_ORDER, tok[1:1 + len(ec.ROW_ORDER)])}
                    break
    return tc, row


def page(idx: int, p: float, to: float) -> dict:
    page = "med" if idx == 1 else "alt"
    tfile = trpz(idx)
    a = np.loadtxt(tfile)
    print(f"===== {TIC} p{PAGENO} {page.upper()}  P={p:.15f} "
          f"To={to:.15f}  n={len(a)}")
    tc, row = cpp_run(tfile, p, to, page, f"c_{idx}")
    ih = ih_halves(a, p, to)
    L, R = ih["L"], ih["R"]
    ih_siglr = (abs(L["tdepth_ppm"] - R["tdepth_ppm"])
                / (L["depsig_ppm"] ** 2 + R["depsig_ppm"] ** 2) ** 0.5)
    res: dict = {"tc": tc, "ih": ih, "row": row, "p": p, "to": to}
    if row is not None:
        d_pri = abs(row["pri"] - ORACLE[page]["pri"])
        print(f"   [verify] C++ pri={row['pri']:.4f} "
              f"(oracle {ORACLE[page]['pri']:.4f}, |d|={d_pri:.4f} "
              f"{'OK' if d_pri <= 1.0 else 'MISMATCH'}) "
              f"sec={row['sec']:.2f} lr={row['lr']:.4f}")
    print(f"   [C++ ] left : ndat={int(tc['ndatL'])} "
          f"nintrans={tc['nintransL']:.0f}  "
          f"tdepth={tc['leftdepth']:.6e}  err={tc['leftdeptherr']:.4e}")
    print(f"   [C++ ] right: ndat={int(tc['ndatR'])} "
          f"nintrans={tc['nintransR']:.0f}  "
          f"tdepth={tc['rightdepth']:.6e}  err={tc['rightdeptherr']:.4e}")
    print(f"   [C++ ] siglr = {tc['siglr']:.6f}")
    print(f"   [IH  ] left : n={ih['nL']}  nintrans={L['nintrans']:<6g} "
          f"tdepth={L['tdepth_ppm']:.4f} ppm  "
          f"depsig={L['depsig_ppm']:.4f} ppm "
          f"(chi2med={L['chi2med']:.1f} chi2inlow={L['chi2inlow']:.1f})")
    print(f"   [IH  ] right: n={ih['nR']}  nintrans={R['nintrans']:<6g} "
          f"tdepth={R['tdepth_ppm']:.4f} ppm  "
          f"depsig={R['depsig_ppm']:.4f} ppm "
          f"(chi2med={R['chi2med']:.1f} chi2inlow={R['chi2inlow']:.1f})")
    print(f"   [IH  ] siglr = {ih_siglr:.6f}")
    # unit check: C++ relative flux vs in-house ppm (1 ppm = 1e-6 rel)
    for name, ctd, itd, cer, ier in (
            ("left", tc["leftdepth"], L["tdepth_ppm"],
             tc["leftdeptherr"], L["depsig_ppm"]),
            ("right", tc["rightdepth"], R["tdepth_ppm"],
             tc["rightdeptherr"], R["depsig_ppm"])):
        rtd = itd / 1e6
        rer = ier / 1e6
        dd = (rtd - ctd) / abs(ctd) * 100 if ctd else float("nan")
        de = (rer - cer) / abs(cer) * 100 if cer else float("nan")
        print(f"   [cmp ] {name:5s} tdepth C++={ctd:.6e} "
              f"IH={rtd:.6e} ({dd:+.1f}%)  "
              f"err C++={cer:.4e} IH={rer:.4e} ({de:+.1f}%)")
    return res


def prod_reference() -> None:
    print("===== in-house PRODUCTION page (the pdf the user has open)")
    paths = ("alt", "/tmp/opencode/new_0000000258827113_p2.stats.json")
    pmed = ("med", "/tmp/opencode/new_0000000258827113_p2_med.stats.json")
    for page, f in (paths, pmed):
        s = json.load(open(f))["stats"]
        o = ORACLE[page]
        print(f"   [IHprod {page:3s}] siglr={s['siglr']:.4f} "
              f"(TEC {o['lr']:.4f})")
        lv = s["leftdepth_ppm"]
        ler = s["leftdepth_err_ppm"]
        rv = s["rightdepth_ppm"]
        rerr = s["rightdepth_err_ppm"]
        td = s["tdepth_ppm"]
        dsig = s["depsig_ppm"]
        print(f"      left={lv:.1f}+/-{ler:.1f}  right={rv:.1f}+/-{rerr:.1f}")
        print(f"      tdepth={td:.1f} depsig={dsig:.2f}"
              f"  pri={s['sigpri']:.1f} sec={s['sigsec']:.0f}")
        print(f"      TEC pri={o['pri']:.1f} sec={o['sec']:.1f}")


def main() -> None:
    # (P_fit, To_fit) from each trpzdfit file's trapezoid (harness method)
    fits = {}
    for idx in (1, 2):
        tfile = trpz(idx)
        a = np.loadtxt(tfile)
        p_seed, _to_seed = ec.seed_params(CHAIN_JD)
        p, to = ec.estimate_fit(a, p_seed)
        fits[idx] = (p, to)
        tag = "med" if idx == 1 else "alt"
        print(f"extracted idx={idx} ({tag}): "
              f"P={p:.15f} To={to:.15f} (seed P={p_seed:.9f})")
    # C++ runs in parallel (2 pages), in-house computed while they run
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(max_workers=2) as ex:
        futs = {idx: ex.submit(page, idx, fits[idx][0], fits[idx][1])
                for idx in (1, 2)}
        for idx in (1, 2):
            futs[idx].result()
    prod_reference()


if __name__ == "__main__":
    main()
