# [`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py) — batch TEC modshift **pages** over a list of TCEs

> **Which wrapper runs what?**
>
> | script | what it runs | output |
> |---|---|---|
> | [`inhouse/inhouse_page_wrapper.py`](../inhouse_page_wrapper.py) (this doc) | the in-house **page stage only**: ephemeris + flux -> the two modshift pages, no upstream chain (no gather/resamp/SES/flux-triage/federation) | `_med` / `_alt` PDFs + `.stats.json` per job |
> | [`code/tec_chain_wrapper.py`](../../code/tec_chain_wrapper.py) | the **reference TEC production chain** (C++ `modshift`) through `modshift_test.py 2`, including flux-triage vetting | TEC pages (**PDF**, under `spocvet/<tecdir>/S-1/<epic>/`) + all chain artifacts; jobs whose TCE is vetoed by flux-triage complete as `ok-vetted-out` with no page |
>
> Both share the identical CLI/CSV contract and the same product-acquisition
> path ([`inhouse/tec_products.py`](../tec_products.py): user dirs -> cache -> MAST), so they can be
> pointed at the same TCE list and products and compared head to head.
>
> Reference condition for the chain wrapper: `--no-skyline`, and a
> required-step wall cap (`--req-timeout`) set **above** the per-TCE
> `ses_mes` wall time (2026-10-26: 7/15 TCEs exceeded 600 s) — see
> [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](tec_issues/tec_pipeline_issues.md) §5.8 and §6.
>
> Page suffixes (both wrappers, both iterations): `_med` = median detrend
> (iteration 1), `_alt` = altDetrend (iteration 2).
>
> **Flow diagrams (Mermaid, colour-coded by module and data type):** TEC
> chain — [`running_tec_pipeline.md` §1.1](running_tec_pipeline.md); in-house
> engine — [`modshift_page.md` §0](modshift_page.md).

Runs the in-house TEC modshift page engine
([`modshift_tess.py`](../modshift_tess.py) -> [`modshift_page.py`](../modshift_page.py), see
[`inhouse/docs/modshift_page.md`](modshift_page.md)) over a **CSV list of TCEs** (e.g. the output of the
ExoMiner SPOC TCE vetter: one row per TCE + prediction), and writes **all
per-run products into one folder per (target, sector-run, mode)**.

> **End-to-end runbook** (inputs → run → outputs, official-batch conventions):
> [`inhouse/docs/running_inhouse_pipeline.md`](running_inhouse_pipeline.md).
> This document is the wrapper's detailed CLI reference.

Each (target, sector-run, planet, mode) job runs in its own **worker
process** (`ProcessPoolExecutor`), so different targets/runs execute in
parallel on multiple cores.

## 1. What a job does

For a row `<tic>-<planet> run=NN[-MM] mode=2min|ffi`:

