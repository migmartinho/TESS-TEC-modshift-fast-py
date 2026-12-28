
# AI Agent Instructions for TESS-TEC-modshift-fast-py

## Project Overview
This project was created with the goal of porting part of the TESS-ExoClass (TEC) pipeline by Christopher Burke that is responsible for producting the modshift summary page for a TESS SPOC TCE. 

## Scientific Context & Key Metrics
When writing logic or evaluating signals, prioritize the following:
- Compare the results produced by our pipeline statistical tests to the statistics produced by the TEC pipeline. This is always the ground truth (exception for bugs/issues).
- If you think you found a bug in the TEC pipeline, report before changing anything. We have to explore deeper these potential bugs.
- The statistical tests of interest are: "Pri", "Sec", "Ter", "Pos", "FA1", "FA2", "FRed", "Pri-Ter", "Pri-Pos", "Sec-Ter", "Sec-Pos", "Odd-Evn", "DMM", "Shape", "TAT"
- Table summarizing what these tests are: `inhouse/docs/stat_tests.md`.
- A Threshold Crossing Event (TCE) is the base unit of analysis of a pipeline run. It is a transit-like signal detected by the TESS SPOC pipeline for a target in a given sector run. It should always be identified using the format <tic_id>-<planet-number>-S<sector-run>, where sector run can be a single number when the TCE comes from a single sector run (e.g., '6' for S6) or two numbers separated by a dash for a multisector run TCE (e.g., '14-86').

## System Architecture & Deployment
- **Local Dev:** macOS Apple Silicon (M2 Max) with 96GB memory and using local LLMs.
- **Remote Compute:** Grace Hopper node with 240GB memory and using local (i.e., in the remote server) LLMs.

## Running jobs
- Never allocate all resources to jobs. Keep at least 10% of resources free in the system for other processes like Ollama.

## Coding Standards
- Python environment: Handled via `uv/.venv`. Any package installation should be done using `uv add`. `pyproject.toml` is the centralized configuration file for this project.
- Git Workflow: Feature branches must be used. Direct pushes to `main` are disallowed. Once you are done with a feature/issue/bug for which the branch was created, merge the branch to `main` but do not delete the branch.
- Keep a historical record of all changes in a `CHANGELOG.md` file. Detail major changes and milestones and their associated issues/commits.
- Place your test scripts under directories in `tests/agent`.
- Follow PEP 8 standards for Python code. Include docstrings (also module-level docstrings) and type hints for function arguments and return values. 

## Current Project Status & TODOs
- **Status: pre‑deployment parity achieved (2026‑11‑23) — the port is complete
  for the modshift stage.** The 1k S14‑S86 population study
  (`runs/analysis/relerror_1k_tevmit_20261109/`) closed with statistic agreement
  holding on all 612 both‑paged cells (verified against local **and**
  production TEC); the 27‑finding audit
  (`inhouse/docs/port_review_20261119.md`) is closed, and every M‑class
  policy call was ratified by the owner and implemented on retained feature
  branches (all merged to `main`):
  - **Group 1** (`port-ratified-G1-decline-20261120`): decline machinery —
    fit‑fail / depth≤0 now **decline** (`ModshiftDeclined` → driver exit 3 →
    `status: declined` + `<stem>.declined.json`, distinct from `error`);
    light‑curve fallback removed from the batch path (manual tool only).
  - **Group 2** (`port-ratified-G2-product-acquisition-20261120`): the DVT
    input contract (the run's dvnum‑paired `dvr.xml`+`dvt.fits` is the only
    auto input; unresolvable → clean per‑job setup ERROR) + F2 dvnum
    freshness rule (`--use-latest-dv-products`, default = local wins +
    `dvnum-stale` note) + F5 `--mode`/family + F14 sector tokens & official
    FFI `_tess_v1_` grammar + F15 no‑empty‑cache + F16 unified
    `tess_phot_<tic16>/` layout + F26 single‑downloader.
  - **Group 4** (`port-ratified-G4-hygiene-20261121`): F6 fd‑leak, F8
    `--retries` threading, F9 BLAS/OMP cap (`floor(cores×0.9/nproc)`),
    F10 worker‑exception → per‑job error (batch + summary survive), F22
    `smoothn` matplotlib import moved to `__main__`, F27 `timing_p<nn>.json`.
- **Re‑validation (2026‑11‑23, `runs/test/spotcheck_1k_revalidate_20261123/` +
  `tests/agent/spotcheck/`):** 12 diverse TCEs re‑run on current main with the
  identical 1k inputs — 11 ok / 1 declined / 0 error; statistics reproduced at
  the last‑digit level (0…6e‑10 relative, BLAS thread‑reorder wobble only);
  **0 TEC agreement‑verdict flips**; the depth≤0 class (342332827‑p2) now
  declines, shrinking the vet‑flip cohort toward TEC‑consistent non‑paging.
  The 1k conclusions stand.
