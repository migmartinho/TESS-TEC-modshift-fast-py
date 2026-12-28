#!/usr/bin/env python
"""F6/F8/F9/F10/F22/F27 -- Group-4 hygiene fixes (ratified 2026-11-20).

Locks the ratified Group-4 fixes, fully OFFLINE:

F6  -- _open_xml no longer leaks a file descriptor per call (repeated calls
       on plain + gzipped DV XMLs: stable /proc fd count, correct content).
F8  -- the wrapper --retries knob is actually threaded through to the
       product download calls (resolve_run_dvt / resolve_seed_xml /
       resolve_product / lc_fallback_product / the F2 upgrade download).
F9  -- the driver's BLAS/OMP thread pools are capped at
       floor((cores x 0.9) / nproc) in the driver env (keep 10% free).
F10 -- a worker-EXTERNAL exception (one run_one_page itself did not catch)
       becomes a per-job ERROR result: the batch survives and still writes
       its summary (nproc=1 and nproc>1 paths).
F22 -- smoothn no longer imports matplotlib at module import time (plt is
       used only in its __main__ self-test); the smoothn() body stays
       numerically identical to the ground truth code/smoothn.py.
F27 -- the per-stage timing file is planet-named (timing_p<nn>.json) so
       concurrent candidate jobs of the same target (shared out_dir) no
       longer overwrite each other's stage timings.

Run: ``python tests/agent/testing/test_group4_hygiene.py``
"""

import csv as _csv
import gzip
import io
import os
import shutil
import sys
import tempfile
import types

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   os.pardir, os.pardir, os.pardir))
sys.path.insert(0, os.path.join(ROOT, "inhouse"))

import tec_products as tp  # noqa: E402
import inhouse_page_wrapper as w  # noqa: E402
import modshift_tess as drv  # noqa: E402
import smoothn as sm  # noqa: E402

FAILS: list = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print("%-4s %-74s %s" % ("OK" if ok else "FAIL", label, detail))
    if not ok:
        FAILS.append(label)


def _fds() -> int:
    try:
        return len(os.listdir("/proc/self/fd"))
    except OSError:
        return -1


# ---------------------------------------------------------------------------
# F6 -- _open_xml: no fd leak; gz + plain both work
# ---------------------------------------------------------------------------
print("== F6: _open_xml fd leak (was: sniff handle never closed) ==")
_plain_xml = os.path.join(ROOT, "runs/tec/tec_asis_2tce_20261113/jobs",
                          "0000000102161004_p1_S14-86_2min/spoc-data/sector-014-086",
                          "dv-results/tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.xml")
_src = open(_plain_xml, "rb").read()
_gz = _plain_xml + ".gz"
with gzip.open(_gz, "wb") as _f:
    _f.write(_src)
try:
    # content sanity (plain + gz)
    with drv._open_xml(_plain_xml) as f:
        plain_bytes = f.read(8)
    with drv._open_xml(_gz) as f:
        gz_bytes = f.read(8)
    check("F6: plain + gz XML open and read identically",
          plain_bytes == _src[:8] and gz_bytes == _src[:8])
    # fd stability over repeated calls (the old code leaked 1 fd per call)
    fds0 = _fds()
    for _ in range(120):
        with drv._open_xml(_plain_xml) as _f6:
            _f6.read(4)
        with drv._open_xml(_gz) as _f6:
            _f6.read(4)
    fds1 = _fds()
    check("F6: fd count stable over 240 open/close cycles",
          fds1 - fds0 <= 2, "fds before=%d after=%d" % (fds0, fds1))
finally:
    os.unlink(_gz)

# ---------------------------------------------------------------------------
# F8 -- --retries is threaded to the download calls
# ---------------------------------------------------------------------------
print("\n== F8: --retries threaded through to the product downloads ==")
import inspect  # noqa: E402
for mod, fn in ((w, "resolve_seed_xml"), (w, "_mast_xml"), (w, "lc_fallback_product"),
                (tp, "resolve_run_dvt"), (tp, "resolve_product")):
    sig = inspect.signature(getattr(mod, fn))
    check("F8: %s.%s has a retries param" % (mod.__name__, fn),
          "retries" in sig.parameters)

