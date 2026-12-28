"""modshift_run_report.py -- the human-readable batch run report.

``inhouse_page_wrapper.py`` already writes the machine-readable
``summary.json`` run manifest; this module renders its **human companion**,
``summary.md`` (written next to ``summary.json`` in the run workdir).  The
report is the first thing an operator should read after a batch:

1. **Setup** — what ran and how: the run directory (its name and path),
   the TCE list CSV, start/end (UTC) and wall time, host, Python, worker
   count, the product-source policy (``--local-only`` / MAST cache dir /
   retries / per-job timeout), the engine configuration (source, number of
   overrides, snapshot) and the Git identity of the code that produced the
   run;
2. **Tally** — by **target** (distinct TIC) and by **TCE** (job), split
   ok (both pages) / ok (one page) / declined / failed / mixed, the page
   count, and a per-page (``alt`` / ``med``) paged / declined /
   not-reached table -- the two pages are independent, so a TCE can be
   ok with one page declined
3. **Processing time** — average wall time per TCE (with median/min/max,
   and the ok-TCEs-only average, which is the realistic per-TCE cost);
4. **Failures** — counts per failure category: declined jobs grouped by
   their ``declined.json`` reason, and errored jobs grouped by setup
   category (seed-XML / run-DVT resolution, timeout, worker exception,
   driver failure, other);
5. **Jobs** — the rows an operator triages: every **declined / errored**
   TCE as a full row (status, wall time, output directory relative to the
   run dir, note), the **ok TCEs that carry a note** (a sibling page
   declined, or a degenerate red flag — a difference cell flagged although
   its partner significance was never found, e.g. ``Sec-Ter, Sec-Pos
   flagged (degenerate: partner not found)``) summarized by note
   signature, and the no-note ok count.  For population-scale runs the
   full one-row-per-TCE table would make ``summary.md`` unrenderable (the
   1k S14-S86 run: 19,521 rows / 2.5 MB), so the **complete listing is the
   companion ``jobs.csv``** (written next to ``summary.md`` by
   ``write_jobs_csv``): one row per TCE with status, wall time, output
   dir, page count and note, under the project's ``#``-metadata CSV
   header.

Standard library only; the inputs are the batch's ``results`` and
``run_meta`` dicts exactly as written into ``summary.json``.
"""
from __future__ import annotations

import csv
import io
import json
import os
import statistics
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPORT_NAME = "summary.md"
JOBS_CSV_NAME = "jobs.csv"


def _err_cat(error: str) -> str:
    """Classify a job ``error`` string into a short operator-facing category.

    Parameters
    ----------
    error : str
        The job's ``error`` field (may be empty).

    Returns
    -------
    str
        A category name (see the tests in ``tests/agent/testing``).
    """
    low = (error or "").lower()
    if "no dv xml" in low:
        return "seed DV XML unresolvable (run not found in user dirs / cache / MAST)"
    if "dv-tce fits" in low or "dvt" in low:
        return "run DVT (flux input) unresolvable (DVT input contract)"
    if "timed out" in low:
        return "job timeout (--timeout-s exceeded)"
    if "worker exception" in low:
        return "worker exception (infrastructure, F10)"
    if "driver exit" in low:
        return "driver failure (see the job's run_*.log)"
    if "setup/download" in low or "download" in low:
        return "product setup / download failure"
    return "other (see the job's error field and log)"


def _counts_by(results: Sequence[Mapping[str, Any]],
               keyfn) -> List[tuple]:
    """Group ``results`` by ``keyfn`` -> sorted ``[(key, count)]`` desc."""
    acc: Dict[str, int] = {}
    for r in results:
        k = keyfn(r)
        if not k:
            continue
        acc[k] = acc.get(k, 0) + 1
    return sorted(acc.items(), key=lambda kv: (-kv[1], kv[0]))


