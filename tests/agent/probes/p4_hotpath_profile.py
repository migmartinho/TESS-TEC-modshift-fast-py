#!/usr/bin/env python
"""Hot-path profile of the heaviest TCE (383648251 p4, the former 486 GiB OOM).

Reproduces the exact driver invocation for one page of p4 (same --lc npy,
same DV XML, same planet/label, same code path) with timing wrappers on the
hot functions so we can attribute the ~55 min/page wall time to concrete
steps instead of estimates:

  * ``mp._outlier_keep`` (banded, per call: n, dt) -- DO_SHIFT L604-651
  * ``np.correlate``   (per call: sizes, dt)       -- DO_SHIFT shift scan
  * ``mp._do_shift``   (per call count/dt)         -- 1 main + TAT/OE halves
  * ``mp._tat`` / ``mp._oe`` / ``mp._dmm`` / ``mp._render``
  * ``ms.trpz_fit``, ``mp._center_and_geometry``, ``mp._scale``,
    ``np.argsort`` (sorts of the 630k-point arrays)

Each call is appended (one JSON line) to ``--sink`` and echoed to stderr,
so progress is readable while the run is in flight.  Output files go to a
scratch dir -- the production workdir is NOT touched.

Usage (from the repo root):
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  ./.venv/bin/python tests/agent/probes/p4_hotpath_profile.py
"""

import json
import os
import sys
import time

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import modshift_page as mp  # noqa: E402
import modshift_tess as mst  # noqa: E402

SINK = "/tmp/opencode/p4_prof/calls.jsonl"


def _log(rec: dict) -> None:
    with open(SINK, "a") as fh:
        fh.write(json.dumps(rec) + "\n")
    sys.stderr.write("  %8.3f s  %s %s\n"
                     % (rec["dt_s"], rec["fn"], rec.get("sizes", [])))
    sys.stderr.flush()


def _sizes(*objs) -> list:
    out = []
    for x in objs:
        if hasattr(x, "shape"):
            out.append(list(x.shape))
    return out[:6]


def wrap_get(mod, name: str):
    fn = getattr(mod, name)

    def w(*a, **k):
        t0 = time.perf_counter()
        r = fn(*a, **k)
        _log({"fn": name, "dt_s": round(time.perf_counter() - t0, 3),
              "sizes": _sizes(*a)})
        return r

    w.__name__ = name  # type: ignore[attr-defined]
    return w


def install_wrappers() -> None:
    """Timing wrappers around the hot functions (nested calls are logged in
    order, which is what we want: e.g. _do_shift contains its _outlier_keep)."""
    for name in ("_do_shift", "_outlier_keep", "_tat", "_oe", "_dmm",
                 "_render", "_center_and_geometry", "_scale"):
        setattr(mp, name, wrap_get(mp, name))
    real_corr = np.correlate

    def corr(a, v, mode="valid"):
        t0 = time.perf_counter()
        r = real_corr(a, v, mode)
        _log({"fn": "np.correlate",
              "dt_s": round(time.perf_counter() - t0, 3),
              "sizes": [list(np.shape(a)), list(np.shape(v)), mode]})
        return r

    np.correlate = corr  # type: ignore[assignment]
    real_sort = np.argsort

    def sort(a, *a2, **k):
        t0 = time.perf_counter()
        r = real_sort(a, *a2, **k)
        _log({"fn": "np.argsort", "dt_s": round(time.perf_counter() - t0, 3),
              "sizes": _sizes(a)})
        return r

    np.argsort = sort  # type: ignore[assignment]


def main() -> int:
    os.makedirs("/tmp/opencode/p4_prof", exist_ok=True)
    prof = os.path.join("/tmp/opencode/p4_prof")
    base = os.path.join(REPO, "runs/archive/inhouse_1k_s14_86_2026-11-05",
                        "0000000383648251_S14-86_2min")
    lc = os.path.join(
        base, ("lc_fallback_0000000383648251_"
               "0014-0015-0016-0017-0018-0020-0021-0023-0024-0025-0026-0040-"
               "0041-0047-0048-0050-0051-0052-0053-0054-0055-0056-0057-0058-"
               "0059-0073-0074-0075-0076-0077-0078-0079-0080-0081-0082-0084-"
               "0085-0086.npy"))
    dv = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/data/"
          "FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/multi-sector/"
          "multisector_s0014-s0086/"
          "tess2019199201929-s0014-s0086-0000000383648251-00971_dvr.xml")
    install_wrappers()
    argv = [
        "--lc", lc,
        "--dvxml", dv,
        "--tic", "383648251",
        "--planet", "4",
        "--label", "TIC 383648251 TCE p4 (2min) [profile]",
        "-o", os.path.join(prof, "prof_p4_alt.pdf"),
        "--timing-out", os.path.join(prof, "timing.json"),
    ]
    t0 = time.perf_counter()
    rc = mst.main(argv)
    sys.stderr.write("\nPROF total wall %.1f s (driver rc=%d)\n"
                     % (time.perf_counter() - t0, rc))
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
