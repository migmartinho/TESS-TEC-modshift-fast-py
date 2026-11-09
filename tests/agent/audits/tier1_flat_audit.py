#!/usr/bin/env python
"""Audit why Tier-1 TCEs came back flat / degenerate in the 1k sample (2026-11-08).

Context
-------
The 1000-TCE S14-86 2min sample contains 250 Tier-1 rows (TEC's final planet
candidates, from the TEC production run of 2025-05-20).  60 of them did NOT
page in our pipeline (59 flat/zero-depth verdicts + 1 degenerate-fit row),
which contradicts the expectation that Tier-1 TCEs pass the modshift primary
test.  This script localizes the cause for a handful of chosen rows, using
exactly the same inputs and engine the batch used (the saved ``lc_fallback``
.npy + the SPOC DV XML), reproducing ``inhouse/modshift_tess.py``'s LC path:

  1. normalize flux to a 1.0 baseline (median divisor, driver L776)
  2. fold the ALT flux with the SPOC TCE ephemeris and measure the in-transit
     depth at that geometry (is there a usable dip at all?)
  3. run the engine's own trapezoid fit (``ms.trpz_fit`` at seed 20261026)
     and report its depth / epoch / ingress width
  4. apply the engine's median conditioning and repeat (2)+(3) for the '_med'
     flux

Verdict classes produced per row:
  SIGNAL-PRESENT-ALT  dip is significant in the ALT flux at the SPOC geometry
  SIGNAL-PRESENT-MED  ditto for the median-conditioned flux
  NO-DIP              no significant dip in either flux at that geometry
                      (the flat verdict is then consistent with these inputs;
                      the divergence from TEC must sit in conditioning /
                      fit-basin differences)

Usage
-----
  ./.venv/bin/python tests/agent/audits/tier1_flat_audit.py 329170577:1 428251130:1 ...
  (TICs are 16-digit zero-padded, planet number after the ':')
"""

from __future__ import annotations

import glob
import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
sys.path.insert(0, os.path.join(_ROOT, "inhouse"))

import config  # noqa: E402
import modshift_page as ms  # noqa: E402
from modshift_tess import (_median_condition,  # noqa: E402
                           _match_time_ref, parse_dvxml)

WORKDIR = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_2026-11-05")
XML_GLOB = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/"
            "data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/"
            "multi-sector/multisector_s0014-s0086")


def _phase_centered(t: np.ndarray, period: float, epoch: float) -> np.ndarray:
    """Phase in [-0.5, 0.5) with 0 = transit mid (the engine's convention)."""
    ph = (t - epoch) / period
    return ph - np.floor(ph + 0.5)


def _depth_at_geom(time: np.ndarray, flux: np.ndarray, period: float,
                   epoch: float, half_width: float
                   ) -> tuple[int, float, float]:
    """In-transit depth (relative flux units) at a given geometry, binned.

    half_width in DAYS (bigT / 2 around mid-transit).  Phase is folded into
    ~200 bins; the off-transit bins give the baseline and its scatter (a
    noise proxy for the significance).  Returns
    (n_in, depth, robust_sigma_of_bin_medians).
    """
    ph = _phase_centered(time, period, epoch)
    in_tr = np.abs(ph) < (half_width / period)
    n_in = int(in_tr.sum())
    if n_in < 3:
        return n_in, float("nan"), float("nan")
    nb = 200
    edges = np.linspace(-0.5, 0.5, nb + 1)
    med = np.full(nb, np.nan)
    for bi in range(nb):
        m = (ph >= edges[bi]) & (ph < edges[bi + 1])
        if m.sum() >= 3:
            med[bi] = np.median(flux[m])
    # bin centers in phase units, 0 = transit mid
    centers = (np.arange(nb) + 0.5) / nb - 0.5
    w = half_width / period
    fin = np.isfinite(med)
    base = float(np.median(med[fin & (np.abs(centers) > w)]))
    offmed = med[fin & (np.abs(centers) > w)]
    sig = float(np.std(offmed - base))
    inmed = med[fin & (np.abs(centers) <= w)]
    depth = base - (float(np.median(inmed)) if inmed.size else float("nan"))
    return n_in, depth, max(sig, 1e-9)


def _deepest_window(time: np.ndarray, flux: np.ndarray, period: float,
                    epoch: float, width_phase: float) -> tuple[int, float, float]:
    """Deepest contiguous phase window of width width_phase on the fold.

    Returns (bin_index_of_center_0_is_epoch, window_depth, width_in_days).
    Lets us tell 'no dip' from 'dip at a different phase' (epoch drift /
    wrong period hypothesis).
    """
    nb = 200
    edges = np.linspace(-0.5, 0.5, nb + 1)
    ph = _phase_centered(time, period, epoch)
    med = np.full(nb, np.nan)
    for bi in range(nb):
        m = (ph >= edges[bi]) & (ph < edges[bi + 1])
        if m.sum() >= 3:
            med[bi] = np.median(flux[m])
    # fill gaps with the overall median so rolling sums are defined
    fill = float(np.nanmedian(med))
    med = np.where(np.isfinite(med), med, fill)
    hw = max(1, int(round(width_phase * nb / 2.0)))
    base = float(np.nanmedian(med))
    best_i, best_d = 0, -np.inf
    for i in range(nb):
        idx = (np.arange(i - hw, i + hw + 1)) % nb
        d = base - float(np.mean(med[idx]))
        if d > best_d:
            best_i, best_d = i, d
    center_phase = (best_i - nb / 2) / nb
    return best_i, best_d, width_phase * period


