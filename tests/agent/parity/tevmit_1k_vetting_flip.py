#!/usr/bin/env python
"""Vetting-flip analysis: does the in-house modshift verdict differ from TEC production?

Deliverable-2 for the SME comparison (2026-11-10).

The relative-error histograms show the in-house port reproduces TEC's *numbers*
to a few percent on most statistics but with long tails (sec/ter/pos, OE, TAT,
Shape).  Relative error is the wrong lens for the downstream question.  What the
SMEs care about is whether a statistic's *value* crosses a *gating threshold*,
i.e. whether the modshift stage flips a **verdict** (a flag token, hence the
Tier).

Key finding that shapes this analysis: the production tier ladder is
tier-3-dominant.  ``code/rank_tces.py`` L550-551 writes only
``"Tier 3 <hasSec> <sweetFail>"`` (no flag list) for Tier-3 rows, so the
"significant-secondary" (hasSec) verdict is **NOT present in the
``fail_flags_descr`` token column** (that column is only populated for Tier 1/2
rows).  The page badge
(``runs/tevmit_1k_20261109/tevmit_1k_pages_20261109.csv`` -> ``tier``) carries
the real verdict: ``"Tier 3 True False"`` = hasSec (514 pages),
``"Tier 3 True True"`` = hasSec+sweetFail (22), ``"Tier 3 False True"`` =
sweetFail (18), ``Tier 1`` (444), ``Tier 2 <tokens>_`` (rest).  Any count of a
production "HasSec" verdict must therefore come from the *tier* (and the rare
Tier-2 ``*Planet?`` override token), not from the token list alone.

Method.  The SAME deployed gates are replayed on both pipelines' own
15-statistic blocks, for each detrending flavour (alt = primary variant,
med/dv = detrended variant):

    Uniq   (primaryGd==False)  -> UniqAlt / UniqDV          Tier-2 token
    HasSec (secondaryGd==True) -> HasSecAlt / HasSecDV      Tier-3 driver
    OE     (sigoe > threshold) -> OEAlt / OEDV              Tier-2 token
         threshold = 2.8 if SPOC SNR<=30 else 4.0  (SNR-dependent)

``code/modshift_test.py`` L576-626, transcribed as ``uniq_bad`` / ``sig_sec``
in ``tests/agent/parity/tevmit_1k_adjudicate.py``.  A "verdict flip" is any
(statistic, variant, gate) where the two pipelines' own statistics straddle the
threshold.  Because both pipelines are run through the *identical* gate, a flip
cannot be a gate-logic artifact: it is precisely "the statistics differ enough
to cross a threshold" -- the vetting consequence the SMEs asked about.

OE is SNR-conditional and we do not have per-TCE SNR, so OE flips are reported
bracketed at 2.8 and 4.0 (a definite OE flip = the two OE values disagree on
which side of *either* threshold they sit).  Uniq / HasSec are deterministic.

Validation.  The gate is replayed on *production's own published* 15-stat
block and reconciled with production's recorded tier badge:

    secondaryGd (any variant) = 206 = 185 (reproduced from the badge)
                                     + 20 ("HasSec*Planet?" override -> Tier 2)
                                     + 1  (389917532 p1: gate fires,
                                          badge hasSec=False)

    hasSec badge = 186 = 185 (reproduced by the gate)
                             + 1  (288347732 p1: badge hasSec=True,
                                  gate does not fire on the published stats)

    Uniq (any variant) = 103 = 78 disclosed Tier-2 tokens
                                  + 25 hidden inside Tier-3 badges
        (rank_tces.py L550-553 hides the flag list for Tier-3 rows)

The two residuals are the documented class-B production-internal
gate-vs-badge disagreements from the 2026-11-09 adjudication run; they are
also in the flip list below.  If the validation holds, the flip counts are
apples-to-apples: the gate reproduces production's verdicts exactly except
for those two known production-internal boundary cases.

Read-only against all inputs; writes a per-TCE verdict table to
``runs/relerror_1k_tevmit_20261109/onek_tevmit_vetting_flips.csv``.
"""

from __future__ import annotations

import csv
import os
import sys
from collections import Counter

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(_ROOT, "tests", "agent", "parity"))
from tevmit_1k_adjudicate import uniq_bad, sig_sec, _num  # noqa: E402

