"""modshift_stats_csv.py -- machine-readable statistics for modshift pages.

Turns the per-run ``summary.json`` (as written by ``inhouse_page_wrapper.py``)
plus each page's ``*.stats.json`` into ONE CSV file with:

* a comment header (lines starting with ``#``) carrying the run timestamp,
  the git commit (versioning), a description of every column, and the
  fail thresholds (the reading that flags a statistic red on the page);
* ONE DATA ROW PER TCE (per job), carrying BOTH pages' statistics:

  - identity: ``tic`` (16-digit), ``planet`` (TCE planet number),
    ``sector_run``;
  - inputs: ``dvt_fits`` and ``dv_xml`` -- the FILE NAMES of the DV-TCE
    FITS and DV XML used as inputs for the job;
  - the 15 statistics shown at the TOP of the page (Pri, Sec, Ter, Pos,
    FA1, FA2, FRed, Pri-Ter, Pri-Pos, Sec-Ter, Sec-Pos, Odd-Evn, DMM,
    Shape, TAT) at full working precision, in the SAME order as the page,
    as two blocks: ``alt_<stat> ... alt_<stat>`` for the ``alt`` page and
    ``med_<stat> ... `` for the ``med`` page (a block left empty means
    that page was not produced);
  - ``failures``: the flagged (red) tests across BOTH pages, each token
    carrying its source page -- ``<test>-ALT`` / ``<test>-MED`` (e.g.
    ``TAT-ALT_TAT-MED`` when TAT failed on both pages, ``Sec-ALT`` when
    only the alt page failed) -- joined by underscores, in page order
    (ALT before MED for each test); ``PASS`` when nothing is flagged on
    either page (tests never flag on a page that was not produced).

The fail rules are mirrored from TEC (``code/modshift.cpp`` PLOT
L984-L1024) and identical to ``modshift_page._flags``; a consistency test
asserts the two agree on real runs (``tests/agent/testing/test_stats_csv.py``).

Usage
-----
1. Automatically: ``inhouse_page_wrapper.py`` writes ``modshift_stats.csv``
   into the batch workdir right after ``summary.json``.
2. Standalone (re-emit for an existing batch without re-running):

   ::

       python inhouse/modshift_stats_csv.py <workdir-or-summary.json> \
           [-o out.csv]

The CSV parses with any standard tool (e.g. ``pandas.read_csv(path,
comment="#")``); the header block above the column line is informational.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import os
import subprocess
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

__all__ = [
    "COLUMNS", "STAT_COLUMNS", "flagged", "rows_from_result",
    "write_stats_csv", "from_summary", "main",
]

# ---------------------------------------------------------------------------
#  Column specification
# ---------------------------------------------------------------------------
# (csv name, stats-JSON key, page label, description, fail rule or None)
# The first six identity/input columns are not statistics; only the
# STAT_COLUMNS entries exist in the per-page ``stats.json`` under "stats".
_IDENTITY_COLUMNS = (
    ("tic", "TIC ID, zero-padded to 16 digits"),
    ("planet", "TCE planet number (SPOC candidate number, 1-based)"),
    ("sector_run",
     "sector run label of the DV-TCE product (e.g. 14-86)"),
    ("dvt_fits",
     "DV-TCE FITS input file name(s) for the job; '_'-joined when the "
     "page used several per-sector files; empty when the job used the "
     "2-min LC fallback (see summary.json notes)"),
    ("dv_xml",
     "DV XML (seed ephemeris) input file name for the job"),
)

STAT_COLUMNS: Tuple[Dict[str, str], ...] = (
    {"name": "pri", "key": "sigpri", "page": "Pri",
     "desc": "primary-transit depth significance (sigma)",
     "rule": "pri/fred < fa1"},
    {"name": "sec", "key": "sigsec", "page": "Sec",
     "desc": "secondary-event significance (sigma)",
     "rule": "sec/fred > fa1"},
    {"name": "ter", "key": "sigter", "page": "Ter",
     "desc": "tertiary-event significance (sigma)",
     "rule": "ter/fred > fa1"},
    {"name": "pos", "key": "sigpos", "page": "Pos",
     "desc": "positive-peak (flux-bump) significance (sigma)",
     "rule": "pos/fred > fa1"},
    {"name": "fa1", "key": "sigfa1", "page": "FA1",
     "desc": "FA1 false-alarm threshold (sigma; ~20,000-transit trials)",
     "rule": None},
    {"name": "fa2", "key": "sigfa2", "page": "FA2",
     "desc": "FA2 false-alarm threshold (sigma; single-transit trials)",
     "rule": None},
    {"name": "fred", "key": "fred", "page": "FRed",
     "desc": "FRed: ratio of Gaussian to out-of-transit systematic noise",
     "rule": None},
    {"name": "pri_ter", "key": "sigpri_sigter", "page": "Pri-Ter",
     "desc": "pri - ter (primary vs tertiary magnitude)",
     "rule": "pri_ter < fa2"},
    {"name": "pri_pos", "key": "sigpri_sigpos", "page": "Pri-Pos",
     "desc": "pri - pos (primary vs positive-peak magnitude)",
     "rule": "pri_pos < fa2"},
    {"name": "sec_ter", "key": "sigsec_sigter", "page": "Sec-Ter",
     "desc": "sec - ter (secondary vs tertiary magnitude)",
     "rule": "sec_ter > fa2"},
    {"name": "sec_pos", "key": "sigsec_sigpos", "page": "Sec-Pos",
     "desc": "sec - pos (secondary vs positive-peak magnitude)",
     "rule": "sec_pos > fa2"},
    {"name": "odd_evn", "key": "sigoe", "page": "Odd-Evn",
     "desc": "odd/even transit-depth asymmetry (sigma)",
     "rule": "odd_evn > fa1"},
    {"name": "dmm", "key": "dmm", "page": "DMM",
     "desc": "per-transit depth mean/median ratio (1 = consistent)",
     "rule": "dmm > 1.5"},
    {"name": "shape", "key": "shape", "page": "Shape",
     "desc": "convolved-depth curve asymmetry about 0 (0.5 = balanced)",
     "rule": "shape > 0.3"},
    {"name": "tat", "key": "siglr", "page": "TAT",
     "desc": "left/right (ingress/egress) depth asymmetry (sigma)",
     "rule": "tat > fa1"},
)

# Page variants (both land on the SAME row, as their own column blocks).
VARIANTS: Tuple[str, ...] = ("alt", "med")

# Full CSV column order: identity, then ONE 15-column block per variant
# (alt_* then med_*, in page order), then the single failures column.
COLUMNS: Tuple[str, ...] = (
    tuple(name for name, _ in _IDENTITY_COLUMNS)
    + tuple("%s_%s" % (v, spec["name"]) for v in VARIANTS
            for spec in STAT_COLUMNS)
    + ("failures",)
)

_FAILURES_NONE = "PASS"


# ---------------------------------------------------------------------------
#  Fail-threshold rules (mirrored from TEC)
# ---------------------------------------------------------------------------
def flagged(v: Mapping[str, float], dmm_max: float = 1.5,
            shape_max: float = 0.3) -> List[str]:
    """Names of the flagged tests, in page order, for one page's stats.

    Parameters
    ----------
    v : mapping
        Mapped by CSV column name (see ``STAT_COLUMNS``); must contain
        the 15 top-of-page statistics (``pri``, ``sec``, ..., ``tat``).
    dmm_max : float
        DMM red-flag threshold (``dmm > dmm_max`` flags).  The page's own
        config (``stats.flag_dmm_max``) when the driver embedded one --
        the parity default is 1.5.
    shape_max : float
        Shape red-flag threshold (``shape > shape_max`` flags).  The
        page's own config (``stats.flag_shape_max``) when the driver
        embedded one -- the parity default is 0.3.

    Returns
    -------
    list of str
        The page names (``Pri``, ``Sec``, ``Ter``, ``Pos``, ``Pri-Ter``,
        ``Pri-Pos``, ``Sec-Ter``, ``Sec-Pos``, ``Odd-Evn``, ``DMM``,
        ``Shape``, ``TAT``) whose red-flag condition holds.  FA1/FA2/FRed
        are reference thresholds and are never flagged.
    """
    fa1 = float(v["fa1"])
    fa2 = float(v["fa2"])
    fred = float(v["fred"]) or 1e-9      # same zero-guard as the page render
    checks = (
        ("Pri",     v["pri"] / fred < fa1),
        ("Sec",     v["sec"] / fred > fa1),
        ("Ter",     v["ter"] / fred > fa1),
        ("Pos",     v["pos"] / fred > fa1),
        ("Pri-Ter", v["pri_ter"] < fa2),
        ("Pri-Pos", v["pri_pos"] < fa2),
        ("Sec-Ter", v["sec_ter"] > fa2),
        ("Sec-Pos", v["sec_pos"] > fa2),
        ("Odd-Evn", v["odd_evn"] > fa1),
        ("DMM",     v["dmm"] > dmm_max),
        ("Shape",   v["shape"] > shape_max),
        ("TAT",     v["tat"] > fa1),
    )
    return [name for name, bad in checks if bad]


# ---------------------------------------------------------------------------
#  Row building
# ---------------------------------------------------------------------------
def _fmt(value: float) -> str:
    """Full working precision (%.10g -- ~float64 exact for these magnitudes)."""
    return "%.10g" % value


def _dvt_names(result: Mapping[str, Any]) -> str:
    """DV-TCE FITS file name(s) for a job, from its result dict."""
    if result.get("dvt"):
        return str(result["dvt"]["name"])
    detail = result.get("fits_detail") or {}
    names = [os.path.basename(detail[s]["path"])
             for s in sorted(detail, key=lambda s: int(s))]
    return "_".join(names)                  # '_' avoids quoting inside CSV


def rows_from_result(result: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Build the ONE CSV row for one job (both page variants on it).

    Parameters
    ----------
    result : dict
        A ``run_one_page`` result dict (see ``inhouse_page_wrapper.py``);
        needs ``tic``, ``planet``, ``run``, ``stats`` (map of detrend ->
        stats-JSON path for ``alt``/``med``), ``seed_xml``, and the
        DVT/FITS bookkeeping.

    Returns
    -------
    list of dict
        A single row keyed by ``COLUMNS`` (values pre-formatted).  A
        variant whose ``*.stats.json`` is absent contributes empty-string
        statistic columns.  If NO variant page exists (a job that failed
        before any page), no row is returned.

    Notes
    -----
    ``failures``: one token per flagged test per page it failed on,
    ``<page-name>-<ALT|MED>``, in page order (ALT before MED for each
    test); ``PASS`` when nothing is flagged on either page.
    """
    stats_paths = result.get("stats") or {}
    if not any(stats_paths.get(v) and os.path.exists(stats_paths[v])
               for v in VARIANTS):
        return []
    dv_xml = (os.path.basename(result["seed_xml"])
              if result.get("seed_xml") else "")
    row: Dict[str, Any] = {
        "tic": str(int(result["tic"])).zfill(16),
        "planet": int(result["planet"]),
        "sector_run": str(result.get("run", "")),
        "dvt_fits": _dvt_names(result),
        "dv_xml": dv_xml,
    }
    flags_per_variant: Dict[str, List[str]] = {}
    for v in VARIANTS:
        path = stats_paths.get(v)
        if path and os.path.exists(path):
            with open(path) as fh:
                doc = json.load(fh)
            s = doc["stats"]
            vmap = {spec["name"]: float(s[spec["key"]])
                    for spec in STAT_COLUMNS}
            for spec in STAT_COLUMNS:
                row["%s_%s" % (v, spec["name"])] = _fmt(vmap[spec["name"]])
            # flag thresholds: the page's own config when the driver embedded
            # one (stats.flag_dmm_max / stats.flag_shape_max); parity defaults
            # otherwise (identical to the built-in rules).
            pst = (doc.get("config") or {}).get("stats") or {}
            flags_per_variant[v] = set(flagged(
                vmap,
                dmm_max=float(pst.get("flag_dmm_max", 1.5)),
                shape_max=float(pst.get("flag_shape_max", 0.3))))
        else:
            for spec in STAT_COLUMNS:
                row["%s_%s" % (v, spec["name"])] = ""
            flags_per_variant[v] = set()
    # one token per (flagged test, page it failed on); page order,
    # ALT before MED for each test (e.g. TAT-ALT_TAT-MED)
    tokens: List[str] = []
    for spec in STAT_COLUMNS:
        if not spec["rule"]:
            continue                       # FA1/FA2/FRed never flag
        for v in VARIANTS:
            if spec["page"] in flags_per_variant[v]:
                tokens.append("%s-%s" % (spec["page"], v.upper()))
    row["failures"] = "_".join(tokens) if tokens else _FAILURES_NONE
    return [row]