1. **Seed XML (the run's DV XML).** Scans the run's sectors most-recent
   first (from `end` down to `start`); the first DV XML — user
   `--xml-dir`, then MAST cache, then a live MAST download — that
   *carries the TCE record for that planet* is the run's ephemeris seed
   (period/epoch/duration/depth + limb darkening), exactly what
   `modshift_tess.py --dvxml` consumes.
   Only the run's **same-mode SPOC family** is accepted in a first pass
   (below "Mode and SPOC families"); if no sector of the run yields one,
   an any-DV-XML fallback pass runs and the job's `summary.json` entry is
   annotated.  Within a sector, the **newest SPOC run** wins
   (highest XML root `pipelineTaskId`, then mtime, then name).
2. **Data sectors (what to federate).**
   - if a sector list was given (CSV `sectors` column or `--sectors`) →
     **use it** (overwrites everything else);
   - else the run's DV XML root `sectorsObserved` bitmask, decoded to
     sectors and restricted to the run range `start..end`;
   - else auto-discovery: sectors with a TCE FITS product in the user
     `--fits-dir` / MAST cache / MAST, restricted to the run range.
3. **The run's DV‑TCE flux (the DVT input contract, ratified 2026‑11‑20).**
   The run's single federated (`dvr.xml`, `dvt.fits`) pair — the two share the
   dvnum at the end of a 2‑min name — is the **only automatic flux input**:
   user `--fits-dir` (exact basename) → product cache → live MAST download
   (exact name derived from the seed XML, download retries honored; `--local-only`
   disables the network). Per‑sector auto‑reconstruction was **removed**; a
   run pair that cannot be resolved fails *that job only* with a clean setup
   ERROR. The `lc_fallback_product` / driver `--lc` route remains available as
   an **explicit manual parity tool** (never a batch input).
4. Runs the page engine on the run DVT flux → two pages
   (`_alt`, `_med`) + one `<page>.stats.json` each + one `timing_p<nn>.json`
   (per‑planet per‑stage wall times) + the driver log, all in the run's folder.
   A TCE with no pageable model (flat/zero‑depth, no in‑transit points, or a
   non‑positive depth seed) is **declined**: driver exit 3, `<stem>.declined.json`
   provenance, `status: declined` in `summary.json` — an expected no‑page, not
   an error. The trapezoid model‑builder is the self‑contained
   [`inhouse/trpz_fit.py`](../trpz_fit.py) (a verbatim port of the TEC chain's minimiser —
   [`modshift_page.py`](../modshift_page.py) `trpz_fit`; §11 of [`inhouse/docs/modshift_page.md`](modshift_page.md)).

Product resolution order (per file): **user directories → MAST cache →
MAST live**.  A job whose products cannot be resolved fails *that job only*;
all failures are recorded in `summary.json` with their log path.

### Mode and SPOC families

SPOC distributes the two DV data modes under different filename
conventions, and one row of the CSV carries the mode (`2min` or `ffi`):

| mode  | SPOC product filename convention                     |
|-------|------------------------------------------------------|
| `ffi` | `hlsp_tess-spoc_tess_phot_<tic16>-s<start>-s<end>_tess_v1_{vt,dvt}.fits` (+`…_tess_v1_dvr.xml`) — official TESS‑SPOC HLSP grammar (the legacy attached spelling `…-s<sect>_<NNNN>_…` is still accepted as a last candidate) |
| `2min`| `tess<targetid>-s<NNNN>-s<NNNN>-<tic16>-<dvnum>{vt,dvt}.fits` (+`…-<dvnum>_dvr.xml`) — the dvnum is the version token shared by the XML and the DVT |

The mode is therefore a **family selector**: when matching user
directories, the cache, or MAST product lists, same-family files are
always chosen first (strict); files following neither convention
(e.g. internal `tic…dvt…` artifacts) are only a last resort and are
flagged in `summary.json` (`notes: fits-family-fallback` /
`seed_note: seed-family-fallback`).  The same-mode rule also **pairs the
DV XML and the DV-TCE FITS of the same SPOC run** — both are selected
from the same family, and within a sector the newest
reprocessing-run product wins (below).

### Newest SPOC reprocessing run

A (target, sector) may carry **several** DV products — reprocessing
releases the same sector more than once:

- **DV XML:** the root attribute `pipelineTaskId` is SPOC's
  per-run task id (monotonically increasing).  Among candidates of the
  same (family, tic, sector), the **highest** id is the latest result.
  Ties/absence fall back to file mtime, then filename (deterministic).
- **FITS:** the header keyword `DVVERSN` carries the SPOC build
  (e.g. `spoc-5.0.104-20240131` — version + date); the newest build wins,
  then mtime, then filename.

The chosen run is recorded per job: `summary.json` → `seed_task_id`
(XML task id) and `fits_detail` (per-sector file path, its family and
DVVERSN).  If you keep one product per (target, sector, mode) per
directory — the normal SPOC product layout — same-run pairing is
structural and nothing but the family filter applies.

**dvnum freshness (F2, ratified 2026‑11‑20).** For the 2‑min family
(FFI carries no dvnum — its version is the fixed `_tess_v1_` token),
"newer" is the **dvnum** near the end of the product name, **shared by
the XML and the DVT** (they form a pair and upgrade together). After the
seed DV XML resolves, the wrapper asks the portal for the newest dvnum of
that exact (TIC, run): if the local seed's dvnum is older, the **default
keeps the local product** and records a `dvnum-stale: using local dvnum X …`
note in the job result; `--use-latest-dv-products` (off by default)
**upgrades** to the portal product — the DVT is re‑derived by the pair
rule and re‑verified for the planet (`dvnum-upgraded X -> Y` note). A
portal blip or a local‑only run simply skips the check.

## 2. Input CSV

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
folders (`…_S55-82_2min/`, `…_S55-82_ffi/`).

## 3. Usage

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

Key options:

| option         | default          | meaning                                                  |
|----------------|------------------|----------------------------------------------------------|
| `--csv`        | (required)       | the TCE list CSV                                          |
| `--mode`       | (from CSV)       | `2min` or `ffi`; used when the CSV lacks a `mode` column |
| `--workdir`    | `tec_out`        | root output folder                                        |
| `--cache-dir`  | `_mastrace_cache`| MAST product cache (`tess_phot_<tic16>` subdir)          |
| `--fits-dir`   | (none)           | dir with the run DVT FITS / DV products; repeatable; searched before MAST |
| `--xml-dir`    | (none)           | dir with DV XML files; repeatable; searched before MAST  |
| `--nproc`      | min(4, cores)    | parallel workers                                         |
| `--use-latest-dv-products` | off | F2: if the local seed XML's dvnum is older than the portal's newest reprocessing of that run, **upgrade** to the portal pair (default: keep local + `dvnum-stale` note) |
| `--sectors`    | DV-XML default   | explicit data sectors for every job (override)           |
| `--label`      | `TIC <tic> TCE p<planet> (<mode>)` | page label; supports `%T`, `%P`, `%S`, `%M` |
| `--local-only` | off              | never touch the network; user dirs + cache only          |
| `--retries`    | 2                | per-product download retries                               |
| `--timeout-s`  | 1800             | per-job wall timeout                                       |
| `--timing`     | off              | report the per-stage wall times (conditioning / trapezoid fit / page render) in `summary.json` and print a cost-centre table across the batch |
| `--dry-run`    | off              | parse + group + print the plan; run nothing                |
| `--resume`     | off              | resume an (interrupted) batch: a job whose outputs are already **complete** on disk (both detrends settled — a page `.pdf` *or* its own `<stem>.declined.json`, for each of `alt`/`med`) is re-derived from those on-disk facts and **not re-run**; incomplete jobs (a page missing with no decline record, e.g. killed mid-run) still run.  Use the **same `--csv` and `--workdir`** as the original launch; the final `summary.json` / `summary.md` / `run.config.yaml` / `modshift_stats.csv` then cover the whole batch (resumed + re-run).  Resumed records carry `resumed_from_disk: true` and `wall_s: null` (no run to time), and their `dv_xml` / `dvt_fits` columns in the stats CSV are left blank (the products were not re-resolved) — the 15 per-page statistics are read from the on-disk `.stats.json` and are fully populated. |

Exit code: 0 if every job produced its pages **or was declined** (a
legitimate no‑page, counted in `n_declined`), 1 if any job failed
(`status: error`), 2 on CSV/argument errors.

## 4. What a job produces

For `64214215-1_S55-82 mode=2min` (run S55–S82):

```
workdir/
  targets/                             # per-target job folders, one per
                                       #   (target, run, mode)
    0000000064214215_S55-82_2min/
      modshift_0000000064214215_01_S55-82_2min_alt.pdf   # alternate detrend (iteration 2)
      modshift_0000000064214215_01_S55-82_2min_alt.stats.json
      modshift_0000000064214215_01_S55-82_2min_med.pdf   # DV median-filtered flux (iteration 1)
      modshift_0000000064214215_01_S55-82_2min_med.stats.json
      timing_p01.json                   # per-stage wall times -- planet-named (F27)
      run_S55-82_2min_p1.log            # full driver console output
    0000000064214215_S55-82_ffi/        # separate folder for the same TCE in FFI mode
  summary.json                         # per-job status (ok/declined/error), sectors,
                                       #   seed XML + dvnum, run DVT choice, pages
  summary.md                           # human-readable companion: setup, target/TCE
                                       #   tally, avg time per TCE, failure categories,
                                       #   declined/errored rows + ok-with-note summary
                                       #   (see inhouse/modshift_run_report.py)
  jobs.csv                             # complete one-row-per-TCE listing (status,
                                       #   wall, output dir, note) with # metadata header
  run.config.yaml                      # this run's effective config (defaults + --config)
                                       #   + the CLI invocation in _meta.inputs (nproc,
                                       #     mode, local_only, csv, dirs, ...)
cache-dir/
  tess_phot_0000000064214215/        # MAST-resolved products (single per-TIC layout, F16)
```

The `<page>.stats.json` files (machine-written by [`modshift_tess.py`](../modshift_tess.py))
carry: ephemeris, the `fit` block (To, depth, T14, T23, sigma, chi2), the
full stat vector (sig\*, FA1/FA2, FRed, DMM, Shape, TAT, odd/even and
left/right class depths, pool stats, feature phases) and the red-flag set.
`summary.json` also records, per job, the data sectors actually used, the
seed XML path + its SPOC `pipelineTaskId` + **dvnum**, the run DVT choice
(path, name/dvnum), the `dvnum-stale` / `dvnum-upgraded` note when the F2
check fired, family-fallback notes, and the output pages.
Each job's `timing_p<nn>.json` (**planet-named** since the F27 fix, so
concurrent candidate jobs of the same target no longer clobber each
other's stage timings) records the driver's own wall time of the
conditioning, the trapezoid fit and the page render (per detrend), plus the
driver total and interpreter overhead.  Since 2026‑11‑06 it also carries a
`substeps` section (absent on older jobs): `lc_load`, `median_condition`
(the med detrend on LC‑path jobs), `fit_<alt|med>` (setup / minimizer /
model + `likecount`), and `page_<alt|med>` (geometry, the five DO_SHIFT
passes — `main`, `tat.left`, `tat.right`, `oe.odd`, `oe.even` — each split
into `outlier_keep` / `correlate` / `other` with n/wmax metadata, plus
`dmm` and PDF `render`) — the self‑profiling that locates cost centres in
demanding TCEs without an external profiler.  With `--timing`,
`summary.json` folds
each job's `timing` block in and the wrapper prints a batch cost‑centre table
(min/median/mean/max/sum per stage + end-to-end driver wall). A full 15-TCE
2min run with timings lives under `runs/archive/inhouse_15tce_2026-10-16/`
(`summary.json` + `TIMING_REPORT.md`); the current page-parity batch is
`runs/archive/inhouse_15tce_2026-10-25_ticksfix/`.

## 5. Notes and caveats

- **Filenames:** user-dir files are matched by TIC (padded or not) + a
  sector token (1–4 digits, `s`-optional) in the name; `…dvt.fits` is
  preferred over `…vt.fits` when both match a sector.  SPOC-convention
  names (`hlsp_tess…` / `tess<targetid>…`) are preferred in their mode's
  family (section "Mode and SPOC families"); arbitrary other names
  (e.g. internal `tic…dvt…` artifacts) are still accepted when they are
  the only product of a sector, and flagged.
- **Multiple reprocessing runs:** keep products per (target, sector, mode)
  so the latest-run selection (`pipelineTaskId`/`DVVERSN`) is
  unambiguous — it works correctly when only the *newest* of a few
  vintages per sector is present too (the max task id wins), but mixing
  two-era FITS with one-era XML is not resolvable from the files alone
  (FITS carry no `pipelineTaskId`); the chosen run is always visible in
  `summary.json`.
- **MAST live path** uses the same astroquery query as the repo's existing
  `fetch_dvxml` helper (`query_criteria(target_name=…)` + product filter);
  product-list candidates are ranked by family match, then
  `releaseVersion`.  In some sandboxed environments MAST cannot resolve a
  TIC by name; the `--local-only` + `--xml-dir/--fits-dir` path is the
  verified fallback (used for the end-to-end tests below).
- `sectorsObserved` is the DV-XML *root* attribute, a bitmask
  (bit `i` from the right = sector `i`); legacy/derived XMLs may carry a
  degraded bitmask — the wrapper then falls back to auto-discovery within
  the run range (visible in `summary.json` → `sectors`).
- **Parallelism:** one OS process per (target, run, planet, mode) job;
  each worker pays the interpreter/imports cost once and serves all jobs
  assigned to it, so long lists amortize startup well.
- **Validated end-to-end** (TOI-3530 / TIC 64214215, user dirs, offline;
  *recorded 2026‑10, pre‑DVT‑contract — the per‑sector federation workflow
  there was the then-current mechanism and was later replaced by the
  dvnum‑paired run input contract; the bit-identical-statistics conclusion
  for identical configurations was re-covered by the 1k suites*):
  - three-sector federation `mode=2min`, run S55–S82: seed XML = the
    2-min SPOC S55 `…dvr.xml` (`pipelineTaskId` 63472), per-sector FITS
    `tess…s0055…vt.fits` + the two (non-SPOC-named) S75/S82 products —
    **bit-identical** page statistics (fit block, full stat vector,
    flags) to the single-page reference runs
    ([`inhouse/docs/iterations/comparison_TIC64214215.md`](iterations/comparison_TIC64214215.md)) for the identical configuration;
  - `mode=ffi`, run S55: seed XML = the FFI S55 `hlsp…dvr.xml`
    (`pipelineTaskId` 3870) + FFI S55 `hlsp…vt.fits`, valid separate
    product set in its own folder;
  - multiple same-sector XMLs from different SPOC runs: the highest
    `pipelineTaskId` is selected (verified 95097 > 42447);
  - missing/invalid `mode` → clean CSV error; bogus-TIC job failing in
    isolation (error isolated, `summary.json` populated).
