# Production Readiness Plan — In-House Modshift as the Production Replacement for TEC

Date: 2026-11-02 (status: **planning**; Phase 0–1 active)
Companion docs: [`sme50_modshift_parity_report.md`](sme50_modshift_parity_report.md) (baseline evidence),
[`decision_inhouse_vs_tec.md`](decision_inhouse_vs_tec.md) (decision record), [`../tec_issues/`](../tec_issues/) (report of TEC-side
issues, never ported), [`../running_inhouse_pipeline.md`](../running_inhouse_pipeline.md) / [`../running_tec_pipeline.md`](../running_tec_pipeline.md)
(execution runbooks).

## 1. Goal and scope

**Goal.** Produce the evidence that the in-house modshift engine can replace the
TEC chain's modshift stage in production: for every SPOC TCE on which TEC currently
publishes a modshift page, the in-house engine publishes (a) a page, and (b) the 15
statistics (Pri, Sec, Ter, Pos, FA1, FA2, FRed, Pri-Ter, Pri-Pos, Sec-Ter, Sec-Pos,
Odd-Evn, DMM, Shape, TAT) × {alt, med} that are either indistinguishable from TEC's
within the agreed tolerance, or different only in ways that are classified,
root-caused, and signed off.

**Scope.** SPOC TCEs, 2-min and FFI, single- and multi-sector runs. The in-house
engine runs strictly *faster* (already demonstrated, ~128×, §2.4). Out of scope:
changing any TEC behavior in [`code/`](../../../code/)/[`doc/`](../../../doc/) (read-only ground truth), and the
upstream fix of documented TEC defects (SME report, [`../tec_issues/`](../tec_issues/)).

**Non-goal.** This plan is not about fixing remaining statistical differences —
it is about *proving the population behavior* of whatever differences remain after
the SME decisions are made.

## 2. What is already established (baseline)

### 2.1 SME-50 head-to-head — complete, fully attributed

Official 2026-11-02 round on the 50-row SME batch (S14–86 federate, 2-min, DV 00971;
inputs `data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv`; durable
evidence `runs/analysis/tec_chain_sme50_20261029/{inhouse,tec,comparison}/`):

| Outcome | Rows | Note |
|---|---|---|
| Full parity — all 30 stats within \|Δ\| ≤ 0.05σ **or** 1 % | **23 / 50** | incl. the former worst rows `198281011` (<0.5 %) and `427240420` (Pri 49 % → 2.8 %) |
| Gate rows — TEC withholds the page by policy | 3 | `24059530`, `89281405` (DV efflux=0), `428735978` (at_valid=0); in-house reports by design (superset) |
| Residual divergences — **every row root-caused** | 24 | all 269 differing cells classified (§2.2) |

The flux conditioning is provably identical to the TEC fit inputs (element-wise
≤ 2e-7), so divergences are statistical/decision differences, not data artifacts.

### 2.2 The residual-cell census (every cell attributed)

| Class | Rows / cells (non-gate) | Status |
|---|---|---|
| Label swap / ordering of comparable sec/ter/pos features (near-degenerate basins) | ~155 cells across 23 rows | **SME decision pending** — declared ordering (a/b/c) |
| Secondary-band `+period` clause (C++ boolean-promotion tautology — candidate TEC defect) | **17 verified** (`137205922 p1` 12, `219777401 p1` 5) + 7 signature-level | **SME decision pending** — adopt C++-actual semantics or keep intended 3-copy + annotate |
| C++ stale-state OE/TAT zero-class (one parity class empty → stale `tdepth`; measured with instrumented production C++) | 7 cells / 4 rows | In-house zero is the well-posed value; **reported, not ported**; SME annotation policy |
| One-sided gating of marginal features (feature present on one engine only) | remaining cells of the EB-like cluster | Tracked with the tie-break class |
| Gate rows (TEC withholds; in-house superset) | 3 rows / 90 cells | Policy sign-off pending |

### 2.3 In-house bugs found and fixed (each verified on full 50-row re-runs)

1. **Fit basin selection** — the chain's `pgmcmc_setup` "test Mcmc step" (RNG-consuming)
   was missing from the port and the seed was placed after it; restoring the setup
   tail and seed order makes the 6-start Nelder–Mead reproduce the chain's basin
   **bit-for-bit**. (parity report §4; 404 → 206 stat diffs.)
