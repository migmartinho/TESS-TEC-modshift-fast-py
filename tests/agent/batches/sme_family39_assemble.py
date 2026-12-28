#!/usr/bin/env python3
"""Assemble the SME package: one directory per TCE of the 39 difference
family, with the three reports (in-house port, local as-is TEC chain,
production) copied in as PDFs plus a per-TCE README.

Layout written under --out-dir (default runs/analysis/sme_family39_20261114),
grouped by issue type (adjudication bucket):

    01_engine_side_port_gap/<tic16>_p<n>/
    02_provenance_production_input/<tic16>_p<n>/
    03_borderline_threshold_straddle/<tic16>_p<n>/
    04_oe_not_run_single_parity/<tic16>_p<n>/
    05_no_asis_vetted_out/<tic16>_p<n>/
    <group>/README.md            (issue description + TCE index for the group)
    README.md                    (package index + status)

Each per-TCE directory holds:
        port_alt_report.pdf      (copied from the in-house 1k run)
        port_med_report.pdf
        port_alt_stats.json      (optional, if present)
        port_med_stats.json      (optional, if present)
        local_tec_alt_report.pdf (copied from the as-is TEC chain job)
        local_tec_med_report.pdf
        production_report.pdf    (copied from the TEV/MIT pages)
        README.md                (bucket, flipped verdict, tier delta, SME point)

The as-is TEC chain report is the ``tess_<tic16>_0<pn>[-med]-modshift.pdf``
file inside the job's ``spocvet/sector14-86/S-1/<ttt>/`` tree (note: the
``modshift`` entry in the job root is the C++ *executable*, not a report).

Sources (read-only):
  * in-house 1k run   runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/
  * as-is TEC batch 1 runs/tec/tec_asis_flips_20261112/jobs/   (25 of the 27)
  * as-is TEC batch 2 runs/tec/tec_asis_2tce_20261113/jobs/    (2 anchors)
  * as-is TEC batch 3 runs/tec/tec_asis_fam12_20261114/jobs/   (the 12 OE rows)
  * production pages  data/tev-mit-tec_1k-tces_s14s86_11-9-2026/
  * tier table        runs/analysis/sme_family39_20261114/tier_change_39.csv
  * 27 verdict values runs/tec/tec_asis_flips_20261112/README.md (CSV block)
  * OE-7 values       runs/test/cpp_oracle_oe7_20261114/oe7_summary.csv
  * OE-not-run values runs/analysis/relerror_1k_tevmit_20261109/onek_tevmit_vetting_flips.csv

Idempotent: re-running after the fam12 batch completes fills in the
pending local-TEC slots; stale top-level <tic16>_p<n>/ dirs left by the
old flat layout are removed on each run.

Usage
-----
    ./.venv/bin/python tests/agent/batches/sme_family39_assemble.py
"""
from __future__ import annotations

