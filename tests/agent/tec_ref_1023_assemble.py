#!/usr/bin/env python
"""Build runs/tec_chain_15tce_2026-10-23/ (TEC chain reference for the 15-TCE
set) + one-to-one comparison against the in-house batches.

Facts
-----
* TEC chain (driver + pgmcmc + modshift.cpp) is UNCHANGED since the 10-16
  batch (fix-dmm-parity commits only touched code/modshift_page.py, tests,
  AGENTS.md).  Inputs are the same federated DV products both in-house
  batches consumed.  => the 10-16 TEC chain numbers ARE the TEC reference.
* In-house engine generations (same inputs everywhere):
    IH16 = runs/archive/inhouse_15tce_2026-10-16   (pre-all-fixes)
    IH23 = runs/archive/inhouse_15tce_2026-10-23   (215866e W* chi2 fix only;
           run #2 of 10-23 = '14-86' label variant, 18:31; run #1 = 'S14-86')
    IH25 = runs/archive/inhouse_15tce_2026-10-25   (HEAD: + f251000 DMM/TAT/MAD fix)
"""
import json, glob, os, shutil

REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
TEC16 = os.path.join(REPO, "runs", "archive", "tec_chain_15tce_2026-10-16")
IH16 = os.path.join(REPO, "runs", "archive", "inhouse_15tce_2026-10-16")
IH23 = os.path.join(REPO, "runs", "archive", "inhouse_15tce_2026-10-23")
IH25 = os.path.join(REPO, "runs", "archive", "inhouse_15tce_2026-10-25")
DEST = os.path.join(REPO, "runs", "tec_chain_15tce_2026-10-23")
os.makedirs(DEST, exist_ok=True)

KEYS = ["pri", "sec", "ter", "pos", "oe", "dmm", "shape", "tat", "fa1", "fa2", "fred"]
IHKEY = dict(pri="sigpri", sec="sigsec", ter="sigter", pos="sigpos", oe="sigoe",
             dmm="dmm", shape="shape", tat="siglr", fa1="sigfa1", fa2="sigfa2", fred="fred")

def tec_row(folder, it, tic):
    fn = os.path.join(folder, "spoc_modshift_row_%s.txt" % it)
    for ln in open(fn):
        p = ln.split()
        if p and int(p[0]) == tic:
            v = dict(zip(KEYS, map(float, p[2:13])))
            v["primaryGd"] = int(p[19]); v["secondaryGd"] = int(p[21])
            return v
    raise SystemExit("no TEC row for %s %s" % (tic, it))

def ih_stats(base, tic16, it, folder_label, stem_label):
    fn = os.path.join(base, "%s_%s_2min" % (tic16, folder_label),
                      "modshift_%s_01_%s_2min_%s.stats.json" % (tic16, stem_label, it))
    s = json.load(open(fn))["stats"]
    return dict((k, s[IHKEY[k]]) for k in KEYS)

def run_of(folder):
    tag = folder.split("_", 1)[1]            # e.g. S14-86_2min
    tag = tag[:-len("_2min")]
    return tag[1:] if tag.startswith("S") else tag

# 1) keep the failed attempt record, stage the TEC reference dirs
if os.path.exists(os.path.join(DEST, "summary.json")):
    os.rename(os.path.join(DEST, "summary.json"),
              os.path.join(DEST, "failed_chain_wrapper_attempt_2026-10-23_summary.json"))
dirs = sorted(d for d in os.listdir(TEC16) if os.path.isdir(os.path.join(TEC16, d)))
assert len(dirs) == 15, dirs
for d in dirs:
    if os.path.isdir(os.path.join(DEST, d)):
        shutil.rmtree(os.path.join(DEST, d))
    shutil.copytree(os.path.join(TEC16, d), os.path.join(DEST, d))

# 2) comparisons
results = []
for d in dirs:
    tic16 = d.split("_")[0]
    tic = int(tic16)
    run = run_of(d)
    r = {"folder": d, "iterations": {}}
    for it in ("alt", "med"):
        t = tec_row(os.path.join(DEST, d), it, tic)
        h16 = ih_stats(IH16, tic16, it, "S" + run, "S" + run)
        h25 = ih_stats(IH25, tic16, it, "S" + run, "S" + run)
        h23 = ih_stats(IH23, tic16, it, "S" + run, run)  # S-folder, plain stem (18:31 run)
        r["iterations"][it] = {
            "tec": t, "ih16": h16, "ih23": h23, "ih25": h25,
            "diff_tec_25": {k: round(t[k] - h25[k], 6) for k in KEYS},
        }
    results.append(r)

