# `tec_wrapper.py` — batch TEC modshift pages over a list of TCEs

Runs the standalone TEC modshift page engine
(`modshift_tess.py` -> `modshift_page.py`, see
`doc/modshift_page.md`) over a **CSV list of TCEs** (e.g. the output of the
ExoMiner SPOC TCE vetter: one row per TCE + prediction), and writes **all
per-run products into one folder per (target, sector-run)**.

Each (target, sector-run, planet) job runs in its own **worker process**
(`ProcessPoolExecutor`), so different targets/runs execute in parallel on
multiple cores.

## 1. What a job does

For a row `<tic>-<planet> run=NN[-MM]`:

1. **Seed XML (the run's DV XML).** Scans the run's sectors most-recent
   first (from `end` down to `start`); the first DV XML — user
   `--xml-dir`, then MAST cache, then a live MAST download — that
   *carries the TCE record for that planet* is the run's ephemeris seed
   (period/epoch/duration/depth + limb darkening), exactly what
   `modshift_tess.py --dvxml` consumes.
2. **Data sectors (what to federate).**
   - if a sector list was given (CSV `sectors` column or `--sectors`) →
     **use it** (overwrites everything else);
   - else the run's DV XML root `sectorsObserved` bitmask, decoded to
     sectors and restricted to the run range `start..end`;
   - else auto-discovery: sectors with a TCE FITS product in the user
     `--fits-dir` / MAST cache / MAST, restricted to the run range.
3. **FITS per data sector** (`…dvt.fits` preferred over `…vt.fits` when
   both match), resolved in order: user `--fits-dir` → MAST cache → live
   MAST download with retries. `--local-only` disables the network.
4. Runs the page engine on the federated flux → two pages
   (`_alt`, `_med`) + one `<page>.stats.json` each + the driver log, all in
   the run's folder.

Product resolution order (per file): **user directories → MAST cache →
MAST live**.  A job whose products cannot be resolved fails *that job only*;
all failures are recorded in `summary.json` with their log path.

## 2. Input CSV

Header row required. Columns:

| column      | required | meaning                                                                 |
|-------------|----------|-------------------------------------------------------------------------|
| `uid`       | yes      | TCE unique id `<tic_id>-<planet_number>_S<start>[-end]` — the single-sector form `…_S75` means `start=end=75`; e.g. `12345678-1-S2-6` = TIC 12345678, planet 1, run S2–S6. Trailing tokens are ignored. |
| `target_id` | yes      | TIC id (numeric). Must match the tic in `uid`.                          |
| `sector_run`| yes      | the sector run `<start>-<end>` (or a single `75`). Identifies *which run* the TCE belongs to (seed-XML selection + range for the default sectors). Must match the `uid` parse. |
| `planet`    | no       | planet number; overrides the `uid`-parsed value                        |
| `sectors`   | no       | explicit FEDERATED sector list (e.g. `"S55,S75,S82"` — quoted, it contains commas). **Overwrites** the DV XML's `sectorsObserved` information (and auto-discovery). |

Example:

```csv
uid,target_id,sector_run,sectors
64214215-1_S55-82,64214215,55-82,
12345678-1-S2-6,12345678,2-6,"2,3,4,5,6"
```

## 3. Usage

```bash
# default: DV-XML sectorsObserved, MAST as needed (ExoMiner-style input):
python tec_wrapper.py --csv tce_list.csv --workdir /data/tec_out --nproc 4

# user-supplied product directories (no network at all):
python tec_wrapper.py --csv tce_list.csv --nproc 4 \
    --xml-dir /data/dvxml --fits-dir /data/tess_phot --local-only

# several dirs per kind (all searched, in order):
python tec_wrapper.py --csv tce_list.csv \
    --fits-dir /data/spoc_r4 --fits-dir /data/spoc_r5 \
    --xml-dir  /data/dvxml   --cache-dir /data/mastrace

# explicit data sectors for every job (overrides the DV XML):
python tec_wrapper.py --csv tce_list.csv --sectors S55,S75,S82

# parse + group + print the plan, run nothing:
python tec_wrapper.py --csv tce_list.csv --dry-run
```

Key options:

| option         | default          | meaning                                                  |
|----------------|------------------|----------------------------------------------------------|
| `--csv`        | (required)       | the TCE list CSV                                          |
| `--workdir`    | `tec_out`        | root output folder                                        |
| `--cache-dir`  | `_mastrace_cache`| MAST product cache (`tess_phot_<tic16>` subdir)          |
| `--fits-dir`   | (none)           | dir with DV-TCE FITS files; repeatable; searched before MAST |
| `--xml-dir`    | (none)           | dir with DV XML files; repeatable; searched before MAST  |
| `--nproc`      | min(4, cores)    | parallel workers                                         |
| `--sectors`    | DV-XML default   | explicit data sectors for every job (override)           |
| `--label`      | `TIC <tic> TCE p<planet>` | page label; supports `%T`, `%P`, `%S`            |
| `--local-only` | off              | never touch the network; user dirs + cache only          |
| `--retries`    | 2                | per-product download retries                               |
| `--timeout-s`  | 1800             | per-job wall timeout                                       |
| `--dry-run`    | off              | parse + group + print the plan; run nothing                |

Exit code: 0 if every job produced its pages, 1 if any job failed, 2 on
CSV/argument errors.

## 4. What a job produces

For `64214215-1_S55-82` (run S55–S82):

```
workdir/
  0000000064214215_S55-82/          # one folder per (target, run)
    modshift_0000000064214215_01_S55-82_alt.pdf      # alternate detrend (iteration 2)
    modshift_0000000064214215_01_S55-82_alt.stats.json
    modshift_0000000064214215_01_S55-82_med.pdf      # DV median-filtered flux (iteration 1)
    modshift_0000000064214215_01_S55-82_med.stats.json
    run_S55-82_p1.log                # full driver console output
  summary.json                       # per-job status, data sectors, seed XML, pages
cache-dir/
  tess_phot_0000000064214215/        # MAST-resolved products
```

The `<page>.stats.json` files (machine-written by `modshift_tess.py`)
carry: ephemeris, the `fit` block (To, depth, T14, T23, sigma, chi2), the
full stat vector (sig\*, FA1/FA2, FRed, DMM, Shape, TAT, odd/even and
left/right class depths, pool stats, feature phases) and the red-flag set.
`summary.json` also records, per job, the data sectors actually used and
the seed XML path.

## 5. Notes and caveats

- **Filenames:** user-dir files may use any naming scheme — they are matched
  by TIC (padded or not) + a sector token (1–4 digits, `s`-optional) in the
  name; `…dvt.fits` is preferred over `…vt.fits` when both match a sector.
- **Seeds:** if a target directory holds *different* TCE records for the
  same sector (as happens with mixed vintages of SPOC releases), the
  first one in (sorted-filename) order carrying the planet wins — keep one
  record per sector per target in the same directory for deterministic
  seeds.
- **MAST live path** uses the same astroquery query as the repo's existing
  `fetch_dvxml` helper (`query_criteria(target_name=…)` + product filter).
  In some sandboxed environments MAST cannot resolve a TIC by name; the
  `--local-only` + `--xml-dir/--fits-dir` path is the verified fallback
  (used for the end-to-end tests below).
- `sectorsObserved` is the DV-XML *root* attribute, a bitmask
  (bit `i` from the right = sector `i`); legacy/derived XMLs may carry a
  degraded bitmask — the wrapper then falls back to auto-discovery within
  the run range (visible in `summary.json` → `sectors`).
- **Parallelism:** one OS process per (target, run, planet) job; each
  worker pays the interpreter/imports cost once and serves all jobs
  assigned to it, so long lists amortize startup well.
- Validated end-to-end (TOI-3530 / TIC 64214215, three-sector federation,
  user dirs, offline): page statistics **bit-identical** to the
  single-page reference runs (`doc/comparison_TIC64214215.md`) for the
  identical seed+data configuration, via both the explicit-sector and the
  DV-XML-`sectorsObserved` default paths; a bogus-TIC job failing in
  isolation (error isolated, `summary.json` populated) is also covered.
