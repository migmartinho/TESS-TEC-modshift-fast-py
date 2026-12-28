"""sme50_row_metadata.py

Per-row target metadata for the SME parity report, for the 50-row
SME 14-86 batch.  For every row in the batch CSV it locates the TEC
chain job dir and pulls, for the row's planet:

* DV TCE record (``<run>_tce.h5``): period, depth (ppm), implied
  companion radius (Rp/Rs if given), fit SNR, DV validity / efflux
  flags, n transits;
* the flux-triage verdict (``spoc_fluxtriage_*.txt``);
* whether the TEC spocvet modshift page(s) exist
  (``tess_<tic>_<pn>[-_med]-modshift.pdf``);
* whether the TEC stat rows (alt + med) exist.

Output: a CSV with one line per batch row (plus a console summary).

Usage::

    ./.venv/bin/python tests/agent/sme50/sme50_row_metadata.py \
        --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
        --tec-workdir runs/analysis/tec_chain_sme50_20261029/tec \
        -o runs/analysis/tec_chain_sme50_20261029/comparison/sme50_metadata.csv
"""

from __future__ import annotations

import argparse
import csv
import glob
import os
import re
import sys

import h5py

# "#"-comment header written before the CSV header row (documents the
# file, its generator, and every column).  Not written for stdout output.
CSV_HEADER_COMMENT = """# ======================================================================
# TESS-ExoClass SME-50 batch -- per-row target metadata (one row per TCE)
#
# What this is: per-row context for the parity campaign: the DV-TCE
# record values (period, depth, implied Rp/Rs, SNR, validity/efflux,
# transit count), the TEC flux-triage verdict, and flags for whether the
# TEC spocvet modshift page(s) / stat rows exist for the row.
#
# generated_by  : tests/agent/sme50/sme50_row_metadata.py (moved from
#                 tests/agent/sme50/sme50_row_metadata.py, 2026-11-02)
# regenerate    : ./.venv/bin/python tests/agent/sme50/sme50_row_metadata.py \\
#                     --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \\
#                     --tec-workdir runs/analysis/tec_chain_sme50_20261029/tec \\
#                     -o runs/analysis/tec_chain_sme50_20261029/comparison/sme50_metadata.csv
#
# Columns (paths, where present, RELATIVE TO THE CODEBASE ROOT):
#   uid          : batch row id '<tic>-<planet>-S14-86'
#   tic16        : TIC ID, zero-padded to 16 digits
#   planet       : TCE planet number (zero-padded to 2 digits)
#   jobdir       : TEC chain job dir for the row
#                  (runs/analysis/tec_chain_sme50_20261029/tec/<row>)
#   period_d     : DV-TCE transit period (days)
#   depth_ppm    : DV-TCE transit depth (parts per million)
#   rp_over_rs   : implied companion/star radius ratio (empty when the
#                  DV TCE carries none)
#   dv_snr       : DV-TCE fit SNR
#   at_valid     : DV transitleast-valid flag (1/0)
#   at_effflux   : DV effective flux (relative units)
#   ntransits    : number of transits in the DV solution
#   triage       : TEC flux-triage verdict for the row's planet
#                  (e.g. PASS; '?' when absent)
#   tec_alt_page : 1 if the TEC ALT modshift page PDF exists, else 0
#   tec_med_page : 1 if the TEC MED modshift page PDF exists, else 0
#   tec_alt_stats: 1 if the TEC ALT stat row exists, else 0
#   tec_med_stats: 1 if the TEC MED stat row exists, else 0
#   tec_no_page  : 1 if NEITHER TEC page exists (row vetted out), else 0
# ======================================================================
"""


def _find_jobdir(workdir: str, tic16: str, planet: int) -> str | None:
    """Job dir named <tic16>_p<pn>_S<run>_<mode> matching the batch row."""
    for d in sorted(glob.glob(os.path.join(workdir, f"{tic16}_p*_S*"))):
        m = re.match(rf"^{tic16}_p(\d+)_", os.path.basename(d))
        if m and int(m.group(1)) == planet:
            return d
    return None


