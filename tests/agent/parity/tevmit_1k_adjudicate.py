#!/usr/bin/env python
"""Adjudicate the 1k TCE population using the TEV/MIT production modshift pages.

Context (2026-11-09).  TEV/MIT shared per-(target, planet) report PDFs for
the 1k S14-S86 uniform sample.  The extractor
(``tests/agent/parity/tevmit_1k_extract_15stats.py``) pulled, per planet:
  * the production 15-statistic block on each modshift page (alt + med
    variants; page order = alt then med, rank_tces.py L593-594),
  * the per-planet tier badge from the page itself,
  * NO-MODSHIFT-PAGE when the production report carries no modshift page
    (the "production silent" class).

This tool joins those with
  * the production tier/flags the 1k sample CSV records
    (``data/tess-spoc-2min-tces_sample-1k_*.csv``: sampled_set,
    fail_flags_descr, known_flag, tec_fluxtriage_*),
  * our in-house 1k-run stats (``runs/archive/inhouse_1k_s14_86_dvt_2026-11-08``),
  * the deployed gate + tier-ladder definitions (verified ground truth,
    read-only):
      - stage gates (code/modshift_test.py L576-626):
          uniq-bad  : sigpri/fred < FA1  OR  sigpri-sigter < FA2
                                     OR  sigpri-sigpos < FA2  (fred==0 -> bad)
          sig-sec   : sigsec/fred >= FA1 AND sigsec-sigter >= FA2
                                        AND sigsec-sigpos >= FA2
      - ladder (code/rank_tces.py L438-554):
          Tier 2 tokens from modshift = UniqAlt_ / UniqDV_ / OEAlt_ / OEDV_
          (OE thresh 2.8, or 4.0 if SPOC SNR>30), HasSecAlt_ / HasSecDV_
          vs the non-flagged HasSecAltPlanet?_ / HasSecDVPlanet?_
          (secOvrRid-override branch), and
      - Tier 3 iff hasSec (HasSec*_Planet?) or sweetFail.
    Non-modshift tier2 tokens (CenOOT/CenTIC/Sweet/PDCsummary/OthTCEMtch/
    RpBig/MoDump) come from other stages and are consumed as given, not
    recomputed (their inputs are not in our data).

Consistency classes audited per 1k row:

  A  page-badge vs 1k-CSV tier           (production internal agreement)
  B  replayed modshift gates on the PRODUCTION page stats
     (uniq/sigsec/oe per variant) vs the modshift-family tokens in
     fail_flags_descr   (deployed-gate agreement)
  C  in-house stats vs production page stats  (per-statistic, alt+med)
  D  page presence: NO-MODSHIFT-PAGE rows vs (a) our in-house claims
     and (b) any flag recorded in the 1k CSV   (the silent class)

Outputs (runs/analysis/tevmit_1k_20261109/):
  tevmit_1k_master_20261109.csv  -- one row per 1k TCE, all of the above
  tevmit_1k_adjudication_20261109.md  -- counts + per-class listings
Read-only against all inputs.
"""

from __future__ import annotations

import csv
import json
import os
import re

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
RUN = os.path.join(_ROOT, "runs", "tevmit_1k_20261109")
PAGES = os.path.join(RUN, "tevmit_1k_pages_20261109.csv")
FILES = os.path.join(RUN, "tevmit_1k_files_20261109.csv")
CSV_1K = os.path.join(_ROOT,
                      "data",
                      "tess-spoc-2min-tces_sample-1k_uniform-sampling-250-per-set_11-3-2026_1517.csv")
INHOUSE_1K = os.path.join(_ROOT, "runs", "inhouse_1k_s14_86_dvt_2026-11-08")
OUT_MASTER = os.path.join(RUN, "tevmit_1k_master_20261109.csv")
OUT_MD = os.path.join(RUN, "tevmit_1k_adjudication_20261109.md")

# production 15-stat cells (extractor names)
STATS = ["pri", "sec", "ter", "pos", "fa1", "fa2", "fred",
         "pri_ter", "pri_pos", "sec_ter", "sec_pos",
         "odd_evn", "dmm", "shape", "tat"]
