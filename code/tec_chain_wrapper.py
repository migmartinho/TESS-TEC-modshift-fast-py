#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tec_chain_wrapper.py
====================
Batch wrapper for the **reference TEC production chain** (the C++ ``modshift``
page pipeline as run in production): per job it stages the raw SPOC products
into the production directory layout, patches the two hardcoded ``/pdo``
paths the scripts expect, compiles ``modshift.cpp``, and runs the chain in
``tec_commands.dat`` order — ``gather -> resamp -> SES -> flux-triage ->
modshift_test 1 -> (sweet/grab_flxwcent/modump/gen_twexo) -> modshift_test 2``.

It is the counterpart of ``tec_page_wrapper.py`` (the in-house page-only
wrapper: the same modshift page, generated without the upstream chain) and
deliberately mirrors its CLI and CSV contract so the two can be pointed at
the SAME TCE list and the SAME product directories and their outputs
compared head to head:

    uid,target_id,sector_run,mode[,planet,sectors]

Product acquisition is IDENTICAL to the in-house wrapper's: the shared
module ``tec_products.py`` resolves each (TIC, sector) product via

    1. user-supplied directories (``--xml-dir`` / ``--fits-dir`` / ``--lc-dir``;
       flat or nested libraries, newest SPOC reprocessing first);
    2. the local MAST product cache (``--cache-dir``);
    3. a live MAST download (exact-name portal endpoint, then astroquery).

Semantics notes (by design)
---------------------------
* Product resolution is at the RUN level (federated): one DV XML + one
  federated DVT per run (the production multi-sector shape), resolved via
  the in-house proven recipes (``resolve_seed_xml`` + ``tec_products.
  resolve_run_dvt``).  The staging follows ``code/tec_make_params.py``:
  single-sector runs use sector = S / resamp = 5; federated runs use
  sector = -1 / tecdir = ``sectorS1-S2`` / resamp = 1, so the chain's
  ``S{sector}`` hand-off resolves to ``S-1`` consistently across
  ``dvts_bulk_resamp`` -> ``ses_mes_stats`` -> ``modshift_test``.
* ``--no-skyline`` runs without the skyline badTimes feed (the
  reference-comparison condition of the proven 10-16 batch).
* ``mode='ffi'`` rows are reported ``skip-ffi`` (not failed): the TEC chain
  consumes SPOC 2-min DV products only; FFI is in-house-side only.
* A job is ``ok`` when every REQUIRED chain step succeeds.  Whether the
  TCE itself gets a page is a genuine chain decision: ``flux_triage`` can
  legitimately veto it (e.g. ``newMesBelowThresh``) and then ``modshift``
  emits no page for it.  Such jobs are reported ``ok-vetted-out`` with the
  triage line preserved, so "no page" is never confused with "pipeline broke".
* Optional chain steps (federation/TOI database calls, TPF ...) get a short
  cap; a hung remote step is recorded ``skip``/``skip-timeout`` and the
  chain proceeds, instead of blocking the batch.

Exit codes: 0 = all jobs ``ok``/``ok-vetted-out``/``skip-ffi``;
1 = at least one job errored; 2 = setup/usage error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

CODE_DIR = str(Path(__file__).resolve().parent)
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)
# The in-house pipeline lives in the sibling ``inhouse/`` directory (project
# split: TEC chain code stays in ``code/``).  This wrapper reuses the
# in-house shared CSV row contract and product-acquisition layer by design.
INHOUSE_DIR = str(Path(CODE_DIR).parent / "inhouse")
if INHOUSE_DIR not in sys.path:
    sys.path.insert(0, INHOUSE_DIR)
import tec_products                    # shared SPOC product acquisition  # noqa: E402
from tec_page_wrapper import (TceRow, parse_csv, resolve_seed_xml)  # noqa: E402

PYTHON = sys.executable
GXX = os.environ.get("CXX", "g++")

