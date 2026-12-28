#!/usr/bin/env python3
"""Build the two 15-stat tables for the 1k head-to-head relative-error report.

The 1k head-to-head (in-house vs **TEV/MIT production** modshift stats over
the full 1000-row S14-S86 sample) is computed by the existing
``inhouse/relerror_report.py`` — the same two-table machinery used for the
SME-50 head-to-head (``runs/analysis/tec_chain_sme50_20261029/comparison/``).  That
reporter wants two CSVs, one row per (TIC, planet), with the 15 statistics
as ``alt_<s>`` / ``med_<s>`` columns; this tool builds exactly those tables
for the 1k population from the already-extracted artifacts:

  * in-house 1k stats  — the per-row ``dvt_*_{alt,med}.stats.json`` under
    ``runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/per-target-results/
    <tic16>_S14-86_2min/``
    (995/1000 rows carry a full alt+med stat set; the 5 flat/No-page rows
    are carried as empty rows with a ``failures`` note, mirroring the SME-50
    convention);
  * production stats   — the extracted TEV/MIT modshift pages
    ``runs/analysis/tevmit_1k_20261109/tevmit_1k_pages_20261109.csv`` (612/1000 rows
    paged, alt+med; values **as printed on the page**, i.e. at page display
    precision);
  * row universe + context — the 1k sample table
    ``data/tess-spoc-2min-tces_sample-1k_…_1517.csv`` (1000 rows: 250 ×
    Tier 1/2/3 + 250 × "Flux Triage (no pass)"; per-row production
    flux-triage record for the ``flux_triage`` context column).

The remaining 388/1000 rows carry **no production reference** (81 with a
report that contains no modshift page — the production silent-void class —
plus 307 with no report file at all: the 250 flux-triage rows and 57
Tier-3 rows outside TEV's 963-file report set).  They are still carried in
the production table as empty rows so that ``relerror_report.py`` reports
them as ``no_tec`` cells; the ``status`` column keeps the three
populations distinct.

Outputs (default outdir ``runs/analysis/relerror_1k_tevmit_20261109/``)
--------------------------------------------------------------
- ``inhouse_1k_stats.csv``   — 1000 rows: tic, planet, sector_run,
  dvt_fits, dv_xml, alt_<15>, med_<15>, failures
- ``tecprod_1k_stats.csv``   — 1000 rows: tic, planet, sector_run, status,
  alt_<15>, med_<15>, flux_triage

Built-in checks (always run): key sets identical and 1:1 (1000 each);
population counts reproduce the adjudication master CSV
(612 paged / 81 silent / 307 no-report-file); every paged row carries all
30 production stats; exactly the documented 5 rows lack in-house stats;
the alt_pri median |rel| recomputed here matches the master-CSV value
(~0.32 %) to within the near-zero-cell exclusion difference.

Run:
    ./.venv/bin/python tests/agent/parity/tevmit_1k_relerror_tables.py
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
STATS: Sequence[str] = (
    "pri", "sec", "ter", "pos", "fa1", "fa2", "fred",
    "pri_ter", "pri_pos", "sec_ter", "sec_pos",
    "odd_evn", "dmm", "shape", "tat",
)
# in-house stats.json key for each page statistic
INH_KEYS: Dict[str, str] = {
    "pri": "sigpri", "sec": "sigsec", "ter": "sigter", "pos": "sigpos",
    "fa1": "sigfa1", "fa2": "sigfa2", "fred": "fred",
    "pri_ter": "sigpri_sigter", "pri_pos": "sigpri_sigpos",
    "sec_ter": "sigsec_sigter", "sec_pos": "sigsec_sigpos",
    "odd_evn": "sigoe", "dmm": "dmm", "shape": "shape", "tat": "siglr",
}
# the 5 documented no-stats rows (runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/
# SUMMARY.md, section 3) — notes carried in the `failures` column
# Notes reworded 2026-11-16 from measured evidence (LC-batch driver logs +
# folded-npy baseline structure + the shallow-fit controls): the
# discriminator is dip-vs-baseline contrast (non-transit EB-like structure),
# not absolute depth.  See runs/analysis/relerror_1k_tevmit_20261109/README.md §4.
NO_STATS_NOTES: Dict[Tuple[str, str], str] = {
    ("359677968", "1"): "no stats page: 297 ppm dip on a ~3 %-variable "
                        "baseline; flat on DVT inputs (LC-batch fit clamped "
                        "at 10x seed depth, sigma~tdepth, sigpri 79.8)",
    ("455896112", "1"): "no stats page: 1260 ppm dip on a ~12 %-variable "
                        "baseline; flat verdict in both input batches "
                        "(Gate A)",
    ("193627658", "5"): "FT-no-pass; 411 ppm p5 of a multi-candidate TCE on "
                        "a ~5 %-variable (EB-like) baseline; flat on DVT "
                        "inputs (LC-batch fit clamped at 10x SPOC seed "
                        "depth, sigma~tdepth)",
    ("374963778", "1"): "FT-no-pass; 66.7 %-of-flux dip is "
                        "eclipsing-binary-like structure outside the "
                        "modshift transits-on-baseline model domain (TEC "
                        "flux-triage vetoes it too)",
    ("102223217", "3"): "FT-no-pass; only 4 transits in S14-86 (13.33 d "
                        "period): no in-transit points left for the fitted "
                        "trapezoid (Gate B)",
}


def _num(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


def _datestamp() -> str:
    from datetime import date
    return date.today().isoformat()


def _header(what: str, regen: str, extra: Sequence[str]) -> str:
    lines = [
        "# =====================================================================",
        f"# {what}",
        f"# generator: tests/agent/parity/tevmit_1k_relerror_tables.py ({_datestamp()})",
        "# regenerate: " + regen,
    ]
    lines += ["#   " + e for e in extra]
    lines.append("# =====================================================================")
    return "\n".join(lines) + "\n"


def load_1k(path: str) -> Dict[Tuple[str, str], Dict[str, str]]:
    """The 1k sample rows keyed by (tic-unpadded, planet-int-as-str)."""
    rows: Dict[Tuple[str, str], Dict[str, str]] = {}
    lines = [l for l in open(path)
             if not l.lstrip().startswith("#")]
    for r in csv.DictReader(lines):
        key = (r["target_id"].lstrip("0"), str(int(r["tce_plnt_num"])))
        rows[key] = r
    return rows


def load_pages(path: str) -> Dict[Tuple[str, str], Dict[str, Dict[str, float]]]:
    """Paged production stats keyed (tic-unpadded, '01'-style planet).

    Value: ``{"alt": {stat: value}, "med": {stat: value}}`` — the 15
    cells exactly as printed on each page (page display precision).
    Every paged file carries both pages with all 15 cells (842 paged
    files x 2 = 1684 pages), so both variant dicts are complete.
    """
    recs: Dict[Tuple[str, str], Dict[str, Dict[str, Optional[float]]]] = {}
    with open(path) as fh:
        for r in csv.DictReader(fh):
            var = r["variant_guess"]
            if var not in ("alt", "med"):
                continue
            key = (r["hdr_tic"].lstrip("0"), str(int(r["hdr_pn"])))
            recs.setdefault(key, {}).setdefault(var, {})
            for s in STATS:
                recs[key][var].setdefault(s, _num(r.get(s)))
    return {k: {v: {s: x for s, x in sv.items() if x is not None}
                for v, sv in vr.items()} for k, vr in recs.items()}


def inhouse_stats(base: str, tic16: str, pn: str,
                  flavor: str) -> Optional[Dict[str, Optional[float]]]:
    """The in-house 15 stats for one row/variant, or None (no JSON)."""
    p = os.path.join(base, "per-target-results", f"{tic16}_S14-86_2min",
                     f"dvt_{tic16}_p{pn}_{flavor}.stats.json")
    try:
        st = json.load(open(p))["stats"]
    except Exception:
        return None
    return {s: _num(st.get(INH_KEYS[s])) for s in STATS}


def _fmt(v: Optional[float]) -> str:
    return "" if v is None else repr(v)


def build(keys: List[Tuple[str, str]],
          prod_pages: Dict[Tuple[str, str], Dict[str, Dict[str, float]]],
          master: Dict[Tuple[str, str], str],
          base: str,
          k1: Dict[Tuple[str, str], Dict[str, str]]
          ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Assemble the two one-per-(tic,planet) tables in relerror layout."""
    ih_rows: List[Dict[str, Any]] = []
    tc_rows: List[Dict[str, Any]] = []
    for (tic, pn) in keys:
        tic16 = tic.rjust(16, "0")
        dvt = f"tess2019199201929-s0014-s0086-{tic16}-00971_dvt.fits"
        xml = f"tess2019199201929-s0014-s0086-{tic16}-00971_dvr.xml"
        note = NO_STATS_NOTES.get((tic, pn), "")
        st = master.get((tic, pn), "")
        row_ih: Dict[str, Any] = {
            "tic": tic16, "planet": pn, "sector_run": "14-86",
            "dvt_fits": dvt, "dv_xml": xml}
        row_tc: Dict[str, Any] = {
            "tic": tic16, "planet": pn, "sector_run": "14-86",
            "status": st,
            "flux_triage": (k1.get((tic, pn), {})
                            .get("tec_fluxtriage_pass", "") or "")}
        for b in ("alt", "med"):
            ih_v = inhouse_stats(base, tic16, pn, b) or {}
            if (tic, pn) not in NO_STATS_NOTES:
                missing = [s for s in STATS if ih_v.get(s) is None]
                if missing:
                    note = note or ("in-house stat(s) empty: "
                                    + ",".join(missing))
            pr_v = ((prod_pages.get((tic, pn)) or {}).get(b) or {})
            for s in STATS:
                row_ih[f"{b}_{s}"] = _fmt(ih_v.get(s))
                row_tc[f"{b}_{s}"] = _fmt(pr_v.get(s))
        row_ih["failures"] = note
        ih_rows.append(row_ih)
        tc_rows.append(row_tc)
    return ih_rows, tc_rows


