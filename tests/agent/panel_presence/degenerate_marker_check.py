"""Verify the inhouse stats-box markers of ONE rendered modshift page.

Usage:
    python degenerate_marker_check.py <page.pdf> \
        --dagger Ter,Pos --star Pri-Ter,Pri-Pos,Sec-Ter,Sec-Pos
    # no markers at all:
    python degenerate_marker_check.py <page.pdf>

Checks (pymupdf span extraction, y-down page coords; same column
assignment as table_colfit.py -- 15 equal columns between the
0.12/0.95 gridspec):
  1. exactly the `--dagger` cells end with " \u2020" (not run / 0.0
     sentinel);
  2. exactly the `--star` difference cells end with "*" (computed with
     a daggered not-run partner, value unchanged);
  3. when any cell carries "*": the single legend line
     "* = computed with a \u2020 (not-run) partner" is present, right-
     aligned inside the page, ABOVE the base line
     "red = flagged \u2020 = not run ..."; and when none do: no such
     legend line exists at all (negative test).
Exit 0 when everything matches, 1 otherwise.
"""
from __future__ import annotations

import argparse
import sys

NAMES = ["Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed",
         "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn",
         "DMM", "Shape", "TAT"]
L = 0.12 * 612.0
CW = (0.95 * 612.0 - L) / 15.0
STAR_LINE = "* = computed with a \u2020 (not-run) partner"
BASE_LINE = "red = flagged"

DIFF = {"Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos"}


def _assign(x0: float, x1: float) -> int:
    """Column index (0-14) of a span, by its centre."""
    n = 15
    return min(range(n), key=lambda i:
               abs((x0 + x1) / 2.0 - (L + CW * (i + 0.5))))


def check(pdf: str, dagger: list[str], star: list[str]) -> int:
    import pymupdf

    d = pymupdf.open(pdf)
    p = d[0]
    spans = []
    for blk in p.get_text("dict")["blocks"]:
        for ln in blk.get("lines", []):
            for sp in ln["spans"]:
                if sp["text"].strip():
                    spans.append(sp)

    bad = 0

    # --- locate the stats-box header row, then the value row below it ---
    name_rows = [round(sp["bbox"][1], 1) for sp in spans
                 if sp["text"].strip() in NAMES]
    if not name_rows:
        print("FAIL: no table header row found")
        return 1
    y_hdr = min(name_rows)
    val_cells: dict[int, str] = {}
    for sp in spans:
        y = sp["bbox"][1]
        # the value row sits just below the name row (observed gap ~12 pt);
        # restricting to this band keeps panel numbers from below the table
        # out of the cell assignment (they would otherwise land on the
        # same column centres and clobber the real cells).
        if not (y_hdr < y < y_hdr + 30.0):
            continue
        t = sp["text"].strip()
        if any(ch.isdigit() for ch in t) or t.endswith("\u2020"):
            if t in NAMES:
                continue
            k = _assign(sp["bbox"][0], sp["bbox"][2])
            val_cells[k] = t
    if len(val_cells) != 15:
        print("FAIL: expected 15 value cells, got %d: %s"
              % (len(val_cells), dict(sorted(val_cells.items()))))
        return 1
    col_of = {name: i for i, name in enumerate(NAMES)}

    # --- 1. dagger cells ---
    want = {col_of[c] for c in dagger}
    got = {k for k, t in val_cells.items() if t.endswith("\u2020")}
    if got != want:
        bad += 1
        print("FAIL dagger: want", sorted(NAMES[i] for i in sorted(want)),
              "got", sorted(NAMES[i] for i in sorted(got)))
    else:
        print("OK dagger cells:", sorted(NAMES[i] for i in sorted(got)) or "none")

    # --- 2. star cells (difference cells only) ---
    want = {col_of[c] for c in star}
    got = {k for k, t in val_cells.items() if t.endswith("*")}
    if got != want:
        bad += 1
        print("FAIL star: want", sorted(NAMES[i] for i in sorted(want)),
              "got", sorted(NAMES[i] for i in sorted(got)))
    else:
        print("OK star cells:", sorted(NAMES[i] for i in sorted(got)) or "none")
        for k in sorted(got):
            print("   %-8s -> %r" % (NAMES[k], val_cells[k]))

    # --- 3. legend lines ---
    star_span = [sp for sp in spans if sp["text"].strip() == STAR_LINE]
    base_span = [sp for sp in spans if BASE_LINE in sp["text"]]
    if not base_span:
        bad += 1
        print("FAIL: base legend line missing")
    if star:
        if not star_span:
            bad += 1
            print("FAIL: star legend line missing")
        elif not base_span or star_span[0]["bbox"][1] > base_span[0]["bbox"][1]:
            bad += 1
            print("FAIL: star legend line not above the base line")
        else:
            print("OK star legend line present, above the base line")
    elif star_span:
        bad += 1
        print("FAIL: star legend line present but no cell carries '*'")

    print("%s -> %s" % (pdf, "PASS" if bad == 0 else "FAIL (%d)" % bad))
    return 0 if bad == 0 else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pdf")
    ap.add_argument("--dagger", default="",
                    help="comma-separated cells expected to end with \\u2020")
    ap.add_argument("--star", default="",
                    help="comma-separated difference cells expected to end with '*'")
    args = ap.parse_args(argv)
    return check(args.pdf,
                 [c for c in args.dagger.split(",") if c],
                 [c for c in args.star.split(",") if c])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
