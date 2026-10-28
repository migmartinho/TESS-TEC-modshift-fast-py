"""Issue-2 evidence + regression: candidate-specific DVT extensions (18269802).

Root cause (2026-10-28): inhouse/dvt_fluxes.py read the DVT extension
TCE_1 for EVERY candidate, whereas code/dvts_bulk_resamp.py builds one
h5d per candidate from TCE_{ii+1}.  For the six-candidate S14-86 target
18269802 p2 this kept 2755 wrong points (10877 vs the chain's 8122) and
used candidate-1's LC_DETREND for candidate-2's '_med' page, pushing the
in-house trapezoid fit into a confused basin (sign-flipped Pri, TAT 4.8
vs the oracle's 1.975).  The fix is dvt_fluxes.make_fluxes(..., planet=)
plus the driver passing --planet; see
decision_inhouse_vs_tec.md §Issue-2 resolution (2026-10-28).

This script asserts, on the staged S14-86 products:

  1. the TCE_1 finite set == 10877 (the old in-house count) and the
     TCE_2 finite set == 8122 == the chain's sesmes validData set
     (set equality);
  2. make_fluxes(..., planet=2) now reproduces the chain's (time, valid)
     grid exactly and its med flux (1 + TCE_2/LC_DETREND) matches the
     chain's tess_dvts lc_med_detrend to < 1e-6;
  3. the residual alt-flux delta (in-house smoothn port vs the chain's
     stored altDetrend) is reported (expected ~0.15-0.2 %: the scoped
     standalone follow-up).

Exits non-zero on any failed assertion.  Skips cleanly (exit 0) if the
staged products are absent (e.g. a fresh checkout without the compute
node's /tmp/opencode tree).

Usage:
    ./.venv/bin/python tests/agent/issue2_candidate_extension_18269802.py
"""
from __future__ import annotations

import os
import sys

import numpy as np
import h5py
from astropy.io import fits

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "inhouse"))

PRODUCTS = "/tmp/opencode/s14_86_strata_products"
DVT = (PRODUCTS
       + "/tess2019199201929-s0014-s0086-0000000018269802-00971_dvt.fits")
XML = (PRODUCTS
       + "/tess2019199201929-s0014-s0086-0000000018269802-00971_dvr.xml")
BASE = ("/tmp/opencode/chain_s14_86_strata/0000000018269802_p2_S14-86_2min/"
        "spocvet/sector14-86/S-1/18269/")
SES = BASE + "tess_sesmes_0000000018269802_02.h5d"
DVTS = BASE + "tess_dvts_0000000018269802_02.h5d"


def _skip(msg: str) -> None:
    print("SKIP: %s" % msg)
    sys.exit(0)


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        print("FAIL: %s" % msg)
        sys.exit(1)
    print("ok  : %s" % msg)


def main() -> None:
    for path, what in ((DVT, "S14-86 dvt product"), (XML, "DV XML"),
                       (SES, "chain sesmes h5d"), (DVTS, "chain dvts h5d")):
        if not os.path.isfile(path):
            _skip("%s not staged (%s)" % (what, path))

    import dvt_fluxes as dvtf
    import modshift_tess as mt

    # --- 1. candidate-extension finite sets vs the chain's validData ---
    h = fits.open(DVT)
    t = np.asarray(h["TCE_1"].data["TIME"], float)
    li1 = np.asarray(h["TCE_1"].data["LC_INIT"], float)
    li2 = np.asarray(h["TCE_2"].data["LC_INIT"], float)
    pdc = np.asarray(h["Statistics"].data["PDCSAP_FLUX"], float)
    h.close()
    fin1 = np.isfinite(t) & np.isfinite(li1) & np.isfinite(pdc)
    fin2 = np.isfinite(t) & np.isfinite(li2) & np.isfinite(pdc)
    with h5py.File(SES, "r") as f:
        ctime = np.asarray(f["time"], float)
        cvalid = np.asarray(f["validData"], bool)
    _assert(int(fin1.sum()) == 10877,
            "TCE_1 finite set = 10877 (the pre-fix in-house count; got %d)"
            % int(fin1.sum()))
    _assert(int(fin2.sum()) == int(cvalid.sum()) == 8122,
            "TCE_2 finite set = chain validData count (8122)")
    _assert(set(map(float, np.round(ctime[cvalid], 4)))
            == set(map(float, np.round(t[fin2], 4))),
            "TCE_2 finite set == chain validData set (set equality)")

    # --- 2. make_fluxes(planet=2) reproduces the chain's grid + med ---
    ep = mt.parse_dvxml(XML, planet_num=2)
    flux = dvtf.make_fluxes(DVT, float(ep["period"]),
                            float(ep["epoch_reduced"]),
                            float(ep["duration_hours"]),
                            resamp=None, dvxml=XML, planet=2)
    t_ih = flux["time"][flux["vd"]]
    med_ih = flux["flux_med"][flux["vd"]]
    _assert(len(t_ih) == int(cvalid.sum()),
            "make_fluxes(planet=2) valid count == chain (got %d)" % len(t_ih))
    _assert(bool(np.allclose(t_ih, ctime[cvalid], atol=1e-6)),
            "make_fluxes(planet=2) time grid == chain grid")
    with h5py.File(DVTS, "r") as f:
        med_ch = np.asarray(f["lc_med_detrend"], float) + 1.0
    med_ch = med_ch[cvalid]
    _assert(float(np.max(np.abs(med_ih - med_ch))) < 1e-6,
            "med flux (1+TCE_2/LC_DETREND) == chain lc_med_detrend (<1e-6)")

    # --- 3. report the residual alt delta (the scoped smoothn follow-up) ---
    with h5py.File(SES, "r") as f:
        alt_ch = np.asarray(f["altDetrend"], float)
    alt_ch = alt_ch[cvalid]
    alt_ih = flux["flux_alt"][flux["vd"]]
    P, E = float(ep["period"]), float(ep["epoch_reduced"])
    d = np.abs((t_ih - E) % P)
    d = np.minimum(d, P - d) / P
    half_ph = float(ep["duration_hours"]) / 48.0 / P
    m = d < half_ph
    di_it = np.abs(alt_ih[m] - alt_ch[m])
    print("note: residual alt delta (smoothn port; standalone follow-up):"
          " median in-transit |dev| = %.3f ppm  (n=%d)"
          % (float(np.median(di_it)) * 1e6, int(m.sum())))
    print("PASS: Issue-2 candidate-extension evidence holds on 18269802 p2")


if __name__ == "__main__":
    main()
