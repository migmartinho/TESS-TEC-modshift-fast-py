"""In-house TEC trapezoid model builder (minimizer path only).

Faithful, trimmed-down port of the TEC chain's trapezoid minimiser:
``code/pgmcmc.py`` (storage classes, ``pgmcmc_setup``, bounded-space
Nelder-Mead minimiser ``pgmcmc_run_minimizer``) and ``code/modshift_test.py``
(``phaseData`` / ``trapezoid`` / ``pgmcmc_model`` / ``pgmcmc_likehood`` /
``pgmcmc_calcvals`` / ``pgmcmc_physvals`` / ``pgmcmc_prior``).

Only the pieces the *minimizer* code path touches are kept.  The chain's
``pgmcmc_setup`` also exercises a parallel-tempering MCMC step and a state
save; neither is used by the minimiser, so ``pgmcmc_setup`` here is the same
setup without those side-effects.  Everything the minimiser actually reads --
the logistic ``boundedvals``/``unboundedvals`` map, the subsampled trapezoid
model, the ``robust.mad``-weighted chi-square -- is copied verbatim from the
chain, so a fit at fixed inputs lands on the chain's trapezoid.

Line references of the source of each copied object (verbatim unless noted):
  pgmcmc_parameters   code/pgmcmc.py        L574-608
  pgmcmc_mcmc         code/pgmcmc.py        L610-639
  pgmcmc_pt           code/pgmcmc.py        L641-680
  pgmcmc_ioblk        code/pgmcmc.py        L13-63
   pgmcmc_one_mcmc_step code/pgmcmc.py       L65-120 (RNG-consuming test step)
   pgmcmc_setup         code/pgmcmc.py        L472-572 (incl. the setup test block
                                       L548-560 that consumes RNG; only
                                       pgmcmc_save_state omitted)
  boundedvals         code/pgmcmc.py        L775-793
  unboundedvals       code/pgmcmc.py        L795-814
  pgmcmc_run_minimizer code/pgmcmc.py       L816-881
  minimizer_likehood  code/pgmcmc.py        L883-890
  phaseData           code/modshift_test.py L48-60
  trapezoid           code/modshift_test.py L68-89
  pgmcmc_model        code/modshift_test.py L91-140
  pgmcmc_likehood     code/modshift_test.py L142-181
  pgmcmc_calcvals     code/modshift_test.py L188-218
  pgmcmc_physvals     code/modshift_test.py L220-249
  pgmcmc_prior        code/modshift_test.py L251-284
"""
from __future__ import annotations

import numpy as np
import scipy.optimize as opt


class pgmcmc_parameters:
    """Storage class for the parameters of pgmcmc routines (verbatim)."""
    def __init__(self) -> None:
        """Initialize the run parameters to the chain's defaults."""
        self.dopartemp = False
        self.likehoodmoddisplay = 200
        self.debugLevel = 3
        self.maxstps = 50000
        self.fracwant = 0.25
        self.initNSteps = 200
        self.coarseNSteps = 100
        self.coarseLowFrac = 0.1
        self.coarseHghFrac = 0.8
        self.refineNSteps = 400
        self.refineLowFrac = 0.15
        self.refineHghFrac = 0.42
        self.maxPropTries = 50
        self.saveNSteps = 100
        self.avgpt = 6
        self.saveAltTemp = False
        self.savedTempIdx = 0
        self.outPrefix = 'ioblk'

    def __str__(self) -> str:
        """Print all stored attributes and return an empty string."""
        for k in self.__dict__:
            print(k, self.__dict__[k])
        return ''


class pgmcmc_mcmc:
    """Storage class for the runtime mcmc variables (verbatim)."""
    def __init__(self) -> None:
        """Initialize the runtime MCMC state variables to safe defaults."""
        self.pos = 0
        self.pars = np.array([0.0])
        self.paridx = np.array([])
        self.like = 0.0
        self.prior = 0.0
        self.chi2 = 0.0
        self.attempts = np.array([0])
        self.accepts = np.array([0])
        self.curpar = 0
        self.nfreepar = 1

    def __str__(self) -> str:
        """Print all stored attributes and return an empty string."""
        for k in self.__dict__:
            print(k, self.__dict__[k])
        return ''


