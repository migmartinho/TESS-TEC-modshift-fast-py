#!/usr/bin/env python
"""Decompose the 70 Tier-1 gate-conflict rows (report-only, no engine change).

Context (2026-11-09): re-applying TEC's exact Tier-1 gate conditions
(`code/modshift_test.py` L576-626 primaryGd/secondaryGd logic;
`code/rank_tces.py` L451-497 waterfall) to OUR 1k DVT-run statistics
flags 70/250 Tier-1 rows (26 OE, 33 Uniq, 28 SigSec) although production
raised no flags for any of them (verified: production flag strings are
non-empty only on Tier-2 rows of the sample CSV).

This script decomposes each flagged row/branch into its stored inputs to
classify WHERE the divergence from production most likely sits:

* OE rows (sigoe > 2.8) — per-parity sub-fit claim:
    - "OE-signflip" : odd & even depths have opposite signs -> one parity
      sub-fit locked onto a spurious solution (the 428251130 spurious-fit
      class), inflating |odd-even|.
    - "OE-subfit-off": a parity depth deviates >50 % from the main depth ->
      one sub-fit is far from the full-fit solution.
    - "OE-real-claim": both parity sub-fits sane; the odd/even difference
      is a genuine ~sigma-level claim (formula-consistent) -> needs TEC
      reference values to adjudicate which side is right.
  Formula check: sigoe = |od-ed|/sqrt(og^2+eg^2); og/eg not stored, but
  under the half-sample scaling og ~= eg ~= sqrt(2)*depsig_main, so
  sigoe ~= |od-ed|/(2*depsig); the ratio is reported (check is exact only
  if the two parity subs have equal depsig within sqrt(2) scaling).
  Per-parity point counts come from the run's timing JSON
  (substeps.page_<fx>.oe.{odd,even}.n).

* Uniq rows (primaryGd False) — which sub-condition fired and its slack:
    C1 sigpri/fred < fa1       C2 sigpri-sigter < fa2
    C3 sigpri-sigpos < fa2     C4 fred == 0
    (source L579-592: both ratio tests divide by fred, threshold = FA1;
    the difference tests use FA2)
    slack = how far the violating side sits beyond the threshold, as a
    fraction of the threshold.  <=15 % -> "UNIQ-thin" (a near-boundary
    value; the doc 6.1 deployed-threshold quirk is a live candidate);
    >15 % -> "UNIQ-fat" (a real primary-vs-ter/pos discrepancy claim).

* SigSec rows (secondaryGd True = significant secondary) — all three of
    D1 sigsec/fred >= fa1   D2 sigsec-sigter >= fa2   D3 sigsec-sigpos >= fa2
    must hold (source L593-604); the slack of the TIGHTEST of the three is
    reported.
    <=15 % -> "HS-thin" (near-boundary; threshold quirk candidate);
    >15 % -> "HS-fat" (genuine significant-secondary claim).

Outputs: runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/tier1_gate_decomposition_
20261109.csv (one row per TCE x branch) + a bucket summary.
"""

from __future__ import annotations

import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
RD = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
CONFLICTS = os.path.join(RD, "tier1_gate_conflicts_20261109.csv")
SAMPLE = os.path.join(_ROOT, "data",
                      "tess-spoc-2min-tces_sample-1k_uniform-sampling-250-"
                      "per-set_11-3-2026_1517.csv")
OUT = os.path.join(RD, "tier1_gate_decomposition_20261109.csv")
THIN = 0.15          # slack <= 15 % of threshold -> near-boundary


