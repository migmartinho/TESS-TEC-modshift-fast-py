#!/usr/bin/env python
"""Run-layout + human-readable run report (feedback 2026-11-24).

Locks the two owner-feedback items implemented in
``inhouse/inhouse_page_wrapper.py`` + ``inhouse/modshift_run_report.py``:

1. LAYOUT -- per-target job folders live one level deep under the run's
   ``targets/`` subfolder (``<workdir>/targets/<tic16>_S<run>_<mode>/``),
   so the run-level artifacts (summary.json / summary.md / run.config.yaml
   / modshift_stats.csv) sit unambiguously at the workdir root.
2. REPORT -- the batch writes a human-readable companion ``summary.md``
   next to ``summary.json``: setup (run name + path, CSV path, start /
   wall time, host, nproc, git commit, config), target- AND TCE-level
   ok/declined/failed tally, average processing time per TCE, failure
   counts per category (decline reasons + error categories), and the Jobs
   section (declined/errored TCEs as full rows; ok TCEs with a note
   summarized by note signature; the complete one-row-per-TCE listing in
   the companion ``jobs.csv`` with the project's ``#``-metadata header).

All offline; the engine driver is not run.

Run: ``python tests/agent/testing/test_layout_and_report.py``
"""

import csv as _csv
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   os.pardir, os.pardir, os.pardir))
sys.path.insert(0, os.path.join(ROOT, "inhouse"))

import inhouse_page_wrapper as w  # noqa: E402
import modshift_run_report as rr  # noqa: E402

FAILS: list = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print(("PASS" if ok else "FAIL") + "  " + label +
          ("" if ok else "   -> %s" % (detail or "")))
    if not ok:
        FAILS.append(label)


# ---------------------------------------------------------------------------
# 1) LAYOUT: a real (setup-failing, local-only) run_one_page lands the job
#    folder under targets/
# ---------------------------------------------------------------------------
print("\n== LAYOUT: job folder under <workdir>/targets/ ==")
wd = tempfile.mkdtemp(prefix="lay_")
try:
    task = {
        "tic": "9999999999", "planet": 1,
        "run_start": 55, "run_end": 82, "run_label": "55-82", "mode": "2min",
        "sectors": None,
        "cache_dir": os.path.join(wd, "cache"),
        "fits_dirs": [], "xml_dirs": [],
        "workdir": wd, "label": "probe",
        "local_only": True, "retries": 1, "timeout_s": 60,
        "config_path": None, "nproc": 1,
    }
    r = w.run_one_page(task)
    want = os.path.join(wd, "targets", "0000009999999999_S55-82_2min")
    check("LAYOUT: out_dir is under <workdir>/targets/",
          os.path.abspath(r["out_dir"]) == os.path.abspath(want),
          "got %r want %r" % (r["out_dir"], want))
    check("LAYOUT: the job folder exists on disk", os.path.isdir(want), want)
    check("LAYOUT: no job folder at the workdir root",
          not os.path.isdir(os.path.join(wd, "0000009999999999_S55-82_2min")),
          "root-level job folder must not exist")
    check("setup-error job still records setup error (status=error)",
          r["status"] == "error" and "no DV XML" in (r.get("error") or ""),
          "%s %r" % (r["status"], r.get("error")))
finally:
    shutil.rmtree(wd, ignore_errors=True)

