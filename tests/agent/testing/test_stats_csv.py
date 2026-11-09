#!/usr/bin/env python3
"""Regression test for the modshift statistics CSV (one row per TCE).

Checks, without rendering any pages:
  1. the fail-threshold rules in ``modshift_stats_csv.flagged`` reproduce
     the engine's own per-page ``flags`` on every stats.json of a real
     production batch (independent implementation, real data);
  2. the rules match the documented TEC conditions (boundary cases:
     fred=0 zero-guard, strict `<`/`>` at fa1/fa2/1.5/0.3, page order);
  3. ``write_stats_csv`` produces ONE row per TCE with both page
     variants' 15-statistics blocks (``alt_*`` / ``med_*``, page order),
     per-variant ``*_failures`` columns (underscore-joined, ``PASS``
     when clean, empty when the page is absent), full-precision values,
     the documented header lines (timestamp / git commit / column docs /
     thresholds), and de-duplication of identical jobs.

Run:  .venv/bin/python tests/agent/testing/test_stats_csv.py
"""
from __future__ import annotations

import csv
import glob
import json
import os
import sys
import tempfile

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(_REPO, "inhouse"))

import modshift_stats_csv as msc  # noqa: E402

# A real production batch with 15 ok jobs (30 pages).
BATCH = os.path.join(_REPO, "runs", "archive", "inhouse_15tce_2026-10-25_ticksfix")
SUMMARY = os.path.join(BATCH, "summary.json")


def _full_v(doc: dict) -> dict[str, float]:
    """Map a stats.json doc to the csv-column-name -> value mapping."""
    s = doc["stats"]
    return {spec["name"]: float(s[spec["key"]]) for spec in msc.STAT_COLUMNS}


def test_flagged_matches_engine_flags_on_real_batch() -> None:
    paths = sorted(glob.glob(os.path.join(BATCH, "*", "*.stats.json")))
    assert len(paths) >= 30, "expected the 15-job batch (30 pages) present"
    n_flagged_pages = 0
    for path in paths:
        with open(path) as fh:
            doc = json.load(fh)
        mine = msc.flagged(_full_v(doc))
        # the engine's recorded flags (modshift_page._flags at render time)
        engine = [k for k, v in doc["flags"].items() if v]
        assert mine == engine, (
            "flag rules diverge from the engine on %s\n mine  = %r\n engine= %r"
            % (path, mine, engine))
        n_flagged_pages += 1 if mine else 0
    print("ok  flagged() == engine flags on %d pages (%d flagged)"
          % (len(paths), n_flagged_pages))


