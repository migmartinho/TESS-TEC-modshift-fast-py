#!/usr/bin/env python
"""Read-only parity summary for the class-stratified S14-86 sample (v2).

Produces, from the *already-produced* evidence on this node (no TEC code is
executed, no re-run of either engine), three things the report needs:

  1. A paging matrix: for every row of the strata input CSV, whether the TEC
     chain and the in-house engine each produced a modshift page, and -- crucially
     -- *which candidate planet number* each engine actually paged.  The TEC
     chain's modshift loop gates on the flux-triage ``vet==1`` candidate, so a
     ``planet=N`` request may still yield a ``pn=01`` (primary) page; flagging that
     mismatch is the whole point of the sample.
  2. A directly-comparable parity set: rows where BOTH engines paged the SAME
     candidate.  For those, the top-of-page statistics are compared (in-house
     ``*.stats.json`` vs the TEC oracle row) for the stats that exist in both.
  3. A per-row classification of why a single engine did not page (no oracle
     row for the requested candidate / not produced in-house).

Read-only and deterministic: it only reads files.  Paths carry env overrides
so it runs unmodified on another node (see ``agent_env.py``).

Env overrides (all optional; defaults are this node's strata evidence):
  EC_CHAIN     chain (TEC) job-dir root
  EC_INHOUSE   in-house job-dir root
  EC_CSV       strata input CSV (tic,target_id,sector_run,mode,planet)
  EC_OUT       JSON report file (default: <scratch>/strata_parity_summary.json)
"""

from __future__ import annotations

import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (node-local path indirection)

REPO = agent_env.repo()
SCRATCH = agent_env.scratch()

CHAIN = os.environ.get(
    "EC_CHAIN", os.path.join(SCRATCH, "chain_s14_86_strata"))
INHOUSE = os.environ.get(
    "EC_INHOUSE", os.path.join(SCRATCH, "inhouse_s14_86_strata"))
CSVF = os.environ.get(
    "EC_CSV", os.path.join(REPO, "data",
                           "tec_run_inputs_s14_86_strata_20261027.csv"))
OUT = os.environ.get("EC_OUT") or os.path.join(SCRATCH,
                                               "strata_parity_summary.json")

# Oracle row writer order (modshift.cpp L258 / harness ROW_ORDER):
# tic pn pri sec ter pos oe dmm shape lr fa1 fa2 fred
ORACLE_ORDER = ["pri", "sec", "ter", "pos", "oe", "dmm", "shape",
                "lr", "fa1", "fa2", "fred"]
# In-house stats.json key for each oracle statistic (direct parity set).
INHOUSE_KEY = {
    "pri": "sigpri", "sec": "sigsec", "ter": "sigter", "pos": "sigpos",
    "oe": "sigoe", "dmm": "dmm", "shape": "shape",
    "lr": "siglr", "fa1": "sigfa1", "fa2": "sigfa2", "fred": "fred",
}
# Statistics safe to compare when both engines paged the same candidate
# (FA1/FA2 are fixed thresholds -- always "equal"; kept for the record).
COMPARE = ["pri", "sec", "ter", "pos", "oe", "dmm", "shape", "lr",
           "fred"]


def _tic16(raw: str) -> str:
    """Zero-pad a target id to 16 digits."""
    return str(int(raw)).zfill(16)


def chain_jobdir(tic: str, lab: str, planet: int) -> str:
    return os.path.join(CHAIN, "%s_p%d_S%s_2min" % (tic, planet, lab))


def inhouse_jobdir(tic: str, lab: str) -> str:
    return os.path.join(INHOUSE, "%s_S%s_2min" % (tic, lab))