# ----------------------------------------------------------------------------
#  The production chain (tec_commands.dat order, through `modshift_test.py 2`)
#  required=True steps abort the chain on non-zero exit; required=False
#  steps (federation/TOI lookups, TPF, report pages) are best effort.
# ----------------------------------------------------------------------------
CHAIN: Tuple[Tuple[str, Tuple[str, ...], bool], ...] = (
    ("gather",      ("gather_tce_fromdvxml.py",),                        True),
    ("dump_info",   ("dump_tce_info.py",),                               False),
    ("dvts",        ("dvts_bulk_resamp.py",),                            True),
    ("skyline",     ("skyline_spoc.py",),                                False),
    ("fed_known",   ("federate_knownPWtce.py",),                         False),
    ("selfmatch",   ("selfMatch_spoc.py",),                              False),
    ("dv_report",   ("get_dv_report_page.py",),                          False),
    ("fed_toi",     ("federate_toiWtce.py",),                            False),
    ("tpf",         ("tpf_bulk_resamp.py",),                             False),
    ("ses_mes",     ("ses_mes_stats.py", "-w", "0", "-n", "1"),          True),
    ("flux_triage", ("flux_triage.py",),                                 True),
    ("modshift1",   ("modshift_test.py", "1"),                           True),
    ("sweet",       ("sweet_test.py",),                                  False),
    ("flxwcent",    ("grab_flxwcent.py",),                               False),
    ("modump",      ("modump_check.py",),                                False),
    ("twexo",       ("gen_twexo.py",),                                   False),
    ("modshift2",   ("modshift_test.py", "2"),                           True),
)

# Minimal path/compat patches applied to the JOB-LOCAL code copy only (the
# repo files stay pristine).  The /pdo* paths are the production mount points
# the scripts hardcode; the numpy>=2 lines guard two real incompatibilities
# (scalar assignment; single-row genfromtxt returning a 0-d array).
NP_PATCHES: Tuple[Tuple[str, str], ...] = (
    ("allvet[i] = fvvet[idx]",
     "allvet[i] = fvvet[idx][0]  # numpy>=2 scalar fix"),
    ("dataBlock = np.genfromtxt(vetFile, dtype=[int,int,int,'S1'])",
     "dataBlock = np.atleast_1d(np.genfromtxt(vetFile, dtype=[int,int,int,'S1']))"
     "  # numpy>=2: single-row genfromtxt is 0-d"),
)

_LC_NAME_RE = re.compile(r"^(?P<pre>.*)?(?P<tic>\d{16})-(?P<num>\d{3,5})-s_lc\.fits$", re.I)
_DVNUM_RE = re.compile(r"-(\d{3,5})_dvr\.xml$", re.I)


def lc_prefix_number(path: Optional[str]) -> Tuple[str, str]:
    """Derive the per-job ``lcpre``/``lcnum`` params from a 2-min LC name.

    Parameters
    ----------
    path : str or None
        The local LC product path (``...-<lcnum>-s_lc.fits``).

    Returns
    -------
    (str, str)
        (lcpre, lcnum); both empty when no LC is available.
    """
    if not path:
        return "", ""
    m = _LC_NAME_RE.match(os.path.basename(path))
    if not m:
        return "", ""
    return (m.group("pre") or ""), m.group("num")


def resolve_job_products(tic16: str, run_start: int, run_end: int,
                         planet: int, mode: Optional[str],
                         xml_dirs: Sequence[str], fits_dirs: Sequence[str],
                         lc_dirs: Sequence[str], cache_dir: str,
                         local_only: bool, retries: int,
                         timeout_s: float
                         ) -> Tuple[Dict, List[str]]:
    """Resolve the one RUN's products the chain needs (federated per-run).

    Production multi-sector jobs consume ONE DV XML + ONE federated DVT file
    per run (e.g. ``…s0014-s0086-…-00971_dvt.fits``), not one product per
    member sector.  (The 2026-10-23 failure demanded a per-sector product
    for every sector of the run range and missed 15/15 against this
    federated layout.)

    Resolution uses the in-house proven recipes (``resolve_seed_xml`` for
    the run's XML + ``tec_products.resolve_run_dvt`` for the run's DVT,
    whose name is deterministic from the XML), so the TEC side is fed
    exactly the way the in-house side is.  The 2-min LC is best-effort
    only: production multi-sector runs carry no LC file.

    Parameters
    ----------
    tic16 : str
        16-digit zero-padded TIC.
    planet : int
        Planet number (1-based) the XML must carry.
    mode : str or None
        Data mode (``"2min"``); families are preferred on the XML scan.
    xml_dirs / fits_dirs / lc_dirs : sequence of str
        User-supplied product directories.
    cache_dir : str
        MAST cache root (also the download destination).
    local_only : bool
        If True, MAST is never contacted.
    retries, timeout_s : int, float
        Download attempt count / per-attempt socket timeout.

    Returns
    -------
    (dict, list of str)
        ``{"xml": path|None, "dvt": path|None, "lc": path|None}`` and a
        list of notes/warnings.
    """
    notes: List[str] = []
    out: Dict[str, Optional[str]] = {"xml": None, "dvt": None, "lc": None}

    xml_path, _xml_secs, seed_note = resolve_seed_xml(
        tic16, planet, run_start, run_end, xml_dirs, cache_dir,
        local_only=local_only, mode=mode)
    if xml_path is None:
        notes.append("xml:run%d-%d:miss" % (run_start, run_end))
        return out, notes
    out["xml"] = xml_path
    if seed_note:
        notes.append(seed_note)

    prod_cache = os.path.join(cache_dir, "tess_phot_%s" % tic16)
    dvt = tec_products.resolve_run_dvt(
        xml_path, [*fits_dirs, *xml_dirs, prod_cache], cache_dir,
        local_only=local_only)
    if dvt is None:
        notes.append("dvt:run%d-%d:miss" % (run_start, run_end))
    else:
        out["dvt"] = dvt

    # LC: production multi-sector runs carry none; best-effort per last sector.
    lc = tec_products.find_product_in_dirs(
        [*lc_dirs, prod_cache], tic16, run_end, "lc")
    if lc:
        out["lc"] = lc
    else:
        notes.append("lc:run%d-%d:miss(optional)" % (run_start, run_end))

    return out, notes


