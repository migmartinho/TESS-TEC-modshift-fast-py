#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cpp_oracle_oe7.py -- C++-engine oracle on the **Odd-Even (sigoe)** statistic
for the 7 OE value-band straddle TCEs.

Why a separate driver
---------------------
``cpp_oracle_2tce.py`` (the general oracle already committed and cert-ed on the
5 engine-side TCEs) emits pri/sec/ter/pos/fa1/fa2/fred but does **not** print a
``sigoe`` comparison row. All 7 value-band straddles are **OE** flips, so we
reuse its heavy machinery verbatim (in-house input reconstruction, the
identical-input C++ main-pass invocation, and the production attribution) and
add the one missing statistic: the odd/even significance.

Test semantics (identical in-house input to BOTH engines, main pass):
  * Test A (engine fidelity): in-house engine sigoe  (this commit, ``ms._oe``)
                               vs C++ ground-truth sigoe (``out["oe"]``).
                               Both on the SAME reconstructed input -> pure
                                       in-house-vs-C++ engine comparison.
  * Test B (attribution):     C++ sigoe vs in-house 2026-11-08 port sigoe
                               (the authoritative flip-table value) vs
                               TEV/MIT production ``…_odd_evn``.

  PROVENANCE   : C++ =~ in-house (engine faithful); PRODUCTION is the outlier
                 (production's page came from a different input/state).
  ENGINE-SIDE  : C++ =~ production; the IN-HOUSE port sigoe is the outlier
                 (a genuine port ``_oe`` transcription gap vs the C++ ground truth).
  BORDERLINE   : all three within ~7 % (a threshold straddle inside tolerance).

Read-only on inhouse/ and code/.  Artifacts (``#``-header'd CSVs) go under
``runs/test/cpp_oracle_oe7_20261114/``.
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import sys
from typing import Any

_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _DIR)
import cpp_oracle_2tce as oracle  # noqa: E402  (imports config/ms/dvtf too)

# the 7 OE value-band straddles: (tic16, planet, flip_branch)
SEVEN: list[tuple[str, int, str]] = [
    ("0000000155005217", 1, "med"),
    ("0000000219785632", 1, "alt"),
    ("0000000390021939", 2, "alt"),
    ("0000000154927164", 1, "alt"),
    ("0000000164832748", 1, "alt"),
    ("0000000233006700", 1, "alt"),
    ("0000000352284047", 1, "alt"),
]

XMLD = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/data/FITS_files/"
        "TESS/spoc_2min/dv/xml_files/sector_runs/multi-sector/"
        "multisector_s0014-s0086")
CACHE = os.path.join(oracle._ROOT, "_mastrace_cache")
OUTDIR = os.path.join(oracle._ROOT, "runs", "cpp_oracle_oe7_20261114")
DVNUM = "00971"


def _dvt(tic16: str) -> str:
    return os.path.join(CACHE,
                        "tess2019199201929-s0014-s0086-%s-%s_dvt.fits"
                        % (tic16, DVNUM))


def _xml(tic16: str) -> str:
    d = os.path.join(XMLD)
    for fn in sorted(os.listdir(d)):
        if fn.startswith("tess") and ("-%s-" % tic16) in fn and \
                fn.endswith("_dvr.xml"):
            return os.path.join(d, fn)
    raise SystemExit("no DV XML for %s" % tic16)


def _rel(a: float, b: float) -> float:
    denom = max(abs(a), abs(b), 1e-300)
    return (b - a) / denom


