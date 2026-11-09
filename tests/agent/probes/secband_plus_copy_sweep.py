"""Quantify the sec-band "+period" clause class across the SME-50 residuals.

For each residual row/page this screens whether the TEC-published tertiary
(``terlowtime``) or positive-peak (``sechightime``) phase falls inside the
**+one-period copy** of the in-house secondary band -- the region that the
in-house engine excludes from the ter/pos/pool selection but which the C++
code effectively does NOT exclude, because its "+period" clause is a C
operator-precedence tautology:

    ( phase < seclo + wf*tstart + P || phase > seclo + wf*tend ) + P

``(bool) + P`` is always nonzero, so the clause is always true; C++ therefore
excludes only the base and -period copies of the secondary band (see
``code/modshift.cpp`` L789, L803, L818, L834 -- all four scans share the
same clause).  In-house implements the *intended* three-copy exclusion
(``inhouse/modshift_page.py`` L505-524).  Where the TEC-chosen feature sits
inside the +P copy, that asymmetry is the carrier of the sec/ter/pos (and
pool-dependent) statistics difference.

Evidence for the mechanism on one row: 219777401 med -- the C++-faithful
replay lands pos = 4.0444 / sechigh = 0.6524 (published 4.04336 / 0.652564),
while the in-house three-copy replay lands pos = 2.1341 / sechigh = 0.4959
(in-house 2.13489 / 0.496141); see
``tests/agent/probes/secband_clause_probe_219777401.py``.

This script is a pure screen (no engine re-run): it flags rows whose
TEC-chosen ter/pos phase lies inside the +P copy of the in-house secondary
band, i.e. the rows where adopting the C++ clause behavior could change the
selection.
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

REPO = os.environ.get("TEC_REPO", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
ROOT = os.path.join(REPO, "runs", "tec_chain_sme50_20261029")
WORKDIRS = [
    "/tmp/opencode/sme_batch/workdir_midtifix",
    "/tmp/opencode/sme_batch/workdir",
]

STATS = ["pri", "sec", "ter", "pos", "fa1", "fa2", "fred", "pri_ter", "pri_pos",
         "sec_ter", "sec_pos", "odd_evn", "dmm", "shape", "tat"]
PAGES = ("alt", "med")
BAND_WF = {"ter": 4.0, "pos": 6.0, "pool": 2.0}


def _fnum(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def _load_csv(path: str) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        lines = [ln for ln in fh if not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def _is_diff(a: str, b: str) -> bool:
    va, vb = _fnum(a), _fnum(b)
    if np.isnan(va) or np.isnan(vb):
        return va != vb
    return not (abs(va - vb) <= 0.05
                or (max(abs(va), abs(vb)) > 0 and abs(va - vb) <= 0.01 * max(abs(va), abs(vb))))


def _workdir(tic: str) -> Optional[str]:
    for base in WORKDIRS:
        d = os.path.join(base, f"{tic}_S14-86_2min")
        if os.path.isdir(d):
            return d
    return None


def _ih_stats(wd: str, tic: str, page: str) -> Optional[Dict[str, Any]]:
    pat = os.path.join(wd, f"modshift_{tic}_*_{page}.stats.json")
    fs = sorted(glob.glob(pat))
    if not fs:
        fs = sorted(glob.glob(os.path.join(wd, f"*_{page}.stats.json")))
    if not fs:
        return None
    with open(fs[0]) as fh:
        return json.load(fh)


def _tec_phases(row_dir: str, page: str, tec_pri: str) -> Optional[np.ndarray]:
    """Published (terlowtime, sechightime) from the TEC spoc file row whose
    primary matches the tec_stats primary."""
    pat = ("spoc_modshift_sector-14-86_*.txt" if page == "alt" else "spoc_modshift_med_sector-14-86_*.txt")
    fs = glob.glob(os.path.join(row_dir, pat))
    if not fs:
        return None
    lines = [ln for ln in open(fs[0]) if ln.split() and not ln.startswith("#")]
    cands = [ln.split() for ln in lines if len(ln.split()) >= 18]
    if not cands:
        return None
    tp = _fnum(tec_pri)
    best = None
    for c in cands:
        pri = _fnum(c[2])
        if not np.isnan(pri) and (np.isnan(tp) or abs(pri - tp) <= max(0.05, 0.01 * abs(tp))):
            best = c
            break
    if best is None:
        best = cands[-1]
    # columns: tic, iter, pri, sec, ter, pos, sigoe, depthratio, shape, siglr,
    #          fa1, fa2, fred, prilow, seclow, terlow, sechigh, ...
    return np.array([_fnum(best[15]), _fnum(best[16]), _fnum(best[14]), _fnum(best[13])])


def _log_dur_per(wd: str) -> Optional[float]:
    """Transit BigT / period (from the run log header)."""
    logs = glob.glob(os.path.join(wd, "run_*.log"))
    if not logs:
        return None
    txt = open(logs[0], errors="replace").read()
    m = re.search(r"period\s*=\s*([\d.]+)\s*d", txt)
    d = re.search(r"duration\s*=\s*([\d.]+)\s*d", txt)
    if not (m and d):
        return None
    return float(d.group(1)) / float(m.group(1))


def _wrap(x: float) -> float:
    """Wrap a phase (in periods) into [-0.25, 0.75) -- the C++ frame."""
    v = x % 1.0
    return v - 1.0 if v >= 0.75 else v


def _inside(phase: float, lo: float, hi: float) -> bool:
    """Membership of phase in band [lo, hi] incl. its +/-1 copies."""
    for k in (-1, 0, 1):
        a, b = lo + k, hi + k
        if a <= phase <= b or a - 1.0 <= phase <= b - 1.0 or a + 1.0 <= phase <= b + 1.0:
            return True
    return False


def _copy_containing(phase: float, lo: float, hi: float) -> List[int]:
    out = []
    for k in (-1, 0, 1):
        a, b = lo + k, hi + k
        if a <= phase <= b:
            out.append(k)
    return out


def main() -> None:
    tec = {(r["tic"], r["planet"], r["sector_run"]): r for r in _load_csv(os.path.join(ROOT, "comparison", "tec_stats_50.csv"))}
    ih = {(r["tic"], r["planet"], r["sector_run"]): r for r in _load_csv(os.path.join(ROOT, "comparison", "inhouse_50_stats.csv"))}

    resid = []
    for k in tec:
        if k not in ih:
            continue
        diffs = [f"{p}_{s}" for p in PAGES for s in STATS if _is_diff(tec[k][p + "_" + s], ih[k][p + "_" + s])]
        if diffs:
            resid.append((k, diffs))
    resid.sort(key=lambda x: x[0])
    n_rows_total = len(resid)
    n_cells_total = sum(len(d) for _, d in resid)
    gate_rows = {"000000024059530", "0000000089281405", "0000000428735978"}

    flagged: List[Tuple[str, str, List[str]]] = []
    print(f"residual rows: {n_rows_total}   diff cells: {n_cells_total}")
    print()
    print(f"{'tic':<16} {'pg':<4} {'ndiff':>5}  {'d/P':>6}  {'sec_ih':>9} {'sec_tec':>9} "
          f"{'ter_tec vs band':<18} {'pos_tec vs band':<18}  verdict")
    print("-" * 118)
    for (tic, pl, sr), diffs in resid:
        tag = "gate" if tic in gate_rows else ""
        wd = _workdir(tic)
        d_per = _log_dur_per(wd) if wd else None
        row_dir = os.path.join(ROOT, f"{tic}_p{pl}_S14-86_2min")
        for page in PAGES:
            pg_diffs = [d for d in diffs if d.startswith(page + "_")]
            if not pg_diffs:
                continue
            ihd = _ih_stats(wd, tic, page) if wd else None
            tecz = _tec_phases(row_dir, page, tec[(tic, pl, sr)][page + "_pri"]) if os.path.isdir(row_dir) else None
            if ihd is None or tecz is None or d_per is None:
                print(f"{tic:<16} {page:<4} {len(pg_diffs):>5}  {'n/a':>6}")
                continue
            st = ihd["stats"]
            sec_ih = _wrap(float(st["seclowtime"]))
            ter_ih = _wrap(float(st["terlowtime"]))
            pos_ih = _wrap(float(st["sechightime"]))
            ter_tec, pos_tec = _wrap(float(tecz[0])), _wrap(float(tecz[1]))
            sec_tec = _wrap(float(tecz[2]))
            d = d_per  # half-duration in periods
            verdict_bits = []
            for feat, wf, tec_ph, ih_ph in (("ter", 4.0, ter_tec, ter_ih), ("pos", 6.0, pos_tec, pos_ih)):
                band_lo = sec_ih + wf * (-d)
                band_hi = sec_ih + wf * (+d)
                copies = _copy_containing(tec_ph, band_lo, band_hi)
                in_plus = 1 in copies and tec_ph != ih_ph
                label = f"{feat}_tec in copy{'|'.join(str(c) for c in copies) or '~'}"
                if in_plus:
                    verdict_bits.append(f"{feat}:+P")
            verdict = "+P-clause" if verdict_bits else "-"
            if verdict_bits:
                flagged.append((tic, page, sorted(set(verdict_bits))))
            print(f"{tic:<16} {page:<4} {len(pg_diffs):>5}  {d:>6.4f}  {sec_ih:>9.4f} {sec_tec:>9.4f}  "
                  f"{('ter in ' + ','.join(str(c) for c in _copy_containing(ter_tec, sec_ih - 2 * d, sec_ih + 2 * d)) or 'ter -'):<18} "
                  f"{('pos in ' + ','.join(str(c) for c in _copy_containing(pos_tec, sec_ih - 3 * d, sec_ih + 3 * d)) or 'pos -'):<18}  "
                  f"{verdict} {'[' + tag + ']' if tag else ''}")

    print()
    n_flagged = len(flagged)
    # Cells that could plausibly be carried by the clause: every stat that
    # depends on the sec/ter/pos selection or the out-of-eclipse pool
    # (chi2med / depsig), on the flagged rows/pages, excluding the gate rows.
    cell_names = {"sec", "ter", "pos", "pri_ter", "pri_pos", "sec_ter", "sec_pos",
                  "fred", "odd_evn", "shape", "fa1", "fa2", "pri"}
    flagged_set = {(t, p) for t, p, _ in flagged if t not in gate_rows}
    n_flagged_cells = 0
    for (tic, pl, sr), diffs in resid:
        if tic in gate_rows:
            continue
        for page in PAGES:
            if (tic, page) in flagged_set:
                n_flagged_cells += sum(1 for dname in diffs
                                      if dname.startswith(page + "_")
                                      and dname.split("_", 1)[1] in cell_names)
    print(f"ROWS with +P-clause signature (non-gate): {n_flagged}")
    total_non_gate = sum(len(d) for (tic, _, _), d in resid if tic not in gate_rows)
    print(f"cells on flagged pages (sec/ter/pos/pool-dependent, non-gate): {n_flagged_cells} of {total_non_gate}")
    print()
    print("flagged (tic, page, features):")
    for fic, page, feats in flagged:
        print(f"  {fic} {page}: {','.join(feats)}")


if __name__ == "__main__":
    main()
