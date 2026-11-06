#!/usr/bin/env python3
"""Robust, resumable TEC-chain runner for the 750 Tier1/2/3 S14-86 TCEs.

This driver implements the operational requirement *"start the 750-TCE TEC run
and make sure the processes do not die; monitor and relaunch if necessary"* in
a form that is safe to launch and unattended from the agent sandbox.  The 8-worker
run that wedged earlier failed by a **shared-pool deadlock** (2 NaN-SES + 6 MAST
stalls, all 8 workers stuck -> ProcessPoolExecutor blocked forever, and it could
not be killed/watched from a tool shell).  That failure mode is removed by three
independent layers:

  1. ISOLATION -- one TCE == one isolated job ``code/tec_chain_wrapper.py
     --nproc 1``.  With ``nproc == 1`` and a single task, ``main()`` runs ``
     run_one_job`` **directly, in-process** (tec_chain_wrapper.py L797-801): there
     is no ProcessPoolExecutor at all, so a stuck/NaN/worker-dead job cannot
     wedge the others.
  2. BOUNDING  -- every job runs under ``timeout -k 60 <BUDGET>`` (SIGTERM, then
     SIGKILL).  A stuck MAST resolve, SES NaN, or modshift hang therefore
     self-terminates at ``BUDGET`` instead of hanging forever; no kill is ever
     needed from here.
  3. CONCURRENCY -- ``K`` jobs run concurrently; a hang on one TCE only costs that
     TCE's slot, the other K-1 keep producing pages.

Resumableness: on (re)launch, any TCE that already has a modshift page in the
workdir is skipped.  Bounded in-flight jobs finish or die on their own, so if the
driver process itself dies the run is never stranded -- just relaunch it.

Monitoring: live tallies are written to ``<root>/driver_status.json`` (safe to read
at any time); a one-line-per-job chronological log goes to ``<root>/driver.log``;
full per-job stdout/stderr captures go to ``<root>/jobs/<tid>_p<pn>_a<attempt>.out``.

Usage
-----
Run the full 750 (background, unattended)::

    python3 scripts/run_tec_750_robust.py \
        --csv data/tec_run_inputs_s14_86_tier123_20261104.csv \
        --workdir /tmp/opencode/tec_s14_86_sample1k_20261104/run750 \
        --cache   /tmp/opencode/tec_s14_86_sample1k_20261104/cache

Validate the robustness mechanism on a handful of TCEs first (fast, bounded)::

    python3 scripts/run_tec_750_robust.py --uids 329709756,417700531,199610287,230070652 \
        --budget 600 --k 4
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Dict, List, Optional

# -- derived, repo-relative defaults (the driver is launched from the repo root) --
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_VENV = os.path.join(_REPO, ".venv", "bin", "python")
_CHAIN = os.path.join(_REPO, "code", "tec_chain_wrapper.py")


@dataclass
class Spec:
    """One TCE job identified + everything needed to run / detect it."""

    uid: str
    tic16: str
    planet: int
    run_label: str
    mode: str
    sampled_set: str
    raw_line: str

    @property
    def folder(self) -> str:
        # build_tasks (tec_chain_wrapper.py L698): <tic16>_p<planet>_S<run_label>_<mode>
        return "%s_p%d_S%s_%s" % (self.tic16, self.planet, self.run_label, self.mode)


def parse_csv_specs(csv_path: str) -> List[Spec]:
    """Read the TCE-list CSV into one :class:`Spec` per data row.

    The raw data line is preserved so the one-row job CSV can reuse the exact
    header + formatting that ``parse_csv`` already accepts.
    """
    with open(csv_path, "r", newline="") as fh:
        text = fh.read()
    lines = text.splitlines()
    header_line = lines[0]
    specs: List[Spec] = []
    for raw in lines[1:]:
        if not raw.strip():
            continue
        f = next(csv.reader([raw]))
        # columns (see data/tec_run_inputs_s14_86_tier123_20261104.csv header):
        #  uid,target_id,tce_plnt_num,priority_rank,known_flag,sector_run,
        #  sampled_set,fail_flags_bits,fail_flags_descr,tec_fluxtriage_pass,
        #  tec_fluxtriage_comment,mode
        uid = f[0].strip()
        target_id = f[1].strip().lstrip("0") or "0"
        planet = int(f[2])
        sector_run = f[5].strip()
        sampled_set = f[6].strip()
        mode = f[11].strip() if len(f) > 11 else "2min"
        specs.append(
            Spec(
                uid=uid,
                tic16=target_id.zfill(16),
                planet=planet,
                run_label=sector_run,
                mode=mode or "2min",
                sampled_set=sampled_set,
                raw_line=raw,
            )
        )
    return specs


def has_page(workdir: str, spec: Spec) -> bool:
    """True if this TCE's modshift page PDF exists under its jobdir."""
    base = os.path.join(workdir, spec.folder)
    if not os.path.isdir(base):
        return False
    return bool(glob.glob(os.path.join(base, "**", "*-modshift*.pdf"), recursive=True))