2. **DMM sign** — in-house took `abs()` of per-event depths; C++ keeps the sign.
   Fixed: DMM diffs 25 → 2. (§5.1)
3. **`midti` anchor compaction + stats-stage constants** — C++ compacts the anchor
   index after outlier rejection and receives period/epoch at 6-decimal precision;
   the port deviated on both (`427240420` Pri 49 % → 2.8 %). Fixed. (§6.1, §5.2(a))

### 2.4 Performance (official SME-50 medians)

In-house **7.3 s** per TCE (range 3–82 s, nearly flat) vs TEC core **1529 s**
(range 26–7229 s) — **~128× median speedup**; in-house faster on all 50 rows. The
speedups are verified bit-identical statistics. Per-row detail:
`runs/analysis/tec_chain_sme50_20261029/comparison/sme50_time_comparison.csv`.

### 2.5 TEC-side issues documented and reported (not ported)

`gate` scan/mirror (`tec_modshift_gate_bug.md`), TAT out-of-bounds phantom term
(`tec_tat_oob_bug.md`), secondary-band `+period` clause tautology
(`tec_modshift_secplus_clause_bug.md`), plus the measured OE/TAT stale-state zero-class.
Consolidated for the SMEs in `tec_issues_summary_report.md`.

## 3. What is not yet established (the gaps this benchmark must fill)

1. **Population coverage.** The 50-row batch is one multi-sector run (S14–86), 2-min
   only, 45 TICs (11 rows are multi-planet targets). No FFI, no single-sector
   population, no spread over period / magnitude / photometric disposition at scale.
2. **EB-like / multi-dip degeneracy incidence is unmeasured.** The SME list is a
   scientifically curated selection that over-represents EB-like systems (13/50 rows
   are the multi-dip/EB-like cluster); the general-population rate and divergence
   profile of that class must be measured, not assumed.
3. **Open SME decisions** gate the meaning of "parity": (a) the declared
   `sec/ter/pos` ordering for comparable features; (b) the `+period` clause
   disposition (adopt C++-actual semantics vs keep intended 3-copy and annotate);
   (c) gate/superset policy (withhold vs report-and-annotate); (d) annotation policy
   for the stale-state OE/TAT cells.
4. **Run-length diversity.** No evidence yet on single-sector runs, short multi
   runs (spans 2–12), or runs beyond S14–S86. The catalog spans S1–S98 with spans
   from 2 to 47 sectors; a newer multi-sector run (S14–S≥87) will also appear.
5. **Drift control.** Nothing yet detects *new* divergence as light curves, DVs,
   dependencies, or engine versions change.

## 4. The benchmark now under construction

### 4.1 Sample design

* **Source:** the full SPOC 2-min TCE census, S1–S98 (~310k TCEs, ~64k targets):
  `/u/msaragoc/work_dir/Kepler-TESS_exoplanet/data/Ephemeris_tables/TESS/tess_spoc_2min/
  tess-spoc-2min-tces-dv_s1-s98_labels_mast-urls_new_ntps-to-s100_updt-tois.csv`.
* **Stratification axes (representativeness requirements):**
  1. **Period** — log-spaced bins across 0.2–2500 d (EB/ultrashort through long-period);
  2. **Multiple TCEs per target** — 1 / 2–3 / 4–9 / ≥10 TCEs in the catalog (multi-dip
     and multi-planet richness);
  3. **Run structure** — single-sector vs multi-sector, with span bins (≤6, 7–30, >30);
  4. **TESS magnitude** — bins ≤10, 10–12, 12–14, 14–16, >16 (bright-end dominated by
     the TESS completeness limit);
  5. **Phot Disposition (SG1)** — all labeled values as their own strata (VPC±, PC,
     EB/BEB, EB-like flags, …) plus the unlabeled population (~92 % of rows).
* **Sizing (rule of three):** for a zero-hit critical stratum of sample size *n*, the
  population share is bounded at ≈ 3/n; the sample target (default **600 rows**,
  configurable) keeps that bound ≤ 0.5 % on the EB-like / gated / FFI strata while
  staying inside the TEC-run cost budget (§5.1).
