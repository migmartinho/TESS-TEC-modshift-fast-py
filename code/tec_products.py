#!/usr/bin/env python3
"""
tec_products.py -- shared SPOC product acquisition for the TEC batch wrappers.

Single, verified way for ANY of the batch wrappers (the in-house page wrapper
``tec_page_wrapper.py`` and the reference-chain wrapper ``tec_chain_wrapper.py``) to
obtain a SPOC product (DV XML / DV-TCE FITS / 2-min light curve) for a
(TIC, sector) pair, so both pipelines are always fed by the same products:

    1. user-supplied directories (``--xml-dir`` / ``--fits-dir``);
       directories may be flat or nested (e.g. an ExoMiner-style
       ``dv/xml_files/sector_runs/...`` or ``lc/sectors/...`` library) --
       the search walks them recursively, newest SPOC reprocessing first;
    2. the local MAST product cache (``--cache-dir``);
    3. a live MAST download.  Two mechanisms, tried in order:
         a. the portal direct-download endpoint

            https://mast.stsci.edu/api/v0.1/Download/file/?uri=mast:TESS/product/<exact MAST name>

            which works WITHOUT the (currently flaky) MAST search index, as
            long as the exact MAST filename is known or can be derived (the
            run timestamp encoded in a sibling DV XML name, a user-supplied
            name, ...).  Verified from nodes where the search index is down.
         b. the classic astroquery search-based download (used when the MAST
            name is unknown but the TESS search index is reachable).

Naming conventions used to derive MAST filenames (all verified against real
products; the portal endpoint is exact-name, so every derived candidate is
probed and a 404 simply costs one fast, cheap request):

    DV XML (2-min)  tess<run_ts>-s<ss>-s<ss>-<tic16>-<dvnum>_dvr.xml
    DV XML (FFI)    hlsp_tess-spoc_tess_phot_<tic16>-s<ss>_<ss>dvr.xml
    DV-TCE FITS 2m  tess<run_ts>-s<ss>-s<ss>-<tic16>_<ss>{vt|dvt}.fits
                    (the single-sector token spelling is probed as well)
    2-min LC      tess<lc_ts>-s<ss>-<tic16>-<lcnum>-s_lc.fits

The 2-min DV XML and its DV-TCE FITS share ``run_ts``; the 2-min LC carries a
different observation timestamp (``lc_ts``) and a per-target number (``lcnum``)
that can only be learned from an existing LC name or a MAST name listing.
"""
from __future__ import annotations

import os
import re
import time
import xml.etree.ElementTree as ET
from typing import List, Optional, Sequence, Tuple

MAST_DOWNLOAD = "https://mast.stsci.edu/api/v0.1/Download/file/?uri=mast:TESS/product/{name}"
RETRIES_DEFAULT = 2
TIMEOUT_DEFAULT = 90.0

_TS_RE = re.compile(r"^tess(\d{11})-s(\d{4})-s(\d{4})-(\d{16})-(\d{3,5})_dvr\.xml$", re.I)
_SEC_RE = re.compile(r"(?<!\d)(?:s)?(\d{1,4})(?!\d)", re.I)


def pad_tic(tic: str) -> str:
    """Zero-pad a TIC to MAST's 16-digit house style (``1234`` -> 16 digits).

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


def name_matches_target(name: str, tic16: str) -> bool:
    """Return True if a filename plausibly contains the target's TIC.

    Matches the TIC as a maximal digit run, padded (MAST style) or not.

    Parameters
    ----------
    name : str
        A filename (any case).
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


def name_sectors(name: str) -> set:
    """Extract the sector numbers embedded in a filename (1-600, TESS range).

    Sector tokens are 1-4 digit runs (optionally ``s``-prefixed) that are not
    part of a longer digit run (so the TIC and run timestamp never match).

    Parameters
    ----------
    name : str
        A filename.

    Returns
    -------
    set of int
    """
    out = set()
    for m in _SEC_RE.finditer(name):
        v = int(m.group(1))
        if 1 <= v <= 600:
            out.add(v)
    return out


