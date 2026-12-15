#!/usr/bin/env python3
"""Offline checks for ``inhouse/prefetch_products.py`` (no network, no MAST).

Covers only the pure / deterministic surface: CSV -> product-unit mapping
(dedup by TIC+run), run-range parsing, the XML->DVT name pairing, and the
on-disk "already present" layout the batch reads.  The MAST resolution and
download paths are exercised by the tool's ``--list-missing`` dry run and by
the F26 downloader's own coverage; those need a live portal and are out of
scope here.

Runs as a plain script (repo style)::

    python tests/agent/prefetch/test_prefetch_offline.py
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Import the tool as a top-level module (it inserts its own dir for tec_products).
sys.path.insert(0, os.path.join(ROOT, "inhouse"))
import prefetch_products as pp  # noqa: E402


def _check(label: str, cond: bool) -> None:
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        raise SystemExit(f"assertion failed: {label}")


def test_parse_run() -> None:
    _check("run '14-86' -> (14, 86)", pp._parse_run("14-86") == (14, 86))
    _check("run 'S75' single sector -> (75, 75)", pp._parse_run("S75") == (75, 75))
    _check("run ' 75 ' tolerant of space -> (75, 75)", pp._parse_run(" 75 ") == (75, 75))
    _check("run 'abc' -> None", pp._parse_run("abc") is None)
    _check("run '' -> None", pp._parse_run("") is None)
    _check("run reversed '86-14' -> None", pp._parse_run("86-14") is None)


def test_load_units_dedup() -> None:
    with tempfile.TemporaryDirectory() as td:
        csv_path = os.path.join(td, "t.csv")
        # 3 jobs: two planets of TIC A (same run) + one of TIC B (same run).
        with open(csv_path, "w") as fh:
            fh.write("uid,target_id,sector_run,mode\n")
            fh.write("A-1-S14-86,164558072,14-86,2min\n")
            fh.write("A-2-S14-86,164558072,14-86,2min\n")
            fh.write("B-1-S14-86,237097068,14-86,2min\n")
        units, n_rows = pp.load_units(csv_path)
        _check("rows counted = 3", n_rows == 3)
        _check("distinct (TIC,run) units = 2", len(units) == 2)
        tics = sorted(u["tic16"] for u in units)
        _check("unit TICs 16-zero-padded",
               tics == ["0000000164558072", "0000000237097068"])
        # both planets of A fold into one unit with n_jobs == 2
        a = next(u for u in units if u["tic16"] == "0000000164558072")
        _check("A n_jobs == 2 (two planets -> one unit)", int(a["n_jobs"]) == 2)
        _check("family defaulted to 2min", a["family"] == "2min")


def test_family_map() -> None:
    _check("mode '2min' -> 2min", pp._family_of_mode("2min") == "2min")
    _check("mode 'FFI' -> ffi (case-insensitive)", pp._family_of_mode("FFI") == "ffi")
    _check("mode missing -> 2min default", pp._family_of_mode("") == "2min")
    _check("mode garbage -> 2min default", pp._family_of_mode("x") == "2min")


def test_dvt_name_pairing() -> None:
    import tec_products as tp
    xml = "tess2019199201929-s0014-s0086-0000000164558072-00971_dvr.xml"
    dvt = tp.run_dvt_name(xml)
    _check("DVT is the paired name", 
           dvt == "tess2019199201929-s0014-s0086-0000000164558072-00971_dvt.fits")
    _check("no-dvnum name -> None", tp.run_dvt_name("no_dvnum_here.fits") is None)


def test_mark_present_layout() -> None:
    with tempfile.TemporaryDirectory() as cache:
        import tec_products as tp
        tic16 = "0000000164558072"
        xml_name = "tess2019199201929-s0014-s0086-%s-00971_dvr.xml" % tic16
        dvt_name = tp.run_dvt_name(xml_name) or ("x_%s_dvt.fits" % tic16)
        plan = pp.UnitPlan(tic16=tic16, run_start=14, run_end=86,
                           family="2min", xml_name=xml_name, dvt_name=dvt_name)
        # (1) nothing on disk -> both missing
        pp.mark_present(plan, cache, [])
        _check("empty cache -> xml missing", plan.xml_present is False)
        _check("empty cache -> dvt missing", plan.dvt_present is False)

        # (2) place the XML FLAT under cache root + the DVT under tess_phot_<tic>
        os.makedirs(os.path.join(cache, "tess_phot_%s" % tic16), exist_ok=True)
        with open(os.path.join(cache, xml_name), "w") as fh:
            fh.write("xml")
        with open(os.path.join(cache, "tess_phot_%s" % tic16, dvt_name), "w") as fh:
            fh.write("dvt")
        pp.mark_present(plan, cache, [])
        _check("flat XML under cache -> present", plan.xml_present is True)
        _check("DVT under tess_phot_<tic> -> present", plan.dvt_present is True)

        # (3) DVT in a --local-dir is also honoured
        with tempfile.TemporaryDirectory() as local:
            p = pp.UnitPlan(tic16=tic16, run_start=14, run_end=86, family="2min",
                            xml_name=xml_name, dvt_name=dvt_name)
            os.makedirs(local, exist_ok=True)
            with open(os.path.join(local, dvt_name), "w") as fh:
                fh.write("dvt")
            pp.mark_present(p, "/nonexistent_cache_root_xyz", [local])
            _check("DVT in --local-dirs -> present", p.dvt_present is True)


def main() -> None:
    # The tool imports tec_products (which imports requests/astroquery lazily);
    # keep any stray stdout quiet.
    for fn in (test_parse_run, test_load_units_dedup, test_family_map,
               test_dvt_name_pairing, test_mark_present_layout):
        fn()
    print("ALL OFFLINE PREFETCH CHECKS PASSED")


if __name__ == "__main__":
    with contextlib.redirect_stdout(io.StringIO()) as _q:
        try:
            main()
        finally:
            out = _q.getvalue()
    # print our own PASS lines (they were captured above), suppress stray ones
    sys.stdout.write(out)
    for line in out.splitlines():
        if line.startswith("PASS ") or line.startswith("FAIL "):
            pass
