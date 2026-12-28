#!/usr/bin/env python
"""Full 1000-row (968 TCE) S14-86 parity run on DVT-FITS+DV-XML inputs only.

Policy enforced by construction (2026-11-08, user directive):
  1. NEVER fall back to LC inputs: every job runs the driver's --dvt path
     (TEC-equivalent conditioning).  A row whose run DVT product cannot be
     obtained is recorded as an error — it is NOT run on a light-curve
     substitute.
  2. DVT products are downloaded TEMPORARILY (/tmp/oc_msaragoc/dvt1k) and
     removed as each TCE's planets complete (plus a final sweep).  Nothing
     DVT-class is persisted on disk.

Run inputs (per TCE, shared across its planets):
  * run  XML : highest-numbered local tess*-s0014-s0086-<tic>-*_dvr.xml
               (the run XML both pipelines consume)
  * run DVT : same basename with _dvt.fits, fetched from MAST (2 retries);
               on miss the next-lower-numbered run XML's DVT is tried
Outputs: runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/per-target-results/
         <tic16>_S14-86_2min/dvt_<tic16>_p<pn>_{alt,med}.{pdf,stats.json}
         + dvt_..._timing.json

Workers: 10 concurrent jobs x 6 BLAS threads = 60 of 72 cores (>=10 %
headroom, per AGENTS.md).  Job wall timeout 7200 s, one retry after a hard
fail (flat/paged verdicts end the row immediately).
Classification: driver exit 0 + alt page = "paged"; the flat verdict
families ("flat/zero-depth model: no in-transit signal", and
"no in-transit points for the fitted trapezoid" — the C++ reference
returns an all-zero stat row in both cases) = "flat"; anything else =
"error" (e.g. DVT unavailable, TCE extension missing).
Reporting: per-row CSV (incremental) + summary JSON with wall time, total
download time, total driver compute time, and the per-sampled_set (tier)
cross-check.
"""

from __future__ import annotations

import csv
import glob
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
INHOUSE = os.path.join(_ROOT, "inhouse")
SAMPLE = os.path.join(_ROOT, "data",
                      "tess-spoc-2min-tces_sample-1k_uniform-sampling-250-"
                      "per-set_11-3-2026_1517.csv")
XMLDIR = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/"
          "data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/"
          "multi-sector/multisector_s0014-s0086")
WORKDIR = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
DTMP = "/tmp/oc_msaragoc/dvt1k"
OUT_CSV = os.path.join(WORKDIR, "onek_dvt_results_20261108.csv")
SUMMARY = os.path.join(WORKDIR, "onek_dvt_summary_20261108.json")

N_WORKERS = 10                          # 10 x 6 threads = 60/72 cores
THREADS = "6"
JOB_TIMEOUT_S = 7200
DL_RETRIES = 2
JOB_RETRIES = 1                         # one extra attempt after a hard fail

_cache: dict[str, tuple[str | None, str | None]] = {}
_cache_lock = threading.Lock()
_dl_seconds: dict[str, float] = {}      # tic16 -> real seconds of MAST fetch
_lock_d = threading.Lock()
_tic_planets: dict[str, int] = {}
_tic_lock = threading.Lock()
_start = 0.0


def rows() -> list[dict]:
    txt = open(SAMPLE).read()
    lines = [l for l in txt.splitlines() if not l.lstrip().startswith("#")]
    return [r for r in csv.DictReader(io.StringIO("\n".join(lines)))
            if (r.get("sector_run") or "").strip().replace("–", "-")
            in ("14-86",)]


def run_xmls(tic16: str) -> list[str]:
    cands = [c for c in glob.glob(
        os.path.join(XMLDIR, "tess*-s0014-s0086-%s-*_dvr.xml" % tic16))
        if re.search(r"-(\d+)_dvr\.xml$", c)]
    cands.sort(key=lambda c: int(re.search(r"-(\d+)_dvr\.xml$", c).group(1)))
    return cands


