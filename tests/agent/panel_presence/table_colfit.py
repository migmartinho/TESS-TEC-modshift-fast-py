"""Check that every statistics-table cell of an inhouse modshift page fits
strictly inside its column (no label spills into a neighbour across a
divider).

Usage:
    python table_colfit.py <inhouse_page.pdf> <inhouse_page.pdf> ...
    # exit 0 when every header and value span of the stats box lies inside
    # its own column (0.5 pt tolerance); exit 1 on any overflow.

Background (2026-12-03, owner: "the columns in the table are tight and
Odd-Evn gets cut"): the inhouse box uses 15 equal columns (1/15 of the
table axis); at the base header font (8.5 pt) "Odd-Evn" (≈37.4 pt) and
"Sec-Pos" (≈32.8 pt) were wider than a column (≈33.9 pt) and overlapped
the vertical dividers. `modshift_page._fit_font` now auto-fits any cell
that would overflow; this check pins that property against a rendered page.
TEC itself keeps the same 15 names in tighter columns by giving the 8
right-half columns a wider pitch (modshift.cpp `a/b/c/d` = 0.0425/0.0525/
0.075 screen fractions).
"""
from __future__ import annotations

import sys

TABLE = {
    "left": 0.12,       # gridspec left (inhouse/modshift_page.py _render)
    "right": 0.95,      # gridspec right
    "page_w_pt": 612.0, # 8.5 in * 72 dpi
    "n_cols": 15,
    "cols": ["Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed",
             "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn",
             "DMM", "Shape", "TAT"],
    "tol_pt": 0.5,
}


def _check(pdf: str) -> bool:
    import pymupdf

    L = TABLE["left"] * TABLE["page_w_pt"]
    R = TABLE["right"] * TABLE["page_w_pt"]
    n = TABLE["n_cols"]
    cw = (R - L) / n
    tol = TABLE["tol_pt"]
    names = set(TABLE["cols"])

    d = pymupdf.open(pdf)
    p = d[0]
    rows: dict[float, list] = {}
    for blk in p.get_text("dict")["blocks"]:
        for ln in blk.get("lines", []):
            for sp in ln["spans"]:
                if sp["text"].strip():
                    rows.setdefault(round(sp["bbox"][1], 1), []).append(sp)

    ok = True
    for y in sorted(rows):
        # header row = a span set containing the names; the value row is the
        # one just below it (same x structure, numeric/dagger content).
        if not ({s["text"].strip() for s in rows[y]} & names) and \
           not any(s["text"].strip().endswith("\u2020") for s in rows[y]):
            continue
        for sp in rows[y]:
            t = sp["text"].strip()
            if not (t in names or t.endswith("\u2020") or
                    any(ch.isdigit() for ch in t) or t in ("FA1", "FA2", "FRed")):
                continue
            x0, x1 = sp["bbox"][0], sp["bbox"][2]
            k = min(range(n), key=lambda i:
                    abs((x0 + x1) / 2 - (L + cw * (i + 0.5))))
            lo, hi = L + cw * k, L + cw * (k + 1)
            fits = x0 >= lo - tol and x1 <= hi + tol
            ok = ok and fits
            print("   %-9s col[%2d] x=[%6.1f,%6.1f] cell=[%6.1f,%6.1f] %s"
                  % (t, k, x0, x1, lo, hi, "OK" if fits else "** OVERFLOW **"))
    print("%s -> %s" % (pdf, "ALL CELLS FIT" if ok else "OVERFLOW FOUND"))
    return ok


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    ok = all(_check(p) for p in argv)
    print("RESULT: %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
