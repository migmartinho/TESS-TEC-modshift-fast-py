# tests/agent/

Per project convention (AGENTS.md): **test scripts and agent working scripts
live here**, so nothing important is lost in volatile `/tmp`.
One-off analysis / batch-driver / diagnostic scripts that do **not** belong to
the product pipeline (`inhouse/`) are also kept here, organized by purpose.

## Folder map

| folder | purpose | contents |
|---|---|---|
| `testing/` | the committed test suite (runnable, assertions) | 8 × `test_*.py` |
| `batches/` | population batch drivers + sample/benchmark builders | onek/dvt-retest/tier1-rerun drivers, candidate+strata pickers, `build_bench_sample.py` |
| `parity/` | TEC-reference machinery + in-house ↔ TEC comparison | `tec_ref_*` scripts, `compare_inhouse_tec_stats.py`, `strata_parity_summary.py` |
| `audits/` | per-run audits of specific result populations | tier-1 flat/gate audits, 1k tier cross-check, tier-1 gate TEC-ref compare |
| `sme50/` | the SME-50 batch's one-shot reporting tools | 4 `sme50_*` / page-index builders + `sme50_dmm_geometry_probe.py` |
| `probes/` | one-off diagnostics: single-row bisections, A/B sweeps, C-gate replays, perf/determinism scans | ~40 scripts |
| `.` (top level) | shared helpers + this index | `agent_env.py`, `modshift_dbg.cpp` (instrumented TEC C++ build), `README.md` |

### `testing/` — the committed test suite

| file | purpose |
|---|---|
| `test_engine_parity.py` | the in-house modshift engine parity suite (5 tests; ground truth = the TEC C++ `code/modshift.cpp`, compiled and run live for `test_dmm_matches_cxx_live`). Moved from `tests/` on 2026-10-26 when the code split separated the in-house pipeline into `inhouse/`. |
| `test_config_parity.py` | config-load parity checks |
| `test_mast_cold.py` | cold-cache MAST product resolution |
| `test_sector_resolution.py` | single- vs multi-sector product resolution |
| `test_sme_page_layout.py` | SME-50 page layout / artifact assertions |
| `test_stats_csv.py` | stats-CSV contract tests |
| `test_tec_chain_progress_bar.py` | chain-wrapper progress-bar behavior |
| `test_tec_chain_relworkdir_and_status.py` | chain-wrapper workdir handling + job status |

### `batches/` — population batch drivers & builders

| file | purpose |
|---|---|
| `onek_dvt_parity_run.py` | the 1k-uniform 4-set DVT parity run driver (§8 item 4 of `inhouse/docs/tec_tier_pipeline.md`) |
| `tier1_dvt_rerun.py` | Tier-1 slice re-run driver |
| `dvt_retest_anomaly_rows.py` / `dvt_retest_runlevel.py` | DVT anomaly-row / run-level retests |
| `tier_nopage_audit_all.py` | audit of the no-page populations |
| `filter_remaining_1k_rows.py` | filter the 1k sample's remaining rows |
| `probe_products_sample1k.py` | product resolution probe over the 1k sample |
| `stage_products.py` | stage SPOC products for offline runs |
| `build_runs_artifacts.py` | assemble run-directory artifacts |
| `pick_s14_86_candidates.py` / `pick_s14_86_strata_v2.py` | S14‑86 candidate / stratified-sample pickers |
| `build_bench_sample.py` | builds the stratified 1k-class TCE sample (production-readiness benchmark input) |

### `parity/` — TEC reference + head-to-head

| file | purpose |
|---|---|
| `tec_ref_00810_build_inputs.py` | Build the TEC-chain inputs (seeds h5, vet file, `tec_used_params` with `singlesector=True`, sector 69, `resamp=1`, flux under `spocvet/run_s1s69b/S69/`) for the 6 S1‑69 TCEs on the 00810 products — **historical evidence** (original location `/tmp/opencode/tecbatch6/build_inputs.py`; paths frozen at run time — do not "fix" them) |
| `tec_ref_modshift_local.py` | local copy of the TEC `modshift_test.py` driver (pgmcmc fit + C++ `modshift`) used for those inputs, 3 documented local patches — **historical evidence** |
| `tec_ref_1023_assemble.py` | assemble `runs/archive/tec_chain_15tce_2026-10-23/` (pair TEC rows with IH16/IH23/IH25) — **historical evidence** |
| `tec_ref_1023_finalize.py` | final layout + one-to-one comparison writeup of the 10‑23 reference folder — **historical evidence** |
| `tec_ref_verify_anchor.py` | anchor head-to-head verification (C++ vs in-house, same conditioning) |
| `tec_ref_compare_15tce.py` | compare a 15-TCE TEC chain batch against in-house outputs |
| `compare_inhouse_tec_stats.py` | the 15-stat in-house vs TEC comparison machinery (SME-50) |
| `strata_parity_summary.py` | stratified parity summary over a run population |

**Policy note (2026-10-26, user decision):** TEC reference values must come
from **running the TEC pipeline as-is** (the production chain, e.g. via
`code/tec_chain_wrapper.py`), not from hand-built staging like the historical
`tec_ref_*` scripts above. They stand as evidence of how the 10‑16/10‑25
reference batches were actually produced — and as the reference for what a
faithful staging of federated products looks like (single-sector job,
`resamp=1`, `dvnum` dummies, flux under `S69/`) when the chain wrapper
itself is validated.

