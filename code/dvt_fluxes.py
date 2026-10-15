"""
dvt_fluxes.py
Reproduce the TEC pipeline's two modshift input flux conditionings directly
from the SPOC DV time-series file  (tess...-sNNNN-..._dvt.fits):

  iteration 1  (the TEC '_med' page)
      tess_dvts  lc_med_detrend   =  LC_DETREND  column (+1.0)
      built by  code/dvts_bulk_resamp.py  (dvts_resamp)

  iteration 2  (the plain TEC page)
      tess_sesmes altDetrend      =  detrend_with_smoothn_edgefix(pdc_flux)
      built by  code/ses_mes_stats.py (L404-559)

So the only external input is the SPOC dvt.fits itself (the same product the
pipeline's dvts_bulk_resamp stage reads from the SPOC data directory -- the
MAST '_dvt.fits' release).

Time reference: the dvt TCE_n/TUNIT1 column is 'BJD - 2457000, days' (TESS
visit/sector epoch reduced).  We keep the data in this reduced reference and
convert to full BJD only at the return (time_bjd = time + 2457000), which is
the reference the TEC pages display epochs in (their E ~ 2796.457956 for
TOI-3530 is BJD-TDB - 2457000).
"""
import numpy as np


def _resamp_dvts(time, cadNo, lc_init, lc_med_detrend, pdc_flux, resamp):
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
    time = time[idx]; lc_init = lc_init[idx]; lc_med_detrend = lc_med_detrend[idx]
    pdc_flux = pdc_flux[idx]

    def gr(a, how="mean"):
        g = np.reshape(a, (newNImage, resamp))
        return (np.mean(g, axis=1) if how == "mean" else np.sum(g, axis=1))

    time = gr(time); lc_init = gr(lc_init); lc_med_detrend = gr(lc_med_detrend)
    pdc_flux = gr(pdc_flux)

    valid = np.isfinite(time) & np.isfinite(lc_init) & np.isfinite(pdc_flux)
    # trim leading invalid data (dvts_bulk_resamp)
    if not valid[0]:
        idxg = np.where(valid)[0]
        if len(idxg) == 0:
            raise ValueError("no valid data in dvt file")
        k = idxg[0]
        time = time[k:]; lc_init = lc_init[k:]; lc_med_detrend = lc_med_detrend[k:]
        pdc_flux = pdc_flux[k:]; valid = valid[k:]
    return time, lc_med_detrend, pdc_flux, valid.astype(bool)


def phase_data(t, per, to):
    """code/modshift_test.py::phaseData, verbatim -- phase in (-0.5, 0.5]."""
    phi = np.mod(t - to, per) / per
    phi = np.where(phi > 0.5, phi - 1.0, phi)
    return phi


def _per_visit(file, period, epoch_reduced, duration_hours, resamp, cadPerHr):
    """One visit exactly as the pipeline does (dvts_bulk_resamp + ses_mes_stats)."""
    from astropy.io import fits
    import tec_detrend as td

    h = fits.open(file)
    t1 = h["TCE_1"].data
    st_ = h["Statistics"].data

    time = np.array(t1["TIME"], dtype=float)
    lc_det = np.array(t1["LC_DETREND"], dtype=float)
    lc_init = np.array(t1["LC_INIT"], dtype=float)
    pdc = np.array(st_["PDCSAP_FLUX"], dtype=float)

    time, lc_det, pdc, valid = _resamp_dvts(
        time, np.array(t1["CADENCENO"]), lc_init, lc_det, pdc, resamp)

    # ses_mes_stats: non-finite flux -> invalid (after dvts trimming)
    vd = valid & np.isfinite(pdc) & np.isfinite(lc_det)

    # ses_mes_stats: protect (de-weight) in-transit points during detrending.
    # ootvd = True for out-of-transit; False in transit; invalid stays True
    # (combvd = vd & ootvd does the valid-data selection).
    phi = phase_data(time, period, epoch_reduced)
    half = duration_hours / 2.0 / 24.0 / period
    ootvd = np.full_like(vd, True)
    ootvd[np.abs(phi) < half] = False

    # ses_mes_stats: durat = int(ceil(cadPerHr * searchDurationHours)),
    # searchDurationHours = min(max(pulsedur, fitdur), 15) -- both seed durations
    searchDurationHours = min(max(duration_hours, duration_hours), 15.0)
    durat = int(np.ceil(cadPerHr * searchDurationHours))

    secnum = np.ones_like(time, dtype=int)   # single sector (no-op re-leveling)
    flux_alt, bad_edge = td.detrend_with_smoothn_edgefix(
        pdc, vd, ootvd, durat, fixEdge=True,
        medfiltScaleFac=10, gapThreshold=5, edgeExamWindow=8,
        edgeSig=6.0, edgeMinCad=50, debug=False, secNum=secnum)

    # iteration 1: modshift_test L416  altDetrend = lc_med_detrend + 1.0
    flux_med = 1.0 + lc_det

    return {
        "time": time, "vd": vd, "flux_med": flux_med, "flux_alt": flux_alt,
        "phi": phi, "half": half, "durat": durat,
        "searchDurationHours": searchDurationHours,
    }


def make_fluxes(dvt_files, period, epoch_reduced, duration_hours,
                resamp=5, cadPerHr=6):
    """Build the two TEC modshift flux variants from one or more SPOC
    _dvt.fits visits (multi-visit = the pipeline's federation mode, where
    each visit is conditioned separately and the timelines are concatenated).

    Parameters
    ----------
    dvt_files       : SPOC DV time-series FITS (TCE_1 + Statistics extensions),
                      one path or a list (any order; concatenated chronologically)
    period          : period [d]
    epoch_reduced   : seed epoch in the SAME reference as the TCE TIME column
                      (for the dvt files: BJD-2457000), e.g. 2796.457956
    duration_hours  : seed transit duration T14 [h]
    resamp          : dvts_bulk_resamp resample factor (sample config: 5)
    cadPerHr        : ses_mes_stats cadence/hour used for the smoothing window (6)

    Returns
    -------
    dict with:
        time  [TEC native reference, BJD-2457000 for dvt files],
        vd (bool valid), flux_med (1+LC_DETREND),
        flux_alt (smoothn edge-detrended PDCSAP), plus diagnostics.
    """
    if isinstance(dvt_files, str):
        dvt_files = [dvt_files]

    parts = [_per_visit(f, period, epoch_reduced, duration_hours, resamp, cadPerHr)
             for f in dvt_files]
    order = sorted(range(len(parts)), key=lambda i: float(parts[i]["time"][0]))

    def cat(key):
        return np.concatenate([parts[i][key] for i in order])

    time, vd = cat("time"), cat("vd")
    flux_med, flux_alt = cat("flux_med"), cat("flux_alt")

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
        gv = f[vd & np.isfinite(f)]
        if len(gv):
            print("dvt_fluxes: %-22s median=%.6g  MAD=%.4g"
                  % (tag, float(np.median(gv)),
                     1.4826 * float(np.median(np.abs(gv - np.median(gv))))))
    # times arrive in the TEC native reference (BJD-2457000); keep them there
    return {
        "time": time,
        "vd": vd,
        "flux_med": flux_med,
        "flux_alt": flux_alt,
        "resamp": resamp,
        "n_visits": len(parts),
    }
