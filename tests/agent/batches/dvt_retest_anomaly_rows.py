#!/usr/bin/env python
"""Re-run the four remaining Tier-1 anomaly rows on the --dvt (TEC-equivalent
conditioning) path, 2026-11-08.

417646390 p1 already done (alt 7568.6 ppm sigpri 228 / med 7428.9 ppm
sigpri 216, both paged) -- this script covers:
  15692883 p1   75878355 p2   169461816 p1   428251130 p1

Per row: read the federated sector list from the job's lc_fallback_*.npy
filename (the ground truth of what sectors the batch used), ensure the
SPOC DVT FITS products for those sectors are downloaded (MAST, ~4 MB each,
cached under data/dvt_products/<tic16>/), then run the driver's --dvt path
with a distinct dvt_retest_... output stem so the original lc_fallback
artifacts stay untouched.  Results (fit depth, sigpri, page-or-verdict)
are printed per row and appended to dvt_retest_results.txt next to the
job dirs.
"""

from __future__ import annotations

import glob
import os
import re
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
INHOUSE = os.path.join(_ROOT, "inhouse")
WORKDIR = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_2026-11-05")
XML_GLOB = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/"
            "data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/"
            "multi-sector/multisector_s0014-s0086")
DVT_DIR = os.path.join(_ROOT, "data", "dvt_products")

ROWS = [
    (15692883, 1),
    (75878355, 2),
    (169461816, 1),
    (428251130, 1),
]


def sectors_for(tic: int) -> list[int]:
    d = "%s/%016d_S14-86_2min" % (WORKDIR, tic)
    npy = glob.glob(os.path.join(d, "lc_fallback_*.npy"))[0]
    m = re.search(r"_(\d{4}(?:-\d{4})*)\.npy$", npy)
    return [int(x) for x in m.group(1).split("-")]


def ensure_dvt(tic16: str, sectors: list[int]) -> list[str]:
    sys.path.insert(0, INHOUSE)
    import tec_products  # noqa: PLC0415
    dest_dir = os.path.join(DVT_DIR, tic16)
    os.makedirs(dest_dir, exist_ok=True)
    fits: list[str] = []
    for s in sorted(sectors):
        found = None
        try:
            found = tec_products.mast_find_product(
                tic16, "dvt.fits", sector=s, require_run=False)
        except Exception:
            found = None
        if isinstance(found, (list, tuple)):
            found = found[0]
        if not found:
            raise SystemExit("%s sector %d: no DVT product found" % (tic16, s))
        name = os.path.basename(found)
        path = os.path.join(dest_dir, name)
        if not os.path.exists(path):
            got = tec_products.download_mast(found, dest_dir)
            print("  sector %d: downloaded %s (%.1f MB)"
                  % (s, name, os.path.getsize(got) / 1e6))
        fits.append(path)
    return fits


def main() -> int:
    report = os.path.join(WORKDIR, "dvt_retest_results.txt")
    env = dict(os.environ, OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2",
               MKL_NUM_THREADS="2")
    with open(report, "a") as fh:
        fh.write("\n===== dvt_retest (TEC-equivalent conditioning), "
                 "2026-11-08 =====\n")
    for tic, planet in ROWS:
        tic16 = "%016d" % tic
        d = "%s/%016d_S14-86_2min" % (WORKDIR, tic)
        print("=" * 76)
        print("TIC %s p%d" % (tic16, planet))
        sectors = sectors_for(tic)
        print("  sectors: %s" % sectors)
        fits = ensure_dvt(tic16, sectors)
        xmls = sorted(glob.glob(os.path.join(
            XML_GLOB, "*%s*_dvr.xml" % tic16)))
        if not xmls:
            print("  !! no dvr.xml found; skipping")
            continue
        stem = os.path.join(
            d, "dvt_retest_%s_p%d_alt.pdf" % (tic16, planet))
        if os.path.exists(stem.replace("_alt.pdf", "_alt.stats.json")):
            print("  already done (%s); skipping" % stem)
            continue
        cmd = [os.path.join(_ROOT, ".venv", "bin", "python"),
               os.path.join(INHOUSE, "modshift_tess.py"),
               *["--dvt", *fits], "--dvxml", xmls[0],
               "--tic", str(tic), "--planet", str(planet),
               "-o", stem]
        p = subprocess.run(cmd, capture_output=True, text=True, env=env)
        out = (p.stdout or "") + (p.stderr or "")
        # keep the per-page summary lines
        keep = [ln for ln in out.splitlines()
                if any(k in ln for k in
                       ("page 1", "page 2", "depth", "sigpri", "Wrote",
                        "ValueError", "no in-transit", "flags"))]
        print("\n".join("  %s" % ln for ln in keep))
        with open(report, "a") as fh:
            fh.write("TIC %s p%d\n%s\n" % (tic16, planet, "\n".join(keep)))
        if p.returncode != 0:
            print("  !! driver exit %d" % p.returncode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
