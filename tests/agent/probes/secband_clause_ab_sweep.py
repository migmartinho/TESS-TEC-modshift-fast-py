"""A/B replay: the C++ vacuous ``+period`` secondary-band clause (sweep).

Companion to ``secband_clause_probe_219777401.py`` (single-row proof).
Here the same C++-faithful DO_SHIFT replay is run for the rows/pages that
``secband_plus_copy_sweep.py`` flagged with the ``+P``-copy signature:

  * 0000000219777401 p1 med   (sanity: already proven)
  * 0000000137205922 p1 med, p1 alt, p2 med, p2 alt
  * 0000000427240420 p1 med

Two variants are replayed on the chain-published tess arrays at the 6-decimal
syscall constants:

  * ``IH``  -- in-house semantics: secondary band excludes its base, +P and
    -P copies (the *intended* C++ semantics).
  * ``CXX`` -- C++ actual semantics: the ``+period`` clause is a C
    operator-precedence tautology (``(A||B)+period`` is always nonzero),
    so the secondary band contributes only its base and -P copies.

If CXX reproduces the TEC-published sec/ter/pos while IH reproduces the
in-house values, the clause is the carrier of that row/page's secondary
residual (mechanism proven, as for 219777401).
"""

from __future__ import annotations

import csv
import glob
import json
import os
import sys
from typing import Any, Dict, Optional, Tuple

import numpy as np
from scipy.optimize import least_squares

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
os.chdir(REPO)
sys.path.insert(0, os.path.join(REPO, "tests", "agent"))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import s1_flux_parity_427240420 as b  # noqa:  reuse only _load_tess

ROOT = os.path.join(REPO, "runs", "tec_chain_sme50_20261029")
WD = "/tmp/opencode/sme_batch/workdir_midtifix"

TARGETS = [
    ("0000000219777401", "1", "med"),
    ("0000000137205922", "1", "med"),
    ("0000000137205922", "1", "alt"),
    ("0000000137205922", "2", "med"),
    ("0000000137205922", "2", "alt"),
    ("0000000427240420", "1", "med"),
]