def _degenerate_flags(stats_json_path: str) -> List[str]:
    """Degenerate red flags in a page's stats file.

    A difference cell (Pri-Ter, Pri-Pos, Sec-Ter, Sec-Pos) is *degenerate*
    when it is flagged red although its partner significance was never
    found (zero-filled, ``na_sig*`` = True — printed ``0†`` on the page):
    the flag then only restates that the *found* term clears FA2, so the
    job row gets an explanatory note (e.g.
    ``Sec-Ter, Sec-Pos flagged (degenerate: partner not found)``).

    Parameters
    ----------
    stats_json_path : str
        The page's ``.stats.json`` (``<tic>_<pn>..._{alt,med}.stats.json``).

    Returns
    -------
    list of str
        Degenerate cell names in the page's own order (``[]`` when the
        file is unreadable or shows no degenerate flags).
    """
    try:
        with open(stats_json_path, "r") as fh:
            d = json.load(fh)
    except Exception:
        return []
    fl = d.get("flags") or {}
    st = d.get("stats") or {}
    pairs = (("Pri-Ter", "na_sigter"), ("Pri-Pos", "na_sigpos"),
             ("Sec-Ter", "na_sigter"), ("Sec-Pos", "na_sigpos"),
             ("Sec-Ter", "na_sigsec"), ("Sec-Pos", "na_sigsec"))
    out: List[str] = []
    for cell, nk in pairs:
        if fl.get(cell) and st.get(nk) and cell not in out:
            out.append(cell)
    return out


def _unique_pages(result: Mapping[str, Any]) -> List[str]:
    """A job's page paths, deduplicated (first-seen order preserved).

    Parameters
    ----------
    result : mapping
        A per-job result dict (``pages`` optional).

    Returns
    -------
    list of str
        The unique page paths (a TCE pages at most two, ``alt`` + ``med``,
        so any repeat is bookkeeping noise, never a third page).
    """
    return list(dict.fromkeys(result.get("pages") or []))


def _ok_job_note_parts(r: Mapping[str, Any]) -> List[str]:
    """An ok job's per-page note parts (empty list = no note).

    A part per detrend, in ``alt``, ``med`` order: a declined sibling
    page (``"med declined"``) or its degenerate red flags (``"alt: Sec-Ter,
    Sec-Pos flagged (degenerate: partner not found)"``).  The same text is
    used for the ``summary.md`` note-signature summary and the ``jobs.csv``
    note column.

    Parameters
    ----------
    r : mapping
        A per-job result dict (``page_status`` / ``stats`` optional).

    Returns
    -------
    list of str
        The note parts (``[]`` when the job carries no note).
    """
    ps = r.get("page_status") or {}
    stats_by_det = r.get("stats") or {}
    parts: List[str] = []
    for det in ("alt", "med"):
        if ps.get(det) == "declined":
            parts.append("%s declined" % det)
            continue
        path = stats_by_det.get(det)
        if path:
            deg = _degenerate_flags(path)
            if deg:
                parts.append("%s: %s flagged (degenerate: partner not found)"
                             % (det, ", ".join(deg)))
    return parts


def _job_note(r: Mapping[str, Any]) -> str:
    """The one-line note for a TCE (the ``jobs.csv`` note column).

    Parameters
    ----------
    r : mapping
        A per-job result dict.

    Returns
    -------
    str
        ok: ``"<n> page(s)``" + note parts; declined: ``"declined: <reason>"``
        (full reason); anything else: ``"ERROR: <error>"`` (full error).
    """
    status = r.get("status")
    if status == "ok":
        note = "%d page(s)" % len(_unique_pages(r))
        for part in _ok_job_note_parts(r):
            note += "; " + part
        return note
    if status == "declined":
        return "declined: %s" % str(r.get("decline_reason") or "-")
    return "ERROR: %s" % str(r.get("error") or "-")