# in-house stats.json keys for the same quantities
INH = {"pri": "sigpri", "sec": "sigsec", "ter": "sigter", "pos": "sigpos",
       "fa1": "sigfa1", "fa2": "sigfa2", "fred": "fred",
         "pri_ter": "sigpri_sigter", "pri_pos": "sigpri_sigpos",
         "sec_ter": "sigsec_sigter", "sec_pos": "sigsec_sigpos",
         "odd_evn": "sigoe", "dmm": "dmm", "shape": "shape", "tat": "siglr"}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def uniq_bad(pri: float, sec: float, ter: float, pos: float,
             fa1: float, fa2: float, fred: float) -> bool:
    """Deployed primary-unique gate (modshift_test.py L576-626)."""
    if fred == 0:
        return True
    if pri / fred < fa1:
        return True
    if pri - ter < fa2 or pri - pos < fa2:
        return True
    return False


def sig_sec(pri: float, sec: float, ter: float, pos: float,
            fa1: float, fa2: float, fred: float) -> bool:
    """Deployed significant-secondary gate (modshift_test.py L576-626)."""
    if fred == 0 or sec <= 0:
        return False
    if sec / fred < fa1:
        return False
    if sec - ter < fa2 or sec - pos < fa2:
        return False
    return True


def replay(prod: dict | None) -> dict:
    """Replay the modshift-family gates on one variant's 15 stats."""
    if not prod:
        return {"uniq_bad": None, "sigsec": None, "oe": None}
    return {
        "uniq_bad": uniq_bad(_num(prod["pri"]), _num(prod["sec"]),
                             _num(prod["ter"]), _num(prod["pos"]),
                             _num(prod["fa1"]), _num(prod["fa2"]),
                             _num(prod["fred"])),
        "sigsec": sig_sec(_num(prod["pri"]), _num(prod["sec"]),
                          _num(prod["ter"]), _num(prod["pos"]),
                          _num(prod["fa1"]), _num(prod["fa2"]),
                          _num(prod["fred"])),
        "oe": _num(prod["odd_evn"]),
    }


def inhouse(tic: str, pn: str, flavor: str) -> dict | None:
    p = os.path.join(INHOUSE_1K, "per-target-results",
                     f"{tic.rjust(16, '0')}_S14-86_2min",
                     f"dvt_{tic.rjust(16, '0')}_p{pn}_{flavor}.stats.json")
    try:
        return json.load(open(p))["stats"]
    except Exception:
        return None


def _toks(flags: str) -> set[str]:
    return {t.strip() for t in (flags or "").split("_") if t.strip()}


