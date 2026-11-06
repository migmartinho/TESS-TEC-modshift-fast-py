# In-house modshift pipeline (the port)

A self-contained re-implementation of the TESS-ExoClass (TEC) **modshift page
stage**: given a CSV of SPOC Threshold-Crossing Events (TCEs) and SPOC
products, it produces, per TCE, the **two modshift pages** (`_med` / `_alt`)
and **all 15 page statistics**. It mirrors the TEC modshift stage and is
validated against the ground-truth TEC pipeline, which lives read-only in
`../code/` and `../doc/`.

This folder is the **port and its documentation** — the front door for anyone
who wants to run the port. The original TEC pipeline and its README are one
level up (`../README.md`, `../code/`, `../doc/`).

## Quick start (from a fresh clone)

> **Run every command below from the repository root** (the clone's top level).
> The env-setup script is at **`scripts/setup_env.sh`** — one level **above**
> `inhouse/`, at the repo root (there is **no** copy inside `inhouse/`) — and it
> creates `.venv` there. So the `scripts/…`, `./.venv/…`, and `inhouse/…` paths
> below are all relative to the repo root.

```bash
# 0) set up the Python environment (Python >= 3.12, no build step)
bash scripts/setup_env.sh

# 1) see the plan (parse + group, run nothing)
./.venv/bin/python inhouse/inhouse_page_wrapper.py --csv <tce_list.csv> --dry-run

# 2) the batch
./.venv/bin/python inhouse/inhouse_page_wrapper.py \
     --csv <tce_list.csv> --workdir <workdir> --nproc 8
```

- **Zero-network run:** add `--xml-dir … --fits-dir … --local-only`.
- **SPOC products** come from local dirs → the MAST cache → a live MAST
  download. The MAST cache is **optional, shared, and git-ignored**; point
  `--cache-dir` at a shared location to reuse SPOC downloads across runs/machines.
- **Tunable parameters** — the red-flag thresholds, window/search parameters,
  detrending/conditioning arguments, trapezoid-fit settings and rendering knobs
  all live in **`config.yaml`** (bundled = the parity-verified defaults, no
  hidden literals). Override a subset with `--config OTHER.yaml` (a typo is a
  hard error, never silently ignored), and **every run ships its resolved
  config + manifest** — `run.config.yaml` (the run's effective config) at the top
   of the workdir, the per-page `<page>.config.yaml` next to the PDFs, the config
   embedded in each `.stats.json`, and a run manifest (start/end, duration,
   success/failure tally, inputs, git) in `summary.json`.
  Full knob table: [`docs/configuration.md`](docs/configuration.md).
- **Exit codes:** `0` all jobs produced pages · `1` some job failed (isolated;
  see `summary.json` + its log) · `2` CSV/argument error.

**For everything else — the full CSV contract, per-job steps, every CLI flag,
the timeout-retry pattern, outputs, and the parity status — read the manual:**
[`running_inhouse_pipeline.md`](docs/running_inhouse_pipeline.md).

## Documentation map (one job each)

| file | role |
|---|---|
| **`inhouse/README.md` (this)** | **front door** — what the port is, quick start, repo map, self-containment |
| **`docs/running_inhouse_pipeline.md`** | **the how-to (authoritative)** — inputs, per-job steps, all flags, outputs, known deviations |
| **`docs/inhouse_page_wrapper.md`** | detailed CLI reference + mode / SPOC-family rules |
| **`docs/README.md`** | table of contents of `docs/` |
| **`docs/modshift_page.md`** | the two pages defined (plots, the 15-statistics table, binning) |
| **`docs/stat_tests.md`** | the 15 statistics defined |
| **`docs/configuration.md`** | the **tunable parameters** — `config.yaml` knob set, `--config`, `(parity)` markers |
| **`docs/iterations/`, `docs/tec_issues/`** | the parity worklog + the TEC-defect reports |

## What you need (and why it's self-contained)
- **CPython ≥ 3.12** only — plain Python, **no build step / no system packages**.
  Deps (numpy, scipy, matplotlib, astropy, astroquery, lightkurve, h5py, …) are
  pinned in `pyproject.toml` + the committed `uv.lock`.
- **Fully self-contained:** the TEC `smoothn` detrend is **vendored in
  `smoothn.py`** — a byte-for-byte copy of `../code/smoothn.py` — so the port
  does **not** reach into `../code/` at runtime.

## Layout (top level)
- **Run it:** `inhouse_page_wrapper.py` (batch driver) → `modshift_tess.py` → `modshift_page.py`
- **Numerical core:** `smoothn.py` (TEC smoothn, vendored) · `tec_detrend.py` (edge-detrend) · `trpz_fit.py` (trapezoid fit)
- **Product acquisition:** `tec_products.py` · **config:** `config.py` + `config.yaml`
- **Stats / CSV:** `modshift_stats_csv.py` · **page index:** `modshift_pages_index.py`
- **Porting shim:** `tec_page_wrapper.py` (re-exports the CSV contract also used by the `code/` reference wrapper)