def render_run_report(results: Sequence[Mapping[str, Any]],
                      run_meta: Optional[Mapping[str, Any]] = None,
                      workdir: Optional[str] = None,
                      note: Optional[str] = None) -> str:
    """Render the ``summary.md`` report text.

    Parameters
    ----------
    results : sequence of dict
        The per-job result dicts (``run_one_page`` outputs, any order).
    run_meta : dict or None
        The run-level manifest written into ``summary.json["run"]``
        (``inputs``, ``tally``, ``timing``, ``config``, ``git``, ...).
        ``None`` degrades gracefully (the Setup section is shortened).
    workdir : str or None
        The run workdir, used to relativise job output directories.
    note : str or None
        Optional operator note rendered directly under the header (used e.g.
        when backfilling a report for a COPIED run directory: where the batch
        originally ran, how the folders were reorganised, ...).

    Returns
    -------
    str
        The complete Markdown report (ending in a newline).
    """
    rm = dict(run_meta or {})
    inputs = rm.get("inputs", {}) or {}
    config = rm.get("config", {}) or {}
    git = rm.get("git", {}) or {}

    n_decl = sum(1 for r in results if r.get("status") == "declined")
    n_err = sum(1 for r in results
                if r.get("status") not in ("ok", "declined"))
    # unique page paths: a TCE has at most two pages (alt + med) by name,
    # so a repeated path is bookkeeping noise, not a third page (defends
    # against the --resume side-effect fixed 2026-12-28).
    n_pages = sum(len(_unique_pages(r)) for r in results)
    n_pages_ok = sum(len(_unique_pages(r)) for r in results
                     if r.get("status") == "ok")
    n_pages_other = n_pages - n_pages_ok
    n_targets = len({r.get("tic") for r in results if r.get("tic") is not None})

    # per-target outcomes (worst-status priority): a target is failed when
    # any TCE errored; declined when all declined; ok when all ok; otherwise
    # mixed (e.g. one TCE ok + another declined).  The ok bucket is split by
    # page completeness (owner feedback 2026-12-28): ok (both pages) = every
    # TCE paged both _alt and _med; ok (one page) = every TCE ok but at
    # least one paged only one page (its sibling declined).
    by_tic: Dict[str, List[tuple]] = {}
    for r in results:
        by_tic.setdefault(r.get("tic", "?"), []).append(
            (r.get("status"), len(_unique_pages(r))))
    tgt_ok_both = tgt_ok_one = tgt_decl = tgt_fail = tgt_mixed = 0
    for s in by_tic.values():
        statuses = {st for st, _ in s}
        if any(x not in ("ok", "declined") for x in statuses):
            tgt_fail += 1
        elif statuses == {"declined"}:
            tgt_decl += 1
        elif statuses == {"ok"}:
            if any(n != 2 for _, n in s):
                tgt_ok_one += 1
            else:
                tgt_ok_both += 1
        else:
            tgt_mixed += 1

    # TCE-level ok split: ok with both pages paged vs ok with exactly one
    # (the sibling page declined).  An ok job has >=1 page by construction,
    # so these two buckets exhaust the ok column.
    n_ok_both = sum(1 for r in results
                    if r.get("status") == "ok" and len(_unique_pages(r)) == 2)
    n_ok_one = sum(1 for r in results
                   if r.get("status") == "ok" and len(_unique_pages(r)) == 1)

    # wall time: resumed jobs (``--resume``) carry ``wall_s: null`` -- the
    # output pre-existed, so there was no run to time.  They are excluded
    # from the averages (and surfaced below), not counted as 0 s.
    walls = [float(r["wall_s"]) for r in results
             if isinstance(r.get("wall_s"), (int, float))
             and not isinstance(r.get("wall_s"), bool)]
    ok_walls = [float(r["wall_s"]) for r in results
                if r.get("status") == "ok"
                and isinstance(r.get("wall_s"), (int, float))
                and not isinstance(r.get("wall_s"), bool)]
    n_resumed = sum(1 for r in results if r.get("resumed_from_disk"))

    def _dur(vals: Sequence[float]) -> str:
        if not vals:
            return "-"
        mean = sum(vals) / len(vals)
        med = statistics.median(vals)
        return ("%d (median %d, min %d, max %d)"
                % (round(mean), round(med), round(min(vals)), round(max(vals))))

    L: List[str] = []
    add = L.append

    name = os.path.basename(os.path.normpath(inputs.get("workdir", ""))) or "(unknown)"
    add("# Modshift batch run -- %s" % name)
    add("")
    add("Human-readable companion to `summary.json` (which remains the")
    add("machine-readable record).  Every number here is derived from it.")
    if note:
        add("")
        add("> **Note:** %s" % note)
    add("")

    # ---------------------------------------------------------------- setup
    add("## Setup")
    add("")
    add("| field | value |")
    add("|---|---|")
    add("| run dir name | `%s`" % name)
    if inputs.get("workdir"):
        add("| run dir path | `%s`" % inputs["workdir"])
    if inputs.get("csv"):
        add("| TCE list CSV | `%s`" % inputs["csv"])
    add("| started (UTC) | %s" % (rm.get("started_utc") or "-"))
    add("| ended (UTC) | %s" % (rm.get("ended_utc") or "-"))
    add("| wall time | %s s" % (rm.get("duration_wall_s") or "-"))
    add("| workers (nproc) | %s" % (inputs.get("nproc") or "-"))
    add("| host | %s" % (rm.get("host") or "-"))
    add("| python | %s" % (rm.get("python") or "-"))
    if inputs.get("local_only"):
        add("| products | local only (`--local-only`) + cache `%s`"
            % (inputs.get("cache_dir") or ""))
    else:
        add("| products | MAST (cache `%s`)" % (inputs.get("cache_dir") or "-"))
    add("| retries / timeout | %s / %s s"
        % (inputs.get("retries", "-"), inputs.get("timeout_s", "-")))
    if inputs.get("mode"):
        add("| mode (CLI) | %s" % inputs["mode"])
    add("| engine config | %s (%s knob(s) != defaults)"
        % (config.get("source", "-"),
           config.get("overrides_from_defaults", 0)))
    if config.get("snapshot"):
        add("| config snapshot | `%s`" % config["snapshot"])
    if git.get("commit") and git.get("commit") != "unknown":
        dirty = " (working tree dirty)" if str(git.get("dirty")) == "yes" else ""
        add("| git commit | `%s` (%s)%s"
            % (str(git.get("commit"))[:12], git.get("branch", "-"), dirty))
    if not run_meta:
        add("")
        add("*(`summary.json` run manifest unavailable -- setup section "
        "degraded.)*")
    add("")

    # ---------------------------------------------------------------- tally
    # Target level folds each TIC's TCE statuses (worst-status priority):
    # ok = all ok; failed = any errored; declined = all declined;
    # mixed = split ok/declined with no error.  The columns are mutually
    # exclusive and exhaustive, so each row sums to its total.  A TCE has
    # exactly one status, so its mixed column is N/A (not 0).
    add("## Tally")
    add("")
    add("| unit | total | ok (both pages) | ok (one page) | declined |"
        " failed | mixed |")
    add("|---|---|---|---|---|---|---|")
    add("| **targets** (distinct TICs) | %d | %d | %d | %d | %d | %d |"
        % (n_targets, tgt_ok_both, tgt_ok_one, tgt_decl, tgt_fail, tgt_mixed))
    add("| **TCEs** (jobs) | %d | %d | %d | %d | %d | N/A |"
        % (len(results), n_ok_both, n_ok_one, n_decl, n_err))
    add("<sub>Target status is folded from its TCEs: *ok (both pages)* = "
        "every TCE ok with both `_alt` + `_med` paged, *ok (one page)* = "
        "every TCE ok but at least one paged only one page (its sibling "
        "declined), *failed* = any TCE errored, *declined* = every TCE "
        "declined, *mixed* = some TCEs ok and some declined (no errors) "
        "— e.g. a TIC with two candidates, one paged, one declined.  A TCE "
        "has exactly one status, so *mixed* does not apply to it (shown as "
        "N/A on the TCE row).  Both rows sum to their totals.</sub>")
    add("")
    add("Pages produced: **%d** (%d from ok TCEs; each TCE pages up to two "
        "independent pages, `_alt` + `_med`)." % (n_pages, n_pages_ok))
    if n_pages_other:
        add("<sub>plus %d page(s) on non-ok jobs (landed before the job's "
        "final declined/error status) -- recorded for provenance.</sub>"
        % n_pages_other)
    # Per-page breakdown (the two pages are INDEPENDENT -- a TCE can page one
    # and decline the other, so the TCE-level "ok" row above hides the alt/med
    # split).  Per TCE, each page is: paged, declined (its own
    # <stem>.declined.json), or not built (the job declined/errored before the
    # page was built).  "Not built" is NOT a page-to-page dependence: in this
    # run it is the single SHARED conditioning step (the smoothn/MES input
    # preparation both independent pages consume) declining because the DVT
    # exposes no usable out-of-transit span -- a shared-INPUT limitation.
    add("")
    add("| page | paged | declined | not built |")
    add("|---|---|---|---|")
    for det in ("alt", "med"):
        paged = sum(1 for r in results
                    if (r.get("page_status") or {}).get(det) == "ok")
        decl = sum(1 for r in results
                   if (r.get("page_status") or {}).get(det) == "declined")
        add("| **%s** | %d | %d | %d |"
            % (det, paged, decl, len(results) - paged - decl))
    add("<sub>Per TCE, a page is *paged* (a `.pdf`), *declined* (its own "
        "`<stem>.declined.json`), or *not built* (never reached the build "
        "step).  The two pages are independent -- a decline on one never "
        "prevents the other -- so *not built* is **not** one page causing the "
        "other's absence.  In this run it is the single SHARED conditioning "
        "step (the smoothn/MES input preparation that both independent pages "
        "consume) declining because the DVT exposes no usable out-of-transit "
        "span: a shared-INPUT limitation, not a page-to-page dependence.  Each "
        "page independently cannot be computed on that input (alt: smoothn "
        "needs an out-of-transit band to estimate a smoothing parameter; med: "
        "a zero out-of-transit pool gives FRed = 0, which TEC forces "
        "\"bad\"/r8).  A TCE-level `ok` means at least ONE page was paged -- "
        "TCEs with one declined page are ok with `n_pages = 1` in "
        "`jobs.csv`.</sub>")
    modes: Dict[str, int] = {}
    for r in results:
        m = r.get("mode", "-") or "-"
        modes[m] = modes.get(m, 0) + 1
    if modes:
        add("By mode: " + ", ".join("%s=%d" % (k, v)
                                    for k, v in sorted(modes.items())))
    add("")

    # ---------------------------------------------------------------- timing
    add("## Processing time")
    add("")
    add("- **Average wall time per TCE: %s**"
        % (_dur(walls) + " s" if walls else "no timed jobs"))
    if ok_walls:
        add("- Among ok TCEs: average %s s (the realistic per-TCE cost --"
            " errored/declined TCEs often bail early)." % (_dur(ok_walls)))
    if n_resumed:
        add("- %d job(s) were **resumed from pre-existing outputs**"
            " (`--resume`): their pages/decline records were already on"
            " disk, so they carry no wall time and are excluded from the"
            " averages above." % n_resumed)
    add("")

    # -------------------------------------------------------------- failures
    add("## Failures")
    add("")
    decl = [r for r in results if r.get("status") == "declined"]
    errs = [r for r in results if r.get("status") not in ("ok", "declined")]
    # per-page declines (ratified 2026-11-30): a page that declined while its
    # sibling page was still generated (independent pages).  These are NOT whole-
    # job declines -- the job is "ok" (it produced a page) -- so they are listed
    # alongside, keyed by the detrend tag.
    pdecl = []
    for r in results:
        ps = r.get("page_status") or {}
        pr = r.get("page_reasons") or {}
        for det in ("alt", "med"):
            if ps.get(det) == "declined":
                pdecl.append(("%s (%s)" % (r.get("tic"), det),
                              str(pr.get(det) or "(no reason)")))
    if not decl and not errs and not pdecl:
        add("None -- every job paged (or was a legitimate decline).")
        add("")
    else:
        if decl:
            add("### Declined (expected no-page; the per-page "
                "`<stem>.declined.json` records keep the provenance)")
            add("")
            for reason, count in _counts_by(
                    decl, lambda r: str(r.get("decline_reason")
                                        or "(no reason recorded)")):
                add("- **%d** -- %s" % (count, reason))
            add("")
        if pdecl:
            add("### Pages declined (per-page; the sibling page was still generated)")
            add("")
            add("<sub>Pages are independent -- a declined page keeps its own "
                "`<stem>.declined.json` while its sibling still paged. "
                "%d page(s) declined across the run.</sub>" % len(pdecl))
            add("")
            grouped: Dict[str, list] = {}
            for item, rsn in pdecl:
                grouped.setdefault(rsn, []).append(item)
            for rsn, items in sorted(grouped.items(),
                                     key=lambda kv: (-len(kv[1]), kv[0])):
                add("- **%d** -- %s -- %s"
                    % (len(items), rsn, ", ".join(sorted(items))))
            add("")
        if errs:
            add("### Errored (real failures -- triage before trusting the "
                "pages)")
            add("")
            cats: Dict[str, int] = {}
            tics_by_cat: Dict[str, set] = {}
            for r in errs:
                c = _err_cat(str(r.get("error") or ""))
                cats[c] = cats.get(c, 0) + 1
                tics_by_cat.setdefault(c, set()).add(str(r.get("tic")))
            for c, n in sorted(cats.items(), key=lambda kv: (-kv[1], kv[0])):
                add("- **%d** -- %s -- %s"
                    % (n, c, ", ".join(sorted(tics_by_cat[c]))))
            add("")

    # ----------------------------------------------------------------- jobs
    # summary.md keeps only the rows an operator triages; the complete
    # one-row-per-TCE listing is the companion jobs.csv (write_jobs_csv) --
    # a 19,521-row table made summary.md unrenderable for the 1k S14-S86
    # run (19.7k lines / 2.5 MB, mostly plain-ok rows).
    ordered = sorted(results,
                     key=lambda r: (str(r.get("tic")), str(r.get("run")),
                                    int(r.get("planet", 0) or 0),
                                    r.get("mode", "")))
    attention = [r for r in ordered if r.get("status") != "ok"]
    note_sigs: Dict[str, int] = {}
    n_ok_plain = 0
    for r in ordered:
        if r.get("status") != "ok":
            continue
        parts = _ok_job_note_parts(r)
        if parts:
            sig = "; ".join(parts)
            note_sigs[sig] = note_sigs.get(sig, 0) + 1
        else:
            n_ok_plain += 1

    add("## Jobs")
    add("")
    add("Complete one-row-per-TCE listing (all %d TCEs: status, wall time,"
        " output dir, note): `%s` (written next to this file)."
        % (len(results), JOBS_CSV_NAME))
    add("")
    add("### Declined / errored TCEs (full rows -- triage these)")
    add("")
    if attention:
        add("| TIC | planet | run | mode | status | wall (s) | output dir | note |")
        add("|---|---|---|---|---|---|---|---|")
        for r in attention:
            rel = "-"
            out = r.get("out_dir")
            if out and workdir:
                try:
                    rel = os.path.relpath(out, workdir)
                except ValueError:
                    rel = out
            note = _job_note(r)
            if r.get("status") != "ok":
                note = note[:90]
            add("| %s | p%s | %s | %s | %s | %s | `%s` | %s |"
                % (r.get("tic"), r.get("planet"), r.get("run"),
                   r.get("mode", "-"), r.get("status"),
                   r.get("wall_s") if r.get("wall_s") is not None else "-",
                   rel, note))
    else:
        add("None -- every TCE produced at least one page.")
    add("")
    add("### ok TCEs with a note (a sibling page declined, or a degenerate"
        " red flag)")
    add("")
    if note_sigs:
        for sig, n in sorted(note_sigs.items(), key=lambda kv: (-kv[1], kv[0])):
            add("- **%d** -- %s" % (n, sig))
        add("")
        add("<sub>Per-TCE detail (which cells were flagged, on which page):"
            " the note column of `%s`.</sub>" % JOBS_CSV_NAME)
    else:
        add("None.")
    add("")
    add("ok TCEs with no note: **%d**." % n_ok_plain)
    add("")
    add("---")
    add("*Generated by `inhouse/modshift_run_report.py` from the batch's "
    "results + run manifest; the complete per-TCE listing is in `%s`; "
    "`summary.json` remains the authoritative record.*" % JOBS_CSV_NAME)
    add("")
    return "\n".join(L) + "\n" if L else ""


