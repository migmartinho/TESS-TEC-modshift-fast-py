#!/usr/bin/env python
"""Diagnose the two remaining parity families (1k S14-86, paged TCEs).

Diagnose-only (no code changed under inhouse/ or code/).  Two goals, one
script:

1.  **Track 1 -- the ``sec``/``ter``/``pos`` + ``FRed`` fit family** (the 27
    decisive Uniq/HasSec flips): attribute each flipped verdict to the specific
    gate *term* that changed pass/fail between the in-house port and TEC
    production, so a reader sees whether it is a near-zero sign flip, an
    amplitude straddle of FA1/FA2, or a FRed term.

2.  **Track 2 -- the OE value disagreement** (both engines report a real
    odd/even but the numbers differ): show, per TCE, the in-house odd/even
    per-class depths, the |odd-even| base signal (ppm), and the prod/ih OE
    ratio, splitting the flips into (a) a small / near-zero odd/even
    difference amplified by a small per-class error, and (b) a
    contaminated / degenerate parity fold.

The headline finding it establishes: **there is NO systematic value bias** --
the prod/ih ratio has median ~= 1.0 for every stat (DMM tightest, Pri 9th/10th
percentile-level agreement), so the model-scale transcription is faithful and
the flips are concentrated in the statistically-noisier chi2-scan / per-class
significances (sec/ter/pos relative to the residual, and the odd/even
per-class depth difference), i.e. small-signal tail divergence, not a central
value error.

Run:  ./.venv/bin/python tests/agent/parity/tevmit_1k_value_tail_diagnosis.py
Writes:  runs/analysis/relerror_1k_tevmit_20261109/value_tail_diagnosis.csv
"""
from __future__ import annotations

import csv
import glob
import math
import os
import statistics

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
DVT = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
STDIR = os.path.join(
    _ROOT, "data", "tev-mit-tec_1k-tces_s14s86_11-9-2026", "modshift_sweet_stats")
FLIP = os.path.join(
    _ROOT, "runs", "relerror_1k_tevmit_20261109", "onek_tevmit_vetting_flips.csv")
OUT = os.path.join(
    _ROOT, "runs", "relerror_1k_tevmit_20261109", "value_tail_diagnosis.csv")

# production SME order: f[2..12] = pri,sec,ter,pos,OE,dmm,shape,tat,fa1,fa2,fred
KEYS = ["pri", "sec", "ter", "pos", "odd_evn", "dmm", "shape", "tat",
        "fa1", "fa2", "fred"]
STATS = ["pri", "sec", "ter", "pos", "odd_evn", "fred", "dmm"]  # ratio targets
# in-house stats.json key per production stat
IHKEY = {"pri": "sigpri", "sec": "sigsec", "ter": "sigter", "pos": "sigpos",
         "odd_evn": "sigoe", "fred": "fred", "dmm": "dmm",
         "fa1": "sigfa1", "fa2": "sigfa2"}


def load_sme(fn: str) -> dict:
    return {(int(l.split()[0]), int(l.split()[1])): l.split()[2:13]
            for l in open(os.path.join(STDIR, fn)) if len(l.split()) >= 13}


def ih_stats(tic: str, planet: int, br: str) -> dict | None:
    zz = tic.zfill(16)
    g = glob.glob("%s/per-target-results/%s_S14-86_2min/"
                  "dvt_%s_p%d_%s.stats.json"
                  % (DVT, zz, zz, planet, br))
    if not g:
        return None
    import json
    return json.load(open(g[0]))["stats"]