def _tce_row(jobdir: str, planet: int) -> dict | None:
    """DV TCE record for one planet from <run>_tce.h5 (compound dataset)."""
    f = glob.glob(os.path.join(jobdir, "*tce.h5"))
    if not f:
        return None
    with h5py.File(f[0], "r") as h:
        d = h["dset"]
        for i in range(d.shape[0]):
            if int(d[i]["planetNum"]) == planet:
                v = d[i]
                col = lambda name: (float(v[name][0]) if v[name].shape == (1,)
                                    else float(v[name]))
                return {
                    "period_d": col("at_period"),
                    "depth_ppm": col("at_depth"),
                    "rprorrs": col("at_rpDrstar"),
                    "snr": col("at_snr"),
                    "at_valid": int(v["at_valid"]),
                    "trp_valid": int(v["trp_valid"]),
                    "at_effflux": col("at_effflux"),
                    "ntransits": int(v["ntran"]),
                }
    return None


def _triage(jobdir: str, tic: int, planet: int) -> str:
    f = glob.glob(os.path.join(jobdir, "spoc_fluxtriage_*.txt"))
    if not f:
        return "?"
    for line in open(f[0]):
        parts = line.split()
        if len(parts) >= 4 and int(parts[0]) == tic and int(parts[1]) == planet:
            return parts[3].strip()
    return "?"


def _pages(jobdir: str, tic16: str, planet: int) -> dict:
    base = glob.glob(os.path.join(jobdir, "spocvet", "**",
                                  f"tess_{tic16}_{planet:02d}*-modshift.pdf"),
                     recursive=True)
    return {
        "alt_page": any(not re.search(r"_med-modshift\.pdf$", p) for p in base),
        "med_page": any(re.search(r"_med-modshift\.pdf$", p) for p in base),
    }


def _stats(jobdir: str, tic: int, planet: int) -> dict:
    res = {"alt_row": False, "med_row": False}
    for tag, key in (("alt", "alt_row"), ("med", "med_row")):
        pat = ("spoc_modshift_med_*.txt" if tag == "med" else "spoc_modshift_*.txt")
        for f in glob.glob(os.path.join(jobdir, pat)):
            if tag == "alt" and "med" in os.path.basename(f):
                continue
            for line in open(f):
                parts = line.split()
                if (len(parts) >= 2 and int(parts[0]) == tic
                        and int(parts[1]) == planet):
                    res[key] = True
                    break
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--tec-workdir", required=True)
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.csv)))
    out_rows = []
    for r in rows:
        uid = r["uid"].strip()
        m = re.match(r"^(\d+)-(\d+)-", uid)
        tic = int(r["target_id"].strip())
        planet = int(m.group(2)) if m else 1
        tic16 = f"{tic:016d}"
        jobdir = _find_jobdir(args.tec_workdir, tic16, planet)
        rec = _tce_row(jobdir, planet) if jobdir else None
        tri = _triage(jobdir, tic, planet) if jobdir else "?"
        pg = _pages(jobdir, tic16, planet) if jobdir else {"alt_page": False, "med_page": False}
        st = _stats(jobdir, tic, planet) if jobdir else {"alt_row": False, "med_row": False}
        out_rows.append({
            "uid": uid, "tic16": tic16, "planet": f"{planet:02d}",
            "jobdir": os.path.relpath(jobdir, os.getcwd()) if jobdir else "",
            "period_d": round(rec["period_d"], 5) if rec else "",
            "depth_ppm": round(rec["depth_ppm"], 2) if rec else "",
            "rp_over_rs": round(rec["rprorrs"], 5) if rec and rec["rprorrs"] > 0 else "",
            "dv_snr": round(rec["snr"], 2) if rec else "",
            "at_valid": rec["at_valid"] if rec else "",
            "at_effflux": round(rec["at_effflux"], 1) if rec else "",
            "ntransits": rec["ntransits"] if rec else "",
            "triage": tri,
            "tec_alt_page": int(pg["alt_page"]),
            "tec_med_page": int(pg["med_page"]),
            "tec_alt_stats": int(st["alt_row"]),
            "tec_med_stats": int(st["med_row"]),
            "tec_no_page": int(not pg["alt_page"] and not pg["med_page"]),
        })

    fields = list(out_rows[0].keys())
    out = args.out
    if out:
        with open(out, "w", newline="") as f:
            f.write(CSV_HEADER_COMMENT)
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(out_rows)
        print(f"wrote {len(out_rows)} rows -> {out}")
    else:
        w = csv.DictWriter(sys.stdout, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)


if __name__ == "__main__":
    main()
