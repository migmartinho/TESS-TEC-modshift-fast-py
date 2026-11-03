# How to run the in-house modshift pipeline — inputs, steps, outputs

How-to reference for the **in-house pipeline**: given a CSV list of SPOC
TCEs and SPOC products, it produces, per TCE, the two modshift pages
(`_med` / `_alt`) plus all page statistics — with **no** TEC production
chain (no gather / resample / SES / flux triage / federation, no C++
`modshift`), using the self-contained in-house engine
(`inhouse/modshift_tess.py` → `inhouse/modshift_page.py`).

> **Official reference path (2026-11-02 pass).** The official SME-50
> in-house pass ran this one batch command
>
> ```bash
> ./.venv/bin/python inhouse/inhouse_page_wrapper.py \
>   --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
>   --workdir <batch workdir> \
>   --cache-dir <shared MAST product cache> \
>   --nproc 8 --retries 3 --timeout-s 3600
> ```
>
> The 6 rows that hit the driver's per-job wall timeout completed in the
> **same pass** by re-running exactly the failed rows (logs
> `workdir_midtifix_pending1.log` / `pending5.log`). Durable in-house
> artifacts live at `runs/tec_chain_sme50_20261029/inhouse/` (see that
> directory's README); full reproduction steps in
> `inhouse/docs/iterations/sme50_modshift_parity_report.md` §9.

## What runs what — two wrappers, one contract

| script | what it runs |
|---|---|
| `inhouse/inhouse_page_wrapper.py` | **the in-house pipeline** — page stage only: ephemeris + flux → the two modshift pages + statistics |
| `code/tec_chain_wrapper.py` | the **reference TEC production chain** (C++ `modshift`), incl. flux-triage vetting; it *reuses* the in-house CSV contract and product-acquisition layer by design (it imports `TceRow`, `parse_csv`, `resolve_seed_xml` from the `inhouse/tec_page_wrapper.py` compatibility shim, which re-exports them from `inhouse/inhouse_page_wrapper.py`; plus `tec_products`) |

Naming note: the in-house wrapper was called `tec_page_wrapper.py` (the
TEC-side paired half) until it was renamed `inhouse_page_wrapper.py`
(2026‑11‑02). The read-only `code/` boundary is kept working by the thin
compatibility shim `inhouse/tec_page_wrapper.py` — `code/` itself is
untouched. Read the wrapper doc's "Which wrapper runs what?" table
(`inhouse/docs/inhouse_page_wrapper.md`) for the full pairing.

Companion references:

- `inhouse/docs/inhouse_page_wrapper.md` — detailed CLI reference for the in-house wrapper
- `inhouse/docs/modshift_page.md` — panel-by-panel spec of the pages produced
- `inhouse/docs/stat_tests.md` — definitions of the 15 statistics
- `inhouse/docs/running_tec_pipeline.md` — the TEC pipeline (ground truth)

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
live MAST download** (shared layer: `inhouse/tec_products.py`):

- the run's **DV XML** (`…dvr.xml`) — the ephemeris seed (period / epoch /
  duration / depth + limb darkening);
- the per-data-sector **DV-TCE FITS** (`…dvt.fits` preferred over `…vt.fits`).

