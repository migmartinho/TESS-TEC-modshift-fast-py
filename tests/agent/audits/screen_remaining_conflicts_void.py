#!/usr/bin/env python
"""Screen the 26 un-run Tier-1 gate-conflict rows for the TEC void signature.

Context (2026-11-09): the 8-row TEC reference run showed a class of conflict
rows where TEC's C++ stat stage returns NO stat row on a flux-triage-PASS TCE
(199688472 p1, 199688420 p1, 229799691 p1), and the identical signature hits 3
SME-50 rows (24059530 p1, 89281405 p1, 428735978 p1) — 6/6, both flux flavors.
In our own statistics every one of those 12 branches carries at least one
degenerate sub-event:

  odd-deg  : odd-parity depth flat (<5 % of main) or sign-flipped
  evn-deg  : same, even parity
  nf*      : a non-primary (sec/ter/pos) event not found in the C++ window
  le0*     : a non-primary chi-square level <= 0 (flat/negative "depth")
  oe-huge  : sigoe > 20 (the 199688472 pattern — trigger unverified, weak)

This tool applies that proxy to the 26 conflict rows NOT covered by the
reference run and classifies them:

  VOID-RISK  : >=1 degenerate branch  -> "TEC-silent class" is a live
                explanation; treat as a pipeline-coverage difference, NOT a
                statistic disagreement (until contradicted by a TEC run).
  MIXED      : one degenerate + one healthy branch -> needs adjudication.
  HEALTHY    : no proxy match at all -> if both engines flag and production
                does not, it is a deployed-gate-semantics question (doc 6.1
                class) or a true statistic divergence.

Outputs: runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/tier1_gate_26screen_20261109.csv
(one row per TCE x branch + per-row class) and a console summary.  Read-only.
"""

from __future__ import annotations

import csv
import json
import os

_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
RD = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
CONFLICTS = os.path.join(RD, "tier1_gate_conflicts_20261109.csv")
OUT = os.path.join(RD, "tier1_gate_26screen_20261109.csv")
RUN8 = {"199688472": "1", "199688420": "1", "288638936": "2",
        "120826158": "1", "230086768": "1", "229799691": "1",
        "219851336": "1", "198416052": "1"}


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main() -> int:
    rows = list(csv.DictReader(open(CONFLICTS)))
    todo = [(r["tic"], r["planet"]) for r in rows
            if RUN8.get(r["tic"]) != r["planet"]]
    out = []
    for tic, pn in todo:
        t16 = tic.rjust(16, "0")
        for fx in ("alt", "med"):
            p = os.path.join(RD, "per-target-results", f"{t16}_S14-86_2min",
                             f"dvt_{t16}_p{pn}_{fx}.stats.json")
            if not os.path.exists(p):
                continue
            s = json.load(open(p))["stats"]
            td, od, ed = _f(s.get("tdepth_ppm")), _f(s.get("odddepth_ppm")), \
                _f(s.get("evndepth_ppm"))
            sec, ter, pos = _f(s.get("sigsec")), _f(s.get("sigter")), \
                _f(s.get("sigpos"))
            oe = _f(s.get("sigoe")) or 0.0
            sig = []
            if od is not None and (abs(od) < 0.05 * abs(td or 0) or od * (td or 0) < 0):
                sig.append("odd-deg")
            if ed is not None and (abs(ed) < 0.05 * abs(td or 0) or ed * (td or 0) < 0):
                sig.append("evn-deg")
            for ev, name in (("sec_found", "sec"), ("ter_found", "ter"),
                             ("pos_found", "pos")):
                if s.get(ev, True) is False:
                    sig.append(f"{name}-NF")
            for v, name in ((sec, "sec"), (ter, "ter"), (pos, "pos")):
                if v is not None and v <= 0:
                    sig.append(f"{name}-le-0")
            if oe > 20:
                sig.append(f"oe-huge({oe:.0f})")
            out.append({"tic": tic, "planet": pn, "branch": fx,
                        "proxies": "+".join(sig),
                        "degenerate": bool(sig),
                        "od": od, "ed": ed, "td": td,
                        "sec": sec, "ter": ter, "pos": pos, "oe": oe})
    # per-row class
    per = {}
    for r in out:
        key = (r["tic"], r["planet"])
        n_deg = sum(1 for x in out if x["tic"] == r["tic"]
                    and x["planet"] == r["planet"] and x["degenerate"])
        n_tot = sum(1 for x in out if x["tic"] == r["tic"]
                    and x["planet"] == r["planet"])
        per[key] = f"{n_deg}/{n_tot}"
    for r in out:
        f = per[(r["tic"], r["planet"])]
        n_deg, n_tot = (int(x) for x in f.split("/"))
        r["row_class"] = ("VOID-RISK" if n_deg == n_tot
                          else "MIXED" if n_deg else "HEALTHY")
    w = csv.DictWriter(open(OUT, "w", newline=""),
                       fieldnames=list(out[0].keys()))
    w.writeheader()
    w.writerows(out)
    # console summary
    seen = {}
    for r in out:
        seen[f"{r['tic']} p{r['planet']}"] = (r["row_class"], r["proxies"])
    nvr = sum(1 for v in seen.values() if v[0] == "VOID-RISK")
    nmx = sum(1 for v in seen.values() if v[0] == "MIXED")
    nhe = sum(1 for v in seen.values() if v[0] == "HEALTHY")
    print(f"screened {len(seen)} TCE rows (26 expected) -> "
          f"{os.path.basename(OUT)}")
    print(f"  VOID-RISK  {nvr:2d}   (any-branch degenerate proxy; silent-class "
          f"live explanation)")
    print(f"  MIXED      {nmx:2d}   (one page degenerate, one healthy)")
    print(f"  HEALTHY    {nhe:2d}   (no proxy -> deployed-gate / true-mismatch "
          f"candidates)")
    for k in sorted(seen):
        c, p = seen[k]
        print(f"   {c:8s} {k:18s} {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