# ---------------------------------------------------------------------------
#  Header + writer
# ---------------------------------------------------------------------------
def _git_version() -> Dict[str, str]:
    """Repo version info (commit / branch / dirty); 'unknown' off-grid.

    ``dirty`` counts uncommitted changes to TRACKED files only
    (``--untracked-files=no``): stray untracked/scratch files do not
    mark the run as dirty.
    """
    out = {"commit": "unknown", "branch": "unknown", "dirty": "unknown"}
    try:
        def _sh(*cmd: str) -> str:
            p = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=10, check=False)
            return p.stdout.strip()

        if _sh("git", "rev-parse", "--show-toplevel"):
            out["commit"] = _sh("git", "rev-parse", "HEAD") or "unknown"
            out["branch"] = _sh("git", "rev-parse", "--abbrev-ref",
                                "HEAD") or "unknown"
            out["dirty"] = "yes" if _sh(
                "git", "status", "--porcelain", "--untracked-files=no") \
                else "no"
    except (OSError, subprocess.SubprocessError):
        pass
    return out


def build_header(results: Sequence[Mapping[str, Any]],
                 n_rows: int,
                 extra_header: Sequence[str] = ()) -> str:
    """The ``#``-comment header block (timestamp, git version, column and
    threshold documentation).

    Parameters
    ----------
    results : sequence of dict
        The job result dicts (used only to count jobs/pages covered).
    n_rows : int
        Number of data rows about to be written.
    extra_header : sequence of str, optional
        Extra ``#``-comment lines inserted after the generator line
        (e.g. batch-driver provenance/regenerate instructions).  Each
        element is written verbatim.
    """
    ts = datetime.datetime.now(datetime.timezone.utc) \
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    git = _git_version()
    n_jobs_line = ("# n_jobs            : %d job(s) -> %d row(s)"
                   % (len(list(results)), n_rows))
    failures_line = ("#   %-9s : flagged tests across both pages; each token "
                     "names its source page, '<test>-<ALT|MED>' (e.g. "
                     "'TAT-ALT_TAT-MED' failed on both, 'Sec-ALT' only on "
                     "the alt page); '%s' when nothing is flagged on either "
                     "page"
                     % ("failures", _FAILURES_NONE))
    lines: List[str] = [
        "# ======================================================================",
        "# TESS-ExoClass in-house pipeline -- model-shift page statistics",
        "# One row per TCE: BOTH pages' statistics on the same row (one",
        "# 15-column block per page variant, alt_ then med_, page order).",
        "# ======================================================================",
        "# run_timestamp_utc : %s" % ts,
        "# git_commit        : %s" % git["commit"],
        "# git_branch        : %s" % git["branch"],
        "# git_dirty         : %s (tracked changes only; untracked files ignored)" % git["dirty"],
        "# engine            : in-house TEC modshift port (inhouse/modshift_page.py)",
        "# generator         : inhouse/modshift_stats_csv.py",
        "# project           : results generated by TESS-TEC-modshift-fast-py "
        "(https://github.com/migmartinho/TESS-TEC-modshift-fast-py)",
        "# author            : Miguel Martinho (miguel.martinho@nasa.gov)",
        "# port_of           : Port of TESS-ExoClass (TEC)'s modshift pipeline "
        "developed by Christopher Burke",
    ]
    lines += [ln for ln in extra_header if ln]
    lines += [
        n_jobs_line,
        "#",
        "# Identity / input columns:",
    ]
    for name, desc in _IDENTITY_COLUMNS:
        lines.append("#   %-10s : %s" % (name, desc))
    lines += [
        "#",
        "# Statistic columns -- ONE 15-column block per page variant, in",
        "# the SAME ORDER as the top-of-page table; values at full precision:",
        "#   alt_<stat> : value on the _alt page (as-delivered DV-TCE flux)",
        "#   med_<stat> : value on the _med page (median-conditioned flux)",
        "#   (a variant block left empty means that page was not produced)",
        "#",
        "# Statistic definitions (identical for the alt_ and med_ blocks):",
    ]
    for spec in STAT_COLUMNS:
        lines.append("#   %-10s <%s>  %s" % (spec["name"], spec["page"], spec["desc"]))
    lines += [
        failures_line,
        "#",
        "# Fail thresholds -- the reading that flags a statistic (red cell",
        "# on the page; apply to both the alt_ and the med_ blocks); rules",
        "# mirrored from TEC (modshift.cpp PLOT L984-1024):",
    ]
    for spec in STAT_COLUMNS:
        if spec["rule"]:
            lines.append("#   %-10s flagged when %s" % (spec["name"], spec["rule"]))
    lines += [
        "#   fa1/fa2/fred are reference thresholds only -- never flagged",
    ]
    return "\n".join(lines) + "\n"


