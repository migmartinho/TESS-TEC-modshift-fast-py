#!/usr/bin/env python
"""Re-run the five Tier-1 anomaly rows on the run-level DVT input, 2026-11-08.

The canonical parity inputs for the S14-86 run are the RUN-LEVEL products:
the local run XMLs

    tess2019199201929-s0014-s0086-<tic16>-<num>_dvr.xml

and the matching MAST DVT FITS

    tess2019199201929-s0014-s0086-<tic16>-<num>_dvt.fits

(the run's shell/artifacts in the local library are run-level:
``dv/s14s86_sh/``).  This script, per (tic, planet):

  1. picks the local run XML (the highest-numbered *-s0014-s0086-* XML),
  2. downloads the matching ``_dvt.fits`` run product into
     ``data/dvt_products/<tic16>/`` (cached; ~20-60 MB each),
  3. runs the driver's ``--dvt`` path with that single file + the run XML
     (planet number = the run-XML numbering the page was built from),
  4. writes the page pair as ``dvt_run_<tic16>_p<planet>_{alt,med}.pdf``.

The five rows (the 2026-11-05 no-page audit's Tier-1 divergences):
  0000000417646390 p1   0000000015692883 p1   0000000075878355 p2
  0000000169461816 p1   0000000428251130 p1

Note: 0000000075878355 p2's per-sector DVT products carry only a single
candidate (TCE_1 = the 9.229-d planet) because persector SPOC numbering is
independent of the run numbering; the run product resolves that (TCE_2).
"""

import glob
import os
import re
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
INHOUSE = os.path.join(_ROOT, "inhouse")
WORKDIR = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_2026-11-05")
XMLDIR = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/"
          "data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/"
          "multi-sector/multisector_s0014-s0086")
DVTOUT = os.path.join(_ROOT, "data", "dvt_products")

ROWS = [
    (417646390, 1),
    (15692883, 1),
    (75878355, 2),
    (169461816, 1),
    (428251130, 1),
]


def run_xml(tic16: str) -> str:
    cands = glob.glob(os.path.join(XMLDIR, "tess*-s0014-s0086-%s-*_dvr.xml" % tic16))
    cands = [c for c in cands if re.search(r"-(\d+)_dvr\.xml$", c)]
    cands.sort(key=lambda c: int(re.search(r"-(\d+)_dvr\.xml$", c).group(1)))
    if not cands:
        sys.exit("no run-level XML for %s" % tic16)
    return cands[-1]


def main() -> int:
    sys.path.insert(0, INHOUSE)
    import tec_products  # noqa: PLC0415
    env = dict(os.environ, OMP_NUM_THREADS="4")
    for tic, pn in ROWS:
        tic16 = "%016d" % tic
        xml = run_xml(tic16)
        dvt_name = os.path.basename(xml).replace("_dvr.xml", "_dvt.fits")
        dest = os.path.join(DVTOUT, tic16)
        os.makedirs(dest, exist_ok=True)
        dvt_path = os.path.join(dest, dvt_name)
        if not os.path.exists(dvt_path):
            print("download %s" % dvt_name)
            got = tec_products.download_mast(dvt_name, dest)
            if not got:
                print("  !! download failed")
                continue
            print("  %.1f MB" % (os.path.getsize(got) / 1e6))
        d = os.path.join(WORKDIR, "%s_S14-86_2min" % tic16)
        stem = os.path.join(d, "dvt_run_%s_p%d" % (tic16, pn))
        if os.path.exists(stem + "_alt.pdf"):
            print("skip %s p%d (already done)" % (tic16, pn))
            continue
        cmd = [sys.executable, os.path.join(INHOUSE, "modshift_tess.py"),
               "--dvt", dvt_path, "--dvxml", xml,
               "--tic", tic16, "--planet", str(pn), "-o", stem + "_alt.pdf"]
        print("run  %s p%d" % (tic16, pn))
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=_ROOT, env=env,
                           timeout=3600)
        tail = [l for l in (r.stdout or "").splitlines()[-40:]]
        print("\n".join(tail))
        if r.returncode != 0:
            print("!! exit %d:\n%s" % (r.returncode, (r.stderr or "")[-2500:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