class pgmcmc_pt:
    """Storage class for parallel-tempering runtime vars (verbatim).

    Present for structural parity with the chain's ``pgmcmc_ioblk`` (which
    stores a ``pgmcmc_pt``); the minimiser path never reads it.
    """
    def __init__(self) -> None:
        """Initialize the parallel-tempering state to a single temperature."""
        self.temps = np.array([1.0])
        self.ntemp = 1
        self.curtempidx = 0
        self.curtemp = 1.0
        self.nswaps = 0
        self.swapat = np.array([])
        self.swapgd = np.array([])
        self.swaptemp = np.array([])
        self.swapattempts = np.array([0])
        self.swapaccepts = np.array([0])
        self.allphysval = np.array([0])
        self.allcalcval = np.array([0])
        self.allscls = np.array([0])
        self.alllike = np.array([0])
        self.allprior = np.array([0])
        self.allattempts = np.array([0])
        self.allaccepts = np.array([0])

    def __str__(self) -> str:
        """Print all stored attributes and return an empty string."""
        for k in self.__dict__:
            print(k, self.__dict__[k])
        return ''


class pgmcmc_ioblk:
    """Storage class holding all data for a parameter estimate (verbatim)."""
    def __init__(self) -> None:
        """Initialize all fit state, bounds, and function hooks to empty
        defaults (attributes like ``yData``, ``fitdata``, and ``func_*``
        are populated by the driver before running)."""
        self.parm = pgmcmc_parameters()
        self.mcmc = pgmcmc_mcmc()
        self.pt = pgmcmc_pt()
        self.origests = np.array([0.0])
        self.physval_names = ['']
        self.calcval_names = ['']
        self.fixed = np.array([0])
        self.nparm = 0

        self.physval_mins = np.array([0.0])
        self.physval_maxs = np.array([0.0])
        self.physvals = np.array([0.0])
        self.physvalsavs = np.array([0.0])
        self.bestphysvals = np.array([0.0])
        self.calcvals = np.array([0.0])
        self.calcvalsavs = np.array([0.0])
        self.bestcalcvals = np.array([0.0])
        self.calcval_mins = np.array([0.0])
        self.calcval_maxs = np.array([0.0])
        self.scls = np.array([0.0])
        self.yModel = np.array([0.0])
        self.chi2min = 0.0
        self.yData = np.array([0.0])
        self.errData = np.array([0.0])
        self.xData = np.array([0.0])
        self.likenorm = 0.0
        self.expchi2 = 1.0
        self.func_physvals = []
        self.func_calcvals = []
        self.func_prior = []
        self.func_likehood = []
        self.func_showmodel = []
        self.fighandle = []
        self.axhandle = []