def write_stats_csv(results: Sequence[Mapping[str, Any]],
                    out_csv: str,
                    extra_header: Sequence[str] = ()) -> Tuple[str, int]:
    """Write the statistics CSV to ``out_csv`` (header + one row per TCE).

    Parameters
    ----------
    results : sequence of dict
        ``run_one_page`` result dicts (jobs without a usable
        ``*.stats.json`` simply contribute no rows).
    out_csv : str
        Destination path (parent directories are created if missing).
    extra_header : sequence of str, optional
        Extra ``#``-comment header lines (see :func:`build_header`).

    Returns
    -------
    (str, int)
        ``(out_csv, n_data_rows)``.
    """
    rows: List[Dict[str, Any]] = []
    seen: set = set()
    for result in results:
        for row in rows_from_result(result):
            key = (row["tic"], row["sector_run"], row["planet"])
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    rows.sort(key=lambda r: (r["tic"], r["sector_run"], r["planet"]))

    parent = os.path.dirname(os.path.abspath(out_csv))
    os.makedirs(parent, exist_ok=True)
    with open(out_csv, "w", newline="") as fh:
        fh.write(build_header(results, len(rows), extra_header))
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow([row[c] for c in COLUMNS])
    return out_csv, len(rows)


def from_summary(summary_json: str, out_csv: str) -> Tuple[str, int]:
    """Re-emit the CSV for an EXISTING batch from its ``summary.json``.

    Parameters
    ----------
    summary_json : str
        Path of the batch ``summary.json`` (``inhouse_page_wrapper.py`` output).
    out_csv : str
        Destination CSV path.

    Returns
    -------
    (str, int)
        ``(out_csv, n_data_rows)``.
    """
    with open(summary_json) as fh:
        doc = json.load(fh)
    return write_stats_csv(doc.get("results") or [], out_csv)


