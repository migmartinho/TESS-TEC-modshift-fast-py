#!/usr/bin/env python3
"""
tec_wrapper.py -- run the standalone TEC modshift page across a list of TCEs.

Reads a CSV of TCEs and, for each distinct (target, sector-run, planet) job,
builds the multi-sector federated photometry for that target, downloads the
SPOC DV-TCE FITS + DV-XML products (from MAST, or from a local cache) and runs
the page engine (``modshift_tess.py`` -> ``modshift_page.py``) to produce the
two TEC pages (``_med`` / ``_alt``) plus their machine-readable
``.stats.json``.

Jobs are split across separate OS processes
(``concurrent.futures.ProcessPoolExecutor``), one per
(target, sector-run, planet), so many TCEs run in parallel without the GIL.

CSV format
----------
A header row is required.  Columns:

======================  =====================================================
column     (required?)   meaning
======================  =====================================================
uid          required    TCE unique id ``<tic_id>-<planet_number>_S<sector_run>[-…]``,
                         e.g. ``12345678-1-S2-6``.  The tic / planet / sector are
                         parsed from it (any trailing tokens are ignored).
target_id    required    TIC id of the target (numeric).  Must agree with the
                         tic parsed from ``uid``.
sector_run   required    the sector that triggered/labels this run, e.g. ``75``
                         (or ``S75``).  Used for the output folder name and the
                         page filename.
planet       optional    planet number; overrides the ``uid``-parsed value.
sectors      optional    comma-separated federated sectors, e.g. ``S55,S75,S82``.
                         If omitted (and ``--sectors`` is not given) the wrapper
                         auto-discovers every sector with a SPOC product for the
                         target and federates them -- the TEC default, since a
                         run uses the target's full multi-sector baseline.
======================  =====================================================

Examples
--------
.. code-block:: bash

    # two TCEs, two parallel workers (auto sector discovery from MAST):
    python tec_wrapper.py --csv tce_list.csv --workdir /tmp/tec_out --nproc 2

    # explicit federation, offline (cache must already hold the products):
    python tec_wrapper.py --csv tce_list.csv --sectors S55,S75,S82 \
        --cache-dir /tmp/tec_cache --local-only

    # parse + group + print the plan, run nothing:
    python tec_wrapper.py --csv tce_list.csv --dry-run
"""
from __future__ import annotations

import argparse
import dataclasses
import csv
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# The page engine driver lives next to this file.
CODE_DIR = str(Path(__file__).resolve().parent)
DRIVER = str(Path(CODE_DIR) / "modshift_tess.py")
PYTHON = sys.executable


# ----------------------------------------------------------------------------
#  Data model
# ----------------------------------------------------------------------------
@dataclasses.dataclass
class TceRow:
    """One row of the TCE list: a single TCE (target + sector-run + planet)."""

    uid: str
    tic16: str            # 16-digit zero-padded TIC (MAST house style)
    planet: int           # planet number (1-based)
    sector_run: int       # the run's sector (e.g. 75)
    sectors: Optional[Tuple[int, ...]]  # explicit federation, or None = auto
    source_line: int      # 1-based CSV line (for diagnostics)

    @property
    def key(self) -> Tuple[str, int]:
        """Grouping key: (target, sector-run)."""
        return (self.tic16, self.sector_run)


# ----------------------------------------------------------------------------
#  CSV parsing
# ----------------------------------------------------------------------------
_UID_RE = re.compile(r"^\s*(?P<tic>\d+)\s*-\s*(?P<pn>\d+)\s*[-_]\s*S\s*(?P<sec>\d+)")


def _pad_tic(tic: str) -> str:
    """Zero-pad a TIC to MAST's 16-digit house style (1234 -> 0000000000001234).

    Parameters
    ----------
    tic : str
        TIC id, any width.

    Returns
    -------
    str
        The 16-digit zero-padded TIC.
    """
    return str(int(tic)).zfill(16)


def _parse_sector(tok: str) -> int:
    """Parse a sector token that may carry an ``S`` prefix (``75`` or ``S75``).

    Parameters
    ----------
    tok : str
        The token from the CSV / CLI.

    Returns
    -------
    int
        The sector number.
    """
    return int(re.sub(r"^\s*[sS]\s*", "", tok).strip())


