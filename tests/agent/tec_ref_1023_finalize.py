#!/usr/bin/env python
"""Final assembly of runs/tec_chain_15tce_2026-10-23/ + matched-input comparison.

Layout decision
---------------
9 TCEs (S14-86 x8, S1-65 x1): one DV product version everywhere
    -> TEC reference (10-16 chain batch) at folder root; IH16/IH23/IH25 all match.
6 TCEs (S1-69): two DV versions exist
    root              = TEC chain @ 00810 (s0001-s0069)  <- matches IH23/IH25
    tec_ref_00803/    = TEC chain @ 00803 (s0069-s0069)  <- matches IH16 (10-16 batch)
"""
import json, glob, os, shutil

REPO  = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
TEC16 = os.path.join(REPO, "runs", "archive", "tec_chain_15tce_2026-10-16")
IH16  = os.path.join(REPO, "runs", "archive", "inhouse_15tce_2026-10-16")
IH23  = os.path.join(REPO, "runs", "archive", "inhouse_15tce_2026-10-23")
IH25  = os.path.join(REPO, "runs", "archive", "inhouse_15tce_2026-10-25")
DEST  = os.path.join(REPO, "runs", "tec_chain_15tce_2026-10-23")
TB6   = "/tmp/opencode/tecbatch6"
S69   = ["0000000038680052", "0000000070785910", "0000000156002449",
         "0000000251878904", "0000000280830734", "0000000299897516"]

KEYS  = ["pri", "sec", "ter", "pos", "oe", "dmm", "shape", "tat", "fa1", "fa2", "fred"]
IHKEY = dict(pri="sigpri", sec="sigsec", ter="sigter", pos="sigpos", oe="sigoe",
             dmm="dmm", shape="shape", tat="siglr", fa1="sigfa1", fa2="sigfa2", fred="fred")

def tec_lines(folder, it, tic):
    fn = os.path.join(folder, "spoc_modshift_row_%s.txt" % it)
    for ln in open(fn):
        p = ln.split()
        if p and int(p[0]) == tic:
            v = dict(zip(KEYS, map(float, p[2:13])))
            v["primaryGd"] = int(p[19]); v["secondaryGd"] = int(p[21])
            return v
    raise SystemExit("no TEC row %s %s in %s" % (tic, it, fn))

def ih_stats(base, tic16, it):
    d = glob.glob(os.path.join(base, tic16 + "_*"))[0]
    fs = [f for f in glob.glob(os.path.join(d, "modshift_%s_01_*_%s.stats.json" % (tic16, it)))
          if os.path.basename(f).count("2min") == 1]
    # take the 18:31 (plain) variant when both exist, else the S variant
    plain = [f for f in fs if "_01_S" not in os.path.basename(f)]
    s = json.load(open((plain or fs)[0]))["stats"]
    return dict((k, s[IHKEY[k]]) for k in KEYS)