# ---------------------------------------------------------------------------
#  CLI
# ---------------------------------------------------------------------------
def main(argv: Optional[Sequence[str]] = None) -> int:
    """Command-line entry point.

    Parameters
    ----------
    argv : sequence of str or None
        Arguments (defaults to ``sys.argv[1:]``).

    Returns
    -------
    int
        0 on success, 2 on bad input.
    """
    ap = argparse.ArgumentParser(
        description="Write the modshift page statistics CSV "
                    "(modshift_stats.csv) for a run, from its summary.json.")
    ap.add_argument("workdir_or_summary",
                    help="batch workdir (containing summary.json) or the "
                         "summary.json path itself")
    ap.add_argument("-o", "--out", default=None,
                    help="output CSV path (default: <workdir>/modshift_stats.csv)")
    args = ap.parse_args(argv)

    src = args.workdir_or_summary
    if os.path.isdir(src):
        summary = os.path.join(src, "summary.json")
    else:
        summary = src
    if not os.path.exists(summary):
        print("error: no summary.json at %s" % summary)
        return 2
    out = args.out or os.path.join(
        src if os.path.isdir(src) else os.path.dirname(summary) or ".",
        "modshift_stats.csv")
    path, n_rows = from_summary(summary, out)
    print("wrote %d statistic row(s) -> %s" % (n_rows, path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
