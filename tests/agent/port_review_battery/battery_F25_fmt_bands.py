"""P3 battery — F25: pin the exact statistic-formatting bands of `_fmt`.

`modshift_page._fmt` renders the 15 top-of-page numbers. F25 records that the
in-house banding departs from the C++ `FORMAT` in two bands (extra digit in
[10,100); a literal ".0" in [1000,10000)) and is *structurally broken* at
|v| >= 1e6 (the `"%.1fE"` format string is a fixed-point `f` conversion with a
stray literal `E`, so 1234567 -> "1234567.0E" rather than "1.2E6").

This battery is the regression guard for that EXACT behaviour. It pins every
band's representative output so that:
  * a silent change to any band is caught; and
  * an intentional fix (e.g. aligning `_fmt` to the C++ `FORMAT`, or
    repairing the >=1e6 band) is forced to update this file first -- making
    the F25 policy decision visible rather than a silent behaviour change.

Display-only: no statistic, flag, parity cell or vet depends on these strings.

Run:  python tests/agent/port_review_battery/battery_F25_fmt_bands.py
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import modshift_page as mp  # noqa: E402

# (input, expected-in-house-output, note).  The "note" names the band and,
# where F25 documents a divergence from the C++ FORMAT, the C++ expectation.
CASES = [
    (0.0,        "0",        "zero (both agree)"),
    (5.0,        "5.00",     "[0,10)  %.2f -- both agree"),
    (64.92,      "64.92",    "[10,100) port %.2f '64.92'  / C++ FORMAT %.1f '64.9'  <-- F25 extra digit"),
    (99.99,      "99.99",    "[10,100) top edge (port %.2f)"),
    (123.45,     "123.5",    "[100,1000) %.1f (123.45->123.5) -- both agree"),
    (999.0,      "999.0",    "[100,1000) top edge -- both agree"),
    (1234.0,     "1234.0",   "[1000,10000) port %.1f '1234.0' / C++ '1234'  <-- F25 '.0'"),
    (9999.0,     "9999.0",   "[1000,10000) top edge (port '9999.0')"),
    (21184.8,    "21185",    "[10000,1e6) %.0f '21185' -- both agree (population max)"),
    (21185.0,    "21185",    "[10000,1e6) representative -- both agree"),
    (999999.0,   "999999",   "[10000,1e6) top edge -- both agree"),
    (-64.92,     "-64.92",   "negative in [10,100) (sign carried by %.2f)"),
    (1234567.0,  "1234567.0E",  ">=1e6  '%.1fE' = fixed-point + literal E  <-- F25 LATENT BREAK (C++ would give '1.2E6')"),
    (1e6,        "1000000.0E",  ">=1e6 bottom (broken band, pinned)"),
    (1.5e9,      "1500000000.0E", ">=1e6 large (broken band, pinned)"),
]


def main() -> int:
    n_fail = 0
    print("F25 _fmt band guard")
    for value, expect, note in CASES:
        got = mp._fmt(value)
        ok = got == expect
        if not ok:
            n_fail += 1
        print("  %-14s -> %-16r  %s  %s" % (repr(value), got,
                                           "OK " if ok else "FAIL", note))
    # negative and float-equality sanity: _fmt(0) and _fmt(1e-9)
    extra = [
        (mp._fmt(0), "0", "int zero"),
    ]
    for got, expect, note in extra:
        ok = got == expect
        if not ok:
            n_fail += 1
        print("  %-14s -> %-16r  %s  %s" % ("0 (int)", got, "OK " if ok else "FAIL", note))

    if n_fail:
        print("\nFAIL -- %d band(s) diverge from the pinned behaviour (update this guard deliberately)."
              % n_fail)
        return 1
    print("\nOK -- all bands match the pinned in-house behaviour (F25 divergence bands recorded, not silently corrected)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
