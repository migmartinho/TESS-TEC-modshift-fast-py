"""P3 battery runner — execute every ``battery_*.py`` in this directory as a
single CI pre-commit gate (exit non-zero if ANY battery fails).

This is the "port review edge-case battery" the AGENTS/audits plan calls for:
a collection of small, self-contained, deterministic guards around the
documented findings (F17 config-drift, F25 formatting bands, ...) that turn
each "parity-verified by hand" property into an automated invariant.

Each battery module is a standalone script with its own ``__main__``; they
are run in their own subprocess so one failure/crash does not abort the rest.

Run:  python tests/agent/port_review_battery/run_battery.py
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    batteries = sorted(glob.glob(os.path.join(HERE, "battery_*.py")))
    if not batteries:
        print("no battery modules found in %s" % HERE)
        return 2
    print("P3 port-review edge-case battery — %d module(s)" % len(batteries))
    results = []
    for path in batteries:
        name = os.path.basename(path)
        print("\n=== %s ===" % name)
        p = subprocess.run([sys.executable, path], cwd=HERE)
        results.append((name, p.returncode))
        print("=== %s -> exit %d ===" % (name, p.returncode))

    print("\n--- SUMMARY ---")
    n_fail = 0
    for name, code in results:
        status = "PASS" if code == 0 else ("WARN" if code == 2 else "FAIL")
        if code != 0:
            n_fail += 1
        print("  %-40s %s (exit %d)" % (name, status, code))
    if n_fail:
        print("\nBATTERY RESULT: %d module(s) FAILED" % n_fail)
        return 1
    print("\nBATTERY RESULT: ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