# ---------------------------------------------------------------------------
# 2) REPORT: synthetic results + run_meta -> render + spot-check every block
# ---------------------------------------------------------------------------
print("\n== REPORT: render_run_report content (synthetic batch) ==")
syn_results = [
    {"tic": "64214215", "planet": 1, "run": "55-82", "mode": "2min",
     "status": "ok", "wall_s": 10.0, "out_dir": "/x/targets/64214215_S55-82_2min",
     "pages": ["/x/targets/64214215_S55-82_2min/p1_alt.pdf",
               "/x/targets/64214215_S55-82_2min/p1_med.pdf"]},
    {"tic": "64214215", "planet": 2, "run": "55-82", "mode": "2min",
     "status": "ok", "wall_s": 30.0,
     "out_dir": "/x/targets/64214215_S55-82_2min", "pages": ["a.pdf", "b.pdf"]},
    {"tic": "105734821", "planet": 1, "run": "14-86", "mode": "2min",
     "status": "declined", "wall_s": 15.0,
     "out_dir": "/x/targets/105734821_S14-86_2min", "pages": [],
     "decline_reason": "flat/zero-depth model: no in-transit signal; "
                       "modshift statistics are undefined (...)"},
    {"tic": "105734821", "planet": 2, "run": "14-86", "mode": "2min",
     "status": "error", "wall_s": 15.0,
     "out_dir": "/x/targets/105734821_S14-86_2min", "pages": [],
     "error": "setup/download failed: no DV XML carrying TIC 105734821 "
              "planet 2 in run sectors 14-86 (checked 0 xml dir(s) + MAST "
              "cache, no MAST (local-only))"},
]
syn_meta = {
    "started_utc": "2026-11-24T10:00:00+00:00",
    "ended_utc": "2026-11-24T10:07:30+00:00",
    "duration_wall_s": 450.0,
    "python": "3.12.0", "host": "gh-node-01", "cwd": "/work",
    "inputs": {
        "csv": "/work/in/tce_list.csv", "workdir": "/work/out/my_run",
        "nproc": 4, "cache_dir": "/work/cache", "mode": None,
        "local_only": True, "retries": 2, "timeout_s": 1800,
        "fits_dirs": [], "xml_dirs": [],
    },
    "config": {"source": "bundled defaults (inhouse/config.yaml)",
               "overrides_from_defaults": 0, "snapshot": "run.config.yaml"},
    "tally": {"n_tasks": 4, "n_ok": 2, "n_declined": 1, "n_error": 1,
              "n_pages": 4, "modes": {"2min": 4}},
    "git": {"commit": "abc123456789", "branch": "main", "dirty": "no"},
}
md = rr.render_run_report(syn_results, syn_meta, workdir="/work/out/my_run")

check("REPORT: header carries the run dir name",
      "# Modshift batch run -- my_run" in md, md[:80])
check("REPORT: setup lists the CSV path", "/work/in/tce_list.csv" in md)
check("REPORT: setup lists start / end / wall time",
      "2026-11-24T10:00:00+00:00" in md and "450.0 s" in md)
check("REPORT: setup lists nproc + host + python",
      "| workers (nproc) | 4" in md and "gh-node-01" in md and "3.12.0" in md)
check("REPORT: setup lists git commit (short, no dirty marker for clean)",
      "`abc123456789`" in md and "(working tree dirty)" not in md)
check("REPORT: setup lists product-source policy (local only + cache)",
      "--local-only" in md and "/work/cache" in md)
check("REPORT: setup lists engine config source + snapshot",
      "inhouse/config.yaml" in md and "run.config.yaml" in md)
check("REPORT: tally table splits ok into both-pages / one-page columns",
      "| unit | total | ok (both pages) | ok (one page) | declined |"
      " failed | mixed |" in md)
check("REPORT: target tally = 2 targets, 1 ok(both), 0 ok(one), 0 declined,"
      " 1 failed, 0 mixed (row sums)",
      "| **targets** (distinct TICs) | 2 | 1 | 0 | 0 | 1 | 0 |" in md,
      [l for l in md.splitlines() if "targets" in l])
check("REPORT: TCE tally = 4 jobs, 2 ok(both), 0 ok(one), 1 declined,"
      " 1 failed, mixed N/A (row sums)",
      "| **TCEs** (jobs) | 4 | 2 | 0 | 1 | 1 | N/A |" in md)
check("REPORT: footnote defines the ok split + buckets, mixed N/A on TCE row",
      "*ok (both pages)* = every TCE ok with both" in md
      and "*ok (one page)* = every TCE ok but at least one paged only one"
      in md
      and "*mixed* = some TCEs ok and some declined" in md
      and "shown as N/A on the TCE row" in md
      and "Both rows sum to their totals." in md)