def test_flagged_rules_and_boundaries() -> None:
    base = {"pri": 1.0, "sec": 10.0, "ter": 1.0, "pos": 1.0,
            "fa1": 5.0, "fa2": 2.0, "fred": 0.5,
            "pri_ter": 100.0, "pri_pos": 100.0,
            "sec_ter": 1.0, "sec_pos": 1.0,
            "odd_evn": 1.0, "dmm": 1.0, "shape": 0.1, "tat": 1.0}
    # Pri: 1/0.5 = 2 < 5 -> flagged; Sec: 10/0.5 = 20 > 5 -> flagged
    assert msc.flagged(base) == ["Pri", "Sec"]

    b = dict(base)
    b.update({"pri": 25.0, "sec": 2.5, "ter": 2.4, "pos": 2.4,    # /fred all <= fa1
              "pri_ter": 24.4, "pri_pos": 24.4,                    # > fa2
              "odd_evn": 4.9, "tat": 4.9,                          # < fa1
              "sec_ter": 2.0})                                     # == fa2 -> no
    assert msc.flagged(b) == [], "clean case must flag nothing (strict bounds)"

    b = dict(base)
    b.update({"pri": 25.0, "sec": 2.5, "ter": 2.4, "pos": 2.4,
              "pri_ter": 1.9, "pri_pos": 2.0,                     # <2 vs ==2
              "odd_evn": 5.0, "tat": 5.0,                         # == fa1 -> no
              "dmm": 1.5, "shape": 0.3})                          # == -> no
    assert msc.flagged(b) == ["Pri-Ter"], "strict < only at fa2 boundary"

    # fred = 0: zero-guard must not crash and behaves like the page render
    # (0/eps -> 0, nonzero/eps -> huge); dmm/shape just above threshold.
    b = {"pri": 0.0, "sec": 0.0, "ter": 0.0, "pos": 0.0,
         "fa1": 5.0, "fa2": 2.0, "fred": 0.0,
         "pri_ter": 0.0, "pri_pos": 0.0, "sec_ter": 0.0, "sec_pos": 0.0,
         "odd_evn": 0.0, "dmm": 1.51, "shape": 0.31, "tat": 0.0}
    assert msc.flagged(b) == ["Pri", "Pri-Ter", "Pri-Pos", "DMM", "Shape"]

    # page order when several tests flag at once
    b = {"pri": 1.0, "sec": 20.0, "ter": 20.0, "pos": 20.0,
         "fa1": 5.0, "fa2": 2.0, "fred": 0.5,
         "pri_ter": 1.0, "pri_pos": 1.0, "sec_ter": 3.0, "sec_pos": 3.0,
         "odd_evn": 9.0, "dmm": 2.0, "shape": 0.9, "tat": 9.0}
    assert msc.flagged(b) == [
        "Pri", "Sec", "Ter", "Pos", "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos",
        "Odd-Evn", "DMM", "Shape", "TAT"], "all twelve, page order"
    print("ok  flagged() rules + boundaries")


def test_write_stats_csv_structure() -> None:
    tmp = tempfile.mkdtemp(prefix="statcsv_test_")
    batch_glob = glob.glob(os.path.join(BATCH, "*", "*.stats.json"))
    with open(batch_glob[0]) as fh:
        doc = json.load(fh)

    # job A: BOTH page variants present (same stats in both) -> both blocks
    # populated with identical values and identical failures
    for v in ("alt", "med"):
        with open(os.path.join(tmp, v + ".stats.json"), "w") as fh:
            json.dump(doc, fh)
    job_a = {"tic": "64214215", "planet": 1, "run": "14-86", "status": "ok",
             "stats": {v: os.path.join(tmp, v + ".stats.json")
                       for v in ("alt", "med")},
             "seed_xml": "/some/dir/tess_xxx-0064214215-00123_dvr.xml",
             "dvt": {"name": "tess_xxx-0064214215-00123_dvt.fits"}}
    # job B: only the alt page produced -> the med block must be EMPTY
    job_b = {"tic": "1", "planet": 9, "run": "75", "status": "ok",
             "stats": {"alt": os.path.join(tmp, "alt.stats.json")},
             "seed_xml": "/some/dir/tess_yyy_dvr.xml", "dvt": None}

    def _vmap(d: dict) -> dict:
        return {spec["name"]: d["stats"][spec["key"]]
                for spec in msc.STAT_COLUMNS}

    assert len(msc.COLUMNS) == 5 + 2 * len(msc.STAT_COLUMNS) + 1

    def _flags_of(d: dict) -> list[str]:
        return msc.flagged(_vmap(d))

    def _tokens(names: list[str], variants: list[str]) -> str:
        toks = ["%s-%s" % (name, vv) for name in names for vv in variants]
        return "_".join(toks) if toks else "PASS"

    rows = msc.rows_from_result(job_a)
    assert len(rows) == 1                       # ONE row per TCE now
    row = rows[0]
    # identity / input columns
    assert row["tic"] == "0000000064214215"
    assert row["planet"] == 1 and row["sector_run"] == "14-86"
    assert row["dvt_fits"] == "tess_xxx-0064214215-00123_dvt.fits"
    assert row["dv_xml"] == "tess_xxx-0064214215-00123_dvr.xml"
    # both blocks populated; values faithful
    for v in ("alt", "med"):
        for spec in msc.STAT_COLUMNS:
            expect = doc["stats"][spec["key"]]
            got = float(row["%s_%s" % (v, spec["name"])])
            assert abs(got - expect) / max(abs(expect), 1e-300) < 1e-8
    # single failures column; SAME flags on both pages -> ...-ALT_-MED
    assert row["failures"] == _tokens(_flags_of(doc), ["ALT", "MED"])

    row_b = msc.rows_from_result(job_b)[0]
    for spec in msc.STAT_COLUMNS:
        assert row_b["alt_%s" % spec["name"]] != ""
        assert row_b["med_%s" % spec["name"]] == ""
    # alt page only -> only *-ALT tokens, no *-MED
    assert row_b["failures"] == _tokens(_flags_of(doc), ["ALT"])
    assert "-MED" not in row_b["failures"].replace("PASS", "")

    # job with no stats at all contributes no row; duplicates collapse
    job_err = {"tic": "2", "planet": 3, "run": "75", "stats": {},
               "seed_xml": None, "dvt": None}
    out_csv = os.path.join(tmp, "modshift_stats.csv")
    path, n = msc.write_stats_csv([job_a, job_b, job_err, job_a], out_csv)
    assert n == 2, n

    header = open(path).read().splitlines()
    comment = [ln for ln in header if ln.startswith("#")]
    text = "\n".join(comment)
    for needle in ("run_timestamp_utc", "git_commit", "alt_<stat>",
                   "med_<stat>", "TAT-ALT_TAT-MED", "failures",
                   "dvt_fits", "dv_xml", "SAME ORDER as the top-of-page table",
                   "flagged when"):
        assert needle in text, "header missing %r" % needle
    body = [r for r in csv.reader(open(path))
            if r and not r[0].startswith("#")]
    assert body[0] == list(msc.COLUMNS)
    assert len(body) == 3                      # column line + 2 TCE rows
    assert all(len(r) == len(msc.COLUMNS) for r in body[1:])
    print("ok  write_stats_csv structure "
          "(one row per TCE, alt/med blocks, fidelity, dedupe, header)")


