# TESS TEC Modshift Fast-PY

*Author: Miguel Martinho (NASA Ames @ Code TI Data Sciences Group/KBR, Inc.), miguel.martinho@nasa.gov*

**Goal**: The main goal of this project is to provide a port of the TESS-Exoclass (TEC) modshift stage. With that in mind, the efforts focused on replicating the methods and algorithms in the original modshift stage and at the same time strived to optimize the code and as a consequence increase the throughput of the port modshift pipeline.

**Motivation**: The creation of this pipeline was motivated by talks with TESS MIT researchers who wanted to use a combination of ExoMiner results along with the modshift page report produced by the TEC pipeline to vet TESS SPOC TCEs. With that in mind, we strived to replicate those reports without incurring in the quirks/bugs of the original pipeline. This pipeline only replicates the modshift stage of TEC and is by no means a replica of the full pipeline (e.g., centroid offset vetting stage).

**Method**: This work was a collaboration between the researcher and a local open-weights AI/large language agent model. The researcher delineated a plan of action to be executed by the agent. This plan defined goals, successful metrics (e.g., use TEC modshift results as ground truth), course of action when things did not match, coding standards, current "TO DO" list, output data structure standards, guardrails, and codebase overall structure. You can see the guidance file in [AGENTS.md](../AGENTS.md). This was an iterative process that finished when we got to a point where the software was mature enough and was validated against a representative population of TESS SPOC TCEs. The researcher takes full responsibility for the code here provided.

Given a CSV of SPOC Threshold-Crossing Events (TCEs) and SPOC
products, it produces, per TCE, the **two modshift pages** (`_med` / `_alt`)
and **all 15 page statistics**. It mirrors the TEC modshift stage and is
validated against the ground-truth TEC pipeline, which lives in
[code](../code/). Its documentation is in [doc](../doc/) and its README are one
level up [README.md](../README.md).

## Quick start (from a fresh clone)

