#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cpp_window_root_diag5.py -- root-cause diagnostic for the 5 ENGINE-SIDE
secondary (`sigsec`) cases: show the transit WINDOW (tstart/tend) is the common
root (Issue 1) and that it propagates into the secondary/`depfacsec`/`sigsec`.

Rationale
---------
The general C++ oracle (`cpp_oracle_2tce.py`) already showed the 5 ENGINE-SIDE
TCEs all diverge in the secondary path, with two surface symptoms: a differing
chi2-argmin/window-selection (117262738, 102161004) and a `depfacsec`
over-stretch at identical keep-set+argmin (21024436, 219865888, 1200080841).
This diagnostic adds the one quantity that root-cause both: the **transit
window** (tstart/tend), which in `code/modshift.cpp` (L196-L231) drives
  * nintrans (L746) -> depsig=rmsmin/sqrt(nintrans) (L863) -> every sig*, and
  * the "outside primary/secondary" bands (`widthfac*tstart/tend`, L796/810/825/837)
    that locate the secondary/tertiary/positive events -> depfacsec/sigsec.

The C++ window is the Issue-1 stride-2 + mirror-scan defect (reported 2026-11-02,
`inhouse/docs/tec_issues/`); the in-house port computes the well-posed window
(`inhouse/modshift_page.py` L384-L394: tstart=deviant-min, tend=deviant-max, the
mirror removed).  So the "engine-side" divergence is really: in-house computes
the model-faithful window, C++ (as-is + production) the Issue-1-fabricated one.

Read-only on `inhouse/`, `code/`.  Writes `runs/test/cpp_oracle_engine5_20261114/
window_root_diag5.csv` (+ a short README is updated by hand).
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import re
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "tests", "agent", "parity"))
import cpp_oracle_2tce as oracle  # noqa: E402

BIN = os.path.join(_ROOT, "runs", "_bin", "modshift_dbg")
XMLD = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/data/FITS_files/"
        "TESS/spoc_2min/dv/xml_files/sector_runs/multi-sector/multisector_s0014-s0086")
CACHE = os.path.join(_ROOT, "_mastrace_cache")
OUT = os.path.join(_ROOT, "runs", "cpp_oracle_engine5_20261114")
DVNUM = "00971"

# (tic16, planet, branch, oracle sub-mechanism label from the 11-14 summary)
FIVE = [
    ("0000000102161004", 1, "med", "A: secondary window/argmin (Issue-1 anchor)"),
    ("0000000117262738", 1, "med", "A: secondary window/argmin (sign-flip)"),
    ("0000000021024436", 1, "alt", "B: depfacsec over-stretch (sharpest, 2x)"),
    ("0000000219865888", 1, "alt", "B: depfacsec over-stretch (~4%)"),
    ("0000001200080841", 1, "med", "B: depfacsec over-stretch (~7%)"),
]


def _dvt(tic16: str) -> str:
    """The run's ``_dvt.fits``: ``_mastrace_cache`` first, then the as-is 2tce
    run dir (102161004 anchor), then anywhere under ``runs/`` (bounded)."""
    base = "tess2019199201929-s0014-s0086-%s-%s_dvt.fits" % (tic16, DVNUM)
    cand = os.path.join(CACHE, base)
    if os.path.exists(cand):
        return cand
    asis = os.path.join(_ROOT, "runs", "tec_asis_2tce_20261113",
                        "jobs", "%s_p1_S14-86_2min" % tic16, "spoc-data",
                        "sector-014-086", "dv-time-series", base)
    if os.path.exists(asis):
        return asis
    raise SystemExit("no local DVT for %s (try MAST fetch)" % tic16)


def _xml(tic16: str) -> str:
    for fn in sorted(os.listdir(XMLD)):
        if fn.startswith("tess") and ("-%s-" % tic16) in fn and fn.endswith("_dvr.xml"):
            return os.path.join(XMLD, fn)
    raise SystemExit("no DV XML for %s" % tic16)


def _poolstart(orch: dict) -> tuple[float, float, int] | None:
    """Parse the LAST POOLSTART (main DO_SHIFT pass) tstart/tend from C++
    stderr.  Uses the trailing ``tstart=… tend=…`` pair only (the prlo/seclo
    fields are sometimes negative/nan, so we anchor on the unique tstart/tend
    suffix rather than matching the full line)."""
    tail = "\n".join(orch.get("stderr_tail", []))
    hits = re.findall(r"tstart=(-?[0-9.eE+]+)\s+tend=(-?[0-9.eE+]+)", tail)
    if not hits:
        return None
    ts, te = hits[-1]
    return float(ts), float(te), -1


