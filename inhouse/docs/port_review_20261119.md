# Production port — pre-deployment review (2026-11-19)

**Purpose.** Final comprehensive review of the in-house modshift port
(`inhouse/*.py`, ~9.7 kloc) before it replaces the TEC stage counterpart for
generating the modshift page + statistics, in the search for logic bugs,
failure-mode weaknesses, and sub-optimized routines.

**Policy (agreed with the project owner, 2026-11-19):**
- **Report-first, then fix.** This pass makes **zero production-code
  changes**. Every finding gets severity, file:line, evidence, and a
  recommended action. Fixes happen later, per finding, on their own branch,
  each re-validated on the 1k parity suite.
- `code/` + `doc/` (TEC ground truth) are **read-only**. Anything that looks
  like a TEC-side defect is reported as an observation, never "fixed".
- TEC/production remains the statistical ground truth (barring confirmed
  TEC bugs, which are reported first).
- **Input semantics rule (owner-confirmed):** user-provided input data is
  authoritative and used as-is; if a product must be downloaded from MAST,
  the most recent reprocessing wins.
- Measured claims only; every repro pointer below is runnable.

**Parity gate for any later fix:** the 1k S14-86 relerror suite
(`runs/relerror_1k_tevmit_20261109/onek_tevmit_fullprec_relerror_cells.csv`,
18 353 defined cells; severity totals 12 633 / 3 639 / 2 081; plus the
5-band column sums 12 633 / 2 861 / 778 / 1 864 / 217 used by the figure
sets). Any numeric change must leave this suite unchanged.

**Evidence anchors for context** (known, explained families — a finding here
must be distinct from these to be new):
- 39-difference family adjudication: `runs/sme_family39_20261114/`
  (21 PROVENANCE + 5 ENGINE-SIDE + 1 NO-ASIS + 6 OE-adjacent + borderline).
- 5 TCEs with no port page in the 11-05 LC run: 374963778-p1,
  193627658-p5, 359677968-p1 (degenerate pinned fits; explained),
  455896112-p1 (flat), 102223217-p3 (no in-transit points).
- Zero-class conventions: `both_zero` (rel defined as 0.0), `denom_zero`
  (TEC prints 0, rel undefined; 7 of 18 360 cells).
- OE threshold: 2.8 default / 4.0 when the badge fired OE at SPOC SNR > 30.

**Working locations:**
- Findings: this document (written incrementally; PROGRESS TABLE below is
  the restart anchor — a resumed session reads the table and continues at
  the first not-done phase).
- Battery tests: `tests/agent/port_review_battery/`.
- Measurement artifacts: `runs/port_review_20261119/` (git-ignored).
- Git: branch `port-review-report-20261119`; committed after every phase.

---

## PROGRESS TABLE (restart anchor)

| # | Phase | Status | Evidence / notes |
|---|---|---|---|
| P0 | Architecture map + stage contracts | **done+findings:F1–F18** | this doc §P0.1–P0.5; 4 modules read in full (modshift_tess 986, wrapper 2032, tec_products 992, config 350) |
| P1.1 | Fit engine: `trpz_fit.py`, `tlc_model.py` | **done+findings:F1(corrected),F19** | §P1.1; full verbatim diff vs `code/` table; band speedup soundness proof; tlc_model ≤ 7e-11 vs analytic |
| P1.2 | 15-statistic engine: `modshift_page.py`, `tec_stats_table.py`, `smoothn.py` | not started | |
| P1.3 | Flux + conditioning: `dvt_fluxes.py`, `tec_detrend.py`, `tec_products.py` | not started | |
| P1.4 | Page + tier-flag emission: `modshift_page.py` (output half) | not started | |
| P1.5 | Product resolution / cache semantics (stale-cache shadowing, mixed-release) | not started | |
| P1.6 | Orchestration: `inhouse_page_wrapper.py`, `modshift_tess.py`, `config.py` | not started | |
| P2 | Integration seams (params, double-computation, flags→tier, output contract, input matrix) | not started | |
| P3 | Edge-case battery (`tests/agent/port_review_battery/`) | not started | |
| P4 | Sub-optimized routines audit (performance, parity-gated proposals only) | not started | |
| P5 | Findings finalization + severity re-grade + fix plan | not started | |

Status vocabulary: `not started` → `in progress` → `done` (→ `done+findings:N`).

---

## FINDINGS (living table — new findings appended, never renumbered)

Severity: **B** = block deployment, **M** = must-fix before wide use,
**m** = minor/robustness, **o** = observation (incl. TEC-side and
sub-optimality), **i** = info/context.

