#!/usr/bin/env python
"""Compare the seeded TEC-chain batch (official TEC-reference path) against the
10-16 TEC reference rows and the in-house batch, per TCE x iteration.

Inputs (defaults):
  new   : /tmp/opencode/chain_15tce_seeded/<tic16>_S<run>_2min/  (spoc_modshift rows)
  ref16 : runs/archive/tec_chain_15tce_2026-10-16/<tic16>_S<run>_2min/  (spoc_modshift_row_{med,alt})
  inhouse: runs/archive/inhouse_15tce_2026-10-26_seedfix/<tic16>_S<run>_2min/*.stats.json
           (env overrides: PARITY_NEW / PARITY_REF16 / PARITY_INH)
  csv   : data/tec_run_inputs_10-15-2026_1056.csv

Read-only analysis. Print a headline table (5 primary stats) and a full per-stat
table to stdout; write a machine-readable summary next to the in-house batch.
"""
import csv, json, os, sys

REPO = os.getcwd() if os.path.isdir(os.path.join(os.getcwd(), "runs")) \
    else os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))

NEW   = os.environ.get("PARITY_NEW", "/tmp/opencode/chain_15tce_seeded")
REF16 = os.environ.get("PARITY_REF16", os.path.join(REPO, "runs", "archive", "tec_chain_15tce_2026-10-16"))
INH   = os.environ.get("PARITY_INH", os.path.join(REPO, "runs", "archive", "inhouse_15tce_2026-10-26_seedfix"))
CSVF  = os.path.join(REPO, "data", "tec_run_inputs_10-15-2026_1056.csv")

STATS = ["pri", "sec", "ter", "pos", "oe", "dmm", "shape", "lr", "fa1", "fa2", "fred"]
HEAD  = ["pri", "sec", "ter", "pos", "oe"]
# TEC row columns after (tic pn): pri sec ter pos oe DMM shape siglr sigfa1 sigfa2 fred
# in-house stats.json key -> stat name
IHKEY = {"pri": "sigpri", "sec": "sigsec", "ter": "sigter", "pos": "sigpos",
         "oe": "sigoe", "dmm": "dmm", "shape": "shape", "lr": "siglr",
         "fa1": "sigfa1", "fa2": "sigfa2", "fred": "fred"}


def run_label(sector_run):
    a, b = sector_run.split("-")
    return a if a == b else "%s-%s" % (a, b)


def tec_row(folder, it, tic16):
    """it in {'med','alt'} -> {stat:float,...} or None. Row files may hold many TCEs."""
    name = ("spoc_modshift_med_" if it == "med" else "spoc_modshift_") 
    # the batch row files in NEW are named spoc_modshift[_med]_<tecfile>.txt
    cands = []
    if os.path.isdir(folder):
        for f in os.listdir(folder):
            if it == "med" and f.startswith("spoc_modshift_med_") and f.endswith(".txt"):
                cands.append(f)
            elif it == "alt" and f.startswith("spoc_modshift_") and f.endswith(".txt") \
                    and "_med" not in f:
                cands.append(f)
    for f in cands:
        p = os.path.join(folder, f)
        for ln in open(p):
            t = ln.split()
            if t and t[0] == tic16 and len(t) >= 13:
                return dict(zip(["tic","pn"] + STATS + ["_x1","_x2","_x3"], t[:17]))
    # fallback: the 10-16 'row' files
    alt = os.path.join(folder, "spoc_modshift_row_%s.txt" % it)
    if os.path.exists(alt):
        for ln in open(alt):
            t = ln.split()
            if t and t[0] == tic16 and len(t) >= 13:
                return dict(zip(["tic","pn"] + STATS + ["_x1","_x2","_x3"], t[:17]))
    return None