`2min` and `ffi` correspond to different SPOC filename conventions — the
mode is a *family selector* (same-family products preferred, pairings and
newest-reprocessing-run rules in `inhouse_page_wrapper.md` §"Mode and SPOC
families"). With local products: `--xml-dir … --fits-dir … --local-only`
(zero network); without, the wrapper downloads into `--cache-dir`.

**Environment.** `bash scripts/setup_env.sh` creates `.venv` from
`pyproject.toml` + `uv.lock` (uv-managed; PEP 8, Python ≥ 3.12); run
everything with `./.venv/bin/python`.

## 2. Steps (per job)

Each (target, sector-run, planet, mode) job runs in its own worker process:

1. **Seed** — select the run's DV XML: the newest SPOC reprocessing run
   that carries the TCE record for that planet (highest `pipelineTaskId`);
2. **Sectors** — the CSV `sectors` column, else the seed XML's
   `sectorsObserved` bitmask (restricted to the run range), else
   auto-discovery of sectors with a TCE FITS product;
3. **Flux** — the DV-TCE FITS of each data sector;
4. **Engine** — both branches: `alt` (smoothn altDetrend, iteration 2) and
   `med` (DV median-filtered `1 + LC_DETREND`, iteration 1): conditioning →
   trapezoid fit (`inhouse/trpz_fit.py`, a verbatim port of the TEC-chain
   minimiser) → page render + statistics.

What each page panel and each of the 15 statistics exactly is:
`inhouse/docs/modshift_page.md` and `inhouse/docs/stat_tests.md`.

## 3. Running

```bash
# 1) see the plan (parse + group + print, run nothing)
./.venv/bin/python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --dry-run

# 2) the batch (default: DV-XML sectors, MAST as needed)
./.venv/bin/python inhouse/inhouse_page_wrapper.py \
    --csv tce_list.csv --workdir <workdir> --nproc 8
```

Key options (full table in `inhouse_page_wrapper.md` §3): `--xml-dir` /
`--fits-dir` (repeatable, searched before MAST), `--cache-dir`, `--mode`,
`--sectors`, `--local-only`, `--retries`, `--timeout-s` (per-job wall
timeout, default 1800 s), `--label`, `--timing` (per-stage wall times in
`summary.json` + a batch cost-centre table), `--dry-run`.

Exit codes: `0` all jobs produced pages; `1` some job failed (the failure
is isolated to that job and recorded in `summary.json` with its log path);
`2` CSV/argument error.

**Timeout pattern (used in the official pass).** A row whose job hits
`--timeout-s` fails *that job only*. The established practice is to re-run
exactly the failed rows in the same pass, keep the re-run logs with the run's
artifacts, and use the re-run completion times — not the timeout — for any
per-row timing analysis (see the `workdir_midtifix_*` logs in
`runs/tec_chain_sme50_20261029/inhouse/`).

## 4. Outputs

Per-job folder (example `64214215-1_S55-82`, mode `2min`):

```
workdir/
  0000000064214215_S55-82_2min/
    modshift_0000000064214215_01_S55-82_2min_alt.pdf        # altDetrend (iteration 2)
    modshift_0000000064214215_01_S55-82_2min_alt.stats.json
    modshift_0000000064214215_01_S55-82_2min_med.pdf        # median detrend (iteration 1)
    modshift_0000000064214215_01_S55-82_2min_med.stats.json
    timing.json                                              # per-stage wall times
    run_S55-82_2min_p1.log                                   # driver console output
  summary.json                                               # per-job status, seed, FITS detail, pages
```

- `summary.json` records per job: the data sectors used, seed XML path +
  SPOC `pipelineTaskId`, per-sector FITS choice (path, family, `DVVERSN`),
  family-fallback notes, output pages.
- `modshift_stats.csv` — written into the workdir after the batch: one row
  per TCE, `alt` then `med` stat blocks (spec + standalone re-emitter:
  `inhouse/modshift_stats_csv.py`).
- **Multi-launch batches** (rows accumulated over several launches — the
  SME-50 case): the per-TIC job dirs are the truth; regenerate the combined
  stats CSV with

  ```bash
  ./.venv/bin/python inhouse/batch_stats_csv.py \
      --workdir runs/tec_chain_sme50_20261029/inhouse \
      --cache <shared MAST product cache> \
      -o  runs/tec_chain_sme50_20261029/comparison/inhouse_50_stats.csv
  ```

- **Official batch layout:** `runs/tec_chain_sme50_20261029/` —
  `inhouse/` (45 job dirs + `summary.json` + persisted driver logs),
  `tec/` (the TEC chain), `comparison/` (cross-pipeline deliverables).
  See `runs/tec_chain_sme50_20261029/README.md`.

## 5. Performance (headline)

Official parity report, warm MAST cache, same SPOC products:

| median per TCE | in-house | TEC (core chain steps) | ratio |
|---|---|---|---|
| wall time | **7.3 s** | 1529 s | **~128×** |
| per observed sector | 0.9 s | 123 s | — |

Per-row detail (one run per pipeline per row, all columns described in the
CSV header): `runs/tec_chain_sme50_20261029/comparison/sme50_time_comparison.csv`.
Why the gap exists (architecture, not Python-vs-C++):
`inhouse/docs/iterations/speed_inhouse_vs_tec.md`. The heavy, serial TEC
part is the `ses_mes` step (133–591 s uncontended) —
`inhouse/docs/tec_issues/tec_pipeline_issues.md` §5.8.

## 6. Known deviations from TEC (read before quoting numbers)

TEC output is the ground truth, and the in-house engine is a mirror; on the
official 50-row set the tally is **23/50 full parity**, with every residual
cell attributed — most are **confirmed TEC-pipeline defects that are
reported, never ported** (`inhouse/docs/tec_issues/`), plus documented
ordering / fit-level differences. Per-row attribution:
`inhouse/docs/iterations/sme50_modshift_parity_report.md`.

## See also

- `inhouse/docs/inhouse_page_wrapper.md` — the detailed in-house wrapper
  reference (CSV contract, full CLI, job outputs, mode/family rules,
  caveats, validation record)
- `inhouse/docs/running_tec_pipeline.md` — the TEC pipeline
- `inhouse/docs/modshift_page.md`, `inhouse/docs/stat_tests.md` — page and
  statistic definitions