| # | Sev | Stage | Location | Summary | Evidence | Recommended action | Parity risk |
|---|---|---|---|---|---|---|---|
| F1 | M (latent) | fit→page (driver) | modshift_tess.py L852-858; modshift_page.py L1052-1078 | C1 = W1: `trpz_fit`→`None` → page from the **SPOC limb-darkened (TLS) model** built from the XML's b/rp/u (falls to the analytic trapezoid only when the XML lacks b or rp), exit 0, status `ok`; `"fit": null` + log only | P0.1 C1 / P0.2 W1 (P1.1 corrected the model identity) | mark result `degraded-no-fit`; decide decline-vs-fallback policy vs TEC (`modshift_test.py` behavior) | none if never fired (0/3 678 observed) |
| F2 | M | product resolution (wrapper/tec_products) | wrapper L601-642, L936-945, L1343-1390 | W2: stale shared cache shadows "most recent MAST reprocessing" (owner rule: MAST ⇒ newest wins); recorded, not enforced | P0.2 W2 | provenance check vs portal `pipelineTaskId`/`DVVERSN` or documented cache-pin at deploy | none (inputs-only) |
| F3 | M | orchestration (wrapper) | wrapper L1416-1447, L1116-1210 | W3: LC fallback on any one sector miss + partial-sector pages, still `ok`; consumer must filter `lc_fallback` | P0.2 W3 | opt-in flag `--allow-lc-fallback` or distinct status; deployer runbook note | none (inputs-only) |
| F4 | M | orchestration (wrapper/driver) | modshift_tess.py L982; modshift_page.py L1113-1114; wrapper L1484-1486 | W4: clean rejects (flat gate etc.) = uncaught exception → `error`, indistinguishable from infra failure; no `declined/flat` class | P0.2 W4 | driver exits distinct codes (e.g. 3 = clean decline); wrapper maps to `status="declined"` | none |
| F5 | m | driver CLI | modshift_tess.py L291-292 | C2: `--tic --sector` MAST fetch hardcodes `family="2min"` (standalone path; wrapper unaffected — always passes `--dvxml`) | P0.1 C2 | parameterise family from `--mode`/product | none |
| F6 | m | driver | modshift_tess.py L122-129 | C3: `_open_xml` sniff handle never closed (fd leak per call) | P0.1 C3 | close after sniff | none |
| F7 | m | driver (LC path) | modshift_tess.py L396-406 | C4: `_median_condition` `except Exception: return flux` (silent no-op conditioning; DVT path unaffected) | P0.1 C4 | catch + log, or narrow | none |
| F8 | m | orchestration (wrapper) | wrapper L1562/L1811 vs tec_products L520-562 | W5: `--retries` stored + manifested but never passed to any download call (fixed internal retries) | P0.2 W5 | thread the value through, or drop the knob | none |
| F9 | m | orchestration (wrapper) | wrapper L1885; greps (no OMP/BLAS in `inhouse/`) | W6: no BLAS/OMP pinning; N workers × core-count threads oversubscribes shared nodes (perf only) | P0.2 W6 | cap threads = floor((cores×0.9)/nproc) in the driver env | none |
| F10 | m | orchestration (wrapper) | wrapper L1250 vs L1259; L1885-1890 | W7: worker-external exception (e.g. `makedirs` on broken fs) aborts whole batch without summary write | P0.2 W7 | wrap the call loop; write partial summary on abort | none |
| F11 | m (latent) | product resolution (wrapper) | wrapper L934-952, L1287-1290 | W8: per-sector-scoped seed XML from user dirs/cache silently shrinks `data_sectors` without flag | P0.2 W8 | flag when seed XML covers < run range; battery test (P3) | possible (different flux input) — gate on 1k |
| F12 | i | product resolution (wrapper) | wrapper L1352-1362 | W9: per-sector FITS exact-name attempt from seed run_ts usually 404s (harmless round-trip) | P0.2 W9 | optional: skip when run_ts known run-scoped | none |
| F13 | i | product resolution (wrapper) | wrapper L723-750 | W10: `sectorsObserved` position-LUT decode (leftmost=sector 0); verified vs 47 SME rows; P2: re-check against TEC `gather_tce_fromdvxml.py` | P0.2 W10 | verify at P2 | potential (wrong sectors) — gate on 1k |
| F14 | M (latent) | product resolution (tec_products) | tec_products L96-116, L288, L804; wrapper L688-690 | T1: `name_sectors` loose digit-run matcher absorbs per-product numbers ≤600 as phantom sectors → (a) exact-run portal selection skipped, (b) wrong-sector product possible; measured repro: `-0055_dvr.xml` → {14,55,86}; 1k run clean (dvnum 971) | P0.3 T1 (repro) | sector tokens via structured `-s(\d{4})-` match; exclude per-product tail numbers | none (inputs-only) |
| F15 | m (ops) | product resolution (tec_products) | tec_products L596-631 | T2: transient empty MAST result cached for process lifetime (no TTL) → worker's MAST discovery dead for that TIC for the rest of the batch | P0.3 T2 | TTL or do-not-cache-empty; retry on re-request | none |
| F16 | i | product resolution (tec_products) | tec_products L982; wrapper L687-691, L832-836 | T4: dual cache layout (`tess_phot_<tic>/` vs `cache/mast/`); `discover_sectors` misses the flat one | P0.3 T4 | unify or document | none |
| F17 | i | config/engine seam | config.py L50-142 vs `cfgget` literals | T5: dual-source parity literals (documented); drift = silent parity break → P3 automated cross-check battery | P0.3 T5 | automated grep/AST check in `tests/agent/port_review_battery/` | gate on 1k |
| F18 | i | config (model fallback) | config.py L120; modshift_tess.py ephemeris read | G1: `limb_u_default [0.5,0.35]` used only when the DV XML lacks limb-darkening; verify the 1k population never hits the default (all XMLs carry `allTransitsFit` limb params) | P0.4 G1 | confirm at P2 against the run's XMLs | n/a (verified) |
| F19 | M (documented) | fit engine (depth seed) | modshift_page.py L1400-1417; code/modshift_test.py L466 | depth seed: chain **always** uses the tce-seed depth (`at_depth` from tce.h5; bounds 0…10×seed); the port adds a dip-estimate branch that fires only when the DV-XML depth is ≤ 0 (never in the 612 both-paged cells — all have positive XML depths). Population case: **342332827-p2** XML depth = 0 ppm → port dip-seeded, fit pinned at its 10× bound (255 197 ppm; Pri 0.44, Sec 33.6, FRed 0.227), page emitted; **TEC did not page this TCE** (`no_tec/NO-REPORT` in the 1k cells CSV). So for this class the divergence decides the paging population, not just a value | P1.1 + repro evidence in §P1.1; 1k cells CSV row 342332827 | align policy: decline depth≤0 TCEs (TEC-consistent, keeps the 612-cell suite untouched) or document as a known port-extra | none for the both-paged 612 (suite gate) |