def ih_row(folder, it, tic16, pn):
    if not os.path.isdir(folder):
        return None
    for f in os.listdir(folder):
        if f.startswith("modshift_") and f.endswith("_%s.stats.json" % it):
            d = json.load(open(os.path.join(folder, f)))
            st = d.get("stats", {})
            out = {}
            for name, key in IHKEY.items():
                if key in st:
                    out[name] = float(st[key])
            out["_priGd"] = int(d.get("flags", {}).get("Pri", 0))
            out["_secGd"] = int(d.get("flags", {}).get("Sec", 0))
            return out
    return None


def main():
    rows = list(csv.DictReader(open(CSVF)))
    rows = [r for r in rows if r.get("mode", "2min") == "2min"]
    summary = []
    print("=" * 108)
    print("15-TCE parity:  NEW seeded TEC chain   vs   10-16 TEC ref   vs   in-house")
    print("headline stats (Pri Sec Ter Pos OE);  full stats: dmm shape fa1 fa2 fred")
    print("=" * 108)
    for r in rows:
        tic16 = r["target_id"].zfill(16)
        lab = run_label(r["sector_run"])
        pf_new = "%s_p1_S%s_2min" % (tic16, lab)     # chain wrapper: <tic>_p<pn>_S<run>_2min
        pf_ref = "%s_S%s_2min" % (tic16, lab)        # ref16 / in-house: <tic>_S<run>_2min
        new_m = tec_row(os.path.join(NEW, pf_new), "med", tic16)
        new_a = tec_row(os.path.join(NEW, pf_new), "alt", tic16)
        ref_m = tec_row(os.path.join(REF16, pf_ref), "med", tic16)
        ref_a = tec_row(os.path.join(REF16, pf_ref), "alt", tic16)
        ih_m = ih_row(os.path.join(INH, pf_ref), "med", tic16, "1")
        ih_a = ih_row(os.path.join(INH, pf_ref), "alt", tic16, "1")

        def head(it, new, ref, ih):
            if new is None:
                return "(no row/vetoed)"
            s = ""
            for k in HEAD:
                nv = float(new[k]); rv = float(ref[k]) if ref and k in ref else float("nan")
                iv = ih.get(k, float("nan")) if ih else float("nan")
                d_ref = nv - rv; d_ih = nv - iv
                s += "  %s %6.2f(%+5.2f/%+5.2f)" % (k, nv, d_ref, d_ih)
            return s
        print("\n%s  (S%s)" % (r["target_id"], lab))
        print("  MED : [new vs(ref16/inh)]%s" % head("med", new_m, ref_m, ih_m))
        print("  ALT : [new vs(ref16/inh)]%s" % head("alt", new_a, ref_a, ih_a))
        # full stats for the record
        for it, new, ref, ih in (("med", new_m, ref_m, ih_m), ("alt", new_a, ref_a, ih_a)):
            if new is None:
                continue
            line = "  %s full: " % it
            for k in STATS:
                nv = float(new[k])
                rv = float(ref[k]) if ref and k in ref else float("nan")
                iv = ih.get(k, float("nan")) if ih else float("nan")
                line += "%s=%6.3f(d%+4.2f/%+4.2f) " % (k, nv, nv - rv, nv - iv)
            print(line)
        summary.append({"tic": tic16, "run": lab,
                        "new_med": {k: float(new_m[k]) for k in STATS} if new_m else None,
                        "new_alt": {k: float(new_a[k]) for k in STATS} if new_a else None,
                        "ref16_med": {k: float(ref_m[k]) for k in STATS} if ref_m else None,
                        "ref16_alt": {k: float(ref_a[k]) for k in STATS} if ref_a else None,
                        "ih_med": ih_m, "ih_alt": ih_a})
    outp = "/tmp/opencode/parity_15tce_seeded.json"
    json.dump(summary, open(outp, "w"), indent=2)
    print("\nfull summary -> %s" % outp)
    n = sum(1 for s in summary if s["new_med"] and s["new_alt"])
    print("TCEs with both NEW rows: %d/%d" % (n, len(summary)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
