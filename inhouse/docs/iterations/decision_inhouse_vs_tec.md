# Decision: in-house pipeline is production; the TEC chain is the oracle

**Date:** 2026-10-26 · **Status:** decided (user-approved 2026-10-26) ·
**Branch:** `fix-dmm-parity` · **Record:** see CHANGELOG 2026-10-26 entries

## Decision

For the TESS-ExoClass modshift product, **the in-house pipeline
([`inhouse/`](../../)) is the production path — stats and page**. The TEC production
chain ([`code/`](../../../code/), run as-is via [`code/tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py)) is retained
**exclusively as the reproducibility oracle and regression gate** for TEC
statistics. We do **not** optimize the TEC chain into a production
runtime, and we do **not** depend on the TEC C++ engine
([`code/modshift.cpp`](../../../code/modshift.cpp)) for either stats or page drawing.

Rationale for the three options considered:

| Option | Verdict | Why |
|--------|---------|-----|
| 1. In-house code | **adopted** | Deterministic fast single pass; owns its numerics; page already drawing-faithful; stats parity demonstrated (§Evidence) |
| 2. TEC code, optimized | rejected | A reference is an oracle only while it is *fixed*; optimizing TEC's sampling/numerics makes the reference move, and we inherit 15 stateful stages + C++ handshakes as maintenance surface at ~10 min/TCE |
| 3. Mix (our code + TEC C++) | rejected as a dependency; **C++ kept as an audit oracle** | Both C++ jobs (stats math, gnuplot page) are already matched in-house; the remaining gaps are *formula* gaps, closed by porting math, not by calling the C++ |

## Evidence (as of 2026-10-26)

- **Parity:** seeded TEC chain (official reference path, `--no-skyline`,
  seeded per-TCE fit) vs in-house batch, 8 paged TCE×2 iterations
  (`/tmp/opencode/chain_15tce_seeded/` vs
  `runs/archive/inhouse_15tce_2026-10-25_ticksfix/`):

  | TCE (S14‑86) | vs 10‑16 TEC ref (max headline Δ) | vs in‑house (max headline Δ) |
  |---|---|---|
  | 347538174 | 0.00–0.005 | **Med Pri +1.84** (IH 207.9), else ≤ 0.61 |
  | 64214215 (anchor) | 0.00 | ≤ 0.07 (left‑right 0.12–0.13) |
  | 311703724 | 0.00 | ≤ 0.47 |
  | 207425203 | ≤ 0.06 | ≤ 0.14 |
  | 416368336 | ≤ 0.005 | ≤ 0.31 (left‑right, both iterations) |

  (7 further TCEs pending: the first seeded batch cut all 7 of them at
  `ses_mes` on a 600 s wall cap — a budget issue, not a TEC verdict;
  re‑run in progress with `--req-timeout 3600`.)
- **Accepted residuals** (documented, not gaps): 22 s / 0.33 % in‑transit
  width (3rd‑decimal sec/ter/pos tick labels only); left‑right
  sigmas ~0.1–0.3 off.
- **Open residual:** 347538174 MED Pri (IH low ~1.8) — formula to be
  ported from the TEC side; 156002449 med pri/TAT class (one of the 7
  pending; re-judge with the seeded reference).
- **TEC chain quality** (why it is not a production candidate): non‑
  deterministic stochastic fit (unseeded 6×Nelder‑Mead; the single TEC-
  source change we make is the user-approved per-TCE seed), `xtol/ftol`
  silently ignored by Nelder‑Mead, SES >10 min/TCE with silent-drop
  under any shorter wall cap, numpy≥2 0-d crashes, hardcoded `/pdo`
  contracts, `S{sector}` and `cadPerHr=6` implicit handoffs, self-
  deleting plot scratch. Full catalogue: [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md).
- **Goal fit:** the project exists to *port* the TEC modshift page into
  the in-house TESS-ExoClass engine; the TEC chain is the ground-truth
  yardstick for that port (AGENTS.md: TEC statistics are the ground
  truth).

## Engine-parity adjudication: residual decomposition (2026-10-26)

The remaining stat residuals on the 15‑TCE anchored batch were fully
decomposed (per page: `tdepth`, `rmsmin`, `nintrans`, `tstart/tend` gate,
mid point, model scale — from both engines at the same (P, To)). No
unexplained engineering divergence remains:

1. **TEC tstart/tend scan defect (TEC side — reported, NOT ported).**
   The in‑transit window scan in [`code/modshift.cpp`](../../../code/modshift.cpp) (L196–L215, L219–L222)
   walks the phase‑sorted array with an accidental double `i++` (even array
   indices only), stops at the first base sample *it happens to visit*, and
   mirrors when the blob is found on one side. Consequences: (a) 347538174
   alt — a 4 ppm deviant edge point (sorted index 1745, odd) is invisible to
   the scan (nintrans 120 vs a model‑faithful 121; pri +0.86); dropping one
   unrelated OOT base point (transit untouched) flips the parity and moves
   the as‑run pri 210.3453896920 → 211.2359356895 — the statistics depend on
   data composition, not the transit; (b) 38680052 (both pages) — on the
   holey convolved trapezoid the first‑base stop + mirror produce a
   symmetric gate that contradicts the pipeline's own model column
   (med: gate to +0.025524 with no model signal beyond +0.018258; alt: gate
   +0.020127 vs model signal to +0.023947), nintrans 4195/3307 vs
   3606/3625, all other internals identical to <0.1%. Batch inventory: at
   each page's own epoch the parity gate differs from the model‑faithful
   gate on 22/30 pages (19 off by exactly one in‑transit point,
   0.02–0.23 % in pri; 3 with a different gate but equal raw count).
   **Per the 2026‑10‑26 user ruling — replicate TEC results but do not port
   TEC bugs — the in‑house engine keeps the model‑faithful window
   (min/max of the deviant extent of the blob crossing phase 0); the
   finding is reported upstream:** [`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](../tec_issues/tec_modshift_gate_bug.md).
   [`inhouse/`](../../) code was **not** changed for this.
2. **Fit‑basin / epoch surface (expected, both sides).** The two fits
   (in‑house vs seeded TEC chain) land on slightly different (P, To); the
   mid‑point sampling of `tdepth` and the `∂pri/∂To` quantization then
   differ by up to ~1–2.5 units on the steep pages (277507814, 38680052,
   156002449, 12938488, lr pages). Both engines' pri surfaces respond to
   the last tens of seconds of epoch; this class is an intrinsic
   property of statistic quantization on the cadence grid, not an engine
   mismatch — the in‑house engine and C++ agree to within the quantized
   pool on every non‑outlier page once the (known, TEC‑side) ±1 in‑transit
   point and the (P, To) offset are accounted for.
3. **In‑house fit stage (small, in‑house side).** At matched (P, To) on
   the shared chain file, in‑house's own pipeline (own detrended LC +
   trapezoid) adds ≤0.07 (38680052) / +0.25…+0.30 (277507814) to pri
   relative to running its own engine on the TEC file — the in‑house
   trapezoid/LC fit converges marginally differently (depth/noise), which
   is legitimate in‑house behavior, not an engine defect.
