#!/usr/bin/env python3
"""Regenerate the in-house modshift stats CSV for a WHOLE batch workdir.

``inhouse/modshift_stats_csv.from_summary`` re-emits only the LAST run's
``summary.json``; the SME ``14-86`` batch accumulated over several launches
(original rows + the heavy-row re-run + the 3 new/corrected rows), so the
per-TIC job directories under the workdir are the truth. This scans every
``<tic16>_S<run>_<mode>`` job dir, collects the per-planet ``alt``/``med``
``*.stats.json`` pairs, and writes one CSV through the SAME writer
(``inhouse.modshift_stats_csv.write_stats_csv``) -- so the column order,
flag logic and layout are identical to a single-launch stats CSV.

Per-job identity/bookkeeping:
* planet  -- from the ``*_<pn>_`` stats filename (a dir holds one or more
             planets);
* run     -- from the job-dir label (``S14-86`` -> ``14-86``);
* dv_xml  -- the run-scoped ``*_dvr.xml`` in the shared MAST cache (same
             federated name pattern as the job's own DVT);
* dvt_fits -- the DVT name recorded in the job's run log (``dvt_fluxes:``),
             falling back to the per-TIC cache folder.

Run (official SME-50 batch):
    ./.venv/bin/python inhouse/batch_stats_csv.py \
        --workdir runs/analysis/tec_chain_sme50_20261029/inhouse \
        --cache   <shared MAST product cache> \
        -o        runs/analysis/tec_chain_sme50_20261029/comparison/inhouse_50_stats.csv
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_HERE, ".."))
sys.path.insert(0, os.path.join(_REPO, "inhouse"))

import modshift_stats_csv as mcsv  # noqa: E402

_JOB_RE = re.compile(r"^(\d{16})_S(.+)_(2min|2min-ffi-ok)$")
_STATS_RE = re.compile(r"^modshift_(\d{16})_(\d+)_S(.+)_(2min|2min-ffi-ok)_"
                       r"(alt|med)\.stats\.json$")


def _resolve_dv_xml(cache: str, tic16: str, runlabel: str) -> Optional[str]:
    """The run-scoped ``*_dvr.xml`` in the cache (newest if several)."""
    if not cache or not os.path.isdir(cache):
        return None
    run = runlabel.lower()                      # e.g. '14-86'
    a = "_s%04d_" % int(run.split("-")[0])
    b = "_s%04d_" % int(run.split("-")[1])
    cands = sorted(glob.glob(os.path.join(cache, "*-" + tic16 + "-*_dvr.xml")))
    for c in cands:
        n = os.path.basename(c)
        if (a in n) and (b in n):
            return c
    return cands[-1] if cands else None


def _resolve_dvt_name(jobdir: str, tic16: str, cache: str, run: str) -> str:
    """DVT FITS basename for a job: run log first, then the per-TIC cache."""
    for logf in sorted(glob.glob(os.path.join(jobdir, "run_*.log"))):
        try:
            with open(logf) as fh:
                m = re.search(r"([\w.\-/]+_dvt\.fits)", fh.read())
            if m:
                return m.group(1)
        except OSError:
            continue
    if cache and os.path.isdir(cache):
        cands = sorted(glob.glob(
            os.path.join(cache, "tess_phot_" + tic16, "*_dvt.fits")))
        if cands:
            n = os.path.basename(cands[-1])
            a, b = run.lower().split("-")
            if (("_s%04d_" % int(a)) in n) and (("_s%04d_" % int(b)) in n):
                return n
            return n
    return ""


def collect_results(workdir: str, cache: str) -> List[Dict[str, Any]]:
    """Scan the batch workdir; one result dict per (TIC, planet).

    Parameters
    ----------
    workdir : str
        Batch workdir containing the ``<tic16>_S<run>_<mode>`` job dirs.
    cache : str
        Shared MAST product cache (for the dv_xml / DVT bookkeeping columns).

    Returns
    -------
    list of dict
        ``run_one_page``-shaped result dicts (enough for
        ``rows_from_result``): tic, planet, run, stats{alt,med}, seed_xml, dvt.
    """
    results: List[Dict[str, Any]] = []
    # Job dirs live at the workdir root in pre-2026-11-24 runs and under
    # <workdir>/targets/ since then; scan both so either layout works.  A
    # job dir can never be *named* "targets" (the name grammar starts with
    # the TIC digits), so no de-duplication is needed.
    roots = [d for d in (workdir, os.path.join(workdir, "targets"))
             if os.path.isdir(d)]
    for root in roots:
        _collect_into(root, results, cache)
    results.sort(key=lambda r: (r["tic"], r["planet"]))
    return results


def _collect_into(root: str, results: List[Dict[str, Any]],
                  cache: str) -> None:
    """Scan one job-dir root (``workdir`` or ``workdir/targets``), appending
    a ``run_one_page``-shaped result dict per completed (TIC, planet) job."""
    for name in sorted(os.listdir(root)):
        m = _JOB_RE.match(name)
        if not m:
            continue
        tic16, runlabel, mode = m.group(1), m.group(2), m.group(3)
        jobdir = os.path.join(root, name)
        pairs: Dict[int, Dict[str, str]] = {}
        for f in sorted(os.listdir(jobdir)):
            ms = _STATS_RE.match(f)
            if not ms or ms.group(1) != tic16 or ms.group(3) != runlabel:
                continue
            pairs.setdefault(int(ms.group(2)), {})[ms.group(5)] = \
                os.path.join(jobdir, f)
        if not pairs:
            continue
        run = runlabel.replace("S", "")
        xml = _resolve_dv_xml(cache, tic16, runlabel)
        dvt = _resolve_dvt_name(jobdir, tic16, cache, run)
        for planet in sorted(pairs):
            stats = pairs[planet]
            if not any(stats.get(v) for v in ("alt", "med")):
                continue
            results.append({
                "tic": int(tic16), "planet": planet, "run": run,
                "sector_run": run, "mode": mode,
                "stats": {"alt": stats.get("alt", ""),
                          "med": stats.get("med", "")},
                "seed_xml": xml or "",
                "dvt": {"name": dvt} if dvt else {},
                "pages": [os.path.join(
                    jobdir, "modshift_%s_%02d_S%s_%s_%s.pdf"
                    % (tic16, planet, runlabel, mode, v))
                    for v in ("alt", "med")
                    if os.path.exists(os.path.join(
                        jobdir,
                        "modshift_%s_%02d_S%s_%s_%s.pdf"
                        % (tic16, planet, runlabel, mode, v)))],
            })


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point (see module docstring)."""
    ap = argparse.ArgumentParser(
        description="Write the in-house modshift stats CSV for a WHOLE batch "
                    "workdir (all job dirs, all planets), reusing the "
                    "official writer for an identical layout.")
    ap.add_argument("--workdir", required=True,
                    help="batch workdir with the <tic16>_S<run>_<mode> dirs")
    ap.add_argument("--cache", default=None,
                    help="shared MAST product cache (dv_xml / dvt columns)")
    ap.add_argument("-o", "--out", default=None,
                    help="output CSV (default <workdir>/modshift_stats_full.csv)")
    args = ap.parse_args(argv)

    results = collect_results(args.workdir, args.cache or "")
    if not results:
        print("error: no completed job dirs found under %s" % args.workdir)
        return 2
    # sanity: every collected pair must have a loadable stats file
    for r in results:
        for v, p in r["stats"].items():
            if p:
                with open(p) as fh:
                    json.load(fh)["stats"]
    out = args.out or os.path.join(
        args.workdir, "modshift_stats_full.csv")
    extra = [
        "# batch_driver      : inhouse/batch_stats_csv.py (scans EVERY "
        "completed <tic16>_S<run>_<mode> job dir under --workdir and "
        "merges one row per (tic, planet) through this same writer)",
        "# regenerate        : ./.venv/bin/python inhouse/batch_stats_csv.py "
        "--workdir runs/analysis/tec_chain_sme50_20261029/inhouse "
        "--cache <shared MAST product cache> "
        "-o runs/analysis/tec_chain_sme50_20261029/comparison/inhouse_50_stats.csv",
    ]
    _, n = mcsv.write_stats_csv(results, out, extra_header=extra)
    print("wrote %d row(s) from %d (TIC,planet) job(s) -> %s" % (n, len(results), out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
