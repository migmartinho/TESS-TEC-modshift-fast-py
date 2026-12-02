"""Detect the red (flagged) value cells in a TEC (gnuplot) modshift page.

TEC draws value glyphs as vector paths (no text span), so we render the
stats-box value row (screen y ~ 0.93 of the figure, i.e. a thin band below
the top) and bucket coloured pixels by the 15 real column centres taken
from code/modshift.cpp L937-982 (a=0.0425, b=0.0525, c=a+7.25b, d=0.075).
"""
import sys

import pymupdf


def centers() -> list[float]:
    a, b = 0.0425, 0.0525
    c = a + 7.25 * b
    d = 0.075
    return [a + i * b for i in range(7)] + [c + j * d for j in range(8)]


NAMES = ["Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed",
         "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn",
         "DMM", "Shape", "TAT"]


def check(path: str) -> None:
    doc = pymupdf.open(path)
    pg = doc[0]
    w, h = pg.rect.width, pg.rect.height
    # value row: screen y ~ 0.930 (e-0.025, e=0.955) -> from top: h*(1-0.933)
    top = h * (1.0 - 0.945)
    bot = h * (1.0 - 0.915)
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(4, 4), clip=pymupdf.Rect(0, top, w, bot))
    samp = pix.samples
    nch = pix.n
    W = pix.width
    cs = centers()
    tally = {(0, 0): 0}  # (bin, "coloured") -> count
    col = {i: [0, 0, 0, 0] for i in range(15)}  # count, r, g, b accum
    for y in range(pix.height):
        for x in range(W):
            i = (y * W + x) * nch
            r, g, b = samp[i], samp[i + 1], samp[i + 2]
            if max(r, g, b) - min(r, g, b) < 45:
                continue  # grey/black/white pixel
            xf = x / W
            k = min(range(15), key=lambda j: abs(xf - cs[j]))
            col[k][0] += 1
            col[k][1] += r
            col[k][2] += g
            col[k][3] += b
    print("##", path.rsplit("/", 1)[-1])
    flagged = []
    for k in range(15):
        n, r, g, b = col[k]
        if n:
            flagged.append(f"{NAMES[k]} (~{n} px, rgb~({r//n},{g//n},{b//n}))")
    print("   coloured value cells:", ", ".join(flagged) if flagged else "(none)")


def main(argv: list[str]) -> int:
    for p in argv:
        check(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