check("REPORT: page count = 4 (all from ok TCEs)",
      "Pages produced: **4** (4 from ok TCEs; each TCE pages up to two "
      "independent pages, `_alt` + `_med`)." in md)
# average over 10/30/15/15 = 17.5 -> round-half-even -> 18; median 15
check("REPORT: average wall time per TCE = 18 (median 15, min 10, max 30)",
      "Average wall time per TCE: 18 (median 15, min 10, max 30) s" in md,
      [l for l in md.splitlines() if "Average" in l])
check("REPORT: ok-TCE-only average = 20",
      "Among ok TCEs: average 20 (median 20, min 10, max 30) s" in md)
check("REPORT: failure section counts the decline by reason",
      "**1** -- flat/zero-depth model" in md)
check("REPORT: failure section categorises the seed-XML error (with TICS)",
      "seed DV XML unresolvable" in md and "-- 105734821" in md)
check("REPORT: attention table lists declined + errored TCEs (full rows only)",
      md.count("| 2min |") == 2 and "targets/105734821_S14-86_2min" in md and
      "| declined |" in md and "| error |" in md)
check("REPORT: declined note = reason, error note = error text",
      "declined: flat/zero-depth" in md
      and "ERROR: setup/download failed: no DV XML" in md)
check("REPORT: ok TCEs carry no full rows in summary.md",
      "targets/64214215_S55-82_2min" not in md)
check("REPORT: no-note ok TCEs are counted (2 here)",
      "ok TCEs with no note: **2**" in md)
check("REPORT: full per-TCE listing is pointed at the companion jobs.csv",
      "Complete one-row-per-TCE listing (all 4 TCEs" in md
      and "jobs.csv" in md)

# dirty git -> flagged
md_dirty = rr.render_run_report(syn_results, {**syn_meta,
                                              "git": {**syn_meta["git"],
                                                      "dirty": "yes"}})
check("REPORT: dirty working tree is flagged in setup",
      "(working tree dirty)" in md_dirty)

# target that is ALL declined -> declined column, not failed
r2 = {"tic": "88888888", "planet": 1, "run": "5", "mode": "2min",
      "status": "declined", "wall_s": 5.0,
      "out_dir": "/x/targets/88888888_S5_2min", "pages": [],
      "decline_reason": "flat/zero-depth model: no in-transit signal"}
md2 = rr.render_run_report([r2], None)     # no manifest: still renders
check("REPORT: all-declined target counts as declined, not failed",
      "| **targets** (distinct TICs) | 1 | 0 | 0 | 1 | 0 | 0 |" in md2,
      [l for l in md2.splitlines() if "targets" in l])
check("REPORT: missing run manifest degrades gracefully (setup note)",
      "run manifest unavailable" in md2)

# one OK TCE + one DECLINED TCE on the SAME TIC -> mixed target (the class
# that made the S14-S86 summary not sum: 81 such targets out of 10,402)
r_mixed_ok = {"tic": "654818096", "planet": 1, "run": "6", "mode": "2min",
              "status": "ok", "wall_s": 4.0,
              "out_dir": "/x/targets/0000654818096_S6_2min",
              "pages": ["a.pdf", "b.pdf"]}
r_mixed_decl = dict(r2, tic="654818096", planet=2)
mmd = rr.render_run_report([r_mixed_ok, r_mixed_decl], None)
check("REPORT: ok + declined TCEs on one target -> mixed = 1, row sums",
      "| **targets** (distinct TICs) | 1 | 0 | 0 | 0 | 0 | 1 |" in mmd,
      [l for l in mmd.splitlines() if "targets" in l])
check("REPORT: mixed target does not leak into ok/declined/failed columns",
      "| **targets** (distinct TICs) | 1 | 0 | 1 | 0 |" not in mmd, mmd)