4. **TAT anchor closure — 64214215 (2026‑10‑28, quantified).**  The anchor
   TAT residual (in‑house alt 1.393 / med 1.104 vs TEC oracle alt 1.518 /
   med 1.238; the other ten stats on both pages are within ≤0.5 %) was
   decomposed with the instrumented as‑run C++ engine
   (`/tmp/opencode/tatdbg/modshift_tatdbg`, TATCOMP per‑half output).  At
   the same (P, To) the in‑house TAT **reproduces the TEC engine to
   ~0.5–2 %** (1.393/1.104 in‑house vs 1.387/1.125 TEC engine), so the
   left/right formula is a faithful port — nothing to fix or port.  The
   residual against the recorded oracle is the transit‑centre (To)
   knife‑edge on this epoch‑sensitive stat (class 2 above): TAT is the
   single most To‑sensitive of the 16 tests, and the in‑house fit centre
   sits a few milli‑days off the one TEC's recorded oracle used.
   **Disposition: closed as an accepted To‑sensitivity residual**; the
   in‑house TAT formula is retained unmodified.

Net: **engine parity = exact up to the quantified TEC gate defect +
fit‑basin terms; zero residual engine divergence unexplained** (verifiable:
[`tests/agent/probes/c_gate_sim.py`](../../../tests/agent/probes/c_gate_sim.py) reproduces the C++ gates 1:1;
[`tests/agent/probes/d_gate_inventory.py`](../../../tests/agent/probes/d_gate_inventory.py) per‑page gate table;
[`tests/agent/probes/b_decomp_38680052.py`](../../../tests/agent/probes/b_decomp_38680052.py), `b_decomp_rest.py`,
`ih_on_chainfile_IHepoch.py` decompositions).