def test_git_dirty_tracked_only() -> None:
    """git_dirty: untracked files must NOT count; tracked changes must."""
    import subprocess as sp
    tmp = tempfile.mkdtemp(prefix="gitdirty_test_")
    cwd = os.getcwd()
    try:
        sp.run(["git", "init", "-q", tmp], check=True)
        sp.run(["git", "-C", tmp, "config", "user.email", "t@t"], check=True)
        sp.run(["git", "-C", tmp, "config", "user.name", "t"], check=True)
        with open(os.path.join(tmp, "tracked.txt"), "w") as fh:
            fh.write("1\n")
        sp.run(["git", "-C", tmp, "add", "tracked.txt"], check=True)
        sp.run(["git", "-C", tmp, "commit", "-q", "-m", "c"], check=True)

        os.chdir(tmp)
        assert msc._git_version()["dirty"] == "no", "clean commit must be no"
        # an untracked scratch file must NOT flip it
        with open(os.path.join(tmp, "scratch.txt"), "w") as fh:
            fh.write("x\n")
        assert msc._git_version()["dirty"] == "no", \
            "untracked files must be ignored"
        # a tracked change must flip it
        with open(os.path.join(tmp, "tracked.txt"), "a") as fh:
            fh.write("2\n")
        assert msc._git_version()["dirty"] == "yes", \
            "tracked changes must count"
    finally:
        os.chdir(cwd)
    print("ok  git_dirty counts tracked changes only (untracked ignored)")


def main() -> int:
    test_flagged_matches_engine_flags_on_real_batch()
    test_flagged_rules_and_boundaries()
    test_write_stats_csv_structure()
    test_git_dirty_tracked_only()
    print("\nALL STATS-CSV TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
