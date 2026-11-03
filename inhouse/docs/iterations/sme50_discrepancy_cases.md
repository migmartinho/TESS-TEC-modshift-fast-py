# SME-50 batch — what causes each in-house vs TEC difference (case-by-case)

Date: 2026-11-02
Scope: official 50-row SME batch (TCE × sector-run), TESS SPOC 2-min, sectors 14–86 federate.
Official pass: 2026-11-02 round (after the trapezoid-fit, DMM-sign, midti/constants fixes).
Companion to `sme50_modshift_parity_report.md` (full evidence chain, A/B replays,
instrumented-C++ runs); this file is the short *case-level* digest: what each class of
difference is, one or two concrete TCE examples per case, and what still needs doing.

**Official tally:** 23/50 full parity · 3/50 gate rows (TEC publishes no stats) ·
24/50 with ≥ 1 official out-of-tolerance stat (179 official diff cells, excl. gate rows;
canonical comparator: `RESULT: FAIL (269, 0 missing)` — 269 = 179 diffs + 90
gate-row cells that carry no TEC value).
**Relative-only census (TEC = reference):** 267/1409 rel-defined cells past 1% = the
official failures above (178 of them; the 179th, `441808642` med DMM with TEC = 0, has
no relative error) + 89 cells that pass the comparator's absolute leg (Case 6).

Two conventions to keep straight when reading examples:

- *rel-on-TEC* = (ih − tec)/tec — used by `sme50_relerror_cells.csv` (TEC = reference, per project policy).
- *rel-on-max* = (ih − tec)/max(|ih|,|tec|) — the comparator's 1% leg and the parity report's "worst %" column.
  Same cell, two numbers, e.g. `427240420 med sec_pos`: TEC 0.603, ih 3.976 → +84.8% on-max, +559% on-TEC.
- *absolute leg* of the comparator: |d| ≤ 0.05 with d = ih − tec. Since the stats themselves are
  depth/σ quantities, this is the "0.05σ gate" — it beats the 1% leg for any value below 5 (Case 6).

**"Is the remaining work deprecated?" — no.** Every cell in every case below is
reproducible from stored inputs; after the 2026-11-02 round, 100% of the official
diff cells are attributed to Cases 1–4 or 5 below — zero unexplained cells. The only
genuinely *open* work is Case 5 (per-row verification + the SME call in Case 4).
The one sense in which something is "deprecated": in the Case 2c stale-state cells it
is **TEC's own published value** that is the unreliable artifact (measured stale state),
not ours — those are annotated, not matched.

## Case → classification → status

| Case | Class | Your 3 buckets | Status |
|---|---|---|---|
| 1 | RNG-stream / basin choice (the one real "Python vs C++" randomness channel) | our gap — **resolved** | closed (fixed + bit-verified) |
| 2 | Documented TEC defects (clause / gate / stale-state) | TEC's issue | reported, not ported; SME disposition pending |
| 3 | Our port gaps found & fixed this campaign (DMM sign, midti/constants, TAT anchor) | our gap — **resolved** | closed (50/50 re-verified) |
| 4 | Undecided policy (sec/ter/pos tie-break, one-sided gating, clause choice, gate policy) | neither yet — SME decision gates it | open, decision-gated |
| 5 | Fit-level residuals on well-posed single-dip targets | our gap — **open** | under investigation |
| 6 | > 1% relative but \|d\| ≤ 0.05 (stats are already in depth/σ units, so the absolute leg dominates on small values) | tolerance convention — parity holds | no action |

## Case 1 — Basin choice: was a port gap (RNG stream), now provably closed

**What it is.** The trapezoid fit is a best-of-6 Nelder–Mead over a 510-point window,
seeded `20261026`. On shallow, few-transit landscapes the *basin* picked depends on the
exact random starts — i.e. on how much RNG was consumed *between* seed and minimizer.
The chain's `pgmcmc_setup` consumes RNG in a "test mcmc step" (`pgmcmc.py` L65–120,
called at L560) that our first port had trimmed, so every one of our 6 starts shifted
and we selected a different basin. This is the only legitimate place where "Python vs C++"
can change results — and it was **our** bug, not the language.

**Examples (fixed).** `198281011` (box-like single dip): pre-fix alt branch had 11
divergent stats (depth 505.9 ppm vs TEC 611 — two *legitimate* minima of the same
shallow landscape; Pri 6.98σ vs 7.96σ). After porting the test-mcmc step verbatim and
moving the seed before setup: all 30 stats within 0.42% (611.26 vs 611 ppm, χ² 544.0 vs
543.76). Batch diff count dropped 404 → 206 stats; 10 rows moved to full parity.