def parse_uid(uid: str) -> Optional[Tuple[int, int, int]]:
    """Parse ``<tic>-<planet>_S<sector>[-…]`` into ``(tic, planet, sector)``.

    Parameters
    ----------
    uid : str
        The TCE unique id from the CSV (e.g. ``12345678-1-S2-6``).

    Returns
    -------
    (int, int, int) or None
        ``(tic, planet, sector)`` on success, or ``None`` if the string does
        not match ``<tic_id>-<planet_number>_S<sector_run>``.
    """
    m = _UID_RE.match(uid)
    if not m:
        return None
    return int(m.group("tic")), int(m.group("pn")), int(m.group("sec"))


def parse_csv(path: str, default_sectors: Optional[Tuple[int, ...]] = None
              ) -> List[TceRow]:
    """Read and validate the TCE list CSV into ``TceRow`` records.

    Parameters
    ----------
    path : str
        Path to the CSV (header row required; see the module docstring for the
        columns).
    default_sectors : tuple of int or None
        Applied to a row when its ``sectors`` column is empty and no
        ``--sectors`` CLI value was supplied.  ``None`` means "auto-discover
        per target at run time".

    Returns
    -------
    list of TceRow
        One record per valid data row.

    Raises
    ------
    ValueError
        If required columns are missing, a row is malformed, or the file has
        a header but no data.
    """
    rows: List[TceRow] = []
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in ("uid", "target_id", "sector_run")
                   if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError("CSV is missing required column(s): %s" % ", ".join(missing))
        for i, raw in enumerate(reader, start=2):
            uid = (raw.get("uid") or "").strip()
            target = (raw.get("target_id") or "").strip()
            sector_run = (raw.get("sector_run") or "").strip()
            if not (uid and target and sector_run):
                raise ValueError("line %d: uid/target_id/sector_run all required" % i)

            parsed = parse_uid(uid)
            if parsed is None:
                raise ValueError(
                    "line %d: unparseable uid %r (want <tic>-<planet>_S<sector>)" % (i, uid))
            uid_tic, uid_pn, uid_sec = parsed

            tic = str(int(target))                    # the target_id column wins
            if uid_tic != int(tic):
                raise ValueError("line %d: uid tic %d != target_id %s" % (i, uid_tic, tic))

            planet = int((raw.get("planet") or "").strip() or uid_pn)
            srun = _parse_sector(sector_run)
            if srun != uid_sec:
                raise ValueError("line %d: uid sector %d != sector_run %d" % (i, uid_sec, srun))

            sec_field = (raw.get("sectors") or "").strip()
            if sec_field:
                sectors = tuple(_parse_sector(x) for x in re.split(r"[,\s]+", sec_field) if x)
            elif default_sectors is not None:
                sectors = tuple(default_sectors)
            else:
                sectors = None                        # auto-discover at run time

            rows.append(TceRow(
                uid=uid, tic16=_pad_tic(tic), planet=planet, sector_run=srun,
                sectors=sectors, source_line=i,
            ))
    if not rows:
        raise ValueError("CSV has a header but no data rows")
    return rows


# ----------------------------------------------------------------------------
#  Sector discovery + product resolution / download
# ----------------------------------------------------------------------------
def discover_sectors(tic: str, cache_dir: Optional[str] = None) -> List[int]:
    """Return the TESS sectors that have a SPOC FITS product for ``tic``.

    The local cache is scanned first (no network); otherwise a MAST product
    list is queried.

    Parameters
    ----------
    tic : str
        TIC id (padded or not).
    cache_dir : str or None
        If given and non-empty, used for the local scan.

    Returns
    -------
    list of int
        Discovered sector numbers, ascending.

    Raises
    ------
    RuntimeError
        If no sector can be found anywhere.
    """
    found = set()
    if cache_dir and os.path.isdir(cache_dir):
        for name in os.listdir(cache_dir):
            m = re.search(r"-(s)(\d{4})_.*(?:dvt|vt)\.fits$", name, re.I)
            if m:
                found.add(int(m.group(2)))
    if found:
        return sorted(found)

    from astroquery.mast import Observations
    obs = Observations.query_criteria(target_name=_pad_tic(tic))
    for p in Observations.get_product_list(obs):
        m = re.search(r"-(s)(\d{4})_.*(?:dvt|vt)\.fits$", str(p.get("productFilename", "")), re.I)
        if m:
            found.add(int(m.group(2)))
    if not found:
        raise RuntimeError("could not discover any sector for TIC %s" % tic)
    return sorted(found)


