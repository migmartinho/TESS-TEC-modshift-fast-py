#!/usr/bin/env python
"""Build the ``runs/`` artifact layout the parity harness reads.

`tests/agent/probes/engine_check_all_15tce.py` (EC_ARTS) expects, per job:

    runs/<run>/<tic_pN_S<run>_2min>/artifacts/{spocvet, spoc_modshift*.txt,
                                                ...}

but the TEC-chain wrapper writes the job contents directly into
``<chain-workdir>/<tic_pN_S<run>_2min>/``.  This bridges the two with
symlinks (no data copied):

    runs/<run>/<job>/artifacts  ->  <chain-workdir>/<job>

Usage:
    python build_runs_artifacts.py --chain <chain workdir> \
        --runs-run <run name>          (repeatable per wave)
    e.g. --chain /tmp/opencode/chain_s14_86_ext_20261027 \
         --runs-run tec_chain_s14_86_ext_2026-10-27
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
JOB_RE = re.compile(r"^\d*_p\d+_S\d+.*_2min$")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chain", required=True, help="chain wrapper workdir")
    ap.add_argument("--runs-run", required=True,
                    help="run name under runs/ (the EC_ARTS parent)")
    a = ap.parse_args()
    root = os.path.join(REPO, "runs", a.runs_run)
    os.makedirs(root, exist_ok=True)
    jobs = sorted(d for d in os.listdir(a.chain)
                  if JOB_RE.match(d)
                  and os.path.isdir(os.path.join(a.chain, d)))
    if not jobs:
        print("no chain jobdirs matching %s in %s" % (JOB_RE.pattern,
                                                      a.chain))
        return 1
    for job in jobs:
        art = os.path.join(root, job, "artifacts")
        target = os.path.join(a.chain, job)
        if os.path.lexists(art) and not os.path.islink(art):
            print("SKIP (not a link)", art)
            continue
        if os.path.lexists(art):
            os.remove(art)
        os.makedirs(os.path.dirname(art), exist_ok=True)
        os.symlink(target, art)
        print("%s -> %s" % (os.path.relpath(art, REPO), target))
    print("linked %d job dir(s) under runs/%s" % (len(jobs), a.runs_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