def read_oracle(jobdir: str, tic: str, med: bool, pn: int) -> dict | None:
    """Read the TEC oracle row for the *requested* candidate page.

    Returns ``{"pn": <int>, "pri": ..., ...}`` for the (page, candidate)
    pair, or ``None`` when the chain has no oracle row for that candidate.
    """
    if not os.path.isdir(jobdir):
        return None
    prefix = "spoc_modshift_med_" if med else "spoc_modshift_"
    for f in sorted(os.listdir(jobdir)):
        if not f.startswith(prefix) or not f.endswith(".txt"):
            continue
        if med and "med" not in f:
            continue
        if not med and "_med" in f:
            continue
        for line in open(os.path.join(jobdir, f)):
            t = line.split()
            if (t and t[0] == tic and len(t) >= 2 + len(ORACLE_ORDER)
                    and int(t[1]) == pn):
                row = {stat: float(t[2 + i])
                       for i, stat in enumerate(ORACLE_ORDER)}
                row["pn"] = int(t[1])
                return row
    return None


def chain_paged_planets(jobdir: str, tic: str) -> list[int]:
    """Every candidate planet number the chain produced an oracle row for.

    Scans the (non-med) row file; a row with ``pn==N`` means the chain
    paged candidate N.  Distinguishes "the chain paged candidate 2" from
    "the chain paged the primary (pn=1) and vetted candidate 2 out".
    """
    if not os.path.isdir(jobdir):
        return []
    out: set[int] = set()
    for f in sorted(os.listdir(jobdir)):
        if not f.startswith("spoc_modshift_") or not f.endswith(".txt"):
            continue
        if "_med" in f:
            continue
        for line in open(os.path.join(jobdir, f)):
            t = line.split()
            if t and t[0] == tic:
                out.add(int(t[1]))
    return sorted(out)


def read_inhouse(jobdir: str, tic: str, lab: str, planet: int,
                 med: bool) -> dict | None:
    """Read in-house ``*.stats.json`` for the (tic, planet, page) page."""
    d = inhouse_jobdir(tic, lab)
    if not os.path.isdir(d):
        return None
    stem = ("modshift_%s_%02d_S%s_2min_%s" % (tic, planet, lab,
                                              "med" if med else "alt"))
    p = os.path.join(d, stem + ".stats.json")
    if not os.path.exists(p):
        return None
    with open(p) as fh:
        doc = json.load(fh)
    return {k: doc["stats"][v] for k, v in INHOUSE_KEY.items()
            if v in doc.get("stats", {})}


def inhouse_paged_planets(tic: str, lab: str) -> list[int]:
    """All planet numbers the in-house job dir paged (any page, context)."""
    d = inhouse_jobdir(tic, lab)
    if not os.path.isdir(d):
        return []
    out: set[int] = set()
    for f in os.listdir(d):
        m = re.match(r"modshift_%s_(\d{2})_S.*\.stats\.json" % tic, f)
        if m:
            out.add(int(m.group(1)))
    return sorted(out)


def inhouse_paged_candidate(tic: str, lab: str, pn: int) -> bool:
    """Did in-house page the *requested* candidate ``pn`` (any page type)?"""
    d = inhouse_jobdir(tic, lab)
    if not os.path.isdir(d):
        return False
    pat = re.compile(r"modshift_%s_%02d_S.*\.stats\.json" % (tic, pn))
    return any(pat.match(f) for f in os.listdir(d))


def classify(chain_paged_requested: bool, chain_paged_any: bool,
             in_cand: bool) -> str:
    """Per-requested-candidate classification of a strata row."""
    if chain_paged_requested and in_cand:
        return "both_same_candidate"          # directly comparable
    if in_cand and chain_paged_any and not chain_paged_requested:
        return "candidate_gating"             # chain paged a DIFFERENT pn
    if in_cand and not chain_paged_any:
        return "chain_not_paged"              # chain gave up (stall/triage)
    if chain_paged_requested and not in_cand:
        return "inhouse_not_paged"            # in-house gave up
    return "neither"