*Severity vocabulary: M-deploy-class findings above are "must decide before
deployment"; none are known-active on the current TCE population (the 1k run's
pages are unaffected where noted). P5 re-grades all rows.*

---

## P0 — Architecture map and stage contracts

### P0.1 Per-target engine driver — `inhouse/modshift_tess.py` (read 2026-11-19, 986 LOC)

**Contract.** Inputs: DV-XML ephemeris (SPOC namespace: `orbitalPeriodDays`,
`transitEpochBtjd` stored reduced BJD−2457000, `transitDurationHours`,
`transitDepthPpm`, planetCandidate `observedTransitCount` +
`trialTransitPulseDurationInHours`, `limbDarkeningModel` coefficients) **or**
manual overrides; LC from one of: (a) `--chain-lc-dir` (TEC sesMes products
`{tess_sesmes|tess_dvts}_{TIC16}_{PN}.h5d` — the definitive parity source),
(b) `--dvt` SPOC DV time-series (pipeline-exact fluxes, TEC native time ref
BJD−2457000), (c) `--lc` user file (2/3-col; 3rd col auto-detected as model
iff median≈1.0 with spread), (d) MAST via lightkurve. Config: bundled
`inhouse/config.yaml` or `--config`; resolved config snapshotted to
`<stem>.config.yaml` (source git commit + timestamp + override count) and
embedded in `.stats.json`.

**Flow.** ephemeris → flux conditioning (DVT path: `dvt_fluxes.make_fluxes*`
validData mask, epoch anchor TEC-native; LC path: `_median_condition` for the
`_med` branch) → **two trapezoid fits** (`ms.trpz_fit`, one per branch:
iteration 2 = alt/`_alt` page is the PRIMARY output; iteration 1 =
`_med` sibling) → **two pages** (`ms.make_modshift_page`) each writing
`<stem>.pdf` + `<stem>.stats.json` (fit params, full stat vector, flags
red-set, resolved config). `_match_time_ref` picks the LC time reference
(BJD-TDB / reduced / MJD) by "which base puts a transit inside the span with
smallest |k|" — sound: the base closest in days wins; ambiguous only if the
span width approaches 57 000 days (not a realistic case).

**Candidate findings (severity assigned after P1/P3 verification):**