def pgmcmc_one_mcmc_step(ioblk: pgmcmc_ioblk) -> pgmcmc_ioblk:
    """One iteration through all free parameters (L65-120 of pgmcmc.py).

    Ported VERBATIM -- this step is RNG-consuming (``np.random.randn`` per
    free parameter, plus a conditional ``np.random.rand`` on the
    Metropolis test), and the chain executes it as the "test mcmc step"
    inside ``pgmcmc_setup`` (pgmcmc.py L560) AFTER seeding ``np.random``
    (modshift_test.py L428) and BEFORE the 6-start minimizer
    (modshift_test.py L497).  The minimizer's random starts therefore
    depend on exactly how many draws this step made (which depends on
    which proposals were accepted, i.e. on the data).  Replaying it --
    with the same ``func_prior``/``func_likehood``/acceptance arithmetic
    -- is what keeps the in-house starts (and hence the basin selected)
    identical to the TEC oracle's.
    """
    curp = np.copy(ioblk.calcvals[ioblk.mcmc.paridx])
    sigs = ioblk.scls[ioblk.mcmc.paridx]
    curchi2 = np.copy(ioblk.mcmc.like)
    curprior = np.copy(ioblk.mcmc.prior)
    nexp = np.copy(curp)
    tempfactor = 1.0
    if ioblk.parm.dopartemp:
        tempfactor = ioblk.pt.curtemp

    # iterate through each free to vary parameter
    for ip in np.arange(curp.size):
        ioblk.mcmc.attempts[ip] += 1
        ioblk.mcmc.curpar = ioblk.mcmc.paridx[ip]
        gdstp = 0
        # Jump in this parameter only
        nexp[ip] = np.random.randn() * sigs[ip] + curp[ip]
        ioblk.mcmc.pars = np.copy(nexp)
        # Check prior for new set of parameters
        ioblk, err = ioblk.func_prior(ioblk)
        if err == 0:
            # Passes prior now calculate likelihood of new parameters
            ioblk, err = ioblk.func_likehood(ioblk)
            ioblk.mcmc.like *= tempfactor
            nexchi2 = np.copy(ioblk.mcmc.like)
            nexprior = np.copy(ioblk.mcmc.prior)
            rat = nexprior - curprior + nexchi2 - curchi2
            if (rat >= 0.0):  # Pass by large margin
                curp = nexp
                ioblk.mcmc.accepts[ip] += 1
                gdstp = 1
            elif (np.log(np.random.rand()) < rat):  # check if randomly passes
                curp = nexp
                ioblk.mcmc.accepts[ip] += 1
                gdstp = 1
            else:  # Did not pass repeat previous parameter values
                nexchi2 = curchi2
                nexprior = curprior
                nexp = curp
        else:  # Did not pass prior or prior failed repeat previous parameters
            nexchi2 = curchi2
            nexprior = curprior
            nexp = curp
        curchi2 = np.copy(nexchi2)
        curprior = np.copy(nexprior)
        curp = np.copy(nexp)
    if gdstp == 0:  # That last parameter did not pass. update ioblk
        ioblk.mcmc.like = np.copy(curchi2)
        ioblk.mcmc.prior = np.copy(curprior)
        ioblk.mcmc.pars = np.copy(curp)
        ioblk.calcvals[ioblk.mcmc.paridx] = np.copy(curp)
        ioblk, err = ioblk.func_physvals(ioblk)
    return ioblk


