#!/usr/bin/env python3
"""Decompress a local library of gzip-compressed SPOC DV products for the pipeline.

Why this exists
---------------
Some SPOC product exports ship the DV-TCE FITS and DV XML **gzip-compressed**
(``..._dvt.fits.gz`` / ``..._dvr.xml.gz``), e.g. a TSOP ``science-products``
export.  The in-house pipeline, however, resolves and reads **uncompressed,
exact-basename** products:

* the DVT is paired to the seed XML by its exact name (``run_dvt_name`` ->
  ``..._dvt.fits``) and found by exact basename; a local ``..._dvt.fits.gz``
  is *not* the name the resolver looks for, and
* the DV-XML *content*; parsed with ``xml.etree.ElementTree`` (which cannot
  read gzipped bytes) silently falls back on a ``.xml.gz`` seed, losing the
  per-sector re-leveling on federated runs.

The FITS *content* reader (astropy) is gz-transparent, and the discovery
scanners are gz-tolerant, but the end-to-end result is inconsistent.  This
tool removes that ambiguity: it takes a library of ``*.fits.gz`` /
``*.xml.gz`` files and writes the **uncompressed ``*.fits`` / ``*.xml``**
versions next to wherever the pipeline looks, so the batch runs on clean
exact-name products with ``--local-only`` (no MAST at all).

It writes into one of two layouts, chosen by flag:

* ``--dst DIR``  (flat)   -> ``DIR/<name-without-.gz>`` — pair with the batch
  ``--xml-dir DIR --fits-dir DIR``; or
* ``--into-cache DIR``    -> the MAST-cache layout the wrapper actually reads:
  seed XML flat (``DIR/<xml>``) and the DVT under
  ``DIR/tess_phot_<tic16>/<dvt>`` — pair with the batch
  ``--local-only --cache-dir DIR``.

Safety: each file decompresses to a unique ``<dst>.part.<pid>.<hex>`` stream
and is atomically renamed on success, so a partial/failed decompress never
masquerades as a product.  Already-present, non-empty targets are skipped, so
the tool is idempotent and resumable across as many passes as you like.

Usage
-----
Dry run (what would be decompressed, nothing written)::

    python inhouse/decompress_local_products.py \
        --src .../multi-sector-1-sector-96/dv-time-series \
        --src .../multi-sector-1-sector-96/dv-results \
        --into-cache _mastrace_cache --list-only

Decompress into the MAST-cache layout (recommended for running --local-only)::

    python inhouse/decompress_local_products.py \
        --src .../multi-sector-1-sector-96/dv-time-series \
        --src .../multi-sector-1-sector-96/dv-results \
        --into-cache _mastrace_cache --parallelism 4

Then run the batch offline on the same cache::

    python inhouse/inhouse_page_wrapper.py --csv <S1-S96.csv> \
        --workdir <run-dir> --nproc 16 --local-only --cache-dir _mastrace_cache

Guardrails: decompression is read-mostly + a one-time disk write (a 10k-TIC
S1-S96 library is ~700 GB uncompressed), so confirm the destination has spare
space and keep ``--parallelism`` modest on a shared node (a few at a time)
rather than saturating the disk.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import re
import shutil
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence

CODE_DIR = str(Path(__file__).resolve().parent)
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

REPO_ROOT = str(Path(CODE_DIR).resolve().parent)
DEFAULT_CACHE_DIR = str(Path(REPO_ROOT) / "_mastrace_cache")

# The 16-digit TIC token embedded in a SPOC DV product basename.
_TIC16 = re.compile(r"-(\d{16})-\d{3,5}_(?:dvt|vt|dvr)\.(?:fits|xml)(?:\.gz)?$", re.I)
# The two product kinds we decompress.
_IS_DVT = re.compile(r"_(?:dvt|vt)\.fits\.gz$", re.I)
_IS_XML = re.compile(r"_dvr\.xml\.gz$", re.I)


def _tic16_of(name: str) -> Optional[str]:
    m = _TIC16.search(name)
    return m.group(1) if m else None


def _dest_for(name: str, kind: str, dst: str, into_cache: bool) -> str:
    out_name = name[:-3] if name.lower().endswith(".gz") else name
    if not into_cache:
        return os.path.join(dst, out_name)
    if kind == "xml":
        return os.path.join(dst, out_name)              # XML sits flat under the cache root
    tic = _tic16_of(name) or "unknown_tic"
    return os.path.join(dst, "tess_phot_%s" % tic, out_name)


@dataclass
class DecompressJob:
    source: str
    kind: str            # "dvt" | "xml"
    dest: str
    present: bool = False
    status: str = "unknown"   # present | decompressed | failed | skipped
    src_bytes: int = 0
    dst_bytes: int = 0
    error: Optional[str] = None


def scan_srcs(srcs: Sequence[str], dst: str, into_cache: bool
              ) -> List[DecompressJob]:
    """Enumerate the ``*.fits.gz`` / ``*.xml.gz`` products in ``srcs``."""
    jobs: List[DecompressJob] = []
    for d in srcs:
        if not d or not os.path.isdir(d):
            continue
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            p = os.path.join(d, n)
            if not os.path.isfile(p):
                continue
            ln = n.lower()
            if ln.endswith(".fits.gz"):
                kind = "dvt"
            elif ln.endswith(".xml.gz"):
                kind = "xml"
            else:
                continue
            dest = _dest_for(n, kind, dst, into_cache)
            job = DecompressJob(source=p, kind=kind, dest=dest)
            job.src_bytes = os.path.getsize(p)
            job.present = os.path.exists(dest) and os.path.getsize(dest) > 0
            if job.present:
                job.status = "present"
            jobs.append(job)
    return jobs


def decompress_one(job: DecompressJob) -> None:
    """Decompress one job -> unique stream + atomic rename (idempotent)."""
    dst = job.dest
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        job.status = "present"
        job.dst_bytes = os.path.getsize(dst)
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    part = "%s.part.%d.%s" % (dst, os.getpid(), uuid.uuid4().hex[:8])
    try:
        with gzip.open(job.source, "rb") as fin, open(part, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1024 * 1024)
        os.replace(part, dst)
        job.status = "decompressed"
        job.dst_bytes = os.path.getsize(dst)
    except Exception as e:      # noqa: BLE001 - isolate per-file failures
        try:
            os.unlink(part)
        except OSError:
            pass
        job.status = "failed"
        job.error = "%s: %s" % (type(e).__name__, str(e)[:200])
    finally:
        # best-effort: drop the temp file if it still lingers
        if os.path.exists(part):
            try:
                os.unlink(part)
            except OSError:
                pass


def run(jobs: Sequence[DecompressJob], parallelism: int,
        list_only: bool) -> int:
    todo = [j for j in jobs if not j.present]
    if list_only:
        for j in todo:
            j.status = "skipped"
        return 0
    if not todo:
        return 0
    lock = threading.Lock()
    done = {"n": 0}
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, parallelism)) as ex:
        futs = [ex.submit(decompress_one, j) for j in todo]
        for fut in as_completed(futs):
            exc = fut.exception()
            if exc is not None:      # a worker bug: mark failed, keep going
                print("  worker error: %s: %s" % (type(exc).__name__, exc),
                      file=sys.stderr, flush=True)
            with lock:
                done["n"] += 1
                n = done["n"]
            dt = time.time() - t0
            if (n % 25 == 0) or (n == len(todo)):
                print("  [%d/%d] done  (%.0fs)" % (n, len(todo), dt),
                      flush=True)
    fails = sum(1 for j in jobs if j.status == "failed")
    return fails


def write_manifest(path: str, jobs: Sequence[DecompressJob],
                   params: Dict[str, object]) -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(path, "w", newline="") as fh:
        fh.write("# decompress_local_products manifest\n")
        fh.write("# generated: %s\n" % now)
        fh.write("# script: inhouse/decompress_local_products.py\n")
        for k in ("srcs", "dst", "into_cache", "parallelism", "list_only"):
            if k in params:
                fh.write("# %s: %s\n" % (k, params[k]))
        fh.write("# columns: kind, source, dest, status, src_bytes, dst_bytes, error\n")
        w = csv.writer(fh)
        for j in jobs:
            w.writerow([j.kind, j.source, j.dest, j.status, j.src_bytes,
                        j.dst_bytes, j.error or ""])


def print_report(jobs: Sequence[DecompressJob], dst: str,
                 into_cache: bool, list_only: bool) -> int:
    n = len(jobs)
    present = sum(1 for j in jobs if j.status == "present")
    decomp = sum(1 for j in jobs if j.status == "decompressed")
    failed = sum(1 for j in jobs if j.status == "failed")
    skipped = sum(1 for j in jobs if j.status == "skipped")
    src_gb = sum(j.src_bytes for j in jobs) / 1e9
    dst_gb = sum(j.dst_bytes for j in jobs) / 1e9
    ndvt = sum(1 for j in jobs if j.kind == "dvt")
    nxml = sum(1 for j in jobs if j.kind == "xml")
    print("-" * 68)
    print("products found          : %d  (DVT=%d, XML=%d)" % (n, ndvt, nxml))
    print("already present (skipped): %d" % present)
    if list_only:
        print("would decompress      : %d  (~%.1f GB source)" % (skipped, src_gb))
    else:
        print("decompressed this pass: %d" % decomp)
        print("decompressed written  : %.1f GB" % dst_gb)
    if failed:
        print("FAILED                : %d" % failed)
    print("destination%s          : %s"
          % (" (cache layout)" if into_cache else "", dst))
    print("-" * 68)
    return failed


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Decompress local *.fits.gz / *.xml.gz SPOC DV products to "
                    "the exact uncompressed names the pipeline reads.")
    ap.add_argument("--src", action="append", required=True,
                    help="A directory containing *.fits.gz / *.xml.gz "
                         "(repeatable: dv-time-series, dv-results, ...). "
                         "Required at least once.")
    ap.add_argument("--dst", default=None,
                    help="Flat destination dir for <name-without-.gz> "
                         "(pair with --xml-dir/--fits-dir). Mutually "
                         "exclusive with --into-cache.")
    ap.add_argument("--into-cache", default=None,
                    help="Write the MAST-cache layout (XML flat, DVT under "
                         "tess_phot_<tic>/) into this cache root (pair with "
                         "the batch --local-only --cache-dir). Mutually "
                         "exclusive with --dst.")
    ap.add_argument("--parallelism", type=int, default=4,
                    help="Concurrent decompressions (default: %(default)s; "
                         "keep modest on a shared node)")
    ap.add_argument("--list-only", action="store_true",
                    help="Report what would be done; write nothing")
    ap.add_argument("--manifest", default=None,
                    help="Write the per-file manifest CSV here "
                         "(default: <dst>/decompress_manifest_<ts>.csv)")
    args = ap.parse_args(argv)

    if bool(args.dst) == bool(args.into_cache):
        print("error: provide exactly one of --dst or --into-cache",
              file=sys.stderr)
        return 2
    dst = os.path.abspath(args.dst if args.dst else str(args.into_cache))
    into_cache = bool(args.into_cache)

    srcs = [os.path.abspath(d) for d in args.src]
    print("scanning %d source dir(s) ..." % len(srcs), flush=True)
    jobs = scan_srcs(srcs, dst, into_cache)
    if not jobs:
        print("error: no *.fits.gz / *.xml.gz products found in:"
              % "\n  " + "\n  ".join(srcs), file=sys.stderr)
        return 2
    n_present = sum(1 for j in jobs if j.present)
    est = sum(j.src_bytes for j in jobs if not j.present) / 1e9
    print("%d product file(s) total; %d already present; %d to decompress "
          "(~%.1f GB source)" % (len(jobs), n_present, len(jobs) - n_present,
                                 est), flush=True)

    params = {"srcs": ";".join(srcs), "dst": dst, "into_cache": into_cache,
              "parallelism": args.parallelism, "list_only": args.list_only}
    if not args.list_only:
        print("decompressing at parallelism=%d ..." % args.parallelism, flush=True)
    fails = run(jobs, args.parallelism, list_only=args.list_only)

    manifest = args.manifest or os.path.join(
        dst, "decompress_manifest_%s.csv" %
        datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S"))
    os.makedirs(os.path.dirname(manifest) or ".", exist_ok=True)
    write_manifest(manifest, jobs, params)
    print("manifest: %s" % manifest, flush=True)
    fails += print_report(jobs, dst, into_cache, args.list_only)

    if not args.list_only and not fails:
        pair = ("--local-only --cache-dir %s" % dst) if into_cache \
            else ("--xml-dir %s --fits-dir %s" % (dst, dst))
        print("All products are present. Run the batch with:\n"
              "  python inhouse/inhouse_page_wrapper.py --csv <tce.csv> "
              "--workdir <run-dir> --nproc 16 %s" % pair)
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