## Edge-behavior audit (2026-10-26)

Follow-up audit, question: *have we corrected anything in the in‑house
pipeline to match a TEC bug, just to replicate its results?*  Verified
against the as‑run C++ binary + the in‑house engine, per item:

1. **Reported gate-scan defect (stride-2 scan + first-base stop): NOT
   ported.** No even-index pattern anywhere in [`inhouse/`](../../); the gate is
   the min/max of the deviant extent of the blob crossing phase 0
   (`_center_and_geometry`). C++'s mirror fallback (`modshift.cpp`
   L219-222), part of that defect, had been ported as a defensive
   branch; it is **unreachable** for an epoch-centred trapezoid (the
   deviant blob always surrounds phase 0 — all 30 anchored-batch gates
   satisfy `tstart < 0 < tend`, [`tests/agent/probes/gate_branch_probe.py`](../../../tests/agent/probes/gate_branch_probe.py)),
   and was **removed** in this change; bit-level invariance confirmed
   (11 stats × 6 pages identical at the run‑2 (P, To), including the
   most epoch-sensitive 347538174 / 38680052 pages).
2. **TAT one-sided `s = -1` path (LIVE on all 30 pages).** The TAT
   right half (phase 0..0.5) always hits the `s = -1` gate case: the
   entry gate fires at j=0 and the egress gate at the first OOT point,
   so `e` = 58..1811 (all pages: [`tests/agent/probes/gate_branch_probe.py`](../../../tests/agent/probes/gate_branch_probe.py)).
   In‑house reproduces the C++ j=-1 term **without** the out-of-bounds
   `data[-1]` read and, by parity, takes only that term in the `s < e`
   branch. The prior code comment claimed "C++ s == -1, e == 0"; the
   measured e is always > 0, so literal C++ would additionally include
   the j=0..e-1 in-transit model terms — which in‑house does **not**
   take. Measured impact (251878904 med, where the standalone pipeline
   reproduces the production TAT exactly): **omit** = TAT 3.00,
   **include** = 2.98, C++ oracle 3.0141 — i.e. the surface detail is
   second-order (within ~0.03) and in‑house sits inside the batch TAT
   parity band (gaps ≤ 0.065). A controlled right-in-transit flux
   perturbation (+2780 / +8339 ppm) shows C++ and in‑house TAT
   co-moving within 0.08 ([`tests/agent/probes/tat_sminus1_perturb.py`](../../../tests/agent/probes/tat_sminus1_perturb.py)),
   consistent with the two engines sharing the effective surface at
   batch parity precision. **Disposition:** keep the ported behavior
   (it reproduces the oracle at measured precision); the code comment
   now states exactly what is implemented and what was measured. The
   C‑side finding is also extracted as a standalone forwardable
   report: [`inhouse/docs/tec_issues/tec_tat_oob_bug.md`](../tec_issues/tec_tat_oob_bug.md).
3. **Conventions (not bugs).** Phase frame [−0.25P, +0.75P),
   `baseflux = MODE(model)`, flat-OOT shift search, MAD outlier
   rejection, and the OE epoch-stepping are deliberate matches of the
   reference *methodology*; each is defensible on its own and required
   for parity (documented in the in‑code comments).

Bottom line: **no TEC bug behavior was ported.** Two TEC *edge
behaviors* are matched — one removed (proven dead), one kept and
documented with a measured, second-order impact — and the rest are
reference-faithful conventions.

## Degenerate-input hardening (2026-10-27)

Pre-share robustness sweep ([`tests/agent/probes/degenerate_sweep.py`](../../../tests/agent/probes/degenerate_sweep.py) +
[`tests/agent/probes/determinism_sweep.py`](../../../tests/agent/probes/determinism_sweep.py)). Two latent defects in degenerate
(no-signal) corners were found in the in-house engine and fixed; both
paths are unreachable for real flux-triaged TCEs and neither change
touches a numerically used line (verified: 11 stats × 6 anchored-batch
pages bit-identical to the run-2 reference after the change):