def family_of(name: str) -> Optional[str]:
    """SPOC product family from the filename convention (``ffi``/``2min``/None).

    Parameters
    ----------
    name : str
        A filename (any case).

    Returns
    -------
    str or None
        ``"ffi"`` for ``hlsp_tess…`` products, ``"2min"`` for
        ``tess<digits>…`` products, None for any other (internal) naming.
    """
    low = name.lower()
    if low.startswith("hlsp_tess"):
        return "ffi"
    if re.match(r"^tess\d", low):
        return "2min"
    return None


def xml_run_id(path: str) -> Optional[int]:
    """Return the DV XML root's ``pipelineTaskId`` (newer = later SPOC run).

    Parameters
    ----------
    path : str
        The DV XML file.

    Returns
    -------
    int or None
    """
    try:
        root = ET.parse(path).getroot()
        return int(root.get("pipelineTaskId") or 0) or None
    except Exception:      # noqa: BLE001 - unreadable file: not a run marker
        return None


def fits_dversion(path: str) -> Optional[Tuple[Tuple[int, ...], int]]:
    """Return the FITS ``DVVERSN`` as (version tuple, build-date) for ordering.

    Parameters
    ----------
    path : str
        The FITS file.

    Returns
    -------
    (tuple, int) or None
    """
    try:
        from astropy.io import fits
        v = fits.getval(path, "DVVERSN", 0)
    except Exception:      # noqa: BLE001
        return None
    if not v:
        return None
    m = re.search(r"(\d+(?:\.\d+)*)(?:-(\d+))?", str(v))
    if not m:
        return None
    return (tuple(int(x) for x in m.group(1).split(".")), int(m.group(2) or 0))


def latest_pick(paths: List[str], kind: str) -> str:
    """Pick the newest product among candidates (deterministic ties).

    Ordering: reprocessing marker (``pipelineTaskId`` DV XML / ``DVVERSN``
    FITS; higher = newer SPOC run), then mtime, then name -- descending.

    Parameters
    ----------
    paths : list of str
        Candidate files (at least one).
    kind : str
        ``"xml"`` or ``"fits"``.

    Returns
    -------
    str
        The most recent candidate path.
    """
    def _key(h: str) -> tuple:
        rid = xml_run_id(h) if kind == "xml" else None
        dv = fits_dversion(h) if kind == "fits" else None
        mark = (rid is not None, rid if rid is not None else -1) \
            if kind == "xml" else ((dv is not None), dv if dv else ((), 0))
        return (mark, os.path.getmtime(h), os.path.basename(h).lower())
    return sorted(paths, key=_key, reverse=True)[0]


_KIND_SUFFIX = {
    "xml": (".xml",),
    "fits": (".fits",),
    "lc": (".fits",),
}
_KIND_PATTERNS = {
    # a file must carry this shape to count for the kind.  DV-TCE FITS come
    # in observed suffix shapes: production/FFI ``..._<ss>{vt|dvt}.fits`` and
    # user-internal ``..._{vt|dvt}_(s)<ss>.fits`` -- both are accepted
    # (avoids e.g. an ``s_lc.fits`` matching a DV-TCE FITS request, or a
    # stray xml in a fits dir)
    "xml": re.compile(r"dvr\.xml(?:\.gz)?$", re.I),
    "fits": re.compile(r"(?:\d{1,4}(?:vt|dvt)|(?:vt|dvt)_s?\d{1,4})\.fits(?:\.gz|\.fz)?$", re.I),
    "lc": re.compile(r"-s_lc\.fits(\.gz|\.fz)?$", re.I),
}


