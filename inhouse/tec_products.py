#!/usr/bin/env python3
"""
tec_products.py -- shared SPOC product acquisition for the TEC batch wrappers.

Single, verified way for ANY of the batch wrappers (the in-house page wrapper
``inhouse_page_wrapper.py`` and the reference-chain wrapper ``tec_chain_wrapper.py``) to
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
    DV XML (FFI)    hlsp_tess-spoc_tess_phot_<tic16>-s<ss>-s<ss>_tess_v1_dvr.xml
                    (official TESS-SPOC DV grammar; the ``_tess_v1_`` version
                    token is fixed for the FFI family)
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
from typing import Any, Sequence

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


def name_sectors(name: str) -> set[int]:
    """Extract the sector numbers embedded in a filename (1-600, TESS range).

    A sector token in a SPOC product name is **always the ``s``-prefixed
    4-digit field** — ``…-s0014-s0086-…`` (2-min DV), ``…-s0050-s_lc.fits``
    (2-min LC), or ``…-s0050_0050dvr.xml`` (FFI). Every other digit token in
    these names is a per-product number (``dvnum``/``lcnum``), the 16-digit
    TIC, or the run timestamp, so only ``s(\\d{4})`` fields are sector tokens.
    A 5+-digit run after ``s`` (or a bare number) is never a sector.

    **F14** (was a loose 1-4-digit run matcher): the old form could read a
    ``dvnum``/``lcnum`` in [1,600] as a *phantom* sector (e.g.
    ``…-0055_dvr.xml`` → ``{55}``), which (a) made a valid run product fail the
    ``name_sectors(fn) == {run_start, run_end}`` exact-run test and (b) could
    serve a file to a sector request equal to its per-product number. Holding
    the sector to the ``s``-prefixed 4-digit field fixes both, for both the
    SPOC 2-min and FFI DV grammars (F5).

    Parameters
    ----------
    name : str
        A filename (any case).

    Returns
    -------
    set of int
        The sector numbers found (empty if the name has no sector token).
    """
    out: set[int] = set()
    for m in re.finditer(r"(?<![0-9A-Za-z])s(\d{4})(?!\d)", name.lower()):
        v = int(m.group(1))
        if 1 <= v <= 600:
            out.add(v)
    return out


def family_of(name: str) -> str | None:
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


def xml_run_id(path: str) -> int | None:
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


def fits_dversion(path: str) -> tuple[tuple[int, ...], int] | None:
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


def latest_pick(paths: list[str], kind: str) -> str:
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
        """Sort key: newest SPOC reprocessing marker, then mtime, then name."""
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
                         family: str | None = None,
                         prefer: str | None = None,
                         recursive: bool = True,
                         strict_family: bool = False) -> str | None:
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
        hits: list[str] = []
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


def run_ts_of_xml(name: str) -> str | None:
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
                         run_ts: str | None = None,
                         num: str | None = None) -> list[str]:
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
    out: list[str] = []
    if family == "ffi":
        # FFI DV grammar (official TESS-SPOC naming, current release):
        #   hlsp_tess-spoc_tess_phot_<tic>-<s_start>-<s_end>_tess_v1_<dvtype>.<ext>
        # with <dvtype> in {dvm, dvr, dvs-<tce>, dvt}.  The version token is
        # the fixed ``_tess_v1_`` (the owner confirms SPOC keeps it single);
        # a multi-sector FFI run carries ``-s<start>-s<end>`` — the portal
        # LIST path (resolve_run_product) resolves those from the run range;
        # this per-sector candidate path covers the start==end spelling.
        if kind == "xml":
            out.append("hlsp_tess-spoc_tess_phot_%s-s%s-s%s_tess_v1_dvr.xml"
                       % (tic16, ss, ss))
        elif kind == "fits":
            out.append("hlsp_tess-spoc_tess_phot_%s-s%s-s%s_tess_v1_dvt.fits"
                       % (tic16, ss, ss))
            out.append("hlsp_tess-spoc_tess_phot_%s-s%s-s%s_tess_v1_vt.fits"
                       % (tic16, ss, ss))
        # legacy/alternate spellings (older release / portal variants),
        # probed only when the official v1 names 404 (costs at most one
        # cheap exact-name request extra):
        if kind == "xml":
            out.append("hlsp_tess-spoc_tess_phot_%s-s%s_%sdvr.xml" % (tic16, ss, ss))
        elif kind == "fits":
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


def run_dvt_name(xml_name: str) -> str | None:
    """The DV-TCE FITS name paired with a DV-XML name.

    Production spelling::

        ...-<dvnum>_dvr.xml  ->  ...-<dvnum>_dvt.fits

    The portal serves the run's (federated) DV-TCE fit under exactly this
    name (verified against the MAST product lists, Oct 2026), so no search
    index is needed: the seed XML name fully determines it.

    Parameters
    ----------
    xml_name : str
        A DV XML path (production ``_<dvnum>_dvr.xml`` spelling).

    Returns
    -------
    str or None
        The exact DV-TCE FITS basename, or None when the name carries no
        dvnum (e.g. internal spellings).
    """
    base = os.path.basename(str(xml_name))
    low = base.lower()
    if low.endswith(".xml.gz"):
        stem = low[:-len(".xml.gz")]
    elif low.endswith(".xml"):
        stem = low[:-len(".xml")]
    else:
        return None
    m = re.match(r"^(.*-\d+)_dvr$", stem)
    if m is not None:
        # 2-min: ...-<dvnum>_dvr  ->  ...-<dvnum>_dvt.fits (shares the dvnum)
        return m.group(1) + "_dvt.fits"
    m = re.match(r"^(.*_tess_v\d+)_dvr$", stem)
    if m is not None:
        # FFI (official TESS-SPOC grammar): ..._tess_v1_dvr  ->
        # ..._tess_v1_dvt.fits.  The _tess_vN_ version token stays; the
        # paired FITS is the same name with dvr->dvt.
        return m.group(1) + "_dvt.fits"
    m = re.match(r"^(.*\d)dvr$", stem)
    if m is not None:
        # FFI legacy/alternate spelling (attached type token): ..._0050dvr
        # -> ..._0050dvt.fits
        return m.group(1) + "dvt.fits"
    return None


def product_dvnum(name: str) -> int | None:
    """The per-product ``dvnum`` of a 2-min DV product name, or None.

    The ``dvnum`` is the small number near the END of a 2-min DV product
    name, always ``-<dvnum>_dvr.xml`` / ``-<dvnum>_dvt.fits`` (dash-prefixed,
    and the fit type immediately after).  The FFI family carries no dvnum
    (its version is the fixed ``_tess_v1_`` token: ``..._tess_v1_dvr.xml``),
    so this returns None for FFI names — which is exactly what the F2
    version rule needs (2-min: compare dvnums; FFI: single fixed version).

    Parameters
    ----------
    name : str
        A product filename.

    Returns
    -------
    int or None
        The dvnum, or None when the name is FFI / non-DV.
    """
    m = re.search(r"-(\d+)(?:_dvr\.xml|_dvt\.fits|dvr\.xml|dvt\.fits)$",
                  str(name).lower())
    return int(m.group(1)) if m else None


def find_basename_in_dirs(dirs: Sequence[str], basename: str) -> str | None:
    """Walk ``dirs`` (nested OK) for one file by EXACT basename (stat-free).

    Parameters
    ----------
    dirs : sequence of str
        Directories to walk.
    basename : str
        The exact file name to look for (case-insensitive).

    Returns
    -------
    str or None
        The first match path found.
    """
    wanted = os.path.basename(str(basename)).lower()
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for root, _subs, files in os.walk(d):
            for n in files:
                if n.lower() == wanted:
                    return os.path.join(root, n)
    return None


def decompress_to(src_gz: str, dst: str, retries: int = RETRIES_DEFAULT) -> str | None:
    """Decompress a gzip-compressed local product into ``dst`` (atomic, retried).

    The local-product counterpart of :func:`download_mast`: user libraries
    that ship ``..._dvt.fits.gz`` / ``..._dvr.xml.gz`` (e.g. a TSOP
    ``science-products`` export) are expanded to the exact uncompressed
    basename the pipeline resolves and reads.  It is a *local* operation
    (never touches the network), so it is legitimate under ``local_only``.

    Concurrency (F26-style, mirrors :func:`_http_get`): a per-destination
    lock (``<dst>.lock``) serialises ONE decompressor per file even across
    pool workers, the stream goes to a unique ``<dst>.part.<pid>.<hex>`` and
    is atomically renamed on success; a decompressor that finished while we
    waited is adopted (dedup-first), and a partial failure never
    masquerades as a product.

    Parameters
    ----------
    src_gz : str
        The gzip-compressed source file (read-only; never modified).
    dst : str
        Destination path of the uncompressed product (parent created).
    retries : int
        Number of attempts (>= 1) with linear backoff.

    Returns
    -------
    str or None
        ``dst`` on success (including when it was already present),
        None on any failure.
    """
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return dst
    out_dir = os.path.dirname(dst)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    import fcntl
    import gzip
    import shutil
    import uuid
    lock_path = dst + ".lock"
    with open(lock_path, "w") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        # dedup-first: a decompressor that finished while we waited wins
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            return dst
        part = "%s.part.%d.%s" % (dst, os.getpid(), uuid.uuid4().hex[:8])
        for attempt in range(1, max(1, retries) + 1):
            try:
                with gzip.open(src_gz, "rb") as fin, open(part, "wb") as fout:
                    shutil.copyfileobj(fin, fout, 1 << 20)
                os.replace(part, dst)
                return dst
            except Exception:      # noqa: BLE001 - IO class: retry then give up
                try:
                    os.unlink(part)
                except OSError:
                    pass
                if attempt < retries:
                    time.sleep(2.0 * attempt)
    return None


def resolve_run_dvt(xml_path: str, user_dirs: Sequence[str], cache_dir: str,
                    local_only: bool = False,
                    retries: int = RETRIES_DEFAULT) -> str | None:
    """Resolve a RUN's (federated) DV-TCE flux file.

    Preference order: user directories (exact basename) -> product cache ->
    a gzip-compressed local product (``..._dvt.fits.gz`` in the user dirs,
    decompressed into the cache on first use, legal even under
    ``local_only`` since it is local-to-local) -> MAST exact-name download
    (portal endpoint; the name is deterministic from the seed XML via
    :func:`run_dvt_name`).

    Parameters
    ----------
    xml_path : str
        The run's DV XML (local or cached).
    user_dirs : sequence of str
        User-supplied directories to search first.
    cache_dir : str
        Product cache root (also the download destination).
    local_only : bool
        If True, MAST is not contacted.
    retries : int
        F8: per-attempt download retries (forwarded to ``download_mast``).

    Returns
    -------
    str or None
        The local path of the run's ``_dvt.fits``, or None.
    """
    name = run_dvt_name(xml_path)
    if name is None:
        return None
    got = find_basename_in_dirs(list(user_dirs), name)
    if got is not None:
        return got
    if cache_dir:
        cand = os.path.join(cache_dir, name)
        if os.path.exists(cand) and os.path.getsize(cand) > 0:
            return cand
    # Local product libraries (e.g. TSOP science-products exports) ship the
    # DVT gzip-compressed: expand <name>.gz into the cache on first use and
    # proceed with the canonical uncompressed path.  Local-to-local, so this
    # is done even under local_only (only the MAST step below is gated).
    gz_src = find_basename_in_dirs(list(user_dirs), name + ".gz")
    if gz_src is not None and cache_dir:
        got = decompress_to(gz_src, os.path.join(cache_dir, name),
                            retries=retries)
        if got is not None:
            return got
    if local_only or not cache_dir:
        return None
    return download_mast(name, cache_dir, retries=retries)


# ----------------------------------------------------------------------------
#  MAST portal search (v1 API) + exact-name download of listed products
# ----------------------------------------------------------------------------
_TIC_OBS_CACHE: dict[str, list[dict[str, object]]] = {}


def _portal_call(fn, *args, retries: int = 4, backoff: float = 4.0, **kwargs):
    """Invoke a MAST portal call with bounded retries (transient-outage guard).

    MAST's discovery/search endpoint intermittently returns a service error
    ("Request failed … notify archive@stsci.edu").  A batch must not fail a job
    because of a momentary blip, so we retry a few times with linear backoff
    before giving up.  Data arguments go in ``*args``/``**kwargs``; ``retries``
    and ``backoff`` are keyword-only, so they can never shadow a data argument.

    Parameters
    ----------
    fn : callable
        The bound portal method (e.g. ``Observations.query_criteria``).
    *args, **kwargs
        Forwarded to ``fn``.
    retries : int
        Maximum number of attempts (>= 1).
    backoff : float
        Base delay in seconds; the delay is ``backoff * attempt``.

    Returns
    -------
    object
        The portal result (on the first successful attempt).

    Raises
    ------
    Exception
        The last exception seen, when every attempt failed.
    """
    last: Exception | None = None
    try:
        n = max(1, int(retries))
    except (TypeError, ValueError):
        n = 1
    for i in range(1, n + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as e:      # noqa: BLE001 - any MAST/astroquery failure
            last = e
            if i < n:
                time.sleep(backoff * i)
    raise last


def mast_tic_observations(tic16: str) -> list[dict[str, object]]:
    """Portal search: all SPOC observations + products for one TIC.

    MAST portal v1 API (Oct 2026): filters are snake_case and the TIC id must
    be the bare number — ``Observations.query_criteria(target_name="207425203",
    obs_collection="TESS")`` (the legacy camelCase filters and the
    zero-padded id are rejected by the portal).

    Parameters
    ----------
    tic16 : str
        The 16-digit zero-padded TIC.

    Returns
    -------
    list of dict
        ``[{"obs_id": str, "products": [{"filename": str, "size": int}, ...]},
        ...]`` (cached per process).

    Notes
    -----
    MAST's portal intermittently returns (a) hard errors
    (``RemoteServiceError``) and (b) successful-but-EMPTY responses (zero
    observations, or product lists whose ``productFilename`` is blank).  Both
    are transient service states, not a code problem.  This function retries
    until it obtains a result that carries at least one named product, or it
    exhausts a small number of attempts (whichever comes first); a still-empty
    result is then returned **without being cached** (F15), so the next
    lookup re-queries the portal instead of a stale-empty entry staying dead
    for this TIC for the whole process.
    """
    bare = "%d" % int(tic16)
    if bare in _TIC_OBS_CACHE:
        return _TIC_OBS_CACHE[bare]
    from astroquery.mast import Observations
    out: list[dict[str, object]] = []
    max_attempts = 5
    for attempt in range(1, max_attempts + 1):
        try:
            obs = _portal_call(Observations.query_criteria,
                               target_name=bare, obs_collection="TESS",
                               retries=2, backoff=3.0)
        except Exception:      # noqa: BLE001 - a hard MAST error: retry below
            if attempt >= max_attempts:
                break
            time.sleep(3.0 + 2.0 * attempt)
            continue
        out = []
        for r in obs:
            prods: list[dict[str, object]] = []
            try:
                pl = _portal_call(Observations.get_product_list, r,
                                  retries=2, backoff=3.0)
            except Exception:      # noqa: BLE001 - a dead product list is non-fatal
                pl = None
            if pl is not None:
                for p in pl:
                    prods.append({"filename": str(p.get("productFilename")),
                                  "size": int(p.get("size") or 0)})
            out.append({"obs_id": str(r.get("obs_id")), "products": prods})
        # A transient "empty" response is useless: retry until populated.
        if sum(1 for o in out for p in o["products"] if p["filename"]) > 0:
            _TIC_OBS_CACHE[bare] = out
            return out
        if attempt >= max_attempts:
            break
        time.sleep(3.0 + 2.0 * attempt)
    # F15 (was: cache the still-empty result for the process lifetime): a
    # still-empty portal response is a TRANSIENT MAST service state, not a real
    # "no products". Return it WITHOUT caching, so the next lookup re-queries
    # and one worker's momentary blip does not kill MAST discovery for this TIC
    # for the whole batch. (A genuine no-product TIC pays a bounded 5-attempt
    # retry per lookup -- far cheaper than a cache that sits dead for its life.)
    return out


def mast_find_product(tic16: str, filename_sub: str,
                      sector: int | None = None,
                      require_run: bool | None = None) -> str | None:
    """Find an exact MAST product filename from the TIC's portal product list.

    Parameters
    ----------
    tic16 : str
        The 16-digit zero-padded TIC.
    filename_sub : str
        A case-insensitive substring the product filename must contain
        (e.g. ``"s_lc.fits"`` or ``"_dvt.fits"``).
    sector : int or None
        If set, only single-sector observations with a ``-sNNNN-`` token for
        this sector are considered.
    require_run : bool or None
        True -> only multi-sector (run) observations; False -> the inverse.

    Returns
    -------
    str or None
        The exact product filename (downloadable via :func:`download_mast`).
    """
    run_re = re.compile(r"s\d{4}-s\d{4}")
    for o in mast_tic_observations(tic16):
        oid = str(o["obs_id"])
        if require_run is not None and bool(run_re.search(oid)) != require_run:
            continue
        if sector is not None and not re.search(r"-s%04d-" % sector, oid):
            continue
        sub = filename_sub.lower()
        for p in o["products"]:
            if sub in str(p["filename"]).lower():
                return str(p["filename"])
    return None


# Recency signals carried in a MAST product filename (2-min family):
#   run timestamp  -> leading ``tess<11 digits>`` (e.g. tess2019199201929)
#   per-product num -> the number immediately before the ``_dvr.xml`` /
#                      ``_dvt.fits`` suffix (e.g. ``-00971_dvr.xml`` -> 971;
#                      the single-sector spelling ``..._0086dvr.xml`` -> 86).
_RUN_TS_RE = re.compile(r"^tess(\d+)")
_PROD_TAIL_RE = re.compile(r"(\d+)(?:_dvr\.xml|_dvt\.fits|dvr\.xml|dvt\.fits)$", re.I)


def _prod_recency(name: str) -> tuple[int, int]:
    """(run timestamp, per-product number) recency key for a MAST filename.

    Higher key == newer SPOC reprocessing run.  Both terms are 0 when absent
    (e.g. FFI products, which carry neither) so they rank below any 2-min
    product and fall back to portal order among themselves.
    """
    low = name.lower()
    m = _RUN_TS_RE.match(low)
    run_ts = int(m.group(1)) if m else 0
    n = _PROD_TAIL_RE.search(low)
    num = int(n.group(1)) if n else 0
    return (run_ts, num)


def mast_latest_product(tic16: str, filename_sub: str,
                        sector: int | None = None,
                        family: str | None = None) -> str | None:
    """Portal search for the NEWEST product whose name contains ``filename_sub``.

    Unlike :func:`mast_find_product` (first match in portal order), this ranks
    all matching products by SPOC reprocessing recency (see
    :func:`_prod_recency`) and returns the newest -- which is the product a
    cold re-resolution should acquire, and it avoids the ambiguity of picking
    an older reprocessing run for the same (TIC, sector).  Pure discovery (no
    download); pair with :func:`download_mast`.  This is the robust cold-cache
    path that does not depend on astroquery's ``download_file``.

    Parameters
    ----------
    tic16 : str
        16-digit zero-padded TIC.
    filename_sub : str
        Case-insensitive substring the product filename must contain
        (e.g. ``"dvr.xml"`` or ``"dvt.fits"``).
    sector : int or None
        If set, only products whose observation id carries a ``-sNNNN-`` token
        for this sector are considered.
    family : str or None
        SPOC family filter (``"2min"``/``"ffi"``) on the product filename.

    Returns
    -------
    str or None
        The exact MAST product filename (newest by SPOC run), or None.
    """
    sub = filename_sub.lower()
    best_key: tuple[int, int] | None = None
    best_name: str | None = None
    for o in mast_tic_observations(tic16):
        oid = str(o["obs_id"])
        if sector is not None and not re.search(r"-s%04d-" % sector, oid):
            continue
        for p in o["products"]:
            fn = str(p["filename"]).lower()
            if sub not in fn:
                continue
            if family is not None and (family_of(str(p["filename"])) != family):
                continue
            key = _prod_recency(str(p["filename"]))
            if best_key is None or key > best_key:
                best_key = key
                best_name = str(p["filename"])
    return best_name


def resolve_run_product(tic16: str, run_start: int, run_end: int, kind: str,
                        family: str | None = None,
                        prefer: str | None = None) -> str | None:
    """Resolve the product for the EXACT run ``(run_start, run_end)`` that a TCE
    row specifies, and return the newest SPOC reprocessing of that run.

    This is the authoritative selection rule for the pipeline: the run is the
    one the user gave in the TCE table (its sector range, e.g. ``14-86``), and
    "newest" is used ONLY to disambiguate reprocessings of that very run.  A
    DIFFERENT run (a different sector range) is never selected, however new it
    is -- in contrast to :func:`mast_latest_product`, which keys on a single
    sector.  Pure discovery (no download); pair with :func:`download_mast`.

    A product matches the run iff its embedded sector tokens are exactly the
    run's endpoints, i.e. ``name_sectors(fn) == {run_start, run_end}`` (a
    single-sector run has one token).

    Parameters
    ----------
    tic16 : str
        16-digit zero-padded TIC.
    run_start, run_end : int
        The run's sector range from the TCE table (``run_start <= run_end``).
    kind : str
        ``"xml"`` (``…dvr.xml``) or ``"fits"`` (DV-TCE ``…vt/dvt.fits``).
    family : str or None
        SPOC family filter (``"2min"``/``"ffi"``) on the product filename.
    prefer : str or None
        If more than one suffix matches ``kind`` (e.g. ``dvt.fits`` and
        ``vt.fits``), the basename containing ``prefer`` wins.

    Returns
    -------
    str or None
        The exact MAST product filename (newest reprocessing of the run), or
        None when the run is not present in the TIC's portal product list.
    """
    def _is_kind(fn: str, k: str) -> bool:
        low = fn.lower()
        if k == "xml":
            return low.endswith("dvr.xml")
        # DV-TCE FITS (federated ``…_<num>_dvt.fits`` or ``…_<num>_vt.fits``);
        # deliberately NOT ``_KIND_PATTERNS["fits"]`` (sector-style spelling)
        # and never the ``…-s_lc.fits`` light curves.
        return low.endswith("dvt.fits") or low.endswith("vt.fits")

    tgt = {int(run_start), int(run_end)}
    match_all: list[str] = []
    match_pref: list[str] = []
    for o in mast_tic_observations(tic16):
        for p in o["products"]:
            fn = str(p["filename"])
            if family is not None and (family_of(fn) != family):
                continue
            if not _is_kind(fn, kind):
                continue
            if not name_matches_target(fn.lower(), tic16):
                continue
            if name_sectors(fn) != tgt:
                continue
            match_all.append(fn)
            if prefer is not None and fn.lower().endswith(prefer.lower()):
                match_pref.append(fn)
    pool = match_pref if match_pref else match_all
    if not pool:
        return None
    return max(pool, key=_prod_recency)


def mast_newest_dvnum(tic16: str, run_start: int, run_end: int,
                      family: str | None = None) -> int | None:
    """The LARGEST ``dvnum`` on the portal for the EXACT run (F2 discovery).

    Scans the TIC's portal product list for DV products (``…dvr.xml`` /
    ``…dvt.fits`` / ``…vt.fits``) whose embedded sectors are exactly the run's
    ``(run_start, run_end)``, and returns the largest per-product number
    (``dvnum``) among them — the portal's newest reprocessing of that run
    (higher dvnum == later SPOC run of the same sector range; verified
    against real 2-min runs, Oct 2026).  Returns None when the family has no
    dvnum (FFI: fixed ``_tess_v1_`` version) or the run is not on the portal.

    Pure discovery (no download); pair with :func:`download_mast`.

    Parameters
    ----------
    tic16 : str
        16-digit zero-padded TIC.
    run_start, run_end : int
        The run's sector range (both endpoints; single-sector has one).
    family : str or None
        SPOC family filter (``"2min"``/``"ffi"``).

    Returns
    -------
    int or None
        The run's newest dvnum, or None.
    """
    tgt = {int(run_start), int(run_end)}
    best: int | None = None
    for o in mast_tic_observations(tic16):
        for p in o["products"]:
            fn = str(p["filename"])
            if family is not None and (family_of(fn) != family):
                continue
            low = fn.lower()
            if not (low.endswith("dvr.xml") or low.endswith("dvt.fits")
                    or low.endswith("vt.fits")):
                continue
            if not name_matches_target(low, tic16):
                continue
            if name_sectors(fn) != tgt:
                continue
            n = product_dvnum(fn)
            if n is not None and (best is None or n > best):
                best = n
    return best


def _http_get(name: str, dst: str, timeout: float, retries: int) -> str | None:
    """GET one exact MAST product by name to ``dst`` (atomic, retried).

    Parameters
    ----------
    name : str
        The exact MAST product filename.
    dst : str
        Destination file path.  Concurrency (F26): a per-destination lock
        (``<dst>.lock``) guarantees one downloader per file, and the stream
        is written to a unique ``<dst>.part.<pid>.<hex>`` until the atomic
        rename; a downloader that finished while we waited is adopted.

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
    # F26 (concurrent pool workers may resolve the SAME product): serialize
    # per destination so exactly ONE downloader runs per file, and stream to
    # a UNIQUE in-flight name (pid+uuid) so no two downloads can ever share a
    # .part stream.  (Before: both workers wrote the same ``<dst>.part`` —
    # one could truncate the other's in-flight stream and each os.replace
    # could install the rival's PARTIAL file as a valid product.)
    import fcntl
    import uuid
    lock_path = dst + ".lock"
    with open(lock_path, "w") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        # dedup-first: a downloader that finished while we waited wins the race
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            return dst
        part = "%s.part.%d.%s" % (dst, os.getpid(), uuid.uuid4().hex[:8])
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
                  retries: int = RETRIES_DEFAULT) -> str | None:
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


def download_mast_candidates(names: Sequence[str], dest_dir: str, **kw: Any) -> str | None:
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
                    cache_dir: str | None = None,
                    local_only: bool = False,
                    family: str | None = "2min",
                    prefer: str | None = None,
                    run_ts: str | None = None,
                    num: str | None = None,
                    cache_name: str | None = None,
                    retries: int = RETRIES_DEFAULT) -> str | None:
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
    retries : int
        F8: per-attempt download retries (forwarded to the download).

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
    # F16 (unified product cache layout): downloads land in the per-TIC
    # directory <cache_dir>/tess_phot_<tic16>/ — the layout the wrapper's
    # discovery scans.  (Before: a flat <cache_dir>/mast subpath, which the
    # per-TIC sector auto-discovery missed. Legacy files in either layout
    # stay discoverable: reads walk the whole cache root.)
    dest = os.path.join(cache, "tess_phot_%s" % tic16)
    got = download_mast_candidates(names, dest, retries=retries)
    if got is not None and cache_name is not None:
        keep = os.path.join(os.path.dirname(got), cache_name)
        if os.path.abspath(got) != os.path.abspath(keep):
            try:
                os.replace(got, keep)
                return keep
            except OSError:
                return got
    return got
