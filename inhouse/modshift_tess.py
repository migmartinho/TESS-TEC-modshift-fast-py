#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
modshift_tess.py
================
Drive modshift_page.py from a **real** TESS target using the **SPOC DV XML**
TCE ephemeris (the same values TEC consumes in gather_tce_fromdvxml.py) and a
TESS light curve from MAST (or one you supply).

There is NO transit search here.  The period / epoch / duration / depth are read
straight out of the SPOC discovery XML (`*_dvr.xml`), planet by planet, using
the identical namespace + modelParameter scheme as TEC:

    orbitalPeriodDays          -> period (days)
    transitEpochBtjd           -> epoch (BJD-TDB, but stored REDUCED: value = BJD-2457000)
    transitDurationHours       -> duration (hours -> days)
    transitDepthPpm            -> depth (ppm)

Epoch note: SPOC writes the epoch as `transitEpochBtjd = BJD_TDB - 2457000`
(J2000.0 reduced).  TEC reduces other epochs the same way to compare (see
federate_knownPWtce.py `gtEpc = f2 - 2457000`).  This driver adds the 2457000
back so the epoch is in the same BJD-TDB reference as the MAST light-curve time
axis.

Inputs
------
Ephemeris, choose ONE:
    --dvxml PATH      local SPOC DV XML (plain .xml or .xml.gz)
    --tic TIC [--sector N]   fetch the `_dvr.xml` for that TIC/sector from MAST
Light curve, choose ONE:
    --lc FILE         2 col (time flux) or 3 col (time flux model)
    --mast [--name NAME | --tic TIC] [--sector N ...]
                      download the TESS SPOC PDCSAP light curve via lightkurve
    (if neither LC source is given and a TIC is known, defaults to a MAST fetch)

Requires (for the MAST paths):  pip install lightkurve astropy
The page itself needs only numpy + matplotlib.

Examples
--------
  # local DV XML + local light curve (time flux), planet 1
  python modshift_tess.py --dvxml TIC..._s22_dvr.xml --lc timeflux.txt -o out.pdf

  # everything from MAST for TOI-1806 (TIC 166648874), sector 22
  python modshift_tess.py --name TOI-1806 --tic 166648874 --sector 22 -o out.pdf
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import tempfile
import time as _time
import warnings
import xml.etree.ElementTree as ET
from typing import Any

# The in-house modules (config, dvt_fluxes, modshift_page, ...) live in the
# same directory as this driver.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import config  # noqa: E402
import numpy as np

NS = {"ns": "http://www.nasa.gov/2018/TESS/DV"}
JD2000 = 2457000.0


def _match_time_ref(epoch_reduced: float, period: float | None,
                    t: np.ndarray) -> tuple[float, str]:
    """Return (epoch_in_lc_time, reference) so that a transit time falls inside the LC span.

    The LC time axis may be BJD-TDB (~2.46e6), reduced BJD (BJD-2457000, ~1.9e3)
    or MJD (~5.9e4).  The DV-XML epoch is stored REDUCED (BJD-TDB - 2457000).

    A candidate reference is accepted when epoch + k*P falls inside the
    light-curve time span for some integer k.  For short-period ephemerides
    (dense transit grids whose epoch is far from the LC span) ANY reference
    contains a transit, so the winning reference is the one with the SMALLEST
    |k| -- the transit grid closest to the span, i.e. the one whose time
    reference actually matches the light-curve time axis.  (Earlier code
    restricted k to [-3, +3], which silently failed whenever the epoch was
    more than ~3 periods from the span, e.g. P ~ 1.2 d with a 2018 epoch.)"""
    t0, t1 = float(np.nanmin(t)), float(np.nanmax(t))
    bases = {
        "BJD_TDB": epoch_reduced + JD2000,
        "BJD-2457000": epoch_reduced,
        "MJD": epoch_reduced + JD2000 - 2400000.5,
    }
    best = None                      # (abs_k, ref, base) -- smaller |k| wins
    for ref, base in bases.items():
        if period is None or period <= 0 or not np.isfinite(period):
            if t0 - 1e-4 <= base <= t1 + 1e-4:
                cand = (0, ref, base)
            else:
                continue
        else:
            kmin = int(np.floor((t0 - base) / period)) - 1
            kmax = int(np.ceil((t1 - base) / period)) + 1
            if kmin > kmax or kmax - kmin > 1_000_000:
                continue
            k = int(round((0.5 * (t0 + t1) - base) / period))
            k = min(max(k, kmin), kmax)
            tr = base + k * period
            if not (t0 - 1e-4 <= tr <= t1 + 1e-4):
                continue
            cand = (abs(k), ref, base)
        if best is None or cand < best:
            best = cand
    if best is None:
        raise SystemExit(
            "cannot determine the light-curve time reference (tried BJD-TDB, BJD-2457000, MJD)")
    return best[2], best[1]


# ============================================================================
#  DV XML parsing (mirrors gather_tce_fromdvxml.py, lines 205-302)
# ============================================================================
def _open_xml(path: str) -> Any:
    """Open a DV XML that may be gzipped (TEC handles both). Returns a file object."""
    # F6 (was: the gzip-sniff handle below was never closed -- one fd leak
    # per call): close the sniff stream before returning the real one.
    is_gz = str(path).endswith(".gz")
    if not is_gz:
        try:
            with open(path, "rb") as _sniff:
                is_gz = _sniff.read(2) == b"\x1f\x8b"
        except OSError:      # unreadable here: plain open() below reports it
            is_gz = False
    return gzip.open(path, "rb") if is_gz else open(path, "rb")


def _param(pres: ET.Element, name: str) -> tuple[float | None, float | None]:
    """Read a named modelParameter value (+ uncertainty, if present) from a fit node."""
    el = pres.find(
        "ns:allTransitsFit/ns:modelParameters/ns:modelParameter[@name='%s']" % name, NS
    )
    if el is None or el.get("value") is None:
        return None, None
    v = float(el.get("value"))
    u = None
    if el.get("uncertainty") is not None:
        try:
            u = float(el.get("uncertainty"))
        except (TypeError, ValueError):
            u = None
    return v, u


