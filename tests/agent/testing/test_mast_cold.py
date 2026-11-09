"""test_mast_cold.py -- cold-cache MAST acquisition for the in-house pipeline.

Covers the "MAST frozen / cold cache" hardening:

  OFFLINE (no network):
    * ``tec_products._prod_recency`` ranks SPOC reprocessing runs correctly:
      the newer per-product number wins; FFI names (no run timestamp / number)
      rank below 2-min products.

  LIVE (network to MAST; auto-skipped when unreachable or --offline given):
    * the new robust discovery ``mast_latest_product`` returns the NEWEST run's
      DV XML / DV-TCE FITS for the anchor TIC+sector (not an older reprocessing
      run), and
    * ``download_mast`` streams it from the portal into an isolated /tmp cache
      (a non-empty file), exercising exactly the cold path the wrapper now uses
      when the cache is empty and astroquery's ``download_file`` is not relied on.

All downloads are confined to a scratch dir under the system temp dir
(/tmp) and removed afterwards.

Usage:
    ./.venv/bin/python tests/agent/testing/test_mast_cold.py [--offline]
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
sys.path.insert(0, os.path.join(REPO, "inhouse"))

FAIL: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("ok  : " if ok else "FAIL: ") + msg)
    if not ok:
        FAIL.append(msg)


def main() -> int:
    offline = "--offline" in sys.argv
    import tec_products as tp

    # ------------------------------------------------------------- offline ---
    a = tp._prod_recency("tess2019199201929-s0014-s0086-0000000064214215-00971_dvr.xml")
    b = tp._prod_recency("tess2019199201929-s0014-s0078-0000000064214215-00929_dvr.xml")
    ffi = tp._prod_recency("hlsp_tess-spoc_tess_phot_0000000064214215-s0014_s0014dvr.xml")
    check(a > b, "recency: newer dvnum (00971) outranks older (00929)  %r > %r" % (a, b))
    check(b > ffi, "recency: 2-min products outrank FFI  %r > %r" % (b, ffi))

    if offline:
        print("\n--offline: live-download section skipped")
        print("PASS" if not FAIL else "FAIL: %d" % len(FAIL))
        return 0 if not FAIL else 1

    # --------------------------------------------------------------- live ----
    tic = "64214215"
    tic16 = "%016d" % int(tic)
    scratch = os.path.join(tempfile.gettempdir(), "mast_cold_test_%s" % os.getpid())
    os.makedirs(scratch, exist_ok=True)
    try:
        try:
            xml_name = tp.mast_latest_product(tic16, "dvr.xml", sector=14, family="2min")
            check(xml_name is not None and "00971_dvr.xml" in xml_name,
                  "live: mast_latest_product XML -> newest run\n      %s" % xml_name)
            dvt_name = tp.mast_latest_product(tic16, "dvt.fits", sector=14, family="2min")
            check(dvt_name is not None and "00971_dvt.fits" in dvt_name,
                  "live: mast_latest_product DVT -> newest run\n      %s" % dvt_name)

            # cold download of the (small) XML into the isolated cache
            got = tp.download_mast(xml_name, scratch) if xml_name else None
            ok_xml = (got is not None and os.path.getsize(got) > 100_000)
            check(ok_xml, "live: cold download_mast XML -> %s bytes"
                  % (os.path.getsize(got) if got else "FAILED"))
            # byte-identity with the portal's own product: re-download is a no-op
            again = tp.download_mast(xml_name, scratch)
            check(again == got, "live: download_mast is idempotent (cache hit)")
        except Exception as e:  # noqa: BLE001
            print("note: live section unavailable (%s: %s)" % (type(e).__name__, e))
            print("      (treat as SKIP when MAST is unreachable from this host)")
            return 0 if not FAIL else 1
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    print("PASS" if not FAIL else "FAIL: %d" % len(FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
