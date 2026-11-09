#!/usr/bin/env python3
"""Tests for the console progress-bar helpers in ``tec_chain_wrapper``.

Covers the ``_status_class`` mapping (``ok`` / ``ok-vetted-out`` /
``skip-ffi`` / ``error`` -> ok/vet/skip/error buckets) and the
``_progress_render`` line: done/total count, percentage, per-bucket
counts, and the ETA wording (``eta=done`` at 100%, otherwise a time).

Run:  .venv/bin/python tests/agent/testing/test_tec_chain_progress_bar.py
"""
from __future__ import annotations

import os
import sys
import time

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(_REPO, "code"))

import tec_chain_wrapper as w  # noqa: E402


def _reset(workers: int = 8) -> None:
    """Fresh progress state (the helpers are module-level)."""
    w._PROGRESS["rows"] = []
    w._PROGRESS["workers"] = workers
    w._PROGRESS["t0"] = time.time()


def _job(status: str, wall: float = 12.0) -> dict:
    """A minimal result dict as ``run_one_job`` returns one."""
    return {"status": status, "wall_s": wall, "tic": "0000000000000123",
            "planet": 1, "run_label": "14-86", "mode": "2min",
            "pages": ["tess_0000000000000123_01-modshift.pdf"]
            if status.startswith("ok") and status != "ok-vetted-out" else [],
            "reason": ""}


def test_status_class_buckets() -> None:
    """Each job status maps to its progress bucket."""
    assert w._status_class(_job("ok")) == "ok"
    assert w._status_class(_job("ok-vetted-out")) == "vet"
    assert w._status_class(_job("skip-ffi")) == "skip"
    assert w._status_class(_job("error")) == "error"


def test_progress_render_counts_and_pct() -> None:
    """3 of 10 done (ok/vet/error) -> the bar line carries all the counts."""
    _reset()
    for status in ("ok", "ok-vetted-out", "error"):
        w._progress_note(_job(status))
    line = w._progress_render(10)
    assert line.startswith("progress |"), line
    assert "3/10" in line and "30.0%" in line, line
    assert "ok=1" in line and "vet=1" in line and "err=1" in line, line
    bar = line.split("|")[1]
    assert len(bar) == w._BAR_WIDTH, (bar, line)


def test_progress_render_eta_wording() -> None:
    """eta~<time> before completion; eta=done at 100%."""
    _reset(workers=4)
    for _ in range(4):
        w._progress_note(_job("ok", wall=40.0))
    assert "eta~" in w._progress_render(9), w._progress_render(9)
    assert "eta=done" not in w._progress_render(9), w._progress_render(9)
    for _ in range(5):          # -> 9/9 complete
        w._progress_note(_job("ok", wall=40.0))
    line = w._progress_render(9)
    assert "eta=done" in line, line


def main() -> None:
    tests = [
        test_status_class_buckets,
        test_progress_render_counts_and_pct,
        test_progress_render_eta_wording,
    ]
    for t in tests:
        t()
        print("ok  %s" % t.__name__)
    print("\nPASS (%d progress-bar checks)" % len(tests))


if __name__ == "__main__":
    main()
