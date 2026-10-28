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
  pgmcmc_setup        code/pgmcmc.py        L472-515 (trimmed; see docstring)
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


def pgmcmc_setup(ioblk: pgmcmc_ioblk) -> pgmcmc_ioblk:
    """Populate the state the minimiser reads (L472-515 of pgmcmc.py).

    This is the chain's ``pgmcmc_setup`` minus the parallel-tempering block,
    the debug figures, the prior/likelihood/mcmc-step tests, and the
    ``pgmcmc_save_state`` call -- none of which ``pgmcmc_run_minimizer`` uses
    (it re-seeds ``calcvals`` with random starts and computes its own chi2).
    The state it does set -- ``physvals/calcvals``, ``*valsavs``,
    ``mcmc.paridx/pars/pos``, ``chi2min``/``expchi2``/``likenorm``, ``scls``
    -- is copied verbatim.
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


def pgmcmc_model(ioblk: pgmcmc_ioblk) -> tuple[pgmcmc_ioblk, int]:
    """Subsampled trapezoid model at current physvals (L91-140, verbatim)."""
    err = 0
    per = ioblk.physvals[0]
    to = ioblk.physvals[1]
    depth = ioblk.physvals[2]
    bigT = ioblk.physvals[3]
    littleT = ioblk.physvals[4]

    ts = ioblk.normts
    phi = phaseData(ts, per, to)
    lc = np.ones_like(ioblk.normts)
    cadlen = ioblk.parm.cadlen
    samplen = ioblk.parm.samplen
    # Data points that do not need subsampling
    idx = np.where(np.logical_and(ioblk.fitdata, ioblk.sampleit == 1))[0]
    if idx.size > 0:
        ztmp = phi[idx] * per
        lctmp = trapezoid(ztmp, depth, bigT, littleT)
        lc[idx] = lctmp
    # Data points that need subsampling
    idx = np.where(np.logical_and(ioblk.fitdata, ioblk.sampleit > 1))[0]
    if idx.size > 0:
        ztmp = phi[idx] * per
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
    """chi-square likelihood over fitdata (L142-181, verbatim)."""
    err = 0
    ioblk.likecount += 1
    # Users model
    ioblk, err = pgmcmc_model(ioblk)

    # Model valid -> compute likelihood
    if (err == 0):
        idx = np.where(ioblk.fitdata)[0]
        residuals = (ioblk.normlc[idx] - ioblk.modellc[idx]) / (ioblk.errData[idx])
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
