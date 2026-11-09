#!/usr/bin/env python3
"""Regression test: TEC chain wrapper -- relative --workdir + job status.

History
-------
Two related defects (2026-10-29, SME-50 TEC launch):

* **Relative ``--workdir`` doubled the stage-script path.**  ``run_one_job``
  built ``jobdir`` from a *relative* workdir while every chain step runs with
  ``cwd=jobdir`` and the script path is ``os.path.join(jobdir, "teccode",
  script)`` -- so the interpreter tried to open
  ``<jobdir>/<jobdir>/teccode/<script>`` (path doubled), every job aborted at
  ``gather`` within seconds, and 50/50 jobs of a real batch died that way.
  ``run_one_job`` must record/run with an **absolute** jobdir.

* **Required-step failure mislabelled ``ok-vetted-out``.**  Job status was
  classified purely by "does a page exist", so a chain that *crashed* on a
  **required** step looked identical to a legitimate TEC ``flux_triage``
  veto.  The wrapper's own docstring promises the opposite ("no page" is
  never confused with "pipeline broke").  A required-step FAIL must be an
  ``error``.

These tests exercise ``run_one_job`` with a relative workdir and stubbed
product-resolution/staging (the chain steps are real subprocess calls into a
throwaway ``teccode/``), asserting:

1. a successful no-op chain produces an ``ok`` job with an ABSOLUTE jobdir;
   (with the path bug the step cannot find its own script and no page is
   written -- the job comes back without status ``ok``);
2. a failing required chain step is reported ``error`` (with the old
   classifier the same job is ``ok-vetted-out``).

Run:  .venv/bin/python tests/agent/testing/test_tec_chain_relworkdir_and_status.py
"""
from __future__ import annotations

import os
import sys
import tempfile

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(_REPO, "code"))

import tec_chain_wrapper as w  # noqa: E402

_TIC = "0000000000000123"
_FOLDER = "%s_p1_S14-86_2min" % _TIC


def _task(workdir_rel: str) -> dict:
    """A pool task dict for a relative workdir (as ``build_tasks`` would build)."""
    return {
        "uid": "123-1-S14-86", "tic16": _TIC, "planet": 1,
        "run_start": 14, "run_end": 86, "run_label": "14-86",
        "mode": "2min", "sectors": tuple(range(14, 87)),
        "folder": _FOLDER,
        "workdir": workdir_rel, "cache_dir": "cache",
        "xml_dirs": [], "fits_dirs": [], "lc_dirs": [],
        "local_only": True, "retries": 1, "timeout_s": 10.0,
        "req_timeout": 60.0, "opt_timeout": 30.0, "no_skyline": False,
    }


def _install_stub_job(root: str) -> None:
    """Create the staged jobdir (relative to ``root``) with a real teccode step.

    The single stubbed required chain step mimics ``gather``: on the PASS
    case it writes the TIC's page PNG into its CWD (where the chain writes
    pages); on the FAIL case it aborts non-zero.
    """
    jobdir = os.path.join(root, "runs", _FOLDER)
    tec = os.path.join(jobdir, "teccode")
    os.makedirs(tec, exist_ok=True)
    script = os.path.join(tec, "gather_tce_fromdvxml.py")
    with open(script, "w") as fh:
        fh.write(
            "import os, sys\n"
            "if os.environ.get('TEST_TEC_FAIL'):\n"
            "    print('boom: deliberate required-step failure'); sys.exit(3)\n"
            "open('tess_%s_p1.png', 'w').close()\n"
            "print('noop-gather-ok')\n" % _TIC
        )


def _run_job(tmp: str, fail: bool) -> dict:
    """Run ``run_one_job`` from CWD ``tmp`` with a relative workdir."""
    w.resolve_job_products = (  # type: ignore[assignment]
        lambda *a, **k: ({"dvr.xml": "cache/dvr.xml", "dvt.fits": "cache/dvt.fits"}, []))
    w.stage_job = lambda jobdir, tic, rs, re_, products: (  # type: ignore[assignment]
        os.path.join(jobdir, "teccode"), os.path.join(jobdir, "spoc-data"))
    orig_chain = w.CHAIN
    w.CHAIN = (("gather", ("gather_tce_fromdvxml.py",), True),)  # type: ignore[assignment]
    if fail:
        os.environ["TEST_TEC_FAIL"] = "1"
    else:
        os.environ.pop("TEST_TEC_FAIL", None)
    cwd0 = os.getcwd()
    try:
        os.chdir(tmp)
        try:
            return w.run_one_job(_task("runs"))
        finally:
            os.chdir(cwd0)
    finally:
        w.CHAIN = orig_chain
        os.environ.pop("TEST_TEC_FAIL", None)


def test_relative_workdir_produces_ok_job_with_absolute_jobdir() -> None:
    """A healthy chain step succeeds with a relative --workdir; jobdir is abs."""
    with tempfile.TemporaryDirectory(prefix="tecwrap_relwd_") as tmp:
        _install_stub_job(tmp)
        res = _run_job(tmp, fail=False)
    assert os.path.isabs(res["jobdir"]), (
        "run_one_job must record an absolute jobdir (got %r)" % res["jobdir"])
    assert res["steps"] and res["steps"][0]["status"] == "ok", (
        "the required chain step must succeed (relative workdir regression); "
        "steps=%r" % res["steps"])
    assert res.get("pages"), "the chain step's page must be collected: %r" % res
    assert res["status"] == "ok", (
        "a fully successful job must be 'ok'; got %r (reason=%r)"
        % (res["status"], res.get("reason")))


def test_failing_required_step_is_error_not_vetted_out() -> None:
    """A required-step FAIL must surface as 'error', never 'ok-vetted-out'."""
    with tempfile.TemporaryDirectory(prefix="tecwrap_relwd_") as tmp:
        _install_stub_job(tmp)
        res = _run_job(tmp, fail=True)
    assert res["status"] == "error", (
        "a required chain step that FAILED must be 'error'; got %r (reason=%r)"
        % (res["status"], res.get("reason")))
    assert "gather" in (res.get("reason") or ""), (
        "the reason must name the failed required step: %r" % res.get("reason"))


def main() -> None:
    tests = [
        test_relative_workdir_produces_ok_job_with_absolute_jobdir,
        test_failing_required_step_is_error_not_vetted_out,
    ]
    for t in tests:
        t()
        print("ok  %s" % t.__name__)
    print("\nPASS (%d tec-chain wrapper regression checks)" % len(tests))


if __name__ == "__main__":
    main()
