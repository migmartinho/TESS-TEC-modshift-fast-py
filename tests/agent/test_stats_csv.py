#!/usr/bin/env python3
"""Regression test for the modshift statistics CSV (add-stats-csv-output).

Checks, without rendering any pages:
  1. the fail-threshold rules in ``modshift_stats_csv.flagged`` reproduce
     the engine's own per-page ``flags`` on every stats.json of a real
     production batch (independent implementation, real data);
  2. the rules match the documented TEC conditions (boundary cases:
     fred=0 zero-guard, strict `<`/`>` at fa1/fa2/1.5/0.3, page order);
  3. ``write_stats_csv`` produces a parsable CSV with the full column set,
     correct identity/input columns, full-precision values, and the
     underscore-joined ``failures`` column (``PASS`` when clean);
  4. edge behavior: jobs without stats contribute no rows, duplicate
     results are de-duplicated, and the documented header lines are
     present (timestamp / git commit / column docs / thresholds).

Run:  .venv/bin/python tests/agent/test_stats_csv.py
"""
from __future__ import annotations

import csv
import glob
import json
import os
import sys
import tempfile

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(_REPO, "inhouse"))

import modshift_stats_csv as msc  # noqa: E402

# A real production batch with 15 ok jobs (30 pages).
BATCH = os.path.join(_REPO, "runs", "inhouse_15tce_2026-10-25_ticksfix")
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


def _synth_result(outdir: str, stats_doc: dict) -> dict:
    """One ok job result pointing at a written stats.json (alt only)."""
    with open(os.path.join(outdir, "alt.stats.json"), "w") as fh:
        json.dump(stats_doc, fh)
    return {"tic": "64214215", "planet": 1, "run": "14-86",
            "status": "ok",
            "stats": {"alt": os.path.join(outdir, "alt.stats.json")},
            "seed_xml": "/some/dir/tess_xxx-0064214215-00123_dvr.xml",
            "dvt": {"name": "tess_xxx-0064214215-00123_dvt.fits"}}


def test_write_stats_csv_structure() -> None:
    tmp = tempfile.mkdtemp(prefix="statcsv_test_")
    batch_glob = glob.glob(os.path.join(BATCH, "*", "*.stats.json"))
    doc = json.load(open(batch_glob[0]))
    rows1 = msc.rows_from_result(_synth_result(tmp, doc))
    assert len(rows1) == 1
    row = rows1[0]
    # identity columns
    assert row["tic"] == "0000000064214215"
    assert row["planet"] == 1 and row["sector_run"] == "14-86"
    assert row["detrend"] == "alt"
    assert row["dv_xml"] == "tess_xxx-0064214215-00123_dvr.xml"
    assert row["dvt_fits"] == "tess_xxx-0064214215-00123_dvt.fits"
    # value fidelity vs the engine JSON
    for spec in msc.STAT_COLUMNS:
        expect = doc["stats"][spec["key"]]
        got = float(row[spec["name"]])
        scale = max(abs(expect), 1e-300)
        assert abs(got - expect) / scale < 1e-8, spec["name"]
    # failures column: underscore-joined, PASS when clean
    engine_flags = [k for k, v in doc["flags"].items() if v]
    assert row["failures"] == ("_".join(engine_flags) or "PASS")

    # error job (no stats) contributes no rows; duplicates collapse
    out_csv = os.path.join(tmp, "modshift_stats.csv")
    path, n = msc.write_stats_csv(
        [{"tic": "1", "planet": 9, "run": "75", "stats": {}, "seed_xml": None,
          "dvt": None},
         _synth_result(tmp, doc),
         _synth_result(tmp, doc)],          # duplicate -> still one row
        out_csv)
    assert n == 1, n

    header = open(path).read().splitlines()
    comment = [ln for ln in header if ln.startswith("#")]
    text = "\n".join(comment)
    for needle in ("run_timestamp_utc", "git_commit", "run_timestamp",
                   "pri", "tat", "failures", "dvt_fits", "dv_xml",
                   "flagged when"):
        assert needle in text, "header missing %r" % needle
    body = [r for r in csv.reader(open(path)) if r and not r[0].startswith("#")]
    assert body[0] == list(msc.COLUMNS)
    assert len(body) == 2                       # header + 1 data row
    assert len(body[1]) == len(msc.COLUMNS)
    print("ok  write_stats_csv structure (columns, fidelity, dedupe, header)")


def main() -> int:
    test_flagged_matches_engine_flags_on_real_batch()
    test_flagged_rules_and_boundaries()
    test_write_stats_csv_structure()
    print("\nALL STATS-CSV TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