def _f(x: object) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main() -> int:
    rows = list(__import__("csv").DictReader(open(CONFLICTS)))
    # SPOC ephemeris period per row (run XML) for the fit-drift check
    spoc_period: dict[tuple[str, str], float | None] = {}
    sys.path.insert(0, os.path.join(_ROOT, "inhouse"))
    import glob as _g  # noqa: PLC0415
    XMLDIR = ("/nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/"
              "data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/"
              "multi-sector/multisector_s0014-s0086")
    import modshift_tess  # noqa: PLC0415
    for r in rows:
        t16 = r["tic"].rjust(16, "0")
        try:
            xmls = sorted(_g.glob(os.path.join(
                XMLDIR, "tess*-s0014-s0086-%s-*_dvr.xml" % t16)))
            ep = modshift_tess.parse_dvxml(xmls[-1], int(r["planet"]))
            spoc_period[(r["tic"], r["planet"])] = float(ep["period"])
        except Exception:
            spoc_period[(r["tic"], r["planet"])] = None

    out_rows: list[dict] = []
    for r in rows:
        t16 = r["tic"].rjust(16, "0")
        pn = r["planet"]
        tp_spo = spoc_period.get((r["tic"], pn))
        for fx in ("alt", "med"):
            p = os.path.join(RD, "per-target-results", f"{t16}_S14-86_2min",
                             f"dvt_{t16}_p{pn}_{fx}.stats.json")
            if not os.path.exists(p):
                continue
            d = json.load(open(p))
            s = d["stats"]
            od, ed = _f(s.get("odddepth_ppm")), _f(s.get("evndepth_ppm"))
            td, ds = _f(s.get("tdepth_ppm")), _f(s.get("depsig_ppm"))
            sigoe = _f(s.get("sigoe"))
            pri, sec = _f(s.get("sigpri")), _f(s.get("sigsec"))
            ter, pos = _f(s.get("sigter")), _f(s.get("sigpos"))
            fa1, fa2, fr = (_f(s.get("sigfa1")), _f(s.get("sigfa2")),
                            _f(s.get("fred")))
            Pfit = _f(d.get("fit", {}).get("period_days") or d.get(
                "period_days"))
            # per-parity point counts from timing JSON
            no = ne = None
            tj = os.path.join(RD, "per-target-results",
                              f"{t16}_S14-86_2min",
                              f"dvt_{t16}_p{pn}.timing.json")
            if os.path.exists(tj):
                tj_ = json.load(open(tj)).get("substeps", {}).get(
                    "page_" + fx, {}).get("oe", {})
                no = tj_.get("odd", {}).get("n")
                ne = tj_.get("even", {}).get("n")
            # ---------------- OE decomposition ----------------
            oe_flag = (sigoe or 0) > 2.8
            oe_bucket = ""
            if oe_flag and od is not None and ed is not None:
                if od * ed < 0:
                    oe_bucket = "OE-signflip"
                elif td and (abs(od / td - 1) > 0.5 or abs(ed / td - 1) > 0.5):
                    oe_bucket = "OE-subfit-off"
                else:
                    oe_bucket = "OE-real-claim"
            # formula check under the sqrt(2) half-sample scaling
            formula_ratio = None
            if oe_flag and od is not None and ed is not None and ds:
                check = abs(od - ed) / (2.0 * ds)
                if check > 0:
                    formula_ratio = round((sigoe or 0) / check, 3)
            impled_og = None
            if oe_flag and od is not None and ed is not None and sigoe:
                impled_og = round(abs(od - ed) / (sigoe * 2.0 ** 0.5), 2)
            # ---------------- Uniq decomposition ----------------
            # source L576-592:  primaryGd False iff fred==0 OR
            # primsig/fred < FA1 OR primsig-sigter < FA2 OR primsig-sigpos < FA2
            uniq_fire = []
            slack = {}
            fr2 = 1.0 if fr == 0.0 else fr
            if None not in (pri, ter, pos, fa1, fa2, fr):
                if fr == 0.0:
                    uniq_fire.append("C4-fred0")
                for c, a, b in (("C1-sigpri/fred<fa1", pri / fr2, fa1),
                                ("C2-sigpri-sigter<fa2", pri - ter, fa2),
                                ("C3-sigpri-sigpos<fa2", pri - pos, fa2)):
                    if a is None or a >= b:
                        continue
                    uniq_fire.append(c)
                    slack[c] = round((b - a) / b, 4)
            uniq_bucket = ""
            if uniq_fire:
                sl = [abs(v) for v in slack.values()]
                uniq_bucket = ("UNIQ-thin" if (sl and min(sl) <= THIN)
                               else "UNIQ-fat")
            # ---------------- SigSec decomposition ----------------
            # source L593-604: significant (bad) = NOT(sigsec/fred < fa1
            # OR sigsec-sigter < fa2 OR sigsec-sigpos < fa2) -> all three
            # must hold at/beyond; the tightest margin decides the bucket.
            dvals = {}
            if None not in (sec, ter, pos, fa1, fa2, fr):
                dvals["D1-sigsec/fred>=fa1"] = (sec / fr2 - fa1, fa1)
                dvals["D2-sigsec-sigter>=fa2"] = (sec - ter - fa2, fa2)
                dvals["D3-sigsec-sigpos>=fa2"] = (sec - pos - fa2, fa2)
            hs_flag = all(v[0] >= 0 for v in dvals.values()) if dvals else False
            hs_slacks = {k: round(v[0] / v[1], 4) for k, v in dvals.items()}
            hs_bucket = ""
            if hs_flag and hs_slacks:
                hs_bucket = ("HS-thin" if min(hs_slacks.values()) <= THIN
                             else "HS-fat")
            # ---------------- fit-drift check ----------------
            fit_drift = None
            if Pfit is not None and tp_spo:
                fit_drift = round(abs(Pfit - tp_spo) / tp_spo, 6)
            out_rows.append({
                "tic": r["tic"], "planet": pn, "branch": fx,
                "gate_tags": r.get("gate_tags", ""),
                "sigoe": sigoe, "odddepth_ppm": od, "evndepth_ppm": ed,
                "tdepth_ppm": td, "depsig_ppm": ds,
                "oe_claim_ppm": round(abs((od or 0) - (ed or 0)), 1),
                "oe_claim_pct_of_depth":
                    round(abs((od or 0) - (ed or 0)) / abs(td or 1) * 100, 2),
                "oe_formula_ratio": formula_ratio,
                "implied_og_ppm": impled_og,
                "n_odd_pts": no, "n_even_pts": ne,
                "sigpri": pri, "sigsec": sec, "sigter": ter, "sigpos": pos,
                "sigfa1": fa1, "sigfa2": fa2, "fred": fr,
                "uniq_fired": "|".join(uniq_fire),
                "uniq_slack": json.dumps(slack),
                "hs_flag": hs_flag,
                "hs_slack": json.dumps(hs_slacks),
                "fit_period": Pfit, "spoc_period": tp_spo,
                "fit_drift_rel": fit_drift,
                "bucket": "+".join(x for x in (oe_bucket, uniq_bucket,
                                               hs_bucket) if x),
                "prod_flags": r.get("prod_flags", ""),
            })
    import csv as _csv
    w = _csv.DictWriter(open(OUT, "w", newline=""),
                        fieldnames=list(out_rows[0].keys()))
    w.writeheader()
    w.writerows(out_rows)
    # ---------------- summary ----------------
    from collections import Counter
    b = Counter()
    for x in out_rows:
        for part in x["bucket"].split("+"):
            if part:
                b[part] += 1
    print(f"wrote {len(out_rows)} branch-rows -> {os.path.basename(OUT)}")
    print("\nbucket summary (branch-level):")
    for k, v in sorted(b.items(), key=lambda kv: -kv[1]):
        print(f"  {k:<16} {v}")
    # representative rows per bucket
    print("\nrepresentative rows (largest claim / fattest):")
    seen = set()
    for x in out_rows:
        for part in x["bucket"].split("+"):
            if part in seen:
                continue
            if not part:
                continue
            seen.add(part)
            extra = ""
            if part.startswith("OE"):
                extra = (f"claim={x['oe_claim_ppm']} ppm "
                         f"({x['oe_claim_pct_of_depth']} %), "
                         f"od={x['odddepth_ppm']}, ed={x['evndepth_ppm']}, "
                         f"t={x['tdepth_ppm']}, "
                         f"n_oe={x['n_odd_pts']}/{x['n_even_pts']}")
            elif part.startswith(("UNIQ", "HS")):
                extra = (f"fired=[{x['uniq_fired'] or 'all-3-D'}] "
                         f"slack={x['uniq_slack'] or x['hs_slack']}")
            print(f"  {part:<14} {x['tic']} p{x['planet']} {x['branch']}  "
                  f"{extra}")
    print(f"\nOE formula-check ratios "
          f"({x['oe_formula_ratio']} class): see CSV column.")
    fr = [x["oe_formula_ratio"] for x in out_rows
          if x["oe_formula_ratio"]]
    if fr:
        print(f"  n={len(fr)} min={min(fr)} max={max(fr)} "
              f"(1.0 = exact under sqrt(2) scaling)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