1. **`nintrans == 0` branch (`_do_shift`):** the in-house line
   `nintrans = max(1, W)` referenced an undefined `W` (NameError) and
   was dead anyway (the value is unused; the function returns
   immediately). Restored to the literal C++ L744-745 `return;`, and
   `make_modshift_page` now raises one clean, documented
   `ValueError` ("no in-transit points … C++ row is all-zero") instead
   of a `KeyError`.
2. **Flat / zero-depth model:** the C++ reference emits an all-zero
   stat line and a NaN convolved profile that breaks its own gnuplot
   script (measured: `line 127: undefined variable: nan`). The
   in-house engine raises a clean, explicit `ValueError` instead
   (strictly better; uses the same 1e-10 "no in-transit model" test as
   C++ L562-583, i.e. a 1e-4 ppm floor that no detected transit falls
   below).

Both degradations are *avoided reference NaN/zero behavior on inputs
the reference itself handles as UB* — not ported TEC quirks.

**Determinism verified** ([`tests/agent/probes/determinism_sweep.py`](../../../tests/agent/probes/determinism_sweep.py), 6
anchored-batch pages): 3 in-process runs + BLAS/OpenMP thread budgets
1 and 4 all bit-identical (IEEE `==`) on all 11 stats; NaN stats are
explicitly flagged, never masked by float equality.

