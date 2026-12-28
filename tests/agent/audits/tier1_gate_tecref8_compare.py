#!/usr/bin/env python
"""Adjudicate the 8 Tier-1 gate-conflict rows: TEC reference vs in-house.

Reads the TEC reference-chain output for the 8 rows under
``runs/archive/tier1_gate_tecref_20261109/tec/`` (the ``code/tec_chain_wrapper.py``
jobs write the production modshift tables per job dir):

  spoc_modshift_<tecfile>.txt      alt page  (iteration 2)
  spoc_modshift_med_<tecfile>.txt  med page  (iteration 1)

Row layout (27 tokens; authoritative: `inhouse/tec_stats_table.py` header +
`code/modshift_test.py` L557-632):  tic pn + 17 floats
(pri sec ter pos oe dmm shape tat FA1 FA2 fred primphi secphi terphi
posphi secdep secdeperr) + 6 ints (primaryGd primaryBdRsn secondaryGd
secondaryBdRsn secOvrRid secOvrRidRsn) + 2 floats (albedo p05/p50).

Then, for each of the 8 rows x {alt,med}:
  1. prints our stat vs TEC stat for the gate-relevant quantities
     (pri/sec/ter/pos/oe/fa1/fa2/fred) with relative difference;
  2. recomputes the SOURCE gate verdicts on BOTH sides with each side's
     OWN stored values (TEC verdict from the int flags written by the
     chain + a recompute from its FA values; our verdict from our
     stats.json) and says which numbers could have moved the flag;
  3. classifies the dominant mechanism per row:
       fa1/fa2 provenance   (TEC FA1/FA2 differ from ours by >20 %)
       sec/ter/pos level    (a gate-relevant level stat differs >5 %)
       oe/odd-even          (sigoe differs by a factor or more)
       consistent           (all close; then the flag inputs agree)
Outputs: runs/archive/tier1_gate_tecref_20261109/tier1_gate_tecref8_comparison.
20261109.csv + stdout report.  Read-only.
"""

from __future__ import annotations

import csv
import glob
import json
import os

_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TEC = os.path.join(_ROOT, "runs", "tier1_gate_tecref_20261109", "tec")
INH = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
OUT = os.path.join(_ROOT, "runs", "tier1_gate_tecref_20261109",
                   "tier1_gate_tecref8_comparison_20261109.csv")
ROWS = [("199688472", "1"), ("199688420", "1"), ("288638936", "2"),
        ("120826158", "1"), ("230086768", "1"), ("229799691", "1"),
        ("219851336", "1"), ("198416052", "1")]
F17 = ("pri", "sec", "ter", "pos", "oe", "dmm", "shape", "tat", "fa1",
       "fa2", "fred", "primphi", "secphi", "terphi", "posphi", "secdep",
       "secdeperr")
GATE = ("pri", "sec", "ter", "pos", "oe", "fa1", "fa2", "fred")


def tec_values(tic: str, pn: int, fx: str) -> dict | None:
    t16 = tic.rjust(16, "0")
    jd = os.path.join(TEC, f"{t16}_p{pn}_S14-86_2min")
    if not os.path.isdir(jd):
        return None
    prefix = "spoc_modshift_med_" if fx == "med" else "spoc_modshift_"
    for f in sorted(glob.glob(os.path.join(jd, prefix + "*.txt"))):
        if fx == "alt" and os.path.basename(f).startswith("spoc_modshift_med_"):
            continue  # the alt prefix is a substring of the med one
        for line in open(f):
            toks = line.split()
            if len(toks) < 27:
                continue
            if (toks[0].lstrip("0") or "0") != tic or int(toks[1]) != pn:
                continue
            v = {name: float(toks[2 + i]) for i, name in enumerate(F17)}
            v["primaryGd"] = int(toks[19])
            v["secondaryGd"] = int(toks[21])
            v["secOvrRid"] = int(toks[23])
            return v
    return None


def inhouse_values(tic: str, pn: str, fx: str) -> dict | None:
    t16 = tic.rjust(16, "0")
    p = os.path.join(INH, "per-target-results", f"{t16}_S14-86_2min",
                     f"dvt_{t16}_p{pn}_{fx}.stats.json")
    if not os.path.exists(p):
        return None
    s = json.load(open(p))["stats"]
    return {"pri": float(s["sigpri"]), "sec": float(s["sigsec"]),
            "ter": float(s["sigter"]), "pos": float(s["sigpos"]),
            "oe": float(s["sigoe"]), "fa1": float(s["sigfa1"]),
            "fa2": float(s["sigfa2"]), "fred": float(s["fred"]),
            "primaryGd": None, "secondaryGd": None, "secOvrRid": None}


def verdicts(v: dict) -> dict:
    """Source conditions (modshift_test.py L576-626) on one side's values."""
    fr = v["fred"]
    pr = v["pri"] / (1.0 if fr == 0 else fr)
    return {
        "uniq_bad": (v["fred"] == 0.0) or (pr < v["fa1"])
                    or (v["pri"] - v["ter"] < v["fa2"])
                    or (v["pri"] - v["pos"] < v["fa2"]),
        "sigsec_bad": (v["sec"] / (1.0 if fr == 0 else fr) >= v["fa1"])
                      and (v["sec"] - v["ter"] >= v["fa2"])
                      and (v["sec"] - v["pos"] >= v["fa2"]),
        "oe_flag": v["oe"] > 2.8,
        "oe_flag4": v["oe"] > 4.0,
    }