def _fit(time: np.ndarray, flux: np.ndarray, period: float, epoch: float,
         duration_days: float, depth_seed_rel: float | None,
         fit_cfg: dict) -> dict:
    """Run the engine's trapezoid fit; summarize the result (or its absence)."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        bl = ms.trpz_fit(time, flux, period, epoch, duration_days,
                         depth_seed_rel, fc=fit_cfg)
    if bl is None:
        return {"ok": False}
    return {"ok": True, "epoch": float(bl["epoch"]), "depth_rel": float(bl["depth"]),
            "bigT_days": float(bl["bigT"]), "litT_days": float(bl["littleT"]),
            "sigmadat": float(bl.get("sigmadat", float("nan"))),
            "chi2": float(bl.get("chi2", float("nan")))}


def audit_row(tic: int, planet: int) -> None:
    d = "%s/%016d_S14-86_2min" % (WORKDIR, tic)
    lcs = glob.glob(os.path.join(d, "lc_*.npy"))
    xmls = glob.glob(os.path.join(XML_GLOB, "*%016d*_dvr.xml" % tic))
    if not lcs or not xmls:
        print("%016d p%d: MISSING lc (%d) or dvxml (%d)" %
              (tic, planet, len(lcs), len(xmls)))
        return
    ep = parse_dvxml(xmls[0], planet)
    period = float(ep["period"])
    duration_days = float(ep.get("duration_days") or 0.0)
    depth_ppm = ep.get("depth_ppm")

    a = np.load(lcs[0])
    time, flux = a[:, 0].astype(float), a[:, 1].astype(float)
    flux = flux / float(np.nanmedian(flux))       # driver normalization
    epoch, _time_ref = _match_time_ref(ep["epoch_reduced"], period, time)
    depth_seed_rel = (depth_ppm / 1e6) if (depth_ppm and depth_ppm > 0) else None
    cfg = config.load_config(os.path.join(_ROOT, "inhouse", "config.yaml"))
    fit_cfg = cfg["fit"]
    med_cfg = cfg["median_conditioning"]
    width_phase = (med_cfg.get("width_phase_dur_factor", 1.5)
                   * duration_days / period)

    print("=" * 76)
    print("TIC %016d p%d   SPOC: period=%.4f d  epoch(reduced)=%.6f  "
          "duration=%.4f d  depth=%s ppm  ntrans=%s  snr=%s" %
          (tic, planet, period, ep["epoch_reduced"], duration_days,
           "%.0f" % depth_ppm if depth_ppm else "?",
           ep.get("ntransits"), ep.get("snr")))

    for tag, flx in (("alt", flux),
                     ("med", _median_condition(
                         time, flux, period, epoch, width_phase,
                         half=int(med_cfg.get("window_half_points", 2)),
                         nsig=float(med_cfg.get("outlier_sigma", 4.0)),
                         protect_fac=float(med_cfg.get(
                             "protect_width_factor", 2.5))))):
        # (2) SPOC geometry depth
        n_in, depth, sigma = _depth_at_geom(
            time, flx, period, epoch, max(duration_days, 1e-9) * 1.5)
        win_i, win_d = _deepest_window(
            time, flx, period, epoch, 1.5 * duration_days / period)[:2]
        win_off = min(abs(win_i - 100), 200 - abs(win_i - 100)) / 200.0
        print("  %-3s SPOC-geom: n_in=%6d depth=%9.1f ppm  bin-scatter=%6.1f ppm"
              "  -> ~%+.1f sigma | deepest 1.5xdur window: %.0f ppm at |phase-c|=%.3f"
              % (tag, n_in, depth * 1e6, sigma * 1e6,
                 depth / sigma if (depth == depth and sigma) else float("nan"),
                 win_d * 1e6, win_off))
        # (3) engine fit
        fr = _fit(time, flx, period, epoch, duration_days, depth_seed_rel,
                  fit_cfg)
        if not fr["ok"]:
            print("  %-3s engine fit: FAILED (returned None)" % tag)
            continue
        n_in_f, depth_f, _ = _depth_at_geom(
            time, flx, period, fr["epoch"], max(fr["bigT_days"], 1e-9) * 1.5)
        print("  %-3s engine fit: depth=%9.1f ppm  epoch=%.6f (d %.2f vs SPOC)  "
              "bigT=%.4f d litT=%.4f d | flux@fit-geom: n_in=%d depth=%.1f ppm"
              % (tag, fr["depth_rel"] * 1e6, fr["epoch"],
                 round((fr["epoch"] - epoch) % period, 2),
                 fr["bigT_days"], fr["litT_days"], n_in_f, depth_f * 1e6))


def main(argv: list[str]) -> int:
    if not argv:
        argv = ["329170577:1", "115182469:1", "356980226:3",
                "233680607:2", "428251130:1"]
    for spec in argv:
        tic_s, _, pn_s = spec.partition(":")
        audit_row(int(tic_s), int(pn_s or 1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