# a declined job that left a pre-decline page behind is called out
r3 = dict(r2, pages=["/x/targets/88888888_S5_2min/x_alt.pdf"])
md3 = rr.render_run_report([r3], None)
check("REPORT: leftover pages on non-ok jobs are surfaced separately",
      "1 page(s) on non-ok jobs (landed before the job's " in md3
      and "final declined/error status) -- recorded for provenance." in md3,
      [l for l in md3.splitlines() if "Pages" in l])

# FULL decline reasons (no 110-char truncation), incl. reasons that
# differ only AFTER char 110 (must not be merged into one bullet)
base = ("trapezoid fit produced no usable solution at anchor 4205.62 "
        "(no valid positive depth seed, or the minimiser did not converge")
assert len(base) > 110                       # divergence is genuinely past the old cut
full_a = base + "; see <stem>.declined.json for the full trace)"
full_b = base + " after two additional retries exhausted)"
rA = dict(r2, decline_reason=full_a)
rB = dict(r2, planet=2, run="5-6", decline_reason=full_b)
md4 = rr.render_run_report([rA, rB], None)
check("REPORT: full decline reason text is shown (tails present)",
      "; see <stem>.declined.json for the full trace)" in md4
      and "after two additional retries exhausted)" in md4)
check("REPORT: reasons differing past char 110 stay two separate bullets",
      md4.count("**1** -- " + base) == 2,
      [l for l in md4.splitlines() if "trapezoid" in l])

# operator note (e.g. backfilled report for a copied run dir) renders
md_note = rr.render_run_report([r2], None, note="backfilled 2026-11-25")
check("REPORT: optional operator note renders under the header",
      "> **Note:** backfilled 2026-11-25" in md_note)

# ok TCE whose med page declined -> one note-signature line in the Jobs
# section (the TCE itself is "ok": the alt page was still produced)
r_okpdecl = {"tic": "654818096", "planet": 1, "run": "6", "mode": "2min",
             "status": "ok", "wall_s": 4.0,
             "out_dir": "/x/targets/0000654818096_S6_2min",
             "pages": ["/x/targets/0000654818096_S6_2min/p1_alt.pdf"],
             "page_status": {"alt": "ok", "med": "declined"},
             "page_reasons": {"med": "flat/zero-depth model: no in-transit "
                                     "signal; modshift statistics are undefined"}}
mmd5 = rr.render_run_report([r_okpdecl], None)
check("REPORT: ok-with-note TCEs are summarized by note signature",
      "- **1** -- med declined" in mmd5
      and "ok TCEs with no note: **0**" in mmd5
      and "targets/0000654818096_S6_2min" not in mmd5)
check("REPORT: Tally shows the per-page alt/med breakdown (alt paged, med declined)",
      "| page | paged | declined | not built |" in mmd5
      and "| **alt** | 1 | 0 | 0 |" in mmd5
      and "| **med** | 0 | 1 | 0 |" in mmd5,
      [l for l in mmd5.splitlines() if "page" in l.lower()])
check("REPORT: per-page footnote defines ok = >=1 page paged",
      "A TCE-level `ok` means at least ONE page was paged" in mmd5)
check("REPORT: per-page footnote states independence (not-built is not a page-to-page dependence or a shared-conditioning decline)",
      "a per-page decline never prevents the sibling" in mmd5
      and "never one page causing the other" in mmd5
      and "never a shared-conditioning decline" in mmd5
      and "infra failure" in mmd5)

# ok TCE with a DEGENERATE red flag (needs a real stats file on disk) ->
# the flagged cells appear in the signature (e.g. Sec-Ter, Sec-Pos)
wd_deg = tempfile.mkdtemp(prefix="degstats_")
try:
    stats_path = os.path.join(wd_deg, "p1_alt.stats.json")
    with open(stats_path, "w") as fh:
        json.dump({"flags": {"Sec-Ter": True, "Sec-Pos": True},
                   "stats": {"na_sigter": True, "na_sigpos": True}}, fh)
    r_okdeg = dict(r_okpdecl, tic="77777777",
                   page_status={"alt": "ok", "med": "ok"}, page_reasons=None,
                   pages=[os.path.join(wd_deg, "p1_alt.pdf"),
                          os.path.join(wd_deg, "p1_med.pdf")],
                   stats={"alt": stats_path, "med": os.path.join(wd_deg, "p1_med.stats.json")})
    mmd6 = rr.render_run_report([r_okdeg], None)
    check("REPORT: degenerate red flags summarized with the flagged cells",
          "- **1** -- alt: Sec-Ter, Sec-Pos flagged (degenerate: partner not "
          "found)" in mmd6)