class Driver:
    """Bounded, concurrent, resumable TEC-chain driver (one isolated job per TCE)."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.root = args.workdir
        self.jobs_dir = os.path.join(self.root, "jobs")
        os.makedirs(self.jobs_dir, exist_ok=True)
        self.status_path = os.path.join(self.root, "driver_status.json")
        self.log_path = os.path.join(self.root, "driver.log")
        self._lock = threading.Lock()
        self.state: Dict[str, Dict] = {}       # uid -> status record
        self.counts = {
            "total": 0, "running": 0, "paged": 0, "vetted-out": 0,
            "skip-ffi": 0, "error": 0, "bounded-skip": 0, "resumed": 0,
        }

    # -- logging / status ------------------------------------------------------
    def _log(self, msg: str) -> None:
        line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
        with self._lock:
            with open(self.log_path, "a") as fh:
                fh.write(line + "\n")

    def _set(self, uid: str, **kw: object) -> None:
        with self._lock:
            rec = self.state.setdefault(
                uid, {"uid": uid, "state": "pending", "attempts": 0,
                      "rc": None, "reason": None})
            rec.update(kw)
            self._flush()

    def _inc(self, key: str, delta: int) -> None:
        with self._lock:
            self.counts[key] = self.counts.get(key, 0) + delta
            self._flush()

    def _flush(self) -> None:
        payload = {
            "updated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "counts": dict(self.counts),
            "jobs": list(self.state.values()),
        }
        tmp = self.status_path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(payload, fh, indent=1)
        os.replace(tmp, self.status_path)

    def snapshot(self) -> str:
        with self._lock:
            c = dict(self.counts)
        order = ["total", "running", "paged", "vetted-out", "skip-ffi",
                 "error", "bounded-skip", "resumed"]
        return " ".join("%s=%s" % (k, c.get(k, 0)) for k in order if k in c)

    # -- one bounded isolated job --------------------------------------------
    def run_once(self, spec: Spec, attempt: int) -> int:
        """Run one TCE once, fully bounded. Returns the process exit code."""
        one = os.path.join(self.jobs_dir, "%s_p%d_1row.csv" % (spec.tic16, spec.planet))
        if not os.path.exists(one):
            with open(one, "w") as fh:
                fh.write(self._header_line + "\n")
                fh.write(spec.raw_line + "\n")
        out = os.path.join(
            self.jobs_dir, "%s_p%d_a%d.out" % (spec.tic16, spec.planet, attempt))
        cmd = [
            "timeout", "-k", "60", str(int(self.args.budget)),
            self.args.venv, self.args.chain,
            "--csv", one,
            "--workdir", self.root,
            "--xml-dir", self.args.cache,
            "--fits-dir", self.args.cache,
            "--cache-dir", self.args.cache,
            "--no-skyline",
            "--nproc", "1",
            "--retries", str(self.args.retries),
            "--timeout-s", str(self.args.timeout_s),
            "--req-timeout", str(self.args.req_timeout),
            "--opt-timeout", "90",
        ]
        with open(out, "w") as ofh:
            proc = subprocess.run(
                cmd, stdout=ofh, stderr=subprocess.STDOUT, cwd=_REPO)
        return int(proc.returncode)

    # -- worker: one TCE, with bounded retries --------------------------------
    _BUCKETS = {
        "ok": "paged", "ok-vetted-out": "vetted-out", "skip-ffi": "skip-ffi",
        "error": "error", "hang": "bounded-skip", "resumed": "resumed",
    }
    _LEGIT = ("ok", "ok-vetted-out", "skip-ffi")

    def handle(self, spec: Spec) -> None:
        with self._lock:
            self.counts["running"] += 1
        try:
            if has_page(self.root, spec):
                self._set(spec.uid, status="resumed", bucket="resumed",
                          reason="page already present")
                self._inc("resumed", 1)
                self._log("RESUMED %s p%d [%s] (already paged)"
                          % (spec.tic16, spec.planet, spec.sampled_set))
                return
            status, reason, rc = "hang", "", -1
            for a in range(1, self.args.tries + 1):
                self._set(spec.uid, state="running", attempts=a)
                try:
                    rc = self.run_once(spec, a)
                except subprocess.SubprocessError as exc:
                    rc, status, reason = 125, "error", "subprocess error: %s" % exc
                status, reason = self._classify(spec, a, rc, status, reason)
                if status in self._LEGIT:
                    break               # a legitimate (deterministic) outcome
                self._log("ATTEMPT %s p%d a%d -> %s (rc=%s)"
                          % (spec.tic16, spec.planet, a, status, rc))
            bucket = self._BUCKETS.get(status, "error")
            self._set(spec.uid, status=status, bucket=bucket, rc=rc, reason=reason)
            self._inc(bucket, 1)
            self._log("%-13s %s p%d status=%s rc=%s [%s] %s"
                      % (bucket.upper(), spec.tic16, spec.planet, status, rc,
                         spec.sampled_set, reason))
        finally:
            with self._lock:
                self.counts["running"] -= 1
                self._flush()

    def _classify(self, spec: Spec, attempt: int, rc: int,
                  prev_status: str, prev_reason: str):
        """Read the chain's own final status for this TCE and classify it.

        The chain wrapper (main() L826) prints, for a single-job run:
            ``N/M job(s) paged, K vetted-out, J skip-ffi, E error.``
        A non-zero field => that outcome.  If that line is absent, my outer
        ``timeout`` killed the chain before it finished => a bounded hang.
        Returns ``(status, reason)``.
        """
        path = os.path.join(self.jobs_dir, "%s_p%d_a%d.out"
                          % (spec.tic16, spec.planet, attempt))
        try:
            data = open(path, errors="replace").read()
        except OSError:
            return prev_status, prev_reason
        tail = data[-600:].replace("\n", " | ").strip()[-200:]
        line = None
        for ln in reversed(data.splitlines()):
            if "job(s) paged" in ln:
                line = ln
                break
        if line is None:
            return "hang", "bounded at budget before the chain finished (rc=%s): %s" % (rc, tail)
        m = re.search(r"(\d+)/\d+ job\(s\) paged,\s*(\d+) vetted-out,\s*(\d+) skip-ffi,"
                      r"\s*(\d+) error", line)
        if not m:
            return "error", "unparsed final chain line (rc=%s): %s" % (rc, tail)
        paged, vet, skipf, err = (int(x) for x in m.groups())
        if paged:
            return "ok", "paged (rc=%s)" % rc
        if skipf:
            return "skip-ffi", "skip-ffi (rc=%s)" % rc
        if err:
            return "error", "required step failed (rc=%s): %s" % (rc, tail)
        return "ok-vetted-out", "ok-vetted-out (rc=%s): %s" % (rc, tail or "chain completed, no page")

    # -- top-level ------------------------------------------------------------
    def run(self, specs: List[Spec]) -> None:
        self._header_line = self._read_header(self.args.csv)
        self._venv_path = self.args.venv
        self._chain_path = self.args.chain
        self.counts["total"] = len(specs)
        self._flush()
        self._log("START %d TCE(s) k=%d budget=%ss tries=%d workdir=%s"
                  % (len(specs), self.args.k, self.args.budget, self.args.tries,
                     self.root))
        self._log("snapshot: %s" % self.snapshot())
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=max(1, self.args.k)) as ex:
            futs = [ex.submit(self.handle, s) for s in specs]
            for _ in as_completed(futs):
                pass
        wall = time.time() - t0
        self.counts["running"] = 0
        self._flush()
        self._log("DONE in %.1f min -- %s" % (wall / 60.0, self.snapshot()))
        self._summary(specs, wall)

    def _read_header(self, csv_path: str) -> str:
        with open(csv_path, "r") as fh:
            return fh.readline().rstrip("\n")

    def _summary(self, specs: List[Spec], wall: float) -> None:
        by_bucket: Dict[str, List[Dict]] = {}
        for s in specs:
            rec = self.state.get(s.uid, {})
            by_bucket.setdefault(rec.get("bucket", "unknown"), []).append(
                {"uid": s.uid, "status": rec.get("status"), "reason": rec.get("reason")})
        payload = {
            "wall_s": round(wall, 1),
            "n": len(specs),
            "counts": dict(self.counts),
            "by_bucket": by_bucket,
        }
        with open(os.path.join(self.root, "run_summary.json"), "w") as fh:
            json.dump(payload, fh, indent=1)
        self._log("SUMMARY %s -- %s" % (self.snapshot(),
                              os.path.join(self.root, "run_summary.json")))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True, help="TCE-list CSV (750 Tier1/2/3)")
    ap.add_argument("--workdir", required=True, help="fresh workdir (isolated jobdirs here)")
    ap.add_argument("--cache", required=True, help="pinned product cache dir (xml/dvt)")
    ap.add_argument("--k", type=int, default=8, help="concurrent isolated jobs")
    ap.add_argument("--budget", type=float, default=4500.0,
                    help="per-TCE hard `timeout` (s); SIGKILL backstop for any hang")
    ap.add_argument("--req-timeout", dest="req_timeout", type=float, default=3600.0,
                    help="per-step wall cap for required chain steps (s)")
    ap.add_argument("--timeout-s", dest="timeout_s", type=float, default=300.0,
                    help="per-attempt download socket-idle timeout (s)")
    ap.add_argument("--retries", type=int, default=3, help="per-product download retries")
    ap.add_argument("--tries", type=int, default=2,
                    help="full bounded attempts per TCE before SKIP")
    ap.add_argument("--uids", default=None, help="comma list of TICs to run (validation)")
    ap.add_argument("--limit", type=int, default=None, help="run only the first N row(s)")
    ap.add_argument("--venv", default=_VENV, help="python interpreter (venv)")
    ap.add_argument("--chain", default=_CHAIN, help="tec_chain_wrapper.py path")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    specs = parse_csv_specs(args.csv)
    if args.uids:
        want = {u.strip().zfill(16) for u in args.uids.split(",") if u.strip()}
        specs = [s for s in specs if s.tic16 in want]
    if args.limit is not None:
        specs = specs[: args.limit]
    if not specs:
        print("no TCEs selected", file=sys.stderr)
        return 2
    Driver(args).run(specs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
