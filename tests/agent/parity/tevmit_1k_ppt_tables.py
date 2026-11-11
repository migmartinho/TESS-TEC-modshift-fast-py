"""Write PowerPoint-ready vetting-flip summary tables (CSV with ``#`` headers).

Two deliverable tables, derived from the same sources as the 2026-11-09/10
analysis (the gate is the transcribed production gate from
``tevmit_1k_adjudicate.py``; OE is bracketed at 2.8 and 4.0 because per-TCE
SPOC SNR is not in these tables):

* ``vetting_by_tier_612.csv``    -- 612 paged TCEs, per-test (Uniq / HasSec /
  OE@2.8 / OE@4.0) x production-tier cross-tab, flag-level direction counts
  (port-flags-TEC-clean / TEC-flags-port-clean; the "both" column is not
  published here by SME request -- a TCE may still appear in two flag rows,
  e.g. 219886144 p1 and 352040087 p1 fire both tests on one side).
* ``vetting_no_production_388.csv`` -- the 388 rows with no production
  modshift page (81 SILENT + 250 flux-triage + 57 unfiled Tier-3); one-way
  "does the port put them in a flag bucket at all" counts.

Both files carry a ``#`` provenance header block (AGENTS.md Outputs rule).
"""
from __future__ import annotations

import csv
import datetime as _dt
import os
import sys

CPR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
BASE = os.path.join(CPR, "runs", "relerror_1k_tevmit_20261109")
MASTER = os.path.join(CPR, "runs", "tevmit_1k_20261109", "tevmit_1k_master_20261109.csv")
sys.path.insert(0, os.path.join(CPR, "tests", "agent", "parity"))
from tevmit_1k_adjudicate import _num, sig_sec, uniq_bad  # noqa: E402

GENERATOR = "tests/agent/parity/tevmit_1k_ppt_tables.py"


def _load(path: str) -> dict[tuple[int, int], dict]:
    with open(path) as fh:
        rows = csv.DictReader(line for line in fh if not line.lstrip().startswith("#"))
        return {(int(r["tic"]), int(r["planet"])): r for r in rows}


def _gate(row: dict, br: str) -> tuple[bool, bool] | None:
    """Replay the deployed Uniq/HasSec gate on one branch's 15-stat block."""
    v = {k: _num(row.get(f"{br}_{k}")) for k in ("pri", "sec", "ter", "pos", "fa1", "fa2", "fred")}
    if any(x is None for x in v.values()):
        return None
    return (uniq_bad(v["pri"], v["sec"], v["ter"], v["pos"], v["fa1"], v["fa2"], v["fred"]),
            sig_sec(v["pri"], v["sec"], v["ter"], v["pos"], v["fa1"], v["fa2"], v["fred"]))


def _fire(ih_row: dict | None, br: str, gi: int) -> bool:
    if ih_row is None:
        return False
    g = _gate(ih_row, br)
    return bool(g and g[gi])


def _ih_any(k: tuple[int, int], gi: int, ih: dict) -> bool:
    return any(_fire(ih.get(k), br, gi) for br in ("alt", "med"))


def _ih_oe(k: tuple[int, int], T: float, ih: dict) -> bool:
    if k not in ih:
        return False
    for br in ("alt", "med"):
        x = _num(ih[k].get(f"{br}_odd_evn"))
        if x is not None and float(x) > T:
            return True
    return False


def _tp_any(k: tuple[int, int], gi: int, tp: dict) -> bool:
    return any(_fire(tp.get(k), br, gi) for br in ("alt", "med"))


def _tp_oe(k: tuple[int, int], T: float, tp: dict) -> bool:
    if k not in tp:
        return False
    for br in ("alt", "med"):
        x = _num(tp[k].get(f"{br}_odd_evn"))
        if x is not None and float(x) > T:
            return True
    return False


def _header(first: str, cols: str, extra: str = "", oe_txt: str = "OE resolved per TCE (tce_model_snr <= 30 ? 2.8 : 4.0)") -> list[list[str]]:
    ts = _dt.datetime.now().isoformat(timespec="seconds")
    lines = [
        first,
        f"timestamp: {ts}",
        f"generated_by: {GENERATOR} (2026-11-10, updated 2026-11-10)",
        "parameters: same deployed gates (code/modshift_test.py L576-626) replayed on both "
        f"pipelines' own 15-stat blocks per variant; {oe_txt}; 'flag fires' = fires on ANY variant (alt/med)",
        f"columns: {cols}",
    ]
    if extra:
        lines.append(extra)
    return [[l] for l in lines]