## Population-coverage sample v2: class-stratified S14-86 sample (2026-10-27)

 The first out-of-batch sample (12 "plausible-planet" TCEs) was the
 wrong frame: the share-readiness question is how the engine behaves on
 the *full phenomenology* of the SPOC TCC list, not just clean
 transits.  The sample was redesigned (`tests/agent/
 pick_s14_86_strata_v2.py`) around explicit strata:

 - **p2+ candidates** (planet number 2,3,...; the SPOC list carries up
   to 6 co-detected candidates on one target — we must exercise those,
   not only the first-detected TCE);
 - **eclipse-binary-like** (depth >= ~8 %, incl. one > 100 % depth,
   i.e. a background-EB/blend signature);
 - **blend/artifact fits** (Rp > 40 R_earth, fitted R* up to ~61 R_sun
   — the catalog's garbage-fit corner);
 - **shallow/variability-like** (0.4-30 ppm, incl. noise-floor
   signals);
 - **faint** (TESSMAG > 13.5, the instrumental-noise regime, incl. a
   17.8 mag) and **bright** (< 11, saturation-adjacent);
 - **planet-normal**, spread over P 0.2-1150 d, depth 0.4-7 700 ppm,
   Rp 0.1-30 R_earth, b 0.01-0.99.

 Selection: 25 rows from a 1 299-TCE screened pool (stride-8 sample of
 the 10 402-target run catalog), per-stratum deterministic
 farthest-point in (logP, logdepth, logRp, TESSMAG, b, logntrans),
 with TESSMAG-bucket coverage (<11/11-12/12-13.5/>13.5 each >= 2).

 Two infrastructure decisions locked in by this redesign:

 1. **TESSMAG source.** The DV XML carries no photometry; the SPOC
    DVT FITS primary header does (``TESSMAG``).  Screening uses a
    ~256 KB HTTP range read of the DVT (header only) so 1 300
    targets' magnitudes cost ~300 MB, not ~100 GB; the final values
    are re-read from the full staged DVT.
 2. **Pre-staged, identical seeds for both engines.**
    [`tests/agent/batches/stage_products.py`](../../../tests/agent/batches/stage_products.py) stages the exact DV-XML +
    federated DVT pair each engine will consume into one flat dir
    (`--xml-dir`/`--fits-dir`, verified offline per row).  Rationale:
    (a) the in-house wrapper's cold-cache MAST resolution is broken
    via astroquery's `Observations.download_file` (deterministic
    `FileNotFoundError` on this astroquery build — the search finds
    the product, the local write path fails; the exact-name portal
    download works); (b) the per-sector scan picks *different*
    reprocessing runs per target (s0014-s0050/55/60/78/86 exist for
    the same TCEs), so letting the two engines resolve independently
    risks a parity comparison across different seeds.  Pre-staging
    pins both engines to the same seed XML and DVT.

  ### Parity results (2026-10-28)

 Read-only rollup of the evidence this sample produced: `tests/agent/
 strata_parity_summary.py` recomputes everything below from the staged
 artifacts (no engine is re-run; the JSON lands at `<scratch>/
 strata_parity_summary.json`; paths are overridable per `agent_env.py`).
 All 27 *requested candidates* (25 distinct TCEs; 258827113 carries
 p2/p3/p4) sort into four clean classes:

 | Class | n | Meaning |
 |---|---|---|
 | **both paged the SAME candidate** | 10 (9×p1 + 18269802 p2) | direct parity; line-by-line comparable |
 | **TEC chain not paged, in-house paged** | 11 (all p1) | the chain gave up on that target (multi-candidate `ses_mes` stall / flux-triage gate) — a **TEC pipeline issue, not a parity defect** (reported, not ported) |
 | **candidate-gating** | 3 (258827113 p2, 286548040 p2, 287193769 p5) | the chain vetted the requested candidate out (`SecondaryOfPN_01` / `AltDetFail`) and paged the **primary (pn=1)**; in-house paged the requested one — a **triage-gating difference**, exactly what the p2+ stratum was meant to exercise |
 | **neither paged** | 3 (258827113 p3, p4; 235679672 p1) | not paged by either engine |

 **Direct parity (the 10 both-paged candidates).**  Nine of the ten agree
 to about 1–8 % (worst 8.4 % on Sec) on both the median and
 alternate-detrended pages; their remaining disagreements sit on statistics
 already tracked as open items (**DMM** up to ~78 % on `53076211` med,
 **TAT** up to ~23 % on `33530577` alt plus a zero-vs-nonzero edge on
 `94119244`, **Pos** up to ~22 % on `85466025` alt) — i.e. the diverse
 sample does **not** expose a new population-wide discrepancy on primary
 candidates.

 The **tenth** — `18269802` p2, the one row where both engines page a
 co-detected secondary (a ~11.9-d dual; the two periods agree to ~0.1 %, so
 it is the *same object*, not a candidate-matching artifact) — is the
 **single worst row of the sample**: Pri/Sec/Ter differ by a factor of ~2
 (the in-house alternate-page significance even sign-flips, e.g. alt Pri
 TEC +15.3 vs in-house −1.1), and TAT / Shape / DMM diverge.  So
 **co-detected p2+ candidates are where in-house parity is currently
 weakest**, and this is a real fit/statistics divergence on a genuine
 second planet — the top follow-up for this sample (deep-dive below).

 The p2+ stratum therefore surfaces **both** phenomena: where the
 candidate is a genuine co-detected planet it is paged by both engines
 (18269802) and is the worst parity case; where the requested candidate is
 vetted out as a secondary detection (the other p2+/p5 rows) the chain keeps
 the primary, a **triage-gating difference** (the `SecondaryOfPN_*` /
 `AltDetFail` codes in [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md)), not an
 engine defect.  Core-statistics parity holds across the full phenomenology
 exercised here (EB-like, blends, shallow, bright and faint).

 **Reproducible deep-dive.**  Per-statistic engine fidelity at identical
 seeds (in-house vs the as-is C++ `modshift` binary; the port-fidelity
 residual `engine_gap` separated from fit-basin differences) lives in
 [`tests/agent/probes/engine_check_all_15tce.py`](../../../tests/agent/probes/engine_check_all_15tce.py) (planet-aware; `EC_CHAIN` /
 `EC_ARTS` / `EC_CSV` / `EC_OUT`), with the runbook in
 [`inhouse/docs/iterations/reproduce_evidence.md`](reproduce_evidence.md).

 ## Consequences / guardrails

1. **Parity is a regression gate.** [`tests/agent/parity/tec_ref_compare_15tce.py`](../../../tests/agent/parity/tec_ref_compare_15tce.py)
   (seeded TEC batch vs 10‑16 TEC ref vs in-house) must be re-run after
   any in-house change to flux conditioning, the trapezoid fit, or any
   statistic; a delta beyond the accepted residuals blocks the change or
   gets a documented exception.
2. **TEC chain stays as-is.** The only TEC-source modification in the
   repo is the per-TCE RNG seed ([`code/modshift_test.py`](../../../code/modshift_test.py), commit
   `0cec43e`, user-approved, algorithm-neutral). No sampling,
   tolerance, or performance "optimizations" to TEC code — that would
   move the reference.
