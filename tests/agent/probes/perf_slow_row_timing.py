"""Time the 4 consistently-slow in-house rows (the page/fit/conditioning
heavy rows) with the 2026-11-01 speedups in place, running them SEQUENTIALLY
to avoid the shared-node contention that once inflated a row to ~1759 s.

Baseline (pre-speedup) stage timings come from the existing
    /tmp/opencode/sme_batch/workdir/<tic>_S14-86_2min/timing.json
and are printed alongside each fresh run so the speedup is visible in-situ.

Each row is run through inhouse/modshift_tess.py with --timing-out, so the
fresh run exercises: conditioning (dvt_fluxes), the trapezoid fit
(trpz_fit), and the page/DO_SHIFT + render.

Run:
    .venv/bin/python tests/agent/probes/perf_slow_row_timing.py \
        [--cache /tmp/opencode/sme_batch/cache] [--rows TIC:P TIC:P ...]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
CACHE = "/tmp/opencode/sme_batch/cache"
BASELINE = Path("/tmp/opencode/sme_batch/workdir")

# (tic, planet) -- the consistently-slow rows + their baseline total (s)
SLOW_ROWS = [
    ("160618495", 2),
    ("219099369", 1),
    ("230013820", 2),
    ("230088977", 1),
]


def _args(tic16: str, planet: int, cache: str, out_dir: str) -> list[str]:
    base = os.path.join(cache, f"tess2019199201929-s0014-s0086-{tic16}-00971")
    dvt = os.path.join(cache, "tess_phot_" + tic16,
                       f"tess2019199201929-s0014-s0086-{tic16}-00971_dvt.fits")
    return [str(sys.executable), str(REPO / "inhouse" / "modshift_tess.py"),
            "--dvxml", base + "_dvr.xml",
            "--dvt", dvt,
            "--planet", str(planet),
            "--config", str(REPO / "inhouse" / "config.yaml"),
            "-o", os.path.join(out_dir,
                               f"modshift_{tic16}_p{planet:02d}_S14-86_2min_alt.pdf"),
            "--timing-out", os.path.join(out_dir, "timing.json")]


def _baseline(tic16: str, planet: int) -> dict | None:
    p = BASELINE / f"{tic16}_S14-86_2min" / "timing.json"
    if p.exists():
        d = json.loads(p.read_text())
        return {"stages": d.get("stages", {}), "total_s": d.get("total_s")}
    return None


def run_one(tic: str, planet: int, cache: str, tmp: Path) -> None:
    tic16 = tic.zfill(16)
    out = tmp / f"{tic16}_p{planet}"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    r = subprocess.run(_args(tic16, planet, cache, str(out)),
                       cwd=str(REPO), capture_output=True, text=True)
    wall = time.perf_counter() - t0
    if r.returncode != 0:
        print(f"[{tic16} p{planet}] FAILED rc={r.returncode}")
        print(r.stdout[-1500:]); print(r.stderr[-1500:])
        return
    fresh = {}
    tp = out / "timing.json"
    if tp.exists():
        d = json.loads(tp.read_text())
        fresh = {"stages": d.get("stages", {}), "total_s": d.get("total_s")}
    base = _baseline(tic16, planet)
    print(f"== TIC {tic16} p{planet}")
    if base:
        b = base["stages"]; f = fresh.get("stages", {})
        for k in (["conditioning", "fit_alt", "page_alt", "fit_med", "page_med"]):
            bv = b.get(k); fv = f.get(k)
            if bv is not None and fv is not None:
                spd = (bv / fv) if fv > 0 else float("inf")
                print(f"   {k:12s} base={bv:8.2f}s  now={fv:8.2f}s  ({spd:4.2f}x)")
        bt = base.get("total_s"); ft = fresh.get("total_s")
        if bt and ft:
            print(f"   {'TOTAL':12s} base={bt:8.2f}s  now={ft:8.2f}s  ({bt/ft:4.2f}x)   wall={wall:.1f}s")
    else:
        print(f"   (no baseline found) fresh total={fresh.get('total_s')} wall={wall:.1f}s")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--tmp", default="/tmp/opencode/perf_slow_timing")
    args = ap.parse_args()
    tmp = Path(args.tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    print(f"Sequentially timing {len(SLOW_ROWS)} slow rows (speedups in place)...\n")
    for tic, planet in SLOW_ROWS:
        run_one(tic, planet, args.cache, tmp)
        print()
    print("done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
