# How to run the in-house modshift pipeline — inputs, steps, outputs

How-to reference for the **in-house pipeline**: given a CSV list of SPOC
TCEs and SPOC products, it produces, per TCE, the two modshift pages
(`_med` / `_alt`) plus all page statistics — with **no** TEC production
chain (no gather / resample / SES / flux triage / federation, no C++
`modshift`), using the self-contained in-house engine
([`inhouse/modshift_tess.py`](../modshift_tess.py) → [`inhouse/modshift_page.py`](../modshift_page.py)).

> **Official reference path (2026-11-02 pass).** The official SME-50
> in-house pass ran this one batch command
>
> ```bash
> uv run python inhouse/inhouse_page_wrapper.py \
>   --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
>   --workdir <batch workdir> \
>   --cache-dir <shared MAST product cache> \
>   --nproc 8 --retries 3 --timeout-s 3600
> ```
>
> The 6 rows that hit the driver's per-job wall timeout completed in the
> **same pass** by re-running exactly the failed rows (logs
> `workdir_midtifix_pending1.log` / `pending5.log`). Durable in-house
> artifacts live at `runs/analysis/tec_chain_sme50_20261029/inhouse/` (see that
> directory's README); full reproduction steps in
> [`inhouse/docs/iterations/sme50_modshift_parity_report.md`](iterations/sme50_modshift_parity_report.md) §9.

## What runs what — two wrappers, one contract

| script | what it runs |
|---|---|
| [`inhouse/inhouse_page_wrapper.py`](../inhouse_page_wrapper.py) | **the in-house pipeline** — page stage only: ephemeris + flux → the two modshift pages + statistics |
| [`code/tec_chain_wrapper.py`](../../code/tec_chain_wrapper.py) | the **reference TEC production chain** (C++ `modshift`), incl. flux-triage vetting; it *reuses* the in-house CSV contract and product-acquisition layer by design (it imports `TceRow`, `parse_csv`, `resolve_seed_xml` from the [`inhouse/tec_page_wrapper.py`](../tec_page_wrapper.py) compatibility shim, which re-exports them from [`inhouse/inhouse_page_wrapper.py`](../inhouse_page_wrapper.py); plus `tec_products`) |

Naming note: the in-house wrapper was called [`tec_page_wrapper.py`](../tec_page_wrapper.py) (the
TEC-side paired half) until it was renamed [`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py)
(2026‑11‑02). The read-only [`code/`](../../code/) boundary is kept working by the thin
compatibility shim [`inhouse/tec_page_wrapper.py`](../tec_page_wrapper.py) — [`code/`](../../code/) itself is
untouched. Read the wrapper doc's "Which wrapper runs what?" table
([`inhouse/docs/inhouse_page_wrapper.md`](inhouse_page_wrapper.md)) for the full pairing.

Companion references:

- [`inhouse/docs/inhouse_page_wrapper.md`](inhouse_page_wrapper.md) — detailed CLI reference for the in-house wrapper
- [`inhouse/docs/modshift_page.md`](modshift_page.md) — panel-by-panel spec of the pages produced
- [`inhouse/docs/stat_tests.md`](stat_tests.md) — definitions of the 15 statistics
- [`inhouse/docs/running_tec_pipeline.md`](running_tec_pipeline.md) — the TEC pipeline (ground truth)

## 0. Set up the environment (one command) — do this first

From a clean clone, create the Python environment with the single script at
the repo root (bootstraps [uv](https://docs.astral.sh/uv/) if missing,
fetches CPython 3.12 if absent, builds `.venv`, installs the locked
dependency set from [`pyproject.toml`](../../pyproject.toml) + `uv.lock`, and sanity-imports every
top-level package):

```bash
bash scripts/setup_env.sh           # create/refresh .venv (idempotent)
bash scripts/setup_env.sh --fresh   # optional: delete .venv first, then recreate
```

Then run everything with that interpreter — **not** the system `python`:

```bash
uv run python inhouse/inhouse_page_wrapper.py --csv <tce_list.csv> --dry-run
# (or `source .venv/bin/activate` and then use `python`)
```

That is the whole setup: plain Python + files under [`code/`](../../code/), **no build
step**. Only after the environment exists do the run commands in §3 work.

**Optional convenience ([direnv](https://direnv.net/)).** If direnv is hooked
into your shell, the committed [`.envrc`](../../.envrc) activates the
environment automatically on every `cd` into the repo — one‑time:
`eval "$(direnv hook bash)"` in `~/.bashrc`, then `direnv allow` in the
repo.  With or without direnv, `bash scripts/setup_env.sh` + `uv run …` above
is the complete, canonical flow — direnv is never a requirement.

## 1. Inputs

**TCE list (CSV)** — header row required, one row per TCE:

| column | required | meaning |
|---|---|---|
| `uid` | yes | TCE id `<tic_id>-<planet_number>_S<start>[-end]` (e.g. `12345678-1-S2-6`) |
| `target_id` | yes | TIC id (numeric); must match the tic in `uid` |
| `sector_run` | yes | the sector run `<start>-<end>` (or single sector); must match the `uid` parse |
| `mode` | yes* | `2min` or `ffi` — selects the SPOC product family. *If the column is absent entirely, a `--mode` CLI value is used for all rows |
| `planet` | no | planet number; overrides the `uid`-parsed value |
| `sectors` | no | explicit federated sector list (e.g. `"S55,S75,S82"`); **overwrites** the DV XML's `sectorsObserved` |

A real 50-row input: `data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv`.

**SPOC products**, resolved per file in the order **user dirs → MAST cache →
live MAST download** (shared layer: [`inhouse/tec_products.py`](../tec_products.py)):

- the run's **DV XML** (`…dvr.xml`) — the ephemeris seed (period / epoch /
  duration / depth + limb darkening);
- the run's **DV‑TCE FITS** (`…dvt.fits`) — the same run, **paired by the
  dvnum** in the name (XML and DVT share it; FFI's version is instead the
  fixed `_tess_v1_` token). This pair is the **only automatic flux input**
  (the DVT input contract, ratified 2026‑11‑20): per‑sector auto
  reconstruction was removed, and a run pair that cannot be resolved fails
  *that job only* with a clean setup ERROR. The `lc_fallback_product` /
  driver `--lc` route remains an **explicit manual parity tool** (never a
  batch input).

`2min` and `ffi` correspond to different SPOC filename conventions — the
mode is a *family selector* (same-family products preferred, pairings and
newest-reprocessing-run rules in [`inhouse_page_wrapper.md`](inhouse_page_wrapper.md) §"Mode and SPOC
families"). With local products: `--xml-dir … --fits-dir … --local-only`
(zero network); without, the wrapper downloads into `--cache-dir`.

The MAST product cache (`--cache-dir`, default the repo-root
`_mastrace_cache/`) is a **shared optional artifact, not a required input**:
the pipeline runs fully offline with local products
(`--xml-dir/--fits-dir/--local-only`), and otherwise downloads into the cache
on first use. It is git-ignored (like `data/`, `runs/`); one SME can point
every other at the same directory to reuse the downloads. See §0.

## 2. Steps (per job)

Each (target, sector-run, planet, mode) job runs in its own worker process:

1. **Seed** — select the run's DV XML: the newest SPOC reprocessing run
   that carries the TCE record for that planet (highest `pipelineTaskId`);
   then the F2 dvnum check (portal newest dvnum of that run: local wins +
   `dvnum-stale` note, or `--use-latest-dv-products` upgrade — see
   [`inhouse_page_wrapper.md`](inhouse_page_wrapper.md) §"dvnum freshness");
2. **Sectors** — the CSV `sectors` column, else the seed XML's
   `sectorsObserved` bitmask (restricted to the run range), else
   auto-discovery of sectors with a local/ cached DV product;
3. **Flux** — the run's DV‑TCE FITS, paired to the seed XML by dvnum;
4. **Engine** — both branches: `alt` (smoothn altDetrend, iteration 2) and
   `med` (DV median-filtered `1 + LC_DETREND`, iteration 1): conditioning →
   trapezoid fit ([`inhouse/trpz_fit.py`](../trpz_fit.py), a verbatim port of the TEC-chain
   minimiser) → page render + statistics. A TCE with no usable in-transit
   model (flat/zero-depth, no in-transit points, or a non‑positive depth
   seed) is **declined** (driver exit 3, `<stem>.declined.json`,
   `status: declined`) — an expected no‑page, not an error.

   The two pages are **independent** at BOTH the page and the conditioning level:
   a per‑page decline (flat model, no usable fit) never short‑circuits the
   sibling, and each page’s *conditioning* is independent too — the med flux is
   `1 + LC_DETREND` (needs no out‑of‑transit band), so a smoothn underflow on the
   alt branch declines **only the alt page** (its own `<alt>.declined.json`) and the
   med page is still built and evaluated on its own merits. A 0‑OOT DVT therefore
   yields alt `declined` + med `ok` (paged; the med page is the same degenerate
   tdepth=0 / FRed=0 / all‑zero‑significance class the pipeline already pages as
   ok), not “not built”. The report’s per‑page “not built” column is now 0 on
   healthy inputs and means only “the job errored before this page was built”.


What each page panel and each of the 15 statistics exactly is:
[`inhouse/docs/modshift_page.md`](modshift_page.md) and [`inhouse/docs/stat_tests.md`](stat_tests.md).

## 3. Running

```bash
# 1) see the plan (parse + group + print, run nothing)
uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --dry-run

# 2) the batch (default: DV-XML sectors, MAST as needed)
uv run python inhouse/inhouse_page_wrapper.py \
    --csv tce_list.csv --workdir <workdir> --nproc 8
```

Key options (full table in [`inhouse_page_wrapper.md`](inhouse_page_wrapper.md) §3): `--xml-dir` /
`--fits-dir` (repeatable, searched before MAST), `--cache-dir`, `--mode`,
`--sectors`, `--local-only`, `--retries`, `--timeout-s` (per-job wall
timeout, default 1800 s), `--label`, `--timing` (per-stage wall times in
`summary.json` + a batch cost-centre table), `--config` (a tunable-parameter
file — see below), `--dry-run`, and `--resume` (resume an interrupted batch:
already-complete jobs — each detrend settled into a page or its own decline
record — are re-derived from disk and not re-run, so the final `summary.json`
/ `summary.md` / `run.config.yaml` / `modshift_stats.csv` cover the whole batch
again; incomplete jobs still run; see [`inhouse_page_wrapper.md`](inhouse_page_wrapper.md) §3).

**Tunable parameters ([`inhouse/config.yaml`](../config.yaml)).** Every decision the engine makes
that is **not** forced by the input data — the statistical-test red-flag
thresholds, the window/search parameters, the detrending/conditioning arguments,
the trapezoid-fit settings (incl. the RNG **parity seed**), and the
fallback-model / page-rendering knobs — is explicit in one documented file,
[`inhouse/config.yaml`](../config.yaml) (one commented section per stage), with **no hidden
literals**. Defaults are the bundled file, whose values equal the parity-verified
engine defaults (`inhouse/config.py DEFAULTS`). Override any **subset** of keys
with `--config OTHER.yaml` (absent keys fall back to defaults; a typo or type
error is a **hard error**, never silently ignored). **Every run ships its
effective config**: `<page-stem>.config.yaml` is written next to the PDFs
(resolved values + provenance) and the resolved config is embedded in each
`<page>.stats.json` (`config` / `config_source`), so the page, the statistics
and their knobs travel together into handoff. The full knob table and the
`(parity)` semantics are in [`configuration.md`](configuration.md).

Exit codes: `0` all jobs produced pages **or were declined** (a legitimate
no‑page, `status: declined`, counted in `n_declined`); `1` some job failed
(`status: error`; the failure is isolated to that job and recorded in
`summary.json` with its log path); `2` CSV/argument error.

**Timeout pattern (used in the official pass).** A row whose job hits
`--timeout-s` fails *that job only*. The established practice is to re-run
exactly the failed rows in the same pass, keep the re-run logs with the run's
artifacts, and use the re-run completion times — not the timeout — for any
per-row timing analysis (see the `workdir_midtifix_*` logs in
`runs/analysis/tec_chain_sme50_20261029/inhouse/`).

### 3a. Prefetch the MAST products first (recommended for large / multi-sector batches)

For a large TCE table the dominant, rate-limited cost is the MAST download of
the (per-TIC) federated DV-TCE FITS — each ~50–100 MB.  That volume is bounded
by the number of **distinct (TIC, sector-run)** pairs in the table, not by the
number of TCE jobs (every planet of a TIC shares its TIC's one DVT + seed XML).
[`prefetch_products.py`](../prefetch_products.py) lets you do that download in
a dedicated phase at a concurrency you control, and then run the engine with
**zero** further MAST calls:

```bash
# 1) dry run: resolve the (seed XML, DVT) pair for every (TIC, run) and
#    report what is missing — no download
uv run python inhouse/prefetch_products.py \
    --csv tce_list.csv --list-missing

# 2) download everything that is not already cached (idempotent + resumable —
#    re-run across as many windows as you like; done products are skipped)
uv run python inhouse/prefetch_products.py \
    --csv tce_list.csv --cache-dir _mastrace_cache \
    --parallelism 8 --retries 5

# 3) run the batch offline on the warm cache (no MAST contact at all)
uv run python inhouse/inhouse_page_wrapper.py \
    --csv tce_list.csv --workdir <workdir> --nproc 8 \
    --local-only --cache-dir _mastrace_cache
```

`prefetch_products.py` reuses the pipeline's own `tec_products` primitives, so
product **selection** and the on-disk **layout** are exactly what the batch
reads: the DVT is the `-<dvnum>_dvt.fits` pair of the seed `-<dvnum>_dvr.xml`
(`run_dvt_name`), stored at `<cache>/tess_phot_<tic16>/<dvt>` while the seed
XML sits flat under the cache root.  Downloads go through the F26
single-downloader (per-destination lock, unique in-flight stream, atomic
rename, bounded retries), so a MAST blip degrades to "a few names still
missing" to re-run, never a torn product.  Key options: `--parallelism`
(concurrent MAST transfers from this machine — keep it modest to avoid
triggering MAST/portal throttling on your IP), `--retries`, `--timeout-s`,
`--local-dirs` (extra product dirs to honour), `--list-missing` (resolve +
report only), `--manifest` (per-unit CSV report; defaults to
`<cache-dir>/prefetch_manifest_<ts>.csv`).

**Local products that are gzip-compressed.** Some TSOP product exports ship
the DV products compressed (`…_dvt.fits.gz` / `…_dvr.xml.gz`).  Point
`--xml-dir` / `--fits-dir` at those library directories and the batch uses
them as a **first-class local source**: when a job's product is found only in
`.gz` form, the wrapper expands it into the canonical cache location on
first use (`tec_products.decompress_to`: per-destination lock, unique
in-flight stream, atomic rename, dedup-first — so pool workers can never
race on a file, a partial expansion never masquerades as a product, and the
work is done exactly once) and proceeds with the uncompressed exact-name
product.  The decompressed data lands in the usual cache layout (seed XML
flat under the cache root; DVT under `tess_phot_<tic16>/`), and under
`--local-only` this is local-to-local, so **no MAST contact at all**:

```bash
# S1-S96 on a compressed local library, resuming the interrupted batch:
# products decompress on first use into _mastrace_cache, zero MAST calls
uv run python inhouse/inhouse_page_wrapper.py \
    --csv tess2018206190142-s0001-s0096…-tce-table.csv \
    --workdir <same run workdir> --nproc 16 --resume \
    --local-only --cache-dir _mastrace_cache \
    --xml-dir <…/multi-sector-1-sector-96/dv-results> \
    --fits-dir <…/multi-sector-1-sector-96/dv-time-series>
```

Optionally front-load the (one-time) expansion out of the batch window with
[`decompress_local_products.py`](../decompress_local_products.py) — the **bulk
pre-warm variant of the same step** (same primitive, so the two never race):
`--src <dv-results> --src <dv-time-series> --into-cache _mastrace_cache
--list-only` previews (per-file manifest, `#`-header) before you commit to
the write.  (Standalone driver: `--dvxml` accepts `.xml.gz` directly; the
`.fits` DVT reads cleanly as `.gz` via astropy — but for the batch, the
decompress-on-first-use path is the supported, parity-safe route.)

## 4. Outputs

Per-job folder (example `64214215-1_S55-82`, mode `2min`) — the per-target
job folders live under the run's **`targets/`** subfolder, so the run-level
artifacts sit unambiguously at the workdir root:

```
workdir/
  targets/
    0000000064214215_S55-82_2min/
      modshift_0000000064214215_01_S55-82_2min_alt.pdf        # altDetrend (iteration 2)
      modshift_0000000064214215_01_S55-82_2min_alt.stats.json
      modshift_0000000064214215_01_S55-82_2min_med.pdf        # median detrend (iteration 1)
      modshift_0000000064214215_01_S55-82_2min_med.stats.json
      timing_p01.json                                          # per-stage wall times — planet-named (F27):
                                                               #   one per candidate job
      run_S55-82_2min_p1.log                                   # driver console output
  summary.json                                                 # per-job status (ok/declined/error)
                                                               #   + a run-level manifest (the `run` key)
                                                               #   + <stem>_alt.declined.json for declined jobs
  summary.md                                                   # human-readable companion (setup,
                                                               #   target/TCE tally, avg time per TCE,
                                                               #   failure categories, per-job table)
  run.config.yaml                                              # this run's effective config (defaults + any --config)
                                                               #   + the CLI invocation (_meta.inputs: nproc,
                                                               #     mode, local_only, csv, dirs, ...)
```

- **`summary.md`** — the **human-readable companion** to `summary.json`,
  written right next to it (generated by
  [`inhouse/modshift_run_report.py`](../modshift_run_report.py)): the run setup (run dir name + path,
  the TCE-list CSV actually used, start / wall time, host, worker count,
  product-source policy, engine config + snapshot, git commit), the tally
  by **target** and by **TCE** (ok / declined / failed), the **average
  processing time per TCE** (and the ok-TCEs-only average), **failure counts
  per category** (decline reasons; setup-error categories with the affected
  TICS), and the Jobs section (declined/errored TCEs as full rows; ok TCEs
  with a note summarized by note signature; no-note ok count).  The
  **complete one-row-per-TCE listing** (status, wall time, output dir, note)
  is the companion **`jobs.csv`** in the same folder (with the project's
  `#`-metadata CSV header).  Both are convenience views — `summary.json`
  remains the authoritative record.
- `summary.json` records **per job**: the data sectors used, seed XML path +
  SPOC `pipelineTaskId` + **dvnum** (+ the `dvnum-stale` / `dvnum-upgraded`
  F2 note when it fired), the run **DVT** choice (path, name/dvnum) —
  family-fallback notes, output pages, wall time, status (`ok` / `declined`
  / `error`), declined provenance pointer, and error — **and a
  run-level `run` block** with: wall-clock `started_utc` / `ended_utc` /
  `duration_wall_s`, the host/python/cwd, the full CLI **inputs**, the **tally**
  (`n_tasks`, `n_ok`, `n_declined`, `n_error`, `n_pages`, per-mode breakdown), the per-job
  timing distribution, the **config** used (source + `overrides_from_defaults`
  + the `run.config.yaml` snapshot), and best-effort **git** identity.
- `run.config.yaml` — a copy of the **effective configuration for the whole
  run** (the resolved engine knobs: defaults + any `--config` overrides), with a
  `_meta` provenance block (source, git commit, timestamp, override count, and
  the **CLI invocation** under `_meta.inputs` — nproc, mode, local_only,
  retries, timeout, csv, workdir, cache-dir, extra dirs — the same dict the
  `run.inputs` block of `summary.json` carries). It
  travels with the run so the two main products (`summary.json`,
  `modshift_stats.csv`) are self-documenting: full spec in
  [`configuration.md`](configuration.md).
- `modshift_stats.csv` — written into the workdir after the batch: one row
  per TCE, `alt` then `med` stat blocks (spec + standalone re-emitter:
  [`inhouse/modshift_stats_csv.py`](../modshift_stats_csv.py)).
- **Multi-launch batches** (rows accumulated over several launches — the
  SME-50 case): the per-TIC job dirs are the truth; regenerate the combined
  stats CSV with

  ```bash
  uv run python inhouse/batch_stats_csv.py \
      --workdir runs/analysis/tec_chain_sme50_20261029/inhouse \
      --cache <shared MAST product cache> \
      -o  runs/analysis/tec_chain_sme50_20261029/comparison/inhouse_50_stats.csv
  ```

- **Official batch layout:** `runs/analysis/tec_chain_sme50_20261029/` —
  [`inhouse/`](../) (45 job dirs + `summary.json` + persisted driver logs),
  `tec/` (the TEC chain), `comparison/` (cross-pipeline deliverables).
  See `runs/analysis/tec_chain_sme50_20261029/README.md`.

## 5. Performance (headline)

Official parity report, warm MAST cache, same SPOC products:

| median per TCE | in-house | TEC (core chain steps) | ratio |
|---|---|---|---|
| wall time | **7.3 s** | 1529 s | **~128×** |
| per observed sector | 0.9 s | 123 s | — |

Per-row detail (one run per pipeline per row, all columns described in the
CSV header): `runs/analysis/tec_chain_sme50_20261029/comparison/sme50_time_comparison.csv`.
Why the gap exists (architecture, not Python-vs-C++):
[`inhouse/docs/iterations/speed_inhouse_vs_tec.md`](iterations/speed_inhouse_vs_tec.md). The heavy, serial TEC
part is the `ses_mes` step (133–591 s uncontended) —
[`inhouse/docs/tec_issues/tec_pipeline_issues.md`](tec_issues/tec_pipeline_issues.md) §5.8.

## 6. Known deviations from TEC (read before quoting numbers)

TEC output is the ground truth, and the in-house engine is a mirror; on the
official 50-row set the tally is **23/50 full parity**, with every residual
cell attributed — most are **confirmed TEC-pipeline defects that are
reported, never ported** ([`inhouse/docs/tec_issues/`](tec_issues/)), plus documented
ordering / fit-level differences. Per-row attribution:
[`inhouse/docs/iterations/sme50_modshift_parity_report.md`](iterations/sme50_modshift_parity_report.md).

## See also

- [`inhouse/docs/inhouse_page_wrapper.md`](inhouse_page_wrapper.md) — the detailed in-house wrapper
  reference (CSV contract, full CLI, job outputs, mode/family rules,
  caveats, validation record)
- [`inhouse/docs/running_tec_pipeline.md`](running_tec_pipeline.md) — the TEC pipeline
- [`inhouse/docs/modshift_page.md`](modshift_page.md), [`inhouse/docs/stat_tests.md`](stat_tests.md) — page and
  statistic definitions
