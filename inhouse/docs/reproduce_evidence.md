# Reproducing the in-house vs TEC parity evidence (runbook)

How to re-run every piece of evidence behind the
"in-house = production, TEC chain = oracle" decision
(`inhouse/docs/decision_inhouse_vs_tec.md`) on this node or another.

**Principle** (2026-10-27, hardening #4): no script in the evidence
chain hard-codes a machine-specific path that is not overridable.
Everything reads two environment variables via `tests/agent/agent_env.py`:

| variable      | meaning                                  | default (this node) |
|---------------|------------------------------------------|---------------------|
| `TEC_REPO`    | repo root                                | `/nobackupp19/msaragoc/work_dir/TESS-ExoClass` |
| `TEC_SCRATCH` | scratch/data dir (created on demand)     | `/tmp/opencode`     |
| `EC_REF`      | run-2 reference JSON (determinism/vector checks) | `$TEC_SCRATCH/engine_check_15tce_v2.json` |
| `EC_CHAIN`, `EC_ARTS`, `EC_CSV`, `EC_OUT` | parity-harness batch params | anchored 15-TCE batch (below) |

With the environment unset, behavior is byte-identical to the
pre-parameterization scripts (defaults are the historical node paths).

## 0. Environment

```
cd <repo>
uv sync                              # .venv from pyproject.toml
# system tools (TEC chain only): g++ (modshift.cpp), gnuplot (pages),
# git (chain checkout under code/).  MAST/portal network access is only
# needed for *fresh* product downloads; a staged-products dir
# (--xml-dir/--fits-dir + --local-only) avoids all MAST contact.
```

The in-house engine (`inhouse/`) is pure Python (numpy/scipy/matplotlib/
astropy) — no compiler on that side.

## 1. Anchored 15-TCE batch (S14-86 + S1-65) — the core parity table

Prerequisites: the chain job dirs (scratch) and the `runs/` artifact
layout for run name `tec_chain_15tce_seeded_2026-10-26` (present in the
repo; `runs/` is git-ignored disk data kept on this node).

```
.venv/bin/python tests/agent/engine_check_all_15tce.py
# writes /tmp/opencode/engine_check_15tce_v2.json (EC_OUT) — the run-2
# (P_fit, To_fit, 11 stats x 3 engines) reference used by sections 2-4.
```

Protocol per TCE/page: TEC oracle row (chain's `spoc_modshift*.txt`) vs
as-is C++ `modshift <tfile> asrun <tic>_NN <P> <To> 0` (To re-locked to
minimize |C++pri - oracle_pri| within the LOCK1/2 windows) vs in-house
`make_modshift_page` — at the chain's own (P_fit, To_fit).

## 2. Determinism of the in-house engine

```
EC_REF=/tmp/opencode/engine_check_15tce_v2.json \
    .venv/bin/python tests/agent/determinism_sweep.py
```
6 anchored pages x 3 in-process runs + 1/4-thread BLAS/OpenMP budgets;
gate: IEEE bit-equality on all 11 stats (NaN flagged, never masked).
Recorded result: 100% bit-identical (CHANGELOG 2026-10-27).

## 3. Degenerate-input behavior (engine vs C++ reference)

```
.venv/bin/python tests/agent/degenerate_sweep.py
```
Covers no-transit (`nintrans==0`), flat/zero-depth (clean documented
`ValueError`; the C++ reference instead emits an all-zero row + a NaN
profile that breaks its own gnuplot), NaN input, single-transit, etc.

## 4. Vectorized `_outlier_keep` (parity-preserving speedup)

```
EC_REF=/tmp/opencode/engine_check_15tce_v2.json \
    .venv/bin/python tests/agent/vectorize_outlier_keep_check.py
```
Check 1: keep-sets bit-identical old vs new on 6 pages + synthetics.
Check 2: 11 stats x 6 pages bit-identical old vs new vs run-2 reference.
Bench: 0.703 s -> 0.163 s on the 6 pages (4.3x), NaN -> fallback loop.

## 5. TEC gate-defect reproduction (reported, NOT ported)

- `tests/agent/c_gate_sim.py` — the tstart/tend scan defect on the
  347538174 alt page (simulated C++ scan vs in-house model-faithful
  gate; variant file for the real binary).  Full report:
  `inhouse/docs/tec_modshift_gate_bug.md`.
- `tests/agent/d_gate_inventory.py` — same comparison, all 15 TCEs x 2
  pages at each page's in-house production (P, To); writes
  `$TEC_SCRATCH/gate_inventory_15tce.json`.
- `tests/agent/gate_branch_probe.py` — TAT left/right half-branch
  (s, e) on the anchored pages.

## 6. TEC TAT (right-half) out-of-bounds read (reported, NOT ported)

```
.venv/bin/python tests/agent/tat_sminus1_perturb.py
```
Run the as-is C++ binary on the s=-1 perturbed inputs; writes under
`$TEC_SCRATCH/tat_perturb`.  Report: `inhouse/docs/tec_tat_oob_bug.md`.

## 7. Out-of-batch S14-86 sample (wave 1 + class-stratified wave 2)

Full chain, in the intended order (all node-local scratch):

```
# 7.1  pick the sample (v2 class-stratified; needs MAST/portal for the
#      product lists, XML downloads and 256 KB DVT-header range reads)
.venv/bin/python tests/agent/pick_s14_86_strata_v2.py \
    --pool 1300 --workers 16
#  -> data/tec_run_inputs_s14_86_strata_20261027.csv
#  -> $TEC_SCRATCH/s14_86_strata_v2_screen.json (screen + picks)
# 7.2  stage XML + federated DVT for both engines (one flat dir,
#      verified offline per row)
.venv/bin/python tests/agent/stage_products.py \
    --csv data/tec_run_inputs_s14_86_strata_20261027.csv \
    --screen-cache $TEC_SCRATCH/s14_86_strata_v2_screen \
    --out $TEC_SCRATCH/s14_86_strata_products

# 7.3  TEC chain (oracle)  — 20 workers on the 72-core node was fine;
#      ses_mes is the long pole (see the budget notes below)
.venv/bin/python code/tec_chain_wrapper.py \
    --csv data/tec_run_inputs_s14_86_strata_20261027.csv \
    --workdir $TEC_SCRATCH/chain_s14_86_strata \
    --xml-dir $TEC_SCRATCH/s14_86_strata_products \
    --fits-dir $TEC_SCRATCH/s14_86_strata_products \
    --cache-dir $TEC_SCRATCH/mastcache \
    --nproc 20 --no-skyline --req-timeout 7200

# 7.4  in-house pages (production) — offline by construction
.venv/bin/python inhouse/tec_page_wrapper.py \
    --csv data/tec_run_inputs_s14_86_strata_20261027.csv \
    --workdir $TEC_SCRATCH/inhouse_s14_86_strata \
    --xml-dir $TEC_SCRATCH/s14_86_strata_products \
    --fits-dir $TEC_SCRATCH/s14_86_strata_products \
    --cache-dir $TEC_SCRATCH/mastcache_ih --local-only --nproc 20

# 7.5  artifact layout + parity harness
.venv/bin/python tests/agent/build_runs_artifacts.py \
    --chain $TEC_SCRATCH/chain_s14_86_strata \
    --runs-run tec_chain_s14_86_strata_<date>
EC_CHAIN=$TEC_SCRATCH/chain_s14_86_strata \
EC_ARTS=runs/tec_chain_s14_86_strata_<date> \
EC_CSV=data/tec_run_inputs_s14_86_strata_20261027.csv \
EC_OUT=$TEC_SCRATCH/engine_check_s14_86_strata.json \
    .venv/bin/python tests/agent/engine_check_all_15tce.py
```

## 8. Operating notes (learned the hard way)

1. **MAST cold-cache bug (in-house side).** On this astroquery build,
   `Observations.download_file` fails with a deterministic
   `FileNotFoundError` for federated-run XMLs (search succeeds, local
   write fails); the exact-name portal download
   (`mast:TESS/product/<name>`) works.  Therefore: pre-stage products
   and run `--local-only` (or `--xml-dir`/`--fits-dir`; both engines
   hit the local dir first anyway) — **now RESOLVED (2026-10-28,
   branch `fix-mast-cold-cache`):** the cold seed-XML / per-sector DVT
   paths run the proven portal mechanism first — `tec_products.
   mast_latest_product` (portal search for the NEWEST SPOC run of the
   sector) + `download_mast` (exact-name portal GET) — with astroquery
   only as a last resort; the driver's `fetch_dvxml` no longer depends
   on `download_file` and its fallback picks the newest run (was `hits[0]`).
   Verified with a fully cold wrapper run (empty cache, no local dirs) that
   downloads the correct newest-run XML + DVT from MAST and reproduces the
   pre-staged results bit-identically (CHANGELOG 2026-10-28).  Remote
   (cold) runs are now supported directly: keep `--cache-dir` under `/tmp`
   and monitor its size; pre-staging + `--local-only` remains the fastest
   path and is still best for strict both-engines-on-the-same-seed parity.
2. **ses_mes budget.** Multi-candidate + shallow/weak-signal TCEs
   (`219788862`, `259002982`; borderline `461498857`) push the TEC
   chain's `ses_mes` past 1 h; raise `--req-timeout` (7200 s) and drop
   `--nproc` (8) for re-runs of those rows (recorded in
   `inhouse/docs/tec_pipeline_issues.md` §5.9 + §1 extension: a
   flux-triage decision *flipped between two identical chain runs*).
3. **CPU starvation, not defect.** The in-house trapezoid minimizer is
   O(restarts x maxfev x oN x samplen) numpy; on 2-6k-transit TCEs it is
   fine in ~100 s on an idle node but was 30× starved once on the
   shared node under 40+ concurrent jobs (recorded 94 s isolated).
   Re-run the heavy rows at low parallelism before calling it an
   engine problem.  (Performance-known; code change held for the
   parity regression gate.)
   **SME-batch confirmation (2026-10-28).** The five "timeout" rows of the
   14-86 SME sample (219099369 p1, 158387021 p1, 230088977 p1,
   298787492 p1, 160618495 p2) hit the wrapper's --timeout-s (1800 s) wall
   cap under the batch's many concurrent workers, NOT the fit.  Re-run in
   isolation / at low parallelism they complete in 22.8-63.9 s (e.g.
   158387021 p1: 58 s total, fit stages 16.5 s alt + 4.9 s med, chi2 4.23,
   converged; ~380 transits, 9-26 sectors, ~10-min resampled grid).  All five
   then return a full finite 30-stat vector + both _alt/_med pages (5/5 ok).
   The trapezoid fit (6 seeded Nelder-Mead restarts, xtol=ftol=1e-5,
   maxiter=maxfev=2000, subsampled x15 model over |phase|<=0.25) is a verbatim
   TEC port and is NOT the bottleneck; give those rows CPU time (--nproc 1-2)
   instead of raising the cap or "fixing" the fit.
4. **Node-local one-offs.** The historical debug scripts with frozen
   session paths (`b_decomp_*`, `*347538174.py`, `*38680052.py`,
   `pri_*/rej_*/pool_diff/frame_confirm/engine_split`) reference
   evidence dirs that no longer move; they are archived evidence, not
   part of the reproducible chain, and were left unparameterized on
   purpose.

## 9. Known pipeline difference: TEC modshift input gate (efflux>0) — documented, NOT ported

**The gate (TEC side, `modshift_test.py`).** The modshift stage builds its
input list as

    at_valid==1  &  trp_valid==1  &  at_effflux>0  &  vet==1   (flux-triaged pass)

and if no TCE survives, it processes **0** TCEs: no `spoc_modshift*.txt`
statistics and no page. The drop therefore happens *after* flux triage (the
TCE is still listed `PASS` in `spoc_fluxtriage_*.txt`) — it is **not** a
flux-triage veto.

**What `at_effflux` is.** `gather_tce_fromdvxml.py` fills it from the
federated DV XML `modelParameter[@name='effectiveStellarFlux']` (default
0.0). It is `fitted="false"`: the star's brightness in the TESS bandpass
(catalog/estimator-derived, counts/s scale — not a transit-fit parameter).
DV writes the sentinel `value="0.0" uncertainty="-1.0"` when it could not
estimate it (typically very-faint / field-edge stars). Note the *page math
itself never uses it* — `modshift.cpp` has zero efflux references; the
`>0` requirement is a pipeline policy. Downstream vet scripts
(`sweet_test.py`, `rank_tces.py`) do read `at_effflux` from the TCE h5, so
the gate also guards their inputs.

**In-house side.** No in-house code implements this gate (verified: no
`effflux` / `effectiveStellarFlux` reference in `inhouse/`). The in-house
engine emits both pages + the full 30-stat vector whenever the light curve
and transit model are present — including TCEs the TEC chain declines to
page. This is by design (page-only port), not a mismatch.

**SME 14-86 50-row batch (2026-10-28/29).** Two rows hit the gate —
`89281405` p1 and `24059530` (p1; p2 also `effflux=0`; all fits, all
planets). For both, the MAST DV XML (`…-00971_dvr.xml`) reports
`effectiveStellarFlux 0.0 / unc −1.0`. Locally the TEC chain produced no
page/stats for them — **and production TEC agrees: TEV shows no modshift
page for either** (verified against the TEC results). In-house has full
finite statistics for both.

**Interpretation rule for parity tables (keep this when reading
in-house-vs-TEC stat diffs):**

> TEC has no stats AND in-house has a full finite vector AND the DV XML
> reports `effectiveStellarFlux = 0 / uncertainty −1`
> ⇒ EXPECTED pipeline difference (TEC efflux input gate), NOT a parity bug;
> the in-house numbers for that row are computed on identical inputs and
> math (the gate is policy, not a numeric dependency).

