#!/usr/bin/env python
"""Probe TEC-chain product acquisition for a subset of the 1k S14-86 sample.

The one NEW variable vs. the prior S14-86 batches (whose products were
pre-staged from a *different* sample) is: can the chain wrapper's native
MAST path resolve + download the run's seed DV XML + paired federated DVT
for *these* specific TCEs?  This probe exercises that exact resolution path
(``inhouse_page_wrapper.resolve_seed_xml`` + ``tec_products.resolve_run_dvt``)
for a handful of sample rows spanning all four vetting sets, downloads the
products into the shared pinned cache, and reports what resolved.

Because both the full TEC run and the later in-house comparison read from
the same cache dir, a green probe also pre-warms the pinned products.

Usage:
    .venv/bin/python tests/agent/batches/probe_products_sample1k.py \
        --csv data/tec_run_inputs_s14_86_sample1k_20261104.csv \
        --cache-dir /tmp/opencode/tec_s14_86_sample1k_20261104/cache \
        --n 8
"""
import argparse
import csv
import os
import sys
from typing import Dict, List, Tuple

REPO = os.path.abspath(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import inhouse_page_wrapper as ihp  # noqa: E402
import tec_products as tp          # noqa: E402


def pick_rows(rows: List[Dict[str, str]], n: int) -> List[Dict[str, str]]:
    """One representative from each ``sampled_set`` first, then fill to ``n``."""
    seen: set = set()
    picks: List[Dict[str, str]] = []
    for r in rows:
        s = r.get("sampled_set", "")
        if s not in seen:
            seen.add(s)
            picks.append(r)
    for r in rows:
        if len(picks) >= n:
            break
        if r not in picks:
            picks.append(r)
    return picks[:n]


def main() -> int:
    ap = argparse.ArgumentParser(description="Probe product acquisition.")
    ap.add_argument("--csv", required=True, help="clean sample CSV")
    ap.add_argument("--cache-dir", required=True, help="shared pinned product cache")
    ap.add_argument("--n", type=int, default=8, help="TCEs to probe")
    a = ap.parse_args()
    os.makedirs(a.cache_dir, exist_ok=True)

    rows = [r for r in csv.DictReader(open(a.csv)) if (r.get("mode", "2min") == "2min")]
    picks = pick_rows(rows, a.n)
    print("Probing %d TCEs into %s" % (len(picks), a.cache_dir))

    ok = fail = 0
    for r in picks:
        tic16 = int(r["target_id"])
        tic16 = str(tic16).zfill(16)
        planet = int((r.get("planet") or r.get("tce_plnt_num") or "1").strip() or "1")
        run = (r["sector_run"].strip()).split("-")
        rs, re_ = int(run[0]), int((run[1] if len(run) > 1 else run[0]))
        sset = r.get("sampled_set", "")
        try:
            xml, _secs, note = ihp.resolve_seed_xml(
                tic16, planet, rs, re_, [], a.cache_dir,
                local_only=False, mode="2min")
        except Exception as e:  # noqa: BLE001
            xml, note = None, "XML-EXC %s: %s" % (type(e).__name__, e)
        if xml is None:
            print("FAIL  p%d %s  [%-22s]  %s" % (planet, tic16, sset, note))
            fail += 1
            continue
        note_dvt = None
        try:
            dvt = tp.resolve_run_dvt(xml, [], a.cache_dir, local_only=False)
        except Exception as e:  # noqa: BLE001
            dvt, note_dvt = None, "DVT-EXC %s: %s" % (type(e).__name__, e)
        if dvt is None:
            print("FAIL  p%d %s  [%-22s]  XML ok, DVT miss  %s"
                  % (planet, tic16, sset, note_dvt))
            fail += 1
            continue
        dsize = os.path.getsize(dvt)
        print("OK    p%d %s  [%-22s]  %s  DVT=%dMB  note=%s"
              % (planet, tic16, sset, os.path.basename(xml),
                 dsize // 1024 // 1024, note or note_dvt))
        ok += 1
    print("PROBE %d/%d resolved" % (ok, ok + fail))
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