# runtime: a worker task with retries=7 must arrive at download_mast
XML_DIR = os.path.dirname(_plain_xml)
FAKE_DVT = "/tmp/opencode/f8_fake.dvt.fits"
_cap: dict = {}
_saved = {"dm": tp.download_mast, "sr": w.subprocess.run, "mnd": tp.mast_newest_dvnum}
try:
    # NOTE: resolve_run_dvt is NOT mocked here -- the REAL one must run so
    # the retries kwarg flows run_one_page -> resolve_run_dvt -> download_mast
    # (download_mast itself is the capture mock below).
    tp.mast_newest_dvnum = lambda *a, **k: None      # no F2 portal call in the probe

    def _dm_cap(name, dest_dir, **kw):
        _cap["retries"] = kw.get("retries")
        return FAKE_DVT
    tp.download_mast = _dm_cap

    def _fake_sub(cmd, **kw):
        _cap["env"] = kw.get("env")
        _cap["cmd"] = list(cmd)
        return types.SimpleNamespace(returncode=0)
    w.subprocess.run = _fake_sub

    wd = tempfile.mkdtemp(prefix="g4f8_")
    task = {
        "tic": "102161004", "planet": 1,
        "run_start": 14, "run_end": 86, "run_label": "14-86", "mode": "2min",
        "sectors": [14, 86],
        "cache_dir": os.path.join(wd, "cache"),
        "fits_dirs": [], "xml_dirs": [XML_DIR],
        "workdir": wd, "label": "probe",
        "local_only": False, "retries": 7, "timeout_s": 60,
        "config_path": None, "use_latest_dv": False, "nproc": 4,
    }
    try:
        r = w.run_one_page(task)
    finally:
        shutil.rmtree(wd, ignore_errors=True)
    check("F8: retries=7 arrived at download_mast", _cap.get("retries") == 7,
          "got %r" % (_cap.get("retries"),))
finally:
    tp.download_mast = _saved["dm"]
    w.subprocess.run = _saved["sr"]
    tp.mast_newest_dvnum = _saved["mnd"]

# ---------------------------------------------------------------------------
# F9 + F27 -- driver env thread cap; planet-named timing file (same capture)
# ---------------------------------------------------------------------------
print("\n== F9: driver env BLAS/OMP cap = floor((cores x 0.9) / nproc) ==")
print("\n== F27: per-stage timing is planet-named (no shared-out_dir clobber) ==")
XML_DIR2 = os.path.join(ROOT, "runs/tec/tec_asis_fam12_20261114/jobs",
                        "0000000390021939_p2_S14-86_2min/spoc-data/sector-014-086",
                        "dv-results")
XML2 = os.path.join(XML_DIR2,
                    "tess2019199201929-s0014-s0086-0000000390021939-00971_dvr.xml")