3. **Close gaps by porting math, not machinery.** Remaining formula-level
   stat differences are resolved by reading the TEC formulas (Python +
   `modshift.cpp`) and implementing them in [`inhouse/`](../../) (fit/stats modules).
   `modshift.cpp` may be used as a **second-opinion oracle** for specific
   formulas while debugging — never as a runtime dependency.
   **Exception (2026-10-26 ruling):** where a delta is attributable to a
   defect in the TEC implementation itself (e.g. the tstart/tend
   parity-stride scan, §Engine-parity adjudication), we do **not** port
   the defect into [`inhouse/`](../../); it is reported to the TEC team
   ([`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](../tec_issues/tec_modshift_gate_bug.md)) and the in-house
   model-faithful behavior is retained and documented.
4. **Accepted residuals** stay accepted unless re-opened with evidence;
   they live in the in-house docs and the CHANGELOG.
5. **Re-validate when TEC changes.** If the TEC pipeline code or
   versions (DV rev, `ses_mes_stats`, `pgmcmc`) are updated upstream,
   re-run the oracle batch before claiming parity.

## Issue-2 resolution: candidate-specific DVT extensions (18269802) (2026-10-28)

**Problem.**  On the six-candidate co-detected target `18269802` p2 the
in-house alt/med pages diverged from the chain (sign-flipped
Pri −1.05 vs +15.35; TAT 4.83 vs 1.975; FRed 0.31 vs 3.12 on alt),
while the anchor-class targets all matched to ≤0.5 % (the TAT
knife-edge being the only accepted residual).  The To-decomposition
(see `Engine-parity adjudication`) showed the conditioning —
in-house's own conditioned LC + valid mask — was the driver on this
target, not the minimiser: fed the chain's LC, the in-house fit lands
on the chain's clean model (To 1994.1325, depth 34 446 ppm, the
depth-bound edge the chain also sits on).

**Root cause (proven, byte-level).**  [`inhouse/dvt_fluxes.py`](../../dvt_fluxes.py) read the
candidate photometry extension **`TCE_1` for every candidate**.  The
chain reads one extension per candidate — [`code/dvts_bulk_resamp.py`](../../../code/dvts_bulk_resamp.py):
`for ii in range(nTces): extname = 'TCE_{ii+1}'` — so the chain's
valid mask (finite-ness of the candidate's own `LC_INIT`) and the
iteration-1 flux (the candidate's own `LC_DETREND`) come from
**`TCE_pn`**.  Verified on S14-86 with the identical dvt.fits
(md5 `a923d9eb…` on both sides):

- finite-based valid set from `TCE_1` columns = **10 877** points —
  exactly the in-house count; from `TCE_2` columns = **8 122** —
  exactly the chain count, and the `TCE_2` set equals the chain's
  sesmes `validData` set exactly (set equality), while the `TCE_1`
  set does not;
- in-transit `TCE_1` vs `TCE_2` `LC_DETREND` differ by a median of
  ~7 752 ppm (max ~4.7e4 ppm) in the co-detected eclipse regions —
  the candidate-1 and candidate-2 columns describe different
  eclipse assignments there, so both the mask *and* the med/alt
  values were affected;
- the 2 755 extra in-house points sit across all four sectors and are
  exactly the large-excursion (deep-eclipse) region — median raw
  deviation 5.5 %, >5 % for 1 452 of them.

For single-candidate TCEs `TCE_1` **is** `TCE_pn`, so no anchor-result
could ever have shown this — consistent with every anchor-era parity
result.

**Fix (implemented + verified).**  `dvt_fluxes._per_visit(...,
planet=1)` now reads `TCE_{planet}` (KeyError when the candidate is
absent from the dvt), `make_fluxes(..., planet=1)` passes it
through, and the driver passes `--planet`.  Standalone re-run
(`--dvt` path) on `18269802` p2:

- valid = **8 122, identical grid to the chain**;
- **med page bit-identical** to the chain (max Δ 0.0 ppm over all
  8 122 points — `1+LC_DETREND` is a pure column read);
- **alt fit in the correct basin** (To 1994.1322, depth 34 446 ppm,
  all stats correctly signed — the confusion is gone);
- anchor `64214215` p1 (p1 → `TCE_1`, the already-correct
  extension): standalone and chain-LC re-runs bit-identical to the
  previous production run (Δ ≤ 0.05 % on 9/10 stats, the TAT
  knife-edge unchanged at −8.2/−10.8 % oracle-relative).

**Residual root-caused + fixed (Issue‑2b, same day).**  The standalone
ALT-page stats were still 5–20 % off on `18269802` (while the anchor
matched to ≤0.5 %); the alt flux differed from the chain's stored
`altDetrend` by ~0.15–0.2 %.  The in-house smoothn port is a line-for-line
copy of [`code/fluxts_conditioning.py`](../../../code/fluxts_conditioning.py) using the same [`code/smoothn.py`](../../../code/smoothn.py)
(now vendored as [`inhouse/smoothn.py`](../../smoothn.py), a byte-for-byte copy — see
2026‑11‑05) — so the difference was an *input*.  The chain's sesmes log for p2
(`steps/ses_mes.log`) records `pulse: 1.500000 fitdur: 0.893002` and
smthparm `0.38034 … 81.63 …`, while in-house had `… 62.75 …`:
[`code/ses_mes_stats.py`](../../../code/ses_mes_stats.py) sizes the smoothing window with
`searchDurationHours = min(max(pulsedur, duration), 15.0)` where
**pulsedur = the DV XML `planetCandidate@trialTransitPulseDurationInHours`**
([`code/gather_tce_fromdvxml.py`](../../../code/gather_tce_fromdvxml.py)), a per-candidate field
`parse_dvxml` never extracted.  In-house's placeholder evaluated
`max(fitdur, fitdur)` — invisible on the anchor (pulse 1.0 h < fit
1.175 h, so the chain used fitdur = what in-house used) but decisive on
p2 (pulse 1.5 h > fit 0.893 h: chain durat 9 / 91-cadence medfilt window
vs in-house 6 / 61).  Fix: `parse_dvxml` now returns `pulse_dur_hours`;
the driver passes it through `make_fluxes(..., pulse_dur_hours=)` so
`_per_visit` evaluates the chain's formula verbatim (missing pulse →
fitdur fallback).  Verified standalone re-run (`--dvt`): smthparm
`0.38034 … 81.63 …` (chain-matching), **alt flux vs the chain's stored
`altDetrend`: median 0.06 ppm / 6.2e-8 relative, max 9.2e-7** – the
smoothn port is proven faithful to ~1 ppm – and the standalone **ALT
page matches the oracle on all 11 stats to ≤0.51 %**
(Pri 15.34/15.35, TAT 1.975/1.975, FRed 3.119/3.12); MED is 8/10 with
the DMM + TAT residuals in the accepted To-knife-edge class.  Anchor
`64214215`: unchanged (≤0.05 % vs its previous production run — there
the chain's own `searchDurationHours` equals the fitdur, so the fix is
a no-op, exactly as the chain log predicts).

**Parity mode (implemented + verified).**  Driver option
`--chain-lc-dir` + `dvt_fluxes.make_fluxes_from_sesmes` consume the
chain's own fit inputs — `tess_sesmes_{TIC}_{PN}.h5d`
(`time`, `validData`, `altDetrend`) and sibling
`tess_dvts_{TIC}_{PN}.h5d` (`lc_med_detrend`), exactly as
[`code/modshift_test.py`](../../../code/modshift_test.py) L407-441 — instead of re-deriving them.
On `18269802` p2 this reproduces the oracle to **≤0.5 % on every
ALT-page stat** (Pri 15.34/15.35, TAT 1.975/1.975) and 8/10 on MED
(the residuals, DMM +2.0 vs −2.6 and TAT 0.99 vs 0.15, are the
accepted To-knife-edge class).  Use it whenever the chain jobdir is
present and byte-parity on hard targets is the goal; `--dvt` remains
the standalone-production path.

## Configuration decision: transparent tunables in a shared YAML (2026-10-28)
User request: the statistical-test thresholds, window parameters and
other decision arguments must be **visible to the user** and come from a
**configuration YAML that travels with the run outputs**.  Decision and
scope:

- **Single source of truth:** [`inhouse/config.yaml`](../../config.yaml) (documented,
  commented, chain-parity knobs marked `(parity)`), loaded/validated by
  [`inhouse/config.py`](../../config.py) whose `DEFAULTS` are the engine's shipped values.
  Unknown keys and type errors are hard errors; partial override files
  are supported (`--config`).
- **Zero behaviour change by default:** with the bundled file (or none)
  the engine is bit-identical to before — verified on `18269802` p2 and
  the `64214215` anchor (every stat, flag and fit value; smthparm
  byte-identical).  Changing a `(parity)`-marked knob moves the
  in-house result away from the TEC oracle **by design** — such runs
  are sensitivity studies, and the anchor parity gate will fail.
- **Shared with outputs:** `<page-stem>.config.yaml` (resolved values +
  provenance: source, git, target, timestamp) next to the PDFs and the
  resolved config inside each `.stats.json` (`config`, `config_source`);
  the batch wrapper records the config per job, and the stats CSV reads
  each page's own `flag_dmm_max`/`flag_shape_max` when embedded.
- Liveness proven (a threshold override flips the red flag without
  moving stats; a window override moves 31/41 stats); regression suite
  [`tests/agent/testing/test_config_parity.py`](../../../tests/agent/testing/test_config_parity.py).  Docs:
  [`inhouse/docs/modshift_page.md`](../modshift_page.md) §14 (moved to its own file
[`inhouse/docs/configuration.md`](../configuration.md) on 2026‑11‑05). Branch `feature-config-yaml`.

## Related records

- **TEC tstart/tend scan defect report (for forwarding upstream):**
  [`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](../tec_issues/tec_modshift_gate_bug.md) (2026-10-26), with repro
  scripts [`tests/agent/probes/c_gate_sim.py`](../../../tests/agent/probes/c_gate_sim.py), [`tests/agent/probes/d_gate_inventory.py`](../../../tests/agent/probes/d_gate_inventory.py).
- **TEC TAT (right-half) out-of-bounds read report (for forwarding
  upstream):** [`inhouse/docs/tec_issues/tec_tat_oob_bug.md`](../tec_issues/tec_tat_oob_bug.md) (2026-10-26), with repro
  scripts [`tests/agent/probes/gate_branch_probe.py`](../../../tests/agent/probes/gate_branch_probe.py),
  [`tests/agent/probes/tat_sminus1_perturb.py`](../../../tests/agent/probes/tat_sminus1_perturb.py).
- Per-TCE speed advantage of the in-house run (measured, with the SES
  wall-time evidence): [`inhouse/docs/iterations/speed_inhouse_vs_tec.md`](speed_inhouse_vs_tec.md).
- Non-determinism finding + draw table: [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md) §1,
  CHANGELOG 2026-10-26.
- SES wall-time / silent-drop: [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md) §5.8
  (2026-10-26 batch evidence).
- Seed change + validation: commit `0cec43e`,
  [`tests/agent/parity/tec_ref_verify_anchor.py`](../../../tests/agent/parity/tec_ref_verify_anchor.py).
- 15-TCE parity harness: [`tests/agent/parity/tec_ref_compare_15tce.py`](../../../tests/agent/parity/tec_ref_compare_15tce.py)
  (commit `4fd41a4`), summary JSON
  `/tmp/opencode/parity_15tce_seeded.json`.
- Population-coverage sample v2 (this redesign): strata picker
  [`tests/agent/batches/pick_s14_86_strata_v2.py`](../../../tests/agent/batches/pick_s14_86_strata_v2.py), product pre-stager
  [`tests/agent/batches/stage_products.py`](../../../tests/agent/batches/stage_products.py), planet-aware parity harness
  [`tests/agent/probes/engine_check_all_15tce.py`](../../../tests/agent/probes/engine_check_all_15tce.py) (EC_CHAIN / EC_ARTS / EC_CSV /
  EC_OUT env-parameterized, planet-2+ aware), and the read-only parity
  rollup [`tests/agent/parity/strata_parity_summary.py`](../../../tests/agent/parity/strata_parity_summary.py) (paging matrix +
  per-candidate classes + comparable parity; JSON at
  `<scratch>/strata_parity_summary.json`).
- Reproducibility: [`inhouse/docs/iterations/reproduce_evidence.md`](reproduce_evidence.md) runbook +
  [`tests/agent/agent_env.py`](../../../tests/agent/agent_env.py) (TEC_REPO / TEC_SCRATCH / EC_REF
  indirection; evidence scripts carry no unoverridable node paths).
- In-house wrapper cold-cache MAST resolution bug (astroquery
  `Observations.download_file` local-write failure): §Population-
  coverage sample v2, decision (2) — pre-staging is the mitigation; a
  code fix in [`inhouse/inhouse_page_wrapper.py`](../../inhouse_page_wrapper.py) is tracked as follow-up.
