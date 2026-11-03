#!/usr/bin/env python
"""(b) Decomposition for the remaining batch residuals (S1-69 / S14-86).

For each (TCE, page, stat) residual IH_prod - oracle:
  fit_gap = engine@IHepoch + P_effect + chain_epoch_effect
    engine@IHepoch     = IH_prod - C++(P_IH, To_IH)
    P_effect           = C++(P_IH,To_IH) - C++(P_chain,To_IH)
    chain_epoch_effect = C++(P_chain,To_IH) - oracle   (oracle = the C++ row
                          recorded by the chain at its own fit, verified in
                          (a) to reproduce C++(P_chain, To_chain) within the
                          lock tolerance).
"""

import json
import os
import subprocess

REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
JD = "/tmp/opencode/chain_15tce_seeded"
ART = (REPO + "/runs/archive/tec_chain_15tce_seeded_2026-10-26")
CWD = "/tmp/opencode/b_decomp_rest"
OUT = "/tmp/opencode/b_decomp_rest.json"
KEYS = ["pri", "sec", "ter", "pos", "oe", "dmm", "shape", "lr",
        "fa1", "fa2", "fred"]

CASES = [
    # TIC, lab, page, P_IH, To_IH, P_chain, stat-of-interest
    ("0000000207425203", "14-86", "med", 1.223890196, 1956.921306769,
     1.223890216, "lr"),
    ("0000000416368336", "14-86", "med", 1.084791502, 2770.812003,
     1.084791098, "lr"),
    ("0000000012938488", "14-86", "alt", 0.431725402, 2420.417899227,
     0.431725367, "lr"),
    ("0000000070785910", "1-69", "alt", 0.494793788, 2088.639231803,
     0.494793798, "pos"),
    ("0000000347538174", "14-86", "alt", 6.802646186, 2698.971860576,
     6.802613436, "pri"),
]
IDX = {"med": 1, "alt": 2}
WANT = {"pri", "lr", "pos"}


def oracle_row(tic16: str, lab: str, page: str) -> dict:
    """The chain's recorded oracle row (ground truth)."""
    pre = "spoc_modshift_med_" if page == "med" else "spoc_modshift_"
    import glob
    f = glob.glob(os.path.join(JD, f"{tic16}_p1_S{lab}_2min",
                               f"{pre}*.txt"))[0]
    o = open(f).read().split()
    return dict(zip(KEYS, map(float, o[2:13])))


def ih_prod(tic16: str, lab: str, page: str) -> dict:
    base = (f"{REPO}/runs/archive/inhouse_15tce_2026-10-26_framefix/"
            f"{tic16}_S{lab}_2min")
    import glob
    pattern = (f"modshift_{tic16}_01_S{lab}_2min_{page}.stats.json")
    f = glob.glob(os.path.join(base, pattern))[0]
    st = json.load(open(f))["stats"]
    return {"pri": st.get("sigpri"), "lr": st.get("siglr"),
            "pos": st.get("sigpos")}


def cpp_row(tic16: str, lab: str, page: str, p: float, to: float) -> dict:
    tfile = os.path.join(
        ART, f"{tic16}_p1_S{lab}_2min", "artifacts", "spocvet",
        f"sector{lab}", "S-1", str(int(tic16) // 1000),
        f"tess_trpzdfit_{tic16}_01_{IDX[page]}.txt")
    cmd = [os.path.join(JD, f"{tic16}_p1_S{lab}_2min", "modshift"),
           tfile, "asrun", tic16 + "_01", "%.15f" % p, "%.15f" % to, "0"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600,
                       cwd=CWD)
    for ln in r.stdout.splitlines():
        if ln.startswith("asrun"):
            tok = ln.split()
            return dict(zip(KEYS, map(float, tok[1:12])))
    raise RuntimeError("no asrun row: " + r.stdout[-300:] + r.stderr[-300:])


os.makedirs(CWD, exist_ok=True)
out = {}
for tic16, lab, page, p_ih, to_ih, p_ch, stat in CASES:
    a = cpp_row(tic16, lab, page, p_ih, to_ih)
    b = cpp_row(tic16, lab, page, p_ch, to_ih)
    o = oracle_row(tic16, lab, page)
    h = ih_prod(tic16, lab, page)
    rec = {}
    for s in WANT:
        if h[s] is None:
            continue
        rec[s] = {
            "ih_prod": h[s], "oracle": o[s],
            "cpp_PIH_toIH": a[s], "cpp_Pch_toIH": b[s],
            "engine_ih_epoch": h[s] - a[s],
            "P_effect": a[s] - b[s],
            "chain_epoch_effect": b[s] - o[s],
            "fit_gap": h[s] - o[s],
            "check": ((h[s] - a[s]) + (a[s] - b[s]) + (b[s] - o[s])
                      - (h[s] - o[s])),
        }
    out[f"{tic16}_{page}"] = rec
    print(f"== {tic16} {page} (stat of interest: {stat})", flush=True)
    print(json.dumps(rec.get(stat, rec), indent=1), flush=True)

with open(OUT, "w") as fh:
    json.dump(out, fh, indent=1)
print("WROTE", OUT)
