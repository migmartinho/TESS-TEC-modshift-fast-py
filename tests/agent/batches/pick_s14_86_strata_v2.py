#!/usr/bin/env python
"""Pick a class-diverse S14-86 TCE sample (pre-share hardening #1, v2).

v1 (``pick_s14_86_candidates.py``) selected only *plausible-planet* TCEs.
v2 widens the sample to exercise the engine on the full phenomenology of
the SPOC TCC list:

  * eclipse-binary-like TCEs  (deep, >= ~1 % depth)
  * shallow / variability-like TCEs (<= 30 ppm, often long "transit")
  * blend / artifact-like fits (Rp > 40 R_earth or R* > 4 R_sun)
  * faint targets (TESSMAG > 13.5; the instrumental-noise regime)
  * bright targets (TESSMAG < 11; saturation-adjacent regime)
  * planet number >= 2 (second/third candidate rows, same target)
  * planet-like "normal" TCEs, spread over period/depth/radius

plus explicit coverage in **period**, **planet radius**, and **target
TESS magnitude** (the magnitude is NOT in the DV XML; it is read from
the ``TESSMAG`` keyword in the DVT FITS primary header via a ~256 KB
HTTP range read, so no full DVT download is needed for screening).

The pipeline

  1. MAST portal wildcard query for the run's observations
     (``tess2019199201929-s0014-s0086-<TIC>``);
  2. deterministic stratified sample (stride through the sorted TIC list,
     default ~1 300 targets) ;
  3. per target: product list -- keep only true TCEs (a ``*_dvt.fits``
     is present; TOI/known-planet rows carry no DVT);
  4. download the run's DV XML (threaded) and parse seeds for EVERY
     planetResults block (the FIRST ``allTransitsFit`` inside each
     block is that planet's primary fit; later sub-blocks are
     alternative re-fits whose parameters clobber the primary's);
  5. range-read the DVT header for ``TESSMAG``;
  6. bucket the rows by phenomenology class + TCE planet number, then
     select per bucket by deterministic farthest-point sampling, with a
     two-phase guard that guarantees >= 2 picks per TESSMAG bucket
     (<11 / 11-12 / 12-13.5 / >13.5) whenever candidates exist.

Exclusions (as p1): the 8 anchored-batch S14-86 TCEs and the 12
already-running wave-1 TCEs.  Batch targets ARE allowed as planet-2+
rows (a distinct TCE record).

Outputs (printed table + files):
  ``data/tec_run_inputs_s14_86_strata_20261027.csv``
      uid,target_id,sector_run,mode,planet  (the wrapper CSV contract)
  ``/tmp/opencode/s14_86_strata_v2_screen.json``
      the full screened table + picks + strata (for the report).

Read-only on the repo apart from the two output files above.
"""

import concurrent.futures
import json
import math
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import tec_products  # noqa: E402

RUN_PREFIX = "tess2019199201929-s0014-s0086-"
BATCH_S14_86 = {"277507814", "347538174", "64214215", "311703724",
                "207425203", "416368336", "12938488", "219854519"}
WAVE1 = {"24426191", "121016739", "198182825", "219788862", "233060572",
         "233728101", "259002982", "272782321", "368886679", "436873727",
         "441809255", "461498857"}
CAD_PER_DAY = 720.0        # 2-min cadence
MAST_DLT = ("https://mast.stsci.edu/api/v0.1/Download/file/"
            "?uri=mast:TESS/product/{name}")
CACHE = os.path.join(agent_env.scratch(), "s14_86_strata_v2_screen")

# (stratum id, how many picks) -- the sample design
BUCKETS = [("p2plus", 4), ("eb_deep", 3), ("blend_artifact", 3),
           ("shallow_var", 4), ("faint", 3), ("bright", 2),
           ("planet_normal", 6)]
# TESSMAG coverage buckets; phase-1 of selection takes >= 2 per bucket
MAG_BUCKETS = [(None, 11.0), (11.0, 12.0), (12.0, 13.5), (13.5, None)]
MIN_TRANSITS = 2


