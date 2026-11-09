"""Zoom-panel placement probe (any SME-50 row): quantify the Pri/Odd/Even
model/data phase relationship on the in-house pages.

Usage:
    ./.venv/bin/python tests/agent/probes/zoom_phase_probe.py [TIC [TIC ...]]
    (default TICs: 137205922 219777401 149235282)

For each row and each page (alt, med) this drives the production page
builder (inhouse/modshift_tess.py --dvt, the same CLI as the sme50 batch)
with a probe on ``modshift_page._zoom`` and reports, for the Primary /
Odd / Even panels:

  * model_dx           : the shift actually applied to the drawn model
                         (post-fix = 0.0 on these panels);
  * old model_dx       : 0.0 - mc, the PRE-fix shift (mc = the array-
                         measured dip centre of the plotted model), i.e.
                         how far the drawn model moved by the fix;
  * data dip / model dip: dip-floor centres of the plotted binned data
                         and drawn model, clipped to the panel window
                         (phase cycles);
  * offset_min        : (data dip - model dip) in minutes.

Scratch render output goes to a scratch dir under runs/ (per repo policy
renders must not stay in temp dirs); the script prints the table only.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
os.chdir(REPO)

import modshift_page as mp          # noqa: E402
import modshift_tess as mt          # noqa: E402

INROOT = os.path.join(REPO, "runs", "tec_chain_sme50_20261029")


def _window_dip_center(mx: np.ndarray, my: np.ndarray,
                       xlo: float, xhi: float) -> float | None:
    """Dip-floor centre (phase cycles) of a curve clipped to [xlo, xhi]."""
    m = (mx >= xlo) & (mx <= xhi)
    if not m.any():
        return None
    yy = np.asarray(my, float)[m]
    lo = float(np.nanmin(yy))
    span = max(float(np.nanmax(yy)) - lo, 1e-12)
    xx = np.asarray(mx, float)[m][yy <= lo + 0.10 * span]
    c = float(np.median(xx))
    return float(np.mean(xx - np.round(xx - c)))


def probe_tic(tic: str) -> int:
    tic16 = tic.zfill(16)
    run = os.path.join(INROOT, "tec", f"{tic16}_p1_S14-86_2min")
    dvt = os.path.join(run, "spoc-data", "sector-014-086", "dv-time-series",
                       f"tess2019199201929-s0014-s0086-{tic16}-00971_dvt.fits")
    xml = os.path.join(run, "spoc-data", "sector-014-086", "dv-results",
                       f"tess2019199201929-s0014-s0086-{tic16}-00971_dvr.xml")
    outdir = os.path.join(INROOT, "inhouse",
                          f"{tic16}_S14-86_2min", "phase_diag", "probe")
    os.makedirs(outdir, exist_ok=True)
    if not (os.path.exists(dvt) and os.path.exists(xml)):
        print(f"{tic:10s}   (no --dvt inputs under {run}) -- skipped")
        return 0

    calls: list[dict] = []
    orig_zoom = mp._zoom

    def _pz(ax, title: str, center: float, bins, model_phase, model_ppm,
            bins_dx, model_dx: float, scale: float, durophase: float,
            halves=None, window=None, xlab: bool = True,
            ylab: bool = True) -> None:
        calls.append(dict(
            title=str(title), center=float(center),
            model_dx=float(model_dx), scale=float(scale),
            window=None if window is None else [float(window[0]), float(window[1])],
            bx=np.asarray(bins[0], float).copy(),
            my=np.asarray(bins[1], float).copy(),
            mx=np.asarray(model_phase, float).copy(),
            mmy=np.asarray(model_ppm, float).copy(),
        ))
        return orig_zoom(ax, title, center, bins, model_phase, model_ppm,
                         bins_dx, model_dx, scale, durophase, halves=halves,
                         window=window, xlab=xlab, ylab=ylab)

    mp._zoom = _pz
    argv = ["--dvxml", xml, "--dvt", dvt, "--planet", "1",
            "--config", os.path.join("inhouse", "config.yaml"),
            "-o", os.path.join(outdir, f"probe_{tic16}")]
    rc = mt.main(argv)
    mp._zoom = orig_zoom
    if rc != 0:
        print(f"{tic:10s}   driver failed (rc={rc})")
        return rc

    stats = json.load(open(os.path.join(outdir, f"probe_{tic16}.stats.json")))
    min_per_cycle = float(stats["period_days"]) * 1440.0
    print(f"{tic:10s}  P={stats['period_days']:.6f} d   "
          f"flags={stats.get('flags')}")
    for pname, chunk in (("alt", calls[:6]), ("med", calls[6:12])):
        for c in chunk:
            if c["title"] not in ("Primary", "Odd", "Even"):
                continue
            xlo, xhi = c["window"]
            dx_min = c["model_dx"] * min_per_cycle
            # pre-fix shift would have been (0.0 - mc) on these panels:
            _, _, mc = mp._roundflat_model(c["mx"], c["mmy"])
            data_dip = _window_dip_center(c["bx"], c["my"], xlo, xhi)
            model_dip = _window_dip_center(c["mx"] + c["model_dx"],
                                           c["mmy"] * c["scale"], xlo, xhi)
            off = (None if (data_dip is None or model_dip is None)
                   else (data_dip - model_dip) * min_per_cycle)
            print(f"   {pname:3s} {c['title']:7s} model_dx={c['model_dx']:+.5f} "
                  f"old_dx={-mc:+.5f}({-mc*min_per_cycle:+6.1f} min moved)  "
                  f"data_dip={data_dip if data_dip is None else round(data_dip,5)} "
                  f"model_dip={model_dip if model_dip is None else round(model_dip,5)} "
                  f"offset={'n/a' if off is None else format(off, '+.1f') + ' min'}")
    return 0


def main() -> int:
    tics = sys.argv[1:] or ["137205922", "219777401", "149235282"]
    rc = 0
    for t in tics:
        rc |= probe_tic(t)
    return rc


if __name__ == "__main__":
    sys.exit(main())