**Why it is closed.** Seeding is shared and *proven*: the in-house minimizer reproduces
the chain's basin and all 6 Nelder–Mead starts **bit-for-bit** on the chain's own arrays
(`tests/agent/ab_basin_diag`); `427240420` and `137205922 p2` were checked row-by-row and
contradict a basin split (both engines fit the same basin there). No current residual is
attributed to randomness.

## Case 2 — Documented TEC defects (reported per AGENTS.md, *not ported*)

### 2a. Secondary-band `+period` clause — always-true exclusion (verified carrier: 17 cells)

**What it is.** All four C++ scans that pick the tertiary / positive / chi²-median / FRed
pool exclude "points outside the primary and secondary band" using a secondary band plus
its ±1-period copies. The +period copy is written as `(A || B) + period` — the `+period`
binds to the *boolean* (always nonzero), so **the +1-period copy of the secondary band is
never excluded**. TEC keeps those points in its feature selection; we implement the
intended three-copy exclusion.

**Examples (measured).**
- `219777401 p1` (med page — its entire residual): Pos TEC 4.043 vs ih 2.135 (−47.2% on-TEC);
  Sec ih 4.983 vs TEC 4.886 (+2.0% on-TEC), Ter ih 4.744 vs TEC 4.646 (+2.1% on-TEC);
  Sec−Pos TEC 0.842 vs ih 2.849 (+238.2% on-TEC).
- `137205922 p1` (both pages — its entire residual, 12 cells): Pos alt TEC 5.160 vs ih 4.240
  (−17.8% on-TEC); Sec−Ter alt TEC 0.270 vs ih 0.468 (+73.7% on-TEC);
  Sec−Pos med TEC 3.237 vs ih 4.368 (+35.0% on-TEC).

**Proof it is the carrier.** A/B replay at the chain's own 6-decimal syscall constants
with only the clause semantics changed: C++-actual semantics reproduce TEC's published
values (≤ 0.3%), our three-copy ours (≤ 3.6%) — and nothing else in between
(`tests/agent/secband_clause_ab_sweep.py`, parity report §6.5). 17 of the 179 official
diff cells; `137205922 p2` explicitly ruled *out* (replay identical → that row is Case 5/4).

**Report:** `inhouse/docs/tec_issues/tec_modshift_secplus_clause_bug.md`.
**Disposition:** SME decision (i) adopt the C++-actual exclusion in our engine (localized
change to four band masks → closes all 17 cells) or (ii) keep the intended semantics and
annotate. Not yet ported — it is a defect report, per policy.

### 2b. `tstart/tend` gate scan + mirror fallback (reported)

**What it is.** The in-transit gate's candidate scan and its mirror fallback pick a
different boundary window than intended in some configurations, so *same* features
get a different in-transit pool → different depth/σ estimates, or a marginal second
feature passes on one side and not the other (one-sided presence/absence — see 4b).

**Examples (measured).**
- `427240420 p1`: after *all* of our fixes (Case 3), Pri is 953.81 alt / 784.04 med vs
  TEC 927.09 / 772.73 (+2.9% / +1.5%). A C++-faithful replay at the true syscall constants
  reproduces TEC's 927.0887 / depsig 56.8493 **exactly** — the residue is the gate's point
  selection, not our data path (parity report §6.1, provenance `tests/agent/s1_flux_parity_427240420.py`).
- Gate *policy* rows: `24059530`, `89281405` (DV `at_effflux = 0`) and `428735978`
  (`at_valid = 0`, `at_snr = −1`; 41.6% depth, DV-flagged non-planetary; twin of `427240420`)
  — TEC withholds the page; we report it by design (no such gate).

**Report:** `inhouse/docs/tec_issues/tec_modshift_gate_bug.md`. **Disposition:** reported,
not ported; SME decides whether parity on those cells is wanted (that is a re-disposition
of a reported defect, not a silent port).

### 2c. Stale-state zeros (Odd-Even; formerly TAT zero-side)

**What it is.** When a parity subset (odd- or even-numbered transits) has no in-transit
model points, C++'s early return *does not reset* `results.tdepth`; the Odd-Even then
does `odddepth = tdepth` and computes a finite "odd/even asymmetry" from **stale state**
(left over from the previous call in the same run — measured on `289451806`: the odd-depth
−0.000668233511 is bit-identical to the preceding TAT-right-half depth). The in-house
early return writes a *well-posed* 0 (no in-transit odd class → no signal).

**Examples (measured; 4 rows × 2 pages = 8 cells, all exactly −100% on-TEC = ih 0, TEC finite):**

| TCE | TEC alt OE | TEC med OE | ih (both) |
|---|---|---|---|
| `289451806 p1` | 0.513 | 0.123 | 0 |
| `298290403 p1` | 0.578 | 1.583 | 0 |
| `389765689 p1` | 0.030 | 0.065 | 0 |
| `63126950 p3` | 0.381 | 0.137 | 0 |