def rel(a: float, b: float) -> float | None:
    if a is None or b is None or a == 0 or b == 0:
        return None
    return (a - b) / b


def main() -> int:
    out_rows: list[dict] = []
    for tic, pn in ROWS:
        for fx in ("alt", "med"):
            tv = tec_values(tic, int(pn), fx)
            iv = inhouse_values(tic, pn, fx)
            row = {"tic": tic, "planet": pn, "branch": fx,
                   "tec_found": tv is not None, "inh_found": iv is not None}
            if tv is None:
                # distinguish: triage-PASS + C++-void vs failed-upstream vs error
                t16 = tic.rjust(16, "0")
                jd = os.path.join(TEC, f"{t16}_p{int(pn)}_S14-86_2min")
                ft = ""
                for f in glob.glob(os.path.join(jd, "spoc_fluxtriage_*.txt")):
                    for line in open(f):
                        t = line.split()
                        if len(t) >= 3 and t[0].lstrip("0") == tic and t[1] == pn:
                            ft = " ".join(t[2:])          # e.g. "1 PASS"
                            break
                if "PASS" in ft:
                    row["note"] = (f"TEC-void: flux-triage [{ft}] but C++ modshift "
                                   "stage returned no stat row (triage-PASS void "
                                   "class) — no numbers in the production stat "
                                   "tables for this TCE")
                else:
                    row["note"] = ("TEC row missing: upstream step failed or "
                                   "job error before the stats stage (see "
                                   "wrapper summary)")
                out_rows.append(row)
                continue
            if iv is None:
                row["note"] = "in-house row missing (unexpected for this set)"
                out_rows.append(row)
                continue
            for k in GATE:
                row[f"tec_{k}"] = round(tv[k], 4)
                row[f"inh_{k}"] = round(iv[k], 4)
                rr = rel(iv[k], tv[k])
                row[f"rel_{k}"] = round(rr, 4) if rr is not None else ""
            tvd, ivd = verdicts(tv), verdicts(iv)
            row.update({"tec_uniq_bad": tvd["uniq_bad"],
                        "tec_sigsec_bad": tvd["sigsec_bad"],
                        "tec_oe_flag": tvd["oe_flag"],
                        "tec_secondaryGd_written": tv["secondaryGd"],
                        "tec_secOvrRid_written": tv["secOvrRid"],
                        "inh_uniq_bad": ivd["uniq_bad"],
                        "inh_sigsec_bad": ivd["sigsec_bad"],
                        "inh_oe_flag": ivd["oe_flag"]})
            # mechanism classification
            def _r(a, b):
                rr = rel(a, b)
                return abs(rr) if rr is not None else 0.0
            mechs = []
            fa_rel = max(_r(iv["fa1"], tv["fa1"]), _r(iv["fa2"], tv["fa2"]))
            if fa_rel > 0.2:
                mechs.append("fa1/fa2-provenance")
            lvl = max(_r(iv[k], tv[k]) for k in ("pri", "sec", "ter", "pos"))
            if lvl > 0.05:
                worst = max(("pri", "sec", "ter", "pos"), key=lambda k: _r(iv[k], tv[k]))
                mechs.append(f"{worst}-level")
            if _r(iv["oe"], tv["oe"]) > 0.5:
                mechs.append("oe/odd-even")
            if not mechs:
                mechs.append("consistent(<=5%)")
            row["mechanism"] = "+".join(mechs)
            out_rows.append(row)
    _fields = list(dict.fromkeys(k for r in out_rows for k in r))
    w = csv.DictWriter(open(OUT, "w", newline=""), fieldnames=_fields)
    w.writeheader()
    w.writerows(out_rows)
    # ---- console report ----
    for r in out_rows:
        print(f"\n=== {r['tic']} p{r['planet']} [{r['branch']}]  "
              f"mechanism: {r.get('mechanism', '')}")
        if "note" in r:
            print("   " + r["note"])
            continue
        print("   %-5s %12s %12s %8s   %-5s %12s %12s %8s" % (
            "stat", "tec", "inhouse", "rel%   ", "stat", "tec", "inhouse",
            "rel%"))
        for i, k in enumerate(GATE[:4]):
            print("   %-5s %12.4g %12.4g %+6.1f%%   %-5s %12.4g %12.4g %+6.1f%%"
                  % (k, r["tec_" + k], r["inh_" + k],
                     (r["rel_" + k] or 0) * 100,
                     GATE[i + 4], r["tec_" + GATE[i + 4]],
                     r["inh_" + GATE[i + 4]],
                     (r["rel_" + GATE[i + 4]] or 0) * 100))
        print("   flags  TEC uniq_bad=%s sigsec_bad=%s oe_flag=%s | "
              "INH uniq_bad=%s sigsec_bad=%s oe_flag=%s" % (
                  r["tec_uniq_bad"], r["tec_sigsec_bad"], r["tec_oe_flag"],
                  r["inh_uniq_bad"], r["inh_sigsec_bad"], r["inh_oe_flag"]))
    print(f"\nwrote {len(out_rows)} branch-rows -> {os.path.basename(OUT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