def _product_uri(obs, tag: str, wanted: str) -> Optional[Tuple[str, str]]:
    """Find ``(dataURI, filename)`` for a sector tag + file type in a MAST table.

    Parameters
    ----------
    obs
        An ``astroquery.mast.Observations`` results table.
    tag : str
        Sector tag substring to match in the product filename, e.g. ``s0075``.
    wanted : str
        File extension to match (case-insensitive), e.g. ``dvt.fits``.

    Returns
    -------
    (uri, basename) or None
    """
    from astroquery.mast import Observations
    for p in Observations.get_product_list(obs):
        fn = str(p.get("productFilename", ""))
        if tag in fn and fn.lower().endswith(wanted):
            uri = p.get("dataURI")
            if uri:
                return (uri, os.path.basename(uri))
    return None


def _list_cache_fits(cache_dir: str) -> List[str]:
    """Return all ``...dvt/vt.fits`` files in a cache directory (sorted).

    Parameters
    ----------
    cache_dir : str
        The cache directory to scan.

    Returns
    -------
    list of str
        Absolute file paths (empty if the directory is absent).
    """
    if not os.path.isdir(cache_dir):
        return []
    return sorted(os.path.join(cache_dir, n) for n in os.listdir(cache_dir)
                  if re.search(r"(?:dvt|vt)\.fits$", n))


def fetch_products(tic: str, sectors: Sequence[int], cache_dir: str,
                   local_only: bool = False, retries: int = 2
                   ) -> Tuple[List[str], str]:
    """Ensure the per-sector DV-TCE FITS files + one DV-XML for the target.

    Parameters
    ----------
    tic : str
        TIC id (padded or not).
    sectors : sequence of int
        The sectors to federate (each should yield one ``...dvt.fits``).
    cache_dir : str
        Directory where product files are stored / looked up (created if absent).
    local_only : bool
        If True, never touch the network: use the FITS/CSV already in
        ``cache_dir`` (matched by sector tag when possible, else all
        ``*dvt.fits``/``*vt.fits`` present there).
    retries : int
        Retry attempts per product on download failure.

    Returns
    -------
    (list of fits paths, xml path)
        FITS files in the requested sector order; a single DV-XML seed file.

    Raises
    ------
    RuntimeError
        If a required product cannot be found locally or downloaded.
    """
    os.makedirs(cache_dir, exist_ok=True)

    if local_only:
        allf = _list_cache_fits(cache_dir)
        if not allf:
            raise RuntimeError("--local-only: no FITS products in %s" % cache_dir)
        fits: List[str] = []
        for s in sectors:
            hits = [f for f in allf
                    if ("-s%04d" % s) in Path(f).name.lower()
                    or ("_%04d" % s) in Path(f).name.lower()]
            if hits:
                fits.append(sorted(hits)[0])
        if not fits:
            fits = list(allf)          # fall back to the whole cache (federation)
        xmls = [os.path.join(cache_dir, n) for n in sorted(os.listdir(cache_dir))
                if n.lower().endswith((".dvr.xml", ".dvr.xml.gz", ".xml"))]
        if not xmls:
            raise RuntimeError("--local-only: no DV-XML in %s" % cache_dir)
        return fits, xmls[0]

    from astroquery.mast import Observations
    obs = Observations.query_criteria(target_name=_pad_tic(tic))

    def _dl(uri: str, dest: str, tries: int) -> None:
        """Download with retries + linear backoff; raise if all attempts fail."""
        last = None
        for k in range(tries + 1):
            try:
                Observations.download_file(uri, local_path=dest, cache=True, verbose=False)
                if os.path.exists(dest):
                    return
            except Exception as e:      # noqa: BLE001 - retry on MAST hiccups
                last = e
                time.sleep(1.5 * (k + 1))
        raise RuntimeError("download failed for %s: %s" % (uri, last))

    fits: List[str] = []
    xml: Optional[str] = None
    for s in sectors:
        tag = "s%04d" % s
        got = None
        for wanted in ("dvt.fits", "vt.fits"):
            got = _product_uri(obs, tag, wanted)
            if got:
                break
        if got is None:
            raise RuntimeError("no FITS product for TIC %s sector %d on MAST" % (tic, s))
        uri, base = got
        dest = os.path.join(cache_dir, base)
        if not os.path.exists(dest):
            _dl(uri, dest, retries)
        fits.append(dest)
        if xml is None:
            gx = _product_uri(obs, tag, "dvr.xml")
            if gx:
                uri, base = gx
                dest = os.path.join(cache_dir, base)
                if not os.path.exists(dest):
                    _dl(uri, dest, retries)
                xml = dest
    if xml is None:
        raise RuntimeError("no DV-XML product found for TIC %s" % tic)
    return fits, xml


