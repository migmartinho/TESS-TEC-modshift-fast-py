#!/usr/bin/env python
"""1k spot-check: re-run 12 S14‑86 TCEs on current main; compare to (a) the
recorded 2026‑11‑08 1k run and (b) the 1k vs‑TEC baseline cells CSV.

Questions answered
------------------
1. Do the 2026‑11‑20/21 changes (G1 decline, G2 product acquisition, G4
   hygiene) alter the 1k statistic conclusions?  -> per-stat relative diff of
   new values vs the recorded old values (expect last-digit BLAS wobble only,
   i.e. |rel diff| < 1e‑8) and vs TEC (expect within_1pct/within_5pct verdicts
   unchanged).
2. Does the F19 depth<=0 class now decline instead of page-fabrication? ->
   342332827‑p2 must be `declined` (no stats), matching TEC's non-paging.

Run: ``.venv/bin/python tests/agent/spotcheck/compare_1k_spot.py [new_workdir]``
(default new_workdir = runs/test/spotcheck_1k_revalidate_20261123)
"""

import csv
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   os.pardir, os.pardir, os.pardir))
OLD = os.path.join(ROOT, "runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/per-target-results")
BASE_CSV = os.path.join(ROOT, "runs/analysis/relerror_1k_tevmit_20261109/onek_tevmit_fullprec_relerror_cells.csv")
_PICK_LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "spot_pick.json")
_PICK_TMP = "/tmp/opencode/spot_pick.json"
PICKS = json.load(open(_PICK_LOCAL if os.path.exists(_PICK_LOCAL) else _PICK_TMP))
NEW = sys.argv[1] if len(sys.argv) > 1 else \
    os.path.join(ROOT, "runs/test/spotcheck_1k_revalidate_20261123")

# baseline 'stat' column -> new stats.json 'stats' key
KEYMAP = {"pri": "sigpri", "sec": "sigsec", "ter": "sigter",
          "pos": "sigpos", "fa1": "sigfa1", "fa2": "sigfa2", "fred": "fred",
          "pri_ter": "sigpri_sigter", "pri_pos": "sigpri_sigpos",
          "sec_ter": "sigsec_sigter", "sec_pos": "sigsec_sigpos",
          "odd_evn": "sigoe", "dmm": "dmm", "shape": "shape", "tat": "siglr"}


def baseline_cells() -> dict:
    """(tic, planet, sector_run, branch, stat) -> row from the cells CSV."""
    with open(BASE_CSV) as f:
        lines = [line for line in f if not line.lstrip().startswith("#")]
    rd = csv.DictReader(lines)
    out = {}
    for r in rd:
        k = (r["tic"], r["planet"], r["sector_run"], r["branch"], r["stat"])
        out[k] = r
    return out


def find_stats(outdir: str, tic16: str, pn: int, branch: str,
               new_naming: bool = False):
    stem_new = f"modshift_{tic16}_{pn:02d}_S14-86_2min_{branch}"
    stem_old = f"dvt_{tic16}_p{pn}_{branch}"
    for stem in ((stem_new, stem_old) if new_naming else (stem_old, stem_new)):
        # post-2026-11-24 runs nest job folders under targets/; earlier run
        # records have them at the workdir root -- try both.
        for prefix in (os.path.join(outdir, "targets"), outdir):
            pat = os.path.join(prefix, f"{tic16}_S14-86_2min", stem + ".stats.json")
            got = glob.glob(pat)
            if got:
                return got[0]
    return None


def rel(a: float, b: float) -> float:
    if b == 0 and a == 0:
        return 0.0
    if b == 0:
        return float("inf")
    return (a - b) / abs(b)


def main() -> int:
    base = baseline_cells()
    rows = []
    fails = []
    tol_map = {"1": 0.01, "5": 0.05}

    def within(v: float, t: float, tol: float) -> bool:
        """Mirror the baseline's within_1pct/within_5pct booleans."""
        if t == 0 and v == 0:
            return True
        if t == 0:
            return False
        return abs((v - t) / t) <= tol

    for p in PICKS:
        tic = str(int(p["tic"]))
        tic16 = tic.zfill(16)
        pn = p["planet"]
        is_f19 = "F19" in p.get("why", "")
        # ---- old recorded run (2026-11-08) + new rerun (current main) ----
        for branch in ("alt", "med"):
            old_f = find_stats(OLD, tic16, pn, branch)
            new_f = find_stats(NEW, tic16, pn, branch, new_naming=True)
            if is_f19:
                if new_f is not None:
                    fails.append(f"{tic}-p{pn}: F19 class still PAGED (expected decline)")
                if old_f is None:
                    fails.append(f"{tic}-p{pn}: expected recorded old page, not found")
                rows.append(f"{tic}-p{pn} {branch:<3} F19-class: "
                            f"{'OLD paged' if old_f else 'old missing'} -> "
                            f"{'NEW paged (BAD)' if new_f else 'NEW declined (GOOD)'}")
                continue
            if old_f is None or new_f is None:
                fails.append(f"{tic}-p{pn} {branch}: missing stats "
                             f"(old={old_f is not None}, new={new_f is not None})")
                continue
            o = json.load(open(old_f))["stats"]
            n = json.load(open(new_f))["stats"]
            # (a) new vs old recorded: expect last-digit wobble (< 1e-8)
            worst_old = max((abs(rel(n[KEYMAP[s]], o[KEYMAP[s]]))
                            for s in KEYMAP if s in n and s in o), default=-1)
            # (b) new vs TEC: verdict must stay (within_1pct/5pct booleans)
            ver_mismatch = 0
            ver_total = 0
            for s, k in KEYMAP.items():
                if k not in n:
                    continue
                b = base.get((tic, str(pn), "14-86", branch, s))
                if b is None or b["flag"] not in ("ok", "both_zero", "denom_zero"):
                    continue
                ver_total += 1
                newv = float(n[k])
                tecv = float(b["tec"])
                oih = float(b["ih"])
                for col, tol in (("within_1pct", tol_map["1"]),
                                ("within_5pct", tol_map["5"])):
                    if within(newv, tecv, tol) != (b[col] == "True"):
                        ver_mismatch += 1
            rows.append("%s-p%d %s: new-vs-old worst rel diff = %.3g ; "
                        "TEC verdict changes = %d/%d"
                        % (tic, pn, branch, worst_old, ver_mismatch, ver_total))
            if worst_old > 1e-8:
                fails.append(f"{tic}-p{pn} {branch}: new-vs-old rel diff {worst_old:.3g} > 1e-8")
            if ver_mismatch:
                fails.append(f"{tic}-p{pn} {branch}: {ver_mismatch} TEC verdict flips")
        # flags check (alt branch)
        old_f = find_stats(OLD, tic16, pn, "alt")
        new_f = find_stats(NEW, tic16, pn, "alt", new_naming=True)
        if old_f and new_f:
            of = json.load(open(old_f)).get("flags")
            nf = json.load(open(new_f)).get("flags")
            if of != nf:
                fails.append(f"{tic}-p{pn}: flags changed {of} -> {nf}")

    for r in rows:
        print(r)
    print()
    if fails:
        print("SPOT-CHECK FAILURES:")
        for fmessage in fails:
            print("  -", fmessage)
        return 1
    print("SPOT-CHECK ALL OK: 1k conclusions unchanged on current main "
          "(stats last-digit-stable, TEC verdicts unchanged, F19 class now declines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
