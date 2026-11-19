"""P2 probe: cross-check the in-house sector-list decode against the TEC ground
truth (F13 closure scan).

The in-house wrapper derives a TCE's data-sector set from the DV XML root
``sectorsObserved`` as a position-lookup-table (character ``i`` = sector ``i``)
-- ``inhouse_page_wrapper.xml_observed_sectors`` -- with a per-planet
``differenceImageResults`` fallback (``xml_planet_sectors``).  The TEC chain
reads the per-planet sector rows directly from
``planetResults[@planetNumber=1]/differenceImageResults/sector``
(``code/gather_tce_fromdvxml.py`` L270-273) and uses ``sectorsObserved`` only
as a COUNT cross-check (L274-279).

This probe, over every S14-86 dvr.xml still on disk (the 1k population's XMLs
were rotated out; 60 remain), verifies for each file:

* A  = LUT decode of ``sectorsObserved`` (the port's PRIMARY source)
* B1 = ``differenceImageResults/sector`` of planet 1 (the TEC chain's source)
* Bn = ``differenceImageResults/sector`` of every planet present

and reports A == B1, A == Bn (per planet), plus the root-level
``cadence``/``startCadence``/``endCadence`` attributes to confirm the LUT
positioning against the run's sector range.  A==B1 for all files means the
port's primary sector set is TEC-faithful for the sampled population.
"""
from __future__ import annotations

import csv
import io
import os
import re
import xml.etree.ElementTree as ET
from typing import Dict, List, Set, Tuple

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
STATS_CSV = os.path.join(
    REPO, "runs", "relerror_1k_tevmit_20261109", "inhouse_1k_stats.csv")


def _parse(path: str) -> ET.Element:
    return ET.parse(path).getroot()


def lut_decode(root: ET.Element) -> List[int]:
    """The in-house PRIMARY decode (xml_observed_sectors, verbatim rule)."""
    sb = root.get("sectorsObserved") or ""
    if not re.fullmatch(r"[01]+", sb):
        return []
    return [i for i, ch in enumerate(sb) if ch == "1"]


def planet_di_sectors(root: ET.Element, planet: str) -> List[int]:
    """The TEC chain decode: planetResults[@planetNumber=p] -> each
    differenceImageResults element's ``sector`` attribute (L270-273)."""
    ns = None
    for el in root.iter():
        tag = el.tag
        if "}" in tag:
            ns = tag[:tag.index("}") + 1]
            break
    prefix = "{%s}" % ns[1:-1] if ns else ""
    out: List[int] = []
    for pr in root.iter(prefix + "planetResults"):
        if pr.get("planetNumber") == planet and pr.get("planetNumber") != "":
            for di in pr.iter(prefix + "differenceImageResults"):
                s = di.get("sector")
                if s not in (None, ""):
                    out.append(int(s))
    return sorted(set(out))


def planets_present(root: ET.Element) -> List[str]:
    out: Set[str] = set()
    for el in root.iter():
        if el.tag.endswith("planetResults"):
            pn = el.get("planetNumber")
            if pn not in (None, ""):
                out.add(pn)
    return sorted(out, key=int)


def _find_xmls(needles: Set[str], roots: Tuple[str, ...]) -> Dict[str, List[str]]:
    found: Dict[str, List[str]] = {n: [] for n in needles}
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            if "__pycache__" in dirpath:
                continue
            for fn in filenames:
                if fn in found and len(found[fn]) < 2:
                    found[fn].append(os.path.join(dirpath, fn))
    return found


def main() -> int:
    lines = [l for l in open(STATS_CSV) if not l.startswith("#")]
    rows = list(csv.DictReader(io.StringIO("".join(lines))))
    needles: Set[str] = set()
    for r in rows:
        x = (r.get("dv_xml") or "").strip()
        if x:
            needles.add(x)

    found = _find_xmls(needles, ("_mastrace_cache", "runs"))
    have = {n: ps for n, ps in found.items() if ps}
    print("population XMLs: %d   on-disk (sampled): %d"
          % (len(needles), len(have)))

    n_a_eq_b1 = 0
    n_a_ne_b1 = 0
    n_plant_mismatch: Dict[str, int] = {}
    bad_examples: List[str] = []
    for name, ps in sorted(have.items()):
        path = ps[0]
        try:
            root = _parse(path)
        except ET.ParseError as e:
            print("PARSE FAIL %s: %s" % (path, e))
            continue
        a = lut_decode(root)
        b1 = planet_di_sectors(root, "1")
        if a == b1:
            n_a_eq_b1 += 1
        else:
            n_a_ne_b1 += 1
            bad_examples.append("%-80s  A=%s  B1=%s" % (name, a, b1))
        for p in planets_present(root):
            bn = planet_di_sectors(root, p)
            if bn != a:
                key = "planet %s: A!=Bn" % p
                n_plant_mismatch[key] = n_plant_mismatch.get(key, 0) + 1
                if len(bad_examples) < 40:
                    bad_examples.append("%-80s  p%s A=%s  Bn=%s"
                                       % (name, p, a, bn))

    print("A (port LUT)  ==  B1 (TEC planet-1 DI): %d / %d"
          % (n_a_eq_b1, n_a_eq_b1 + n_a_ne_b1))
    print("per-planet A != Bn (port-LUT vs that planet's own DI rows):")
    for k in sorted(n_plant_mismatch):
        print("    %-24s %d file(s)" % (k, n_plant_mismatch[k]))
    if bad_examples:
        print("--- divergent files (first 40):")
        for line in bad_examples:
            print("   " + line)
    print("VERDICT: %s"
          % ("A==B1 on 100% of sampled files, per-planet Bn==A on all present"
             " planets -> F13 CLOSURE evidence (sample of 60/968 on-disk)"
             if n_a_ne_b1 == 0 and not n_plant_mismatch
             else "DIVERGENCE FOUND -- needs triage before F13 can close"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