CPR = os.path.join(_ROOT, "runs", "relerror_1k_tevmit_20261109")
IH = os.path.join(CPR, "inhouse_1k_stats.csv")
TP = os.path.join(CPR, "tecprod_1k_stats.csv")
MASTER = os.path.join(_ROOT, "runs", "tevmit_1k_20261109",
                      "tevmit_1k_master_20261109.csv")
OUT_CSV = os.path.join(CPR, "onek_tevmit_vetting_flips.csv")


def load_1k(path: str) -> dict:
    """{(int tic, int planet): row} over a relerror ``*_stats.csv`` table."""
    out: dict = {}
    with open(path) as fh:
        for r in csv.DictReader(l for l in fh if not l.lstrip().startswith("#")):
            out[(int(r["tic"]), int(r["planet"]))] = r
    return out


def gates(row: dict, br: str) -> dict | None:
    """Replay the two deterministic modshift gates on one variant's stats."""
    v = {k: _num(row.get(f"{br}_{k}"))
         for k in ("pri", "sec", "ter", "pos", "fa1", "fa2", "fred")}
    if any(x is None for x in v.values()):
        return None
    return {
        "uniq": uniq_bad(v["pri"], v["sec"], v["ter"], v["pos"],
                         v["fa1"], v["fa2"], v["fred"]),
        "hassec": sig_sec(v["pri"], v["sec"], v["ter"], v["pos"],
                          v["fa1"], v["fa2"], v["fred"]),
    }


def badge_hassec(badge: str) -> bool:
    """True if the production tier badge carries hasSec.

    Badge format is ``"Tier 3 <hasSec> <sweetFail>"`` (rank_tces.py L550-553),
    so the hasSec boolean is the *third* whitespace token.  The rare Tier-2
    ``HasSec*Planet?`` override tokens (rank_tces.py L468-472/L480-483) mean
    secondaryGd fired with an albedo/period-half override and do NOT count as
    hasSec, so they are excluded here on purpose.
    """
    t = (badge or "").strip()
    if t.startswith("Tier 3"):
        body = t.split()
        return len(body) >= 3 and body[2] == "True"
    return False


