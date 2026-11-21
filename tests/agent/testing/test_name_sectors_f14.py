#!/usr/bin/env python
"""F14 -- name_sectors: the sector is ONLY the ``s``-prefixed 4-digit field.

Locks the F14 fix (loose 1-4-digit run matcher -> robust ``s(\\d{4})`` token)
in BOTH ``tec_products.name_sectors`` and ``inhouse_page_wrapper._name_sectors``,
and proves it across the SPOC 2-min DV, 2-min LC, and FFI DV name grammars
(F5: the pipeline must handle both 2-min and FFI).

Key regression cases (from the finding's measured repro):
  ``...-s0014-s0086-...-0055_dvr.xml``  ->  {14, 86}   (NOT {14, 55, 86})
  ``...-s0050-...-0512-s_lc.fits``      ->  {50}        (NOT {50, 512})
A per-product number (dvnum/lcnum) in [1,600], the 16-digit TIC, and the run
timestamp are never a sector; only the ``s``-prefixed 4-digit field is.

Run: ``python tests/agent/testing/test_name_sectors_f14.py``
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, os.pardir, os.pardir, "inhouse"))
import tec_products  # noqa: E402
import inhouse_page_wrapper as w  # noqa: E402

FAILS: list[str] = []


def check(label: str, name: str, expected: set[int]) -> None:
    a = tec_products.name_sectors(name)
    b = w._name_sectors(name)
    ok = a == set(expected) and b == set(expected)
    print("%-4s %-72s tp=%-10s w=%-10s want=%s"
          % ("OK" if ok else "FAIL", label, a, b, expected))
    if not ok:
        FAILS.append(label)


# --- 2-min DV XML / DV-TCE FITS (run-level, dvnum-suffixed) ---
check("2min DV s14-s86 dvnum=971 (1k case)",
      "tess2025245102025-s0014-s0086-00000064214215-971_dvr.xml", {14, 86})
check("2min DV dvnum in [1,600] = NO PHANTOM (F14 repro)",
      "tess2025245102025-s0014-s0086-00000064214215-0055_dvr.xml", {14, 86})
check("2min DV-TCE FITS (run-level)",
      "tess2025245102025-s0014-s0086-00000064214215-971_dvt.fits", {14, 86})
check("2min FITS per-sector token spelling",
      "tess2025245102025-s0082-s0082-0000000064214215_0082dvt.fits", {82})
check("2min FITS single-sector-token spelling (mast_name_candidates)",
      "tess2025245102025-s0082-0000000064214215_0082dvt.fits", {82})

# --- 2-min LC: lcnum must not be a phantom ---
check("2min LC lcnum=0512 = NO PHANTOM (F14 + doc repro)",
      "tess2025101123456-s0050-0000000064214215-0512-s_lc.fits", {50})

# --- FFI DV (v1 per official TESS-SPOC grammar; s0056/s0069 are the sectors) ---
check("FFI DV XML (official _tess_v1_ grammar)",
      "hlsp_tess-spoc_tess_phot_0000000064214215-s0056-s0069_tess_v1_dvr.xml", {56, 69})
check("FFI DV FITS (official _tess_v1_ grammar)",
      "hlsp_tess-spoc_tess_phot_0000000064214215-s0056-s0069_tess_v1_dvt.fits", {56, 69})
check("FFI DV XML single-sector (s0036-s0036) v1",
      "hlsp_tess-spoc_tess_phot_0000000064214215-s0036-s0036_tess_v1_dvr.xml", {36})
check("FFI DV XML legacy attached spelling (pre-v1 release)",
      "hlsp_tess-spoc_tess_phot_0000000064214215-s0050_0050dvr.xml", {50})

# --- no sector token ---
check("internal page name (no sector token)",
      "modshift_0000000064214215_14_alt.pdf", set())


def main() -> int:
    if FAILS:
        print("\nFAIL: %d case(s): %s" % (len(FAILS), ", ".join(FAILS)))
        return 1
    print("\nALL OK: name_sectors is robust across 2-min DV/LC + FFI (F14/F5)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
