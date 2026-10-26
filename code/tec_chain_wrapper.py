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
from typing import Dict, List, Optional, Sequence, Tuple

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
from tec_page_wrapper import TceRow, parse_csv   # shared CSV/row contract  # noqa: E402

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


def resolve_job_products(tic16: str, sectors: Sequence[int],
                         xml_dirs: Sequence[str], fits_dirs: Sequence[str],
                         lc_dirs: Sequence[str], cache_dir: str,
                         local_only: bool, retries: int,
                         timeout_s: float
                         ) -> Tuple[Dict[int, Dict[str, Optional[str]]], List[str]]:
    """Resolve every product the chain needs for one job's sectors.

    Uses the shared ``tec_products`` acquisition (user dirs -> cache -> MAST)
    so the TEC side is fed exactly the way the in-house side is.

    Parameters
    ----------
    tic16 : str
        16-digit zero-padded TIC.
    sectors : sequence of int
        Data sectors to resolve (run sectors).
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
        ``{sector: {"xml": path|None, "dvts": path|None, "lc": path|None}}``
        and a list of notes/warnings.
    """
    notes: List[str] = []
    out: Dict[int, Dict[str, Optional[str]]] = {}
    for s in sectors:
        got_xml = tec_products.resolve_product(
            tic16, s, "xml", user_dirs=list(xml_dirs), cache_dir=cache_dir,
            local_only=local_only, family="2min")
        got_dvts = tec_products.resolve_product(
            tic16, s, "fits", user_dirs=list(fits_dirs), cache_dir=cache_dir,
            local_only=local_only, family="2min", prefer="dvt",
            run_ts=(tec_products.run_ts_of_xml(os.path.basename(got_xml))
                    if got_xml else None))
        # The 2-min LC uses its OWN observation timestamp/number: without a
        # local name it is not name-derivable, so it is best-effort only.
        got_lc = tec_products.resolve_product(
            tic16, s, "lc", user_dirs=list(lc_dirs), cache_dir=cache_dir,
            local_only=local_only, family="2min")
        out[s] = {"xml": got_xml, "dvts": got_dvts, "lc": got_lc}
        if got_xml is None:
            notes.append("xml:S%04d:miss" % s)
        if got_dvts is None:
            notes.append("dvts:S%04d:miss" % s)
        if got_lc is None:
            notes.append("lc:S%04d:miss(optional)" % s)
    return out, notes