def _snr_map(catalog: str) -> dict[tuple[int, int], float] | None:
    """Per-TCE SPOC-model SNR from the SPOC 2-min TCE catalog (uid = <tic>-<p>-S14-86)."""
    if not os.path.exists(catalog):
        return None
    import pandas as pd
    df = pd.read_csv(catalog, usecols=["uid", "tce_model_snr"])
    out: dict[tuple[int, int], float] = {}
    suffix = "-S14-86"
    for uid, v in zip(df["uid"], df["tce_model_snr"]):
        if not isinstance(uid, str) or v != v or not uid.endswith(suffix):
            continue
        tic_s, pl_s = uid[:-len(suffix)].rsplit("-", 1)
        out[(int(tic_s), int(float(pl_s)))] = float(v)
    return out


CATALOG = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/data/Ephemeris_tables/"
           "TESS/tess_spoc_2min/tess-spoc-2min-tces-dv_s1-s98_new-labels_7-14-2026.csv")


def main() -> None:
    ih = _load(os.path.join(BASE, "inhouse_1k_stats.csv"))
    tp = _load(os.path.join(BASE, "tecprod_1k_stats.csv"))
    M = _load(MASTER)
    paged = {k: v for k, v in M.items() if v["prod_page"] == "paged"}
    SNR = _snr_map(CATALOG)

    def _oe_pair(k: tuple[int, int], T: float) -> tuple[bool, bool]:
        return (_ih_oe(k, T, ih), _tp_oe(k, T, tp))

    # ---- Table A: 612 paged, per test x tier x direction ----------------
    out_rows: list[list[str]] = []
    for flag, gi in (("Uniq", 0), ("HasSec", 1)):
        for tier in ("Tier 1", "Tier 2", "Tier 3"):
            ks = [k for k, v in paged.items() if v["prod_tier"].strip() == tier]
            po = sum(1 for k in ks if _ih_any(k, gi, ih) and not _tp_any(k, gi, tp))
            te = sum(1 for k in ks if _tp_any(k, gi, tp) and not _ih_any(k, gi, ih))
            out_rows.append([flag, tier, str(len(ks)), str(po), str(te)])
    if SNR is not None:
        for tier in ("Tier 1", "Tier 2", "Tier 3"):
            ks = [k for k, v in paged.items() if v["prod_tier"].strip() == tier]
            po = te = 0
            for k in ks:
                T = 4.0 if SNR.get(k, 0.0) > 30 else 2.8
                p, t = _oe_pair(k, T)
                if p and not t:
                    po += 1
                if t and not p:
                    te += 1
            out_rows.append(["OE (SNR-resolved)", tier,
                             str(sum(1 for k, v in paged.items() if v["prod_tier"].strip() == tier)),
                             str(po), str(te)])
    else:
        for T in (2.8, 4.0):
            for tier in ("Tier 1", "Tier 2", "Tier 3"):
                ks = [k for k, v in paged.items() if v["prod_tier"].strip() == tier]
                po = sum(1 for k in ks if _ih_oe(k, T, ih) and not _tp_oe(k, T, tp))
                te = sum(1 for k in ks if _tp_oe(k, T, tp) and not _ih_oe(k, T, ih))
                out_rows.append([f"OE @{T}", tier, str(len(ks)), str(po), str(te)])

    pA = os.path.join(BASE, "vetting_by_tier_612.csv")
    oe_note = ("OE SNR-resolved via tce_model_snr from the SPOC 2-min TCE catalog "
               "(line = 2.8 if SNR <= 30 else 4.0; 5 of the 9 TEC-strict have in-house "
               "OE = 0.0, i.e. the OE test did not run in-house)") if SNR is not None else \
               ("WARNING: OE left bracketed at 2.8/4.0 -- SPOC SNR catalog not found")
    with open(pA, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerows(_header(
            "# vetting-flip by production tier -- SME table A, 612 paged TCEs, flag on ANY variant",
            "flag,prod_tier,n_tces,port_flags_TEC_clean,TEC_flags_port_clean",
            "note: rows sum to more than the TCE count because a TCE can flip on two "
            "tests (219886144 p1 and 352040087 p1 are TEC-only on both Uniq and HasSec); "
            "TCE level: parity (headline) = 573/612 (93.6 %) agree on ALL modshift "
            "verdicts (Uniq/HasSec/OE x alt/med); 39 (6.4 %) differ on >=1 gate x branch "
            "verdict = 27 decisive (6 port-strict + 14 TEC-strict + 7 same-test/other-branch) "
            "+ 15 OE (6/9) - 3 overlap.  Roll-ups: 32 (5.2 %) test-set level, 25 (4.1 %) "
            "modshift-tier level.  Operational context only (NOT a parity metric - other "
            "stages' tokens already pin 11 of the 39, e.g. 411607575 p1 by CenTIC_, "
            "705254744 p1 by CenOOT_CenTIC_RpBig_): 14 (2.3 %) final production-tier "
            "changes = 6 port-higher (incl. 219851336 p1 T1->T3) + 8 Tier-3 drops "
            "(+1 class-B, 288347732 p1). " + oe_note,
            oe_txt="OE resolved per TCE (tce_model_snr <= 30 ? 2.8 : 4.0; SPOC 2-min TCE catalog)" if SNR is not None
            else "WARNING: OE left bracketed at 2.8 / 4.0 (SPOC SNR catalog not found)",
        ))
        w.writerow(["flag", "prod_tier", "n_tces", "port_flags_TEC_clean", "TEC_flags_port_clean"])
        w.writerows(out_rows)
    print("wrote", pA)

    # ---- Table B: 388 no-production -------------------------------------
    groups = (
        ("SILENT (prod chain ran, no modshift page)", lambda v: v["prod_page"] == "SILENT"),
        ("SILENT - prod Tier 1", lambda v: v["prod_page"] == "SILENT" and v["prod_tier"].strip() == "Tier 1"),
        ("SILENT - prod Tier 2", lambda v: v["prod_page"] == "SILENT" and v["prod_tier"].strip() == "Tier 2"),
        ("SILENT - prod Tier 3", lambda v: v["prod_page"] == "SILENT" and v["prod_tier"].strip() == "Tier 3"),
        ("NO-REPORT - flux triage (no pass)", lambda v: v["prod_page"] == "NO-REPORT" and v["prod_tier"].startswith("Flux")),
        ("NO-REPORT - unfiled Tier 3", lambda v: v["prod_page"] == "NO-REPORT" and v["prod_tier"].strip() == "Tier 3"),
    )
    rowsB: list[list[str]] = []
    for name, pred in groups:
        ks = [k for k, v in M.items() if pred(v)]
        qu = sum(1 for k in ks if _ih_any(k, 0, ih))
        qh = sum(1 for k in ks if _ih_any(k, 1, ih))
        o28 = sum(1 for k in ks if _ih_oe(k, 2.8, ih))
        o40 = sum(1 for k in ks if _ih_oe(k, 4.0, ih))
        qa = sum(1 for k in ks if _ih_any(k, 0, ih) or _ih_any(k, 1, ih) or _ih_oe(k, 2.8, ih))
        rowsB.append([name, str(len(ks)), str(qu), str(qh), str(o28), str(o40), str(qa)])

    pB = os.path.join(BASE, "vetting_no_production_388.csv")
    with open(pB, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerows(_header(
            "# port flag bucketing -- 388 TCEs with NO production modshift page (SME table B)",
            "population,n_tces,port_uniq,port_hassec,port_oe_gt_2.8,port_oe_gt_4.0,port_any_flag",
            "one-directional only: TEC has no modshift verdict on these rows, so there are "
            "no flips, only 'does the port fire a flag at all'; SILENT = honest port-stricter "
            "bucket, flux-triage = coverage (TEC vetoed before the stat stage), unfiled T3 = "
            "same camp as TEC's Tier-3 verdict.",
            oe_txt="OE reported as separate >2.8 and >4.0 buckets (SNR line per TCE applies to "
            "verdict flips, not these one-way buckets)",
        ))
        w.writerow(["population", "n_tces", "port_uniq", "port_hassec",
                    "port_oe_gt_2.8", "port_oe_gt_4.0", "port_any_flag"])
        w.writerows(rowsB)
    print("wrote", pB)


if __name__ == "__main__":
    main()