def main() -> None:
    alt = load_sme("spoc_modshift_sector-14-86_20250520.txt")
    med = load_sme("spoc_modshift_med_sector-14-86_20250520.txt")
    flip = [r for r in csv.DictReader(
        l for l in open(FLIP) if not l.lstrip().startswith("#"))]
    prods = {"alt": alt, "med": med}

    # ---- A) population ratio summary (Track: no systematic bias) ----
    ratios: dict[str, dict] = {s: {"mag": [], "signflip": 0} for s in STATS}
    for r in flip:
        z, p, kp = r["tic"], int(r["planet"]), (int(r["tic"]), int(r["planet"]))
        for br in ("alt", "med"):
            for s in STATS:
                if kp not in prods[br]:
                    continue
                pv = float(prods[br][kp][KEYS.index(s)])
                s_ = ih_stats(z, p, br)
                if s_ is None:
                    continue
                iv = s_.get(IHKEY[s])
                if iv in (None, 0) or iv == "" or iv == 0.0 or pv == 0.0:
                    continue
                if (pv > 0) != (iv > 0):
                    ratios[s]["signflip"] += 1
                    continue
                ratios[s]["mag"].append(abs(pv) / abs(iv))

    summary = []
    for s in STATS:
        rr = ratios[s]["mag"]
        if not rr:
            continue
        lr = [math.log(x) for x in rr]
        summary.append({
            "tic": "*", "planet": "-", "branch": "-",
            "section": "A_pop_ratio", "stat": s,
            "n": len(rr), "med": round(statistics.median(rr), 4),
            "mean": round(statistics.mean(rr), 4),
            "stdlog": round(statistics.pstdev(lr), 4),
            "w5pct": round(sum(1 for x in rr if abs(x - 1) < .05) / len(rr), 3),
            "signflip": ratios[s]["signflip"],
        })

    # ---- B) Track 1: crossing-term attribution on the 27 decisive flips ----
    dec = [r for r in flip if r["any_decisive"].strip() in ("1", "True")]
    from collections import Counter
    term_freq = Counter()

    def terms(v: dict) -> dict:
        pri, sec, ter, pos, fred = (v["pri"], v["sec"], v["ter"],
                                    v["pos"], v["fred"])
        fa1, fa2 = v["fa1"], v["fa2"]
        return {
            "U1_pri/fred>=fa1": (pri / fred) >= fa1,
            "U2_pri-ter>=fa2": (pri - ter) >= fa2,
            "U4_pri-pos>=fa2": (pri - pos) >= fa2,
            "H1_sec/fred>=fa1": (sec / fred) >= fa1,
            "H2_sec-ter>=fa2": (sec - ter) >= fa2,
            "H4_sec-pos>=fa2": (sec - pos) >= fa2,
        }

    attrib = []
    for r in dec:
        z, p, kp = r["tic"], int(r["planet"]), (int(r["tic"]), int(r["planet"]))
        for br, pp in (("alt", alt), ("med", med)):
            if kp not in pp:
                continue
            s = ih_stats(z, p, br)
            if s is None:
                continue
            ih = {"pri": s["sigpri"], "sec": s["sigsec"], "ter": s["sigter"],
                  "pos": s["sigpos"], "fred": s["fred"],
                  "fa1": float(pp[kp][KEYS.index("fa1")]),
                  "fa2": float(pp[kp][KEYS.index("fa2")])}
            pr = {k: float(pp[kp][KEYS.index(k)])
                  for k in ("pri", "sec", "ter", "pos", "fred")}
            pr["fa1"], pr["fa2"] = ih["fa1"], ih["fa2"]
            ti, tp = terms(ih), terms(pr)
            flips = [k for k in ti if ti[k] != tp[k]]
            for k in flips:
                term_freq[k] += 1
                attrib.append({
                    "tic": z, "planet": p, "branch": br,
                    "section": "B_crossing_term", "stat": k,
                    "ih": int(ti[k]), "prod": int(tp[k])})
    for k, n in sorted(term_freq.items(), key=lambda x: -x[1]):
        summary.append({"tic": "*", "planet": "-", "branch": "-",
                        "section": "B_term_freq", "stat": k, "n": n,
                        "w5pct": "", "signflip": ""})

    # ---- C) Track 2: OE value disagreements (per-class base signal) ----
    oe_rows = []
    for r in flip:
        z, p, kp = r["tic"], int(r["planet"]), (int(r["tic"]), int(r["planet"]))
        if r["any_oe"].strip() not in ("1", "True"):
            continue
        for br, pp in (("alt", alt), ("med", med)):
            if kp not in pp:
                continue
            s = ih_stats(z, p, br)
            if s is None:
                continue
            ihoe = float(s.get("sigoe", 0.0))
            ppo = float(pp[kp][KEYS.index("odd_evn")])
            od = abs(float(s.get("odddepth_ppm", 0.0) or 0.0))
            ed = abs(float(s.get("evndepth_ppm", 0.0) or 0.0))
            amp = abs(od - ed)
            if ihoe == 0 or ppo == 0:
                continue
            ratio = ppo / ihoe
            hi, lo = max(od, ed), min(od, ed)
            asym = lo / hi if hi > 0 else 0.0
            if hi > 0 and asym < 0.35:
                mode = "asymmetric_fold"     # one parity depth << the other
            elif amp < 500:
                mode = "near_zero_sig"       # true odd/even difference is tiny
            else:
                mode = "finite"
            oe_rows.append({"tic": z, "planet": p, "branch": br,
                            "section": "C_oe_value", "stat": "oe",
                            "ih": round(ihoe, 3), "prod": round(ppo, 3),
                            "amp_ppm": int(amp), "ratio": round(ratio, 3),
                            "mode": mode})
    summary.extend(oe_rows)

    # ---- write ----
    cols = ["tic", "planet", "branch", "section", "stat", "n", "med", "mean",
            "stdlog", "w5pct", "signflip", "ih", "prod", "amp_ppm",
            "ratio", "mode"]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        fh.write("# value-tail parity diagnosis -- 1k S14-86 paged, diagnose-only\n")
        fh.write("# generated_by: tests/agent/parity/tevmit_1k_value_tail_diagnosis.py\n")
        fh.write("# sections:\n")
        fh.write("#   A_pop_ratio  -- prod/ih value ratio per stat (median ~= 1 => no systematic bias)\n")
        fh.write("#   B_crossing_term -- decisive-flip gate term changed pass/fail (Track 1 fit family)\n")
        fh.write("#   C_oe_value   -- OE value disagreement: base |odd-even| signal + mode (Track 2)\n")
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        for row in summary:
            w.writerow({c: row.get(c, "") for c in cols})
    print("wrote", OUT, "rows:", len(summary))
    print("term freq:", dict(term_freq))


if __name__ == "__main__":
    main()