import csv
import io
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
INHOUSE_DIR = os.path.join(REPO, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
ASIS_DIRS = [
    os.path.join(REPO, "runs", "tec_asis_flips_20261112", "jobs"),
    os.path.join(REPO, "runs", "tec_asis_flips_20261112", "jobs_retry4"),
    os.path.join(REPO, "runs", "tec_asis_2tce_20261113", "jobs"),
    os.path.join(REPO, "runs", "tec_asis_fam12_20261114", "jobs"),
]
PROD_DIR = os.path.join(REPO, "data",
                        "tev-mit-tec_1k-tces_s14s86_11-9-2026")
FLIP_README = os.path.join(REPO, "runs", "tec_asis_flips_20261112", "README.md")
OE7_CSV = os.path.join(REPO, "runs", "cpp_oracle_oe7_20261114",
                       "oe7_summary.csv")
FLIP_CSV = os.path.join(REPO, "runs", "relerror_1k_tevmit_20261109",
                        "onek_tevmit_vetting_flips.csv")
OUT_DEFAULT = os.path.join(REPO, "runs", "sme_family39_20261114")
TIER_CSV = os.path.join(OUT_DEFAULT, "tier_change_39.csv")

FAMILY_39: List[tuple] = [
    # (tic, planet, group)
    (21024436, 1, "27-decisive"), (105999792, 2, "27-decisive"),
    (111221574, 1, "27-decisive"), (117262738, 1, "27-decisive"),
    (120422248, 2, "27-decisive"), (121111999, 1, "27-decisive"),
    (198162530, 2, "27-decisive"), (198416052, 1, "27-decisive"),
    (219851336, 1, "27-decisive"), (219865888, 1, "27-decisive"),
    (219886144, 1, "27-decisive"), (229640059, 2, "27-decisive"),
    (229978252, 2, "27-decisive"), (274696349, 1, "27-decisive"),
    (288347732, 1, "27-decisive"), (298664103, 1, "27-decisive"),
    (320930107, 1, "27-decisive"), (324596129, 1, "27-decisive"),
    (352040087, 1, "27-decisive"), (358018612, 1, "27-decisive"),
    (367520169, 3, "27-decisive"), (373202340, 6, "27-decisive"),
    (411607575, 1, "27-decisive"), (705254744, 1, "27-decisive"),
    (1551262666, 1, "27-decisive"), (102161004, 1, "27-decisive"),
    (1200080841, 1, "27-decisive"),
    (155005217, 1, "7-OE-straddle"), (219785632, 1, "7-OE-straddle"),
    (390021939, 2, "7-OE-straddle"), (154927164, 1, "7-OE-straddle"),
    (164832748, 1, "7-OE-straddle"), (233006700, 1, "7-OE-straddle"),
    (352284047, 1, "7-OE-straddle"),
    (198178340, 2, "5-OE-not-run"), (230015746, 1, "5-OE-not-run"),
    (357130705, 2, "5-OE-not-run"), (420113351, 5, "5-OE-not-run"),
    (427151794, 2, "5-OE-not-run"),
]

SME_POINT = {
    "27-decisive": ("The flipped branch/statistic below is the adjudicated "
                    "parity case for this TCE; the as-is TEC chain (unmodified "
                    "production code on the byte-identical SPOC input) was "
                    "used to separate provenance from engine differences."),
    "7-OE-straddle": ("The odd/even (OE) value sits within ~0.3-40 % of the "
                      "2.8 gate on one side; port OE equals the C++ OE to "
                      "<=0.3 % on the identical input, production is the "
                      "value outlier (or, for 390021939, all three agree to "
                      "0.3 % — a threshold straddle, not a systematic gap)."),
    "5-OE-not-run": ("Single-parity light curve: the in-house engine "
                     "honestly reports OE as 'not run' (sentinel 0.0); the "
                     "production number is a stale-tdepth fallback artifact. "
                     "Tier-neutral for all 5 (each is already pinned by "
                     "other tokens or by hasSec)."),
}

NOTED_POINT = {
    # bucket -> what the SME should say, per TCE
    "PROVENANCE": ("Verdict = PROVENANCE: as-is TEC ≈ port; the production "
                   "page ran on a different input state. The tier delta (if "
                   "any) reflects the production input, not a port "
                   "discrepancy."),
    "PROVENANCE (anchor)": ("Verdict = PROVENANCE (anchor case): as-is TEC ≈ "
                            "port. The production Tier 3 badge is backed at "
                            "full precision (class-B full-precision "
                            "residual) but was built on a different input; "
                            "the tier delta reflects that."),
    "PROVENANCE (OE)": ("Verdict = PROVENANCE: port OE == C++ OE (<=0.3 %), "
                        "production OE value is the outlier (different "
                        "input)."),
    "BORDERLINE (OE)": ("Verdict = BORDERLINE: all three values within 0.3 % "
                        "of the 2.8 gate — a near-threshold straddle on "
                        "different input vintages, not a systematic gap."),
    "ENGINE-SIDE": ("Verdict = ENGINE-SIDE: the port is the outlier on the "
                    "identical input. Root cause (measured): secondary/sigsec "
                    "path only — transit-window selection (Issue-1 family) "
                    "or secondary localization on a flat chi2 valley. See "
                    "runs/test/cpp_oracle_engine5_20261114/README.md."),
    "ENGINE-SIDE (anchor)": ("Verdict = ENGINE-SIDE (anchor case): the "
                             "canonical port-vs-TEC secondary/sigsec "
                             "discrepancy, root-caused in "
                             "runs/test/cpp_oracle_engine5_20261114/."),
    "NO-ASIS (vetted out)": ("Verdict = NO-ASIS: the unmodified chain "
                             "vetted this TCE out (SES/flux-triage) on this "
                             "input, so there is no as-is statistic; "
                             "production ran on a different input state."),
    "OE-NOT-RUN (port sentinel)": ("Verdict = OE-NOT-RUN: see group note "
                                   "above (honest 'not run' sentinel vs "
                                   "production stale-tdepth artifact)."),
}

# ---------------------------------------------------------------------------
# Package layout: one subdirectory per issue type (adjudication bucket)
# ---------------------------------------------------------------------------
GROUP_DIR_BY_PREFIX = (
    ("ENGINE-SIDE", "01_engine_side_port_gap"),
    ("BORDERLINE", "03_borderline_threshold_straddle"),
    ("OE-NOT-RUN", "04_oe_not_run_single_parity"),
    ("NO-ASIS", "05_no_asis_vetted_out"),
    ("PROVENANCE", "02_provenance_production_input"),
)
GROUP_ORDER = [
    "01_engine_side_port_gap",
    "02_provenance_production_input",
    "03_borderline_threshold_straddle",
    "04_oe_not_run_single_parity",
    "05_no_asis_vetted_out",
]
GROUP_UNKNOWN = "05_no_asis_vetted_out"

GROUP_TITLES = {
    "01_engine_side_port_gap":
        "Engine side: true port-vs-TEC engine differences (secondary/sigsec)",
    "02_provenance_production_input":
        "Provenance: production ran on different input; port tracks the as-is TEC chain",
    "03_borderline_threshold_straddle":
        "Borderline: near-threshold OE straddle (all engines within 0.3 % of the gate)",
    "04_oe_not_run_single_parity":
        "OE not run: single-parity light curves (the port's honest sentinel)",
    "05_no_asis_vetted_out":
        "No as-is reference: the chain was vetted out on identical input",
}

GROUP_BLURB = {
    "01_engine_side_port_gap": (
        "For these TCEs the in-house port is the outlier on the byte-identical "
        "input: the C++ (TEC) secondary/sigsec path disagrees with the port. "
        "Measured root cause (`runs/test/cpp_oracle_engine5_20261114/README.md`): "
        "3 of the 5 are transit-window selection (Issue-1 family), 2 of the 5 "
        "are secondary localization on a flat chi-square valley. Tier impact: "
        "**117262738 p1** and **1200080841 p1** (both T2→T3) are the only "
        "port-attributable tier changes in the whole 39 family."),
    "02_provenance_production_input": (
        "For all 27 TCEs the as-is TEC chain (unmodified production code on "
        "the byte-identical SPOC input) tracks the in-house port to within "
        "noise — the *production* page is the outlier, because it was built "
        "on a different input state (different DVT / light-curve vintage). "
        "21 TCEs are Uniq/HasSec verdict flips (including anchor **288347732 "
        "p1**, whose production Tier-3 badge is backed at full precision); "
        "6 are OE value straddles (port OE == C++ OE to ≤0.3 %). Every tier "
        "delta in this group is a production-input effect, not a port "
        "defect."),
    "03_borderline_threshold_straddle": (
        "**390021939 p2**: port, C++ oracle, and production agree all within "
        "0.3 % of the 2.8 OE gate — a genuine near-threshold straddle across "
        "input vintages, not a systematic gap. The tier delta (T1→T2 at gate "
        "2.8) would flip at the alternate gate (4.0, used when SPOC SNR > "
        "30); this TCE's SNR = 7.5 resolves to 2.8, so the delta holds."),
    "04_oe_not_run_single_parity": (
        "For all 5 TCEs the S14–S86 light curve has transits in **only one** "
        "OE parity class (the other class falls inside data gaps) — see "
        "`five_no_oddeven_report.md`. The port therefore reports OE as "
        "'not run' (sentinel 0.0, `inhouse/modshift_page.py` L900-904); the "
        "C++ `OE()` has no not-run path and falls back to the main-pass "
        "depth (`code/modshift.cpp` L394-462), so production prints a "
        "stale-tdepth precision artifact (3.3–12.8), not an odd/even "
        "signal. **None of the 5 changes tier** (each is already pinned by "
        "UniqDV / centroid / PDC / hasSec). Note: for **420113351 p5** the "
        "as-is chain itself stopped at `ses_mes` on this input (see its job "
        "dir), so there is deliberately no local TEC report for that TCE — "
        "the pipeline rejects this light-curve state before modshift."),
    "05_no_asis_vetted_out": (
        "**219886144 p1**: the unmodified TEC chain, run on the byte-"
        "identical input, vetted this TCE out (SES/flux-triage) before "
        "modshift produced comparable statistics — so there is deliberately "
        "no as-is report here. The production badge (Tier 3, hasSec) was "
        "built on a different input state; the tier delta (T3→T1 with the "
        "port's verdicts) is context, not a port defect."),
}

GROUP_SHOWCASE = {
    "01_engine_side_port_gap":
        ("Start with **102161004 p1** (anchor — the cleanest three-way "
         "comparison) and **117262738 p1** (shows the tier consequence)."),
    "02_provenance_production_input":
        ("Start with **288347732 p1** (anchor — the largest production "
         "statistics, Tier-3 badge backed at full precision) and "
         "**198416052 p1** (smallest flip, FRed)."),
    "03_borderline_threshold_straddle":
        ("Single TCE — put the three OE values side by side against the 2.8 "
         "gate."),
    "04_oe_not_run_single_parity":
        ("Start with **198178340 p2** (production OE 12.8 — the largest "
         "artifact; the port shows 'not run')."),
    "05_no_asis_vetted_out":
        ("Single TCE — production page vs port page; no local TEC report "
         "exists by design (vetted out)."),
}


def _group_of(bucket: str) -> str:
    """Map an adjudication bucket string to its package directory."""
    for prefix, gdir in GROUP_DIR_BY_PREFIX:
        if prefix in bucket:
            return gdir
    return GROUP_UNKNOWN


def _tic16(tic: int) -> str:
    return f"{tic:016d}"


def _read_flip_csv() -> Dict[str, Dict[str, str]]:
    lines = [l for l in open(FLIP_CSV, encoding="utf-8")
             if not l.startswith("#") and l.strip()]
    hdr = lines[0].rstrip("\r\n").split(",")
    out = {}
    for r in csv.reader(lines[1:]):
        d = dict(zip(hdr, r))
        out[f"{int(int(d['tic'])):016d}:{int(d['planet'])}"] = d
    return out


def _read_27_verdicts() -> Dict[str, Dict[str, str]]:
    txt = open(FLIP_README, encoding="utf-8").read()
    start = txt.find("tic,planet,bucket,flipped_branch,flipped_stat,")
    out: Dict[str, Dict[str, str]] = {}
    for line in txt[start:].splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        if not parts[0].isdigit():
            break
        if len(parts) < 7:
            break
        key = f"{int(parts[0]):016d}:{parts[1].lstrip('p')}"
        out[key] = {"bucket": parts[2], "branch": parts[3],
                    "stat": parts[4], "inhouse": parts[5],
                    "asis": parts[6], "production": parts[7]}
    return out


def _read_oe7() -> Dict[str, Dict[str, str]]:
    lines = [l for l in open(OE7_CSV, encoding="utf-8")
             if not l.startswith("#") and l.strip()]
    hdr = lines[0].rstrip("\r\n").split(",")
    out = {}
    for r in csv.reader(lines[1:]):
        d = dict(zip(hdr, r))
        out[f"{d['tic']}:{int(d['planet'])}"] = d
    return out


def _find_local_tec(tic: int, pn: int) -> Dict:
    """Locate the as-is report PDFs for a TCE.

    Returns a dict with key ``state``:
      * ``"found"``         — at least one (alt/med) PDF exists;
      * ``"not_produced"``  — the as-is job ran on this input but produced
                              no modshift report (e.g. the chain failed /
                              vetted out before modshift);
      * ``"missing"``       — no as-is job directory at all (batch may
                              still be running, or never run).
    """
    t16 = _tic16(tic)
    folder = f"{t16}_p{pn}_S14-86_2min"
    for root in ASIS_DIRS:
        base = os.path.join(root, folder)
        if not os.path.isdir(base):
            continue
        found: Dict[str, Optional[str]] = {}
        for pat, label in ((f"tess_{t16}_0{pn}-modshift.pdf", "alt"),
                           (f"tess_{t16}_0{pn}_med-modshift.pdf", "med")):
            hits = list(_walk(base, pat))
            found[label] = hits[0] if hits else None
        if any(found.values()):
            return {"state": "found", "alt": found["alt"],
                    "med": found["med"], "root": root, "folder": folder}
    for root in ASIS_DIRS:
        base = os.path.join(root, folder)
        if os.path.isdir(base):
            return {"state": "not_produced", "alt": None, "med": None,
                    "root": root, "folder": folder}
    return {"state": "missing", "alt": None, "med": None}


def _walk(base: str, name: str):
    for dirpath, _dirnames, filenames in os.walk(base):
        for f in filenames:
            if f == name:
                yield os.path.join(dirpath, f)


def _copy(src: Optional[str], dst: str) -> bool:
    if not src or not os.path.isfile(src):
        return False
    shutil.copy2(src, dst)
    return True


def main() -> int:
    tier: Dict[str, dict] = {}
    if os.path.isfile(TIER_CSV):
        lines = [l for l in open(TIER_CSV, encoding="utf-8")
                 if not l.startswith("#") and l.strip()]
        hdr = lines[0].rstrip("\r\n").split(",")
        for r in csv.reader(lines[1:]):
            d = dict(zip(hdr, r))
            tier[f"{d['tic']}:{int(d['planet'])}"] = d
    else:
        print(f"WARNING: {TIER_CSV} missing; run tevmit_39_tier_change.py "
              "first", file=sys.stderr)
    flip = _read_flip_csv()
    verdicts = _read_27_verdicts()
    oe7 = _read_oe7()

    out_dir = OUT_DEFAULT
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Remove per-TCE dirs left by the previous (flat) layout.
    stale = [e for e in os.listdir(out_dir)
             if re.fullmatch(r"\d{16}_p\d+", e)
             and os.path.isdir(os.path.join(out_dir, e))]
    for e in stale:
        shutil.rmtree(os.path.join(out_dir, e))
    if stale:
        print(f"removed {len(stale)} stale flat-layout TCE dirs",
              file=sys.stderr)

    index_rows = []
    pending_local: List[str] = []
    for tic, pn, group in FAMILY_39:
        t16 = _tic16(tic)
        key = f"{t16}:{pn}"
        tr = tier.get(key, {})
        bucket = tr.get("bucket", group)
        gdir = _group_of(bucket)
        ddir = os.path.join(out_dir, gdir, f"{t16}_p{pn}")
        os.makedirs(ddir, exist_ok=True)
        copied = []

        # --- port ---
        srcdir = os.path.join(INHOUSE_DIR, f"{t16}_S14-86_2min")
        for fx in ("alt", "med"):
            s = os.path.join(srcdir, f"dvt_{t16}_p{pn}_{fx}.pdf")
            if _copy(s, os.path.join(ddir, f"port_{fx}_report.pdf")):
                copied.append(f"port_{fx}_report.pdf")
            sj = os.path.join(srcdir, f"dvt_{t16}_p{pn}_{fx}.stats.json")
            if _copy(sj, os.path.join(ddir, f"port_{fx}_stats.json")):
                copied.append(f"port_{fx}_stats.json")

        # --- local TEC ---
        lt = _find_local_tec(tic, pn)
        for label in ("alt", "med"):
            dst = os.path.join(ddir, f"local_tec_{label}_report.pdf")
            if _copy(lt.get(label), dst):
                copied.append(f"local_tec_{label}_report.pdf")
            elif lt.get("state") == "missing":
                pending_local.append(f"{t16}_p{pn} ({label})")

        # --- production ---
        prod_pdf = os.path.join(PROD_DIR, f"tec-s0086-{t16}-0{pn}.pdf")
        if _copy(prod_pdf, os.path.join(ddir, "production_report.pdf")):
            copied.append("production_report.pdf")
        else:
            print(f"WARNING: production PDF missing for {key}: {prod_pdf}",
                  file=sys.stderr)

        # --- README ---
        lines: List[str] = [
            f"# TIC {tic} p{pn} — S14-86 (2-min) — {group} family",
            "",
            f"| item | value |",
            f"|---|---|",
            f"| bucket (adjudication) | {bucket} |",
            f"| group | {group} (39-TCE difference set) |",
            f"| TEC (production) tier | Tier {tr.get('tec_tier', '?')} "
            f"({tr.get('tec_tokens', '?')}) |",
            f"| PORT tier (same rule, port verdicts) | "
            f"Tier {tr.get('port_tier', '?')} ({tr.get('port_tokens', '?')}) |",
            f"| tier delta | **{str(tr.get('delta', '?')).replace('->', '→')}** |",
        ]
        if key in verdicts:
            v = verdicts[key]
            lines.append(f"| flipped verdict | {v['branch']}-branch "
                         f"{v['stat']}: in-house **{v['inhouse']}** · "
                         f"as-is TEC **{v['asis']}** · production "
                         f"**{v['production']}** |")
        if key in oe7:
            o = oe7[key]
            lines.append(f"| OE (odd/even) | {o['branch']}: in-house "
                         f"**{o['in_house_1108']}** · C++ **{o['cpp']}** · "
                         f"production **{o['production']}** |")
        if group == "5-OE-not-run" and key in flip:
            f = flip[key]
            lines.append(f"| OE (odd/even) | production alt/med "
                         f"**{f.get('oe_p_Alt', '?')} / "
                         f"{f.get('oe_p_DV', '?')}** · in-house "
                         f"**0.00 / 0.00 (not run)** |")
        lines.append(f"| SME point | {NOTED_POINT.get(bucket, '')} "
                     f"{SME_POINT[group]} |")
        lines += [
            "",
            "## Files",
            "",
        ]
        for c in copied:
            lines.append(f"- `{c}`")
        if not any(c.startswith("local_tec") for c in copied):
            if "NO-ASIS" in bucket:
                lines.append("- local TEC report: **N/A** — the unmodified "
                             "as-is chain *vetted this TCE out* "
                             "(SES/flux-triage) on this input, so it "
                             "produced no modshift report to show.")
            elif lt.get("state") == "not_produced":
                job_rel = os.path.relpath(
                    os.path.join(lt["root"], lt["folder"]), REPO)
                lines.append("- local TEC report: **NOT PRODUCED** — the "
                             "as-is chain ran on this input but stopped "
                             "before modshift (see the failed step log in "
                             f"`{job_rel}/steps`), so there is no as-is "
                             "report to compare for this TCE. This is "
                             "additional evidence the pipeline itself "
                             "rejects this light-curve state, independent "
                             "of the OE quirk.")
            else:
                lines.append("- local TEC report: **PENDING** — as-is TEC "
                             "batch (`runs/tec/tec_asis_fam12_20261114/`) still "
                             "running; re-run "
                             "`tests/agent/batches/sme_family39_assemble.py` "
                             "after it completes.")
        lines += [
            "",
            "## File origins",
            "",
            "- port `*_report.pdf` — in-house port, "
            "`runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/`",
            "- `local_tec_*_report.pdf` — unmodified TEC chain (as-is), "
            "same SPOC input as the port",
            "- `production_report.pdf` — TEV/MIT published page, "
            "`data/tev-mit-tec_1k-tces_s14s86_11-9-2026/`",
            "",
            f"_package assembled {stamp} by "
            f"`tests/agent/batches/sme_family39_assemble.py`_",
        ]
        open(os.path.join(ddir, "README.md"), "w",
             encoding="utf-8").write("\n".join(lines) + "\n")
        ok = any(c.startswith("local_tec") for c in copied)
        index_rows.append({
            "tic": tic, "pn": pn, "group": group, "bucket": bucket,
            "gdir": gdir, "delta": str(tr.get("delta", "?")),
            "tec_tier": tr.get("tec_tier", "?"),
            "port_tier": tr.get("port_tier", "?"), "ok": ok,
            "local_state": lt.get("state", "missing"),
        })

    # --- per-group READMEs ---
    def _status(row: dict) -> str:
        if row["ok"]:
            return "yes"
        if "NO-ASIS" in row["bucket"]:
            return "N/A (vetted out)"
        if row.get("local_state") == "not_produced":
            return "not produced (chain fail)"
        return "PENDING (as-is batch)"

    by_group: Dict[str, List[dict]] = {g: [] for g in GROUP_ORDER}
    for row in index_rows:
        by_group.setdefault(row["gdir"], []).append(row)
    for g in sorted(by_group):
        rows = by_group[g]
        lines = [
            f"# {g}",
            "",
            f"**{GROUP_TITLES[g]}**",
            "",
            GROUP_BLURB[g],
            "",
            f"**How to showcase:** {GROUP_SHOWCASE[g]}",
            "",
            f"## TCEs in this group ({len(rows)})",
            "",
            "| TCE | TEC tier (prod) | PORT tier | tier delta | local TEC |",
            "|---|---|---|---|---|",
        ]
        for row in sorted(rows, key=lambda r: (int(r["tic"]), r["pn"])):
            lines.append(
                f"| {row['tic']} p{row['pn']} | Tier {row['tec_tier']} | "
                f"Tier {row['port_tier']} | "
                f"{row['delta'].replace('->', '→')} | "
                f"{_status(row)} |")
        open(os.path.join(out_dir, g, "README.md"), "w",
             encoding="utf-8").write("\n".join(lines) + "\n")

    # --- top-level index ---
    idx = [
        "# SME package — 39-TCE difference family (S14-86, 2-min, paged)",
        "",
        f"assembled {stamp}. The 39 TCEs of the 612 paged (S14-86, 2-min) "
        "where at least one of the six modshift verdicts differs between "
        "the in-house port and the TEC production run. TCEs are organized "
        "**by issue type** — one subdirectory per adjudicated issue — so "
        "each class of difference has its own showcase: a group README "
        "with the explanation and the TCE index, plus one self-contained "
        "directory per TCE (in-house port / as-is TEC / production report "
        "sets, copied — the tree travels standalone).",
        "",
        "## Groups (one directory per issue type)",
        "",
        "| directory | issue | TCEs |",
        "|---|---|---|",
    ]
    for g in GROUP_ORDER:
        rows = by_group.get(g, [])
        if rows:
            idx.append(f"| `{g}/` | {GROUP_TITLES[g]} | {len(rows)} |")
    idx += [
        "",
        "## The 39 (composition)",
        "",
        "- **5 ENGINE-SIDE** — genuine port-vs-TEC (secondary/sigsec) "
        "differences (`01_engine_side_port_gap/`)",
        "- **27 PROVENANCE** — production ran on different input; the as-is "
        "TEC chain tracks the port (`02_provenance_production_input/`)",
        "- **1 BORDERLINE** — near-threshold OE straddle "
        "(`03_borderline_threshold_straddle/`)",
        "- **5 OE-not-run** — single-parity light curves; honest 'not run' "
        "sentinel vs production stale-tdepth artifact "
        "(`04_oe_not_run_single_parity/`; `five_no_oddeven_report.md`)",
        "- **1 NO-ASIS** — as-is chain vetted out "
        "(`05_no_asis_vetted_out/`)",
        "",
        "## Tier impact (the headline for SMEs)",
        "",
        "See `tier_change_39.md` (paste-ready) and `tier_change_39.csv`. "
        "**18/39 (2.9 % of the 612 paged TCEs) end in a different Tier** — "
        "6 port-higher, 12 port-lower; only 2 of those (117262738 p1, "
        "1200080841 p1 — both T2→T3, group 01) are port-attributable "
        "engine differences. 2 depend on the OE threshold (219785632, "
        "390021939 — T1→T2 at 2.8 only; 390021939's SPOC SNR = 7.5 "
        "resolves to 2.8).",
        "",
        "## All 39",
        "",
        "| TCE | group | bucket | tier delta | local TEC |",
        "|---|---|---|---|---|",
    ]
    ordered = sorted(index_rows,
                     key=lambda r: (GROUP_ORDER.index(r["gdir"]),
                                    int(r["tic"]), int(r["pn"])))
    for row in ordered:
        idx.append(f"| {row['tic']} p{row['pn']} | {row['gdir']}/ | "
                   f"{row['bucket']} | {row['delta'].replace('->', '→')} | "
                   f"{_status(row)} |")
    if pending_local:
        idx += ["",
                f"_local TEC pending ({len(pending_local)} slots): as-is "
                f"batch `runs/tec/tec_asis_fam12_20261114/`; re-run the "
                f"assembler after it completes._"]
    idx.append("")
    open(os.path.join(out_dir, "README.md"), "w",
         encoding="utf-8").write("\n".join(idx) + "\n")
    n_groups = sum(1 for g in GROUP_ORDER if by_group.get(g))
    print(f"assembled {len(index_rows)} TCE dirs in {n_groups} groups "
          f"under {out_dir}")
    print(f"local TEC pending: {len(pending_local)} slots "
          f"({len({p.split(' (')[0] for p in pending_local})} TCEs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