def find_product_in_dirs(dirs: Sequence[str], tic16: str, sector: int, kind: str,
                         family: Optional[str] = None,
                         prefer: Optional[str] = None,
                         recursive: bool = True,
                         strict_family: bool = False) -> Optional[str]:
    """Find the newest product of ``kind`` for (TIC, sector) in ``dirs``.

    The first directory (root) that contains at least one match wins; within
    it the most recent product is chosen (see ``latest_pick``).  With
    ``recursive`` (default) nested user libraries are walked (files are
    still grouped per root, so a flat directory always beats a deeper one
    when both are listed before it).

    Parameters
    ----------
    dirs : sequence of str
        Directory roots to search (missing ones are skipped).
    tic16 : str
        The 16-digit zero-padded TIC.
    sector : int
        Sector the product must refer to.
    kind : str
        ``"xml"`` (``…dvr.xml``), ``"fits"`` (DV-TCE ``…vt/dvt.fits``) or
        ``"lc"`` (``…-s_lc.fits``).
    family : str or None
        SPOC family filter (``"2min"``/``"ffi"``); strict -- an unmatched
        root is skipped (callers do the any-family fallback pass).
    prefer : str or None
        Substring preference (e.g. ``"dvt.fits"``) applied within a match set.
    recursive : bool
        Walk subdirectories (default True).
    strict_family : bool
        If True, only files whose naming declares the requested family are
        accepted (user-internal filenames excluded); if False (default) they
        stay eligible, since user files are not MAST artifacts.

    Returns
    -------
    str or None
        The absolute path of the most recent matching file, or None.
    """
    pat = _KIND_PATTERNS[kind]
    kind_for_pick = "xml" if kind == "xml" else "fits"
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        hits: List[str] = []
        seen = set()
        if recursive:
            # stat-free walk: filter on NAME only (os.path.isfile per file
            # would stat half a million entries on a big NAS library); the
            # handful of survivors get a single isfile check below.
            for root, _sub, names in os.walk(d):
                for n in names:
                    if not pat.search(n):
                        continue
                    if not name_matches_target(n.lower(), tic16):
                        continue
                    if sector not in name_sectors(n):
                        continue
                    hp = os.path.join(root, n)
                    if hp not in seen:
                        seen.add(hp)
                        hits.append(hp)
        else:
            for n in os.listdir(d):
                if not pat.search(n):
                    continue
                if not name_matches_target(n.lower(), tic16):
                    continue
                if sector not in name_sectors(n):
                    continue
                hp = os.path.join(d, n)
                if not os.path.isfile(hp):
                    continue
                if hp not in seen:
                    seen.add(hp)
                    hits.append(hp)
        if not hits:
            continue
        hits = [h for h in hits if os.path.isfile(h)]
        if not hits:
            continue
        if family:
            # a strict family request excludes the OTHER production family
            # (ffi vs 2-min); user-internal filenames (family None) are
            # always eligible either way -- they are not MAST artifacts,
            # except when the caller asked for a STRICT family match
            fam = [h for h in hits
                   if (family_of(os.path.basename(h)) == family)
                   or ((not strict_family) and (family_of(os.path.basename(h)) is None))]
            if not fam:
                continue
            hits = fam
        if prefer:
            pref = [h for h in hits if prefer.lower() in os.path.basename(h).lower()]
            if pref:
                hits = pref
        return latest_pick(hits, kind_for_pick)
    return None


def run_ts_of_xml(name) -> Optional[str]:
    """Extract the SPOC run timestamp (``tess<11 digits>``) from a DV XML name.

    Parameters
    ----------
    name : str
        A DV XML filename (production or internal spelling).

    Returns
    -------
    str or None
        The 11-digit run timestamp.
    """
    m = re.match(r"^tess(\d{11})-", str(name), re.I)
    return m.group(1) if m else None


