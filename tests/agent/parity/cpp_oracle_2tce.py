#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cpp_oracle_2tce.py -- C++-engine oracle isolation for the flip TCEs.

Goal
----
Pin down WHERE the in-house modshift port and the TEC ground-truth C++
engine (`code/modshift.cpp`, via the instrumented copy
`tests/agent/modshift_dbg.cpp`) diverge, and what fraction of the
in-house-vs-production statistical gap is due to ENGINE transcription vs
INPUT/fit conditioning.

Method (per TCE + page variant):
  A. Reproduce the in-house page input EXACTLY as the 2026-11-08 DVT
     driver does (inhouse/modshift_tess.py --dvt path):
       dvt_fluxes.make_fluxes(...) -> (time, flux_alt, flux_med)
       modshift_page.trpz_fit(...) -> (fitted epoch, fitted trapezoid
       model)  [same trapezoid family TEC's chain fits with pgmcmc]
  B. Test A -- transcription: feed the *identical*
     (time, flux, model, P, To) -- with the driver's C++-faithful
     `%.6f` phasing constants -- to BOTH
       * the in-house engine  (modshift_page._center_and_geometry +
         _do_shift main pass), and
       * the C++ oracle        (tests/agent/modshift_dbg.cpp binary,
         main DO_SHIFT pass = the last of the five sub-pass calls in
         main(), so the final dbg_* files / stdout are the main pass),
     and diff every main-pass intermediate: MODSCALE scale1, the MAD
     rejection keep-set, nintrans, chi2inlow/chi2med/rmsmin, the chi2
     shift profile, tdepth, sigpri/sec/ter/pos, FRed, the depfacs and
     event phase times.
  C. Test B -- attribution: compare
       C++(in-house input)  vs  in-house(own input)  vs  TEV/MIT production.
     If A matches to floating-point, in-house==C++ on the same input and
     the entire production gap is input/fit/conditioning provenance.
  D. Test C -- fit-To sensitivity (optional): re-run BOTH engines with the
     fitted epoch nudged by +/-N seconds; shows how much of the
     secondary/tertiary/positive tail is carried by sub-second To
     provenance (the two trapezoid fitters can land on slightly different
     basins).

Read-only on inhouse/ and code/.  Artifacts (with `#` metadata headers)
are written under `--outdir` (default runs/cpp_oracle_2tce_<date>/).

Example
-------
  ./.venv/bin/python tests/agent/parity/cpp_oracle_2tce.py \
      --tic 288347732 --planet 1 --variant med \
      --dvt  /tmp/cpp_oracle/dvt/0000000288347732/tess...-00971_dvt.fits \
      --xml  /nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/multi-sector/multisector_s0014-s0086/tess2019199201929-s0014-s0086-0000000288347732-00971_dvr.xml \
      --toscan-s 2
"""
from __future__ import annotations

import argparse
import csv as _csvmod
import datetime as _dt
import os
import re
import subprocess
import sys
from typing import Any

import numpy as np
import pandas as pd

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
_INHOUSE = os.path.join(_ROOT, "inhouse")
sys.path.insert(0, _INHOUSE)

import config  # noqa: E402
import modshift_page as ms  # noqa: E402
import dvt_fluxes as dvtf  # noqa: E402
from modshift_tess import parse_dvxml  # noqa: E402

# the 2026-11-08 DVT-run in-house stats (the flip-table values)
IH1108 = os.path.join(
    _ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")


# ---------------------------------------------------------------------------
# In-house side
# ---------------------------------------------------------------------------
def inhouse_input(tic: str, planet: int, variant: str,
                  xml: str, dvt_fit: str,
                  cfg: dict[str, Any]) -> dict[str, Any]:
    """Reproduce the in-house --dvt driver input exactly (module docstring A)."""
    ep = parse_dvxml(xml, planet)
    cond_cfg = cfg.get("conditioning")
    dvt = dvtf.make_fluxes(
        dvt_fit, ep["period"], ep["epoch_reduced"], ep["duration_hours"],
        resamp=None,                      # auto-normalised ~10-min grid
        cadPerHr=int(cond_cfg.get("cad_per_hour", 6)),
        dvxml=xml, planet=planet,
        pulse_dur_hours=ep.get("pulse_dur_hours"), cond_cfg=cond_cfg)
    vd = np.asarray(dvt["vd"], bool)
    time = np.asarray(dvt["time"][vd], float)
    fluxv = np.asarray((dvt["flux_med"] if variant == "med"
                        else dvt["flux_alt"])[vd], float)
    depth_seed_rel = (ep["depth_ppm"] / 1e6) if ep.get("depth_ppm") else None
    fit_cfg = cfg.get("fit")
    fit = ms.trpz_fit(time, fluxv, ep["period"], ep["epoch_reduced"],
                      ep["duration_days"], depth_seed_rel, fc=fit_cfg)
    if fit is None:
        raise SystemExit("trpz_fit returned None (no in-transit signal)")
    # C++-faithful phasing constants (inhouse/modshift_page.py
    # make_modshift_page: the chain invokes the C++ binary with `{:f}` =
    # 6 decimals; the in-house engine rounds identically before geometry).
    P = float("%.6f" % float(ep["period"]))
    T0 = float("%.6f" % float(fit["epoch"]))
    model = np.asarray(fit["model"], float)
    return {"ep": ep, "time": time, "flux": fluxv, "model": model,
            "P": P, "T0": T0,
            "fit": {k: float(fit[k]) for k in ("epoch", "depth", "bigT",
                                                "littleT") if k in fit}}


def inhouse_main_pass(ih: dict[str, Any], st: dict[str, Any],
                      T0: float) -> dict[str, Any]:
    """In-house main DO_SHIFT pass (the stats the page reports)."""
    g = ms._center_and_geometry(ih["time"], ih["flux"], ih["model"],
                                ih["P"], T0, st)
    M = ms._do_shift(g["t"], g["flux_rel"], g["model_rel"], g, st)
    scale1 = float(ms._scale(g["flux_rel"], g["model_rel"]))
    # C++ DO_SHIFT scales TWICE: pre-rejection (L586-596) and again on the
    # kept set (L653-662); the dbg "scale_final" is the second one.
    scale2 = float(ms._scale(np.asarray(M.get("kept_flux", [])),
                             np.asarray(M.get("kept_model", [])))) \
        if M.get("kept_flux") is not None else float("nan")
    return {"g": g, "M": M, "scale1": scale1, "scale2": scale2,
            "ndat": int(g["t"].size)}


def _halfframe(u) -> Any:
    """Normalise a phase (in period units) to the [-0.5, 0.5) frame.
    Scalar- or array-valued."""
    r = np.mod(np.asarray(u, float), 1.0)
    outv = np.where(r > 0.5, r - 1.0, r)
    if outv.ndim == 0:
        return float(outv)
    return outv


def _event(v: float) -> Any:
    """C++ event-time phase/period; sentinel (-2*period = 'not found') -> None."""
    if v is None or np.isnan(v):
        return None
    # Not-found sentinel: C++ stdout emits -1.0 (period units) for a
    # missing event (measured on the stdout token stream, e.g.
    # terlow/sechigh of 102161004 p1 med); real event times sit inside
    # the [-0.25, 0.75) phase frame.
    if v < -0.25 or v >= 0.75:
        return None
    return _halfframe(v)


# ---------------------------------------------------------------------------
# C++ side
# ---------------------------------------------------------------------------
def cpp_main_pass(binary: str, scratch: str, tic16: str, tag: str,
                  ih: dict[str, Any], T0: float) -> dict[str, Any]:
    """Run the instrumented C++ oracle; in main() the order is
    TAT(2) -> OE(2) -> DMM -> main DO_SHIFT, so the LAST DO_SHIFT outputs
    (final dbg_* files, stdout line) are the main pass."""
    os.makedirs(scratch, exist_ok=True)
    fname = os.path.join(scratch, "inp_%s.txt" % tag)
    # Full precision: C++ reads the values AS-IS; the in-house engine
    # centres on MODE(model).  Writing MODE(model)-relative arrays makes
    # both engines' internal (flux, model) arrays bitwise identical.
    base = float(ms._mode(ih["model"]))
    t, f, m = ih["time"], ih["flux"] - base, ih["model"] - base
    # NO header/comment lines: the C++ main() reads numeric triples from the
    # first byte (a `#` makes its `while(!eof)` extraction loop spin forever).
    # Metadata travels in the artifact CSV only.
    with open(fname, "w") as fh:
        fh.write("%.15f\t%.15e\t%.15e\n" % (t[0], f[0], m[0]))
        for i in range(1, t.size):
            fh.write("%.15f\t%.15e\t%.15e\n" % (t[i], f[i], m[i]))
    cwd = os.path.join(scratch, "run_%s" % tag)
    os.makedirs(cwd, exist_ok=True)
    proc = subprocess.run(
        [binary, fname, "oracle_%s" % tag,
         "%s_oracle" % tic16, "%.6f" % ih["P"], "%.6f" % T0, "0"],
        cwd=cwd, capture_output=True, text=True, timeout=10800)
    toks = proc.stdout.split()[1:]
    # C++ main() cout order (code/modshift.cpp): sigpri sigsec sigter
    # sigpos sigoe depthmedmeanrat shape <skip> siglr sigfa1 sigfa2 fred
    # prilowtime/period seclowtime/period terlowtime/period
    # sechightime/period -depfacsec*tdepth depsig  (17 values; the chain's
    # own parser, modshift_test.py L557-574, skips the asymtest slot).
    out = {k: float(v) for k, v in zip(
        ("pri", "sec", "ter", "pos", "oe", "dmm", "shape", "siglr", "fa1",
         "fa2", "fred", "prilow", "seclow", "terlow", "sechigh", "secdep",
         "secdeperr"), toks[:17])}
    out["raw_stdout"] = " ".join(proc.stdout.split())
    dbg: dict[str, float] = {}
    with open(os.path.join(cwd, "dbg_do_shift.txt")) as fh:
        for line in fh:
            for key, val in re.findall(
                    r"(\w+)\s*=\s*(-?[\d.]+(?:[eE][+-]?[\d.]+)?)",
                    line.strip()):
                dbg[key] = float(val)
    # per-pass stderr: each DO_SHIFT pass emits exactly one
    # scale1 / ndat_after_rejection / scale2 triple; main() runs the main
    # DO_SHIFT LAST, so the final triple is the main pass's.
    err = proc.stderr or ""
    def _last(pat: str) -> float | None:
        hits = re.findall(pat, err)
        return float(hits[-1]) if hits else None
    cpp_dbg = {"scale1_pass": _last(r"DBG scale1 \(pre-rejection\) = ([-\d.eE+]+)"),
               "ndat_kept_pass": _last(
                   r"DBG ndat_after_rejection = (-?[\d.]+) \(removed"),
               "scale2_pass": _last(
                   r"DBG scale2 \(post-rejection\) = ([-\d.eE+]+)")}
    kept = np.loadtxt(os.path.join(cwd, "dbg_kept.dat"))
    chi2p = np.atleast_1d(np.loadtxt(os.path.join(cwd, "dbg_chi2.dat")))
    n_scale1 = err.count("DBG scale1")
    return {"out": out, "dbg": dbg, "cpp_dbg": cpp_dbg,
            "kept_phase_unit": np.asarray(kept, float)[:, 0] if kept.size
            else np.array([]), "kept_ok": bool(kept.size > 0),
            "chi2_profile": chi2p, "n_scale1_passes": n_scale1,
            "stderr_tail": (err.splitlines()[-40:] if err else [])}


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------
def _rel(a: float, b: float) -> float:
    denom = max(abs(a), abs(b), 1e-300)
    return (b - a) / denom


def compare_main(ih_m: dict[str, Any], cpp_m: dict[str, Any]) -> list[tuple]:
    """Rows: (quantity, inhouse, cpp).  NaN where a side lacks the value."""
    g, M, out, dbg = ih_m["g"], ih_m["M"], cpp_m["out"], cpp_m["dbg"]
    NaN = float("nan")
    rows: list[tuple[str, Any, Any]] = [
        ("scale1 (MODSCALE, pre-rejection)", ih_m["scale1"],
         cpp_m["cpp_dbg"]["scale1_pass"]),
        ("scale2 (MODSCALE, post-rejection)", ih_m["scale2"],
         cpp_m["cpp_dbg"]["scale2_pass"]),
        ("ndat_kept (after MAD rejection)", len(M.get("kept_phase", [])),
         cpp_m["cpp_dbg"]["ndat_kept_pass"]),
        ("nintrans", M.get("nintrans", NaN), dbg.get("nintrans", NaN)),
        ("chi2inlow", M.get("chi2inlow", NaN), dbg.get("chi2inlow", NaN)),
        ("chi2med", M.get("chi2med", NaN), dbg.get("chi2med", NaN)),
        ("rmsmin", M.get("rmsmin", NaN), dbg.get("rmsmin", NaN)),
        ("tdepth (rel)", (M.get("tdepth_ppm", NaN) / 1e6), dbg.get("tdepth", NaN)),
        ("sigpri", M.get("sigpri", NaN), out.get("pri", NaN)),
        ("sigsec", M.get("sigsec", NaN), out.get("sec", NaN)),
        ("sigter", M.get("sigter", NaN), out.get("ter", NaN)),
        ("sigpos", M.get("sigpos", NaN), out.get("pos", NaN)),
        ("sigfa1", M.get("sigfa1", NaN), out.get("fa1", NaN)),
        ("sigfa2", M.get("sigfa2", NaN), out.get("fa2", NaN)),
        ("fred", M.get("fred", NaN), out.get("fred", NaN)),
        ("depfacsec", M.get("depfacsec", NaN), dbg.get("depfacsec", NaN)),
        ("depfacter", M.get("depfacter", NaN), dbg.get("depfacter", NaN)),
        ("depfacpos", M.get("depfacpos", NaN), dbg.get("depfacpos", NaN)),
        ("pri-low time (phase/period)",
         None if M.get("prilowtime") in (None, -0.25) else M.get("prilowtime"),
         _event(out.get("prilow", NaN))),
        ("sec-low time (phase/period)",
         None if M.get("seclowtime") in (None, -0.25) else M.get("seclowtime"),
         _event(out.get("seclow", NaN))),
        ("ter-low time (phase/period)",
         None if M.get("terlowtime") in (None, -0.25) else M.get("terlowtime"),
         _event(out.get("terlow", NaN))),
        ("sec-high time (phase/period)",
         None if M.get("sechightime") in (None, -0.25) else M.get("sechightime"),
         _event(out.get("sechigh", NaN))),
        ("sec found / ter found / pos found",
         "%s/%s/%s" % (bool(M.get("sec_found")), bool(M.get("ter_found")),
                       bool(M.get("pos_found"))),
         "%s/%s/%s" % (out.get("seclow") is not None and
                       _event(out.get("seclow")) is not None,
                       _event(out.get("terlow")) is not None,
                       _event(out.get("sechigh")) is not None)),
    ]
    # keep-set (MAD rejection) identity
    kp_i = np.asarray(M.get("kept_phase", []), float)
    if cpp_m.get("kept_ok"):
        kp_c = np.asarray(cpp_m["kept_phase_unit"], float)
        if kp_i.size:
            ai = np.sort(_halfframe(kp_i / g["period"]))
            ac = np.sort(_halfframe(kp_c))
            if ai.size == ac.size:
                dmax = float(np.max(np.abs(ai - ac)))
                rows.append(("keep-set: size / max |dphase| (period units)",
                             "n=%d" % ai.size,
                             "n=%d max|d|=%.3e" % (ac.size, dmax)))
            else:
                rows.append(("keep-set: size", "n=%d" % ai.size,
                             "n=%d (diff=%d)" % (ac.size, ac.size - ai.size)))
    # chi2 shift profile: the two engines NORMALISE their chi2 curves
    # differently (288347732: constant ratio 0.874623 at EVERY index;
    # in-house chi2inlow = ndat by construction vs C++ chi2inlow = ndat
    # scaled to rmsmin**2), so elementwise values are NOT comparable.
    # Only the argmin (best-shift index) is a meaningful comparison.
    Mx = M
    if cpp_m["chi2_profile"].size and "conv_ppm" in Mx and \
            Mx.get("tdepth_ppm") and Mx.get("chi2inlow") is not None and \
            Mx.get("chi2med") is not None and \
            (Mx["chi2inlow"] - Mx["chi2med"]) != 0 and Mx["tdepth_ppm"] != 0:
        den = Mx["chi2inlow"] - Mx["chi2med"]
        td = Mx["tdepth_ppm"] / 1e6
        conv = np.asarray(Mx["conv_ppm"], float) / 1e6
        chi2_i = Mx["chi2med"] + conv * den / td
        pi = cpp_m["chi2_profile"]
        amin_i = int(np.argmin(chi2_i))
        amin_c = int(np.argmin(pi))
        rows.append(("chi2 profile argmin (best-shift index; NOT "
                     "elementwise-comparable -- engines differ by a "
                     "constant normalisation, see SUMMARY 4.5)",
                     "n=%d am=%d" % (chi2_i.size, amin_i),
                     "n=%d am=%d" % (pi.size, amin_c)))
    return rows


def _fmt(v: Any) -> str:
    if isinstance(v, str):
        return v
    try:
        if np.isnan(v):
            return "-"
    except (TypeError, ValueError):
        return str(v)
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    return "%.6g" % float(v)


def load_prod_row(prod_csv: str, tic: int, planet: int) -> dict | None:
    if not os.path.isfile(prod_csv):
        return None
    df = pd.read_csv(prod_csv, comment="#")
    r = df[(df["tic"].astype(str).str.zfill(16) == "%016d" % tic)
           & (df["planet"] == planet)]
    if r.empty:
        return None
    return r.iloc[0].to_dict()


def ih1108_stats(base16: str, planet: int, variant: str) -> dict | None:
    path = os.path.join(IH1108, "per-target-results",
                        "%s_S14-86_2min" % base16,
                        "dvt_%s_p%d_%s.stats.json" % (base16, planet, variant))
    if not os.path.isfile(path):
        return None
    import json
    with open(path) as fh:
        return json.load(fh).get("stats")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="C++ engine oracle isolation")
    ap.add_argument("--tic", required=True)
    ap.add_argument("--planet", type=int, default=1)
    ap.add_argument("--variant", choices=("med", "alt"), default="med")
    ap.add_argument("--dvt", required=True, help="SPOC _dvt.fits path")
    ap.add_argument("--xml", required=True, help="run DV-XML path")
    ap.add_argument("--binary", default="/tmp/cpp_oracle/modshift_dbg")
    ap.add_argument("--scratch", default="/tmp/cpp_oracle/scratch")
    ap.add_argument("--outdir", default=os.path.join(
        _ROOT, "runs", "cpp_oracle_2tce_20261112"))
    ap.add_argument("--toscan-s", type=float, default=0.0,
                    help="epoch +/-N seconds sensitivity re-runs (both "
                         "engines); 0 disables (recommended: 2)")
    ap.add_argument("--prod-csv", default=os.path.join(
        _ROOT, "runs", "relerror_1k_tevmit_20261109",
        "tecprod_1k_stats_fullprec.csv"))
    args = ap.parse_args(argv)
    base16 = "%016d" % int(args.tic)

    cfg = config.load_config(os.path.join(_INHOUSE, "config.yaml"))
    st = cfg.get("stats")

    # ---- in-house input reconstruction (driver --dvt path, verbatim) ----
    ih = inhouse_input(args.tic, args.planet, args.variant,
                       args.xml, args.dvt, cfg)
    print("== input: TIC %s p%d %s   N=%d  P=%.6f  To=%.6f  "
          "fit-depth=%.3f ppm  (T14=%.5f d)" %
          (args.tic, args.planet, args.variant, ih["time"].size,
           ih["P"], ih["T0"], ih["fit"].get("depth", float("nan")) * 1e6,
           ih["fit"].get("bigT", float("nan"))))

    # ---- 11-08 in-house reference stats (the flip-table values) ----
    ref = ih1108_stats(base16, args.planet, args.variant)

    # ---- Test A: identical input, both engines, main pass ----
    ih_m = inhouse_main_pass(ih, st, ih["T0"])
    scratch = os.path.join(args.scratch, "%s_p%d_%s" % (base16, args.planet,
                                                        args.variant))
    cpp_m = cpp_main_pass(args.binary, scratch, base16, "main", ih, ih["T0"])
    print("\n== Test A: IN-HOUSE vs C++ -- identical input, main pass "
          "(C++ %d DO_SHIFT passes, last=main) ==" %
          cpp_m["n_scale1_passes"])
    print("%-40s %16s %18s %14s %16s" %
          ("quantity", "in-house", "C++", "rel.diff", "in-house 11-08"))
    print("-" * 108)
    refstat = {"sigpri": "sigpri", "sigsec": "sigsec", "sigter": "sigter",
               "sigpos": "sigpos", "sigfa1": "sigfa1", "sigfa2": "sigfa2",
               "fred": "fred", "nintrans": "nintrans",
               "chi2inlow": "chi2inlow", "chi2med": "chi2med",
               "rmsmin": "rmsmin"}
    a_rows = compare_main(ih_m, cpp_m)
    for q, a, b in a_rows:
        if isinstance(a, (int, float, np.floating)) and \
                isinstance(b, (int, float, np.floating)) and \
                not np.isnan(a) and not np.isnan(b):
            rd = _rel(a, b)
        else:
            rd = float("nan")
        key = q.split(" (")[0].split(":")[0].strip()
        rv = ref.get(refstat.get(key, ""), float("nan")) if ref else float("nan")
        print("%-40s %16s %18s %14s %16s" % (q, _fmt(a), _fmt(b),
                                            _fmt(rd), _fmt(rv) if ref
                                            else "-"))

    # ---- Test B: attribution vs TEV/MIT production ----
    prod = load_prod_row(args.prod_csv, int(args.tic), args.planet)
    print("\n== Test B: attribution -- C++(in-house input) vs in-house "
          "vs TEV/MIT production ==")
    print("%-8s %16s %16s %16s" %
          ("stat", "in-house(now)", "C++(ih input)", "production"))
    b_rows: list[tuple] = []
    for stat in ("pri", "sec", "ter", "pos", "fa1", "fa2", "fred"):
        ihv = ih_m["M"].get({"pri": "sigpri", "sec": "sigsec",
                             "ter": "sigter", "pos": "sigpos",
                             "fa1": "sigfa1", "fa2": "sigfa2",
                             "fred": "fred"}[stat], float("nan"))
        cv = cpp_m["out"].get(stat, float("nan"))
        pkey = "%s_%s" % (args.variant, stat)
        pv = prod.get(pkey, float("nan")) if prod else float("nan")
        try:
            pv = float(pv)
        except (TypeError, ValueError):
            pv = float("nan")
        b_rows.append((stat, ihv, cv, pv))
    for stat, ihv, cv, pv in b_rows:
        print("%-8s %16s %16s %16s" % (stat, _fmt(ihv), _fmt(cv), _fmt(pv)))

    # ---- Test C: fit-To sensitivity ----
    if args.toscan_s > 0:
        ds = args.toscan_s / 86400.0
        print("\n== Test C: fitted-epoch +/-%.0f s sensitivity (both engines) =="
              % args.toscan_s)
        c_stats: dict[str, list[tuple]] = {}
        for sign, tag in ((-1, "to_ds"), (+1, "to_ps")):
            T0s = float("%.6f" % (ih["T0"] + sign * ds))
            ih_ms = inhouse_main_pass(ih, st, T0s)
            cpp_ms = cpp_main_pass(args.binary, scratch, base16, tag, ih, T0s)
            for stat, key in (("pri", "sigpri"), ("sec", "sigsec"),
                              ("ter", "sigter"), ("pos", "sigpos"),
                              ("fred", "fred")):
                c_stats.setdefault(stat, []).append(
                    (ih_ms["M"].get(key, float("nan")),
                     cpp_ms["out"].get(stat, float("nan")),
                     sign * args.toscan_s))
        order = ("pri", "sec", "ter", "pos", "fred")
        print("%-6s %12s %12s %12s   %-6s %12s %12s %12s" %
              ("stat", "ih-bas", "ih-ds", "ih+ds", "stat", "cpp-bas",
               "cpp-ds", "cpp+ds"))
        for stat in order:
            keymap = {"pri": "sigpri", "sec": "sigsec", "ter": "sigter",
                      "pos": "sigpos", "fred": "fred"}
            ih_base = ih_m["M"].get(keymap[stat], float("nan"))
            cpp_base = cpp_m["out"].get(stat, float("nan"))
            neg = [e for e in c_stats[stat] if e[2] < 0][0]
            pos_ = [e for e in c_stats[stat] if e[2] > 0][0]
            print("%-6s %12s %12s %12s   %-6s %12s %12s %12s" %
                  (stat, _fmt(ih_base), _fmt(neg[0]), _fmt(pos_[0]),
                   stat, _fmt(cpp_base), _fmt(neg[1]), _fmt(pos_[1])))

    # ---- artifacts ----
    os.makedirs(args.outdir, exist_ok=True)
    csv_path = os.path.join(args.outdir,
                            "cpp_oracle_%s_p%d_%s.csv" %
                            (base16, args.planet, args.variant))
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    with open(csv_path, "w", newline="") as fh:
        w = _csvmod.writer(fh)
        w.writerow(["# C++-engine oracle (main DO_SHIFT pass) -- tests/agent/parity/cpp_oracle_2tce.py"])
        w.writerow(["# TCE: TIC %s p%d variant %s (S14-86 2-min TCE)" %
                    (args.tic, args.planet, args.variant)])
        w.writerow(["# dvt.fits: %s" %
                    (os.path.basename(args.dvt) if args.dvt else "n/a")])
        w.writerow(["# generated: %s" % now])
        w.writerow(["# in-house: inhouse/modshift_page.py engine, this "
                    "commit, identical input (t, flux, model, P=%.6f, "
                    "To=%.6f)" % (ih["P"], ih["T0"])])
        w.writerow(["# C++: tests/agent/modshift_dbg.cpp (code/modshift.cpp "
                    "+ diagnostic prints only)"] )
        w.writerow(["# quant=in-house/C++ main-pass intermediate; "
                    "cpp_vs_prod_rel = C++(ih-input) stat vs TEV/MIT "
                    "production row for that TCE where available"])
        w.writerow(["quant", "inhouse", "cpp", "inhouse_vs_cpp_reldiff",
                    "production", "cpp_vs_production_reldiff"])
        for q, a, b in a_rows:
            stat = q.split(" (")[0].split(":")[0].strip()
            stat2 = {"pri-low time (phase/period)": None,
                     "sec-low time (phase/period)": None,
                     "ter-low time (phase/period)": None,
                     "sec-high time (phase/period)": None}.get(stat, stat)
            pk = "%s_%s" % (args.variant, stat2) if (stat2 and stat2 in
                                                     ("pri", "sec", "ter",
                                                      "pos", "fa1", "fa2",
                                                      "fred")) else None
            pv = None
            if pk and prod:
                try:
                    pv = float(prod.get(pk, float("nan")))
                except (TypeError, ValueError):
                    pv = None
            try:
                if np.isnan(a) or np.isnan(b):
                    rd = float("nan")
                else:
                    rd = _rel(float(a), float(b))
            except (TypeError, ValueError):
                rd = float("nan")
            rd_b = _rel(b, pv) if (pv is not None and
                                   not np.isnan(b)) else float("nan")
            w.writerow([q.replace(",", ";"), _fmt(a), _fmt(b),
                        "%.3e" % rd, "-" if pv is None else str(pv),
                        "-" if rd_b != rd_b else "%.3e" % rd_b])
    print("\nartifact: %s" % csv_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