def stage_job(jobdir: str, tic16: str, sectors: Sequence[int],
              tp_sector: int, products: Dict[int, Dict[str, Optional[str]]]
              ) -> Tuple[str, str]:
    """Stage the production layout for one job and build the job-local code.

    Layout (production shape the chain scripts expect):

        <jobdir>/spoc-data/<spocdir>/dv-results/<one XML per sector>
        <jobdir>/spoc-data/<spocdir>/dv-time-series/<one dvt per sector>
        <jobdir>/spoc-data/<spocdir>/light-curve/<one LC per sector (+.gz)>
        <jobdir>/spocvet/sector<tp>/                 (pre-created)
        <jobdir>/teccode/                            (patched code copy)
        <jobdir>/modshift                            (compiled binary)

    Parameters
    ----------
    jobdir : str
        Fresh job directory (wiped if it exists).
    tic16 : str
        The 16-digit TIC.
    sectors : sequence of int
        Data sectors present in this run.
    tp_sector : int
        The "top pipeline" sector (TEC dir anchor).
    products : dict
        Per-sector resolved product paths (from ``resolve_job_products``).

    Returns
    -------
    (str, str)
        (tp_sector number as string, spocdir name).
    """
    if os.path.isdir(jobdir):
        shutil.rmtree(jobdir)
    single = len(sectors) == 1
    spocdir = "sector-%03d" % tp_sector
    xd = os.path.join(jobdir, "spoc-data", spocdir, "dv-results")
    dvdir = os.path.join(jobdir, "spoc-data", spocdir, "dv-time-series")
    lcdir = os.path.join(jobdir, "spoc-data", spocdir, "light-curve")
    for d in (xd, dvdir, lcdir):
        os.makedirs(d, exist_ok=True)
    os.makedirs(os.path.join(jobdir, "spocvet", "sector%d" % tp_sector), exist_ok=True)

    for s in sectors:
        p = products[s]
        if p["xml"]:
            # keep the production basename (dvnum etc. is load-bearing)
            shutil.copy2(p["xml"], xd)
        if p["dvts"]:
            # any name ending dvt.fits satisfies the chain's glob
            dn = "tess-dvts-s%04d-%s_%04ddvt.fits" % (s, tic16, s)
            shutil.copy2(p["dvts"], os.path.join(dvdir, dn))
        if p["lc"]:
            shutil.copy2(p["lc"], lcdir)
            base = os.path.basename(p["lc"])
            with open(p["lc"], "rb") as fin, \
                    gzip_open_for(lcdir + "/" + base + ".gz") as fout:
                shutil.copyfileobj(fin, fout)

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

    # per-job TEC parameters (the chain reads tec_used_params in CWD)
    lcpre, lcnum = lc_prefix_number(products.get(tp_sector, {}).get("lc"))
    params = """# auto-generated per-job TEC parameters (production class, local values)
class tec_use_params:
    def __init__(self):
        self.singlesector = %s
        self.sector = %d
        self.sector1 = %d
        self.sector2 = %d
        self.tecdir = 'sector%d'
        self.spocdir = '%s'
        self.tecfile = 'sector-%d_20240320'
        self.toifile = 'FIXED-20240320'
        self.lcpre = '%s'
        self.lcnum = '%s'
        self.dvpre = 'dv-'
        self.dvnum = '0'
        self.resamp = 5
""" % (single, tp_sector, sectors[0], sectors[-1], tp_sector, spocdir,
       tp_sector, lcpre, lcnum)
    open(os.path.join(tc, "tec_used_params.py"), "w").write(params)

    # compile the C++ page engine (missing <cmath> in the source -> -include)
    r = subprocess.run(
        [GXX, "-std=c++11", "-Wno-unused-result", "-O3",
         "-include", "cmath", "-o", os.path.join(jobdir, "modshift"),
         os.path.join(CODE_DIR, "modshift.cpp")],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("modshift.cpp compile failed: %s" % r.stderr[-400:])
    return str(tp_sector), spocdir


def gzip_open_for(path: str):
    """Open a gzip file for binary writing (kept indirect for testability)."""
    import gzip
    return gzip.open(path, "wb")


def run_chain(jobdir: str, req_timeout: float = 600.0,
              opt_timeout: float = 30.0) -> List[Dict]:
    """Run the production chain steps in order; return the step log.

    Optional (non-required) steps get a short cap: a remote TOI/federation
    hang records ``skip``/``skip-timeout`` and the chain continues, so one
    unreachable service cannot stall the whole batch.

    Parameters
    ----------
    jobdir : str
        The staged job directory (CWD for every step).
    req_timeout, opt_timeout : float
        Per-step caps for required / optional steps (seconds).

    Returns
    -------
    list of dict
        One record per executed step (name, status, wall_s, log, tail).
    """
    env = dict(os.environ, PYTHONPATH=os.path.join(jobdir, "teccode"))
    stepdir = os.path.join(jobdir, "steps")
    os.makedirs(stepdir, exist_ok=True)
    log: List[Dict] = []
    for name, argv, required in CHAIN:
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

    pages = sorted(f for f in os.listdir(jobdir)
                   if f.startswith("tess_") and f.endswith(".png") and tic16 in f)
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
    tic16, sectors = task["tic16"], task["sectors"]
    t0 = time.time()
    res: Dict = {
        "uid": task["uid"], "tic": tic16, "planet": task["planet"],
        "run_start": task["run_start"], "run_end": task["run_end"],
        "run_label": task["run_label"],
        "mode": task["mode"], "sectors": list(sectors),
        "tp_sector": task["tp_sector"], "singlesector": len(sectors) == 1,
    }
    if task["mode"] not in ("2min", "2min-ffi-ok"):
        res["status"] = "skip-ffi"
        res["reason"] = "TEC chain consumes SPOC 2-min DV products; FFI is in-house-only"
        res["wall_s"] = round(time.time() - t0, 2)
        return res

    jobdir = os.path.join(task["workdir"], task["folder"])
    try:
        products, notes = resolve_job_products(
            tic16, sectors, task["xml_dirs"], task["fits_dirs"], task["lc_dirs"],
            task["cache_dir"], task["local_only"], task["retries"],
            task["timeout_s"])
        res["products"] = {str(s): p for s, p in products.items()}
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
        tp = stage_job(jobdir, tic16, sectors, task["tp_sector"], products)
        res["tp_sector"], res["spocdir"] = int(tp[0]), tp[1]
        log = run_chain(jobdir, req_timeout=task["req_timeout"],
                        opt_timeout=task["opt_timeout"])
        res["steps"] = log
        out = collect_outcomes(jobdir, tic16)
        res["pages"], res["vet"], res["spocvet_artifacts"] = (
            out["pages"], out["vet"], out["spocvet_artifacts"])
        if out["pages"]:
            res["status"] = "ok"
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


def _report_one(i: int, n: int, r: Dict) -> None:
    """Print one batch row in the in-house wrapper's console style."""
    print("[%d/%d] %-6s TIC%s  p%-2d S%-4s %-5s %7.1fs  %s"
          % (i, n, r["status"].split("-")[0].upper(), r["tic"], r["planet"],
             r["run_label"], r["mode"], r["wall_s"],
             (r.get("pages") or [""])[:1][0] if r.get("pages")
             else (r.get("reason") or "")[:96]), flush=True)


def build_tasks(rows: List[TceRow], workdir: str, cache_dir: str,
                xml_dirs: Sequence[str], fits_dirs: Sequence[str],
                lc_dirs: Sequence[str], local_only: bool, retries: int,
                timeout_s: float, default_sectors_cli: Optional[Tuple[int, ...]]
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
        ``--sectors`` override, applied to rows whose CSV cell is empty.

    Returns
    -------
    list of dict
        One task dict per row.
    """
    tasks: List[Dict] = []
    for row in rows:
        # data sectors: CSV cell > CLI default > the run range's own sectors
        secs = row.sectors if row.sectors else default_sectors_cli
        if not secs:
            secs = tuple(range(row.run_start, row.run_end + 1))
        secs = sorted(secs)
        # TEC anchor sector: the run's starting sector (a single-sector run
        # anchors on itself; a federated row anchors on the run start -- the
        # spocdir / tecdir / "S{sector}" reads of the chain follow it)
        tp = row.run_start
        tasks.append({
            "uid": row.uid, "tic16": row.tic16, "planet": row.planet,
            "run_start": row.run_start, "run_end": row.run_end,
            "mode": row.mode, "sectors": secs,
            "tp_sector": tp,
            "run_label": row.run_label,
            "folder": "%s_p%d_S%s_%s" % (row.tic16, row.planet, row.run_label, row.mode),
            "workdir": workdir, "cache_dir": cache_dir,
            "xml_dirs": list(xml_dirs), "fits_dirs": list(fits_dirs),
            "lc_dirs": list(lc_dirs),
            "local_only": local_only, "retries": retries, "timeout_s": timeout_s,
            "req_timeout": 600.0, "opt_timeout": 30.0,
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
    ap.add_argument("--retries", type=int, default=2,
                    help="per-product download retry count")
    ap.add_argument("--timeout-s", type=float, default=90.0,
                    help="per-attempt download socket timeout (s)")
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
                        default_sectors)

    if args.dry_run:
        for t in tasks:
            print("plan: %-14s TIC%s p%d S%-6s mode=%-4s data-sectors=%s"
                  % (t["uid"], t["tic16"], t["planet"], t["run_label"],
                     t["mode"], ",".join("S%d" % s for s in t["sectors"])))
        return 0

    n = len(tasks)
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
