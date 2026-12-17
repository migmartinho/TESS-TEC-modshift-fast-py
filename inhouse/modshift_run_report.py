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
   ok / declined / failed / mixed, plus the page count;
3. **Processing time** — average wall time per TCE (with median/min/max,
   and the ok-TCEs-only average, which is the realistic per-TCE cost);
4. **Failures** — counts per failure category: declined jobs grouped by
   their ``declined.json`` reason, and errored jobs grouped by setup
   category (seed-XML / run-DVT resolution, timeout, worker exception,
   driver failure, other);
5. **Jobs** — one row per TCE (status, wall time, output directory
   relative to the run dir, and a short note: pages / decline reason /
   error / degenerate red flags — a difference cell flagged although its
   partner significance was never found (``e.g. Sec-Ter, Sec-Pos flagged
   (degenerate: partner not found)``).

Standard library only; the inputs are the batch's ``results`` and
``run_meta`` dicts exactly as written into ``summary.json``.
"""
from __future__ import annotations

import json
import os
import statistics
from typing import Any, Dict, List, Mapping, Optional, Sequence

REPORT_NAME = "summary.md"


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

    n_ok = sum(1 for r in results if r.get("status") == "ok")
    n_decl = sum(1 for r in results if r.get("status") == "declined")
    n_err = sum(1 for r in results
                if r.get("status") not in ("ok", "declined"))
    n_pages = sum(len(r.get("pages", []) or []) for r in results)
    n_pages_ok = sum(len(r.get("pages", []) or []) for r in results
                     if r.get("status") == "ok")
    n_pages_other = n_pages - n_pages_ok
    n_targets = len({r.get("tic") for r in results if r.get("tic") is not None})

    # per-target outcomes (worst-status priority): a target is failed when
    # any TCE errored; declined when all declined; ok when all ok; otherwise
    # mixed (e.g. one TCE ok + another declined).
    by_tic: Dict[str, set] = {}
    for r in results:
        by_tic.setdefault(r.get("tic", "?"), set()).add(r.get("status"))
    tgt_ok = tgt_decl = tgt_fail = tgt_mixed = 0
    for s in by_tic.values():
        if any(x not in ("ok", "declined") for x in s):
            tgt_fail += 1
        elif s == {"declined"}:
            tgt_decl += 1
        elif s == {"ok"}:
            tgt_ok += 1
        else:
            tgt_mixed += 1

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
    # exactly one status, so its mixed column is always 0.
    add("## Tally")
    add("")
    add("| unit | total | ok | declined | failed | mixed |")
    add("|---|---|---|---|---|---|")
    add("| **targets** (distinct TICs) | %d | %d | %d | %d | %d |"
        % (n_targets, tgt_ok, tgt_decl, tgt_fail, tgt_mixed))
    add("| **TCEs** (jobs) | %d | %d | %d | %d | %d |"
        % (len(results), n_ok, n_decl, n_err, 0))
    add("<sub>Target status is folded from its TCEs: *ok* = every TCE ok, "
        "*failed* = any TCE errored, *declined* = every TCE declined, "
        "*mixed* = some TCEs ok and some declined (no errors) — e.g. a TIC "
        "with two candidates, one paged, one declined.  A TCE has exactly "
        "one status, so its *mixed* column is always 0.  Both rows sum to "
        "their totals.</sub>")
    add("")
    add("Pages produced: **%d** (%d from ok TCEs; each TCE pages up to two "
        "independent pages, `_alt` + `_med`)." % (n_pages, n_pages_ok))
    if n_pages_other:
        add("<sub>plus %d page(s) on non-ok jobs (landed before the job's "
        "final declined/error status) -- recorded for provenance.</sub>"
        % n_pages_other)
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
    add("## Jobs (one row per TCE)")
    add("")
    add("| TIC | planet | run | mode | status | wall (s) | output dir | note |")
    add("|---|---|---|---|---|---|---|---|")
    ordered = sorted(results,
                     key=lambda r: (str(r.get("tic")), str(r.get("run")),
                                    int(r.get("planet", 0) or 0),
                                    r.get("mode", "")))
    for r in ordered:
        rel = "-"
        out = r.get("out_dir")
        if out and workdir:
            try:
                rel = os.path.relpath(out, workdir)
            except ValueError:
                rel = out
        ps = r.get("page_status") or {}
        stats_by_det = r.get("stats") or {}
        if r.get("status") == "ok":
            note = "%d page(s)" % len(r.get("pages", []) or [])
            for det in ("alt", "med"):
                if ps.get(det) == "declined":
                    note += "; %s declined" % det
                    continue
                deg = _degenerate_flags(
                    stats_by_det.get(det) or "") if stats_by_det.get(det) \
                    else []
                if deg:
                    note += ("; %s: %s flagged (degenerate: partner not "
                             "found)" % (det, ", ".join(deg)))
        elif r.get("status") == "declined":
            note = "declined: %s" % str(
                r.get("decline_reason") or "-")[:90]
        else:
            note = "ERROR: %s" % str(r.get("error") or "-")[:90]
        add("| %s | p%s | %s | %s | %s | %s | `%s` | %s |"
            % (r.get("tic"), r.get("planet"), r.get("run"),
               r.get("mode", "-"), r.get("status"),
               r.get("wall_s") if r.get("wall_s") is not None else "-",
               rel, note))
    add("")
    add("---")
    add("*Generated by `inhouse/modshift_run_report.py` from the batch's "
    "results + run manifest; `summary.json` remains the authoritative "
    "record.*")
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
