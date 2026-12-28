#!/usr/bin/env python
"""Full-population no-page audit for the 1k S14-86 sample (2026-11-08).

Extends the 5-row Tier-1 audit (tier1_flat_audit.py) to EVERY no-page row in
all four sampled sets (Tier 1 / Tier 2 / Tier 3 / Flux Triage no-pass).

Question answered per row: does the saved batch flux (the exact input our
driver consumed -- runs/archive/inhouse_1k_s14_86_2026-11-05/<dir>/lc_*.npy) carry a
real, recurrent in-transit dip at the SPOC TCE geometry, or is the flat/no-
signal verdict consistent with a signal-less flux?

Method (deterministic, no fitting -- the fits' depth-0 settlement is already
established as the cause of the verdict):
  1. normalize the saved flux (median divisor, as the driver does)
  2. per transit (k): median in-transit depth vs a LOCAL out-of-transit
     baseline, windows probe-faithful: |t-mid| < dur/2*1.1 for in-transit,
     the 1.1..5x half-width band for the local baseline;  z = depth/sigma_local
  3. pooled proxy significance = median_z / (std_z / sqrt(n_transits))
  4. deepest 1.5xduration window on the binned fold + its phase offset,
     used only as a weak-signal tie-breaker (sparse phase coverage makes the
     coarse fold untrustworthy once per-k evidence at geometry exists)

Classification:
  STRONG        >=2 transits with z>=3   (or ntrans<=2 with one transit
                  z>=4)                       -> the flux carried the signal;
                                                flat verdict = FIT/ENGINE
                                                divergence -> parity candidate
  MARGINAL      some transits with z>=2 but no STRONG
  NO-SIGNAL     otherwise (or a solid feature clearly off the TCE geometry)

Output: runs/archive/inhouse_1k_s14_86_2026-11-05/nopage_audit_20261108.csv +
a per-set summary table (which sets need a deeper fitting-level audit).
"""

from __future__ import annotations

import csv
import glob
import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
sys.path.insert(0, os.path.join(_ROOT, "inhouse"))

from modshift_tess import parse_dvxml  # noqa: E402

WORKDIR = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_2026-11-05")
XML_DIR = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/"
           "data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/"
           "multi-sector/multisector_s0014-s0086")
MASTER = os.path.join(_ROOT, "data",
                      "tess-spoc-2min-tces_sample-1k_uniform-sampling-250-"
                      "per-set_11-3-2026_1517.csv")


def _phase_centered(t: np.ndarray, period: float, epoch: float) -> np.ndarray:
    ph = (t - epoch) / period
    return ph - np.floor(ph + 0.5)


