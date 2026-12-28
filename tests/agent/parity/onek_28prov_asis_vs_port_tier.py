#!/usr/bin/env python3
"""Local-TEC (as-is) vs port tier comparison on the 28 provenance TCEs of the
39-difference family (2026-11-17).

Question answered: "if we go with the local TEC modshift results and compare
them to the port modshift results, would there be any tier assignment
differences?"

Method — tier is a deterministic function of the fired token set
(`code/rank_tces.py` L436-554 waterfall; see `inhouse/docs/tec_tier_pipeline.md`
§4): nothing fires → Tier 1; only T2-level failures (UniqAlt / UniqDV /
OE-alt / OE-med / centroids / radius / PDC / ...) → Tier 2; hasSec (or
sweetFail, with the documented sweet-bypass) → Tier 3.  The modshift-derived
tokens are:

* UniqAlt / UniqDV    -- primaryGd == 0 (alt / med);
* hasSec-alt / -med   -- secondaryGd == 1 and override == 0 (alt / med);
* OE-alt / OE-med     -- sigoe > 2.8 (4.0 when the badge fired OE with
                         SPOC SNR > 30; per-row `oe_thr` of tier_change_39.csv).

The as-is jobs (unmodified TEC chain, same DVT/DV-XML inputs) wrote exactly
these pass-test flags onto the `spoc_modshift_*.txt` rows (`code/modshift.cpp`
`main()` terminal output + `code/modshift_test.py` L576-626 flags: trailing
6 flag columns + 2 albedo columns; 27 whitespace tokens per row).
Port-side flags are read off the `port_tokens` column of
`runs/analysis/sme_family39_20261114/tier_change_39.csv` (the port's own modshift
verdicts).  Context (non-modshift) tokens come from the same SPOC TCE
products on every side; where present they are identical on both sides of a
row (the `context` column) and are held constant in both waterfalls — the
same convention the tier_change table itself uses.

Set under test (28): buckets PROVENANCE (21, incl. the 288347732 anchor),
PROVENANCE (OE) (6), NO-ASIS (1: 219886144 -- local TEC declined at
flux-triage, so the comparison there is gate-level by definition).
"""
from __future__ import annotations

import csv
import os

_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "..", "..", ".."))

TIER39 = os.path.join(_REPO, "runs", "sme_family39_20261114",
                      "tier_change_39.csv")
ASIS_RUNS = (
    os.path.join(_REPO, "runs", "tec_asis_flips_20261112"),
    os.path.join(_REPO, "runs", "tec_asis_fam12_20261114"),
    os.path.join(_REPO, "runs", "tec_asis_2tce_20261113"),
)

PROV_BUCKETS = ("PROVENANCE", "PROVENANCE (OE)", "PROVENANCE (anchor)",
                "NO-ASIS (vetted out)")

# tokens that are modshift-derived (everything else in a token string is a
# context token and is carried in the `context` column instead)
MS_TOKENS = ("UniqAlt", "UniqDV", "hasSec", "hasSec-alt", "hasSec-med",
             "OE-alt", "OE-med", "OEAlt", "OEDV")


def _load_rows() -> list[dict]:
    with open(TIER39) as f:
        lines = [l for l in f if not l.startswith("#") and l.strip()]
    out = []
    for r in csv.DictReader(lines):
        if (r.get("bucket") or "").strip() in PROV_BUCKETS:
            out.append(r)
    return out


def _asis_dir(tic16: str, pn: str) -> str | None:
    """First as-is job dir that actually produced modshift rows.

    Four of the 27 (229640059 p2, 229978252 p2, 367520169 p3, 373202340 p6)
    timed out in `jobs/` under SES contention and were re-run to
    `jobs_retry4/` (2026-11-12); prefer the dir that has the outputs.
    """
    import glob as _g
    cands: list[str] = []
    for run in ASIS_RUNS:
        for jobs in (os.path.join(run, "jobs"),
                     os.path.join(run, "jobs_retry4")):
            d = os.path.join(jobs, f"{tic16}_p{pn}_S14-86_2min")
            if os.path.isdir(d):
                cands.append(d)
    for d in cands:
        if _g.glob(os.path.join(d, "spoc_modshift_sector-14-86_*.txt")):
            return d
    return cands[0] if cands else None


