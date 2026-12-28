#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_dvt7.py -- MAST-fetch the 7 OE value-band straddle DV-TCE flux files.

The 7 OE-only straddle TCEs are not in the decisive (Uniq/HasSec) flip family,
so their federated ``_dvt.fits`` were never downloaded into ``_mastrace_cache``
(the ``tess_phot_<tic>`` subdirs that exist there are empty Nov-5 stubs). The
C++ oracle (Test A: identical in-house input) needs the DVT fluxes to
reconstruct the in-house (t, flux, model), so we fetch them here via the project's
own MAST portal path (``inhouse.tec_products.download_mast``).

The DVT name is the seed DV-XML basename with ``_dvr.xml`` -> ``_dvt.fits``
(deterministic DV number 00971 for the S14-86 2-min run).

Outputs a small manifest CSV (with ``#`` metadata header) under
``runs/test/cpp_oracle_oe7_20261114/`` recording name / local path / size / status.
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__)) + "/../../.."
_ROOT = os.path.abspath(_ROOT)
sys.path.insert(0, _ROOT)

import inhouse.tec_products as tp  # noqa: E402

XMLD = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/data/FITS_files/"
        "TESS/spoc_2min/dv/xml_files/sector_runs/multi-sector/"
        "multisector_s0014-s0086")
CACHE = os.path.join(_ROOT, "_mastrace_cache")
OUT = os.path.join(_ROOT, "runs", "cpp_oracle_oe7_20261114")

# (tic16, planet, flip_branch) -- the 7 OE value-band straddles.
SEVEN = [
    ("0000000155005217", 1, "med"),
    ("0000000219785632", 1, "alt"),
    ("0000000390021939", 2, "alt"),
    ("0000000154927164", 1, "alt"),
    ("0000000164832748", 1, "alt"),
    ("0000000233006700", 1, "alt"),
    ("0000000352284047", 1, "alt"),
]

DVNUM = "00971"


def dvt_name(tic16: str) -> str:
    return "tess2019199201929-s0014-s0086-%s-%s_dvt.fits" % (tic16, DVNUM)


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    rows: list[list] = []
    for tic16, planet, branch in SEVEN:
        name = dvt_name(tic16)
        dest = os.path.join(CACHE, name)
        already = os.path.exists(dest) and os.path.getsize(dest) > 0
        path = dest if already else tp.download_mast(name, CACHE)
        ok = path is not None and os.path.exists(path) and os.path.getsize(path) > 0
        size = os.path.getsize(path) if ok else 0
        rows.append([tic16, planet, branch, name,
                     os.path.join(CACHE, name) if ok else "",
                     size, "ok" if ok else "FAILED"])
        print("%-16s p%d %s  %s  size=%d  %s" %
              (tic16, planet, branch, name, size,
               "ok" if ok else "FAILED"), flush=True)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    with open(os.path.join(OUT, "dvt_fetch_manifest.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["# MAST-fetched DV-TCE flux files for the 7 OE value-band straddles"])
        w.writerow(["# generated: %s  tool: tests/agent/parity/fetch_dvt7.py" % now])
        w.writerow(["# columns: tic, planet, flip_branch, dvt_name, local_path, size_bytes, status"])
        for r in rows:
            w.writerow(r)
    n_ok = sum(1 for r in rows if r[-1] == "ok")
    print("\nFetched %d/%d DVTs into %s" % (n_ok, len(SEVEN), CACHE))
    return 0 if n_ok == len(SEVEN) else 1


if __name__ == "__main__":
    raise SystemExit(main())