- **Ops improvements (2026‑11‑24, `feat-run-layout-and-report-20261124`):**
  per‑target job folders now land under `<workdir>/targets/<tic16>_S<run>_<mode>/`
  (the run‑level artifacts — `summary.json`, `summary.md`, `run.config.yaml`,
  `modshift_stats.csv` — sit at the workdir root); the batch also writes a
  **human‑readable `summary.md`** (setup: run name + path, CSV used, start /
  wall time, nproc, git commit; target‑ and TCE‑level ok/declined/failed
  tally; average wall time per TCE; failure counts per category; one row per
  TCE) via `inhouse/modshift_run_report.py`.  `summary.json` remains the
  authoritative record; pre‑2026‑11‑24 run folders are untouched.
 - **Slim `summary.md` + `jobs.csv` (2026‑12‑28, `feat-jobs-csv-report-20261228`):**
   population-scale runs made the old one‑row‑per‑TCE table unrenderable
   (S14‑S86: 19.7k lines / 2.5 MB). `summary.md` now keeps only the triage
   rows (declined/errored TCEs full; ok‑with‑note summarized by note
   signature; no‑note count) and the **complete one‑row‑per‑TCE listing is
   `jobs.csv`** next to it (`#`‑metadata header + `TIC, planet, run, mode,
   status, wall_s, output_dir, n_pages, resumed_from_disk, note`), both via
   `inhouse/modshift_run_report.py`.  Same change fixed a `--resume` bug:
   `_resume_result_from_disk` used to pre‑populate a re‑run job's `pages`
   list, double‑listing the alt page for jobs interrupted between alt and
   med (5 jobs × 2 runs; repaired in place with `.bak-pagesfix-20261228`
   backups, S14‑S86 n_pages 38,647→38,642 = PDF count on disk). Regression:
   `tests/agent/testing/test_resume_pages_sideeffect.py`.
- **`run.config.yaml` CLI provenance (2026‑11‑30, `fix-runcfg-cli-inputs-20261130`):**
  the run-level snapshot now embeds the invocation (`nproc`, `mode`,
  `local_only`, `retries`, `timeout_s`, CSV, workdir/cache-dir/extra dirs) in
  `_meta.inputs` — the **same dict** as `summary.json["run"]["inputs"]`
  (single source, built once in `_run_meta`), so the snapshot is
  self-contained on handoff. Forward-looking (existing `runs/…` untouched);
  battery check pins `_meta.inputs == run.inputs`.
- **Independent med/alt pages (2026‑11‑30, `feat-indep-med-alt-pages-20261130`):**
  the two modshift iterations (alt = smoothn, med = DV-median) are now
  generated **independently** — a decline on one page no longer short-circuits
  its sibling (matching the TEC reference, where the two are separate
  `modshift_test.py` invocations). Each declined page keeps its own
  `<stem>.declined.json`; job `status: ok` when ≥1 page was produced,
  `declined` only when **every** page declined (or conditioning failed).
  New per-page record fields: `page_status` / `page_reasons`; the report
  gains a "Pages declined (per-page)" section; Jobs-table notes append
  "; <det> declined". Statistics unchanged (fits were always independent);
  forward-looking only (no historical `runs/…` touched — e.g. the 9 S105
  "alt-only" jobs will now report `ok` + 1 page + a per-page `med` decline).
    **Conditioning independence (2026‑12‑28,
    `feat-independent-page-conditioning-20261228`):** independence now holds
    at **both** levels. Previously the smoothn/MES input preparation was a
    single SHARED step: a smoothn underflow (DVT exposes no usable
    out‑of‑transit span) aborted the whole call, so the med page was
    “not built” merely because the alt page ran first. Now the two pages'
    *conditioning* is independent too — the med flux is `1 + LC_DETREND`
    (needs no out‑of‑transit band) and is always computed, so a smoothn
    underflow declines **only the alt page** (its own
    `<alt>.declined.json`) and the med page is still built and evaluated on
    its own merits. Verified on 159169838‑p2 S14‑S86 (0‑OOT DVT):
    alt now `declined` (smoothn) + med now **`ok`** (paged; the 0‑OOT med
    page is the same degenerate class — `tdepth=0`, FRed=0, all‑zero
    significance, Pri/Pri‑Ter/Pri‑Pos red, “degenerate: partner not
    found” note — as the 437 pages already paged ok in the S14‑S86 run,
    so it is paged, not declined). No FRed==0 decline gate was added (it
    would wrongly flip those 437 ok pages). The report’s per‑page
    “not built” column is therefore now 0 on healthy inputs and means
    only “the job errored before this page was built” (infra failure),
    not a conditioning decline. Statistics for valid pages are unchanged
    (bit‑identical except ~1e‑11 BLAS thread‑reorder wobble).