Related history (unchanged, in `runs/archive/`):
- `runs/archive/tecref_10-16-2026/` — anchor head-to-head, incl. the "Local
  sky caveat" (full chain with skyline vetted the anchor out).
- `runs/archive/tec_chain_15tce_2026-10-16/` — the 10‑16 chain batch (TEC
  reference for 9 TCEs) — its staging script (`chainrun.py`) is **lost** (was
  in `/tmp/opencode`); the 10‑23 README records what it did.
- `runs/archive/tec_chain_15tce_2026-10-23/` — failed `tec_chain_wrapper.py`
  10‑23 attempt (15/15 product-resolution misses) + the 00810 chain reference.

### `audits/` — result-population audits

| file | purpose |
|---|---|
| `tier1_flat_audit.py` | audits the "flat" (zero-depth) verdict rows of the 1k run |
| `tier1_gate_decompose.py` | decomposes the 34 Tier-1 gate-conflict rows into their stored inputs + buckets (2026‑11‑09, report-only) |
| `tier1_gate_tecref8_compare.py` | adjudicates those conflicts against an 8-row TEC reference chain run (output in `runs/archive/tier1_gate_tecref_20261109/`) |
| `onek_tier_crosscheck.py` | cross-checks our tiering vs the production `fail_flags_descr` over the 1k run |

### `sme50/` — SME-50 batch reporting tools (one-shot)

| file | purpose |
|---|---|
| `sme50_row_metadata.py` | per-row metadata table for the SME-50 comparison |
| `sme50_residual_rootcause.py` | residual-cell root-cause table (in-house vs TEC) |
| `sme50_time_comparison.py` | per-step timing comparison (in-house vs TEC chain) |
| `modshift_pages_index.py` | the modshift page index CSV (one row per TCE) |
| `sme50_dmm_geometry_probe.py` | DMM-geometry probe on the SME-50 rows |

### `probes/` — one-off diagnostics (single-row bisections, A/B sweeps,
replays, perf scans)

Notable items (each self-documenting; see the file's docstring):

- **flag-ship bisection of `427240420`** — `s1_flux_parity_427240420.py`
  (drives in-house `_center_and_geometry` + `_do_shift` on (A) in-house
  flux+model and (B) TEC's published tess arrays at the `{:.6f}` syscall
  constants, plus a C++-faithful replay of `modshift.cpp` main+DO_SHIFT;
  reproduces the published 927.0887 / 56.8493 ppm exactly — provenance for
  the SME report §6.1 "RESOLVED" finding) and `zoom_phase_diag_427240420.py` /
  `zoom_phase_probe.py`.
- **secondary-band C++ clause bug** — `secband_clause_probe_219777401.py`
  (single-row proof that the C++ `+period` clause tautology carries the 219777401
  med residual; Evidence A of `inhouse/docs/tec_issues/tec_modshift_secplus_clause_bug.md`),
  `secband_clause_ab_sweep.py` (A/B replay over the clause-flagged pages;
  Evidence B), `secband_plus_copy_sweep.py` (batch screen for §6.5 flagged pages).
- **TAT / gate replays** — `tat_breakdown_258827113_p2.py`,
  `tat_replay_saved_constants.py`, `tat_sminus1_perturb.py`,
  `tat_true_to_258827113_p2.py`; C-gate simulation/inventory: `c_gate_sim.py`
  (+ `d_gate_inventory.py`, which imports it; + `gate_branch_probe.py`),
  `determinism_sweep.py`, `degenerate_sweep.py`.
- **`347538174` single-row family** — `pri_decomp_347538174.py`,
  `pri_diff_347538174.py`, `pool_diff_347538174.py`, `rej_diff_347538174.py`,
  `trpz_fit_ab_347538174.py`, `frame_confirm_347538174.py`.
- **`38680052` basin family** — `b_decomp_38680052.py`, `b_decomp_rest.py`,
  `ab_basin_diag.py`, `e1_basin_profile.py`, `fit_basin_diff.py`,
  `branch_flux_diff.py`, `engine_split_38680052.py`.
- **performance** — `perf_fit_equiv_check.py`, `perf_secnum_equiv.py`,
  `perf_slow_row_timing.py`, `p4_hotpath_profile.py`,
  `vectorize_outlier_keep_check.py`, `band_outlier_keep_check.py`; case-5
  equivalence (`case5_ab_chainfit.py`, `case5_fit_equivalence.py`,
  `case5_whydiverge.py`); `ih_on_chainfile_IHepoch.py`;
  `issue2_candidate_extension_18269802.py`; the shared 15-TCE harness
  `engine_check_all_15tce.py`.

## Shared helper

`agent_env.py` (here, top level) — small `repo()` / env indirection so the
scripts above do not hardcode the repo root; TEC-side batches additionally
read `TEC_REPO`, `TEC_SCRATCH`, `EC_REF` through it.
Scripts one folder below add `tests/agent/` once to `sys.path` and import it.

## Running

Scripts are plain `uv run python <folder>/<script>.py [args]` from the
repo root; most read their run directories from `runs/` (git-ignored) and are
read-only unless they write a dedicated artifact under `runs/` as documented in
their docstring.