def resolve_inputs(tic16: str) -> tuple[str | None, str | None]:
    """(dvt_path, error) — temp DVT, shared by the TCE's planets."""
    with _cache_lock:
        if tic16 in _cache:
            return _cache[tic16]
    xmls = run_xmls(tic16)
    if not xmls:
        _cache[tic16] = (None, "no local run XML")
        return _cache[tic16]
    sys.path.insert(0, INHOUSE)
    import tec_products  # noqa: PLC0415
    last_err = "dvt download failed"
    t0 = time.perf_counter()
    for xml in reversed(xmls):            # highest run number first
        name = os.path.basename(xml).replace("_dvr.xml", "_dvt.fits")
        dest = os.path.join(DTMP, tic16)
        os.makedirs(dest, exist_ok=True)
        path = os.path.join(dest, name)
        if not os.path.exists(path):
            got = None
            for _ in range(DL_RETRIES):
                try:
                    got = tec_products.download_mast(name, dest)
                except Exception:
                    got = None
                if got:
                    break
            if not got:
                last_err = "MAST 404/timeout: %s" % name
                continue
        with _lock_d:
            _dl_seconds[tic16] = time.perf_counter() - t0
        _cache[tic16] = (path, None)
        return _cache[tic16]
    _cache[tic16] = (None, last_err)
    return _cache[tic16]


def stat_of(path: str) -> tuple[float | None, float | None]:
    try:
        d = json.load(open(path))
        return d["fit"]["depth_ppm"], d["stats"]["sigpri"]
    except Exception:
        return None, None


def _classify(r: subprocess.CompletedProcess, alt_pdf: str) -> str:
    if r.returncode == 0 and os.path.exists(alt_pdf):
        return "paged"
    blob = ((r.stdout or "") + (r.stderr or "")).lower()
    if ("no in-transit signal" in blob or "flat/zero-depth" in blob
            or "no in-transit points" in blob):
        return "flat"
    return "error"


def _remove_tic_dvt(tic16: str) -> None:
    d = os.path.join(DTMP, tic16)
    if not os.path.isdir(d):
        return
    for f in os.listdir(d):
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass
    try:
        os.rmdir(d)
    except OSError:
        pass


def finish_tic(res: dict) -> dict:
    tic16 = res["tic"]
    with _tic_lock:
        _tic_planets[tic16] = _tic_planets.get(tic16, 1) - 1
        due = _tic_planets[tic16] <= 0
    if due:
        _remove_tic_dvt(tic16)
    print("%s p%-2d %-22s -> %-6s%s" % (
        res["tic"].lstrip("0") or "0", res["planet"], res["sampled_set"],
        res["status"],
        ("  alt=%.1f/%s med=%.1f/%s" % (res["alt_depth_ppm"],
         res["alt_sigpri"], res["med_depth_ppm"], res["med_sigpri"]))
        if res["alt_depth_ppm"] is not None else ("  " + (res["error"] or ""))),
        flush=True)
    return res


