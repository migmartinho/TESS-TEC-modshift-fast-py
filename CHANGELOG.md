# Changelog

Historical record of major changes and milestones, with the associated
commits and (where relevant) the `runs/` evidence. Newest first.

Conventions: commit hashes are from this repo's history; `runs/…` folders are
git-ignored disk artifacts that hold the parity
evidence. Branch policy: feature branches only; direct pushes to `main` are
disallowed (AGENTS.md).

---

## 2026-12-28 (2)

### `runs/` reorganized into `test/`, `archive/`, `tec/`, `analysis/` buckets

*Owner request (2026-12-28): separate the test runs, the superseded runs,
the TEC ground‑truth runs, and the derived analysis from the port's own
output runs.*  `runs/` now has four named buckets plus the port's production
runs at the root (which are the outputs of this port codebase and stay
top‑level):

- **`runs/test/`** — diagnostic/verification runs (8): `negtest_7151484`, the
  two `inhouse_recheck_61724376_*`, the three `cpp_oracle_*`,
  `inhouse_s86_throughput`, `spotcheck_1k_revalidate`.
- **`runs/archive/`** — superseded batch runs (3 added; the Oct set was already
  here): `inhouse_1k_s14_86_2026-11-05` (LC‑fallback original),
  `inhouse_1k_s14_86_dvt_2026-11-08` (DVT‑parity), `tier1_gate_tecref_20261109`
  (marked SUPERSEDED in its own adjudication).
- **`runs/tec/`** — the TEC ground‑truth runs (4): `tec_asis_{2tce,fam12,flips}`,
  `tec_61724376_s105`.
- **`runs/analysis/`** — derived comparison/analysis (4):
  `relerror_1k_tevmit_20261109`, `tevmit_1k_20261109`, `sme_family39_20261114`,
  and `tec_chain_sme50_20261029` (the canonical SME‑50 parity baseline — mixed
  `tec/`+`inhouse/`+`comparison/`, so analysis rather than `tec/`).

Each bucket gained a `README.md` explaining what it stores (and the
"old `runs/<name>` path now reads as `runs/<bucket>/<name>`" note, matching
the existing `archive/` convention). All **19** moved runs' references were
updated across the living docs and scripts (`AGENTS.md`, `CHANGELOG.md`,
`inhouse/**/*.md`, `inhouse/{batch_stats_csv,relerror_report,tec_stats_table}.py`,
and the `tests/agent/**` scripts) — 0 dangling `runs/<name>` refs remain, no
`<bucket>/<bucket>/` corruption, and all touched `.py` files still compile.
Frozen run‑report cross‑refs inside `runs/` were left as‑is (historical
records; the bucket READMEs document the mapping). The lfe archive script now
yields 9 tars: `test/`, `archive/`, `tec/`, `analysis/`, `_bin/`, and the four
port runs (the two ~50 G ones stay individual). No pipeline/statistics code
changed.

## 2026-12-28 (1)

### Report redesign: slim `summary.md` + complete `jobs.csv` listing; `--resume` double-page bug fixed

*Owner feedback (2026-12-28): the S14-S86 run's `summary.md` was hard to
render — 19,666 lines / 2.5 MB, essentially all one 19,521-row "one row
per TCE" table (19,434 of them plain `ok / 2 page(s)` rows). Same
investigation surfaced a real bookkeeping bug: the Tally said 38,647 pages
but `find` shows 38,642 (19,343 `alt.pdf` + 19,299 `med.pdf`).*
- **Report redesign** (`inhouse/modshift_run_report.py`): the Jobs section
  now keeps only what an operator triages — declined/errored TCEs as full
  rows, ok TCEs with a note (sibling page declined, degenerate red flag)
  **summarized by note signature**, no-note ok count — and points to the
  **complete one-row-per-TCE listing** in a new companion `jobs.csv`
  (`TIC, planet, run, mode, status, wall_s, output_dir, n_pages,
  resumed_from_disk, note`) with the project's `#`-metadata header
  (timestamp, generating script, run, rows, column definitions). The page
  count dedupes repeated paths. The wrapper writes both files at
  finalization (non-fatal, as before).
- **Bug fixed** (`inhouse/inhouse_page_wrapper.py`):
  `_resume_result_from_disk` appended already-settled pages to the
  CALLER's `result` before the completeness check, so a `--resume` job
  interrupted **between its alt and med page** was re-run and then
  double-listed its `alt.pdf` in `summary.json` (`[alt, alt, med]`),
  inflating "Pages produced" by 5 in each affected run. It now builds its
  page list locally and only writes it into the record when the job is
  complete (documented contract). Regression test:
  `tests/agent/testing/test_resume_pages_sideeffect.py` (verified to fail
  against the pre-fix code).
- **Data repair (2 runs, the only two with the signature; scanned all
  runs):** `S14-S86_12-15-2026_1421` (5 jobs: 233689439 p3, 233798897 p3,
  407515765 p1, 441715039 p1, 75784209 p2) and
  `S1-S96_12-15-2027_1401` (5 jobs: 179586885 p2, 231088597 p4, 272429196
  p1, 293973218 p2, 300447314 p1) — `pages` lists deduped,
  `run.tally.n_pages` corrected (38,647→38,642 and 39,964→39,959; both now
  equal the PDF count on disk), both `summary.md` re-rendered in the new
  layout, both `jobs.csv` created. Pre-repair state kept as
  `summary.json.bak-pagesfix-20261228` / `summary.md.bak-pagesfix-20261228`
  in each run dir. Script:
  `tests/agent/report_jobs_csv_20261228/repair_and_regen.py` (idempotent —
  re-run reports "already clean").
- **Per-page Tally row** (owner feedback 2026-12-28, same session: "ok" for
  a TCE with one page declined stretches the word, and the summary showed no
  alt-vs-med breakdown): the Tally now carries a per-page table
  (`| page | paged | declined | not reached |` for `alt` and `med`, from
  `page_status`) with a footnote pinning the semantics — TCE-level `ok` =
  ≥1 page paged; *not reached* = the job declined/errored before that page
  (e.g. the smoothn conditioning-underflow class, which aborts before any
  page — 18 such TCEs in S14-S86: alt declined, med never attempted).
  Verified against disk in both runs: paged/declined columns equal the
  `*_alt.pdf`/`*_med.pdf` and `*_alt.declined.json`/`*_med.declined.json`
  counts (S14-S86: alt 19,343/178/0, med 19,299/204/18; S1-S96:
  alt 20,018/189/0, med 19,941/248/18). Both runs re-rendered.
 - **Tally ok split** (owner feedback 2026-12-28, same session: the Tally
   should show, for targets AND TCEs, the cases where both alt and med are
   ok rather than merely one): the single `ok` column is split into
   `ok (both pages)` (every TCE paged both `_alt` + `_med`) and
   `ok (one page)` (every TCE ok but at least one paged only one page —
   its sibling declined), so both rows stay mutually exclusive +
   exhaustive and sum to their totals.  Verified against pre-computed
   expectations and disk in both runs (S14-S86: targets 10,125 + 194, TCEs
   19,208 + 226; S1-S96: targets 9,940 + 268, TCEs 19,827 + 305; both sum
   to the totals).  Both runs re-rendered; the test battery pins the new
   columns + a one-page synthetic TCE.
 - **TCE mixed = N/A** (owner feedback 2026-12-28, same session): the
   structurally-impossible `mixed` value on the TCE row is now shown as
   `N/A` (not `0`), and the footnote says *mixed* does not apply to a TCE
   (it has exactly one status).  Both runs re-rendered; battery pins the
   `N/A` cell + the footnote wording.
 - **Per-page column reframed "not reached" -> "not built"** (owner
   feedback 2026-12-28: "not reached" wrongly implies the med page is
   absent *because* the alt page failed -- a dependence the design
   rejects): the per-page table column is now the neutral *not built*, and
   the footnote states the two-level model explicitly -- the two PAGES are
   independent (a per-page decline never short-circuits the sibling), but
   the CONDITIONING (smoothn/MES input prep) is a single SHARED step both
   pages consume; when it declines (DVT has no usable OOT span) the job
   declines before either page is built -- a shared-INPUT limitation, not a
   page-to-page dependence (each page independently can't be computed on
   that input: alt smoothn needs an OOT band; med zero OOT pool -> FRed=0 ->
   TEC forces "bad"/r8).  Ground truth verified from the DVT
   (159169838-p2: 0 valid OOT points, med flux shares the mask) + the TEC
   reference (`code/fluxts_conditioning.py` unguarded `smthresult[2]`;
   FRed=0->r8).  AGENTS.md two-level-model note +
   `running_inhouse_pipeline.md` updated; battery pins the independence
   footnote; both runs re-rendered.
 - **Independent page conditioning** (owner direction 2026-12-28: "conditioning
   on alt should not impact conditioning on med -- it does not make sense for
   med to be 'not built' just because it went after alt"): the smoothn/MES input
   preparation is no longer a single SHARED step. `dvt_fluxes._per_visit` now
   CATCHES the alt smoothn `SmoothnUnderflow` (instead of aborting the whole
   call) and still computes the med flux (`1 + LC_DETREND`); the driver declines
   ONLY the alt page (its own `<alt>.declined.json`) and builds/evaluates the
   med page on its own merits. Verified on 159169838-p2 S14-S86 (0-OOT DVT):
   before = job declined (alt declined, med not built); after = job **ok** with
   `page_status {alt: declined, med: ok}` -- alt declined (smoothn) + med paged
   (the 0-OOT med page is the same degenerate tdepth=0 / FRed=0 / all-zero-sig
   class, so it is paged, not declined). No FRed==0 decline gate: 437 pages
   (257 alt + 180 med) in the S14-S86 run are already paged ok with FRed=0, so
   such a gate would wrongly flip them. Normal TCEs unchanged (bit-identical
   stats except ~1e-11 BLAS thread-reorder wobble). Report per-page footnote
   updated (not-built now = job infra error only, not a conditioning decline);
   AGENTS.md + `running_inhouse_pipeline.md` updated; battery green.
- **Result:** the S14-S86 `summary.md` is now 288 lines / 46 KB (was 19,666
  / 2.5 MB) and renders fine; "Pages produced: **38,642**" matches
  `find targets -name '*.pdf' | wc -l`; the ok split 5,836 with note +
  13,598 no-note = 19,434 ok.
- Tests: `tests/agent/testing/test_layout_and_report.py` updated to the new
  Jobs layout (attention rows, note signatures, dedupe, `jobs.csv`
  header/rows/notes) + new regression test; the `--resume` e2e
  (`tests/agent/s105_resume_20261130/test_resume_e2e.py`) stays green.
  `tests/agent/s105_resume_20261130/test_resume_classification.py` had
  stale expectations (it froze the 2026-11-30 *interrupted* disk state —
  4 incomplete incl. 281461138 p3 — but that run was completed by its own
  resume relaunch, which paged 281461138 p3): updated to the current
  completed-run disk facts (3 incomplete). Pre-existing red, now green.
- Docs: `inhouse/README.md`, `inhouse/docs/running_inhouse_pipeline.md`,
  `inhouse/docs/inhouse_page_wrapper.md` (the per-TCE table now lives in
  `jobs.csv`).

## 2026-12-17 (1)

### Human-readable report: explicit `mixed` target column — Tally rows now sum

*Owner feedback on the completed S14-S86 20k run (2026-12-17): the target
row of the Tally table did not sum (10,319 ok + 2 declined + 0 failed =
10,321, not 10,402) — the 81 targets whose TCEs split ok/declined were only
mentioned in a footnote.*
- `inhouse/modshift_run_report.py`: the Tally table gains a `mixed` column
  on BOTH rows (targets: the real count — a TIC with one paged and one
  declined candidate; TCEs: always 0, since a job has exactly one status),
  so each row sums to its total. The sub-note now defines all four target
  buckets (ok = all ok / failed = any errored / declined = all declined /
  mixed = split ok+declined, no error) and is always rendered.
- **Forward-looking + honest retro-fit:** reports of the already-completed
  runs were rendered by processes that had each imported the report module
  ONCE at startup (module-level import, read-once), so their `summary.md`
  kept the old table untouched by today's edit. The S14-S86 report was
  **re-rendered from the unchanged `summary.json`** through the same
  `write_run_report()` call — diff-verified: *only* the Tally block changed,
  every other byte identical. S1-S96's report gets the same re-render at
  the moment that run completes (it is still in flight).
- Tests: `tests/agent/testing/test_layout_and_report.py` pins the new row
  format (both rows incl. `mixed = 0` for TCEs), the always-present bucket
  definitions footnote, and a dedicated ok+declined-same-target case; full
  suite green (incl. the layout + E2E checks).
- Purely presentational: statistics, statuses, and `summary.json` are
  unchanged.

---

## 2026‑12‑16 (1)

### Environment: direnv auto-activation + hardened `setup_env.sh` sanity check

*Motivated by the Dec‑15 statsmodels incident: a batch launched with bare
`python` (system 3.9) made 900+ jobs fail with "No module named 'statsmodels'"
— the missing dep was in `pyproject.toml` but neither the setup sanity check
nor the launch docs were enforcing the venv.*
- New committed [`.envrc`](.envrc): with direnv enabled, `cd`-ing into the
  repo auto‑activates the `.venv` (`PATH`/`VIRTUAL_ENV`).  Division of labor:
  `scripts/setup_env.sh` remains the installer/source of truth (uv + `uv.lock`
  → `.venv`); `.envrc` only *activates* what it produced — a missing venv
  yields a clear hint instead of a phantom environment.  One‑time per machine:
  direnv shell hook + `direnv allow`.
- `scripts/setup_env.sh` step‑5 sanity import: extended from 7 to all 14
  declared top‑level deps (adds `statsmodels`, `pandas`, `spectrum`, `yaml`,
  `requests`, `pypdf`, `ipykernel`) — a silently missing core dep now fails
  loudly at env‑setup time instead of deep inside a 20k‑job batch.  Header +
  "Done" hints now present `uv run …` as the canonical invocation
  (consistent with the 2026‑12‑15 docs canonicalization).
- README §Environment: direnv note (hook + `direnv allow`).
- `setup_env.sh` step 4 now `uv sync --frozen`: the committed `uv.lock` is
  authoritative on a fresh setup.  In uv 0.12.23 a plain `uv sync`
  *re-locks* (re-resolves against the pyproject ranges) before syncing, so a
  clean machine could silently install newer-than-locked versions than the
  provenance runs used — now impossible in the setup path.  Verified with a
  scratch checkout: `--frozen` creates the venv and installs the exact locked
  pins (pyyaml 6.0.3, statsmodels 0.15.0, pypdf 7.0.0).  To intentionally move
  a dep: edit `pyproject.toml`, `uv lock`, re-run the script.
- direnv/`--frozen` notes added to `inhouse/README.md` (quick start),
  `inhouse/docs/running_inhouse_pipeline.md` §0, `inhouse/docs/modshift_page.md`
  §12 — explicitly framed as **optional** (no-direnv flow = setup_env.sh +
  `uv run`, which is fully self-contained).
- No pipeline code touched; zero impact on the live S14‑86 / S1‑96 batches.

---

## 2026‑12‑15 (5)

### Gzip-compressed local product libraries are now a first-class pipeline source

*Owner requirement: decompress must be part of the pipeline, not a separate
manual step — a local TSOP export (`…_dvt.fits.gz` / `…_dvr.xml.gz`) should
just work when the batch points at it.*
- New shared primitive `tec_products.decompress_to(src_gz, dst, retries)`
  (F26-style: per-destination `flock`, unique `<dst>.part.<pid>.<hex>`
  stream, atomic rename, dedup-first, bounded retries) — the local-product
  counterpart of `download_mast`.
- **Wired into the batch's product resolution** (local-to-local, legal under
  `--local-only`): when a job's product is found only in `.gz` form under
  `--xml-dir`/`--fits-dir`, it is expanded into the **canonical cache
  location on first use** and the job proceeds with the uncompressed
  exact-name product — `inhouse_page_wrapper.resolve_seed_xml` (seed DV XML →
  flat cache) and `tec_products.resolve_run_dvt` (DVT →
  `<cache>/tess_phot_<tic16>/`).  Pool workers can never race on a file; a
  partial expansion never masquerades as a product; each product is expanded
  exactly once (the cache fills itself as the run progresses).
- `decompress_local_products.py` (the (4) tool) now uses the
  SAME primitive — it is the **bulk pre-warm variant** of the on-first-use
  step (front-load the one-time expansion / pre-report via `--list-only`),
  and can never collide with the batch.
- Tests: `tests/agent/decompress/test_decompress_offline.py` now also covers
  the wiring — a `.gz`-ONLY local lib resolves through `resolve_seed_xml` +
  `resolve_run_dvt` to the canonical cache paths, byte-correct and
  idempotent (**28/28 passing** under the venv).  Real-data smoke: an actual
  spocops S1‑S96 `.gz` pair (TIC 800254, dvnum 01071) resolved
  end‑to‑end with `local_only=True` — XML (sectorsObserved 8/88/89,
  pipelineTaskId 108979, planet p1) + DVT (64.2 MB, `TCE_1`/`Statistics`
  extensions, astropy-readable).
- Docs: `running_inhouse_pipeline.md` §3a rewritten around first-class
  compressed-local input + the relaunch example (S1‑S96 local, `--resume`,
  zero MAST).
- Impact: the S1‑S96 relaunch no longer needs a pre-decompress step — point
  at the spocops `dv-results`/`dv-time-series` dirs with `--local-only
  --cache-dir _mastrace_cache --resume` and the ~780 GB of products expand
  as the run consumes them (or pre-warm with the tool first).

---



## 2026‑12‑15 (4)

### `inhouse/decompress_local_products.py`: run the pipeline on local *compressed* products

*Owner has local TSOP product exports that ship the DV products gzip-compressed
(`…_dvt.fits.gz` / `…_dvr.xml.gz`, e.g. the S1‑S96 `science-products-tsop-3935`
export). The pipeline resolves/reads **uncompressed, exact-basename**
products, so compressed locals are only *partially* honoured (discovery scans
and the FITS reader are gz-tolerant, but the DVT name-pairing is by exact
uncompressed basename and the DV‑XML content is parsed with raw
`xml.etree`).*
- New utility `inhouse/decompress_local_products.py`. Scans one or more
  `--src` directories for `*.fits.gz` / `*.xml.gz` and writes the
  **uncompressed exact-name** versions into one of two layouts:
  - `--dst DIR` (flat) — pair with the batch `--xml-dir DIR --fits-dir DIR`; or
  - `--into-cache DIR` — the MAST-cache layout the wrapper actually reads (seed
    XML flat under the root; DVT under `DIR/tess_phot_<tic16>/`) — pair with
    the batch `--local-only --cache-dir DIR`.
- Safety: each file decompresses to a unique `<dst>.part.<pid>.<hex>` stream
  and is atomically renamed; partial/failed decompress never masquerades as a
  product. Already-present non-empty targets are **skipped**, so it is
  idempotent + resumable across passes. `--list-only` dry run; per-file
  **manifest CSV** with the standard `#`-prefixed metadata header.
- Enables: a local product library → **`--local-only` batch with zero MAST
  calls** (turns a download-bound run into pure engine throughput). Applied to
  the S1‑S96 run: 10,283 DVTs + 10,283 XMLs decompress to ~700 GB, then the
  20,207‑job batch runs on `--local-only --cache-dir <that>`.
- Tests: `tests/agent/decompress/test_decompress_offline.py` — discovery, both
  layouts, TIC16 extraction, `.gz` stripping, idempotency, atomic rename,
  `--list-only`; **all passing**.
- Docs: note added to [`docs/running_inhouse_pipeline.md`](inhouse/docs/running_inhouse_pipeline.md) §3a.

---



## 2026‑12‑15 (3)

### `inhouse/prefetch_products.py`: download the MAST products a TCE table needs, up front

*Owner request: a utility to prefetch data products in one pass from the CSV
input table, so the pipeline can then run on those products (and to de-risk
large multi-sector batches against MAST).*
- New utility `inhouse/prefetch_products.py`. Reads the same TCE input table
  the batch wrapper consumes (`uid,target_id,sector_run,mode`), **deduplicates
  to distinct (TIC, sector‑run) product units** — the (DV‑XML, DVT) pair is per
  TIC, so N planets of a TIC is one download, not N — and downloads whichever
  are not already present, at a user-chosen `--parallelism` and `--retries`.
- **Reuses the pipeline's own `tec_products` primitives** so selection and the
  on-disk layout are exactly what the batch reads: product selection via
  `resolve_run_product` + `run_dvt_name` (the DVT is the exact
  `-<dvnum>_dvt.fits` pair of the seed `-<dvnum>_dvr.xml`), and the two cache
  locations the wrapper scans (seed XML flat under the cache root; DVT under
  `<cache>/tess_phot_<tic16>/`). Downloading goes through the **F26
  single-downloader** (`download_mast`): per-destination `flock`, unique
  `<dst>.part.<pid>.<hex>` stream, atomic rename, bounded retries, dedup-first
  — so a MAST blip degrades to "a few names still missing" (re-run), never a
  torn product.
- Idempotent + resumable: already-cached products are skipped (it is always
  pure forward progress across windows). `--list-missing` does a dry run
  (resolve + report + manifest, no download). Writes a per-unit **manifest CSV**
  with the standard `#`-prefixed metadata header (run time, parameters,
  column definitions) under `--manifest` (default `<cache‑dir>/prefetch_
  manifest_<ts>.csv`).
- Workflow it enables: (a) a window dedicated to downloading — it touches MAST
  and nothing else, at a concurrency you control; then (b) the full batch with
  `--local-only --cache-dir <same>` so the engine phase makes **zero** further
  MAST calls.
- Tests: `tests/agent/prefetch/test_prefetch_offline.py` (offline; CSV→unit
  dedup, run-range parsing, XML→DVT pairing, the on-disk "already present"
  layout, family mapping) — all passing. The MAST resolution + download paths
  are exercised by the tool's `--list-missing` dry run (needs a live portal).
- Docs: prefetch subsection + examples added to
  [`docs/running_inhouse_pipeline.md`](inhouse/docs/running_inhouse_pipeline.md).

---



## 2026‑12‑15 (2)

### Docs: clickable file/folder references + showcase pointer

*Owner request: file/folder references in the md docs should be
clickable, not plain code spans.*
- Linkification pass across `README.md`, `inhouse/README.md` and all of
  `inhouse/docs/` (28 files, **635 references**): every reference that
  resolves to a **committed** file/folder is now a relative markdown link.
  References to gitignored/external paths (`runs/…`, `_mastrace_cache/…`,
  `data/…`, TEC run dirs, `/tmp/…`) deliberately stay plain code spans —
  they are not present on a fresh clone, so a link there would be a broken
  link.  Disambiguation rule: a bare filename is linked to the in-house
  file when it exists there (and to the `code/` original only when that is
  the sole match); references already carrying a `code/` / `inhouse/`
  prefix link exactly where written.
- Fixed 4 pre-existing broken links in `inhouse/README.md`
  (`setup_env.sh` → `../scripts/setup_env.sh`, `inhouse/` → `.`,
  `/inhouse/docs/failure_modes_additional_info.md` → `docs/failure_modes_
  additional_info.md`, `uv.lock` → `../uv.lock`); a checker now validates
  all local links in these docs (all resolve to committed paths).
- `inhouse/README.md` quick start gains a "look at a real output first"
  pointer to the showcase (`pages/` + `docs/modshift_page.md` §9).

## 2026‑12‑15

### Showcase pages: `pages/` → `inhouse/pages/`, re-rendered on the current engine, docs reconciled

*The committed showcase pages (TOI‑3530 / TIC 64214215 p1, S75 federation
s55+s75+s82) postdate nothing recent: they were rendered 2026‑10‑14, **before**
the trapezoid model-builder port (commit `504d71a`), so they displayed the
pre‑port engine's fit — and `pages/` was the only pipeline dir at the repo
root, outside the sanctioned `inhouse/` layout. Moved, re-rendered with the
current engine (same inputs), and re-recorded the worked-example statistics
across the docs so doc ↔ page agree again.*

- **Move + paths:** `git mv pages → inhouse/pages`.  All references updated:
  `inhouse/docs/modshift_page.md` (§1 table + bash, §9),
  `inhouse/docs/running_tec_pipeline.md` §6,
  `inhouse/docs/iterations/comparison_TIC64214215.md` §1; the stale
  `cd code && python modshift_tess.py` snippets now run as
  `python inhouse/modshift_tess.py` from the repo root (same driver, real
  entry point).  `inhouse/README.md` documentation map gains a `pages/`
  row.
- **Refresh:** `_alt`/`_med` canonical pages re-rendered from the same
  s55+s75+s82 DVT federation + s55 DV‑XML seed (MAST products in
  `_mastrace_cache/tess_phot_0000000064214215/`); the
  `..._cli_{alt,med}` **seed diagnostics, cited by the docs but never
  committed, are re-rendered and now committed too** (closes the
  cited-but-missing inconsistency).  Each page ships its
  `<stem>.stats.json` sidecar (+ `<stem>.config.yaml` beside the explicit
  `-o` stem) as provenance.  Byte-deterministic
  (`rng_seed 20261026`): two independent renders agree on every science
  field; the only per-render difference is the page footer timestamp +
  the PDF `CreationDate`.
- **The refresh is a parity improvement, not a cosmetic one:** with the
  ported seeded Nelder–Mead the engine's independent fit now lands within
  **0.05 s of To** / **0.02 % of depth** of the TEC pipeline (pre‑port:
  31–116 s); core significances to **≤ 0.5 %** (alt Pri 43.4 / Sec 5.49;
  med Pri 43.0 / Sec 8.56, vs TEC 43.33/42.91, 5.48/8.54 — pre‑port
  40.8/41.4 were 2–6 % off); TAT **0.0055 / 0.0308** vs TEC 0.00609 /
  0.03165 (pre‑port 0.395 / 1.25).  Flag sets and verdicts unchanged on
  every page (`Sec`, `Sec‑Ter`, `Sec‑Pos`; primary good; significant
  phase‑0.5 secondary = albedo/dayside).
- **Docs re-recorded to the re-rendered numbers:**
  `inhouse/docs/modshift_page.md` §1/§6.1/§9 (worked-example table,
  TEC-agreement table + "spread" narrative, CLI-seed paragraph);
  `comparison_TIC64214215.md` §1–§4/§6–§9 — the header note now states
  the "mine" column was re-rendered 2026‑12‑15, and §7.1's delta analysis
  was rewritten for the post-port state (owner-approved: "Rewrite §7.1 to
  reflect the port"); the §8 timing table is annotated as pre‑port.
- No code/config changed in this commit: the P3 battery and the agent test
  suites are untouched and remain as-is (a test-wide grep confirms nothing
  pins the showcase numbers or the `pages/` path).

## 2026‑12‑03

### Degenerate difference cells: per-cell `*` marker replaces the prose legend

*Owner feedback: the two-line degenerate-cell wording (v2, 2026-12-02) was
still "weird" — and the cells themselves should carry a symbol **different
from the dagger**.*
- `inhouse/modshift_page.py`: each difference cell computed with a not-run
  (daggered) partner now carries an asterisk on its value — `Sec−Ter →
  "2.32*"`, `Pri−Ter → "1320.3*"` (values unchanged; display-only, the
  dagger stays on the not-run cell itself).  The legend gains ONE line
  above the base, shown only when ≥1 cell is marked:
  `* = computed with a † (not-run) partner`.  The two prose note lines were
  dropped (`_degenerate_difference_note` → `_degenerate_difference_cells`).
- Evidence (`runs/test/inhouse_recheck_61724376_s105_20261203/`): alt page →
  `*` on all four difference cells (`Pri−Ter/Pri−Pos 1320.3*`,
  `Sec−Ter/Sec−Pos 2.32*`) with `0†` on Ter/Pos/TAT; med page → `*` on
  `Pri−Pos 201.3*`, `Sec−Pos 21.84*` with `0†` on Pos.  Negative test TCE
  0000000007151484-1 S105 → `runs/test/negtest_7151484_s105_20261203/`: no
  markers, no star legend line, base legend only.
- New checker `tests/agent/panel_presence/degenerate_marker_check.py`
  (span extraction: markers exactly on the expected cells, star legend
  line above the base line and within the page bounds) — PASS on all four
  pages; `table_colfit.py` ALL PASS (the `*` cells still fit,
  `Pri−Ter/Pri−Pos` auto-fit to 8.1 pt); stats/flags/fit byte-identical to
  both the 2026-12-02 re-check and the 11-30 batch
  (`label/period/epoch/fit/stats/flags/flags_red`); P3 battery ALL PASS.
- Stats JSON and `modshift_stats.csv` unchanged (the state is carried by
  the pre-existing `na_sig*` fields; the batch-report note
  "(degenerate: partner not found)" already says the same thing).
- Docs: `inhouse/docs/modshift_page.md` §6.1 (marker + single legend line;
  worked case now shows `2.3178*`), `inhouse/docs/stat_tests.md` Notes
  bullet, case-study doc revision history
  (`inhouse/docs/iterations/comparison_TIC61724376_S105_20261202.md`).
- Branch: `feat-degenerate-cell-star-20261203` (merged, retained).

## 2026‑12‑02

### Parity run + case study: TCE 0000000061724376-1 S105 (the "daggered difference-cell" state)

*Owner-requested TEC-pipeline run to compare against the inhouse port for the
case where Secondary is found but Tertiary and Positive are **not found at
all** (`Sig(Ter)=Sig(Pos)=0†`, panels blank), so `Sec−Ter = Sec−Pos ≡ SIG(sec)`.*
- **TEC run (reference):** `code/tec_chain_wrapper.py` on the single row
  `data/tec_61724376_s105.csv` (products from `_mastrace_cache`, dvnum
  `01146`) → `runs/tec/tec_61724376_s105_20261202/` (93.4 s, 1/1 ok, flux-triage
  `p1 PASS`, `p2/p3 AltDetFail` → genuine TEC veto, no page for p2/p3).
- **Verdict vs the inhouse S105 batch page (11-30-2026 run):** statistics
  agree (alt page: `Sec` 2.2921 vs 2.3178 = 1.1 %, `Pri` 1316.68 vs 1320.35
  = 0.28 %, OE/DMM/FA within ≤0.3 %; med page near last-digit; TAT 2.8 % =
  fit-basin class), **the flagged-cell sets are identical**
  (`{Sec−Ter, Sec−Pos, Odd-Evn}` on both pages of both engines) and the
  **blank-panel sets are identical** (alt: Sec only; med: Sec+Ter; Pos blank).
  The degenerate `Sec−*` red cells are therefore TEC's own behavior, not a
  port effect. Full tables + commands:
  `inhouse/docs/iterations/comparison_TIC61724376_S105_20261202.md`.
- **Note (node artifact, not a parity issue):** this node's gnuplot (5.4.3)
  default color sequence is ordered differently from the production one, so locally
  generated TEC pages render **flagged = dark violet (`lt 1`), normal = red
  (`lt 7`)** — the inverse of the production/inhouse "red = flagged"
  convention. Same cell sets, same values; display-only.
- New test aids under `tests/agent/panel_presence/` (panel ink-density
  presence check; red/violet flagged-cell readers for inhouse and TEC PDFs).
- **Clarity of the degenerate `Sec−*` cells (owner-requested, implemented
  2026-12-02, revised 2026-12-03):**
  - page legend: `modshift_page.py::_degenerate_difference_note` +
    `_draw_table` show TWO stacked lines above the base legend when a page
    has a daggered partner, state-specific; straightened wording
    (2026-12-03, "equal the found term" was unclear) — e.g. alt:
    "Some difference statistics were computed with daggered (0†, not-run)
    partners, so each equals the other value alone:" +
    "Pri-Ter = SIG(pri)    Pri-Pos = SIG(pri)    Sec-Ter = SIG(sec)
    Sec-Pos = SIG(sec)"; non-daggered pages show only the base line
    (negative test TCE 0000000007151484-1 S105).
  - table crowding (2026-12-03): the 15 equal columns were wider than
    "Odd-Evn"/"Sec-Pos" at the base font, so those headers overlapped the
    dividers; `_fit_font` now auto-fits each cell's font to its column
    (Odd-Evn → ~7.1 pt, Sec-Pos → ~8.1 pt here; rest unchanged). TEC avoids
    this with wider right-half columns (`a/b/c/d` geometry). Verified: all
    30 table cells fit strictly within their columns on both re-rendered
    pages.
  - docs: `modshift_page.md` new §6.1 + `stat_tests.md` Notes bullet;
  - batch report: `modshift_run_report.py` Jobs-table note appends
    "<det>: <cells> flagged (degenerate: partner not found)".
  - verification: stats/flags/fit of a one-TCE re-run byte-identical to the
    11-30 batch outputs (display-only change); P3 battery ALL PASS.

## 2026‑12‑01

### `--resume`: resume an interrupted batch from its on-disk outputs

*After the 2026‑11‑30 S105 run was cut short by a compute-node outage
(761 of 762 TCEs paged on disk, but the batch died before writing its
`summary.json` / `summary.md` / `run.config.yaml` / `modshift_stats.csv`),
there was no way to "finish" the run: a plain re-run would re-execute all 762
jobs. `--resume` adds that path, and is reusable for any future interrupted
batch.*
- **Wrapper (`inhouse/inhouse_page_wrapper.py`):**
  - New CLI flag `--resume` (threaded `main → group_tasks → task → run_one_page`).
  - New `_resume_result_from_disk(...)`: a job is **complete on disk** when
    BOTH detrends are settled — for each of `alt`/`med` the job folder holds a
    page `.pdf` or that page's own `<stem>.declined.json`.  A complete job is
    re-derived from those disk facts and **skipped** (no setup, no driver); an
    incomplete job (a page missing with no decline record, e.g. killed mid-run)
    falls through and is re-run.  Status follows the usual rules
    (`ok` when ≥1 page, `declined` otherwise); per-page reasons are read from
    the decline records.
  - Resumed records carry `resumed_from_disk: true` and `wall_s: null` (there
    was no run to time).  Their `stats` map still points at the on-disk
    `.stats.json` so `modshift_stats.csv` carries the full 15 per-page
    statistics for them (their `dv_xml` / `dvt_fits` columns are left blank —
    the products were not re-resolved; an honest provenance gap, consistent
    with the existing "empty on LC fallback" convention).
  - `_report_one` no longer formats a `None` wall time.
- **Report (`inhouse/modshift_run_report.py`):** wall-time averages now exclude
  `null`-wall (resumed) jobs instead of counting them as `0`; a new line surfaces
  how many jobs were resumed from pre-existing outputs; the per-job table prints
  `-` for a null wall time.
- **Tests (`tests/agent/s105_resume_20261130/`):**
  - `test_resume_classification.py` — classifies the **real** 762-TCE S105 run
    (758 complete→skip, exactly the 4 incomplete→re-run; asserts the re-run set
    and the ok/declined partition).  PASS.
  - `test_resume_e2e.py` — synthetic offline end-to-end over 5 states
    (both-ok / one-page-declined / all-declined / incomplete / empty): asserts
    the re-derivation, the fall-through re-run, the `resumed_from_disk`
    marker, the null wall time, the resumed-jobs note in `summary.md`, and the
    full stats-CSV rows from on-disk `.stats.json`.  ALL OK.
- **Docs:** `--resume` added to `README.md`, `docs/running_inhouse_pipeline.md`,
  and `docs/inhouse_page_wrapper.md` §3 (options table).
- Forward-looking: existing `runs/…` folders are untouched; a resumed run writes
  its combined final artifacts into the same workdir as the interrupted one.

### Fix: `--fits-dir` values were silently dropped by the worker

*While wiring `--resume`, found that `group_tasks` stored the user's
`--fits-dir` list under the key `fits_dirs2`, but `run_one_page` read
`task["fits_dirs"]` — so user-supplied DVT/FITS directories were **not
forwarded to the driver** (only the MAST cache path was used). No code read the
`fits_dirs2` key, so the extra dirs were dead on arrival. Renamed the key to
`fits_dirs`; the user dirs are now searched (before MAST) as intended.*

## 2026‑11‑30

### `run.config.yaml` now carries the CLI invocation

*The run-level snapshot was missing *how the run was launched* —
`nproc`, `mode`, `local_only`, `retries`, `timeout_s`, the CSV and the
source/extra directories existed only in `summary.json`'s `run.inputs`
(e.g. `runs/…S105…1620/run.config.yaml` had no CLI context at all).*
- `inhouse/inhouse_page_wrapper.py::_run_meta`: the `inputs` dict is now
  built once and embedded in the `run.config.yaml` provenance as
  `_meta.inputs` — the **same dict** that lands in
  `summary.json["run"]["inputs"]`, so the two artifacts can never drift
  apart. The snapshot is now self-contained on handoff.
- Battery (`tests/agent/testing/test_layout_and_report.py`): new e2e checks
  that `run.config.yaml` exists at the workdir top level, that
  `_meta.inputs` records `nproc`/`local_only`/`csv`/`workdir`/`retries`/
  `timeout_s`, and that it equals `summary.json`'s `run.inputs` byte-for-byte
  (JSON).  ALL OK.
- Docs updated to match (`inhouse/README.md`,
  `docs/running_inhouse_pipeline.md`, `docs/inhouse_page_wrapper.md`,
  `docs/configuration.md`).  Forward-looking: already-shipped `runs/…`
  folders keep their original `run.config.yaml` untouched.

### Independent med/alt page generation (no cross-page decline short-circuit)

*Owner-ratified design change (2026‑11‑30): generating the `_med` page must not
depend on the `_alt` page's success, and vice versa — matching the TEC
reference architecture, where the two runs are **two separate
`modshift_test.py` invocations** (`iteration 1` = DV-median flux,
`iteration 2` = alternate/smoothn flux), each over all TCEs, each unable to
block the other.*

*Previously the driver built the pages in one sequentially-evaluated list
literal (`inhouse/modshift_tess.py`, old L1028‑1032) and propagated a
`ModshiftDeclined` raise across it — so a decline on the first-built page
(`alt`) **silently skipped** the second (`med`), discarding a page TEC would
have kept; a decline on `med` left an `_alt.pdf` orphan (the 9 alt‑only
jobs in `runs/…S105…1620/summary.json`). A `_med`‑only job was impossible.*
- **Driver (`inhouse/modshift_tess.py`):** the page plan is now an explicit
  list and each page is built in its own `try/except ms.ModshiftDeclined`:
  a declined page writes **its own** `<stem>.declined.json` (same schema as
  the job-level record), continues, and the job is `declined` (exit 3) **only
  when every page declined**. The two iterations' fits/statistics were already
  independent; only the *sequence short-circuit* was removed.
  No page is ever fabricated.
- **Wrapper (`inhouse/inhouse_page_wrapper.py`):** status is computed from
  **per-page disk facts**, not from a single job-level exit code — each of
  `alt`/`med` is recorded as `ok` (`.pdf` present) / `declined` (its own
  `.declined.json` present, reason captured into `page_reasons`) / `absent`
  (e.g. conditioning-stage decline that bails before any page).
  Job status = `ok` when ≥1 page was produced, `declined` when none was
  (all declined, or a conditioning decline), `error` otherwise.
  New record fields: `page_status`, `page_reasons`; the legacy
  `decline_reason`/`declined_artifact` semantics are preserved so historical
  `summary.json` files still render.
- **Report (`inhouse/modshift_run_report.py`):** a new **"Pages declined
  (per-page)"** failure section lists each declined page (TIC‑detrend,
  grouped by reason) *independent* of the whole-job `declined` tally;
  the Jobs table note appends "; <det> declined" on otherwise-ok jobs
  (e.g. "1 page(s); med declined"); the "Pages produced" wording no longer
  assumes 2-per-ok-TCE.
- **Verified (evidence: `/tmp/opencode/s105_indep_e2e`,
  `/tmp/opencode/s105_indep_wrapper`, `/tmp/opencode/s105_indep_gate`,
  2026‑11‑30):**
  * `224285325‑p1` (was `declined` + `_alt` orphan in S105): now
    **`status=ok`**, `_alt.pdf` produced, `_med` cleanly declined with its
    own `_med.declined.json` — `page_status={alt:ok, med:declined}`.
  * `176797766‑p1` (was `declined`, no pages): `status=declined`,
    **both** `_alt.declined.json` *and* `_med.declined.json` written —
    proof both pages were actually attempted (the old code would have
    short‑circuited at `alt`).
  * healthy control `144495867‑p1`: both pages ok, `status=ok`.
  * conditioning-decline controls `61965938‑p2`, `144495867‑p3`,
    `209405585‑p2`: exit 3, clean `SmoothnUnderflow` decline, no traceback,
    `page_status med=absent` (honest — bailed before any page).
  * P3 parity battery (`tests/agent/port_review_battery/`): ALL PASS;
    layout/report battery (`tests/agent/testing/test_layout_and_report.py`):
    ALL OK (two page-count/leftover assertions reworded to match the new
    copy, no semantic change).
- **Behavioural note:** the 9 S105 "alt‑only, med declined" TCEs will now
  report as job `status=ok` (1 page) with a per-page `med` decline, rather
  than job `declined` with an orphan `_alt.pdf`. Statistics are unchanged
  (both fits were always independent); only the *tally semantics* shift.

## 2026‑11‑25

### Clean decline for a DVT with no usable out‑of‑transit detrend band

*Fixes the 3 `error` jobs in
`runs/tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-24-2026_1620`
(`144495867‑p3`, `209405585‑p2`, `61965938‑p2`), which crashed with
`IndexError: index 2 is out of bounds … size 0` in
`detrend_with_smoothn_edgefix` (`inhouse/tec_detrend.py:150`).*
- **Diagnosis (evidence: `tests/agent/s105_smoothn_empty/`):** a faithful
  replay of each job's exact driver data path
  (`parse_dvxml` → `dvt_fluxes.make_fluxes`) shows the input handed to
  `smoothn` — the **in‑transit‑excluded valid PDCSAP band** — has
  **0 / 0 / 3** points (vs **2366** for a healthy contrast candidate).  A
  DVT whose flux is valid only in‑transit (or all‑invalid out‑of‑transit)
  therefore reaches the smoothing‑parameter estimate with an empty band.
- **Reference latent defect (reported before changing, per AGENTS.md):** the
  TEC reference `code/fluxts_conditioning.py:195‑201` + `code/smoothn.py:47‑49`
  have the **same** shape — `smoothn` early‑returns a *bare* array for `< 2`
  inputs, then the caller indexes `[2]` and raises `IndexError`.  Our port
  reproduced it faithfully.  This is the first class of the reference we are
  deliberately *diverging* from with a clean decline (same precedent as the
  F1/F4 flat‑/no‑solution gates).
- **Fix (ratified option (b), 2026‑11‑25):** a new `SmoothnUnderflow` domain
  exception, raised from `detrend_with_smoothn_edgefix` when the trimmed
  detrend band has `< 2` points (a no‑op for any well‑populated input), and a
  matching `try/except` in the driver (`modshift_tess.py`, `--dvt`
  conditioning stage) that routes it to the existing F1/F4 decline contract —
  a reasoned `DECLINED` print, a `<stem>.declined.json`, and **driver exit 3**
  (→ wrapper `status: declined`).  No change to any well‑populated statistic.
- **Gates green:** healthy e2e (contrast candidate) → exit 0 + page (unchanged);
  degenerate e2e ×3 → exit 3 + `.declined.json`, no traceback; P3 battery
  (`port_review_battery`) + layout/report battery pass.

### `summary.md` report: operator note + pre‑decline page accounting

*Follow‑up to the 2026‑11‑24 report (used when backfilling a report for
`runs/tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-24-2026_1620`, a run
performed on the pre-`targets/` layout):*
- `render_run_report` / `write_run_report` gained an optional **`note`**
  (rendered under the header) for operator provenance lines — e.g. a
  backfilled report for a copied / reorganised run directory.
- The page count line now splits **ok‑TCE pages** from **pre‑decline
  leftover pages** recorded on declined jobs (driver rendered the `_alt`
  page before the decline fired; the wrapper lists what is on disk).  The
  S105 run: 1474 ok pages + 9 leftovers, previously lumped as 1483 "2 per ok
  TCE".
- **Truncation fix (owner Q 2026‑11‑25):** the Failures bullets were slicing
  each decline reason to 110 chars — the displayed text lost the trailing
  clause, and the 110‑char key could merge genuinely‑different reasons.
  Reasons now render **in full** and group on the full string (pinned by two
  new checks: tail text present; near‑identical reasons differing only past
  char 110 stay two separate bullets).  The Jobs‑table note column keeps a
  shorter note by design (wide table) — the full reason is one section up /
  in the `<stem>.declined.json` record.
- Test suite updated for both (35 checks, offline).

---

## 2026‑11‑24

### Run layout (`targets/` folder) + human-readable run report (`summary.md`)

*Branch `feat-run-layout-and-report-20261124` (owner feedback, 2026‑11‑24:
(a) "the folders for each target should be inside a targets folder, otherwise
it is easy to lose the files not in those folders"; (b) the run JSON is not
easily human-readable — a companion `.md` file with the run setup, totals per
target/TCE, average time per TCE, failure categories; starting from the run
name, CSV path, start time, wall time, nproc, git commit, …):*
- **Layout:** per‑target job folders (`<tic16>_S<run>_<mode>/`) now live one
  level deep under the run's `targets/` sub-folder
  (`<workdir>/targets/<tic16>_S<run>_<mode>/`).  The run‑level artifacts —
  `summary.json`, the new `summary.md`, `run.config.yaml`,
  `modshift_stats.csv` — sit at the workdir root, unambiguously.  Single
  source of truth: `TARGETS_SUBDIR` in `inhouse_page_wrapper.py`
  (applied in `run_one_page`'s `out_dir`; the `--dry-run` plan output shows
  the same path).  Pre‑2026‑11‑24 run records on disk are untouched; the
  1k spot‑check comparator now reads both layouts.
- **Report:** new module `inhouse/modshift_run_report.py` writes
  **`summary.md`** next to `summary.json` (non‑fatal convenience output,
  exactly like the stats CSV).  Sections: **Setup** (run dir name + path,
  the TCE‑list CSV actually used, start/end UTC + wall time, host, python,
  workers, product‑source policy, engine config + snapshot, git commit +
  tree‑dirty flag), **Tally** (targets = distinct TICS: all‑ok / all‑declined /
  with‑a‑failure / mixed, and TCEs = jobs: ok / declined / failed, pages,
  per‑mode), **Processing time** (average wall time per TCE with
  median/min/max + the ok‑TCEs‑only average), **Failures** (declined jobs
  grouped by their `declined.json` reason; errors grouped by setup category
  — seed‑DV‑XML / run‑DVT resolution, timeout, worker exception (F10),
  driver failure, other — with the affected TICS), and a **one‑row‑per‑TCE
  table** (status, wall time, output dir relative to the run, note).
- **Tests:** `tests/agent/testing/test_layout_and_report.py` (33 checks,
  offline): the job folder lands under `targets/` (and NOT at the root) for a
  real setup‑failing `run_one_page`; report content for a synthetic mixed
  batch (tally/average/failure‑categories/jobs table/dirty‑git/mixed‑target
  class/missing‑manifest); and an end‑to‑end `main()` batch on a real CSV row
  (local‑only → setup error) proving the new layout + `summary.md` + exit
  code.
- **Docstring fix:** the wrapper's own module docstring still described the
  removed batch light‑curve fallback (`lc_fallback`) — corrected to the
  ratified DVT input contract.
- **Gate set green:** the new test file, `test_product_acquisition_g2.py`,
  `test_group4_hygiene.py`, `test_name_sectors_f14.py`, and the P3 battery
  (`port_review_battery/run_battery.py`).

---

## 2026‑11‑23

### Docs refresh: ratified G1/G2/G4 behaviour in the user docs + port status

*Branch `docs-post-parity-refresh-20261123` (docs only, no code):*
- **`inhouse/README.md` (front door, owner‑edited):** Goal/Motivation/Method
  project intro at the top; the "when things go wrong" table and the
  exit‑code/tally sections updated to the Group‑1 reality — the three clean
  rejects are now `status: declined` (driver exit 3, `<stem>.declined.json`),
  tallies `n_ok`/`n_declined`/`n_error`.
- **`inhouse/docs/inhouse_page_wrapper.md`:** the batch-input step is the
  ratified **DVT input contract** (run's dvnum‑paired XML+DVT is the only
  auto input; unresolvable → clean per‑job setup ERROR; `lc_fallback`/`--lc`
  is a manual tool); FFI product grammar corrected to the official TESS‑SPOC
  HLSP `_tess_v1_` form; F2 dvnum‑freshness semantics documented;
  `--use-latest-dv-products` in the flag table; output tree/provenance use
  `timing_p<nn>.json`, per‑TIC cache layout (F16), dvnum notes,
  declined records.
- **`inhouse/docs/running_inhouse_pipeline.md`:** inputs/steps/outputs/exit
  codes aligned to the same contract (DVT pair, `declined` status, planet‑
  named timing, summary tally fields).
- **`inhouse/docs/modshift_page.md`:** input framing (run pair = only auto
  input; `--lc` manual), driver `--mode {2min,ffi}`, `timing_p<nn>.json`.
- **`AGENTS.md`:** "Current Project Status & TODOs" updated — **the port is
  complete for the modshift stage** (parity achieved 2026‑11‑23; G1/G2/G4
  ratified + implemented + merged; 1k spot‑check confirms the conclusions;
  residual deltas are the ratified policy/latent classes; no blocking TODOs).
- Historical docs (`iterations/*`, `tec_issues/*`, dated reports) left
  untouched — they are the record of what happened when.

---

### 1k spot‑check: the ratified G1/G2/G4 changes do not alter the 1k S14‑86 conclusions

*Verification run (branch `spotcheck-1k-revalidate-20261123`, evidence in
`runs/test/spotcheck_1k_revalidate_20261123/` + `tests/agent/spotcheck/README.md`):*
12 diverse S14‑86 TCEs (anchor, 6 with‑secondary, 4 primary‑only incl. p2/p3,
and the F19 depth≤0 class) were re‑run through the current main wrapper with
the identical input products as the 2026‑11‑08 1k run (same local run XMLs,
dvnum 00971; DVT re‑fetched by the current pair‑rule/Mast path into the F16
per‑TIC layout under the F26 single‑downloader guard; F2 freshness check on
its documented default). Batch: **11 ok / 1 declined / 0 error**.

- **342332827‑p2 (F19 class): OLD paged → NEW declined** with a
  `…alt.declined.json` provenance record — the fabricated‑depth‑seed cohort
  now matches TEC's non‑paging; the 1k vet‑flip cohort shrinks in the
  TEC‑consistent direction.
- **All 11 paged TCEs: statistics reproduced at the last‑digit level** (new‑vs‑
  old worst relative diff 0 … 6.2e‑10; several branches bit‑identical) — pure
  BLAS thread‑reorder wobble between run states (10×6 threads on 2026‑11‑08 vs
  4×18 under the F9 cap), not a code drift.
- **TEC agreement verdicts (within_1pct/within_5pct): 0 flips** across all 15
  stats × both branches for every TEC‑published row; flags unchanged.

*Conclusion: the 1k relerror / vet‑flip study stands on current main; a future
full re‑run may show a handful of ~1e‑10 digit shifts depending on the
node/thread state, but no verdict change is expected.*

---

## 2026‑11‑21

### Group 4 ratified + implemented: hygiene fixes (F6/F8/F9/F10/F22/F27)

*Owner directive ("fix all of them"): the six hygiene/mechanical fixes. All are
runtime/ops hygiene — **no numeric change** — on branch
`port-ratified-G4-hygiene-20261121`, gated on the G4 hygiene probe, the P3
battery, `degenerate_sweep.py`, and the still-green G2 probe on the same tree:
*

- **F6 — no fd leak in `_open_xml`.** The gzip-sniff stream is now opened,
  read and closed (`with`) before the real handle is returned; plain + gz XML
  behave identically (probe: fd count stable over 240 open/close cycles).
- **F8 — `--retries` actually used.** Threaded through all five wrapper
  download entry points (`resolve_seed_xml` → `_mast_xml`;
  `lc_fallback_product` → `resolve_product`; the F2-upgrade download; the
  run-DVT resolution → `resolve_run_dvt` → `download_mast`), and
  `tec_products.resolve_run_dvt` / `resolve_product` forward it (probe: a
  `retries: 7` task delivers `retries=7` to `download_mast`).
- **F9 — BLAS/OMP thread cap in the driver env.** `floor((cores × 0.9) /
  nproc)` (the "keep 10% free" rule applied per worker, ≥ 1) exported as
  `OMP/OPENBLAS/MKL/VECLIB/NUMEXPR_NUM_THREADS`; `nproc` is passed per
  `group_tasks` task.
- **F10 — a worker-external exception no longer aborts the batch.** It becomes
  a per-job `status="error"` result (`worker exception (F10): …`); both the
  nproc=1 and `ProcessPoolExecutor` paths keep running and still write
  `summary.json` + the stats CSV (probe: forced raise, nproc=1 and nproc=2).
- **F22 — `smoothn` no longer imports matplotlib at import time.** The import
  moved into the `__main__` self-test (its only `plt` use); the `smoothn()`
  body is byte-identical numerically to the ground-truth `code/smoothn.py`
  (probe: `max|d|=0`; `tec_detrend` still imports).
- **F27 — planet-named stage timings.** `timing.json` → `timing_p<nn>.json`
  (driver `--timing-out` + summary fold-in), so concurrent candidate jobs of
  the same target (shared per-(tic, run, mode) out_dir) no longer clobber each
  other's stage timings (probe: distinct `timing_p01.json` / `timing_p02.json`).
- **Probe (offline):** `tests/agent/testing/test_group4_hygiene.py` (F6 fd
  stability + content; F8 signature capture + runtime `retries=7` delivery;
  F9 env caps for two planets; F10 forced-worker-raise batch survival; F22
  import-time + numeric equivalence to ground truth; F27 per-planet timing
  names).
- Findings doc `inhouse/docs/port_review_20261119.md`: F6/F8/F9/F10/F22/F27
  rows + the Group-4 and P5 status lines updated to implemented.

---

## 2026‑11‑20

### Group 2 ratified + implemented: product-acquisition rules (F2/F5/F14/F15/F16/F26) + DVT input contract

*Owner sign-off (2026-11-20) ratified the Group-2 product-acquisition set. All
items are input-path only — **no numeric change** — gated on the G2 probe, the
F14 probe, the P3 battery, `degenerate_sweep.py`, and the driver standalone
regression (`0000000102161004-p1`, dvnum 971 pair: EXIT 0, fit identical to the
pre-change run). Branch `port-ratified-G2-product-acquisition-20261120`
(commits `a6684e7`, `a7e963a`, `4fe64c7` + F2/F5/F16/F26):*

- **F2 — dvnum freshness rule (the "newer" concept).** "Newer" = the **dvnum**
  near the end of a 2-min DV product name; the XML and DVT **share** it (a pair,
  so they upgrade together). The FFI family has **no** dvnum (its version is the
  fixed `_tess_v1_` token) so the check does not apply; a portal blip skips the
  check. Default: the user's local product **wins** and a `dvnum-stale: using
  local dvnum X …` note is recorded; `--use-latest-dv-products` (default off)
  upgrades to the portal product (DVT re-derived by the pair rule, planet
  re-verified, `dvnum-upgraded X -> Y` note). New helpers:
  `tec_products.product_dvnum` / `mast_newest_dvnum`.
- **DVT input contract (ratified).** The run's single federated (XML, DVT)
  dvnum-paired product is the **only** auto input: no light curve (F3, Group 1),
  no per-sector auto reconstruction (removed); unresolvable pair → clean setup
  ERROR. `lc_fallback_product` remains an explicit manual parity tool. The
  driver `--dvt nargs="+"` is kept only for explicit user-supplied federation.
- **F14 — `name_sectors` = only the `s`-prefixed 4-digit token** (the
  `-0055_dvr.xml` → {14,55,86} phantom repro is fixed), **plus the official FFI
  DV grammar verified 2026-11-20 from the TESS-SPOC HLSP page (updated
  2026-11-11)**: `hlsp_tess-spoc_tess_phot_<tid>-s<start>-s<end>_tess_v1_{dvm|dvr|dvs-<tce>|dvt}.{xml|fits}`;
  `mast_name_candidates` now emits the official `_tess_v1_` grammar first (stale
  legacy attached spelling last), and `run_dvt_name` pairs FFI `…_tess_v1_dvr`
  → `…_tess_v1_dvt`. (Commit `a6684e7` + grammar in this commit.)
- **F15 — do-not-cache-empty** MAST portal results (a transient blip is
  re-queried on the next lookup; populated results still cached).
  (Commit `4fe64c7`.)
- **F16 — unified cache layout:** all downloads land in the per-TIC
  `\<cache\>/tess_phot_<tic16>/` layout (both `resolve_product` and the
  `lc_fallback_product` MAST fallback), so `discover_sectors` sees everything.
- **F5 — family parameterised** (no hardcoded `2min`): the standalone driver
  gains `--mode {2min,ffi}`; the family is inferred as `--mode` >
  `family_of(--dvxml/--dvt)` name > `"2min"` and threaded through
  `fetch_dvxml(family=)` to both the portal and astroquery paths.
- **F26 — exactly one downloader per file:** per-destination `flock`
  (`<name>.lock`) + dedup-first re-check under the lock + a unique in-flight
  name `\<dst\>.part.<pid>.<hex>` + atomic `os.replace`. Proven by a 16-thread
  same-product race probe (all copies complete, no `.part*` litter).
- **Probes (offline):** `tests/agent/testing/test_product_acquisition_g2.py`
  (F2 freshness scenarios on the real 971 seed XML + `product_dvnum` /
  `run_dvt_name` / FFI-grammar units + F15 cache semantics + F16 dest + F26
  race) and the updated `tests/agent/testing/test_name_sectors_f14.py` (FFI
  official v1 + legacy spellings).
- Findings doc `inhouse/docs/port_review_20261119.md`: F2/F5/F14/F15/F16/F26
  rows + the Group-2/§P1.5 progression tables updated to implemented status.

### Group 1 ratified + implemented: decline machinery (F1/F19) + distinct `declined` status (F4) + LC fallback removed (F3)

*Owner sign-off (2026-11-20) locked the port to the **modshift stage only**
(fit → 15 statistics → page): it does not port the chain's population
pre-selection gate (`modshift_test.py` L370-380) nor the sesMes / flux-triage
vetoes, and it does **not** copy TEC bugs/quirks (F20 report-only; F21's
sub-1e-2 sig-zeroing not added; F25 `_fmt` stays in-house, pinned by the P3
battery). **Group 1 is now implemented** (branch
`port-ratified-G1-decline-20261120`), no numeric change:

- **F1 / F19 — decline instead of fabricating.** A trapezoid fit with no usable
  solution no longer falls back to the SPOC limb-darkened model, and the port's
  invented "dip-at-seed-epoch / 2e-3" depth seed was **removed**.
  `inhouse/modshift_page.py::trpz_fit` now returns `None` unless the DV-XML
  depth is a positive finite value; the driver (`inhouse/modshift_tess.py`)
  declines on a failed fit. Net effect: the **342332827-p2** class (XML depth
  = 0, which TEC did not page) now declines to match TEC.
- **F4 — a distinct `declined` status.** The engine raises `ModshiftDeclined`
  (a `ValueError` subclass, so existing `except ValueError` probes such as
  `degenerate_sweep.py` keep working); the driver exits **3** and writes a
  `<stem>.declined.json` provenance record; the batch driver
  (`inhouse/inhouse_page_wrapper.py`) maps exit 3 → `status="declined"` —
  distinct from `"ok"` / `"error"` — and counts it separately in `summary.json`
  (new `n_declined` / `n_error` tally) + the `modshift_stats.csv` manifest.
- **F3 — no light-curve fallback, ever.** A missing per-sector DVT FITS is now a
  hard setup ERROR in the batch path (inputs are per-sector DVT FITS + DV XML);
  `lc_fallback_product` and the driver `--lc` route remain only as an explicit
  *manual* parity tool.
- **F23** recorded as a **documented port-policy** (the port pages the
  gated-out cohort); no code change.

*Validated (none of this is a numeric change, so the 1k 18 353-cell suite is
not the gate — it remains the gate for any later numeric change):
`tests/agent/probes/degenerate_sweep.py` (flat / no-in-transit declines still
fire; good models still render) **ALL OK**; P3 battery
`tests/agent/port_review_battery/run_battery.py` (F17 config drift + F25 FORMAT
bands) **ALL PASS**; and a direct `trpz_fit` probe (F19 invariant: a valid
positive seed fits; `None` / `0.0` / negative all decline). Recorded in
`inhouse/docs/port_review_20261119.md` (STATUS — RATIFIED DECISIONS).*

---

## 2026‑11‑19

### Multi‑day modshift‑port pre‑deployment review: report + test battery (closed)

*Pre‑deployment final review of the in‑house modshift port, run report‑first
(zero production‑code changes this pass). Full findings, per‑phase evidence
and the restart anchor live in
[`inhouse/docs/port_review_20261119.md`](inhouse/docs/port_review_20261119.md),
committed phase‑by‑phase on `port-review-report-20261119` and merged to
`main` (no push). Deliverables this pass:*

- **Phases P0–P5 complete.** P0 architecture/contracts; P1.1–P1.6 engine‑by‑
  engine (fit, 15‑stat, flux+conditioning, page+flags, product resolution,
  orchestration); P2 seams; P3 edge‑case battery; P4 perf audit; P5
  finalization. 27 findings (F1–F27) issued.
- **Engine verdict:** the fit + 15‑statistic engine is **verified verbatim**
  against `code/modshift.cpp` + the TEC chain, and **parity‑gated** to the 1k
  S14‑86 18 353‑cell relative‑error suite (12 633 ≤ 1 %, 3 639 ≤ 10 %, 2 081
  > 10 %). The residual live divergence is the **99‑cell zero‑class /
  Odd‑Even degeneracy cohort** (77 OE + TAT/ter/pos families) — a
  subtest‑degeneracy‑handling difference (port `not‑applicable` gates vs C++
  always‑compute), scoped in §P1.3, not a core‑scan defect.
- **Closed / enforced / pinned:** **F13** (sector decode == the TEC chain's
  source, 60/60) and **F18** (limb‑darkening fallback unreachable, 60/60)
  CLOSED with probes; **F17** promoted to an automated no‑drift invariant;
  **F25** formatting bands pinned.
- **New test battery** `tests/agent/port_review_battery/`
  (2 guards + runner, ALL PASS): `battery_F17_config_drift.py`
  (AST‑checks all 53 `cfgget` parity fallbacks against `config.DEFAULTS`),
  `battery_F25_fmt_bands.py` (pins `_fmt`'s bands incl. the latent ≥1e6
  break). Plus probes `tests/agent/probes/p2_sectordecode_scan.py` and
  `p2_limb_default_scan.py`.
- **M‑class open items isolated** to 4 policy calls (F1/F19/F23 the
  paging‑population family; F2/F3 input provenance) + 2 cheap parity‑neutral
  input fixes (F14 phantom‑sector matcher, F26 shared‑cache `.part` race).
- **Deferred 6‑step fix plan** (post‑review), each step gated on the 1k
  18 353‑cell suite + the P3 battery. No `code/`/`doc/`/production changes;
  one suspected C++ display quirk (F20 `BIN_NOERR` `bindat[2]`, live in `PLOT` L920-922) flagged **report‑only**
  per the report‑first rule.

---

## 2026‑11‑17

### Band-0 wording corrected (supersedes the "single −100 % spike" claim)

*While answering "where did the tail_framing magnitude × error-band table
come from?" the cells-CSV measurement (2026-11-17, from
`runs/analysis/relerror_1k_tevmit_20261109/onek_tevmit_fullprec_relerror_cells.csv`)
showed the earlier band-0 wording was wrong: band 0 holds **589 both-zero**
cells (TEC and in-house both print 0; `inhouse/relerror_report.py` defines
their relative error as exactly 0.0 → central bin; 87 % of the band's 674
defined cells) **plus 85 in-house = 0 / TEC > 0 cells** at exactly −100 %
(80 in the 10–100 % band, 5 tip just over by float rounding); the genuine
`denom_zero` class (TEC = 0, relative error undefined) is the 7 cells
**excluded** from the table (18 353 = 18 360 − 7), not the 85.  Corrected:
the v3 magstep docstring, `runs/analysis/relerror_1k_tevmit_20261109/README.md` §3.4
(incl. the Ter ≥5-band note, which now credits its 12.3 % to 40 real
large-value disagreements, both engines at |value| ≥ 5, e.g. 171510762-p1
med tec 10.38 vs ih 23.42), the v1 magband in-figure footnote (15 figures
regenerated), and the `runs/analysis/sme_family39_20261114/tail_framing.md` note.
The figures themselves were always plotting the data correctly — only the
prose was wrong (the claim first entered the docs with the v3 polish,
commit b578235).*

### Local‑TEC vs port tier on the 28 provenance TCEs: verified, no tier difference

*User question: "going with the local TEC modshift results and comparing to
the port, would there be any tier assignment differences?"  Answer: **no** —
verified, not argued.  New audit
`tests/agent/parity/onek_28prov_asis_vs_port_tier.py` re‑derives the fired
tier tokens for all 28 provenance TCEs (27‑decisive PROVENANCE incl. anchor +
6 PROVENANCE (OE) + 1 NO‑ASIS) from the as‑is jobs' own `spoc_modshift_*.txt`
pass‑test flag columns (UniqAlt/UniqDV ← primaryGd; hasSec‑alt/‑med ←
secondaryGd+override; OE‑alt/‑med ← sigoe vs 2.8/4.0 per the row's `oe_thr`;
4 of the 27 read from `jobs_retry4/` after the original SES timeouts),
compared with the port tokens of `runs/analysis/sme_family39_20261114/
tier_change_39.csv` under the `rank_tces.py` L436-554 waterfall (context
tokens held constant on both sides, same convention as that table).
Result: 23/27 identical token sets AND tier; 4/27 one boundary token
straddle, all tier‑neutral (120422248 p2: port OE‑alt 2.851 > 2.8 > as‑is
2.42; 274696349 p1: port 2.838 > 2.8 > as‑is 2.79 — production 2.53/2.33
on the as‑is side; 324596129 p1 + 358018612 p1: port's extra hasSec‑alt on
the non‑flipped alt branch); 219886144 p1: no local‑TEC page
(flux‑triage `ses2MesFail`) → no local tier vs port T1 (gate‑level).
Summary note recorded in `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` next
to the 27‑family bucket table.*

---

## 2026‑11‑16

### DVT‑run per‑target layout, magstep‑figs v3 rework, and 5‑TCE doc correction

*Three user‑requested changes.  (1) Layout: the 968 per‑target folders of
`runs/inhouse_1k_s14_86_dvt_2026‑11‑08/` moved under a new
`per‑target‑results/` subfolder (9 non‑target top‑level files untouched);
every in‑repo reader of that run was patched to the same layout
(`tests/agent/parity/{tevmit_1k_adjudicate,tevmit_1k_relerror_tables,
tevmit_1k_extract_15stats,tevmit_1k_value_tail_diagnosis,
cpp_oracle_2tce}.py`, `tests/agent/audits/{tier1_gate_tecref8_compare,
screen_remaining_conflicts_void,tier1_gate_decompose}.py`,
`tests/agent/batches/onek_dvt_parity_run.py` incl. its writer outdir +
docstrings; `runs/inhouse_1k_s14_86_dvt_2026‑11‑08/SUMMARY.md` §5 artifact
list updated).  (2) Figures: `onek_tevmit_relerror_magstep_figs.py` reworked
to **v3** per feedback — the explanatory text above/below the plot (two
subtitle lines, the per‑band stats table, two footnotes) is removed; the
legend sits just above the axis; and each magnitude band's histogram is now
**share‑normalized** (share of that band's own defined cells, 0–100 %) so
"large relative error concentrates in the small‑magnitude range" reads
directly off the curves — small bands spread into the |rel| > 10 % tails
while the ≥5 band concentrates in the central bins.  All 30 figures
regenerated; both integrity checks green (612/cell accounting;
12 633 / 3 639 / 2 081 severity totals); Ter_alt, DMM_alt, FA1_med
visually verified.  (3) Documentation corrected from measured evidence
(collected 2026‑11‑16): the previous "shallow / sub‑noise" framing of the 5
no‑summary TCEs was disproven for 3 of 5.  The legacy 2026‑11‑05
LC‑fallback batch **paged** 193627658 p5, 374963778 p1, and 359677968 p1
with **degenerate fits pinned at exactly the 10×‑seed depth bound**
(`depth_bound_max_seed_fac: 10.0` — fitted depths 4113 / 6.67e6 / 2967 ppm,
sigpri 165 / 121 / 79.8, sigma ≥ tdepth on all three), i.e. the fit latched
each star's multi‑percent non‑transit (EB‑like) structure instead of the
SPOC dip; 455896112 p1 is flat in both batches; 102223217 p3 is Gate B
("no in‑transit points") with only 4 transits in S14‑S86.  Folded‑npy
measurements give median |deviation| 2.2–96.7 % on these light curves vs
0.33–1.67 % in shallow‑fit control TCEs that page fine at equal or smaller
SPOC depths (158 paged rows < 411 ppm, sigpri ≈ 13–140) — the discriminator
is dip‑vs‑baseline contrast, not absolute depth.  374963778 p1 =
deep eclipsing‑binary‑like candidate (TEC flux‑triage also vetoes).
Same-day follow-up (v3 polishes): y-axis relabeled **"TCE fraction in
magnitude band (%)"**, auto-fit to the tallest band share (1.18× peak,
5 % floor — no more fixed 0–100 % axis) so low-amplitude statistics fill
their panel; band-0 legend entry renamed **"either = 0"**; README §3.4
now records the measured band-population evidence (10/15 statistics span
≥3 bands with the |rel| > 10 % mass in the small bands — odd_evn
90.6 % → 9.6 % across bands — vs 5 narrow-range statistics where the
banding is near‑trivial).  Corrected: `runs/analysis/relerror_1k_tevmit_20261109/README.md` (§4 rewritten,
§1 zero‑class wording, §3.4 v3 description, §5 wording; §4 now cites the
legacy‑batch log + npy evidence), `runs/inhouse_1k_s14_86_dvt_2026‑11‑08/
SUMMARY.md` §3 (correction note + per‑TCE batch‑by‑batch table + mechanism),
and `NO_STATS_NOTES` in `tests/agent/parity/tevmit_1k_relerror_tables.py`.
The "not a port regression" conclusion stands and is now better supported:
port (DVT), C++ reference, legacy batch, and TEC production all agree on no
page / no resolvable in‑transit dip for all five.*

### Per‑statistic+page relative‑error figures: all magnitude bands as step curves in one panel

*User‑requested third rendering of the 1k relative‑error cells (supersedes the
layouts of the two earlier sets, same data and same bin/severity
conventions): **one figure per statistic + page (alt/med)** — 30 figures —
holding **all** statistic‑magnitude bands (0 / <1 / 1–5 / ≥5, min of the two
engines' |values|) in the **same panel** as separate **step curves**
(color + line style + marker, grayscale‑safe — no filled bars), with the
severity structure drawn as light shaded regions + vertical guides at
±1 % / ±10 % / ±100 % (|rel| ≤ 1 % unshaded, 1–10 % light amber `#d9a441`,
> 10 % light red `#c25b4e`), so the near‑zero‑magnitude band's wide relative‑
error tails are seen on the same axis as the large‑magnitude band's tight
core.  Per‑band monospace stats lines (n, ≤1 % / ≤10 % / >10 % shares; the
band‑0 line also lists both‑zero — plotted at 0 % — and denominator‑zero
cells, whose relative error is undefined by construction) replace the
per‑panel lines of the v2 set.*

 - **Generator:** `tests/agent/parity/onek_tevmit_relerror_magstep_figs.py`.
   Outputs (git‑ignored ``runs/`` artifacts in
   `runs/analysis/relerror_1k_tevmit_20261109/`): 30 figures
   `figures/onek_tevmit_fullprec_relerror_magstep_<Stat>_<alt|med>.png`
   (no new CSV — the bin×band counts are the content of the existing
   `onek_tevmit_fullprec_relerror_magband_fullhist_counts.csv`).

 - **Conventions:** bins = `REL_EDGES` of `inhouse/relerror_report.py`
   (−inf…+inf, 17 bins); x‑axis zoomed to the occupied bins plus one empty
   neighbor; severity regions/guides are mapped onto the bin‑index axis of
   the zoomed window (each `REL_EDGES` edge resolves to its boundary index;
   the 100 % guides sit inside the [50, inf) tail bins); xticks every edge
   when the window is ≤ 9 bins, every other edge otherwise.

 - **Data integrity (checked on every regeneration):** per (statistic,
   branch) defined + both‑zero + denom‑zero = 612 paged cells;
   severity‑class totals ≤1 % / (1, 10] % / >10 % = **12 633 / 3 639 /
   2 081** (the `tail_framing.md` grand band sums 12 633 / 2 861 / 778 /
   1 864 / 217 remapped).

### Run README for `runs/analysis/relerror_1k_tevmit_20261109/`

*New `README.md` indexing the run (population accounting: 612 both‑paged /
81 silent / 250 flux‑triage no‑pass / 57 unfiled Tier‑3; cell model; the
12 633 / 3 639 / 2 081 severity totals), all four figure sets (generators,
conventions, regeneration commands, integrity checks), the data tables —
and two deep‑dive sections: **(a) the 5 TCEs with no in‑house modshift page**
(193627658 p5, 374963778 p1, 359677968 p1, 455896112 p1, 102223217 p3) with
the mechanism‑level why — Gate A "flat/zero‑depth model" (trapezoid fit has
no statistically resolvable in‑transit structure: sub‑noise 411 ppm / 297 ppm
dips, the unphysical 66.7 %‑of‑flux "transit" artifact, and the 1260 ppm
dip that is flat on *both* input batches i.e. a shape/coherence problem, not
a depth problem) and Gate B "no in‑transit points for the fitted
trapezoid" (102223217 p3: 6214 ppm but only 4 transits in S14‑86) — plus the
C++‑reference and production corroboration (all five are agreed
no‑signal cases, not regressions); **(b) the 57 unfiled Tier‑3 TCEs**
(a filing‑side choice, not a data veto: all PASS flux triage, identical to
the 193 filed Tier‑3 rows in every 1k‑table column).*

### Per‑statistic full relative‑error histograms, banded by statistic magnitude (SME companion set v2)

*User‑requested revision of the 2026‑11‑15 magband set: keep the **full‑histogram**
style of the preferred ``…_relerror_onlyrel_*.png`` set (fine log‑ish bins
−inf…inf, green |value| ≤1 % / amber ≤10 % / red >10 %, count‑labeled, x‑axis
zoomed to the data), but **broken up by statistic magnitude** — min of the two
engines' |values|, banded 0 / <1 / 1–5 / ≥5 (same rows as the
tail_framing table) — so the zero‑floor story reads directly off each figure:
the top row (near‑zero magnitude) holds the large‑relative‑error tails, the
large‑magnitude rows stay tight.  Layout: 4 magnitude rows (small → large, top
→ bottom) × 2 page columns (alt | med) per statistic; per‑panel stats line
(n, ≤1 % / ≤10 % / >10 % shares, both‑zero / denom‑zero counts for the "0"
row).*

 - **Generator:** `tests/agent/parity/onek_tevmit_relerror_magband_fullhist.py`
   (reuses the exact `REL_EDGES` / severity hex codes of
   ``inhouse/relerror_report.py`` and the magnitude predicates of the
   11‑15 magband script).  Outputs (git‑ignored ``runs/`` artifacts in
   `runs/analysis/relerror_1k_tevmit_20261109/`): 15 figures
   `figures/onek_tevmit_fullprec_relerror_magband_fullhist_<Stat>.png` +
   `onek_tevmit_fullprec_relerror_magband_fullhist_counts.csv`
   (`#` metadata header: stat × branch × band × bin counts, with
   both‑zero / denom‑zero flag rows per band; bucket format `[lo..hi)` keeps
   every CSV field comma‑free).

 - **Data integrity:** severity‑class totals (≤1 % / (1, 10] % / >10 % =
   12 633 / 3 639 / 2 081) asserted against the `tail_framing.md` grand band
   sums at every regeneration (18 353 paged cells).  In‑session cross‑check:
   all 120 (stat × branch × magnitude band) keys × 3 cumulative thresholds
   agree cell‑for‑cell with the 11‑15 magband counts CSV and with the
   per‑cell table — 0 mismatches.

## 2026‑11‑15

### SME close‑out package — 39‑TCE difference family, grouped by issue type (S14‑86, 2‑min)

*Findings / packaging only — no engine changed (diagnose‑only; `code/`,
`doc/` read‑only; suspected TEC quirks reported, not modified).*

The SME close‑out for the 1k parity adjudication is delivered under
`runs/analysis/sme_family39_20261114/` (git‑ignored disk artifact; the committed
artifacts are the two scripts below). The 39 are organized **by issue
type** for per‑issue SME showcases, each group with its own README
(description, "how to showcase" with named example TCEs, index table) and
each TCE with a self‑contained directory (copied PDFs — the tree travels
standalone):

- `01_engine_side_port_gap/` — **5** (102161004* · 117262738 · 21024436 ·
  219865888 · 1200080841; * anchor) — genuine port‑vs‑TEC
  secondary/sigsec engine differences (root‑cause: 3 transit‑window [
  Issue‑1], 2 secondary‑localization on the flat chi2 valley).
  **117262738 p1 and 1200080841 p1 (both T2→T3) are the only
  port‑attributable tier changes in the family.**
- `02_provenance_production_input/` — **27** — as‑is TEC (unmodified code,
  byte‑identical SPOC input) tracks the port; the production page ran on a
  different input state (21 Uniq/HasSec flips incl. anchor 288347732, whose
  Tier‑3 badge is backed at full precision, + 6 OE value straddles with
  port OE == C++ OE to ≤0.3 %).
- `03_borderline_threshold_straddle/` — **1** (390021939 p2) — all three
  engines within 0.3 % of the 2.8 OE gate (T1→T2 at 2.8 only).
- `04_oe_not_run_single_parity/` — **5** — single‑parity light curves; the
  port's honest "not run" sentinel vs the production stale‑tdepth artifact
  (see `five_no_oddeven_report.md`). Note: for 420113351 p5 the as‑is
  chain itself stopped at `ses_mes` on this input (no as‑is report by
  design).
- `05_no_asis_vetted_out/` — **1** (219886144 p1) — the as‑is chain was
  vetted out on the identical input (T3→T1 delta is context, not a port
  defect).

Key numbers (re‑measured this session; supersedes the 2026‑11‑10 L4 count
of 14 — the per‑row replay catches 3 T2→T1 drops the aggregate omitted,
105999792 p2 · 198162530 p2 · 164832748 p1):

- **Tier impact (item 2),** `tests/agent/parity/tevmit_39_tier_change.py`
  (tier rule `code/rank_tces.py` L438‑553 replayed with the port's own
  verdicts; context tokens held constant from the production badge; OE
  gate 2.8, or 4.0 where the production OE token fired above 4.0):
  **18/39 (2.9 % of the 612 paged) TCEs end in a different Tier — 6
  port‑higher (198416052, 219851336, 219785632, 390021939, 117262738,
  1200080841), 12 port‑lower.** Only 2 of the 18 are port‑attributable
  (the ENGINE‑SIDE pair above); the rest are production‑input effects or
  documented edge cases. 2 deltas depend on the OE gate (219785632 p1,
  390021939 p2 — the latter's SPOC SNR = 7.5 resolves to 2.8).
  Output: `tier_change_39.{md,csv}` (CSV with `#` metadata header).
- **As‑is fam12 batch (local TEC reports for the 12 OE rows).**
  `code/tec_chain_wrapper.py --nproc 12 --no-skyline`,
  `runs/tec/tec_asis_fam12_20261114/` (wall 3.8 h): **11/12 OK, 0 vetted‑out,
  1 error** — 420113351 p5 failed at `ses_mes` (rc=None) after 14 457 s.
  All 11 as‑is reports are now in the package (37/39 TCEs have port +
  as‑is + production).
- **Packager (item 3),** `tests/agent/batches/sme_family39_assemble.py` —
  idempotent; maps each TCE to its issue‑type group from the adjudication
  bucket, copies the report sets (port alt/med PDFs + stats.json, as‑is
  alt/med PDFs, TEV/MIT production PDF), and writes the group + per‑TCE
  READMEs. Run it after any new as‑is jobs land.
- **OE not‑run SME write‑up (item 4),** `five_no_oddeven_report.md`.
- **Relative‑error tail framing (item 5),** `tail_framing.md` (median
  absolute error 0.66 ppm in the >100 % band; for |value| ≥ 1 in both
  engines — 73 % of all cells — 72 % agree within 1 %, 88 % within 5 %,
  0.4 % >100 %; above the zero floor the profile is flat; prod/ih ratio
  ≈ 1.0; verdict ladder 573/612 → 39 → 18 → 2).

### tier_change_39 reconciliation — transition matrix + L3/L4/final bridge

`tests/agent/parity/tevmit_39_tier_change.py` regenerates
`tier_change_39.{md,csv}` (in `runs/analysis/sme_family39_20261114/`, git‑ignored)
with two SME‑facing additions:

 - **Tx→Ty transition matrix** (issue bucket × TEC‑tier→port‑tier; zero
   columns kept so pipes‑to‑commas paste is a clean CSV) replaces the
   higher/lower cross‑tab: 18 off‑diagonal (T1→T2 3, T1→T3 1, T2→T1 3,
   T2→T3 2, T3→T1 2, T3→T2 7) + 21 diagonal = 39, plus a per‑bucket
   per‑transition TCE listing.
 - **"Why 18 and not 25 (L3)"** section, computed per row (0 unexplained):
   L3 (modshift‑only tiering) = 24/39 (Nov‑10 aggregate says 25 = 8
   port‑higher + 17 TEC‑higher; per‑row replay = 9 + 15; boundary case
   274696349 p1, OE gate straddle 2.84 vs 2.33 at the 2.8 gate); final‑
   tier change = **18/39** (this table); the 24−18 gap = exactly 6
   context‑masked rows (230015746 p1, 274696349 p1, 357130705 p2,
   411607575 p1, 427151794 p2, 705254744 p1 — production's
   CenOOT/CenTIC/PDCsummary/RpBig/Planet? tokens pin the final tier
   equal on both sides); invariant **final⊆L3** verified per row; and the
   Nov‑10 L4→final bridge: 14 + 3 T2→T1 (105999792 p2, 198162530 p2,
   164832748 p1) + class‑B 288347732 p1 = 18.
 - **Modshift‑only (L3) tier‑flip matrix** — the engine‑parity view of
   the stage being ported: issue bucket × (TEC modshift‑only tier →
   PORT modshift‑only tier), 24 off‑diagonal / 15 diagonal = 39 (T1→T2
   6, T1→T3 1, T2→T1 6, T2→T3 2, T3→T1 2, T3→T2 7), plus per‑bucket
   per‑transition TCE listings and a ready‑made CSV copy
   (`tier_change_39_modshift_only.csv` with the `#` metadata header).
   Differs from the full‑pipeline matrix by exactly the 6
   context‑masked rows above (3 in T1→T2, 3 in T2→T1).

### Per‑statistic relative‑error figures, broken up by magnitude range (SME companion set)

*User‑requested extension of the existing rel‑error figure set: the same
15 per‑statistic figures, but the per‑branch panel now shows the relative‑
error profile across the 5 `tail_framing` error bands separately for each
statistic‑magnitude range (the table's rows: 0 / <1 / 1–5 / ≥5).*

 - **Generator:** `tests/agent/parity/onek_tevmit_relerror_magband_figs.py`.
   Outputs (git‑ignored ``runs/`` artifacts in
   `runs/analysis/relerror_1k_tevmit_20261109/`): 15 figures
   `figures/onek_tevmit_fullprec_relerror_magband_<Stat>.png` +
   `onek_tevmit_fullprec_relerror_magband_counts.csv`
   (`#` metadata header + actual header row).
 - **Design:** same layout/conventions as the existing set (alt over med
   per statistic, per‑branch stats block, count‑labeled points, y =
   SPOC TCE count). X‑axis = the 5 error bands (tail_framing columns);
   one curve per magnitude range, distinguished by **line style + marker
   + neutral shade** — in this figure set color semantics are reserved
   for the error bands, so magnitudes are carried by style (also
   print‑safe in grayscale). The `mag=0` curve's 'both engines 0'
   (trivial‑agreement) part is shown in each stats block, with the
   denominator‑zero caveat footnoted.
 - **Data integrity:** band column totals asserted equal to
   `tail_framing.md` (12 633 / 2 861 / 778 / 1 864 / 217); each magnitude
   row cross‑checked cell‑for‑cell against that table (rows 674 /
   4 222 / 6 834 / 6 623; grand total 18 353 paged cells) — ALL‑OK.
 - `tail_framing.md` (SME slide bullet 3) now points at the figure set.

## 2026‑11‑14

### C++ engine oracle — the 5 ENGINE‑SIDE + the 7 OE value‑band straddles, adjudicated (SUMMARY §4.5, §4.6)

*Findings only — no engine changed (diagnose-only; `code/`, `doc/` read-only;
suspected TEC quirks reported, not modified).*

- **Oracle cert.** The instrumented C++ reference
  (`tests/agent/modshift_dbg.cpp`, diff-clean vs `code/modshift.cpp` +
  diagnostic prints) was rebuilt `g++ -O2 -std=c++14 -include cmath` (C++17 is
  not usable: `std::data` is ambiguous with the file's global `data[]` under
  `using namespace std;`; C++14 resolves that but needs `cmath`, hence the
  `-include cmath` injection) and **certified bitwise** against the committed
  `102161004` anchor. Binary: `runs/_bin/modshift_dbg`.
- **5 ENGINE‑SIDE (sec/`sigsec` family) confirmed engine-side.** Oracle
  (identical in-house input to both engines; Test A in‑house vs C++; Test B
  attribution) on `21024436 p1`, `117262738 p1`, `219865888 p1`,
  `1200080841 p1` (+ anchor `102161004 p1`): **all are secondary (`sigsec`)
  cases where the in‑house engine is the outlier on its own input**. Two
  sub‑mechanisms, one root (the secondary-dip path):
  * secondary **best‑shift window** selection (χ² argmin differs):
    `117262738` (am 98 vs 332; **sign‑flip** sec +4.7 in‑house vs −22.7 C++/−24.3
    production) and the `102161004` anchor (am 25238 vs 24484) — the Issue‑1
    flavor;
  * secondary **depth‑factor** (`depfacsec`) over‑stretch at *identical*
    keep‑set + argmin: `21024436` (depfacsec 0.813 vs 0.405 → sec 13.6 vs 6.9,
    the sharpest), `219865888` (~3–5 %), `1200080841` (~7 %).
  C++ tracks as‑is/production for 4/5 (102161004 is the provenance‑anomaly
  anchor). Record: `runs/test/cpp_oracle_engine5_20261114/` (+
  `tests/agent/parity/cpp_oracle_2tce.py`).
- **Window‑root diagnostic: the transit window (tstart/tend) is the common
  root — 3 of 5 are Issue‑1 window‑driven, 2 of 5 are borderline dip‑fits on
  an agreed window.** `tests/agent/parity/cpp_window_root_diag5.py` prints the
  window both engines use on the identical input (C++ via the `POOLSTART`
  stderr probe; in‑house via `g["tstart"]/g["tend"]`) and records
  `runs/test/cpp_oracle_engine5_20261114/window_root_diag5.csv` (windows in days):
  * `102161004` ([−0.0376,+0.0693] vs C++ [−0.0375,+0.0375], width 0.70×,
    C++ = 0.57× the fitted transit) and `117262738` ([−0.0402,+0.0632] vs
    C++ [−0.0402,+0.0402], width 0.78×, C++ = 0.67× T14): the C++ window is
    exactly **symmetric** — the Issue‑1 mirror (`code/modshift.cpp`
    L196–L222) fabricating the missing half → the χ² argmin/sign‑flip
    sub‑mechanism;
  * `21024436` ([−0.0538,+0.0327] vs C++ [−0.0538,**+0.887**]: C++ width
    **8.9× the fitted transit**, 10.9× the in‑house one) — the Issue‑1
    stride‑2 walk over‑extending the trailing edge → the `depfacsec`
    sub‑mechanism;
  * `219865888`, `1200080841`: windows **agree** (width ratio 1.00; the
    C++ mirror is a no‑op there) → the residual 3–7 % `sigsec` offset is a
    **secondary‑localization difference on a flat χ² valley** (measured:
    `seclowtime` in‑house 0.4645 / 0.1779 vs C++ 0.6168 / 0.5761; keep‑set
    multiset, primary `chi2inlow = ndat`, `tdepth`, `depsig` all agree),
    propagating via `chi2med` (219865888, pool band centred on the
    secondary) or `chi2outlow` (1200080841, the value at the secondary) —
    **not** window‑driven, not provenance; flagged for the SMEs (co‑occurs
    with the C++ band‑clause precedence quirk).
  Policy framing: the in‑house port **keeps the well‑posed window**
  (`tstart = deviant.min`, `tend = deviant.max`, mirror removed —
  `inhouse/modshift_page.py::_center_and_geometry` L384–L394) per the
  2026‑10‑26 ruling (replicate TEC results, do **not** port the TEC bug;
  `inhouse/docs/iterations/decision_inhouse_vs_tec.md`), and reports the
  defect upstream (`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`).
  So the 5 "engine‑side" outliers are, for 3/5, a deliberate + documented
  policy consequence (well‑posed window vs Issue‑1 window) and for 2/5 a
  small genuine borderline fit difference — **not transcription bugs**.
- **7 OE value‑band straddles confirmed PROVENANCE (in‑house OE engine
  faithful).** New driver `tests/agent/parity/cpp_oracle_oe7.py` runs the same
  oracle on the **odd/even** statistic `sigoe` for `155005217 p1`,
  `219785632 p1`, `390021939 p2`, `154927164 p1`, `164832748 p1`, `233006700
  p1`, `352284047 p1` (their `_dvt.fits` MAST‑fetched;
  `runs/test/cpp_oracle_oe7_20261114/dvt_fetch_manifest.csv`). On **identical in‑house
  input**, in‑house `sigoe` matches the C++ ground truth to **≤0.3 % in all 7**
  (and the live in‑house value exactly reproduces the 11‑08 port value);
  **production is the outlier in every case** (8–64 %). 6 `PROVENANCE` + 1
  `BORDERLINE` (390021939, sub‑0.3 % threshold straddle at the 2.8 line,
  still faithful); **0 ENGINE‑SIDE**. So the OE path is **not** a port gap —
  these are the same production‑input provenance mechanism as the 21/27
  decisive family. Record: `runs/test/cpp_oracle_oe7_20261114/`.
- **Roll-up (the S14‑86 decisive + OE flip family):** 21 `PROVENANCE` /
  5 `ENGINE‑SIDE` (all secondary/`sigsec`, Issue‑1 family) / 1 `NO‑ASIS`
  (219886144, SES veto) for the 27 decisive flips, **+ 7 OE straddles**
  (6 PROV + 1 BORDERLINE) + 5 OE‑not‑run (port OE=0.0) → 39 total.
  Per‑TCE verdict CSV: `runs/tec/tec_asis_flips_20261112/README.md`.

## 2026‑11‑13

### C++ engine oracle — the two fit-family flips pinned to a sub-step (SUMMARY §4.5)

*Findings only — no code changed (diagnose-only; `code/`, `doc/` read-
only; suspected TEC quirks reported, not modified).*

- The instrumented C++ engine (`tests/agent/modshift_dbg.cpp`, diff-clean
  vs `code/modshift.cpp` + diagnostic prints only) was run on
  **identical input** (same time/flux/model arrays, same `%.6f`-rounded
  P/To) as the in-house engine for
  **288347732 p1 med** (sec/ter/pos+FRed sign-flip), **102161004 p1 med**
  (FRed-gate flip) and **p1 alt** (same family, control).  Recorded in
  `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §4.5 (git-ignored evidence)
  + `runs/test/cpp_oracle_2tce_20261112/cpp_oracle_*.csv`; driver
  `tests/agent/parity/cpp_oracle_2tce.py`.
- **Verdict A — 288347732 p1 med: port faithful, flip is 100 %
  input/fit provenance.**  Engines agree to floating point (keep-set
  99 812 max|Δphase| 5×10⁻¹³, nintrans 31 496, sig(Pri) 45.0075/45.0107,
  sig(Sec) −0.1197/−0.1242 — **both: not detected**, FRed 7.394/7.396);
  production reads Sec +53.28 on *its own* conditioning/fit.  A
  production-side threshold straddle, not a port defect.
- **Verdict B — 102161004 p1 med: genuine same-input divergence in
  transit-window determination — a new trigger flavor of the
  already-reported Issue 1** (`inhouse/docs/tec_issues/
  tec_modshift_gate_bug.md`, Evidence D).  The stride-2 scan +
  `if(tend<0) tend=−tstart` mirror (L196–L222) stops at a baseline point of
  a *distant* transit (k=+3533) that phase-folds just past the first
  deviating point, collapsing the window to the degenerate sliver
  (−0.03753, +0.03753) d vs the in-house model-faithful (−0.03764, +0.06926)
  d → nintrans 6449 vs 9200, sig(Pri) 54.58 vs 49.47, FRed 11.95 vs 14.35,
  χ²-profile argmin 24 484 vs 25 238 (keep-set bitwise identical).
  Disposition: **reported (Issue 1), in-house model-faithful gate stands —
  not "fixed" either way.**
- 102161004 p1 alt: near-match (sig(Pri) 0.45 %, FRed 7.6 %, same argmin)
  → the divergence is configuration-conditional (short period, long span,
  627 drifting transits), not systematic.  χ²-profile elementwise values
  are not cross-engine comparable (constant normalisation ratio 0.874623 —
  in-house χ²(primary) = ndat by construction vs C++'s rmsmin² scaling);
  only the argmin is compared.
- §4.3 wording correction (this commit): both **Uniq and HasSec fire
  (flag) if ANY gate term fails (OR)**; the clean verdict requires all
  terms — attribution = count of flipped gate terms.

### As-is TEC chain oracle — the provenance hypothesis, tested and confirmed

*Findings only — the unmodified `code/` chain ran as-is (read-only); no
in-house code changed.  Artifacts `runs/tec/tec_asis_2tce_20261113/`
(git-ignored); comparison driver `tests/agent/parity/
tec_asis_2tce_compare.py` (committed).*

- The **unmodified** TEC chain (`code/tec_chain_wrapper.py`, reference
  condition `--no-skyline`, production multi-sector params, `nproc=2`)
  ran over the **byte-identical** SPOC `_dvt.fits` / DV-XML products the
  port used, for the two oracle TCEs (288347732 p1, 102161004 p1, S14-86
  2-min; both jobs `ok`/paged, 2225 s / 2556 s).
- Input level: as-is (t,flux,model) and the port's agree within the
  chain's own `%.6f` C++-input file formatting (~0.04 ms / 1 ppm; flux
  paired 1-to-1 on all 99812 and 26936 points); fit
  basins identical (To 1684.73/1684.73, 1683.56/1683.58; depth
  5.56e-05, 5.08e-04 both sides).  Documented minor chain-side
  systematic: the chain's `%.6f` file quantization vs the port's full
  precision — ≤ ~1 % on borderline stats, zero on all verdicts.
- **288347732 p1 med (flip): as-is 44.95/−0.43/4.317/7.47 ≈ port
  45.01/−0.12/4.317/7.39, both ≠ production 52.61/+53.28/4.518/11.77**
  → the production page could not have been generated from this
  file/state.  **Provenance hypothesis CONFIRMED; port exonerated for
  this family.**
- **102161004 p1 med (flip): as-is 54.60/−36.09/11.92 reproduces the
  instrumented C++ oracle (54.58/−36.15/11.95)** → the C++ behavior is
  genuine (no instrumentation artifact); port carries the wider-window
  (reported Issue-1) 49.47/−39.22/14.35; production a third state
  (sec −9.26).  **This flip = superposition: reported Issue 1 (engine
  side) + production input provenance.**
- Controls (both TCEs alt): all three-way agree to ~0.2–1.4 % — no new
  discrepancy.
- Recorded in `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §4.5
  "As-is chain confirmation" (git-ignored evidence).

### As-is flip-family confirmation (25/27 TCEs) + S86 single-sector through‑put (2026-11-12)

*Findings only — unmodified `code/` chain re-run as-is (read-only); no
in-house code changed.  Artifacts `runs/tec/tec_asis_flips_20261112/` and
`runs/test/inhouse_s86_throughput_20261112/` (git-ignored); drivers
`tests/agent/parity/tec_asis_2tce_compare.py` (generalized `--tces`) and
`tests/agent/parity/asis_family_verdict.py` (committed).*

- As-is TEC chain (reference condition, local DV-XML + MAST `_dvt.fits`,
  same SPOC releases as the port) run over the **remaining 25 TCEs with a
  decisive (Uniq/HasSec) verdict flip** (27 total), compared branch-by-
  branch on each TCE's flipped branch.
- **Family verdict (27 TCEs): 21 (78 %) = production-input provenance**
  (as-is ≈ port, production the outlier — e.g. 320930107 med sec/FRed
  −9.1/3.25 ≈ −9.1/3.27 vs **−78.2/40.0**; 358018612 alt sec
  19.98/18.08 vs **3.87**); **5 (19 %) = genuine port-vs-TEC engine
  family** (as-is ≈ production, port the outlier: 21024436, 117262738,
  219865888, 1200080841 + anchor 102161004 — 117262738 med sec sign-flip:
  as-is/prod −20.2/−24.3 vs port +4.7; consistent with the reported
  Issue-1 transit-window behavior → the next C++-oracle diagnostic
  target); **1 = as-is chain vetted out** (219886144 p1, SES/flux-triage;
  production still published a flagged page).
- Operational: 4 TCEs (229640059 p2, 229978252 p2, 367520169 p3,
  373202340 p6 — all p2+ multi-planet) hit the 2 h SES/MES step cap under
  12-way contention; retried nproc=4 / 6 h cap → all paged, all
  PROVENANCE (8 927–18 741 s each — long-SES multi-planet cases, not data
  failures).
- Recorded in `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §4.6 (+ §6
  cross-ref), git-ignored evidence.
- **S86 single-sector through‑put benchmark (in-house port, full SPOC S86
  population: 706 targets / 900 TCEs):** 880/900 paged (97.8 %; the 20
  are the known flat/zero-depth guard — C++ emits zeros/NaN there),
  **≈ 1.06 CPU-job-hours total** (per-TCE median 3.65 s, mean 4.25 s, max
  17.0 s), batch wall 309 s at 40 workers (of 72 cores; ≥ 10 % headroom
  kept).  Scale-up: median sector ≈ 1.8 CPU-job-hours ≈ 9 min wall; all
  86 sectors ≈ ~180 CPU-job-hours ≈ 5 h wall @ 40 workers.  S86 is at the
  ~9th percentile of single-sector candidate counts (98 dirs,
  501–2 097, median 1 201) → treat as a floor.

## 2026‑11‑12

### OE-not-run flips (5 TCEs) — diagnosed: a precision artifact, not a signal

*Findings only — no code changed (diagnose-only).*  Recorded in
`runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §4.2 (git-ignored evidence).

- The 5 TEC-strict OE flips with in-house OE = 0.0 (198178340 p2, 230015746
  p1, 357130705 p2, 420113351 p5, 427151794 p2) have **one systemic cause**:
  the light curve holds transits in only one OE parity class; the other
  class's transit times fall in data gaps.  In-house reports OE "not run"
  (`modshift_page.py` `_oe` requires both classes to yield a depth); C++
  `OE()` has no not-run path and falls the empty class back to the
  **main-pass (primary) depth** (`modshift.cpp` L394-462).
- **Corrects earlier phrasing.**  Because the primary is a member of the
  populated class, C++ `sigoe` compares two estimates of the *same* transit
  population — a sub-ppm numerical residual divided by a small high-SNR error.
  It is a **fallback + precision artifact, not a genuine odd/even signal**
  (no second transit population exists).  Disposition: **flag to SMEs, do not
  silently match** (matching = deliberately emitting an artifact); in-house
  "not run" is the more honest treatment.
- **Tier exposure.**  OE is a Tier-2-only token (`rank_tces.py` L488-497), so
  it can only ever move **Tier 1 ↔ Tier 2**, and only when it is the sole
  flag.  The 5 are OE-masked (each carries UniqDV / centroid / PDC, or is
  hasSec), so none changes tier.  Exposure set = OE-sole rows: **17** in the
  612 paged; **164832748 p1** (`Tier 2 OEAlt_OEDV_`) is the live OE flip
  (OE 3.88 / 3.05 over line vs in-house 2.29 / 1.80 under → in-house Tier 1,
  production Tier 2), a value-disagreement, not a not-run.

### Fit-family (sec/ter/pos + FRed) and OE value tails — root cause

*Findings only — no code changed (diagnose-only).*  Recorded in
`runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §4.3 (git-ignored evidence) +
`value_tail_diagnosis.csv` (built by
`tests/agent/parity/tevmit_1k_value_tail_diagnosis.py`).

- **No systematic value bias.**  prod/in-house value ratio has median ≈ 1.0
  for every stat over the 612 paged TCEs (alt+med).  The tightest is **DMM**
  (pure per-event `MODSCALE`, 97 % within 5 %) → the model-scale transcription
  is faithful and a global MODSCALE/offset bug is excluded; **Pri** 88 % within
  5 %, FRed/Sec/Ter/Pos ≈ 84–85 %.  Direction is balanced (prod>ih ≈ 36–47),
  so the 6.4 % verdict flips are the *tails*, not a bias.
- **Track 1 — the 27 decisive Uniq/HasSec flips (fit family).**  The crossing
  gate-term is dominated by the secondary/tertiary side: sec/FRed (13
  branch-flips), sec−ter (12), pri−pos (9), sec−pos (8), pri/FRed (7),
  pri−ter (7).  Three sub-modes, all at the noise floor: (a) **second/third
  event χ²-scan sign-flip** (117262738 p1 med sec +4.69/−24.31; 288347732 p1
  med sec −0.12/+53.28; 352040087 p1 med pri−ter 13.74/−0.11; 373202340 p1
  alt pri−ter +4.00/−4.13); (b) **FRed/depsig denominator** — FRed
  = √nintrans·stdev/rms of the out-of-band pool and `depsig = rms_oot/√nintrans`
  sit in the denominator of every significance *and* of OE (102161004 p1 med
  FRed 14.35/8.79; 274696349 p1 alt FRed 1.61/0.95); (c) **small-margin FA2
  straddle** (121111999 p1 alt sec−ter 2.86/2.99 at FA2 2.87).
- **Track 2 — the OE value disagreement (both real, different).**  OE is the
  widest-tail statistic (σ(log) 0.354, only 75 % within 5 %): ~12 value-flips
  split into near-zero odd/even signal (26 branches — 320930107 p1
  |odd−even| 8 / 3 ppm; 44271458 392 ppm; 164832748 3744 ppm), finite
  odd/even (18), and asymmetric/per-class folds (4 — 352040087 p1 med
  18 143 / 169 614 ppm).
- **Shared root.**  Both are small-signal divergence in the per-event /
  per-class significances (the χ²-scan non-primary significances + the odd/even
  per-class split) and the FRed/depsig out-of-band residual pool; the central
  fit is faithful.  This decomposes the AGENTS.md known-issue ("chi-square fit
  to secondary, tertiary, and positive data are not matching"; OE; TAT).
- **Recommended isolation (not done — CPU-bound, deferred to after the running
  train):** run the C++ `DO_SHIFT`/`OE` oracle on 288347732 p1 med and
  102161004 p1 med and diff intermediates (`chi2outlow/terlow/outhigh/chi2med`,
  `tdepth/depsig/nintrans`, `MODSCALE`, MAD keep-set) to attribute each
  divergence to the χ² scan, the FRed pool, `midti`, or rejection.
- **Disposition (report, don't match):** chasing per-fit sub-ppm tails on the
  highest-variance tests is not a parity bugfix; in-house stays as-is pending
  SME sign-off.

---

## 2026‑11‑11

### Provenance header on the in-house report page + CSV stat summary

Add provenance to the in-house pipeline's generated artifacts, per SME
direction (2026-11-11: "provenance block at the top, reads first").  Every
report now carries: project + repo URL, author, port credit, generation
timestamp (UTC), and the port's git commit (version).
* **Report page** (`inhouse/modshift_page.py`): new `_provenance_lines()`
  helper resolves the repo commit at render time; `_render` now reserves a
  top band (the figure grows, so the five plot rows keep their current size)
  and prints, below the TCE title, the 5-line block: project
  `TESS-TEC-modshift-fast-py` + `https://github.com/migmartinho/TESS-TEC-modshift-fast-py`;
  `Author: Miguel Martinho (miguel.martinho@nasa.gov)`;
  `Port of TESS-ExoClass (TEC)'s modshift pipeline developed by Christopher Burke`;
  `Generated: <UTC timestamp>`; `Version: <full commit>`.
* **CSV stat summary** (`inhouse/modshift_stats_csv.py`): `build_header`
  already carried `run_timestamp_utc` / `git_commit`; added the three
  attribution `#` lines (`project`, `author`, `port_of`).

### Cross-validation vs TEV/MIT SME full-precision statistics — zero deviations

* SMEs shipped `spoc_modshift_{,med}_sector-14-86_20250520.txt` (7 096 TCEs,
  full precision; order Pri, Sec, Ter, Pos, OE, DMM, Shape, TAT, FA1, FA2,
  FRed + residual/flag columns).
* All 13 464 page-extracted values (612 × 2 × 11) match the full-precision
  values to the page's display digits (3–4 sig figs; re-verified 2026-11-11
  with a significant-figure / display-quantum test): **0 deviations** → the
  extracted reference is the production set.
* Gate re-replay on full precision: Uniq flips 17 (identical), HasSec 16
  (the +1 = 288347732 p1 med, `sec/FRed` 4.5271 > FA1 4.5179 — 0.2 % margin)
  whose (TCE, variant) already flips on Uniq → **0 TCEs change flip status**;
  the 39/32/25/14 ladder stands.
* **Class-B residual resolved:** 288347732 p1's badge (hasSec=True) matches
  the full-precision gate — the earlier "gate doesn't fire on production's
  own published stats" reading was a display-precision artifact, not a
  production-internal disagreement.

### v2 full-precision relative-error figure set (SME deliverable)

* `tecprod_1k_stats_fullprec.csv` — same layout/population as the v1
  reference table, statistics at full precision for the 612 paged TCEs
  (difference stats computed from full-precision components); built by
  `tests/agent/parity/tevmit_1k_tec_fullprec_table.py`.
* Regenerated the 15 rel-only SME figures against the full-precision
  reference:
  `runs/analysis/relerror_1k_tevmit_20261109/figures/onek_tevmit_fullprec_relerror_onlyrel_<Stat>.png`
  (+ `onek_tevmit_fullprec_relerror_{cells,families,hist}.csv`).  5 242 of
  17 724 rel-defined cells move bins (74 % by exactly one bin); every
  visible shift is toward better agreement — Shape within-5 % 56 % → 87 %
  (alt) and 64 % → 90 % (med); the sec/ter/pos/FRed/OE/TAT tails are
  unchanged within ≤ 3 cells.  The v1 Shape tails were partly a
  display-rounding artifact (small TEC values printed as 0.0/0.01 as
  denominators).

### Parity headline reframe — L1 is the parity criterion, L4 is context only

* Refocused the flip-counting ladder on the port's actual contract
  ("same modshift verdict on the same input"), per user direction: the
  port replaces the *modshift stage*, so a flip masked by another stage's
  tier-pinning token (e.g. `CenTIC_`) is still a parity miss and must not
  be discounted.
* **Headline (L1): the port and TEC agree on ALL modshift verdicts
  (Uniq/HasSec/OE on alt+med) for 573/612 (93.6 %) paged TCEs; 39 (6.4 %)
  differ on ≥1 gate × branch verdict** (27 decisive + 15 OE − 3 overlap),
  incl. the 7 "same test, other-branch" cases a parity port must also
  match.  Roll-ups: L2 test-set 32 (5.2 %), L3 modshift-tier 25 (4.1 %).
* **L4 (final-production-tier changes, 14/612, 2.3 %) demoted to
  operational-context-only** — it sizes impact in today's TEV deployment,
  where 11 of the 39 are pinned by non-modshift tokens (verified examples:
  411607575 p1 Tier 2 by `CenTIC_` alone; 705254744 p1 by
  `CenOOT_CenTIC_RpBig_`) and does not measure port correctness.
* Updated: SUMMARY.md §4 ladder table (L1 = parity, L4 = context), §4 OE
  rows now SNR-resolved per-variant (alt 17 / med 10 flips over the 15 OE
  TCEs), §6 verdict (L1 headline; also fixed a stale 91.8 % in the
  recommendation); `vetting_by_tier_612.csv` note reworded (generator
  `tevmit_1k_ppt_tables.py`, regenerated).  The chase-first / shadow-now
  recommendation stands on parity terms, now stronger (39/6.4 % parity
  flips, all in the known sec/ter/pos+FRed / OE-not-run families).

## 2026‑11‑10 (PM)

### OE resolution via SPOC SNR — headline improves to 573/612 (93.6 %) agree

* **SPOC SNR located & cross-validated** — per-TCE `tce_model_snr` from the
  SPOC 2-min TCE catalog
  (`…/tess_spoc_2min/tess-spoc-2min-tces-dv_s1-s98_new-labels_7-14-2026.csv`,
  uid = `<tic>-<p>-S14-86`); matches the in-house run logs' "SPOC fit SNR"
  everywhere both exist (13/13).
* **All 18 OE flip candidates resolved** (line = 2.8 if SNR ≤ 30 else 4.0):
  **15 true flips = 6 port-strict + 9 TEC-strict** (previously "4 definite +
  14 bracketed"); 3 band TCEs (129050778 p1, 219095076 p4, 320930107 p1)
  resolve to *both engines flagged* → no flip.  Port-strict: 120422248 p2,
  155005217 p1 (@4.0), 219785632 p1 (T1→T2), 274696349 p1, 390021939 p2
  (T1→T2, 2.81 vs 2.80), 411607575 p1.  **5 of the 9 TEC-strict have in-house
  OE = 0.0 (OE test did not run in-house)**: 198178340 p2, 230015746 p1,
  357130705 p2, 420113351 p5, 427151794 p2.
* **New headline: 573/612 (93.6 %) agree on the full modshift verdict;
  39 (6.4 %) have ≥1 resolved flip** = 27 decisive + 15 OE − 3 overlap
  (120422248 p2, 274696349 p1, 411607575 p1).  Supersedes the earlier
  "562/612 (91.8 %) / 50 (8.2 %) bracketed" framing.
* **Report** — SUMMARY.md §4/§4.1/§6 updated to the resolved OE numbers;
  `vetting_by_tier_612.csv` (Table A) now carries a single "OE (SNR-resolved)"
  row (T1 2/0, T2 3/8, T3 1/1 = 6/9) instead of the 2.8/4.0 bracket rows
  (generator `tevmit_1k_ppt_tables.py` extended; uid-parsing fix for the
  "S14-86" sector suffix).

### SME deliverables: PPT tables, no-production populations, chase-vs-ship call

* **Root-cause rollup** — every one of the 12 decision-critical HasSec TCEs
  (3 port promotions incl. 0000000219851336 p1 T1→T3; 9 port drops, 8 on
  production-Tier-3 rows) sits in the single `sec/ter/pos`(+`FRed`) χ² family:
  med `sec` lower (111221574 p1 37 vs 87; 352040087 p1 9.1 vs 26), `sec≈ter`
  (229640059 p2 59/59; 367520169 p3 32/32), FRed (274696349 p1 1.6 vs 0.95),
  `sec` sign flip (117262738 p1 +4.7 vs −24), `sec−pos` (298664103 p1 2.8
  vs 4.0), FA2 boundary (121111999 p1 2.9 vs 3.0), class-B (219886144 p1,
  229978252 p2).  Not gate logic (exact per the §4 validation).
* **PPT-ready tables (copy-paste; `#` provenance headers)** —
  `runs/analysis/relerror_1k_tevmit_20261109/vetting_by_tier_612.csv` (§4.1: flag ×
  prod-tier × direction; Uniq 3/7, HasSec 3/9, OE@2.8 5/8, OE@4.0 4/5 at TCE
  level) and `vetting_hassec_tier3_critical.csv` (the 12 TCEs + differing
  statistic values).
* **No-production populations framed as a separate analysis (§4.2)** — 388
  rows with no TEC modshift verdict: 81 SILENT (port fires 50, 62 % — the
  honest one-sided "port stricter" bucket) + 250 flux-triage rejections
  (port fires 212, 85 % — coverage, not verdict) + 57 unfiled Tier-3 (port
  fires 53, 93 %; 27 HasSec — same camp as TEC's T3 verdict).
* **OE clarification** — headline 29 = per-(TCE, variant) figure; the
  presence-level figure is **18** = 4 definite TEC-flags/port-clean (in-house
  OE = 0.0: 198178340 p2, 357130705 p2, 420113351 p5, 427151794 p2) + 14
  band-dependent (2.8 < OE ≤ 4.0, SNR-resolvable); 0 robust port-only.
* **Chase-vs-ship recommendation (SUMMARY.md §6)** — chase the
  `sec/ter/pos`(+`FRed`) gap first before replacing production vetting (it
  drives the one-sided false-clean T3 drops, the risky direction); port is
  safe to run in shadow now (91.8 % verdict agreement, no systematic bias).
* **CSV-metadata compliance (AGENTS.md)** — `tests/agent/parity/
  tevmit_1k_vetting_flip.py` now writes a `#` provenance header block to
  `onek_tevmit_vetting_flips.csv`; regenerated (validation block still
  reconciles: gate 206 = 185 + 20 + 1, badge 186, Uniq 103 = 78 + 25).
* **Report** — SUMMARY.md gains §4.1 (by-tier), §4.2 (no-production), the
  §6 recommendation, and the two new CSVs in §7 artifacts.
* **Arithmetic reconciliation (user challenge)** — the 27 decisive-flip
  TCEs decompose exactly as **6 port-strict (4 change tier) + 14 TEC-strict
  (9 are Tier-3 drops) + 7 same-test/variant-only (no tier change)**; the
  per-test columns (Uniq 3/7, HasSec 3/9) count per-test, so 219886144 p1 and
  352040087 p1 (both tests, TEC-strict) appear in two rows.  Earlier
  "6/16" and "9/16/2" phrasings were flag-level counts, not TCE-level.
* **Uniq root-cause verified per flip (user challenge)** — decomposed all 17
  Uniq (TCE, variant) flips into their crossing sub-condition: 7 ×
  `Pri < FA1×FRed` (in every case the FRed threshold line moves more than
  Pri: FRed 7 %–12× drift, Pri 1–25 %), 7 × `Pri−Ter < FA2`, 8 ×
  `Pri−Pos < FA2`.  **No flip is driven by Pri or FA1 alone** — the
  non-primary fits (Sec/Ter/Pos) and FRed line are the sole drivers, same
  family as the HasSec flips.
* **CSV-header bug** — the first `#` provenance lines were CSV-quoted, so
  `startswith("#")` consumers mis-parsed the row count (614 rows); now written
  unquoted via raw `fh.write`, matching the `tevmit_1k_relerror_tables.py`
  convention; `onek_tevmit_vetting_flips.csv` regenerated (validation still
  reconciles: 206 = 185 + 20 + 1, badge 186, Uniq 103 = 78 + 25).

## 2026‑11‑10

### Feature: vetting-flip analysis — does the port change the verdict? (Q2)

* **Motivation** — the SMEs' downstream question is not "how close are the
  numbers" but "would the port's modshift results change the vetting tier?".
  Relative error only answers the first.  This analysis answers the second,
  apples-to-apples.
* **Method** — replay the *same* deployed gates
  (`code/modshift_test.py` L576-626: `uniq_bad` / `sig_sec` as transcribed in
  `tests/agent/parity/tevmit_1k_adjudicate.py`) on *both* pipelines' own
  15-statistic blocks, per variant (Uniq / HasSec deterministic; OE bracketed
  at 2.8 and 4.0 — SNR-conditional, no per-TCE SNR in these tables).  A flip
  = the two statistics straddle the threshold; not a gate-logic artifact.
* **Gotcha this is built around** — `code/rank_tces.py` L550-553 writes only
  `"Tier 3 <hasSec> <sweetFail>"` (no flag list) for Tier-3 rows, so the
  production HasSec verdict is a *tier* count ("Tier 3 True …" badge = 186 of
  612), **not** the `fail_flags_descr` token column (populated only for
  Tier-1/2; captures only the 20 `*Planet?*`-override TCEs).  Any
  "port over/under-fires HasSec" reading derived from the token column (the
  ~5× figure that surfaced mid-analysis) is an artifact.
* **Result (612 paged TCEs)** — per-(TCE, variant) flips: UniqAlt 6,
  UniqDV 11 (port 28/92 fires vs production 32/95), HasSecAlt 8,
  HasSecDV 7 (165/174 vs 167/175); OE bracketed 29 / 26.  → **27 TCEs
  (4.4 %) with a decisive Uniq/HasSec flip, 29 (4.7 %) with an OE flip,
  50/612 (8.2 %) with any modshift-variant verdict flip**.  Direction is
  bidirectional (11 vs 21 variant-fires; TCE-level 9 "port flags more" /
  16 "port clearer" / 2 mixed) — **no systematic port bias**.
* **Validation (gate ⊕ production's own badge)** — `secondaryGd`-any on
  production's published stats = 206 = 185 (from the badge) + 20 (`*Planet?*`
  overrides, correctly demoted by the ladder) + 1; hasSec badge = 186 =
  185 + 1; Uniq-any = 103 = 78 disclosed tokens + 25 hidden in Tier-3 badges.
  The only residuals are the two known **class-B production-internal**
  gate-vs-badge disagreements (288347732 p1 — is one of the 27 flips;
  389917532 p1 — in-house and production gates agree, not a flip).
* **Artifacts** — `tests/agent/parity/tevmit_1k_vetting_flip.py` (read-only
  over inputs; compiles clean); `runs/analysis/relerror_1k_tevmit_20261109/
  onek_tevmit_vetting_flips.csv` (612 rows: per-(TCE, variant) gate verdicts
  both sides, flip bits, OE raw values, `flip_detail`); report
  `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §4 (method, gotcha, results,
  27-TCE flip list, direction, validation, class-B footnote), §6 verdict
  extended with the Q2 answer, §7 artifacts.

### Feature: `--metric {both,rel,abs}` on the relerror figure generator (Q1 deliverable)

* `inhouse/relerror_report.py` — `make_figure(..., metrics=...)` + a new
  `--metric` CLI option (default `both` unchanged): `rel` emits the
  **relative-error-only** SME figure set (alt over med, no absolute panels)
  as `…_relerror_onlyrel_<Stat>.png`; `abs` analogous with `_onlyabs_`;
  per-branch rel-stats block and all CSV tables (which carry both metrics)
  are unchanged.  Regenerated the 15 figures at
  `runs/analysis/relerror_1k_tevmit_20261109/figures/onek_tevmit_relerror_onlyrel_*.png`
  (Pri…TAT).  Numbers (18 313 comparable cells) unchanged.

### Docs: one-per-Tier example TCEs for the silent-void class (relerror §1)

* Added a "one example per Tier" table to `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §1
  (on disk): **Tier 1 → 0000000199688472 p1** (validated known planet, no flags),
  **Tier 2 → 0000000198412165 p2** (`CenOOT_CenTIC_`), **Tier 3 → 0000000232634196 p1**
  (no modshift mark).  All three production-SILENT / in-house-paged, with the
  alt-flavour in-house `SigPri / SigSec / Odd-Evn` values the production page
  never produced (e.g. 199688472 p1: 2649.7 / 86.6 / 2.88).

### Docs: flag breakdown of the 81 silent-void rows (why they still get a Tier)

* Explains (and backs with the production master CSV) that the 81 silent rows
  get their Tier from **stages other than modshift**, because the tier ladder
  (`code/rank_tces.py` L438-553) is bad-news-only: 47 Tier-1 = no adverse flag
  (ladder default); 32 Tier-2 = non-modshift flags only (centroid
  `CenOOT_/CenTIC_` 25-lead, `RpBig_` 13, `PDCsummary_` 8, `OthTCEMtch_` 2);
  2 Tier-3 (232634196 p1, 353939279 p1) = no modshift mark (the ladder's
  internal `sweetFail` branch). **0 of the 81 carry a modshift-derived mark**
  (`UniqAlt/UniqDV/HasSecAlt/HasSecDV/OEAlt/OEDV` all absent, verified
  against `prod_flags` + `badge` + `prod_alt_{uniq_bad,sigsec,oe}`).
* Recorded in `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §1 (new flag-
  breakdown block) and sharpened in
  `inhouse/docs/tec_issues/tec_silent_statrow_void.md` (production-confirmation
  bullet) with the exact composition + the 0-of-81-modshift proof.

### Feature: distinguish "stat did not run" from a measured 0 (parity-safe)

* **Motivation** — a `0.0` on a modshift page / in the stats sidecar could be
  read two ways: "the test ran and the result is a clean 0" **or** "the test
  could not be computed (no / flat in-transit sub-sample)".  The two are
  different precisely where it matters (a `0` = "no deviation" is a verdict;
  "not run" = no information), and this conflation is the same root cause as
  the TEC silent-void issue.  This change separates the two **without changing
  any C-faithful value** (parity with the reference is preserved).
* **In-house engine** (`inhouse/modshift_page.py`): the significance
  generators now emit a per-stat `not_applicable` flag:
  `sig()` → `(value, na)` for `na_sigpri/sec/ter/pos`; `_oe` → `sigoe_na`;
  `_tat` → `siglr_na`.  `na` is True exactly when the 0.0 was left by a
  guard-skip (event/chi2 not found, flat residual, or a parity/left-right
  sub-fold that could not be formed), i.e. "did not run".  All C-faithful
  values are unchanged; the flags are additive.
* **Page overlay** (`inhouse/modshift_page.py::_draw_table`): a significance
  cell whose 0.0 is not-applicable is rendered as `0 †` (the **number stays
  `0`** — the dagger only overlays a meaning, exactly like `red = flagged`);
  the table legend is extended to
  `red = flagged    † = not run (0.0 shown; stat did not apply here)`.
* **Data sidecar**: each page's `*.stats.json` now carries the boolean
  `na_sigpri/sec/ter/pos`, `na_sigoe`, `na_siglr` fields
  (`inhouse/modshift_tess.py::_write_page_stats` writes them generically).
* **Test**: `tests/agent/probes/na_flag_and_page_overlay_check.py` — proves on
  the page (dagger only on not-applicable zeros, value unchanged, legend),
  the data sidecar (flags present + invariant `NA ⇒ 0.0`, `≠0.0 ⇒ not-NA`),
  and the generator a single-transit case yields `na_sigoe/na_siglr = True`
  (value 0.0) while `pri/sec/ter/pos` ran.  Existing `degenerate_sweep.py`
  probe still passes (no regression).
* **Docs**: `inhouse/README.md` "did-not-run vs measured 0" note;
  `inhouse/docs/tec_issues/tec_silent_statrow_void.md` links this as the
  in-house disambiguation (the same "void bit" the TEC side needs).

### Docs: 57 unfiled Tier-3 TCEs investigated in the relerror report

* Exported the 57 Tier-3 TCEs TEV/MIT did not file (57 distinct targets,
  all S14‑86 2min) to
  `runs/analysis/relerror_1k_tevmit_20261109/unfiled_tier3_57.csv` (uid, mode,
  flux‑triage fields, in-house page status + sigPri/sigSec/FA1 alt).
* `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §1: new detail block —
  all 57 have `tec_fluxtriage_pass=1.0` (PASS), empty
  `fail_flags_bits`/`priority_rank`, blank `known_flag`: identical to the
  193 filed Tier-3 rows in every 1k-table column, so the exclusion is not
  a data-side veto; in-house paged 55/57 (flat only 359677968 p1 +
  455896112 p1, flat on both sides); deciding factor is production/TEV
  internal (Tier-3 internal cause hasSec vs sweetFail in
  `code/rank_tces.py`, or per-target/list-driven selection — consistent
  with the 782/968-target filing pattern).

### Docs: page-generation cross-tab (port vs production) in the relerror report

* `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §1 + §5: the 2×2 over the
  693 overlapping TCEs — in-house page + production page **612**; in-house
  page + production no page **81** (silent-void class, 47 T1 + 32 T2 + 2
  T3); production page + in-house no page **0**; both flat **0**.  So
  in-house paged 693/693 vs production 612/693 (88.3 %), with zero
  production-only page; whole-1000 context added (995 vs 612+81+307).

### Docs: explicit 963-files vs 1000-rows reconciliation in the relerror report

* Clarifying addendum to `runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §1
  (user question: why 963 PDFs but 307 rows with "no report"): the
  file set and the 1k sample overlap in exactly 693 (target, candidate)
  planets — 693 + 270 = 963 files, 693 + 307 = 1000 rows — so
  `1000 − 963` is not a bound on missing rows; the 307 = 250
  production flux-triage rejections (no page by construction) + 57
  Tier-3 rows outside the delivered set; the 270 are all sibling
  candidates of the same 968 targets (19 T1 / 125 T2 / 86 T3 paged +
  40 silent), exported as
  `runs/analysis/relerror_1k_tevmit_20261109/tevmit_outside_1k_270.csv`.
  Re-verified with a padding-tolerant join (0 false misses).

## 2026‑11‑09

### 230086768 p1 16‑core retry: closed — the 7th local silent‑void reproduction

* The optional 230086768 p1 TEC‑chain retry (16 cores, `--req-timeout 28800`)
  completed: `ses_mes` finished (15 059 s), flux‑triage **PASS**, then the
  C++ stat stage returned "Bad modshift return values" → `badTic`
  (stdout‑only) → **no stat row, no page** on either flux — the local
  silent‑void signature, now reproduced **7/7** (4 runs × 2 flavors).
  Meanwhile the in‑house engine computes a full, guarded stat set on the
  same DVT flux (Pri 452/445, Sec 422/413, OE 2.19/1.97) — exactly the
  Issue‑5 divergence (our engine computes where TEC computes nothing).
  The row is also production‑SILENT (no modshift page in the TEV report),
  so all three sides show no page; the last "INCONCLUSIVE / 1 retry in
  flight" item in the 34‑conflict record is now **CLOSED as TEC‑SILENT**.
* Records updated: `runs/archive/tier1_gate_tecref_20261109/ADJUDICATION_20261109.md`
  (table row + inconclusive bullet), `runs/inhouse_1k_s14_86_dvt_2026‑11‑08/
  SUMMARY.md` (TEC‑silent confirmed row 6/6 → 4 rows incl. 230086768),
  `inhouse/docs/tec_issues/tec_silent_statrow_void.md` +
  `tec_issues_summary_report.md` (7/7 status).
* Cleanup: the job's staged DVT FITS removed from the repo (verify: **0**
  `*_dvt.fits` in‑repo) and both temp TEC caches (`tec_cache_retry`,
  `tec_cache_retry16`, 88 MB each) deleted — DVT temp‑only policy restored.

### Milestone: 1k head-to-head relative-error report — in-house vs TEV/MIT production (hold superseded)

* The 2026‑11‑08 decision to **hold** the 1k head-to-head relative-error
  report (see the 2026‑11‑08 entry; it needed production's own 15-statistics
  as the reference) is **superseded by the user's 2026‑11‑09 request** —
  and the TEV/MIT production pages delivered exactly that reference.
* NEW tool `tests/agent/parity/tevmit_1k_relerror_tables.py` builds the two
  15-stat tables (in-house 1k stats JSON + TEV/MIT production page stats +
  1k sample rows) in the documented two-table layout for
  `inhouse/relerror_report.py`; built-in checks all passed (1:1 keys over
  the full 1000-row universe; populations 612 paged / 81 silent / 307
  no-report reproduce the adjudication master; every paged row complete;
  exactly the 5 documented no-stats rows empty; alt_pri median-|rel|
  cross-check 0.319 % vs 0.320 % in the master CSV).
* `inhouse/relerror_report.py` (unchanged SME-50 machinery; 1k usage added
  to its docstring) run on the 1k tables →
  `runs/analysis/relerror_1k_tevmit_20261109/` (two input tables, cells/families/
  hist CSVs, 15 per-statistic figures, SUMMARY.md):
  - **30 000 cells** over the full 1000-row universe (1000 × 2 branches ×
    15 stats).  Flags: 17 724 ok + 589 both_zero + 47 denom_zero + 11 490
    no_tec + 150 no_tec_no_ih.
  - **Comparable cells (18 313, the 612 paged rows): 65.0 % within 1 %,
    82.5 % within 5 %** of the production reference (relative error
    normalized on production, per project policy).
  - Gate-relevant families (median |rel|, alt/med): FA1 **0.07/0.07 %**,
    FA2 0.18/0.17 %, DMM 0.19/0.19 %, Pri 0.32/0.22 %, Sec 0.64/0.38 %,
    Ter 0.45/0.24 %, Pos 0.36/0.24 %, FRed 0.81/0.53 % — at or under the
    ~±0.1–0.2 % display-precision floor of the page-printed reference
    values, i.e. agreement **at least** to display precision.
  - Weakest families: Sec-Ter/Sec-Pos difference cells (median 2.1/2.0 %,
    p90 56–62 %), Shape (2.5–3.9 %), Odd-Evn/TAT median ~0.7–1.3 % with
    near-zero tails — **all in the documented known families** (sec/ter/
    pos-χ² fit levels; FRed/DMM/TAT/Shape "model-shape"; OE/TAT
    near-zero amplification; mirror-image branch-specific divergence
    e.g. 358018612 p1 alt/Sec +367 % vs med/Sec −0.02 %).  **No new
    divergence class** on this population.
  - The 388 rows without a production reference (81 silent-void class +
    307 no-report-file: 250 flux-triage + 57 Tier-3) are carried as
    `no_tec` cells with the `status` context column; 5 rows are doubly
    flat (no stats on either engine — the documented no-page rows).
* Summary-report pointer updates: `runs/analysis/tevmit_1k_20261109/SUMMARY.md`
  §4, `runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/SUMMARY.md` §6 + §7.1
  ("HELD" → "done", with the run location + headline numbers).

### Milestone: TEV/MIT production modshift pages for the 1k set — extraction, validation, and full adjudication

* TEV/MIT shared their per-planet report PDFs for the 1k S14-S86 sample
  (963 files, `data/tev-mit-tec_1k-tces_s14s86_11-9-2026/`).  New extractor
  `tests/agent/parity/tevmit_1k_extract_15stats.py` (`pypdf` added):
  locates the modshift page(s) inside each multi-page target report (the DV
  SPOC pages occupy the rest), reads the top 15-statistic block
  (Pri/Sec/Ter/Pos/FA1/FA2/FRed + 4 diff operands + Odd-Evn/DMM/Shape/TAT),
  the `TIC P E` header, and the per-planet tier badge.  Robustness: text
  layer confirmed (no OCR), page-order = ALT then MED (verified against
  local TEC on 64214215: all 15 cells agree at display precision, and
  matches `rank_tces.py` L593-594 embed order), pypdf's per-stream token
  budget escalated per page (~15 monster LC pages exceed the 2e6 default),
  extraction failures recorded distinctly from genuine silent rows, built-in
  anchors/consistency checks always run (passed).
* **Result:** 842 planets paged (1684 alt+med pages), **107 planets with no
  modshift page** (the silent class), 0 modshift-page read failures.
  Outputs in `runs/analysis/tevmit_1k_20261109/` (page CSV, file CSV, 1000-row
  master adjudication CSV, class listings, SUMMARY.md).
* Adjudication `tests/agent/parity/tevmit_1k_adjudicate.py` (gates +
  tier-ladder replayed from verified ground truth, `code/modshift_test.py`
  L576-626 + `code/rank_tces.py` L438-553, read-only):
  - **Class A (page-badge vs TCE-table tier): 0/612 mismatches** —
    production internally consistent.
  - **Class B (deployed gates on production's own stats vs production
    flags): 2/612 mismatches**, both SigSec-family: 288347732 p1 is 0.1 %
    across the FA1 clause on rounded values (boundary, not semantic);
    389917532 p1 fires the three-clause gate with a 5× margin yet
    production records `hasSec=False` (sweetFail instead) — confirms the
    deployed sig-sec stage carries **one extra condition** beyond
    `sec/fred≥FA1 ∧ sec−ter≥FA2 ∧ sec−pos≥FA2` (the `secOvrRid` /
    `HasSec*Planet?`-class clause family, now live-confirmed).
    88 rows sit in the SNR-dependent OE band (2.8, 4.0]; token outcomes
    (44 present / 51 absent across cells) consistent with the
    2.8/4.0-if-SNR>30 rule.
  - **Class C (production vs in-house over all 612 paged rows):** median
    relative diff pri 0.2-0.3 %, sec 0.4-0.6 %, ter/pos 0.4-0.7 %,
    **FA1 0.07 %**, FA2 0.17 %, DMM 0.19 % (alt and med alike); tails are
    the known flat/ter/pos/OE≈0 near-zero cells. **Parity held across the
    population on every gate-relevant statistic.**
* **The 34 Tier-1 gate conflicts are fully adjudicated:** 22 of 34 are the
  **production silent-void class** (no modshift page in the TEV report →
  Tier-1 by default in the bad-news-only ladder) — including 199688472/
  199688420/229799691 p1, **288638936 p2** (the "OE 6.43" question is moot:
  production never published OE for it), 230086768 p1, 235676989 p1 and the
  other 6 VOID-RISK rows; the remaining 12 are paged, Tier-1, with the
  deployed gates replaying **clean on production's own statistics** — among
  them 219851336 p1 (SigSec) and 198416052 p1 (Uniq), where our claim rests
  on sec/pri/ter fit levels 3-9 % different from production's at the FA1/FA2
  boundary (known sec/ter/pos-χ² family), while FA1/FA2/FRed agree across
  local TEC, in-house and production.
* **Silent class production-confirmed** (`inhouse/docs/tec_issues/
  tec_silent_statrow_void.md` updated): 81 of 1000 sampled rows (107/963
  planets) carry no modshift page in production; 47 of them are Tier-1 with
  **zero catalog flags** and 23 are *known planets* (incl. 199688472 p1) —
  same behavior as the local TEC chain on the 6 reproducible rows.
* Housekeeping: `pypdf` added to `pyproject.toml` (uv); no DVT/light-curve
  FITS introduced by this work (PDF reports only); the two audit tools live
  in `tests/agent/parity/` per the 2026-11-09 tests/agent folderization.

### Milestone: the full 1000-row S14–86 sample re-run on parity inputs (DVT FITS + DV XML)

* **Driver** `tests/agent/onek_dvt_parity_run.py`: 10 workers × 6 BLAS
  threads = 60 of 72 cores (≥10 % headroom per AGENTS.md), 7200 s job
  timeout + one retry.  **DVT-only by construction** (policy: a row without
  a DVT product is an error, never run on a light-curve substitute — policy
  also enforced the 2026-11-08 cleanup of all previously persisted DVT
  FITS and temp-only downloads).  All 1000 rows run on each TCE's
  *run-level* DVT (`tess2019199201929-s0014-s0086-<tic>-00971_dvt.fits`)
  + the run DV XML via the driver's `--dvt` path; 968/968 products fetched
  from MAST into `/tmp` and removed (per-TCE + final sweep; zero DVT-class
  files remain on disk after the run).
* **Results** (`runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/`, cross-check
  `tests/agent/onek_tier_crosscheck.py`): **995 paged, 5 flat, 0
  infrastructure errors.**  Tier 1 **250/250** (alt sigpri p10/med/p90 =
  16/43/187), Tier 2 **250/250** (12/33/167), Tier 3 248/250 (17/96/3079),
  Flux-Triage (no-pass) 247/250.  So on parity-grade inputs the whole
  sample pages except five agreed no-signal cases — the tiers now "make
  sense": T1/T2 fully, T3 with two honest flats, and the flux-triage
  rejection bucket with three (it is, by construction, the set TEC's
  upstream veto rejected; we run it directly without that gate).
* **The five no-page rows** — 193627658 p5 (411 ppm, 58 tr), 374963778 p1
  (SPOC depth 667 014 ppm: a 66.7 % "transit" artifact), 359677968 p1
  (297 ppm, 2946 tr), 455896112 p1 (1260 ppm, 362 tr), 102223217 p3
  (6214 ppm, 4 tr) — **were also flat on the LC-fallback batch**, i.e.
  consistent no-in-transit-signal verdicts on both inputs (102223217 p3 is
  the third flat family, "no in-transit points for the fitted trapezoid";
  the C++ reference likewise returns an all-zero stat row).  Not
  regressions; none needs chasing.
* **Timing (as requested):** total wall **2.48 h** for the 1k DVT run;
  DVT download effort **50.6 min total** (968 products, ≤10 concurrent)
  → net wall **excluding downloads ≈ 2.39 h** (8609.7 s); total work
  **83 926 s = 23.3 job-h**.  **CPU-usage note (measured 2026‑11‑09):**
  the 10 workers × 6 thread setting is a *ceiling* (headroom rule), not
  usage — the per-job pipeline is near-serial (probe, 356199330 p1:
  419.5 s at 1 thread vs 402.9 s at 6 threads, ≈4 % speedup), so actual
  usage was ≈1 core per job (≈10 of 72 cores on average) and the summed
  job wall time ≈ the CPU hours (wall × 10 workers, not × 60 threads).
  (The same population on the LC-fallback path needed two passes — the
  second pass alone was 10.25 h wall for 334 rows — and the DVT path is
  faster per job despite more conditioning work, because the
  `_outlier_keep` hot path that took 46.9 % of stage time on raw-LC fluxes
  is cheap on already-conditioned flux.)
* **Docs.** `inhouse/docs/tec_tier_pipeline.md` §8 gains item 4 (the 1k
  DVT run); classifier in the driver now maps the third flat family to
  "flat" (the run's one "error" row reclassified in
  `onek_dvt_results_20261108.csv` + summary, noted there).
* **Summary + held decision (user, 2026‑11‑09).**  Run summary written to
  `runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/SUMMARY.md` (context, config,
  results/tier cross-check, the 5 agreed flats, timing, artifacts, held
  items).  Decision: the head-to-head relative-error report on this 1k
  population (`inhouse/relerror_report.py`) is **HELD** — it needs TEC's
  15-statistics for the same TCEs as reference, i.e. a full local TEC-chain
  run over the 1k population (the 50-TCE SME-50 head-to-head, which that
  report was built to summarize, was already a major undertaking; 1k is far
  longer).  Resuming later requires the two same-layout 15-stat tables on
  the 1k population — `inhouse/batch_stats_csv.py` (in-house) +
  `inhouse/tec_stats_table.py` (TEC) — joined on (tic, planet), with the 1 %
  / 5 % rel-error gates.  No blocker to the parity claim: it rests on the
  E1 input-closure (60/60 → 250/250 Tier-1) plus the SME-50 ≤0.5 %
  stat-math proofs.
* **Tier-1 gate re-evaluation + decomposition (2026‑11‑09, report-only).**
  Re-applying TEC's *exact* Tier-1 gate conditions to our 1k DVT numbers
  (source `code/modshift_test.py` L576‑626: primaryGd False iff
  sigpri/fred < FA1 *or* sigpri−sigter < FA2 *or* sigpri−sigpos < FA2;
  significant-secondary iff NOT(sigsec/fred ≥ FA1 & sigsec−sigter ≥ FA2 &
  sigsec−sigpos ≥ FA2); `code/rank_tces.py` L485‑497: sigoe > 2.8, or 4.0
  if SPOC SNR > 30) flags **34/250 Tier-1 rows** (26 on OE, 13 on Uniq, 9 on
  SigSec, rows with overlap) although the production flag string is empty
  for all 250 (verified: production flags are non-empty only on the sample's
  Tier-2 rows) — i.e. a per-row statistic divergence on those rows, in the
  same family as the known "secondary/tertiary/positive \u03c7\u00b2" issue
  (the OE gate has no threshold ambiguity).  Decomposition
  (`tests/agent/tier1_gate_decompose.py`; artifacts in
  `runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/`: `tier1_gate_conflicts_20261109.csv`
  + `tier1_gate_decomposition_20261109.csv`): **no stats-formula bug** (OE
  ratios 0.87–1.02 vs the exact \u221a2 half-sample scaling; Uniq/SigSec are
  direct comparisons of stored values) and **no ephemeris drift** (fit
  period = SPOC period on all OE rows).  Buckets (68 branch-rows): 33
  "OE-real-claim" (both parity sub-fits sane; a genuine odd/even depth
  asymmetry of 2.3–71 % of depth, median 13.7 %, near-balanced parity
  point counts), 1 "OE-subfit-off" (288638936 p2 med: odd parity sub-fit
  75 % off the main depth — spurious-solution class), 13 "UNIQ-fat" + 11
  "HS-fat" (primary-unique/significant-secondary claims whose *tightest*
  test always binds at the FA1/FA2 boundary), 6 near-boundary (≤15 %
  slack) for which the deployed-threshold quirk (doc §6.1 schema drift:
  deployed threshany/threshdiff may be constants, not per-row FA1/FA2) is a
  live candidate.  Next step (pending user): a TEC reference run on ~8
  representative rows (199688472 p1, 199688420 p1, 288638936 p2,
  120826158 p1, 230086768 p1, 229799691 p1, 219851336 p1, 198416052 p1) to
  discriminate (a) deployed-threshold quirk vs (b) our sub-fit/\u03c7\u00b2
  divergence vs (c) a TEC-side difference.  No engine changes made
  (report-first).
* **Tier-1 gate: 8-row TEC reference run + adjudication (2026-11-09, the
  "next step" of the decomposition item above, now done).**  Local TEC chain
  over the shortlist (`runs/archive/tier1_gate_tecref_20261109/`; DVT temp-cache
  cleaned, staged `*_dvt.fits` removed per policy).  Result:
  - **3 rows (199688472 p1 [known planet], 199688420 p1, 229799691 p1) are
    "TEC-SILENT"**: flux-triage PASS, C++ modshift stage returns no stat row
    on either flux flavor, half-period retry also fails, stat tables empty,
    no page — invisible in every persistent artifact (`badTic` is
    stdout-only, `code/modshift_test.py` L642-643).  In TEV/MIT terms this is
    "Tier 1, no adverse findings" by default (their tier ladder records bad
    news only; verified against the 1k production label schema).  Each of
    these rows has a degenerate sub-event sub-sample (flat/negative/empty
    odd- or even-parity or a non-primary event) where OUR port emits a full,
    guarded, internally consistent stat set — a TEC coverage hole, not a
    statistic disagreement.  **Issue filed (candidate, report-first, no code
    changes):** `inhouse/docs/tec_issues/tec_silent_statrow_void.md`
    (plus the 3 identical SME-50 voids: 24059530 p1, 89281405 p1,
    428735978 p1 — 6/6 reproduced).
  - **Stats parity confirmed where TEC paged (4 rows)**: pri/sec/pos/oe/
    FA1/FA2/fred agree to ≤2.3 % on both pages (FA1/FA2 provenance
    hypothesis largely ruled out, ≤0.1 %); exceptions are the two known
    sec/ter/pos χ²-family `ter` cells (120826158 alt −19 %, 219851336 alt
    flat-ter, both negative).
  - **True vs-production divergences** (both engines flag, production
    unflagged): 288638936 p2 (med OE 6.43 + Uniq — exceeds both candidate
    gate thresholds → check the *deployed* OE gate for an extra condition);
    219851336 p1 + 198416052 p1 (SigSec/Uniq families — production exposes
    them only as `HasSec*Planet?`/`Uniq*` tokens with likely extra
    conditions) → the doc §6.1 deployed-threshold-quirk hypothesis stays the
    leading explanation for these.
  - 120826158 p1: OE 3.353 sits between the 2.8 and 4.0 (SNR>30) candidates —
    production "no flag" consistent with the 4.0 rule (quasi-boundary).
  - 230086768 p1: local infra failure (`ses_mes` killed at the required-step
    wall cap) — inconclusive, not a verdict.
  - Action queue: screen the remaining 26 un-run conflict rows for the void
    signature (flat/negative/empty parity sub-samples in our stats); if any
    adjudication is needed, retry 230086768 with a higher `--req-timeout`.
  Full record: `runs/archive/tier1_gate_tecref_20261109/ADJUDICATION_20261109.md`;
  comparison tool now at `tests/agent/audits/tier1_gate_tecref8_compare.py`.
* **26 un-run conflict rows screened for the void signature (2026-11-09).**
  `tests/agent/audits/screen_remaining_conflicts_void.py` applies the
  degenerate-sub-event proxy (flat/flip parity; missing/flat non-primary
  event; `oe-huge` — the exact set that matches 6/6 of the confirmed
  TEC-void branches on both flux flavors) to the remaining 26 Tier-1
  gate-conflict rows: **7 VOID-RISK** (230117380 p1, 23124038 p1,
  232627400 p1, 233660303 p1, 280068946 p1, 329170577 p1, 415957794 p1 —
  mostly ter/pos not-found+flat, the same signature as the SME-50 voids),
  **1 MIXED** (235676989 p1), **18 HEALTHY** (no proxy → deployed-gate /
  true-mismatch adjudication pool).  Screen CSV:
  `runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/tier1_gate_26screen_20261109.csv`
  (git-ignored).  1k-run `SUMMARY.md` gains section 7 with the full
  adjudication table + artifacts list.  Retry of 230086768 p1 (local
  required-step wall-cap failure) launched with `--req-timeout 14400`
  (background; result to follow).* Note on the standing user assumption: TEV/MIT's TEC setup is treated as
  equivalent to our local TEC chain (same code, same pipeline shape); under
  that assumption the silent-void rows explain the "Tier 1 + our gates flag"
  pattern on 199688472/199688420/229799691 without requiring a stats
  disagreement.* **Workspace re‑org: one‑off scripts out of `inhouse/`, `tests/agent/` into
  folders (2026‑11‑09, user‑requested, no behavior change).**
  Moved the five one‑shot analysis/report builders out of the product tree
  `inhouse/` (they had been parked there 2026‑11‑02 — a layout anti‑pattern;
  `inhouse/` now contains only the engine + wrappers + config + docs):
  `sme50_row_metadata.py`, `sme50_residual_rootcause.py`,
  `sme50_time_comparison.py`, `modshift_pages_index.py` →
  `tests/agent/sme50/`; `build_bench_sample.py` →
  `tests/agent/batches/`.  Re‑organized flat `tests/agent/` (65 flat scripts)
  into purpose folders with an index (`tests/agent/README.md`):
  `testing/` (8× `test_*.py`), `batches/` (+`build_bench_sample.py`),
  `parity/` (tec_ref_* + comparisons), `audits/` (tier‑1 flat/gate audits,
  1k cross‑check, new `tier1_gate_tecref8_compare.py`), `sme50/`, `probes/`
  (single‑row bisections, A/B sweeps, C‑gate replays, perf scans); top level
  keeps `agent_env.py`, `modshift_dbg.cpp`, `README.md`.  Fixed the ~45
  resulting path references: per‑file `REPO`/`_ROOT` dirname counts, the 14
  `agent_env` importers' sys.path, and all stale `tests/agent/<name>.py` /
  `inhouse/<mover>.py` citations in `inhouse/README.md`, 16 docs under
  `inhouse/docs/`, and engine comment refs in `inhouse/*.py` (two
  pre‑existing typos pointing at `inhouse/tec_stats_table.py` as
  `tests/agent/` corrected too).  History sections (old CSV headers in
  `runs/`, CHANGELOG) intentionally untouched.  Smoke‑verified: 78/78 files
  byte‑compile, all 14 `agent_env` import chains resolve, re‑ran the moved
  `tier1_gate_decompose.py` end‑to‑end (identical 68‑branch output).

## 2026‑11‑08

### Documentation + audit: TEC tier-assignment pipeline and the no-page populations

* `inhouse/docs/tec_tier_pipeline.md` — full TCE flow through the TEC
  reference (flux vetting -> ranking pool -> dual modshift fits -> pass-test
  flags -> tier waterfall) with code cites, the Uniq/secondary/override gate
  definitions, the output column map, and flagged (unfixed, per AGENTS.md)
  TEC-reference quirks (stdout schema drift vs `modshift.cpp` L258; the
  `seconaryBdRsn` typo at `modshift_test.py` L604; hardcoded `/pdo/...`
  path; `badTic` join hazard).
* `tests/agent/tier1_flat_audit.py` — per-row reproduction of the batch's LC
  path (driver normalization, SPOC-geometry binned fold + deepest-window
  scan, engine `trpz_fit` on the alt and median-conditioned fluxes).
* `tests/agent/tier_nopage_audit_all.py` — full-population no-page audit of
  all 219 no-page rows across the four sampled sets; noise-normalized
  per-transit significance in the saved batch flux (probe-faithful windows —
  the first draft's ~2×-wide in-transit window diluted clear 3–4σ dips to
  z≈1 and was corrected before the final run).
  Result (`runs/archive/inhouse_1k_s14_86_2026-11-05/nopage_audit_20261108.csv`):
  Tier 1 60 no-page = **5 STRONG** + 4 MARGINAL + 51 NO-SIGNAL; Tier 2 0
  STRONG; Tier 3 0 STRONG; Flux Triage no-pass 1 (71847068 p1, a noted
  upstream anomaly, outside parity scope).
* **Five Tier-1 parity candidates (reported, not fixed):** 417646390 p1,
  15692883 p1, 75878355 p2, 169461816 p1, 428251130 p1 — consensus 3–5σ
  in-transit dips at the SPOC geometry in the exact flux the batch consumed,
  yet the seeded engine fits settled at depth 0 (428251130: spurious 33 kppm
  zero-ingress solution).
* **E1 root-cause (fit-basin diagnostic, `tests/agent/e1_basin_profile.py` +
  per-transit decomposition in engine units):** the fits are *correct for
  the input flux*.  The independent-path flux carries per-visit level offsets
  of a few percent (1.9–11.5 % spans across transit clusters; 428251130's
  transits sit 3.6 % below the global median) — comparable to or larger than
  the transit depths themselves (which are a consistent 82–90 % of SPOC depth
  per transit).  The engine's global-baseline trapezoid model (identical in
  form to the TEC chain's) therefore legitimately prefers the flat model
  (Δχ² at the SPOC depth: −1723 / −4632 / −956 / −861; 428251130: the level
  offset IS the spurious 33 kppm solution, +8746).  The TEC chain's
  session-conditioned fluxes (altDetrend / DV median detrending) remove
  exactly these offsets — the documented flux-sensitivity mode
  (`modshift_tess.py` L662-671) in its extreme form.  Verdict: no engine
  defect; parity closure (if wanted) = feed chain-equivalent conditioning
  (`--chain-lc-dir` when chain artifacts exist) or a local chain run on one
  row as head-to-head confirmation.
* **Parity closure of the five Tier‑1 rows (dvt retest, same day).**
  Context: the 2026-11-05 batch ran `local_only` (no MAST, no local DVT
  FITS), so 957/968 TCEs ran on the LC fallback (raw 2-min PDCSAP, per-job
  flag `lc_fallback`) — a substitute input, and the direct cause of the five
  "flat" pages above.  Retested all five on the `--dvt` (TEC-equivalent
  conditioning) path:
  - per-sector SPOC DVT FITS (`tests/agent/dvt_retest_anomaly_rows.py`):
    417646390 p1, 15692883 p1, 169461816 p1 recover cleanly (sigpri alt/med
    228/216, 182/158, 159/137; depths 95–98 % of SPOC);
    75878355 p2 fails on product quirk (per-sector DVTs carry the 9.23-d
    planet as `TCE_1` — per-sector SPOC numbering is independent of the run
    p1/p2); 428251130 p1 fails (no S59 per-sector DVT).
  - **canonical run products** (`tests/agent/dvt_retest_runlevel.py`): all
    five rows on `tess2019199201929-s0014-s0086-<tic>-00971_dvt.fits` + the
    run DV XML → **5/5 recover, both fluxes**: 417646390 p1 7556.9/7485.5
    ppm sigpri 226/221 (SPOC 7784); 15692883 p1 3929.1/3680.6 sigpri
    186/171 (SPOC 4133); 75878355 p2 1442.1/1440.1 sigpri 172/169 (SPOC
    1518); 169461816 p1 8517.8/8168.5 sigpri 163/151 (SPOC 8685);
    428251130 p1 5651.3/5729.4 sigpri 59/59 (SPOC 5879; the spurious 33 kppm
    zero-ingress fit is gone — clean T14 3.93 h vs seed 4.01 h).
  - **Verdict: no engine or stat-math defect.**  The E1 divergences were the
    LC-fallback input; on parity-grade inputs (DVT FITS + DV XML) the port
    matches TEC's Tier‑1 outcomes.  Doc §7.4/§8 updated.
  - **Tier-1 closure complete (`tests/agent/tier1_dvt_rerun.py`):** the
    remaining 55 Tier-1 no-page rows (4 MARGINAL + 51 NO-SIGNAL) re-run on
    the same run-level DVT + run-XML path → **55/55 page, both fluxes,
    sigpri 10–226** (e.g. 13961554 p1 7919/7441 ppm sigpri 47/41 vs SPOC
    6649; 258920431 p1 3851/3639 sigpri 187/173 vs SPOC 3873; 195750008 p1
    13900/13200 sigpri 51/47 vs SPOC 13811).  Result: **60/60 of the batch's
    no-page Tier-1 rows page — 250/250 of the whole Tier-1 sample — on
    parity-grade inputs.**  Artifacts:
    `runs/archive/inhouse_1k_s14_86_2026-11-05/tier1_dvt_rerun_20261108.csv` +
    `dvt_run_*.{pdf,stats.json}` per TCE.
  - **Policy (user directive, same day):** never fall back to LC inputs for
    parity work — DVT FITS + DV XML are the only accepted inputs (rows
    without a DVT product are recorded as errors, not run on a substitute);
    and DVT products are downloaded TEMPORARILY and removed after use — not
    persisted on disk.  All previously persisted DVT FITS (repo data dir
    842 MB, 11 MAST-cache, 51 pilot-run inputs) removed; all agent drivers
    now temp-download + clean up (`tests/agent/tier1_dvt_rerun.py`,
    `tests/agent/onek_dvt_parity_run.py`).  The full 1000-row run on this
    DVT-only path is in progress.


## 2026‑11‑07

### Milestone: the 1000‑TCE S14–86 2‑min sample is complete

* **Final tally (all 1000 rows terminal; verified per row from
  `data/tess-spoc‑2min‑tces_sample‑1k…1517.csv` against the workdir).**
  **781 paged** (both `_alt` and `_med` flux pages + stats), **218
  flat / no‑in‑transit‑signal verdicts** (correct, expected — the TCE has no
  usable in‑transit flux; the C++ ground truth emits all-zeros + a NaN
  profile there), **1 degenerate** (TIC 428251130: the trapezoid fit landed
  a spurious ≈2927-day period on the 1979-day span with zero in-transit
  points; the C++ reference likewise returns an early all-zero stat row).
  **0** OOM kills, `_ArrayMemoryError`s or timeouts in the second pass —
  all 334 rows that did not finish cleanly in the first pass (pre‑banding
  timeouts/OOMs) completed there. The former 486‑GiB OOM TCE
  (TIC 383648251 p4) paged cleanly.
* **Second pass (the 334-row remainder, 8 workers):** 285 paged + 48 flat +
  1 degenerate; wrapper wall min 1.5 / median 503.7 / mean 787.8 /
  max 5517.6 s (max = the p4‑class heavy TCE sharing the node with 8 workers);
  zero infrastructure failures.
* **Combined stats CSV.** `runs/archive/inhouse_1k_s14_86_2026-11-05/modshift_stats_full.csv`
  regenerated with `inhouse/batch_stats_csv.py --workdir …` → **781 rows =
  exactly the 781 paged (TIC,planet) jobs**.
* **Population timing (all 757 timed jobs, both passes).** 422 289 s =
  **117.3 CPU‑h**; `total_s` min 16.4 / p50 212.2 / p90 1478.2 /
  p99 5033.6 / max 6261.4. Stage split: pages **87.7 %** (alt 44.0 % +
  med 43.7 %), fit 12.3 % (alt 6.8 % + med 5.5 %), conditioning <0.1 %.
  From the 245 sub-steps-bearing jobs, the in-window MAD rejection
  (`_outlier_keep`) alone is 197 174 s = **46.9 % of stage time** — the
  cost centre the banded + bounded‑concurrency path now caps in memory and
  halves on the hot path.
* **Docs.** `inhouse/README.md` classify-table gains the
  degenerate‑trapezoid row (the one non‑flat no‑page class, with the
  TIC 428251130 instance and the C++ ground‑truth equivalence).
* **Files.** `inhouse/README.md` (classify table); this entry. No engine
  changes — the pass used the shipped 2026‑11‑06 code (`c147d84`).

## 2026‑11‑06

### Added: bounded‑concurrency bands in `_outlier_keep` (K=2, hard‑cap 4, bit‑identical)

* **Why.** The 2026‑11‑05 memory fix (banded `_outlier_keep`) is measured
  ~33 % slower than the old single‑gather in the hottest regime — that is the
  price of a bounded memory, but the p4‑class heavy tail is now ≈94 % of its
  wall inside `_outlier_keep` (measured profiler: 5,913 s of a 6,271 s job),
  so recovering most of that back is the single lever on demanding TCEs.
  Bands are independent (exact per‑row order statistics; disjoint writes), so
  they can be worked concurrently without touching the statistics — while a
  single heavy job's peak memory stays bounded for ANY curve length (the
  pre‑fix shape of this crash class: one `(n × densest‑window)` float64
  gather — 486 GiB requested for TIC383648251 p4, killed; a 16‑32 GiB
  workstation could not start it).
* **Done.** `inhouse/modshift_page.py`: the band loop now runs on a bounded
  thread pool — at most `_OUTLIER_KEEP_CONCURRENT_BANDS = 2` bands in flight
  (hard‑capped at 4 in code; numpy's gather/partition C kernels release the
  GIL, so threads parallelize the CPU work without extra memory). Scratch is
  ~0.8 GiB per band → a heavy job peaks ≈ 1 GiB base + 1.6 GiB scratch ≈ **3
  GiB**, and the keep set is **bit‑identical for any concurrency** (band
  order/parallelism can't move an exact per‑row selection). No `config.yaml`
  entry: a resource policy, like the band size (user‑approved 2026‑11‑06:
  default 2, cap 4, not a knob).
* **Verified.** (1) `tests/agent/band_outlier_keep_check.py` (extended with
  K=1/2/4 variants): ALL OK, EXIT=0 — every battery case AND the 2.9e9‑element
  big case bit‑identical to the 2026‑10‑27 reference across K. (2) Measured
  scaling (standalone, 2.9e9‑element case): K=1 103.4 s → **K=2 51.9 s (2.00×)**
  → **K=4 26.1 s (3.95×)**; under CPU saturation the gain degrades to ~1×,
  i.e. concurrency is never a regression. (3) E2E byte‑parity: `3473481 p2`
  (light) both flux pages byte‑identical to the pre‑change reference;
  `199688420 p1` (heavy) on both the K=1 and the K=2 build: K=2 wall
  4981.5 s vs 6614.7 s (1.33× while sharing the node with 8 batch workers),
  with the hot `main`‑pass outlier‑keep ~2.0× on both pages (913.9 s →
  447.6 s alt, 921.4 s → 447.5 s med); every page byte‑identical to the
  pre‑change reference (same four md5 digests; only the output `pdf` path
  key differs).
* **Docs (the crash‑class treatment, per SME request).**
  `inhouse/README.md` ("When things go wrong") gains the single‑TCE OOM
  symptom/cause/fix block + the memory sizing rule (≈3 GiB peak per heavy job
  → 4–5 in flight on 16 GiB, 8–10 on 32 GiB);
  `inhouse/docs/iterations/reproduce_evidence.md` §12.1;
  `inhouse/docs/modshift_page.md`, `inhouse/docs/inhouse_page_wrapper.md`
  note the bounded model.
* **Files.** `inhouse/modshift_page.py` (`_OUTLIER_KEEP_CONCURRENT_BANDS`,
  bounded band pool, docstrings); `tests/agent/band_outlier_keep_check.py`
  (K variants + scaled big case); the four docs above.

### Added: sub-step timing in `timing.json` (self-profiling for demanding TCEs)

* **Why.** `timing.json` stopped at four coarse stages (`conditioning`,
  `fit_alt/med`, `page_alt/med`), so *which* sub-step eats a page's wall
  time was invisible in production — attributing heavy-TCE cost required a
  one-off profiler. The p4-class runs measure ≈75–80 % of job wall in the
  `_outlier_keep` MAD rejection (the `n x wmax` in-window selection), ≈4 %
  in the `np.correlate` shift scan and ≈2 % in the trapezoid fit; that split
  should come out of every job's `timing.json`, not a one-off probe.
* **Done.** Purely additive, off by default (no sink passed = zero timing
  work, statistics byte-identical):
  - `inhouse/modshift_page.py`: `make_modshift_page` accepts an optional
    `times` sink — `model_build`, `center_and_geometry`, the five DO_SHIFT
    passes (`main`, `tat.left`, `tat.right`, `oe.odd`, `oe.even`, each with
    `outlier_keep` / `correlate` wall + `other` residual and n/wmax/band
    metadata), `tat`, `oe`, `dmm`, and the PDF `render`; `trpz_fit` records
    `setup` / `minimizer` / `model` plus `n_random_starts` / `likecount`.
  - `inhouse/modshift_tess.py`: `timing.json` gains a `substeps` section —
    `lc_load`, `median_condition` (the med detrend on LC-path jobs),
    `fit_<alt|med>` and `page_<alt|med>` (the two sinks above).  The
    `stages` / `total_s` / `n_stages` / `interpreter_overhead_s` semantics
    are unchanged, and the wrapper's stage table (which reads only
    `stages`) is unaffected; older jobs simply have no `substeps` key.
* **Verified.** (1) Light control `3473481 p2` re-run on the new code: both
  flux pages' `stats.json` **byte-identical** to the pre-change output
  (excluding only the output `pdf` path key), with the full sub-step
  breakdown present (on that TCE: outlier-keep ≈98 % of each main pass,
  correlate <1 %, minimizer ≈99 % of each fit). (2) The `_outlier_keep`
  parity battery re-run after the edits: **ALL OK** (30 shapes x 4 band
  ceilings + degenerate paths + the 2.9e9-element big case exactly equal;
  old 94.2 s vs new 128.4 s). (3) Heavy control `199688420 p1` (both pages,
  6615 s): stats.json **byte-identical** to the pre-change reference (md5
  5c3a0b3b… / 7bf783cd…), and the sub-step table now localizes the cost
  centre (main 915 s / TAT 1092 s / OE 1281 s of the 3300 s alt page, all
  outlier-keep; fit ≈3 s).
* **Files.** `inhouse/modshift_page.py`, `inhouse/modshift_tess.py`,
  `inhouse/docs/inhouse_page_wrapper.md`, `inhouse/docs/modshift_page.md`.

### Fixed: memory-bounded (banded) `_outlier_keep` + clear `window>0` contract

* **Why.** The 2026-10-27 vectorized `_outlier_keep` materializes one
  `(n x wmax)` float64 gather. `wmax` (the densest +/-29-min window after
  folding) grows with the transits stacked in the busiest phase region:
  **TIC383648251 p4** (629,925 points, wmax 103,621) requested **486 GiB**
  and crashed the job with `numpy._core._exceptions._ArrayMemoryError` in
  the 2026-11-05 1000-TCE S14-86 pass — and a 16-32 GiB workstation could
  not have started it at all. The in-house algorithms must survive such
  demanding TCEs on ordinary machines.
* **Done.** `inhouse/modshift_page.py`: the `(n x wmax)` work is now
  processed in row-bands of at most `_OUTLIER_KEEP_MAX_ELMS // wmax`
  (module constant `32_000_000` elements; peak working set ~0.8 GiB
  regardless of curve length), and each window's median is fetched as its
  **exact** k-th and j-th smallest via two `np.partition` calls (exact
  per-row selections; the `+inf` padding sorts last so a middle rank never
  lands on it) with the same `(up + dn) / 2.0` arithmetic — the same values
  the old full `np.sort` produced, so the keep set is **bit-identical for
  any band size** (band = resource policy, deliberately *not* a config
  knob). Also added a loud contract guard: `window <= 0` (impossible for
  the engine — the window constant is pinned positive, mirroring C++ L602
  `detrenddur`) now raises a clear `ValueError` instead of dying in
  numpy's cryptic "negative dimensions" allocation (the 2026-10-27
  reference died there too — out of contract, not a parity case).
* **Why it's parity-safe (not just claimed).** A window's median rule needs
  only the exact k-th / j-th smallest values of that window's multiset;
  selection and sorting both return precisely those values from the same
  multiset (value uniqueness — ties can't matter), and the downstream
  arithmetic is byte-for-byte unchanged.
* **Verified.** (1) `tests/agent/band_outlier_keep_check.py` (new): 30
  shapes x 2 seeds x **4 forced band ceilings** (default / 100k / 2k / 64
  elements — i.e. band=1 included) + degenerate paths + NaN branch:
  **126/126 OK, 0 BAD, EXIT=0**, keep-sets exactly equal the 2026-10-27
  reference; big case (~2.9e9 gathered elements) exactly equal too — old
  97.4 s vs new 129.5 s (honest cost of banding: ~33% slower single-threaded
  in the hottest regime; memory ~=70 GiB -> <1 GiB). (2) E2E in
  `runs/archive/inhouse_1k_s14_86_2026-11-05` (old-code backup taken beforehand,
  md5 digests recorded): `199688420 p1` and `3473481 p2` `stats.json`
  (alt+med each) **byte-identical** to the pre-fix output (md5
  `5c3a0b3b…`, `7bf783cd…`, `21e1dd15…`, `f09b380e…`); the former-OOM
  `383648251 p4` **completes** (6264 s, under the 2 h cap) with both pages
  and **zero non-finite stats** among the 150 keys per page.
* **Ops (same incident).** The 2026-11-05 1000-TCE pass was killed by a
  server restart at 666 terminal rows (496 paged + 170 flat/zero-depth).
  Audit found **33 orphan workers** (old unbounded code, reparented to
  init, no supervisor, ~210% CPU each) still working *pre-fix* rows of the
  remainder set; all 33 killed (user GO, 2026-11-06) — none had a terminal
  result. Remainder audited by `tests/agent/filter_remaining_1k_rows.py`
  (new) → **334 rows** → `data/remaining_1k_after_restart_20261106.csv`,
  re-running into the same workdir with the fixed code.
* **Files.** `inhouse/modshift_page.py` (`_OUTLIER_KEEP_MAX_ELMS`, banded
  `_outlier_keep`, contract guard); `tests/agent/band_outlier_keep_check.py`
  (new parity battery); `tests/agent/filter_remaining_1k_rows.py` (new
  remainder-set auditor); `tests/agent/p4_hotpath_profile.py` (new per-call
  hot-path profiler used to attribute the heavy TCEs' wall time);
  `inhouse/docs/iterations/reproduce_evidence.md` (§12).

## 2026‑11‑05

### Added: "When things go wrong — diagnose, fix, prevent" section to the in-house front door

* **Why.** The 2026-11-05 1000-TCE S14–86 (2‑min) run exposed that the
  *failure modes and how to triage them* were undocumented — the first
  `--nproc 48` pass lost ~160/391 rows (~58 timeouts + ~6 OOM `SIGKILL`s) to
  worker/BLAS **oversubscription** + memory pressure, mixed together with ~96
  **correct** `flat/zero-depth … no in-transit signal` rejections (the C++ ground
  truth emits zeros + a NaN profile for those; the port raises a clean error).
  That experience — "classify the failure before you fix it" — belongs with the
  port, for whoever runs it next.
* **Done.** `inhouse/README.md` gains a front-door **`## When things go wrong —
  diagnose, fix, prevent`** section: (1) where to read the actual cause
  (`summary.json` `run.tally` + each job's `run_*.log`); (2) a **classify-each
  non-ok row** table keyed on the observed signal (`driver exit=1` flat-model =
  *correct, no page*; other `exit=1` = real issue; `driver exit=-9` = OOM
  kill; `timed out after Ns` = wall cap hit); (3) the **resource-exhaustion**
  diagnosis + fix — cap intra-job threads
  (`OMP/OPENBLAS/MKL_NUM_THREADS=1`), keep `--nproc` modest (8 ran clean on 72
  cores), raise `--timeout-s` (default **1800 s**) for long federated runs, work
  in slices; (4) the flat-model case documented as *the right answer, do not
  force a page onto it*; (5) two **stopping/re-running gotchas** (do not
  `pkill -f` the driver by name, and the wrapper **re-runs every CSV row**
  rather than skipping completed pages — the skip-based runner is the separate
  TEC-side `scripts/run_tec_750_robust.py`). `inhouse/docs/README.md` index now
  names the section on the front-door line.
* **Verified.** Every flag, default, and mechanism cited was read from live
  source before writing: `--nproc` default `max(1, min(4, cpu))`; `--timeout-s`
  default `1800.0`; `ProcessPoolExecutor(max_workers=nproc)` + per-job
  `subprocess.run(…, timeout=task["timeout_s"])` (exit `-9` = OOM SIGKILL);
  the flat-model `ValueError` + `flat_model_gate` (default `1e-10`) at
  `inhouse/modshift_page.py`; `group_tasks` de-duplicates but does **not**
  skip completed pages. Docs-only change; no code touched.

### Renamed: GitHub repo `TESS-ExoClass-Fast` → `TESS-TEC-modshift-fast-py`

* **Why.** The repo's novel work is the in-house **modshift** page port (fast,
  pure-Python, no TEC C++ chain); `ExoClass-Fast` over-promised a full
  TESS-ExoClass reimplementation. The new name states the `modshift` scope and
  the `fast-py` differentiator, while keeping the TESS + TEC brand (we match
  against the TEC ground truth and ship its `code/`/`doc/`).
* **Done.** Renamed on GitHub (old URL auto-301-redirects to the new one).
  Local `origin` repointed to
  `git@github.com:migmartinho/TESS-TEC-modshift-fast-py.git`; verified via
  `git ls-remote origin` (new name resolves, `refs/heads/main` = `b0e940e`).
  In-tree reference updated: `AGENTS.md` H1.
* **Package name aligned.** `pyproject.toml` `name` is now `tess-tec-modshift-fast-py`;
  `uv.lock` re-locked (only the project-name line + uv's own `revision` changed —
  **no dependency pin moved**). Since `[tool.uv] package = false` this is a
  *script-only* repo (deps installed, no `tess…` dist), so there was nothing to
  reinstall. Re-verified: `inhouse` compiles and the 3-TCE `runs/test-sample`
  port still runs 3/3 ok.

### Fixed: in-house port — spurious `FileNotFoundError … _mastrace_cache/…_dvr.xml` "even though the file is there"

* **Root cause (in‑house port bug, not TEC).** The seed DV XML (and DV‑TCE
  FITS / LC-fallback / `--config`) were resolved as **CWD-relative** paths
  (`download_mast` returns `os.path.join(dest_dir, basename)` →
  `_mastrace_cache/<name>`; `--cache-dir` defaulted to relative
  `_mastrace_cache`), but the per-job driver is spawned with
  `cwd=CODE_DIR` (`inhouse/inhouse_page_wrapper.py:1435`, `CODE_DIR = <repo>/inhouse`).
  So the product — present at `<repo>/_mastrace_cache/`, visible from the repo
  root — was opened by the driver **relative to `<repo>/inhouse`** and not found.
* **Fix (`inhouse/inhouse_page_wrapper.py`).**
  (a) `main()` now resolves every root path arg (`--csv/--workdir/--cache-dir/
  --fits-dir/--xml-dir/--config`) to an **absolute** path before dispatch, so
  every resolved product path handed to the driver is absolute and immune to the
  driver's working directory;
  (b) the `--cache-dir` default is now the **repo-root-anchored absolute** path
  (`DEFAULT_CACHE_DIR` = `<repo>/_mastrace_cache`), stable regardless of launch
  CWD;
  (c) `build_driver_cmd()` defensively re-anchors its file operands (`xml`,
  `fits`, `lc`, `out_stem`, `config_path`) to absolute paths, covering any
  argument that still arrived relative from a user dir / cache / LC fallback.
  **Not yet run** (per the "make the port usable for SMEs" plan; SME to run).

### Changed: MAST product cache handling + SME onboarding docs

* **`.gitignore`.** Added `_mastrace_cache/` (the `--cache-dir` default) and
  `tec_product_cache/` (the `tec_products.resolve_product` fallback) alongside
  the existing `/data` and `/runs` — the cache is a shared runtime disk artifact,
  not source.
* **`inhouse/docs/running_inhouse_pipeline.md`.** Added a dedicated **§0 — set up
  the environment** (`bash scripts/setup_env.sh`, then run with
  `./.venv/bin/python`) before any run command; clarified in §1 that the MAST
  product cache is a **shared optional artifact, not a required input**
  (fully offline via `--xml-dir/--fits-dir/--local-only`), git-ignored, and
  shareable across SMEs.
* **`inhouse/README.md` (new) — the port's front door / SME entry point.**
  The root `README.md` documents the *original* TEC pipeline and is left as-is;
  the port now has its own top-level README: what the port is, what it needs
  (CPython ≥ 3.12, no build step), **Step 0** env setup, how to run it, the
  (optional, git-ignored) shared MAST cache, outputs, and how it maps to
  `../code/`+`../doc/` (ground truth) vs `inhouse/` (the port). `inhouse/docs/
  README.md` indexes the detailed docs and now points up to this front door.
* **Config YAML surfaced in the front-facing docs (was only in the deep reference).**
  The tunable-parameter set (`inhouse/config.yaml`) was documented only in
  `modshift_page.md` §14 + the decision record; the two docs an SME reads first
  didn't mention it. Now: (a) `inhouse/docs/running_inhouse_pipeline.md` §3 lists
  `--config` + a **"Tunable parameters"** callout (all non-data-driven decisions
  live in `config.yaml`; bundled = parity-verified defaults; `--config OTHER.yaml`
  overrides a subset, typo = hard error; **every run ships its resolved config** as
  `<page>.config.yaml` + inside `.stats.json`), pointing to `modshift_page.md §14`
  for the full knob table; (b) `inhouse/README.md` adds a **Tunable parameters**
  bullet + maps `modshift_page.md` to "§14 tunable parameters (`config.yaml`)";
  (c) `inhouse/docs/README.md` (TOC) flags the same on the `modshift_page.md`
  line. (d) **Promoted to a dedicated file `inhouse/docs/configuration.md`**
  (the "one job per file" rule applied to it): the full §14 content moved out of
  the page spec; `modshift_page.md` §14 is now a one-line pointer; the manual,
  front door, TOC, and decision record all point to `configuration.md` (the
  worklog keeps the "was §14, moved 2026‑11‑05" note for accuracy).
**Repo structure:** keeping the port and TEC in **one repo** was chosen for now
  (the parity mission needs both trees in one workspace; the port is shared with
  SMEs via this README + a subtree/sparse-checkout, not a fork). See the
  2026‑11‑05 discussion.

### Changed: made the port self-contained (removed the `inhouse/ → code/` runtime link)

* **Problem.** The port's only runtime dependency on the read-only `code/` tree
  was `inhouse/tec_detrend.py` doing `import smoothn` and resolving it to
  `code/smoothn.py` via a `code/` `sys.path` insert. That made the port
  non-portable (it needed `../code/` present) and muddied a clean future
  repo split.
* **Fix.** Vendored `inhouse/smoothn.py` as a faithful copy of
  `code/smoothn.py` (added a provenance header; the functional body is
  **byte-for-byte identical** so the port and the TEC chain stay numerically
  indistinguishable). Re-pointed `inhouse/tec_detrend.py` to import the local
  copy and put the in-house dir at the front of `sys.path`; removed the `code/`
  path hack. `code/` and `doc/` are **untouched** (ground truth preserved; the
  TEC chain still imports its own `code/smoothn.py` and `code/fluxts_conditioning.py`).
* **Verified.** `inhouse/smoothn.py` + `inhouse/tec_detrend.py` both compile;
  `tec_detrend` now resolves `smoothn` to `inhouse/smoothn.py`; a functional
  diff confirms the only difference vs `code/smoothn.py` is the added provenance
  header. **Not yet run** through the pipeline (SME to run).
* **Left by design (reported, not changed).** The reverse `code/ → inhouse/`
  link — `code/tec_chain_wrapper.py` imports the shared layer (`tec_products`,
  and `TceRow`/`parse_csv`/`resolve_seed_xml` via the `inhouse/tec_page_wrapper.py`
  shim) by design: it is the **reference/parity bridge** that drives the TEC
  chain the same way as the port. It does **not** block sharing the port with
  SMEs (they run `inhouse_page_wrapper.py`, which does not import `code/`). It
  is the specific piece to break at a real split time; the port side is now
  cleanly split-able.

### Added: run-level manifest + config snapshot in the run directory

* **Gap.** `summary.json` was only `{n_tasks, n_ok, n_error, results}` — no
  wall-clock start/end, no total duration, no run identity, no config. So the two
  main products (`summary.json`, `modshift_stats.csv`) didn't record *how long the
  run took, when it ran, how many TCEs succeeded/failed, or the configuration
  parameters used*.
* **Fix (`inhouse/inhouse_page_wrapper.py`).** A **run manifest** is now built
  (`_run_meta` + `_git_meta` + `_timing_stats`) and embedded as `summary.json['run']`:
  `started_utc`/`ended_utc`/`duration_wall_s`, host/python/cwd, the full CLI
  **inputs**, the **tally** (`n_tasks`, `n_ok`, `n_failed`, `n_pages`, per-mode),
  the per-job **timing** distribution (sum/min/max/mean/median), and best-effort
  **git** commit/branch/dirty. The **effective config for the whole run** is
  copied into the run directory as **`run.config.yaml`** via the existing
  `config.load_config`/`snapshot_config` (resolved defaults + any `--config`
  overrides, with a `_meta` provenance block: source, git commit, timestamp,
  override count). `_summarise` gained a `run_meta` param; a config error is
  recorded in the manifest without aborting the run.
* **Verified** (unit check, pipeline not run): `_run_meta` writes `run.config.yaml`
  (all 6 knob sections + `_meta`) and `_summarise` embeds a valid `run` block
  (correct duration/tally/config/git); `summary.json` top keys now include `run`.
* **Docs.** `running_inhouse_pipeline.md` §4 lists `run.config.yaml` + the
  `run` block; `configuration.md` "Shared with the outputs" notes the
  run-directory `run.config.yaml` snapshot; the CSV-header manifest is noted in `running_inhouse_pipeline.md` §4.**
**Placement:** `run` is the FIRST top-level key of `summary.json` (key order
`['run','n_tasks','n_ok','n_error','results']`), and the run manifest is also
**stamped into `modshift_stats.csv`'s `#` header** (`_run_header_lines` →
`write_stats_csv extra_header`): `run_started_utc` / `run_ended_utc` /
`run_duration_wall_s` / `run_config_source` / `run_config_snapshot` / `run_tally`,
so the standalone CSV is self-documenting on handoff.
**Verified by re-running** `runs/test-sample` (3/3 ok, 17.2 s): `run.config.yaml`
present, `run` block at the top of `summary.json`, CSV-header manifest written.


## 2026‑11‑04

### Added: robust 750-TCE TEC-chain runner (the S14-86 750-TCE reference work)

* **Scope.** The S14-86 1k sample's Tier‑1/2/3 (750 TCEs) are the TEC‑pipeline
  reference scope (the 250 flux‑triage‑fail TCEs need no modshift page). Input
  CSV is `data/tec_run_inputs_s14_86_tier123_20261104.csv`; the cleaned 1000-row
  and the original 1k sample live in git-ignored `data/` (the raw one's `#`
  header broke the wrapper's `csv.DictReader`, hence the cleaned copy).
* **New tool: `scripts/run_tec_750_robust.py`.** A bounded, resumable runner that
  removes the shared-worker-pool deadlock that wedged the 8-worker run (2 NaN‑SES
  + 6 MAST stalls, all 8 stuck). Design: one TCE = one **isolated in‑process job**
  (`code/tec_chain_wrapper.py --nproc 1`, the `main()` L797-801 no-pool path); each
  under a hard `timeout -k 60 <budget>` (SIGKILL backstop); K concurrent (so a hang
  on one TCE can't wedge the others); resumable (TCEs with a page on disk are
  skipped); skip-after-`tries`; and a real tally read from the chain's own final
  line (`ok / ok-vetted-out / skip-ffi / error / bounded-skip`). Validated
  end-to-end: good TCEs page (e.g. `417700531`, `394050135` via live MAST), and a
  stuck TCE (`230070652`, `198416052`) is bounded+skipped *while the good ones keep
  paging* — the pool-deadlock failure mode is gone.
* **Supporting: product probe + run script.**
  `tests/agent/probe_products_sample1k.py` (pin the S14-86 1k product cache),
  `scripts/run_tec_chain_s14_86_sample1k.sh` (the 1k manual/tmux run). The 11
  already-paged jobdirs from the frozen run are preserved + re-skipped, not redone.
* **Flagged (report, not patched — a candidate TEC bug, per the project rule).**
  Six TCEs — `199610287`, `399954349`, `230070652`, `194736418`, `232627400`,
  `287139872` — all fail in the **SES step** (`ses_mes`) *before flux-triage*: two
  explicitly hit `code/fluxts_conditioning.py:40` (`np.abs(preY/preYStd)` NaN on a
  zero/non-finite MAD); four go silent (empty `dvts.log` → no valid window → hang).
  This is *not* a flux-triage veto — the pipeline never reaches one. The SES/
  `fill_noise` path has no guard for a zero-MAD / empty pre-transit window. Not
  worked around (AGENTS.md report-before-change; `code/` is read-only). Labeled
  "pipeline-failed (SES step, candidate TEC bug)" in the tally.
* **Flagged (to cross-check against the sample's flux-triage expectation).** Two
  TCEs — `329170577`, `230088370` — ran the full chain but were **ok-vetted-out**
  (TEC's own flux-triage rejected them), which conflicts with "none of the 750
  should be flux-triage-rejected."
* **Status: the 750 reference run was in progress** (25/750 paged on disk, ~2-3 day
  ETA at 8 workers, MAST-limited) when the sandbox session restarted (background
  jobs cancelled). The run is fully resumable: re-run `scripts/run_tec_750_robust.py`
  on the same workdir and it skips the already-paged TCEs. `code/` and `doc/` were
  treated as read-only throughout.


## 2026‑11‑03

### Resolved: Issue‑1 TAT replay + `441808642` p1 med — TAT is bit‑faithful; the "40 % Pri" open item was a Case‑5 A/B epoch artifact

* **Method.** Recovered each row's *true* stored 6‑decimal constants from the C++
  page headers (`P = ... / E = ... Days`, parsed out of the SPOC PDFs) instead of
  the dip‑midpoint heuristic, then replayed **both engines** on the
  chain‑published `tess_trpzdfit` arrays — a debug build of `code/modshift.cpp`
  (scratch copy in `/tmp`, with TAT‑left/right + main `DO_SHIFT` anchor/half‑depth
  prints) against `inhouse/modshift_page`. The C++ stat line is the oracle and
  reproduces the published TEC values, which proves the spocvet array *is* the
  C++ input and the header constants *are* the syscall.
* **TAT rows (Case‑5 (d)) — bit‑faithful.** The C++ oracle reproduces the
  published TAT exactly on 7 of 8 rows/pages (`149235282` med 1.975408230 / alt
  0.681842472; `298787492` alt 0.057947422; `198384864` p2 alt 0.476553765;
  `346302587` alt 1.401009843; `417663178` med 2.144217868; `219099369` alt
  within 7e‑5 — the noise floor, where the official C++ chain and the oracle
  differ at the 5th digit). At **every** identical input the in‑house TAT
  left/right half depths and anchor bookkeeping are bit‑identical to C++
  (e.g. `149235282` med −37.1197/−65.3011 ppm; `198384864` p2 −1031.32/−1056.51 ppm;
  `417663178` −194.105/−117.570 ppm) and the engine‑to‑engine residual is exactly
  the depsig (chi2‑med) denominator (0.00 % to −11.0 % across rows). The flagship
  `149235282` med face‑sweep shows the C++ binary itself emitting 0.0 / 1.975 /
  2.19–2.32 across a 6‑decimal‑ulps neighbourhood while the in‑house engine tracks
  **every** face (0↔0, finite↔finite, identical depths) — the cell is a
  frame‑sensitive zero‑asymmetry statistic, not a port gap.
* **`441808642 p1` med (Case‑5 (c), the last open engineering item) — closed.**
  The "40 % med‑Pri residual on the chain's fit" (24.0781 vs 14.3335) was a
  **Case‑5 A/B epoch artifact**: that replay fed the dip‑span midpoint
  (2665.704911) as the epoch, but this multi‑dip row's saved frame is not
  dip‑argmin‑anchored. At the saved constants (P=306.359292, E=1747.638572) the
  C++ oracle reproduces the published med row exactly (Pri 24.0781340410, DMM 0.0,
  TAT 0.0 — all 15 stats to ~5 digits); in‑house on the same inputs gives Pri
  23.772 (−1.3 %, main anchor depth −10961.75 ppm bit‑identical across engines),
  TAT 0.0==0.0, the rest in the documented multi‑dip/secondary‑placement + depsig
  + 2c stale‑state classes. No unexplained in‑house cell remains.
* **Docs:** `inhouse/docs/iterations/sme50_discrepancy_cases.md` Case‑5 (c)+(d)
  rewritten as RESOLVED with the full evidence; `inhouse/docs/iterations/sme50_modshift_parity_report.md`
  §5.2(c) "Saved‑constants closure" appended.
* **Artifacts:** `tests/agent/tat_replay_saved_constants.py` (re‑runnable: builds
  the debug oracle, parses the saved constants from the SPOC PDF headers, replays
  both engines, writes the evidence); superseded scripts removed. Evidence:
  `runs/analysis/tec_chain_sme50_20261029/comparison/tat_replay/tat_replay_20261103.txt`.

### Fixed: zoom-panel MODEL placement — model now rides its retained data (SME-flagged, 427240420 p1 S14-86 2min flagship)

* Symptom: clear horizontal model-vs-data phase deviation in the Primary /
  Odd / Even zoom panels of the in-house pages (427240420 p1: alt Primary
  24.6 min, alt Odd/Even 1.7 min, med Odd 6.2 min between the drawn model
  dip and the plotted data dip) — absent from the TEC pages (≤0.02 min),
  as confirmed by the re-opened visual comparison of both pages.
* Root cause: `_render` (inhouse/modshift_page.py) shifted the plotted
  model by `0.0 − mc` (Pri/Odd/Even) / `feat − mc` (Sec/Ter/Pos), where
  `mc = tr_c` = the dip centre MEASURED FROM the plotted (retained-point)
  model array. On a retain pool whose dip floors were MAD-rejected (multi-dip
  rows where two dip families contaminate each other’s ±~29-min
  local-median windows — 427240420 p1: the ~±26-36-min core around every
  transit is rejected, leaving a “ring”) the array dip centre degenerates
  to the innermost surviving sample (−24.97 min alt / −24.62 min med
  here), and the shift displaced the drawn model ~25 min off the retained
  data it is supposed to ride. TEC never re-centres on a measured dip
  centre: modshift.cpp draws the main-run model column on Pri/Odd/Even
  zooms at NATIVE phase (`plot 'outfile1.dat' u 1`, L1087/L1108/L1128) and
  on Sec/Ter/Pos zooms shifted by exactly `lowtime/period` (L1132+). Since
  the model dip sits at folded phase 0 by engine-frame construction, the
  C++ shifts are the correct placement in all cases; `− mc` only injects
  displacement when the array is truncated.
* Fix (rendering-only, ZERO statistics change): Pri/Odd/Even now
  `model_dx = 0.0`, Sec/Ter/Pos `model_dx = feat`; `mc = tr_c` is no longer
  used for placement. Placement comments updated with the C++ references;
  `inhouse/docs/modshift_page.md` “Centres” section updated.
* Evidence
  (`runs/analysis/tec_chain_sme50_20261029/inhouse/0000000427240420_S14-86_2min/phase_diag/`):
  - pre-fix official PDFs + probe arrays archived (`prefix_alt.pdf`,
    `prefix_med.pdf`, `prefix_zoom_phase_diag.json`,
    `prefix_zoom_profiles.json`); official alt+med PDFs re-rendered with the
    fix (regenerated in place).
  - 427240420 p1: `*.stats.json` BYTE-IDENTICAL pre/post (incl. label/pdf
    envelope); `model_dx` +0.02462/+0.02392 → 0.0; alt Primary drawn-model
    deepest sample now coincides with the deepest retained data bin
    (−0.02622 vs −0.02617 cycles); model/data ratio within 0.2×–5× at
    100% of the deep bins on all six panels; PNG crops of our alt+med pages
    vs the TEC pages confirm the same “model rides the retained data”
    structure (incl. the TEC identically-constructed bridge across the
    Odd/Even dip interior).
  - Control rows 137205922 / 219777401 / 149235282 p1 S14-86 2min
    (`tests/agent/zoom_phase_probe.py`): drawn model moved ≤0.5 min (no
    visible change); visual model-on-data check passed on all three.
* Artifacts: `tests/agent/zoom_phase_diag_427240420.py` (flagship-row
  probe, re-runnable), `tests/agent/zoom_phase_probe.py` (any TIC).

### New: Case-5 per-row A/B — decomposition of the “fit-level residual” (report refined)

* `inhouse/docs/iterations/sme50_discrepancy_cases.md`:
  - Case 5 rewritten on a three-step A/B evidence chain (which fits agree vs
    differ → *why* the differing fits differ → in-house stats stage run on the
    chain's own published fit). The 32 row/page cells over the 16 Case-5 rows
    decompose as: (a) 20 FIT-SAME cells → stats/feature-selection stage = Cases
    2/4 (decision-gated; A/B sanity on `149235282` reproduces 25/30 published
    stats on the chain's fit, DMM 1.0376 = 1.0376); (b) 12 divergent-fit cells
    → near-degenerate basin choice (in-house/chain in-transit residual ratios
    0.90–1.12; *not* a convergence failure), with in-house core stats verified
    faithful on the chain's fit (`171201989` med FA1 5.4878 = 5.4878, FA2
    3.3479 = 3.3479 exact; `137205922 p2` DMM 0.6234 = 0.6234, FRed
    20.1156/20.2055) and the residue concentrated in Case-4a feature placement
    (`137205922 p2` alt Sec −21.5049/+13.1425 sign flip; `171201989` Sec−Ter,
    Sec−Pos, Odd-Evn); (c) `441808642 p1` (period 306.4 d) med page = the single
    remaining open engineering item (residue on the chain's fit: Pri 40%, FA1
    3.8%, FA2 12.8%, DMM 0.0/1.0 — the latter a 2c stale-state artifact —,
    TAT 0.0/0.70; next step: exact 6-decimal syscall-constants replay per the
    `secband_clause_ab_sweep.py` protocol); (d) TAT/FRed half-window sensitivity
    is a documented mechanism, not a formula gap (`149235282 p1` med TAT: TEC
    1.9754, in-house on the chain's fit 0.0000, on its own fit 2.133 — all 14
    other same-fit stats reproduce). The old “final residual fit-level
    difference” framing is retired.
  - Cases 1 and 3 visually demoted as “closed this campaign — context only,
    no live cells” (strikethrough classification-table rows + visual key +
    per-section banners); case numbering kept stable so cross-references in the
    parity report and TEC-issue docs still resolve.
  - Conforming updates: “Is the remaining work deprecated?” paragraph, Case-5
    classification row, Case 2c cross-reference, one-line answers, date line.
* New evidence-harness scripts under `tests/agent/` (stored-artifact only, no
  re-runs of either pipeline): `case5_fit_equivalence.py`, `case5_whydiverge.py`,
  `case5_ab_chainfit.py`. Outputs: `runs/analysis/tec_chain_sme50_20261029/comparison/case5/`
  (`case5_fit_equivalence.csv`, `case5_whydiverge.txt`, `case5_ab_chainfit.txt`).
* Cleanup: `runs/analysis/tec_chain_sme50_20261029/comparison/` organized into subfolders —
  the 15 per-statistic figures `sme50_relerror_<Stat>.png` moved to
  `comparison/figures/` (and `inhouse/relerror_report.py` now writes figures there by
  default; its CSV outputs stay in `comparison/`) and the three Case-5 A/B outputs
  moved to `comparison/case5/` (`case5_fit_equivalence.py` writes there, creating the
  folder if needed). All doc/citation paths updated to match.
* Production-readiness consequence: after this decomposition the only open
  engineering item in the SME-50 batch is the `441808642 p1` med-page replay;
  the rest is SME policy (2a clause, 2b gate, 4a tie-break) plus the documented
  TEC defects (reported, not ported).

## 2026‑11‑02

### New: case-level digest of the SME-50 in-house vs TEC discrepancies

* `inhouse/docs/iterations/sme50_discrepancy_cases.md`: short case-level digest
  classifying every in-house vs TEC difference in the official 50-row batch into
  six cases, each with a plain explanation, 1–2 verified TCE examples, and a
  disposition: (1) RNG-stream/basin choice — was our port bug, fixed and
  bit-verified (closed); (2) documented TEC defects — clause, gate, stale-state
  (reported, not ported; SME disposition pending); (3) our port gaps found and
  fixed this campaign — DMM sign, midti constants, TAT anchor (closed, 50/50
  re-verified); (4) undecided policy — sec/ter/pos tie-break, one-sided gating,
  clause choice, gate policy (SME decision-gated); (5) fit-level residuals on
  well-posed targets (the genuinely open work; per-row A/B replay is next);
  (6) >1% relative but passing the comparator's |d| ≤ 0.05 absolute leg
  (convention; parity holds). The two relative-error denominator conventions
  (on-TEC vs on-max) and the comparator's absolute leg are made explicit
  throughout.
* Headline: official tally 23/50 full parity; 179 official diff cells, 100%
  attributed (zero unexplained); the 267-cell ">1% relative" census = 178
  official failures + 89 absolute-leg passes. Nothing is deprecated: every cell
  recomputes from stored inputs; only the Case 2c stale-state cells carry an
  unreliable (TEC-side) published value, which is annotated rather than matched.

### Relerror figures: text legend replaced by color-rectangle legend (user feedback)

* `inhouse/relerror_report.py`: the prose bar-color legend line under the
  title is replaced by a proper matplotlib legend of colored rectangles
  (patches): green \u2264 1 %, amber \u2264 10 %, red > 10 %, plus a blue
  "absolute panels (no gate)" entry for the single-color absolute-error
  panels. All 15 SME-50 figures regenerated.
### Relerror figures: bar-color legend under the title

* `inhouse/relerror_report.py`: each per-stat figure now states below the
  title what the bar colors mean — relative-% panels: green = |rel| ≤ 1 %,
  amber = |rel| ≤ 10 %, red = |rel| > 10 %; absolute-error panels carry no
  gate (single color). All 15 SME-50 figures regenerated.
### Relerror figures: y-axis label renamed to ``SPOC TCE Count``

* `inhouse/relerror_report.py`: the histogram panels' y-axis label is now
  ``SPOC TCE Count`` (was ``cells``); all 15 SME-50 figures regenerated.
### Reworked the relerror figures: one figure per statistic (user feedback)

* `inhouse/relerror_report.py` — the single 15x2 combined panel figure is
  replaced by **one figure per statistic** (`sme50_relerror_<Stat>.png`,
  15 files): at the top, the **mean, std, median, MAD, min and max of the
  relative error** as two monospace blocks (alt on the left, med on the
  right); below, a **2x2 grid** of histogram panels (top row alt, bottom
  row med; left column relative error %, right column absolute error).
* Every panel now carries **x- and y-axis labels**, and the **x-axis is
  zoomed to the range the data actually spans** (data bins + one empty
  neighbor bin of headroom) with the **bin-edge values as tick labels**;
  bars keep their count labels and magnitude color-coding (green <=1%,
  amber <=10%, red beyond, on the % panels).
* Verified on the SME-50 outputs: all 15 figures regenerate cleanly and the
  blocks agree with the families CSV (e.g. Pri alt min -11.33% in the
  red (-20,-10] bin; Odd-Evn four -100% cells in the (-inf,-50] bin;
  DMM alt/med near-exact with only the expected 160618495 outlier).
### Committed the user's AGENTS.md doc-name update

* The one-line `inhouse/docs/` entry now points at
  `inhouse/docs/inhouse_page_wrapper.md` (the wrapper doc's post-rename
  name, consistent with the `wrapper-rename-inhouse` change).
### Per-cell relative-error table + per-stat histograms for the SME-50 run

* New `inhouse/relerror_report.py`: joins the official SME-50 comparison
  tables (`inhouse_50_stats.csv` vs `tec_stats_50.csv`, key (tic, planet))
  and, for every TCE x branch x statistic (1500 cells), gives the absolute
  deviation and the **relative error normalized on the TEC output** — as a
  fraction (`rel_err`) and as a percentage (`rel_err_pct`) — with per-cell
  flags (`ok` / `both_zero` / `denom_zero` (TEC=0, rel undefined) / `no_tec`
  (the 3 gate rows) / `no_ih`) and 1%/5% gate columns.
* Per-statistic (branch x stat, 30 families) summary: median/p90/max |rel|,
  the worst cell, within-1%/5% shares — and **histograms of both the
  normalized (fixed log-scale % bins) and the un-normalized (per-family
  quantile bins) deviations**.
* Outputs (git-ignored `runs/`, with the standard `#` provenance blocks):
  `runs/analysis/tec_chain_sme50_20261029/comparison/sme50_relerror_cells.csv`,
  `sme50_relerror_families.csv`, `sme50_relerror_hist.csv`, and the panel
  figure `sme50_relerror_hist.png` (15 stats x {relative %, absolute}).
* Verified: 1500 cells — flags ok 1354 / both_zero 55 / denom_zero 1 /
  no_tec 90; 81.1% of rel-defined cells within 1%, 92.6% within 5%; spot
  checks reproduce the parity-report values (427240420 alt_pri +2.88%,
  441808642 med_dmm TEC-zero, the four in-house-0 Odd-Evn stale-state cells
  at -100%, 427240420/286380389 TAT both zero) and `rel_err` recomputes
  from tec/ih with 0 mismatches.
* Reusable for future batches via `--inhouse/--tec/--outdir/--stem`
  (e.g. the upcoming S1-S98 benchmark).
### Built the S1-S98 2-min stratified benchmark sample (builder + first sample)

* New `inhouse/build_bench_sample.py` — stratified sampler over the full SPOC
  2-min TCE catalog (S1-S98, 309,911 TCEs / 64,396 targets): period bins,
  run structure (single vs multi + span bins), TESS mag bins, TCEs-per-target
  bins, and SG1 photometric disposition (verbatim labels + `unlabeled`).
  Deterministic per cell via `(seed, cell-id)`; cell budgets allocated
  proportionally with floor + cap; inside a cell, 1-row floors guarantee the
  rare classes (each labeled disposition present, single-TCE targets,
  >=30-TCE targets) with a uniform general-population fill.
* Emitted `data/bench_sample_{run,meta,report}_20261102.{csv,md}` (data/ is
  git-ignored like the other batch inputs): the run file is plain
  `uid,target_id,sector_run,mode` — matching the official SME-50 input
  exactly (the wrapper's `parse_csv` rejects comment lines, so the run file
  has no `#` block while the meta CSV carries the full `#` provenance block);
  the markdown report records the catalog sha256, per-cell allocation, and
  catalog-vs-sample coverage with fractions. First sample: **600 rows /
  522 targets**, all 5 multiplicity bins present (single-TCE class: 115
  rows), 31/39 labeled dispositions covered (the 8 absent are the 1-6-row
  ultra-rare labels, lost in the seeded per-cell floor subset — budget
  trade-off documented in the report).
* `pyproject.toml`: declared `pandas` as a direct dependency (the new script
  imports it); removed two stray ad-hoc additions (`pip`, `ipykernel`) that
  no code imports; re-locked and re-synced (venv pruned accordingly).
* `production_readiness_plan.md` facts corrected to match the final
  implementation (sample artifacts live under the git-ignored `data/`; the
  run file is the plain 4-column wrapper contract).
### Added the production-readiness plan for the in-house modshift engine

* New planning doc `inhouse/docs/iterations/production_readiness_plan.md`:
  the case for replacing the TEC chain's modshift stage in production.
  Records the established baseline (SME-50 head-to-head: 23/50 full parity,
  all 269 residual cells root-caused into known classes; the three in-house
  fixes verified on full re-runs; ~128x median speedup; the four documented
  TEC-side issues), then the gaps the production case must fill (population
  coverage, EB-like incidence, open SME decisions, run-length diversity,
  drift control).
* Defines the benchmark under construction: a stratified S1-S98 2-min TCE
  sample (period, TCEs-per-target, run structure, TESS mag, SG1
  photometric disposition), rule-of-three sizing, identical-input dual runs
  (in-house wrapper vs `code/tec_chain_wrapper.py`), and the comparator
  extension that auto-classifies every divergent cell (tie-break, clause,
  gate/superset, stale-state, one-sided, UNCLASSIFIED) — the acceptance
  criterion is 0 unclassified cells, not raw diff count.
* Draft acceptance gates G1-G8 and Phase 0-4 sequencing (SME decisions ->
  2-min benchmark -> FFI -> newer/longer runs -> shadow run + cutover),
  plus the go/no-go criteria.
* `inhouse/docs/README.md` index: the plan doc is now listed under
  `iterations/`. Docs-only change; no code touched.
### Renamed the in-house page wrapper: `tec_page_wrapper.py` → `inhouse_page_wrapper.py`

* `git mv` of the script and its doc (rename detection, history preserved):
  `inhouse/tec_page_wrapper.py` → `inhouse/inhouse_page_wrapper.py`,
  `inhouse/docs/tec_page_wrapper.md` →
  `inhouse/docs/inhouse_page_wrapper.md`. The module docstring / usage
  examples and the doc's H1 / "which wrapper" table / usage sections now use
  the new name.
* New **compatibility shim** `inhouse/tec_page_wrapper.py`: re-exports
  `TceRow`, `parse_csv`, `resolve_seed_xml` from `inhouse_page_wrapper`
  (same objects) so read-only `code/tec_chain_wrapper.py`
  (`from tec_page_wrapper import …`, L79) keeps importing unchanged.
* Rewired 33 references across 13 files: in-house docs, in-house code
  docstrings (`modshift_tess.py`, `modshift_stats_csv.py`,
  `tec_products.py`), the runbook pairing section (rewritten: rename
  history + shim explained), the `docs/README.md` index,
  `scripts/setup_env.sh`, and the `tests/agent` imports
  (`test_sector_resolution.py`, `stage_products.py`).
* `AGENTS.md` (user-managed) keeps its docs-name edit uncommitted in the
  working tree — it was not part of this commit.
* Verified: `py_compile` 4/4; the TEC-side import pattern through the shim
  resolves with object identity; **`code/tec_chain_wrapper.py` imports
  unchanged** and exposes the contract names; dry-run smoke (2 rows of the
  official 50-row input) passes on the new entry point. `code/` and `doc/`
  untouched.
### Corrected the in-house bullet in the SME-50 parity report to name the official pass

* Determined from repo evidence (CHANGELOG timeline + artifact timestamps +
  the timing-CSV rebuild entry) that the **official in-house pass is the
  2026‑11‑02 round** (`workdir_midtifix` batch): 44 ok jobs in the batch log
  (Nov 1 23:53–23:55), 6 same-pass timeout completions (Nov 2 00:21–00:24),
  `summary.json` Nov 2 00:24, official comparator output Nov 2 00:30
  (269 diffs, 23/50 full parity). The two 2026‑10‑31 in-house passes (after
  the §4 fit fix; pre-/post-DMM-sign-fix) were intermediate rounds — the
  2026‑11‑02 timing-CSV entry explicitly drops their timing columns ("ad-hoc
  `inhouse_s_run1`/`inhouse_s_run2` (two 2026‑10‑31 passes, pre/post DMM
  fix) … dropped"), and their comparison snapshots survive as
  `*_pre20261102.*`.
* The parity report's "How each engine was run" **In-house** bullet still
  attributed the run to the 2026‑10‑31 re-run (workdir
  `/tmp/opencode/sme_batch/workdir`); it now names the 2026‑11‑02 round as
  the official pass (50/50 = 44 ok + 6 pending-log completions), marks the
  10‑31 re-runs as intermediate rounds, and points at the durable location
  `runs/analysis/tec_chain_sme50_20261029/inhouse/`.
* The §9 reproduction recipe was left as-is: its `--workdir` is a fresh
  output directory for a re-run, which it legitimately is.
### Fixed the TEC driver name in the SME-50 parity report

* `iterations/sme50_modshift_parity_report.md`, "How each engine was run",
  mis-named the TEC engine's driver as `inhouse/tec_page_wrapper.py` (the
  in-house page-only wrapper). The TEC chain was driven by
  `code/tec_chain_wrapper.py` — the reference chain wrapper (its per-step
  `wall_s` in `runs/analysis/tec_chain_sme50_20261029/tec/summary.json` is the TEC
  timing source). Bullet corrected, and it now points at the durable job
  dirs / summaries location (`runs/analysis/tec_chain_sme50_20261029/tec/`) after
  the 2026‑11‑02 reorg.
* The **In-house** bullet was left untouched (its `inhouse/tec_page_wrapper.py`
  reference is correct; a separate date/workdir imprecision there was
  flagged to the user for decision, not changed).
### Added `inhouse/docs/running_inhouse_pipeline.md` — the in-house pipeline runbook

* A dedicated how-to (mirroring the style of `running_tec_pipeline.md`) for
  running the **in-house** modshift pipeline:
  - inputs — TCE CSV contract, SPOC products (user dirs → MAST cache → live
    MAST; mode/family rules), environment (`scripts/setup_env.sh`, uv/`.venv`);
  - steps — seed XML → sectors → per-sector FITS → both-branch engine
    (conditioning, `trpz_fit`, page + stats);
  - running — dry-run, batch command, key options, exit codes, and the
    official-pass timeout/pending-retry pattern (rows hitting
    `--timeout-s` are re-run in the same pass and their completion times
    are the ones used);
  - outputs — per-job folder layout, `summary.json`,
    `modshift_stats.csv`, the multi-launch batch re-emitter
    (`inhouse/batch_stats_csv.py`), and the official run-dir layout
    (`runs/analysis/tec_chain_sme50_20261029/inhouse/`);
  - performance headline (median **7.3 s** in-house vs **1529 s** TEC core,
    ~**128×**; per-row: `comparison/sme50_time_comparison.csv`);
  - known-devations pointer (23/50 full parity; confirmed TEC defects in
    `tec_issues/` are reported, never ported).
* `tec_page_wrapper.md` gained a top-of-file pointer to the runbook (it
  remains the wrapper's detailed CLI reference); `README.md` index updated —
  the top level now lists the **two pipeline how-tos side by side**.
* Naming note (no rename performed): `inhouse/tec_page_wrapper.py` keeps
  its name because the pairing is structural — read-only
  `code/tec_chain_wrapper.py` imports `TceRow` / `parse_csv` /
  `resolve_seed_xml` from it. The runbook, the wrapper doc's "Which
  wrapper runs what?" table, and the index now state the pairing
  explicitly so the name is no longer confusing.
* Verified: every path cited in the new doc resolves on disk.
### Moved the TEC-pipeline issue docs out of `iterations/` into `inhouse/docs/tec_issues/`

* Rationale: `iterations/` is our engine's worklog — the TEC-pipeline issue
  docs are about the ground-truth TEC code, which we are *not* iterating on.
* `git mv`'d 5 docs (history preserved) from `inhouse/docs/iterations/` to
  `inhouse/docs/tec_issues/`: `tec_modshift_gate_bug.md`,
  `tec_tat_oob_bug.md`, `tec_modshift_secplus_clause_bug.md` (confirmed
  defects), `tec_issues_summary_report.md` (consolidated SME handoff),
  `tec_pipeline_issues.md` (TEC pipeline issues catalogue).
* `iterations/` now holds only our worklog: the SME-50 parity report,
  `comparison_TIC64214215.md`, `decision_inhouse_vs_tec.md`,
  `reproduce_evidence.md`, `speed_inhouse_vs_tec.md`, and
  `tat_p2_258827113.md` (per-TCE case study).
* Rewired 28 cross-references (13 files in `inhouse/docs/`,
  `tests/agent/`) plus 5 bare-filename citations expanded to full
  `inhouse/docs/tec_issues/…` paths; `README.md` index updated to describe
  the three-level layout.
* Verified: every `inhouse/docs/…` citation in the live tree resolves; no
  ambiguous `docs/<name>.md` short forms remain.
### Repointed `tests/agent/` data paths at the archived October run batches (`runs/archive/…`)

* A full audit of `tests/agent/` found **44 stale references** across 20
  files pointing at October run batches that the 2026‑11‑02 cleanup moved
  under `runs/archive/` (`inhouse_15tce_2026-10-16/-10-23/-10-25/
  -10-25_ticksfix/-10-26_framefix/-10-26_seedfix`,
  `tec_chain_15tce_2026-10-16`, `tec_chain_15tce_seeded_2026-10-26`,
  `tec_chain_s14_86_strata_2026-10-27`, `tecref_10-16-2026`).
* Rewrote all 44 in both forms — string (`runs/<dir>`) and
  `os.path.join(REPO, "runs", "<dir>")` (incl. one f-string variant) — so
  the historical probe scripts are re-runnable against the archived data.
* Deliberately **un**changed: the `DEST = …/runs/tec_chain_15tce_2026-10-23`
  write targets in `tec_ref_1023_assemble.py` / `tec_ref_1023_finalize.py`
  (and the two README lines documenting them) — a re-run should create a
  fresh output dir, not write into the archive.
* Excluded false positive: `sector_runs/multi-sector/…` is a SPOC product
  path under `spoc_2min/dv/xml_files/`, not a `runs/` directory.
* Verified: `py_compile` 19/19 OK; every input path resolves under
  `runs/archive/` (incl. all seven cited job subdirs); the only
  non-resolving refs are the intended write targets. Refs to the current
  official run `runs/analysis/tec_chain_sme50_20261029` (5 scripts) were already
  correct and are untouched.
### Restructured `inhouse/docs/`: how-to + reference docs at top level, worklog under `iterations/`

* Moved 11 iteration/worklog docs into `inhouse/docs/iterations/` via
  `git mv` (history preserved): `comparison_TIC64214215.md`,
  `decision_inhouse_vs_tec.md`, `reproduce_evidence.md`,
  `sme50_modshift_parity_report.md`, `speed_inhouse_vs_tec.md`,
  `tat_p2_258827113.md`, `tec_issues_summary_report.md`,
  `tec_modshift_gate_bug.md`, `tec_modshift_secplus_clause_bug.md`,
  `tec_pipeline_issues.md`, `tec_tat_oob_bug.md`.
* `inhouse/docs/` top level now holds the pipeline how-tos
  (`running_tec_pipeline.md` — TEC pipeline; `tec_page_wrapper.md` — in-house
  page wrapper), the stable reference docs (`modshift_page.md` — page spec,
  `stat_tests.md` — the 15 statistics), and a new `README.md` index.
* Rewired 53 cross-references to the moved docs across 17 live files
  (`inhouse/docs/*.md`, `inhouse/modshift_page.py`, `tests/agent/`) plus 3
  bare-filename citations expanded to full paths. Verified: zero stale
  `inhouse/docs/<moved>.md` forms remain outside the moved files, and every
  `inhouse/docs/…` citation in the live tree resolves on disk. Historical
  `CHANGELOG.md` entries intentionally keep their old paths.
### Fixed 16 `runs/…` evidence citations in `inhouse/docs/` to point at `runs/archive/…`

* The 2026‑11‑02 run‑directory cleanup moved the October run batches
  (`inhouse_15tce_2026-10-16`, `inhouse_15tce_2026-10-25_ticksfix`,
  `inhouse_15tce_2026-10-26_framefix`, `tecref_10-16-2026`,
  `tec_chain_15tce_2026-10-16`, `tec_chain_15tce_2026-10-23`,
  `tec_chain_15tce_seeded_2026-10-26`,
  `tec_chain_s14_86_strata_2026-10-27`) under `runs/archive/`.
* Rewrote 16 citations across six
  docs (`modshift_page.md`, `tec_page_wrapper.md`, `speed_inhouse_vs_tec.md`,
  `tec_pipeline_issues.md`, `decision_inhouse_vs_tec.md`,
  `tat_p2_258827113.md`) — a mechanical path rewrite only; no content or
  claim changes.
* Verified: every `runs/…` token cited in `inhouse/docs/` now resolves on
  disk (the single non-resolving token is the intentional `<date>` template
  placeholder in `reproduce_evidence.md`'s repro recipe).
### uv dependency audit: declared what the codebase uses, pruned venv to the lock

* AST-level import sweep of `inhouse/`, `tests/`, `scripts/`, and `code/`
  (TEC pipeline) established the actual third-party surface:
  `numpy`, `scipy`, `matplotlib`, `astropy`, `astroquery`, `lightkurve`,
  `h5py`, `statsmodels`, `spectrum` (TEC: `code/fluxts_conditioning.py`),
  `pyyaml` (`inhouse/config.py`), `requests` (`inhouse/tec_products.py`),
  and `pytest` (`tests/agent/test_engine_parity.py`).  (`httplib` /
  `urllib2` / `urlparse` imports are Py2-era TEC legacy, not py3 packages.)
* `pyproject.toml` now declares **exactly** the used runtime deps: added
  `pyyaml>=6.0.3` and `requests>=2.34.2` via `uv add` (both previously
  reached the venv only transitively via lightkurve/astroquery); all
  previously declared deps were confirmed in use (none removed).
* New `[dependency-groups] dev = ["pytest>=9.2.0"]` via
  `uv add --group dev pytest` — test tooling is now declared, not ad-hoc.
* `uv sync` aligned `.venv` with `uv.lock` (90 packages): removed the 14
  ad-hoc packages not used by the codebase (autopep8, batman, boto3,
  s3transfer, pypdf, stevedore, virtualenv / virtualenv-clone /
  virtualenvwrapper, distlib, python-discovery, pycodestyle, pip),
  downgraded `botocore` 1.43.121 -> 1.43.106 (lock version), and re-pinned
  `pytest` 9.1.1 -> 9.2.0 (lock version).
* Verified: `uv lock --check` (lock matches pyproject) and
  `uv sync --check` ("Would make no changes") both pass; import smoke test
  OK for all 11 runtime packages + pytest, the in-house entry points
  (`config`, `dvt_fluxes`, `modshift_page`, `tec_products`,
  `batch_stats_csv`), and the TEC-side `spectrum` consumer
  (`code/fluxts_conditioning.py`).

### Comparison-CSV headers, codebase-relative paths, builders into the in-house code tree

* Per SME request, every CSV in `runs/analysis/tec_chain_sme50_20261029/comparison/` now
  carries a `#` comment header stating what the file is, which script
  generated it, the exact command to regenerate it, and a description of
  every column; all paths inside the CSVs are now relative to the codebase
  root (`pages_index_50.csv` previously held absolute paths).
* The CSV builders were moved out of `tests/agent/` into the project code
  tree (`inhouse/`; `code/` stays read-only TEC code per the new guardrail):
  - `tests/agent/tec_stats_table.py` -> `inhouse/tec_stats_table.py`
  - `tests/agent/inhouse_batch_stats_csv.py` -> `inhouse/batch_stats_csv.py`
    (renamed; the redundant `inhouse_` prefix drops inside `inhouse/`)
  - `tests/agent/sme50_row_metadata.py` -> `inhouse/sme50_row_metadata.py`
  - `tests/agent/sme50_residual_rootcause.py` -> `inhouse/sme50_residual_rootcause.py`
  - `tests/agent/sme50_time_comparison.py` -> `inhouse/sme50_time_comparison.py`
  - new `inhouse/modshift_pages_index.py` (replaces the ad-hoc script that
    built `pages_index_50.csv`)
* `inhouse/modshift_stats_csv.py`: `build_header`/`write_stats_csv` gained an
  optional `extra_header` parameter so the in-house batch stats CSV records
  its batch driver + regenerate command in the header.
* All six comparison CSVs were regenerated with the moved builders and
  verified against backups:
  - data rows byte-identical for `tec_stats_50.csv`, `inhouse_50_stats.csv`,
    and for `pages_index_50.csv` after stripping the old absolute prefix;
  - `sme50_metadata.csv`: `jobdir` column now correctly under `tec/` (post-reorg);
  - `sme50_time_comparison.csv`: ~16 per-sector/speedup cells differ at the
    2nd decimal because the official file had been built with a mid-session
    draft (1-dp intermediate core); the committed script rounds to 2 dp, so
    the regenerated file now matches the committed code;
  - `sme50_residual_rootcause.csv` was **stale** relative to the official
    comparison (25 rows / pre-final stat lists); it is now exactly the 24
    official DIFF rows with identical stat lists and categories, consistent
    with the parity report.
* Comparator re-run on the final CSVs reproduces `sme50_full_comparison.txt`
  byte-for-byte.
* The three in-house driver logs (`workdir_midtifix_{batch,pending1,pending5}.log`)
  were persisted under `runs/analysis/tec_chain_sme50_20261029/inhouse/` so the
  time-comparison provenance no longer points at `/tmp`; the run-dir README
  and the time-CSV header provenance blocks were updated to match.
* Doc references updated (live ones only; historical commit narratives left
  intact): `inhouse/docs/sme50_modshift_parity_report.md` (comparison harness,
  tables+comparison recipe, diagnostics list, snapshot pointer),
  `inhouse/docs/tec_issues_summary_report.md` (Reproduce line),
  `inhouse/docs/reproduce_evidence.md` (artifacts bullet).

### `comparison/` slimmed to final deliverables — pre-fix snapshots archived

* On SME request, the 7 pre-fix round-trip snapshots of the SME-50 batch (`inhouse_50_stats_{prefitfix,predmmfix,pre20261102}.csv`, `sme50_full_comparison_{prefitfix,predmmfix,pre20261102}.txt`, `tec_stats_50_prefitfix.csv` — the latter byte-identical to the final `tec_stats_50.csv`) were moved (not deleted) to `runs/archive/sme50_20261029_pre_snapshots/`, with a README explaining each.
* `runs/analysis/tec_chain_sme50_20261029/comparison/` now holds exactly 7 files: the two per-pipeline stats CSVs (`tec_stats_50.csv`, `inhouse_50_stats.csv`), `sme50_full_comparison.txt` (official tally), `sme50_time_comparison.csv`, `pages_index_50.csv`, `sme50_metadata.csv`, `sme50_residual_rootcause.csv`.
* `inhouse/docs/sme50_modshift_parity_report.md`: the two snapshot path references updated to the archive location.
### `runs/analysis/tec_chain_sme50_20261029/` reorganized — one directory per pipeline

* Per SME request, pipeline results are no longer mixed at the run-dir top level: **`tec/`** now holds the 51 TEC chain job dirs plus the three wrapper summaries (`summary.json`, `summary_230013820_p2.json`, `summary_63126950_p3_retry.json`); **`inhouse/`** holds the 45 in-house job dirs (copied from the volatile `/tmp/opencode` workdir; alt/med PDFs, `.stats.json`, config, timing, logs) plus the in-house batch `summary.json`.
* `comparison/` stays cross-pipeline (both stats CSVs, full comparison, time comparison, `pages_index_50.csv`, aux + `*_pre*` snapshots). The interim `pages_inhouse/` copy was verified redundant and folded into `inhouse/`, then removed; `pages_index_50.csv` re-pointed at the new `tec/…` / `inhouse/…` paths.
* New `runs/analysis/tec_chain_sme50_20261029/README.md` documents the layout (incl. that `230013820_p2` is the published row and the three summary JSONs' roles).
* References updated: `tests/agent/fit_basin_diff.py`, `tests/agent/secband_clause_probe_219777401.py`, `tests/agent/sme50_time_comparison.py`, `tests/agent/ab_basin_diag.py`, and the provenance line in `sme50_time_comparison.csv`.
### `runs/` cleaned up — superseded batch evidence moved to `runs/archive/`

* On SME request, all 19 pre-SME-50 batch folders in `runs/` (10‑16 … 10‑27 15‑TCE comparison pairs, TEC reference/batch runs, run inputs, SME layout check, strata/ext chains, anchor probes; ~290 MB total) were **moved** (not deleted, same-filesystem `mv`) to `runs/archive/`, with a `runs/archive/README.md` explaining each folder. `runs/` now holds only the current analysis, `tec_chain_sme50_20261029/` (5.0 GB), plus `archive/`.
* Consequence: `runs/<name>/…` paths cited in older docs/scripts now resolve under `runs/archive/<name>/`; quoted numbers are frozen conclusions and unaffected.
### Time-comparison CSV: single run per pipeline + documented column header

* `runs/analysis/tec_chain_sme50_20261029/comparison/sme50_time_comparison.csv` rebuilt per SME request: **one run per pipeline** per (TIC, planet) row. `inhouse_s` is now the single official 2026-11-02 pass (44 ok rows of `/tmp/opencode/sme_batch/workdir_midtifix_batch.log` + the 6 same-pass timeout completions from `workdir_midtifix_pending1/5.log`). The ad-hoc `inhouse_s_run1`/`inhouse_s_run2` (two 2026-10-31 passes, pre/post DMM fix) and the undefined `inhouse_s_perf`/`speedup_core_perf` columns are dropped; `speedup_core` and `inhouse_s_per_sector` recomputed. A `#`-comment header now documents every column (style-matched to `inhouse_50_stats.csv`).
* `tests/agent/sme50_time_comparison.py` now writes the same documented comment header on regeneration.
* New artifact: `runs/analysis/tec_chain_sme50_20261029/comparison/pages_index_50.csv` (one row per TCE: TEC alt/med + in-house alt/med page paths; all 50 existing pages verified) and durable in-house page copies under `runs/analysis/tec_chain_sme50_20261029/pages_inhouse/` (copied out of volatile `/tmp/opencode`); 3 vetted-out rows have in-house pages only (`24059530`, `89281405`, `428735978`).
### Summary report of the TEC‑side issues that block full parity (for SME handoff)

* Consolidates, in plain terms with line‑cited code, all four confirmed TEC‑side
  defects plus the under‑specified sec/ter/pos ordering: gate scan/mirror
  (`code/modshift.cpp` L196‑L222), TAT out‑bounds term (L46, L692, L716‑L717),
  `+period` clause tautology (L789/L803/L818/L834), OE stale state (L568, L422,
  L461), label tie‑breaks (L756/L790/L804) — each with 1–2 measured TCE examples
  (`347538174`, `38680052`, `427240420`, `251878904`, `137205922 p1`, `219777401 p1`,
  `289451806`), reproduction‑script references, and the SME‑50 impact table
  (269 = 90 gate + 17 clause + 7 stale + ordering/fit‑level class).
* New: `inhouse/docs/tec_issues_summary_report.md`. Companion per‑issue docs
  unchanged (`tec_modshift_gate_bug.md`, `tec_tat_oob_bug.md`,
  `tec_modshift_secplus_clause_bug.md`, SME parity report §§5.3/6.2 for OE).

### `427240420` flag‑ship residual resolved — two in‑house deviations fixed, full‑batch re‑verified

* **Root cause (data‑verified end‑to‑end).** `427240420` p1 fit the same basin
  on both engines (117 382 / 118 376 ppm plateau, To ≈ 1738.72888 to ≈4e‑6 d) but
  the stats differed by up to 49 % (Pri 1386.66 vs 927.09 alt). The gap
  decomposed into in‑house deviations from what the C++ tool actually consumed:
  1. **midti anchor bookkeeping** — `code/modshift.cpp` L636‑650 *compacts* the
     pre‑rejection anchor index; the in‑house `_do_shift` re‑ran argmin over the
     kept array. On this multi‑dip page the anchor point itself is
     outlier‑rejected, so the two rules land on *different transits*
     (t=1761.659, model 51 391 ppm, vs t=3566.561, model 75 763 ppm); scales and
     kept sets are identical (s1 0.999988, 2485 rejected, s2 1.025568).
  2. **stats‑stage constants** — the chain invokes the C++ binary with
     period/epoch formatted by Python `{:f}` (6 decimals; `teccode/
     modshift_test.py` L528‑529): **0.694208 / 1738.728885** (epoch = fitted
     To); in‑house phased at full precision.
  3. the `tstart/tend` gate class (C++ stride‑2 scan + mirror) — the
     *already‑reported* TEC gate defect (`inhouse/docs/tec_modshift_gate_bug.md`),
     dispositioned **not ported**.
  A C++‑faithful replay at the true syscall constants reproduces the published
  **927.0887 / depsig 56.8493 ppm exactly**; in‑house at the same constants with
  the min/max gate gives 953.81 (2.8 %), which is the entire residual.
* **Fixes** (both in `inhouse/modshift_page.py`): (1) `_do_shift` now compacts
  the midti index exactly as C++ L636‑650; (2) `make_modshift_page` truncates
  period/epoch to 6 decimals before the stats stage (fits keep full precision,
  as in the chain). The TAT zero‑side cells (`427240420` alt/med,
  `286380389` alt) are now in parity (in‑house 0.0 == TEC 0.0) as the direct
  consequence of (1).
* **Official 50‑row re‑run (50/50 jobs; comparator on `tec_stats_50.csv`):**
  `RESULT: FAIL (269, 0 missing)` — was 273. Full parity **21 → 23/50**
  (none lost; gained `160618495 p1`, `230013820 p2`); stat‑level diffs
  **183 → 179**; `427240420` **20 → 15 diffs**, Pri 49 % → 2.8 % (alt) / 1.4 %
  (med) — now inside the reported gate class. Four near‑tolerance/multi‑dip rows
  (`3462120`, `149235282`, `158387021`, `417663178`) shifted ±1–5 diffs within
  their already‑documented classes (gate placement / tie‑break).
* **Docs:** SME parity report updated (§1 exec summary, §3 tally + frequency +
  23‑row parity list, §5.2(a) mechanism corrected to verified compaction
  mechanism, §6.1 residual list + mechanism table, §6.4, §7); gate‑bug report
  gains Evidence C (`427240420` quantified). New provenance script:
  `tests/agent/s1_flux_parity_427240420.py` (A/B engine runs + C++‑faithful
  replay of modshift.cpp main + DO_SHIFT on the published tess arrays).
* **Artifacts:** `runs/analysis/tec_chain_sme50_20261029/comparison/` — canonical
  `inhouse_50_stats.csv` / `sme50_full_comparison.txt` are now the
  2026‑11‑02 round; the previous round kept as `*_pre20261102.*`; batch
  workdir `/tmp/opencode/sme_batch/workdir_midtifix/` (50 job dirs, 100 pages).

### `+period` secondary‑band clause — new candidate TEC defect quantified (disposition pending)

* **Mechanism (C++ source, `code/modshift.cpp` L789/L803/L818/L834).** The
  `+period` clause of the *secondary* band in all four ter/pos/pool scans is
  written `(<A+P || >B)+period` — a C operator‑precedence tautology:
  `(bool)+period` is always nonzero, so the `+period` copy of the secondary
  band is never excluded. C++ therefore effectively excludes only the base
  and `−period` copies; the in‑house engine (intentionally) implements the
  *intended* three‑copy exclusion (`inhouse/modshift_page.py` L422‑424 /
  L519‑524, already annotated).
* **Quantified (SME‑50 batch).** Signature screen over all residual rows
  (`tests/agent/secband_plus_copy_sweep.py`), then A/B replay of the
  C++‑faithful `DO_SHIFT` on the chain‑published tess arrays, varying only the
  secondary‑band copy set (`tests/agent/secband_clause_ab_sweep.py`):
  CXX semantics reproduces TEC and IH semantics reproduces in‑house on
  `219777401 p1` med (≤0.07 %), `137205922 p1` med (≤0.07 %) and `137205922 p1`
  alt (≤0.32 %) — the clause is the **verified carrier of 17 of the 179
  non‑gate residual cells**. `427240420 p1` med keeps the geometry signature
  but is unsigned in the replay (degenerate anchor path) → inconclusive;
  `137205922 p2` is **ruled out** (CXX ≡ IH, clause has no effect there).
* **Reporting (per AGENTS.md: report, do not port ahead of disposition).**
  Candidate‑defect report written in gate‑bug style:
  `inhouse/docs/tec_modshift_secplus_clause_bug.md` (with the suggested
  upstream one‑parenthesis fix); SME report gains §6.5 (mechanism, screen
  table, Evidence A/B, cell budget, disposition options). If the SME adopts
  the C++‑actual clause for parity, the in‑house change is a localized edit of
  the four band masks and closes at least the rows `137205922 p1` and
  `219777401 p1` (23 → 25/50 full parity).
* **New provenance scripts:** `tests/agent/secband_clause_probe_219777401.py`
  (single‑row mechanism proof), `tests/agent/secband_clause_ab_sweep.py`
  (A/B replay sweep), `tests/agent/secband_plus_copy_sweep.py` (batch
  signature screen).

## 2026‑11‑01

### Multi‑dip residual mechanism — data‑verified triage recorded in the SME report

* **All 13 EB‑like / multi‑dip cluster rows classified.** Both engines fit the
  same trapezoid model (period TCE‑fixed, `To` ±duration of epoch, one
  depth/duration/shape basin of the single primary), so the residuals are
  near‑degenerate choices, not period interpretation. Measured sub‑classes:
  **label swap of comparable features** (12/13 rows; `219777401` identical to
  3 s.f. with sec/ter phases differing by 0.3–0.4), **primary‑basin choice**
  (`427240420` Pri 33 % — TEC chain `bestphysvals` identical to the TCE seed on
  both pages; `137205922 p2` 91 %; `160618495 p2` 24–60 %; `198384864 p2`
  9–18 %), and **one‑sided gating** (`305160955` med ter, `3462120` med, etc.).
  Verdict (Pri/DMM/existence) unaffected everywhere; reported slot values and
  pairwise‑test signs do differ (`Sec−Ter` flips on `427240420`).
* **Report updates:** §6.1 mechanism table; §5.2(b) and §7 re‑worded to the
  verified mechanism (removed the "single dip vs native multi‑dip structure"
  framing, which the code does not support); §7 next step 2 marked DONE and
  reframed as the remaining **SME decision** — a declared basin‑preference /
  tie‑break policy (fixed seed + stated ordering of comparable features),
  motivated by TEC's own non‑deterministic basin choice (`441808642`:
  published DMM 0.0 vs faithful re‑run 1.0 = in‑house).

### `427240420` basin‑claim correction + seeding closed (correction to the entry above)

* **`427240420` basin claim REFUTED.** The published TEC fit
  (`tess_trpzdfit_0000000427240420_01_1.txt` = 117 382 ppm med /
  `_01_2.txt` = 118 376 ppm alt, epoch ~1738.728) is the **same basin** as the
  in‑house fit (117 382 / 118 376 ppm). The earlier "`bestphysvals` identical
  to the TCE seed (162 368 ppm)" reading came from `*_runstart.pkl`, which
  `pgmcmc_setup` writes **before** fitting (`code/pgmcmc.py` L570
  `pgmcmc_save_state(ioblk, 'runstart')`); there `bestphysvals == origests` by
  construction. Decoding pitfall noted: the `tess_trpzdfit` model column is
  flux − 1, so depth (ppm) = |model min| × 1e6 — an earlier analysis mis‑read
  this (1 − min) as ~1 117 382 "ppm".
* **Consequence:** the `427240420` Pri gap (TEC 927/773 vs in‑house
  1386/1136) is **not basin selection** — it is the DO_SHIFT stats computed
  from the same fit (in‑house `tdepth` 77 699 ppm / `depsig` 56.03 ppm on the
  conditioned flux), plus the documented TEC stale‑state zero (TAT ih 190 vs
  TEC 0) and the `Sec−Ter` sign. `137205922 p2` Pri is actually **in
  agreement** in the official comparison — its "91 %" was a planet↔candidate
  misalign; its real residual is `med_sec` −34 %.
* **Seeding is closed (no lever left):** the published run's `teccode`
  carries `np.random.seed(20261026)` (`modshift_test.py` L428);
  `pgmcmc.py` is byte‑identical `code/` vs `teccode/`; `modshift_test.py`
  differs only in spocvet/modshift paths + 2 numpy≥2 compat fixes. A/B replay
  (`tests/agent/ab_basin_diag.py`) with the chain pkl's own arrays + seed
  reproduces the in‑house basin **bit‑for‑bit** (6 NM starts identical).
* **Report corrected (§6.1 table row, §5.2, §7):** the residual class is
  stats‑input‑flux parity (`tdepth`/`depsig`/conditioning) + the
  `sec/ter/pos` tie‑break (SME decision), not basin preference.

### Performance speedups — conditioning + trapezoid fit stages (parity‑exact)

* **`dvt_fluxes._secnum_for` vectorized** (per‑point `np.unique` loop — 285k
  calls on slow rows — replaced by one vectorized pass): conditioning 2.0–3.5×
  (`219099369` 8.04→2.28 s; `230013820` 5.15→2.59 s; `230088977` 5.25→2.46 s).
* **`trpz_fit` band‑restricted / precomputed** (`_perf_precompute`): kills the
  per‑objective‑call full‑light‑curve scan → fit 1.1–1.3×.
* **Parity proven exact:** `tests/agent/perf_secnum_equiv.py` PASSED
  (element‑wise); `tests/agent/perf_fit_equiv_check.py` — 5 probe rows (incl.
  `427240420`, `441808642`) bit‑identical fits with identical objective call
  counts (3333/3218/4748/5760/6087); full 50‑row re‑run
  (`/tmp/opencode/sme_batch/workdir_perf`): 50/50 OK, statistics CSV
  **zero‑diff** vs the official post‑DMM CSV, comparator still canonical
  `RESULT: FAIL (273 stat diffs, 0 missing rows)`.
* **Wall time (50‑row run):** median per‑row 11.9 → **7.3 s**; max 97.3 →
  **82.0 s** (`230013820 p2`); total 627.1 s; median speedup vs TEC core
  98× → **~128×**. `comparison/sme50_time_comparison.csv` extended with
  `inhouse_s_perf` / `speedup_core_perf`; report time section updated.
* **Page stage deliberately untouched:** the remaining block is the matplotlib
  render of ~285k‑point curves; decimation would change the page — an SME call,
  not a silent change. New per‑row timing harness:
  `tests/agent/perf_slow_row_timing.py`.

### Comparator cosmetic fix + SME report time‑section refresh (two‑run evidence)

* **Comparator TIC header fix.** `tests/agent/compare_inhouse_tec_stats.py`
  printed row headers with `rstrip("0")`, which mangled TICs ending in zero
  (e.g. `0000000003462120` -> `…346212`). Now strips the leading padding only
  (`lstrip("0")`); regenerated comparison on disk — headers only, still 183 diffs.
* **Time comparison refreshed with both full 50‑row runs (10‑30, 10‑31).**
  The two rows that looked inverted on 10‑30 (`305160955` 73  s,
  `380517859` 71.7  s vs TEC core 30.8/40.2  s) finished **8.4  s / 10.0  s** on
  10‑31 with the conditioning stage at ~2.1  s — the earlier “~39  s
  conditioning outlier” attribution is not supported by the clean‑run stage
  data; that inversion was a shared‑node contention / I‑O effect
  (the same contention also drove `160618495 p2` to 1798  s with the alt‑page stage at 1759  s on
  10‑31 vs 36  s on 10‑30, and 230013820 p2 / 230088977 / 298787492 over the 1800 s cap under it; the same rows completed
  28-83 s standalone). Net: in‑house is faster on **all 50 rows** — median
  11.9  s vs TEC core 1529  s, median per‑row speedup ~98× (worst ~4× on the
  two smallest targets, best ~830×). Consistently slow in‑house rows
  (>15  s both runs): `219099369` (~97  s), `230013820 p2` (~82  s),
  `230088977` (~69‑76  s), `160618495 p2` (36  s clean) — all the §6.1
  multi‑dip class; the page/DO‑SHIFT stage is the profiling target.
  `comparison/sme50_time_comparison.csv` now carries `inhouse_s_run1/run2`
  (best‑of‑two in `inhouse_s`); report “Time and resource comparison” section
  + exec summary updated accordingly.

---


## 2026‑10‑31 (evening)

### SME‑50 residual root‑cause round 2: DMM sign fix (in‑house); TAT/OE residual pinned to C++ stale‑state edge defect (report, not ported)
Continuation of the SME‑50 parity campaign. The 29 residual divergent rows
(post‑fit‑basin‑fix) were re‑examined with the production artifacts on the
node:

* **DMM per‑event sign — genuine in‑house deviation, fixed.** `inhouse/
  modshift_page._dmm` appended `abs(scale*fullmoddepth)` per event, while the
  C++ (`modshift.cpp` L316 `indivdepths[nindb] = tmpdob1*results.fullmoddepth`)
  keeps the SIGNED scale × `fabs(model−baseflux)`: an event whose window flux
  is anti‑correlated with the model (negative MODSCALE) contributes a negative
  depth to the C++ mean/median. Where the per‑event scales are all positive
  both engines agree (e.g. `427240420`: both 0.8626422738); where they are
  not, the `abs` silently changes the ratio (`3462120`: in‑house 1.22794 vs
  the C++ 0.9300325468 — reproduced by running the production binary on the
  same `tess_trpzdfit` file). Fix: `fullmd = abs(geom["fullmoddepth"])`
  (C++ L234 uses `fabs` on the model depth) and `depths.append(s*fullmd)`
  (signed scale). Verified on‑file: `3462120` alt/med → 0.9300326/0.8310170
  (TEC 0.930033/0.831017), `427240420` unchanged (0.8626423/0.8631642).
  Full 50‑row in‑house re‑run + re‑tally: DMM diffs **25 → 2** (both survivors on §6.1 EB‑cluster rows: `160618495 p2` med 0.640 vs 0.910, and the TEC‑degenerate `441808642` med 1 vs 0); total stat‑level diffs **206 → 183**; full parity **18 → 21 rows** (recovered `187685079 p1`, `198384864 p3`, `298783705 p1`); residual rows **29 → 26**; regression scan of the stats CSV confirmed only the 30 `*_dmm` cells moved (plus the legitimate `417663178` `DMM-MED` flag flip at med DMM crossing the gate). Ops note: three heavy rows (`230013820 p2`, `230088977 p1`, `298787492 p1`) temporarily hit the 1800 s per‑job cap during the contended batch re‑run and completed in 27–83 s when re‑run in isolation (run contention, not an engine regression; outputs re–validated by the stats sweep).
* **TAT and OE residuals — C++ stale‑state edge defect, documented (not
  ported).** With a debug‑instrumented local build of the production
  `modshift.cpp` (no engine changes; prints only) on the batch files:
  * `427240420` p1 TAT: C++ TAT‑left `tdepth=0` (right −0.0509) → guard
    `leftdepth!=0 && rightdepth!=0` → `siglr=0`, while the left half
    legitimately contains a full ingress limb (in‑house fits −72.9 ppm / σ
    72.4 ppm on the same file; C++ left depsig = 7.24e‑5 = the same fit, so
    the depth‑0 comes from `results.tdepth = data[midti].model` (L667) using
    the PRE‑outlier‑rejection `midti` after the data array was compacted
    (`ndat=m`, L650): for the left half (midti = array tail) any rejection
    shifts that slot out of range — a stale/OOB read. In‑house recomputes
    `midti` after rejection (well‑posed) → TAT 190 vs TEC 0 is the defect,
    not the port.
  * `289451806` p1 (and `298290403`, `389765689`, `63126950` p3) OE: C++
    OE‑odd DO_SHIFT hits the `j==0` early return (no in‑transit model in the
    odd parity class — the dip sits in the EVEN class; in‑house agrees and
    guards `sigoe→0`), but `results.odddepth = results.tdepth` then copies
    the STALE `tdepth` left by the previous (TAT‑right) DO_SHIFT call
    (measured: C++ odd −0.000668233511 = the TAT‑right value bit‑for‑bit),
    so C++ computes a non‑zero `sigoe` (0.03‑20) from garbage; in‑house
    `sigoe=0` is the well‑posed value. Same stale‑`results` defect family as
    the previously reported TAT edge issue (decision_inhouse_vs_tec.md,
    "Edge‑behavior audit").
* Tooling: `tests/agent/sme50_dmm_geometry_probe.py` (C++‑exact DMM
  reproduction + per‑row attribution on the production files),
  `tests/agent/sme50_residual_rootcause.py` (dip‑structure classification of
  the residual rows).
* Note: the earlier probe mis‑read the TEC page columns (OE/shape taken as
  DMM/TAT because the page layout is `<tic> <pn> + 17 floats` with DMM=5th,
  TAT=7th *after* the two leading ids); the shipped comparator
  (`tec_stats_table.py`) was always correct.

---


## 2026‑10‑31

### SME‑50 fit‑basin fix landed; full re‑run; SME parity report issued
Follow‑up on the 2026‑10‑29 root‑cause diagnosis (branch divergences =
trapezoid‑fit basin selection):

* **Root cause pinned + fixed (in‑house).** The chain's `pgmcmc_setup`
  (teccode `pgmcmc.py`) runs a "test mcmc step"
  (`pgmcmc_one_mcmc_step`, L65‑120, called at L560) **between the
  `np.random.seed(20261026)` (modshift_test.py L428) and the 6‑start
  minimizer (L497)**; that step consumes RNG (a `randn` per free parameter + a
  conditional `rand` on the Metropolis test, acceptance data‑dependent). The
  in‑house port had trimmed it out of `pgmcmc_setup`, so every random start was
  shifted and the multi‑start best‑selector flipped the basin on flat,
  few‑transit landscapes (`198281011` alt: 505.9 ppm box vs the production
  611 ppm trapezoid). Fix: `pgmcmc_one_mcmc_step` ported verbatim into
  `inhouse/trpz_fit.py`, the setup tail (L520‑560: pt init, Test prior,
  Test likelihood, Test mcmc step) replayed verbatim (only the chain's
  `pgmcmc_save_state` omitted), and the in‑house seed moved to **before**
  `pgmcmc_setup` in `modshift_page.trpz_fit` (chain order: seed → setup →
  minimizer).
* **Verified.** `198281011` re‑paged with the fix: depth 611.26 vs 611 ppm,
  true χ² 544.0 vs 543.76 (0.05 %), **all 30 stats within 0.42 %** (was the
  worst divergent row). The flagged χ² "anomaly" is explained: the in‑house
  log's `chi2 = 2.73` is `allOutput['fun']` = log₁₀(χ²) (true χ² ≈ 544 over
  the 510‑point `fitdata` window, ≈ 1.07/point); the pkl stores the true χ² —
  no scale mismatch, nothing to reconcile.
* **Full 50‑row in‑house re‑run (2026‑10‑31, 50/50 ok)** after the system
  reboot of 10‑29/31 wiped `/tmp` (workdir + product cache rebuilt from MAST;
  TEC job dirs under `runs/` unaffected). Comparison: **stat‑level diffs
  404 → 206; 18/50 rows now full parity** (10 rows moved from divergent to
  clean incl. `417604820`, `199162630`, `63126950 p1`, `399787571`,
  `459873029`). Residuals classified: (a) **systematic DMM‑up / TAT‑down bias**
  (23/25 DMM diffs in‑house‑higher, 16/27 TAT in‑house‑lower) concentrated in
  off‑anchor / multi‑dip / EB‑like systems where the C++ `main` geometry
  (epoch‑adjust L161, `tstart/tend` mirror L219‑231, event anchoring at
  `epoch+k·P`) differs from the in‑house fitted‑trapezoid geometry — worked
  example `160618495 p1` (0.76 d off‑center dips → C++ DMM window ± 342 h vs
  in‑house ± 4 h; both DMM values are geometry artifacts); (b) Odd‑Even
  boundary rows (in‑house OE = 0; `63126950 p3`, `289451806`, `298290403`,
  `389765689`); (c) multi‑stat EB‑like clusters (3462120, 427240420,
  441808642, 171201989, 137205922×2, 160618495 p2, 219777401, 417663178,
  305160955); (d) 3 TEC gate rows (efflux × 2, at_valid × 1 — policy, not
  parity); (e) TEC‑degenerate 0.0 stats (reported, not ported, AGENTS.md).
* **SME report issued:** `inhouse/docs/sme50_modshift_parity_report.md`
  (tally, fix + verification, residual‑cluster characterization, DMM/TAT
  evidence, recommendation, next steps).
* **New tools:** `tests/agent/fit_basin_diff.py` (chain‑vs‑in‑house minimizer
  basin comparison, the decisive diagnostic),
  `tests/agent/sme50_row_metadata.py` (per‑row target context from the TEC
  job dirs).
* Evidence bundle: `runs/analysis/tec_chain_sme50_20261029/comparison/`
  (`inhouse_50_stats.csv`, `tec_stats_50.csv`, `sme50_full_comparison.txt`,
  `sme50_metadata.csv`; pre‑fix snapshots kept as `*_prefitfix.*`).

## 2026‑10‑29

### SME‑50 root‑cause diagnosis: branch‑specific divergences = trapezoid‑fit basin selection, NOT flux conditioning
New driver `tests/agent/branch_flux_diff.py` diffs the in‑house
med/alt conditioned flux (via `dvt_fluxes.make_fluxes`, the wrapper's
exact call) element‑by‑element against the TEC chain's own fit inputs
(`modshift_{1,2}_runstart.pkl` → `pgmcmc_ioblk.normts/normlc/normes`;
iter 1 = med, iter 2 = alt) for the two mirror TCEs (`63126950 p3`,
`198281011 p1`).

* **Conditioned flux arrays are identical** at float precision on all
  four branches (equal counts, exact time grids, max rel. diff ≤ 2e‑7,
  noise‑scale ratios 0.9998–1.0001).  Per‑branch (t, flux) dumps:
  `/tmp/opencode/sme_batch/branch_diff/*.npz`.
* The divergent branches correlate 1:1 with the **trapezoid‑fit basin**:
  198281011 alt — in‑house `scipy` fell into a shallow box solution
  (505.9 ppm, 8.17 h, littlet/BigT 0.999) vs TEC's trapezoid (611 ppm,
  6.83 h/4.67 h); on the matched med branches both land in the same
  basin (653 vs 652.5 ppm) and the stats agree.  Model‑dependent stats
  (pri/sec/ter/pos, OE, DMM, TAT) follow the basin; flux‑based stats
  (FA1/FA2) agree throughout.
* Mechanism: `modshift_test.py` L466/L528 — TEC seeds from the DV
  ephemeris, fixed random seed (`np.random.seed(20261026)`), 50 000
  steps, C++ `modshift` tool; in‑house fits the same parameters with
  `scipy minimize` (`trpz_fit.py`).  Same inputs, different optimizers,
  different local minima on shallow few‑transit signals.  This is the
  "known issue" family (chi‑square fit to sec/ter/pos).
* Flagged follow‑up: in‑house log per‑point χ² ≈ 2.7 vs TEC pkl
  `chi2min/N` ≈ 0.0094 on the same matched med branch — different
  quantities; to document (does not affect verdicts).
* `reproduce_evidence.md` §10.4 records all of the above.

### SME‑50 complete: `63126950 p3` (TCE‑3) landed on retry; final tally 47/50 TEC stats paged
The single outstanding row is resolved. The first `63126950 p3` attempt died
when `ses_mes` exceeded the 7200 s step cap (`rc=None`); the retry at the
14400 s cap **completed at 7681 s** and paged both TCE‑1 and TCE‑3 of that
TIC (TCE‑2 is triage‑dropped there as `SecondaryOfPN_01`). TCE‑3 (the batch
row: 110.41 d, 575 ppm) passed triage and all gates (efflux 158.9,
`at_valid=1`) and got alt+med stats rows.

* **Head‑to‑head (TCE‑3):** med block — all 15 stats ≤0.35 % (full parity);
  alt block — pri/sec/ter/pos carry a uniform ~1.5–1.7 % in‑house offset
  (fa1/fa2/dmm/shape ≤0.15 %), plus the OE parity‑boundary case (1–2
  transits in window; in‑house `sigoe=0` vs TEC 0.38/0.14 σ).
* **Final SME‑50 tally: 47/50 rows have TEC stats** (45 original + TCE‑2
  re‑target + TCE‑3 retry); the 3 remaining rows are documented pipeline
  policy, not parity gaps: `89281405` + `24059530` (DV efflux gate, §9,
  TEV‑verified) and `428735978` (DV `at_valid=0` gate — 41.6 % eclipse,
  non‑planetary). `reproduce_evidence.md` §10.3 + comparison bundle
  refreshed (404 real stat diffs across the 47 joined rows; 230013820 TCE‑1
  retained only as an in‑house reference row).
* Bookkeeping: 50‑job `summary.json` preserved; per‑row re‑run summaries kept
  as `summary_230013820_p2.json` / `summary_63126950_p3_retry.json`.

### SME‑50: `230013820` re‑targeted to TCE‑2 (user‑confirmed pick fix) — both engines paged it; head‑to‑head 27/30 matched
The batch row for TIC `230013820` was pointing at **TCE‑1** (a 581‑d, 4.6 %
dip whose implied eclipse companion is ~0.21 of the stellar radius — EB/quasar
class, and the batch's only genuine flux‑triage failure `ses2MesFail`). The
user confirmed the intended object is **TCE‑2** (0.839 d, 3230 ppm) and updated
the input CSV to `230013820‑2‑S14‑86`.

* In‑house TCE‑2 page + 30‑stat vector produced (94 s, `modshift_0000000230013820_02_*`).
* TEC `p2` chain job launched for the corrected row (job dir
  `0000000230013820_p2_S14-86_2min`, 1965 s, paged
  `tess_…02-modshift.pdf`) so the batch comparison uses a proper per‑row TEC
  job; 50‑job `summary.json` preserved (`summary_230013820_p2.json` holds the
  single‑job record).
* **Head‑to‑head on TCE‑2: 27/30 stats within 0.8 %** (pri 54.012 vs 54.031,
  sec 1.674 vs 1.677, odd_evn 12.409 vs 12.412, fa1/fa2/fred ≤0.1 %,
  …); only **DMM (12–15 %)** and **TAT (16–28 %)** exceed tolerance in both
  blocks — the same "model‑shape" family as 230088977 / 219099369 /
  298787492 (§10.2), not a new divergence class.
* Full‑table audit (all 45 TICs × their complete DV TCE lists, planet number
  vs period/depth/implied companion radius + siblings) found **230013820 as
  the only mis‑pick** — no other batch row selected a TCE whose sibling is the
  evidently intended object. Several other batch TCEs are deep‑dip/EB‑like
  (implied companions 0.15–0.44 of the stellar radius: 428735978, 286380389,
  427240420, 233719825, 63126950‑p1, 199710583, 89281405, 158316612) —
  confirmed with the user as the intended comparison objects, with a note on
  how to read their statistics.
* `reproduce_evidence.md`: §10.2/§10.3 updated accordingly.

### SME‑50 parity tables: TEC stat‑row order corrected (was misread), comparison harness fixed, full classification recorded
The first 50‑row in‑house‑vs‑TEC statistics comparison looked catastrophic
(1212/1350 stat "diffs"), and the root cause was found in **our own
comparators**, not the engine — now fixed and the real picture recorded in
`inhouse/docs/reproduce_evidence.md` §10:

* **TEC stat rows were misread.** `tests/agent/tec_stats_table.py` assumed
  "the first 15 floats are the 15 stats in in‑house order". The authoritative
  writer (`modshift_test.py` `sysreturn` parse) puts them as
  `Pri, Sec, Ter, Pos, Odd-Evn, DMM, Shape, TAT, FA1, FA2, FRed, phi×4,
  secdep(+err)` (17 floats), and the four difference stats (Pri−Ter, Pri−Pos,
  Sec−Ter, Sec−Pos) are **derived** (`sigpri−sigter` …, per
  `inhouse/docs/stat_tests.md`) — they are not row columns. Proven by exact
  value agreement on row `380517859`. The collector now maps via
  `TEC_INDEX` + `TEC_DERIVED`.
* **Comparator load bug.** `compare_inhouse_tec_stats.py` treated the
  in‑house table's leading `#` comment block as the CSV header, loading zero
  real rows (join then degenerated). `_load` now skips comment lines.
* **After the fix (452 real diffs / 1350):** 15 rows match all 30 stats
  (within tolerance) — direct parity evidence for the core machinery.
  Remaining differences are localized and classified: odd‑even
  parity‑convention boundary cases (single‑transit‑in‑window TCEs
  `289451806`, `298290403`: in‑house `sigoe=0` vs TEC 0.1–1.6 σ, no verdict
  impact), TAT/DMM/FRed "model‑shape" families (10–80 % on those three
  secondary stats only), and **mirror‑image branch‑specific divergences**
  (63126950 p1: alt perfect / med off; 198281011: med perfect / alt off)
  pointing at per‑branch **conditioned‑input** differences as the next
  diagnostic target. Comparison bundle saved to
  `runs/analysis/tec_chain_sme50_20261029/comparison/`.
* **Two more no‑page TEC rows root‑caused** (§10.3): `428735978` p1 hits
  the same pre‑modshift input gate at `at_valid==0` (DV fit invalid:
  416,099 ppm depth, `at_snr=−1` sentinel — non‑planetary); `230013820` p1
  is the batch's one **true flux‑triage veto** (`0 ses2MesFail`, while p2 of
  the same TIC passed and paged). `63126950` p3 is not a gate — `ses_mes`
  exceeded the 7200 s step cap; retry in flight at 14400 s.

### TEC chain wrapper: relative `--workdir` path doubling + failed-step mislabel (fixed); in-house SME-50 complete (50/50)
Two latent defects in `code/tec_chain_wrapper.py` were exposed when launching
the 50-row SME `14-86` TEC comparison run — every job aborted at `gather`
within ~3 s and was silently reported `ok-vetted-out` (a batch of 50 bogus
"vetoed" results). Both are now fixed and regression-tested:

* **Relative `--workdir` doubled the stage-script path.** Chain steps run with
  `cwd=jobdir` while the script path is built as
  `os.path.join(jobdir, "teccode", …)`, so a *relative* `--workdir`
  (e.g. `runs/foo`) made the interpreter look for
  `<jobdir>/<jobdir>/teccode/…` — not found, all jobs died at step 1.
  `run_one_job` now always uses / records an **absolute** jobdir.
* **Required-step failure mislabelled `ok-vetted-out`.** Job status was
  classified purely by "does a page exist", so a *crashed* chain looked
  identical to a legitimate TEC `flux_triage` veto (contradicting the
  wrapper's own documented contract). A job with a FAILed **required** step is
  now reported `error` with the failing step named; `ok-vetted-out` remains
  only for a completed chain where TEC itself produced no page.
* **Regression test** `tests/agent/test_tec_chain_relworkdir_and_status.py`
  exercises `run_one_job` with a relative workdir and stubbed resolution /
  single real chain step; verified to **fail on the pre-fix wrapper** and
  pass post-fix.
* **In-house batch status:** the SME `14-86` batch is now **50/50 complete**
  (44 original rows + corrected TICs `380517859` / `3462120` replacing the
  non-existent `830517859` / `346212068` — both the old and corrected TICs
  verified against MAST — + added TCE `24059530`), each with a full finite
  30-stat vector and both `_alt`/`_med` pages.
* **Progress bar.** The batch console now prints a live progress line after
  every job — `progress |████░░| 23/50 46.0%  ok=…  vet=…  skip=…  err=…
  elapsed=…  eta~…` — with both the single-worker and the pool path updating
  the same state. `tests/agent/test_tec_chain_progress_bar.py` covers the
  status buckets and the render (counts, pct, ETA wording).
* **Documented the efflux-gate pipeline difference.** `inhouse/docs/
  reproduce_evidence.md` new §9: the TEC modshift input gate
  (`at_effflux>0`) drops TCEs whose DV reports `effectiveStellarFlux`
  `0.0 / unc −1.0` (a post-triage completeness guard the in-house page-only
  port intentionally does not implement). SME-batch rows `89281405` p1 and
  `24059530` p1 are affected — verified to match production TEC (TEV shows
  no modshift page for either), with an interpretation rule for parity
  tables (expected difference, not a parity bug).
* `tests/agent/inhouse_batch_stats_csv.py` — re-emits the whole-batch in-house
  stats CSV from the job dirs (the per-launch `summary.json` only covers the
  last launch; the batch accumulated over several launches).

### TEC ↔ in-house comparison tooling (validated)
Two collectors under `tests/agent/` make the TEC chain's statistics
directly comparable to the in-house table (identical 15-stat column order):

* `tests/agent/tec_stats_table.py` — reads a `tec_chain_wrapper` run's job
  artifacts (iteration-1 `spoc_modshift_med_*.txt` / iteration-2
  `spoc_modshift_*.txt`, `code/modshift_test.py` row layout) and writes a
  `tec_stats.csv` in the **same layout** as the in-house `modshift_stats.csv`.
  Validated on a prior 15-tce TEC run (15/15 rows, anchor `64214215`).
* `tests/agent/compare_inhouse_tec_stats.py` — row/stat-wise head-to-head diff
  of the two tables (self-check PASS).

## 2026‑10‑28

### SME 14-86 batch at 47/49: MAST run-scoped selection + sector (bitmask) decode parity
The SME `14-86` sample batch (49 TCE rows) is now at **47/49 completed** with a
full finite 30-stat vector each (the 2 remaining are the documented MAST data
gaps `830517859` / `346212068`). Two correctness fixes bring the in-house
selection/sector resolution to the TEC ground truth:

* **Run-scoped MAST selection.** `tec_products.resolve_run_product` selects the
  product of the *exact* `sector_run` (newest reprocessing only disambiguates
  within that run), not the globally newest run, so the TCE table's `sector_run`
  is always followed. Anchor `64214215` verified: `14-86 -> 00971`,
  `14-78 -> 00929`, `82-82 -> 00919`; cross-run guard holds.
* **Sector decode.** The DV-XML root `sectorsObserved` is a position-lookup
  table: character index *i* (0-indexed, from the **left**) is `"1"` iff sector
  *i* has data. `xml_observed_sectors` previously decoded it the wrong way
  round (`int(sb, 2)` — leftmost char = most-significant bit), so e.g. a target
  really on sectors `[70, 82]` read as `[0, 12]`. Fixed to the left index; the
  wrapper now prefers the root bitmask (primary) with the per-planet
  `differenceImageResults` (`xml_planet_sectors`) as fallback. The two encodings
  agreed on all 47 completed rows, so every result is on the correct sectors.
* **MAST robustness.** `_portal_call` transient-outage retry guard +
  `mast_tic_observations` retry (MAST's search/discovery flaps empty/full at the
  second-minute scale); the exact-name `download_mast` portal endpoint stays the
  reliable path. `s3_uri` is not offered for these TESS SPOC DV products
  (verified with `boto3` + cloud dataset enabled), so S3 is not an alternative.

Commit `5cfec77` (code + `tests/agent/test_sector_resolution.py`).

### Heavy-row "timeouts" = CPU starvation, not a fit defect (documented; no code change)
The 5 "timeout" rows of the SME batch (`219099369` p1, `158387021` p1,
`230088977` p1, `298787492` p1, `160618495` p2) hit the wrapper's `--timeout-s`
(1800 s) wall cap under the batch's many concurrent workers — *not* the
trapezoid fit. Re-run in isolation / at low parallelism they complete in
**22.8–63.9 s** (e.g. `158387021` p1: 58 s total, fit stages 16.5 s alt +
4.9 s med, chi2 4.23, converged; ~380 transits, 9–26 sectors, ~10-min resampled
grid) and all five return a full finite 30-stat vector + both `_alt`/`_med`
pages (5/5 ok). The trapezoid fit is a verbatim TEC port (6 seeded Nelder-Mead
restarts, `xtol=ftol=1e-5`, `maxiter=maxfev=2000`, subsampled ×15 model over
`|phase|<=0.25`) and is not the bottleneck. Remedy: give the heavy rows CPU
time (`--nproc 1–2`) instead of raising the cap or changing the fit. Recorded in
`inhouse/docs/reproduce_evidence.md` §3.

### Issue 2 resolved: in‑house read TCE_1 for every candidate; the chain reads TCE_pn
Root cause of the `18269802` p2 co-detected divergence was found and
fixed: `inhouse/dvt_fluxes.py` read the DVT extension **`TCE_1` for
every candidate**, while `code/dvts_bulk_resamp.py` builds one h5d per
candidate from **`TCE_{ii+1}`**.  Byte-level proof on S14-86 (identical
dvt.fits): the `TCE_1` finite set = 10 877 (exactly the old in-house
count), the `TCE_2` finite set = 8 122 = the chain's validData set (set
equality), and in-transit `TCE_1` vs `TCE_2` `LC_DETREND` differ by up
to ~4.7e4 ppm in the eclipse regions.  Fix: `_per_visit(..., planet=)`,
`make_fluxes(..., planet=)`, driver passes `--planet`.  Verified:
standalone `--dvt` on `18269802` p2 now keeps 8 122 points (exact),
med page bit-identical to the chain, alt fit in the correct basin
(To 1994.1322, depth 34 446 ppm, signs correct); anchor `64214215`
unaffected (bit-identical re-runs — p1 already read the right
extension).  The standalone alt flux was still ~0.15–0.2 % off the
chain (5–20 % on a few ALT stats of this target) at this point —
root-caused and fixed the same day (see Issue 2b below).  Also added a definitive parity mode: driver `--chain-lc-dir`
+ `dvt_fluxes.make_fluxes_from_sesmes` consume the chain's own
`altDetrend`/`validData` (`modshift_test.py` L407-441); on `18269802`
p2 the ALT page then matches the oracle to ≤0.5 % on all 10 stats.
Recorded in `inhouse/docs/decision_inhouse_vs_tec.md` §Issue‑2
resolution.

### Issue 2b resolved: missing TCE pulse duration in the smoothing window
The standalone ALT-page residual on `18269802` p2 (5–20 % on several
stats; alt flux ~0.15–0.2 % off the chain) traced to a second input
gap: the chain sizes its smoothing window with
`searchDurationHours = min(max(pulsedur, fitdur), 15.0)`
(`code/ses_mes_stats.py`), where **pulsedur** is the DV XML
`planetCandidate@trialTransitPulseDurationInHours` (parsed by the chain
in `code/gather_tce_fromdvxml.py`).  In-house evaluated the max with
`pulsedur` missing (`max(fitdur, fitdur)`), invisible on targets where
pulsedur <= fitdur (the anchor: 1.0 h vs 1.175 h — why every anchor-era
result held), but decisive on p2 (1.5 h vs 0.893 h: chain durat 9 /
91-cadence medfilt window vs 6 / 61; chain smthparm 81.63 vs 62.75).
Fix: `parse_dvxml` now returns `pulse_dur_hours`; the driver →
`make_fluxes(..., pulse_dur_hours=)` → `_per_visit` apply the chain's
formula verbatim (missing pulse → fitdur fallback).  Verified:
standalone re-run on `18269802` p2 now matches the chain's smthparm and
its stored `altDetrend` to a median of 0.06 ppm (max 9.2e-7 relative) —
the smoothn port was proven faithful all along — and the standalone ALT
page hits the oracle on all 11 stats to ≤0.51 % (TAT 1.975/1.975).
Anchor unchanged (≤0.05 % vs its previous run).  Recorded in the
decision doc §Issue‑2 resolution; assertions extended in
`tests/agent/issue2_candidate_extension_18269802.py`.

### Anchor TAT residual closed: 64214215
The anchor `64214215` TAT (`siglr`) residual — in‑house alt 1.393 / med
1.104 vs the TEC oracle alt 1.518 / med 1.238, with the other ten stats
on both pages within ≤0.5% — was decomposed with the instrumented as‑run
C++ engine (`/tmp/opencode/tatdbg/modshift_tatdbg`, TATCOMP per‑half
output): at the same (P, To) the in‑house TAT reproduces the TEC engine
to ~0.5–2% (1.393/1.104 vs 1.387/1.125).  The left/right formula is a
faithful port (nothing to fix or port); the residual against the
recorded oracle is the transit‑centre (To) knife‑edge — the single most
To‑sensitive of the 16 tests.  **Closed as an accepted To‑sensitivity
residual; the in‑house TAT formula is retained unmodified.**  Recorded in
`inhouse/docs/decision_inhouse_vs_tec.md` §Engine‑parity adjudication
(item 4).

### S14‑86 population‑coverage parity — finished report (strata v2)
Close out the class-stratified sample (merge of `add-s14-86-strata-v2`):
a read-only rollup `tests/agent/strata_parity_summary.py` classifies all
27 requested candidates (25 distinct TCEs) against both engines' staged
evidence (JSON `<scratch>/strata_parity_summary.json`):

- **10 both paged the SAME candidate** (9×p1 + the `18269802` 11.9-d
  co-detected p2): nine of the ten agree to ~1–8 % (residuals only on the
  tracked DMM/TAT/Pos items); the co-detected `18269802` p2 (periods match to
  ~0.1 %, i.e. the same object, not a matching artifact) is the sample's
  **worst row** (Pri/Sec/Ter ~2×; TAT/Shape/DMM diverge; the in-house alt
  significance sign-flips) — co-detected p2+ candidates are the weakest
  parity spot and the top follow-up.
- **11 chain-not-paged (all p1)**: TEC `ses_mes` stall / flux-triage gate
  — a pipeline issue, reported and **not ported**.
- **3 candidate-gating** (`258827113`/`286548040` p2, `287193769` p5): TEC
  vetted the requested candidate out (`SecondaryOfPN_01` / `AltDetFail`) and
  paged the primary — a triage-gating difference, not an engine defect.
- **3 neither** (`258827113` p3/p4; `235679672` p1).

Parity matrix + interpretation added to
`inhouse/docs/decision_inhouse_vs_tec.md` §Parity results; deep-dive per
`inhouse/docs/reproduce_evidence.md` and `tests/agent/engine_check_all_15tce.py`.

### Tunable-parameter configuration: `inhouse/config.yaml` (branch `feature-config-yaml`)
Every decision the in-house engine makes that is not forced by the input
data — statistical-test thresholds, window parameters, detrending/
conditioning arguments, trapezoid-fit settings, fallback-model and
page-rendering settings — is now explicit in one documented file instead of
scattered literals (user transparency request).  New `inhouse/config.py`
(validator/loader/snapshot; `DEFAULTS` = the exact parity-verified values)
and the user-facing `inhouse/config.yaml` (six sections: `conditioning`,
`median_conditioning`, `stats`, `fit`, `model`, `page`; chain-parity knobs
marked `(parity)`).  Wiring: driver `--config` (bundled file by default;
partial override files allowed; unknown keys / bad types are hard errors)
threads the sections through `dvt_fluxes.make_fluxes` → `tec_detrend`,
`modshift_tess._median_condition`, `modshift_page.{_center_and_geometry,
_do_shift, _tat, _oe, _dmm, _fit_limb, _flags, trpz_fit,
make_modshift_page}` and `trpz_fit.pgmcmc_run_minimizer`; the two
previously hard-coded `tec_detrend` constants (`filterCircularShift=20`,
`smthparm/100.0`) and the Nelder–Mead tolerances are now parameters with
the chain values as defaults.  **The effective config of a run ships with
its outputs**: `<page-stem>.config.yaml` (resolved values + provenance:
source, git commit, target, timestamp) next to the PDFs, plus the resolved
config under `config` / `config_source` in every `.stats.json`;
`tec_page_wrapper.py` gains a `--config` passthrough (job-summary
recorded), and `modshift_stats_csv.flagged` reads each page's own
`flag_dmm_max`/`flag_shape_max` when embedded.  **Verified bit-identical**
with zero overrides on both production standalone targets (`18269802` p2
and the `64214215` anchor: every stat, flag and fit value = the pre-change
stats JSON; smthparm byte-identical), and **proven live**:
`stats.flag_dmm_max: 0.5` flips the DMM red flag with zero stat movement,
`stats.outlier_rejection_window_days: 0.005` moves 31 of 41 stats.
Regression suite `tests/agent/test_config_parity.py` (config validation,
merged overrides, cfg=None-vs-config statistical identity on a synthetic
LC, liveness) — all green.  Docs: `inhouse/docs/modshift_page.md` §14.

### MAST cold‑cache hardening: remote download no longer depends on the flaky astroquery path
Closes the tracked "in‑house cold‑cache MAST resolution" follow‑up
(`inhouse/docs/reproduce_evidence.md` §8.1).  Root cause of the "frozen"
failures: the **seed‑XML** download in the truly‑cold case (empty cache,
`run_ts` unknown) had no name to derive, so it fell through to
astroquery's `Observations.download_file` **alone** — the mechanism that
deterministically `FileNotFoundError`'d on this astroquery build when the
MAST service was in its frozen state.  The proven portal mechanism
(exact‑name `https://mast.stsci.edu/api/v0.1/Download/file/?uri=…`) was
already used for the LC path but not for the XML / per‑sector DVT.
Fix (branch `fix-mast-cold-cache`):
- new `inhouse/tec_products.py::mast_latest_product` — portal **search**
  for the NEWEST SPOC run's product (ranked by `(_prod_recency)` = run
  timestamp, then per‑product number), so cold resolution never picks an
  older reprocessing run; paired with the existing `download_mast`
  (robust portal GET, atomic `.part`→rename).
- `tec_page_wrapper._mast_xml` and the `_fits_for` DVT path: when the
  name‑derived path yields no candidates (unknown `run_ts`, i.e. the real
  cold case), the robust portal search + download is now tried **before**
  the astroquery fallback; the astroquery path is retained as a last resort.
- `modshift_tess.fetch_dvxml`: primary path is now the robust portal
  search + download, and its astroquery fallback now selects the **newest**
  run (previously a latent bug: `hits[0]` could pick an older run, e.g.
  `…00929…` instead of the anchor's `…00971…`).
**Verified cold end‑to‑end** (empty cache, no local product dirs, anchor
TIC 64214215 / S14‑86 / p1, `--cache-dir` confined to `/tmp`): the wrapper
downloaded the correct newest‑run DV XML (246,602 B) and DV‑TCE FITS
(21,980,160 B = the portal's 21.98 MB) from MAST and produced both pages
with statistics **bit‑identical** to the pre‑staged‑products run (max core‑
stat relative delta 0.00e+00 on ALT and MED; To 2797.815001347 /
2797.815025801; flags `{Sec, Sec‑Ter, Sec‑Pos}`).  A warm‑cache re‑run is
also identical (no re‑download) — the previously‑working path is unregressed.
Regression suite `tests/agent/test_mast_cold.py` (offline recency ordering +
guarded live newest‑run discovery + idempotent cold download) — green.
`/tmp` was monitored throughout (this work added ~23 MB; see the run tree
`/tmp/opencode/mast_cold/`).  Docs: updated
`inhouse/docs/reproduce_evidence.md` §8.1.

## 2026‑10‑27

### Statistics CSV: `git_dirty` now counts tracked files only
Refinement of the batch statistics CSV (branch
`stats-csv-dirty-tracked-only`): the header's `git_dirty` flag is
computed with `git status --porcelain --untracked-files=no`, so
untracked/scratch files no longer mark a run as dirty — `yes` means
uncommitted changes to tracked files (code could differ from the
recorded commit), `no` means the commit exactly reproduces the run.
Functional test added (`tests/agent/test_stats_csv.py`, scratch
repository); docs `inhouse/docs/modshift_page.md` §13.

### Statistics CSV: `failures` tokens carry the failing page
Refinement of the batch statistics CSV (branch `stats-csv-fail-source`):
the per‑variant `alt_failures`/`med_failures` columns are replaced by a
single `failures` column whose tokens name the page each test failed on —
`<test>-ALT` / `<test>-MED`, e.g. `TAT-ALT_TAT-MED` (failed on both
pages), `Sec-ALT` (alt only) — page order, ALT before MED per test,
underscore-joined, `PASS` when nothing is flagged on either page
(37 → 36 columns).  Tests, docs `inhouse/docs/modshift_page.md` §13 and
the module docstrings updated.

### Statistics CSV: one row per TCE (alt + med collapsed)
Refinement of the batch statistics CSV: `modshift_stats.csv` now holds
**one data row per TCE** (per job) instead of one row per page (branch
`refine-stats-csv-one-row-per-tce`).  Each row carries both page
variants as 15‑column blocks in page order — `alt_pri … alt_tat`
(followed by) `med_pri … med_tat` — plus per‑variant `alt_failures` /
`med_failures` columns (`PASS` when clean, empty when that page was not
produced).  Identity / input columns, the documented header, the fail
thresholds, and the standalone re‑emitter are unchanged.  Tests updated
(`tests/agent/test_stats_csv.py`); docs `inhouse/docs/modshift_page.md` §13.

### Batch statistics CSV (`modshift_stats.csv`)
`tec_page_wrapper.py` now writes, right after `summary.json`, a
machine‑readable CSV of the page statistics — spec in the new module
`inhouse/modshift_stats_csv.py` (branch `add-stats-csv-output`):

- **One data row per model-shift PAGE** (each TCE yields `alt` + `med`,
  selected by the `detrend` column) with the identity columns `tic`
  (16‑digit), `planet` (TCE planet number), `sector_run`, plus the input
  file names `dvt_fits` / `dv_xml` (DV‑TCE FITS and DV XML used for the page);
- **the 15 statistics shown at the top of the page**
  (`pri … tat`) at full working precision;
- a **`failures` column**: the red‑flagged tests joined by underscores
  (e.g. `Pri_Ter_Sec-Ter`), `PASS` when none is flagged.

The `#` header block carries the run timestamp, the git commit
(versioning), a description of every column, and the thresholds that flag
a statistic (the TEC PLOT L984‑L1024 rules, identical to
`modshift_page._flags`; `fa1`/`fa2`/`fred` are reference thresholds and
never flag). Existing batches can be re‑emitted without re‑running the
pages: `.venv/bin/python inhouse/modshift_stats_csv.py <workdir|summary.json>`.
Regression tests `tests/agent/test_stats_csv.py` (rules vs. the engine's
recorded `flags` on the 15‑TCE batch, boundary semantics, CSV structure);
docs in `inhouse/docs/modshift_page.md` §13.

### TAT per-component breakdown: TIC 258827113 candidate 2 (EB P/2 frame split)
Investigation of the p2 page the SMEs were reviewing (in-house TAT
2.095 alt / 0.879 med vs TEC oracle 1.093 / 1.110, and Pri/Sec off by
>10x). Findings in `inhouse/docs/tat_p2_258827113.md`:

- The TEC recorded trapezoid sits on the **deep** companion eclipse
  (24,000 ppm) while the in-house production fit anchored on
  candidate 2's own epoch (the 1156 ppm eclipse) — exactly P/2 apart.
  Every page statistic is therefore computed on a different eclipse:
  a fit-basin ambiguity, not an engine defect.
- At the chain's **true** fitted (P, To), the in-house TAT halves
  (left/right tdepth + depsig) match the C++ (instrumented working
  copy, arithmetic untouched) to <0.01 ppm on a 24,000 ppm depth, and
  the combined TAT agrees to ±0.001 (alt 1.1102 vs 1.1090 C++ /
  1.0928 recorded; med 1.1067 vs 1.1072 C++ / 1.1098 recorded).
- TAT is a sub-percent L/R residual: a 16 s epoch offset (pri-LOCK
  scan) moved C++ TAT 1.109 → 2.170 with unchanged component
  agreement — TAT probes must anchor at the trapezoid-center epoch.

New scripts (read-only w.r.t. TEC): `tests/agent/tat_breakdown_258827113_p2.py`,
`tests/agent/tat_true_to_258827113_p2.py`; debug C++ print-only copy
kept in `/tmp/opencode/tatdbg/` (node-local).

### SME page-layout direction: shared P/O/E y-range, de-redundant axis labels, bigger plots
SME feedback on the in-house modshift summary pages, implemented as a
display-only change in `inhouse/modshift_page.py`:

- **Primary/Odd/Even share one common y-range** (union of the three
  per-panel autoscaled ranges) so the three flux curves compare directly —
  TEC autoscales each panel to its own extremes, which visually
  exaggerates/hides the odd‑even depth asymmetry the OE statistic measures.
  The Sec/Ter/Pos row keeps per-panel autoscaling.
- **Axis labels de-redundant:** the `Phase` x-label is printed only on the
  bottom row; the `Flux (ppm)` y-label only on the leftmost panel of each
  zoom row (Primary, Secondary); the y-tick NUMBERS stay on every zoom
  panel (SME re-check 2026-10-27, initial version had wrongly hidden them
  off the leftmost panel). The full-phase and convolved rows keep their
  y-label but drop the x-label.
- **Free real-estate goes to the plots:** figure 8.5×12.8 → 8.5×13.8 in,
  zoom rows carry the largest height ratios (3.3 vs 2.7), row/column
  gutters shrank (hspace 0.62→0.50, wspace 0.90→0.60).
- **Verified display-only:** anchor 64214215 re-rendered with vs without
  the change — every stats-JSON field identical (only label/pdf paths
  differ). Regression test `tests/agent/test_sme_page_layout.py`
  (shared ylim, per-panel label rules, figsize, stats determinism across
  renders) passes.

### Hardening #4: evidence-chain reproducibility / portability
No evidence script carries an unoverridable machine-specific path:
`tests/agent/agent_env.py` provides `TEC_REPO` (repo root) and
`TEC_SCRATCH` (scratch dir, created on demand; default `/tmp/opencode`)
plus `EC_REF` for the run-2 reference JSON.  All 13 first-class
evidence scripts (parity harness, determinism / degenerate /
vectorization sweeps, gate + TAT defect repros, both sample pickers,
stager, artifact builder) now resolve through it — **defaults are the
historical paths, so this node's behavior is byte-identical** (verified
by import + path-resolution smoke tests; the degenerate sweep was re-run
end-to-end into a fresh scratch dir, all green).  Historical one-off
debug scripts with frozen session paths are deliberately unparameterized
(archived evidence, noted in the runbook).

New runbook: `inhouse/docs/reproduce_evidence.md` — per-evidence
commands (anchored-batch parity, determinism, degenerate, gate/TAT
defects, the full S14-86 sample chain 7.1-7.5) + operating notes for
the three hard-won gotchas (MAST cold-cache bug / pre-staging
`--local-only`, `ses_mes` timeout budget, in-house CPU-starvation vs
defect triage).  Decision doc cross-linked.

### S14‑86 population-coverage sample v2: class-stratified (EB/var/blend/p2+/faint/bright)
User-directed redesign of the out-of-batch parity sample: the engine must
be exercised on the *full phenomenology* of the SPOC TCC list
(eclipse binaries, stellar variability, blends/background objects,
instrumental-noise regime, planet candidates 2/3/...), plus explicit
coverage in period, planet radius, and target TESS magnitude
(`inhouse/docs/decision_inhouse_vs_tec.md` §Population‑coverage sample
v2):

- **v2 strata picker** (`tests/agent/pick_s14_86_strata_v2.py`):
  screened 1 299 TCEs (stride‑8 of the 10 402‑target run catalog;
  XML seed parse per planetResults block incl. p2+, TESSMAG from the
  DVT FITS header via a ~256 KB HTTP range read), selected 25 rows:
  4×p2+ (incl. one planet‑5 row), 3×EB‑deep (one > 100 % depth),
  3×blend/artifact (fitted R* up to ~61 R_sun), 4×shallow/var
  (0.4–16.5 ppm), 3×faint (TESSMAG 13.7–14.4), 2×bright,
  6×planet‑normal (P 0.2–1150 d).  Deterministic farthest‑point with
  TESSMAG‑bucket coverage.
- **Product pre‑staging** (`tests/agent/stage_products.py`): the exact
  DV‑XML + federated DVT pair per row staged to one flat dir and
  verified offline per row (25/25) — both engines consume the *same*
  seed, and the in-house cold‑cache MAST path is bypassed (its
  astroquery `Observations.download_file` fails deterministically on
  this build; the exact‑name portal path works).  All 25 targets have
  the declared s0014‑s0086 (dvnum 00971) run.
- **Planet‑aware parity harness** (`tests/agent/engine_check_all_15tce.py`):
  p2+ jobdirs, `_NN_` trpz tokens, oracle‑row planet match,
  missing‑production‑dir guard.
- **Wave‑1 incidents (the original 12), root causes:**
  (a) The TEC chain's 4 slowest jobs (219788862, 259002982, 436873727,
  461498857; 48-67 min wall) had `ses_mes` running past the wrapper's
  3600 s request timeout -> killed -> "no TCE reached a page".  On
  re-run at low parallelism, 461498857 completed and paged, while
  219788862 / 259002982 again exceeded the 1 h budget with an empty
  `ses_mes.log` — a consistent TEC-chain performance stall on these
  two shallow/marginal signals (candidate for the TEC-team issue
  list).  Note the triage decision itself is **non-deterministic**:
  461498857 p1 was AltDetFail in one chain run and PASS in the other
  (same seed XML/DVT) — extends the existing TEC non-determinism
  finding (`inhouse/docs/tec_pipeline_issues.md` §1).
  (b) The in‑house 12/12 cold‑cache run failed at DV‑XML resolution
  (astroquery `Observations.download_file` local-write bug); the
  offline re-run (pre-staged products, `--local-only`) then gave
  9/12 ok in 12-24 s each, with 3 timeouts (198182825, 219788862,
  233060572) on 12 concurrent heavy jobs + 20 chain workers + the
  1 300-target screen on the shared 72‑core node.  Isolated
  re-measurement: the same job completes in **94 s** on an unloaded
  node — the timeout was CPU starvation of the heaviest fits, not an
  engine defect.  (The in-house trapezoid minimizer is
  O(nRestart x maxfev x oN x samplen) numpy work — verified the hot
  spot is `trapezoid` over the subsampled grid; fine at normal size,
  starvation-sensitive at 2k-6k transits.  Recorded as
  performance-known; no code change yet, per the parity-regression
  gate.)
- **Strata wave results (25 rows, TEC chain 20 workers):** 13/25 paged,
  12 vetted-out, 0 errors.  Clean vetted-outs with reasons:
  235679672 + 271426759 (AltDetFail, the 0.4/16.5 ppm noise-floor and
  shallow rows, as expected), 1507184470 + 94471007
  (newMesBelowThresh — incl. the R*≈25 R_sun artifact row: the chain
  could not detect it at all).  8 rows (347130362, 407131841, the two
  EB-deep rows; 66545120, 48353358, 441806827, 233547261,
  233633993, 264305519) hit the 3600 s `ses_mes` budget under 20-worker
  load (walls 3650-3658 s) — re-running at 8 workers with a 7200 s
  budget.  In-house pages: 24/25 (235679672 re-running with the heavy
  four: 198182825, 219788862, 233060572).
- **p2+ candidate rows — real gate behavior surfaced.**  Of the 4
  p2+ rows only **TIC 18269802 is a true dual-planet parity pair**
  (chain paged both p1 *and* p2; triage: p3 SecondaryOfPN_02 → the
  chain's own dedupe logic).  The others were vetted out as TEC's
  *secondary detection* (new triage codes observed, for the TEC-team
  list): 286548040 p2 + 258827113 p2 → `SecondaryOfPN_01`; 287193769
  p2-p5 → AltDetFail.  The in-house engine pages those candidates
  regardless (gate-difference outcome class, like 368886679).
- **Worker scaling (answering "why only 12 on 72 cores?"):** 12 was a
  conservative ceiling guess, not a system limit.  The real ceilings:
  shared-node CPU contention (starved 3 heavy in-house fits once) and
  the TEC `ses_mes` 1 h budget under load.  20+20 workers per wave ran
  without incident; heavy re-runs deliberately drop to 8/4 workers.

### S14‑86 out-of-batch sample tooling (wave 1, first 12)
(v1; entry retro-added — the merge of `add-s14-86-ext-sample`,
`25a8953`, did not carry a CHANGELOG entry.)

- Diverse out-of-batch TCE picker (`tests/agent/
  pick_s14_86_candidates.py`): 66 TCEs screened of the 10 402‑target
  S14‑86 run catalog, 12 plausible-planet picks (P 0.21–370 d, depth
  8.4–2 822 ppm, b 0.06–0.99, ~3–~5 955 transits), excluding the 8
  anchored-batch S14‑86 TCEs.  CSV `data/tec_run_inputs_s14_86_ext_20261027.csv`.
- Parity harness made env-parameterized (`EC_CHAIN/EC_ARTS/EC_CSV/EC_OUT`)
  so any batch can be checked: `tests/agent/engine_check_all_15tce.py`.
- DV‑XML seed-parsing lessons recorded in the picker: read the FIRST
  `allTransitsFit` per `planetResults` block only (later re-fit sub-blocks
  clobber `planetRadiusEarthRadii→0` and inflate depths ~10×); `planetary`
  parameters live in `<dv:modelParameter fitted= name= uncertainty=
  value=>` (attribute order varies — do not regex a fixed order);
  cadence span from header `startCadence`/`endCadence` (720 cadences/day).

### Pre-share hardening: determinism + degenerate-input sweeps; two latent engine fixes
Robustness pass ahead of sharing with the SPOC / TESS‑MIT SMEs
(`inhouse/docs/decision_inhouse_vs_tec.md` §Degenerate‑input hardening):

- **Determinism verified** (`tests/agent/determinism_sweep.py`, 6
  anchored‑batch pages): 3 in‑process runs and BLAS/OpenMP thread
  budgets 1 and 4 are all bit‑identical on all 11 stats.
- **Degenerate‑input sweep** (`tests/agent/degenerate_sweep.py`) —
  8 unit cases on `_outlier_keep` (n<3, σ=0, wmax=1, phase‑tie
  permutation invariance, dense cluster, NaN all‑reject matching C++
  NaN semantics) + 5 synthetic full‑page engine cases, all green.
- **Two latent engine defects found and fixed** (both in no‑signal
  corners unreachable for real flux‑triaged TCEs; 11 stats × 6 pages
  re‑verified bit‑identical against the run‑2 reference):
  1. `_do_shift` `nintrans==0` branch had `nintrans = max(1, W)` with
     an undefined `W` (NameError; the clamp was dead) — restored to
     the literal C++ L744‑745 `return;`.
  2. Flat/zero‑depth model previously raised `KeyError: 'conv_ppm'`;
     now a clean, documented `ValueError` (the C++ reference emits
     zeros plus a NaN convolved profile that breaks its own gnuplot
     script — measured: `line 127: undefined variable: nan`).
- `make_modshift_page` now runs the main `DO_SHIFT` before the
  sub‑tests (numerically neutral) so a degenerate main yields one
  clean error before any sub‑test can KeyError.

### Vectorized `_outlier_keep` (parity-preserving)
The engine's single per-point Python-loop hotspot — `_outlier_keep`, the
per-point local-median MAD rejection mirroring C++ `DO_SHIFT` L604‑651 —
was vectorized in `inhouse/modshift_page.py`: each point's phase-window
segment is gathered with a sliding-window view (outside-segment padding
masked to +inf) and the per-row median reproduces `np.median`'s even rule
`(v[k-1] + v[k])/2` exactly. A NaN-safe fallback keeps the original loop.

Parity evidence (`tests/agent/vectorize_outlier_keep_check.py`, run against
the 15‑TCE anchored batch):
- **Keep sets bit-identical** old vs new on all 30 pages × 3 call shapes
  (full data, TAT left/right half);
- **11 parity stats × 6 pages bit-identical** with the run-2 reference,
  old-patched engine == new engine;
- **Measured speedup:** `_outlier_keep` on the 87 270-point page
  0.710 s → 0.164 s (**4.3x**); full page generation 3.87 s → 2.24 s.

No numerics, no rejection counts, no stat values changed; the change is
performance-only, bit-exact.

---

## 2026‑10‑26

### Edge-behavior audit; dead TEC-quirk branch removed, TAT s=-1 branch documented
Audit of the user question *"have we corrected anything in‑house to match a
TEC bug, just to replicate its results?"* — answer: **no TEC bug behavior
was ported.** Item-by-item (details + evidence:
`inhouse/docs/decision_inhouse_vs_tec.md` §Edge-behavior audit):

- **Gate-scan defect (the reported one): NOT ported** — the in-house gate
  is the model-faithful min/max of the deviant blob; no even-index
  pattern anywhere in `inhouse/`. C++'s mirror fallback
  (`modshift.cpp` L219-222), previously ported as a defensive branch, is
  **unreachable** for an epoch-centred trapezoid (all 30 anchored-batch
  gates straddle phase 0) and was **removed** from
  `_center_and_geometry`; bit-level invariance verified (11 stats × 6
  pages identical at the run‑2 (P, To), incl. 347538174 / 38680052).
- **TAT `s = -1` one-sided path (live on all 30 pages):** the TAT right
  half always hits this branch (entry gate at j=0; egress at first OOT;
  measured e = 58..1811). In-house reproduces the C++ j=-1 term without
  the out-of-bounds `data[-1]` read and takes only that term; the old
  comment claimed "C++ s == -1, e == 0" which the batch disproves.
  Measured: including vs omitting the literal-C++ j=0..e-1 model terms
  moves TAT by ≲0.1 (251878904 med: 3.00 vs 2.98; C++ oracle 3.0141),
  i.e. second-order and inside the batch TAT parity band (≤0.065).
  C++/in-house TAT co-move within 0.08 under controlled right-in-transit
  flux perturbations. **Disposition: keep the ported behavior** (it
  reproduces the oracle at measured precision); code comments now state
  exactly what is implemented and what was measured.
- **Conventions (phase frame, MODE baseline, flat-OOT search, MAD
  rejection, OE epoch-stepping):** deliberate reference-faithful
  methodology, defensible on their own — not bug replication.

New evidence scripts (run the as-is C++ binary + the in-house engine;
read-only): `tests/agent/gate_branch_probe.py` (TAT-half gate branch,
all 30 pages) and `tests/agent/tat_sminus1_perturb.py` (baseline
reproduced to 1e-4 + co-motion under two perturbation amplitudes).

The TAT out-of-bounds finding was also extracted as a standalone,
forwardable upstream report: `inhouse/docs/tec_tat_oob_bug.md`.

### Residuals fully adjudicated; TEC tstart/tend scan defect reported (not ported)
Follow‑up to the frame‑fix batch (`runs/inhouse_15tce_2026‑10‑26_framefix/`):
every remaining stat residual on the 15‑TCE anchored batch was decomposed
into (i) a **TEC‑side defect** in the `tstart/tend` window scan, (ii)
fit‑basin/epoch terms (the two fits land on slightly different (P, To) and
the stat is quantized on the cadence grid), and (iii) the small in‑house
fit‑stage difference (own LC/trapezoid; ≤0.30 pri units). **Zero unexplained
engine divergence remains.**

The scan defect (`code/modshift.cpp` L196‑L222): the window walk has an
accidental double `i++` (only even sorted‑array indices are examined), stops
at the first base sample it happens to visit, and mirrors when the blob is
found on one side. Evidence:
- `tests/agent/c_gate_sim.py` reproduces the as‑run binary's gates exactly
  (1:1 to 1e‑9) on 347538174‑alt, 38680052‑alt/med.
- **Invariance demo (347538174‑alt):** a 4 ppm deviant edge point sits at
  sorted index 1745 (odd) → invisible to the scan (nintrans 120 vs
  121 model‑faithful). Dropping one unrelated OOT base point (transit
  region byte‑identical, same P/To) flips the parity and moves the as‑run
  pri **210.3453896920 → 211.2359356895** (sec/ter/pos move too) — the
  statistic depends on dataset composition, not the transit.
- **38680052 (both pages, at the chain's epoch):** first‑base stop + mirror
  give a symmetric gate contradicting the pipeline's own model column
  (med gate to +0.025524 with no signal beyond +0.018258; alt gate
  +0.020127 vs signal to +0.023947); nintrans 4195/3307 vs 3606/3625;
  all other internals (tdepth, rmsmin, keep‑set, mid, scale) agree
  <0.1 %, so the entire pri gap (≈ ±11…−18 units) is the window.
- `tests/agent/d_gate_inventory.py`: at each page's own epoch the parity
  gate differs from the model‑faithful gate on **22/30 pages** (19 off by
  exactly one in‑transit point, 0.02–0.23 % pri; 3 different gate, equal
  raw count).

**User ruling (2026‑10‑26):** replicate TEC results, but where differences
stem from TEC bugs, **report them — do not port them into in‑house code.**
Accordingly `inhouse/` was **not** modified (model‑faithful in‑transit
window retained); the finding is written up for the TEC team in
**`inhouse/docs/tec_modshift_gate_bug.md`** (forwardable, with repro
scripts), and the adjudication + a guardrail exception are recorded in
`inhouse/docs/decision_inhouse_vs_tec.md` (§Engine‑parity adjudication,
guardrail 3).

Decomposition evidence (kept under `tests/agent/`): `b_decomp_38680052.py`,
`b_decomp_rest.py`, `ih_on_chainfile_IHepoch.py`, `modshift_dbg.cpp`
(instrumented C++ copy; `code/` untouched).

### 15×2 parity run 2 complete: full table matches the adjudication
`tests/agent/engine_check_all_15tce.py` (run 2, EXIT=0, 30/30 pages; JSON
`/tmp/opencode/engine_check_15tce_v2.json`): at the chain's (P, To) both
engines on the shared chain file —

- 26/30 pages: engine gap ≤ 0.38 (e.g. 156002449 med/alt 0.253/0.258 ≈ the
  predicted √(223/222) one‑point parity effect; 207425203, 219854519,
  299897516, 126733133, 70785910, 251878904, 64214215, 416368336,
  277507814 all ≤ 0.38);
- 347538174 med/alt: 0.91 / 1.18 at the locked epoch (parity/mirror
  manifestation there; the +0.86‑class engine gap at the in‑house epoch is
  the nintrans 121‑vs‑120 parity case from Evidence A);
- 38680052 med/alt: **17.7 / 18.5** at the chain's epoch (mirrored gate,
  nintrans 3606/3625 vs 4195/3307 — Evidence B).

Every residual unit on the batch is accounted for by (i) the reported TEC
scan defect, (ii) fit‑basin/epoch terms, (iii) the ≤0.30 in‑house fit‑stage
difference. No unexplained divergence.

### In‑house DO_SHIFT engine closed: two porting bugs found & fixed (`inhouse/`)
**347538174 MED Pri: in‑house 207.96 → 209.7954 vs TEC oracle 209.7608
(Δ +0.035, 0.016 %)**; 12938488 MED/ALT Sec: −19.3/−16.7 → **−4.1715/−3.2790**
vs TEC −4.1776/−3.2552 (Δ ≤ 0.024); 38680052 MED Pri gap narrowed from
−6.4 to **−1.83** (0.75 %). Root cause of the 347538174 gap: two
non‑faithful spots in the in‑house port of `DO_SHIFT` vs `modshift.cpp`
(the oracle), proven with per‑point accept/reject and pool‑membership
diffs against an instrumented C++ working copy
(`tests/agent/modshift_dbg.cpp`, prints only, `code/` untouched):

1. **Phase frame.** The port folded phase to a centred `[−0.5, 0.5)` frame;
   C++ uses `[−0.25, 0.75)` (modshift.cpp L540‑546). The frame is
   load‑bearing: the outlier‑rejection neighbourhood is a raw
   `|phase_i − phase_j| < window` test with a discontinuity at the frame
   wrap. The in‑house wrap sat at 0.5 P — on top of the secondary dip of
   this TCE — and broke the local median of the borderline point
   t=2729.588273 (in‑house rejected; C++ kept → 300 vs 299 removals,
   7608 vs 7609 kept), flipping the secondary argmin, the exclusion band and
   the OOT‑pool membership (pool rms 862.2 vs 854.7 ppm) → Pri. Fix:
   `_phase_c_unit` now uses the C++ frame, which also makes the TAT
   left/right split (`phase<=0 || phase>0.5`, L344 in C++) physically
   identical to C++.
2. **Pool‑value pairing.** C++ collects the residual of the *same* data
   point whose phase passed the band test
   (`data[i+midti].flux − data[i+midti].model`); the port paired the band
   test on `shph[k]=phase[k+midti]` with the residual of the *unshifted*
   index k. Fix: `rms_oot` now pools `all_resid[(k+midti)%n]`
   (modshift.cpp L831‑843). Also corrected a stale comment that claimed the
   C++ secondary “+period” pool clause was a precedence tautology — it is
   well‑formed (vacuous in the C++ frame).

Validation evidence (all scripts kept under `tests/agent/`):
- `rej_diff_347538174.py` + `modshift_dbg.cpp`: per‑point keep/reject tables
  joined by TIME — after the frame fix, 299=299 with **zero** flag or
  neighbourhood differences (was 1 flag flip at the in‑house wrap).
- `pool_diff_347538174.py`: the C++ pool multiset is reproduced **bitwise**
  (rms 854.7470 = C++ actual); the pre‑fix in‑house replica was 876.48.
- `frame_confirm_347538174.py`: fixed in‑house engine on the TEC
  `tess_trpzdfit` file → pri **209.7608377913** vs C++ **209.7608361940**;
  sec/ter/pos/fred/nintrans/chi2inlow/sec‑locations all agree to ≤ 7e‑7 and
  pool rms matches to 4 decimals. **Engine verified faithful to ~1e‑6.**
- `engine_split_38680052.py` + as‑is C++ To‑scan: fixed in‑house engine on
  the TEC file is within **0.03 %** of C++ on identical input (pri
  241.8694 in‑house vs 241.8046 C++ at the in‑house To) → the 38680052
  residual is **fit‑basin**, not engine: in‑house To 2036.441028 vs the
  TEC‑oracle To (≈2036.4399; this TCE’s pri moves ≈2 per ≈0.8 min of To).
- 15/15 batch re‑run `runs/inhouse_15tce_2026-10-26_framefix/` + gate
  `tests/agent/tec_ref_compare_15tce.py` (env‑overridable
  `PARITY_NEW/REF16/INH`): 12/15 TCEs now within **≤ 0.05 on all 11
  stats**; residual pri Δ 0.10–1.83 and TAT (lr) Δ 0.05–0.33 on 5 TCEs are
  fit‑basin class (each verified engine‑faithful where an oracle file
  existed).
- The in‑house fit seed 20261016→**20261026** (matching the user‑approved
  TEC‑oracle seed, commit `0cec43e`) is committed with this fix.

### Decision: in-house pipeline = production; TEC chain = oracle (user‑approved)
Project decision recorded in **`inhouse/docs/decision_inhouse_vs_tec.md`**: the
in‑house engine (`inhouse/`) is the production path for stats *and* page;
the TEC chain (`code/`, as‑is via `tec_chain_wrapper.py`) stays the
reproducibility oracle / regression gate. Consequences: (a) the 15‑TCE
parity harness re‑runs as a gate after any in‑house stat/fit/conditioning
change; (b) no TEC‑side "optimizations" — the one TEC‑source change stays
the user‑approved per‑TCE seed (`0cec43e`); (c) remaining stat gaps are
closed by **porting formulas** into `inhouse/` (347538174 Med Pri next,
then left‑right, then the 156002449 class); `modshift.cpp` may serve as a
second‑opinion oracle for those formulas but never as a runtime
dependency; (d) accepted residuals (22 s width; left‑right ~0.1–0.3) stay
accepted unless re‑opened with evidence.

### Code split: TEC chain in `code/`, in-house pipeline in `inhouse/`
- The in-house pipeline was separated from the TEC production chain, per
  project decision: TEC code stays untouched in `code/`; in-house code moved
  to `inhouse/`: `modshift_page.py`, `modshift_tess.py`, `trpz_fit.py`,
  `dvt_fluxes.py`, `tlc_model.py`, `tec_detrend.py`, `tec_page_wrapper.py`,
  `tec_products.py`.
- Wrappers kept with their pipelines: `inhouse/tec_page_wrapper.py` (in-house
  page stage), `code/tec_chain_wrapper.py` (TEC production chain).
- Import bootstraps added: `tests/conftest.py` (inhouse + code on sys.path),
  `code/tec_chain_wrapper.py` (inhouse CSV/product layer),
  `inhouse/tec_detrend.py` (TEC `smoothn` from `code/`).
- Live doc references updated (`README.md`, `scripts/setup_env.sh`,
  `inhouse/docs/tec_page_wrapper.md`, `inhouse/docs/modshift_page.md`,
  `inhouse/docs/running_tec_pipeline.md`).
- Test suite moved to `tests/agent/` (new AGENTS.md rule); the salvaged
  TEC-reference build scripts from `/tmp/opencode` were preserved there
  (see `tests/agent/README.md`).

### Policy: TEC references must come from the TEC pipeline as-is
User decision (2026‑10‑26): reference values for parity comparisons must be
produced by running the TEC production chain unmodified (driver + pgmcmc +
C++ `modshift`), not from hand-built staging. Consequences:
- `code/tec_chain_wrapper.py` becomes the official TEC-reference path and
  must be fixed to run on federated/multi-sector products (see Open items).
- The 10‑16/10‑25 manual staging recipes are demoted to **historical
  evidence** (preserved in `tests/agent/tec_ref_*.py`).

### `tec_chain_wrapper.py` fixed + validated on the anchor (official TEC‑reference path)
The TEC‑chain wrapper was rebuilt to run the production chain as‑is on
federated (multi‑sector) products, replacing the 10‑23 per‑sector
resolution that failed 15/15:
- **Run‑level (federated) resolution** — one DV XML + one federated DVT per
  run, resolved via the in‑house proven recipes (`resolve_seed_xml` +
  `tec_products.resolve_run_dvt`), not one product per member sector.
- **Production staging semantics** (`code/tec_make_params.py`): federated
  runs use `singlesector=False`, `sector=-1`, `tecdir=sectorS1-S2`,
  `resamp=1`; single‑sector runs use `sector=S`, `resamp=5`. The run's
  federated DVT is staged **once** under its production basename; `dvnum`
  comes from the DV product name. This is what makes the chain's
  `S{sector}` hand‑off (`dvts_bulk_resamp`→`S-1`, `ses_mes_stats`,
  `modshift_test`) line up.
- `--no-skyline` mode (the reference condition of the proven 10‑16 batch).
- `collect_outcomes` now finds the pages correctly: the C++ `modshift`
  emits **PDFs** under `spocvet/<tecdir>/S<sec>/<epic>/` (not CWD PNGs), so
  those are detected ⇒ job reports `ok-paged` (was a false `vetted-out`).
- **Anchor 64214215 (S14‑86, 00971) validated:** the full production chain
  (gather→dvts→SES→flux‑triage→`modshift_test 1`/`2`) runs clean and
  reproduces the TEC reference on **both** iterations — MED
  `42.92/6.62/2.90/1.82/2.21` and ALT `42.33/5.82/2.91/1.56/3.27` (verdicts
  `priGd=1 secGd=1`, Δ≈1e‑3 vs the 10‑16 reference row that matches the
  production TEC PDF 42.3). Evidence: `/tmp/opencode/chain_anchor_full/`,
  checker `tests/agent/tec_ref_verify_anchor.py`.
- **Finding — the TEC trapezoid fit is non‑deterministic (reproducibility
  bug).** `modshift_test` fits each TCE with `pgmcmc_run_minimizer(ioblk, 6)`:
  **6 Nelder‑Mead minimizations from random starts, with no random seed set
  anywhere in the chain**. Re‑running the *same* `modshift_test 2` on the
  *identical* flux + seeds gave ALT Pri = **42.33 (×8)** but also **40.89
  (×1)** and **33.37 (×1)** — the pipeline settles in a sub‑optimal local
  minimum on some draws. The in‑house deterministic fit and the production
  page both give ≈42.3, i.e. *that* is the correct mode. This is the concrete
  instance of the AGENTS.md "TEC fit sometimes different" known issue.
  *(Reported; no TEC-side change made, per the report-before-changing rule.)*
- **Conditioning ruled out:** the in‑house `dvt_fluxes.make_fluxes` alt flux
  and the chain's real SES `altDetrend` are bit‑equivalent on the anchor
  (mean|Δ|=3.6e‑08, corr=1.0, same 10 439 valid points, same ~1.8e‑3 depth),
  so the ALT variance is purely in the MCMC fit, not the conditioning or
  seed (AT depth 1942.23 ppm / epoch 2797.8173 / dur 1.1755 h are identical
  across in‑house, SES, and the chain).

### Parity state snapshot (15‑TCE anchor batch, matched inputs)
- In-house batches: `runs/inhouse_15tce_2026-10-25_ticksfix` (15/15, 30 PDFs;
  stats JSONs identical to `…_zoomfix` — the zoom fix is drawing-only).
- vs TEC reference (`runs/tec_chain_15tce_2026-10-23/`): DMM ≤ 0.086,
  OE ≤ 0.132, FA1 ≤ 0.05 across 30 TCE×iteration cells; verdicts agree in all
  30 cases.
- Residuals: 22 s / 0.33 % in-transit-width (fit/sampling level, accepted —
  documented in `runs/tecref_10-16-2026/README.md` § "Zoom-panel
  (tick-label) parity" and the 10‑23 COMPARISON doc); 156002449 med
  pri/TAT (open, see below).

### 15‑TCE seeded fan‑out: SES wall‑time timeouts found & budget raised
- **Non‑determinism fix (user‑approved):** `np.random.seed(20261026)` per TCE
  immediately before the trapezoid fit in `code/modshift_test.py` — same
  draws every run, algorithm‑neutral; validated deterministic (two re‑runs
  bit‑identical at 42.9170 MED / 42.3294 ALT) and matching the TEC
  reference. Commit `0cec43e`; catalogued in `inhouse/docs/tec_pipeline_issues.md`
  §1 (commit `4fd41a4` with the doc + the 15‑TCE comparison harness).
- **15‑TCE seeded run (`/tmp/opencode/chain_15tce_seeded/`, nproc 6):**
  8 jobs completed end‑to‑end with pages; **7 jobs died at `ses_mes` with
  `rc=None`, wall_s=600.01s — the wrapper's hard‑coded 600 s required‑step
  budget, hit exactly** (`summary.json` records `status FAIL` + timeout).
  These are **not** TEC vet decisions: the jobs were mid‑computation when
  cut (12938488's log ends mid‑detrend in `fluxts_conditioning.py:40`), and
  the same 7 include strong‑signal TCEs (277507814, 219854519: Pri ~95–110
  in the 10‑16 reference). The completed jobs took 132–590 s in SES (one at
  590 s — razor‑thin); under 6‑worker CPU contention several exceeded 600 s.
- **Fix:** `code/tec_chain_wrapper.py` now exposes `--req-timeout` (default
  600) and `--opt-timeout` (default 30) CLI flags (previously hard‑coded in
  `build_tasks`), and the 7 TCEs are being re‑run with `--req-timeout 3600
  --nproc 3` into the same job dirs (SES re‑computes; `ses_mes_stats` has
  no skip‑if‑exists logic; none of the 7 had modshift rows yet, so the
  fragile `OVERWRITE=False` resume path is not triggered).
- **Retry completed: 15/15 paged, 0 errors, 0 flux-triage vet-outs**
  (7/7 on the retry pass; per-job wall 646-2521 s, corroborating the SES
  wall-time finding). Records: `runs/tec_chain_15tce_seeded_2026-10-26/`
  (per-job artifacts: both modshift rows, both PDFs, trpzdfit records,
  flux-triage lines, step logs) + `parity_summary.json`.
- **Parity verdict (full 15-TCE, 30 cells):**
  - *S14-86 + S1-65 (9 TCEs):* the seeded as-is TEC chain reproduces the
    10-16 TEC reference to <= 0.06 on all five headline stats, and the
    in-house engine agrees with the TEC chain to <= 0.5 (anchor 6421421:
    <= 0.07). Only the accepted small residuals remain (left-right ~0.1-0.5;
    in-transit width 22 s / 0.33 %).
  - *S1-69 (6 TCEs):* the **10-16 manual reference is the outlier** - its
    Pri/OE sit ~20-180 (Pri) / ~10 (OE) below both the seeded as-is chain
    and in-house (e.g. 38680052 MED Pri 64.5 ref16 vs 243.7 chain / 250.1
    in-house). In-house agrees with the seeded chain within <= 1.7
    (38680052: 6.4). Per the as-is policy, the seeded chain is the
    reference; the 10-16 manual staging is historical evidence only.
  - ***156002449 pri/TAT residue - RESOLVED***: the earlier delta was an
    artifact of the unseeded/manual reference. Seeded as-is chain: MED
    Pri **112.37** (delta 0.47 vs in-house 112.84) and left-right
    **0.049** (== in-house 0.049); the "TEC ~102.6 / 1.24" figures were an
    unlucky 10-16 manual draw. Not an in-house fit gap.
  - *Remaining in-house gaps (next formula-port work, decision doc section
    3):* 347538174 MED Pri (in-house 1.84 lower; both TEC references agree
    at 209.76), 12938488 MED/ALT Sec (in-house -19.3/-16.7 vs TEC
    -4.2/-3.3; plus Pri -2.4/-2.5), 38680052 MED Pri (in-house +6.4, 2.6 %).

## 2026‑10‑26 (earlier)

- `6e50441` — **Zoom panels: gnuplot-faithful tick anchoring (TEC rule).**
  Ticks are integer multiples of the panel transit-width anchored at phase 0,
  clipped to `feat + 3*tstart/P .. 3*tend/P` (modshift.cpp
  L1075/1096/1116/1136/1162/1185 windows; L1076/1097/1117/1137/1160/1183
  ticks). Anchor page now reproduces the TEC reference to the printed
  decimals on all four zoom panels.
- `9252279` — zoom panels use the sampled-model width for ticks/window, as
  the C++ does.
- `e0b1c86` — aligned Sec/Ter/Pos zoom-panel drawing with `modshift.cpp`
  (windows, autoscale, labels).

## 2026‑10‑25

- `f251000` — **model-shift engine parity with C++ (DMM, TAT chi2, MAD
  window):** closed the DMM ≤ 0.086 / TAT ≤ 0.31 residual class vs
  `modshift.cpp` (30‑cell batch). Milestone: engine statistics parity at
  fit-level deltas only.
- `fc92d6f` — replaced broken tests with C++-grounded parity tests (the
  5-test `tests/agent/test_engine_parity.py` suite; live-compile
  `modshift.cpp` for the DMM golden check).
- Parity batch `runs/inhouse_15tce_2026-10-25` (IH25 in the 10‑23 comparison
  doc): established the 30‑cell DMM/OE/FA1 headline and the 31170374
  alt‑iteration verdict flip (8.44/1.80 → 4.69σ just under FA1; TEC misses,
  in‑house flags; med iteration agrees) — a 1 %‑threshold flip from the
  different trapezoids.

## 2026‑10‑23

- `215866e` — **chi2 fix: remove W\* factor from Rconst term.** Closed the
  secondary/tertiary chi-square deviation class in the 10‑23 batch (e.g.
  12938488 med sec −19.33 → the P/2-twin encoding; sec deltas across the
  batch dropped from ≤ 15 to ≤ 0.6).
- 10‑23 comparison assembled: `runs/tec_chain_15tce_2026-10-23/
  COMPARISON_vs_inhouse_2026-10-23.md` — per-stat max/mean deltas across
  IH16/IH23/IH25 for both DV vintages (00803/00810 for the six S1‑69 TCEs).
- 10‑23 chain-wrapper attempt **failed 15/15 at product resolution**
  (`failed_chain_wrapper_attempt_2026-10-23_summary.json`): per-sector
  product demands (73 sectors) vs federated per-run products in this
  environment. Staging recipes recorded in `tests/agent/`.

## 2026‑10‑16

- `504d71a` — **trapezoid model-builder parity: in-house port of the TEC
  chain's minimiser** (`trpz_fit.py`: chain's `pgmcmc_ioblk` layout,
  subsampled trapezoid model, `robust.mad`-weighted likelihood, bounded
  Nelder–Mead, RNG-seeded). Closed the ~2σ anchor Pri gap: in‑house 42.40
  vs chain 42.3 vs production TEC PDF 42.3 on the anchor (TOI‑3530), both
  grids. Milestone: the in‑house fit *is* the chain's fit.
- Anchor head-to-head: `runs/tecref_10-16-2026/` (6 pages, C++ vs in-house
  at identical conditioning + model; "Local sky caveat" — full chain with
  skyline legitimately vetted the single-candidate anchor out).
- 15‑TCE chain batch: `runs/tec_chain_15tce_2026-10-16/` (TEC reference for
  9 TCEs; 30/30 primary-verdict agreement vs in-house in the first batch).

## 2026‑10‑15 / 10‑14

- `b1b5f12` / `7690ecd` — `dvt_fluxes`: auto-normalise to the chain's
  ~10‑min point grid; drop skyline excision, keep sector re-leveling
  (faithful v0 anchor).
- `5bfa8f6` — hide absent Ter/Pos panels and markers, as TEC does.
- `4f9da54` — MAST v1 product path: run-dvt first, live search, engine
  robustness fixes.
- `3b644b2` — `--timing` mode with per-stage breakdown (both wrappers).
- `2b24b78` — docs: self-contained trpz model-builder + `--timing` mode.
- `f53771b` / `422bcb2` / `9cb7535` — row‑2 drawing: TEC convolved
  (model-shift) profile (black conv line, red 0‑line, steelblue FA1);
  single uniform `hspace`; bottom margin 0.055.
- `c4cce38` — gitignore `/runs` (batch output).
- `fa7b213` — local LLM (ollama + qwen3.5:9b) environment test
  (experimental; not part of the pipeline).

## 2026‑10‑13 (project start)

- `1f921b5` — standalone TEC modshift page for SPOC TCEs (first working
  port).
- `cad4b90` — complete modshift port (parity fixes, TOI‑3530 validation,
  page naming).
- `5436f09` / `9b53e0a` — docs: worked example (TOI‑3530, CLI‑seed vs
  XML‑seed runs) and TCE/sector/iteration-glossary corrections.
- `e41591e` — TCE‑list batch wrapper, page stats‑JSON, output-invariant fit
  optimization.
- `d77cfef` / `f3d639b` — mode-aware product families; newest‑SPOC-run
  selection; DV‑XML sector defaults; user product dirs.
- `244161b` — complete `pyproject.toml` + `uv.lock` pin + one‑command setup
  (`scripts/setup_env.sh`).
- `7c70cad` — `tlc_model.py` engine dependency added.
- `37bdb79` / `4732170` — TEC-chain wrapper + shared SPOC product layer;
  wrappers renamed by what they run (`tec_page_wrapper` /
  `tec_chain_wrapper`).
- `4191026` — AGENTS.md (ground-truth rule, known issues, batch command,
  branch policy).
- Earlier history (`5e0018c`…`491419d`, Sept–Oct 2026): per-sector SPOC TEC
  runs (S69–S75) that supplied the pipeline code in `code/`.

---

## Open items (as of 2026-10-26)

1. **`tec_chain_wrapper.py` fix + validation** - **DONE (2026-10-26).** The
   wrapper now runs the production chain as-is on federated products
   (federated run-level resolution, production multi-sector params,
   `--no-skyline`, corrected page detection) and validates on anchor
   64214215: MED and ALT both match the TEC reference / production page
   (see the 2026-10-26 milestone above). **Status: 15/15 paged
   (2026-10-26)** — full parity verdict and per-TCE deltas recorded in
   `runs/tec_chain_15tce_seeded_2026-10-26/` (README + `parity_summary.json`);
   `tests/agent/tec_ref_compare_15tce.py` is the regression gate.
2. **Decided (2026-10-26): fixed per-TCE seed.** User approved the
   deterministic-reference option: `np.random.seed(20261026)` per TCE added
   in `code/modshift_test.py` (the single TEC-source change in the repo;
   commit `0cec43e`). Two re-runs bit-identical (42.3294 ALT / 42.9170 MED).
   Upstream question stays open: production TEC remains unseeded — reported
   in `inhouse/docs/tec_pipeline_issues.md` §1/§5, no upstream change made.
3. **156002449 med pri/TAT residue - RESOLVED (2026-10-26).** The earlier
    delta (Pri IH 112.84 vs ~102.6; TAT IH 0.05 vs ~1.24) was an artifact
    of the unseeded/manual 10-16/23 TEC references, not an in-house fit
    gap: the seeded as-is chain gives MED Pri **112.37** (delta 0.47 vs
    in-house) and left-right **0.049** (== in-house). See the 2026-10-26
    verdict entry and `runs/tec_chain_15tce_seeded_2026-10-26/`.
4. **22 s / 0.33 % in-transit-width residual** - *accepted and documented*
    (2026-10-26): only 3rd-decimal sec/ter/pos tick labels shift; centres
    agree to 4-6 digits; pri/odd/even byte-identical.
5. **In-house DO_SHIFT engine gaps - RESOLVED (2026-10-26).** The porting
   bugs behind 347538174 MED Pri (207.96 -> **209.795** vs TEC 209.76,
   was 1.8 low), 12938488 MED/ALT Sec (-19.3/-16.7 -> **-4.172/-3.279** vs
   TEC -4.178/-3.255) and 38680052 MED Pri (-6.4 -> **-1.83**) are fixed in
   `inhouse/modshift_page.py` (phase frame + pool-value pairing; see the
   2026-10-26 milestone above). **Status: fit-basin class residuals only** -
   pri deltas 0.10-1.83 and TAT (lr) 0.05-0.33 on a few TCEs trace to
   in-house vs TEC fits settling ~1-2 min apart in To on multi-minima
   landscapes (38680052: 99 s; 277507814: 1.1-1.5), not to the stats
   engine, which is verified faithful to ~1e-6 (347538174) / 0.03 %
   (38680052) on oracle files.


## Branches

- `port-review-report-20261119` — the multi‑day modshift‑port pre‑deployment
  review report (P0–P5, 27 findings) + P3 test battery
  (`tests/agent/port_review_battery/`); merged to `main`, retained.
- `port-review-changelog-20261119` — the 2026‑11‑19 CHANGELOG entry recording
  that review; merged to `main`, retained.
- `fix-dmm-parity` — active feature branch (parity fixes `f251000` …
  `6e50441`, engine zoom/tick alignment, and this reorganization).
- `main` — integration target; direct pushes disallowed.