def _sectors_in_cache(cache_dir: str) -> List[int]:
    """Return the sector numbers present in a per-target product cache dir.

    Parameters
    ----------
    cache_dir : str
        A ``tess_phot_<tic16>`` directory (created by the download path or
        pre-seeded for ``--local-only`` runs).

    Returns
    -------
    list of int
        Sector numbers found in the ``...-sNNNN_...`` FITS filenames, ascending.
    """
    found = set()
    for name in _list_cache_fits(cache_dir):
        m = re.search(r"-s(\d{4})_", Path(name).name, re.I)
        if m:
            found.add(int(m.group(1)))
    return sorted(found)


# ----------------------------------------------------------------------------
#  Driver invocation (one page pair for one target/sector-run/planet)
# ----------------------------------------------------------------------------
def build_driver_cmd(tic: str, planet: int, sector_run: int,
                     fits: Sequence[str], xml: str, label: str,
                     out_stem: str) -> List[str]:
    """Assemble the ``modshift_tess.py`` command for one page pair.

    Parameters
    ----------
    tic : str
        16-digit zero-padded TIC.
    planet : int
        Planet number within the DV XML.
    sector_run : int
        The run's sector (used in the ``-o`` stem so the page filename follows
        ``modshift_<tic>_<pn>_<S<sector_run>>_<detrend>.pdf``).
    fits : sequence of str
        The federated DV-TCE FITS files (one per sector).
    xml : str
        The DV-XML ephemeris seed file.
    label : str
        Page header label.
    out_stem : str
        Output path of the ``_alt`` page **including** its ``.pdf`` extension;
        the driver auto-writes the ``_med`` sibling with the same name rules.

    Returns
    -------
    list of str
        The full argument vector to run with ``sys.executable``.
    """
    return [
        PYTHON, DRIVER,
        "--dvt", *list(fits),
        "--dvxml", xml,
        "--tic", str(int(tic)),
        "--planet", str(planet),
        "--label", label,
        "-o", out_stem,
    ]


def run_one_page(task: Dict) -> Dict:
    """Worker: resolve products + run the page pair for one job.

    Runs in a pool worker process; arguments/results must stay
    JSON-serialisable.

    Parameters
    ----------
    task : dict
        Keys: ``tic`` (str), ``planet`` (int), ``sector_run`` (int),
        ``sectors`` (list[int] or None = auto), ``cache_dir`` (str),
        ``workdir`` (str), ``label`` (str), ``local_only`` (bool),
        ``retries`` (int), ``timeout_s`` (float).

    Returns
    -------
    dict
        ``{"tic","planet","sector_run","status","out_dir","pages","wall_s",
        "exit_code","error"}`` with ``status`` ``"ok"`` or ``"error"``.
    """
    tic = task["tic"]
    planet = int(task["planet"])
    srun = int(task["sector_run"])
    cache_dir = task["cache_dir"]
    workdir = task["workdir"]
    label = task["label"] or "TIC %s TCE p%d" % (tic, planet)

    out_dir = os.path.join(workdir, "%s_S%02d" % (_pad_tic(tic), srun))
    os.makedirs(out_dir, exist_ok=True)
    log_file = os.path.join(out_dir, "run_S%02d_p%d.log" % (srun, planet))

    result: Dict = {
        "tic": str(int(tic)), "planet": planet, "sector_run": srun,
        "status": "error", "out_dir": out_dir, "pages": [],
        "wall_s": 0.0, "exit_code": None, "error": None, "log": log_file,
    }

    try:
        prod_dir = os.path.join(cache_dir, "tess_phot_%s" % _pad_tic(tic))
        if task["sectors"]:
            sectors = list(task["sectors"])
        elif task["local_only"]:
            sectors = _sectors_in_cache(prod_dir)
            if not sectors:
                raise RuntimeError("--local-only: no SPOC products in %s" % prod_dir)
        else:
            sectors = discover_sectors(tic, prod_dir)
        fits, xml = fetch_products(
            tic, sectors, prod_dir,
            local_only=task["local_only"], retries=task["retries"])
        stem = os.path.join(out_dir, "modshift_%s_%02d_S%02d_alt.pdf" % (_pad_tic(tic), planet, srun))
        cmd = build_driver_cmd(_pad_tic(tic), planet, srun, fits, xml, label, stem)
    except Exception as e:      # noqa: BLE001 - setup/download failure
        result["error"] = "setup/download failed: %s" % e
        return result

    env = dict(os.environ, MPLBACKEND="Agg")
    t0 = time.time()
    try:
        with open(log_file, "w") as log:
            p = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT,
                               env=env, cwd=CODE_DIR,
                               timeout=task["timeout_s"], text=True)
    except subprocess.TimeoutExpired:
        result["wall_s"] = round(time.time() - t0, 3)
        result["error"] = "timed out after %ss" % task["timeout_s"]
        return result

    result["exit_code"] = p.returncode
    result["wall_s"] = round(time.time() - t0, 3)
    for det in ("alt", "med"):
        cand = os.path.join(out_dir, "modshift_%s_%02d_S%02d_%s.pdf" % (_pad_tic(tic), planet, srun, det))
        if os.path.exists(cand):
            result["pages"].append(cand)
    result["stats"] = {
        det: os.path.join(out_dir, "modshift_%s_%02d_S%02d_%s.stats.json" % (_pad_tic(tic), planet, srun, det))
        for det in ("alt", "med")
        if os.path.exists(os.path.join(out_dir, "modshift_%s_%02d_S%02d_%s.stats.json"
                                      % (_pad_tic(tic), planet, srun, det)))
    }
    result["status"] = "ok" if (p.returncode == 0 and result["pages"]) else "error"
    if result["status"] == "error":
        result["error"] = (result["error"]
                           or "driver exit=%s; see %s" % (p.returncode, log_file))
    return result


