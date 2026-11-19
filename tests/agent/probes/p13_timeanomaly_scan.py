"""P1.3 probe: does any S14-86 dvt.fits carry the time anomalies that
code/dvts_bulk_resamp.py L98-104 NULLs out before resampling?

Chain logic (dvts_resamp):
    idx    = finite(TIME) & finite(LC_INIT) & finite(PDCSAP_FLUX)
    minGd  = min(TIME[idx])
    idx    = TIME < minGd - 30.0          # these rows -> NaN (invalid group)
The in-house _resamp_dvts has NO such pre-trim; if any row of the input
falls more than 30 d before the earliest valid time, the in-house grid
keeps it and the chain drops it -- a point-set divergence for that TCE.

Scans all S0014-S0086 dvt files in _mastrace_cache (TCE_1 extension) and
reports per-file: n rows, min valid time, count of rows < minGd-30 (finite
time), and the smallest finite time overall (to spot unreduced/epoch
anomalies).
"""
from __future__ import annotations

import glob
import os
import sys

import numpy as np
from astropy.io import fits

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..",
                                   ".."))
PATTERN = os.path.join(ROOT, "_mastrace_cache", "*-s0014-s0086-*_dvt.fits")


def main() -> int:
    files = sorted(glob.glob(PATTERN))
    print("files: %d" % len(files))
    hits = 0
    for path in files:
        with fits.open(path) as h:
            t = np.asarray(h["TCE_1"].data["TIME"], float)
            li = np.asarray(h["TCE_1"].data["LC_INIT"], float)
            p = np.asarray(h["STATISTICS"].data["PDCSAP_FLUX"], float)
        valid = np.isfinite(t) & np.isfinite(li) & np.isfinite(p)
        if not valid.any():
            print("NO-VALID", os.path.basename(path))
            continue
        minGd = float(np.min(t[valid]))
        anom_all = np.nonzero(np.isfinite(t) & (t < minGd - 30.0))[0]
        n_anom = int(len(anom_all))
        fin = t[np.isfinite(t)]
        m = os.path.basename(path)
        if n_anom:
            hits += 1
        print("%-70s n=%8d  minGd=%.4f  rows<minGd-30d=%d  fin_min=%.4f  fin_max=%.4f"
              % (m, len(t), minGd, n_anom, float(np.min(fin)), float(np.max(fin))))
    print("files with chain-time-anomalies: %d / %d" % (hits, len(files)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
