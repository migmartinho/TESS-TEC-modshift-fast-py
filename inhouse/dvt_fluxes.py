"""
dvt_fluxes.py
Reproduce the TEC pipeline's two modshift input flux conditionings directly
from the SPOC DV time-series file  (tess...-sNNNN-..._dvt.fits):

  iteration 1  (the TEC '_med' page)
      tess_dvts  lc_med_detrend   =  TCE_{pn} / LC_DETREND  column (+1.0)
                                     (the CANDIDATE's own extension -- see below)
      built by  code/dvts_bulk_resamp.py  (dvts_bulk_resamp)

  iteration 2  (the plain TEC page)
      tess_sesmes altDetrend      =  detrend_with_smoothn_edgefix(pdc_flux)
      built by  code/ses_mes_stats.py (L404-559)

So the only external input is the SPOC dvt.fits itself (the same product the
pipeline's dvts_bulk_resamp stage reads from the SPOC data directory -- the
MAST '_dvt.fits' release).

Candidate-specific extensions
-----------------------------
The dvt carries one candidate photometry extension per TCE candidate
(TCE_1 ... TCE_{n}); the candidate-N extension holds photometry folded at
candidate N's ephemeris.  code/dvts_bulk_resamp.py loops
``for ii in range(nTces): extname = 'TCE_{ii+1}'`` and builds one h5d per
candidate, so the chain's valid mask and the iteration-1 flux for candidate
pn come from TCE_pn.  We do the same (make_fluxes(..., planet=pn)).
For single-candidate TCEs TCE_1 is the only extension and nothing changes;
for multi-candidate TCEs the candidate's own columns differ from TCE_1's
exactly where the other candidates' signal lives (on S14-86 18269802 p2
this changed the valid set by 2755/10877 points and the in-transit
LC_DETREND by up to ~4.7e4 ppm; the TCE_2 finite set reproduces the chain's
validData set exactly).

Deliberately NOT reproduced
---------------------------
The chain's skyline loud-cadence excision (code/skyline_spoc.py feeding
ses_mes_stats.py L417-421) is NOT applied here.  For single-candidate runs
the chain's badTimes list degenerates to ALL in-transit cadences (one
candidate -> every cadence covered by its transit window exceeds the
median/MAD threshold), and excising a 5-minute window around each bad time
would then remove the transits themselves: the modshift page is left with
zero in-transit points and the trapezoid fit cannot converge (reproduced
on the TOI-3530 S14-86 anchor -- 'KeyError(conv_ppm)').  Production pages
for such runs keep their transits (the TEC S14-86 page for TOI-3530 shows
the full transit set with Pri ~ 42), i.e. production does not excise --
so neither do we.  No-exclusion was A/B verified on the anchor to be the
faithful default (an OOT-guarded variant is provably identical, since the
10-minute synthesized skyline grid has no out-of-transit cadences inside
the bad windows).  The reference implementation of the chain step is kept
as ``skyline_badtimes`` for analysis only.

Time reference: the dvt TCE_n/TUNIT1 column is 'BJD - 2457000, days' (TESS
visit/sector epoch reduced).  We keep the data in this reduced reference and
convert to full BJD only at the return (time_bjd = time + 2457000), which is
the reference the TEC pages display epochs in (their E ~ 2796.457956 for
TOI-3530 is BJD-TDB - 2457000).
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from typing import Any

import numpy as np

#: (sector, startCadence, endCadence) blocks parsed from a run DV XML.
SectorBlocks = tuple[tuple[int, int, int], ...]


def _resamp_dvts(time: np.ndarray, cadNo: np.ndarray,
                 lc_init: np.ndarray, lc_med_detrend: np.ndarray,
                 pdc_flux: np.ndarray,
                 resamp: int) -> tuple[np.ndarray, ...]:
    """code/dvts_bulk_resamp.py::dvts_resamp resampling, verbatim:
    trim to an integral number of `resamp`-groups, group-mean the flux columns
    (the original SUMs pdc_flux; the detrend below is a ratio of the same data
    so a constant level cancels -- mean is kept so arrays stay ~1.0-ish) and
    rebuild the valid flag from finite (time, lc_init, pdc_flux).
    """
    nImage = len(time)
    newNImage = int(np.floor(nImage / resamp))
    oldNImage = newNImage * resamp
    if oldNImage == 0:
        raise ValueError("dvt file has no integrally resampable data")
    idx = np.arange(0, oldNImage)
    time = time[idx]
    lc_init = lc_init[idx]
    lc_med_detrend = lc_med_detrend[idx]
    pdc_flux = pdc_flux[idx]

    def gr(a: np.ndarray, how: str = "mean") -> np.ndarray:
        """Reduce `a` to `newNImage` groups of `resamp` (mean, else sum)."""
        g = np.reshape(a, (newNImage, resamp))
        return (np.mean(g, axis=1) if how == "mean" else np.sum(g, axis=1))

    time = gr(time)
    lc_init = gr(lc_init)
    lc_med_detrend = gr(lc_med_detrend)
    pdc_flux = gr(pdc_flux)

    valid = np.isfinite(time) & np.isfinite(lc_init) & np.isfinite(pdc_flux)
    # trim leading invalid data (dvts_bulk_resamp)
    if not valid[0]:
        idxg = np.where(valid)[0]
        if len(idxg) == 0:
            raise ValueError("no valid data in dvt file")
        k = idxg[0]
        time = time[k:]
        lc_init = lc_init[k:]
        lc_med_detrend = lc_med_detrend[k:]
        pdc_flux = pdc_flux[k:]
        valid = valid[k:]
    return time, lc_med_detrend, pdc_flux, valid.astype(bool)


def phase_data(t: np.ndarray, per: float, to: float) -> np.ndarray:
    """code/modshift_test.py::phaseData, verbatim -- phase in (-0.5, 0.5]."""
    phi = np.mod(t - to, per) / per
    phi = np.where(phi > 0.5, phi - 1.0, phi)
    return phi


def _robust_mad(a: np.ndarray) -> float:
    """statsmodels.robust.mad at its default (C=1.4826):
    1.4826 * median(|a - median(a)|)."""
    a = np.asarray(a, float)
    a = a[np.isfinite(a)]
    if len(a) == 0:
        return 0.0
    return 1.4826 * float(np.median(np.abs(a - np.median(a))))


def _xml_candidate_ephemerides(dvxml_path: str) -> list[tuple[float, float, float]]:
    """REFERENCE ONLY (not applied by ``make_fluxes``): per-TCE
    (period_days, epoch_reduced, duration_hours) exactly as the chain's
    skyline step sees them.

    Mirrors code/gather_tce_fromdvxml.py (allTransitsFit / trapezoidalFit /
    planetCandidate reads) plus the selection priority of
    code/skyline_spoc.py L68-97: all-transits fit if converged, else
    trapezoidalFit epoch/duration (with the TCE discovery period kept),
    else the discovery values; duration capped at 5 h.  Epochs are
    converted to the dvt TIME reference (BJD-2457000).
    """
    try:
        root = ET.parse(dvxml_path).getroot()
    except (ET.ParseError, OSError):
        return []
    nsuri = root.tag.rsplit("}", 1)[0][1:] if "}" in root.tag else None
    ns = {"ns": nsuri} if nsuri else {}
    pre = "ns:" if nsuri else ""

    # NOTE: these SPOC TESS DV XMLs store epochs ALREADY in the TEC reduced
    # reference (BJD-2457000) despite the "Btjd"/"Tjd" names -- the chain
    # (gather_tce_fromdvxml + modshift_test) compares them directly against
    # the dvt TIME column, so no offset is applied here.

    def model_param(node: "xml.etree.ElementTree.Element", name: str) -> float | None:
        """Read one numeric modelParameter value from a fit node (None absent)."""
        param = node.find(
            "ns:modelParameters/ns:modelParameter[@name='%s']" % name, ns)
        return float(param.get("value")) if param is not None else None

    cands = []
    for pres in root.findall("%splanetResults" % pre, ns):
        atfit = pres.find("%sallTransitsFit" % pre, ns)
        trpdat = pres.find("%strapezoidalFit" % pre, ns)
        pcdat = pres.find("%splanetCandidate" % pre, ns)
        if pcdat is None:
            continue
        tcep = float(pcdat.get("epochTjd"))
        tcerp = float(pcdat.get("orbitalPeriodInDays"))
        tcedur = float(pcdat.get("trialTransitPulseDurationInHours"))
        at_valid = (atfit is not None
                    and atfit.get("fullConvergence") == "true")
        trp_valid = (trpdat is not None
                     and trpdat.get("fullConvergence") == "true")
        if at_valid:
            per = model_param(atfit, "orbitalPeriodDays")
            epc = model_param(atfit, "transitEpochBtjd")
            dur = model_param(atfit, "transitDurationHours")
        elif trp_valid:
            per = tcerp
            epc = model_param(trpdat, "transitEpochBtjd")
            dur = model_param(trpdat, "transitDurationHours")
        else:
            per, epc, dur = tcerp, tcep, tcedur
        if per and epc and dur:
            cands.append((per, epc, min(dur, 5.0)))
    return cands


def skyline_badtimes(times: np.ndarray,
                     cands: list[tuple[float, float, float]],
                     badsigma: float) -> np.ndarray:
    """REFERENCE ONLY (not applied by ``make_fluxes``): the chain's
    ``skyline_spoc`` loud-cadence list (code/skyline_spoc.py L99-126 +
    toidb_federate.makeEphemVector L72-89), on the resampled dvt grid:
    cadences covered by too many candidate transit windows relative to the
    skyline histogram's median/MAD are 'bad'.

    ``badsigma`` is 2.75 for single-sector runs, 3.5 for multi-sector
    (skyline_spoc L44-48).

    Kept for analysis/comparisons (e.g. the anchor A/B sweeps); see the
    module docstring for why the excision it drives is not reproduced in
    the shipped conditioning.
    """
    times = np.asarray(times, float)
    sky = np.zeros(len(times), dtype=int)
    for per, epc, dur in cands:
        phase = np.mod(times - epc, per) / per
        phase = np.where(phase > 0.5, phase - 1.0, phase)
        sky[np.abs(phase) <= dur / 24.0 / per / 2.0] += 1
    med = float(np.median(sky))
    mad = _robust_mad(sky)
    if mad > 0.0:
        idx = np.where((sky - med) / mad > badsigma)[0]
    else:      # chain arithmetic: >med -> +inf > sigma; ==med -> nan
        idx = np.where((sky - med) > 0)[0]
    return times[idx]


def _run_is_single_sector(dvxml_path: str) -> bool:
    """REFERENCE ONLY (not applied by ``make_fluxes``): the chain's
    ``tp.singlesector`` flag (BADSIGMA 2.75 vs 3.5), from the DV XML run
    naming: s00NN-s00NN (identical) = single-sector run."""
    m = re.search(r"s(\d+)-s(\d+)", os.path.basename(str(dvxml_path)))
    return bool(m) and int(m.group(1)) == int(m.group(2))


def sector_cadranges_from_xml(dvxml_path: str) -> list[tuple[int, int, int]]:
    """Per-sector (sector, startCadence, endCadence) blocks of a DV XML.

    The same source the production chain reads --
    code/gather_tce_fromdvxml.py L270-273 pulls
    ``planetResults[@planetNumber='1']/differenceImageResults``
    attributes into ``targdata.all_sectors / all_cadstart / all_cadend``,
    which code/ses_mes_stats.py L428-440 then use to assign the sector
    number to every data point.  Sectors without cadence attributes
    (placeholder blocks) are skipped, exactly as the chain skips
    ``all_sectors < 0`` rows.
    """
    out = []
    try:
        root = ET.parse(dvxml_path).getroot()
    except (ET.ParseError, OSError):
        return out
    nsuri = root.tag.rsplit("}", 1)[0][1:] if "}" in root.tag else None
    ns = {"ns": nsuri} if nsuri else {}
    pre = "ns:" if nsuri else ""
    for pr in root.findall("%splanetResults[@planetNumber='1']" % pre, ns):
        for d in pr.findall("%sdifferenceImageResults" % pre, ns):
            if d.get("sector") and d.get("startCadence") and d.get("endCadence"):
                out.append((int(d.get("sector")),
                            int(d.get("startCadence")),
                            int(d.get("endCadence"))))
    return out


def _secnum_for(cad: np.ndarray, time: np.ndarray, lc_init: np.ndarray,
                pdc: np.ndarray, resamp: int,
                blocks: tuple[tuple[int, int, int], ...]) -> np.ndarray:
    """Per-row level-group ID on the RESAMPLED cadence grid.

    One block = one resample group of `resamp` original cadences
    (dvts_bulk_resamp grouping); the group's ID is the majority sector
    of its cadences (a group straddling a sector edge keeps both
    sectors' neighbours intact).  Rows outside every sector window keep
    the fallback ID 1 -- the exact ses_mes_stats.py L430-440 behaviour
    (``secnum = np.ones_like(cadNo)`` then per-sector overwrite).

    Mirrors ``_resamp_dvts`` (same uniform blocks, same
    leading-invalid-group trim) so the IDs line up with the resampled
    flux rows.
    """
    n0 = len(cad)
    newN = int(n0 // resamp)
    oldN = newN * resamp
    if oldN <= 0:
        return np.empty(0, dtype=int)
    secraw = np.ones(n0, dtype=int)   # fallback group 1 (no sector windows)
    for s, a, b in blocks:
        secraw[np.where((cad >= a) & (cad <= b))[0]] = s
    g = np.reshape(secraw[:oldN], (newN, resamp))
    valid = ((np.isfinite(time[:oldN])
              & np.isfinite(lc_init[:oldN])
              & np.isfinite(pdc[:oldN])).reshape(newN, resamp).all(axis=1))
    if not valid[0]:
        g = g[int(np.argmax(valid)):]
    # Per-row mode, vectorized (2026-11-01 speedup, parity-preserving).
    # The former loop was one np.unique per resample group (~285k calls on
    # the 2min SPOC cadence grid, ~20 s of it).  np.unique returns values in
    # ascending order and np.argmax takes the FIRST maximum, so each row's
    # mode is the smallest sector ID among the tied max-count sectors; the
    # bincount table below is indexed by the same ascending uniques with the
    # same argmax, which reproduces that tie-break exactly.  Verified
    # bit-identical against the loop on synthetic + real grids:
    # tests/agent/probes/perf_secnum_equiv.py.
    nrows = g.shape[0]
    uniq, rev = np.unique(g.ravel(), return_inverse=True)
    grp = np.repeat(np.arange(nrows), resamp)
    counts = np.bincount(grp * uniq.size + rev,
                         minlength=nrows * uniq.size).reshape(nrows, uniq.size)
    return uniq[np.argmax(counts, axis=1)]


def _per_visit(file: str, period: float, epoch_reduced: float,
               duration_hours: float, resamp: int | None, cadPerHr: int,
               sector_cadranges: SectorBlocks = (),
               planet: int = 1,
               pulse_dur_hours: float | None = None,
               cond_cfg: dict | None = None) -> dict[str, Any]:
    """One visit exactly as the pipeline does (dvts_bulk_resamp + ses_mes_stats).

    sector_cadranges : (sector, startCadence, endCadence) blocks from the run
    DV XML (see ``sector_cadranges_from_xml``); empty = single-group fallback
    (re-leveling is then exactly a no-op, as before for single-sector dvt).

    planet : candidate number, selects the candidate-specific DVT extension
    ``TCE_{planet}``.  code/dvts_bulk_resamp.py builds one h5d per candidate
    (``for ii in range(nTces): extname = 'TCE_{ii+1}'``): the LC_INIT /
    LC_DETREND / PHASE / MODEL columns are specific to that candidate's
    ephemeris, and the chain's valid mask is the finite-ness of that
    candidate's own columns.  For multi-candidate TCEs the candidate-1 and
    candidate-N columns disagree exactly where the other candidates' eclipses
    live (verified on 18269802 p2: in-transit TCE_1 vs TCE_2 LC_DETREND differ
    by up to ~4.7e4 ppm; the TCE_2 finite-set matches the chain's validData
    set exactly while the TCE_1 set does not).  Single-candidate runs see no
    difference (TCE_1 == TCE_1).

    Note: the chain's skyline loud-cadence excision (ses_mes_stats L417-421)
    is deliberately NOT applied -- see the module docstring: for
    single-candidate runs it degenerates to removing the transits, which
    the production pages (faithful default) do not do.
    """
    from astropy.io import fits
    import tec_detrend as td

    h = fits.open(file)
    extname = "TCE_%d" % planet
    if extname not in h:
        raise KeyError("DVT file %s has no %s extension (candidate %d missing)"
                       % (file, extname, planet))
    t1 = h[extname].data
    st_ = h["Statistics"].data

    time = np.array(t1["TIME"], dtype=float)
    lc_det = np.array(t1["LC_DETREND"], dtype=float)
    lc_init = np.array(t1["LC_INIT"], dtype=float)
    pdc = np.array(st_["PDCSAP_FLUX"], dtype=float)
    cad = np.array(t1["CADENCENO"], dtype=int)

    if resamp is None:
        resamp = _auto_resamp(time)
        print("dvt_fluxes:   %s: auto resamp=%d (~10-min point grid)"
              % (os.path.basename(str(file)), resamp))

    # ses_mes_stats L428-440: assign the per-row sector from the run's
    # sector/cadence blocks (on the RAW cadence grid); tec_detrend's
    # pre-step then sets every sector on the combined flux level before
    # detrending (tec_detrend L38, L56-74).  Without sector blocks the ID
    # is a constant -> the re-leveling is an exact no-op (the
    # single-sector behaviour parity was verified with).
    # Computed before resampling: the IDs map onto the resampled rows via
    # the same block grouping + trim _resamp_dvts applies.
    secnum = _secnum_for(cad, time, lc_init, pdc, resamp,
                         tuple(sector_cadranges or ()))

    time, lc_det, pdc, valid = _resamp_dvts(
        time, cad, lc_init, lc_det, pdc, resamp)
    assert len(secnum) == len(time), "secnum grid mismatch"

    # ses_mes_stats: non-finite flux -> invalid (after dvts trimming)
    vd = valid & np.isfinite(pdc) & np.isfinite(lc_det)

    # (the chain's skyline loud-cadence excision, ses_mes_stats L417-421,
    # is deliberately NOT applied -- see the module docstring for the
    # production-evidence behind that decision)

    # ses_mes_stats: protect (de-weight) in-transit points during detrending.
    # ootvd = True for out-of-transit; False in transit; invalid stays True
    # (combvd = vd & ootvd does the valid-data selection).
    phi = phase_data(time, period, epoch_reduced)
    half = duration_hours / 2.0 / 24.0 / period
    ootvd = np.full_like(vd, True)
    ootvd[np.abs(phi) < half] = False

    # ses_mes_stats: durat = int(ceil(cadPerHr * searchDurationHours)),
    # searchDurationHours = min(max(pulsedur, fitdur), 15) -- the TCE pulse
    # duration (DV XML planetCandidate@trialTransitPulseDurationInHours) and
    # the candidate fit duration, in the chain's terms.  Missing pulse ->
    # fitdur (the single-duration fallback, i.e. the pre-pulse behaviour).
    # 2026-10-28 (18269802 Issue-2b): pulsedur was previously absent here --
    # the chain's max(pulsedur, fitdur) was evaluated as max(fitdur, fitdur),
    # so any target whose pulsedur EXCEEDED its fitdur (18269802 p2: pulse
    # 1.50 h vs fit 0.893 h -> chain durat 9 / medfilt 91-cadence window vs
    # our 6 / 61) got a different smoothing parameter and a ~0.15-0.2 %
    # different alt flux (invisible on clean targets; 5-20 % on the
    # knife-edge ALT stats of 18269802).  Targets with pulsedur <= fitdur
    # (e.g. the 64214215 anchor: pulse 1.0 h vs fit 1.175 h) were unaffected,
    # which is why every anchor-era parity result still holds.
    _pulse = pulse_dur_hours if pulse_dur_hours is not None else duration_hours
    searchDurationHours = min(max(duration_hours, _pulse),
                              float((cond_cfg or {}).get("max_search_duration_hours", 15.0)))
    durat = int(np.ceil(cadPerHr * searchDurationHours))

    c = cond_cfg or {}
    # Independent page conditioning (ratified 2026-12-28): the two pages are
    # INDEPENDENT -- a decline on the alt page must not prevent the med page
    # from being built.  The alt conditioning is the smoothn detrend (it needs
    # a usable out-of-transit band to estimate a smoothing parameter); the med
    # flux below is 1 + LC_DETREND and needs no such band.  So when smoothn
    # underflows we decline ONLY the alt page (record the reason, leave
    # flux_alt None) and still compute flux_med -- the driver then declines
    # just the alt page and builds the med page on its own merits.  (Previously
    # the underflow aborted the whole call, so the med page was "not built"
    # merely because it ran after the alt page -- a dependence the design
    # rejects.)
    alt_declined = None
    try:
        flux_alt, bad_edge = td.detrend_with_smoothn_edgefix(
            pdc, vd, ootvd, durat,
            fixEdge=bool(c.get("fix_edge", True)),
            medfiltScaleFac=int(c.get("median_filter_scale", 10)),
            gapThreshold=int(c.get("gap_threshold_cadences", 5)),
            edgeExamWindow=int(c.get("edge_examine_window_cadences", 8)),
            edgeSig=float(c.get("edge_outlier_sigma", 6.0)),
            edgeMinCad=int(c.get("edge_min_cadences", 50)),
            filterCircularShift=int(c.get("smoothing_circular_shift", 20)),
            edgeResmoothDivisor=float(c.get("edge_resmooth_divisor", 100.0)),
            debug=False, secNum=secnum)
    except td.SmoothnUnderflow as _su:
        flux_alt = None
        alt_declined = str(_su)

    # iteration 1: modshift_test L416  altDetrend = lc_med_detrend + 1.0
    # (independent of the alt conditioning above: computed from the DVT's own
    # LC_DETREND, always available, whether or not smoothn could run)
    flux_med = 1.0 + lc_det

    return {
        "time": time, "vd": vd, "flux_med": flux_med, "flux_alt": flux_alt,
        "phi": phi, "half": half, "durat": durat,
        "searchDurationHours": searchDurationHours,
        "alt_declined": alt_declined,   # None, or the smoothn underflow reason
    }


def _auto_resamp(time: np.ndarray, target_min: float = 10.0) -> int:
    """dvts_bulk_resamp resample factor giving a ~`target_min`-minute point
    grid, from the dvt input cadence.

    The chain resamples SPOC 2-min DV products with ``tp.resamp = 5``
    (5 x 2 min = 10-min points) -- that is the point grid the production
    modshift pages are computed on.  SPOC federated-run dvt products are
    ALREADY a ~10-minute grid (144 cadences/day, invalid between visits),
    so applying the same factor of 5 to them again would land on 50-min
    points: shallow sub-events (~0.1-0.25 x the primary) then get their
    dip-search depfacs roughly doubled and OE suppressed (verified on the
    TOI-3530 S14-86 anchor: Sec 10.14/Pos 3.50/OE 2.67 at 50-min points
    vs Sec 5.52/Pos 1.46/OE 3.15 at 10-min points vs the production page
    5.83/1.56/3.27).  Hence the factor is normalised to the INPUT cadence
    rather than applied blindly.  (Odd factors keep the chain's cadence
    bookkeeping behaviour.)
    """
    t = np.asarray(time, float)
    t = t[np.isfinite(t)]
    if len(t) < 8:
        return 5
    dt_min = float(np.median(np.diff(np.sort(t))) * 24.0 * 60.0)
    if not np.isfinite(dt_min) or dt_min <= 0:
        return 5
    k = int(round(target_min / dt_min))
    if k < 1:
        k = 1
    if k % 2 == 0:
        k += 1 if dt_min < target_min else -1
    return max(1, k)


def make_fluxes(dvt_files: str | list[str], period: float, epoch_reduced: float,
                duration_hours: float, resamp: int | None = None, cadPerHr: int = 6,
                dvxml: str | None = None,
                planet: int = 1,
                pulse_dur_hours: float | None = None,
                cond_cfg: dict | None = None) -> dict[str, Any]:
    """Build the two TEC modshift flux variants from one or more SPOC
    _dvt.fits visits (multi-visit = the pipeline's federation mode, where
    each visit is conditioned separately and the timelines are concatenated).

    Parameters
    ----------
    dvt_files       : SPOC DV time-series FITS (TCE_{planet} + Statistics extensions;
                       the chain reads the candidate's own extension),
                      one path or a list (any order; concatenated chronologically)
    period          : period [d]
    epoch_reduced   : seed epoch in the SAME reference as the TCE TIME column
                      (for the dvt files: BJD-2457000), e.g. 2796.457956
    duration_hours  : seed transit duration T14 [h]
    resamp          : dvts_bulk_resamp resample factor; None (default) =
                      auto-normalised per file to a ~10-minute point grid
                      independent of the input cadence (see ``_auto_resamp``);
                      an int forces that factor for every file
    cadPerHr        : ses_mes_stats cadence/hour used for the smoothing window (6)
    dvxml           : optional DV XML path.  When given, the chain's
                      per-sector cadence windows (differenceImageResults, as
                      gathered by code/gather_tce_fromdvxml.py) are passed to
                      the sesmes detrender so each sector is put on the
                      combined flux level before detrending
                      (code/ses_mes_stats.py L428-440).  Omitted -> single
                      group (the re-leveling is an exact no-op, the verified
                      single-sector behaviour).  The chain's skyline
                      loud-cadence excision (ses_mes_stats L417-421) is NOT
                      applied, with or without a DV XML -- see the module
                      docstring.
    planet          : candidate number (default 1) -- selects the candidate-
                      specific DVT extension TCE_{planet} whose LC_INIT /
                      LC_DETREND columns feed the valid mask and the
                      iteration-1 ('_med') flux.  The chain reads one extension
                      per candidate (code/dvts_bulk_resamp.py: ``extname =
                      'TCE_{ii+1}'``); previously we always read TCE_1, which is
                      identical for single-candidate TCEs but disagrees with the
                      candidate's own columns wherever the other candidates'
                      signal lives.  On the S14-86 6-candidate target 18269802
                      p2, TCE_1 vs TCE_2 changes the valid set by 2755 points
                      (10877 vs the chain's 8122) and the in-transit LC_DETREND
                      by up to ~4.7e4 ppm; reading TCE_2 reproduces the chain's
                      valid set exactly.
    pulse_dur_hours : the TCE pulse duration in the DV XML (planetCandidate
                      @trialTransitPulseDurationInHours), or None.  The chain
                      sizes its smoothing window with
                      searchDurationHours = min(max(pulsedur, fitdur), 15.0)
                      (code/ses_mes_stats.py); None falls back to fitdur (the
                      pre-pulse behaviour, correct whenever the chain's
                      pulsedur <= fitdur, e.g. the 64214215 anchor).  When the
                      pulse duration EXCEEDS the fit duration (18269802 p2:
                      1.50 h vs 0.893 h) omitting it changes the smoothing
                      parameter (chain 81.63 vs 62.75) and the alt flux by
                      ~0.15-0.2 %, which moves 5-20 % on the knife-edge ALT
                      stats of that target.
    cond_cfg        : optional `conditioning` section dict (see
                      inhouse/config.py) -- the smoothing/edge parameters.
                      None = the chain's parity values (all defaults).

    Returns
    -------
    dict with:
        time  [TEC native reference, BJD-2457000 for dvt files],
        vd (bool valid), flux_med (1+LC_DETREND),
        flux_alt (smoothn edge-detrended PDCSAP), plus diagnostics.
    """
    if isinstance(dvt_files, str):
        dvt_files = [dvt_files]
    blocks = sector_cadranges_from_xml(dvxml) if dvxml else ()
    if blocks:
        print("dvt_fluxes: sector blocks from DV XML: %s"
              % ["s%d cad%d-%d" % b for b in blocks])

    parts = [_per_visit(f, period, epoch_reduced, duration_hours, resamp,
                        cadPerHr, sector_cadranges=blocks, planet=planet,
                        pulse_dur_hours=pulse_dur_hours, cond_cfg=cond_cfg)
             for f in dvt_files]
    order = sorted(range(len(parts)), key=lambda i: float(parts[i]["time"][0]))

    def cat(key: str) -> np.ndarray:
        """Concatenate one part-array across all visits, in chronological order."""
        return np.concatenate([parts[i][key] for i in order])

    time, vd = cat("time"), cat("vd")
    flux_med = cat("flux_med")
    # Independent conditioning: if ANY visit's smoothn conditioning declined
    # (no usable out-of-transit band), the concatenated alt flux cannot be
    # built -> the alt page declines.  The med flux (1 + LC_DETREND) is always
    # available and is built independently of the alt conditioning.  (In
    # practice the underflow is a property of the whole DVT, so it is
    # all-or-nothing across visits; the any() keeps the logic safe.)
    alt_declined = next((p["alt_declined"] for p in parts
                         if p.get("alt_declined")), None)
    flux_alt = None if alt_declined else cat("flux_alt")

    phi = phase_data(time, period, epoch_reduced)
    n_intransit = int(np.sum(vd & (np.abs(phi) < parts[order[0]]["half"])))
    print("dvt_fluxes: %d visit(s); n=%d  span=%.3f d  valid=%d  in-transit pts~=%d"
          % (len(parts), len(time), float(time[-1] - time[0]),
             int(np.sum(vd)), n_intransit))
    for i in order:
        p = parts[i]
        print("dvt_fluxes:   visit %.2f..%.2f  n=%d  valid=%d  durat=%d (searchDurHr=%.2f)"
              % (float(p["time"][0]), float(p["time"][-1]), len(p["time"]),
                 int(np.sum(p["vd"])), p["durat"], p["searchDurationHours"]))
    for tag, f in (("med (1+LC_DETREND)", flux_med), ("alt (smoothn PDCSAP)", flux_alt)):
        if f is None:
            continue
        gv = f[vd & np.isfinite(f)]
        if len(gv):
            print("dvt_fluxes: %-22s median=%.6g  MAD=%.4g"
                  % (tag, float(np.median(gv)),
                     1.4826 * float(np.median(np.abs(gv - np.median(gv))))))
    if alt_declined:
        print("dvt_fluxes:   ALT conditioning declined (smoothn underflow) -- "
              "med page will still be built independently")
    # times arrive in the TEC native reference (BJD-2457000); keep them there
    return {
        "time": time,
        "vd": vd,
        "flux_med": flux_med,
        "flux_alt": flux_alt,
        "alt_declined": alt_declined,
        "resamp": resamp,
        "n_visits": len(parts),
    }


def make_fluxes_from_sesmes(sesmes_h5d: str, dvts_h5d: str,
                            period: float, epoch_reduced: float) -> dict[str, Any]:
    """Consume the TEC chain's own sesMes products -- its exact fit inputs.

    ``code/modshift_test.py`` (L407-441) reads, per candidate:

        time         = tess_sesmes_{TIC}_{PN}.h5d['time']
        validData    = tess_sesmes_{TIC}_{PN}.h5d['validData']
        flux (alt)   = tess_sesmes_{TIC}_{PN}.h5d['altDetrend']
        flux (med)   = tess_dvts_{TIC}_{PN}.h5d['lc_med_detrend'] + 1.0

    and feeds its trapezoid fit ``altDetrend[idxGd]`` at ``time[idxGd]``,
    ``idxGd = np.where(validData)``.  This function returns exactly that
    (time, flux, mask) triple, wrapped in the same dict interface as
    :func:`make_fluxes` so the driver (modshift_tess.py) can substitute the
    two sources transparently.

    When both products are available this is the definitive byte-parity flux
    source.  Note the standalone re-derivation (:func:`make_fluxes`) has
    itself been brought to parity (2026-10-28, Issue-2 + Issue-2b): it now
    keeps the same 8122 valid points, its med flux is bit-identical, and its
    alt flux matches the chain's stored ``altDetrend`` to a median of
    ~0.06 ppm (<=1e-6 relative).  Consume the chain's product directly
    whenever byte-exactness of the fit input is required and the chain
    jobdir (h5d products) is present.
    """
    import h5py

    with h5py.File(sesmes_h5d, "r") as f:
        time = np.asarray(f["time"], dtype=float)
        vd = np.asarray(f["validData"], dtype=bool)
        flux_alt = np.asarray(f["altDetrend"], dtype=float)
    with h5py.File(dvts_h5d, "r") as f:
        flux_med = np.asarray(f["lc_med_detrend"], dtype=float) + 1.0

    for nm, arr in (("altDetrend", flux_alt), ("lc_med_detrend", flux_med)):
        if arr.shape != time.shape:
            raise ValueError(
                "column length mismatch (%s %s vs time %s)"
                % (nm, arr.shape, time.shape))

    n_valid = int(vd.sum())
    span = float(time[-1] - time[0]) if time.size else float("nan")
    print("dvt_fluxes: chain sesMes products -- %s / %s" % (sesmes_h5d, dvts_h5d))
    print("dvt_fluxes: n=%d  span=%.3f d  valid=%d  (exact chain fit inputs)"
          % (len(time), span, n_valid))
    for nm, f in (("alt (altDetrend)", flux_alt), ("med (lc_med_detrend+1)", flux_med)):
        gv = f[vd & np.isfinite(f)]
        if len(gv):
            print("dvt_fluxes: %-22s median=%.6g  MAD=%.4g"
                  % (nm, float(np.median(gv)),
                     1.4826 * float(np.median(np.abs(gv - np.median(gv))))))
    # time is in the TEC native reference (BJD-2457000), same as make_fluxes.
    # period / epoch_reduced are accepted for interface parity (unused: the
    # chain's valid mask is the definition of the point set).
    del period, epoch_reduced
    return {
        "time": time,
        "vd": vd,
        "flux_med": flux_med,
        "flux_alt": flux_alt,
        "resamp": 1,
        "n_visits": 1,
    }