def one(tic16: str, planet: int, branch: str, note: str) -> dict:
    cfg = oracle.config.load_config(os.path.join(oracle._INHOUSE, "config.yaml"))
    st = cfg.get("stats")
    ih = oracle.inhouse_input(tic16, planet, branch, _xml(tic16), _dvt(tic16), cfg)
    T0, P = ih["T0"], ih["P"]
    ih_m = oracle.inhouse_main_pass(ih, st, T0)
    g, M = ih_m["g"], ih_m["M"]
    # in-house window (days) + well-posed duration; T14 = fitted transit duration
    ih_ts, ih_te = g["tstart"], g["tend"]
    ih_dur = ih_te - ih_ts
    t14 = float(ih["fit"].get("bigT", float("nan")))
    M = ih_m["M"]
    nin_i = float(M.get("nintrans", float("nan")))
    rms_i = float(M.get("rmsmin", float("nan")))
    depsig_i = rms_i / __import__("math").sqrt(nin_i) if nin_i else float("nan")
    sigsec_i = float(M.get("sigsec", float("nan")))
    dfac_i = float(M.get("depfacsec", float("nan")))
    # C++ window (days) via POOLSTART
    cpp_m = oracle.cpp_main_pass(BIN, "/tmp/wrd5", tic16, "main", ih, T0)
    ps = _poolstart(cpp_m)
    if ps:
        cpp_ts, cpp_te, cpp_ndat = ps
        cpp_dur = cpp_te - cpp_ts
    else:
        cpp_ts = cpp_te = cpp_dur = float("nan"); cpp_ndat = -1
    cpp_sigsec = float(cpp_m["out"].get("sec", float("nan")))
    return {
        "tic": tic16, "planet": planet, "branch": branch, "note": note,
        "T14_fit_days": t14,
        "ih_window_days": "%.5g %.5g" % (ih_ts, ih_te),
        "ih_dur_d": ih_dur, "cpp_window_days": None if ps is None
        else "%.5g %.5g" % (cpp_ts, cpp_te),
        "cpp_dur_d": cpp_dur,
        "dur_ratio_cpp_over_ih": cpp_dur / ih_dur if (ih_dur and cpp_dur == cpp_dur) else float("nan"),
        "cpp_dur_over_T14": cpp_dur / t14 if (t14 and cpp_dur == cpp_dur) else float("nan"),
        "ih_dur_over_T14": ih_dur / t14 if t14 else float("nan"),
        "nihtrans_i": nin_i, "depsig_i": depsig_i, "sigsec_i": sigsec_i, "dfacsec_i": dfac_i,
        "sigsec_c": cpp_sigsec,
    }


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    rows = []
    for (t, p, b, n) in FIVE:
        try:
            rows.append(one(t, p, b, n))
        except Exception as ex:  # keep the batch going on a per-TCE failure
            print("ERROR for %s: %s" % (t, ex), flush=True)
    if not rows:
        raise SystemExit("all TCEs failed; see above")
    cols = ["tic", "planet", "branch", "T14_fit_days", "ih_window_days",
            "ih_dur_d", "cpp_window_days", "cpp_dur_d", "dur_ratio_cpp_over_ih",
            "cpp_dur_over_T14", "ih_dur_over_T14", "nihtrans_i", "depsig_i",
            "sigsec_i", "dfacsec_i", "sigsec_c", "note"]
    with open(os.path.join(OUT, "window_root_diag5.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["# Root-cause diagnostic: the transit WINDOW (Issue 1) is the common root of the 5 secondary engine-side TCEs -- cpp_window_root_diag5.py"])
        w.writerow(["# generated: %s" % now])
        w.writerow(["# windows in DAYS (both engines emit tstart/tend in days). ih=in-house (well-posed, model-faithful); cpp=code/modshift.cpp (Issue-1 stride-2+mirror). T14=fitted transit duration (well-posed reference)."])
        w.writerow(["# dur_ratio_cpp_over_ih >1 means the C++ window is WIDER than the in-house -> the C++ fabricated the missing half (Issue 1)."])
        w.writerow(cols)
        for r in rows:
            w.writerow([r["tic"], r["planet"], r["branch"],
                        "%.5g" % r["T14_fit_days"], r["ih_window_days"],
                        "%.5g" % r["ih_dur_d"], r["cpp_window_days"] or "-",
                        "%.5g" % r["cpp_dur_d"] if r["cpp_dur_d"] == r["cpp_dur_d"] else "-",
                        "%.4f" % r["dur_ratio_cpp_over_ih"],
                        "%.3f" % r["cpp_dur_over_T14"],
                        "%.3f" % r["ih_dur_over_T14"],
                        int(r["nihtrans_i"]) if r["nihtrans_i"] == r["nihtrans_i"] else "-",
                        "%.5g" % r["depsig_i"], "%.5g" % r["sigsec_i"],
                        "%.5g" % r["dfacsec_i"], "%.5g" % r["sigsec_c"], r["note"]])
        # console table
        print("tic            T14_d   in-house window(d)   in d    C++ window(d)        C++ d   C++/ih  C++d/T14   sigsec_ih   sigsec_cpp")
        for r in rows:
            print("%-13s %6.4g  [ %12s ] %6.4g  [ %14s ]  %6.4g   %4.2f    %5.2f      %8.4g  %8.4g"
                  % (r["tic"], r["T14_fit_days"],
                     r["ih_window_days"], r["ih_dur_d"],
                     r["cpp_window_days"] or "(n/a)", r["cpp_dur_d"],
                     r["dur_ratio_cpp_over_ih"], r["cpp_dur_over_T14"],
                     r["sigsec_i"], r["sigsec_c"]))
    print("\nartifact: %s/window_root_diag5.csv" % OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
