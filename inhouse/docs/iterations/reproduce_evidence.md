# Reproducing the in-house vs TEC parity evidence (runbook)

How to re-run every piece of evidence behind the
"in-house = production, TEC chain = oracle" decision
([`inhouse/docs/iterations/decision_inhouse_vs_tec.md`](decision_inhouse_vs_tec.md)) on this node or another.

**Principle** (2026-10-27, hardening #4): no script in the evidence
chain hard-codes a machine-specific path that is not overridable.
Everything reads two environment variables via [`tests/agent/agent_env.py`](../../../tests/agent/agent_env.py):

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

The in-house engine ([`inhouse/`](../../)) is pure Python (numpy/scipy/matplotlib/
astropy) — no compiler on that side.

## 1. Anchored 15-TCE batch (S14-86 + S1-65) — the core parity table

Prerequisites: the chain job dirs (scratch) and the `runs/` artifact
layout for run name `tec_chain_15tce_seeded_2026-10-26` (present in the
repo; `runs/` is git-ignored disk data kept on this node).

```
.venv/bin/python tests/agent/probes/engine_check_all_15tce.py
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
    .venv/bin/python tests/agent/probes/determinism_sweep.py
```
6 anchored pages x 3 in-process runs + 1/4-thread BLAS/OpenMP budgets;
gate: IEEE bit-equality on all 11 stats (NaN flagged, never masked).
Recorded result: 100% bit-identical (CHANGELOG 2026-10-27).

## 3. Degenerate-input behavior (engine vs C++ reference)

```
.venv/bin/python tests/agent/probes/degenerate_sweep.py
```
Covers no-transit (`nintrans==0`), flat/zero-depth (clean documented
`ValueError`; the C++ reference instead emits an all-zero row + a NaN
profile that breaks its own gnuplot), NaN input, single-transit, etc.

## 4. Vectorized `_outlier_keep` (parity-preserving speedup)

```
EC_REF=/tmp/opencode/engine_check_15tce_v2.json \
    .venv/bin/python tests/agent/probes/vectorize_outlier_keep_check.py
```
Check 1: keep-sets bit-identical old vs new on 6 pages + synthetics.
Check 2: 11 stats x 6 pages bit-identical old vs new vs run-2 reference.
Bench: 0.703 s -> 0.163 s on the 6 pages (4.3x), NaN -> fallback loop.

## 5. TEC gate-defect reproduction (reported, NOT ported)

- [`tests/agent/probes/c_gate_sim.py`](../../../tests/agent/probes/c_gate_sim.py) — the tstart/tend scan defect on the
  347538174 alt page (simulated C++ scan vs in-house model-faithful
  gate; variant file for the real binary).  Full report:
  [`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](../tec_issues/tec_modshift_gate_bug.md).
- [`tests/agent/probes/d_gate_inventory.py`](../../../tests/agent/probes/d_gate_inventory.py) — same comparison, all 15 TCEs x 2
  pages at each page's in-house production (P, To); writes
  `$TEC_SCRATCH/gate_inventory_15tce.json`.
- [`tests/agent/probes/gate_branch_probe.py`](../../../tests/agent/probes/gate_branch_probe.py) — TAT left/right half-branch
  (s, e) on the anchored pages.

## 6. TEC TAT (right-half) out-of-bounds read (reported, NOT ported)

```
.venv/bin/python tests/agent/probes/tat_sminus1_perturb.py
```
Run the as-is C++ binary on the s=-1 perturbed inputs; writes under
`$TEC_SCRATCH/tat_perturb`.  Report: [`inhouse/docs/tec_issues/tec_tat_oob_bug.md`](../tec_issues/tec_tat_oob_bug.md).

## 7. Out-of-batch S14-86 sample (wave 1 + class-stratified wave 2)

Full chain, in the intended order (all node-local scratch):

```
# 7.1  pick the sample (v2 class-stratified; needs MAST/portal for the
#      product lists, XML downloads and 256 KB DVT-header range reads)
.venv/bin/python tests/agent/batches/pick_s14_86_strata_v2.py \
    --pool 1300 --workers 16
#  -> data/tec_run_inputs_s14_86_strata_20261027.csv
#  -> $TEC_SCRATCH/s14_86_strata_v2_screen.json (screen + picks)
# 7.2  stage XML + federated DVT for both engines (one flat dir,
#      verified offline per row)
.venv/bin/python tests/agent/batches/stage_products.py \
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
.venv/bin/python inhouse/inhouse_page_wrapper.py \
    --csv data/tec_run_inputs_s14_86_strata_20261027.csv \
    --workdir $TEC_SCRATCH/inhouse_s14_86_strata \
    --xml-dir $TEC_SCRATCH/s14_86_strata_products \
    --fits-dir $TEC_SCRATCH/s14_86_strata_products \
    --cache-dir $TEC_SCRATCH/mastcache_ih --local-only --nproc 20

# 7.5  artifact layout + parity harness
.venv/bin/python tests/agent/batches/build_runs_artifacts.py \
    --chain $TEC_SCRATCH/chain_s14_86_strata \
    --runs-run tec_chain_s14_86_strata_<date>
EC_CHAIN=$TEC_SCRATCH/chain_s14_86_strata \
EC_ARTS=runs/tec_chain_s14_86_strata_<date> \
EC_CSV=data/tec_run_inputs_s14_86_strata_20261027.csv \
EC_OUT=$TEC_SCRATCH/engine_check_s14_86_strata.json \
    .venv/bin/python tests/agent/probes/engine_check_all_15tce.py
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
   [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md) §5.9 + §1 extension: a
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

**The gate (TEC side, [`modshift_test.py`](../../../code/modshift_test.py)).** The modshift stage builds its
input list as

    at_valid==1  &  trp_valid==1  &  at_effflux>0  &  vet==1   (flux-triaged pass)

and if no TCE survives, it processes **0** TCEs: no `spoc_modshift*.txt`
statistics and no page. The drop therefore happens *after* flux triage (the
TCE is still listed `PASS` in `spoc_fluxtriage_*.txt`) — it is **not** a
flux-triage veto.

**What `at_effflux` is.** [`gather_tce_fromdvxml.py`](../../../code/gather_tce_fromdvxml.py) fills it from the
federated DV XML `modelParameter[@name='effectiveStellarFlux']` (default
0.0). It is `fitted="false"`: the star's brightness in the TESS bandpass
(catalog/estimator-derived, counts/s scale — not a transit-fit parameter).
DV writes the sentinel `value="0.0" uncertainty="-1.0"` when it could not
estimate it (typically very-faint / field-edge stars). Note the *page math
itself never uses it* — `modshift.cpp` has zero efflux references; the
`>0` requirement is a pipeline policy. Downstream vet scripts
([`sweet_test.py`](../../../code/sweet_test.py), [`rank_tces.py`](../../../code/rank_tces.py)) do read `at_effflux` from the TCE h5, so
the gate also guards their inputs.

**In-house side.** No in-house code implements this gate (verified: no
`effflux` / `effectiveStellarFlux` reference in [`inhouse/`](../../)). The in-house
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


## 10. TEC stat‑row order — authoritative layout (2026-10-29 correction) + SME‑50 parity classification

### 10.1 The stat‑row float order is NOT the in‑house 15‑stat order

The TEC per‑TCE stat rows written by [`modshift_test.py`](../../../code/modshift_test.py) (staged
`teccode/modshift_test.py` L557‑574, the `sysreturn` parse) contain
**17 floats** in this order:

```
 0 primsig      (Pri)     6 shptest      (Shape)   12 secphi
 1 secsig       (Sec)     7 asymtest     (TAT)     13 terphi
 2 tersig       (Ter)     8 threshany    (FA1)     14 posphi
 3 possig       (Pos)     9 threshdiff   (FA2)     15 secdep
 4 oesig        (Odd-Evn) 10 fred        (FRed)    16 secdeperr
 5 depmnmedtest (DMM)
```

followed by 6 `i4` flags and 2 trailing floats. Two consequences:

1. **The four difference statistics** (Pri−Ter, Pri−Pos, Sec−Ter,
   Sec−Pos) are **derived**, not row columns: `sigpri−sigter` etc.
   ([`inhouse/docs/stat_tests.md`](../stat_tests.md): "SigPrim − SigTea" …). They must be
   computed from the stored sigs.
2. An earlier workspace note ("first 15 floats = the 15 stats in in‑house
   order") was **wrong**. Evidence: exact value agreement on row
   `380517859` — TEC row positions 4–10 equal the in‑house
   `odd_evn / dmm / shape / tat / fa1 / fa2 / fred` values to 3‑4
   significant figures (e.g. row[4]=5.07327 vs in‑house odd_evn=5.07366;
   row[7]=0.30121 vs in‑house TAT=0.301065), while the in‑house
   fa1/fa2/fred sit in row positions 8‑10.

**Fix (this commit):** [`inhouse/tec_stats_table.py`](../../tec_stats_table.py) now maps via
`TEC_INDEX` (positions 0‑10) and derives the four difference stats in
`TEC_DERIVED`; [`tests/agent/parity/compare_inhouse_tec_stats.py`](../../../tests/agent/parity/compare_inhouse_tec_stats.py) `_load` now
skips the in‑house table's `#` comment header block (previously the first
comment line was taken as the CSV header and the whole table failed to
load). Before the fix, the SME‑50 comparison showed 1212/1350 "diffs" —
of which ~760 were pure reading artifacts; after the fix 452 real
remaining differences.

### 10.2 SME‑50 head‑to‑head classification (after the mapping fix)

Tables: `runs/analysis/tec_chain_sme50_20261029/comparison/` (in‑house 50‑row
table, TEC 50‑row table, full per‑stat diff listing).

**Perfect parity — all 30 stats within tolerance (15‑stat × alt+med):**
154304816, 158316612, 158489095, 162179096, 198384864 p1, 199162630,
199710583, 229713401, 233409941, 233719825, 237101326, 336006777,
346302587, **380517859**, 417604820. This is direct evidence that the
core machinery (shift search, all sigs, FA thresholds, DMM/Shape/TAT)
agrees to <1 % when both engines consume the same inputs.

**Localized small differences (2‑5 stats, pri/sec/ter/pos & FA1/FA2
agree):**
- **Odd‑even parity‑convention boundary case:** 289451806, 298290403 —
  in‑house `sigoe` is exactly **0** while TEC reports 0.12‑1.58 σ.
  Both rows are **single‑transit‑in‑window** TCEs (periods 410.9 d /
  223.0 d inside the ~46‑day S14‑86 window); all in‑transit points fall
  in one parity class under our indexing (`odddepth=0`, `evndepth=
  tdepth`) while TEC's index origin puts the lone transit in the other
  class. No verdict impact (all values far below the 4 σ FA threshold).
- **TAT/DMM/FRed "model‑shape" family:** 230088977 (TAT 0.095 vs 0.460,
  DMM 1.253 vs 0.970, FRed 9.73 vs 10.04), 219099369, 298787492,
  305160955 alt, **230013820 p2** (TCE‑2, the user‑confirmed target:
  27/30 stats ≤0.8 %; only DMM 12–15 % and TAT 16–28 % exceed
  tolerance in both blocks) — 10‑80 % differences on these secondary
  statistics only; consistent with in‑transit window / per‑point
  binning sensitivity (AGENTS.md "known issue" family).
- **305160955 med:** in‑house finds **no tertiary** (`ter=0`) vs TEC
  `ter=2.67 σ` — a fit‑level branch difference (med conditioning).

**Wide branch‑specific divergences** (pri‑/sec/ter/pos sigs shift
10‑40 %, so derived stats follow):
- alt‑wide: 198281011 (11/15 alt stats), 187685079 (13/15),
  427240420 (10/15), 459873029 (11/15), 171201989, 198384864 p2.
- med‑wide: 63126950 p1 (alt block PERFECT, med 11/15 off), 441808642
  (alt perfect, med 14/15 off), 399787571, 298783705, 160618495 p1,
  389765689.

The mirror‑image pair is the key diagnostic: for 63126950 p1 the **alt**
branch agrees fully while **med** diverges, and for 198281011 the
**med** branch agrees fully while **alt** diverges. Same core machinery,
same outputs in one branch ⇒ the divergence is in the **per‑branch
conditioned input** (median‑conditioned vs alt‑detrended flux), not in
the χ²/statistics engine. Next step: diff the two engines' conditioned
flux arrays for these mirror rows.

### 10.3 Remaining no‑page TEC rows (beyond §9's efflux gate)

| row | mechanism | evidence |
|---|---|---|
| `428735978` p1 | **`at_valid==0` gate** (same [`modshift_test.py`](../../../code/modshift_test.py) input filter: `at_valid==1 & trp_valid==1 & efflux>0 & vet==1`) | DV TCE record: `at_valid=0`, `at_snr=−1.0` sentinel, depth **416,099 ppm** (41.6 %), period 1.36 d — non‑planetary/quasar‑like; flux triage itself PASSED (`428735978 1 1 PASS`), efflux 111,359 OK |
| `230013820` ~~p1~~ → **p2** (batch row corrected by the user 2026‑10‑29) | TCE‑1 was a **batch‑list pick mistake** (user confirmed; intended object is **TCE‑2**, 0.839 d, 3230 ppm). TCE‑1 itself is the 581‑d EB‑like dip (implied companion Rp/Rs ≈ 0.21) that flux triage vetoes (`0 ses2MesFail`); TCE‑2 passed triage and is paged in both engines. In‑house TCE‑2 page + 30‑stat vector produced 2026‑10‑29 (`modshift_0000000230013820_02_*`); the TEC `p2` chain job (job dir `0000000230013820_p2_S14-86_2min`, page `spocvet/sector14-86/S-1/230013/tess_0000000230013820_02‑modshift.pdf`) created the matching per‑row job dir the same day. Head‑to‑head on TCE‑2: **27/30 stats within 0.8 %**; only DMM (12–15 %) and TAT (16–28 %) exceed tolerance, in both blocks (the §10.2 shape‑family signature). |
| `63126950` p3 | **wall‑clock cap, RESOLVED** — first attempt: required step `ses_mes` exceeded the 7200 s timeout (`rc=None`). Retry at the 14400 s cap **completed at 7681 s** (2026‑10‑29), paged (`tess_…03‑modshift.pdf` + med), TCE‑3 triage PASS, gates pass (efflux 158.9, `at_valid=1`). Head‑to‑head: **med block all 15 stats ≤0.35 %**; alt block pri/sec/ter/pos carry a uniform ~1.5–1.7 % in‑house offset (fa1/fa2/dmm/shape ≤0.15 %); plus the single OE parity‑boundary case (110.4‑d, 1–2 transits in window: in‑house `sigoe=0` vs TEC 0.38/0.14 σ) |

All six in‑house pages + full 30‑stat vectors exist for these rows
(in‑house has no gate by design — §9 interpretation rule applies to the
efflux/at_valid cases; `230013820` TCE‑2 is the one true flux‑triage veto
and is now handled as its own batch row; `63126950` p3 completed on retry).

### 10.4 Root‑cause diagnosis of the branch‑specific divergences (2026‑10‑29)

Driver: [`tests/agent/probes/branch_flux_diff.py`](../../../tests/agent/probes/branch_flux_diff.py) (re‑derives the in‑house
med/alt flux through `dvt_fluxes.make_fluxes` with the wrapper's exact
arguments and diffs element‑by‑element against the TEC chain's own fit
inputs, preserved as `modshift_{1,2}_runstart.pkl`
(`pgmcmc_ioblk.normts/normlc/normes`; iter 1 = med, iter 2 = alt).

**1. The conditioned flux arrays are identical — to float precision.**
For both mirror TCEs and *both* branches (29117 pts / 58288 pts each):

| check | med | alt |
|---|---|---|
| point count (ih vs TEC) | equal | equal |
| time grid | exact (max\|dt\| = 0) | exact (max\|dt\| = 0) |
| flux, max rel. diff | ≤ 8e‑8 | ≤ 2e‑7 |
| noise scale (TEC err / ih MAD) | 1.0001 | 0.9998–1.0000 |

→ The "wide‑branch" divergences are **not** a conditioning difference.

**2. They correlate 1:1 with the trapezoid‑fit basin each engine lands in**
(from the TEC `tess_trpzdfit_*.txt` model column vs the in‑house run
logs; To values folded to the same transit):

| branch | | To | depth | T14 | T23 | stats verdict |
|---|---|---|---|---|---|---|
| 198281011 med | TEC | 1693.983 | 653 ppm | 6.83 h | 4.67 h | **matched** |
| 198281011 med | ih | 1693.987 | 652.5 ppm | 7.07 h | 4.74 h | |
| 198281011 **alt** | TEC | 1693.983 | **611 ppm** | 6.83 h | 4.67 h | **diverged** |
| 198281011 **alt** | ih | 1693.948 | **505.9 ppm** | 8.17 h | 8.16 h (box) | |
| 63126950‑3 med | TEC | (1751.03) | 693 ppm | 5.83 h | 1.67 h | **matched** |
| 63126950‑3 med | ih | 1751.053 | 693.5 ppm | 6.03 h | 1.49 h | |
| 63126950‑3 alt | TEC | 1751.029 | 606 ppm | 4.67 h | 2.50 h | **1.5‑1.7 % off** |
| 63126950‑3 alt | ih | 1751.032 | 606.2 ppm | 4.87 h | 2.39 h | |

Same input + same basin ⇒ stats agree; same input + different basin
(in‑house `scipy` fell into a shallow **box** solution on 198281011 alt)
⇒ every model‑dependent stat (pri/sec/ter/pos shifts, OE, DMM, TAT)
follows the model and diverges. This is precisely the AGENTS.md
"known issue" (chi‑square fit to secondary/terciary/positive data).

**3. Mechanism.** [`modshift_test.py`](../../../code/modshift_test.py) L466/L528: TEC seeds the trapezoid
minimiser from the DV ephemeris (`origests = [Per, To, depth, T14, 0.3 T14]`),
runs it with a fixed random seed (`np.random.seed(20261026)`,
maxstps 50000) and hands (Per, To) to the C++ `modshift` tool. The
in‑house engine fits the same (To, depth, T14, T23) problem with `scipy
minimize` in `trpz_fit.py`, also seeded from the DV XML. On shallow,
few‑transit signals the two optimizers settle in different local minima.

**RESOLVED (2026‑10‑30) — root cause found, fixed, verified.**
* **Root cause.** The in‑house `pgmcmc_setup` port had dropped the
  chain's "Test mcmc step" ([`pgmcmc.py`](../../../code/pgmcmc.py) L560,
  `pgmcmc_one_mcmc_step`), which **consumes RNG** (a `randn` per free
  parameter plus a conditional `rand` on the Metropolis test).  In the
  chain that step runs between `np.random.seed(20261026)` (L428) and the
  6‑start Nelder‑Mead (L497), so the minimizer's starts — and hence
  the basin selected on flat multi‑minima landscapes — depend on it.
  Omitting it shifted every in‑house start: e.g. 198281011 alt landed
  in a 505.9 ppm **box** instead of the production **611 ppm trapezoid**.
  (Same seed 20261026, same ioblk, same minimizer — only the draw
  position differed; float32/float64 of the flux was tested and is
  *not* the discriminator.)
* **Fix (in‑house, [`trpz_fit.py`](../../trpz_fit.py) + [`modshift_page.py`](../../modshift_page.py)).** Ported
  `pgmcmc_one_mcmc_step` verbatim; replayed the setup tail (pt init,
  "Test prior", "Test likelihood", "Test mcmc step" — everything except
  the chain's `pgmcmc_save_state`); moved the in‑house seed to
  *before* `pgmcmc_setup`, matching the chain's seed → setup →
  minimizer order.
* **Verified on the worst row.** 198281011 re‑paged with the fix: fit
  now lands in the production basin (611.26 vs 611 ppm; true χ² 544.0
  vs 543.76, 0.05 % apart) and **all 30 stats match TEC within 0.42 %**
  (before: whole alt block divergent).
* **χ² "anomaly" explained.** The in‑house log's `chi2 = 2.73` is
  `allOutput['fun']` = **log₁₀(χ²)** — true χ² ≈ 544 summed over
  the 510 `fitdata` points (≈ 1.07 per point, healthy).  The pkl's
  `chi2min` is the true χ² (543–546); the earlier "0.0094" came
  from normalizing by the 58 288 full‑array points instead of the 510
  fit window.  No scale mismatch, nothing to reconcile.
* **Batch re‑run with the fix** completed for all 50 rows
  (2026‑10‑31, after the system reboot wiped `/tmp` — workdir and
  product cache rebuilt from MAST; TEC job dirs under `runs/` were
  unaffected), **50/50 ok**.
* **Final parity tally.** Stat‑level differences dropped **404 → 206**;
  **18/50 rows now full parity** (all 30 stats within |Δ|≤0.05 σ or ≤1 %).
  10 rows moved from divergent to clean (incl. 417604820, 199162630, 63126950 p1,
  399787571, 459873029); 3 rows are TEC gate rows (no TEC stats, policy — §9);
  the 29 residual rows are characterized in
  [`inhouse/docs/iterations/sme50_modshift_parity_report.md`](sme50_modshift_parity_report.md) §5–§6 (systematic
  DMM‑up/TAT‑down bias in off‑anchor/multi‑dip systems; OE boundary;
  EB‑like multi‑stat clusters; TEC‑degenerate 0.0 stats). Evidence bundle:
  `runs/analysis/tec_chain_sme50_20261029/comparison/` (post‑fix stats tables + full
  comparison; `*_prefitfix.*` snapshots kept for before/after).
* Artifacts: [`tests/agent/probes/branch_flux_diff.py`](../../../tests/agent/probes/branch_flux_diff.py) (flux‑array diff) and
  [`tests/agent/probes/fit_basin_diff.py`](../../../tests/agent/probes/fit_basin_diff.py) (chain‑vs‑in‑house minimizer
  comparison); the `/tmp/opencode/sme_batch/branch_diff/*.npz` dumps were
  lost in the reboot and are regeneratable from the first driver.


## 11. SME-50 residual round 2: DMM per-event sign fix (in-house) + TAT/OE pinned to the C++ stale-state edge defect (2026-10-31)

Method: the production artifacts on the node are ground truth. (a) The
production `modshift` binary (compiled per-jobdir by the wrapper) was run
directly on each row's `tess_trpzdfit` files with the driver CLI args —
reproducing the TEC page statistics bit-for-bit on the verified rows (e.g.
`427240420` DMM `0.8626422738` to 10 decimals); (b) a debug-instrumented
local recompile (`/tmp/opencode/dbg/ms_dbg`, prints only, no engine change)
exposed the C++ internal DO_SHIFT states.

* **DMM: genuine in-house deviation, fixed.** C++ L316 keeps
  `indivdepths = MODSCALE * fabs(model-baseflux)` — the per-event depth is
  SIGNED (a negative window scale, i.e. flux anti-correlated with the model,
  contributes negatively to the mean/median). In-house `_dmm` had
  `depths.append(abs(s*fullmd))`. Where all window scales are positive both
  agree (`427240420`: both `0.8626422738`); where not, `abs` silently
  changes the ratio (`3462120`: in-house 1.22794 vs C++ 0.9300325468).
  Fixed ([`inhouse/modshift_page.py`](../../modshift_page.py) L694-707): `fullmd = abs(fullmoddepth)`
  (C++ L234 `fabs`) and signed `depths.append(s*fullmd)`. Verified on-file:
  `3462120` alt/med -> 0.9300326 / 0.8310170 (TEC 0.930033 / 0.831017);
  `427240420` unchanged. 50-row in-house re-run: **only the 30 dmm cells and
  the consequent flag strings changed** (spot: `417663178` med DMM
  1.0439971 -> 2.1332308 crosses the DMM gate, `DMM-MED` flag added —
  legitimate). Full re-tally (50-row re-run, 2026-10-31): DMM diffs 25 -> 2
  (survivors: `160618495 p2` med 0.640 vs 0.910, and the TEC-degenerate
  `441808642` med 1 vs 0.0); total stat diffs 206 -> 183; full parity 18 ->
  21 rows (recovered `187685079 p1`, `198384864 p3`, `298783705 p1`);
  residual 29 -> 26 rows. Comparator outputs:
  `runs/analysis/tec_chain_sme50_20261029/comparison/` (`sme50_full_comparison.txt`
  post-fix, `*(_predmmfix.*` snapshots, post-fix `inhouse_50_stats.csv`; the
  `*_predmmfix.csv` CSVs were also retained in `/tmp/opencode/sme_batch`).
* **TAT (e.g. `427240420` p1, TEC siglr = 0.0 vs in-house 190): C++ stale
  `midti` after MAD compaction — defect, reported NOT ported.**
  Instrumented C++ on the TEC file: `TAT-left tdepth=0` (ndat=14962) while
  `TAT-right tdepth=-0.0509` and the left depsig is 7.2379e-05 = the in-house
  left-half fit sigma (72.373 ppm) — i.e. the C++ left-half fit is good but
  `results.tdepth = data[midti].model` (L667) reads the PRE-rejection `midti`
  after the array was compacted (`ndat=m`, L650); for the left half
  (midti = array tail, phase 0 is the half's upper boundary) any rejected
  point shifts that slot out of the live range -> stale/OOB read -> tdepth
  0 -> `siglr` guard -> 0. In-house recomputes `midti` after rejection
  (L313) and fits the left half at -72.9 ppm / 72.4 ppm — the well-posed
  value. Same defect family as §6 (TAT right-half OOB) and the edge-behavior
  audit (decision_inhouse_vs_tec.md).
* **OE (rows `289451806`, `298290403`, `389765689`, `63126950` p3: TEC
  sigoe 0.03-20 vs in-house 0.0): C++ stale `results.tdepth` leak through
  the `j==0` early return — defect, reported NOT ported.** The dip sits in
  the EVEN parity class (in-house agrees: odd class early-returns with no
  in-transit model, even fits at -698.5 ppm ≈ C++ even -0.000698). C++
  `j==0` early return (L584) does NOT reset `results.tdepth`, so
  `results.odddepth = results.tdepth` copies the PREVIOUS (TAT-right) depth:
  instrumented C++ shows OE-odd tdepth = -0.000668233511 = bit-identical to
  the immediately preceding TAT-right tdepth, producing a non-zero `sigoe`
  from stale state. In-house guards `sigoe -> 0` (well-posed: one parity
  class has no in-transit signal).
* Artifacts: [`tests/agent/sme50/sme50_dmm_geometry_probe.py`](../../../tests/agent/sme50/sme50_dmm_geometry_probe.py) (C++-exact DMM
  reproduction + attribution per row), [`tests/agent/sme50/sme50_residual_rootcause.py`](../../../tests/agent/sme50/sme50_residual_rootcause.py) (dip-structure classification),
  `/tmp/opencode/dbg/ms_dbg` + `ms.cpp` (instrumented build).

## 12. Banded (memory-bounded) `_outlier_keep` (parity-preserving, 2026-11-06)

```
.venv/bin/python tests/agent/probes/band_outlier_keep_check.py
```
Checks 1-2: keep-sets EXACTLY equal old-27 vs new across 4 forced band
ceilings (default, 100k, 2k, 64 elements -- i.e. band=1 included), 30 shapes
x 2 seeds (noise / noise+dips / ramp / duplicates / near-ties).
Check 3 (big case, ~2.9e9 gathered elements): keep-sets exactly equal; old
97.4 s vs new 129.5 s (banded regime is ~33% slower single-threaded in the
hottest case; peak memory ~=70 GiB -> <1 GiB).
Check 4: degenerate paths (n<3, constant resid, zero-window -> new impl
raises a clear ValueError while old-27 dies in numpy's "negative
dimensions"; NaN -> fallback loop) -- all agreed/expected.

Why: the 2026-10-27 single-matrix gather materializes (n x wmax) floats; on
federated multi-sector curves wmax grows with the transits stacked in the
densest phase region -- TIC383648251 p4 (629,925 points, wmax 103,621)
requested 486 GiB and died (`numpy._core._exceptions._ArrayMemoryError`) in
the 2026-11-05 1000-TCE S14-86 pass, and a 16-32 GiB workstation could not
have started it at all. The band caps in-flight elements at
`_OUTLIER_KEEP_MAX_ELMS` (32M in [`inhouse/modshift_page.py`](../../modshift_page.py)) and fetches each
window's exact k-th and j-th smallest with two `np.partition` calls (exact
per-row selections; +inf padding sorts last so a middle rank can never land
on it) -- the same values the old `np.sort` produced, the same
`(up + dn) / 2.0` arithmetic. Bit-identical for ANY band size; the band is
resource policy, not a parity knob (no config.yaml entry).

E2E (runs/archive/inhouse_1k_s14_86_2026-11-05): `199688420 p1` and `3473481 p2`
stats.json (alt+med) byte-identical to pre-fix output (md5 5c3a0b3b...,
7bf783cd..., 21e1dd15..., f09b380e...); `383648251 p4` -- the former OOM
TCE -- completes (6264 s) with both pages and zero non-finite stats among the
150 keys per page.

### 12.1 Bounded-concurrency bands (K=2 default, cap 4) + sub-step timing

(2026-11-06, same day; the two changes ride the same verification chain.)

**Concurrency.** The single-threaded band loop is ~33 % slower than the old
sort path in the hottest regime (the measured price of the memory cap), so the
bands are now worked by a bounded thread pool: at most
`_OUTLIER_KEEP_CONCURRENT_BANDS = 2` bands (hard-capped at 4 in code) in
flight.  Bands are independent (exact per-row order statistics; disjoint
`local` slices; the gather/partition C kernels release the GIL), so the keep
set is bit-identical for any concurrency -- throughput policy, not a parity
knob, and deliberately no [`config.yaml`](../../config.yaml) entry (user-approved 2026-11-06).
Memory arithmetic: K x ~0.8 GiB of scratch on top of the ~1 GiB process
base -> a single heavy job peaks ~3 GiB at K=2 (vs unbounded before),
comfortable on a 16 GiB workstation with 4-5 such jobs in flight.

Measured (standalone, the 2.9e9-element battery case, single-threaded node
slice): K=1 103.4 s -> K=2 51.9 s (2.00x) -> K=4 26.1 s (3.95x); all three
keep sets EXACTLY equal to the 2026-10-27 reference (`all OK`,
`band_outlier_keep_check.py`, now with K=1/2/4 variants on every battery
case).  Under CPU saturation (batch sharing) the speedup degrades to ~1.0x
-- concurrency never hurts: neutral when cores are contested, ~2x when they
are free.

**Sub-step timing.** `timing.json` gains a purely additive `substeps`
section (absent when not requested; the `stages` / `total_s` /
`interpreter_overhead_s` semantics are unchanged): `lc_load`,
`median_condition` (the med detrend), `fit_<alt|med>`
(setup/minimizer/model + likecount), `page_<alt|med>`
(center_and_geometry; the five DO_SHIFT passes `main` / `tat.left` /
`tat.right` / `oe.odd` / `oe.even`, each with `outlier_keep` / `correlate` /
`other` + n/wmax/band metadata; `dmm`; `render`).  All timing code is
off-by-default (`times=None`) and only reads sizes the code already computes.

**Verified (the final code, both pieces together).**
1. `band_outlier_keep_check.py` (K variants + band ceilings + degenerate +
   2.9e9 big case): ALL OK, EXIT=0.
2. Light E2E, `3473481 p2` (scratch workdir, exact original argv/label):
   both flux pages' stats.json BYTE-IDENTICAL to the pre-change reference
   (md5 chain 21e1dd15... alt / f09b380e... med; only the output `pdf`
   path key differs by construction), full sub-step table present
   (outlier_keep ~98 % of the main pass, minimize ~99 % of the fit).
3. Heavy E2E, `199688420 p1` (both pages, 6615 s, K=1 serial build):
   stats.json BYTE-IDENTICAL to the pre-change reference (5c3a0b3b... alt /
   7bf783cd... med); sub-step table shows the cost centre split
   (main 915 s / TAT 1092 s / OE 1281 s of the 3300 s page, all
   outlier_keep).
4. Heavy E2E, `199688420 p1` on the K=2 build (final code modulo the
   timing instrumentation placement, which #2 proved byte-parity on the
   final code): wall 4981.5 s vs 6614.7 s on the K=1 build (1.33x, while
   sharing the node with the 8 batch workers), with the `main` pass's
   outlier_keep 913.9 s -> 447.6 s (alt) and 921.4 s -> 447.5 s (med) =
   ~2.0x on the hot path; both flux pages' stats.json BYTE-IDENTICAL to
   the pre-change reference (5c3a0b3b... alt / 7bf783cd... med; only the
   output `pdf` path key differs by construction).