def mast_name_candidates(tic16: str, sector: int, kind: str, family: str = "2min",
                         run_ts: Optional[str] = None,
                         num: Optional[str] = None) -> List[str]:
    """Derive plausible MAST filenames for a product (all must be probed).

    The portal download endpoint is exact-name; naming families are known
    (see the module docstring) but the small per-product numbers (``dvnum``
    / ``lcnum``) are only knowable from a sibling product.  Candidates are
    returned in preference order (``dvt`` before ``vt``, known-number
    first); probing each is a cheap HTTP request.

    Parameters
    ----------
    tic16 : str
        The 16-digit zero-padded TIC.
    sector : int
        The sector.
    kind : str
        ``"xml"``, ``"fits"`` or ``"lc"``.
    family : str
        ``"2min"`` (default) or ``"ffi"``.
    run_ts : str or None
        The SPOC run timestamp (``tess`` 11-digit part), if known (e.g. from
        a local DV XML name).
    num : str or None
        The per-product number (``dvnum`` for XMLs / ``lcnum`` for LCs), if
        known (4-digit padding is applied).

    Returns
    -------
    list of str
        Candidate MAST filenames (empty when nothing can be derived).
    """
    ss = "%04d" % sector
    out: List[str] = []
    if family == "ffi":
        if kind == "xml":
            out.append("hlsp_tess-spoc_tess_phot_%s-s%s_%sdvr.xml" % (tic16, ss, ss))
        elif kind == "fits":
            # FFI ships both vt and (for some sectors) dvt spellings
            out.append("hlsp_tess-spoc_tess_phot_%s-s%s_%sdvt.fits" % (tic16, ss, ss))
            out.append("hlsp_tess-spoc_tess_phot_%s-s%s_%svt.fits" % (tic16, ss, ss))
        return out
    # 2-min family: the run timestamp is load-bearing
    if not run_ts:
        return out
    if kind == "xml":
        if num:
            out.append("tess%s-s%s-s%s-%s-%04d_dvr.xml" % (run_ts, ss, ss, tic16, int(num)))
        # observed in the wild: the sector number is sometimes used in place
        # of the per-product dvnum (the /tmp anchor copy uses this spelling)
        out.append("tess%s-s%s-s%s-%s_%sdvr.xml" % (run_ts, ss, ss, tic16, ss))
        out.append("tess%s-s%s-s%s-%s_dvr.xml" % (run_ts, ss, ss, tic16))
    elif kind == "fits":
        # dvt preferred over vt; double-sector (SPOC TCE) spelling first,
        # then the single-sector token spelling the portal may use.
        out = ["tess%s-s%s-s%s-%s_%s%s.fits" % (run_ts, ss, ss, tic16, ss, ext)
               for ext in ("dvt", "vt")] \
            + ["tess%s-s%s-%s_%s%s.fits" % (run_ts, ss, tic16, ss, ext)
               for ext in ("dvt", "vt")]
    elif kind == "lc":
        if run_ts and num:
            out.append("tess%s-s%s-%s-%04d-s_lc.fits" % (run_ts, ss, tic16, int(num)))
    return out


def _http_get(name: str, dst: str, timeout: float, retries: int) -> Optional[str]:
    """GET one exact MAST product by name to ``dst`` (atomic, retried).

    Parameters
    ----------
    name : str
        The exact MAST product filename.
    dst : str
        Destination file path (a ``.part`` sibling is used while streaming).
    timeout : float
        Per-attempt socket timeout (seconds).
    retries : int
        Number of attempts (>= 1) with linear backoff.

    Returns
    -------
    str or None
        ``dst`` on success, None on any failure (404 included).
    """
    import requests
    url = MAST_DOWNLOAD.format(name=name)
    part = dst + ".part"
    for attempt in range(1, max(1, retries) + 1):
        try:
            with requests.get(url, stream=True, timeout=timeout,
                              headers={"User-Agent": "tec-products/1.0"}) as r:
                if r.status_code not in (200, 206):
                    return None
                with open(part, "wb") as fh:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        if chunk:
                            fh.write(chunk)
            os.replace(part, dst)
            return dst
        except Exception:      # noqa: BLE001 - network class: retry then give up
            try:
                os.unlink(part)
            except OSError:
                pass
            if attempt < retries:
                time.sleep(2.0 * attempt)
    return None


def download_mast(name: str, dest_dir: str,
                  timeout: float = TIMEOUT_DEFAULT,
                  retries: int = RETRIES_DEFAULT) -> Optional[str]:
    """Download one EXACTLY-NAMED MAST product into ``dest_dir``.

    Goes straight to the portal download endpoint (no search index needed);
    the file is streamed to ``<name>.part`` and atomically renamed on
    success, so a stale/failed download never masquerades as a product.

    Parameters
    ----------
    name : str
        The exact MAST product filename (e.g.
        ``tess2024223211538-s0082-s0082-0000000064214215-00919_dvr.xml``).
    dest_dir : str
        Directory the product is stored in (created if absent).
    timeout : float
        Per-attempt socket timeout (seconds).
    retries : int
        Number of attempts.

    Returns
    -------
    str or None
        The local path, or None if the name cannot be downloaded.
    """
    os.makedirs(dest_dir, exist_ok=True)
    dst = os.path.join(dest_dir, os.path.basename(name))
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return dst
    return _http_get(name, dst, timeout, retries)


