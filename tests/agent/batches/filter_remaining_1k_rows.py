#!/usr/bin/env python
"""Build the "remaining rows" CSV for the post-restart 1000-TCE re-run (2026-11-06).

The full 1000-TCE pass (``runs/archive/inhouse_1k_s14_86_2026-11-05``) was killed by a
server restart before writing its final ``summary.json`` /
``modshift_stats.csv``.  Per the established multi-launch practice (and the
front-door README's "Stopping & re-running" note), the in-house wrapper
re-runs every row of the CSV it is given, so the remainder pass must be fed a
FILTERED CSV containing only the rows that do not yet have a terminal result
in that workdir.

A row is TERMINAL (skip) iff, in
``<workdir>/<tic16>_S<run>_<mode>``:

  * BOTH planet pages exist
    (``modshift_<tic16>_0<planet>_S<run>_<mode>_{alt,med}.pdf``), or
  * the job's (``run_<run>_<mode>_p<planet>.log``) log carries the
    flat/zero-depth verdict ("flat/zero-depth model: no in-transit signal").

The flat-verdict case is deterministic input-dependent math that the 2026-11-06
``_outlier_keep`` change cannot affect (the verdict is raised before
``_do_shift``/``_outlier_keep`` run), so those rows' absence from the outputs
is already the final, TEC-matching answer.

Everything else (no pages, no flat verdict: in-flight at the kill,
never-started, or attempt-1 casualties like timeouts/OOM/ArrayMemoryError) is
carried into the output CSV, in input order, all original columns.

Usage (from the repo root):

  ./.venv/bin/python tests/agent/batches/filter_remaining_1k_rows.py \
      --src  data/tess-spoc-2min-tces_sample-1k_uniform-sampling-250-per-set_11-3-2026_1517.csv \
      --workdir runs/archive/inhouse_1k_s14_86_2026-11-05 \
      -o     data/remaining_1k_after_restart_20261106.csv
"""

import argparse
import csv
import io
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
from inhouse_page_wrapper import parse_csv  # noqa: E402

FLAT_RE = re.compile(r"flat/zero-depth model")


def jobdir_of(workdir: str, row) -> str:
    """<workdir>/<tic16>_S<run>_<mode> for a parsed TCE row."""
    return os.path.join(workdir,
                        "%s_S%s_%s" % (row.tic16, row.run_label, row.mode))


def row_is_terminal(path: str, row) -> bool:
    """Both pages on disk, or the flat/no-signal verdict in the job log."""
    page_tag = "S%s_%s" % (row.run_label, row.mode)
    alt = os.path.join(path, "modshift_%s_%02d_%s_%s.pdf"
                       % (row.tic16, row.planet, page_tag, "alt"))
    med = os.path.join(path, "modshift_%s_%02d_%s_%s.pdf"
                       % (row.tic16, row.planet, page_tag, "med"))
    if os.path.isfile(alt) and os.path.isfile(med):
        return True
    log = os.path.join(path, "run_%s_%s_p%d.log"
                       % ("S%s" % row.run_label, row.mode, row.planet))
    if os.path.isfile(log):
        try:
            with open(log, "r", errors="replace") as fh:
                for line in fh:
                    if FLAT_RE.search(line):
                        return True
        except OSError:
            pass
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True, help="original 1000-row CSV")
    ap.add_argument("--workdir", required=True, help="the run's workdir")
    ap.add_argument("-o", required=True, help="output filtered CSV")
    args = ap.parse_args()

    # Reuse the wrapper's own CSV machinery (handles the '#'-comment header
    # and maps to TceRow); keep the raw text rows for faithful pass-through.
    with open(args.src, "r", newline="") as fh:
        raw = fh.read()
    text_rows = [ln for ln in raw.splitlines()
                 if ln and not ln.lstrip().startswith("#")]
    header = text_rows[0]

    # The wrapper parses from a path; stage the data rows under a temp file
    # whose first line is the header (parse_csv takes a path + DictReader).
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                     newline="") as tf:
        tf.write("\n".join(text_rows) + "\n")
        tmp = tf.name
    rows = parse_csv(tmp)
    os.unlink(tmp)

    n_keep = n_skip_page = n_skip_flat = 0
    kept = []
    for row, ln in zip(rows, text_rows[1:]):
        path = jobdir_of(args.workdir, row)
        if os.path.isdir(path) and row_is_terminal(path, row):
            page_tag = "S%s_%s" % (row.run_label, row.mode)
            alt = os.path.join(
                path, "modshift_%s_%02d_%s_%s.pdf"
                % (row.tic16, row.planet, page_tag, "alt"))
            if os.path.isfile(alt):
                n_skip_page += 1
            else:
                n_skip_flat += 1
            continue
        kept.append(ln)
        n_keep += 1

    with open(args.o, "w", newline="") as out:
        out.write("# remaining (non-terminal) rows of the 1000-TCE 1k sample\n")
        out.write("# built by tests/agent/batches/filter_remaining_1k_rows.py from %s\n"
                  % os.path.relpath(args.src, REPO))
        out.write("# workdir audited: %s (pages=%d, flat-verdict=%d, kept=%d)\n"
                  % (args.workdir, n_skip_page, n_skip_flat, n_keep))
        out.write(header + "\n")
        out.writelines(ln + "\n" for ln in kept)

    print("rows total            : %d" % len(rows))
    print("  terminal (pages)    : %d" % n_skip_page)
    print("  terminal (flat)     : %d" % n_skip_flat)
    print("  KEPT for re-run     : %d -> %s" % (n_keep, args.o))
    return 0


if __name__ == "__main__":
    sys.exit(main())
