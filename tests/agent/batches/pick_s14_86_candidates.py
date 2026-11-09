#!/usr/bin/env python
"""Pick a diverse out-of-batch S14-86 TCE sample (pre-share hardening #1).

The anchored parity batch's 8 S14-86 TCEs are known; this selects
~12 MORE S14-86 TCEs from the run's full MAST catalog (10 402 targets),
screened for diversity in (period, duration, depth, impact parameter,
expected transit count) via farthest-point sampling.

Steps:
  1. MAST portal wildcard query for the run's observations
     (``tess2019199201929-s0014-s0086-<TIC>``);
  2. deterministic stratified sample (stride through the sorted list);
  3. per sample: product list -- keep only true TCEs (a ``*_dvt.fits``
     is present; TOI/known-planet rows carry no DVT);
  4. download the run's DV XML (threaded) and parse the planet-1 seeds
     (P, duration, depth, b, sizes) + observed cadence span ->
     expected transit count;
  5. exclude the 8 anchored-batch S14-86 TCEs, require >= 3 expected
     transits, and pick N by maximin farthest-point in the 5-D
     (log P, log depth, log dur, b, log ntrans) space.

Outputs (printed table + files):
  ``data/tec_run_inputs_s14_86_ext_20261027.csv``
      uid,target_id,sector_run,mode   (the wrapper CSV contract)
  ``/tmp/opencode/s14_86_ext_screen.json``
      the full screened candidate table (for the report).

Read-only on the repo apart from the two output files above.
"""

import concurrent.futures
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import tec_products  # noqa: E402

RUN_PREFIX = "tess2019199201929-s0014-s0086-"
BATCH_S14_86 = {"277507814", "347538174", "64214215", "311703724",
                "207425203", "416368336", "12938488", "219854519"}
N_SAMPLE = 66          # screen this many (roughly 1/158 of the catalog)
N_PICK = 12            # how many to run
CACHE = os.path.join(agent_env.scratch(), "s14_86_screen")
CAD_PER_DAY = 720.0    # 2-min cadence


def parse_tic(obs_row: dict) -> str | None:
    """The 16-digit TIC embedded in a run observation id, or None."""
    m = re.search(r"(\d{16})$", str(obs_row["obs_id"]))
    return m.group(1) if m else None


def screen_one(oid: dict, idx: int) -> dict | None:
    """Product list + XML download + seed parse for one sampled obs."""
    import warnings
    warnings.filterwarnings("ignore")
    from astroquery.mast import Observations
    tic16 = re.search(r"(\d{16})$", str(oid["obs_id"])).group(1)
    try:
        pl = Observations.get_product_list(oid)
    except Exception as e:      # noqa: BLE001
        return {"tic": tic16, "skip": "products:%s" % type(e).__name__}
    xml = dvt = None
    for p in pl:
        fn = str(p.get("productFilename", ""))
        if fn.endswith("_dvr.xml"):
            xml = fn
        if fn.endswith("_dvt.fits"):
            dvt = fn
    if xml is None or dvt is None:
        return {"tic": tic16, "skip": "not-a-TCE (dvt=%s)" % bool(dvt)}
    path = tec_products.download_mast(xml, CACHE, retries=2, timeout=120.0)
    if path is None:
        return {"tic": tic16, "skip": "xml-download-failed"}
    x = open(path, "r", errors="replace").read()
    hdr = dict(re.findall(r'(\w+)="([^"]*)"', x[:400]))
    cad0 = int(hdr.get("startCadence", 0) or 0)
    cad1 = int(hdr.get("endCadence", 0) or 0)
    span_d = max((cad1 - cad0 + 1) / CAD_PER_DAY, 0.0)
    # the FIRST allTransitsFit in the document is the planet-1 primary
    # fit (later ones are alternative-fits re-blocks whose modelParameters
    # would overwrite the primary's -- measured: rp flattened to 0.0,
    # depths off by >10x)
    i = x.find("<dv:allTransitsFit")
    j = x.find("</dv:allTransitsFit>", i)
    if i == -1 or j == -1:
        return {"tic": tic16, "skip": "no allTransitsFit"}
    seg = x[i:j]
    params = {}
    for el in re.findall(r"<dv:modelParameter[^>]*/>", seg):
        a = dict(re.findall(r'(\w+)="([^"]*)"', el))
        if a.get("name"):
            params[a["name"]] = a.get("value")
    try:
        P = float(params["orbitalPeriodDays"])
        dur_h = float(params["transitDurationHours"])
        depth = float(params["transitDepthPpm"])
        b = float(params["minImpactParameter"])
    except (KeyError, ValueError):
        return {"tic": tic16, "skip": "missing-seeds %s"
                % sorted(k for k in ("orbitalPeriodDays",
                                     "transitDurationHours",
                                     "transitDepthPpm",
                                     "minImpactParameter")
                         if k not in params)}
    rp = float(params.get("planetRadiusEarthRadii", 0.0) or 0.0)
    ratio = float(params.get("ratioPlanetRadiusToStarRadius", 0.0) or 0.0)
    rstar = float(params.get("starRadiusSolarRadii", 0.0) or 0.0)
    Rp_earth = 6.371e6 / 6.957e8    # R_earth in solar radii
    if rp <= 0.0 and ratio > 0.0 and rstar > 0.0:
        rp = ratio * rstar / Rp_earth   # derive from the fitted ratio
    ntrans = int(round(span_d / P)) if P > 0 else 0
    return {"tic": tic16, "P": P, "dur_h": dur_h, "depth_ppm": depth,
            "b": b, "rp_earth": rp, "rstar_sun": rstar,
            "span_days": span_d, "ntrans_est": ntrans, "ok": True}


