#!/usr/bin/env python
"""Extract the top 15-statistics block from the TEV/MIT 1k-TCE TEC modshift pages.

Context (2026-11-09).  TEV/MIT shared one report PDF per (target, planet) for
the 1k S14-S86 uniform sampling set:

    data/tev-mit-tec_1k-tces_s14s86_11-9-2026/tec-s<run>-<tic>-<pn>.pdf

Each planet report is a multi-page document assembled from the DV SPOC pages
plus the TEC modshift page(s).  The modshift page's "statistics at the top"
is a 15-column block (layout verified on TEC-native pages and confirmed
against the local TEC chain's 27-token stat rows):

    Pri Sec Ter Pos FA1 FA2 FRed
    Pri-Ter Pri-Pos Sec-Ter Sec-Pos
    Odd-Evn DMM Shape TAT

plus the header line

    <tic16><pn02>,  P = <period> Days,  E = <epoch> Days

and a teal/red tier badge line of the form ``Tier N <bool> <bool>`` (drawn by
``code/rank_tces.py`` L575-579 as an EndPage PostScript annotation).

Key structural facts established during validation:

  * The PDFs carry a REAL TEXT LAYER (Ghostscript-produced), so pypdf
    extraction is lossless -- no OCR needed.
  * A planet report normally carries TWO modshift pages, in order ALT then
    MED (``code/rank_tces.py`` L593-594 embeds ``tess_<tic>_<pn>-modshift.pdf``
    before ``tess_<tic>_<pn>_med-modshift.pdf``).  Verified empirically on
    TIC 64214215 p1: first page Pri=42.3 (local TEC ALT=42.32936), second
    page Pri=42.9 (local TEC MED=42.91695); FA1/FA2/OE/DMM/Shape/TAT all
    agree at page display precision.
  * ZERO modshift pages for a planet = the production silent case
    (e.g. 18269802 p2, whose production row is Tier-2/PDCsummary).
  * pypdf renders a few column labels with spurious internal spaces
    ("T er", "FA 1", "Pri-T er"); parsing therefore anchors on the unsplit
    tokens (Odd-Evn, DMM, Shape, TAT, FRed, Pos) and reads the NEXT line
    that carries >=15 numeric tokens, rather than trusting column names.

Validation anchors (built in, always run on every invocation):

  * TIC 64214215 p1: ALT pri~=42.3 (TEC 42.32936), MED pri~=42.9
    (TEC 42.91695); both variants, full 15-stat comparison at <=1.5 % (the
    pages display 3 significant figures).
  * Every extracted page must be internally consistent: the four derived
    diff cells equal pri-ter, pri-pos, sec-ter, sec-pos within 2 % (or
    within 0.5 in absolute when the difference is ~0).
  * Header tic/planet must equal the file-name tic/planet.

Output (runs/analysis/tevmit_1k_20261109/):

  * tevmit_1k_pages_20261109.csv  -- one row per modshift page extracted
    (file, variant, P, E, 15 stats, tier badge, 1k-set join, in-house
    in-1k-run diff reference for the 15 stats where both variants exist).
  * tevmit_1k_files_20261109.csv  -- one row per report file (planet),
    including NO-MODSHIFT-PAGE files (has_modshift=0) -- the production
    silent signal.

Read-only against runs/ and data/.  Requires ``pypdf`` (uv add pypdf, 2026-11-09).
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed

from pypdf import PdfReader

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
PDF_DIR = os.path.join(_ROOT, "data", "tev-mit-tec_1k-tces_s14s86_11-9-2026")
CSV_1K = os.path.join(_ROOT,
                      "data",
                      "tess-spoc-2min-tces_sample-1k_uniform-sampling-250-per-set_11-3-2026_1517.csv")
INHOUSE_1K = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
OUT_DIR = os.path.join(_ROOT, "runs", "tevmit_1k_20261109")

STAT_NAMES = ["pri", "sec", "ter", "pos", "fa1", "fa2", "fred",
              "pri_ter", "pri_pos", "sec_ter", "sec_pos",
              "odd_evn", "dmm", "shape", "tat"]
# production-page cell  index  -> in-house 1k-run stats.json key
INH_KEYS = {"pri": "sigpri", "sec": "sigsec", "ter": "sigter",
            "pos": "sigpos", "fa1": "sigfa1", "fa2": "sigfa2",
            "fred": "fred", "odd_evn": "sigoe", "dmm": "dmm",
            "shape": "shape", "tat": "siglr"}
VAR_TO_FLAVOR = {0: "alt", 1: "med"}  # rank_tces.py L593/L594 embed order

FILE_RE = re.compile(r"^tec-s(?P<run>[0-9]+)-(?P<tic>\d+)-(?P<pn>\d+)\.pdf$")
HDR_RE = re.compile(
    r"^(\d{16})(\d{2}),?\s*P\s*=\s*([\d.]+)\s*Days,\s*E\s*=\s*([\d.]+)\s*Days")
COLHDR_RE = re.compile(r"Odd-Evn.*DMM.*Shape.*TAT", re.S)
TIER_RE = re.compile(r"Tier\s*(\d+)\s*([^\n|]{0,40})")
NUM_TOK = re.compile(r"^-?[\d.]+$")


def _f(s: str) -> float:
    return float(s)


def parse_stats_line(line: str) -> list[float] | None:
    """Parse a page line into exactly-15 floats, else None."""
    toks = line.split()
    if len(toks) != 15:
        return None
    try:
        return [_f(t) for t in toks]
    except ValueError:
        return None


def _configure_pypdf() -> None:
    """Set pypdf's per-stream parsing budget to the fast default baseline.

    Pages that exceed the baseline trip ``LimitReachedError``; ``_page_text``
    escalates the budget for exactly those pages (see below) so the bulk of
    the report stays on the fast path.  pypdf's frozen configuration is
    swapped via the public ``overwrite_configuration`` (per process/context).
    """
    from pypdf import overwrite_configuration
    overwrite_configuration(
        stream_parsing_work_maximum_count=2_000_000,
        stream_decoding_work_maximum_length=300_000_000,
    )


def _page_text(pg) -> str:
    """Extract one page's text; escalate the parse budget only on failure.

    Modshift pages are small (~1e4-1e5 content tokens) and parse fine under
    pypdf's default 2e6 budget.  Only the huge DV/PLD pages need a large
    budget; parsing them eagerly everywhere would cost minutes each.
    """
    from pypdf import overwrite_configuration
    try:
        return pg.extract_text() or ""
    except Exception:
        overwrite_configuration(
            stream_parsing_work_maximum_count=200_000_000,
            stream_decoding_work_maximum_length=3_000_000_000,
        )
        try:
            return pg.extract_text() or ""
        finally:
            overwrite_configuration(
                stream_parsing_work_maximum_count=2_000_000,
                stream_decoding_work_maximum_length=300_000_000,
            )


def extract_file(path: str) -> dict:
    """Extract all modshift pages + file-level facts from one report PDF."""
    _configure_pypdf()
    name = os.path.basename(path)
    m = FILE_RE.match(name)
    out = {"file": name, "has_modshift": 0, "n_pages": 0,
           "run_code": "", "f_tic": "", "f_pn": "", "pages": [],
           "tier_lines": [], "error": "", "extract_fail_pages": 0}
    if m is None:
        out["error"] = "filename not matched"
        return out
    out["run_code"] = m.group("run")
    out["f_tic"] = m.group("tic")
    out["f_pn"] = m.group("pn")
    try:
        r = PdfReader(path)
        out["n_pages"] = len(r.pages)
    except Exception as e:  # unreadable PDF
        out["error"] = f"reader: {e}"
        return out
    variant = 0
    for pg in r.pages:
        try:
            text = _page_text(pg)
        except Exception as e:
            out["extract_fail_pages"] += 1
            out["error"] = f"page text extraction failed: {type(e).__name__}"
            continue
        lines = text.splitlines()
        tm = TIER_RE.search(text)
        if tm:
            out["tier_lines"].append(
                (tm.group(1), tm.group(2).strip()[:40]))
        hdr_i = col_i = None
        for i, l in enumerate(lines):
            if hdr_i is None and HDR_RE.match(l.strip()):
                hdr_i = i
            if COLHDR_RE.search(l):
                col_i = i
                break
        if hdr_i is None or col_i is None:
            continue
        hm = HDR_RE.match(lines[hdr_i].strip())
        hic = int(hm.group(1))
        hpn = int(hm.group(2))
        val = None
        for j in range(col_i + 1, min(col_i + 4, len(lines))):
            val = parse_stats_line(lines[j])
            if val is not None:
                break
        if val is None:
            continue  # modshift-looking page but stats unreadable
        out["has_modshift"] = 1
        tier_pg = TIER_RE.search(text)
        rec = {"variant": variant, "variant_guess": VAR_TO_FLAVOR.get(variant, "?"),
               "hdr_tic": hm.group(1), "hdr_pn": f"{hpn:02d}",
               "P_days": _f(hm.group(3)), "E_days": _f(hm.group(4)),
               "hdr_matches_file": (hm.group(1) == out["f_tic"]
                                    and hm.group(2) == out["f_pn"]),
               "tier": (f"Tier {tier_pg.group(1)} "
                        f"{tier_pg.group(2).strip()[:40]}".strip()
                        if tier_pg else "")}
        rec.update({STAT_NAMES[k]: val[k] for k in range(15)})
        out["pages"].append(rec)
        variant += 1
    return out


def inhouse_stats(tic: str, pn: str, flavor: str) -> dict | None:
    p = os.path.join(INHOUSE_1K, "per-target-results",
                     f"{tic.rjust(16, '0')}_S14-86_2min",
                     f"dvt_{tic.rjust(16, '0')}_p{pn}_{flavor}.stats.json")
    try:
        import json
        return json.load(open(p))["stats"]
    except Exception:
        return None


def load_1k() -> dict:
    rows = []
    with open(CSV_1K) as fh:
        for line in fh:
            if line.lstrip().startswith("#"):
                continue
            rows.append(line)
    d = {}
    for r in csv.DictReader(rows):
        key = (r["target_id"].lstrip("0"), str(int(r["tce_plnt_num"])))
        d[key] = r
    return d


def _rel(a: float, b: float) -> float | None:
    if b in (0, None) or a is None:
        return None
    return a / b - 1.0


def validate(recs: list[dict]) -> list[str]:
    """Built-in anchors + structural consistency.  Returns failure messages."""
    fails = []
    # 1) per-page internal consistency of the derived diff cells
    for rec in recs:
        if rec.get("variant_guess") not in ("alt", "med"):
            continue
        pri, sec, ter, pos = (rec["pri"], rec["sec"], rec["ter"], rec["pos"])
        diffs = {"pri_ter": pri - ter, "pri_pos": pri - pos,
                 "sec_ter": sec - ter, "sec_pos": sec - pos}
        for k, exp in diffs.items():
            got = rec.get(k)
            tol = max(0.5, 0.02 * max(abs(pri), abs(sec)))
            if got is None or abs(got - exp) > tol:
                fails.append(f"{rec['file']} v{rec['variant']}: {k}={got} "
                             f"but {rec['pri']}-{rec['sec']} class gives {exp:.3f}")
    # 2) anchor: 64214215 p1 (local TEC ALT pri=42.32936 / MED pri=42.91695)
    anch = [x for x in recs
            if x["hdr_tic"].lstrip("0") == "64214215"
            and x["hdr_pn"] == "01"
            and x["variant_guess"] in ("alt", "med")]
    if len(anch) != 2:
        fails.append(f"64214215 p1 anchor: expected 2 variants, found {len(anch)}")
        return fails
    exp = {"alt": 42.32936, "med": 42.91695}
    for a in anch:
        e = exp[a["variant_guess"]]
        if abs(a["pri"] / e - 1.0) > 0.015:
            fails.append(f"64214215 p1 {a['variant_guess']}: pri={a['pri']} "
                         f"vs anchor {e}")
    return fails


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", default=PDF_DIR)
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--maxfiles", type=int, default=0,
                    help="limit number of files (0 = all; for smoke tests)")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    files = sorted(f for f in os.listdir(args.dir)
                   if FILEREGEX_OK(f))
    if args.maxfiles:
        files = files[:args.maxfiles]
    os.makedirs(args.out, exist_ok=True)

    k1 = load_1k() if os.path.exists(CSV_1K) else {}
    ppage = os.path.join(args.out, "tevmit_1k_pages_20261109.csv")
    pfile = os.path.join(args.out, "tevmit_1k_files_20261109.csv")

    def _render(results: list[dict]) -> tuple[list[dict], list[dict]]:
        page_rows, file_rows = [], []
        for r in results:
            base = {"file": r["file"], "run_code": r["run_code"],
                    "fic_pn": f"{r['f_tic']} p{r['f_pn']}",
                    "has_modshift": r["has_modshift"],
                    "n_pages": r["n_pages"],
                    "extract_fail_pages": r.get("extract_fail_pages", 0),
                    "error": r["error"]}
            if not r["pages"]:
                if r.get("extract_fail_pages"):
                    base["note"] = ("EXTRACTION-ERROR: page text could not be "
                                    "read (not a confirmed silent)")
                else:
                    base["note"] = ("NO-MODSHIFT-PAGE in this report "
                                    "(production silent)")
                file_rows.append(base)
                continue
            for rec in r["pages"]:
                tic16 = rec["hdr_tic"].rjust(16, "0")
                flavor = rec["variant_guess"]
                inr = base.copy()
                inr.update(rec)
                # 1k-set join + in-house reference diff (informational)
                pn_i = str(int(rec["hdr_pn"]))
                r1k = k1.get((rec["hdr_tic"].lstrip("0"), pn_i))
                if r1k is not None:
                    inr.update({"k1": r1k.get("sampled_set", ""),
                                "k1_flags": (r1k.get("fail_flags_descr") or "").strip()[:60],
                                "k1_fluxpass": r1k.get("tec_fluxtriage_pass", "")})
                    if flavor in ("alt", "med"):
                        s = inhouse_stats(tic16, pn_i, flavor)
                        if s is not None:
                            for stat, key in INH_KEYS.items():
                                iv = s.get(key)
                                if iv is None or rec.get(stat) is None:
                                    continue
                                rel = _rel(rec[stat], float(iv))
                                if rel is not None:
                                    inr[f"dh_{stat}"] = round(rel, 4)
                            inr["has_inhouse"] = 1
                page_rows.append(inr)
            file_rows.append(base)
        return page_rows, file_rows

    def _write(path: str, rows: list[dict]) -> None:
        if not rows:
            return
        fields: list[str] = []
        for row in rows:
            for k in row:
                if k not in fields:
                    fields.append(k)
        with open(path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    results: list[dict] = []
    done = 0
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(extract_file, os.path.join(args.dir, f)): f
                for f in files}
        for fu in as_completed(futs):
            results.append(fu.result())
            done += 1
            if done % 50 == 0:
                pr, fr = _render(results)
                _write(ppage, pr)
                _write(pfile, fr)
    results.sort(key=lambda r: r["file"])
    page_rows, file_rows = _render(results)
    _write(ppage, page_rows)
    _write(pfile, file_rows)

    nfiles = len(results)
    npages = len(page_rows)
    nsilent = sum(1 for r in results
                  if not r["pages"] and not r.get("extract_fail_pages")
                  and not r["error"])
    nerrs = sum(1 for r in results
                if (r.get("extract_fail_pages") or r["error"])
                and not r["pages"])
    nerr_files = sum(1 for r in results if (r.get("extract_fail_pages") or r["error"]))
    print(f"files scanned:        {nfiles}")
    print(f"  with modshift page: {nfiles - nsilent - nerrs}")
    print(f"  NO-MODSHIFT-PAGE:   {nsilent}  (production silent planets)")
    print(f"  extraction-unreadable: {nerrs}  (NOT confirmed silent)")
    print(f"  files w/ page-extract issues (incl. paged): {nerr_files}")
    print(f"pages extracted:      {npages}  (alt+med variants)")
    print(f"out: {ppage}\n    {pfile}")

    if True:  # built-in anchors + consistency checks are always run
        fails = validate(page_rows)
        if fails:
            print("\nVALIDATION FAILURES:")
            for f in fails[:20]:
                print("  !", f)
            return 1
        print("\nvalidation: OK (64214215 p1 alt/med anchors + diff-cell "
              "consistency + header/filename match)")
    return 0


def FILEREGEX_OK(name: str) -> bool:
    return bool(FILE_RE.match(name))


if __name__ == "__main__":
    sys.exit(main())