* **Reproducibility:** fixed `(seed, cell-id)` per draw; the run-ready CSV, a
  strata/metadata CSV, and a report (catalog sha256, seed, per-cell allocation,
  catalog-vs-sample coverage) are written under `data/` (git-ignored on disk,
  like the other batch inputs); the meta CSV carries the standard `#` provenance
  block; the builder script lives in [`tests/agent/batches/build_bench_sample.py`](../../../tests/agent/batches/build_bench_sample.py).
* **Contract:** the run-ready file is plain CSV with exactly
  `uid,target_id,sector_run,mode` (planet is embedded in the `uid`; the
  wrapper's optional `planet` column is allowed but unnecessary — and the
  wrapper's `parse_csv` rejects comment lines, so the run file carries no `#`
  block; the meta CSV does). Both [`inhouse/inhouse_page_wrapper.py`](../../inhouse_page_wrapper.py) and (via
  the shim) [`code/tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py) consume the identical row list, in the
  same shape as the official SME-50 input.

### 4.2 Execution protocol (both pipelines, identical input)

| Step | In-house | TEC |
|---|---|---|
| Driver | [`inhouse/inhouse_page_wrapper.py`](../../inhouse_page_wrapper.py) batch (`--nproc 8 --retries 3 --timeout-s 3600`) | [`code/tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py) — one heavy chain replay at a time on the 72-core node |
| Outputs | `runs/bench_s1s98_2min_<date>/inhouse/` job dirs + `summary.json` | `runs/bench_s1s98_2min_<date>/tec/` job dirs + `summary_*.json` |
| Tables | [`inhouse/batch_stats_csv.py`](../../batch_stats_csv.py) → `inhouse_…_stats.csv` | [`inhouse/tec_stats_table.py`](../../tec_stats_table.py) → `tec_…_stats.csv` |
| Compare | [`tests/agent/parity/compare_inhouse_tec_stats.py`](../../../tests/agent/parity/compare_inhouse_tec_stats.py) (canonical) + §4.3 classifier | same |

Cost estimate for 600 rows: in-house ≈ 600 × 7.3 s ≈ ~75 min on 8 workers;
TEC side ≈ 600 × 1529 s (median) up to ~7200 s per long row — **hours to a couple
of days** of node time; the TEC chain is the cost driver and caps the sample size.
Old single-sector runs (S1–S8) must be screened for MAST product availability
before the dual run (same pre-`dv_xml`/`dvt_fits` cache requirement as SME-50).

### 4.3 Comparator extension — automatic classification (the acceptance core)

The canonical comparator is extended to tag **every** divergent cell with one of:

1. **tie-break** (label swap / ordering of comparable features — pending SME (a));
2. **clause** (`+period` secondary band — signature screen from
   `secband_plus_copy_sweep.py`; pending SME (b));
3. **gate/superset** (TEC withholds page or stats — pending SME (c));
4. **stale-state OE/TAT** (measured C++ stale-state class — pending SME (d));
5. **one-sided** (marginal feature gated on one engine only);
6. **UNCLASSIFIED** — any cell matching none of the above.

**The pass criterion is on classification, not on raw diff count:** 0 new,
unclassified divergence classes; every UNCLASSIFIED cell is a defect candidate and
blocks batch acceptance until root-caused (per AGENTS.md: report, never silently
port). Once the SME decisions land (Phase 0), classes 1–4 become whitelistable
"expected" cells with the approved annotation on the page.

### 4.4 Draft acceptance gates (proposed; SME confirmation in Phase 0)

| Gate | Criterion |
|---|---|
| G1 join completeness | all TEC-published rows joined; 0 in-house failures; in-house page exists for **every** row (superset property holds) |
| G2 classification | 100 % of divergent cells in classes 1–5; **0 UNCLASSIFIED** (or every UNCLASSIFIED root-caused and re-classified before acceptance) |
| G3 flux-side stats | FA1, FA2, FRed, DMM, Shape within tolerance on ≥ 98 % of non-gate rows (in SME-50 these were 5 of 273 differing cells — the strongest engine-equivalence signal) |
| G4 verdict agreement | on EB-like/multi-dip rows: Pri, DMM, and feature-existence verdicts agree except in signed-off classes |
| G5 EB incidence | measured rate of EB-like/multi-dip rows in the population + their divergence profile (fills gap §3.2) |
| G6 performance | in-house < TEC core on ≥ 90 % of rows; median speedup ≥ 10× (observed: 128×) |
| G7 newness | the batch contains rows from ≥ 3 run-structure bins (single, multi-short, multi-long) and ≥ 3 period bins — diversity is real |
| G8 FFI (Phase 2) | same gates on a stratified FFI sample |