def write_run_report(workdir: str,
                     results: Sequence[Mapping[str, Any]],
                     run_meta: Optional[Mapping[str, Any]] = None,
                     note: Optional[str] = None) -> str:
    """Render and write the report to ``<workdir>/summary.md``.

    Parameters
    ----------
    workdir : str
        The run workdir (created if absent).
    results : sequence of dict
        The per-job result dicts.
    run_meta : dict or None
        The run-level manifest (``summary.json["run"]``).
    note : str or None
        Optional operator note rendered under the header (see
        :func:`render_run_report`).

    Returns
    -------
    str
        The absolute path of the written report.
    """
    os.makedirs(workdir, exist_ok=True)
    abs_wd = os.path.abspath(workdir)
    path = os.path.join(abs_wd, REPORT_NAME)
    text = render_run_report(results, run_meta, workdir=abs_wd, note=note)
    with open(path, "w") as fh:
        fh.write(text)
    return path


# jobs.csv columns (name, definition) -- the definition lines also form the
# file's ``#``-metadata header (project convention: CSV files carry a header
# with the timestamp, the generating script, parameters, and column
# definitions, all header lines starting with ``#``).
JOBS_CSV_COLUMNS: List[Tuple[str, str]] = (
    ("TIC", "target ID (unpadded, as in the TCE list)"),
    ("planet", "candidate planet number (1-based; p<planet> on the page)"),
    ("run", "sector run label (e.g. 14-86; single or multi-sector run)"),
    ("mode", "SPOC mode (2min / ffi)"),
    ("status", "ok (>=1 page produced) | declined (no page) | error"),
    ("wall_s", "wall seconds for the job (blank for --resume jobs re-derived from disk)"),
    ("output_dir", "job folder relative to the run dir (targets/<tic16>_S<run>_<mode>)"),
    ("n_pages", "pages produced for the TCE (0-2, unique paths)"),
    ("resumed_from_disk", "true when the record was re-derived from pre-existing outputs (--resume)"),
    ("note", "page count + per-page declines + degenerate red-flag notes (see the summary.md legend)"),
)