- Related zero-class cell: `441808642 p1` med DMM — TEC 0.0, ih 1.0 (relative error
  undefined; the faithful C++-on-file run reproduces **1.0**, so TEC's published 0.0 is a
  stale-state/zero-guard artifact of that branch — not ported). The med-page cluster on the
  same row (Sec/Ter/Pos TEC 5.8–7.8 vs ih 63–96; up to +1139% on-TEC) is the documented
  §6.1 degenerate EB cluster — Case 4b/5.
- TAT zero-side (`427240420`, `286380389`): our port previously deviated (re-argmin of the
  anchor); after the Case-3 compaction fix we produce **0.0 == TEC 0.0** on those cells.
  The finite, well-posed alternative remains on record for the SME page.

**Reports:** `inhouse/docs/tec_issues/` (stale-state + TAT OOB docs). **Disposition:**
reported, not ported — **here it is TEC's published number that is the unreliable
artifact**; the SME page should annotate these cells, not treat our 0 as the mismatch.

## Case 3 — Our port gaps, found and fixed this campaign (all closed)

| Gap (ours) | Evidence | Before → after |
|---|---|---|
| DMM took the **absolute** per-event scale; C++ keeps the **sign** (`modshift.cpp` L316) | C++ binary run on our files | `3462120 p1`: 1.22794 → 0.93009/0.83127 vs TEC 0.93003/0.83102 (was 24% off on alt); batch DMM diffs 25 → 2 (survivors are Case 2c/5 rows) |
| `midti` anchor: we re-argmin'd over the *kept* array; C++ **compacts** the pre-rejection anchor index | `427240420` DO_SHIFT decomposition (§6.1) | Pri was 49% off (1386.66 vs 927.09 alt) → +2.9% (inside the reported gate class); also closed the TAT zero-side cells |
| Stats-stage constants: chain passes period/epoch to the C++ tool at **6 decimals** (`modshift_test.py` L528–529); we phased at full precision | same decomposition | folded into the Pri fix above |
| RNG step + seed placement (Case 1) | bit-for-bit 6-start match | `198281011` 11 divergent → 0.42% |

All four fixes were re-verified on the full 50-row batch (statistics CSV re-runs +
equivalence checks; parity moved 21 → 23/50, no rows lost). The two remaining DMM
residues are `160618495 p2` med (ih 0.640 vs TEC 0.910 — Case 5 row) and
`441808642 p1` med (TEC 0.0 — Case 2c/5 row). These are the concrete "hazards" that
*were* ours and that are now gone.

## Case 4 — Undecided policy (SME decision gates each disposition)

- **4a. sec/ter/pos label tie-break for comparable features** (12 of 13 EB-cluster rows):
  the *feature set* is the same multiset in both engines, permuted across the
  secondary/tertiary/positive slots; the **verdicts agree** (Pri, DMM, feature existence)
  but slot values and pair-test signs differ.
  Examples: `219777401 p1` — Pri/Sec/Ter/Pos identical to 3 sig. figs on the alt page
  (172 / 3.87 / 2.53 / 2.99, parity report §6.1) yet the Sec/Ter *phase slots* disagree
  by 0.3–0.4, so the pair tests move; `427240420 p1` — a comparable above-threshold pair,
  Sec−Ter sign differs (TEC −1.8 vs ih +3.3 pre-fix).
  **Action:** a declared ordering (SME decision, TEC + in-house jointly) → deterministic,
  implementable, closes the sign/magnitude residue on that cluster.
- **4b. One-sided gating of marginal features** (part of the reported gate class):
  `305160955 p1` med Ter — TEC 2.671, ih 0 (pair tests move: Pri−Ter +11.4%, Sec−Ter +72.7%,
  on-TEC); `286380389 p1` alt Ter — TEC −0.834, ih −0.061 (inverse side); `160618495 p2`
  Sec — magnitude differs by +3.7% (med) / +27.8% (alt) on-TEC.
  **Action:** dispositioned with the gate class (2b).
- **4c. Clause choice (2a option i vs ii):** 17 cells (137205922 p1 ×12, 219777401 p1 med ×5).
- **4d. Gate policy (2b rows):** report + annotate (current) vs adopt the TEC gate.

## Case 5 — Fit-level residuals on well-posed targets: the remaining open work

The rows the root-cause census labels *"genuine in-house gap (investigate)"*: these are
**real, reproducible, not deprecated** — both engines' fits are verified the same basin on
the checked rows, so the residue is in the stats computed from the (same) fit + the
tie-break call (4a), and is the only thing left to close with actual engineering work.

