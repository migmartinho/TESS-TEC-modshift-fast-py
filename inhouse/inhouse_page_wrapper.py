#!/usr/bin/env python3
"""
inhouse_page_wrapper.py -- run the in-house modshift page across a list of TCEs.

A FAST, PAGE-ONLY VARIANT of the TEC pipeline: it generates exactly the two
TEC modshift pages (``_med`` / ``_alt``) that the production chain would
produce, but WITHOUT the upstream stages (gather / resample / SES / flux
triage / federation) -- just the ephemeris + flux -> page fit.  Use
``tec_chain_wrapper.py`` when you want the actual reference TEC chain
(including its flux-triage vetting) run end to end for comparison.

Same CLI/CSV contract as ``tec_chain_wrapper.py`` so the two can be pointed
at the same TCE list and products and their pages compared head to head.

It reads a CSV of TCEs (one row per TCE) and, for each distinct
(target, sector-run, mode) job, selects the DV-XML ephemeris seed of *that run*
(in the row's SPOC product family),
decides the set of sectors to federate (the target's `sectorsObserved` from
that DV XML by default, or an explicit user-provided sector list), resolves
the per-sector SPOC DV-TCE FITS products (user dirs / cache / MAST, via the
shared ``tec_products`` module), and runs the page engine (``modshift_tess.py``
-> ``modshift_page.py``) to produce the two pages (``_med`` = median detrend,
iteration 1; ``_alt`` = altDetrend, iteration 2) plus their
machine-readable ``.stats.json``, and (after the whole batch) a
``modshift_stats.csv`` in the workdir: one row per TCE (both the ``alt``
and the ``med`` pages on the same row: ``alt_<stat>…`` then ``med_<stat>…``
blocks in page order), with the identity columns, the DVT FITS / DV XML
input file names, the 15 top-of-page statistics per page, and the
fail-threshold assessments (see ``inhouse/modshift_stats_csv.py`` for the
CSV spec and a standalone re-emitter for existing batches).

Jobs are split across separate OS processes
(``concurrent.futures.ProcessPoolExecutor``), one per
(target, sector-run, planet, mode), so many TCEs run in parallel without the GIL.

CSV format
----------
A header row is required.  Columns:

======================  =====================================================
column     (required?)   meaning
======================  =====================================================
uid          required    TCE unique id ``<tic_id>-<planet_number>_S<start>-<end>``
                         (the single-sector form ``…_S75`` is accepted and
                         means start=end=75), e.g. ``12345678-1-S2-6``.
                         The tic / planet / run-range are parsed from it
                         (trailing tokens are ignored).
target_id    required    TIC id of the target (numeric).  Must agree with
                         the tic parsed from ``uid``.
sector_run   required    the sector run as ``<start>-<end>`` (or a single
                         sector ``75``).  This identifies *which run* the TCE
                         belongs to: it selects the DV-XML seed (the run's
                         XML, most recent sector first that carries the TCE)
                         and the range in which the default data sectors are
                         taken.  Must agree with the ``uid`` parse.
mode         required    SPOC search mode ``2min`` or ``ffi`` — selects the
                         product family (2-min ``tess<targetid>…`` vs FFI
                         ``hlsp_tess-spoc_…``) for both the DV XML seed and
                         the per-sector FITS, downloaded from MAST or
                         matched in the user directories.  A ``--mode`` CLI
                         value is used when the column is absent.
planet       optional    planet number; overrides the ``uid``-parsed value.
sectors      optional    explicit FEDERATED sector list, e.g. ``S55,S75,S82``.
                         If given (here or via ``--sectors``) it OVERWRITES
                         the DV XML's ``sectorsObserved`` information.
                        Otherwise the default = that run's DV XML
                         ``sectorsObserved`` (restricted to the run range);
                         if the XML carries no usable list, the wrapper
                         auto-discovers the target's sectors (local dirs /
                         cache / MAST) within the run range.
======================  =====================================================

Product resolution order (per file)
-----------------------------------
1. user directories: ``--xml-dir`` (DV XMLs) and ``--fits-dir`` (DV-TCE
   FITS; ``…dvt.fits`` preferred over ``…vt.fits`` when both exist) — files
   are matched by TIC id + sector token in the filename;
2. the MAST product cache (``--cache-dir`` / ``_mastrace_cache``);
3. a live MAST download with retries (shared ``tec_products`` path: exact-name
    portal endpoint when the name is known/derivable, then astroquery).

Mode (``2min``/``ffi``) selects the SPOC product FAMILY on the filename
prefix — FFI products are ``hlsp_tess…`` and 2-min products
``tess<targetid>…``.  Same-family files are always preferred over
unrecognized ones (a fallback use is flagged in ``summary.json``).

SPOC reprocessing runs: a (target, sector) may carry several DV XML files
(one per SPOC run) — the newest run wins, i.e. the highest root
``pipelineTaskId`` (then mtime, then name; all deterministic).  For FITS
files the marker is the ``DVVERSN`` build (version + date), then mtime.  If
there is also a FITS for the same sector from an older run, keep ONE
product per (target, sector, mode) per directory to be unambiguous.

With ``--local-only`` only step 1 (and the cache) is used.

 Flux input: the job uses ONLY the run's DV-TCE FITS -- the single
 federated ``...dvt.fits`` paired with the seed DV XML (same dvnum; the
 ratified DVT input contract).  If that run pair cannot be resolved
 (user dirs / cache / MAST), the job is a clean, isolated setup ERROR:
 there is NO light-curve batch fallback (the driver's ``--lc`` route is
 a manual parity tool only).

Examples
--------
.. code-block:: bash

    # two TCEs, 2 parallel workers; defaults: DV-XML sectorsObserved:
    python inhouse_page_wrapper.py --csv tce_list.csv --workdir /tmp/tec_out --nproc 2

    # explicit user directories (ExoMiner/TEC layout) and no network:
    python inhouse_page_wrapper.py --csv tce_list.csv --nproc 4 \\
        --xml-dir /data/dvxml --fits-dir /data/tess_phot --local-only

    # override the sectors used as data for every job:
    python inhouse_page_wrapper.py --csv tce_list.csv --sectors S55,S75,S82

    # parse + group + print the plan, run nothing:
    python inhouse_page_wrapper.py --csv tce_list.csv --dry-run
"""
from __future__ import annotations

import argparse
import dataclasses
import csv
import json
import os
import re
import socket
import statistics
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# The page engine driver lives next to this file.
CODE_DIR = str(Path(__file__).resolve().parent)
DRIVER = str(Path(CODE_DIR) / "modshift_tess.py")
PYTHON = sys.executable

# Default MAST product cache root, anchored to the repository root (the parent
# of this inhouse/ directory) so it is a STABLE, absolute path regardless of the
# launch working directory.  It is a shared, reusable disk artifact (like the
# already git-ignored data/ and runs/), not part of the source tree.  SMEs may
# point --cache-dir at their own shared location; see .gitignore and the
# running_inhouse_pipeline.md doc.
REPO_ROOT = str(Path(CODE_DIR).resolve().parent)
DEFAULT_CACHE_DIR = str(Path(REPO_ROOT) / "_mastrace_cache")

# Per-target output subfolder inside the run workdir.  Every job folder
# (<tic16>_S<run>_<mode>/) is nested ONE level deep under it, so the run's
# own artifacts (summary.json/.md, run.config.yaml, modshift_stats.csv) sit
# at the workdir root while all target pages/timings live under targets/.
# This keeps the (potentially many) per-target folders from being lost among
# the run-level files.
TARGETS_SUBDIR = "targets"

# Shared product acquisition (also used by the reference-chain wrapper); the
# script directory is on sys.path when run as a script -- make it explicit so
# this also works when the module is imported from elsewhere.
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)
import tec_products  # noqa: E402
import modshift_stats_csv  # noqa: E402
import modshift_run_report  # noqa: E402
import config  # noqa: E402


# ----------------------------------------------------------------------------
#  Data model
# ----------------------------------------------------------------------------
@dataclasses.dataclass
class TceRow:
    """One row of the TCE list: a TCE (target, planet, sector-run, mode)."""

    uid: str
    tic16: str                        # 16-digit zero-padded TIC (MAST style)
    planet: int                       # planet number (1-based)
    run_start: int                    # run range start sector (<= run_end)
    run_end: int                      # run range end sector
    mode: str                         # data mode: "2min" or "ffi"
    sectors: Optional[Tuple[int, ...]]  # explicit data sectors, or None = default
    source_line: int                  # 1-based CSV line (for diagnostics)

    @property
    def run_label(self) -> str:
        """The run label used in folder/page names (``75`` or ``55-82``)."""
        return str(self.run_start) if self.run_start == self.run_end \
            else "%d-%d" % (self.run_start, self.run_end)

    @property
    def key(self) -> Tuple[str, int, int, str]:
        """Grouping key: (target, run start, run end, mode)."""
        return (self.tic16, self.run_start, self.run_end, self.mode)


# ----------------------------------------------------------------------------
#  CSV parsing
# ----------------------------------------------------------------------------
_UID_RE = re.compile(
    r"^\s*(?P<tic>\d+)\s*-\s*(?P<pn>\d+)\s*[-_]\s*[sS]\s*(?P<s1>\d+)"
    r"(?:\s*-\s*(?P<s2>\d+))?")


