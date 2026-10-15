# `tec_wrapper.py` — batch TEC modshift pages over a list of TCEs

Runs the standalone TEC modshift page engine
(`modshift_tess.py` -> `modshift_page.py`, see
`doc/modshift_page.md`) over a **CSV list of TCEs**, downloading the SPOC
DV-TCE products for each target, and writing **all per-run products into one
folder per (target, sector-run)**.

Each (target, sector-run, planet) job runs in its own **worker process**
(`ProcessPoolExecutor`), so different targets/sector-runs run in parallel on
multiple cores.

## 1. Input CSV

Header row required. Columns:

| column      | required | meaning                                                                 |
|-------------|----------|-------------------------------------------------------------------------|
| `uid`       | yes      | TCE unique id `<tic_id>-<planet_number>_S<sector_run>[-…]`, e.g. `12345678-1-S2-6`. Parsed with the regex `^(\d+)-(\d+)[-_]S(\d+)`; trailing tokens are ignored. |
| `target_id` | yes      | TIC id (numeric). Must match the tic in `uid` (strict check).           |
| `sector_run`| yes      | the sector that labels/triggers this run (`75` or `S75`). Must match the sector in `uid`. Used for the folder and page names. |
| `planet`    | no       | planet number; overrides the `uid`-parsed value (defaults to its value) |
| `sectors`   | no       | explicit federation, e.g. `S55,S75,S82`. If omitted the wrapper auto-discovers every sector with a SPOC product for the target and federates them (the TEC default: a run uses the target's full multi-sector baseline — for TOI-3530 the S75 run federates S55+S75+S82). |

Example:

```csv
uid,target_id,sector_run,sectors
64214215-1_S75,64214215,75,"S55,S75,S82"
12345678-2-S30,12345678,30,
```

(`sectors` cells contain commas, so they must be quoted in the CSV; leaving
the column empty = auto-discover the target's sectors.)

(The user-side id `12345678-1-S2-6` parses to TIC 12345678, planet 1,
S2 — the final `-6` is a trailing token and ignored.)

## 2. Usage

```bash
# normal run (downloads from MAST, 2 parallel workers, default dirs):
python tec_wrapper.py --csv tce_list.csv --workdir /data/tec_out --nproc 2

# explicit federation, offline (the products must already be in the cache):
python tec_wrapper.py --csv tce_list.csv --sectors S55,S75,S82 \
    --cache-dir /data/tec_cache --local-only

# parse + group + print the plan, run nothing:
python tec_wrapper.py --csv tce_list.csv --dry-run
```

Key options:

| option        | default        | meaning                                                    |
|---------------|----------------|------------------------------------------------------------|
| `--csv`       | (required)     | the TCE list CSV                                            |
| `--workdir`   | `tec_out`      | root output folder (one `<tic16>_S<NN>` folder per job)     |
| `--cache-dir` | `_mastrace_cache` | MAST product cache (`<tic16>` subdir per target)        |
| `--nproc`     | min(4, cores)  | parallel workers                                           |
| `--sectors`   | auto-discover  | federated sectors for every job (comma list)               |
| `--label`     | `TIC <tic> TCE p<planet>` | page header label; supports `%T`, `%P`, `%S`  |
| `--local-only`| off            | never touch the network; products must be in the cache     |
| `--retries`   | 2              | per-product download retries                                |
| `--timeout-s` | 1800           | per-job wall timeout                                        |
| `--dry-run`   | off            | parse + group + print the plan; run nothing                 |

Exit code: 0 if every job produced its pages, 1 if any job failed, 2 on
CSV/argument errors.

## 3. What a job produces

For a row `<tic>-<planet>_S<sector>`:

```
workdir/
  <tic16>_S<NN>/                          # one folder per (target, sector-run)
    modshift_<tic16>_<pn>_S<NN>_alt.pdf   # page: alternate detrend (iteration 2)
    modshift_<tic16>_<pn>_S<NN>_alt.stats.json
    modshift_<tic16>_<pn>_S<NN>_med.pdf   # page: DV median-filtered flux (iteration 1)
    modshift_<tic16>_<pn>_S<NN>_med.stats.json
    run_S<NN>_p<pn>.log                   # full driver console output
  summary.json                            # batch status + all result dicts
cache_dir/
  tess_phot_<tic16>/                      # SPOC products (dvt|vt .fits + .dvr.xml)
```

The `<page>.stats.json` files are machine-readable (machine-written by
`modshift_tess.py`): ephemeris + `fit` block (To, depth, T14, T23, sigma,
chi2) + the full stat vector (sig\*, FA1/FA2, FRed, DMM, Shape, TAT,
odd/even and left/right class depths, pool stats, feature phases) + the
red-flag set. Batch consumers should read these instead of parsing the log.

### Federation note

The page for a `(target, sector_run)` pair is computed on the **federated**
photometry of the target (all requested/auto-discovered sectors, conditioned
per-visit and concatenated — exactly what `make_fluxes` in `dvt_fluxes.py`
and the real pipeline's `federate_toiWtce.py` do). `sector_run` labels the
run (folder name, page name) and selects the DV-XML ephemeris seed; it is
not restricted to a single sector.

## 4. Notes and caveats

- **MAST live path** uses the same astroquery query pattern as the repo's
  existing `fetch_dvxml` helper (`Observations.query_criteria(target_name=…)`
  + product-list filter for `…dvt.fits`/`…vt.fits`/`…dvr.xml`). In some
  sandboxed environments MAST cannot resolve a TIC as a `target_name`; the
  `--local-only` path (pre-seeded cache) is the verified fallback and is what
  the end-to-end test runs used.
- **Per-job isolation:** a failed target/sector (missing product, driver
  crash, timeout) never affects other jobs; the failure is recorded in
  `summary.json` with its log path.
- **Parallelism model:** one OS process per (target, sector-run, planet)
  job. Each worker pays the interpreter/imports cost once and then runs all
  jobs assigned to it (so large lists amortize startup).
- The engine and its output contract are documented in `doc/modshift_page.md`;
  `doc/comparison_TIC64214215.md` has the validation against the real
  pipeline and the C++ ground truth.