- **Small-amplitude tier (all cells ≤ ~15%):** `149235282 p1` (12 official diffs, ≤ 7.4%
  on-max; e.g. med TAT 2.133 vs 1.975, +8.0% on-TEC); `346302587 p1` (9, ≤ 15.4% on-max);
  `158387021 p1` (7, ≤ 13.7% on-TEC; med FRed 2.195 vs 1.932, +13.7% on-TEC);
  `176058371 p1` (4 cells, 1.1–1.2%); `298787492 p1` (3 official diffs, 1.2% on
  Pri/Pri−Ter/Pri−Pos; its TAT 0.100 vs 0.058 cell is Case 6); `219099369 p1`
  (FRed +2.5%, TAT −6.1%, both on-TEC); `230088977 p1` (FRed −3.2%/−2.8%, on-TEC);
  `302386283 p1` (5, alt Ter −22.2% on-TEC); `63126950 p3` (6 alt cells +1.5–1.8%
  on-TEC; its 2 Odd-Even cells are Case 2c, its 3 pair/FRed cells are Case 6).
- **Larger EB-cluster rows with residue beyond verified carriers** (percentages
  on-max unless noted): `171201989 p1` (19 diffs, up to 94.5%: med Sec−Ter ih 0.0081 vs
  TEC 0.1466, −94.5% on-TEC); `417663178 p1` (13, up to 63.9%: med FRed ih 0.711 vs TEC
  0.257, +176.6% on-TEC); `198384864 p2` (10, up to 38.2%: alt TAT 0.771 vs 0.477,
  +61.8% on-TEC); `160618495 p2` (10, up to 31.9%: alt TAT 0.234 vs 0.159, +47.0%
  on-TEC; med DMM ih 0.640 vs TEC 0.910, −29.7% on-TEC); `441808642 p1` (13 med cells,
  up to 146.3%); `137205922 p2` (5, up to 23.2% — clause ruled *out* by A/B → this
  class); `3462120 p1` (16, up to 159.9%).
- **TAT half-fit sensitivity** (a mechanism within this tier; parity report §5.2b): TAT
  compares the two half-phase subsets; where label order / feature placement is close the
  halves contain different dip mixtures — e.g. `198384864 p2` alt TAT 0.771 vs 0.477
  (+61.8% on-TEC; |d| = 0.294, official diff), `219099369 p1` (−6.1% on-TEC;
  |d| = 0.051 — just past the absolute leg), `298787492 p1` alt TAT 0.100 vs 0.058
  (+73.1% on-TEC but |d| = 0.042 ≤ 0.05 → Case 6).
- **Next step (this is the actual remaining work):** per-row A/B replay against the
  published `tess_trpzdfit` for the rows not yet individually checked (only `427240420`,
  `137205922 p1/p2`, `219777401` are replay-proven); then the 4a tie-break decision;
  then implement any residual that survives both. This is exactly the comparator
  auto-classification / production-readiness Phase 0–1 track in `production_readiness_plan.md`
  (pass criterion: **0 UNCLASSIFIED cells**). Nothing here is deprecated: every value above
  recomputes from stored inputs on either engine.

## Case 6 — > 1% relative but officially in parity (the 89 extra cells)

The official comparator (`tests/agent/compare_inhouse_tec_stats.py`) accepts a cell if
**either** leg holds: `|d| ≤ 0.05` (absolute, in stat units; default `--abs-tol 0.05`)
**or** `|d| ≤ 0.01 × max(|ih|,|tec|)` (relative). The stats (Pri, Sec, OE, TAT, …)
are *already depth/σ quantities*, so the absolute leg is a "0.05σ gate" — and for any
value v < 5 a 1% relative difference is |d| ≤ 0.01·v < 0.05, i.e. it passes the
absolute leg by construction. Such cells are therefore officially in parity even though
the relative-only census looks scary. Verified cell-by-cell (|d| shown):
`162179096 p1` med Sec−Ter (TEC 0.0479, ih 0.0519, |d| = 0.004, +8.2% on-TEC);
`199710583 p1` alt OE (TEC 0.00293, ih 0.00228, |d| = 0.0006, −22.0% on-TEC);
`237101326 p1` alt TAT (TEC 0.00224, ih 0.00205, |d| = 0.0002, −8.6% on-TEC);
`160618495 p1` (6 cells, each |d| ≤ 0.029; ≤ 3.7% on-TEC). The 89 cells plus the
178 official failures that also cross 1% on-TEC give the 267-cell relative-only
census. **No action** — this case exists so that census is not misread as 267 failures.

## One-line answers to "what do we do now"

- Case 1 — done; nothing more.
- Case 2 — reported, not ported; SME annotates or re-dispositions (2a has a concrete 17-cell fix available on request).
- Case 3 — done; verified 50/50.
- Case 4 — blocked on SME decisions; 4a (tie-break) is the highest-leverage one.
- Case 5 — the real remaining engineering work; per-row replay protocol + comparator auto-classification ready.
- Case 6 — nothing; convention.