def _parse_row(path: str, tic16: str, pn_s: str) -> dict | None:
    """One modshift row -> key stats + pass-test flags (27-token layout)."""
    try:
        for line in open(path):
            t = line.split()
            if len(t) >= 27 and t[0] == tic16 and \
                    t[1].zfill(2) == pn_s.zfill(2):
                f = lambda i: float(t[i])
                return {
                    "oe": f(6), "pri": f(2), "sec": f(3), "ter": f(4),
                    "pos": f(5), "fred": f(12),
                    "primGd": int(f(19)), "secGd": int(f(21)),
                    "ovr": int(f(23)),
                }
    except (OSError, ValueError, IndexError):
        return None
    return None


def port_ms_tokens(tokens: str) -> list[str]:
    """Modshift-derived fired tokens from a tier_change_39.csv token string."""
    toks = [x.strip() for x in
            tokens.replace(",", " ").replace("(", " ").split()
            if x.strip() and x.strip() != "–" and x.strip() != "none"]
    return [t for t in toks if t.split(" ")[0] in MS_TOKENS]


def context_tokens(r: dict, tokens: str) -> list[str]:
    ctx = [x.strip() for x in (r.get("context") or "").replace(",", " ")
           .split() if x.strip() and x.strip() != "–"]
    toks = [x.strip() for x in tokens.replace(",", " ").split()
            if x.strip() and x.strip() != "–"]
    return ctx + [t for t in toks if t not in MS_TOKENS and t != "none"]


def waterfall(fired: list[str]) -> str:
    """rank_tces.py L539-554 (sweet-bypass; no sweetFail in this set)."""
    if not fired:
        return "T1"
    if any(t.lower().startswith(("hassec", "sweet")) for t in fired):
        return "T3"
    return "T2"


def main() -> int:
    rows = _load_rows()
    print(f"{len(rows)} provenance rows (27-decisive PROVENANCE incl. anchor "
          f"+ PROVENANCE (OE) + NO-ASIS)")
    print(f"{'TCE':24s} {'localTEC ms-tokens':22s} {'port ms-tokens':22s} "
          f"{'tiers':11s} verdict")
    mism = 0
    for r in rows:
        tic16 = r["tic"].rjust(16, "0")
        pn = int(r["planet"])
        pn_s = r["planet"]
        lab = f"p{pn}"
        thr = float(r.get("oe_thr") or 2.8)
        p_ms = port_ms_tokens(r.get("port_tokens", ""))
        ctx = context_tokens(r, r.get("port_tokens", ""))

        d = _asis_dir(tic16, f"{pn}")
        if d is None:
            print(f"{tic16} {lab:<21s} {'-':22s} {','.join(p_ms):22s} "
                  f"{'?':11s} NO AS-IS JOB FOUND")
            continue
        import glob

        def _one(pat: str):
            hits = glob.glob(os.path.join(d, pat))
            return _parse_row(hits[0], tic16, pn_s) if hits else None

        alt = _one("spoc_modshift_sector-14-86_*.txt")
        med = _one("spoc_modshift_med_sector-14-86_*.txt")
        if alt is None or med is None:
            if "NO-ASIS" in r["bucket"]:
                print(f"{tic16} {lab:<21s} {'(no page - triage)':22s} "
                      f"{','.join(p_ms):22s} {'?':11s} GATE-LEVEL: local TEC "
                      f"declined at flux-triage; no local tier vs port "
                      f"{r['port_tier']}")
                continue
            print(f"{tic16} {lab:<21s} {'-':22s} {','.join(p_ms):22s} "
                  f"{'?':11s} NO AS-IS ROW -- CHECK")
            mism += 1
            continue

        local = []
        if alt["primGd"] == 0:
            local.append("UniqAlt")
        if med["primGd"] == 0:
            local.append("UniqDV")
        if alt["secGd"] == 1 and alt["ovr"] == 0:
            local.append("hasSec-alt")
        if med["secGd"] == 1 and med["ovr"] == 0:
            local.append("hasSec-med")
        if alt["oe"] > thr:
            local.append("OE-alt")
        if med["oe"] > thr:
            local.append("OE-med")
        same = set(local) == set(p_ms)
        lt = waterfall(local + ctx)
        pt = waterfall(p_ms + ctx)
        verdict = "SAME" if same else "MISMATCH -- CHECK"
        if not same:
            mism += 1
        print(f"{tic16} {lab:<21s} {','.join(local) or '(none)':22s} "
              f"{','.join(p_ms) or '(none)':22s} {lt}/{pt:9s} {verdict}  "
              f"[asis OE alt/med = {alt['oe']:.3g}/{med['oe']:.3g}, "
              f"thr {thr:g}; ctx = {','.join(ctx) or 'none'}]")
    print()
    print(f"summary: {len(rows)} rows, {mism} token mismatches")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
