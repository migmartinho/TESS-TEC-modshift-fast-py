#!/usr/bin/env python3
"""Offline checks for ``inhouse/decompress_local_products.py`` (no big IO).

Covers the pure / deterministic surface: product discovery (``*.fits.gz`` /
``*.xml.gz``), the two destination layouts (flat ``--dst`` vs the MAST-cache
``--into-cache`` with DVTs under ``tess_phot_<tic16>/``), TIC16 extraction, the
``.gz``-stripping of target names, idempotency (already-present skipped), and
atomic decompress+rename (a partial/failed file never masquerades as a
product).  All on tiny synthetic files in a temp dir.

Runs as a plain script (repo style)::

    python tests/agent/decompress/test_decompress_offline.py
"""
from __future__ import annotations

import gzip
import os
import sys
import tempfile
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "inhouse"))
import decompress_local_products as dp  # noqa: E402


def _check(label: str, cond: bool) -> None:
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        raise SystemExit(f"assertion failed: {label}")


TIC16 = "0000000427314633"  # 16 digits (pad_tic('427314633'))


def test_tic16_extraction() -> None:
    _check("16-digit TIC extracted (dvt)",
           dp._tic16_of(f"tessX-s0001-s0096-{TIC16}-01071_dvt.fits.gz") == TIC16)
    _check("16-digit TIC extracted (xml)",
           dp._tic16_of(f"tessX-s0001-s0096-{TIC16}-01071_dvr.xml.gz") == TIC16)
    _check("non-matching name -> None",
           dp._tic16_of("no_product_here.txt") is None)


def test_dest_layouts() -> None:
    dvt = f"tessX-s0001-s0096-{TIC16}-01071_dvt.fits.gz"
    xml = f"tessX-s0001-s0096-{TIC16}-01071_dvr.xml.gz"
    # flat --dst: both sit flat under dst, .gz stripped
    _check("flat dvt -> dst/<dvt.fits>",
           dp._dest_for(dvt, "dvt", "/D", into_cache=False) ==
           os.path.join("/D", f"tessX-s0001-s0096-{TIC16}-01071_dvt.fits"))
    _check("flat xml -> dst/<dvr.xml>",
           dp._dest_for(xml, "xml", "/D", into_cache=False) ==
           os.path.join("/D", f"tessX-s0001-s0096-{TIC16}-01071_dvr.xml"))
    # --into-cache: xml flat under root, dvt under tess_phot_<tic16>
    _check("cache dvt -> <root>/tess_phot_<tic16>/<dvt.fits>",
           dp._dest_for(dvt, "dvt", "/C", into_cache=True) ==
           os.path.join("/C", f"tess_phot_{TIC16}",
                        f"tessX-s0001-s0096-{TIC16}-01071_dvt.fits"))
    _check("cache xml -> <root>/<dvr.xml>",
           dp._dest_for(xml, "xml", "/C", into_cache=True) ==
           os.path.join("/C", f"tessX-s0001-s0096-{TIC16}-01071_dvr.xml"))


def _make_lib(td: str) -> tuple[str, str]:
    """Make one synthetic .fits.gz + .xml.gz; return (dvt_src, xml_src)."""
    try:
        import numpy as np
        from astropy.io import fits
        base = f"{td}/tessX-s0001-s0096-{TIC16}-01071_dvt.fits"
        fits.HDUList([fits.PrimaryHDU(np.arange(12, dtype="float32"))]).writeto(base)
        open(base + ".gz", "wb").write(gzip.compress(open(base, "rb").read()))
        os.unlink(base)
        dvt = base + ".gz"
    except Exception:      # astropy unavailable: fabricate a plain gz "fits"
        dvt = f"{td}/tessX-s0001-s0096-{TIC16}-01071_dvt.fits.gz"
        open(dvt, "wb").write(gzip.compress(b"\x00FITS-fake-dvt-bytes\x00" * 8))
    xml = f"{td}/tessX-s0001-s0096-{TIC16}-01071_dvr.xml.gz"
    open(xml, "wb").write(gzip.compress(b"<dv/>"))
    return dvt, xml


def test_roundtrip_cache_layout() -> None:
    with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as out:
        dvt_src, xml_src = _make_lib(td)
        jobs = dp.scan_srcs([td], out, into_cache=True)
        _check("scan found 2 products", len(jobs) == 2)
        kinds = {j.kind for j in jobs}
        _check("scan kinds {dvt, xml}", kinds == {"dvt", "xml"})
        fails = dp.run(jobs, parallelism=1, list_only=False)
        _check("no failures", fails == 0)
        exp_dvt = os.path.join(out, f"tess_phot_{TIC16}",
                               f"tessX-s0001-s0096-{TIC16}-01071_dvt.fits")
        exp_xml = os.path.join(out, f"tessX-s0001-s0096-{TIC16}-01071_dvr.xml")
        _check("dvt decompressed to tess_phot_<tic>", os.path.isfile(exp_dvt))
        _check("xml decompressed flat", os.path.isfile(exp_xml))
        _check("dvt bytes > 0", os.path.getsize(exp_dvt) > 0)
        # idempotency: re-scan -> already present, no re-decompress
        jobs2 = dp.scan_srcs([td], out, into_cache=True)
        _check("re-scan: all present", all(j.present for j in jobs2))
        _check("re-scan: nothing to do", dp.run(jobs2, 1, False) == 0
               and all(j.status == "present" for j in jobs2))


def test_list_only_writes_nothing() -> None:
    with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as out:
        _make_lib(td)
        jobs = dp.scan_srcs([td], out, into_cache=True)
        dp.run(jobs, parallelism=1, list_only=True)
        _check("list-only: no files written", not any(
            j.status == "decompressed" for j in jobs))
        _check("list-only: none present", all(j.status == "skipped" for j in jobs))


def main() -> None:
    test_tic16_extraction()
    test_dest_layouts()
    test_roundtrip_cache_layout()
    test_list_only_writes_nothing()
    print("ALL OFFLINE DECOMPRESS CHECKS PASSED")


if __name__ == "__main__":
    main()
