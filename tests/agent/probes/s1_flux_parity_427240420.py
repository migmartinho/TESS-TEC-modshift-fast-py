"""Item-1 bisection (RESOLVED): 427240420 p1 -- DO_SHIFT statistics parity.

Both engines fit the same basin (117 382 ppm med / 118 376 ppm alt; To
1738.72888 to ~4e-6 d) and their flux/model inputs agree to <=5e-7, yet
the published stats differ:

    Pri  TEC alt 927.09 / med 772.73   in-house (pre-fix) 1386.66 / 1136.42

The gap decomposed into THREE in-house deviations from what the C++ tool
actually consumed (all provenance-verified on the published tess arrays):

  1. midti bookkeeping (code/modshift.cpp L636-650): the pre-rejection
     midti index is COMPACTED in place (kept successor in phase order), NOT
     recomputed as an argmin over the kept array.  On this multi-dip page
     the anchor point itself is outlier-rejected, so the two rules land on
     different transits:
       C++ successor  t=1761.659  model -51391 ppm -> tdepth -52706 ppm
       fresh argmin   t=3566.561  model -75763 ppm -> tdepth -77699 ppm
     (scales and kept sets are identical: s1 0.999988, 2485 rejected,
     s2 1.025568 -- the anchor point is the entire gap).
     FIXED in inhouse/modshift_page.py (compaction rule restored).

  2. stats-stage constants: the chain invokes the C++ binary with period
     and epoch via Python `{:f}` (6 decimals; teccode/modshift_test.py
     L528-529) -- 0.694208 / 1738.728885 (epoch = the FIT To).  Full-
     precision constants shift the phase frame, the midti anchor, the
     geometry windows and the pools.
     FIXED in inhouse/modshift_page.py (make_modshift_page now truncates
     exactly as the C++ invocation received them).

  3. the tstart/tend gate (C++ MAIN L197-228 stride-2 scan + L219-222
     mirror fallback): ALREADY REPORTED upstream as a TEC defect (see
     inhouse/docs/tec_issues/tec_modshift_gate_bug.md) and dispositioned NOT ported.
     The in-house min/max gate stays; the residue on this row (~1 % on
     Pri, 0.3-0.6 ppm-class depsig) sits inside that documented class.

This script drives the in-house `_center_and_geometry` + `_do_shift` on

    A  in-house flux + in-house fit model (in-house grid)
    B  TEC flux (tess col 1) + TEC model (tess col 3), TEC grid

at the `{:.6f}` syscall constants, plus element-wise (time, flux, model)
comparisons between the two engines' published arrays.

Usage:
    ./.venv/bin/python tests/agent/probes/s1_flux_parity_427240420.py
"""
from __future__ import annotations

import os
import pickle
import sys
import types

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
os.chdir(REPO)

TIC = "0000000427240420"
RUN = os.path.join(REPO, "runs/analysis/tec_chain_sme50_20261029",
                   "%s_p1_S14-86_2min" % TIC)
CACHE = "/tmp/opencode/sme_batch/cache"
DVT_FITS = os.path.join(CACHE, "tess_phot_%s" % TIC,
                        "tess2019199201929-s0014-s0086-%s-00971_dvt.fits" % TIC)
DVT_XML = os.path.join(CACHE,
                       "tess2019199201929-s0014-s0086-%s-00971_dvr.xml" % TIC)
PLANET = 1
CFG_YAML = os.path.join(REPO, "inhouse/config.yaml")


def _pgmcmc_stub() -> None:
    """Register a bare `pgmcmc` module so the chain's pkl unpickles."""
    m = sys.modules.get("pgmcmc")
    if m is not None and hasattr(m, "pgmcmc_ioblk"):
        return
    m = types.ModuleType("pgmcmc")
    for name in ("pgmcmc_ioblk", "pgmcmc_parameters", "pgmcmc_mcmc",
                 "pgmcmc_pt"):
        setattr(m, name, type(name, (object,), {}))
    sys.modules["pgmcmc"] = m