finally:
    shutil.rmtree(wd_deg, ignore_errors=True)

# a duplicated pages entry (the --resume bookkeeping noise) counts once
r_dup = dict(r_okpdecl, pages=["/x/targets/0000654818096_S6_2min/p1_alt.pdf",
                               "/x/targets/0000654818096_S6_2min/p1_alt.pdf"])
mmd7 = rr.render_run_report([r_dup], None)
check("REPORT: duplicated pages entries count as one page (dedupe)",
      "Pages produced: **1**" in mmd7)

# write path (summary.md + the jobs.csv companion)
wd2 = tempfile.mkdtemp(prefix="rpt_")
try:
    p = rr.write_run_report(wd2, syn_results, syn_meta)
    check("REPORT: write_run_report creates <workdir>/summary.md",
          os.path.basename(p) == "summary.md" and os.path.isfile(p), p)
    with open(p) as fh:
        check("REPORT: written file == rendered text",
              fh.read() == rr.render_run_report(syn_results, syn_meta,
                                                workdir=wd2))

    p_csv = rr.write_jobs_csv(wd2, syn_results, syn_meta)
    check("REPORT: write_jobs_csv creates <workdir>/jobs.csv",
          os.path.basename(p_csv) == "jobs.csv" and os.path.isfile(p_csv),
          p_csv)
    with open(p_csv) as fh:
        raw = fh.read()
    meta = []
    for line in raw.splitlines():
        if not line.strip():
            break
        meta.append(line)
    check("REPORT: jobs.csv header: every metadata line starts with '#'",
          len(meta) >= 6 and all(l.startswith("#") for l in meta),
          meta[:3])
    check("REPORT: jobs.csv header names the script, the run and the columns",
          any("inhouse/modshift_run_report.py" in l for l in meta)
          and any("# run: my_run" in l for l in meta)
          and sum(1 for l in meta if l.startswith("#   ")) == 10)
    data = raw.split("\n\n", 1)[1]
    rows = list(_csv.reader(data.splitlines()))
    check("REPORT: jobs.csv column order TIC..note",
          rows[0] == ["TIC", "planet", "run", "mode", "status", "wall_s",
                      "output_dir", "n_pages", "resumed_from_disk", "note"])
    body = rows[1:]
    check("REPORT: jobs.csv has one row per TCE (4 synthetic jobs)",
          len(body) == 4, body)
    check("REPORT: jobs.csv rows carry status + relative output dir",
          {r[4] for r in body} == {"ok", "declined", "error"}
          and all("targets/" in r[6] for r in body))
    check("REPORT: jobs.csv ok note = page count; declined = FULL reason"
          " (no 90-char cut)",
          any(r[9] == "2 page(s)" for r in body)
          and any(r[9] == ("declined: flat/zero-depth model: no in-transit "
                           "signal; modshift statistics are undefined (...)")
                  for r in body))
    check("REPORT: jobs.csv error note = full error text",
          any(r[9].startswith("ERROR: setup/download failed: no DV XML")
              for r in body))
finally:
    shutil.rmtree(wd2, ignore_errors=True)