def parse_dvxml(path: str, planet_num: int = 1) -> dict[str, Any]:
    """Read one TCE's ephemeris from a SPOC DV XML.

    Returns a dict with period, epoch (BJD-TDB), duration_hours, duration_days,
    pulse_dur_hours (the TCE pulse duration from planetCandidate, or None),
    depth_ppm, planet_radius_earth, rp_over_rs, snr, ntransits, plus the reduced
    epoch for reference.
    """
    with _open_xml(path) as fh:
        tree = ET.parse(fh)
    root = tree.getroot()
    pres = root.find(
        "ns:planetResults[@planetNumber='{0:d}']".format(planet_num), NS
    )
    if pres is None:
        raise ValueError("planet %d not found in %s" % (planet_num, path))
    atfit = pres.find("ns:allTransitsFit", NS)
    if atfit is None:
        raise ValueError("allTransitsFit missing for planet %d in %s" % (planet_num, path))

    period, _ = _param(pres, "orbitalPeriodDays")
    ep_reduced, ep_u = _param(pres, "transitEpochBtjd")
    dur_h, dur_u = _param(pres, "transitDurationHours")
    depth_ppm, dep_u = _param(pres, "transitDepthPpm")
    rp_earth, _ = _param(pres, "planetRadiusEarthRadii")
    rp_rs, _ = _param(pres, "ratioPlanetRadiusToStarRadius")
    imp, _ = _param(pres, "minImpactParameter")
    snr = atfit.get("modelFitSnr")
    pc = pres.find("ns:planetCandidate", NS)
    oc = pc.get("observedTransitCount") if pc is not None else None
    ntransits = int(oc) if oc else None
    # The TCE pulse duration (planetCandidate attribute, hours) -- the chain's
    # sesmes uses max(pulsedur, fitdur) to size its smoothing window
    # (code/ses_mes_stats.py: searchDurationHours); absent -> None.
    pulse_h = pc.get("trialTransitPulseDurationInHours") if pc is not None else None
    pulse_dur_hours = float(pulse_h) if pulse_h is not None else None

    # Limb-darkening: SPOC stores one (usually 4-coefficient) nonlinear model
    # as a <limbDarkeningModel> element (a direct child of dvTargetResults).
    # Map its coefficient count to the ``tlc_model`` limb-darkening law.
    ld = None
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] == "limbDarkeningModel" and el.get("coefficient1") is not None:
            ld = el
            break
    u = law = None
    if ld is not None:
        co = [ld.get(a) for a in ("coefficient1", "coefficient2", "coefficient3", "coefficient4")]
        co = [float(x) for x in co if x is not None]
        if len(co) == 4:
            u, law = co, "nonlinear"      # TESS 4-coeff set = Claret nonlinear (1-sqrt(mu) ...)
        elif len(co) == 2:
            u, law = co, "quadratic"
        elif len(co) == 1:
            u, law = co, "linear"

    if None in (period, ep_reduced, dur_h, depth_ppm):
        raise ValueError("incomplete ephemeris for planet %d in %s" % (planet_num, path))

    epoch_bjd = ep_reduced + JD2000
    return {
        "period": period,
        "epoch": epoch_bjd,                  # BJD-TDB (same ref as MAST light-curve time)
        "epoch_reduced": ep_reduced,
        "epoch_unc": ep_u,
        "duration_hours": dur_h,
        "duration_days": dur_h / 24.0,
        "pulse_dur_hours": pulse_dur_hours,
        "depth_ppm": depth_ppm,
        "planet_radius_earth": rp_earth,
        "rp_over_rs": rp_rs,
        "impact_b": imp,
        "limb_u": u,
        "limb_law": law,
        "snr": float(snr) if snr is not None else None,
        "ntransits": ntransits,
    }


# ============================================================================
#  MAST helpers (lightkurve / astroquery)
# ============================================================================
def _import_mast() -> tuple[Any, Any]:
    """Import lightkurve + astroquery.mast (exit with advice if unavailable)."""
    try:
        import lightkurve as lk          # noqa
        from astroquery.mast import Observations  # noqa
    except ImportError as e:
        sys.exit("MAST path needs lightkurve+astropy:  pip install lightkurve astropy\n(%s)" % e)
    import lightkurve as lk
    from astroquery.mast import Observations
    return lk, Observations


def _resolve_tic(name: str, tic: str | int | None = None) -> str:
    """Resolve a MACE/TOI/catalog name to a TIC via a lightkurve archive search."""
    if tic:
        return str(int(tic))
    import lightkurve as lk
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for r in lk.search_lightcurve(name):
            tn = getattr(r, "target_name", None)
            if tn is None:
                continue
            for v in np.atleast_1d(tn).ravel().tolist():
                sv = str(v)
                if sv.isdigit():
                    return sv
    raise SystemExit("could not resolve a TIC from name=%r" % name)


def fetch_dvxml(tic: str, sector: int, dest: str | None = None,
                family: str | None = None) -> str:
    """Download the newest-run `_dvr.xml` for TIC+sector from MAST.

    The primary mechanism is the robust portal search + exact-name download
    (``inhouse/tec_products.py``), which does NOT depend on astroquery's
    ``download_file`` (the flaky/"frozen" path) and always picks the newest
    SPOC reprocessing run for the sector.  An astroquery search-based
    fallback is retained (selecting the newest run, not ``hits[0]``).

    Parameters
    ----------
    tic : str
        TIC id (padded or not).
    sector : int
        Sector.
    dest : str or None
        Desired local path; defaults to a file in the system temp dir.
    family : str or None
        F5: SPOC family to look up (``"2min"``/``"ffi"``); None = any family.
        (Before F5 the lookup was pinned to ``"2min"``; the FFI path could
        never find a ``hlsp_tess…`` product this way.)

    Returns
    -------
    str
        A local path holding the downloaded DV XML.
    """
    dest = dest or os.path.join(
        tempfile.gettempdir(), "tic%s_s%04d_dvr.xml" % (tic, sector))
    dest_dir = os.path.dirname(os.path.abspath(dest)) or "."
    fam = family if family in ("2min", "ffi") else None
    # Robust portal path (independent of astroquery download_file).
    try:
        import tec_products
        tic16 = "%016d" % int(tic)
        fn = tec_products.mast_latest_product(
            tic16, "dvr.xml", sector=sector, family=fam or "2min")
        if fn is not None:
            got = tec_products.download_mast(fn, dest_dir)
            if got is not None:
                if os.path.abspath(got) != os.path.abspath(dest):
                    os.replace(got, dest)
                return dest
    except Exception as e:
        print("fetch_dvxml: portal path failed (%s: %s); trying astroquery"
              % (type(e).__name__, e), file=sys.stderr)
    # Fallback: astroquery search + download, selecting the newest run.
    from astroquery.mast import Observations
    obs = Observations.query_criteria(target_name=tic)
    allp = Observations.get_product_list(obs)
    tag = "s%04d" % sector
    try:
        import tec_products
        _fam_of = tec_products.family_of
    except Exception:      # noqa: BLE001 - no tec_products: unfiltered
        _fam_of = lambda _n: None
    hits = [p for p in allp
            if "dvr.xml" in str(p.get("productFilename", "")).lower()
            and tag in str(p.get("productFilename", ""))
            and (fam is None or _fam_of(str(p.get("productFilename"))) == fam)]
    if not hits:
        raise SystemExit("no _dvr.xml found for TIC %s sector %d on MAST" % (tic, sector))
    try:
        import tec_products
        best = max(hits, key=lambda p: tec_products._prod_recency(
            str(p.get("productFilename", ""))))
    except Exception:      # noqa: BLE001 - ranking is best-effort only
        best = hits[0]
    uri = best["dataURI"]
    Observations.download_file(uri, local_path=dest, cache=True, verbose=False)
    if not os.path.exists(dest):
        raise SystemExit("download of DV XML failed: %s" % uri)
    return dest


