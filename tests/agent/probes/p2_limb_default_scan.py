"""P2 probe: F18 closure — is the in-house limb-darkening default [0.5, 0.35]
ever reachable in the 1k population?

The in-house driver reads limb coefficients from the DV XML
``limbDarkeningModel`` element; if absent it falls back to
``limb_u_default = [0.5, 0.35]`` (``inhouse/config.py`` L120).  This probe,
over every dvr.xml still on disk for the 1k population, checks that the
element is present and carries finite, non-zero coefficients (i.e. the
fallback is never exercised for this population).
"""
from __future__ import annotations

import csv
import io
import math
import os
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
STATS_CSV = os.path.join(
    REPO, "runs", "relerror_1k_tevmit_20261109", "inhouse_1k_stats.csv")


def _have_xmls(needles: set):
    have: dict = {}
    for root in ("_mastrace_cache", "runs"):
        for dp, dn, fn in os.walk(os.path.join(REPO, root)):
            if "__pycache__" in dp:
                continue
            for f in fn:
                if f in needles and len(have.get(f, [])) < 1:
                    have.setdefault(f, []).append(os.path.join(dp, f))
    return have


def main() -> int:
    lines = [l for l in open(STATS_CSV) if not l.startswith("#")]
    rows = list(csv.DictReader(io.StringIO("".join(lines))))
    needles = {(r.get("dv_xml") or "").strip() for r in rows if r.get("dv_xml")}
    have = _have_xmls(needles)

    n_ok = n_bad = 0
    bad = []
    for name, paths in sorted(have.items()):
        root = ET.parse(paths[0]).getroot()
        ld = None
        for el in root.iter():
            if el.tag.endswith("limbDarkeningModel"):
                ld = el
                break
        if ld is None:
            n_bad += 1
            bad.append(name + ": MISSING limbDarkeningModel")
            continue
        try:
            coefs = []
            for i in (1, 2, 3, 4):
                v = ld.get("coefficient%d" % i)
                coefs.append(float(v) if v is not None else float("nan"))
            law = ld.get("name") or ""
            if any(math.isnan(x) for x in coefs) or all(x == 0.0 for x in coefs):
                n_bad += 1
                bad.append("%s: coefs=%r law=%r" % (name, coefs, law))
            else:
                n_ok += 1
        except Exception as e:  # noqa: BLE001 - report, don't crash the scan
            n_bad += 1
            bad.append("%s: parse %s" % (name, e))

    print("limb parameters present + finite: %d / %d (on-disk sample)"
          % (n_ok, n_ok + n_bad))
    for b in bad[:12]:
        print("  BAD:", b)
    print("VERDICT: %s" % (
        "F18 CLOSURE evidence — the [0.5, 0.35] default is never active on "
        "the sampled population" if n_bad == 0
        else "F18 OPEN — the default limb fallback IS reachable; re-triage"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
