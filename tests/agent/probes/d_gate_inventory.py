#!/usr/bin/env python
"""Batch inventory: C++ simulated gate (parity-stride scan + mirror, exact
reproduction of code/modshift.cpp L193-228) vs the in-house model-faithful
gate (min/max of deviant points of the transit crossing phase 0), for all
15 TCEs x 2 pages at each page's in-house production (P, To).

Reports per page: both gates, nintrans (raw in-gate count), the delta, and
the approximate pri impact sqrt(nintrans) ratio.
Writes ``$TEC_SCRATCH/gate_inventory_15tce.json`` (default `/tmp/opencode`).
"""

import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

from c_gate_sim import c_phase, cpp_scan, ih_gate, load  # noqa: E402

REPO = agent_env.repo()
SCRATCH = agent_env.scratch()
IH = REPO + "/runs/archive/inhouse_15tce_2026-10-26_framefix"

TCE = {
    "0000000012938488": "14-86", "0000000038680052": "1-69",
    "0000000064214215": "14-86", "0000000070785910": "1-69",
    "0000000126733133": "1-65", "0000000156002449": "1-69",
    "0000000207425203": "14-86", "0000000219854519": "14-86",
    "0000000251878904": "1-69", "0000000277507814": "14-86",
    "0000000280830734": "1-69", "0000000299897516": "1-69",
    "0000000311703724": "14-86", "0000000347538174": "14-86",
    "0000000416368336": "14-86",
}


def build_rows() -> list:
    """Per-page gate comparison at each page's in-house production (P, To)."""
    rows = []
    for tic16, lab in sorted(TCE.items()):
        for page, idx in (("med", 1), ("alt", 2)):
            f = glob.glob(os.path.join(IH, f"{tic16}_S{lab}_2min",
                                       f"modshift_{tic16}_01_S{lab}_2min_"
                                       f"{page}.stats.json"))
            if not f:
                continue
            d = json.load(open(f[0]))
            p, to = d["period_days"], d["epoch_days"]
            a = load(tic16, lab, idx)
            cpp = cpp_scan(a, p, to)
            ts_ih, te_ih = ih_gate(a, p, to)

            t, model = a[:, 0], a[:, 2]
            phase = c_phase(t, p, to)
            n_cpp = int(np.sum((phase > cpp["tstart"])
                               & (phase < cpp["tend"])))
            n_ih = int(np.sum((phase > ts_ih) & (phase < te_ih)))
            rows.append({
                "tic": tic16[-6:], "page": page,
                "gate_cpp": [round(cpp["tstart"], 7),
                             round(cpp["tend"], 7)],
                "gate_ih": [round(ts_ih, 7), round(te_ih, 7)],
                "mirror": cpp["mirrored"],
                "nintrans_cpp_raw": n_cpp, "nintrans_ih_raw": n_ih,
                "dnintrans": n_ih - n_cpp,
                "pri_ratio_if_all_else_equal": round(
                    np.sqrt(n_ih / n_cpp), 6) if n_cpp else None,
            })
    return rows


def main() -> None:
    """Print the gate table and write the JSON inventory."""
    rows = build_rows()
    print(f"{'TIC':>7} {'pg':<4}{'gate matches':>13}{'mirror':>8}"
          f"{'n_cpp':>8}{'n_ih':>8}{'dn':>6}{'pri*':>9}")
    for r in rows:
        same = r["gate_cpp"] == r["gate_ih"]
        print(f"{r['tic']:>7} {r['page']:<4}{str(same):>13}"
              f"{str(r['mirror']):>8}"
              f"{r['nintrans_cpp_raw']:>8}{r['nintrans_ih_raw']:>8}"
              f"{r['dnintrans']:>+6}"
              f"{str(r['pri_ratio_if_all_else_equal']):>9}")

    diff = [r for r in rows if r["gate_cpp"] != r["gate_ih"]]
    print(f"\n{len(diff)}/30 pages: C++ parity-scan gate differs from "
          f"in-house model-faithful gate")
    out = os.path.join(SCRATCH, "gate_inventory_15tce.json")
    with open(out, "w") as fh:
        json.dump(rows, fh, indent=1)
    print("WROTE", out)


if __name__ == "__main__":
    main()
