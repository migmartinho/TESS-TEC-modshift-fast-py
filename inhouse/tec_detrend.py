"""
tec_detrend.py
Detrending exactly as TESS-ExoClass applies between the SPOC PDCSAP light
curve and the model-shift input.  This is a dependency-light copy of
code/fluxts_conditioning.py::detrend_with_smoothn_edgefix (byte-for-byte
the TEC logic), using TEC's smoothn (vendored as ``inhouse/smoothn.py``, a
copy of ``code/smoothn.py``).  The only changes are that
`statsmodels.robust.mad` calls are replaced by the local `robust_mad`,
which computes the identical quantity: median(|a - median(a)|); and that a
``SmoothnUnderflow`` is raised (rather than the TEC reference's unguarded
``smthresult[2]`` IndexError) when the out-of-transit valid band is too small
for smoothn to estimate a smoothing parameter -- a reasoned decline signal,
not a numeric change to any well-populated input.
"""
from __future__ import annotations

import os
import sys

# The TEC smoothn routine is VENDORed into this directory (``inhouse/
# smoothn.py``, a byte-for-byte copy of ``code/smoothn.py``) so the in-house
# port is self-contained and does not reach into ``code/`` at runtime.  Put
# our own directory at the FRONT of sys.path so ``import smoothn`` resolves
# to the local vendored copy even when a process also has ``code/`` importable.
# (The TEC chain keeps importing its own ``code/smoothn.py``; the two are
# identical, so the port and the chain stay numerically indistinguishable.)
_HERE = os.path.abspath(os.path.dirname(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import numpy as np  # noqa: E402
import scipy.stats as st  # noqa: E402
import scipy.signal as sig  # noqa: E402
# TEC's own smoothn (vendored: inhouse/smoothn.py, copied from code/smoothn.py)
import smoothn as smth  # noqa: E402


class SmoothnUnderflow(ValueError):
    """The in-transit-excluded valid PDCSAP band is too small for smoothn to
    estimate a smoothing parameter.

    Raised by ``detrend_with_smoothn_edgefix`` when the array handed to TEC's
    ``smoothn`` (the out-of-transit valid points, after the median-filter
    end-trim) has fewer than 2 elements.  The TEC reference itself has no guard
    here: ``smoothn`` early-returns a *bare* array for ``< 2`` inputs (see
    ``inhouse/smoothn.py``), and the reference caller ``code/
    fluxts_conditioning.py`` then indexes ``[2]`` on that bare array and
    crashes with ``IndexError``.  This is a clean, DECLINE-able domain signal
    for a DVT product whose flux has no usable out-of-transit span (e.g. every
    valid PDCSAP point is in-transit or invalid), so the pipeline reports a
    reasoned decline instead of a traceback.
    """


def robust_mad(a: np.ndarray) -> float:
    """statsmodels.robust.mad(a) with its default C=1.4826 multiplier:
    1.4826 * median(|a - median(a)|) (a consistent scale estimator)."""
    a = np.asarray(a, float)
    a = a[np.isfinite(a)]
    if not a.size:
        return 0.0
    return 1.4826 * float(np.median(np.abs(a - np.median(a))))


def detrend_with_smoothn_edgefix(
    flux: np.ndarray,
    vd: np.ndarray,
    ootvd: np.ndarray,
    durat: float,
    fixEdge: bool = True,
    medfiltScaleFac: int = 10,
    gapThreshold: int = 5,
    edgeExamWindow: int = 8,
    edgeSig: float = 6.0,
    edgeMinCad: int = 50,
    filterCircularShift: int = 20,
    edgeResmoothDivisor: float = 100.0,
    debug: bool = False,
    secNum: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Detrend a light curve in pieces using TEC's smoothn routine
    (byte-for-byte TEC logic, including bad-edge correction).

    `filterCircularShift` and `edgeResmoothDivisor` are the two internal
    constants of the TEC original (a 20-cadence circular shift in the
    smoothing-parameter scaling, and the edge re-smoothing at
    smthparm/100.0); they were previously hard-coded literals.
    """
    # Detrend light curve in pieces using the smoothn routine
    # vd is valid data True==valid ; False==bad
    # ootvd is out of transit data==True ; in transit data(protected from detrending) == False
    # durat - [cadences] transit duration to protect during smoothing
    # fixEdge - identify and fix edge
    # gapThreshold - [cadences] gaps of this size will be fit as separate pieces
    # medfiltScaleFac - the initial medfilt window is durat*medfiltScaleFac
    #       First fit linear trend across sector
    # edgeExamWindow - [cadences] Cadences at beg and end of data block are examine
    # for strong positive outliers indicating 'wild' data at edges
    # edgeSig - significance of the outliers in the edge to trigger correction
    # edgeMinCad - how many cadences in data block required to attempt bad edge detection
    # secNum if specified set each sector to have the same mean flux as all data combined before
    #   starting detrending
    # (the two previously hard-coded constants are now keyword arguments:
    #  filterCircularShift, edgeResmoothDivisor)
    bad_edge_flag = np.zeros_like(flux)
    runcad = np.arange(len(flux))
    useflux = np.copy(flux)
    final_smooth_flux = np.zeros_like(useflux)
    # combvd is the valid data and oot data combined
    combvd = np.logical_and(vd, ootvd)
    tmpcad = runcad[combvd]
    tmpflux = useflux[combvd]
    tmpbadedge = bad_edge_flag[combvd]
    tmpcadwt = runcad[vd]
    tmpfluxwt = useflux[vd]
    tmpbadedgewt = bad_edge_flag[vd]
    tmpootvd = ootvd[vd]

    # pre step to make all sectors have same flux level
    if secNum is not None:
        if debug:
            plt.plot(tmpcadwt, tmpfluxwt, '.')
        fluxmedian = np.median(tmpflux)
        tmpsecnum = secNum[combvd]
        tmpsecnumwt = secNum[vd]
        uniqsec = np.unique(tmpsecnum)
        # Make sure all cadences have a sector number assigned in the valid data
        idxany = np.where(tmpsecnum == 0)[0]
        if len(idxany) > 0:
            print('Valid data with no sector number!')
            exit()
        for cursec in uniqsec:
            idxsec = np.where(tmpsecnum == cursec)[0]
            tmpflxmedian = np.median(tmpflux[idxsec])
            tmpflux[idxsec] = tmpflux[idxsec] / tmpflxmedian * fluxmedian
            idxsecwt = np.where(tmpsecnumwt == cursec)[0]
            tmpfluxwt[idxsecwt] = tmpfluxwt[idxsecwt] / tmpflxmedian * fluxmedian
        if debug:
            plt.plot(tmpcadwt, tmpfluxwt, '.')
            plt.show()
    # First step is to linear fit to all data to make it somewhat
    #  more same and normalized
    linfit = st.linregress(tmpcad, tmpflux)
    tmp_linflat = tmpflux / (linfit[0]*tmpcad + linfit[1])
    tmp_linflat_wt = tmpfluxwt / (linfit[0]*tmpcadwt + linfit[1])
    if debug:
        plt.plot(tmpcadwt, tmpfluxwt, '.')
        plt.plot(tmpcadwt, linfit[0]*tmpcadwt + linfit[1], '-')
        plt.show()
        plt.plot(tmpcadwt, tmp_linflat_wt, '.')
        plt.show()

    # Step 2 make a median filtered lightcurve that only keeps very long
    #  time scale variability
    medfilterlen = int(durat * medfiltScaleFac)
    # Make sure medfilterlen is odd
    if np.mod(medfilterlen, 2) == 0:
        medfilterlen = medfilterlen+1
    tmp_medfilt = sig.medfilt2d(tmp_linflat.reshape(1, -1), (1, medfilterlen))[0]
    # medfilt2d is much faster than medfilt
    # tmp_medfilt = sig.medfilt(tmp_linflat, medfilterlen)
    # We only need this median filter to get the alpha parameter from smoothn
    # Trim away the begining and end to remove edge effects
    # Protect agains tmp_medfilt being shorter than twice medfilterlen
    if len(tmp_medfilt) > 3*medfilterlen:
        tmp2_medfilt = tmp_medfilt[medfilterlen:-medfilterlen]
    else:
        medfilterlen = int(0.1*len(tmp_medfilt))
        tmp2_medfilt = tmp_medfilt[medfilterlen:-medfilterlen]
    # In-house DECLINE gate (ratified 2026-11-25, S105): the TEC reference has no
    # guard here, so a degenerate DVT whose out-of-transit valid PDCSAP band is
    # empty/near-empty (e.g. every valid point is in-transit) falls through to
    # smoothn's < 2 early-return (a bare array) and then crashes on
    # smthresult[2] with IndexError (e.g. 144495867-p3 / 209405585-p2 /
    # 61965938-p2).  Raise a reasoned, decline-able signal instead.
    if len(tmp2_medfilt) < 2:
        raise SmoothnUnderflow(
            "insufficient out-of-transit PDCSAP points to detrend: %d valid "
            "out-of-transit point(s), %d remaining after the median-filter "
            "end-trim (smoothn needs >= 2 to estimate a smoothing parameter). "
            "This DVT product exposes no usable out-of-transit span for this "
            "candidate, so the flat/undetrended statistics are not computable; "
            "declining rather than fabricating a detrend."
            % (int(len(tmpflux)), int(len(tmp2_medfilt))))
    smthresult = smth.smoothn(tmp2_medfilt, np.ones_like(tmp2_medfilt))
    medsmthparm = smthresult[2]
    # Scale the smoothing parameter by the variance in the median filtered and
    #  the native time series.  This results in smoothing of similar scale
    #  when smoothn is used with the native time scale.  Not too sure why the roll
    #   function is used, but doing it because this was done in matlab version
    fluxAmp = (np.max(smthresult[0]) - np.min(smthresult[0])) \
        / np.std(tmp_linflat[medfilterlen:-medfilterlen] - smthresult[0])
    smthparm = np.var(np.diff(np.roll(tmp_linflat, filterCircularShift))) \
        / np.var(np.diff(tmp2_medfilt-smthresult[0])) * medsmthparm * fluxAmp
    print(medsmthparm, smthparm, smthparm/medsmthparm, fluxAmp)
    if not np.isfinite(smthparm):
        print("Bad smoothing parameter!")
#    else:
#        print("Smoothing parameter: {0:f}".format(smthparm))
    if debug:
        plt.plot(tmpcad, tmp_linflat, '.')
        plt.plot(tmpcad, tmp_medfilt, '-')
        plt.show()
        plt.plot(tmp2_medfilt, '.')
        plt.plot(smthresult[0], '-')
        plt.show()
    # Look for gaps bigger than gapThreshold
    idxGaps = np.where(np.diff(tmpcadwt) > gapThreshold)[0]
    idxGapStart = np.array([0])
    idxGapEnd = np.array([len(flux)])
    if len(idxGaps) > 0:
        idxGapStart = np.append(idxGapStart, idxGaps+1)
        idxGapEnd = np.append(idxGaps+1, len(flux))
    tmp_smooth_flux = np.zeros_like(tmp_linflat_wt)
    for j in range(len(idxGaps)+1):
        ist = idxGapStart[j]
        ien = idxGapEnd[j]
        curflux = tmp_linflat_wt[ist:ien]
        wght = np.ones_like(curflux)
        curootvd = tmpootvd[ist:ien]
        wght = np.where(np.logical_not(curootvd), 0.0, wght)
        # Set flux to nan for in transit data so that the smoothn
        #  function will know to linearly interpolate over these
        # cadences for its initial guess and ignore them for the
        # smoothing solution.  At least that is what is supposed
        #  to happen in principle.
        ucurflux = np.where(np.logical_not(curootvd), np.nan, curflux)
        # Check to make sure there is at least three valid data points in current chunk
        if len(np.where(np.isfinite(ucurflux))[0]) > 3:
            smthresult = smth.smoothn(ucurflux, wght, smthparm)
            cursmoothflux = smthresult[0]
        else:
            cursmoothflux = np.ones_like(curflux)
        # Check for bad smoothing
        if not np.all(np.isfinite(cursmoothflux)):
            print("non finite smoothing detected")
            print("{:d} {:d}".format(len(curflux), len(np.where(curootvd)[0])))
            cursmoothflux = np.ones_like(curflux)
        if debug:
            plt.plot(curflux, '.')
            plt.plot(cursmoothflux, '-')
            plt.show()
        tmp_smooth_flux[ist:ien] = curflux / cursmoothflux
        if debug:
            plt.plot(tmp_smooth_flux[ist:ien], '.')
            plt.show()
        # Check for edge issues
        if len(curflux) > edgeMinCad and fixEdge:
            # Calculate noise in data before edge at end
            tmpsmth = tmp_smooth_flux[ist:ien]
            preEdge = tmpsmth[len(curflux)-4*edgeExamWindow:len(curflux)-edgeExamWindow]
            preEdgeMad = robust_mad(preEdge)
            edge = tmpsmth[len(curflux)-edgeExamWindow-1:]
            edgePosOutlier = np.max((edge-1.0)/preEdgeMad)
            if edgePosOutlier > edgeSig:
                # print('Bad end edge detected')
                fullEdge = np.copy(tmpsmth[len(curflux)-4*edgeExamWindow:])
                subsmthresult = smth.smoothn(
                    fullEdge,
                    np.ones_like(fullEdge)*preEdgeMad,
                    smthparm/edgeResmoothDivisor,
                    robust=False)
                subsmoothflux = subsmthresult[0]
                tmp_smooth_flux[ist:ien][len(curflux)-4*edgeExamWindow:] = (fullEdge/subsmoothflux)
                tmpbadedgewt[ist:ien][len(curflux)-edgeExamWindow-1:] = 1.0
                if debug:
                    plt.plot(fullEdge, '.')
                    plt.plot(subsmoothflux, '-')
                    plt.show()
                    plt.plot(tmp_smooth_flux[ist:ien], '.')
                    plt.show()
            # Calculat noise in data after edge at beginning
            tmpsmth = tmp_smooth_flux[ist:ien]
            postEdge = tmpsmth[edgeExamWindow+1:4*edgeExamWindow]
            postEdgeMad = robust_mad(postEdge)
            edge = tmpsmth[0:edgeExamWindow+1]
            edgePosOutlier = np.max((edge-1.0)/postEdgeMad)
            if edgePosOutlier > edgeSig:
                # print('Band starting edge detected')
                fullEdge = np.copy(tmpsmth[0:4*edgeExamWindow])
                subsmthresult = smth.smoothn(
                    fullEdge,
                    np.ones_like(fullEdge)*postEdgeMad,
                    smthparm/edgeResmoothDivisor,
                    robust=False)
                subsmoothflux = subsmthresult[0]
                tmp_smooth_flux[ist:ien][0:4*edgeExamWindow] = (fullEdge/subsmoothflux)
                tmpbadedgewt[ist:ien][0:edgeExamWindow+1] = 1.0
                if debug:
                    plt.plot(fullEdge, '.')
                    plt.plot(subsmoothflux)
                    plt.show()
                    plt.plot(tmp_smooth_flux[ist:ien], '.')
                    plt.show()

    final_smooth_flux[vd] = tmp_smooth_flux
    bad_edge_flag[vd] = tmpbadedgewt
    if debug:
        print("done detrending")
        plt.plot(runcad[vd], final_smooth_flux[vd], '.')
        plt.show()
    return final_smooth_flux, bad_edge_flag