def one(tic16: str, planet: int, variant: str, binary: str,
        scratch: str, prod_csv: str) -> dict[str, Any]:
    cfg = oracle.config.load_config(os.path.join(oracle._INHOUSE, "config.yaml"))
    st = cfg.get("stats")
    ih = oracle.inhouse_input(tic16, planet, variant, _xml(tic16),
                              _dvt(tic16), cfg)
    T0 = ih["T0"]
    # in-house main pass + live OE (this commit, identical input)
    ih_m = oracle.inhouse_main_pass(ih, st, T0)
    g = ih_m["g"]
    Oe = oracle.ms._oe(g["t"], g["flux_rel"], g["model_rel"], g, st)
    ih_live_oe = float(Oe.get("sigoe", float("nan")))
    ih_oe_na = bool(Oe.get("sigoe_na", False))
    # C++ ground truth (identical in-house input)
    cpp_m = oracle.cpp_main_pass(binary, scratch, tic16, "main", ih, T0)
    cpp_oe = float(cpp_m["out"].get("oe", float("nan")))
    # in-house authoritative port value (the 2026-11-08 flip-table sigoe)
    ref = oracle.ih1108_stats(tic16, planet, variant)
    ih_1108_oe = float(ref.get("sigoe", float("nan"))) if ref else float("nan")
    # production odd-even
    prod = oracle.load_prod_row(prod_csv, int(tic16), planet)
    prod_oe = float(prod.get("%s_odd_evn" % variant, float("nan"))) \
        if prod else float("nan")

    ra = _rel(ih_live_oe, cpp_oe) if ih_live_oe == ih_live_oe and \
        cpp_oe == cpp_oe else float("nan")
    rc_1108 = _rel(cpp_oe, ih_1108_oe) if ih_1108_oe == ih_1108_oe \
        else float("nan")
    rc_prod = _rel(cpp_oe, prod_oe) if prod_oe == prod_oe else float("nan")

    # classify by the relative ordering / proximity of {inh, cpp, prod}.
    def close(x: float, y: float, tol: float) -> bool:
        return x == x and y == y and abs(_rel(x, y)) <= tol

    all_three = (close(ih_live_oe, cpp_oe, 0.005) and
                 close(ih_live_oe, prod_oe, 0.005))
    if all_three:
        bucket = "BORDERLINE"   # in-house =~ C++ =~ production (sub-0.5%);
        # a pure threshold straddle at the deployed 2.8/4.0 OE line
    elif close(ih_live_oe, cpp_oe, 0.07):
        bucket = "PROVENANCE"   # engine faithful; PRODUCTION is the outlier
    elif (close(cpp_oe, prod_oe, 0.07) and
          not close(ih_live_oe, cpp_oe, 0.07)):
        bucket = "ENGINE-SIDE"  # C++ tracks production; in-house is the outlier
    else:
        # nearest-of-the-two anchors wins; fall back to which pair is tighter
        bucket = "PROVENANCE" if abs(rc_1108) < abs(rc_prod) else "ENGINE-SIDE"

    return {
        "tic": tic16, "planet": planet, "variant": variant, "bucket": bucket,
        "ih_live": ih_live_oe, "ih_1108": ih_1108_oe, "cpp": cpp_oe,
        "prod": prod_oe, "ih_oe_na": ih_oe_na,
        "reldiff_inhouse_vs_cpp": ra,
        "reldiff_cpp_vs_1108": rc_1108,
        "reldiff_cpp_vs_prod": rc_prod,
    }