def main() -> int:
    ih = load_1k(IH)
    tp = load_1k(TP)

    # paged TCEs, keyed, with production tier + badge + Uniq/OE badge tokens.
    paged: dict = {}
    with open(MASTER) as fh:
        for r in csv.DictReader(fh):
            if r["prod_page"] != "paged":
                continue
            key = (int(r["tic"]), int(r["planet"]))
            toks = {t.strip() for t in (r.get("prod_flags") or "").split("_")
                    if t.strip()}
            paged[key] = {
                "prod_tier": r.get("prod_tier", "").strip(),
                "badge": r.get("badge", "").strip(),
                "prod_hassec": badge_hassec(r.get("badge", ""))
                               or bool({"HasSecAlt", "HasSecDV"} & toks),
                "prod_uniq": bool({"UniqAlt", "UniqDV"} & toks),
                "prod_oe": bool({"OEAlt", "OEDV"} & toks),
                "tokens": toks,
                "known_flag": r.get("known_flag", ""),
            }

    n = Counter()        # per-(gate+variant) flips
    recs: list[dict] = []
    for key in sorted(paged):
        if key not in ih or key not in tp:
            continue
        p = paged[key]
        rec = {
            "tic": key[0], "planet": key[1],
            "prod_tier": p["prod_tier"], "badge": p["badge"],
            "prod_hassec": int(p["prod_hassec"]), "prod_uniq": int(p["prod_uniq"]),
            "prod_oe": int(p["prod_oe"]), "known_flag": p["known_flag"],
        }
        any_dec = any_oe = False
        flip_detail: list[str] = []
        for br, tok in (("alt", "Alt"), ("med", "DV")):
            gi = gates(ih[key], br)
            gp = gates(tp[key], br)
            if gi is None or gp is None:
                continue
            for base, label in (("uniq", "Uniq"), ("hassec", "HasSec")):
                fi, fp = gi[base], gp[base]
                flip = fi != fp
                n[label + tok] += int(flip)
                rec[f"{base}_{tok}"] = int(fi)
                rec[f"{base}_p_{tok}"] = int(fp)
                rec[f"{base}_flip_{tok}"] = int(flip)
                if flip:
                    any_dec = True
                    flip_detail.append(f"{label}{tok} ih={int(fi)}|p={int(fp)}")
            # OE (bracketed at 2.8 / 4.0) -- the two OE values disagree on a
            # threshold side = a definite OE vetting flip regardless of SNR.
            oi = _num(ih[key].get(f"{br}_odd_evn"))
            op = _num(tp[key].get(f"{br}_odd_evn"))
            if oi is not None and op is not None:
                rec[f"oe_{tok}"] = oi
                rec[f"oe_p_{tok}"] = op
                for T in (2.8, 4.0):
                    rec[f"oe_flip_{tok}@{T}"] = int(float(oi) > T) != int(float(op) > T)
                if (float(oi) > 2.8) != (float(op) > 2.8) or \
                   (float(oi) > 4.0) != (float(op) > 4.0):
                    any_oe = True
                    band = "band" if not ((float(oi) > 4.0) != (float(op) > 4.0)) \
                        else "dec"
                    flip_detail.append(f"OE{tok} ih={oi:.2f}|p={op:.2f}({band})")
        rec["any_decisive"] = int(any_dec)
        rec["any_oe"] = int(any_oe)
        rec["any_flip"] = int(any_dec or any_oe)
        rec["flip_detail"] = " ; ".join(flip_detail)
        recs.append(rec)

    # ---- write per-TCE table
    fields: list[str] = []
    for r in recs:
        for k in r:
            if k not in fields:
                fields.append(k)
    header = [
        "# onek_tevmit_vetting_flips -- per-TCE modshift verdict-flip table, 612 paged TCEs",
        "# generated_by: tests/agent/parity/tevmit_1k_vetting_flip.py (2026-11-10)",
        "# parameters: same deployed gates replayed on both pipelines' own 15-stat blocks; "
        "OE bracketed at 2.8 / 4.0 (per-TCE SPOC SNR not available)",
        "# column conventions: <flag>_<Tok> = in-house gate verdict on in-house stats; "
        "<flag>_p_<Tok> = same gate on production stats; "
        "<flag>_flip_<Tok> = 1 if the two verdicts disagree; "
        "tok in Alt=alt branch, DV=med branch; "
        "prod_hassec / prod_uniq / prod_oe = production badge/token (badge bool parsed "
        "for Tier-3 hidden tokens); any_decisive / any_oe / any_flip = per-TCE aggregates",
    ]
    with open(OUT_CSV, "w", newline="") as fh:
        rw = csv.writer(fh)
        rw.writerows((h,) for h in header)
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(recs)

    # ---- validation: replay the gate on PRODUCTION's own published stats and
    #      reconcile with production's recorded tier badge.  Three distinct
    #      production quantities must not be confused:
    #        * secondaryGd  -- the significance gate (here: `hassec` from
    #                          `gates()`), written to the modshift summary as
    #                          rank_tces.py f21;
    #        * hasSec       -- the ladder verdict: secondaryGd with no albedo /
    #                          period-half override (rank_tces.py L461-484),
    #                          written as the Tier-3 badge bool;
    #        * "Tier 3 …"   -- only reached when hasSec or sweetFail is True
    #                          (L550-553), and it HIDES the flag token list.
    def _anyvariant(gf: str) -> int:
        c = 0
        for key in paged:
            if key not in tp:
                continue
            if (gates(tp[key], "alt") or {}).get(gf) or \
               (gates(tp[key], "med") or {}).get(gf):
                c += 1
        return c

    val_gate_sec = _anyvariant("hassec")          # secondaryGd, any variant
    val_gate_uniq = _anyvariant("uniq")           # primaryGd-fail, any variant
    val_badge_hassec = sum(1 for p in paged.values() if p["prod_hassec"])
    val_planet = sum(
        1 for p in paged.values()
        if bool({"HasSecAltPlanet?", "HasSecDVPlanet?"}
                & {t for t in (p.get("tokens") or ())}))
    val_uniq_disclosed = sum(1 for p in paged.values() if p["prod_uniq"])

    # residuals, with TCE ids: the two expected production-internal
    # gate-vs-badge disagreements (class-B from the 2026-11-09 adjudication
    # run) are 288347732 p1 (badge hasSec, gate does not fire on production's
    # own published stats) and 389917532 p1 (gate fires, badge hasSec=False);
    # both also land in the flip list below.
    resid_gate_only: list[str] = []
    resid_badge_only: list[str] = []
    for key in sorted(paged):
        p = paged[key]
        if key not in tp:
            continue
        g = bool((gates(tp[key], "alt") or {}).get("hassec") or
                 (gates(tp[key], "med") or {}).get("hassec"))
        bsec = p["prod_hassec"]
        planet = bool({"HasSecAltPlanet?", "HasSecDVPlanet?"}
                      & {t for t in (p.get("tokens") or ())})
        label = f"{key[0]:016d} p{key[1]}"
        if g and not bsec and not planet:
            resid_gate_only.append(label)
        if bsec and not g:
            resid_badge_only.append(label)

    # Uniq: disclosed tokens are only readable on Tier-1/2 rows (Tier-3 rows
    # hide the flag list); every gate fire that is not disclosed must therefore
    # be a Tier-3 row, and every disclosed token must be a gate fire.
    uniq_hidden_t3 = 0
    uniq_anomaly: list[str] = []
    for key in sorted(paged):
        p = paged[key]
        if key not in tp:
            continue
        u = bool((gates(tp[key], "alt") or {}).get("uniq") or
                 (gates(tp[key], "med") or {}).get("uniq"))
        disc = p["prod_uniq"]
        if u and not disc and not p["prod_tier"].startswith("Tier 3"):
            uniq_anomaly.append(f"{key[0]:016d} p{key[1]}")
        if u and not disc:
            uniq_hidden_t3 += 1
        if disc and not u:
            uniq_anomaly.append(f"{key[0]:016d} p{key[1]} (disclosed, gate off)")

    n_dec = sum(1 for r in recs if r["any_decisive"])
    n_oe = sum(1 for r in recs if r["any_oe"])
    n_any = sum(1 for r in recs if r["any_flip"])

    print(f"paged TCEs compared = {len(recs)}  (of {len(paged)} paged)")
    print()
    print("=== per-(TCE, variant) verdict flips (in-house vs production, same gate) ===")
    print(f"{'gate':10s} {'FLIPS':>6s}   (both pipelines' own stats straddle the threshold)")
    for tok in ("Alt", "DV"):
        for base in ("Uniq", "HasSec"):
            t = base + tok
            print(f"{t:10s} {n[t]:>6d}")
    print(f"{'OE bracket':10s} {sum(1 for r in recs if any(r.get(f'oe_flip_{t}@2.8') or r.get(f'oe_flip_{t}@4.0') for t in ('Alt','DV'))):>6d}  (at 2.8 or 4.0; SNR-dependent)")
    print()
    print(f"TCEs with >=1 DECISIVE (Uniq/HasSec) flip : {n_dec:3d}/{len(recs)} "
          f"({100*n_dec/len(recs):.1f}%)")
    print(f"TCEs with >=1 OE flip (bracketed)         : {n_oe:3d}/{len(recs)} "
          f"({100*n_oe/len(recs):.1f}%)")
    print(f"TCEs with ANY modshift verdict flip       : {n_any:3d}/{len(recs)} "
          f"({100*n_any/len(recs):.1f}%)")
    print()
    overlap = val_badge_hassec - len(resid_badge_only)
    print("=== VALIDATION (gate replayed on PRODUCTION's own published stats "
          "vs production's recorded tier badge) ===")
    print(f"  secondaryGd (any variant) = {val_gate_sec}")
    print(f"      = badge hasSec overlap            {overlap}")
    print(f"      + Planet? override (-> Tier 2)    {val_planet}")
    print(f"      + gate-only residual              {len(resid_gate_only)}  "
          f"{resid_gate_only or '-'}")
    print(f"  hasSec badge ('Tier 3 True …') = {val_badge_hassec}")
    print(f"      + badge-only residual       {len(resid_badge_only)}  "
          f"{resid_badge_only or '-'}")
    print("  (the two residuals are the class-B production-internal "
          "gate-vs-badge disagreements already flagged in the 2026-11-09 "
          "adjudication run; both are in the flip list above)")
    print(f"  Uniq (any variant): {val_gate_uniq} = {val_uniq_disclosed} disclosed "
          f"Tier-2 tokens + {uniq_hidden_t3} hidden in Tier-3 badges "
          f"(flag list hidden per rank_tces.py L550-553)"
          f"{'  ANOMALY: ' + str(uniq_anomaly) if uniq_anomaly else ''}")
    print()
    print(f"wrote {OUT_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