def load_lightcurve_mast(name: str | None = None, tic: str | int | None = None,
                         sector: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Return (time[BJD, days], flux) for a TESS target.

    Downloads the TESS SPOC PDCSAP light curve for the target (all sectors, or
    just `sector`) via lightkurve.  Prefer a catalog name (TOI-..., TIC ...) —
    a bare TIC number only works if lightkurve can resolve it."""
    import lightkurve as lk
    candidates = []
    if name:
        candidates.append(name)
    if tic:
        candidates.append(str(tic))
    if not candidates:
        raise SystemExit("need a --name or --tic to download a MAST light curve")

    last = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for cand in candidates:
            try:
                res = lk.search_lightcurve(cand, sector=[int(sector)] if sector else None,
                                           author="SPOC", cadence=120)
                if len(res) == 0:
                    continue
                obj = res.download()
                if obj is None:
                    continue
                if isinstance(obj, lk.LightCurveCollection):
                    obj = obj.combine()
                obj = obj.remove_nans()
                col = "pdcsap_flux" if getattr(obj, "pdcsap_flux", None) is not None else "flux"
                flux = getattr(obj, col)
                f = np.asarray(flux.value if hasattr(flux, "value") else flux, float)
                tc = obj.time
                if hasattr(tc, "jd1"):                      # astropy Time
                    t = np.asarray(tc.jd1 + tc.jd2, float)
                else:                                        # bare float (reduced BJD)
                    t = np.asarray(tc, float)
                if t.size >= 50 and np.all(np.isfinite(t)) and np.all(np.isfinite(f)):
                    return t, f
                last = "bad light curve: %d pts" % t.size
            except Exception as e:                            # try the next candidate form
                last = "%s: %s" % (type(e).__name__, e)
    raise SystemExit("no MAST SPOC light curve found for %r sector=%s (%s)"
                     % (candidates, sector, last))


# ============================================================================
#  DV median-filtered flux variant (iteration 1 input)
# ============================================================================
def _median_condition(time: np.ndarray, flux: np.ndarray,
                      period: float | None = None, epoch: float | None = None,
                      width_phase: float | None = None,
                      half: int = 2, nsig: float = 4.0,
                      protect_fac: float = 2.5) -> np.ndarray:
    """The 'DV median filtered' flavor of the flux that TEC iteration 1 uses
    (modshift_test.py: iteration 1 = DV median detrended light curves).
    Emulation of the median conditioning: isolated single-point outliers
    (deviating from the local +/-`half`-point median by more than `nsig` local
    MADs) are replaced by that local median, while slow structure and the
    transit events themselves are preserved (points within ~2.5 x the transit
    width of phase 0 or 0.5 are protected).  The result is a cleaner flux:
    fewer extreme spikes, slightly different fit, and a page whose range is
    set by the median-conditioned noise rather than the raw spikes."""
    flux = np.asarray(flux, float)
    n = flux.size
    if n < 2 * half + 1:
        return flux
    order = np.argsort(time)
    yf = flux[order]
    try:
        from numpy.lib.stride_tricks import sliding_window_view
        win = 2 * half + 1
        W = sliding_window_view(yf, win)
        med = np.median(W, axis=1)
        mad = 1.4826 * np.median(np.abs(W - med[:, None]), axis=1)
        mid = half
        resid = yf[mid:n - half] - med
        bad = np.abs(resid) > nsig * np.maximum(mad, 1e-12)
    except Exception:
        return flux
    # protect in-transit points (primary @ 0 and secondary @ 0.5)
    prot_s = np.zeros(n, dtype=bool)
    if width_phase and epoch is not None and period:
        ph = np.mod((time - epoch) / period, 1.0)
        ph = np.where(ph > 0.5, ph - 1.0, ph)
        ap = np.abs(ph)
        ap = np.where(ap > 0.5, 1.0 - ap, ap)      # distance to nearest 0 or 0.5
        prot_s = ap[order] < protect_fac * width_phase
    bad = bad & ~prot_s[mid:n - half]
    y2 = yf.copy()
    y2[mid:n - half] = np.where(bad, med, yf[mid:n - half])
    out = np.empty(n)
    out[order] = y2
    return out


# ============================================================================
#  main
# ============================================================================
def _write_page_stats(out_pdf: str, period: float, epoch: float, time_ref: str,
                      label: str, fit: dict[str, Any] | None,
                      full: dict[str, Any],
                      cfg: dict | None = None,
                      cfg_source: str | None = None) -> str:
    """Write a machine-readable stats summary next to a rendered page.

    Every page gets a sibling ``<page-stem>.stats.json`` carrying the
    ephemeris context, the trapezoid-fit parameters (when a fit was run),
    the full model-shift result vector (sig*, FA1/FA2, FRed, DMM, Shape, TAT,
    odd/even and left/right class depths, feature phases in period units,
    tdepth/depsig and the red-flag set), and -- when a config was in effect
    -- the fully-resolved configuration actually applied (``config``) plus
    its source (``config_source``), so every page's numbers travel with the
    knobs that produced them.

    Batch consumers (e.g. ``inhouse_page_wrapper.py``) read these instead of
    parsing the console output.

    Parameters
    ----------
    out_pdf : str
        Path of the page PDF just written.
    period : float
        Period in days (fixed by the seeds).
    epoch : float
        The page epoch (fitted ``To`` when a fit was run, else the seed) in
        ``time_ref`` units.
    time_ref : str
        Human-readable time reference of ``epoch``.
    label : str
        Target label shown in the page header.
    fit : dict or None
        ``trpz_fit`` result (keys ``epoch/depth/bigT/littleT/...``) or None
        when the page used a caller-supplied model.
    full : dict
        The ``make_modshift_page`` result vector (stats + flags inputs).

    Returns
    -------
    str
        The path of the JSON file written.
    """

    def _num(v: object) -> Any:
        """Coerce numpy scalars to JSON-safe Python numbers/bools."""
        if isinstance(v, (bool, np.bool_)):
            return bool(v)
        if isinstance(v, (int, np.integer)):
            return int(v)
        if isinstance(v, (float, np.floating)):
            f = float(v)
            return f if np.isfinite(f) else None
        return v

    stats = {
        "label": label,
        "period_days": _num(period),
        "epoch_days": _num(epoch),
        "epoch_reference": time_ref,
        "fit": (None if fit is None else {
            "To_days": _num(fit["epoch"]),
            "depth_ppm": _num(fit["depth"] * 1e6),
            "T14_days": _num(fit["bigT"]),
            "T23_days": _num(fit["littleT"]),
            "T23_over_T14": _num(fit["littleT"] / fit["bigT"]) if fit["bigT"] else None,
            "sigma_ppm": _num(fit.get("sigmadat", 0.0) * 1e6),
            "chi2": _num(fit.get("chi2", 0.0)),
        }),
        "stats": {k: _num(v) for k, v in full.items()
                  if not k.startswith("_") and k != "pdf"},
        "flags": {k: bool(v) for k, v in _flags_safe(full).items()},
        "flags_red": {k: v for k, v in _flags_safe(full).items() if v},
        "pdf": out_pdf,
    }
    if cfg is not None:
        stats["config_source"] = (os.path.abspath(cfg_source) if cfg_source
                                  else "built-in defaults")
        stats["config"] = cfg
    if out_pdf.lower().endswith(".pdf"):
        path = out_pdf[:-4] + ".stats.json"
    else:
        path = out_pdf + ".stats.json"
    with open(path, "w") as fh:
        json.dump(stats, fh, indent=2, sort_keys=False)
    return path


def _flags_safe(full: dict[str, Any]) -> dict[str, bool]:
    """Return the red-flag mapping for a page result (empty on failure).

    Parameters
    ----------
    full : dict
        ``make_modshift_page`` result vector.

    Returns
    -------
    dict
        Mapping flag-name -> bool for every rule (red where True); an empty
        dict if the result vector does not carry the needed keys.
    """
    import modshift_page as _ms
    try:
        return {k: bool(v) for k, v in _ms._flags(full).items()}
    except Exception:
        return {}


def _decline_on_conditioning(e: Exception, args) -> int:
    """Exit-3 "declined" for a conditioning-stage underflow (e.g. a DVT whose
    out-of-transit PDCSAP band is empty, so smoothn cannot estimate a smoothing
    parameter).  Mirrors the F1/F4 declined contract (reason to stderr + a
    ``<stem>.declined.json`` provenance record + the batch wrapper's exit-3 ->
    ``status: declined``), but fires BEFORE any page is built -- hence before
    the flat/no-usable-solution gates -- so it computes ``stem`` from ``args``.
    """
    reason = str(e)
    print("\nDECLINED (no statistics for this input): %s" % reason,
          file=sys.stderr)
    out = getattr(args, "out", "") or ""
    stem = (out[:-4] if out.lower().endswith(".pdf") else out) or \
           ("modshift_declined_p%02d" % int(getattr(args, "planet", 0) or 0))
    out_dir = os.path.dirname(os.path.abspath(stem)) or "."
    decl_path = os.path.join(out_dir, os.path.basename(stem) + ".declined.json")
    try:
        with open(decl_path, "w") as _fh:
            json.dump({
                "status": "declined",
                "reason": reason,
                "label": (getattr(args, "label", None)
                          or ("TIC %s TCE p%d" % (getattr(args, "tic", "?"),
                                                  int(getattr(args, "planet", 0) or 0)))),
                "tic": str(getattr(args, "tic", "")),
                "planet": int(getattr(args, "planet", 0) or 0),
                "config_source": (os.path.abspath(getattr(args, "config", None))
                                  if getattr(args, "config", None)
                                  else "built-in defaults"),
                "timestamp_utc": _time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                _time.gmtime()),
            }, _fh, indent=2)
        print("  wrote : %s" % decl_path)
    except OSError as _oe:      # noqa: BLE001
        print("  warning: could not write declined artifact: %s" % _oe,
              file=sys.stderr)
    return 3


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: build the modshift page(s) for one TESS target."""
    ap = argparse.ArgumentParser(
        description="TEC model-shift page for a TESS target using the SPOC DV XML ephemeris."
    )
    # ephemeris source
    ap.add_argument("--dvxml", help="local SPOC DV XML (.xml / .xml.gz) with the TCE ephemeris")
    ap.add_argument("--tic", type=int, help="TIC (used to fetch DV XML / light curve from MAST)")
    ap.add_argument("--sector", type=int, help="TESS sector (for MAST DV XML + light curve)")
    ap.add_argument("--mode", choices=["2min", "ffi"], default=None,
                    help="F5: SPOC data-mode family for MAST lookups. Default: "
                         "inferred from the --dvxml/--dvt filenames "
                         "(hlsp_tess... = FFI, tess<run_ts>... = 2-min), "
                         "falling back to 2-min.")
    ap.add_argument("--name", help="MACE/TOI/catalog name, e.g. TOI-1806")
    ap.add_argument("--planet", type=int, default=1,
                    help="planet number within the DV XML (default 1)")
    # light curve source
    ap.add_argument("--lc", help="light curve file: 2 col (time flux) or 3 col (time flux model)")
    ap.add_argument("--dvt", nargs="+",
                    help="SPOC DV time-series file(s) (tess..._dvt.fits), one visit or many "
                    "(federation mode): build BOTH flux variants exactly as the TEC pipeline "
                    "does (iteration 1 = 1+LC_DETREND -> '_med' page; iteration 2 = TEC "
                    "smoothn detrend of the PDCSAP column -> plain page)")
    ap.add_argument("--resamp", type=int, default=None,
                    help="dvts_bulk_resamp resample factor for --dvt "
                    "(default None = auto: normalised per file to the chain's "
                    "~10-minute point grid regardless of input cadence; pass 5 to "
                    "force the raw chain factor)")
    ap.add_argument("--chain-lc-dir", default=None,
                    help="directory holding the TEC chain's sesMes products for this "
                         "TIC/planet (tess_sesmes_{TIC}_{PN}.h5d and the sibling "
                         "tess_dvts_{TIC}_{PN}.h5d).  When given, those exact fit "
                         "inputs (altDetrend / lc_med_detrend at validData) are "
                         "consumed instead of the --dvt re-derivation -- the "
                         "definitive parity source (see dvt_fluxes."
                         "make_fluxes_from_sesmes); the chain's own sesMed products "
                         "are the ones modshift_test.py feeds its fit, so hard "
                         "multi-candidate targets (e.g. 18269802 p2) land in the "
                         "reference basin.  --dvt/--lc remain the standalone path.")
    ap.add_argument("--model", help="optional 1-D model array file (overrides depth/duration fit)")
    # optional manual overrides (win over DV XML if given)
    ap.add_argument("--period", type=float, default=None, help="override period (days)")
    ap.add_argument("--epoch", type=float, default=None, help="override epoch (BJD-TDB)")
    ap.add_argument("--duration", type=float, default=None, help="override duration (days)")
    ap.add_argument("--depth", type=float, default=None, help="override depth (ppm)")
    # page
    ap.add_argument("--shape", choices=["trapezoid", "box"], default="trapezoid")
    ap.add_argument("--label", default="")
    ap.add_argument("--config", default=None, metavar="YAML",
                    help="tunable-parameter configuration (thresholds, windows, "
                         "fit/conditioning settings).  Default: the bundled "
                         "inhouse/config.yaml.  The resolved config of the run "
                         "is written next to the output as <stem>.config.yaml "
                         "and embedded in every page's .stats.json.")
    ap.add_argument("-o", "--out", default="modshift_tess.pdf",
                    help="output stem for the iteration-2 (alternate-detrend) page. "
                          "Convention: modshift_<tic_id>_<planet>_<sector_run>_<detrend>.pdf, "
                          "e.g. modshift_0000000064214215_01_S75_alt.pdf; the iteration-1 page "
                          "is written to the sibling name with the detrend option swapped "
                          "(..._med.pdf). A stem with no _alt/_med suffix gets the legacy "
                          "<stem>_med.pdf")
    ap.add_argument("--timing-out", default=None, metavar="PATH",
                    help="when set, write a per-stage timing JSON to PATH (stages: "
                    "conditioning, trapezoid fit and page render per detrend; "
                    "substeps: LC load, med detrend, fit internals, and the page's "
                    "shift passes with the outlier-keep/correlation split).  Used by "
                    "the batch wrapper --timing mode.")
    args = ap.parse_args(argv)

    # F5 (ratified 2026-11-20): the SPOC data mode (family) is a property of
    # the DV products, NOT a global constant.  Resolve it once: an explicit
    # --mode wins; otherwise infer it from the --dvxml / --dvt filenames
    # (hlsp_tess... = FFI, tess<run_ts>... = 2-min, via family_of); the
    # production default when nothing says otherwise is "2min".  This is
    # threaded into the MAST fetch helpers (fetch_dvxml) so the FFI path
    # looks up FFI products and the 2-min path 2-min products (before F5
    # the 2-min family was hardcoded in the fetch).
    def _fam_of(p: Any) -> str | None:
        """The SPOC family of a filename, or None (non-SPOC spelling)."""
        if not p:
            return None
        try:
            import tec_products
            return tec_products.family_of(os.path.basename(str(p)))
        except Exception:      # noqa: BLE001 - missing module: fall to default
            return None
    family: str = "2min"
    if args.mode in ("2min", "ffi"):
        family = args.mode
    else:
        _f = _fam_of(args.dvxml)
        if _f is None:
            _dvt_list = ([args.dvt] if isinstance(args.dvt, str)
                         else list(args.dvt or []))
            for _d in _dvt_list:
                _f = _fam_of(_d)
                if _f is not None:
                    break
        if _f is not None:
            family = _f

    # -- per-stage + sub-step timing (populated when --timing-out is set) --
    TIMING: dict[str, Any] = {"stages": {}, "substeps": {}}
    t_main = _time.perf_counter()

    # ---- resolve TIC (needed if MAST is the source of anything) ----
    tic = None
    if args.tic:
        tic = str(int(args.tic))
    elif args.name:
        tic = _resolve_tic(args.name)

    # ---- ephemeris (DV XML first, else manual) ----
    ep = None
    if args.dvxml:
        ep = parse_dvxml(args.dvxml, args.planet)
    elif tic and args.sector:
        p = fetch_dvxml(tic, args.sector, family=family)
        print("DV XML: %s" % p)
        ep = parse_dvxml(p, args.planet)
    if ep is None:
        if not (args.period and args.epoch is not None and args.depth is not None
                and args.duration is not None):
            ap.error("need --dvxml, or (--tic --sector), or manual "
                     "--period/--epoch/--duration/--depth")
        ep = {
            "period": args.period, "epoch": args.epoch,
            "duration_days": args.duration, "duration_hours": args.duration * 24.0,
            "pulse_dur_hours": None,
            "depth_ppm": args.depth, "epoch_reduced": args.epoch,
            "manual": True,
        }

    period = args.period if args.period is not None else ep["period"]
    duration_days = args.duration if args.duration is not None else ep["duration_days"]
    depth_ppm = args.depth if args.depth is not None else ep["depth_ppm"]

    # ---- tunable configuration (thresholds, windows, fit/conditioning) ----
    # Default source: the bundled inhouse/config.yaml (the documented knob set;
    # its values equal the engine's parity defaults).  A --config file may
    # override any subset of them (unknown keys / bad types are hard errors).
    cfg_path = args.config
    if cfg_path is None:
        _bundled = os.path.join(_HERE, "config.yaml")
        if os.path.isfile(_bundled):
            cfg_path = _bundled
    try:
        cfg = config.load_config(cfg_path)
    except config.ConfigError as e:
        ap.error(str(e))
    cfg_n_over = config.overrides_count(cfg)
    print("config   : %s (%d override(s) vs the parity defaults)"
          % (os.path.abspath(cfg_path) if cfg_path else "built-in defaults",
             cfg_n_over))
    cond_cfg = cfg["conditioning"]
    med_cfg = cfg["median_conditioning"]
    fit_cfg = cfg["fit"]
    resamp_cfg = cond_cfg.get("resamp")

    # ---- light curve ----
    flux_med_dvt = None
    seed_epoch_bjd = None
    # Independent conditioning (2026-12-28): the alt page's smoothn conditioning
    # may decline (no usable out-of-transit band) while the med page is still
    # built.  Set in the --dvt branch when the DVT's alt conditioning underflows;
    # None for every other path (and for a healthy DVT).
    alt_conditioning_decline = None
    if args.chain_lc_dir:
        # Parity flux source: consume the TEC chain's own fit inputs (the
        # tess_sesmes / tess_dvts sesMes products that modshift_test.py reads,
        # at its validData mask) instead of re-deriving both flux variants
        # from the SPOC dvt product.  That re-derivation is a close but not
        # exact emulation of the chain's sesMes stage -- on the S14-86 hard
        # target 18269802 p2 it keeps 10877 valid points where the chain kept
        # 8122 and sits ~0.4-0.5 % off in the in-transit region, which pushes
        # the trapezoid fit into a confused basin (sign-flipped Pri, TAT 4.8).
        # Fed the chain's exact (time, flux, mask), the same engine matches
        # the TEC oracle to <=0.5 % on every alt-page stat.  The --dvt path
        # remains the standalone-production fallback (chain artifacts absent).
        import dvt_fluxes as dvtf

        if not tic:
            ap.error("--chain-lc-dir needs --tic (or --name) to build the "
                     "product filenames")
        tic_int = int(tic)
        ses_h5d = os.path.join(args.chain_lc_dir,
                               "tess_sesmes_%016d_%02d.h5d" % (tic_int, args.planet))
        dvts_h5d = os.path.join(args.chain_lc_dir,
                                "tess_dvts_%016d_%02d.h5d" % (tic_int, args.planet))
        if not (os.path.isfile(ses_h5d) and os.path.isfile(dvts_h5d)):
            ap.error("--chain-lc-dir %s does not contain "
                     "tess_sesmes_%016d_%02d.h5d and tess_dvts_%016d_%02d.h5d"
                     % (args.chain_lc_dir,
                        tic_int, args.planet, tic_int, args.planet))
        epoch_anchor = ((args.epoch - 2457000.0) if args.epoch is not None
                        else ep["epoch_reduced"])
        _t0 = _time.perf_counter()
        dvt = dvtf.make_fluxes_from_sesmes(ses_h5d, dvts_h5d, period,
                                           epoch_anchor)
        TIMING["stages"]["conditioning"] = _time.perf_counter() - _t0
        vd_ = dvt["vd"]
        time = dvt["time"][vd_]
        flux = dvt["flux_alt"][vd_]
        flux_med_dvt = dvt["flux_med"][vd_]
        model = None
        print("  --chain-lc-dir: exact chain fit inputs, %d valid points kept"
              % int(vd_.sum()))
        seed_epoch_bjd = epoch_anchor
    elif args.dvt:
        # The exact TEC pipeline fluxes from the SPOC DV time-series product:
        #   iteration 1 ('_med'): 1 + TCE_{planet}/LC_DETREND  (tess_dvts)
        #   iteration 2 (plain) : smoothn edge-detrend of PDCSAP (tess_sesmes)
        # Only VALID points are kept -- exactly what modshift_test feeds the fit
        # and the C++ tool (altDetrend[idxGd] / time[idxGd]).
        import dvt_fluxes as dvtf
        import tec_detrend as td     # for SmoothnUnderflow (conditioning decline)
        # dvt TCE TIME is 'BJD - 2457000' (TEC native reference); keep everything
        # in that reference so epochs display the way TEC pages show them
        # (e.g. 2796.457956 for TOI-3530).
        epoch_anchor = ((args.epoch - 2457000.0) if args.epoch is not None
                        else ep["epoch_reduced"])
        _t0 = _time.perf_counter()
        # Conditioning knobs come from the config (conditioning.*), the
        # parity values being the defaults; CLI --resamp still wins when set.
        resamp_eff = args.resamp if args.resamp is not None else resamp_cfg
        try:
            dvt = dvtf.make_fluxes(args.dvt, period,
                                   epoch_anchor,
                                   duration_days * 24.0,
                                   resamp=resamp_eff,
                                   cadPerHr=int(cond_cfg.get("cad_per_hour", 6)),
                                   dvxml=args.dvxml,
                                   planet=args.planet,
                                   pulse_dur_hours=ep.get("pulse_dur_hours"),
                                   cond_cfg=cond_cfg)
        except td.SmoothnUnderflow as _su:
            # Safety net only: _per_visit now CATCHES the smoothn underflow and
            # declines just the alt page (independent conditioning, 2026-12-28),
            # so this should not fire.  If it ever does (unexpected source),
            # fall back to the clean whole-job decline rather than a traceback.
            return _decline_on_conditioning(_su, args)
        TIMING["stages"]["conditioning"] = _time.perf_counter() - _t0
        vd_ = dvt["vd"]
        time = dvt["time"][vd_]
        # Independent conditioning: the alt flux may be None if the DVT's smoothn
        # conditioning declined (no usable out-of-transit band) -- in that case
        # the alt page is declined below and the med page is still built.  The
        # med flux (1 + LC_DETREND) is always present.
        alt_conditioning_decline = dvt.get("alt_declined")
        flux = None if alt_conditioning_decline else dvt["flux_alt"][vd_]
        flux_med_dvt = dvt["flux_med"][vd_]
        model = None
        if alt_conditioning_decline:
            print("  --dvt: ALT conditioning declined (smoothn underflow) -- "
                  "alt page will be declined, med page built independently")
        print("  --dvt: pipeline-exact fluxes, %d valid points kept" % int(vd_.sum()))
        seed_epoch_bjd = epoch_anchor
    elif args.lc:
        _t_lc = _time.perf_counter()
        a = np.load(args.lc) if args.lc.endswith(".npy") else np.loadtxt(args.lc)
        TIMING["substeps"]["lc_load"] = _time.perf_counter() - _t_lc
        a = np.atleast_2d(a)
        if a.ndim == 1:
            a = a.T
        time, flux = a[:, 0], a[:, 1]
        model = None
        if a.shape[1] > 2:
            # A 3rd column is only taken as an embedded transit model if it is a
            # ~1.0 relative flux.  A column of sector IDs (e.g. 55/75/82) -- the
            # format used by tec_detrend / combined-SPOC LC files -- is NOT a
            # model and must be ignored, otherwise it corrupts the whole analysis.
            c = np.asarray(a[:, 2], float)
            uniq = np.unique(np.round(c, 6)) if np.all(np.isfinite(c)) else [None]
            looks_like_model = (
                np.all(np.isfinite(c)) and c.size > 5
                and len(uniq) > max(10, int(0.05 * c.size))
                and float(np.nanmin(c)) > 0.2 and float(np.nanmax(c)) < 5.0
                and abs(float(np.nanmedian(c)) - 1.0) < 0.5
            )
            model = c if looks_like_model else None
            if not looks_like_model:
                print("  note: ignoring 3rd light-curve column (sector ID), "
                      "using the SPOC shape for the model")
    else:
        if not (tic or args.name):
            ap.error("no --lc/--dvt given: need --tic or --name to fetch the light curve from MAST")
        time, flux = load_lightcurve_mast(name=args.name, tic=tic, sector=args.sector)
        model = None

    if args.model:
        model = np.loadtxt(args.model)
        if model.size != time.size:
            sys.exit("model length (%d) != time length (%d)" % (model.size, time.size))

    # Put the flux on a ~1.0 baseline (TEC feeds model-shift "normlc-1" style data,
    # baseline 1.0; absolute-count fluxes like SPOC PDCSAP are then in true ppm).
    # The --dvt fluxes are already pipeline-conditioned (~1.0) -- leave them alone.
    if model is None and flux_med_dvt is None:
        med = float(np.nanmedian(flux))
        if np.isfinite(med) and med > 0:
            flux = flux / med

    # ---- put the epoch in the light-curve time reference (BJD / reduced BJD / MJD) ----
    if args.chain_lc_dir or args.dvt:
        # chain sesMes and dvt times are in the TEC native reference (BJD-2457000)
        epoch = seed_epoch_bjd
        time_ref = ("as given by --epoch" if args.epoch is not None
                    else "from DV XML") + " (TEC ref: BJD-2457000)"
    elif args.epoch is not None:
        epoch = args.epoch                      # user-provided: assumed correct
        time_ref = "as given by --epoch"
    else:
        epoch, time_ref = _match_time_ref(ep["epoch_reduced"], period, time)

    label = args.label or ("TIC %s TCE p%d" % (tic or "?", args.planet))

    # ---- model: the TEC trapezoid fit -- what the pipeline actually runs ----
    # modshift_test.py fits (To, Depth, BigT, littleT) to the detrended flux
    # and hands that model (tess_trpzdfit_*.txt: time, flux-1, model-1) to the
    # C++ modshift tool, which plots it AND runs the model-shift statistics on
    # it.  We do the same fit here, so BOTH the plots and the stats use the
    # model TEC is running (flat 1.0 out of transit, straight ingress/egress,
    # flat in-transit bottom).
    #
    # The pipeline runs this TWICE per target (modshift_test.py L289-305),
    # same period and same epoch seed, on two different flux conditionings:
    #   iteration 1 = DV median-filtered (median) detrended LC   -> the '_med' page
    #   iteration 2 = alternate detrended LC                     -> the plain page
    # The two trapezoid fits land at slightly different To (seconds apart),
    # hence TEC's two pages: same period, nearly identical epochs.
    import modshift_page as ms

    b = ep.get("impact_b")
    rp_val = ep.get("rp_over_rs")
    u = ep.get("limb_u")
    law = ep.get("limb_law")
    depth_seed_rel = (depth_ppm / 1e6) if (depth_ppm is not None and depth_ppm > 0) else None

    # the two input flux conditionings (iteration 2 = alternate; iteration 1 = DV median)
    flux_alt = flux
    width_phase = (med_cfg.get("width_phase_dur_factor", 1.5) * duration_days / period) \
        if (duration_days and period) else None
    if flux_med_dvt is not None:
        flux_med = flux_med_dvt
    else:
        _t_med = _time.perf_counter()
        flux_med = _median_condition(
            time, flux_alt, period, epoch, width_phase,
            half=int(med_cfg.get("window_half_points", 2)),
            nsig=float(med_cfg.get("outlier_sigma", 4.0)),
            protect_fac=float(med_cfg.get("protect_width_factor", 2.5)))
        # the iteration-1 ('_med') detrend of the LC-path pipeline
        TIMING["substeps"]["median_condition"] = _time.perf_counter() - _t_med

    def _one_page(fluxv: np.ndarray, anchor_epoch: float, out_pdf: str,
                  do_fit: bool) -> tuple[dict[str, Any], dict[str, Any] | None, float]:
        """Fit (when requested) and render one page; return (full, fit, epoch)."""
        # stage tag from the output suffix (_alt / _med) for the timing JSON
        if out_pdf.endswith("_alt.pdf"):
            _tag = "alt"
        elif out_pdf.endswith("_med.pdf"):
            _tag = "med"
        else:
            _tag = "page"
        if do_fit:
            _t0 = _time.perf_counter()
            _fit_ts: dict[str, Any] = {}          # sub-step sink (fit internals)
            fit = ms.trpz_fit(time, fluxv, period, anchor_epoch, duration_days,
                              depth_seed_rel, fc=fit_cfg, times=_fit_ts)
            TIMING["stages"]["fit_%s" % _tag] = _time.perf_counter() - _t0
            if _fit_ts:
                TIMING["substeps"]["fit_%s" % _tag] = _fit_ts
        else:
            fit = None
        if fit is not None:
            ep_page, model_page = fit["epoch"], fit["model"]     # analyse with the FITTED To
        else:
            if do_fit:
                # F1: a clean DECLINE, not a fabricated fallback. We do not
                # synthesise the SPOC limb-darkened model when the trapezoid
                # fit has no solution -- TEC has no such fallback (it only
                # runs TCEs that carry a valid fit); report the failure.
                raise ms.ModshiftDeclined(
                    "trapezoid fit produced no usable solution at anchor %.6g "
                    "(no valid positive depth seed, or the minimiser did not "
                    "converge); declining rather than fabricating a fallback model"
                    % float(anchor_epoch))
            ep_page, model_page = anchor_epoch, model        # do_fit=False: caller-supplied model
        _t0 = _time.perf_counter()
        _page_ts: dict[str, Any] = {}             # sub-step sink (page internals)
        full = ms.make_modshift_page(
            time, fluxv,
            model=model_page,
            period=period, epoch=ep_page,
            depth_ppm=None if model_page is not None else depth_ppm,
            # page duration = the FITTED T14 (bigT, days) when available, so
            # header, zoom windows and reported T14 all agree; else the seed.
            duration_days=(fit["bigT"] if fit is not None else duration_days),
            shape=args.shape, label=label, out_pdf=out_pdf,
            b=b, rp=rp_val, u=u, law=law,
            cfg=cfg,
            times=_page_ts,
        )
        _write_page_stats(out_pdf, period, ep_page, time_ref, label, fit, full,
                          cfg=cfg, cfg_source=cfg_path)
        TIMING["stages"]["page_%s" % _tag] = _time.perf_counter() - _t0
        if _page_ts:
            TIMING["substeps"]["page_%s" % _tag] = _page_ts
        return full, fit, ep_page

    stem = args.out[:-4] if args.out.lower().endswith(".pdf") else args.out

    # Write the effective configuration of this run next to the outputs so a
    # page travels WITH the exact knobs that produced it (resolved values +
    # provenance: source file, git commit, target, timestamp).
    _git = None
    try:
        import subprocess
        _git = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=os.path.dirname(os.path.abspath(__file__)) or None,
            capture_output=True, text=True, timeout=5).stdout.strip() or None
    except Exception:
        _git = None
    cfg_snap = os.path.join(os.path.dirname(os.path.abspath(stem)) or ".",
                            os.path.basename(stem) + ".config.yaml")
    config.snapshot_config(cfg, cfg_snap, meta={
        "source": (os.path.abspath(cfg_path) if cfg_path else "built-in defaults"),
        "git_commit": _git,
        "target_label": label,
        "planet": args.planet,
        "tic": tic,
        "n_overrides_vs_defaults": cfg_n_over,
        "timestamp_utc": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
    })
    print("config   : wrote %s" % cfg_snap)

    def _sibling(stem: str) -> str:
        """Sibling page stem with the detrend suffix swapped (med <-> alt)."""
        # naming convention: modshift_<tic>_<planet>_<sector>_<detrend>.pdf
        # if the primary page is named for one detrend option, name the
        # sibling page for the other one (med <-> alt)
        for suf in ("_alt", "_med"):
            if stem.endswith(suf):
                other = "_med" if suf == "_alt" else "_alt"
                return stem[: len(stem) - len(suf)] + other
        return stem + "_med"

    sibling = _sibling(stem) + ".pdf"

    # Which pages to build.  Iteration 2 = the alternate/smoothn detrend (the
    # '_alt' page, args.out); iteration 1 = the DV median-filtered detrend (the
    # '_med' page, the sibling).  A caller-supplied model (--model) builds the
    # single '_alt' page only.
    plan = (
        [("page 1 -- iteration 2: alternate detrend", epoch, args.out, flux_alt, True),
         ("page 2 -- iteration 1: DV median-filtered flux", epoch, sibling,
          flux_med, True)]
        if model is None else
        [("page 1 -- given model", epoch, args.out, flux_alt, False)]
    )

    def _page_decline(out_pdf: str, reason: str) -> str:
        """Write a page's own ``<stem>.declined.json`` provenance record."""
        p_stem = out_pdf[:-4] if out_pdf.lower().endswith(".pdf") else out_pdf
        p_dir = os.path.dirname(os.path.abspath(p_stem)) or "."
        p_path = os.path.join(p_dir, os.path.basename(p_stem) + ".declined.json")
        try:
            with open(p_path, "w") as _fh:
                json.dump({
                    "status": "declined",
                    "reason": reason,
                    "label": label, "tic": str(tic), "planet": args.planet,
                    "config_source": (os.path.abspath(cfg_path)
                                      if cfg_path else "built-in defaults"),
                    "timestamp_utc": _time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                    _time.gmtime()),
                }, _fh, indent=2)
        except OSError as _oe:      # noqa: BLE001
            print("  warning: could not write declined artifact: %s" % _oe,
                  file=sys.stderr)
        return p_path

    # Build every page INDEPENDENTLY (ratified 2026-11-30).  The two TEC
    # iterations are independent runs; a decline on one page (flat/zero-depth
    # model, no in-transit signal, or no usable trapezoid fit) must not
    # prevent the other from being generated.  Each declined page gets its own
    # ``<stem>.declined.json``; the sibling still gets fit, plotted and
    # reported.  No page is ever fabricated.
    #
    # Independent CONDITIONING (ratified 2026-12-28): a page whose *input*
    # flux is None (the alt page, when the DVT's smoothn conditioning
    # underflowed) is declined on its own merits -- it gets its own
    # ``<stem>.declined.json`` with the conditioning reason, and the sibling
    # (med) page is STILL built from its own independent flux (1 + LC_DETREND).
    # So a DVT with no usable out-of-transit band no longer leaves the med page
    # "not built" merely because the alt page ran first.
    ok_pages = []            # (tag, anchor, out_pdf, (full, fit, ep_page))
    for tag, anchor, out_pdf, fluxv, do_fit in plan:
        if fluxv is None:
            # Independent conditioning: this page's input flux is unavailable
            # (the alt smoothn underflow) -- decline ONLY this page; the
            # sibling page is still built independently below.
            reason = (alt_conditioning_decline
                      or "conditioning declined (no usable out-of-transit band "
                         "to detrend)")
            artifact = _page_decline(out_pdf, reason)
            print("\nDECLINED %s (conditioning: no usable out-of-transit band "
                  "for smoothn): %s"
                  % (os.path.basename(out_pdf), reason), file=sys.stderr)
            print("  wrote : %s" % artifact, file=sys.stderr)
            continue
        try:
            ok_pages.append(
                (tag, anchor, out_pdf, _one_page(fluxv, anchor, out_pdf, do_fit)))
        except ms.ModshiftDeclined as _dd:
            reason = str(_dd)
            artifact = _page_decline(out_pdf, reason)
            print("\nDECLINED %s (no statistics for this input): %s"
                  % (os.path.basename(out_pdf), reason), file=sys.stderr)
            print("  wrote : %s" % artifact, file=sys.stderr)

    if not ok_pages:
        # every page declined -> a DISTINCT, expected outcome (exit 3 -> wrapper
        # status:declined), never a hard error.  Per-page provenance was already
        # written above.
        return 3

    print("Target  :", label)
    print("  period      = %.8g d" % period)
    print("  epoch       = %.8g (time ref: %s)" % (epoch, time_ref))
    print("  duration    = %.5g d  (%.3g h)" % (duration_days, duration_days * 24.0))
    print("  depth       = %.6g ppm" % depth_ppm)
    if ep.get("snr") is not None:
        print("  SPOC fit SNR = %.4g   ntransits = %s" % (ep["snr"], ep.get("ntransits")))
    print("  n pts    = %d   span = %.4g d" % (len(time), float(np.ptp(time))))

    for tag, anchor, outpdf, (full, fit, ep_page) in ok_pages:
        print()
        print("=" * 74)
        print("  %s (anchor %.9f)" % (tag, anchor))
        print("  epoch E   = %.9f" % ep_page)
        if fit is not None:
            print("  --- TEC trapezoid model (fitted, modshift_test.py) ---")
            print("    To         = %.9f  (seed %.9f)" % (fit["epoch"], anchor))
            print("    depth      = %.6g ppm" % (fit["depth"] * 1e6))
            print("    BigT (T14) = %.5g h   littleT (T23) = %.5g h   (littleT/BigT = %.3f)"
                  % (fit["bigT"] * 24.0, fit["littleT"] * 24.0,
                     fit["littleT"] / max(fit["bigT"], 1e-12)))
            print("    sigma      = %.5g ppm   chi2 = %.6g" % (fit["sigmadat"] * 1e6, fit["chi2"]))
        print("  sigpri=%.3g sigsec=%.3g sigter=%.3g sigpos=%.3g  FA1=%.2f FA2=%.2f FRed=%.2f"
              % (full["sigpri"], full["sigsec"], full["sigter"], full["sigpos"],
                 full["sigfa1"], full["sigfa2"], full["fred"]))
        print("  Odd-Evn=%.3g DMM=%.3g Shape=%.3g TAT=%.3g"
              % (full["sigoe"], full["dmm"], full["shape"], full["siglr"]))
        print("  event phases (pri/sec/ter/pos) = %.4f  %.4f  %.4f  %.4f  "
              "(model scale: sec %.2f x, ter %.2f x, pos %.2f x)"
              % (full["prilowtime"], full["seclowtime"], full["terlowtime"],
                 full["sechightime"], full["depfacsec"], full["depfacter"],
                 full["depfacpos"]))
        print("  tdepth=%.4g ppm  depsig=%.4g ppm" % (abs(full["tdepth_ppm"]), full["depsig_ppm"]))
        print("  flags   :", {k: v for k, v in ms._flags(full).items() if v})
        print("  Wrote   : %s" % full["pdf"])
    # ---- emit the per-stage + sub-step timing (when --timing-out was given) ----
    TIMING["total_s"] = _time.perf_counter() - t_main
    TIMING["n_stages"] = len(TIMING["stages"])
    sum_known = sum(TIMING["stages"].values())
    TIMING["interpreter_overhead_s"] = max(0.0, TIMING["total_s"] - sum_known)
    if not TIMING["substeps"]:
        del TIMING["substeps"]                    # keep the file schema familiar
    if args.timing_out:
        try:
            with open(args.timing_out, "w") as _tf:
                json.dump(TIMING, _tf, indent=2)
            print("  timing  : %s  (total %.3fs)" % (args.timing_out, TIMING["total_s"]))
        except OSError as _e:      # noqa: BLE001
            print("  warning: could not write timing to %s: %s" % (args.timing_out, _e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
