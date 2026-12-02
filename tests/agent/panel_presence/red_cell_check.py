"""Report which modshift-stats cells are drawn RED in a page (TEC or inhouse).

Uses PyMuPDF text spans + their exact fill colours (robust where raw
content-stream inspection of gnuplot output is not), mapping each stat name
row to the value below it and reporting red (flagged) vs black (normal).
"""
import sys

import pymupdf  # fitz


COLS = ["Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed",
        "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn",
        "DMM", "Shape", "TAT"]


def is_reddish(c: int) -> bool:
    r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255
    return r > 150 and g < 120 and b < 120


def check(path: str) -> None:
    doc = pymupdf.open(path)
    page = doc[0]
    d = page.get_text("dict")
    spans = []  # (text, color, x0, y0, x1, y1)
    for blk in d["blocks"]:
        for line in blk.get("lines", []):
            for sp in line["spans"]:
                t = sp["text"].strip()
                if t:
                    spans.append((t, sp["color"], sp["bbox"]))
    # stat-name spans live in the top table band with their value directly below
    flagged, normal, missing = [], [], []
    for col in COLS:
        names = [s for s in spans if s[0] == col and s[2][1] < page.rect.height * 0.25]
        if not names:
            names = [s for s in spans if s[0] == col]
        if not names:
            missing.append(col)
            continue
        name = names[0]
        y0, x0, x1 = name[2][1], name[2][0], name[2][2]
        # value: nearest span centred under the name, within two rows
        cands = [s for s in spans
                 if s[0] not in COLS and s[0] != "red"
                 and x0 - 6 < (s[2][0] + s[2][2]) / 2 < x1 + 6
                 and y0 < s[2][1] < y0 + 18]
        if not cands:
            missing.append(f"{col}(no value)")
            continue
        value = min(cands, key=lambda s: s[2][1])
        (flagged if is_reddish(value[1]) else normal).append(
            f"{col}={value[0]}")
    print("##", path.rsplit("/", 1)[-1])
    print("   RED  :", ", ".join(flagged) if flagged else "(none)")
    print("   black:", ", ".join(normal) if normal else "(none)")
    if missing:
        print("   note :", ", ".join(missing))


def main(argv: list[str]) -> int:
    for p in argv:
        check(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