def _num(el: str) -> dict:
    """Attribute dict of one ``<dv:modelParameter ... />`` element."""
    return dict(re.findall(r'(\w+)="([^"]*)"', el))


def _seeds_of_block(block: str) -> dict | None:
    """The FIRST allTransitsFit's model parameters of one planet block."""
    i = block.find("<dv:allTransitsFit")
    if i == -1:
        return None
    j = block.find("</dv:allTransitsFit>", i)
    if j == -1:
        return None
    params: dict[str, str] = {}
    for el in re.findall(r"<dv:modelParameter[^>]*/>", block[i:j]):
        a = _num(el)
        if a.get("name"):
            params[a["name"]] = a.get("value")
    try:
        P = float(params["orbitalPeriodDays"])
        dur_h = float(params["transitDurationHours"])
        depth = float(params["transitDepthPpm"])
        b = float(params["minImpactParameter"])
    except (KeyError, ValueError):
        return None
    rp = float(params.get("planetRadiusEarthRadii", 0.0) or 0.0)
    ratio = float(params.get("ratioPlanetRadiusToStarRadius", 0.0) or 0.0)
    rstar = float(params.get("starRadiusSolarRadii", 0.0) or 0.0)
    if rp <= 0.0 and ratio > 0.0 and rstar > 0.0:
        rp = ratio * rstar / (6.371e6 / 6.957e8)
    return {"P": P, "dur_h": dur_h, "depth_ppm": depth, "b": b,
            "rp_earth": rp, "rstar_sun": rstar}


def parse_xml_seeds(text: str, span_days: float) -> list[dict]:
    """Seeds for every planetResults block (planet 1..N), in order."""
    starts = [m.start() for m in re.finditer(r"<dv:planetResults\b", text)]
    ends = [m.start() for m in re.finditer(r"</dv:planetResults>", text)]
    seeds: list[dict] = []
    for s, e in zip(starts, ends):
        se = _seeds_of_block(text[s:e if e > s else None])
        if se is not None and se["P"] > 0.0:
            se["ntrans_est"] = int(round(span_days / se["P"]))
            seeds.append(se)
    return seeds