# ---------------------------------------------------------------------------
# 3) END-TO-END: main() on one real CSV row (local-only, no products) ->
#    setup-error job under targets/, summary.json + summary.md written
# ---------------------------------------------------------------------------
print("\n== E2E: main() writes targets/ layout + summary.md ==")
tmp = tempfile.mkdtemp(prefix="e2e_layout_rpt_")
try:
    src_csv = os.path.join(ROOT, "data/tec_run_inputs_10-15-2026_1056.csv")
    with open(src_csv) as f:
        rd = list(_csv.reader(f))
    row = rd[1]
    csv_path = os.path.join(tmp, "one_row.csv")
    with open(csv_path, "w", newline="") as f:
        _csv.writer(f).writerows([rd[0], row])

    wd3 = os.path.join(tmp, "run_out")
    rc = w.main(["--csv", csv_path, "--workdir", wd3,
                 "--cache-dir", os.path.join(tmp, "cache"),
                 "--local-only", "--nproc", "1"])

    with open(os.path.join(wd3, "summary.json")) as f:
        summ = json.load(f)
    # run.config.yaml must be self-containable: the _meta block carries the
    # run-level CLI inputs (mirrors summary.json["run"]["inputs"]) so the
    # snapshot on hand tells us *how* the run was launched (nproc, mode,
    # local_only, the CSV, directories...), not just the engine knobs.
    rcfg_p = os.path.join(wd3, "run.config.yaml")
    check("E2E: run.config.yaml written at the workdir top level",
          os.path.isfile(rcfg_p), rcfg_p)
    if os.path.isfile(rcfg_p):
        import yaml as _yaml  # noqa: PLR0415 - local import keeps the top clean
        rcf = _yaml.safe_load(open(rcfg_p))
        rin = (rcf.get("_meta") or {}).get("inputs") or {}
        check("E2E: run.config.yaml _meta.inputs records the CLI invocation",
              int(rin.get("nproc")) == 1
              and bool(rin.get("local_only"))
              and os.path.abspath(str(rin.get("csv") or "")) == os.path.abspath(csv_path)
              and os.path.abspath(str(rin.get("workdir") or "")) == os.path.abspath(wd3)
              and int(rin.get("retries")) >= 0
              and rin.get("timeout_s") is not None,
              json.dumps(rin))
        check("E2E: run.config.yaml _meta.inputs matches summary.json's run.inputs",
              rin == summ["run"]["inputs"],
              "yaml=%s json=%s" % (rin, summ["run"]["inputs"]))
    job = summ["results"][0]
    tic16 = str(int(job["tic"])).zfill(16)
    exp_dir = os.path.join(wd3, "targets",
                           "%s_S%s_%s" % (tic16, job["run"], job["mode"]))
    check("E2E: job output dir recorded under targets/",
          os.path.abspath(job["out_dir"]) == os.path.abspath(exp_dir),
          "%r vs %r" % (job["out_dir"], exp_dir))
    check("E2E: job folder exists on disk under targets/",
          os.path.isdir(exp_dir), exp_dir)
    rpt = os.path.join(wd3, "summary.md")
    check("E2E: summary.md written next to summary.json", os.path.isfile(rpt),
          rpt)
    if os.path.isfile(rpt):
        text = open(rpt).read()
        check("E2E: report has setup / tally / timing / failures / jobs",
              all(h in text for h in ("## Setup", "## Tally",
                                      "## Processing time", "## Failures",
                                      "## Jobs",
                                      "### Declined / errored TCEs",
                                      "jobs.csv")))
        check("E2E: report names the run dir + the CSV actually used",
              ("-- run_out" in text or "# Modshift batch run -- run_out" in text)
              and csv_path in text)
        check("E2E: report categorises the setup failure (seed DV XML)",
              "seed DV XML unresolvable" in text)
        check("E2E: tally shows the single failed TCE / target (ok cols 0)",
              "| **TCEs** (jobs) | 1 | 0 | 0 | 0 | 1 | N/A |" in text
              and "| **targets** (distinct TICs) | 1 | 0 | 0 | 0 | 1 | 0 |"
              in text)
    check("E2E: exit code 1 for the all-error batch", rc == 1, "rc=%r" % rc)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------------------
print()
if FAILS:
    print("FAIL: %d check(s): %s" % (len(FAILS), "; ".join(FAILS)))
    sys.exit(1)
print("ALL OK: targets/ layout + summary.md report hold (offline)")
sys.exit(0)