- **`--resume` + `--fits-dir` fix (2026-12-01, `feat-resume-interrupted-batches-20261201`):**
  added `--resume` to the wrapper for recovering an **interrupted batch**:
  re-launch the same `--csv` + `--workdir`; a job whose outputs are already
  complete on disk (each of `alt`/`med` settled into a page `.pdf` **or** its
  own `<stem>.declined.json`) is re-derived from those disk facts and **not
  re-run**, while an incomplete job (a page missing with no decline record) is
  re-run — so the run's `summary.json` / `summary.md` / `run.config.yaml` /
  `modshift_stats.csv` are then written covering the whole batch. Resumed
  records carry `resumed_from_disk: true` + `wall_s: null` (nothing to time);
  their `modshift_stats.csv` statistics are read from the on-disk
  `.stats.json` (the `dv_xml`/`dvt_fits` provenance columns are left blank, as
  the products were not re-resolved). The report excludes null-wall jobs from
  its timing averages and surfaces the resumed count. Also fixed a latent bug:
  `group_tasks` stored `--fits-dir` under key `fits_dirs2` (read by nothing),
  so user DVT/FITS dirs were silently dropped before the driver — now
  `fits_dirs`. Tests: `tests/agent/s105_resume_20261130/` (classification vs
  the real 762-TCE run + a synthetic offline e2e). Used to complete the
  interrupted S105 run `runs/tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-30-2026_1435`
  (761/762 were on disk before the node outage; only 4 jobs re-ran).
- **Decline-guard (2026‑11‑25, `fix-decline-empty-oot-detrend-20261125`):** a
  DVT whose PDCSAP flux is valid *only* in‑transit (empty out‑of‑transit band)
  previously made `detrend_with_smoothn_edgefix` crash with
  `IndexError … size 0` (the reference `code/fluxts_conditioning.py`+
  `code/smoothn.py` do the same).  Now raised as a clean `SmoothnUnderflow`
  → driver **exit 3** → `status: declined` (reason + `<stem>.declined.json`).
  No-op for well‑populated inputs (S105's 3 `error` jobs are this class; a
  re‑run would now yield 3 declined).  See
  `tests/agent/s105_smoothn_empty/diag_smoothn_empty.py` for the replay.
- **Known residual deltas (all by policy / latent, no action): remaining
  flip‑cohort deltas are the documented F23 policy class (the port does
  **not** replicate the TEC sesMes / flux‑triage vetoes — ratified
  documentation‑only); a handful of fit‑basin TCEs where the two chains'
  trapezoid fits settle seconds apart in To (TEC reference behaviour,
  quantified in `runs/analysis/relerror_1k_tevmit_20261109/`); report‑only items F20
  (TEC `BIN_NOERR` display quirk — not ported) and F25 (`_fmt` stays
  in‑house, pinned by the P3 battery).
- **TODO: nothing blocking the port.** Optional: (a) a full 1k re‑run if
  refreshed full‑precision artifacts are ever needed — expect **only**
  ~1e‑10 last‑digit shifts (thread state), no verdict changes; (b) keep the
  P3 battery (`tests/agent/port_review_battery/`) + probes green whenever the
  engine or config moves; (c) at deploy, keep ≥10 % node resources free and
  decide per run whether `--use-latest-dv-products` is wanted (default off
  = user/portal pair as‑is, with staleness surfaced by the note).

## Outputs
- When creating CSV files, always add a header with metadata like timestamp, which script generated the CSV file, parameters used, and column definitiions. All header rows should start with "#".

## Directory Structure
- `code/` - Contains TEC's pipeline code. Treat the `code/` and `doc/` directories as strictly READ-ONLY. Do not attempt to refactor or modify the ground-truth TEC pipeline UNLESS I SAY SO.
- `doc/` - Contains TEC's pipeline documentation.
- `inhouse/` - Contains our code and documentation.
- `inhouse/docs/` - Useful documentation. `inhouse/docs/running_tec_pipeline.md` explains how to run the TEC pipeline; `inhouse/docs/modshift_page.md` explains the modshift page that our code produces; `inhouse/docs/inhouse_page_wrapper.md` explains how to run the TEC pipeline wrapper code that we have written.
- `scripts/` - Shell scripts needed for environment installation, along with miscellaneous scripts. 
- `tests/` - Contains test scripts. `tests/agent` contains scripts created by AI agent. Organize the scripts into subfolders based on what they do. Only write scripts to `inhouse` if these are general scripts for the modshift port pipeline.
- `runs/` - Output from running the code. Results of runs for both inhouse pipeline and TEC should be stored here and not any temporary directory. Only intermediate files and data should go into a temporary directory.
- `data/` - Contains inputs used to run either the TEC pipeline or our code (e.g., light curve files, CSV TCE tables, DV TCE FITS files). In `data/tec_run_inputs_10-15-2026_1056.csv` there is a set of TCEs to compare outputs/results from running our code vs running the TEC pipeline.

## Data Handling Guardrails
- Do not attempt to read or print the entirety of large FITS or CSV files. Use tools like pandas.read_csv(..., nrows=5) or astropy.io.fits.info() to inspect file structures.