def download_mast_candidates(names: Sequence[str], dest_dir: str, **kw) -> Optional[str]:
    """Probe a preference-ordered list of candidate names; first hit wins.

    Parameters
    ----------
    names : sequence of str
        Candidate exact MAST names (from ``mast_name_candidates``).
    dest_dir : str
        Destination directory.
    **kw
        Forwarded to ``download_mast`` (timeout/retries).

    Returns
    -------
    str or None
        The local path of the first successfully downloaded candidate.
    """
    for n in names:
        got = download_mast(n, dest_dir, **kw)
        if got is not None:
            return got
    return None


def resolve_product(tic: str, sector: int, kind: str,
                    user_dirs: Sequence[str] = (),
                    cache_dir: Optional[str] = None,
                    local_only: bool = False,
                    family: Optional[str] = "2min",
                    prefer: Optional[str] = None,
                    run_ts: Optional[str] = None,
                    num: Optional[str] = None,
                    cache_name: Optional[str] = None) -> Optional[str]:
    """Resolve one product via user dirs -> cache -> MAST (download if needed).

    This is the single acquisition path used by both batch wrappers, so the
    two pipelines are always fed identically-sourced products.

    Parameters
    ----------
    tic : str
        TIC id (padded or not).
    sector : int
        Sector.
    kind : str
        ``"xml"``, ``"fits"`` or ``"lc"``.
    user_dirs : sequence of str
        User-supplied directories (flat or nested), searched first.
    cache_dir : str or None
        MAST product cache root (second search step; download destination).
    local_only : bool
        If True, step 3 (MAST) is skipped entirely.
    family : str or None
        SPOC family filter (strict pass first, any-family fallback pass).
    prefer : str or None
        Substring preference within matches (e.g. ``"dvt.fits"``).
    run_ts : str or None
        SPOC run timestamp for name derivation (from a sibling product name).
    num : str or None
        Per-product number (dvnum/lcnum) if known.
    cache_name : str or None
        Filename to store a downloaded product under (default: the remote
        basename, i.e. the exact MAST name).

    Returns
    -------
    str or None
        A local path (user dir / cache) or None.
    """
    tic16 = pad_tic(tic)
    got = find_product_in_dirs(list(user_dirs), tic16, sector, kind,
                               family=family, prefer=prefer)
    if got is None and family in ("2min", "ffi"):
        got = find_product_in_dirs(list(user_dirs), tic16, sector, kind,
                                   family=None, prefer=prefer)
    if got is not None:
        return got
    cache = cache_dir or os.path.join(os.getcwd(), "tec_product_cache")
    got = find_product_in_dirs([cache], tic16, sector, kind, family=family, prefer=prefer)
    if got is None and family in ("2min", "ffi"):
        got = find_product_in_dirs([cache], tic16, sector, kind, family=None, prefer=prefer)
    if got is not None:
        return got
    if local_only:
        return None
    names = mast_name_candidates(tic16, sector, kind, family=family or "2min",
                                 run_ts=run_ts, num=num)
    if not names:
        names = mast_name_candidates(tic16, sector, kind, family=family or "2min",
                                     run_ts=run_ts, num=None)
    dest = os.path.join(cache, "mast" if cache_name is None else os.path.basename(cache_name))
    got = download_mast_candidates(names, dest)
    if got is not None and cache_name is not None:
        keep = os.path.join(os.path.dirname(got), cache_name)
        if os.path.abspath(got) != os.path.abspath(keep):
            try:
                os.replace(got, keep)
                return keep
            except OSError:
                return got
    return got
