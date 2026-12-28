#!/usr/bin/env python
"""Build the full-precision TEC reference table for the 1k relative-error set.

Context (2026-11-11).  The TEV/MIT SMEs shipped the production modshift
statistics in full precision
(``data/tev-mit-tec_1k-tces_s14s86_11-9-2026/modshift_sweet_stats/``).
Cross-validation (see CHANGELOG 2026-11-11) showed that every page-extracted
value in ``runs/analysis/relerror_1k_tevmit_20261109/tecprod_1k_stats.csv`` matches
the full-precision values to the page's own display digits (0 deviations),
i.e. the two tables are the same statistic set at different precision.

The relative-error histograms of that run used the display-precision TEC
values as the relative-error reference, which inflates the apparent
per-cell error for small-magnitude statistics (the page prints 0.0/0.01
for tiny Shape/DMM/OE/TAT values).  To produce a "v2" figure set that is
fair to the data, this tool rebuilds the TEC reference table at full
precision, with the **exact layout and population** of the v1 table:

* same 1 000 rows (tic, planet, sector_run, status, flux_triage),
* same 30 statistic columns (alt_*/med_* x 15 stats),
* statistics filled ONLY for the 612 paged TCEs (the v1 population),
* the 4 difference statistics (Pri-Ter, Pri-Pos, Sec-Ter, Sec-Pos) are
  the full-precision differences of the underlying Pri/Sec/Ter/Pos, as
  TEC computes them before display,
* non-paged rows keep empty statistics (=> ``no_tec`` cells), exactly as
  in the v1 table.

Read-only against all inputs; writes one CSV next to the v1 reference.
"""

from __future__ import annotations

import datetime as _dt
import csv
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
STDIR = os.path.join(
    _ROOT, "data", "tev-mit-tec_1k-tces_s14s86_11-9-2026",
    "modshift_sweet_stats")
V1 = os.path.join(_ROOT, "runs", "relerror_1k_tevmit_20261109",
                  "tecprod_1k_stats.csv")
OUT = os.path.join(_ROOT, "runs", "relerror_1k_tevmit_20261109",
                   "tecprod_1k_stats_fullprec.csv")

# statistic column order (as in the v1 table)
STATS = ("pri", "sec", "ter", "pos", "fa1", "fa2", "fred",
         "pri_ter", "pri_pos", "sec_ter", "sec_pos",
         "odd_evn", "dmm", "shape", "tat")
# SME file order: 0 pri 1 sec 2 ter 3 pos 4 OE 5 DMM 6 shape 7 TAT
#                 8 FA1 9 FA2 10 FRed
BASE_IDX = {"pri": 0, "sec": 1, "ter": 2, "pos": 3,
            "odd_evn": 4, "dmm": 5, "shape": 6, "tat": 7,
            "fa1": 8, "fa2": 9, "fred": 10}


def _parse_sme(path: str) -> dict[tuple[int, int], list[str]]:
    """{(tic, planet): the 11 full-precision value strings (SME order)}."""
    out: dict[tuple[int, int], list[str]] = {}
    with open(path) as fh:
        for line in fh:
            f = line.split()
            if len(f) < 13:
                continue
            out[(int(f[0]), int(f[1]))] = f[2:13]
    return out


def _header() -> str:
    ts = _dt.datetime.now().isoformat(timespec="seconds")
    lines = [
        "# =====================================================================",
        "# 1k TEV/MIT PRODUCTION modshift stats — FULL PRECISION (SME-shipped)",
        "# generated_by: tests/agent/parity/tevmit_1k_tec_fullprec_table.py",
        f"# timestamp: {ts}",
        "# source: data/tev-mit-tec_1k-tces_s14s86_11-9-2026/modshift_sweet_stats/"
        "spoc_modshift_{,med}_sector-14-86_20250520.txt (7 096 TCEs, S14-86 run)",
        "# parameters: same layout/population as tecprod_1k_stats.csv (v1, "
        "page-display precision); statistics filled for the 612 paged TCEs "
        "only; difference stats computed at full precision "
        "(Pri-Ter = Pri - Ter, Pri-Pos = Pri - Pos, Sec-Ter = Sec - Ter, "
        "Sec-Pos = Sec - Pos); non-paged rows keep empty statistics (no_tec).",
        "# columns: tic,planet,sector_run,status,flux_triage,alt_<15 stats>,"
        "med_<15 stats>; stat order = pri,sec,ter,pos,fa1,fa2,fred,pri_ter,"
        "pri_pos,sec_ter,sec_pos,odd_evn,dmm,shape,tat",
        "# purpose: relative-error reference for the 'v2' (full-precision) "
        "rel-error figures; cross-checked against v1 — every v1 value matches "
        "to the page's display digits (0 deviations, see CHANGELOG 2026-11-11)",
        "# =====================================================================",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    sme = {
        "alt": _parse_sme(os.path.join(
            STDIR, "spoc_modshift_sector-14-86_20250520.txt")),
        "med": _parse_sme(os.path.join(
            STDIR, "spoc_modshift_med_sector-14-86_20250520.txt")),
    }

    fields: list[str] = []
    rows: list[dict[str, str]] = []
    v1_paged = 0
    filled = 0
    with open(V1) as fh:
        rd = csv.DictReader(l for l in fh if not l.lstrip().startswith("#"))
        fields = rd.fieldnames or []
        assert fields[:5] == ["tic", "planet", "sector_run", "status",
                              "flux_triage"], fields[:5]
        for r in rd:
            out = {k: "" for k in fields}
            for k in ("tic", "planet", "sector_run", "status",
                      "flux_triage"):
                out[k] = r.get(k, "")
            key = (int(out["tic"]), int(out["planet"]))
            if r.get("status") != "paged":
                rows.append(out)
                continue
            v1_paged += 1
            for br in ("alt", "med"):
                v = sme[br].get(key)
                if v is None:
                    continue  # paged TCE missing from the SME files: leave empty
                fnums = {s: float(v[i])
                         for s, i in BASE_IDX.items()}
                derived = {
                    "pri_ter": fnums["pri"] - fnums["ter"],
                    "pri_pos": fnums["pri"] - fnums["pos"],
                    "sec_ter": fnums["sec"] - fnums["ter"],
                    "sec_pos": fnums["sec"] - fnums["pos"],
                }
                for s in STATS:
                    val = v[BASE_IDX[s]] if s in BASE_IDX \
                        else f"{derived[s]:.12g}"
                    out[f"{br}_{s}"] = val
                filled += 1
            rows.append(out)

    with open(OUT, "w", newline="") as fh:
        fh.write(_header())
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"v1 paged rows: {v1_paged} | (TCE, branch) stat blocks filled: "
          f"{filled} (expect 1224 = 612 x 2)")
    print(f"wrote {os.path.relpath(OUT, _ROOT)}")


if __name__ == "__main__":
    main()