def work(r: dict) -> dict:
    tic16 = r["target_id"].rjust(16, "0")
    pn = int(r["tce_plnt_num"])
    outdir = os.path.join(WORKDIR, "per-target-results",
                          "%s_S14-86_2min" % tic16)
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.join(outdir, "dvt_%s_p%d" % (tic16, pn))
    res = {"tic": tic16, "planet": pn, "sampled_set": r["sampled_set"],
           "status": None, "alt_depth_ppm": None, "alt_sigpri": None,
           "med_depth_ppm": None, "med_sigpri": None, "compute_s": None,
           "tic_download_s": _dl_seconds.get(tic16), "error": None}
    dfit, err = resolve_inputs(tic16)
    res["tic_download_s"] = _dl_seconds.get(tic16) or res["tic_download_s"]
    if not dfit:
        res.update({"status": "error",
                    "error": err + " (DVT-only policy: not run on LC inputs)"})
        return finish_tic(res)
    if os.path.exists(stem + "_alt.pdf"):
        a, am = stat_of(stem + "_alt.stats.json")
        m, mm = stat_of(stem + "_med.stats.json")
        res.update({"status": "cached", "alt_depth_ppm": a, "alt_sigpri": am,
                    "med_depth_ppm": m, "med_sigpri": mm})
        return finish_tic(res)
    xml_base = os.path.basename(dfit).replace("_dvt.fits", "_dvr.xml")
    xmls = run_xmls(tic16)
    xml = next((c for c in xmls if os.path.basename(c) == xml_base),
               xmls[-1] if xmls else None)
    env = dict(os.environ, **{"OMP_NUM_THREADS": THREADS,
                              "OPENBLAS_NUM_THREADS": THREADS,
                              "MKL_NUM_THREADS": THREADS})
    cmd = [sys.executable, os.path.join(INHOUSE, "modshift_tess.py"),
           "--dvt", dfit, "--dvxml", xml, "--tic", tic16,
           "--planet", str(pn), "-o", stem + "_alt.pdf",
           "--timing-out", stem + ".timing.json"]
    alt = stem + "_alt.pdf"
    last: subprocess.CompletedProcess | None = None
    t0 = time.perf_counter()
    for _ in range(1 + JOB_RETRIES):
        try:
            last = subprocess.run(cmd, capture_output=True, text=True,
                                  cwd=_ROOT, env=env, timeout=JOB_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            last = subprocess.CompletedProcess(cmd, -9, "", "TIMEOUT")
            break
        if _classify(last, alt) in ("paged", "flat"):
            break
    res["compute_s"] = time.perf_counter() - t0
    res["status"] = _classify(last, alt) if last is not None else "error"
    if res["status"] == "error" and last is not None:
        tail = ((last.stderr or "") + (last.stdout or "")).strip().splitlines()
        res["error"] = (tail[-1] if tail else
                        "driver exit %d" % last.returncode)[:400]
    if res["status"] in ("paged", "cached"):
        a, am = stat_of(stem + "_alt.stats.json")
        m, mm = stat_of(stem + "_med.stats.json")
        res.update({"alt_depth_ppm": a, "alt_sigpri": am,
                    "med_depth_ppm": m, "med_sigpri": mm})
    return finish_tic(res)


def sweep_tmp() -> int:
    left = 0
    for root, _dirs, files in os.walk(DTMP):
        for f in files:
            left += 1
            try:
                os.remove(os.path.join(root, f))
            except OSError:
                pass
    return left


def main() -> int:
    global _start
    os.makedirs(WORKDIR, exist_ok=True)
    todo = rows()
    n = len(todo)
    by_tic: dict[str, int] = {}
    for r in todo:
        t = r["target_id"].rjust(16, "0")
        by_tic[t] = by_tic.get(t, 0) + 1
    _tic_planets.update(by_tic)
    _start = time.time()
    print("1k DVT-only parity run: %d rows / %d TCEs | %d workers x %s "
          "threads" % (n, len(by_tic), N_WORKERS, THREADS))
    print("DVT temp area: %s (removed per-TCE as its planets finish)" % DTMP)
    print("workdir: %s" % WORKDIR)
    fields = ["tic", "planet", "sampled_set", "status", "alt_depth_ppm",
              "alt_sigpri", "med_depth_ppm", "med_sigpri", "compute_s",
              "tic_download_s", "error"]
    with open(OUT_CSV, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        with ThreadPoolExecutor(max_workers=N_WORKERS) as ex:
            futs = [ex.submit(work, r) for r in todo]
            for f in futs:
                res = f.result()
                w.writerow(res)
                fh.flush()
    left = sweep_tmp()

    allrows = list(csv.DictReader(open(OUT_CSV)))
    tally = {"n": len(allrows),
             **{s: 0 for s in ("paged", "flat", "error", "cached")}}
    byset: dict[str, dict] = {}
    for r in allrows:
        tally[r["status"]] = tally.get(r["status"], 0) + 1
        s = byset.setdefault(r["sampled_set"],
                             {"n": 0, "paged": 0, "flat": 0, "error": 0,
                              "cached": 0})
        s["n"] += 1
        s[r["status"]] = s.get(r["status"], 0) + 1
    dl_total = sum(_dl_seconds.values())
    comp_total = sum(float(r["compute_s"] or 0) for r in allrows)
    wall = time.time() - _start
    utc = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: E731
    summary = {
        "run": "1k S14-86 DVT-only parity",
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                     time.gmtime(_start)),
        "ended_utc": utc(),
        "wall_s": round(wall, 1),
        "wall_h": round(wall / 3600, 2),
        "n_rows": len(allrows), "n_tces": len(by_tic),
        "status_tally": tally,
        "by_sampled_set": byset,
        "n_dvt_products_fetched": len(_dl_seconds),
        "download_s_total": round(dl_total, 1),
        "download_min": round(dl_total / 60, 1),
        "compute_s_total_driver_wall": round(comp_total, 1),
        "compute_effective_wall_s": round(comp_total / N_WORKERS, 1),
        "wall_s_excl_download_effective":
            round(wall - dl_total / N_WORKERS, 1),
        "workers": N_WORKERS, "threads_per_job": int(THREADS),
        "tmp_files_removed_final_sweep": left,
    }
    with open(SUMMARY, "w") as fh:
        json.dump(summary, fh, indent=1)
    print("==== 1k DVT-only run complete ====")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