def row_audit(tic: int, planet: int, tier: str) -> dict | None:
    """Audit one no-page row; None if inputs missing or ephemeris invalid."""
    d = "%s/%016d_S14-86_2min" % (WORKDIR, tic)
    lcs = glob.glob(os.path.join(d, "lc_*.npy"))
    xmls = glob.glob(os.path.join(XML_DIR, "*%016d*_dvr.xml" % tic))
    if not lcs or not xmls:
        return None
    try:
        ep = parse_dvxml(xmls[0], planet)
    except ValueError:
        return None
    period = float(ep["period"])
    dur_d = float(ep.get("duration_days") or 0.0)
    dep = ep.get("depth_ppm")
    ntr = ep.get("ntransits")
    snr = ep.get("snr")
    if period <= 0 or dur_d <= 0:
        return None

    a = np.load(lcs[0])
    time, flux = a[:, 0].astype(float), a[:, 1].astype(float)
    flux = flux / float(np.nanmedian(flux))
    # Probe-faithful windows (2026-11-08 fix): in-transit = |t-mid| < dur/2*1.1
    # (just over the transit box); local baseline band = 1.1..5x that
    # half-width.  The earlier half-width dur*1.2/period was ~2x the transit
    # box and diluted clear z~3-4 dips to z~1 (verified on 417646390 p1 vs
    # the direct per-transit probes: 0.86 measured here vs 2.9-4.3 per
    # transit with the narrow window).
    hh = dur_d * 1.1 / 2.0 / period          # in half-width, phase units
    epoch = float(ep["epoch_reduced"])
    ph = _phase_centered(time, period, epoch)
    k_of = (np.floor((time - epoch) / period + 0.5)).astype(np.int64)
    m_in = np.abs(ph) < hh
    in_k, in_f = k_of[m_in], flux[m_in]
    m_out = (np.abs(ph) >= hh) & (np.abs(ph) < 5.0 * hh)
    out_k, out_f = k_of[m_out], flux[m_out]
    if in_k.size == 0:
        return {"tic": tic, "planet": planet, "set": tier, "class":
                "NO-SIGNAL", "spoc_depth_ppm": "%.0f" % dep if dep else "",
                "spoc_snr": "%.1f" % snr if snr is not None else "",
                "spoc_ntrans": ntr if ntr is not None else "",
                "ntrans_measured": 0, "median_transit_z": "", "n_z2": 0,
                "n_z3": 0, "deepest_win_z": "", "deepest_win_offgeom": ""}

    # per-transit z against a local baseline
    ks = np.unique(in_k)
    ks = ks[np.isin(ks, np.unique(out_k))]
    per_z = []
    for i, k in enumerate(ks):
        lo_k, hi_k = ks[i], (ks[i + 1] if i + 1 < len(ks) else ks[i] + 1)
        f_in = in_f[(in_k >= lo_k) & (in_k < hi_k)]
        f_out = out_f[(out_k >= lo_k) & (out_k < hi_k)]
        if f_in.size < 10 or f_out.size < 50:
            continue
        base = float(np.median(f_out))
        sig = float(np.std(f_out))
        if sig <= 0:
            continue
        per_z.append((base - float(np.median(f_in))) / sig)
    per_z = np.array(per_z) if per_z else np.array([np.nan])
    n_sig3 = int(np.sum(per_z >= 3.0))
    n_sig2 = int(np.sum((per_z >= 2.0) & (per_z < 3.0)))
    med_z = float(np.nanmedian(per_z))
    pooled = (med_z / (float(np.std(per_z)) / np.sqrt(len(per_z)))) \
        if (len(per_z) >= 2 and float(np.std(per_z)) > 0) else float("nan")

    # deepest window on the binned fold
    nb = 200
    edges = np.linspace(-0.5, 0.5, nb + 1)
    med = np.full(nb, np.nan)
    for bi in range(nb):
        m = (ph >= edges[bi]) & (ph < edges[bi + 1])
        if m.sum() >= 3:
            med[bi] = np.median(flux[m])
    fin = med[np.isfinite(med)]
    win_z = win_off = float("nan")
    if fin.size:
        base = float(np.median(fin))
        sigb = max(float(np.std(fin - base)), 1e-9)
        win_w = min(1.5 * dur_d / period, 0.25)   # 1.5x-duration window
        hw = max(1, int(round(win_w * nb / 2.0)))
        best_i, best_z = 0, -np.inf
        for i in range(nb):
            vals = med[(np.arange(i - hw, i + hw + 1)) % nb]
            vals = vals[np.isfinite(vals)]
            if not vals.size:
                continue
            z = (base - float(np.mean(vals))) / sigb
            if z > best_z:
                best_i, best_z = i, z
        win_z = best_z
        win_off = min(abs(best_i - nb // 2), nb - abs(best_i - nb // 2)) / nb

    n_events = len(per_z)
    if (n_sig3 >= 2 or (n_events <= 2 and n_sig3 >= 1 and med_z >= 4.0)) \
            and med_z >= 2.0:
        # STRONG = a CONSENSUS dip at the TCE geometry: >=2 transits at z>=3
        # (or the ntrans<=2 case at z>=4) and the median transit itself at
        # z>=2.  The median requirement filters outlier-driven flags:
        # 137205922 p2 has 83 transits at median z~0.24 with 2 z>=3 outliers
        # (noise); every genuine row (15692883, 417646390, 169461816,
        # 75878355, 428251130, 71847068) has median z>=3.2.
        cls = "STRONG"
    elif n_sig2 >= 1:
        cls = "MARGINAL"
    else:
        cls = "NO-SIGNAL"
    if cls != "STRONG" and n_sig3 == 0 \
            and not np.isnan(win_off) and win_off > 0.05 \
            and not np.isnan(win_z) and win_z >= 2.0:
        # Off-geometry flag: per-k signal AT geometry is weak (n_sig3 == 0)
        # but a solid deep window exists elsewhere on the coarse fold, i.e.
        # "there is a feature, but not at the TCE epoch".  With sparse phase
        # coverage the 200-bin fold is mostly empty and win_off is
        # untrustworthy, so decisive per-k evidence at geometry always wins
        # (75878355 p2: z 2.5-3.5 at the predicted mid-times, 18/22 transits).
        cls = "NO-SIGNAL(off-geom)"

    return {
        "tic": tic, "planet": planet, "set": tier, "class": cls,
        "spoc_depth_ppm": "%.0f" % dep if dep else "",
        "spoc_snr": "%.1f" % snr if snr is not None else "",
        "spoc_ntrans": ntr if ntr is not None else "",
        "ntrans_measured": n_events,
        "median_transit_z": "%.3f" % med_z,
        "pooled_z_proxy": "%.1f" % pooled if pooled == pooled else "",
        "n_z2": n_sig2, "n_z3": n_sig3,
        "deepest_win_z": "%.1f" % win_z if win_z == win_z else "",
        "deepest_win_offgeom": "%.3f" % win_off if win_off == win_off else "",
    }


def main() -> int:
    with open(MASTER) as fh:
        body = [l.strip().split(",") for l in fh if not l.startswith("#")]
    hdr = body[0]
    si = hdr.index("sampled_set")
    out: list[dict] = []
    for p in body[1:]:
        if len(p) < 12:
            continue
        tic, planet, run, mode, tier = int(p[1]), int(p[2]), p[5], p[11], \
            p[si]
        d = "%s/%016d_S%s_%s" % (WORKDIR, tic, run, mode)
        has = all(os.path.exists(
            "%s/modshift_%016d_%02d_S%s_%s_%s.stats.json" % (d, tic, planet,
                                                             run, mode, x))
            for x in ("alt", "med"))
        if has:
            continue
        r = row_audit(tic, planet, tier)
        if r is None:
            out.append({"tic": tic, "planet": planet, "set": tier,
                        "class": "MISSING-INPUTS"})
            continue
        out.append(r)

    csv_out = os.path.join(WORKDIR, "nopage_audit_20261108.csv")
    keys = ["tic", "planet", "set", "class", "spoc_depth_ppm", "spoc_snr",
            "spoc_ntrans", "ntrans_measured", "median_transit_z",
            "pooled_z_proxy", "n_z2", "n_z3", "deepest_win_z",
            "deepest_win_offgeom"]
    with open(csv_out, "w", newline="") as fh:
        wtr = csv.DictWriter(fh, fieldnames=keys)
        wtr.writeheader()
        for r in out:
            wtr.writerow({k: r.get(k, "") for k in keys})

    sets_order = ["Tier 1", "Tier 2", "Tier 3", "Flux Triage (no pass)"]
    print("%-22s %8s %8s %8s %8s   %s" %
          ("set", "no-page", "STRONG", "MARG", "NO-SIG", "fit-level audit?"))
    for s in sets_order:
        sub = [r for r in out if r["set"] == s]
        st = sum(1 for r in sub if r["class"] == "STRONG")
        ma = sum(1 for r in sub if r["class"] == "MARGINAL")
        no = len(sub) - st - ma
        need = "YES (%d)" % st if st else ("maybe" if ma else "no")
        print("%-22s %8d %8d %8d %8d   %s" % (s, len(sub), st, ma, no, need))
    print("\nSTRONG rows (parity-audit candidates):")
    for r in out:
        if r["class"] == "STRONG":
            print("  %s  %016d p%d  depth=%s ppm  snr=%s  ntr=%s -> %s  "
                  "med_z=%s  n_z3=%s  win_off=%s" %
                  (r["set"][:9], r["tic"], r["planet"], r["spoc_depth_ppm"],
                   r["spoc_snr"], r["spoc_ntrans"], r["class"],
                   r["median_transit_z"], r["n_z3"],
                   r["deepest_win_offgeom"]))
    print("\nwrote %d rows -> %s" % (len(out), csv_out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