def pgmcmc_setup(ioblk: pgmcmc_ioblk) -> pgmcmc_ioblk:
    """Populate the state the minimiser reads (L472-572 of pgmcmc.py).

    Faithful to the chain's ``pgmcmc_setup`` INCLUDING the tail of the
    parallel-tempering init, the prior/likelihood tests and the one
    "test mcmc step" (L520-560): that step consumes RNG, and it runs
    between the chain's ``np.random.seed`` and the 6-start minimizer, so
    the minimizer's random starts (and the basin it selects) depend on
    replaying it with identical proposal/acceptance arithmetic.  The
    only omission is the ``pgmcmc_save_state('runstart')`` call (L570),
    which merely writes the state pickle.
    """
    ioblk.physvals = np.copy(ioblk.origests)
    ioblk.calcvals = np.copy(ioblk.origests)
    ioblk.nparm = np.size(ioblk.fixed)

    ioblk.model = np.full_like(ioblk.yData, 1.0)
    ioblk, err = ioblk.func_calcvals(ioblk)

    # physvalsavs and calcvalsavs store parameters that are fixed
    ioblk.physvalsavs = np.copy(ioblk.physvals)
    ioblk.calcvalsavs = np.copy(ioblk.calcvals)

    ioblk.bestphysvals = np.copy(ioblk.physvals)
    ioblk.bestcalcvals = np.copy(ioblk.calcvals)

    ioblk.mcmc.pos = 0
    ioblk.mcmc.paridx = np.where(ioblk.fixed == 0)[0]
    ioblk.mcmc.pars = ioblk.calcvals[ioblk.mcmc.paridx]
    ioblk.mcmc.like = 0.0
    ioblk.mcmc.prior = 0.0
    ioblk.mcmc.chi2 = 0.0
    ioblk.mcmc.attempts = np.zeros_like(ioblk.mcmc.pars, dtype=np.uint64)
    ioblk.mcmc.accepts = np.zeros_like(ioblk.mcmc.pars, dtype=np.uint64)
    ioblk.mcmc.curpar = 0
    ioblk.mcmc.nfreepar = ioblk.mcmc.pars.size

    ioblk.chi2min = ioblk.yData.size * 2000.0
    ioblk.expchi2 = ioblk.yData.size - ioblk.mcmc.paridx.size
    ndat = ioblk.yData.size
    ioblk.likenorm = -np.sum(np.log(ioblk.errData)) - (ndat * np.log(np.sqrt(2.0 * np.pi)))

    # If scls is not the right length (minimizer-only) set it to ones
    if not len(ioblk.scls) == ioblk.nparm:
        ioblk.scls = np.ones_like(ioblk.origests)

    # ---- the chain's setup tail (pgmcmc.py L519-560), replayed verbatim ----
    # The parallel-tempering init (harmless: dopartemp is False) and,
    # crucially, the "Test prior" / "Test likelihood" / "Test mcmc step"
    # block (L548-560).  The test mcmc step consumes RNG (randn per free
    # parameter, plus a conditional rand on the Metropolis test), and it
    # runs in the chain between the np.random.seed (modshift_test.py L428)
    # and the 6-start minimizer (L495-497).  The minimizer's starts -- and
    # therefore the trapezoid basin it selects on multi-minima landscapes
    # (e.g. 198281011 alt: 611 ppm trapezoid) -- depend on the exact draw
    # count of this step, so it must be replayed with identical proposal /
    # acceptance arithmetic.  (The chain's pgmcmc_save_state('runstart')
    # call at L570 is omitted: it only writes the state pickle.)
    if not ioblk.parm.dopartemp:
        ioblk.pt.temps = np.array([1.0])
    ioblk.pt.curtempidx = 0
    ioblk.pt.curtemp = ioblk.pt.temps[0]
    ioblk.pt.ntemp = ioblk.pt.temps.size
    ioblk.pt.swapat = np.zeros((np.floor(ioblk.parm.maxstps / 2).astype(int),))
    ioblk.pt.swapgd = np.copy(ioblk.pt.swapat)
    ioblk.pt.swaptemp = np.copy(ioblk.pt.swapat)
    ioblk.pt.swapattempts = np.zeros_like(ioblk.pt.temps)
    ioblk.pt.swapaccepts = np.zeros_like(ioblk.pt.temps)
    ioblk.pt.allphysval = np.tile(ioblk.physvals.reshape(ioblk.nparm, 1),
                                  (1, ioblk.pt.ntemp))
    ioblk.pt.allcalcval = np.tile(ioblk.calcvals.reshape(ioblk.nparm, 1),
                                  (1, ioblk.pt.ntemp))
    ioblk.pt.allscls = np.tile(ioblk.scls.reshape(ioblk.nparm, 1),
                               (1, ioblk.pt.ntemp))
    ioblk.pt.alllike = np.ones_like(ioblk.pt.temps) * ioblk.mcmc.like
    ioblk.pt.allprior = np.ones_like(ioblk.pt.temps) * ioblk.mcmc.prior
    ioblk.pt.allattempts = np.zeros((ioblk.mcmc.nfreepar, ioblk.pt.ntemp))
    ioblk.pt.allaccepts = np.zeros((ioblk.mcmc.nfreepar, ioblk.pt.ntemp))

    # Test prior
    ioblk, err = ioblk.func_prior(ioblk)
    # Test likelihood
    ioblk, err = ioblk.func_likehood(ioblk)
    ioblk.mcmc.like = ioblk.mcmc.like * ioblk.pt.curtemp
    ioblk.mcmc.pos = 1  # Suppress plotting temporarily
    # Test mcmc step  (RNG-consuming -- see the note above)
    ioblk = pgmcmc_one_mcmc_step(ioblk)

    # Refill data for all temps
    ioblk.pt.allphysval = np.tile(ioblk.physvals.reshape(ioblk.nparm, 1),
                                  (1, ioblk.pt.ntemp))
    ioblk.pt.allcalcval = np.tile(ioblk.calcvals.reshape(ioblk.nparm, 1),
                                  (1, ioblk.pt.ntemp))
    ioblk.pt.alllike = np.ones_like(ioblk.pt.temps) * ioblk.mcmc.like
    ioblk.pt.allprior = np.ones_like(ioblk.pt.temps) * ioblk.mcmc.prior

    return ioblk