def _fnum(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def _published_and_inhouse(tic: str, pl: str, page: str) -> Dict[str, float]:
    """(tic, planet, sector_run) published TEC stats and in-house stats."""
    with open(os.path.join(ROOT, "comparison", "tec_stats_50.csv"),
              newline="", encoding="utf-8-sig") as fh:
        tec = {(r["tic"], r["planet"]): r for r in csv.DictReader(fh)}
    rowdir = os.path.join(ROOT, f"{tic}_p{pl}_S14-86_2min")
    out: Dict[str, float] = {}
    if (tic, pl) in tec:
        r = tec[(tic, pl)]
        for s in ("pri", "sec", "ter", "pos"):
            out[f"TEC_{s}"] = _fnum(r[page + "_" + s])
    jd = os.path.join(WD, f"{tic}_S14-86_2min",
                      f"modshift_{tic}_{int(pl):02d}_S14-86_2min_{page}.stats.json")
    if os.path.isfile(jd):
        st = json.load(open(jd))["stats"]
        out["IH_pri"] = _fnum(st["sigpri"])
        out["IH_sec"] = _fnum(st["sigsec"])
        out["IH_ter"] = _fnum(st["sigter"])
        out["IH_pos"] = _fnum(st["sigpos"])
        out["IH_sechigh"] = _fnum(st["sechightime"])
        out["IH_terlow"] = _fnum(st["terlowtime"])
        out["IH_seclow"] = _fnum(st["seclowtime"])
    return out


def replay(tic: str, pl: str, page: str) -> Tuple[float, float, Dict[str, Any]]:
    """C++-faithful replay up to chi2; returns (period6, to6, ctx)."""
    rowdir = os.path.join(ROOT, f"{tic}_p{pl}_S14-86_2min")
    suffix = "1" if page == "med" else "2"
    tf = glob.glob(rowdir + f"/spocvet/sector14-86/S-1/*/tess_trpzdfit_{tic}_{int(pl):02d}_{suffix}*.txt")[0]
    tt, ff, mm = b._load_tess(tf)

    jd = os.path.join(WD, f"{tic}_S14-86_2min",
                      f"modshift_{tic}_{int(pl):02d}_S14-86_2min_{('alt' if suffix == '2' else 'med')}.stats.json")
    per_full = float(json.load(open(jd))["period_days"])
    per6 = float("%.6f" % per_full)

    it = np.abs(mm) > 1e-9

    def trap(t, to, depth, bigT, littleT, per):
        z = np.abs(((t - to) % per) / per)
        z = np.minimum(z, 1 - z) * per
        o = np.zeros_like(z)
        o[z <= littleT / 2] = depth
        sh = (z > littleT / 2) & (z <= bigT / 2)
        o[sh] = depth * (1 - (z[sh] - littleT / 2) / ((bigT - littleT) / 2))
        return o

    lo0, hi0 = float(tt.min()), float(tt.max())
    guess = min(max(float(tt[int(np.argmin(mm))]), lo0 + 1e-4), hi0 - 1e-4)
    sol = least_squares(lambda p: trap(tt[it], *p, per_full) + mm[it],
                        [guess, 0.1, 0.1, 0.04],
                        bounds=([lo0 + 1e-4, 1e-3, 1e-3, 1e-3],
                                [hi0 - 1e-4, 1.0, 0.5, 0.5]))
    to = float("%.6f" % float(sol.x[0]))

    from math import sqrt, log, exp, erfc

    def INVERFC(p):
        if p <= 0.0:
            return 100.0
        if p >= 2.0:
            return -100.0
        pp = p if p < 1.0 else 2.0 - p
        tv = sqrt(-2.0 * log(pp / 2.0))
        x = -0.70711 * ((2.30753 + tv * 0.27061) /
                        (1.0 + tv * (0.99229 + tv * 0.04481)) - tv)
        for _ in range(2):
            err = erfc(x) - pp
            x += err / ((2.0 / sqrt(np.pi)) * exp(-x * x) - x * err)
        return x

    def MODSCALE(fl, mo):
        ms = mt = 1.0
        dinc = 1.0
        sw = 0
        rms_ = float(np.sqrt(np.mean((fl - ms * mo) ** 2)))
        while dinc > 1e-8:
            if sw == 0:
                mt = ms + dinc
            elif sw == 1:
                mt = ms - dinc
            r = float(np.sqrt(np.mean((fl - mt * mo) ** 2)))
            if r < rms_:
                ms, rms_ = mt, r
                sw = -1 if sw == 0 else 0
            else:
                if sw == 0:
                    mt = ms - dinc
                elif sw == 1:
                    mt = ms + dinc
            sw += 1
            if sw == 2:
                dinc /= 10.0
                sw = 0
        return ms

    t, f, m = tt.copy(), ff.copy(), mm.copy()
    ep = to
    while ep > t.min():
        ep -= per6
    phase = per6 * ((t - ep) / per6 - np.floor((t - ep) / per6))
    phase[phase > 0.75 * per6] -= per6
    o = np.argsort(phase, kind="stable")
    t, f, m, phase = t[o], f[o], m[o], phase[o]
    n0 = t.size
    baseflux = float(np.median(m))
    fr, mr = f - baseflux, m - baseflux

    # C++ MAIN gate (stride-2 + mirror)
    sw1 = 0
    i = 0
    tstart = tend = 0.0
    while i < n0 and sw1 < 2:
        if sw1 == 0 and m[i] != baseflux:
            tstart = phase[i]
            sw1 = 1
        elif sw1 == 1 and m[i] == baseflux:
            tend = phase[i - 1]
            sw1 = 2
        i += 2
    if tstart > 0:
        tstart = -tend
    if tend < 0:
        tend = -tstart

    midti = int(np.argmin(np.abs(phase)))
    s1 = MODSCALE(fr, mr)
    mr = mr * s1
    resid = fr - mr
    sigma = 1.4826 * float(np.median(np.abs(resid - np.median(resid))))
    sigreject = sqrt(2) * INVERFC(1.0 / n0)
    w = 0.02043981
    lo = np.searchsorted(phase, phase - w, side="left")
    hi = np.searchsorted(phase, phase + w, side="left")
    local = np.array([float(np.median(resid[lo[k]:hi[k]])) for k in range(n0)])
    rem = np.abs(resid - local) > sigreject * sigma
    t, fr, mr, phase = t[~rem], fr[~rem], mr[~rem], phase[~rem]
    n = t.size
    midti = min(midti - int(rem.sum()), n - 1)
    s2 = MODSCALE(fr, mr)
    mr = mr * s2
    tdepth = float(mr[midti])
    i_ = np.arange(n)
    shph = phase[(i_ + midti) % n]

    hw = 0.5 * (tend - tstart)
    sw_ = 0
    s_idx = e_idx = 0
    for j in range(n):
        if sw_ == 0 and phase[j] > -hw:
            s_idx = j - 1
            sw_ = 1
        if sw_ == 1 and abs(phase[j]) > hw:
            e_idx = j
            sw_ = 2
    F2 = np.concatenate([fr * fr, fr * fr])
    csF = np.concatenate([[0.0], np.cumsum(F2)])
    S1 = csF[i_ + max(s_idx, 0)] - csF[i_]
    S3 = csF[i_ + n] - csF[i_ + max(e_idx, 0)]
    Mseg = mr[s_idx:e_idx]
    Wseg = e_idx - s_idx
    outC = np.correlate(np.concatenate([fr, fr]), Mseg, "valid")
    S2 = (csF[i_ + s_idx + Wseg] - csF[i_ + s_idx]) - 2.0 * outC[i_ + s_idx] + float(Mseg @ Mseg)
    rms = np.sqrt(np.maximum(S1 + S2 + S3, 0.0) / n)
    rmsmin0 = float(rms.min())
    chi2 = n * rms * rms / (rmsmin0 * rmsmin0)
    nintrans = int(np.sum((shph > tstart) & (shph < tend)))
    return per6, to, dict(fr=fr, mr=mr, shph=shph, chi2=chi2, n=n, midti=midti,
                          per6=per6, tstart=tstart, tend=tend, tdepth=tdepth,
                          nintrans=nintrans)


def evaluate(per6: float, ctx: Dict[str, Any]) -> Tuple[Dict[str, float], Dict[str, float]]:
    sec_in_all, sec_in_cxx = _band_variants(ctx)
    out = {}
    for name, sec_in in (("IH", sec_in_all), ("CXX", sec_in_cxx)):
        pri4 = sec_in_all(ctx["shph"], 4 * ctx["tstart"], 4 * ctx["tend"])
        in_p = ~pri4
        chi2inlow = float(ctx["chi2"][in_p].min())
        prlo = float(ctx["shph"][int(np.where(in_p)[0][np.argmin(ctx["chi2"][in_p])])])
        sec_pool = sec_in_all(ctx["shph"], 4 * ctx["tstart"], 4 * ctx["tend"])
        chi2outlow = float(ctx["chi2"][sec_pool].min())
        seclo = float(ctx["shph"][int(np.where(sec_pool)[0][np.argmin(ctx["chi2"][sec_pool])])])
        ter_pool = sec_in_all(ctx["shph"], prlo + 4 * ctx["tstart"], prlo + 4 * ctx["tend"]) & \
            sec_in(ctx["shph"], seclo + 4 * ctx["tstart"], seclo + 4 * ctx["tend"])
        if ter_pool.any():
            chi2terlow = float(ctx["chi2"][ter_pool].min())
            terlo = float(ctx["shph"][int(np.where(ter_pool)[0][np.argmin(ctx["chi2"][ter_pool])])])
        else:
            chi2terlow = 9e9
            terlo = -2.0 * per6
        pos_pool = sec_in_all(ctx["shph"], prlo + 6 * ctx["tstart"], prlo + 6 * ctx["tend"]) & \
            sec_in(ctx["shph"], seclo + 6 * ctx["tstart"], seclo + 6 * ctx["tend"])
        if pos_pool.any():
            chiouthigh = float(ctx["chi2"][pos_pool].max())
            sechigh = float(ctx["shph"][int(np.where(pos_pool)[0][np.argmax(ctx["chi2"][pos_pool])])])
        else:
            chiouthigh = -9e9
            sechigh = -2.0 * per6
        wf = 2.0
        while True:
            pool = sec_in_all(ctx["shph"], prlo + wf * ctx["tstart"], prlo + wf * ctx["tend"]) & \
                sec_in(ctx["shph"], seclo + wf * ctx["tstart"], seclo + wf * ctx["tend"])
            if int(pool.sum()) >= 0.1 * ctx["n"]:
                break
            wf -= 0.01
        chi2med = float(np.median(ctx["chi2"][pool]))
        # C++ L836: pool value = (flux - model) of the ROTATED point (i+midti)
        # for scan index i -- mirror exactly (see the 219777401 probe).
        i_ = np.arange(ctx["n"])
        respool = (ctx["fr"] - ctx["mr"])[(i_ + ctx["midti"]) % ctx["n"]]
        rms_oot = float(np.sqrt(np.mean(respool[pool] ** 2)))
        depsig = rms_oot / np.sqrt(ctx["nintrans"])
        den = chi2inlow - chi2med

        def sig(c):
            if c >= 9e9 or c <= -9e9:
                return 0.0
            return -ctx["tdepth"] * (c - chi2med) / den / depsig

        out[name] = dict(
            seclo=seclo / per6, terlo=terlo / per6, sechigh=sechigh / per6,
            pri=sig(chi2inlow), sec=sig(chi2outlow), ter=sig(chi2terlow), pos=sig(chiouthigh),
            depsig_ppm=depsig * 1e6)
    return out


def _band_variants(ctx: Dict[str, Any]):
    per6 = ctx["per6"]

    def f_all(ph, A, B):
        base = (ph < A) | (ph > B)
        return base & ((ph < A + per6) | (ph > B + per6)) & ((ph < A - per6) | (ph > B - per6))

    def f_cxx(ph, A, B):
        base = (ph < A) | (ph > B)
        return base & ((ph < A - per6) | (ph > B - per6))

    return f_all, f_cxx


def main() -> None:
    print(f"{'tic':<16} {'p':<2} {'page':<4} {'variant':<5} {'pri':>9} {'sec':>8} {'ter':>8} {'pos':>8}  "
          f"{'seclo':>9} {'terlo':>9} {'sechigh':>9}")
    print("-" * 115)
    for tic, pl, page in TARGETS:
        per6, to, ctx = replay(tic, pl, page)
        ref = _published_and_inhouse(tic, pl, page)
        res = evaluate(per6, ctx)
        tec_pri, ih_pri = ref.get("TEC_pri"), ref.get("IH_pri")
        for name in ("CXX", "IH"):
            r = res[name]
            print(f"{tic:<16} {pl:<2} {page:<4} {name:<5} {r['pri']:>9.4f} {r['sec']:>8.4f} {r['ter']:>8.4f} "
                  f"{r['pos']:>8.4f}  {r['seclo']:>9.5f} {r['terlo']:>9.5f} {r['sechigh']:>9.5f}")
        print(f"{'':16} {'':2} {'':4} {'TEC':<5} {str(tec_pri):>9} {ref.get('TEC_sec',''):>8} "
              f"{ref.get('TEC_ter',''):>8} {ref.get('TEC_pos',''):>8}")
        print(f"{'':16} {'':2} {'':4} {'IH ':<5} {ref.get('IH_pri',''):>9} {ref.get('IH_sec',''):>8} "
              f"{ref.get('IH_ter',''):>8} {ref.get('IH_pos',''):>8}")
        print()


if __name__ == "__main__":
    main()