def pick_diverse(rows: list[dict], n_pick: int) -> list[dict]:
    """Maximin farthest-point in normalized 5-D seed space."""
    import numpy as np
    feats = []
    for r in rows:
        feats.append([r["P"], r["depth_ppm"], r["dur_h"],
                      min(r["b"], 1.2), max(r["ntrans_est"], 1)])
    F = np.log10(np.array(feats, dtype=float))
    F = (F - F.min(axis=0)) / np.maximum(F.max(axis=0) - F.min(axis=0), 1e-12)
    chosen = [0]
    # second seed: the point farthest from the first (extreme corner)
    chosen.append(1 + int(((F[1:] - F[1]) ** 2).sum(axis=1).argmax()))
    while len(chosen) < n_pick and len(chosen) < len(rows):
        best_i, best_d = -1, -1.0
        for i in range(len(rows)):
            if i in chosen:
                continue
            d = min(float(((F[i] - F[c]) ** 2).sum() ** 0.5)
                    for c in chosen)
            if d > best_d:
                best_d, best_i = d, i
        chosen.append(best_i)
    return [rows[i] for i in chosen]


def main() -> int:
    import warnings
    warnings.filterwarnings("ignore")
    from astroquery.mast import Observations
    full = Observations.query_criteria(
        obs_id=RUN_PREFIX + "*", obs_collection="TESS")
    tics = sorted({parse_tic(r) for r in full if parse_tic(r)})
    by_tic = {}
    for r in full:
        t = parse_tic(r)
        if t:
            by_tic.setdefault(t, r)
    print("run catalog: %d targets" % len(tics))
    stride = max(len(tics) // N_SAMPLE, 1)
    sample = tics[::stride][:N_SAMPLE]
    print("sampling %d for screening ..." % len(sample))
    rows = []
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        futs = {ex.submit(screen_one, by_tic[t], i): t
                for i, t in enumerate(sample) if t in by_tic}
        for fut in concurrent.futures.as_completed(futs):
            r = fut.result()
            if r:
                rows.append(r)

    def plausible(r: dict) -> bool:
        """A physically plausible TCE (the parity target class): planet
        depth, sane stellar radius, a planet radius.  Excludes the
        eclipse-binary and garbage-fit TCE rows (depths of 18-28 % and
        R* up to 210 R_sun show up in the run's catalog)."""
        return (1.0 <= r["depth_ppm"] <= 5000.0
                and 0.25 <= r["rstar_sun"] <= 3.0
                and 0 < r["rp_earth"] <= 40.0
                and r["b"] < 1.0
                and 0.15 <= r["P"] <= 400.0)

    ok_rows = [r for r in rows
               if r.get("ok") and r["tic"] not in BATCH_S14_86
               and r.get("ntrans_est", 0) >= 3 and plausible(r)]
    print("screened=%d  usable (TCE, not in batch, plausible, ntrans>=3)=%d"
          % (len(rows), len(ok_rows)))
    if len(ok_rows) < N_PICK:
        print("not enough usable candidates; picking all %d" % len(ok_rows))
        picks = ok_rows
        N_PICK_USED = len(ok_rows)
    else:
        picks, N_PICK_USED = pick_diverse(ok_rows, N_PICK), N_PICK
    picks.sort(key=lambda r: r["tic"])
    for r in picks:
        print("  TIC%s  P=%8.4f d  dur=%6.3f h  depth=%8.1f ppm  "
              "b=%5.3f  n~%d  (rp=%4.1f Er, R*=%4.3f Sr)"
              % (r["tic"], r["P"], r["dur_h"], r["depth_ppm"], r["b"],
                 r["ntrans_est"], r["rp_earth"], r["rstar_sun"]))
    cpath = os.path.join(REPO, "data",
                         "tec_run_inputs_s14_86_ext_20261027.csv")
    with open(cpath, "w") as f:
        f.write("uid,target_id,sector_run,mode\n")
        for r in picks:
            f.write("%s-1-S14-86,%s,14-86,2min\n" % (r["tic"], r["tic"]))
    with open(os.path.join(agent_env.scratch(), "s14_86_ext_screen.json"),
              "w") as f:
        json.dump({"screened": rows, "picked": picks,
                   "n_pick": N_PICK_USED}, f, indent=1)
    print("CSV: %s (%d rows)" % (cpath, len(picks)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