def fetch_tessmag(dvt_name: str, timeout: float = 60.0) -> float | None:
    """``TESSMAG`` from the DVT FITS primary header, first 256 KB.

    A FITS primary header is a few 2880-byte blocks at the start of the
    file; a 256 KB HTTP range read captures it without downloading a
    multi-hundred-MB product.
    """
    req = urllib.request.Request(
        MAST_DLT.format(name=dvt_name), headers={"Range": "bytes=0-262143"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            head = r.read()
    except Exception:                       # noqa: BLE001
        return None
    m = re.search(rb"TESSMAG\s*=\s*(-?[0-9]+\.?[0-9]*)", head)
    try:
        return float(m.group(1)) if m else None
    except (ValueError, AttributeError):
        return None


def screen_one(oid: dict) -> dict:
    """Product list + XML download + seeds + TESSMAG for one obs."""
    import warnings
    warnings.filterwarnings("ignore")
    from astroquery.mast import Observations
    tic16 = re.search(r"(\d{16})$", str(oid["obs_id"])).group(1)
    row: dict = {"tic": tic16}
    try:
        pl = Observations.get_product_list(oid)
    except Exception as e:                  # noqa: BLE001
        row["skip"] = "products:%s" % type(e).__name__
        return row
    xml = dvt = None
    for p in pl:
        fn = str(p.get("productFilename", ""))
        if fn.endswith("_dvr.xml"):
            xml = fn
        elif fn.endswith("_dvt.fits"):
            dvt = fn
    if xml is None or dvt is None:
        row["skip"] = "not-a-TCE (dvt=%s)" % bool(dvt)
        return row
    path = tec_products.download_mast(xml, CACHE, retries=2, timeout=120.0)
    if path is None:
        row["skip"] = "xml-download-failed"
        return row
    x = open(path, "r", errors="replace").read()
    hdr = dict(re.findall(r'(\w+)="([^"]*)"', x[:400]))
    cad0 = int(hdr.get("startCadence", 0) or 0)
    cad1 = int(hdr.get("endCadence", 0) or 0)
    span_d = max((cad1 - cad0 + 1) / CAD_PER_DAY, 0.0)
    seeds = parse_xml_seeds(x, span_d)
    if not seeds:
        row["skip"] = "no parseable planet seeds"
        return row
    row["span_days"] = span_d
    row["n_planets"] = len(seeds)
    row["seeds"] = seeds
    row["tessmag"] = fetch_tessmag(dvt)
    row["ok"] = True
    return row


def classify(pnum: int, f: dict, mag: float | None) -> str:
    """Phenomenology class of a (planet-row, seed-feature) pair."""
    if pnum >= 2:
        return "p2plus"
    d = f["depth_ppm"]
    if d >= 8000.0:
        return "eb_deep"
    if f.get("rp_earth", 0.0) > 40.0 or f.get("rstar_sun", 0.0) > 4.0:
        return "blend_artifact"
    if d <= 30.0:
        return "shallow_var"
    if mag is not None and mag > 13.5:
        return "faint"
    if mag is not None and mag < 11.0:
        return "bright"
    return "planet_normal"


def _mag_bucket(mag: float | None) -> int | None:
    for i, (lo, hi) in enumerate(MAG_BUCKETS):
        if mag is None:
            continue
        if (lo is None or mag >= lo) and (hi is None or mag < hi):
            return i
    return None


def feats_v(f: dict, mag: float | None) -> list[float]:
    """The 6-D (log P, log depth, log Rp, TESSMAG, b, log ntrans) vector."""
    return [math.log10(max(f["P"], 1e-4)),
            math.log10(max(f["depth_ppm"], 1.0)),
            math.log10(max(f.get("rp_earth", 0.0), 0.2) + 0.3),
            mag if mag is not None else 12.5,
            min(f["b"], 1.2),
            math.log10(max(f["ntrans_est"], 1))]


def pick_bucket(rows: list[dict], n: int) -> list[dict]:
    """Deterministic farthest-point selection within one stratum.

    Phase 1 guarantees TESSMAG-bucket coverage (>= 2 picks per bucket
    when candidates exist); phase 2 fills the rest by farthest-point in
    normalized 6-D (logP, logdepth, logRp, TESSMAG, b, logntrans) space.
    """
    import numpy as np
    if not rows:
        return []
    n = min(n, len(rows))
    F = np.array([feats_v(rows[i]["f"], rows[i]["mag"])
                  for i in range(len(rows))], dtype=float)
    F = (F - F.min(axis=0)) / np.maximum(F.max(axis=0) - F.min(axis=0), 1e-12)
    c0 = F.mean(axis=0)
    picked: list[int] = []
    # phase 1: TESSMAG coverage -- up to 2 per mag bucket, in bucket
    # order; ties broken by distance to the stratum centroid (stable
    # argsort => deterministic).
    for bi in range(len(MAG_BUCKETS)):
        if len(picked) >= n:
            break
        cands = [i for i in range(len(rows)) if
                 _mag_bucket(rows[i]["mag"]) == bi and i not in picked]
        if not cands:
            continue
        d = np.sqrt(((F[cands] - c0) ** 2).sum(axis=1))
        idx = np.argsort(d, kind="stable")
        for k in range(min(2, len(cands), n - len(picked))):
            if len(picked) < n:
                picked.append(cands[idx[k]])
    # phase 2: deterministic farthest-point fill
    while len(picked) < n:
        if not picked:
            i = int(np.argsort(-(((F - c0) ** 2).sum(axis=1)),
                               kind="stable")[0])
        else:
            dmin = [min(float(((F[i] - F[c]) ** 2).sum()) for c in picked)
                    for i in range(len(rows))]
            dmin = np.array(dmin, dtype=float)
            dmin[picked] = -1.0
            i = int(np.argmax(dmin))
        picked.append(i)
    return [rows[i] for i in picked]


def main() -> int:
    import argparse
    import warnings
    warnings.filterwarnings("ignore")
    from astroquery.mast import Observations
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", type=int, default=1300,
                    help="how many run targets to screen (default 1300)")
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()

    full = Observations.query_criteria(
        obs_id=RUN_PREFIX + "*", obs_collection="TESS")
    by_tic: dict[str, dict] = {}
    for r in full:
        m = re.search(r"(\d{16})$", str(r["obs_id"]))
        if m:
            by_tic[m.group(1)] = r
    tics = sorted(by_tic)
    print("run catalog: %d targets" % len(tics))
    stride = max(len(tics) // a.pool, 1)
    sample = tics[::stride]
    print("screening %d targets (stride %d) ..." % (len(sample), stride))
    rows: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(screen_one, by_tic[t]) for t in sample]
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            r = fut.result()
            done += 1
            if done % 100 == 0:
                print("  %d/%d screened (%d usable)" % (done, len(futs),
                                                        len(rows)))
            if r.get("ok"):
                rows.append(r)
    # flatten into class-bucketed (tic, planet, features) rows
    flat: list[dict] = []
    for r in rows:
        if r["tic"] in WAVE1:
            continue
        for pnum, se in enumerate(r["seeds"], start=1):
            # batch p1 rows are the anchored parity points -- keep them
            # out of the sample; batch targets ARE allowed as p2+ rows
            if r["tic"] in BATCH_S14_86 and pnum < 2:
                continue
            if se["ntrans_est"] < MIN_TRANSITS:
                continue
            cls = classify(pnum, se, r["tessmag"])
            flat.append({"tic": r["tic"], "pnum": pnum, "f": se,
                         "mag": r["tessmag"], "cls": cls,
                         "span": r["span_days"]})
    n_tce = len({x["tic"] for x in flat})
    print("TCEs in pool after exclusions: %d ; usable planet-rows: %d"
          % (n_tce, len(flat)))
    picks: list[dict] = []
    seen = set()
    for cls, want in BUCKETS:
        pool = [x for x in flat if x["cls"] == cls
                and (x["tic"], x["pnum"]) not in seen]
        got = pick_bucket(pool, want)
        for g in got:
            seen.add((g["tic"], g["pnum"]))
        print("  %-16s picked %d/%d (pool %d)"
              % (cls, len(got), want, len(pool)))
        picks.extend(got)
    picks.sort(key=lambda x: (x["cls"], x["tic"]))
    for g in picks:
        f = g["f"]
        print("  %-16s TIC%s p%d  P=%9.4f d  depth=%9.1f ppm  "
              "dur=%6.3f h  b=%5.3f  n~%5d  rp=%6.2f Er  R*=%5.3f Sr  "
              "TESS=%s" % (g["cls"], g["tic"], g["pnum"], f["P"],
                           f["depth_ppm"], f["dur_h"], f["b"],
                           f["ntrans_est"], f["rp_earth"], f["rstar_sun"],
                           ("%.2f" % g["mag"]) if g["mag"] is not None
                           else "??"))
    cpath = os.path.join(REPO, "data",
                         "tec_run_inputs_s14_86_strata_20261027.csv")
    with open(cpath, "w") as f:
        f.write("uid,target_id,sector_run,mode,planet\n")
        for g in picks:
            f.write("%s-%d-S14-86,%s,14-86,2min,%d\n"
                    % (g["tic"], g["pnum"], g["tic"], g["pnum"]))
    with open(os.path.join(agent_env.scratch(),
                           "s14_86_strata_v2_screen.json"), "w") as f:
        json.dump({"screened": rows, "picks": picks,
                   "n_picks": len(picks)}, f, indent=1)
    print("CSV: %s (%d rows)" % (cpath, len(picks)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