def _pad_tic(tic: str) -> str:
    """Zero-pad a TIC to MAST's 16-digit house style (1234 -> 000000001234…).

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


def parse_sector_run(tok: str) -> Tuple[int, int]:
    """Parse a sector run ``75`` or ``55-82`` (optionally ``S``-prefixed).

    Parameters
    ----------
    tok : str
        The run token (e.g. ``S75``, ``75``, ``S55-S82``, ``55-82``).

    Returns
    -------
    (int, int)
        ``(start, end)`` with ``start <= end``.

    Raises
    ------
    ValueError
        If the token is not a sector or a start-end range.
    """
    m = re.match(r"^\s*[sS]?\s*(\d+)\s*-\s*[sS]?\s*(\d+)\s*$", tok)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        a, b = min(a, b), max(a, b)
        if a > 1000 or b > 1000:
            raise ValueError("implausible sector range in %r" % tok)
        return a, b
    m = re.match(r"^\s*[sS]?\s*(\d+)\s*$", tok)
    if m:
        s = int(m.group(1))
        if s > 1000:
            raise ValueError("implausible sector %r" % tok)
        return s, s
    raise ValueError("unparseable sector run %r (want 75 or 55-82)" % tok)


def parse_uid(uid: str) -> Optional[Tuple[int, int, Tuple[int, int]]]:
    """Parse ``<tic>-<planet>_S<start>[-<end>]`` into (tic, planet, run).

    Parameters
    ----------
    uid : str
        The TCE unique id from the CSV (e.g. ``12345678-1-S2-6``).

    Returns
    -------
    (int, int, (int, int)) or None
        ``(tic, planet, (run_start, run_end))`` on success, or ``None`` if
        the string does not match
        ``<tic_id>-<planet_number>_S<sector_run>``.
    """
    m = _UID_RE.match(uid)
    if not m:
        return None
    s1 = int(m.group("s1"))
    s2 = int(m.group("s2")) if m.group("s2") else s1
    return int(m.group("tic")), int(m.group("pn")), (min(s1, s2), max(s1, s2))


def _parse_mode(tok: str) -> str:
    """Normalize a data-mode token to ``"2min"`` or ``"ffi"``.

    Parameters
    ----------
    tok : str
        The CSV/CLI mode token (``2min``, ``2-min``, ``2 min``, ``ffi``, ...).

    Returns
    -------
    str
        ``"2min"`` or ``"ffi"``.

    Raises
    ------
    ValueError
        If the token is not a recognized SPOC mode.
    """
    m = tok.strip().lower().replace("-", " ").replace("_", " ")
    m = re.sub(r"\s+", " ", m)
    if m in ("2min", "2 min", "2min mode"):
        return "2min"
    if m in ("ffi", "ffis", "fast", "fast mode", "ffi mode"):
        return "ffi"
    raise ValueError("unknown mode %r (want '2min' or 'ffi')" % tok)


def parse_csv(path: str, default_sectors: Optional[Tuple[int, ...]] = None,
              default_mode: Optional[str] = None
              ) -> List[TceRow]:
    """Read and validate the TCE list CSV into ``TceRow`` records.

    Parameters
    ----------
    path : str
        Path to the CSV (header row required; see the module docstring for
        the columns). Comment lines starting with ``#`` are ignored.
    default_sectors : tuple of int or None
        Applied to a row when its ``sectors`` column is empty and no
        ``--sectors`` CLI value was supplied.  ``None`` means "use the DV
        XML's ``sectorsObserved`` (run default), or auto-discover".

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
    
    # First pass: collect all non-comment lines and track their original line numbers
    data_lines = []  # (original_line_number, stripped_line)
    with open(path, newline="") as fh:
        for orig_line_num, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            # Skip empty lines and comment lines (starting with #)
            if not stripped or stripped.startswith("#"):
                continue
            data_lines.append((orig_line_num, stripped))
    
    # Now use csv.DictReader on the filtered content, but track original line numbers
    reader = csv.DictReader((line[1] for line in data_lines))
    missing = [c for c in ("uid", "target_id", "sector_run")
               if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError("CSV is missing required column(s): %s" % ", ".join(missing))
    if "mode" not in (reader.fieldnames or []) and default_mode is None:
        raise ValueError("CSV has no 'mode' column and no --mode was given "
                         "(need '2min' or 'ffi')")
    
    # Iterate through data rows with original line numbers
    data_idx = 0
    for i, raw in enumerate(reader):
        orig_line_num = data_lines[data_idx][0]
        data_idx += 1
        
        uid = (raw.get("uid") or "").strip()
        target = (raw.get("target_id") or "").strip()
        sector_run = (raw.get("sector_run") or "").strip()
        if not (uid and target and sector_run):
            raise ValueError("line %d: uid/target_id/sector_run all required" % orig_line_num)

        parsed = parse_uid(uid)
        if parsed is None:
            raise ValueError(
                "line %d: unparseable uid %r (want <tic>-<planet>_S<start>[-end])"
                % (orig_line_num, uid))
        uid_tic, uid_pn, uid_run = parsed
        try:
            col_run = parse_sector_run(sector_run)
        except ValueError as e:
            raise ValueError("line %d: %s" % (orig_line_num, e))

        tic = str(int(target))                    # the target_id column wins
        if uid_tic != int(tic):
            raise ValueError("line %d: uid tic %d != target_id %s" % (orig_line_num, uid_tic, tic))
        if col_run != uid_run:
            raise ValueError(
                "line %d: uid run %d-%d != sector_run %d-%d"
                % (orig_line_num, uid_run[0], uid_run[1], col_run[0], col_run[1]))

        planet = int((raw.get("planet") or "").strip() or uid_pn)

        mode_field = (raw.get("mode") or "").strip()
        if mode_field:
            try:
                mode = _parse_mode(mode_field)
            except ValueError as e:
                raise ValueError("line %d: %s" % (orig_line_num, e))
        elif default_mode is not None:
            try:
                mode = _parse_mode(default_mode)
            except ValueError as e:
                raise ValueError("%s" % e)
        else:
            raise ValueError(
                "line %d: missing 'mode' (need '2min' or 'ffi'; set the CSV "
                "column or --mode)" % orig_line_num)

        sec_field = (raw.get("sectors") or "").strip()
        if sec_field:
            sectors = tuple(_parse_sector(x) for x in re.split(r"[,\s]+", sec_field) if x)
        elif default_sectors is not None:
            sectors = tuple(default_sectors)
        else:
            sectors = None                        # DV-XML / auto default

        rows.append(TceRow(
            uid=uid, tic16=_pad_tic(tic), planet=planet,
            run_start=col_run[0], run_end=col_run[1],
            mode=mode, sectors=sectors, source_line=orig_line_num,
        ))
    if not rows:
        raise ValueError("CSV has a header but no data rows")
    return rows


# ----------------------------------------------------------------------------
#  Filename matching (user-supplied product directories)
# ----------------------------------------------------------------------------
_SEC_RE = re.compile(r"(?<!\d)(?:s)?(\d{1,4})(?!\d)", re.I)


def _name_matches_target(name: str, tic16: str) -> bool:
    """Return True if a filename plausibly contains the target's TIC.

    Matches the TIC as a maximal digit run, padded (MAST style) or not.

    Parameters
    ----------
    name : str
        A filename (e.g. ``tic64214215_dvt_0075.fits``).
    tic16 : str
        The 16-digit zero-padded TIC.

    Returns
    -------
    bool
    """
    low = name.lower()
    padded = str(int(tic16)).zfill(16)
    unpadded = str(int(tic16))
    return bool(re.search(r"(?<!\d)%s(?!\d)" % re.escape(padded), low)
                or re.search(r"(?<!\d)%s(?!\d)" % re.escape(unpadded), low))


def _name_sectors(name: str) -> Set[int]:
    """Extract the sector numbers embedded in a filename (1-600, TESS range).

    A sector token in a SPOC product name is always the **``s``-prefixed
    4-digit field** (``…-s0014-s0086-…`` 2-min, ``…-s0050_0050dvr.xml`` FFI);
    per-product numbers (``dvnum``/``lcnum``), the 16-digit TIC, and the run
    timestamp are bare (not ``s``-prefixed) and therefore never match.

    **F14:** the previous loose 1-4-digit run matcher could read a
    ``dvnum``/``lcnum`` in [1,600] as a *phantom* sector (e.g. ``…-0055_dvr.xml``
    → ``{55}``), skewing local auto-discovery of a TIC's sectors. Holding the
    sector to the ``s``-prefixed 4-digit field fixes it, for both the SPOC
    2-min and FFI DV name grammars (mirrors ``tec_products.name_sectors``).

    Parameters
    ----------
    name : str
        A filename (any case).

    Returns
    -------
    set of int
        Sector numbers found (empty if the name has no sector token).
    """
    out: Set[int] = set()
    for m in re.finditer(r"(?<![0-9A-Za-z])s(\d{4})(?!\d)", name.lower()):
        v = int(m.group(1))
        if 1 <= v <= 600:
            out.add(v)
    return out


def _family_of(name: str) -> Optional[str]:
    """SPOC product family from the filename convention.

    The two SPOC DV data modes ship with different filename prefixes: FFI
    (fast) products are ``hlsp_tess-spoc_…`` while the 2-min cadence
    products are ``tess<targetid>…`` — the prefix is the mode selector.

    Parameters
    ----------
    name : str
        A filename (any case).

    Returns
    -------
    ``"ffi"`` or ``"2min"`` or None
        ``None`` when the name follows neither SPOC convention (e.g. an
        internally generated ``tic…dvt…`` file) — such files are still
        usable, but never preferred over a same-mode SPOC product.
    """
    low = name.lower()
    if low.startswith("hlsp_tess"):
        return "ffi"
    if re.match(r"^tess\d", low):
        return "2min"
    return None


def _xml_run_id(path: str) -> Optional[int]:
    """Return the DV XML root's ``pipelineTaskId`` (SPOC reprocessing id).

    SPOC assigns a new (monotonically increasing) task id to each DV run,
    so a target/sector can end up with several DV XMLs — the highest id is
    the latest reprocessing result.

    Parameters
    ----------
    path : str
        The DV XML file.

    Returns
    -------
    int or None
        The pipeline task id, or None if absent/unreadable.
    """
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return None
    try:
        v = int(root.get("pipelineTaskId") or 0)
        return v or None
    except (TypeError, ValueError):
        return None


def _fits_dversion(path: str) -> Optional[Tuple[Tuple[int, ...], int]]:
    """Return the FITS ``DVVERSN`` as (version, build-date) for ordering.

    SPOC builds are versioned (``spoc-5.0.104-20240131`` — version + date);
    a newer SPOC build reprocessed the target later, so this is the
    FITS-side "latest run" marker.

    Parameters
    ----------
    path : str
        The FITS file.

    Returns
    -------
    (tuple of int, int) or None
        (version components, build-date integer) or None if unreadable.
    """
    try:
        from astropy.io import fits
        v = fits.getval(path, "DVVERSN", 0)
    except Exception:
        return None
    if not v:
        return None
    m = re.search(r"(\d+(?:\.\d+)*)(?:-(\d+))?", str(v))
    if not m:
        return None
    ver = tuple(int(x) for x in m.group(1).split("."))
    date = int(m.group(2) or 0)
    return (ver, date)


def _latest_pick(paths: List[str], kind: str) -> str:
    """Pick the most recent product among candidates (deterministic ties).

    Ordering: reprocessing marker first (``pipelineTaskId`` for DV XMLs,
    ``DVVERSN`` for FITS — higher = newer SPOC run), then file mtime, then
    filename — all descending, so identical products are still chosen with
    a defined (last-resort alphabetical) order.

    Parameters
    ----------
    paths : list of str
        Candidate files (at least one).
    kind : str
        ``"xml"`` or ``"fits"`` — selects the reprocessing marker used.

    Returns
    -------
    str
        The most recent candidate path.
    """
    def _key(h: str) -> tuple:
        """Sort key: newest SPOC reprocessing marker, then mtime, then name."""
        if kind == "xml":
            rid = _xml_run_id(h)
            score = (rid is not None, rid if rid is not None else -1)
        else:
            dv = _fits_dversion(h)
            score = (True, dv) if dv else (False, ((), 0))
        return (score, os.path.getmtime(h), os.path.basename(h).lower())
    return sorted(paths, key=_key, reverse=True)[0]


def find_file_in_dirs(dirs: Sequence[str], tic16: str, sector: int,
                      exts: Sequence[str], prefer: Optional[str] = None,
                      family: Optional[str] = None) -> Optional[str]:
    """Find the newest product in ``dirs`` matching tic + sector (+ family).

    Directory order is significant (user dirs before cache): the first
    directory that contains at least one match wins, and within it the most
    recent product is chosen (``pipelineTaskId``/``DVVERSN``, then mtime).

    Parameters
    ----------
    dirs : sequence of str
        Directories to search (missing ones are skipped).
    tic16 : str
        The 16-digit zero-padded TIC.
    sector : int
        Sector the product must refer to.
    exts : sequence of str
        Accepted filename suffixes (e.g. ``(".fits",)``), case-insensitive.
    prefer : str or None
        If given (e.g. ``"dvt.fits"``), files containing that substring are
        preferred over the others.
    family : str or None
        SPOC mode family (``"2min"``/``"ffi"``) to match on the filename
        prefix; when given the search is STRICT — only same-family files are
        returned (callers do the any-family fallback pass explicitly).

    Returns
    -------
    str or None
        The absolute path of the most recent matching file, or None.
    """
    kind = "xml" if any(e.lower() == ".xml" for e in exts) else "fits"
    # Delegate to the shared scanner so user dirs may be flat OR nested
    # (e.g. an ExoMiner-style dv/xml_files/sector_runs/... or
    # lc/sectors/... library).  The in-house wrapper keeps its STRICT
    # family semantics (internal-named files do not qualify under a
    # family pass).  Directory order, first-root-wins, and newest-product
    # ranking match the previous non-recursive behavior.
    return tec_products.find_product_in_dirs(
        dirs, tic16, sector, kind,
        family=family, prefer=prefer, recursive=True, strict_family=True)


def _list_fits_in(dirpath: str) -> List[str]:
    """List all ``…dvt/…vt.fits`` files in a directory (sorted).

    Parameters
    ----------
    dirpath : str
        The directory to scan.

    Returns
    -------
    list of str
        Absolute paths (empty if the directory is absent or unreadable).
    """
    if not os.path.isdir(dirpath):
        return []
    try:
        names = sorted(os.listdir(dirpath))
    except OSError:
        return []
    return [os.path.join(dirpath, n) for n in names
            if re.search(r"dvt|vt\.fits$", n, re.I)]


def _available_sectors_local(tic16: str, fits_dirs: Sequence[str],
                             cache_root: str) -> List[int]:
    """Sectors with a TIC FITS product in the user dirs / MAST cache.

    Parameters
    ----------
    tic16 : str
        The 16-digit zero-padded TIC.
    fits_dirs : sequence of str
        User-supplied FITS directories.
    cache_root : str
        The MAST cache root (a ``tess_phot_<tic16>`` subdir is scanned).

    Returns
    -------
    list of int
        Ascending sector numbers found.
    """
    found = set()
    for d in list(fits_dirs) + [os.path.join(cache_root, "tess_phot_%s" % tic16)]:
        for f in _list_fits_in(d):
            if _name_matches_target(os.path.basename(f).lower(), tic16):
                found.update(_name_sectors(os.path.basename(f).lower()))
    return sorted(found)


# ----------------------------------------------------------------------------
#  DV XML helpers (seed ephemeris + default data sectors)
# ----------------------------------------------------------------------------
def xml_has_planet(path: str, planet: int) -> bool:
    """Return True if the DV XML carries the TCE record for ``planet``.

    Parameters
    ----------
    path : str
        The DV XML file.
    planet : int
        Planet number (1-based).

    Returns
    -------
    bool
        False on any parse error.
    """
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return False
    want = str(planet)
    for el in root.iter():
        if el.attrib.get("planetNumber") == want:
            return True
    return False


def xml_observed_sectors(path: str) -> List[int]:
    """Decode the DV XML root ``sectorsObserved`` into the sectors observed.

    The attribute is a 0/1 string used as a **position lookup table**: the
    character at index ``i`` (0-indexed from the *left*) is ``"1"`` iff sector
    ``i`` has data.  It is NOT a binary integer -- the leftmost character is the
    lowest sector (position 0 = sector 0), so ``int(sb, 2)`` (leftmost = highest
    bit) decodes it the wrong way round.  Its bit count also equals the number
    of differenceImageResults sectors (what TEC cross-checks).

    Parameters
    ----------
    path : str
        The DV XML file.

    Returns
    -------
    list of int
        Ascending sector numbers (empty if the attribute is absent/blank).
    """
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return []
    sb = root.get("sectorsObserved") or ""
    if not re.fullmatch(r"[01]+", sb):
        return []
    return [i for i, ch in enumerate(sb) if ch == "1"]


def xml_planet_sectors(path: str, planet: int) -> List[int]:
    """Return the TESS sectors carrying planet ``planet``'s difference-image
    results, read from the DV XML (the TEC ground-truth source).

    The authoritative per-planet sector list lives in
    ``planetResults[@planetNumber=N]/differenceImageResults`` (each element
    carries a ``sector`` attribute).  This is what :mod:`code.gather_tce_fromdvxml`
    reads for the actual sectors.  The root ``sectorsObserved`` attribute is a
    separate (position-lookup) encoding of the same observed-sector set --
    character index ``i`` (0-indexed, from the left) = sector ``i`` -- and its
    bit count equals the number of these differenceImageResults sectors; see
    :func:`xml_observed_sectors`.  The two agreed on all 47 SME-batch rows, so
    either may be used; the wrapper prefers the root bitmask (primary) and falls
    back to this per-planet source.

    Parameters
    ----------
    path : str
        The DV XML file.
    planet : int
        The planet number (1-based) to extract sectors for.

    Returns
    -------
    list of int
        Ascending unique sector numbers (empty if the planet is absent or not
        parseable, or if no valid sector is recorded).
    """
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return []
    want = str(planet)
    secs: set = set()
    for el in root.iter():
        if el.attrib.get("planetNumber") != want:
            continue
        for d in el:
            if d.tag.split("}")[-1] != "differenceImageResults":
                continue
            raw = d.attrib.get("sector")
            if raw is None:
                continue
            try:
                iv = int(float(raw))
            except (TypeError, ValueError):
                continue
            if iv >= 1:          # SPOC marks "no data" rows with sector <= 0
                secs.add(iv)
    return sorted(secs)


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
            m = re.search(r"-s(\d{1,4})_.*(?:dvt|vt)\.fits$", name.lower())
            if m:
                found.add(int(m.group(1)))
    if found:
        return sorted(found)

    from astroquery.mast import Observations
    obs = Observations.query_criteria(target_name=_pad_tic(tic))
    for p in Observations.get_product_list(obs):
        m = re.search(r"-s(\d{1,4})_.*(?:dvt|vt)\.fits$",
                      str(p.get("productFilename", "")).lower())
        if m:
            found.add(int(m.group(1)))
    if not found:
        raise RuntimeError("could not discover any sector for TIC %s" % tic)
    return sorted(found)


def _product_uri(obs: Any, tag: str, wanted: str,
                 family: Optional[str] = None) -> Optional[Tuple[str, str]]:
    """Find ``(dataURI, filename)`` for a sector tag + file type in a MAST table.

    Parameters
    ----------
    obs
        An ``astroquery.mast.Observations`` results table.
    tag : str
        Sector tag substring to match in the product filename, e.g. ``s0075``.
    wanted : str
        File extension to match (case-insensitive), e.g. ``dvt.fits``.
    family : str or None
        SPOC mode family — restrict candidates to the matching filename
        prefix (``hlsp_tess…`` for FFI, ``tess<targetid>…`` for 2-min).

    Returns
    -------
    (uri, basename) or None
    """
    from astroquery.mast import Observations
    # candidates ranked by (same SPOC family, releaseVersion) — newest wins;
    # on ties the first product-list entry is kept (stable, deterministic).
    best: Optional[Tuple[tuple, str]] = None
    for p in Observations.get_product_list(obs):
        fn = str(p.get("productFilename", ""))
        if not (tag in fn and fn.lower().endswith(wanted)):
            continue
        uri = p.get("dataURI")
        if not uri:
            continue
        fam_ok = (family is None) or (_family_of(fn) == family)
        rel = str(p.get("releaseVersion", "") or "")
        if best is None or (fam_ok, rel) > best[0]:
            best = ((fam_ok, rel), str(uri))
    if best is None:
        return None
    return best[1], os.path.basename(best[1])


def resolve_seed_xml(tic: str, planet: int, run_start: int, run_end: int,
                     xml_dirs: Sequence[str], cache_dir: str,
                     local_only: bool = False,
                     mode: Optional[str] = None,
                     retries: int = 2) -> Tuple[Optional[str], List[int], Optional[str]]:
    """Resolve the DV-XML seed of the run + its observed-sector list.

    Scans the run's sectors most-recent-first; the first XML (user dirs,
    then MAST cache, then a live MAST download) that carries the TCE record
    for ``planet`` is the run's XML.  When ``mode`` is given, a first pass
    accepts only same-mode SPOC XMLs (``hlsp_tess…`` for FFI, ``tess…`` for
    2-min); if no sector yields one, a second pass accepts any DV XML (the
    fallback is reported so the summary can flag it).  Within a sector, the
    newest SPOC run wins (highest root ``pipelineTaskId``, then mtime).

    Parameters
    ----------
    tic : str
        TIC id (padded or not).
    planet : int
        Planet number (1-based).
    run_start, run_end : int
        The sector run range.
    xml_dirs : sequence of str
        User-supplied DV-XML directories.
    cache_dir : str
        The MAST cache root.
    local_only : bool
        If True, MAST (cache and live) is not used.
    mode : str or None
        Data mode ``"2min"``/``"ffi"`` (family filter), or None.
    retries : int
        F8: per-attempt download retries for the MAST fetch (``--retries``).

    Returns
    -------
    (xml path or None, list of int, note or None)
        The seed XML, its ``sectorsObserved`` sectors, and the note
        ``"seed-family-fallback"`` when the seed came from the any-XML pass
        (None when the same-mode family matched).
    """
    tic16 = _pad_tic(tic)
    # pass 1: same-mode SPOC family only; pass 2: any DV XML.
    fam = mode if mode in ("2min", "ffi") else None
    for family in ([fam, None] if fam else [None]):
        for s in range(run_end, run_start - 1, -1):
            got = find_file_in_dirs(xml_dirs, tic16, s, (".xml",), family=family)
            if got is None:
                got = find_file_in_dirs([cache_dir], tic16, s, (".xml",),
                                        family=family)
            if got is None and not local_only:
                # MAST: key on the exact run (run_start, run_end) from the TCE
                # table -- the newest SPOC reprocessing of THAT run, never a
                # different run -- with per-sector paths as fallbacks.
                got = _mast_xml(tic16, s, cache_dir, family,
                                run_range=(run_start, run_end),
                                retries=retries)
            if got is None:
                continue
            # Local product libraries (e.g. TSOP science-products exports)
            # ship the seed DV XML gzip-compressed and the discovery scan
            # (deliberately, _KIND_PATTERNS is gz-tolerant) CAN surface one.
            # The downstream parsers (xml_has_planet / xml_observed_sectors /
            # the driver) read XML content with raw ElementTree, which cannot
            # parse gzipped bytes, so expand it into the canonical FLAT cache
            # location on first use and proceed with the uncompressed path.
            # Local-to-local: legal under local_only; only the MAST branch
            # above is network-gated.
            if str(got).lower().endswith(".gz"):
                canon = os.path.join(
                    cache_dir, os.path.basename(str(got))[: -len(".gz")]) \
                    if cache_dir else None
                dec = (tec_products.decompress_to(got, canon, retries=retries)
                       if canon else None)
                if dec is None:
                    continue           # unreadable .gz / no cache: next sector
                got = dec
            if xml_has_planet(got, planet):
                note = None if family is not None \
                    else ("seed-family-fallback" if fam is not None else None)
                return got, xml_observed_sectors(got), note
    return None, [], None


def _mast_xml(tic16: str, sector: int, cache_dir: str,
              family: Optional[str] = None,
              run_ts: Optional[str] = None,
              run_range: Optional[Tuple[int, int]] = None,
              retries: int = 2) -> Optional[str]:
    """Download the run's ``…dvr.xml`` from MAST into the cache.

    Mechanisms, tried in order:

    0. the EXACT run the TCE row specifies (``run_range`` = ``(run_start,
       run_end)``): the newest SPOC reprocessing of that run -- this is the
       authoritative selection rule ("follow the user's run; nothing more");
    1. the portal direct-download endpoint with derived name candidates --
       it works WITHOUT the MAST search index, whenever the run timestamp
       is known (or the FFI name, which is deterministic);
    2. a per-sector portal search (newest reprocessing carrying this sector);
    3. the classic astroquery search-based download (last resort).

    Parameters
    ----------
    tic16 : str
        The 16-digit zero-padded TIC.
    sector : int
        A sector of the run (used by the per-sector fallbacks).
    cache_dir : str
        Cache directory (created if absent).
    family : str or None
        SPOC mode family to filter on (``"2min"``/``"ffi"``).
    run_ts : str or None
        SPOC run timestamp (11 digits) if known; enables the direct path.
    run_range : tuple of int or None
        ``(run_start, run_end)`` from the TCE table; when given, the exact-run
        product is resolved first (selection is keyed on the run, not a sector).

    Returns
    -------
    str or None
        The local path, or None if the product cannot be found/downloaded.
    """
    fam = family if family in ("2min", "ffi") else "2min"
    # (0) authoritative: the exact run in the TCE table, newest reprocessing.
    #     Never selects a different run, however new it is.
    if run_range is not None:
        try:
            fn0 = tec_products.resolve_run_product(
                tic16, run_range[0], run_range[1], "xml", family=fam)
            if fn0:
                os.makedirs(cache_dir, exist_ok=True)
                got = tec_products.download_mast(fn0, cache_dir, retries=retries)
                if got is not None:
                    return got
        except Exception:      # noqa: BLE001 - MAST down: fall through
            pass
    names = tec_products.mast_name_candidates(tic16, sector, "xml",
                                              family=fam, run_ts=run_ts)
    if names:
        os.makedirs(cache_dir, exist_ok=True)
        got = tec_products.download_mast_candidates(names, cache_dir, retries=retries)
        if got is not None:
            return got
    # (2) robust cold-cache path: portal SEARCH for the newest reprocessing
    #     carrying this sector, then an exact-name portal download.  Independent
    #     of astroquery's download_file (the flaky/"frozen" path).
    try:
        fn = tec_products.mast_latest_product(tic16, "dvr.xml",
                                              sector=sector, family=fam)
        if fn:
            os.makedirs(cache_dir, exist_ok=True)
            got = tec_products.download_mast(fn, cache_dir, retries=retries)
            if got is not None:
                return got
    except Exception:      # noqa: BLE001 - MAST down: fall through to astroquery
        pass
    try:
        from astroquery.mast import Observations
        bare = "%d" % int(tic16)
        obs = Observations.query_criteria(target_name=bare, obs_collection="TESS")
        hit = _product_uri(obs, "s%04d" % sector, "dvr.xml", family)
        if not hit:
            return None
        uri, base = hit
        dest = os.path.join(cache_dir, base)
        if not os.path.exists(dest):
            Observations.download_file(uri, local_path=dest, cache=True, verbose=False)
        return dest if os.path.exists(dest) else None
    except Exception:      # noqa: BLE001 - network/MAST unavailable
        return None


# ----------------------------------------------------------------------------
#  Driver invocation (one page pair for one target/sector-run/planet)
# ----------------------------------------------------------------------------
def build_driver_cmd(tic: str, planet: int, run_label: str,
                     fits: Sequence[str], xml: str, label: str,
                     out_stem: str, lc: Optional[str] = None,
                     config_path: Optional[str] = None) -> List[str]:
    """Assemble the ``modshift_tess.py`` command for one page pair.

    Parameters
    ----------
    tic : str
        16-digit zero-padded TIC.
    planet : int
        Planet number within the DV XML.
    run_label : str
        The run label (``75`` or ``55-82``), used in the ``-o`` stem so the
        page filename follows ``modshift_<tic>_<pn>_S<run>_<mode>_<detrend>.pdf``.
    fits : sequence of str
        The federated DV-TCE FITS files (one per sector). Ignored when
        ``lc`` is given.
    xml : str
        The DV-XML ephemeris seed file (the run's XML).
    label : str
        Page header label.
    out_stem : str
        Output path of the ``_alt`` page **including** its ``.pdf``
        extension; the driver auto-writes the ``_med`` sibling.
    lc : str or None
        Optional federated 2-column (time, flux) light curve (``.npy``):
        when set, the driver runs its ``--lc`` path instead of the
        federation of ``--dvt`` (``_alt`` page = the LC, ``_med`` = median
        -conditioned LC; same trapezoid fit + stats as the dvt path).
    config_path : str or None
        Optional tunable-parameter config YAML forwarded to the driver's
        ``--config`` (the driver's bundled config.yaml is the default).

    Returns
    -------
    list of str
        The full argument vector to run with ``sys.executable``.
    """
    # The driver runs in a DIFFERENT working directory (cwd=CODE_DIR in
    # run_one_page), so every FILE operand must be an absolute path here,
    # regardless of how it arrived.  (main() already normalises the root path
    # args; this guards any operand that came in from a user dir / cache /
    # LC fallback as a relative path.)
    def _abs(p: Optional[str]):
        return os.path.abspath(p) if p else p
    xml = _abs(xml)
    out_stem = _abs(out_stem)
    lc = _abs(lc)
    config_path = _abs(config_path)
    fits = [_abs(f) for f in fits]

    prod_args: List[str] = (["--lc", lc] if lc is not None
                            else ["--dvt", *list(fits)])
    # Capture per-stage timing (conditioning / fit / render) into a
    # <out-stem-dir>/timing_p<nn>.json (F27: planet-named so concurrent
    # candidate jobs of the same target, which SHARE the per-(tic, run, mode)
    # out_dir, no longer overwrite each other's stage timings) that
    # run_one_page folds into the summary.
    timing_out = os.path.join(os.path.dirname(out_stem),
                              "timing_p%02d.json" % int(planet))
    return [
        PYTHON, DRIVER,
        *prod_args,
        "--dvxml", xml,
        "--tic", str(int(tic)),
        "--planet", str(planet),
        "--label", label,
        "-o", out_stem,
        "--timing-out", timing_out,
        *(["--config", config_path] if config_path else []),
    ]


def lc_fallback_product(tic16: str, sectors: Sequence[int],
                        dirs: Sequence[str], cache_dir: str,
                        out_dir: str, local_only: bool,
                        mode: Optional[str],
                        retries: int = 2) -> Tuple[str, Dict]:
    """Build the federalized 2-column (time, PDCSAP) light curve the driver's
    ``--lc`` path needs, from the per-sector 2-min SPOC LCs.

    Used when a job's DV-TCE FITS (``…vt/dvt.fits``) are unavailable (e.g. a
    user library keeps only XMLs + LCs, or MAST cannot serve that product
    family from the local network).  The page pair is still produced —
    ``_alt`` from the LC, ``_med`` from its median conditioning — so the
    caller MUST flag the job (different flux input than the dvt/production
    page) in the job summary.  Sectors whose LC is also missing are omitted
    (reported in the detail dict) rather than failing the job; the job fails
    only when NO sector has an LC.

    Parameters
    ----------
    tic16 : str
        16-digit zero-padded TIC.
    sectors : sequence of int
        The data sectors to federalize (each must have an LC).
    dirs : sequence of str
        User directories to look for LCs in.
    cache_dir : str
        Product cache root (second search step; MAST destination).
    out_dir : str
        Job output directory (the ``.npy`` is written here).
    local_only : bool
        If True, MAST is not contacted.
    mode : str or None
        SPOC family filter (``"2min"``/``"ffi"``).
    retries : int
        F8: per-attempt download retries (forwarded to the fetch).

    Returns
    -------
    (str, dict)
        Path of the ``lc_fallback_….npy`` file (time, flux; sorted by
        arrival time) + a detail dict (per-sector paths/counts and
        ``_missing_sectors``).

    Raises
    ------
    RuntimeError
        If NO sector has an LC (then the job really has no local flux).
    """
    import numpy as np
    import tec_products
    rows = []
    detail: Dict[str, Dict] = {}
    missing: List[int] = []
    for s in sorted(sectors):
        p = tec_products.resolve_product(
            tic16, s, "lc", user_dirs=list(dirs), cache_dir=cache_dir,
            local_only=local_only, family=mode, retries=retries)
        if p is None and not local_only and cache_dir:
            # MAST v1 portal search: the sector's 2-min LC is named in the
            # product list (lcnum not derivable offline), then exact-name
            # download.
            try:
                fn = tec_products.mast_find_product(tic16, "s_lc.fits",
                                                    sector=s, require_run=False)
                if fn:
                    # F16: same unified per-TIC cache layout as resolve_product
                    p = tec_products.download_mast(fn,
                                                   os.path.join(cache_dir,
                                                                "tess_phot_%s" % tic16),
                                                   retries=retries)
            except Exception:      # noqa: BLE001 - MAST down: stay with local
                p = None
        if p is None:
            missing.append(s)
            continue
        from astropy.io import fits
        hd = fits.getdata(p)
        t = np.asarray(hd["TIME"], dtype=np.float64)
        # TESS SPOC (PDCSAP_FLUX) and Kepler (PDCSAP) column conventions
        fluxcol = "PDCSAP" if "PDCSAP" in hd.columns.names else "PDCSAP_FLUX"
        f = np.asarray(hd[fluxcol], dtype=np.float64)
        good = np.isfinite(t) & np.isfinite(f)
        if not good.all():
            detail.setdefault("_dropped_nonfinite", {})[str(s)] = int((~good).sum())
        rows.append((t[good], f[good]))
        detail[str(s)] = {"path": p, "n_valid": int(np.isfinite(f).sum()),
                          "n": int(t.size)}
    if not rows:
        raise RuntimeError(
            "no 2-min LC for TIC %s in any of sectors %s (DV-TCE FITS and LC "
            "both unavailable; checked %d dir(s) + cache%s)"
            % (tic16, ",".join("%d" % s for s in sorted(sectors)), len(dirs),
               " only" if local_only else ""))
    detail["_missing_sectors"] = missing
    rows.sort(key=lambda tf: float(np.nanmedian(tf[0])))
    arr = np.column_stack([np.concatenate([r[0] for r in rows]),
                           np.concatenate([r[1] for r in rows])])
    dest = os.path.join(
        out_dir, "lc_fallback_%s_%s.npy" % (tic16, "-".join("%04d" % s for s in sorted(sectors))))
    np.save(dest, arr)
    detail["_npy"] = dest
    return dest, detail


def _resume_result_from_disk(result: Dict[str, Any], tic16: str, planet: int,
                             page_tag: str) -> Optional[Dict[str, Any]]:
    """Re-derive a completed job's summary record from its on-disk outputs.

    Used by ``--resume`` after an interrupted batch: a job counts as
    COMPLETE when BOTH detrends are settled -- for each of ``alt`` and
    ``med`` the job folder holds either a page ``.pdf`` or that page's own
    ``<stem>.declined.json``.  The record then follows the normal status
    rules (``ok`` when >=1 page was produced, ``declined`` otherwise), with
    the per-page reasons read from the decline records.

    Contract: when the job is INCOMPLETE (returns ``None``), the caller's
    ``result`` is left completely untouched, so the live re-run that
    follows starts from an empty ``pages`` list.  (Regression fixed
    2026-12-28: an earlier version appended the already-settled pages to
    ``result["pages"]`` before the completeness check, so a job interrupted
    between its alt and med page was re-run and then double-listed its alt
    page in ``summary.json``.)

    Parameters
    ----------
    result : dict
        The pre-initialised result dict (with ``out_dir``); filled in when
        the job is complete.
    tic16 / planet / page_tag : job identity (``S<run>_<mode>``).

    Returns
    -------
    dict or None
        The completed record (with ``resumed_from_disk=True`` and
        ``wall_s=None`` -- the work pre-existed, so there is no wall time
        to report) when the job is complete on disk; ``None`` when it is
        incomplete and must be re-run.
    """
    out_dir = result["out_dir"]
    page_status: Dict[str, str] = {}
    page_reasons: Dict[str, str] = {}
    pages: List[str] = []                 # local: NOT result["pages"] -- the
                                          # caller's record must stay untouched
                                          # when the job turns out incomplete
    for det in ("alt", "med"):
        pdf = os.path.join(out_dir,
                           "modshift_%s_%02d_%s_%s.pdf" % (tic16, planet,
                                                           page_tag, det))
        decl = os.path.join(out_dir,
                            "modshift_%s_%02d_%s_%s.declined.json"
                            % (tic16, planet, page_tag, det))
        if os.path.exists(pdf):
            page_status[det] = "ok"
            pages.append(pdf)
        elif os.path.exists(decl):
            page_status[det] = "declined"
            try:
                with open(decl) as fh:
                    page_reasons[det] = json.load(fh).get("reason")
            except (OSError, ValueError):
                pass
        else:
            page_status[det] = "absent"
    if any(s == "absent" for s in page_status.values()):
        return None                       # incomplete -> fall through, re-run
    result["pages"] = pages
    if any(s == "ok" for s in page_status.values()):
        result["status"] = "ok"
    else:
        result["status"] = "declined"
        for det in ("alt", "med"):
            if det in page_reasons:
                result["decline_reason"] = page_reasons[det]
                break
    result["page_status"] = page_status
    if page_reasons:
        result["page_reasons"] = page_reasons
    # stats-CSV provenance: point the row builder at the on-disk stats JSONs
    # so modshift_stats.csv carries the resumed jobs' statistics too.
    stats_paths: Dict[str, str] = {}
    for det in page_status:
        cand = os.path.join(out_dir,
                            "modshift_%s_%02d_%s_%s.stats.json"
                            % (tic16, planet, page_tag, det))
        if os.path.exists(cand):
            stats_paths[det] = cand
    if stats_paths:
        result["stats"] = stats_paths
    result["resumed_from_disk"] = True
    result["wall_s"] = None              # pre-existing outputs: no run to time
    result["exit_code"] = None
    result["error"] = None
    return result


def run_one_page(task: Dict) -> Dict:
    """Worker: resolve products + run the page pair for one job.

    Runs in a pool worker process; arguments/results must stay
    JSON-serialisable.

    Parameters
    ----------
    task : dict
        Keys: ``tic`` (str), ``planet`` (int), ``run_start`` (int),
        ``run_end`` (int), ``run_label`` (str), ``mode`` (str),
        ``sectors``
        (list[int] or None = DV-XML default), ``cache_dir`` (str),
        ``fits_dirs`` (list[str]), ``xml_dirs`` (list[str]),
        ``workdir`` (str), ``label`` (str), ``local_only`` (bool),
        ``retries`` (int), ``timeout_s`` (float).

    Returns
    -------
    dict
        ``{"tic","planet","run","mode","status","out_dir","pages","wall_s",
        "exit_code","error"}`` with ``status`` ``"ok"`` (>=1 page produced),
        ``"declined"`` (no page: every page declined / conditioning decline)
        or ``"error"``; per-page truth in ``page_status`` / ``page_reasons``.
    """
    tic = task["tic"]
    tic16 = _pad_tic(tic)
    planet = int(task["planet"])
    run_start, run_end = int(task["run_start"]), int(task["run_end"])
    run_label = task["run_label"]
    mode = task["mode"]
    cache_dir = task["cache_dir"]
    fits_dirs = list(task.get("fits_dirs") or [])
    xml_dirs = list(task.get("xml_dirs") or [])
    workdir = task["workdir"]
    label = task["label"] or "TIC %s TCE p%d (%s)" % (tic, planet, mode)

    page_tag = "S%s_%s" % (run_label, mode)
    # Per-target job folders live one level deep under the run's targets/
    # (see TARGETS_SUBDIR) so the run-level artifacts (summary.json/.md,
    # run.config.yaml, modshift_stats.csv) sit unambiguously at the root.
    out_dir = os.path.join(workdir, TARGETS_SUBDIR, "%s_%s" % (tic16, page_tag))
    os.makedirs(out_dir, exist_ok=True)
    log_file = os.path.join(out_dir, "run_%s_p%d.log" % (page_tag, planet))

    result: Dict = {
        "tic": str(int(tic)), "planet": planet, "run": run_label,
        "mode": mode, "status": "error", "out_dir": out_dir, "pages": [],
        "wall_s": 0.0, "exit_code": None, "error": None, "log": log_file,
    }

    # --resume: if this job's outputs are already COMPLETE on disk (each
    # detrend settled: a .pdf or its own .declined.json), re-derive the
    # record from disk facts and skip it entirely (no setup, no driver).
    # Incomplete jobs (a page missing with no decline record -- e.g. killed
    # mid-run) fall through and are re-run.
    if task.get("resume"):
        if _resume_result_from_disk(result, tic16, planet, page_tag) is not None:
            return result

    try:
        # 1) the run's seed XML (most recent sector in the run range that
        #    carries this TCE), plus its observed-sector list (the default
        #    data sectors).  Only same-mode SPOC XMLs are preferred; the
        #    newest SPOC reprocessing run wins within a sector.
        xml_path, xml_secs, seed_note = resolve_seed_xml(
            tic, planet, run_start, run_end, xml_dirs, cache_dir,
            local_only=task["local_only"], mode=mode, retries=task["retries"])
        if xml_path is None:
            raise RuntimeError(
                "no DV XML carrying TIC %s planet %d in run sectors %d-%d "
                "(checked %d xml dir(s) + MAST cache%s)"
                % (tic, planet, run_start, run_end, len(xml_dirs),
                   ", no MAST (local-only)" if task["local_only"] else ""))
        if seed_note:
            result["seed_note"] = seed_note

        # F2 (ratified 2026-11-20) -- dvnum provenance check.  The DV XML and
        # its DV-TCE FITS SHARE the <dvnum> version suffix (the DVT is paired
        # to the seed XML via run_dvt_name -- never resolved independently),
        # and "newer" = the LARGEST dvnum of this exact run on MAST.  When
        # the seed XML in use (local: user dirs / cache) is OLDER than the
        # portal's newest reprocessing of the run: DEFAULT = keep the user's
        # + record a stale-dvnum note (user's product wins); with
        # --use-latest-dv-products = upgrade to the portal's newest (the DVT
        # then follows the upgraded XML's dvnum automatically).  The FFI
        # family has no dvnum (a single fixed _tess_v1_ version), so only
        # 2-min runs are subject; a portal blip skips the check (no-op).
        _fam = mode if mode in ("2min", "ffi") else None
        _xml_num = tec_products.product_dvnum(os.path.basename(str(xml_path)))
        if _fam == "2min" and _xml_num is not None and not task["local_only"]:
            try:
                _mst_num = tec_products.mast_newest_dvnum(
                    tic16, run_start, run_end, family="2min")
            except Exception:      # noqa: BLE001 - portal down: skip the check
                _mst_num = None
            if _mst_num is not None and _mst_num > _xml_num:
                if task.get("use_latest_dv"):
                    try:
                        _fn = tec_products.resolve_run_product(
                            tic16, run_start, run_end, "xml", family="2min")
                        _got = (tec_products.download_mast(
                            _fn, os.path.join(cache_dir, "tess_phot_%s" % tic16),
                            retries=task["retries"])
                            if _fn else None)
                    except Exception:      # noqa: BLE001 - MAST down: keep local
                        _got = None
                    if _got is not None and xml_has_planet(_got, planet):
                        result.setdefault("notes", []).append(
                            "dvnum-upgraded %d -> %d (--use-latest-dv-products)"
                            % (_xml_num, _mst_num))
                        xml_path = _got
                        xml_secs = xml_observed_sectors(_got)
                    else:
                        result.setdefault("notes", []).append(
                            "dvnum-stale: local dvnum %d kept; portal's newest "
                            "(%d) was unavailable for download/use"
                            % (_xml_num, _mst_num))
                else:
                    result.setdefault("notes", []).append(
                        "dvnum-stale: using local dvnum %d; the portal's newest "
                        "for this run is %d (pass --use-latest-dv-products to "
                        "upgrade)" % (_xml_num, _mst_num))

        # 2) the data sectors: user override > DV-XML sectorsObserved (primary,
        #    position i == sector i) > per-planet differenceImageResults
        #    (fallback) > local/MAST auto-discover (last resort).
        data_sectors: List[int] = []
        sector_src: Optional[str] = None
        if task["sectors"]:
            data_sectors = sorted(set(int(s) for s in task["sectors"]))
            sector_src = "user (--sectors)"
        else:
            # (a) PRIMARY: the root sectorsObserved sector table (the character
            #     at position i == sector i; decoded left-to-right)
            in_range = sorted(set(xml_secs) & set(range(run_start, run_end + 1)))
            if in_range:
                data_sectors = in_range
                sector_src = "dv-xml sectorsObserved"
            else:
                # (b) fallback: this planet's differenceImageResults sectors
                dif = sorted(s for s in xml_planet_sectors(xml_path, planet)
                             if run_start <= s <= run_end)
                if dif:
                    data_sectors = dif
                    sector_src = "dv-xml differenceImageResults"
                    result.setdefault("notes", []).append(
                        "sectors-from-differenceImageResults (bitmask empty)")
                else:
                    # (c) auto-discover within the run range: cheap local scan
                    #     first, then MAST (cache + search) as a last resort.
                    avail = _available_sectors_local(tic16, fits_dirs, cache_dir)
                    if not [s for s in avail if run_start <= s <= run_end] \
                            and not task["local_only"]:
                        avail.extend(discover_sectors(
                            tic, os.path.join(cache_dir, "tess_phot_%s" % tic16)))
                    data_sectors = [s for s in avail
                                    if run_start <= s <= run_end]
                    sector_src = "auto-discovered"
                    result.setdefault("notes", []).append(
                        "sectors-auto-discovered (DV-XML gave none in range)")
        if sector_src:
            result["sector_source"] = sector_src
        if not data_sectors:
            raise RuntimeError(
                "could not determine the data sectors for TIC %s in run %d-%d "
                "(DV-XML sectorsObserved=%r)" % (tic, run_start, run_end, xml_secs))

        result["sectors"] = data_sectors
        result["seed_xml"] = xml_path
        result["seed_task_id"] = _xml_run_id(xml_path)

        # 3) DV-TCE FITS.  Preference: (a) this run's single FEDERATED dvt —
        #    its name is deterministic from the seed XML (``-<dvnum>_dvr.xml``
        #    -> ``-<dvnum>_dvt.fits``) and the portal serves it exactly, so
        #    no search index is needed; (b) per-sector dvt/vt (user dirs,
        #    cache, MAST); (c) the driver's ``--lc`` path (flagged).
        prod_cache = os.path.join(cache_dir, "tess_phot_%s" % tic16)
        os.makedirs(prod_cache, exist_ok=True)

        run_dvt = tec_products.resolve_run_dvt(
            xml_path, [*fits_dirs, *xml_dirs], prod_cache,
            local_only=task["local_only"], retries=task["retries"])
        if run_dvt is not None:
            result["dvt"] = {"name": os.path.basename(run_dvt),
                             "path": run_dvt, "source": "run-dvt (federated)"}

        stem = os.path.join(out_dir, "modshift_%s_%02d_%s_alt.pdf"
                            % (tic16, planet, page_tag))
        lc_arg: Optional[str] = None      # the batch never uses a light curve (F3)
        if run_dvt is None:
            # DVT input contract (ratified 2026-11-20): the run's DV-TCE flux is
            # ONE federated product, a pair with the seed DV XML (same <dvnum>
            # version suffix). We use ONLY that run-level (XML, DVT) pair -- no
            # light curve (F3) and no per-sector DV-TCE reconstruction (the owner
            # model: a run is one product). If it cannot be resolved (user
            # dirs / cache / MAST), the job is a clean setup ERROR, not a silent
            # sector-by-sector fetch (branch b removed).
            raise RuntimeError(
                "could not resolve this run's DV-TCE FITS for TIC %s planet %s "
                "(the run's single federated DVT, paired with the seed DV XML "
                "%s); the light-curve and per-sector fallbacks are not used "
                "(F3 + ratified DVT input contract)"
                % (tic, planet, os.path.basename(str(xml_path))))
        fits_use = [run_dvt]
        cmd = build_driver_cmd(tic16, planet, run_label,
                               fits_use, xml_path, label, stem,
                               lc=lc_arg, config_path=task.get("config_path"))
    except Exception as e:      # noqa: BLE001 - setup/download failure
        result["error"] = "setup/download failed: %s" % e
        return result

    # F9 (ratified 2026-11-20): cap the driver's BLAS/OMP thread pools so
    # N workers x core-count threads does not oversubscribe a shared node
    # (e.g. Grace Hopper).  cap = floor((cores x 0.9) / nproc) -- the "keep
    # 10% free" rule applied per worker; >= 1 always.
    _cores = os.cpu_count() or 1
    try:
        _nproc = max(1, int(task.get("nproc") or 1))
    except (TypeError, ValueError):
        _nproc = 1
    _thread_cap = max(1, int((int(_cores) * 9 // 10) // _nproc))
    env = dict(os.environ,
               MPLBACKEND="Agg",
               OMP_NUM_THREADS=str(_thread_cap),
               OPENBLAS_NUM_THREADS=str(_thread_cap),
               MKL_NUM_THREADS=str(_thread_cap),
               VECLIB_MAXIMUM_THREADS=str(_thread_cap),
               NUMEXPR_NUM_THREADS=str(_thread_cap))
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
        cand = os.path.join(out_dir, "modshift_%s_%02d_%s_%s.pdf"
                            % (tic16, planet, page_tag, det))
        if os.path.exists(cand):
            result["pages"].append(cand)
    result["stats"] = {
        det: os.path.join(out_dir, "modshift_%s_%02d_%s_%s.stats.json"
                          % (tic16, planet, page_tag, det))
        for det in ("alt", "med")
        if os.path.exists(os.path.join(out_dir, "modshift_%s_%02d_%s_%s.stats.json"
                                       % (tic16, planet, page_tag, det)))
    }
    if task.get("config_path"):
        result["config"] = task["config_path"]
    # Per-page outcome (ratified 2026-11-30): the two pages (alt = iteration
    # 2, med = iteration 1) are INDEPENDENT.  Each is either ok (a .pdf on
    # disk), declined (its own <stem>.declined.json), or absent (not reached,
    # e.g. a conditioning-stage decline that bails before any page).  So a TCE
    # can be "one page ok, one page declined" -- we must no longer key the job
    # purely off a single whole-job exit code.
    #   job status = ok      when >=1 page was produced
    #              = declined when none was (all declined / conditioning decline)
    #              = error    otherwise (setup / driver crash)
    page_status = {}
    page_reasons = {}
    for det in ("alt", "med"):
        pdf = os.path.join(out_dir, "modshift_%s_%02d_%s_%s.pdf"
                           % (tic16, planet, page_tag, det))
        decl = os.path.join(out_dir, os.path.basename(pdf)[:-4] + ".declined.json")
        if os.path.exists(pdf):
            page_status[det] = "ok"
        elif os.path.exists(decl):
            page_status[det] = "declined"
            try:
                with open(decl) as _df:
                    page_reasons[det] = json.load(_df).get("reason")
                # keep the first declined page's record as the job-level pointer
                result["declined_artifact"] = result.get("declined_artifact") or decl
            except (OSError, ValueError):
                pass
        else:
            page_status[det] = "absent"
    result["page_status"] = page_status
    if page_reasons:
        result["page_reasons"] = page_reasons

    pcode = p.returncode
    ok_dets = [d for d, s in page_status.items() if s == "ok"]
    if ok_dets:
        result["status"] = "ok"
    elif pcode == 3 or any(s == "declined" for s in page_status.values()):
        result["status"] = "declined"
        for d in ("alt", "med"):
            if d in page_reasons:
                result["decline_reason"] = page_reasons[d]
                break
    else:
        result["status"] = "error"
        result["error"] = (result["error"]
                           or "driver exit=%s; see %s" % (pcode, log_file))
    # per-stage timing (driver writes <out_dir>/timing_p<nn>.json)
    timing_path = os.path.join(out_dir, "timing_p%02d.json" % int(planet))
    if os.path.isfile(timing_path):
        try:
            with open(timing_path) as _tf:
                result["timing"] = json.load(_tf)
        except (OSError, ValueError):
            pass
    return result


# ----------------------------------------------------------------------------
#  Orchestration
# ----------------------------------------------------------------------------
def group_tasks(rows: List[TceRow], workdir: str, cache_dir: str, label: str,
                fits_dirs: Sequence[str], xml_dirs: Sequence[str],
                local_only: bool, retries: int, timeout_s: float,
                sectors_override: Optional[Tuple[int, ...]],
                config_path: Optional[str] = None,
                use_latest_dv: bool = False,
                nproc: int = 1,
                resume: bool = False) -> List[Dict]:
    """Collapse the CSV rows into one task per (target, run, planet, mode).

    Parameters
    ----------
    rows : list of TceRow
        Parsed CSV rows.
    workdir : str
        Root output directory (a folder per target/run/mode is created).
    cache_dir : str
        MAST product cache root.
    label : str
        Optional page label template (``%T``=tic, ``%P``=planet,
        ``%S``=run label, ``%M``=mode).
    fits_dirs : sequence of str
        User-supplied DV-TCE FITS directories (forwarded to the worker).
    xml_dirs : sequence of str
        User-supplied DV-XML directories (forwarded to the worker).
    local_only : bool
        Never download (passed to the worker).
    retries : int
        Download retries per product (passed to the worker).
    timeout_s : float
        Per-job wall timeout (passed to the worker).
    sectors_override : tuple of int or None
        CLI ``--sectors`` value, applied to tasks without a CSV ``sectors``.
    config_path : str or None
        CLI ``--config`` value, forwarded to every job's driver invocation.
    use_latest_dv : bool
        F2: when True and the local seed DV XML's dvnum is OLDER than the
        portal's newest reprocessing of that run, the job UPGRADES to the
        portal product (default False: the user's product wins + a
        ``dvnum-stale`` note is recorded).
    nproc : int
        Number of pool workers (passed to each task so F9 can size the
        driver's BLAS/OMP thread cap = floor((cores x 0.9) / nproc)).
    resume : bool
        When True, a task whose outputs are already complete on disk (both
        detrends settled: a page or a per-page decline record each) is
        re-derived from disk and NOT re-run; incomplete tasks still run.

    Returns
    -------
    list of dict
        One JSON-serialisable task dict per unique (tic, run, planet, mode).
    """
    tasks: List[Dict] = []
    seen = set()
    for r in rows:
        k = (r.tic16, r.run_start, r.run_end, r.planet, r.mode)
        if k in seen:
            continue                      # de-duplicate identical tasks
        seen.add(k)
        sectors = r.sectors if r.sectors is not None else sectors_override
        lab = label
        if lab:
            lab = (lab.replace("%T", str(int(r.tic16)))
                   .replace("%P", str(r.planet))
                   .replace("%S", r.run_label)
                   .replace("%M", r.mode))
        tasks.append({
            "tic": str(int(r.tic16)), "planet": r.planet,
            "run_start": r.run_start, "run_end": r.run_end,
            "run_label": r.run_label, "mode": r.mode,
            "sectors": (list(sectors) if sectors else None),
            "cache_dir": cache_dir,
            "fits_dirs": list(fits_dirs or []),
            "xml_dirs": list(xml_dirs or []),
            "workdir": workdir, "label": lab or "",
            "local_only": bool(local_only), "retries": int(retries),
            "timeout_s": float(timeout_s),
            "config_path": config_path,
            "use_latest_dv": bool(use_latest_dv),
            "nproc": max(1, int(nproc)),
            "resume": bool(resume),
        })
    return tasks


def _git_meta() -> Dict[str, str]:
    """Best-effort git identity for the run manifest (``unknown`` when the tree
    is off-grid or git is unavailable)."""
    info: Dict[str, str] = {"commit": "unknown", "branch": "unknown", "dirty": "unknown"}
    def _run(*c: str) -> str:
        try:
            p = subprocess.run(list(c), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True, timeout=15)
            return p.stdout.strip()
        except Exception:      # noqa: BLE001 - off-grid / no git: keep 'unknown'
            return ""
    head = _run("git", "rev-parse", "HEAD")
    if head:
        info["commit"] = head[:12]
        info["branch"] = _run("git", "branch", "--show-current") or "detached"
        info["dirty"] = "yes" if _run("git", "status", "--porcelain") else "no"
    return info


def _timing_stats(wall: Sequence[float]) -> Dict[str, Any]:
    """Aggregate the per-job wall-clock durations (``wall_s``) into a compact
    distribution for the run manifest."""
    vals = [w for w in (wall or []) if isinstance(w, (int, float))]
    if not vals:
        return {}
    vals = sorted(vals)
    return {
        "n_jobs": len(vals),
        "sum_job_wall_s": round(sum(vals), 3),
        "min_s": round(vals[0], 3),
        "max_s": round(vals[-1], 3),
        "mean_s": round(statistics.mean(vals), 3),
        "median_s": round(statistics.median(vals), 3),
    }


def _run_meta(results: Sequence[Dict], start_wall: float, end_wall: float,
              started_iso: str, ended_iso: str,
              args: "argparse.Namespace") -> Dict[str, Any]:
    """Build the run-level manifest and copy the effective config into the run
    directory; return a JSON-serialisable ``summary.json['run']`` block.

    Captures: wall-clock start/end + duration, host/python/cwd, the full set of
    CLI inputs, the resolved configuration (``overrides_from_defaults`` + a
    ``run.config.yaml`` snapshot written into the workdir), the success/failure
    tally + page count + per-mode breakdown, the per-job timing distribution, and
    best-effort git identity.
    """
    workdir = os.path.abspath(args.workdir)

    # -- run-level invocation (CLI inputs) -- one dict, reused both in the
    # run.config.yaml provenance block (_meta.inputs) and summary.json[run].
    inputs: Dict[str, Any] = {
        "csv": os.path.abspath(args.csv),
        "workdir": workdir,
        "nproc": args.nproc,
        "cache_dir": os.path.abspath(args.cache_dir),
        "mode": args.mode,
        "sectors_override": args.sectors,
        "local_only": args.local_only,
        "retries": args.retries,
        "timeout_s": args.timeout_s,
        "fits_dirs": [os.path.abspath(d) for d in args.fits_dir],
        "xml_dirs": [os.path.abspath(d) for d in args.xml_dir],
        "label": args.label,
        "config": os.path.abspath(args.config) if args.config else None,
    }

    # -- the effective configuration (defaults + any --config overrides) --
    cfg_source = os.path.abspath(args.config) if args.config \
        else "bundled defaults (inhouse/config.yaml)"
    cfg_info: Dict[str, Any] = {
        "source": cfg_source,
        "overrides_from_defaults": None,
        "snapshot": "run.config.yaml",
    }
    try:
        resolved = config.load_config(args.config)
        cfg_info["overrides_from_defaults"] = config.overrides_count(resolved)
        config.snapshot_config(
            resolved, os.path.join(workdir, "run.config.yaml"),
            meta={"generated_utc": started_iso, "source": cfg_source,
                  "overrides_from_defaults": cfg_info["overrides_from_defaults"],
                  "git": _git_meta(),
                  "inputs": inputs})
    except Exception as e:      # noqa: BLE001 - manifest is still written
        cfg_info["snapshot"] = None
        cfg_info["error"] = "%s: %s" % (type(e).__name__, e)

    n_ok = sum(1 for r in results if r.get("status") == "ok")
    n_declined = sum(1 for r in results if r.get("status") == "declined")
    n_error = sum(1 for r in results
                 if r.get("status") not in ("ok", "declined"))
    modes: Dict[str, int] = {}
    for r in results:
        modes[r.get("mode", "-")] = modes.get(r.get("mode", "-"), 0) + 1

    return {
        "started_utc": started_iso,
        "ended_utc": ended_iso,
        "duration_wall_s": round(end_wall - start_wall, 3),
        "python": sys.version.split()[0],
        "host": socket.gethostname(),
        "cwd": os.getcwd(),
        "inputs": inputs,
        "config": cfg_info,
        "tally": {
            "n_tasks": len(results),
            "n_ok": n_ok,
            "n_declined": n_declined,
            "n_error": n_error,
            "n_failed": n_error,      # back-compat alias -- hard failures only
            "n_pages": sum(len(r.get("pages", [])) for r in results),
            "modes": modes,
        },
        "timing": _timing_stats([r.get("wall_s", 0.0) for r in results]),
        "git": _git_meta(),
    }


def _run_header_lines(run_meta: Optional[Dict]) -> List[str]:
    """Render the run manifest (``summary.json['run']``) as ``#``-comment lines
    so ``modshift_stats.csv`` is also self-documenting on handoff (both main
    products carry the run's timing / tally / config / identity)."""
    if not run_meta:
        return []
    inputs = run_meta.get("inputs", {}) or {}
    cfg = run_meta.get("config", {}) or {}
    tally = run_meta.get("tally", {}) or {}
    tally_s = " ".join("%s=%s" % (k, tally.get(k))
                       for k in ("n_tasks", "n_ok", "n_failed", "n_pages"))
    return [
        "# ----- run manifest (mirror of summary.json[\"run\"]) ------------------",
        "# run_started_utc      : %s" % run_meta.get("started_utc"),
        "# run_ended_utc        : %s" % run_meta.get("ended_utc"),
        "# run_duration_wall_s  : %s" % run_meta.get("duration_wall_s"),
        "# run_host             : %s" % run_meta.get("host"),
        "# run_python           : %s" % run_meta.get("python"),
        "# run_workdir          : %s" % inputs.get("workdir"),
        "# run_nproc            : %s" % inputs.get("nproc"),
        "# run_cache_dir        : %s" % inputs.get("cache_dir"),
        "# run_local_only       : %s" % inputs.get("local_only"),
        "# run_config_source    : %s" % cfg.get("source"),
        "# run_config_overrides : %s knob(s) != defaults"
        % cfg.get("overrides_from_defaults"),
        "# run_config_snapshot  : %s" % cfg.get("snapshot"),
        "# run_tally            : %s" % tally_s,
        "# ----------------------- end run manifest -----------------------------",
    ]


def _summarise(results: Sequence[Dict], path: str,
               run_meta: Optional[Dict] = None) -> None:
    """Write a ``summary.json`` with the full batch results (+ the optional
    run-level manifest under the ``run`` key).

    Parameters
    ----------
    results : sequence of dict
        ``run_one_page`` outputs (in any order; sorted for stable output).
    path : str
        Destination path of the summary file.
    run_meta : dict or None
        The run-level manifest (start/end, duration, tally, inputs, config,
        git) built by ``_run_meta``; stored under the ``"run"`` key when given.
    """
    ordered = sorted(results, key=lambda r: (r["tic"], r["run"], r["planet"],
                                             r.get("mode", "")))
    n_ok = sum(1 for r in ordered if r["status"] == "ok")
    n_declined = sum(1 for r in ordered if r["status"] == "declined")
    n_error = sum(1 for r in ordered if r["status"] not in ("ok", "declined"))
    # The run-level manifest goes FIRST so the run's identity/timing/config are
    # the first thing you see; the per-job results follow.
    payload: Dict[str, Any] = {}
    if run_meta is not None:
        payload["run"] = run_meta
    payload["n_tasks"] = len(ordered)
    payload["n_ok"] = n_ok
    payload["n_declined"] = n_declined
    payload["n_error"] = n_error
    payload["results"] = ordered
    with open(path, "w") as fh:
        json.dump(payload, fh, indent=2)


def _report_one(i: int, n: int, r: Dict) -> None:
    """Print a one-line progress report for a finished job.

    Parameters
    ----------
    i, n : int
        Current job index and total.
    r : dict
        A ``run_one_page`` result dict.
    """
    tag = {"ok": "ok  ", "declined": "DECL"}.get(r["status"], "FAIL")
    pages = ", ".join(os.path.basename(x) for x in r["pages"]) or "-"
    err = (r.get("error") or "")[:80]
    # resumed jobs (--resume) carry wall_s=None: no wall time to print.
    ws = r.get("wall_s")
    ws_s = "%-7.1f" % ws if isinstance(ws, (int, float)) and not isinstance(ws, bool) \
                       else "-       "
    print("[%d/%d] %s TIC%-16s p%-2s S%-6s %-4s %s  %s %s"
          % (i, n, tag, r["tic"], r["planet"], r["run"], r.get("mode", "-"),
             ws_s, pages, err))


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
                    "(CSV), in parallel, one job per (target, sector-run, planet, mode).")
    ap.add_argument("--csv", required=True,
                    help="TCE list CSV (uid,target_id,sector_run,mode[,planet,sectors])")
    ap.add_argument("--mode", default=None,
                    help="data mode '2min' or 'ffi' when the CSV lacks a mode column")
    ap.add_argument("--workdir", default="tec_out",
                    help="root output folder (one folder per target/sector-run/mode)")
    ap.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR,
                    help="MAST product cache directory (optional; a shared, "
                         "git-ignored disk artifact).  Defaults to "
                         "%s -- the repo-root-anchored absolute path.  Point it "
                         "at a shared location to reuse downloaded SPOC "
                         "products across runs/machines." % DEFAULT_CACHE_DIR)
    ap.add_argument("--nproc", type=int, default=max(1, min(4, os.cpu_count() or 1)),
                    help="parallel workers")
    ap.add_argument("--fits-dir", action="append", default=[], metavar="DIR",
                    help="directory containing the DV-TCE FITS files "
                         "(repeatable; searched before MAST)")
    ap.add_argument("--xml-dir", action="append", default=[], metavar="DIR",
                    help="directory containing the DV XML files "
                         "(repeatable; searched before MAST)")
    ap.add_argument("--sectors", default=None,
                    help="comma list of federated data sectors (e.g. S55,S75,S82); "
                         "overrides the DV-XML sectorsObserved default")
    ap.add_argument("--label", default=None,
                    help="page label; supports %%T (tic), %%P (planet), %%S (run)")
    ap.add_argument("--config", default=None,
                    help="tunable-parameter config YAML forwarded to every job "
                         "(default: the driver's bundled inhouse/config.yaml; "
                         "the effective config is copied next to each page as "
                         "<stem>.config.yaml and embedded in the .stats.json)")
    ap.add_argument("--local-only", action="store_true",
                    help="never download; use only the user dirs / cache")
    ap.add_argument("--use-latest-dv-products", action="store_true",
                    dest="use_latest_dv",
                    help="F2: when the local seed DV XML's dvnum is OLDER than "
                         "the portal's newest reprocessing of that run, upgrade "
                         "to the portal product (default: keep the user's "
                         "product and record a dvnum-stale note)")
    ap.add_argument("--retries", type=int, default=2, help="per-product download retries")
    ap.add_argument("--timeout-s", type=float, default=1800.0, help="per-job wall timeout (s)")
    ap.add_argument("--timing", action="store_true",
                    help="report per-stage timings (conditioning / trapezoid fit / "
                         "page render) in the summary.json and a final timing table")
    ap.add_argument("--dry-run", action="store_true",
                    help="parse + group + print the plan; run nothing")
    ap.add_argument("--resume", action="store_true",
                    help="resume an (interrupted) batch: a job whose outputs"
                         " are already complete on disk (both detrends settled:"
                         " a page or a per-page decline record each) is re-derived"
                         " and NOT re-run; incomplete jobs still run. Same --csv"
                         " and --workdir as the original launch.")
    args = ap.parse_args(argv)

    # Resolve every root path argument to an ABSOLUTE path.  Rationale: the
    # per-job driver is spawned with `cwd=CODE_DIR` (see run_one_page), so any
    # CWD-relative product path handed to it (the seed DV XML, the DV-TCE
    # FITS, the LC fallback, --config) would be opened relative to inhouse/
    # even when the launch directory was the repo root -- surfacing as a
    # spurious FileNotFoundError for a file that "is there".  Anchoring the
    # roots to absolute paths makes the resolved product paths absolute and
    # therefore immune to the driver's working directory.  (The defaults for
    # --cache-dir/--workdir are already absolute; this also normalises any
    # relative values the user supplies.)
    args.csv = os.path.abspath(args.csv)
    args.workdir = os.path.abspath(args.workdir)
    args.cache_dir = os.path.abspath(args.cache_dir)
    if args.config:
        args.config = os.path.abspath(args.config)
    args.fits_dir = [os.path.abspath(d) for d in args.fits_dir]
    args.xml_dir = [os.path.abspath(d) for d in args.xml_dir]

    try:
        rows = parse_csv(args.csv, default_mode=args.mode)
    except ValueError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2

    sectors_override: Optional[Tuple[int, ...]] = None
    if args.sectors:
        try:
            sectors_override = tuple(_parse_sector(x) for x in
                                     re.split(r"[,\s]+", args.sectors) if x)
        except ValueError as e:
            print("error: --sectors: %s" % e, file=sys.stderr)
            return 2

    if args.config and not os.path.isfile(args.config):
        print("error: --config %s does not exist" % args.config, file=sys.stderr)
        return 2
    tasks = group_tasks(rows, args.workdir, args.cache_dir, args.label or "",
                        args.fits_dir, args.xml_dir,
                        args.local_only, args.retries, args.timeout_s, sectors_override,
                        config_path=args.config,
                        use_latest_dv=args.use_latest_dv,
                        nproc=args.nproc,
                        resume=args.resume)

    if args.dry_run:
        print("PLAN: %d job(s) from %d row(s); nproc=%d" % (len(tasks), len(rows), args.nproc))
        for t in sorted(tasks, key=lambda x: (x["tic"], x["run_label"], x["planet"],
                                              x.get("mode", ""))):
            print("  TIC%-16s  pn=%-2s  S%-6s  %-4s  data-sectors=%s"
                  % (t["tic"], t["planet"], t["run_label"], t.get("mode", "-"),
                     t["sectors"] or "DV-XML sectorsObserved (run %d-%d)"
                     % (t["run_start"], t["run_end"])))
            print("      -> %s" % os.path.join(args.workdir, TARGETS_SUBDIR,
                                   "%s_S%s_%s" % (t["tic"].zfill(16),
                                                 t["run_label"], t["mode"])))
        return 0

    os.makedirs(args.workdir, exist_ok=True)
    results: List[Dict] = []
    run_start_wall = time.time()
    started_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print("Running %d job(s) with %d worker(s) ..." % (len(tasks), args.nproc))
    def _worker_error(t: Dict, e: BaseException) -> Dict:
        """F10: a worker-EXTERNAL exception (one that run_one_page itself did
        not catch, e.g. os.makedirs on a broken filesystem) becomes a per-job
        ERROR result -- the batch keeps going and still writes its summary for
        every finished job, instead of aborting with nothing."""
        return {
            "tic": t.get("tic"), "planet": t.get("planet"),
            "run": t.get("run_label"), "mode": t.get("mode"),
            "status": "error", "out_dir": t.get("workdir"), "pages": [],
            "wall_s": 0.0,
            "error": "worker exception (F10): %s: %s"
                     % (type(e).__name__, str(e)[:300]),
        }

    if args.nproc <= 1:
        for k, t in enumerate(tasks, 1):
            try:
                r = run_one_page(t)
            except Exception as e:      # noqa: BLE001 - F10: keep the batch alive
                r = _worker_error(t, e)
            results.append(r)
            _report_one(k, len(tasks), r)
    else:
        with ProcessPoolExecutor(max_workers=args.nproc) as ex:
            futs = list(enumerate([ex.submit(run_one_page, t) for t in tasks], 1))
            for i, fut in futs:
                try:
                    r = fut.result()
                except Exception as e:      # noqa: BLE001 - F10: keep the batch alive
                    r = _worker_error(tasks[i - 1], e)
                results.append(r)
                _report_one(i, len(tasks), r)

    run_end_wall = time.time()
    ended_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run_meta = _run_meta(results, run_start_wall, run_end_wall,
                         started_iso, ended_iso, args)
    _summarise(results, os.path.join(args.workdir, "summary.json"), run_meta)
    # Human-readable companion to summary.json (setup / tally / timing /
    # failure categories / the triage rows) + the complete one-row-per-TCE
    # listing jobs.csv.  Non-fatal: the JSON + pages are the authoritative
    # record, exactly like the stats CSV below.
    report_path = None
    jobs_csv_path = None
    try:
        report_path = modshift_run_report.write_run_report(
            args.workdir, results, run_meta)
        jobs_csv_path = modshift_run_report.write_jobs_csv(
            args.workdir, results, run_meta)
    except Exception as e:      # noqa: BLE001 - report is a convenience output
        print("warning: run report write failed (summary.md / jobs.csv): %s"
              % e, file=sys.stderr)
    n_ok = sum(1 for r in results if r["status"] == "ok")
    n_declined = sum(1 for r in results if r["status"] == "declined")
    n_error = sum(1 for r in results if r["status"] not in ("ok", "declined"))
    print("\n%d/%d job(s) ok, %d declined, %d error(s). Summary: %s"
          % (n_ok, len(results), n_declined, n_error,
             os.path.join(args.workdir, "summary.json")))
    if report_path:
        print("  Human-readable report: %s" % report_path)
    if jobs_csv_path:
        print("  Complete per-TCE listing: %s" % jobs_csv_path)
    print("  run took %.1f s (started %s, ended %s, host %s)"
          % (run_end_wall - run_start_wall, started_iso, ended_iso,
             run_meta["host"]))
    if run_meta["config"].get("snapshot"):
        print("  effective config: %s  [source: %s; %s knob(s) != defaults]"
              % (os.path.join(args.workdir, run_meta["config"]["snapshot"]),
                 run_meta["config"]["source"],
                 run_meta["config"].get("overrides_from_defaults") or 0))
    # Batch statistics CSV (one row per TCE: identity + inputs + the 15
    # top-of-page statistics for BOTH pages (alt_*/med_*) + a failures
    # column naming each failing test with its page (e.g. TAT-ALT_TAT-MED);
    # documented header).  A failure here is non-fatal:
    # the pages and summary are the records.
    stats_csv = os.path.join(args.workdir, "modshift_stats.csv")
    try:
        _, n_rows = modshift_stats_csv.write_stats_csv(
            results, stats_csv, extra_header=_run_header_lines(run_meta))
        print("Stats CSV (%d row(s)): %s" % (n_rows, stats_csv))
    except Exception as e:      # noqa: BLE001 - CSV is a convenience output
        print("warning: stats CSV write failed: %s" % e, file=sys.stderr)
    if args.timing:
        print("\n" + _timing_report(args.workdir, results))
    return 0 if n_error == 0 else 1


# ----------------------------------------------------------------------------
#  Timing report
# ----------------------------------------------------------------------------
# Canonical order of the per-stage keys the driver writes into timing_p<nn>.json,
# in the order they execute (per page pair).
_TIMING_STAGE_ORDER = (
    "conditioning",
    "fit_alt", "page_alt",
    "fit_med", "page_med",
)


def _timing_report(workdir: str, results: Sequence[Dict]) -> str:
    """Build a human-readable per-stage timing table across the batch.

    The driver records (in ``timing_p<nn>.json``) the wall time of each stage it
    runs.  This aggregates those across the batch so the user can see which
    part of the pipeline is the cost centre (the trapezoid fit, the page
    render, the conditioning, or interpreter overhead).

    Parameters
    ----------
    workdir : str
        The batch output directory (used for the summary.json path).
    results : sequence of dict
        The per-job result dicts (each may carry a ``timing`` block).

    Returns
    -------
    str
        A multi-line report string.
    """
    lines = ["Per-stage timing (driver wall time; s)"]
    lines.append("=" * 78)

    # collect per-job timings
    jobs = [r for r in results if r.get("timing")]
    if not jobs:
        lines.append("(no per-stage timings captured; run with --timing or")
        lines.append(" check each job's out_dir/timing_p<nn>.json)")
        lines.append("=" * 78)
        return "\n".join(lines)

    # aggregate each stage across jobs
    stages: Dict[str, List[float]] = {k: [] for k in _TIMING_STAGE_ORDER}
    totals: List[float] = []
    for j in jobs:
        st = j["timing"].get("stages") or {}
        for k in _TIMING_STAGE_ORDER:
            if k in st and isinstance(st[k], (int, float)):
                stages[k].append(float(st[k]))
        if "total_s" in j["timing"]:
            totals.append(float(j["timing"]["total_s"]))

    def _row(name: str, vals: Sequence[float]) -> Optional[Dict[str, float]]:
        """Min/median/mean/max/sum summary row for a timing stage; None if empty."""
        if not vals:
            return None
        return {
            "name": name,
            "n": len(vals),
            "min": min(vals),
            "median": statistics.median(vals),
            "mean": statistics.mean(vals),
            "max": max(vals),
            "sum": sum(vals),
        }

    stage_rows = []
    for k in _TIMING_STAGE_ORDER:
        r = _row(k, stages.get(k) or [])
        if r:
            stage_rows.append(r)
    total_row = _row("TOTAL (sum of stages)", totals)

    if stage_rows:
        # print as a table, ordered by mean descending
        stage_rows.sort(key=lambda r: -r["mean"])
        col = "%-22s %5s %8s %8s %8s %8s %10s"
        hdr = col % ("stage", "n", "min", "median", "mean", "max", "sum")
        lines.append(hdr)
        lines.append("-" * len(hdr))
        for r in stage_rows:
            lines.append(col % (r["name"], r["n"],
                                "%.2f" % r["min"], "%.2f" % r["median"],
                                "%.2f" % r["mean"], "%.2f" % r["max"],
                                "%.1f" % r["sum"]))
        if total_row:
            lines.append(col % ("TOTAL", total_row["n"],
                                "%.2f" % total_row["min"], "%.2f" % total_row["median"],
                                "%.2f" % total_row["mean"], "%.2f" % total_row["max"],
                                "%.1f" % total_row["sum"]))
    lines.append("=" * 78)

    # also print the per-job wall_s (subprocess) for reference
    walls = [r["wall_s"] for r in results if r.get("wall_s") is not None]
    if walls:
        lines.append("Subprocess wall_s (end-to-end driver, includes interpreter):")
        lines.append("  min=%.2fs  median=%.2fs  mean=%.2fs  max=%.2fs  sum=%.1fs  n=%d"
                     % (min(walls), statistics.median(walls), statistics.mean(walls),
                        max(walls), sum(walls), len(walls)))
    lines.append("")
    lines.append("Full per-job per-stage timings: %s" % os.path.join(workdir, "summary.json"))
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
