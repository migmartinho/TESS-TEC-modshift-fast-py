#!/usr/bin/env python3
"""
tec_wrapper.py -- run the standalone TEC modshift page across a list of TCEs.

Reads a CSV of TCEs (one row per TCE) and, for each distinct
(target, sector-run) job, selects the DV-XML ephemeris seed of *that run*,
decides the set of sectors to federate (the target's `sectorsObserved` from
that DV XML by default, or an explicit user-provided sector list), resolves
the per-sector SPOC DV-TCE FITS products (from user-supplied directories,
then MAST), and runs the page engine (``modshift_tess.py`` ->
``modshift_page.py``) to produce the two TEC pages (``_med`` / ``_alt``) plus
their machine-readable ``.stats.json``.

Jobs are split across separate OS processes
(``concurrent.futures.ProcessPoolExecutor``), one per
(target, sector-run, planet), so many TCEs run in parallel without the GIL.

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
   are matched by TIC id + sector token in the filename, any naming scheme;
2. the MAST product cache (``--cache-dir`` / ``_mastrace_cache``);
3. a live MAST download (astroquery), with retries.

With ``--local-only`` only step 1 (and the cache) is used.

Examples
--------
.. code-block:: bash

    # two TCEs, 2 parallel workers; defaults: DV-XML sectorsObserved:
    python tec_wrapper.py --csv tce_list.csv --workdir /tmp/tec_out --nproc 2

    # explicit user directories (ExoMiner/TEC layout) and no network:
    python tec_wrapper.py --csv tce_list.csv --nproc 4 \\
        --xml-dir /data/dvxml --fits-dir /data/tess_phot --local-only

    # override the sectors used as data for every job:
    python tec_wrapper.py --csv tce_list.csv --sectors S55,S75,S82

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
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

# The page engine driver lives next to this file.
CODE_DIR = str(Path(__file__).resolve().parent)
DRIVER = str(Path(CODE_DIR) / "modshift_tess.py")
PYTHON = sys.executable


# ----------------------------------------------------------------------------
#  Data model
# ----------------------------------------------------------------------------
@dataclasses.dataclass
class TceRow:
    """One row of the TCE list: a TCE (target, planet, sector-run range)."""

    uid: str
    tic16: str                        # 16-digit zero-padded TIC (MAST style)
    planet: int                       # planet number (1-based)
    run_start: int                    # run range start sector (<= run_end)
    run_end: int                      # run range end sector
    sectors: Optional[Tuple[int, ...]]  # explicit data sectors, or None = default
    source_line: int                  # 1-based CSV line (for diagnostics)

    @property
    def run_label(self) -> str:
        """The run label used in folder/page names (``75`` or ``55-82``)."""
        return str(self.run_start) if self.run_start == self.run_end \
            else "%d-%d" % (self.run_start, self.run_end)

    @property
    def key(self) -> Tuple[str, int, int]:
        """Grouping key: (target, run start, run end)."""
        return (self.tic16, self.run_start, self.run_end)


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


def parse_csv(path: str, default_sectors: Optional[Tuple[int, ...]] = None
              ) -> List[TceRow]:
    """Read and validate the TCE list CSV into ``TceRow`` records.

    Parameters
    ----------
    path : str
        Path to the CSV (header row required; see the module docstring for
        the columns).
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
                    "line %d: unparseable uid %r (want <tic>-<planet>_S<start>[-end])"
                    % (i, uid))
            uid_tic, uid_pn, uid_run = parsed
            try:
                col_run = parse_sector_run(sector_run)
            except ValueError as e:
                raise ValueError("line %d: %s" % (i, e))

            tic = str(int(target))                    # the target_id column wins
            if uid_tic != int(tic):
                raise ValueError("line %d: uid tic %d != target_id %s" % (i, uid_tic, tic))
            if col_run != uid_run:
                raise ValueError(
                    "line %d: uid run %d-%d != sector_run %d-%d"
                    % (i, uid_run[0], uid_run[1], col_run[0], col_run[1]))

            planet = int((raw.get("planet") or "").strip() or uid_pn)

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
                sectors=sectors, source_line=i,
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
    """Extract the sector numbers embedded in a filename.

    Sector tokens are 1-4 digit runs (optionally ``s``-prefixed) that are
    not part of a longer digit run (so the TIC itself never matches).

    Parameters
    ----------
    name : str
        A filename.

    Returns
    -------
    set of int
        Candidate sector numbers (1-600, TESS sector range).
    """
    out = set()
    for m in _SEC_RE.finditer(name):
        v = int(m.group(1))
        if 1 <= v <= 600:
            out.add(v)
    return out