# ----------------------------------------------------------------------------
#  Orchestration
# ----------------------------------------------------------------------------
def group_tasks(rows: List[TceRow], workdir: str, cache_dir: str, label: str,
                local_only: bool, retries: int, timeout_s: float,
                sectors_override: Optional[Tuple[int, ...]]
                ) -> List[Dict]:
    """Collapse the CSV rows into one task per (target, sector-run, planet).

    Parameters
    ----------
    rows : list of TceRow
        Parsed CSV rows.
    workdir : str
        Root output directory (a folder per target/sector-run is created).
    cache_dir : str
        MAST product cache root.
    label : str
        Optional page label template (``%T``=tic, ``%P``=planet, ``%S``=sector).
    local_only : bool
        Never download (passed to the worker).
    retries : int
        Download retries per product (passed to the worker).
    timeout_s : float
        Per-job wall timeout (passed to the worker).
    sectors_override : tuple of int or None
        CLI ``--sectors`` value, applied to tasks without a CSV ``sectors``.

    Returns
    -------
    list of dict
        One JSON-serialisable task dict per unique (tic, sector_run, planet).
    """
    tasks: List[Dict] = []
    seen = set()
    for r in rows:
        k = (r.tic16, r.sector_run, r.planet)
        if k in seen:
            continue                      # de-duplicate identical (tic, srun, pn)
        seen.add(k)
        sectors = r.sectors if r.sectors is not None else sectors_override
        lab = label
        if lab:
            lab = (lab.replace("%T", str(int(r.tic16)))
                    .replace("%P", str(r.planet))
                    .replace("%S", str(r.sector_run)))
        tasks.append({
            "tic": str(int(r.tic16)), "planet": r.planet,
            "sector_run": r.sector_run, "sectors": (list(sectors) if sectors else None),
            "cache_dir": cache_dir, "workdir": workdir, "label": lab or "",
            "local_only": bool(local_only), "retries": int(retries),
            "timeout_s": float(timeout_s),
        })
    return tasks


def _summarise(results: Sequence[Dict], path: str) -> None:
    """Write a ``summary.json`` with the full batch results.

    Parameters
    ----------
    results : sequence of dict
        ``run_one_page`` outputs (in any order; sorted for stable output).
    path : str
        Destination path of the summary file.
    """
    ordered = sorted(results, key=lambda r: (r["tic"], r["sector_run"], r["planet"]))
    n_ok = sum(1 for r in ordered if r["status"] == "ok")
    with open(path, "w") as fh:
        json.dump({"n_tasks": len(ordered), "n_ok": n_ok,
                   "n_error": len(ordered) - n_ok, "results": ordered}, fh, indent=2)


