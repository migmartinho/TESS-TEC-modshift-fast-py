#!/usr/bin/env python
"""Verify the anchor (TIC 64214215, S14-86, 00971) FULL-CHAIN run produced
by the fixed `code/tec_chain_wrapper.py` against the established TEC
reference (the 10-16 chain batch, whose alt row matches the production TEC
PDF 42.3/5.83/2.91/1.56/3.27) and the in-house anchor numbers.

Read-only: parses the spoc_modshift_*_*.txt rows in the new job dir and the
10-16 reference row files, prints the side-by-side.

Usage:
    .venv/bin/python tests/agent/parity/tec_ref_verify_anchor.py [new_jobworkdir]
    (default workdir: /tmp/opencode/chain_anchor_full)
"""
import glob
import json
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
TIC = "0000000064214215"
REF_DIR = os.path.join(REPO, "runs", "archive", "tec_chain_15tce_2026-10-16",
                       "0000000064214215_S14-86_2min")
KEYS = ["pri", "sec", "ter", "pos", "oe", "dmm", "shape", "tat", "fa1", "fa2", "fred"]


def tec_row(path, tic):
    for ln in open(path):
        p = ln.split()
        if p and p[0] == tic and len(p) >= 14:
            v = {k: float(x) for k, x in zip(KEYS, p[2:13])}
            v["primaryGd"] = int(p[19]) if len(p) > 19 else -1
            v["secondaryGd"] = int(p[21]) if len(p) > 21 else -1
            return v
    return None


def main():
    workdir = sys.argv[1] if len(sys.argv) > 1 else "/tmp/opencode/chain_anchor_full"
    jobs = []
    if os.path.isdir(workdir):
        jobs = sorted(d for d in os.listdir(workdir)
                      if os.path.isdir(os.path.join(workdir, d)))
    print("job dirs:", jobs or "(none -- is the chain run finished?)")
    for job in jobs:
        jdir = os.path.join(workdir, job)
        med = alt = None
        for f in os.listdir(jdir):
            if f.startswith("spoc_modshift_med_") and f.endswith(".txt"):
                med = os.path.join(jdir, f)
            elif f.startswith("spoc_modshift_") and f.endswith(".txt") \
                    and "med" not in f and "fluxtriage" not in f:
                alt = os.path.join(jdir, f)
        print("\n== job %s ==" % job)
        print("  med file:", os.path.basename(med) if med else None)
        print("  alt file:", os.path.basename(alt) if alt else None)
        new_med = tec_row(med, TIC) if med else None
        new_alt = tec_row(alt, TIC) if alt else None
        ref_med = tec_row(os.path.join(REF_DIR, "spoc_modshift_row_med.txt"), TIC)
        ref_alt = tec_row(os.path.join(REF_DIR, "spoc_modshift_row_alt.txt"), TIC)

        for label, new, ref in (("med", new_med, ref_med), ("alt", new_alt, ref_alt)):
            if new is None:
                print("  [%s] NO ROW for %s (TCE not in the output)" % (label, TIC))
                continue
            row = "  [%s] " % label
            for k in KEYS:
                refv = ref[k] if ref else float("nan")
                d = new[k] - refv
                row += "%s=%7.3f(Δ%+5.2f)  " % (k, new[k], d)
            print(row)
            if ref:
                ok = all(abs(new[k] - ref[k]) < 0.05 for k in
                         ("pri", "sec", "ter", "pos", "oe"))
                verdict = "MATCH (core stats)" if ok else "CHECK (|Δ|>=0.05)"
                print("       verdict: new priGd=%d secGd=%d | "
                      "ref priGd=%d secGd=%d -> %s"
                      % (new.get("primaryGd", -1), new.get("secondaryGd", -1),
                         ref["primaryGd"], ref["secondaryGd"], verdict))

        # pages + vet  (the C++ emits PDFs under spocvet/<tecdir>/S<sec>/<epic>/ ,
        # i.e. the tess_*_modshift.pdf basename; mirror the wrapper's detection)
        pages = []
        for root, _dirs, files in os.walk(jdir):
            pages += [os.path.relpath(os.path.join(root, f), jdir) for f in files
                      if f.startswith("tess_") and TIC in f
                      and (f.endswith(".png") or f.endswith("-modshift.pdf"))]
        pages = sorted(pages)
        vet = None
        for f in os.listdir(jdir):
            if f.startswith("spoc_fluxtriage_"):
                vet = [ln for ln in open(os.path.join(jdir, f)).read().splitlines() if ln.strip()]
        print("  pages:", pages or "(NONE)")
        print("  vet  :", vet)

        # spocvet flux artifacts
        sv = os.path.join(jdir, "spocvet")
        arts = []
        if os.path.isdir(sv):
            for root, _d, files in os.walk(sv):
                arts += [os.path.relpath(os.path.join(root, f), jdir) for f in files]
        print("  spocvet artifacts (%d):" % len(arts))
        for a in sorted(arts)[:12]:
            print("    ", a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
