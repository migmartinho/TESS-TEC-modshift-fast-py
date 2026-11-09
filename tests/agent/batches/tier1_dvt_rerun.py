#!/usr/bin/env python
"""Re-run the remaining Tier-1 no-page rows on the canonical --dvt path.

Context (2026-11-08): the 2026-11-05 1k batch ran local_only, so 957/968
TCEs consumed the LC fallback (raw 2-min PDCSAP) instead of the parity
inputs (SPOC DVT FITS + DV XML).  The five STRONG Tier-1 rows all recovered
on the run-level DVT products (see dvt_retest_runlevel.py).  This script
extends the same re-run to the other 55 Tier-1 no-page rows (4 MARGINAL +
51 NO-SIGNAL per nopage_audit_20261108.csv) to establish how many of the
Tier-1 "flat" rows are an input-class artifact vs genuine no-signal once
the parity conditioning is applied.

Per row (tic, planet):
  1. local run XML = highest-numbered tess*-s0014-s0086-<tic>-*_dvr.xml
  2. run DVT = same name with _dvt.fits, downloaded from MAST into a TEMP
     area (/tmp/oc_msaragoc/dvt_tmp) and removed after use — DVT products
     are NOT stored permanently on disk
  3. driver --dvt path -> dvt_run_<tic>_p<planet>_{alt,med} pages
  4. recorded: paged (per flux), depth, sigpri -> tier1_dvt_rerun CSV

No fallback: if a run DVT cannot be produced for a row, the row is
recorded with an error and NOT run on a light-curve substitute (policy:
DVT FITS + DV XML are the only accepted inputs).

Rows whose page already exists (the 5 already retested) are skipped.
Kept modest: 3 concurrent driver runs x 6 threads (<< 10 % headroom rule).
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
INHOUSE = os.path.join(_ROOT, "inhouse")
RUN = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_2026-11-05")
AUDIT = os.path.join(RUN, "nopage_audit_20261108.csv")
XMLDIR = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/"
          "data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/"
          "multi-sector/multisector_s0014-s0086")
DVT_TMP = "/tmp/oc_msaragoc/dvt_tmp"   # temp area only; NEVER persist DVTs
OUT_CSV = os.path.join(RUN, "tier1_dvt_rerun_20261108.csv")
N_WORKERS = 3
THREADS = "6"


def rows() -> list[dict]:
    out = []
    for r in csv.DictReader(open(AUDIT)):
        if (r["set"].strip() == "Tier 1" and r["class"].strip() != "STRONG"):
            out.append(r)
    return out


def run_xml(tic16: str) -> str | None:
    cands = glob.glob(os.path.join(XMLDIR, "tess*-s0014-s0086-%s-*_dvr.xml"
                                   % tic16))
    cands = [c for c in cands if re.search(r"-(\d+)_dvr\.xml$", c)]
    if not cands:
        return None
    return sorted(cands, key=lambda c: int(re.search(r"-(\d+)_dvr\.xml$", c).group(1)))[-1]


def ensure_dvt(tic16: str, xml: str) -> str | None:
    name = os.path.basename(xml).replace("_dvr.xml", "_dvt.fits")
    dest = os.path.join(DVT_TMP, tic16)
    os.makedirs(dest, exist_ok=True)
    path = os.path.join(dest, name)
    if os.path.exists(path):
        return path
    sys.path.insert(0, INHOUSE)
    import tec_products  # noqa: PLC0415
    got = tec_products.download_mast(name, dest)
    return got


def cleanup_dvt(dfit: str | None) -> None:
    """Remove the temporary DVT file (best-effort; a concurrent worker using
    the same target re-downloads if it races us — the file is never kept)."""
    if not dfit or not os.path.exists(dfit):
        return
    try:
        if time.time() - os.path.getmtime(dfit) < 30:
            return  # likely still in use; a later path removes it
        os.remove(dfit)
        parent = os.path.dirname(dfit)
        for d in (parent, DVT_TMP):
            if d and os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
    except OSError:
        pass


def stat_of(stem: str, which: str) -> dict:
    f = stem + "_" + which + ".stats.json"
    d = {"paged": False, "depth_ppm": None, "sigpri": None}
    try:
        s = json.load(open(f))
    except Exception:
        return d
    d["paged"] = True
    try:
        d["depth_ppm"] = s["fit"]["depth_ppm"]
        d["sigpri"] = s["stats"]["sigpri"]
    except Exception:
        pass
    return d


def work(r: dict) -> dict:
    tic16 = r["tic"].rjust(16, "0")
    pn = int(r["planet"])
    d = os.path.join(RUN, "%s_S14-86_2min" % tic16)
    stem = os.path.join(d, "dvt_run_%s_p%d" % (tic16, pn))
    res = {"tic": tic16, "planet": pn, "class_audit": r["class"],
           "spoc_depth_ppm": r["spoc_depth_ppm"],
           "spoc_ntrans": r["spoc_ntrans"],
           "run_xml": None, "dvt": None}
    xml = run_xml(tic16)
    if not xml:
        res["error"] = "no local run XML"
        return res
    res["run_xml"] = os.path.basename(xml)
    dvt_name = os.path.basename(xml).replace("_dvr.xml", "_dvt.fits")
    if os.path.exists(stem + "_alt.pdf"):
        res.update({"status": "cached", "dvt": dvt_name})
        return res                       # finished already: no DVT download needed
    dfit = None
    try:
        dfit = ensure_dvt(tic16, xml)
        if not dfit:
            res["error"] = ("DVT unavailable (no fallback to LC inputs): "
                            + dvt_name)
            return res
        res["dvt"] = dvt_name
        env = dict(os.environ, **{"OMP_NUM_THREADS": THREADS,
                                  "OPENBLAS_NUM_THREADS": THREADS,
                                  "MKL_NUM_THREADS": THREADS})
        p = subprocess.run(
            [sys.executable, os.path.join(INHOUSE, "modshift_tess.py"),
             "--dvt", dfit, "--dvxml", xml, "--tic", tic16,
             "--planet", str(pn), "-o", stem + "_alt.pdf"],
            capture_output=True, text=True, cwd=_ROOT, env=env, timeout=3600)
        if p.returncode != 0 and not os.path.exists(stem + "_alt.pdf"):
            tail = (p.stderr or p.stdout or "").strip().splitlines()
            res["error"] = tail[-1] if tail else "driver exit %d" % p.returncode
            return res
        a, m = stat_of(stem, "alt"), stat_of(stem, "med")
        res.update({"alt_paged": a["paged"], "alt_depth_ppm": a["depth_ppm"],
                    "alt_sigpri": a["sigpri"], "med_paged": m["paged"],
                    "med_depth_ppm": m["depth_ppm"], "med_sigpri": m["sigpri"]})
        res["status"] = "ok" if (a["paged"] or m["paged"]) else "flat"
    finally:
        cleanup_dvt(dfit)
    return res


def main() -> int:
    todo = rows()
    print("rows: %d (Tier-1 non-STRONG no-page)" % len(todo))
    print("DVT temp area: %s (files removed after use; never persisted)" % DVT_TMP)
    fields = ["tic", "planet", "class_audit", "spoc_depth_ppm", "spoc_ntrans",
              "run_xml", "dvt", "status", "error", "alt_paged", "alt_depth_ppm",
              "alt_sigpri", "med_paged", "med_depth_ppm", "med_sigpri"]
    with open(OUT_CSV, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        with ThreadPoolExecutor(max_workers=N_WORKERS) as ex:
            for res in ex.map(work, todo):
                w.writerow(res)
                fh.flush()
                extra = ""
                if res.get("alt_depth_ppm") is not None:
                    extra = ("  alt=%.1f ppm sigpri=%s | med=%.1f ppm sigpri=%s"
                             % (res["alt_depth_ppm"], res.get("alt_sigpri"),
                                (res["med_depth_ppm"] if res["med_depth_ppm"]
                                 is not None else float("nan")),
                                res.get("med_sigpri")))
                elif res.get("error"):
                    extra = "  " + res["error"]
                print("%s p%-2d %-12s spoc=%-8s -> %s%s" % (
                    res["tic"].lstrip("0") or "0", res["planet"],
                    res["class_audit"], res["spoc_depth_ppm"],
                    res.get("status", "?"), extra), flush=True)
    # Final sweep: whatever survived per-row cleanup goes now (no DVT
    # product may remain on disk; results stay under runs/).
    for root, _dirs, files in os.walk(DVT_TMP):
        for f in files:
            try:
                os.remove(os.path.join(root, f))
            except OSError:
                pass
    with open(OUT_CSV) as fh:
        n_paged = sum(1 for l in csv.DictReader(fh)
                      if l.get("alt_paged") == "True"
                      or l.get("med_paged") == "True")
    print("done: %s (paged rows: %d)" % (OUT_CSV, n_paged))
    return 0


if __name__ == "__main__":
    sys.exit(main())
