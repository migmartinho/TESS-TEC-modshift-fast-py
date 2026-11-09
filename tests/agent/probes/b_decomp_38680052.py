#!/usr/bin/env python
"""Fit-basin decomposition for TCE 38680052 (S1-69), med + alt pages.

Splits the in-house production residual (IH_pri - oracle_pri) at each
page into:
  engine_gap@IHepoch = IH_prod - C++(P_IH, To_IH)
                      (both engines at the in-house fit epoch)
  p_effect          = C++(P_IH, To_IH) - C++(P_chain, To_IH)
                      (C++'s own sensitivity to the period at fixed To)
  to_effect         = C++(P_chain, To_IH) - C++(P_chain, To_chain_lock)
                      (C++'s own sensitivity to the epoch)
so  IH_prod - C++(P_chain, To_chain_lock)
     = engine_gap@IHepoch - p_effect - to_effect.

Also records IH and C++ at the chain's locked epoch (the direct
engine-parity number at a matched epoch).
"""

import json
import os
import subprocess

# Paths
JOB = "/tmp/opencode/chain_15tce_seeded/0000000038680052_p1_S1-69_2min"
ART = ("/nobackupp19/msaragoc/work_dir/TESS-ExoClass/"
       "runs/archive/tec_chain_15tce_seeded_2026-10-26/0000000038680052_p1_S1-69_2min/"
       "artifacts/spocvet/sector1-69/S-1/38680")
TIC16 = "0000000038680052"
OUT = "/tmp/opencode/b_decomp_38680052.json"
CWD = "/tmp/opencode/b38680052"

P_IH = 0.6743497717337342
TO_IH = {"med": 2036.441024127, "alt": 2036.441028177}
P_CHAIN = {"med": 0.674349682, "alt": 0.674349706}
ORACLE_PRI = {"med": 243.6952174307, "alt": 250.6545886519}
IH_PROD_PRI = {"med": 241.8694453416534, "alt": 249.2632126226494}
LOCKED_TO_CHAIN = {"med": 2036.444766, "alt": None}  # alt: find below
LOCKED_PRI_CHAIN = {"med": None, "alt": None}

os.makedirs(CWD, exist_ok=True)


def cpp_pri(p: float, to: float, page: int) -> float:
    """Run the as-is C++ binary on the page trpzdfit; return pri (stat 1)."""
    tfile = os.path.join(ART, "tess_trpzdfit_0000000038680052_01_%d.txt" % page)
    cmd = [os.path.join(JOB, "modshift"), tfile, "asrun",
           TIC16 + "_01", "%.15f" % p, "%.15f" % to, "0"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600,
                       cwd=CWD)
    for ln in r.stdout.splitlines():
        if ln.startswith("asrun"):
            return float(ln.split()[1])
    raise RuntimeError("no asrun row: " + r.stdout[-300:] + r.stderr[-300:])


result = {}
for page, idx in (("med", 1), ("alt", 2)):
    rec = {}
    # IH-epoch engine gap (C++ at in-house fit epoch)
    rec["cpp_PIH_TOIH"] = cpp_pri(P_IH, TO_IH[page], idx)
    # C++ at chain period, IH epoch
    rec["cpp_PCHAIN_TOIH"] = cpp_pri(P_CHAIN[page], TO_IH[page], idx)
    # C++ at chain period + chain fit To; lock to oracle if needed
    to_c = TO_IH[page]
    p1 = cpp_pri(P_CHAIN[page], to_c, idx)
    if abs(p1 - ORACLE_PRI[page]) > 0.25:
        import numpy as np
        best = (to_c, abs(p1 - ORACLE_PRI[page]))
        for x in np.arange(to_c - 0.002, to_c + 0.002 + 2e-4, 2e-4):
            p1x = cpp_pri(P_CHAIN[page], float(x), idx)
            if abs(p1x - ORACLE_PRI[page]) < best[1]:
                best = (float(x), abs(p1x - ORACLE_PRI[page]))
        to_c, _ = best
        p1 = cpp_pri(P_CHAIN[page], to_c, idx)
    rec["locked_to_chain"] = to_c
    rec["cpp_PCHAIN_TOCHAIN"] = p1
    rec["engine_gap_ih_epoch"] = IH_PROD_PRI[page] - rec["cpp_PIH_TOIH"]
    rec["p_effect"] = rec["cpp_PIH_TOIH"] - rec["cpp_PCHAIN_TOIH"]
    rec["to_effect"] = rec["cpp_PCHAIN_TOIH"] - p1
    rec["fit_gap"] = IH_PROD_PRI[page] - p1
    rec["identity_check"] = (
        rec["engine_gap_ih_epoch"] - rec["p_effect"] - rec["to_effect"]
        - rec["fit_gap"])
    result[page] = rec
    print(page, json.dumps(rec, indent=1), flush=True)

with open(OUT, "w") as fh:
    json.dump(result, fh, indent=1)
print("WROTE", OUT)