def _report_one(i: int, n: int, r: Dict) -> None:
    """Print a one-line progress report for a finished job.

    Parameters
    ----------
    i, n : int
        Current job index and total.
    r : dict
        A ``run_one_page`` result dict.
    """
    tag = "ok  " if r["status"] == "ok" else "FAIL"
    pages = ", ".join(os.path.basename(x) for x in r["pages"]) or "-"
    err = (r.get("error") or "")[:80]
    print("[%d/%d] %s TIC%-16s p%-2s S%02d  %7.1fs  %s %s"
          % (i, n, tag, r["tic"], r["planet"], r["sector_run"],
             r.get("wall_s", 0.0), pages, err))


# ----------------------------------------------------------------------------
#  CLI
# ----------------------------------------------------------------------------
def main(argv: Optional[Sequence[str]] = None) -> int:
    """Command-line entry point (see the module docstring for the CSV format).

    Parameters
    ----------
    argv : sequence of str or None
        Arguments (defaults to ``sys.argv[1:]``).

    Returns
    -------
    int
        0 if every job succeeded (or ``--dry-run``), 1 if any job failed,
        2 on argument/CSV errors.
    """
    ap = argparse.ArgumentParser(
        description="Run the standalone TEC modshift page across a list of TCEs "
                    "(CSV), in parallel, one job per (target, sector-run, planet).")
    ap.add_argument("--csv", required=True,
                    help="TCE list CSV (uid,target_id,sector_run[,planet,sectors])")
    ap.add_argument("--workdir", default="tec_out",
                    help="root output folder (one folder per target/sector-run)")
    ap.add_argument("--cache-dir", default="_mastrace_cache",
                    help="MAST product cache directory")
    ap.add_argument("--nproc", type=int, default=max(1, min(4, os.cpu_count() or 1)),
                    help="parallel workers")
    ap.add_argument("--sectors", default=None,
                    help="comma list of federated sectors (e.g. S55,S75,S82); "
                         "default: auto-discover per target")
    ap.add_argument("--label", default=None,
                    help="page label; supports %%T (tic), %%P (planet), %%S (sector_run)")
    ap.add_argument("--local-only", action="store_true",
                    help="never download; use the cache / local files only")
    ap.add_argument("--retries", type=int, default=2, help="per-product download retries")
    ap.add_argument("--timeout-s", type=float, default=1800.0, help="per-job wall timeout (s)")
    ap.add_argument("--dry-run", action="store_true",
                    help="parse + group + print the plan; run nothing")
    args = ap.parse_args(argv)

    try:
        rows = parse_csv(args.csv)
    except ValueError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2

    sectors_override: Optional[Tuple[int, ...]] = None
    if args.sectors:
        sectors_override = tuple(_parse_sector(x) for x in
                                 re.split(r"[,\s]+", args.sectors) if x)

    tasks = group_tasks(rows, args.workdir, args.cache_dir, args.label or "",
                        args.local_only, args.retries, args.timeout_s, sectors_override)

    if args.dry_run:
        print("PLAN: %d job(s) from %d row(s); nproc=%d" % (len(tasks), len(rows), args.nproc))
        for t in sorted(tasks, key=lambda x: (x["tic"], x["sector_run"], x["planet"])):
            print("  TIC%-16s  pn=%-2s  S%02d  sectors=%s"
                  % (t["tic"], t["planet"], t["sector_run"], t["sectors"] or "auto"))
            print("      -> %s" % os.path.join(args.workdir,
                                              "%s_S%02d" % (_pad_tic(t["tic"]), t["sector_run"])))
        return 0

    os.makedirs(args.workdir, exist_ok=True)
    results: List[Dict] = []
    print("Running %d job(s) with %d worker(s) ..." % (len(tasks), args.nproc))
    if args.nproc <= 1:
        for k, t in enumerate(tasks, 1):
            r = run_one_page(t)
            results.append(r)
            _report_one(k, len(tasks), r)
    else:
        with ProcessPoolExecutor(max_workers=args.nproc) as ex:
            futs = [ex.submit(run_one_page, t) for t in tasks]
            for i, fut in enumerate(as_completed(futs), 1):
                r = fut.result()
                results.append(r)
                _report_one(i, len(tasks), r)

    _summarise(results, os.path.join(args.workdir, "summary.json"))
    n_ok = sum(1 for r in results if r["status"] == "ok")
    print("\n%d/%d job(s) ok. Summary: %s"
          % (n_ok, len(results), os.path.join(args.workdir, "summary.json")))
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