def boundedvals(ioblk: pgmcmc_ioblk) -> tuple[pgmcmc_ioblk, int]:
    """physvals/calcvals -> bounded (logistic) space (L775-793, verbatim)."""
    err = 0  # Error flag
    maxmindelta = ioblk.calcval_maxs - ioblk.calcval_mins
    datamindelta = np.copy(ioblk.calcvals) - ioblk.calcval_mins
    ioblk.boundedvals = -np.log(maxmindelta / datamindelta - 1.0)
    if ~np.isfinite(ioblk.boundedvals).all():
        print("Bounded Vals Bad")
        print(ioblk.boundedvals)
        print(ioblk.calcvals)
        print(ioblk.physvals)
        err = 1
    return ioblk, err


def unboundedvals(ioblk: pgmcmc_ioblk) -> tuple[pgmcmc_ioblk, int]:
    """bounded (logistic) space -> calcvals (L795-814, verbatim)."""
    err = 0  # Error flag
    maxmindelta = ioblk.calcval_maxs - ioblk.calcval_mins
    ioblk.calcvals = ioblk.calcval_mins + \
        (maxmindelta / (1.0 + np.exp(-np.copy(ioblk.boundedvals))))
    if ~np.isfinite(ioblk.calcvals).all():
        print("Calculation Vals Bad")
        print(ioblk.calcvals)
        print(ioblk.boundedvals)
        err = 1
    return ioblk, err


def phaseData(t: np.ndarray, per: float, to: float) -> np.ndarray:
    """Phase data at period ``per`` centred on ``to`` (L48-60, verbatim).

    Returns ``phi`` with ``-0.5 < phi <= 0.5``.
    """
    phi = np.mod(t - to, per) / per
    phi = np.where(phi > 0.5, phi - 1.0, phi)
    return phi


def trapezoid(t: np.ndarray, depth: float, bigT: float, littleT: float) -> np.ndarray:
    """Trapezoid model (L68-89, verbatim)."""
    output = np.full_like(t, 1.0)
    t = np.abs(t)
    output = np.where(t <= littleT / 2.0, 1.0 - depth, output)
    output = np.where(np.logical_and(t > littleT / 2.0, t <= bigT / 2.0),
                      1.0 - depth + ((depth / ((bigT - littleT) / 2.0)) * (t - littleT / 2.0)),
                      output)
    return output


def _perf_precompute(ioblk: pgmcmc_ioblk) -> dict:
    """Point sets for the parity-preserving fit speedup (2026-11-01).

    The trapezoid model is EXACTLY 1.0 outside ``|t - To| <= BigT/2`` (the
    np.where branch is unselected, no arithmetic), and the minimizer keeps
    ``To`` inside the seed epoch +/- half-To-bound and ``BigT`` strictly
    below ``physval_maxs[3]`` (the logistic bounded space), so any data
    point further than ``to_shift + BigTmax/2 + cadlen`` from the seed
    epoch (in phase) is outside the trapezoid's support for EVERY
    Nelder-Mead iterate.  For those points the chain's model value is 1.0 on
    every evaluation, so computing the trapezoid only on the band that can
    ever be in support yields bit-identical model values, bit-identical
    chi2 at every call, and therefore the identical NM trajectory and basin
    (verified: tests/agent/probes/perf_fit_equiv_check.py, incl. the TCE-seed
    stationary 427240420 and the near-tie 441808642).  The ``+ cadlen``
    margin covers subsampled evaluation points, which are evaluated within
    +/- cadlen/2 of their sample point.

    Also precomputed once: the ``fitdata`` index array the likelihood sums
    over, and its normlc/errData numerator/denominator slices (all
    invariants of the fit).
    """
    per = float(ioblk.origests[0])
    seed_to = float(ioblk.origests[1])
    to_shift = float(max(ioblk.physval_maxs[1] - seed_to,
                         seed_to - ioblk.physval_mins[1]))
    support_half = to_shift + 0.5 * float(ioblk.physval_maxs[3]) \
        + float(ioblk.parm.cadlen)
    phi_seed = phaseData(ioblk.normts, per, seed_to)
    band = np.abs(phi_seed) <= support_half / per

    ts = ioblk.normts
    fitdata = ioblk.fitdata
    sampleit = ioblk.sampleit
    band_idx = np.where(band)[0]
    pos_of = np.full(ts.size, -1, dtype=np.intp)
    pos_of[band_idx] = np.arange(band_idx.size, dtype=np.intp)
    ib = band_idx[fitdata[band_idx]]                    # in-band fitdata points
    act1 = ib[sampleit[ib] == 1]
    act2 = ib[sampleit[ib] > 1]
    resid_idx = np.where(fitdata)[0]
    return dict(band_ts=ts[band_idx],
                act1=act1, act1_pos=pos_of[act1],
                act2=act2, act2_pos=pos_of[act2],
                resid_idx=resid_idx,
                resid_num=np.asarray(ioblk.normlc[resid_idx]),
                resid_den=np.asarray(ioblk.errData[resid_idx]))