dirs = sorted(d for d in os.listdir(TEC16) if os.path.isdir(os.path.join(TEC16, d)))
results = []
for d in dirs:
    tic16 = d.split("_")[0]
    tic = int(tic16)
    dst = os.path.join(DEST, d)
    run = d.split("_")[1]
    if run.startswith("S"):
        run = run[1:]                                # 14-86 / 1-69 / 1-65
    r = {"tic": tic16, "run": run, "iterations": {}}
    if tic16 in S69:
        # archive the 00803 TEC reference, promote the 00810 one to root
        arch = os.path.join(dst, "tec_ref_00803")
        os.makedirs(arch, exist_ok=True)
        if not os.path.isdir(arch) or not glob.glob(os.path.join(arch, "spoc_modshift_row_*.txt")):
            # first run only: archive the 10-16 (00803) TEC reference off the root;
            # re-runs must NOT move the (now 00810) root files into the archive.
            if not os.path.isdir(arch):
                os.makedirs(arch, exist_ok=True)
            for pat in ("tess_*-modshift.pdf", "tess_*_med-modshift.pdf",
                        "tess_trpzdfit_*.txt", "spoc_modshift_row_*.txt"):
                for f in glob.glob(os.path.join(dst, pat)):
                    shutil.move(f, arch)
        src6 = [x for x in glob.glob(os.path.join(TB6, "spocvet/run_s1s69b/S69",
                                                  "%04d" % (tic // 1000), "*")) if os.path.isfile(x)]
        for s in src6:
            b = os.path.basename(s)
            if b.startswith(("tess_%s_01" % tic16, "tess_trpzdfit_%s" % tic16)):
                shutil.copy2(s, dst)
        for it in ("alt", "med"):
            srcrow = os.path.join(TB6, "S1-69",
                                  "spoc_modshift%s_batch_s1s69b.txt" % ("_med" if it == "med" else ""))
            for ln in open(srcrow):
                p = ln.split()
                if p and int(p[0]) == tic:
                    open(os.path.join(dst, "spoc_modshift_row_%s.txt" % it), "w").write(
                        "\t".join(p) + "\n")
                    break
        open(os.path.join(dst, "input_note.txt"), "w").write(
            "DV product versions (this TCE has two SPOC reprocessings for run 1-69):\n"
            "  root            = TEC chain @ task 00810 (s0001-s0069) -- matches the\n"
            "                    in-house runs of 10-23/10-25 (their dvt+xml, same files)\n"
            "  tec_ref_00803/  = TEC chain @ task 00803 (s0069-s0069) -- matches the\n"
            "                    in-house run of 10-16; those DV files are no longer on node\n"
            "The two differ because 00810 is a different (broader) SPOC federation;\n"
            "compare each TEC reference ONLY against the in-house run on the same version.\n")
        tec_main = lambda it: tec_lines(dst, it, tic)                    # 00810
        tec_legacy = lambda it: tec_lines(arch, it, tic)                # 00803
    else:
        tec_main = lambda it: tec_lines(dst, it, tic)
        tec_legacy = None

    for it in ("alt", "med"):
        t = tec_main(it)
        h16 = ih_stats(IH16, tic16, it)
        h23 = ih_stats(IH23, tic16, it)
        h25 = ih_stats(IH25, tic16, it)
        r["iterations"][it] = {
            "tec": t, "ih16": h16, "ih23": h23, "ih25": h25,
            "diff_tec_25": {k: round(t[k] - h25[k], 6) for k in KEYS},
            "input": {"14-86": "00971", "1-65": "00734", "1-69": "00810"}[run],
        }
    if tec_legacy is not None:
        for it in ("alt", "med"):
            r["iterations"][it]["tec_00803_legacy"] = tec_legacy(it)
    results.append(r)

json.dump({"n_tce": len(results),
           "note": "see layout docstring in build script; input tags per TCE",
           "results": results},
          open(os.path.join(DEST, "summary.json"), "w"), indent=1)

# ---------------- markdown ----------------
def agg(subset, hkey, label):
    mx = {k: 0.0 for k in KEYS}; mn = {k: 0.0 for k in KEYS}
    for r in subset:
        for it in r["iterations"]:
            t = r["iterations"][it]["tec"]
            h = r["iterations"][it][hkey]
            for k in KEYS:
                v = abs(t[k] - h[k]); mx[k] = max(mx[k], v); mn[k] += v / (len(subset) * 2)
    return mx, mn

s9  = [r for r in results if r["tic"] not in S69]
s6  = [r for r in results if r["tic"] in S69]
axa, ana = agg(s9, "ih16", "IH16"); axb, anb = agg(s9, "ih23", "IH23"); acc, anc = agg(s9, "ih25", "IH25")
axd, andd = agg(s6, "ih23", "IH23"); axe, ane = agg(s6, "ih25", "IH25")
# IH16 is a clean matched-input comparison for the 9 TCEs only (its 6 S1-69
# TCEs ran on the 00803 input, paired in tec_ref_00803/).  IH23/IH25 pair all 15.
m16, n16 = axa, ana
m23 = {k: max(axb[k], axd[k]) for k in KEYS}
m25 = {k: max(acc[k], axe[k]) for k in KEYS}
n23 = {k: (anb[k]*18 + andd[k]*12)/30.0 for k in KEYS}
n25 = {k: (anc[k]*18 + ane[k]*12)/30.0 for k in KEYS}

def table(subset, hkey):
    L = []
    L.append("| TIC | run | input | " + " | ".join(KEYS) + " | verdict |")
    L.append("|---|---|---|" + "---:|" * len(KEYS) + "---|")
    for r in subset:
        it = "alt"
        c = r["iterations"][it]
        t, h = c["tec"], c[hkey]
        cells = []
        for k in KEYS:
            cells.append("%.2f (%+.2f)" % (h[k], t[k] - h[k]))
        L.append("| %d | %s | %s | %s | %s |"
                 % (int(r["tic"]), r["run"] + (" 1-69" if False else ""), c["input"],
                    " | ".join(cells), "priGd=%d secGd=%d" % (t["primaryGd"], t["secondaryGd"])))
    return L

L = []
L.append("# TEC chain (C++) vs in-house engine - 15 TCE one-to-one (final, 2026-10-25)")
L.append("")
L.append("TEC reference: production C++ chain (driver + pgmcmc + `modshift`) on the SAME DV input as the in-house run shown.")
L.append("9 TCEs have one DV version; 6 S1-69 TCEs have two SPOC reprocessings (00803 s0069-s0069, 00810 s0001-s0069) -")
L.append("TEC was run on BOTH; each in-house batch is paired with the TEC run on the identical file (see folder `input_note.txt`).")
L.append("")
L.append("In-house generations: `IH16` = 10-16 batch (pre-fixes, 00803/00971/00734 inputs);")
L.append("`IH23` = 10-23 run (W* chi2 fix `215866e`; 00810 for the 6 S1-69 TCEs);")
L.append("`IH25` = HEAD (`+ f251000` DMM/TAT/MAD parity fix; same inputs as IH23).")
L.append("")
for it in ("alt", "med"):
    L.append("## %s iteration - IH25 (HEAD) vs TEC (matched inputs); cell = `IH25 (TEC-IH25)`" % it)
    L.append("| TIC | run | input | " + " | ".join(KEYS) + " | verdict |")
    L.append("|---|---|---|" + "---:|" * len(KEYS) + "---|")
    for r in results:
        c = r["iterations"][it]
        t, h = c["tec"], c["ih25"]
        cells = ["%.2f (%+.2f)" % (h[k], t[k] - h[k]) for k in KEYS]
        L.append("| %d | %s | %s | %s | priGd=%d secGd=%d |"
                 % (int(r["tic"]), r["run"], c["input"], " | ".join(cells),
                    t["primaryGd"], t["secondaryGd"]))
    L.append("")
L.append("## |TEC - in-house| max / mean per generation (matched inputs)")
L.append("| gen | cells | DMM max | DMM mean | TAT max | TAT mean | shape max | pri max | oe max | fred max |")
L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for name, m, n, nc in (("IH16 (no W* fix)", m16, n16, 18),
                       ("IH23 (215866e W* fix)", m23, n23, 30),
                       ("IH25 HEAD (+ f251000)", m25, n25, 30)):
    L.append("| %s | %d | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f |"
             % (name, nc, m["dmm"], n["dmm"], m["tat"], n["tat"], m["shape"],
                m["pri"], m["oe"], m["fred"]))
L.append("")
L.append("## Per-stat |TEC - IH| max / mean (9-TCE same-input subset, 18 cells)")
L.append("| stat | IH16 max | IH16 mean | IH23 max | IH23 mean | IH25 max | IH25 mean |")
L.append("|---|---:|---:|---:|---:|---:|---:|")
for k in KEYS:
    L.append("| %s | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f |"
             % (k, axa[k], ana[k], axb[k], anb[k], acc[k], anc[k]))
L.append("")
L.append("## 6 S1-69 TCEs (00810 input), IH25 vs TEC (12 cells)")
L.append("| stat | IH23 max | IH23 mean | IH25 max | IH25 mean |")
L.append("|---|---:|---:|---:|---:|")
for k in KEYS:
    L.append("| %s | %.3f | %.3f | %.3f | %.3f |" % (k, axd[k], andd[k], axe[k], ane[k]))
L.append("")
open(os.path.join(DEST, "COMPARISON_vs_inhouse_2026-10-23.md"), "w").write("\n".join(L) + "\n")
print("WROTE", DEST)
for name, m, n in (("IH16", m16, n16), ("IH23", m23, n23), ("IH25", m25, n25)):
    print("%s: DMM max %.3f | TAT max %.3f | pri max %.3f | oe max %.3f | fred max %.3f"
          % (name, m["dmm"], m["tat"], m["pri"], m["oe"], m["fred"]))