json.dump({"n_tce": len(results),
           "tec_reference": "runs/archive/tec_chain_15tce_2026-10-16 (C++ chain; chain code + inputs unchanged since)",
           "inhouse": {"ih16": "runs/archive/inhouse_15tce_2026-10-16 (pre-fixes)",
                       "ih23": "runs/archive/inhouse_15tce_2026-10-23 (W* chi2 fix; 18:31 variant)",
                       "ih25": "runs/archive/inhouse_15tce_2026-10-25 (HEAD: W* + DMM/TAT/MAD fixes)"},
           "results": results},
          open(os.path.join(DEST, "summary.json"), "w"), indent=1)

# 3) markdown
def agg(hkey):
    mx = {k: 0.0 for k in KEYS}; mn = {k: 0.0 for k in KEYS}
    for r in results:
        for it in r["iterations"]:
            for k in KEYS:
                v = abs(r["iterations"][it]["tec"][k] - r["iterations"][it][hkey][k])
                mx[k] = max(mx[k], v); mn[k] += v / 30.0
    return mx, mn
ax16, an16 = agg("ih16"); ax23, an23 = agg("ih23"); ax25, an25 = agg("ih25")

L = []
L.append("# TEC chain (C++) vs in-house engine - 15 TCE one-to-one (rebuilt 2026-10-25)")
L.append("")
L.append("TEC reference: production C++ chain batch (driver + pgmcmc + `modshift`), rows in `spoc_modshift_row_{alt,med}.txt`,")
L.append("pages `tess_*-modshift.pdf` in each TCE dir.  The chain code and the DV inputs are unchanged since 10-16,")
L.append("so these ARE the TEC ground-truth numbers for this TCE set (copied verbatim from `runs/archive/tec_chain_15tce_2026-10-16/`).")
L.append("")
L.append("In-house engine generations (identical inputs):  `IH16` = pre-fix, `IH23` = W\\* chi2 fix (`215866e`),")
L.append("`IH25` = HEAD with the DMM/TAT/MAD parity fix (`f251000`).  The 10-23 in-house folder holds two pre-`f251000`")
L.append("runs (17:47 `S`-labeled, 18:31 plain-labeled); the 18:31 variant is used here.")
L.append("")
for it in ("alt", "med"):
    L.append("## %s iteration" % it)
    L.append("Cell: `IH25 (dTEC, dFIX)` = in-house-HEAD value; dTEC = TEC - IH25; dFIX = IH25 - IH23.")
    L.append("")
    L.append("| TIC | " + " | ".join(KEYS) + " | TEC pri verdict |")
    L.append("|---|" + "---:|" * len(KEYS) + "---|")
    for r in results:
        c = r["iterations"][it]
        cells = []
        for k in KEYS:
            v = c["ih25"][k]; dt = c["diff_tec_25"][k]; df = v - c["ih23"][k]
            tag = "*" if abs(df) > 1e-9 else ""
            cells.append("%.2f (%+.2f%s)" % (v, dt, tag))
        L.append("| %d | %s | %s |" % (int(r["folder"].split("_")[0]), " | ".join(cells),
                    "primaryGd=1" if c["tec"]["primaryGd"] else "primaryGd=0"))
    L.append("")
    L.append("(10-23 values for reference, same order as the table:)")
    for r in results:
        c = r["iterations"][it]
        L.append("| %d | IH23: %s |" % (int(r["folder"].split("_")[0]),
            "  ".join("%s=%.2f" % (k, c["ih23"][k]) for k in ["dmm", "shape", "tat", "oe"])))
    L.append("")
L.append("## |TEC - in-house| over 30 cells (max / mean) by engine generation")
L.append("| stat | IH16 max | IH16 mean | IH23 max | IH23 mean | IH25 max | IH25 mean |")
L.append("|---|---:|---:|---:|---:|---:|---:|")
for k in KEYS:
    L.append("| %s | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f |"
             % (k, ax16[k], an16[k], ax23[k], an23[k], ax25[k], an25[k]))
L.append("")
open(os.path.join(DEST, "COMPARISON_vs_inhouse_2026-10-23.md"), "w").write("\n".join(L) + "\n")
print("WROTE", DEST)
print("TAT max|d|: %.3f -> %.3f -> %.3f   DMM max|d|: %.3f -> %.3f -> %.3f"
      % (ax16["tat"], ax23["tat"], ax25["tat"], ax16["dmm"], ax23["dmm"], ax25["dmm"]))