def main() -> int:
    ap = oracle.argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.path.join(oracle._ROOT,
                    "runs", "_bin", "modshift_dbg"))
    ap.add_argument("--scratch", default="/tmp/cpp_oracle_oe7")
    ap.add_argument("--prod-csv", default=os.path.join(
        oracle._ROOT, "runs", "relerror_1k_tevmit_20261109",
        "tecprod_1k_stats_fullprec.csv"))
    args = ap.parse_args()

    os.makedirs(OUTDIR, exist_ok=True)
    rows = []
    for tic16, planet, variant in SEVEN:
        if not os.path.exists(_dvt(tic16)):
            print("SKIP %s (no DVT on disk)" % tic16, flush=True)
            continue
        r = one(tic16, planet, variant, args.binary, args.scratch,
                args.prod_csv)
        rows.append(r)
        print("%s p%d %-3s  bucket=%s" % (tic16, planet, variant,
                                          r["bucket"]), flush=True)
        print("     inhouse(live)=%9.4g  inhouse(1108)=%9.4g  C++=%9.4g  "
              "production=%9.4g" % (r["ih_live"], r["ih_1108"], r["cpp"],
                                   r["prod"]), flush=True)
        print("     rel(inh,cpp)=%.3f  rel(cpp,1108)=%.3f  rel(cpp,prod)=%.3f"
              % (r["reldiff_inhouse_vs_cpp"], r["reldiff_cpp_vs_1108"],
                 r["reldiff_cpp_vs_prod"]), flush=True)

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    # per-TCE CSV
    for r in rows:
        with open(os.path.join(OUTDIR, "cpp_oracle_oe_%s_p%d_%s.csv"
                               % (r["tic"], r["planet"], r["variant"])),
                  "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["# C++-engine oracle on the Odd-Even (sigoe) statistic "
                        "-- tests/agent/parity/cpp_oracle_oe7.py"])
            w.writerow(["# TCE: TIC %s p%d variant %s (S14-86 2-min TCE); "
                        "OE value-band straddle" %
                        (r["tic"], r["planet"], r["variant"])])
            w.writerow(["# generated: %s" % now])
            w.writerow(["# inhouse = inhouse/modshift_page engine _oe, this "
                        "commit; cpp = tests/agent/modshift_dbg.cpp (code/"
                        "modshift.cpp OE()); both on identical in-house input"])
            w.writerow(["quant", "inhouse", "cpp", "inhouse_vs_cpp_reldiff",
                        "production", "cpp_vs_production_reldiff"])
            _rd_prod = r["reldiff_cpp_vs_prod"]
            w.writerow(["sigoe (odd-even)",
                        "%.6g" % r["ih_live"] if r["ih_live"] == r["ih_live"] else "-",
                        "%.6g" % r["cpp"] if r["cpp"] == r["cpp"] else "-",
                        "%.3e" % r["reldiff_inhouse_vs_cpp"]
                        if r["reldiff_inhouse_vs_cpp"]
                        == r["reldiff_inhouse_vs_cpp"] else "-",
                        "%.6g" % r["prod"] if r["prod"] == r["prod"] else "-",
                        "%.3e" % _rd_prod if _rd_prod == _rd_prod else "-"])
            w.writerow(["sigoe_na (parity sub-folding not computable)",
                        str(r["ih_oe_na"]), "-", "-", "-", "-"])
    # family summary CSV
    with open(os.path.join(OUTDIR, "oe7_summary.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["# OE (odd-even) value-band straddles -- "
                    "C++-engine oracle (sigoe) -- 2026-11-14"])
        w.writerow(["# generated: %s  tool: tests/agent/parity/cpp_oracle_oe7.py"
                    % now])
        w.writerow(["# in_house = 11-08 port sigoe (flip-table); inhouse_live "
                    "= this commit _oe; c++ = code/modshift.cpp ground truth; "
                    "production = TEV/MIT …_odd_evn; all sigoe on identical "
                    "in-house input (Test A) / production (Test B)"])
        w.writerow(["tic", "planet", "branch", "bucket", "in_house_1108",
                    "inhouse_live", "cpp", "production",
                    "reldiff_inhouse_live_vs_cpp", "reldiff_cpp_vs_1108",
                    "reldiff_cpp_vs_prod"])
        for r in rows:
            w.writerow([r["tic"], r["planet"], r["variant"], r["bucket"],
                        "%.6g" % r["ih_1108"] if r["ih_1108"] == r["ih_1108"] else "-",
                        "%.6g" % r["ih_live"] if r["ih_live"] == r["ih_live"] else "-",
                        "%.6g" % r["cpp"] if r["cpp"] == r["cpp"] else "-",
                        "%.6g" % r["prod"] if r["prod"] == r["prod"] else "-",
                        "%.4f" % r["reldiff_inhouse_vs_cpp"],
                        "%.4f" % r["reldiff_cpp_vs_1108"],
                        "%.4f" % r["reldiff_cpp_vs_prod"]])
    print("\nartifact: %s/oe7_summary.csv" % OUTDIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