| cand | Sev? | What | Location |
|---|---|---|---|
| C1 (=F1) | M? | **Fit-failure fallback:** if `ms.trpz_fit` returns `None` (not raises), `_one_page` falls back to the caller model and, on the DVT/LC production paths that model is **None** → `make_modshift_page(model=None, depth_ppm=SPOC depth, b, rp, u, law)` renders a page whose stats sit on the **SPOC ephemeris model, not a fit** — while the wrapper would still classify the TCE as paged/ok. Only `.stats.json` `fit: null` reveals it. Needs: (a) does `trpz_fit` ever return None vs raise, (b) does TEC's `modshift_test.py` have an analogous fallback (ground truth), (c) is the status distinguishable | modshift_tess.py L852-858; stats L486 |
| C2 (=F5) | M? (deployment) | MAST DV-XML fetch hardcodes `family="2min"`; a 20-min cadence deployment would pull/pattern-match the wrong product family (or fail to the astroquery fallback) | modshift_tess.py L291-292 |
| C3 (=F6) | m | `_open_xml` opens the file to sniff the magic bytes and never closes that handle (per-call fd leak; also re-opens for parse) | modshift_tess.py L122-129 |
| C4 (=F7) | i | standalone `--lc` path only (DVT path unaffected): `_median_condition` swallows *all* exceptions with `except Exception: return flux` (silent no-op conditioning) | modshift_tess.py L396-406 |
| − | ok | verified *not* a bug: `_median_condition` in-transit protection mask is applied in sorted-position order consistently (`ap[order]`), correct even for unsorted input LCs | L408-415 |

### P0.2 Batch driver — `inhouse/inhouse_page_wrapper.py` (read 2026-11-19, 2 032 LOC)

**Contract.** CSV of TCE rows (`uid,target_id,sector_run,mode[,planet,sectors]`)
→ one job per unique (tic, run, planet, mode). Per job:
(1) **seed XML** — first XML (user dirs → MAST cache → live MAST) in the run
range, newest sector first, that carries the TCE (`xml_has_planet`); same-mode
family pass first, any-XML pass flagged `seed-family-fallback`; the MAST path's
mechanism (0) (`tec_products.resolve_run_product`) resolves the *exact run*
(newest reprocessing of that run) before per-sector candidates;
(2) **data sectors** — `--sectors` user override > DV-XML `sectorsObserved`
(position-i LUT, leftmost char = sector 0, cross-checked against
`differenceImageResults` on 47 SME rows) > per-planet
`differenceImageResults` (flagged `sectors-from-differenceImageResults`) >
local+MAST auto-discovery (flagged `sectors-auto-discovered`);
(3) **flux products** — prefer the run's single *federated* dvt
(`tec_products.resolve_run_dvt`), else per-sector dvt/vt FITS (user dirs →
cache → MAST exact-name → portal search → astroquery), family-pass-strict with
any-family fallback flagged `fits-family-fallback`; if any sector's FITS is
missing → **LC fallback** (2-min SPOC LCs federalized to one (time, flux)
`.npy`; `lc_fallback=True` + note; missing LC sectors omitted, `_missing_sectors`
recorded, job proceeds);
(4) driver launch (`modshift_tess.py`, `cwd=inhouse/`, per-job wall timeout,
log per job); (5) post-run: page/stat existence scan, `timing.json` fold-in,
status `"ok"` = (returncode 0 AND pages non-empty) else `"error"`; batch outputs
`summary.json` (run manifest first: inputs, config snapshot+tally, git
identity, timing distribution) + `modshift_stats.csv` (documented `#`-header
mirroring the manifest; one row per TCE, alt_/med_ 15-stat columns, failures
column; write failure = warning only).

**Candidate findings (severity finalised at P5):**