**Run every command below from the repository root** (the clone's top level).
The environment setup script is at **[setup_env.sh](../scripts/setup_env.sh)** — one level **above**
[inhouse](.), at the repo root. It creates `.venv` there. So the 
`scripts/…`, `./.venv/…`, and `inhouse/…` paths below are all relative to the repo root.
(With [direnv](https://direnv.net/) in your shell the committed
[`.envrc`](../.envrc) activates `.venv` automatically on `cd`; without it,
`uv run …` / `source .venv/bin/activate` after setup is all you need —
direnv is optional.)

**New here? Look at a real output first:** the committed showcase pages for
TIC 64214215 (TOI‑3530) live in [`pages/`](pages/) (`_alt`/`_med`, plus the `_cli`
seed diagnostics, each with its `.stats.json` provenance sidecar) — the page is
defined and walked through, numbers included, in
[`docs/modshift_page.md`](docs/modshift_page.md) §9.

```bash
# 0) set up the Python environment (Python >= 3.12, no build step)
bash scripts/setup_env.sh

# 1) see the plan (parse CSV + group TCEs by target+sector_run+mode); it does not run anything
uv run python inhouse/inhouse_page_wrapper.py --csv <tce_list.csv> --dry-run

# 2) run the modshift port for a batch of TCEs; downloads data from MAST
uv run python inhouse/inhouse_page_wrapper.py \
     --csv <tce_list.csv> --workdir <workdir> --nproc 8 --workdir /path/to/run/directory
```

## Input CSV

Header row required. Columns:

| column      | required | meaning                                                                 |
|-------------|----------|-------------------------------------------------------------------------|
| `uid`       | yes      | TCE unique id `<tic_id>-<planet_number>_S<start>[-end]` — the single-sector form `…_S75` means `start=end=75`; e.g. `12345678-1-S2-6` = TIC 12345678, planet 1, run S2–S6. Trailing tokens are ignored. |
| `target_id` | yes      | TIC id (numeric). Must match the tic in `uid`.                          |
| `sector_run`| yes      | the sector run `<start>-<end>` (or a single `75`). Identifies *which run* the TCE belongs to (seed-XML selection + range for the default sectors). Must match the `uid` parse. |
| `mode`      | yes*     | SPOC search mode `2min` or `ffi` — selects the product family (above) for the seed DV XML **and** its paired run DVT. *If the column is absent entirely, a `--mode` CLI value is used instead (one mode for all TCEs). |
| `planet`    | no       | planet number; overrides the `uid`-parsed value                        |
| `sectors`   | no       | explicit FEDERATED sector list (e.g. `"S55,S75,S82"` — quoted, it contains commas). **Overwrites** the DV XML's `sectorsObserved` information (and auto-discovery). |

Example:

```csv
uid,target_id,sector_run,mode,sectors
7151484-1-S105,7151484,105,2min,
64214215-1-S55-82,64214215,55-82,2min,
12345678-1-S2-6,12345678,2-6,ffi,"2,3,4,5,6"
```

If the same TCE should be run in both modes, list it twice — the two
jobs resolve their respective product families and land in separate
folders under the run's `targets/` folder
(`targets/…_S55-82_2min/`, `targets/…_S55-82_ffi/`).

## Usage

```bash
# default: DV-XML sectorsObserved, MAST as needed:
uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --workdir /data/tec_out --nproc 4 --workdir /runs/your-run-name

# user-supplied product directories (no MAST downloads):
uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --nproc 4 --workdir /runs/your-run-name \
    --xml-dir /data/dvxml --fits-dir /data/tess_phot --local-only

# several dirs per data product type (all searched, in order):
uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --workdir /runs/your-run-name \
    --fits-dir /data/spoc_r4 --fits-dir /data/spoc_r5 \
    --xml-dir  /data/dvxml   --cache-dir /data/mastrace

# CSV without a mode column for every TCE:
uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --mode 2min --workdir /runs/your-run-name

# explicit data sectors for every job (overrides the DV XML):
uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --sectors S55,S75,S82 --workdir /runs/your-run-name

# parse + group + print the plan, run nothing:
uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --dry-run
```

**For a detailed explanation please read the full manual:**
[running_inhouse_pipeline.md](docs/running_inhouse_pipeline.md).

- **Zero-network run:** add `--xml-dir … --fits-dir … --local-only`.
- **Resume an interrupted batch:** re-launch the **same `--csv` + `--workdir`**
  with `--resume`. Jobs whose outputs are already complete on disk (each of the
  `alt`/`med` detrends settled into a page `.pdf` *or* its own
  `<stem>.declined.json`) are re-derived from disk and **not re-run**; incomplete
  jobs (a page missing with no decline record) still run. The final
  `summary.json` / `summary.md` / `run.config.yaml` / `modshift_stats.csv` then
  cover the whole batch again. Resumed jobs carry `resumed_from_disk: true` and
  `wall_s: null` (nothing to time); see [`docs/inhouse_page_wrapper.md`](docs/inhouse_page_wrapper.md) §3.
- **SPOC products** come from local dirs → the MAST cache → a live MAST
  download. The MAST cache is **optional**; point
  `--cache-dir` at a shared location to reuse SPOC downloads across runs/machines.
- **Tunable parameters** — the red-flag thresholds, window/search parameters,
  detrending/conditioning arguments, trapezoid-fit settings and rendering knobs
  all live in **[`config.yaml`](config.yaml)**. Override a subset with `--config OTHER.yaml`, 
  and **every run ships its resolved
  config + manifest** — `run.config.yaml` (the run's effective config + its CLI
   invocation under `_meta.inputs`) at the top
   of the workdir, the per-page `<page>.config.yaml` next to the PDFs, the config
   embedded in each `.stats.json`, and a run manifest (start/end, duration,
   success/failure tally, inputs, git) in `summary.json` — plus the
   human-readable companion `summary.md` (setup, target/TCE tally,
   per-TCE average time, failure categories, per-job table) written
   next to it.
  Full knob table: [`docs/configuration.md`](docs/configuration.md).
- **Exit codes:** `0` all jobs produced pages **or were legitimately
  declined** (the TCE genuinely has no pageable in-transit model) · `1` some job
  failed (isolated; see `summary.json` + its log) · `2` CSV/argument error.
  (`declined` jobs are an expected scientific outcome, not failures.)

## When things go wrong — diagnose, fix, prevent

> The driver runs each TCE in its own subprocess and records **every** job's
> outcome in `summary.json` (and the human-readable `summary.md` next to it)
> plus a per-job log, so "some TCEs did not page" is
> survivable, not catastrophic. Almost every "failure" you will meet is one of
> two things: **(A) the correct scientific answer** (that TCE genuinely has no
> in-transit signal), or **(B) you squeezed the machine too hard** (resource
> exhaustion). Very few are bugs. Classify before you "fix."

### Read what actually happened

1. **Report** — `workdir/summary.md`: the human-readable run report (setup,
   target/TCE tally, avg time per TCE, failure categories, per-job table).
   The same facts as a machine-readable record live in `workdir/summary.json`
   (the `run.tally` block: `n_tasks` / `n_ok` / `n_declined` / `n_error`, and
   each job's `status`: `ok` / `declined` / `error`).
2. **Per job** — `workdir/targets/<ticket>_S<run>_<mode>/run_<run>_<mode>_p<planet>.log`
   is the driver's captured output; the real reason (a Python traceback, or a
   one-line verdict) is at the **bottom**.
3. **Classify** each non-ok TCE with the table below — then act.

### Classify each non-ok TCE

| Symptom (log / exit) | What it means | Do this |
|---|---|---|
| `status: ok` | paged | nothing |
| `status: declined` (driver exit 3) — final line **"flat/zero-depth model: no in-transit signal"** | **Correct, expected.** That TCE has no in-transit signal, so all 15 statistics are undefined. The C++ ground truth emits all-zeros + a NaN convolved profile here (it even breaks its own gnuplot); the port **declines** (writes `<stem>.declined.json`) rather than emitting a fabricated zero TCE. | **Count it as a no-page TCE. Do not "fix" it into a page** — that would diverge from TEC. See the note in §"right answer" below. |
| `status: declined` (driver exit 3) — final line **"model-shift failed: no in-transit points for the fitted trapezoid"** | **Correct, expected (rare).** The trapezoid fit wandered into a spurious solution (measured once: a ≈2927-day period on a 1979-day span, `Bounded Vals Bad`) with zero in-transit points. The C++ ground truth returns early with an all-zero stat TCE here, so "undefined statistics" is the faithful answer; the port declines. | **Count it as a no-page TCE** (same treatment as the flat TCE). Seen on 1 of 1000 TCEs (TIC 428251130, S14–86 1k sample, 2026‑11‑07). |
| `status: declined` (driver exit 3) — final line **"trapezoid fit produced no usable solution … (no valid positive depth seed, or the minimiser did not converge)"** | **Correct, expected.** Either the DV-XML depth seed is ≤ 0 (the fabricated dip/2e-3 seed was removed by the ratified F19 policy — TEC does **not** page these), or the minimiser failed. No depth-0/fabricated-depth pages are emitted. | **Count it as a no-page TCE.** Provenance: `<stem>.declined.json` in the job's out_dir (TIC 342332827 S14–86 p2 class). |
| `status: error` — *some other* traceback (driver exit 1) | A real issue (an in-house bug, or a bad input TCE). | Read that job's log; reproduce the single TCE with `--nproc 1 --timeout-s <bigger>`; triage against [`docs/`](docs/). |
| `driver exit=-9` | The **OS killed** the worker (Linux OOM killer / cgroup memory limit). | It is resource exhaustion — go to the next section. |
| **"timed out after Ns"** | The job hit the per-job wall cap (`--timeout-s`, default **1800 s**). | Either genuinely slow, or thrashing. Rule out thrashing in the next section. |

The document [failure_modes_additional_info.md](docs/failure_modes_additional_info.md) contains more detail information on failure modes.

## Documentation map

| file | role |
|---|---|
| **[`inhouse/README.md`](README.md) (this)** | **front door** — what the port is, quick start, **when-things-go-wrong (diagnose / fix / prevent)**, repo map, self-containment |
| **[`docs/running_inhouse_pipeline.md`](docs/running_inhouse_pipeline.md)** | **the how-to (authoritative)** — inputs, per-job steps, all flags, outputs, known deviations |
| **[`docs/inhouse_page_wrapper.md`](docs/inhouse_page_wrapper.md)** | detailed CLI reference + mode / SPOC-family rules |
| **[`docs/README.md`](docs/README.md)** | table of contents of [`docs/`](docs/) |
| **[`docs/modshift_page.md`](docs/modshift_page.md)** | the two pages defined (plots, the 15-statistics table, binning) |
| **[`pages/`](pages/)** | **the showcase pages** — TOI‑3530 / TIC 64214215 p1 S75, `_alt`/`_med` (plus the `_cli` seed diagnostics), re-rendered 2026‑12‑15 on the current engine with their `<stem>.stats.json` / `.config.yaml` sidecars; the worked example is defined in [`docs/modshift_page.md`](docs/modshift_page.md) §9 |
| **[`docs/stat_tests.md`](docs/stat_tests.md)** | the 15 statistics defined |
| **[`docs/configuration.md`](docs/configuration.md)** | the **tunable parameters** — [`config.yaml`](config.yaml) knob set, `--config`, `(parity)` markers |
| **[`docs/iterations/`](docs/iterations/), [`docs/tec_issues/`](docs/tec_issues/)** | the parity worklog + the TEC-defect reports |
| **[`docs/failure_modes_additional_info.md/`](docs/failure_modes_additional_info.md/)** | additional information on failure modes |

## What you need
- **CPython ≥ 3.12** only — plain Python, **no build step / no system packages**.
  Deps (numpy, scipy, matplotlib, astropy, astroquery, lightkurve, h5py, …) are
  pinned in [pyproject.toml](../pyproject.toml) + the committed [uv.lock](../uv.lock).

## Layout (top level)
- **Run it:** [`inhouse_page_wrapper.py`](inhouse_page_wrapper.py) (batch driver) → [`modshift_tess.py`](modshift_tess.py) → [`modshift_page.py`](modshift_page.py)
- **Numerical core:** [`smoothn.py`](smoothn.py) (TEC smoothn, vendored) · [`tec_detrend.py`](tec_detrend.py) (edge-detrend) · [`trpz_fit.py`](trpz_fit.py) (trapezoid fit)
- **Product acquisition:** [`tec_products.py`](tec_products.py) · **config:** [`config.py`](config.py) + [`config.yaml`](config.yaml)
- **Stats / CSV:** [`modshift_stats_csv.py`](modshift_stats_csv.py) · **Run report:** [`modshift_run_report.py`](modshift_run_report.py) (the `summary.md` companion + the complete per-TCE `jobs.csv` listing)
- **Porting shim:** [`tec_page_wrapper.py`](tec_page_wrapper.py) (re-exports the CSV contract also used by the [`code/`](../code/) reference wrapper)
- One-off analysis/reporting tools (page-index builders, bench sampling, SME-50
  one-shot reports) live in **[`tests/agent/`](../tests/agent/)** (organized into folders — see
  [`tests/agent/README.md`](../tests/agent/README.md)), not here.