def main() -> int:
    pages = {}
    with open(PAGES) as fh:
        for r in csv.DictReader(fh):
            key = (r["hdr_tic"].lstrip("0"), r["hdr_pn"], r["variant_guess"])
            pages[key] = r
    files = {}
    with open(FILES) as fh:
        for r in csv.DictReader(fh):
            files[(r["fic_pn"])] = r
    k1 = {}
    lines_1k = []
    with open(CSV_1K) as fh:
        for line in fh:
            if line.lstrip().startswith("#"):
                continue
            lines_1k.append(line)
    for r in csv.DictReader(lines_1k):
        k1[(r["target_id"].lstrip("0"), str(int(r["tce_plnt_num"])))] = r

    rows = []
    for (tic, pn), r1k in sorted(k1.items()):
        row = {"tic": tic, "planet": pn,
               "prod_tier": r1k.get("sampled_set", ""),
               "prod_flags": (r1k.get("fail_flags_descr") or "").strip(),
               "known_flag": r1k.get("known_flag", ""),
               "fluxpass": r1k.get("tec_fluxtriage_pass", ""),
               "fluxcomment": (r1k.get("tec_fluxtriage_comment") or "").strip()}
        toks = _toks(row["prod_flags"])
        has_page = any(k[0] == tic and k[1] == f"{int(pn):02d}"
                       for k in pages)
        t16 = tic.rjust(16, "0")
        silent_file = (files.get(f"{tic} p{pn}")
                       or files.get(f"{t16} p{int(pn):02d}")
                       or files.get(f"{tic} p{int(pn):02d}"))
        row["prod_page"] = "paged" if has_page else (
            "SILENT" if silent_file else "NO-REPORT")
        pagebadge = ""
        for fx in ("alt", "med"):
            p = pages.get((tic, f"{int(pn):02d}", fx))
            if not p:
                continue
            row[f"badge"] = row.get("badge") or p.get("tier", "")
            rp = replay(dict(p))
            row[f"prod_{fx}_uniq_bad"] = rp["uniq_bad"]
            row[f"prod_{fx}_sigsec"] = rp["sigsec"]
            row[f"prod_{fx}_oe"] = rp["oe"]
            ih = inhouse(tic, pn, fx)
            if ih is not None:
                row[f"inh_{fx}_pri"] = ih.get("sigpri")
                row[f"inh_{fx}_oe"] = ih.get("sigoe")
                for stat, key in INH.items():
                    pv, iv = _num(p.get(stat)), _num(ih.get(key))
                    if pv is None or iv is None:
                        continue
                    row[f"diff_{fx}_{stat}"] = round(abs(pv - iv), 4)
                    if abs(iv) >= 1e-3:
                        row[f"rel_{fx}_{stat}"] = round(pv / iv - 1.0, 4)
        # --- class A: badge vs CSV tier (only meaningful when paged) ---
        m_badge = re.search(r"Tier\s*(\d)", row.get("badge") or "")
        m_csv = re.search(r"Tier\s*(\d)", row.get("prod_tier") or "")
        bt = m_badge.group(1) if m_badge else ""
        ct = m_csv.group(1) if m_csv else ""
        row["A_badge_tier"] = bt
        if row["prod_page"] != "paged":
            row["A_match"] = None
        else:
            row["A_match"] = (bt != "") and (bt == ct)
        # --- class B: replay vs production ladder verdict ---
        # Ladder semantics (rank_tces.py L544-553):
        #   Tier 1 = no modshift gate fired (and no external flag);
        #   Tier 2 = gate(s) fired, hasSec=False, sweetFail=False;
        #            the table row lists the counted tokens; the HasSec
        #            branch is recorded as '*Planet?' (modSecOvrFlg!=0)
        #            and does NOT count toward nFlags;
        #   Tier 3 = hasSec=True (a significant secondary on some variant)
        #            and/or sweetFail=True; the table row shows the two
        #            booleans, NOT the flag list — modshift tokens are
        #            hidden behind the tier level there.
        # Therefore "token absent" is only a mismatch under Tier 1/2;
        # under Tier 3 the badge booleans (Tier 3 <hasSec> <sweetFail>) are
        # the record, and only the hasSec boolean is replayable against
        # the modshift gate (sweet needs inputs we do not have).
        fams = {
            "UniqAlt": (["UniqAlt"], row.get("prod_alt_uniq_bad")),
            "UniqDV": (["UniqDV"], row.get("prod_med_uniq_bad")),
            "HasSecAlt": (["HasSecAlt", "HasSecAltPlanet?"],
                          row.get("prod_alt_sigsec")),
            "HasSecDV": (["HasSecDV", "HasSecDVPlanet?"],
                         row.get("prod_med_sigsec")),
        }
        def fam_present(fam):
            return any(t in toks for t in fam)
        fired = {k: bool(v) for k, (_, v) in fams.items() if v is not None}
        fired_any = any(fired.values())
        sigsec_fired = fired.get("HasSecAlt") or fired.get("HasSecDV")
        # OE (2.8/4.0 via SPOC SNR — two-sided where 2.8<OE<=4.0)
        oe_flag_fired = []
        oe_ambig = []
        for fx, tok in (("alt", "OEAlt"), ("med", "OEDV")):
            oe = _num(row.get(f"prod_{fx}_oe"))
            if oe is None:
                continue
            if oe > 4.0:
                oe_flag_fired.append(tok)
            elif oe > 2.8:
                oe_ambig.append(tok)
        row["B_snrgate"] = ("SNR-dependent(2.8<OE<=4.0)"
                           if oe_ambig else "")
        tier = row["prod_tier"]
        b_flags = []
        if tier == "Tier 3":
            m3 = re.search(r"Tier\s*3\s+(True|False)\s+(True|False)",
                           row.get("badge") or "")
            if m3:
                badge_hasSec = (m3.group(1) == "True")
                if badge_hasSec != bool(sigsec_fired):
                    b_flags.append(
                        f"HasSec:badge={badge_hasSec}(replay sig_sec "
                        f"{'fired' if sigsec_fired else 'clean'})")
            # (hasSec=False + clean replay = sweetFail: consistent, no
            #  sweet inputs to replay -> not auditable)
        else:  # Tier 1 / Tier 2: tokens are the record
            for name, (fam, exp) in fams.items():
                if exp is None:
                    continue
                if fam_present(fam) != bool(exp):
                    b_flags.append(
                        f"{name}:{'present' if fam_present(fam) else 'absent'}"
                        f"(replay={'yes' if exp else 'no'})")
            for tok in oe_flag_fired:
                if tier == "Tier 1" and tok not in toks:
                    b_flags.append(f"{tok}:absent(replay=yes OE>4)")
        if oe_ambig:
            # SNR could go either way; note the tokens for the record
            b_flags.append(
                "OE-tokens:" + ",".join(
                    f"{t}={'present' if t in toks else 'absent'}"
                    for t in oe_ambig))
        row["B_fired"] = ";".join(f"{k}={'yes' if v else 'no'}"
                                  for k, v in fired.items())
        row["B_mismatches"] = "|".join(x for x in b_flags if not x.startswith("OE-tokens:"))
        row["B_notes"] = ";".join(x for x in b_flags if x.startswith("OE-tokens:"))
        row["B_match"] = not row["B_mismatches"]
        # --- class D: silent rows with recorded flags or in-house claims ---
        if row["prod_page"] == "SILENT" and (toks or row.get("known_flag") in ("1.0", "1")):
            row["D_note"] = "SILENT-but-flagged/known in production table"
        rows.append(row)

    # --- write master CSV ---
    fields: list[str] = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    with open(OUT_MASTER, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # --- summary ---
    n = len(rows)
    silent = [r for r in rows if r["prod_page"] == "SILENT"]
    paged = [r for r in rows if r["prod_page"] == "paged"]
    a_fail = [r for r in rows if r["A_match"] is False]
    b_fail = [r for r in rows if not r["B_match"]]
    d_note = [r for r in rows if r.get("D_note")]
    lines = [
        "# 1k adjudication against TEV/MIT production modshift pages (2026-11-09)",
        "",
        f"rows: {n}   paged: {len(paged)}   silent (no modshift page): {len(silent)}",
        f"class A (badge vs CSV tier) mismatches: {len(a_fail)}",
        f"class B (replayed gates on production stats vs flags) mismatches: {len(b_fail)}",
        f"class D notes (silent but flagged/known): {len(d_note)}",
        "",
        "## silent 1k rows",
    ]
    for r in silent:
        lines.append(f"- {r['tic']} p{r['planet']}  tier={r['prod_tier']} "
                     f"flags={r['prod_flags'] or '-'} known={r['known_flag']}")
    lines.append("")
    lines.append("## class-A mismatches (page badge != 1k-CSV tier)")
    for r in a_fail:
        lines.append(f"- {r['tic']} p{r['planet']}  badge='{r.get('badge')}' "
                     f"csv={r['prod_tier']} flags={r['prod_flags']}")
    lines.append("")
    lines.append("## class-B mismatches (production stats vs production flags)")
    for r in b_fail:
        lines.append(f"- {r['tic']} p{r['planet']}  {r['B_mismatches']}  "
                     f"oe alt/med = {r.get('prod_alt_oe')} / {r.get('prod_med_oe')}")
    open(OUT_MD, "w").write("\n".join(lines) + "\n")

    print(f"rows={n} paged={len(paged)} silent={len(silent)}")
    print(f"A(mismatches)={len(a_fail)} B(mismatches)={len(b_fail)} "
          f"D(notes)={len(d_note)}")
    print(f"out: {OUT_MASTER}\n    {OUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