| cand | Sev? | What | Evidence |
|---|---|---|---|
| W1 | M (deploy semantics, latent; **not observed** in the 2026-11-05 / 2026-11-08 1k runs — `"fit": null` count = 0 of 1 688 + 1 990 stats.json) | **Fit-failure → `ok`:** if `trpz_fit` returns `None` (min points < 20, or `pgmcmc_model` err/invalid), the driver falls back to the SPOC-ephemeris trapezoid model (all production paths start with `model=None`) and still exits 0 → wrapper status `ok`, page pair rendered; only `.stats.json` `"fit": null` + a log warning distinguish it. One page of a pair can silently use a *different model source* than the other (fit None on alt, ok on med) | modshift_tess.py L852-858, L865-868; modshift_page.py L1397-1398/1496-1498; wrapper L1483 |
| W2 | M (deploy semantics) | **Stale-cache shadowing "most recent":** user dirs → cache hit *always* short-circuits MAST. The owner's rule is "MAST-sourced ⇒ most recent reprocessing wins"; the shared cache is a MAST artifact, so a stale cached reprocessing of a TIC/sector will be served without ever asking the portal. Provenance is *recorded* (`fits_detail.family/dversion`, `seed_task_id`) but not *enforced* | wrapper L936-945 (seed XML), L1005-1040, L1343-1390 (FITS); `find_file_in_dirs` L601-642 |
| W3 | M (deploy semantics) | **LC fallback + partial-sector pages still `ok`:** any one sector's FITS miss flips the *entire job* to the 2-min-LC flux source (different conditioning than the dvt/production flux — the code itself flags this), and LC-missing sectors are simply *dropped* while the job still completes `ok` with `_missing_sectors` recorded. A consumer filtering only on `status=="ok"` gets a different-scientific-input page as if it were the production one | wrapper L1416-1447, L1116-1210; note L1437-1443 |
| W4 | M (ops semantics) | **No `declined/flat` status class:** the driver's clean rejects (e.g. the flat-model gate, `make_modshift_page` raising) surface as an *uncaught traceback → exit 1 → `"error"`*, indistinguishable from an infrastructure failure in `summary.json`; the earlier `paged/flat/error` tallies were derived by log parsing at analysis time. For deployment the TCE populations (81 silent + 250 FT-no-pass in the 1k) are *expected* outcomes, not errors | modshift_page.py L1113-1114; modshift_tess.py L982 (main returns 0 only on full success, exceptions propagate); wrapper L1484-1486 |
| W5 | m | **`--retries` is decorative:** the CLI value is stored in the task dict + manifest, but no download call in the pass reads `task["retries"]`; actual retry behaviour is fixed inside `tec_products` (`_portal_call` retries=4, `_http_get` `RETRIES_DEFAULT`) | wrapper L1562 (store), L1659 (manifest), L1811 (CLI); tec_products.py L520-562, L815-902 |
| W6 | m | **No BLAS/OMP thread pinning anywhere in `inhouse/`:** N pool workers × numpy default threads (≈ physical cores) → oversubscription (10 workers × 72 threads on the GH node ≈ 720 BLAS threads). Prior runs pinned it externally (11-08 DVT run: 6 BLAS threads via env). Deployment relying on bare CLI defaults will thrash on big shared nodes (perf, not correctness; AGENTS 10 % headroom rule) | greps: zero OMP/BLAS refs in `inhouse/*.py`; wrapper L1885 (`ProcessPoolExecutor(nproc)`) |
| W7 | m | **Batch abort on worker-external exception:** `run_one_page`'s internal `try` starts at L1259; an exception before it (e.g. `os.makedirs(out_dir)` at L1250 on a full/broken filesystem) propagates through `fut.result()` (L1888) and kills the whole batch with partial (unwritten) summary | wrapper L1250 vs L1259; L1885-1890 |
| W8 | m (latent) | **Seed XML sectors-scope:** `resolve_seed_xml` takes the first planet-carrying XML, newest sector first. If that XML is *per-sector* scoped (not the run's federated XML), `sectorsObserved` covers only its sector(s) → `data_sectors` silently shrinks with `sector_source="dv-xml sectorsObserved"` and no flag. The MAST path is guarded (mechanism 0 = exact run); the risk is user-dir/cache content only | wrapper L934-952, L1287-1290; battery test planned (P3) |
| W9 | i | Per-sector FITS "fast path" builds exact-name candidates from the *seed XML's* `run_ts`; per-sector 2-min SPOC products normally carry their own (different) reprocessing stamps, so this attempt usually 404s before the correct portal-search path runs (harmless; one wasted round-trip per miss) | wrapper L1352-1362 |
| W10 | i | `sectorsObserved` decoded as a **position-LUT** (leftmost char = sector 0), explicitly NOT binary; the two encodings agree on all 47 SME-batch rows (per the docstring); direction to be re-verified against `code/gather_tce_fromdvxml.py` at P2 | wrapper L723-750 (docstring cites the 47-row cross-check) |
| − | ok | verified: `find_file_in_dirs` keeps the owner semantics for *user* dirs (first dir with a match wins, newest-in-dir by `pipelineTaskId`/`DVVERSN` → mtime → name); `lc_fallback_product` correctly ignores a 3rd sector-ID column, drops non-finite points, sorts by arrival time | wrapper L569-598, L1186-1206 |

### P0.3 Shared product acquisition — `inhouse/tec_products.py` (read 2026-11-19, 992 LOC)

**Contract.** Single acquisition path for both wrappers, per (TIC, sector,
kind): user dirs (recursive walk, stat-free name pre-filter) → product cache
→ live MAST: (a) portal exact-name download endpoint
(`…/Download/file/?uri=mast:TESS/product/<name>`, atomic `.part` + `os.replace`,
no search index needed), (b) astroquery search fallback. Recency keys:
`pipelineTaskId` (XML), `DVVERSN` (FITS), `_prod_recency` (MAST names: run-ts
then per-product num; FFI = (0,0) → portal-order ties). Authoritative rule
(`resolve_run_product`): the run in the TCE table is fixed; "newest" only
disambiguates reprocessings of that *same* run.

**Candidate/verified:**

| cand | Sev? | What | Evidence |
|---|---|---|---|
| T1 | M (latent; **not observed** — 1k run: 320 run products, dvnum uniformly 971, zero per-product numbers ≤ 600; risk materialises for old reprocessings / LC lcnums with small numbers) | **`name_sectors` loose matcher absorbs per-product numbers:** it extracts 1–4 digit runs (1–600) anywhere in the name, so a dvnum/lcnum in [1,600] becomes a *phantom sector*. Verified empirically: `tess2025245102025-s0014-s0086-…-0055_dvr.xml` → sectors {14, 55, 86}; `…-0512-s_lc.fits` → {55, 512}. Two failure directions: (a) the run's XML/dvt **fails** `resolve_run_product`'s `name_sectors(fn) != {run}` test → the authoritative run selection is skipped; (b) `find_product_in_dirs` may serve a file to a sector request equal to its dvnum/lcnum (wrong-sector product). Affects wrapper sector auto-discovery (`_available_sectors_local`) too | tec_products L96-116, L288, L804; wrapper L688-690; measured repro in this doc §P0.3 |
| T2 | m (ops) | **Empty MAST portal result is cached with no TTL:** `mast_tic_observations` caches a transient empty product list for the process lifetime (the pool workers live for the whole batch) → every later lookup for that TIC in that worker silently skips MAST discovery for the rest of the run | tec_products L596-631 |
| T3 | i | FFI recency tie-breaks are portal-order-dependent (`_prod_recency` = (0,0) for all FFI names, `mast_latest_product` keeps the first on ties) | tec_products L680-692, L739-743 |
| T4 | i (layout) | Two cache layouts coexist: wrapper per-target `cache/tess_phot_<tic>/` vs `resolve_product`'s flat `cache/mast/`; recursive cache scans find both, but `discover_sectors` only scans the per-target subdir (future discovery of LC fallback products in `cache/mast` would miss them) | wrapper L687-691, L832-836; tec_products L982 |
| T5 | i (dual-source) | Engine fallback literals are a *second* copy of the `DEFAULTS` (e.g. `flag_dmm_max 1.5`, `flat_model_gate 1e-10`); intentional and documented, but a drift between the two is a silent parity break — P3 battery: automated `cfgget`-literal vs `DEFAULTS` cross-check | config.py L50-142 vs all `cfgget` literals in the engines |
| − | ok | verified: atomic downloads (`.part` → `os.replace`), `download_mast` size>0 re-use, recency ordering key, strict-vs-relaxed family passes, FFI/2-min naming regexes against real names, `resolve_run_dvt` exact-basename pairing (`…-00971_dvr.xml` → `…-00971_dvt.fits`) | tec_products L437-446, L569-743, L815-913 |

### P0.4 Configuration — `inhouse/config.py` (read 2026-11-19, 350 LOC)

**Contract.** `DEFAULTS` = the parity-verified values (explicit "do not
change without re-paring"); YAML `load_config` hard-errors on unknown keys /
type errors (a silently-ignored typo would corrupt a parity run — accepted
design trade-off: partial files allowed, absent keys take defaults);
`_`-prefixed provenance keys (`_meta` from `snapshot_config`) are preserved
unvalidated; every page embeds the fully-resolved config + source + git
commit (`.stats.json["config"]`, `<stem>.config.yaml` sibling, and the
run-level `run.config.yaml`).

| cand | Sev? | What | Evidence |
|---|---|---|---|
| G1 | i | `DEFAULTS` includes `model.limb_u_default [0.5,0.35]` quadratic — used only when the DV XML carries no limb-darkening; parity of that specific knob against TEC's SPOC-derived values is an input-side question (TEC gets u from SPOC fits in the XML, as we do) — verify at P2 that the port never *uses* this default on the 1k population (all XMLs carried `allTransitsFit` limbDarkeningModel) | config.py L120; modshift_tess ephemeris read (L799-813) |
| − | ok | verified: strict key/type validation incl. bool-vs-number, matrix-shape checks, `overrides_count` (manifest "N knobs != defaults"), snapshot round-trip (`_meta` preserved), defensive `cfgget` for hand-built sections | config.py L171-219, L290-297, L320-350 |

### P0.5 Stage map and TEC correspondence (summary)

```
CSV rows ─▶ WRAPPER (inhouse_page_wrapper)          job = (tic, run, planet, mode)
             ├─ product resolution: tec_products (user dirs → cache → MAST)  §P0.2 §P0.3
             ├─ seed DV-XML ─▶ ephemeris (modshift_tess._read_eph: period, epoch
             │    (sectorsObserved LUT / differenceImageResults)   BJD-2457000, T14, depth, b/rp/u, law, snr)
             └─ driver subprocess (modshift_tess.main)
                 ├─ conditioning: dvt_fluxes.make_fluxes  [dvts 1+LC_DETREND → flux_med;
                 │                sesmes smoothn edge-detrend → flux_alt]   (TEC: fluxts_conditioning.py)
                 │                or driver _median_condition (LC path only)
                 ├─ fit: modshift_page.trpz_fit → trpz_fit.py (pgmcmc port)  (TEC: pgmcmc.py + modshift_test.py)
                 ├─ stats + render: modshift_page.make_modshift_page
                 │    (pri/sec/ter/pos scans, FRed pool, FA1/FA2 trials,
                 │     Odd-Even, DMM, Shape, TAT via smoothn.convolve,
                 │     cell table via tec_stats_table)              (TEC: modshift.cpp + tlc_model)
                 └─ outputs: <stem>_{alt,med}.pdf + .stats.json (_write_page_stats, _flags)
             wrapper: summary.json (run manifest) + modshift_stats.csv (modshift_stats_csv)
tier/flags downstream: TEC rank_tces.py (NOT part of the port; P2 replays vs runs)
```

*P0 complete — all four driver-cluster modules read in full + the config
layer; findings F1–F13 (+F14–F17 below). P1.1 (fit engine) next.*

#### P0.5 addendum — findings F14–F18

The following living-table rows correspond to the P0.3/P0.4 candidates above
(T1, T2, T4, T5 → F14–F17; G1 → F18) and are appended to the living table
above this section. (F19 was added from P1.1.)

---

## P1.1 Fit engine — `inhouse/trpz_fit.py` (680 LOC) + `tlc_model.py` (218 LOC) + `modshift_page.trpz_fit` glue (read 2026-11-19)

### Verbatim-diff result vs the chain (all PASS)

Function-by-function diff of the port against `code/pgmcmc.py` +
`code/modshift_test.py`:

| Port function | Chain source | Diff result |
|---|---|---|
| `pgmcmc_one_mcmc_step` | pgmcmc.py L65-120 | verbatim (RNG draws: 4×`randn` + conditional `rand` per free param — replay fidelity critical, see below) |
| `pgmcmc_setup` | pgmcmc.py L472-572 | verbatim **except** the debug-figure block (pgmcmc.py L541-546) and `pgmcmc_save_state` (L570) — both provably inert in the chain: the chain driver sets `ioblk.parm.debugLevel = 3` at L438 **then `= 0` at L487 before** `pgmcmc_setup` (L495), so the figure/print branches never run in the production chain. Port omits them; faithful |
| `boundedvals` / `unboundedvals` | pgmcmc.py L775-814 | verbatim (logistic map, same prints on non-finite) |
| `pgmcmc_run_minimizer` | pgmcmc.py L816-881 | verbatim; tolerances 1e-5/1e-5/2000/2000 lifted to kwargs with the same parity defaults; 6 starts |
| `minimizer_likehood` | pgmcmc.py L883-890 | verbatim |
| `phaseData` / `trapezoid` | modshift_test.py L48-89 | verbatim (incl. the `bigT==littleT` → `depth/0` branch: both sides produce inf that `np.where` discards because the branch condition is empty — parity, no NaN in `modellc`) |
| `pgmcmc_model` | modshift_test.py L91-140 | verbatim **plus** the 2026-11-01 parity-preserving band speedup (below) |
| `pgmcmc_likehood` | modshift_test.py L142-181 | verbatim **plus** the same speedup (precomputed `fitdata` index + normlc/errData slices; `likecount++`, chi2, log10, best-tracking identical) |
| `pgmcmc_calcvals` / `pgmcmc_physvals` / `pgmcmc_prior` | modshift_test.py L188-284 | verbatim (littleT = ratio×BigT at index 4; bounds = calcval+physval double check; flat log-prior) |
| ioblk build (seeds, bounds, sampleit, fitdata, fixed, errData, scls) | modshift_test.py L432-490 | matches 1:1 (samplen 15; cadlen median-diff; fitregion 4; sampleit =\|phi\|<1.5·T/P; fitdata =\|phi\|<4·T/P and ≤0.25; fixed [1,0,0,0,0]; seeds [Per, To, Depth/1e6, T14, 0.3·T14]; bounds Per±0.1 / To±T14 / 0…10·depth / 0.1T14…3T14 / ratio≤1); `np.random.seed(20261026)` **before** setup, setup before the 6-start minimizer — same order as chain L428→L495→L497 |

### Band speedup — independent soundness analysis (the one genuine deviation)

`_perf_precompute` restricts the trapezoid evaluation to
`|phase(t, seed_To)| ≤ (to_shift + ½·BigTmax + cadlen)/P`, where the chain
evaluates the full light curve and relies on the trapezoid returning exactly
1.0 outside `|t−To| ≤ ½·BigT`.

- Excluded points get model 1.0 in **both** codes **iff** no minimizer
  iterate puts them in support. With To ∈ [seed−to_shift, seed+to_shift]
  and ½·BigT < ½·`physval_maxs[3]` (logistic bounds), a point is in support
  for some iterate only if its **circular distance** from seed_To
  (≤ ½·cycle, exactly what `phaseData` returns) is `≤ to_shift + ½·BigTmax`.
  The circular-distance triangle inequality (`d(t,To) ≤ d(t,seed)+d(seed,To)`)
  makes the band test necessary-and-sufficient. The `+ cadlen` margin covers
  subsampled offsets (≤ cadlen/2 each side; the chain's block spans ±cadlen/2
  around the sample point). ✓ Sound for all NM iterates (bounds are fixed).
- Residuals sum the **same** index set (`fitdata & band` ⊃ `fitdata` outside
  the band only where the model is identically 1.0), same summands, same
  order → bit-identical chi2 per evaluation → identical NM trajectory. ✓
  (Consistent with the 2026-11-01 verification probe
  `tests/agent/probes/perf_fit_equiv_check.py`, incl. the near-tie 441808642.)
- One standing assumption: `P ≫ duration` (a ½-cycle point is far from
  support: needs ½P > to_shift + ½·BigTmax = 2.5·T14, i.e. P > 5×T14).
  Holds for TESS TCEs (T14 ≤ few hours, P ≥ hours–years); a TCE with
  P < ~5×T14 is not in this population. **Noted as a standing assumption,
  not a finding** (the 1k suite would catch drift if it ever fired).

### `tlc_model` (fallback-page model only)

`occulted_fraction` verified against an **independent analytic annulus
integration** (scipy.quad) for all 8 limb-darkening laws at 6 (z, p)
combinations (central, partial, out-of-transit): agreement ≤ 7e-11.
Used only when `make_modshift_page(model=None, b, rp)` (the F1 fit-failure
fallback and any b/rp-carrying no-model call) — **not** in the fitted
trapezoid path that produces the parity-verified statistics. Verified OK.

### Depth seed — divergence from the chain (finding F19)

Chain: depth seed is unconditionally `at_depth` from `tce.h5`
(modshift_test.py L466; bounds 0…10×seed). Port: same value when the DV-XML
depth is > 0 (always true for the 612 both-paged TCEs — confirmed by the
1k suite), but a **dip-estimate branch** takes over when the XML depth ≤ 0
(modshift_page.py L1400-1417). Empirical case: **342332827-p2**
(XML depth 0 ppm): port fit pinned at its 10× bound → 255 197 ppm depth
page; TEC's side is `no_tec/NO-REPORT` (TEC did not page this TCE). → F19.

### Noted (no finding)

- `mode(model)` vs C++ `1.0` subtraction on the fitted trapezoid: the model
  is 1.0 out of transit (trapezoid) so the two coincide for the fit path;
  the F1 fallback (TLS model) is likewise 1.0 OOT. P1.2 will re-verify the
  baseline handling in the stat engine.
- `period/epoch` truncated to `%.6f` inside the page engine
  (modshift_page.py L1093-1094) to replay the C++ invocation constants
  (`modshift_test.py` L528-529 `{:f}`) — verified in place; exercised by the
  427240420 p1 probe (927.0887 replay) cited at L1087-1092.

---

*P1.1 complete — findings: F1 (corrected), F19. P1.2 (15-stat engine:
`modshift_page.py` stat core, `tec_stats_table.py`, `smoothn.py`) next.*