def pgmcmc_model(ioblk: pgmcmc_ioblk) -> tuple[pgmcmc_ioblk, int]:
    """Subsampled trapezoid model at current physvals (L91-140, verbatim).

    Parity-preserving speedup (2026-11-01): the trapezoid is evaluated only
    on the points that can ever be in support for any minimizer iterate
    (see ``_perf_precompute``); every excluded point's model value is
    exactly 1.0 in both the original and the reduced code, so ``modellc``
    and every downstream chi2 are bit-identical.  The per-evaluation
    ``np.where`` mask scans over the whole light curve are precomputed.
    """
    err = 0
    per = ioblk.physvals[0]
    to = ioblk.physvals[1]
    depth = ioblk.physvals[2]
    bigT = ioblk.physvals[3]
    littleT = ioblk.physvals[4]

    ts = ioblk.normts
    pre = getattr(ioblk, "_perfpre", None)
    if pre is None:
        pre = _perf_precompute(ioblk)
        ioblk._perfpre = pre
    phi = phaseData(pre["band_ts"], per, to)
    lc = np.ones_like(ioblk.normts)
    cadlen = ioblk.parm.cadlen
    samplen = ioblk.parm.samplen
    # Data points that do not need subsampling
    idx = pre["act1"]
    if idx.size > 0:
        ztmp = phi[pre["act1_pos"]] * per
        lctmp = trapezoid(ztmp, depth, bigT, littleT)
        lc[idx] = lctmp
    # Data points that need subsampling
    idx = pre["act2"]
    if idx.size > 0:
        ztmp = phi[pre["act2_pos"]] * per
        deltaXSmall = cadlen / float(samplen)
        smallBlock = np.linspace(-cadlen / 2.0 + deltaXSmall / 2.0,
                                 cadlen / 2.0 - deltaXSmall / 2.0, samplen)
        oN = ztmp.size
        ztmp_highres = np.tile(ztmp, samplen)
        ztmp_highres = np.reshape(ztmp_highres, (samplen, oN))
        smallBlock_highres = np.tile(smallBlock, oN)
        smallBlock_highres = np.reshape(smallBlock_highres, (oN, samplen))
        smallBlock_highres = np.transpose(smallBlock_highres)
        ztmp_highres = ztmp_highres + smallBlock_highres
        ztmp_highres = ztmp_highres.ravel(order='F')
        lctmp_highres = trapezoid(ztmp_highres, depth, bigT, littleT)
        nN = ztmp_highres.size
        lctmp = lctmp_highres.reshape([oN, nN // oN]).mean(1)
        lc[idx] = lctmp

    ioblk.modellc = lc
    if np.sum(np.isfinite(lc)) != lc.size:
        err = 1
    return ioblk, err


def pgmcmc_likehood(ioblk: pgmcmc_ioblk) -> tuple[pgmcmc_ioblk, int]:
    """chi-square likelihood over fitdata (L142-181, verbatim).

    Parity-preserving speedup (2026-11-01): the ``fitdata`` index array and
    its normlc/errData slices are invariants of the fit, so they are
    computed once (``_perf_precompute``) instead of per evaluation.  The
    summed values and their order are unchanged, so every chi2 is
    bit-identical to the original code.
    """
    err = 0
    ioblk.likecount += 1
    # Users model
    ioblk, err = pgmcmc_model(ioblk)

    # Model valid -> compute likelihood
    if (err == 0):
        pre = ioblk._perfpre
        idx = pre["resid_idx"]
        residuals = (pre["resid_num"] - ioblk.modellc[idx]) / pre["resid_den"]
        ioblk.mcmc.chi2 = np.sum(residuals ** 2)
        ioblk.mcmc.like = np.log10(ioblk.mcmc.chi2)
        if (ioblk.mcmc.chi2 < ioblk.chi2min):
            ioblk.chi2min = ioblk.mcmc.chi2
            ioblk.bestphysvals = ioblk.physvals
            ioblk.bestcalcvals = ioblk.calcvals
    return ioblk, err


def pgmcmc_calcvals(ioblk: pgmcmc_ioblk) -> tuple[pgmcmc_ioblk, int]:
    """physvals -> calcvals (littleT/bigT ratio at index 4; L188-218, verbatim)."""
    err = 0
    per = ioblk.physvals[0]
    to = ioblk.physvals[1]
    depth = ioblk.physvals[2]
    bigts = ioblk.physvals[3]
    littlets = ioblk.physvals[4]

    ioblk.calcvals[0] = per
    ioblk.calcvals[1] = to
    ioblk.calcvals[2] = depth
    ioblk.calcvals[3] = bigts
    ioblk.calcvals[4] = littlets / bigts

    if ~np.isfinite(ioblk.calcvals).all():
        print("Calculation Values Bad")
        print(ioblk.calcvals)
        print(ioblk.physvals)
        err = 1
    return ioblk, err


def pgmcmc_physvals(ioblk: pgmcmc_ioblk) -> tuple[pgmcmc_ioblk, int]:
    """calcvals -> physvals (littleT = ratio * bigT at index 4; L220-249)."""
    err = 0
    per = ioblk.calcvals[0]
    to = ioblk.calcvals[1]
    depth = ioblk.calcvals[2]
    bigts = ioblk.calcvals[3]
    lilbigratio = ioblk.calcvals[4]

    ioblk.physvals[0] = per
    ioblk.physvals[1] = to
    ioblk.physvals[2] = depth
    ioblk.physvals[3] = bigts
    ioblk.physvals[4] = lilbigratio * bigts
    if ~np.isfinite(ioblk.physvals).all():
        print("Physical Values Bad")
        print(ioblk.calcvals)
        print(ioblk.physvals)
        err = 1
    return ioblk, err


def pgmcmc_prior(ioblk: pgmcmc_ioblk) -> tuple[pgmcmc_ioblk, int]:
    """Bounds check + flat prior (L251-284, verbatim)."""
    err = 0
    prior = 0.0
    ioblk.calcvals[ioblk.mcmc.paridx] = ioblk.mcmc.pars
    # First the calcvals must be in bounds
    anybadcheck = np.any(np.logical_or(ioblk.calcvals < ioblk.calcval_mins,
                                       ioblk.calcvals > ioblk.calcval_maxs))
    if (anybadcheck):
        err = 1
    else:
        ioblk, err = pgmcmc_physvals(ioblk)
        # physvals must be in bounds
        anybadcheck2 = np.any(np.logical_or(ioblk.physvals < ioblk.physval_mins,
                                            ioblk.physvals > ioblk.physval_maxs))
        if (anybadcheck2):
            err = 1

    # If variables are within bounds then proceed to calculate prior
    if (err == 0):
        priorvals = np.log(1.0 / (ioblk.physval_maxs - ioblk.physval_mins))
        prior = np.sum(priorvals)
        if ~np.isfinite(prior):
            print("Non Finite Prior")
            print(ioblk.physvals)
        if ~np.isreal(prior):
            print("Non Real Prior")
            print(ioblk.physvals)
    ioblk.mcmc.prior = prior
    return ioblk, err


def minimizer_likehood(sParms: np.ndarray, ioblk: pgmcmc_ioblk) -> float:
    """Nelder-Mead objective: chi2 of the free parameters (L883-890)."""
    ioblk.mcmc.pos += 1
    ioblk.boundedvals[ioblk.mcmc.paridx] = np.copy(sParms)
    ioblk, err = unboundedvals(ioblk)
    ioblk, err = ioblk.func_physvals(ioblk)
    ioblk, err = ioblk.func_likehood(ioblk)
    return np.log10(ioblk.mcmc.chi2)


def pgmcmc_run_minimizer(
    ioblk: pgmcmc_ioblk,
    nIter: int,
    startLocs: np.ndarray | None = None,
    xtol: float = 1e-5,
    ftol: float = 1e-5,
    maxiter: int = 2000,
    maxfev: int = 2000,
) -> pgmcmc_ioblk:
    """nIter random-start Nelder-Mead, keep best chi2 (L816-881, verbatim).

    The Nelder-Mead tolerances (``xtol``/``ftol``/``maxiter``/``maxfev``)
    previously lived as hard-coded literals; they are now keyword
    parameters with the chain's parity values as defaults.
    """
    bestChi2s = np.zeros(nIter)
    bestParameters = np.zeros((ioblk.physvals.size, nIter))
    gdFits = np.zeros(nIter, dtype=np.bool_)
    ioblk, err = boundedvals(ioblk)

    ioblk.boundedvalsavs = np.copy(ioblk.boundedvals)
    ioblk.bestboundedvals = np.copy(ioblk.boundedvals)
    ioblk.minimized = False
    ioblk.mcmc.curpar = 0

    for i in range(nIter):
        if startLocs is None:
            ioblk.calcvals = ioblk.calcval_mins + \
                np.random.rand(ioblk.calcvals.size) * \
                (ioblk.calcval_maxs - ioblk.calcval_mins)
        else:
            ioblk.calcvals = startLocs[i, :]
        # Replace random starts with parameters values that are fixed
        ioblk.calcvals = np.where(ioblk.fixed == 1, ioblk.calcvalsavs,
                                  ioblk.calcvals)
        ioblk, err = boundedvals(ioblk)
        startParameters = ioblk.boundedvals[ioblk.mcmc.paridx]
        usemethod = 'Nelder-Mead'
        useoptions = {'xtol': xtol, 'ftol': ftol, 'maxiter': maxiter, 'maxfev': maxfev}
        allOutput = opt.minimize(minimizer_likehood, startParameters, args=(ioblk,),
                                 method=usemethod, options=useoptions)
        ioblk.boundedvals[ioblk.mcmc.paridx] = allOutput['x']
        ioblk.boundedvals = np.where(ioblk.fixed == 1, ioblk.boundedvalsavs,
                                     ioblk.boundedvals)
        ioblk, err = unboundedvals(ioblk)
        ioblk, err = ioblk.func_physvals(ioblk)
        chi2min = allOutput['fun']
        if ioblk.parm.debugLevel > 0:
            strout = "%s %d %s %f" % ("It: ", i, " Chi2: ", chi2min)
            print(strout)
            print(ioblk.physvals)
        if np.isfinite(ioblk.physvals).all():
            gdFits[i] = True
            bestChi2s[i] = chi2min
            bestParameters[:, i] = ioblk.physvals

    # Done with iterations find the best one by chi2min
    bestMaskedIdx = np.argmin(bestChi2s[gdFits])
    ioblk.chi2min = bestChi2s[gdFits][bestMaskedIdx]
    ioblk.bestphysvals = bestParameters[:, gdFits][:, bestMaskedIdx]
    ioblk.physvals = np.copy(ioblk.bestphysvals)
    ioblk, err = ioblk.func_calcvals(ioblk)
    ioblk, err = boundedvals(ioblk)
    ioblk.bestboundedvals = ioblk.boundedvals
    if ioblk.parm.debugLevel > 0:
        strout = "%s %f" % ("Overall Best Chi2 Min: ", ioblk.chi2min)
        print(strout)
        print(ioblk.physvals)
    ioblk.minimized = True
    return ioblk