_caps = {}
_saved2 = {"rrd": tp.resolve_run_dvt, "sr": w.subprocess.run, "mnd": tp.mast_newest_dvnum}
try:
    tp.resolve_run_dvt = lambda *a, **k: FAKE_DVT
    tp.mast_newest_dvnum = lambda *a, **k: None       # no stale-dvnum path

    def _fake_sub(cmd, **kw):
        _caps["env"] = kw.get("env")
        _caps["cmd"] = list(cmd)
        return types.SimpleNamespace(returncode=0)
    w.subprocess.run = _fake_sub

    def _mk(planet: int) -> dict:
        return {
            "tic": str(int("0000000390021939")), "planet": planet,
            "run_start": 14, "run_end": 86, "run_label": "14-86", "mode": "2min",
            "sectors": [14, 86],
            "cache_dir": os.path.join(_wd, "cache"),
            "fits_dirs": [], "xml_dirs": [XML_DIR2],
            "workdir": _wd, "label": "probe",
            "local_only": False, "retries": 2, "timeout_s": 60,
            "config_path": None, "use_latest_dv": False, "nproc": 4,
        }

    _wd = tempfile.mkdtemp(prefix="g4f9_")
    per_planet: list = []
    try:
        for pn in (1, 2):
            _caps.clear()
            t = _mk(pn)
            if pn == 1:
                # planet 1 is NOT in this p2 XML: resolution would fail, so use
                # the p2 XML with planet=2 for pg2 and a p1-compatible task for pg1
                t["tic"] = "102161004"
                t["xml_dirs"] = [XML_DIR]
            t["planet"] = pn
            w.run_one_page(t)
            _caps["planet"] = pn
            per_planet.append(dict(_caps))
    finally:
        shutil.rmtree(_wd, ignore_errors=True)

    cores = os.cpu_count() or 1
    want_cap = max(1, (cores * 9 // 10) // 4)
    for c in per_planet:
        env = c.get("env") or {}
        ok = all(str(env.get(k)) == str(want_cap) for k in (
            "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"))
        check("F9: env thread cap = %d for planet p%d" % (want_cap, c["planet"]),
              ok, {k: env.get(k) for k in
                   ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")})
        cmd = c.get("cmd") or []
        i = cmd.index("--timing-out") if "--timing-out" in cmd else -1
        tpath = cmd[i + 1] if i >= 0 else ""
        check("F27: timing file is planet-named for p%d" % c["planet"],
              os.path.basename(tpath) == "timing_p%02d.json" % c["planet"],
              tpath)
finally:
    tp.resolve_run_dvt = _saved2["rrd"]
    w.subprocess.run = _saved2["sr"]
    tp.mast_newest_dvnum = _saved2["mnd"]

# ---------------------------------------------------------------------------
# F10 -- a worker-EXTERNAL exception still yields a batch summary
# ---------------------------------------------------------------------------
print("\n== F10: worker exception -> per-job error, batch still summarizes ==")
_tmpdir = tempfile.mkdtemp(prefix="g4f10_")
try:
    src_csv = os.path.join(ROOT, "data/tec_run_inputs_10-15-2026_1056.csv")
    with open(src_csv) as f:
        rd = list(_csv.reader(f))
    hdr, row = rd[0], rd[1]
    csv_path = os.path.join(_tmpdir, "one_row.csv")
    with open(csv_path, "w", newline="") as f:
        _csv.writer(f).writerows([hdr, row])

    _orig_run = w.run_one_page

    def _boom(task):
        raise OSError("probe: simulated worker-external failure (broken fs)")

    for nproc in (1, 2):
        wd = os.path.join(_tmpdir, "out_n%d" % nproc)
        w.run_one_page = _boom
        try:
            rc = w.main(["--csv", csv_path, "--workdir", wd,
                         "--cache-dir", os.path.join(_tmpdir, "cache"),
                         "--local-only", "--nproc", str(nproc)])
        finally:
            w.run_one_page = _orig_run
        summ = os.path.join(wd, "summary.json")
        import json
        with open(summ) as f:
            doc = json.load(f)
        results = doc.get("results") or []
        errs = [r for r in results if r.get("status") == "error"]
        ok = (rc == 1 and len(results) == 1
              and any("worker exception" in str(r.get("error", "")) for r in errs))
        check("F10: nproc=%d -> batch survived, summary written, job error" % nproc,
              ok, "rc=%s results=%d err=%r"
              % (rc, len(results), (errs[0].get("error", "")[:60] if errs else None)))
finally:
    shutil.rmtree(_tmpdir, ignore_errors=True)

# ---------------------------------------------------------------------------
# F22 -- smoothn: no matplotlib at import; body identical to ground truth
# ---------------------------------------------------------------------------
print("\n== F22: smoothn imports matplotlib only in __main__ ==")
check("F22: matplotlib.pyplot NOT loaded by importing smoothn",
      "matplotlib.pyplot" not in sys.modules)

import importlib.util  # noqa: E402
spec = importlib.util.spec_from_file_location("sm_code", os.path.join(ROOT, "code/smoothn.py"))
sm_code = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm_code)
import numpy as _np  # noqa: E402
_rng = _np.random.RandomState(3)
_y = _np.sin(_np.linspace(0, 3, 400)) + 0.1 * _rng.randn(400)
_a = sm.smoothn(_y, robust=True)
_b = sm_code.smoothn(_y, robust=True)
check("F22: smoothn body numerically identical to code/smoothn.py",
      _np.allclose(_np.asarray(_a[0])[:len(_y)].ravel()[:len(_y)],
                   _np.asarray(_b[0])[:len(_y)].ravel()[:len(_y)]),
      "max|d|=%.3g" % _np.max(_np.abs(_np.asarray(_a[0])[:len(_y)].ravel()[:len(_y)] - _np.asarray(_b[0])[:len(_y)].ravel()[:len(_y)])))

# ---------------------------------------------------------------------------
print()
if FAILS:
    print("FAIL: %d check(s): %s" % (len(FAILS), "; ".join(FAILS)))
    sys.exit(1)
print("ALL OK: F6/F8/F9/F10/F22/F27 hygiene fixes hold (offline)")
sys.exit(0)