def main() -> int:
    rows = list(csv.DictReader(open(CSVF)))
    rows = [r for r in rows if (r.get("mode") or "2min").strip() == "2min"]

    records: list[dict] = []
    for r in rows:
        tic = _tic16(r["target_id"])
        lab = (r.get("sector_run") or "").strip()
        planet = int((r.get("planet") or "1").strip() or 1)

        jobdir = chain_jobdir(tic, lab, planet)
        med_o = read_oracle(jobdir, tic, True, planet)
        alt_o = read_oracle(jobdir, tic, False, planet)
        chain_pn_set = chain_paged_planets(jobdir, tic)
        chain_paged_requested = planet in chain_pn_set
        chain_paged_any = bool(chain_pn_set)

        in_cand = inhouse_paged_candidate(tic, lab, planet)
        ih_paged_all = inhouse_paged_planets(tic, lab)

        cat = classify(chain_paged_requested, chain_paged_any, in_cand)

        parity: dict = {}
        if cat == "both_same_candidate":
            for page, oracle, med in (("med", med_o, True),
                                      ("alt", alt_o, False)):
                if not oracle:
                    continue
                ih = read_inhouse(INHOUSE, tic, lab, planet, med)
                if not ih:
                    continue
                per = {}
                for stat in COMPARE:
                    o = oracle.get(stat)
                    i = ih.get(stat)
                    if o is None or i is None or o == 0:
                        per[stat] = {"oracle": o, "inhouse": i,
                                     "rel": None}
                        continue
                    rel = abs(float(i) - float(o)) / abs(float(o))
                    per[stat] = {"oracle": float(o), "inhouse": float(i),
                                 "rel": rel}
                parity[page] = per

        records.append({
            "tic": tic, "pn": planet, "run": lab,
            "chain_paged_requested": chain_paged_requested,
            "chain_paged_candidates": chain_pn_set,
            "inhouse_paged_requested": in_cand,
            "inhouse_paged_candidates": ih_paged_all,
            "category": cat, "parity": parity,
        })

    # ---- aggregate ----------------------------------------------------------
    cats = {}
    for x in records:
        cats.setdefault(x["category"], []).append(
            "%s_p%d" % (x["tic"], x["pn"]))

    both = [x for x in records if x["category"] == "both_same_candidate"]
    worst: dict = {}
    for x in both:
        for page, per in (x["parity"] or {}).items():
            for stat, v in per.items():
                rel = v.get("rel")
                if rel is None:
                    continue
                cur = worst.get(stat)
                if cur is None or rel > cur[0]:
                    worst[stat] = [rel, x["tic"], str(x["pn"]), page]

    summary = {
        "n_rows": len(records),
        "categories": {k: len(v) for k, v in sorted(cats.items())},
        "by_category": cats,
        "max_rel_error_both": {
            s: {"max_rel": v[0], "tic": v[1], "pn": v[2], "page": v[3]}
            for s, v in worst.items()},
    }

    out = {"chain": CHAIN, "inhouse": INHOUSE, "csv": CSVF,
           "records": records, "summary": summary}
    with open(OUT, "w") as fh:
        json.dump(out, fh, indent=1)

    # ---- human-readable -----------------------------------------------------
    s = summary
    print("strata parity summary  (%d requested candidates)" % s["n_rows"])
    for k in sorted(cats, key=lambda c: -len(cats[c])):
        print("  %-22s %2d  %s"
              % (k, len(cats[k]), ",".join(cats[k]) or "-"))
    print()
    print("comparable set (both paged the SAME candidate): %d" % len(both))
    print("worst |inhouse-oracle|/|oracle| per stat over that set:")
    for stat in COMPARE:
        v = s["max_rel_error_both"].get(stat)
        if not v:
            print("  %-6s  (no data)" % stat)
            continue
        print("  %-6s %8.4f   (worst %s p%s %s)"
              % (stat, v["max_rel"], v["tic"][-8:], v["pn"], v["page"]))
    print()
    print("per-row (chain_pn=16 = the candidate(s) the chain paged):")
    for x in records:
        print("  %s p%-2d  chain_cand=%s req=%s inhouse_cand=%s req=%s CAT=%s"
              % (x["tic"], x["pn"], x["chain_paged_candidates"],
                 x["chain_paged_requested"], x["inhouse_paged_candidates"],
                 x["inhouse_paged_requested"], x["category"]))
    print()
    print("JSON ->", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
