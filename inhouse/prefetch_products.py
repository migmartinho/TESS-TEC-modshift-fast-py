#!/usr/bin/env python3
"""Prefetch MAST products for a TCE input table *before* running the batch.

Why this exists
---------------
The dominant, rate-limited cost of a batch is the MAST download of the
(per-TIC) federated DV-TCE FITS -- each one is ~50-100 MB.  That download
volume is bounded by the number of **distinct (TIC, sector-run)** pairs in the
input table, *not* by the number of TCE jobs (every planet of a TIC shares its
TIC's one DVT + seed XML).  A 20k-job, 10k-TIC run therefore needs ~10k large
downloads, whether run once or resumed across many windows.

This tool separates that phase out so you can:

1. run it in a window **dedicated to downloading** -- it touches MAST and
   nothing else, at a download *concurrency* you choose and a retry policy you
   choose; and
2. then run the full batch with ``--local-only --cache-dir <same>`` so the
   engine phase makes **zero** further MAST calls.

It is idempotent and resumable: products already present in the cache (or your
``--local-dirs``) are skipped, so it can be run as many times as the window
allows and it is always pure forward progress.

It reuses the pipeline's own ``tec_products`` primitives, so selection and the
on-disk layout are exactly what the batch will read:

* product **selection**  -> ``resolve_run_product`` (authoritative run rule)
  + ``run_dvt_name`` (the DVT is the exact ``-<dvnum>_dvt.fits`` pair of the
  seed ``-<dvnum>_dvr.xml``, never resolved independently); and
* on-disk **layout**     -> seed XML flat under the cache root
  (``<cache>/<xml>``) and the DVT under
  ``<cache>/tess_phot_<tic16>/<dvt>`` -- the two spots the wrapper scans.

It also reuses the F26 single-downloader: a per-destination ``flock`` (one
downloader per file even across several concurrent runs sharing the cache), a
unique ``<dst>.part.<pid>.<hex>`` in-flight stream, an atomic rename on
success, and bounded retries with linear backoff.  So a MAST blip degrades to
a "few names still missing" you re-run, never a torn product.

Usage
-----
Dry run (resolve + list what is missing, download nothing)::

    python inhouse/prefetch_products.py \
        --csv data/tess2019199201929-s0014-s0086_dvr-tcestats-input-tce-table.csv \
        --list-missing

Prefetch (download everything that is not already cached)::

    python inhouse/prefetch_products.py \
        --csv data/tess2019199201929-s0014-s0086_dvr-tcestats-input-tce-table.csv \
        --cache-dir _mastrace_cache --parallelism 8 --retries 5

Then run the engine offline on the same cache::

    python inhouse/inhouse_page_wrapper.py \
        --csv <same.csv> --workdir <run-dir> \
        --local-only --cache-dir _mastrace_cache --nproc 16

Guardrails: keep a couple of cores/memory reserved (the prefetch is I/O
bound, not CPU bound; ``--parallelism`` is the number of concurrent MAST
downloads from this IP), and do not set it high only because the box is
fast -- the throttle, when it comes, is on MAST's side of the connection.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# Make the shared in-house library importable whether this runs as a script
# (``python inhouse/prefetch_products.py``) or is imported as a module.
CODE_DIR = str(Path(__file__).resolve().parent)
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

import tec_products  # noqa: E402  (import after sys.path adjustment)

REPO_ROOT = str(Path(CODE_DIR).resolve().parent)
DEFAULT_CACHE_DIR = str(Path(REPO_ROOT) / "_mastrace_cache")

# Families the pipeline understands (the CSV ``mode`` column maps 1:1).
_FAMILIES = ("2min", "ffi")


# ---------------------------------------------------------------------------
# CSV -> deduplicated (TIC, run) product units
# ---------------------------------------------------------------------------
def _family_of_mode(mode: str) -> str:
    """Map a TCE-table ``mode`` cell to a SPOC product family."""
    m = (mode or "").strip().lower()
    return m if m in _FAMILIES else "2min"


def _parse_run(sector_run: str) -> Optional[Tuple[int, int]]:
    """``"14-86"`` -> ``(14, 86)``; ``"75"`` -> ``(75, 75)``; else None."""
    s = (sector_run or "").strip().upper().lstrip("S")
    if "-" in s:
        a, b = s.split("-", 1)
    else:
        a = b = s
    try:
        lo, hi = int(a), int(b)
    except ValueError:
        return None
    if lo <= 0 or hi < lo:
        return None
    return (lo, hi)


def load_units(csv_path: str) -> Tuple[List[Dict[str, object]], int]:
    """Read a TCE input table; return the deduplicated product units.

    A *product unit* is a distinct ``(tic16, run_start, run_end, family)`` --
    the granularity of the MAST products (the DVT + seed XML are per TIC, and
    every planet of a TIC references the same pair).  Returns the ordered unit
    list and the total number of input rows that mapped onto it.

    Parameters
    ----------
    csv_path : str
        The wrapper's input CSV (``uid,target_id,sector_run,mode``).

    Returns
    -------
    (units, n_rows) : tuple
        ``units`` is a list of dicts ``{tic16, run_start, run_end, family,
        n_jobs}`` (one per distinct TIC+run), ``n_rows`` the mapped input rows.
    """
    seen: Dict[Tuple[str, int, int, str], Dict[str, object]] = {}
    n_rows = 0
    with open(csv_path, newline="") as fh:
        for row in csv.DictReader(fh):
            tic = (row.get("target_id") or "").strip()
            run = _parse_run(row.get("sector_run") or "")
            if not tic or run is None:
                continue
            n_rows += 1
            tic16 = tec_products.pad_tic(tic) if not tic.zfill(16) == tic else tic.zfill(16)
            key = (tic16, run[0], run[1], _family_of_mode(row.get("mode") or ""))
            u = seen.get(key)
            if u is None:
                u = {"tic16": tic16, "run_start": run[0], "run_end": run[1],
                     "family": key[3], "n_jobs": 0}
                seen[key] = u
            u["n_jobs"] = int(u["n_jobs"]) + 1  # type: ignore[operator]
    units = list(seen.values())
    return units, n_rows


# ---------------------------------------------------------------------------
# Product resolution (no download)
# ---------------------------------------------------------------------------
@dataclass
class UnitPlan:
    """The fully-resolved product pair for one (TIC, run) unit.

    ``present`` flags which of the two are already on disk (cache or
    ``--local-dirs``) and therefore need no download.
    """
    tic16: str
    run_start: int
    run_end: int
    family: str
    n_jobs: int = 0
    xml_name: Optional[str] = None
    dvt_name: Optional[str] = None
    xml_bytes: int = 0
    dvt_bytes: int = 0
    xml_present: bool = False
    dvt_present: bool = False
    error: Optional[str] = None
    # populated after the download pass
    xml_status: str = "unknown"
    dvt_status: str = "unknown"
    # internal: destination directory for the DVT
    dvt_dir: Optional[str] = field(default=None, repr=False)


def _size_of(obs: List[Dict[str, object]], name: Optional[str]) -> int:
    """Best-effort byte size of a resolved product name (0 if unknown)."""
    if not name:
        return 0
    for o in obs:
        for p in o.get("products", []):  # type: ignore[union-attr]
            if p.get("filename") == name:
                return int(p.get("size") or 0)
    return 0


def resolve_unit(tic16: str, run_start: int, run_end: int, family: str,
                 n_jobs: int = 0) -> UnitPlan:
    """Resolve (and size) the run's (seed XML, DVT) pair for one unit.

    Uses ``tec_products.resolve_run_product`` (the pipeline's authoritative
    run selection) plus ``run_dvt_name`` so the DVT is the exact dvnum-pair of
    the seed XML.  No download happens here.

    Parameters
    ----------
    tic16 : str
        16-digit zero-padded TIC.
    run_start, run_end : int
        The run's sector endpoints from the TCE table.
    family : str
        SPOC family filter (``"2min"``/``"ffi"``).
    n_jobs : int
        Number of input rows mapped onto this unit (informational).

    Returns
    -------
    UnitPlan
        With ``xml_name``/``dvt_name``/sizes filled when the portal listed
        them, or an ``error`` note when the run is not present.
    """
    plan = UnitPlan(tic16=tic16, run_start=run_start, run_end=run_end,
                    family=family, n_jobs=n_jobs)
    xml_name = tec_products.resolve_run_product(
        tic16, run_start, run_end, "xml", family=family)
    if xml_name is None:
        plan.error = ("no %s DV XML found on MAST for run %d-%d"
                      % (family, run_start, run_end))
        return plan
    plan.xml_name = os.path.basename(str(xml_name))
    dvt_name = tec_products.run_dvt_name(plan.xml_name)
    if dvt_name is None:
        # FFI / non-dvnum spelling: fall back to the run's FITS product.
        dvt_name = tec_products.resolve_run_product(
            tic16, run_start, run_end, "fits", family=family)
    plan.dvt_name = os.path.basename(str(dvt_name)) if dvt_name else None
    try:
        obs = tec_products.mast_tic_observations(tic16)
        plan.xml_bytes = _size_of(obs, plan.xml_name)
        plan.dvt_bytes = _size_of(obs, plan.dvt_name)
    except Exception:      # noqa: BLE001 - sizing is best-effort
        pass
    return plan


def mark_present(plan: UnitPlan, cache_dir: str,
                 local_dirs: Sequence[str]) -> None:
    """Set ``xml_present``/``dvt_present`` from the on-disk locations the
    wrapper reads (XML flat under the cache root; DVT under
    ``<cache>/tess_phot_<tic16>/``; plus any ``--local-dirs``)."""
    cand_xml = [os.path.join(cache_dir, plan.xml_name)] if plan.xml_name else []
    cand_dvt = []
    if plan.dvt_name:
        cand_dvt.append(os.path.join(
            cache_dir, "tess_phot_%s" % plan.tic16, plan.dvt_name))
    for d in local_dirs:
        if plan.xml_name:
            cand_xml.append(os.path.join(d, plan.xml_name))
        if plan.dvt_name:
            cand_dvt.append(os.path.join(d, plan.dvt_name))

    def _any(paths: List[str]) -> bool:
        return any(os.path.exists(p) and os.path.getsize(p) > 0 for p in paths)

    plan.xml_present = _any(cand_xml)
    plan.dvt_present = _any(cand_dvt)
    plan.dvt_dir = os.path.join(cache_dir, "tess_phot_%s" % plan.tic16)


# ---------------------------------------------------------------------------
# Download pass (F26 single-downloader via tec_products.download_mast)
# ---------------------------------------------------------------------------
def download_one(name: str, dest_dir: str, timeout: float, retries: int
                 ) -> Optional[str]:
    """Download one exact-named product into ``dest_dir`` (or None)."""
    return tec_products.download_mast(name, dest_dir,
                                      timeout=timeout, retries=retries)


def prefetch(units: Sequence[UnitPlan], cache_dir: str, local_dirs: Sequence[str],
             parallelism: int, retries: int, timeout: float, dry_run: bool
             ) -> UnitPlan:
    """Drive the (missing) downloads for every unit; return an aggregate.

    Skips products already present.  Downloads at most ``parallelism`` MAST
    transfers at once from this machine.  Mutates each unit's ``xml_status`` /
    ``dvt_status`` to one of ``present``/``downloaded``/``failed``/``skipped``.

    Parameters
    ----------
    units : sequence of UnitPlan
        Resolved units (see :func:`resolve_unit`).
    cache_dir : str
        The product cache root (and download destination).
    local_dirs : sequence of str
        Extra directories already holding products (checked, never written).
    parallelism : int
        Concurrent MAST downloads (>= 1).
    retries, timeout : int, float
        Per-name retry count and per-attempt socket timeout (seconds).
    dry_run : bool
        If True, classify only; download nothing.
    """
    # Build the work list: (label, unit, name, dest_dir) for each MISSING item.
    jobs: List[Tuple[UnitPlan, str, str, str]] = []
    for u in units:
        u.xml_status = "present" if u.xml_present else "missing"
        u.dvt_status = "present" if u.dvt_present else "missing"
        if dry_run:
            continue
        if u.xml_name and not u.xml_present:
            jobs.append((u, "xml", u.xml_name, cache_dir))
        if u.dvt_name and not u.dvt_present:
            jobs.append((u, "dvt", u.dvt_name, u.dvt_dir or
                         os.path.join(cache_dir, "tess_phot_%s" % u.tic16)))
    if not jobs:
        return _aggregate(units)

    results: Dict[int, Optional[str]] = {}
    lock = threading.Lock()
    done = {"n": 0}
    t0 = time.time()

    def _work(idx: int, u: UnitPlan, _kind: str, name: str, dest_dir: str
              ) -> None:
        with lock:
            done["n"] += 1
            n = done["n"]
            total = len(jobs)
        path = None
        if not dry_run:
            try:
                path = download_one(name, dest_dir, timeout, retries)
            except Exception:      # noqa: BLE001 - network class: count as failed
                path = None
        with lock:
            results[idx] = path
            if (n % 25 == 0) or (n == total):
                dt = time.time() - t0
                print("  [%d/%d] %s  %s%s"
                      % (n, total, name,
                         "ok" if path else "MISSING",
                         "  (%.0fs)" % dt if dt > 5 else ""), flush=True)

    with ThreadPoolExecutor(max_workers=max(1, parallelism)) as ex:
        futs = {ex.submit(_work, i, u, kind, name, dest): i
                for i, (u, kind, name, dest) in enumerate(jobs)}
        for fut in as_completed(futs):
            exc = fut.exception()
            if exc is not None:      # a worker bug: mark failed, keep going
                print("  worker error: %s: %s" % (type(exc).__name__, exc),
                      file=sys.stderr, flush=True)

    for i, (u, kind, _name, _dest) in enumerate(jobs):
        ok = results.get(i) is not None
        setattr(u, kind + "_status", "downloaded" if ok else "failed")
    return _aggregate(units)


def _aggregate(units: Sequence[UnitPlan]) -> UnitPlan:
    """Fold per-unit status into one summary UnitPlan (for reporting)."""
    agg = UnitPlan(tic16="", run_start=0, run_end=0, family="")
    agg.n_jobs = sum(u.n_jobs for u in units)
    agg.xml_bytes = sum(u.xml_bytes for u in units)
    agg.dvt_bytes = sum(u.dvt_bytes for u in units)
    return agg


# ---------------------------------------------------------------------------
# Manifest + reporting
# ---------------------------------------------------------------------------
def write_manifest(path: str, units: Sequence[UnitPlan], params: Dict[str, object]
                   ) -> None:
    """Write the per-unit manifest CSV (``#``-prefixed metadata header)."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(path, "w", newline="") as fh:
        fh.write("# prefetch_products manifest\n")
        fh.write("# generated: %s\n" % now)
        fh.write("# script: inhouse/prefetch_products.py\n")
        for k in ("cache_dir", "parallelism", "retries", "timeout_s",
                  "list_missing_only"):
            if k in params:
                fh.write("# %s: %s\n" % (k, params[k]))
        fh.write("# columns: tic16, run_start, run_end, family, n_jobs, "
                 "xml_name, xml_status, xml_bytes, dvt_name, dvt_status, "
                 "dvt_bytes, error\n")
        w = csv.writer(fh)
        for u in units:
            w.writerow([u.tic16, u.run_start, u.run_end, u.family, u.n_jobs,
                        u.xml_name or "", u.xml_status, u.xml_bytes,
                        u.dvt_name or "", u.dvt_status, u.dvt_bytes,
                        u.error or ""])


def print_report(units: Sequence[UnitPlan], cache_dir: str,
                 dry_run: bool) -> int:
    """Print the summary table; return a failure count (0 == clean)."""
    n_units = len(units)
    n_jobs = sum(u.n_jobs for u in units)
    xml_present = sum(1 for u in units if u.xml_status in ("present", "downloaded"))
    dvt_present = sum(1 for u in units if u.dvt_status in ("present", "downloaded"))
    xml_failed = sum(1 for u in units if u.xml_status == "failed")
    dvt_failed = sum(1 for u in units if u.dvt_status == "failed")
    unresolved = sum(1 for u in units if u.error)
    est_gb = (sum(u.dvt_bytes + u.xml_bytes
                  for u in units) ) / 1e9

    print("-" * 68)
    print("units (distinct TIC+run) : %d" % n_units)
    print("input TCE rows           : %d" % n_jobs)
    print("est. product volume      : %.1f GB (DVT + XML)" % est_gb)
    print("seed XML   : %d/%d ready" % (xml_present, n_units))
    print("DVT        : %d/%d ready" % (dvt_present, n_units))
    if unresolved:
        print("unresolved on MAST : %d" % unresolved)
    if not dry_run:
        print("failed downloads   : xml=%d dvt=%d" % (xml_failed, dvt_failed))
    print("cache            : %s" % cache_dir)
    print("-" * 68)
    return xml_failed + dvt_failed


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Prefetch the MAST (seed XML, DVT) products a TCE table "
                    "needs, into the shared product cache.")
    ap.add_argument("--csv", required=True,
                    help="TCE input table (uid,target_id,sector_run,mode)")
    ap.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR,
                    help="Product cache root / download destination "
                         "(default: %(default)s)")
    ap.add_argument("--local-dirs", default="",
                    help="Comma-separated extra dirs already holding products "
                         "(checked first; never written)")
    ap.add_argument("--parallelism", type=int, default=8,
                    help="Concurrent MAST downloads from this machine "
                         "(default: %(default)s; keep modest to avoid "
                         "triggering MAST/portal throttling on your IP)")
    ap.add_argument("--retries", type=int, default=5,
                    help="Per-product download attempts (default: %(default)s)")
    ap.add_argument("--timeout-s", type=float,
                    default=float(tec_products.TIMEOUT_DEFAULT),
                    help="Per-attempt socket timeout, seconds "
                         "(default: %(default)s)")
    ap.add_argument("--list-missing", action="store_true",
                    help="Resolve and report only; download nothing")
    ap.add_argument("--manifest", default=None,
                    help="Write the per-unit manifest CSV here "
                         "(default: <cache-dir>/prefetch_manifest_<ts>.csv)")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.csv):
        print("error: --csv %s not found" % args.csv, file=sys.stderr)
        return 2

    local_dirs = [d for d in args.local_dirs.split(",") if d.strip()]
    cache_dir = os.path.abspath(args.cache_dir)

    print("reading %s" % args.csv, flush=True)
    units, n_rows = load_units(args.csv)
    if not units:
        print("error: no (target_id, sector_run) units parsed from %s" % args.csv,
              file=sys.stderr)
        return 2
    print("%d input row(s) -> %d distinct (TIC, run) product unit(s)"
          % (n_rows, len(units)), flush=True)

    print("resolving products against MAST (portal search, no download) ...",
          flush=True)
    # Resolve concurrently (the portal search is the slow, per-TIC part, and
    # tec_products caches each TIC's observation list for the process, so
    # concurrent lookups deduplicate).  Order is preserved by the unit key.
    results: Dict[Tuple, UnitPlan] = {}
    with ThreadPoolExecutor(max_workers=max(1, args.parallelism)) as ex:
        for fu, u in zip(
                ex.map(lambda u: resolve_unit(
                    str(u["tic16"]), int(u["run_start"]), int(u["run_end"]),
                    str(u["family"]), int(u["n_jobs"])), units), units):
            results[(fu.tic16, fu.run_start, fu.run_end, fu.family)] = fu
    plans = [results[(u["tic16"], u["run_start"], u["run_end"], u["family"])]
             for u in units]
    n_unresolved = sum(1 for p in plans if p.error)
    if n_unresolved:
        print("note: %d unit(s) had no matching MAST product (see manifest)"
              % n_unresolved, flush=True)

    for p in plans:
        mark_present(p, cache_dir, local_dirs)
        # Initialise the report-facing status from the on-disk state so the
        # --list-missing branch (which skips the download pass) still reports
        # present/missing accurately; the download pass refines these to
        # downloaded/failed as it proceeds.
        p.xml_status = "present" if p.xml_present else "missing"
        p.dvt_status = "present" if p.dvt_present else "missing"

    n_missing = sum(1 for p in plans
                    for st in (p.xml_present, p.dvt_present) if not st)
    if args.list_missing:
        write_manifest(args.manifest or
                       os.path.join(cache_dir,
                                    "prefetch_manifest_%s.csv" %
                                    datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")),
                       plans,
                       {"cache_dir": cache_dir, "parallelism": args.parallelism,
                        "retries": args.retries, "timeout_s": args.timeout_s,
                        "list_missing_only": True})
        present = sum(1 for p in plans
                      for st in (p.xml_present, p.dvt_present) if st)
        print("%d product file(s) already present; %d still to download "
              "(--list-missing: not downloading)." % (present, n_missing))
        print_report(plans, cache_dir, dry_run=True)
        return 0

    print("downloading %d missing product(s) at parallelism=%d ..."
          % (n_missing, args.parallelism), flush=True)
    prefetch(plans, cache_dir, local_dirs, args.parallelism, args.retries,
             args.timeout_s, dry_run=False)

    manifest = args.manifest or os.path.join(
        cache_dir,
        "prefetch_manifest_%s.csv" %
        datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S"))
    write_manifest(manifest, plans,
                   {"cache_dir": cache_dir, "parallelism": args.parallelism,
                    "retries": args.retries, "timeout_s": args.timeout_s,
                    "list_missing_only": False})
    print("manifest: %s" % manifest, flush=True)
    fails = print_report(plans, cache_dir, dry_run=False)
    if fails:
        print("Re-run with the same --csv/--cache-dir to retry the missing "
              "products (already-done ones are skipped).", file=sys.stderr)
        return 1
    print("All products are present. Run the batch with:\n"
          "  python inhouse/inhouse_page_wrapper.py --csv %s --local-only "
          "--cache-dir %s" % (args.csv, cache_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
