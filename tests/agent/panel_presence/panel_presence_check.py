"""Check whether the Secondary / Tertiary / Positive zoom panels are actually
drawn in a modshift page PDF, by measuring non-white pixel density in the
three bottom-band regions of page 2 (the row of zoom panels).

pypdf text extraction is unreliable for gnuplot PDFs (text is vector paths
and extraction truncates), so a pixel-based check is the robust test.

Usage:  uv run --with pymupdf panel_presence_check.py <pdf> [<pdf> ...]
"""
import sys

import fitz  # PyMuPDF


def region_darkness(path: str, box: tuple[float, float, float, float],
                    dpi_scale: float = 2.0) -> float:
    """Fraction of sampled pixels that are non-white in a page region."""
    doc = fitz.open(path)
    pg = doc[0]
    pix = pg.get_pixmap(matrix=fitz.Matrix(dpi_scale, dpi_scale),
                        clip=fitz.Rect(box))
    samp = pix.samples
    nch = pix.n
    step = 4
    nonwhite = 0
    cnt = 0
    for i in range(0, len(samp), nch * step):
        if samp[i] < 250:
            nonwhite += 1
        cnt += 1
    return nonwhite / cnt if cnt else 0.0


def thirds(path: str) -> list[tuple[str, float, str]]:
    doc = fitz.open(path)
    w, h = doc[0].rect.width, doc[0].rect.height
    n = len(doc)
    top = h * 0.68
    segs = [(w * 0.00, w * 0.33, top, h),
            (w * 0.36, w * 0.69, top, h),
            (w * 0.65, w * 1.00, top, h)]
    out = []
    for (a, b, t, b2), name in zip(segs, ("Sec (left third)",
                                          "Ter (mid third)",
                                          "Pos (right third)")):
        frac = region_darkness(path, (a, t, b, b2))
        out.append((name, round(frac, 4),
                    "present" if frac > 0.005 else "BLANK"))
    print(f"### {path}  (page size {w:.0f}x{h:.0f}, {n} page(s))")
    for name, frac, verdict in out:
        print(f"    {name:16s} non-white frac = {frac:7.4f}  -> {verdict}")
    return out


def main(argv: list[str]) -> int:
    for p in argv:
        thirds(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