def _load_tess(path: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    a = np.loadtxt(path)
    return a[:, 0], a[:, 1], a[:, 2]          # time, flux-1, model


def _find_tess(run: str, tic: str, suffix: str) -> str:
    """Locate the published trpzdfit file (the spocvet dir is 6 un-padded
    TIC digits; glob so we never have to hard-code that rule)."""
    import glob
    hits = sorted(glob.glob(os.path.join(
        run, "spocvet", "sector14-86", "S-1", "*",
        "tess_trpzdfit_*%s_%s.txt" % (tic, suffix))))
    if not hits:
        raise FileNotFoundError(
            "tess_trpzdfit %s %s under %s" % (tic, suffix, run))
    return hits[0]


def _curve_params(t: np.ndarray, m: np.ndarray) -> tuple[float, float,
                                                         float, float]:
    """Coarse (To, depth, bigT, littleT) estimate from a model sample
    array -- used ONLY for the element-wise depth diagnostics."""
    depth = float(-m.min())
    to = float(t[int(np.argmin(m))])
    dev = np.abs(m) > 1e-9
    bigT = float(t[dev].max() - t[dev].min())
    bot = np.abs(m) > 0.5 * depth
    littleT = float(t[bot].max() - t[bot].min())
    return to, depth, bigT, littleT


def _cxx_faithful(tess: tuple[np.ndarray, np.ndarray, np.ndarray],
                  period: float, epoch: float) -> dict:
    """Full C++-faithful replay of modshift.cpp main + DO_SHIFT on the
    published tess arrays at the true syscall constants (`{:f}` 6 decimals),
    INCLUDING the dispositioned-not-ported gate (stride-2 scan + mirror) --
    used to prove the in-house residual sits inside the reported gate class.

    Returns the replay's (sigpri, depsig_ppm, nintrans, tdepth_ppm, tstart,
    tend) plus the in-house min/max gate window on the same arrays, so the
    gate contribution can be read off directly.
    """
    from math import sqrt, log, exp, erfc
    t, f, m = (arr.copy() for arr in tess)

    def INVERFC(p: float) -> float:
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

    def MODSCALE(fl: np.ndarray, mo: np.ndarray) -> float:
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

    phase = per6_ = period
    epoch2 = epoch
    while epoch2 > t.min():
        epoch2 -= period
    phase = period * ((t - epoch2) / period - np.floor((t - epoch2) / period))
    phase[phase > 0.75 * period] -= period
    o = np.argsort(phase, kind="stable")
    t, f, m, phase = t[o], f[o], m[o], phase[o]
    n0 = len(t)
    baseflux = float(np.median(m))
    fr, mr = f - baseflux, m - baseflux

    # MAIN geometry: stride-2 scan + L219-222 mirror (the dispositioned class)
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

    # in-house min/max gate on the same arrays (for the delta read-off)
    dev = np.abs(m - baseflux) > 1e-12
    devph = phase[dev]
    near = np.abs(devph) < 0.25 * period
    tstart_mm = float(devph[near].min()) if near.any() else 0.0
    tend_mm = float(devph[near].max()) if near.any() else 0.0

    midti = int(np.argmin(np.abs(phase)))
    s1 = MODSCALE(fr, mr)
    mr = mr * s1
    resid = fr - mr
    sigma = 1.4826 * float(np.median(np.abs(resid - np.median(resid))))
    sigreject = sqrt(2) * INVERFC(1.0 / n0)
    w = 0.02043981
    lo = np.searchsorted(phase, phase - w, side="left")
    hi = np.searchsorted(phase, phase + w, side="left")
    local = np.array([float(np.median(resid[lo[k]:hi[k]]))
                      for k in range(n0)])
    rem = np.abs(resid - local) > sigreject * sigma
    kept = ~rem
    t, fr, mr, phase = t[kept], fr[kept], mr[kept], phase[kept]
    n = len(t)
    midti -= int(rem[:min(midti, n0)].sum())
    s2 = MODSCALE(fr, mr)
    mr = mr * s2
    tdepth = float(mr[midti])

    # rms array + chi2 + pri/sec + pools (identical machinery to in-house;
    # only the gate window differs from the in-house min/max rule)
    dur = tend - tstart
    hw = 0.5 * dur
    sw_ = 0
    s_ = e_ = 0
    for j in range(n):
        if sw_ == 0 and phase[j] > -hw:
            s_ = j - 1
            sw_ = 1
        if sw_ == 1 and abs(phase[j]) > hw:
            e_ = j
            sw_ = 2
    F2 = np.concatenate([fr * fr, fr * fr])
    csF = np.concatenate([[0.0], np.cumsum(F2)])
    i_ = np.arange(n)
    S1 = csF[i_ + max(s_, 0)] - csF[i_] if s_ > 0 else 0.0
    S3 = csF[i_ + n] - csF[i_ + max(e_, 0)]
    Mseg = mr[s_:e_]
    Wseg = e_ - s_
    outC = np.correlate(np.concatenate([fr, fr]), Mseg, "valid")
    S2 = (csF[i_ + s_ + Wseg] - csF[i_ + s_]) - 2.0 * outC[i_ + s_] \
        + float(np.dot(Mseg, Mseg))
    rms = np.sqrt(np.maximum(S1 + S2 + S3, 0.0) / n)
    rmsmin0 = float(rms.min())
    chi2 = n * rms * rms / (rmsmin0 * rmsmin0)
    shph = phase[(i_ + midti) % n]
    nintrans = int(np.sum((shph > tstart) & (shph < tend)))
    if nintrans == 0:
        raise RuntimeError("nintrans==0 in CXX replay")

    def inside_(arr: np.ndarray, A: float, B: float) -> np.ndarray:
        P = period
        return ((A <= arr) & (arr <= B)) | ((A - P <= arr) & (arr <= B - P)) \
            | ((A + P <= arr) & (arr <= B + P))
    inm = inside_(shph, 4.0 * tstart, 4.0 * tend)
    chi2inlow = float(chi2[inm].min())
    ipri = int(np.where(inm)[0][np.argmin(chi2[inm])])
    prlo = float(shph[ipri])
    outm = ~inm
    chi2outlow = float(chi2[outm].min())
    isec = int(np.where(outm)[0][np.argmin(chi2[outm])])
    seclo = float(shph[isec])

    def poolmask(arr: np.ndarray, prlo_v: float, seclo_v: float,
                 wfv: float) -> np.ndarray:
        P = period
        A = prlo_v + wfv * tstart
        B = prlo_v + wfv * tend
        C = seclo_v + wfv * tstart
        D = seclo_v + wfv * tend
        return (((arr < A) | (arr > B)) & ((arr < A + P) | (arr > B + P))
                & ((arr < A - P) | (arr > B - P)) & ((arr < C) | (arr > D))
                & ((arr < C + P) | (arr > D + P)) & ((arr < C - P) | (arr > D - P)))
    wf = 2.0
    pool = poolmask(shph, prlo, seclo, wf)
    ntmp = int(pool.sum())
    while ntmp < 0.1 * n:
        wf -= 0.01
        pool = poolmask(shph, prlo, seclo, wf)
        ntmp = int(pool.sum())
    chi2med = float(np.median(chi2[pool]))
    res_pool = (fr - mr)[(i_ + midti) % n]
    rms_oot = float(np.sqrt(np.mean(res_pool[pool] ** 2)))
    depsig = rms_oot / sqrt(nintrans)
    den = chi2inlow - chi2med
    return dict(
        sigpri=-tdepth / depsig,
        sigsec=-tdepth * (chi2outlow - chi2med) / den / depsig,
        depsig_ppm=depsig * 1e6,
        nintrans=nintrans,
        tdepth_ppm=tdepth * 1e6,
        tstart=tstart, tend=tend,
        tstart_mm=tstart_mm, tend_mm=tend_mm,
        chi2inlow=chi2inlow, chi2outlow=chi2outlow, chi2med=chi2med,
        prlo=prlo, seclo=seclo, wf=wf, ntmp=ntmp,
    )


def main() -> None:
    _pgmcmc_stub()
    import config
    import dvt_fluxes as dvtf
    import modshift_page as ms
    import modshift_tess as drv
    import trpz_fit as tf

    cfg = config.load_config(CFG_YAML)
    st_cfg = cfg.get("stats")
    cond_cfg = cfg["conditioning"]
    fit_cfg = cfg["fit"]

    ep = drv.parse_dvxml(DVT_XML, PLANET)
    period = float(ep["period"])
    ep_seed = float(ep["epoch_reduced"])
    dur_days = float(ep["duration_days"])
    depth_seed_rel = float(ep["depth_ppm"]) / 1e6
    print("TCE ephemeris: period=%.9f d  epoch(reduced)=%.9f  "
          "dur=%.5f d  depth=%.1f ppm  pulseHr=%s"
          % (period, ep_seed, dur_days, ep["depth_ppm"], ep["pulse_dur_hours"]))

    # ------------------------------------------------------- C++ constants
    # The chain's syscall formats period/epoch with `{:f}` (6 decimals);
    # the epoch is the FIT To (bestphysvals[1]), not the TCE seed.  The
    # in-house page truncates identically (make_modshift_page); this
    # bisection mirrors that so A/B run at the same constants C++ did.
    per6 = float("%.6f" % period)
    print("\nstats-stage (C++ syscall) constants: period=%.6f  "
          "(epoch per page = fitted To, 6 decimals)" % per6)

    # ------------------------------------------------------------------ TEC
    pkls = {"alt": os.path.join(RUN, "modshift_2_runstart.pkl"),
            "med": os.path.join(RUN, "modshift_1_runstart.pkl")}
    tess = {"alt": _load_tess(_find_tess(RUN, TIC, "01_2")),
            "med": _load_tess(_find_tess(RUN, TIC, "01_1"))}

    tec: dict[str, dict] = {}
    for pg, pkl in pkls.items():
        ob = pickle.load(open(pkl, "rb"))
        tt, tf1, tm = tess[pg]                # (time, flux-1, model)
        nts = np.asarray(ob.normts, float)
        nlc = np.asarray(ob.normlc, float)
        fitd = (np.asarray(ob.fitdata, bool)
                if hasattr(ob, "fitdata") and ob.fitdata is not None
                else None)
        mask = None
        order = np.argsort(nts)
        if nts.size == tt.size and np.allclose(nts[order], tt):
            mask = np.ones(nts.size, dtype=bool)
        if mask is None:
            raise SystemExit("%s %s: tess grid (%d) != pkl normts (%d)"
                             % (TIC, pg, tt.size, nts.size))
        tec[pg] = dict(t=tt, flux=tf1, fluxpkl=nlc - 1.0, model=tm,
                       n_good=int(mask.sum()))
        print("\nTEC %-3s page: pkl n=%d  good=%d (== tess n)  "
              "normlc median=%.6f  origests=%s"
              % (pg, nts.size, int(mask.sum()), float(np.median(nlc)),
                 np.round(ob.origests, 7)))

    # --------------------------------------------------------------- IN-HOUSE
    dvt = dvtf.make_fluxes(DVT_FITS, period, ep_seed,
                           dur_days * 24.0,
                           resamp=cond_cfg.get("resamp"),
                           cadPerHr=int(cond_cfg.get("cad_per_hour", 6)),
                           dvxml=DVT_XML, planet=PLANET,
                           pulse_dur_hours=ep.get("pulse_dur_hours"),
                           cond_cfg=cond_cfg)
    vd_ = dvt["vd"]
    time = dvt["time"][vd_]
    flux = {"alt": dvt["flux_alt"][vd_], "med": dvt["flux_med"][vd_]}
    print("\nIN-HOUSE: n=%d  t=%.6f..%.6f" % (time.size, time[0], time[-1]))

    fits = {}
    for pg in ("alt", "med"):
        fits[pg] = ms.trpz_fit(time, flux[pg], period, ep_seed, dur_days,
                               depth_seed_rel, fc=fit_cfg)
        f = fits[pg]
        print("IN-HOUSE fit %-3s: To=%.9f depth=%.2f ppm bigT=%.7f d "
              "littleT=%.7f d chi2=%.4f"
              % (pg, f["epoch"], f["depth"] * 1e6, f["bigT"], f["littleT"],
                 f["chi2"]))

    # Published reference (TEC = ground truth; in-house pre-fix).
    REF = {"alt": dict(ih_pre=1386.66, tec=927.0887),
           "med": dict(ih_pre=1136.42, tec=772.731)}

    def run_stats(tag: str, t: np.ndarray, fl: np.ndarray, mod: np.ndarray,
                  epoch: float) -> None:
        # same truncation as make_modshift_page
        p6 = float("%.6f" % float(period))
        e6 = float("%.6f" % float(epoch))
        g = ms._center_and_geometry(t, fl, mod, p6, e6, st_cfg)
        R = ms._do_shift(g["t"], g["flux_rel"], g["model_rel"], g, st_cfg)
        if not R.get("ok"):
            print("  %-5s: DO_SHIFT not ok" % tag)
            return
        print("  %-5s sigpri=%9.4f sigsec=%8.4f sigter=%8.4f "
              "sigpos=%8.4f tdepth=%9.1f ppm depsig=%7.4f ppm"
              % (tag, R["sigpri"], R["sigsec"], R["sigter"], R["sigpos"],
                 R["tdepth_ppm"], R["depsig_ppm"]))

    # ---------------------------------------------------- A: in-house inputs
    for pg in ("alt", "med"):
        f = fits[pg]
        print("\n== A (IN-HOUSE flux + IN-HOUSE model  "
              "pre-fix ih=%.2f / tec=%.4f) ==" % (REF[pg]["ih_pre"], REF[pg]["tec"]))
        run_stats("A-" + pg, time, flux[pg], f["model"], f["epoch"])

    # --------------------------------------------------------- B: TEC inputs
    for pg in ("alt", "med"):
        d = tec[pg]
        # epoch = the chain's fitted To for this page (recovered by fitting
        # the in-house port, byte-identical to the chain code, on the pkl
        # arrays); for A the in-house fit epoch is used.  For B, the tess
        # model curve itself was generated by the chain fit, so use the
        # in-house fit epoch: its basin/To agree with the chain's to ~1e-6.
        epg = float("%.6f" % fits[pg]["epoch"])
        print("\n== B (TEC flux + TEC model  "
              "pre-fix ih=%.2f / tec=%.4f)  [epoch %.6f] =="
              % (REF[pg]["ih_pre"], REF[pg]["tec"], epg))
        run_stats("B-" + pg, d["t"], d["flux"], d["model"],
                  fits[pg]["epoch"])

    # ------------------------------------------- CXX replay: the gate class
    # The C++-faithful replay AT THE TRUE SYSCALL CONSTANTS, INCLUDING the
    # dispositioned-not-ported gate (stride-2 scan + mirror).  If it
    # reproduces the published TEC values (and the in-house A/B values sit
    # between them, with the gap explained by the gate window), the residual
    # on this row is inside the reported gate class (inhouse/docs/tec_issues/tec_modshift_gate_bug.md).
    PUB = {"alt": (927.0887, 56.8493), "med": (772.7310, 69.9843)}
    for pg in ("alt", "med"):
        f = fits[pg]
        r = _cxx_faithful(tess[pg], float("%.6f" % period),
                          float("%.6f" % f["epoch"]))
        pub_pri, pub_dep = PUB[pg]
        print("\n== CXX-faithful replay (gate = stride-2 + mirror) ==")
        print("  %-5s sigpri=%9.4f  (published %.4f)" % (pg, r["sigpri"],
                                                         pub_pri))
        if pub_dep is not None:
            print("  %-5s depsig=%8.4f ppm (published %.4f)"
                  % (pg, r["depsig_ppm"], pub_dep))
        print("  gate: C++ (quirk+mirror)  tstart=%+.6f tend=%+.6f"
              % (r["tstart"], r["tend"]))
        print("        in-house (min/max)   tstart=%+.6f tend=%+.6f"
              % (r["tstart_mm"], r["tend_mm"]))
        print("  nintrans=%d  tdepth=%.1f ppm  prlo=%.6f seclo=%.6f"
              % (r["nintrans"], r["tdepth_ppm"], r["prlo"], r["seclo"]))

    # -------------------------------------------------- element-wise compare
    for pg in ("alt", "med"):
        d = tec[pg]
        f = fits[pg]
        to_t, _dep_t, bigT_t, _lit_t = _curve_params(tess[pg][0], tess[pg][2])
        print("\n--- %-3s element-wise ---" % pg)
        print("  grid : ih n=%d  tec n=%d   ih span %.4f..%.4f   "
              "tec span %.4f..%.4f"
              % (time.size, d["t"].size, time.min(), time.max(),
                 d["t"].min(), d["t"].max()))
        if time.size == d["t"].size:
            print("  max |dt| (sorted) = %.3e d" % float(np.max(
                np.abs(np.sort(time) - np.sort(d["t"])))))
            # in-house flux (baseline ~1.0) vs TEC tess flux (baseline 0)
            df = flux[pg] - 1.0 - tess[pg][1]
            print("  max |fluxIh - 1 - fluxTess| = %.3e  (mean %.3e)"
                  % (np.max(np.abs(df)), np.mean(np.abs(df))))
            mo_i = f["model"] - 1.0
            dm = mo_i - tess[pg][2]
            print("  max |modelIh - modelTess| = %.3e  (mean %.3e)  "
                  "n(modelIh<0)=%d n(modelTec<0)=%d"
                  % (np.max(np.abs(dm)), np.mean(np.abs(dm)),
                     int(np.sum(mo_i < 0)), int(np.sum(tess[pg][2] < 0))))
        hi_i = 0.5 * f["bigT"]
        hi_t = 0.5 * bigT_t
        oot_i = float(np.median(flux[pg][np.abs(time - f["epoch"]) > 2 * hi_i]))
        it_i = float(np.median(flux[pg][np.abs(time - f["epoch"]) < hi_i]))
        oot_t = float(np.median(d["flux"][np.abs(d["t"] - to_t) > 2 * hi_t]))
        it_t = float(np.median(d["flux"][np.abs(d["t"] - to_t) < hi_t]))
        di = oot_i - it_i
        dt = oot_t - it_t
        ratio = dt / di if di else float("nan")
        print("  flux depth (medOOT - medIT): ih=%.1f ppm  tec=%.1f ppm  "
              "ratio(t/ih)=%.3f" % (di * 1e6, dt * 1e6, ratio))
        print("  model min depth : ih modellc=%.1f ppm  tec tess=%.1f ppm "
              "(ih fit depth=%.1f, tec fit depth=%.1f)"
              % ((1.0 - f["model"].min()) * 1e6, -np.min(d["model"]) * 1e6,
                 f["depth"] * 1e6, -np.min(d["model"]) * 1e6))


if __name__ == "__main__":
    main()
