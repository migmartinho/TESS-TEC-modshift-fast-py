"""Zoom-panel PHASE diagnostic: 427240420 p1 S14-86 2min (alt + med).

The user reports a clear horizontal (phase) deviation between the plotted
transit MODEL and the plotted (binned) DATA in the Primary / Odd / Even
zoom panels of the in-house pages (both detrends) -- a deviation that is
absent from the TEC pages.  This script QUANTIFIES exactly that:

  * drives the production in-house page builder (inhouse/modshift_tess.py,
    --dvt mode, the same CLI as the sme50 batch) for this row, with a probe
    installed on ``modshift_page._zoom`` that captures every panel's
    (center, window, binned data, drawn model array + model_dx, scale);

  * for each of the Primary / Odd / Even panels of both pages, computes in
    the panel's own x-frame:
        - the drawn MODEL dip centre (model curve clipped to the window),
        - the plotted DATA dip centre (binned curve clipped to the window),
        - the offset, in phase cycles and minutes;

  * measures the equivalent quantities on the TEC side directly from the
    chain's published fit arrays (tess_trpzdfit col 1/2/3): the TEC model
    dip centre (col-3 trapezoid), the TEC data dip centre (col 2) and the
    offset -- for comparison.

Everything is written under
runs/analysis/tec_chain_sme50_20261029/inhouse/0000000427240420_S14-86_2min/phase_diag/

Usage:
    ./.venv/bin/python tests/agent/probes/zoom_phase_diag_427240420.py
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

TIC = "427240420"
RUN = os.path.join(REPO, "runs", "tec_chain_sme50_20261029", "tec",
                   "0000000427240420_p1_S14-86_2min")
DVT = os.path.join(RUN, "spoc-data", "sector-014-086", "dv-time-series",
                   "tess2019199201929-s0014-s0086-0000000427240420-00971_dvt.fits")
XML = os.path.join(RUN, "spoc-data", "sector-014-086", "dv-results",
                   "tess2019199201929-s0014-s0086-0000000427240420-00971_dvr.xml")
OUT = os.path.join(REPO, "runs", "tec_chain_sme50_20261029", "inhouse",
                   "0000000427240420_S14-86_2min", "phase_diag")
TESS_FILES = {
    # file-1 == iteration-1 '_med' page input; file-2 == alt page input
    # (identified by per-row fit depth 117382 vs 118376 ppm, per the
    # established mapping in the sme50 evidence chain).
    "med": os.path.join(RUN, "spocvet", "sector14-86", "S-1", "427240",
                        "tess_trpzdfit_0000000427240420_01_1.txt"),
    "alt": os.path.join(RUN, "spocvet", "sector14-86", "S-1", "427240",
                        "tess_trpzdfit_0000000427240420_01_2.txt"),
}


def _dip_center(x: np.ndarray, y: np.ndarray, halfwidth: float = 0.25) -> float | None:
    """Centred dip-floor centre (phase cycles) of an (x, y) curve in the
    neighbourhood of phase 0: the mean of the bottom-10%-of-span bins,
    wrapped about their own median (same floor rule as
    ``modshift_page._model_dip_center`` / ``_roundflat_model``).  None when
    the neighbourhood carries no dip."""
    xc = (np.asarray(x, float) + 0.5) % 1.0 - 0.5
    w = np.abs(xc) < halfwidth
    if not w.any():
        return None
    yw = np.asarray(y, float)[w]
    lo = float(np.nanmin(yw))
    span = max(float(np.nanmax(yw)) - lo, 1e-12)
    bot = yw <= lo + 0.10 * span
    if not bot.any():
        return None
    bx = xc[w][bot]
    c = float(np.median(bx))
    return float(np.mean(bx - np.round(bx - c)))


def _window_dip_center(mx: np.ndarray, my: np.ndarray,
                       xlo: float, xhi: float) -> float | None:
    """Dip-floor centre of a model/data curve CLIPPED to the panel window
    [xlo, xhi] (exactly what the zoom panel displays)."""
    m = (mx >= xlo) & (mx <= xhi)
    if not m.any():
        return None
    yy = np.asarray(my, float)[m]
    lo = float(np.nanmin(yy))
    span = max(float(np.nanmax(yy)) - lo, 1e-12)
    bot = yy <= lo + 0.10 * span
    if not bot.any():
        return None
    xx = np.asarray(mx, float)[m][bot]
    c = float(np.median(xx))
    return float(np.mean(xx - np.round(xx - c)))


def main() -> int:
    os.makedirs(OUT, exist_ok=True)

    # ---------------- probe the zoom panels ----------------
    CALLS: list[dict] = []
    orig_zoom = mp._zoom

    def _probe_zoom(ax, title: str, center: float, bins,
                    model_phase, model_ppm, bins_dx, model_dx: float,
                    scale: float, durophase: float,
                    halves=None, window=None, xlab: bool = True,
                    ylab: bool = True) -> None:
        CALLS.append(dict(
            title=str(title), center=float(center),
            bins_dx=[float(d) for d in bins_dx],
            model_dx=float(model_dx), scale=float(scale),
            durophase=float(durophase),
            window=None if window is None else [float(window[0]), float(window[1])],
            bx=np.asarray(bins[0], float).copy(),
            by=np.asarray(bins[1], float).copy(),
            mx=np.asarray(model_phase, float).copy(),
            my=np.asarray(model_ppm, float).copy(),
        ))
        return orig_zoom(ax, title, center, bins, model_phase, model_ppm,
                         bins_dx, model_dx, scale, durophase, halves=halves,
                         window=window, xlab=xlab, ylab=ylab)

    mp._zoom = _probe_zoom
    argv = ["--dvxml", XML, "--dvt", DVT, "--planet", "1",
            "--config", os.path.join("inhouse", "config.yaml"),
            "-o", os.path.join(OUT, "diag_alt")]
    rc = mt.main(argv)
    mp._zoom = orig_zoom
    if rc != 0:
        print("driver failed (rc=%d)" % rc)
        return rc
    print("\n=== probe captured %d zoom panels ===" % len(CALLS))

    # ---------------- per-panel phase offsets ----------------
    stats_alt = json.load(open(os.path.join(OUT, "diag_alt.stats.json")))
    stats_med = json.load(open(os.path.join(OUT, "diag_med.stats.json")))
    P = float(stats_alt["period_days"])
    min_per_cycle = P * 1440.0

    # driver page order: page 1 = alt (iteration 2), page 2 = med
    pages = [("alt", stats_alt, CALLS[:6]), ("med", stats_med, CALLS[6:12])]
    results = []
    for pname, stats, calls in pages:
        period = float(stats["period_days"])
        To = float(stats["fit"]["To_days"])
        # engine frame epoch (post step-back): To - ceil((To - tmin)/P)*P;
        # tmin = 1738.6585770 for this visit -> nstep = 1.
        dip_min = lambda cyc: cyc * min_per_cycle
        row = {"page": pname, "period": period, "To_fit": To, "panels": {}}
        for c in calls:
            if c["title"] not in ("Primary", "Odd", "Even"):
                continue
            if c["window"] is not None:
                xlo, xhi = c["center"] + c["window"][0], c["center"] + c["window"][1]
            else:
                w = 1.5 * c["durophase"]
                xlo, xhi = c["center"] - w, c["center"] + w
            xd = c["bx"] + c["bins_dx"][0]
            data_c = _window_dip_center(xd, c["by"], xlo, xhi)
            model_c = _window_dip_center(c["mx"] + c["model_dx"],
                                         c["my"] * c["scale"], xlo, xhi)
            off = None if (data_c is None or model_c is None) else (data_c - model_c)
            row["panels"][c["title"]] = {
                "center": c["center"], "xlo": xlo, "xhi": xhi,
                "model_dx": c["model_dx"], "scale": c["scale"],
                "data_dip": data_c, "model_dip": model_c,
                "offset_cycles": off,
                "offset_min": None if off is None else off * min_per_cycle,
            }
        results.append(row)

    # ---------------- detail dumps: profiles around phase 0 ----------------
    # The panel model curve is a periodic (or single-transit) curve; inspect
    # the raw (x, y) of both the drawn model and the binned data near phase 0
    # to see EXACTLY where the dip sits, for the Primary and Odd/Even panels.
    dump_path = os.path.join(OUT, "zoom_profiles.json")
    prof = {}
    for pi, (pname, stats, calls) in enumerate(pages):
        for c in calls:
            if c["title"] not in ("Primary", "Odd", "Even"):
                continue
            if c["title"] == "Primary" and pi == 1:
                pass  # both pages' primaries wanted, so no skip
            xlo = c["center"] + c["window"][0]
            xhi = c["center"] + c["window"][1]
            key = "%s_%s" % (pname, c["title"])
            mx_win = (c["mx"] + c["model_dx"]) * min_per_cycle
            my_win = c["my"] * c["scale"]
            selm = (mx_win >= (xlo - 0.02) * min_per_cycle) & \
                   (mx_win <= (xhi + 0.02) * min_per_cycle)
            xdb = (c["bx"] + c["bins_dx"][0]) * min_per_cycle
            ydb = c["by"]
            seld = (xdb >= xlo * min_per_cycle) & (xdb <= xhi * min_per_cycle)
            # model array near phase 0: all model samples within +/-60 min
            mx0 = c["mx"] * min_per_cycle
            selm0 = (mx0 >= -70.0) & (mx0 <= 70.0)
            # the flat (model-minimum) set of the WHOLE model array
            mn_full = float(np.nanmin(c["my"]))
            depth = -mn_full if mn_full < 0 else float(np.nanmax(c["my"]))
            flat = np.abs(c["my"] - mn_full) <= 0.001 * max(abs(depth), 1e-12)
            prof[key] = {
                "page": pname,
                "n_model_pts": int(c["mx"].size),
                "model_x_range_min": [float(np.nanmin(c["mx"] * min_per_cycle)),
                                      float(np.nanmax(c["mx"] * min_per_cycle))],
                "model_min_ppm": mn_full,
                "n_flat": int(flat.sum()),
                "flat_x_mean_min": float(np.mean(c["mx"][flat] * min_per_cycle)) if flat.any() else None,
                "flat_x_min_min": float(np.min(c["mx"][flat] * min_per_cycle)) if flat.any() else None,
                "flat_x_max_min": float(np.max(c["mx"][flat] * min_per_cycle)) if flat.any() else None,
                "model_n70": {"x_min": [round(float(v), 3) for v in mx0[selm0]],
                              "y_ppm": [round(float(v), 1) for v in c["my"][selm0]]},
                "data_bins": {"x_min": [round(float(v), 3) for v in xdb[seld]],
                              "y_ppm": [round(float(v), 1) for v in ydb[seld]]},
            }
    with open(dump_path, "w") as fh:
        json.dump(prof, fh, indent=2, default=float)

    # ---------------- TEC side from the published fit arrays ----------------
    tec = {}
    for detend, path in TESS_FILES.items():
        arr = np.loadtxt(path, usecols=(0, 1, 2))
        t, flux, model = arr[:, 0], arr[:, 1], arr[:, 2]
        oot = float(np.median(model))
        depth = float(np.nanmax(oot - model))
        # the reference (primary) transit of the tess fit sits at the
        # discovery anchor ~1738.72802 (verified: first model dip instance);
        # isolate one transit window around it (no other transit inside).
        anchor = 1738.72802
        win = (t > anchor - 0.5 * P) & (t < anchor + 0.5 * P)
        tt, ff, mm = t[win], flux[win], (model[win] - oot)
        # model dip centre: floor midpoint of the trapezoid instance
        mlo = float(np.nanmin(mm))
        mspan = max(float(np.nanmax(mm)) - mlo, 1e-12)
        mbot = mm <= mlo + 0.10 * mspan
        m_c = float(np.median(tt[mbot])) if mbot.any() else None
        # data dip centre: deep points (bottom 10% of the dip span)
        dmin = float(np.nanmin(ff))
        dspan = max(float(np.nanmax(ff)) - dmin, 1e-12)
        bot = ff <= dmin + 0.10 * dspan
        d_c = float(np.median(tt[bot])) if bot.any() else None
        off = None if (m_c is None or d_c is None) else (m_c - d_c)
        tec[detend] = {"depth_ppm": depth, "model_dip_t": m_c,
                       "data_dip_t": d_c,
                       "offset_days": off,
                       "offset_min": None if off is None else off * 1440.0}

    out = {"inhouse_pages": results, "tec_side": tec}
    with open(os.path.join(OUT, "zoom_phase_diag.json"), "w") as fh:
        json.dump(out, fh, indent=2, default=float)

    # ---------------- report ----------------
    print("\n================ PHASE DIAGNOSIS: 427240420 p1 S14-86 2min ================")
    print("period = %.9f d  (%.2f min/cycle)" % (P, min_per_cycle))
    for row in results:
        print("\n-- in-house %s page (fit To = %.9f d) --" % (row["page"], row["To_fit"]))
        for pname in ("Primary", "Odd", "Even"):
            p = row["panels"].get(pname)
            if not p:
                continue
            om = (None if p["offset_min"] is None else "%.3f" % p["offset_min"])
            print("   %-6s  window=[%+.4f, %+.4f]  data dip=%+.5f  "
                  "model dip=%+.5f  model_dx=%+.5f scale=%.4f  "
                  "offset=%+0.5f cyc = %s min  (data - model)"
                  % (pname, p["xlo"], p["xhi"], p["data_dip"], p["model_dip"],
                     p["model_dx"], p["scale"], p["offset_cycles"], om))
    print("\n-- profile detail (model samples & binned data around phase 0) --")
    for pname, stats, calls in pages:
        for c in calls:
            if c["title"] != "Primary":
                continue
            key = "%s_%s" % (pname, c["title"])
            p = prof[key]
            print("\n   [%s Primary]  model pts=%d  x-range=[%.1f, %.1f] min  "
                  "model min=%.1f ppm" % (pname, p["n_model_pts"],
                                          p["model_x_range_min"][0],
                                          p["model_x_range_min"][1],
                                          p["model_min_ppm"]))
            print("     flat set: n=%d  mean x=%s min  min x=%s  max x=%s"
                  % (p["n_flat"],
                     None if p["flat_x_mean_min"] is None else "%.2f" % p["flat_x_mean_min"],
                     None if p["flat_x_min_min"] is None else "%.2f" % p["flat_x_min_min"],
                     None if p["flat_x_max_min"] is None else "%.2f" % p["flat_x_max_min"]))
            m = p["model_n70"]
            print("     model near 0 (x_min, y_ppm): "
                  + "  ".join("(%.1f,%d)" % (x, y) for x, y in zip(m["x_min"], m["y_ppm"])))
            b = p["data_bins"]
            print("     data bins (x_min, y_ppm):  "
                  + "  ".join("(%.1f,%d)" % (x, y) for x, y in zip(b["x_min"], b["y_ppm"])))
    print("\n-- TEC side (published tess trpzdfit arrays) --")
    for detend in ("alt", "med"):
        d = tec[detend]
        om = (None if d["offset_min"] is None else "%.3f" % d["offset_min"])
        print("   %-4s  depth=%.1f ppm  model dip at t=%.6f  data dip at t=%.6f  "
              "offset=%s d = %s min (model - data)"
              % (detend, d["depth_ppm"], d["model_dip_t"], d["data_dip_t"],
                 d["offset_days"], om))
    print("\nwrote %s" % os.path.join(OUT, "zoom_phase_diag.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