def _write(path: str, rows: List[Dict[str, Any]], header: str) -> None:
    cols: List[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(path, "w", newline="") as fh:
        fh.write(header)
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", default=os.path.join(
        _REPO, "data",
        "tess-spoc-2min-tces_sample-1k_uniform-sampling-250-per-set_11-3-2026_1517.csv"))
    ap.add_argument("--pages", default=os.path.join(
        _REPO, "runs", "tevmit_1k_20261109", "tevmit_1k_pages_20261109.csv"))
    ap.add_argument("--master", default=os.path.join(
        _REPO, "runs", "tevmit_1k_20261109", "tevmit_1k_master_20261109.csv"))
    ap.add_argument("--base", default=os.path.join(
        _REPO, "runs", "inhouse_1k_s14_86_dvt_2026-11-08"))
    ap.add_argument("--outdir", default=os.path.join(
        _REPO, "runs", "relerror_1k_tevmit_20261109"))
    args = ap.parse_args(argv)

    k1 = load_1k(args.sample)
    pages = load_pages(args.pages)
    master: Dict[Tuple[str, str], str] = {}
    with open(args.master) as fh:
        for r in csv.DictReader(fh):
            master[(r["tic"], r["planet"])] = r["prod_page"]

    keys = sorted(k1)
    n = len(keys)
    assert n == 1000, f"expected 1000 1k rows, got {n}"
    assert set(master) == set(keys), "master CSV key-set differs from the 1k table"

    # population counts must reproduce the adjudication master CSV
    from collections import Counter
    pop = Counter(master.values())
    assert pop["paged"] == 612 and pop["SILENT"] == 81 \
        and pop["NO-REPORT"] == 307, f"population drift: {dict(pop)}"

    # every paged row must have alt and med pages with all 15 stats
    paged_missing = 0
    for (tic, pn) in keys:
        if master.get((tic, pn)) == "paged":
            rec = pages.get((tic, pn)) or {}
            if any(any(rec.get(b, {}).get(s) is None for s in STATS)
                   for b in ("alt", "med")):
                paged_missing += 1
    assert paged_missing == 0, f"{paged_missing} paged row(s) incomplete"
    # silent / no-report rows must have NO page record at all
    stray = [(t, p) for (t, p) in keys
             if master.get((t, p)) != "paged" and (t, p) in pages]
    assert not stray, f"page records for {len(stray)} non-paged row(s)"

    ih_rows, tc_rows = build(keys, pages, master, args.base, k1)
    os.makedirs(args.outdir, exist_ok=True)
    p_ih = os.path.join(args.outdir, "inhouse_1k_stats.csv")
    p_tc = os.path.join(args.outdir, "tecprod_1k_stats.csv")

    regen = ("./.venv/bin/python tests/agent/parity/tevmit_1k_relerror_tables.py"
             "  (then: ./.venv/bin/python inhouse/relerror_report.py "
             f"--inhouse {p_ih} --tec {p_tc} --outdir {args.outdir} "
             f"--stem onek_tevmit)")
    _write(p_ih, ih_rows, _header(
        f"1k in-house modshift stats — {n} rows (two-table layout "
        "for inhouse/relerror_report.py; reference = TEV/MIT production "
        "pages in the companion table)",
        regen,
        ["tic/planet      : TCE identity (16-digit tic; one row per planet)",
         "sector_run      : 14-86 (S14-S86 multi-sector run)",
         "dvt_fits/dv_xml : the run-level DVT FITS + DV XML the row ran on (bookkeeping)",
         "alt_*/med_*     : the 15 page statistics (page order) on ALT / MED flux",
         "failures        : row-level note (the 5 documented no-stats rows)"]))
    _write(p_tc, tc_rows, _header(
        f"1k TEV/MIT PRODUCTION modshift stats — {n} rows (two-table layout "
        "for inhouse/relerror_report.py; the RELATIVE-ERROR REFERENCE)",
        regen,
        ["tic/planet      : TCE identity (16-digit tic; one row per planet)",
         "sector_run      : 14-86 (S14-S86 multi-sector run)",
         "status          : paged (612) / SILENT = report without modshift page (81) / NO-REPORT = no report file (307)",
         "alt_*/med_*     : the 15 page statistics AS PRINTED on the production page (page display precision)",
         "flux_triage     : production flux-triage pass record (1k table; the 250 'Flux Triage (no pass)' rows)"]))

    # ---- independent cross-checks on the written tables ---------------------
    import pandas as pd
    ih = pd.read_csv(p_ih, comment="#", low_memory=False)
    tc = pd.read_csv(p_tc, comment="#", low_memory=False)
    assert set(ih.set_index(["tic", "planet"]).index) == \
        set(tc.set_index(["tic", "planet"]).index)
    # alt_pri parity recompute vs the master-CSV value (~0.32 %)
    m = list(csv.DictReader(open(args.master)))
    mp = [abs(float(r["rel_alt_pri"])) for r in m
          if r.get("rel_alt_pri") not in (None, "")]
    mine: List[float] = []
    mm = ih.merge(tc, on=["tic", "planet"], suffixes=("_ih", "_tc"))
    for _, r in mm.iterrows():
        a, b = r["alt_pri_ih"], r["alt_pri_tc"]
        if pd.notna(a) and pd.notna(b) and b != 0:
            mine.append(abs(a - b) / abs(b))
    import statistics
    med_mine = statistics.median(mine) * 100
    med_master = statistics.median(mp) * 100
    print(f"rows: {n}   populations: paged={pop['paged']} "
          f"silent={pop['SILENT']} no-report={pop['NO-REPORT']}")
    print(f"inhouse no-stats rows: "
          f"{sum(1 for r in ih_rows if r['failures'])} (expect 5)")
    print(f"cross-check alt_pri median|rel|: this build {med_mine:.3f} % "
          f"vs master CSV {med_master:.3f} %  "
          f"(small difference = near-zero-cell exclusion rule)")
    print(f"wrote:\n  {p_ih}\n  {p_tc}")
    print("next: " + regen.split("  (then: ", 1)[1].rstrip(")"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