def render_jobs_csv(results: Sequence[Mapping[str, Any]],
                    run_meta: Optional[Mapping[str, Any]] = None,
                    workdir: Optional[str] = None) -> str:
    """Render the ``jobs.csv`` companion text (the full per-TCE listing).

    Parameters
    ----------
    results : sequence of dict
        The per-job result dicts (``run_one_page`` outputs, any order).
    run_meta : dict or None
        The run-level manifest (``summary.json["run"]``); used for the run
        name in the ``#`` header.
    workdir : str or None
        The run workdir, used to relativise job output directories.

    Returns
    -------
    str
        The complete CSV text (``#``-metadata header + one row per TCE,
        ending in a newline).
    """
    name = "(unknown)"
    inputs = (run_meta or {}).get("inputs", {}) or {}
    if inputs.get("workdir"):
        name = os.path.basename(os.path.normpath(inputs["workdir"])) or name
    elif workdir:
        name = os.path.basename(os.path.normpath(workdir)) or name

    L: List[str] = []
    L.append("# %s -- the complete one-row-per-TCE listing for this run"
             % JOBS_CSV_NAME)
    L.append("# generated: %s"
             % datetime.now(timezone.utc).isoformat(timespec="seconds"))
    L.append("# generated by: inhouse/modshift_run_report.py (write_jobs_csv)")
    L.append("# run: %s" % name)
    L.append("# source: the batch's results + run manifest (summary.json "
             "remains the authoritative record)")
    L.append("# rows: %d (one per TCE/job)" % len(results))
    L.append("# columns:")
    for col, desc in JOBS_CSV_COLUMNS:
        L.append("#   %s: %s" % (col, desc))
    L.append("")

    ordered = sorted(results,
                     key=lambda r: (str(r.get("tic")), str(r.get("run")),
                                    int(r.get("planet", 0) or 0),
                                    r.get("mode", "")))
    buf = io.StringIO()
    wcsv = csv.writer(buf)
    wcsv.writerow([col for col, _ in JOBS_CSV_COLUMNS])
    for r in ordered:
        out = r.get("out_dir") or ""
        rel = out
        if out and workdir:
            try:
                rel = os.path.relpath(out, workdir)
            except ValueError:
                rel = out
        wall = r.get("wall_s")
        wcsv.writerow([
            r.get("tic"), r.get("planet"), r.get("run"),
            r.get("mode", "-") or "-", r.get("status"),
            "" if wall is None else wall,
            rel,
            len(_unique_pages(r)),
            "true" if r.get("resumed_from_disk") else "false",
            _job_note(r),
        ])
    L.append(buf.getvalue().rstrip("\n"))
    return "\n".join(L) + "\n"


def write_jobs_csv(workdir: str,
                   results: Sequence[Mapping[str, Any]],
                   run_meta: Optional[Mapping[str, Any]] = None) -> str:
    """Render and write the listing to ``<workdir>/jobs.csv``.

    Parameters
    ----------
    workdir : str
        The run workdir (created if absent).
    results : sequence of dict
        The per-job result dicts.
    run_meta : dict or None
        The run-level manifest (``summary.json["run"]``).

    Returns
    -------
    str
        The absolute path of the written listing.
    """
    os.makedirs(workdir, exist_ok=True)
    abs_wd = os.path.abspath(workdir)
    path = os.path.join(abs_wd, JOBS_CSV_NAME)
    text = render_jobs_csv(results, run_meta, workdir=abs_wd)
    with open(path, "w") as fh:
        fh.write(text)
    return path