### 4.5 Phase sequencing

* **Phase 0 — SME decisions (input to the gates).** (a) `sec/ter/pos` tie-break
  policy (a/b/c); (b) `+period` clause (i: adopt C++-actual semantics in in-house →
  re-run — closes `137205922 p1` + `219777401 p1`, 23 → 25/50; ii: keep intended
  semantics + annotate); (c) gate/superset policy; (d) OE/TAT stale-state annotation.
  Until then, G2 uses "classified" (not "whitelisted") as the criterion.
* **Phase 1 — this benchmark (S1–S98 2-min stratified sample).** Build the sample
  (script + report, §4.1); run both pipelines (§4.2); comparator + classifier
  (§4.3); report against gates G1–G7 under `runs/bench_s1s98_2min_<date>/`.
* **Phase 2 — FFI coverage.** Stratified FFI sample from the FFI TCE catalog, same
  protocol, gate G8. (FFI light curves are shorter/sparser — the EB/multi-dip classes
  may present differently; measured, not assumed.)
* **Phase 3 — newer / longer runs.** Re-benchmark a sample drawn from the next
  multi-sector run batch (S14–S≥87) plus long single multi-sector spans — validates
  behavior at run lengths the S14–S86 batch never exercised.
* **Phase 4 — shadow run and cutover.** In-house pages produced in parallel with TEC
  on production TCE flow; automatic diff per row, unclassified-diff alert; acceptance
  = N consecutive days (proposed 14) with zero UNCLASSIFIED divergences and
  G1–G4 holding; rollback = TEC chain remains fully runnable (it is untouched and
  read-only) — switch the page publisher back, no in-house state to unwind.

## 5. Risks and operating constraints

1. **TEC-side cost dominates** wall time (one heavy replay at a time; ~400+ CPU-h per
   1k rows) — the sample size is chosen accordingly (§4.1) and in-house throughput
   is never the bottleneck.
2. **In-house is a strict superset of TEC output:** no flux-triage gate, so pages
   exist where TEC withholds them (SME-50: 3 rows). This is a *design difference*
   needing explicit SME sign-off; the comparator must treat it as class 3, not FAIL.
3. **Intentional-diff budget:** gate (90 cells in SME-50), clause (17), stale-state
   OE (7) differ from historical TEC output **by policy choice**, each documented in
   [`../tec_issues/`](../tec_issues/) — after Phase 0 they are annotated expected diffs, not defects.
4. **MAST product availability** for old single-sector runs must be screened before
   the dual run; unavailable rows are dropped from the batch and recorded in the
   report (never silently).
5. **Determinism and provenance:** seed + catalog hash + exact regeneration command
   recorded in every sample/report; old `runs/` content is moved to `runs/archive/`,
   never deleted; each batch gets its own dated `runs/bench_*` directory.
6. **Tolerance hygiene:** the 0.05σ-or-1 % comparator tolerance is a *comparison*
   tolerance, not a *publishing* tolerance — the SME decision in Phase 0 should also
  confirm the tolerance used for the production go/no-go call.

## 6. What "done" looks like (go/no-go inputs)

1. Phase 1 + 2 reports: 100 % of divergent cells classified, 0 unclassified, gates
   G1–G8 satisfied; EB-like incidence and divergence profile published (G5).
2. SME sign-off on all four decision items (Phase 0) and on the production tolerance.
3. Performance evidence retained from Phase 1 (G6), re-confirmed in Phase 4 shadow.
4. Shadow window (Phase 4) with zero UNCLASSIFIED divergences, plus a rollback drill
   (TEC chain re-run on the same rows, pages byte-identical to the last TEC publish).
5. Updated SME page annotation text for the intentional-diff classes, merged into
   [`inhouse/docs/modshift_page.md`](../modshift_page.md).

---

*All `runs/…`, `data/…`, `inhouse/…` paths are relative to the repository root.
Evidence anchors: [`sme50_modshift_parity_report.md`](sme50_modshift_parity_report.md), [`reproduce_evidence.md`](reproduce_evidence.md),
[`../tec_issues/`](../tec_issues/), [`CHANGELOG.md`](../../../CHANGELOG.md).*