def find_file_in_dirs(dirs: Sequence[str], tic16: str, sector: int,
                      exts: Sequence[str], prefer: Optional[str] = None
                      ) -> Optional[str]:
    """Find the first file in ``dirs`` matching tic + sector + extensions.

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

    Returns
    -------
    str or None
        The first matching absolute path, or None.
    """
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        try:
            entries = sorted(os.listdir(d))
        except OSError:
            continue
        hits = []
        for n in entries:
            low = n.lower()
            if not low.endswith(tuple(e.lower() for e in exts)):
                continue
            if not _name_matches_target(low, tic16):
                continue
            if sector not in _name_sectors(low):
                continue
            hits.append(os.path.join(d, n))
        if not hits:
            continue
        if prefer:
            pref = [h for h in hits if prefer.lower() in os.path.basename(h).lower()]
            if pref:
                hits = pref
        return sorted(hits)[0]
    return None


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
    """Decode the DV XML root ``sectorsObserved`` bitmask into sectors.

    SPOC stores the sectors the target was observed (for this product) as a
    bit string of 0/1, bit ``i`` (from the right) = sector ``i``.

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
    n = int(sb, 2)
    return [i for i in range(n.bit_length()) if (n >> i) & 1]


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


def fetch_products(tic: str, sectors: Sequence[int], cache_dir: str,
                   fits_dirs: Sequence[str] = (),
                   xml_dir: Optional[str] = None,
                   local_only: bool = False, retries: int = 2
                   ) -> Tuple[List[str], str]:
    """Resolve the per-sector DV-TCE FITS files + one DV-XML for the target.

    Per file: user directories first, then the MAST cache, then a live MAST
    download (skipped for ``local_only``).

    Parameters
    ----------
    tic : str
        TIC id (padded or not).
    sectors : sequence of int
        Sectors to federate (each should yield one ``…dvt.fits``/``…vt.fits``).
    cache_dir : str
        MAST cache directory (created if absent).
    fits_dirs : sequence of str
        User-supplied FITS directories (searched before MAST).
    xml_dir : str or None
        User-supplied DV-XML directory (searched before MAST).
    local_only : bool
        If True, never touch the network; missing files raise.
    retries : int
        Retry attempts per product on download failure.

    Returns
    -------
    (list of fits paths, xml path)
    """
    os.makedirs(cache_dir, exist_ok=True)
    tic16 = _pad_tic(tic)

    def _mast_obs():
        from astroquery.mast import Observations
        return Observations.query_criteria(target_name=tic16)

    def _dl(uri: str, dest: str, tries: int) -> None:
        """Download with retries + linear backoff; raise if all attempts fail."""
        last = None
        from astroquery.mast import Observations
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
    for s in sectors:
        got = find_file_in_dirs(list(fits_dirs), tic16, s, (".fits",), prefer="dvt.fits")
        if got is None:
            got = find_file_in_dirs([cache_dir], tic16, s, (".fits",), prefer="dvt.fits")
        if got is None and not local_only:
            obs = _mast_obs()
            tag = "s%04d" % s
            for wanted in ("dvt.fits", "vt.fits"):
                hit = _product_uri(obs, tag, wanted)
                if hit:
                    uri, base = hit
                    dest = os.path.join(cache_dir, base)
                    if not os.path.exists(dest):
                        _dl(uri, dest, retries)
                    got = dest
                    break
        if got is None:
            raise RuntimeError(
                "no FITS product for TIC %s sector %d (checked %d dir(s), cache%s)"
                % (tic, s, len(list(fits_dirs) + [cache_dir]),
                   ", no MAST (local-only)" if local_only else ""))
        fits.append(got)

    # DV XML: the caller already resolved the run's seed XML when possible;
    # as a fallback pick any sector's dvr.xml (first sector wins).
    for s in sectors:
        got = (find_file_in_dirs([xml_dir] if xml_dir else [], tic16, s, (".xml",))
               or find_file_in_dirs([cache_dir], tic16, s, (".xml",)))
        if got:
            return fits, got
    if not local_only:
        obs = _mast_obs()
        for s in sectors:
            hit = _product_uri(obs, "s%04d" % s, "dvr.xml")
            if hit:
                uri, base = hit
                dest = os.path.join(cache_dir, base)
                if not os.path.exists(dest):
                    _dl(uri, dest, retries)
                return fits, dest
    raise RuntimeError("no DV-XML product found for TIC %s" % tic)


def resolve_seed_xml(tic: str, planet: int, run_start: int, run_end: int,
                     xml_dirs: Sequence[str], cache_dir: str,
                     local_only: bool = False
                     ) -> Tuple[Optional[str], List[int]]:
    """Resolve the DV-XML seed of the run + its observed-sector list.

    Scans the run's sectors most-recent-first; the first XML (user dirs,
    then MAST cache, then a live MAST download) that carries the TCE record
    for ``planet`` is the run's XML.  Its root ``sectorsObserved`` list is
    returned alongside (possibly empty for legacy files).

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

    Returns
    -------
    (xml path or None, list of int)
    """
    tic16 = _pad_tic(tic)
    for s in range(run_end, run_start - 1, -1):
        got = find_file_in_dirs(xml_dirs, tic16, s, (".xml",))
        if got is None:
            got = find_file_in_dirs([cache_dir], tic16, s, (".xml",))
        if got is None and not local_only:
            got = _mast_xml(tic16, s, cache_dir)
        if got is None:
            continue
        if xml_has_planet(got, planet):
            return got, xml_observed_sectors(got)
    return None, []


def _mast_xml(tic16: str, sector: int, cache_dir: str) -> Optional[str]:
    """Download one sector's ``…dvr.xml`` from MAST into the cache.

    Parameters
    ----------
    tic16 : str
        The 16-digit zero-padded TIC.
    sector : int
        The sector.
    cache_dir : str
        Cache directory (created if absent).

    Returns
    -------
    str or None
        The local path, or None if the product cannot be found/downloaded.
    """
    try:
        from astroquery.mast import Observations
        obs = Observations.query_criteria(target_name=tic16)
        hit = _product_uri(obs, "s%04d" % sector, "dvr.xml")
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
                     out_stem: str) -> List[str]:
    """Assemble the ``modshift_tess.py`` command for one page pair.

    Parameters
    ----------
    tic : str
        16-digit zero-padded TIC.
    planet : int
        Planet number within the DV XML.
    run_label : str
        The run label (``75`` or ``55-82``), used in the ``-o`` stem so the
        page filename follows ``modshift_<tic>_<pn>_S<run>_<detrend>.pdf``.
    fits : sequence of str
        The federated DV-TCE FITS files (one per sector).
    xml : str
        The DV-XML ephemeris seed file (the run's XML).
    label : str
        Page header label.
    out_stem : str
        Output path of the ``_alt`` page **including** its ``.pdf``
        extension; the driver auto-writes the ``_med`` sibling.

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
        Keys: ``tic`` (str), ``planet`` (int), ``run_start`` (int),
        ``run_end`` (int), ``run_label`` (str), ``sectors``
        (list[int] or None = DV-XML default), ``cache_dir`` (str),
        ``fits_dirs`` (list[str]), ``xml_dirs`` (list[str]),
        ``workdir`` (str), ``label`` (str), ``local_only`` (bool),
        ``retries`` (int), ``timeout_s`` (float).

    Returns
    -------
    dict
        ``{"tic","planet","run","status","out_dir","pages","wall_s",
        "exit_code","error"}`` with ``status`` ``"ok"`` or ``"error"``.
    """
    tic = task["tic"]
    tic16 = _pad_tic(tic)
    planet = int(task["planet"])
    run_start, run_end = int(task["run_start"]), int(task["run_end"])
    run_label = task["run_label"]
    cache_dir = task["cache_dir"]
    fits_dirs = list(task.get("fits_dirs") or [])
    xml_dirs = list(task.get("xml_dirs") or [])
    workdir = task["workdir"]
    label = task["label"] or "TIC %s TCE p%d" % (tic, planet)

    out_dir = os.path.join(workdir, "%s_S%s" % (tic16, run_label))
    os.makedirs(out_dir, exist_ok=True)
    log_file = os.path.join(out_dir, "run_S%s_p%d.log" % (run_label, planet))

    result: Dict = {
        "tic": str(int(tic)), "planet": planet, "run": run_label,
        "status": "error", "out_dir": out_dir, "pages": [],
        "wall_s": 0.0, "exit_code": None, "error": None, "log": log_file,
    }

    try:
        # 1) the run's seed XML (most recent sector in the run range that
        #    carries this TCE), plus its observed-sector list (the default
        #    data sectors).
        xml_path, xml_secs = resolve_seed_xml(
            tic, planet, run_start, run_end, xml_dirs, cache_dir,
            local_only=task["local_only"])
        if xml_path is None:
            raise RuntimeError(
                "no DV XML carrying TIC %s planet %d in run sectors %d-%d "
                "(checked %d xml dir(s) + MAST cache%s)"
                % (tic, planet, run_start, run_end, len(xml_dirs),
                   ", no MAST (local-only)" if task["local_only"] else ""))

        # 2) the data sectors: user override > DV XML sectorsObserved (within
        #    the run range) > auto-discover within the run range.
        data_sectors: List[int] = []
        if task["sectors"]:
            data_sectors = sorted(set(int(s) for s in task["sectors"]))
        else:
            in_range = sorted(s for s in set(xml_secs) if run_start <= s <= run_end)
            if in_range:
                data_sectors = in_range
            else:
                avail = _available_sectors_local(tic16, fits_dirs, cache_dir)
                data_sectors = [s for s in avail if run_start <= s <= run_end]
                if not data_sectors and not task["local_only"]:
                    avail = discover_sectors(
                        tic, os.path.join(cache_dir, "tess_phot_%s" % tic16))
                    data_sectors = [s for s in avail
                                    if run_start <= s <= run_end]
        if not data_sectors:
            raise RuntimeError(
                "could not determine the data sectors for TIC %s in run %d-%d "
                "(DV-XML sectorsObserved=%r)" % (tic, run_start, run_end, xml_secs))

        result["sectors"] = data_sectors
        result["seed_xml"] = xml_path

        # 3) per-sector FITS (dvt preferred over vt): user dirs, cache, MAST.
        prod_cache = os.path.join(cache_dir, "tess_phot_%s" % tic16)
        os.makedirs(prod_cache, exist_ok=True)

        def _fits_for(s: int) -> str:
            hit = find_file_in_dirs(fits_dirs, tic16, s, (".fits",), prefer="dvt.fits")
            if hit is None:
                hit = find_file_in_dirs([prod_cache], tic16, s, (".fits",), prefer="dvt.fits")
            if hit is None and not task["local_only"]:
                from astroquery.mast import Observations
                tag = "s%04d" % s
                obs = Observations.query_criteria(target_name=tic16)
                for wanted in ("dvt.fits", "vt.fits"):
                    u = _product_uri(obs, tag, wanted)
                    if u:
                        dest = os.path.join(prod_cache, u[1])
                        if not os.path.exists(dest):
                            Observations.download_file(u[0], local_path=dest,
                                                        cache=True, verbose=False)
                        if os.path.exists(dest):
                            hit = dest
                            break
            if hit is None:
                raise RuntimeError(
                    "no FITS product for TIC %s sector %d "
                    "(checked %d dir(s) + MAST cache%s)"
                    % (tic, s, 1 + len(fits_dirs),
                       ", no MAST (local-only)" if task["local_only"] else ""))
            return hit

        fits = [_fits_for(s) for s in data_sectors]

        stem = os.path.join(out_dir, "modshift_%s_%02d_S%s_alt.pdf"
                            % (tic16, planet, run_label))
        cmd = build_driver_cmd(tic16, planet, run_label, fits, xml_path, label, stem)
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
        cand = os.path.join(out_dir, "modshift_%s_%02d_S%s_%s.pdf"
                            % (tic16, planet, run_label, det))
        if os.path.exists(cand):
            result["pages"].append(cand)
    result["stats"] = {
        det: os.path.join(out_dir, "modshift_%s_%02d_S%s_%s.stats.json"
                          % (tic16, planet, run_label, det))
        for det in ("alt", "med")
        if os.path.exists(os.path.join(out_dir, "modshift_%s_%02d_S%s_%s.stats.json"
                                       % (tic16, planet, run_label, det)))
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
                fits_dirs: Sequence[str], xml_dirs: Sequence[str],
                local_only: bool, retries: int, timeout_s: float,
                sectors_override: Optional[Tuple[int, ...]]
                ) -> List[Dict]:
    """Collapse the CSV rows into one task per (target, run, planet).

    Parameters
    ----------
    rows : list of TceRow
        Parsed CSV rows.
    workdir : str
        Root output directory (a folder per target/run is created).
    cache_dir : str
        MAST product cache root.
    label : str
        Optional page label template (``%T``=tic, ``%P``=planet,
        ``%S``=run label).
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

    Returns
    -------
    list of dict
        One JSON-serialisable task dict per unique (tic, run, planet).
    """
    tasks: List[Dict] = []
    seen = set()
    for r in rows:
        k = (r.tic16, r.run_start, r.run_end, r.planet)
        if k in seen:
            continue                      # de-duplicate identical (tic, run, pn)
        seen.add(k)
        sectors = r.sectors if r.sectors is not None else sectors_override
        lab = label
        if lab:
            lab = (lab.replace("%T", str(int(r.tic16)))
                   .replace("%P", str(r.planet))
                   .replace("%S", r.run_label))
        tasks.append({
            "tic": str(int(r.tic16)), "planet": r.planet,
            "run_start": r.run_start, "run_end": r.run_end,
            "run_label": r.run_label,
            "sectors": (list(sectors) if sectors else None),
            "cache_dir": cache_dir,
            "fits_dirs": list(fits_dirs or []),
            "xml_dirs": list(xml_dirs or []),
            "workdir": workdir, "label": lab or "",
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
    ordered = sorted(results, key=lambda r: (r["tic"], r["run"], r["planet"]))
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
    print("[%d/%d] %s TIC%-16s p%-2s S%-6s  %7.1fs  %s %s"
          % (i, n, tag, r["tic"], r["planet"], r["run"],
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
    ap.add_argument("--local-only", action="store_true",
                    help="never download; use only the user dirs / cache")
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
        try:
            sectors_override = tuple(_parse_sector(x) for x in
                                     re.split(r"[,\s]+", args.sectors) if x)
        except ValueError as e:
            print("error: --sectors: %s" % e, file=sys.stderr)
            return 2

    tasks = group_tasks(rows, args.workdir, args.cache_dir, args.label or "",
                        args.fits_dir, args.xml_dir,
                        args.local_only, args.retries, args.timeout_s, sectors_override)

    if args.dry_run:
        print("PLAN: %d job(s) from %d row(s); nproc=%d" % (len(tasks), len(rows), args.nproc))
        for t in sorted(tasks, key=lambda x: (x["tic"], x["run_label"], x["planet"])):
            print("  TIC%-16s  pn=%-2s  S%-6s  data-sectors=%s"
                  % (t["tic"], t["planet"], t["run_label"],
                     t["sectors"] or "DV-XML sectorsObserved (run %d-%d)"
                     % (t["run_start"], t["run_end"])))
            print("      -> %s" % os.path.join(args.workdir,
                                              "%s_S%s" % (t["tic"].zfill(16), t["run_label"])))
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