def stage_job(jobdir: str, tic16: str, run_start: int, run_end: int,
              products: Dict) -> Tuple[str, str]:
    """Stage the production layout for one job and build the job-local code.

    Production semantics for the chain hand-off (``code/tec_make_params.py``):

    * single-sector run (run_start == run_end): ``singlesector=True``,
      ``sector = sector1 = sector2 = S``, ``tecdir = 'sectorS'``,
      ``resamp = 5`` (L47-61).
    * multi-sector (federated) run: ``singlesector=False``,
      ``sector = -1``, ``tecdir = 'sectorS1-S2'``, ``resamp = 1`` (L63-86).
      ``sector = -1`` is what makes the chain's ``S{sector}`` hand-off line
      up: ``dvts_bulk_resamp`` (SECTOR_OVRRIDE = -1) writes ``S-1/...``, and
      ``ses_mes_stats`` (L304) / ``modshift_test`` (L310, L407) read
      ``tp.sector`` = -1 -> ``S-1``.  (The previous wrapper value
      sector = run_start broke that hand-off, on top of the 2026-10-23
      15/15 product-resolution failures.)

    The run's federated DVT is staged ONCE (``dvts_bulk_resamp`` globs
    ``*dvt.fits*`` under ``spoc-data/<spocdir>/dv-time-series/``);
    production multi-sector runs carry no LC.

    Layout:

        <jobdir>/spoc-data/<spocdir>/dv-results/<run XML>
        <jobdir>/spoc-data/<spocdir>/dv-time-series/<federated DVT>
        <jobdir>/spoc-data/<spocdir>/light-curve/   (optional LC, +.gz)
        <jobdir>/spocvet/<tecdir>/                   (dvts/SES write here)
        <jobdir>/teccode/                            (patched code copy)
        <jobdir>/modshift                            (compiled binary)

    Parameters
    ----------
    jobdir : str
        Fresh job directory (wiped if it exists).
    tic16 : str
        The 16-digit TIC.
    run_start, run_end : int
        The run's sector range (CSV ``sector_run``).
    products : dict
        Run-level resolved product paths (from ``resolve_job_products``):
        ``{"xml": path|None, "dvt": path|None, "lc": path|None}``.

    Returns
    -------
    (str, str)
        (tecdir name, spocdir name).
    """
    if os.path.isdir(jobdir):
        shutil.rmtree(jobdir)
    single = (run_start == run_end)
    if single:
        spocdir = "sector-%03d" % run_start
        tecdir = "sector%d" % run_start
        tecfile = "sector-%d" % run_start
        resamp = 5          # tec_make_params L61 (single-sector)
        sector = run_start
    else:
        spocdir = "sector-%03d-%03d" % (run_start, run_end)
        tecdir = "sector%d-%d" % (run_start, run_end)
        tecfile = "sector-%d-%d" % (run_start, run_end)
        resamp = 1          # tec_make_params L86 (multi-sector; the run DVT is
        sector = -1         #   already ~10-min, as in the proven 10-16/10-25)
    usedate = time.strftime("%Y%m%d")
    xd = os.path.join(jobdir, "spoc-data", spocdir, "dv-results")
    dvdir = os.path.join(jobdir, "spoc-data", spocdir, "dv-time-series")
    lcdir = os.path.join(jobdir, "spoc-data", spocdir, "light-curve")
    for d in (xd, dvdir, lcdir):
        os.makedirs(d, exist_ok=True)
    os.makedirs(os.path.join(jobdir, "spocvet", tecdir), exist_ok=True)

    if products["xml"]:
        # keep the production basename (dvnum etc. is load-bearing)
        shutil.copy2(products["xml"], xd)
    if products["dvt"]:
        # the run's federated DVT, staged once under its production name
        shutil.copy2(products["dvt"], dvdir)
    lcpre, lcnum = "x", "x"
    if products["lc"]:
        shutil.copy2(products["lc"], lcdir)
        lp, ln = lc_prefix_number(products["lc"])
        if lp:
            lcpre, lcnum = lp, ln
        base = os.path.basename(products["lc"])
        with open(products["lc"], "rb") as fin, \
                gzip_open_for(lcdir + "/" + base + ".gz") as fout:
            shutil.copyfileobj(fin, fout)

    # dvpre/dvnum from the DVT basename (production derives them from the DV
    # product name -- tec_make_params L91-96)
    dvpre, dvnum = "x", "x"
    if products["dvt"]:
        segs = os.path.basename(products["dvt"]).split("-")
        dvpre = segs[0] + "-"
        dvnum = segs[-1].lower().replace("_dvt.fits", "")[:5]

    # job-local code copy + path/compat patches (repo stays pristine)
    tc = os.path.join(jobdir, "teccode")
    shutil.copytree(CODE_DIR, tc,
                    ignore=shutil.ignore_patterns("__pycache__", "*.doc", "data"))
    pat1 = "/pdo/users/cjburke/spocvet/sector4/modshift"
    pat2 = "/pdo/users/cjburke/spocvet"
    pat3 = "/pdo/spoc-data"
    for fn in os.listdir(tc):
        if not fn.endswith(".py"):
            continue
        p = os.path.join(tc, fn)
        src = open(p).read()
        out = src.replace(pat1, os.path.join(jobdir, "modshift"))
        out = out.replace(pat2, os.path.join(jobdir, "spocvet"))
        out = out.replace(pat3, os.path.join(jobdir, "spoc-data"))
        for old, new in NP_PATCHES:
            out = out.replace(old, new)
        if out != src:
            open(p, "w").write(out)

    # per-job TEC parameters (the chain reads tec_used_params in CWD; mirrors
    # the single/multi branches of code/tec_make_params.py)
    params = """# auto-generated per-job TEC parameters (production semantics)
class tec_use_params:
    def __init__(self):
        self.singlesector = %s
        self.sector = %d
        self.sector1 = %d
        self.sector2 = %d
        self.tecdir = '%s'
        self.spocdir = '%s'
        self.tecfile = '%s_%s'
        self.toifile = 'FIXED-%s'
        self.lcpre = '%s'
        self.lcnum = '%s'
        self.dvpre = '%s'
        self.dvnum = '%s'
        self.resamp = %d
""" % (single, sector, run_start, run_end, tecdir, spocdir,
       tecfile, usedate, usedate, lcpre, lcnum, dvpre, dvnum, resamp)
    open(os.path.join(tc, "tec_used_params.py"), "w").write(params)

    # compile the C++ page engine (missing <cmath> in the source -> -include)
    r = subprocess.run(
        [GXX, "-std=c++11", "-Wno-unused-result", "-O3",
         "-include", "cmath", "-o", os.path.join(jobdir, "modshift"),
         os.path.join(CODE_DIR, "modshift.cpp")],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("modshift.cpp compile failed: %s" % r.stderr[-400:])
    return tecdir, spocdir


def gzip_open_for(path: str):
    """Open a gzip file for binary writing (kept indirect for testability)."""
    import gzip
    return gzip.open(path, "wb")


def run_chain(jobdir: str, req_timeout: float = 600.0, opt_timeout: float = 30.0,
              no_skyline: bool = False) -> List[Dict]:
    """Run the production chain steps in order; return the step log.

    Optional (non-required) steps get a short cap: a remote TOI/federation
    hang records ``skip``/``skip-timeout`` and the chain continues, so one
    unreachable service cannot stall the whole batch.

    ``no_skyline`` skips the skyline step and removes any stale
    ``skyline_data_*`` feed: the reference-comparison condition of the
    proven 10-16 batch (production's badTimes feed is not available
    locally, and a locally-built skyline legitimately vetted the
    single-candidate anchor out).

    Parameters
    ----------
    jobdir : str
        The staged job directory (CWD for every step).
    req_timeout, opt_timeout : float
        Per-step caps for required / optional steps (seconds).
    no_skyline : bool
        If True, run without the skyline badTimes feed (see above).

    Returns
    -------
    list of dict
        One record per executed step (name, status, wall_s, log, tail).
    """
    env = dict(os.environ, PYTHONPATH=os.path.join(jobdir, "teccode"))
    stepdir = os.path.join(jobdir, "steps")
    os.makedirs(stepdir, exist_ok=True)
    if no_skyline:
        for f in os.listdir(jobdir):
            if f.startswith("skyline_data_") and f.endswith(".txt"):
                os.remove(os.path.join(jobdir, f))
    log: List[Dict] = []
    for name, argv, required in CHAIN:
        if no_skyline and name == "skyline":
            log.append({"step": name, "status": "skip-no-skyline", "rc": None,
                        "wall_s": 0.0})
            continue
        t0 = time.time()
        to = req_timeout if required else opt_timeout
        cmd = [PYTHON, os.path.join(jobdir, "teccode", argv[0])] + list(argv[1:])
        logf = os.path.join(stepdir, "%s.log" % name)
        status, rc, tail = None, None, ""
        try:
            with open(logf, "wb") as lf:
                p = subprocess.run(cmd, cwd=jobdir, env=env, stdin=subprocess.DEVNULL,
                                   stdout=lf, stderr=subprocess.STDOUT, timeout=to)
            rc = p.returncode
            status = "ok" if rc == 0 else ("FAIL" if required else "skip")
        except subprocess.TimeoutExpired:
            status = "FAIL" if required else "skip-timeout"
        if status in ("FAIL", "skip", "skip-timeout"):
            try:
                txt = open(logf, "rb").read().decode("utf-8", "replace").strip()
                tail = " | ".join(txt.splitlines()[-2:])[-220:]
            except OSError:
                pass
        rec = {"step": name, "status": status, "rc": rc,
               "wall_s": round(time.time() - t0, 2), "log": os.path.basename(logf)}
        if tail:
            rec["tail"] = tail
        log.append(rec)
        if required and status == "FAIL":
            break
    return log


def collect_outcomes(jobdir: str, tic16: str) -> Dict:
    """Collect page/veto outcomes of a completed (or partial) chain run.

    Parameters
    ----------
    jobdir : str
        The job directory.
    tic16 : str
        The 16-digit TIC (page filenames embed it).

    Returns
    -------
    dict
        ``pages`` (list of PNG basenames), ``vet`` (flux-triage lines),
        ``spocvet_artifacts`` (relative paths under spocvet/).
    """
    def _base(x: str) -> str:
        return x.replace(jobdir + os.sep, "").replace(jobdir + "/", "")

    # Pages are written relative to the jobdir (CWD of the chain): PNGs and
    # the C++ PDFs (``tess_<tic>_<pn>[-_med]-modshift.pdf``), the latter under
    # the ``spocvet/<tecdir>/S<sec>/<epic>/`` basename prefix.
    pages: List[str] = []
    for root, _dirs, files in os.walk(jobdir):
        for f in files:
            if (f.startswith("tess_") and tic16 in f
                    and (f.endswith(".png") or f.endswith("-modshift.pdf"))):
                pages.append(_base(os.path.join(root, f)))
    pages = sorted(pages)
    vet: List[str] = []
    triage = None
    for f in os.listdir(jobdir):
        if f.startswith("spoc_fluxtriage_") and f.endswith(".txt"):
            triage = f
            break
    if triage:
        try:
            txt = open(os.path.join(jobdir, triage)).read().strip()
            if txt:
                vet = [ln for ln in txt.splitlines() if ln.strip()]
        except OSError:
            pass
    arts = []
    sv = os.path.join(jobdir, "spocvet")
    if os.path.isdir(sv):
        for root, _dirs, files in os.walk(sv):
            arts += [_base(os.path.join(root, f)) for f in sorted(files)]
    return {"pages": pages, "vet": vet, "spocvet_artifacts": sorted(arts)}


def run_one_job(task: Dict) -> Dict:
    """Pool worker: resolve -> stage -> chain -> report for one TCE row.

    Parameters
    ----------
    task : dict
        Row parameters (tic16, planet, run, sectors, mode, dirs, cache,
        workdir, local_only, timeouts...).

    Returns
    -------
    dict
        The job result record (status, wall, steps, pages, products...).
    """
    tic16 = task["tic16"]
    t0 = time.time()
    res: Dict = {
        "uid": task["uid"], "tic": tic16, "planet": task["planet"],
        "run_start": task["run_start"], "run_end": task["run_end"],
        "run_label": task["run_label"],
        "mode": task["mode"],
        "singlesector": task["run_start"] == task["run_end"],
    }
    if task["mode"] not in ("2min", "2min-ffi-ok"):
        res["status"] = "skip-ffi"
        res["reason"] = "TEC chain consumes SPOC 2-min DV products; FFI is in-house-only"
        res["wall_s"] = round(time.time() - t0, 2)
        return res

    # MUST be absolute: every chain step runs with ``cwd=jobdir`` while the
    # stage-script path is built as ``os.path.join(jobdir, "teccode", ...)`` --
    # a relative jobdir would be re-interpreted against ``cwd=jobdir`` and the
    # path would double up (all jobs then fail at the first step, silently
    # mislabelled ``ok-vetted-out``; see the tests-agent regression test).
    jobdir = os.path.abspath(os.path.join(task["workdir"], task["folder"]))
    try:
        products, notes = resolve_job_products(
            tic16, task["run_start"], task["run_end"], task["planet"],
            task["mode"], task["xml_dirs"], task["fits_dirs"], task["lc_dirs"],
            task["cache_dir"], task["local_only"], task["retries"],
            task["timeout_s"])
        res["products"] = dict(products)
        res["notes"] = notes
        missing_req = [n for n in notes if n.endswith(":miss") and not n.endswith("(optional)")]
        if missing_req:
            res["status"] = "error"
            res["reason"] = ("missing required product(s): %s (checked user dirs, "
                             "MAST cache%s; %s)"
                             % (", ".join(missing_req),
                                "" if not task["local_only"] else " only",
                                "local-only mode" if task["local_only"]
                                else "MAST (names not derivable)"))
            res["wall_s"] = round(time.time() - t0, 2)
            return res
        tecdir, spocdir = stage_job(jobdir, tic16, task["run_start"],
                                    task["run_end"], products)
        res["tecdir"], res["spocdir"] = tecdir, spocdir
        log = run_chain(jobdir, req_timeout=task["req_timeout"],
                        opt_timeout=task["opt_timeout"],
                        no_skyline=task.get("no_skyline", False))
        res["steps"] = log
        out = collect_outcomes(jobdir, tic16)
        res["pages"], res["vet"], res["spocvet_artifacts"] = (
            out["pages"], out["vet"], out["spocvet_artifacts"])
        failed = [rec for rec in log if rec.get("status") == "FAIL"]
        if out["pages"]:
            res["status"] = "ok"
        elif failed:
            # A REQUIRED step failed -> the chain aborted, this is a pipeline
            # failure, NOT a legitimate TEC veto (keep "no page" from ever
            # being confused with "pipeline broke" -- see module docstring).
            res["status"] = "error"
            res["reason"] = "required chain step(s) FAILED: %s" % "; ".join(
                "%s: %s" % (rec["step"], (rec.get("tail") or "").strip()[:120]
                                or ("rc=%s" % rec.get("rc")))
                for rec in failed)
        else:
            res["status"] = "ok-vetted-out"
            res["reason"] = "chain completed; no TCE reached a page (flux-triage: %s)" % (
                "; ".join(out["vet"]) if out["vet"]
                else "see spoc_fluxtriage_*.txt / steps/modshift1.log")
    except Exception as e:      # noqa: BLE001 - recorded per-job, batch continues
        res["status"] = "error"
        res["reason"] = "%s: %s" % (type(e).__name__, e)
    res["jobdir"] = jobdir
    res["wall_s"] = round(time.time() - t0, 2)
    return res


# Progress state (module-level so both the single-worker and pool paths
# update the SAME bar; reset per process).
_PROGRESS: Dict[str, Any] = {"rows": [], "workers": 1, "t0": None}
_BAR_WIDTH = 30


def _status_class(r: Dict) -> str:
    """Progress bucket for one job: ok / vet / skip / error."""
    s = r.get("status", "")
    if s == "ok":
        return "ok"
    if s == "ok-vetted-out":
        return "vet"
    if s.startswith("skip"):
        return "skip"
    return "error"


def _progress_note(r: Dict) -> None:
    """Record one finished job in the module-level progress state."""
    if _PROGRESS["t0"] is None:
        _PROGRESS["t0"] = time.time()
    _PROGRESS["rows"].append((float(r.get("wall_s") or 0.0), _status_class(r)))


def _progress_eta(done: int, n: int) -> str:
    """Rough ETA: mean per-job wall x jobs left, divided by workers."""
    if done >= n:
        return "eta=done"
    walls = [w for w, _c in _PROGRESS["rows"]]
    if not walls:
        return "eta=n/a"
    secs = (sum(walls) / len(walls)) * (n - done) / max(1, _PROGRESS["workers"])
    return "eta~%dm%02ds" % (int(secs // 60), int(secs % 60))


def _progress_render(n: int) -> str:
    """The ``progress |...|`` line (counts, pct, elapsed, ETA)."""
    done = len(_PROGRESS["rows"])
    pct = (100.0 * done / n) if n else 0.0
    fill = int(round(_BAR_WIDTH * done / n)) if n else 0
    bar = "█" * fill + "░" * (_BAR_WIDTH - fill)
    counts = {"ok": 0, "vet": 0, "skip": 0, "error": 0}
    for _w, c in _PROGRESS["rows"]:
        counts[c] += 1
    t0 = _PROGRESS["t0"]
    elapsed = int((time.time() - t0) // 60) if t0 else 0
    return ("progress |%s| %d/%d %5.1f%%  ok=%-2d vet=%-2d skip=%-2d err=%-2d"
            "  elapsed=%dm  %s"
            % (bar, done, n, pct, counts["ok"], counts["vet"],
               counts["skip"], counts["error"], elapsed, _progress_eta(done, n)))


def _report_one(i: int, n: int, r: Dict) -> None:
    """Print one batch row (in-house wrapper's console style) + progress."""
    print("[%d/%d] %-6s TIC%s  p%-2d S%-4s %-5s %7.1fs  %s"
          % (i, n, r["status"].split("-")[0].upper(), r["tic"], r["planet"],
             r["run_label"], r["mode"], r["wall_s"],
             (r.get("pages") or [""])[:1][0] if r.get("pages")
             else (r.get("reason") or "")[:96]), flush=True)
    _progress_note(r)
    print(_progress_render(n), flush=True)


def build_tasks(rows: List[TceRow], workdir: str, cache_dir: str,
                xml_dirs: Sequence[str], fits_dirs: Sequence[str],
                lc_dirs: Sequence[str], local_only: bool, retries: int,
                timeout_s: float, default_sectors_cli: Optional[Tuple[int, ...]],
                no_skyline: bool = False,
                req_timeout: float = 600.0, opt_timeout: float = 30.0
                ) -> List[Dict]:
    """Turn parsed CSV rows into pool task dicts.

    Parameters
    ----------
    rows : list of TceRow
        Parsed TCE list.
    workdir : str
        Output root (one folder per job).
    cache_dir : str
        MAST cache root.
    xml_dirs / fits_dirs / lc_dirs : sequence of str
        User product directories.
    local_only : bool
        No network.
    retries, timeout_s : int, float
        Download attempts / per-attempt socket timeout (s).
    default_sectors_cli : tuple of int or None
        ``--sectors`` override (informational; run_start/run_end drive the
        federated product resolution).
    no_skyline : bool
        Run without the skyline badTimes feed (see ``run_chain``).

    Returns
    -------
    list of dict
        One task dict per row.
    """
    tasks: List[Dict] = []
    for row in rows:
        # data sectors (informational): CSV cell > CLI default > the run range.
        # The chain itself consumes ONE federated product per run, resolved
        # from the run's XML -- run_start/run_end drive that resolution.
        secs = row.sectors if row.sectors else default_sectors_cli
        if not secs:
            secs = tuple(range(row.run_start, row.run_end + 1))
        tasks.append({
            "uid": row.uid, "tic16": row.tic16, "planet": row.planet,
            "run_start": row.run_start, "run_end": row.run_end,
            "mode": row.mode, "sectors": sorted(secs),
            "run_label": row.run_label,
            "folder": "%s_p%d_S%s_%s" % (row.tic16, row.planet, row.run_label, row.mode),
            "workdir": workdir, "cache_dir": cache_dir,
            "xml_dirs": list(xml_dirs), "fits_dirs": list(fits_dirs),
            "lc_dirs": list(lc_dirs),
            "local_only": local_only, "retries": retries, "timeout_s": timeout_s,
            "req_timeout": req_timeout, "opt_timeout": opt_timeout,
            "no_skyline": no_skyline,
        })
    return tasks


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point (mirrors ``tec_page_wrapper.py``'s contract)."""
    ap = argparse.ArgumentParser(
        description="Run the reference TEC chain (through `modshift_test.py 2`) "
                    "across a list of TCEs, in parallel, one job per "
                    "(target, sector-run, mode).")
    ap.add_argument("--csv", required=True,
                    help="TCE list CSV (uid,target_id,sector_run,mode[,planet,sectors])")
    ap.add_argument("--mode", default=None,
                    help="data mode '2min' when the CSV lacks a mode column "
                         "(ffi rows are reported skip-ffi)")
    ap.add_argument("--workdir", required=True,
                    help="root output folder (one folder per job)")
    ap.add_argument("--cache-dir", default="_mastrace_cache",
                    help="MAST product cache directory (shared with the in-house wrapper)")
    ap.add_argument("--nproc", type=int, default=os.cpu_count() or 4,
                    help="parallel workers")
    ap.add_argument("--xml-dir", action="append", default=[],
                    help="directory containing the DV XML files (repeatable)")
    ap.add_argument("--fits-dir", action="append", default=[],
                    help="directory containing the DV-TCE FITS files (repeatable)")
    ap.add_argument("--lc-dir", action="append", default=[],
                    help="directory containing the 2-min LCs (repeatable)")
    ap.add_argument("--sectors", default=None,
                    help="comma list of data sectors (e.g. 55,75,82) for rows "
                         "whose CSV cell is empty")
    ap.add_argument("--local-only", action="store_true",
                    help="never download; use only the user dirs / cache")
    ap.add_argument("--no-skyline", action="store_true",
                    help="run without the skyline badTimes feed (the "
                         "reference-comparison condition of the proven 10-16 "
                         "batch; also avoids a locally-built skyline vetoing "
                         "single-candidate TCEs)")
    ap.add_argument("--retries", type=int, default=2,
                    help="per-product download retry count")
    ap.add_argument("--timeout-s", type=float, default=90.0,
                    help="per-attempt download socket timeout (s)")
    ap.add_argument("--req-timeout", type=float, default=600.0,
                    help="per-step wall cap (s) for REQUIRED chain steps; "
                         "raise when ses_mes/modshift_test are slow on the "
                         "local cluster (default 600; the 2026-10-26 15-TCE "
                         "batch needed >3600 for 7 of 15 TCEs)")
    ap.add_argument("--opt-timeout", type=float, default=30.0,
                    help="per-step wall cap (s) for optional chain steps "
                         "(federation/TOI lookups, report pages; default 30)")
    ap.add_argument("--dry-run", action="store_true",
                    help="parse + plan; run nothing")
    args = ap.parse_args(argv)

    if args.mode is not None and args.mode not in ("2min", "ffi"):
        print("ERROR: --mode must be '2min' or 'ffi'", file=sys.stderr)
        return 2
    default_sectors = None
    if args.sectors:
        try:
            default_sectors = tuple(sorted(int(x) for x in args.sectors.split(",") if x.strip()))
        except ValueError:
            print("ERROR: --sectors must be a comma list of ints", file=sys.stderr)
            return 2
    try:
        rows = parse_csv(args.csv, default_sectors=default_sectors,
                         default_mode=args.mode)
    except ValueError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2

    os.makedirs(args.workdir, exist_ok=True)
    tasks = build_tasks(rows, args.workdir, args.cache_dir,
                        args.xml_dir, args.fits_dir,
                        args.lc_dir or args.xml_dir,
                        args.local_only, args.retries, args.timeout_s,
                        default_sectors, no_skyline=args.no_skyline,
                        req_timeout=args.req_timeout,
                        opt_timeout=args.opt_timeout)

    if args.dry_run:
        for t in tasks:
            print("plan: %-14s TIC%s p%d S%-6s mode=%-4s data-sectors=%s"
                  % (t["uid"], t["tic16"], t["planet"], t["run_label"],
                     t["mode"], ",".join("S%d" % s for s in t["sectors"])))
        return 0

    n = len(tasks)
    _PROGRESS["workers"] = max(1, args.nproc or 1)
    print("Running %d TEC-chain job(s) with %d worker(s) ..." % (n, args.nproc),
          flush=True)
    results: List[Dict] = [None] * n      # type: ignore[list-item]
    order = 0
    if args.nproc <= 1 and n <= 1:
        for i, t in enumerate(tasks):
            results[i] = run_one_job(t)
            order = i + 1
            _report_one(order, n, results[i])
    else:
        with ProcessPoolExecutor(max_workers=args.nproc) as ex:
            futs = {ex.submit(run_one_job, t): i for i, t in enumerate(tasks)}
            for fut in as_completed(futs):
                i = futs[fut]
                results[i] = fut.result()
                order += 1
                _report_one(order, n, results[i])

    ok = [r for r in results if r["status"].startswith("ok")]
    skip = [r for r in results if r["status"] == "skip-ffi"]
    bad = [r for r in results if r["status"] == "error"]
    summary = {
        "n_jobs": n,
        "n_ok": sum(1 for r in results if r["status"] == "ok"),
        "n_ok_vetted_out": sum(1 for r in results if r["status"] == "ok-vetted-out"),
        "n_skip_ffi": len(skip),
        "n_error": len(bad),
        "wall_s": round(sum(r["wall_s"] for r in results), 1),
        "jobs": results,
    }
    spath = os.path.join(args.workdir, "summary.json")
    with open(spath, "w") as f:
        json.dump(summary, f, indent=1)
    print("\n%d/%d job(s) paged, %d vetted-out, %d skip-ffi, %d error. "
          "Summary: %s"
          % (summary["n_ok"], n, summary["n_ok_vetted_out"], len(skip),
             len(bad), spath), flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
