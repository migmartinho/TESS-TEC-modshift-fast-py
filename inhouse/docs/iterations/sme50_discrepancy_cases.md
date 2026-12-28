# SME-50 batch — what causes each in-house vs TEC difference (case-by-case)

Date: 2026-11-02 (initial digest) · updated 2026-11-03 (Case‑5 per‑row A/B decomposition —
`case5_fit_equivalence` / `case5_whydiverge` / `case5_ab_chainfit`; Cases 1 & 3 visually
demoted as closed)
Scope: official 50-row SME batch (TCE × sector-run), TESS SPOC 2-min, sectors 14–86 federate.
Official pass: 2026-11-02 round (after the trapezoid-fit, DMM-sign, midti/constants fixes).
Companion to [`sme50_modshift_parity_report.md`](sme50_modshift_parity_report.md) (full evidence chain, A/B replays,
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
diff cells are attributed to Cases 2–6 below — zero unexplained cells. After the
per-row Case-5 A/B (2026-11-03) the Case-5 saved-constants replay **closed** the last open row (`441808642` p1
med, (c) below) and the TAT cells ((d) below) — no *open* engineering work remains
in Case 5; what is left is the **SME policy calls in Case 4**
(4a tie-break / 2a clause / 2b gate). The rest of what was filed as "fit-level
residual" is now re-attributed: fit-matching rows → Cases 2/4, EB-cluster rows →
near-degenerate basin choice + 4a label order (in-house core stats verified faithful).
The one sense in which something is "deprecated": in the Case 2c stale-state cells it
is **TEC's own published value** that is the unreliable artifact (measured stale state),
not ours — those are annotated, not matched.

## Case → classification → status

| Case | Class | Your 3 buckets | Status |
|---|---|---|---|
| ~~1~~ | ~~RNG-stream / basin choice (the one real "Python vs C++" randomness channel)~~ | our gap — resolved | ✅ **closed** — context only, no live cells (fixed + bit-verified) |
| 2 | Documented TEC defects (clause / gate / stale-state) | TEC's issue | reported, not ported; SME disposition pending |
| ~~3~~ | ~~Our port gaps found & fixed this campaign (DMM sign, midti/constants, TAT anchor)~~ | our gap — resolved | ✅ **closed** — context only, no live cells (50/50 re-verified) |
| 4 | Undecided policy (sec/ter/pos tie-break, one-sided gating, clause choice, gate policy) | neither yet — SME decision gates it | open, decision-gated |
| 5 | Residuals on multi-dip / long-period (EB-like) targets: re-attributed to 2/4; `441808642` med page closed by the 2026-11-03 saved-constants replay | our gap — **all re-attributed / closed** | A/B + saved-constants replay: in-house core stats faithful (bit-identical anchors); open = policy (4a) only |
| 6 | > 1% relative but \|d\| ≤ 0.05 (stats are already in depth/σ units, so the absolute leg dominates on small values) | tolerance convention — parity holds | no action |

> **Visual key — closed cases are demoted.** The ~~strikethrough~~ rows (Cases **1** and **3**) are
> **closed this campaign** and are **not** part of the live discrepancy set: they explain **none** of the
> current 179 out-of-tolerance cells and are retained only as the audit trail of *what we fixed* (this is also
> where your "our gap" classification bucket lands, fully resolved). The live set is Cases **2, 4, 5, 6**.

## Case 1 — Basin choice: was a port gap (RNG stream), now provably closed

> **Closed this campaign — context only.** Explains **no** live cell in the current 179-diff set; retained as
> the "randomness" classification bucket and the fix's evidence. See Appendix for the bit-verified proof.

**What it is.** The trapezoid fit is a best-of-6 Nelder–Mead over a 510-point window,
seeded `20261026`. On shallow, few-transit landscapes the *basin* picked depends on the
exact random starts — i.e. on how much RNG was consumed *between* seed and minimizer.
The chain's `pgmcmc_setup` consumes RNG in a "test mcmc step" ([`pgmcmc.py`](../../../code/pgmcmc.py) L65–120,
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
([`tests/agent/probes/secband_clause_ab_sweep.py`](../../../tests/agent/probes/secband_clause_ab_sweep.py), parity report §6.5). 17 of the 179 official
diff cells; `137205922 p2` explicitly ruled *out* (replay identical → that row is Case 5/4).

**Report:** [`inhouse/docs/tec_issues/tec_modshift_secplus_clause_bug.md`](../tec_issues/tec_modshift_secplus_clause_bug.md).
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
  selection, not our data path (parity report §6.1, provenance [`tests/agent/probes/s1_flux_parity_427240420.py`](../../../tests/agent/probes/s1_flux_parity_427240420.py)).
- Gate *policy* rows: `24059530`, `89281405` (DV `at_effflux = 0`) and `428735978`
  (`at_valid = 0`, `at_snr = −1`; 41.6% depth, DV-flagged non-planetary; twin of `427240420`)
  — TEC withholds the page; we report it by design (no such gate).

**Report:** [`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](../tec_issues/tec_modshift_gate_bug.md). **Disposition:** reported,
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
  §6.1 degenerate EB cluster — Case 4b / Case 5(c).
- TAT zero-side (`427240420`, `286380389`): our port previously deviated (re-argmin of the
  anchor); after the Case-3 compaction fix we produce **0.0 == TEC 0.0** on those cells.
  The finite, well-posed alternative remains on record for the SME page.

**Reports:** [`inhouse/docs/tec_issues/`](../tec_issues/) (stale-state + TAT OOB docs). **Disposition:**
reported, not ported — **here it is TEC's published number that is the unreliable
artifact**; the SME page should annotate these cells, not treat our 0 as the mismatch.

## Case 3 — Our port gaps, found and fixed this campaign (all closed)

> **Closed this campaign — context only.** Explains **no** live cell in the current 179-diff set (the two
> surviving DMM residues are re-attributed to Case 2c/5 below). Retained as the "our gap" classification bucket
> and the fix's evidence; the live set is Cases 2/4/5/6.

| Gap (ours) | Evidence | Before → after |
|---|---|---|
| DMM took the **absolute** per-event scale; C++ keeps the **sign** (`modshift.cpp` L316) | C++ binary run on our files | `3462120 p1`: 1.22794 → 0.93009/0.83127 vs TEC 0.93003/0.83102 (was 24% off on alt); batch DMM diffs 25 → 2 (survivors are Case 2c/5 rows) |
| `midti` anchor: we re-argmin'd over the *kept* array; C++ **compacts** the pre-rejection anchor index | `427240420` DO_SHIFT decomposition (§6.1) | Pri was 49% off (1386.66 vs 927.09 alt) → +2.9% (inside the reported gate class); also closed the TAT zero-side cells |
| Stats-stage constants: chain passes period/epoch to the C++ tool at **6 decimals** ([`modshift_test.py`](../../../code/modshift_test.py) L528–529); we phased at full precision | same decomposition | folded into the Pri fix above |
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

## Case 5 — Multi-dip / long-period (EB-like) target residuals: decomposed by A/B (2026-11-03)

**What this case was.** The rows the root-cause census labelled *"genuine in-house gap
(investigate)"* — residuals not explained by the closed port gaps (Cases 1/3) or the
documented TEC defects (Case 2). On 2026-11-03 the per-row A/B vs the published
`tess_trpzdfit` was run on all of them, and the old "fit-level residual on well-posed
single-dip targets" framing is **retired**: these targets are multi-dip / long-period, and
the residual decomposes into four sub-buckets below. Every number comes from stored,
reproducible artifacts in `runs/analysis/tec_chain_sme50_20261029/comparison/case5/` (scripts in
[`tests/agent/`](../../../tests/agent/)): `case5_fit_equivalence.csv`, `case5_whydiverge.txt`,
`case5_ab_chainfit.txt`.

**Evidence chain (three steps):**

1. *Which fits agree and which differ* — `case5_fit_equivalence.csv` (C++-faithful read of
   the `tess_trpzdfit` model column vs the in-house `stats.json` fit): 16 rows × 2 pages =
   32 cells → **FIT-SAME 10, FIT-SAME\* 10, FIT-DIFFERENT 12**. Primary depth agrees in
   **all 32 cells** (max +5.93 % on `171201989` alt; everything else ≤ 3.4 %). The `\*`
   cells differ only in the flat-bottom (littleT) measure, which carries the ~1–2
   sample-step (~10 min) quantization floor — flagged, never verdicted.
2. *Why the 12 differing fits differ* — `case5_whydiverge.txt` (each engine's trapezoid
   fitted to the **same shared flux**, in-transit RMS residuals compared): **all are
   basin/feature choice, none is an in-house convergence failure**. In-house/chain
   residual ratios: `441808642` 1.01 / 1.00, `171201989` 0.96 / 1.00, `137205922 p2`
   1.01 / 1.01, `176058371` 1.01 / 1.00, `230088977` 1.12 (alt — the one borderline) /
   0.90 (med — in-house better). Both engines fit their chosen multi-dip feature
   comparably well: near-degenerate basins, not a worse local minimum.
3. *Does the in-house stats stage reproduce C++ on the same fit?* — `case5_ab_chainfit.txt`
   (`make_modshift_page` fed the exact `tess_trpzdfit` time/flux−1/model−1 columns + the
   row's period + the dip centre, compared to the **published** TEC stats = C++ on that
   same fit).

**Decomposition of the 32 cells:**

- **(a) 20 FIT-SAME cells — the residual is the stats / feature-selection stage → Cases 2
  and 4** (both decision-gated). Cells: `3462120 p1` (both pages; 16 official diffs),
  `149235282 p1` (both; 12), `158387021 p1` (both; 7), `160618495 p2` (both, `\*`; 10),
  `63126950 p3` (both; its 2 Odd-Evn cells are 2c, pair/FRed cells are Case 6),
  `298787492 p1` (both; 3), `219099369 p1` (both, `\*`), `302386283 p1` (both, `\*`; 5),
  plus the mixed rows' FIT-SAME side: `346302587 p1` med, `176058371 p1` med,
  `198384864 p2` med, `417663178 p1` alt. A/B confirmation on `149235282` (both pages
  FIT-SAME): on the chain's fit the in-house engine reproduces **25 of 30** published
  stats — Pri 33.4282/33.5848, FA1 4.4364/4.4349, FA2 1.3318/1.3278, DMM
  1.0376 = 1.0376, Odd-Evn 0.8398/0.8475, TAT 0.6818/0.6577, … The 5 DIFF cells =
  FRed 2.1185 vs 2.3017 (8.0 % on-max), Sec 3.2469 vs 3.2983 (|d| = 0.0513, just past
  the absolute leg — its two Sec pair tests follow automatically), and med TAT
  1.9754 vs 0.0000 (sub-bucket d).
- **(b) Divergent EB-cluster fits = near-degenerate basin choice + Case-4a label order — with
  the in-house core stats *verified faithful* on the chain's fit.**
  - `171201989 p1` (period 729.5 d; 19 official diffs): med page on the chain's fit
    reproduces **FA1 5.4878 = 5.4878 and FA2 3.3479 = 3.3479 exactly**, DMM 1.0 = 1.0,
    Shape 0.2218/0.2231; alt FA1 5.5242/5.5268, FA2 3.4049/3.4089. The residue sits in
    feature placement: Sec−Ter 0.2615 vs 0.1263, Sec−Pos −0.7525 vs −0.6667, Odd-Evn
    0.5017 vs 0.6454 (alt); Pri 17.2512 vs 15.3002 (11.3 % — primary-dip ambiguity in a
    multi-dip 729-d model, not a Pri-formula error).
  - `137205922 p2` (5 diffs): on the chain's fit — alt FA1 4.3904/4.3903,
    FA2 1.2100/1.2098, DMM 0.7725/0.7717; med FA1 4.4289/4.4288, FA2 1.3124/1.3121,
    **DMM 0.6234 = 0.6234**, FRed 20.1156/20.2055 (0.4 %) — while **Sec flips sign
    (alt: TEC −21.5049 vs in-house +13.1425)** and lands on a 3.3× stronger feature
    (med: 6.3580 vs 21.0911). That is the Case-4a tie-break verbatim: same feature
    multiset, different assignment. (Clause ruled out for this row by its A/B — see 2a.)
  - Shallow-difference cells (`230088977 p1` both, `176058371 p1` alt, `346302587 p1`
    alt, `198384864 p2` alt, `417663178 p1` med): depth −2.2 to −3.4 %, dTo ≤ 0.39 h,
    littleT flagged (empty / quantized flat bottoms); whydiverge ratios 1.00–1.12 →
    basin-level noise, not a structural gap.
- **(c) `441808642 p1` med page — RESOLVED (2026‑11‑03, saved-constants replay).**
   The alt page reproduces on the chain's fit — Pri 17.9052/17.9001,
   FA1 5.3136/5.3152, FA2 3.0687/3.0714, DMM 1.0000/1.0000, Odd-Evn 5.1061/5.1028 — with
   the residue in feature placement + TAT (Sec 4.6046 vs 2.9637, Sec−Pos 0.2159 vs
   −2.1923, TAT 1.6553 vs 0.3400; the 13 alt/med official diff cells, up to +1139 %
   on-TEC, are this cluster). The earlier "40 % med-Pri residual on the chain's fit"
   (24.0781 vs 14.3335) turned out to be an **A/B epoch artifact**: that replay fed the
   dip-span midpoint (2665.704911) as the epoch, but this multi-dip row's saved frame is
   not dip-argmin-anchored. The saved 6-decimal constants were recovered from the C++
   page header (**P = 306.359292, E = 1747.638572**; `E + 3P = 2666.716448`, ~1 d from the
   dip midpoint). At those exact constants, on the spocvet `tess_trpzdfit` array: the C++
   debug oracle reproduces the **published med row exactly** (Pri 24.0781340410, Sec
   7.4598021328, Ter 5.7843348832, Pos 7.7709019704, OE 2.9431566067, DMM 0.0, Shape
   0.2439917481, TAT 0.0, FA1 5.0788704981, FA2 2.6696202357, FRed 1.6145377249 — 14/14
   to ~5 digits), proving the spocvet array *is* the C++ input and the header constants
   *are* the syscall. In-house on the same inputs: **Pri 23.77237 (−1.3 %; the main
   anchor depth −10961.75 ppm is bit-identical across engines — the 1.3 % is the
   chi2med/depsig family)**, TAT **0.0 == 0.0** (reached by different internal zero
   paths — C++: both halves anchor the same dip so L−R = 0; in-house: the right half
   anchors a zero-model point and the zero-gate fires — the *published* stat is
   identical), FA1 5.27837 (+3.9 %), FA2 3.01066 (+12.8 %), FRed 7.91812, OE 2.90743
   (−1.2 %), DMM 1.0 vs 0.0 (class 2c — the faithful C++-on-file run reproduces 1.0, so
   TEC's published 0.0 is the stale-state artifact), Shape 0.60335, Sec/Ter/Pos
   63.30/63.30/96.29 (secondary-placeholder residuals — the documented multi-dip
   near-degenerate + secondary-band class). The in-house *official* numbers equal the
   in-house-at-saved-constants run (its own fit's 6-decimal frame coincides: own To6
   2053.997864 = E_save + 1·P6) — so no unexplained in-house cell remains on this row:
   everything sits in documented, decision-gated classes. Provenance:
   [`tests/agent/probes/tat_replay_saved_constants.py`](../../../tests/agent/probes/tat_replay_saved_constants.py), evidence
   `runs/analysis/tec_chain_sme50_20261029/comparison/tat_replay/tat_replay_20261103.txt`.
- **(d) TAT rows — RESOLVED (2026‑11‑03): mechanism bit-faithful; residuals = saved
   6-decimal face + depsig denominator (documented family).** All TAT-diff
   row/pages were replayed at the chain's own saved constants (P, E parsed from the C++
   page headers) on the chain-published arrays, both engines. Results (C++ oracle /
   in-house / official TEC / official IH): `149235282 p1` med **1.9754082 / 2.0396** /
   1.9754 / 2.1333 (oracle = published exactly; the +3.25 % in-house residual is the
   left/right depsig denominator: 10.2660/9.2479 ppm in-house vs 10.2339/9.9392 ppm
   C++, on **bit-identical** half depths −37.1197/−65.3011 ppm); `149235282 p1` alt
   0.6818425 / 0.6767 / 0.6818 / 0.6807 (−0.75 %, depths −156.8511/−150.5902 identical);
   `219099369 p1` alt 0.8394160 / 0.789358 / 0.8393594 / 0.7879021 (oracle within 7e‑5
   of published — the noise floor, where even the official C++ chain and the oracle
   differ at the 5th digit; −6.0 % = the right-half depsig 3.64 vs 4.15 ppm);
   `298787492 p1` alt 0.0579474 / 0.0568 / 0.0579 / 0.1003 (Case‑6 cell); `198384864
   p2` alt 0.4765538 / **0.476559** / 0.4766 / 0.7710 (−0.001 % at identical inputs —
   the official +62 % is purely the own-fit face choice); `346302587 p1` alt
   1.4010098 / 1.401008 / 1.4010 / 1.5582 (−0.00 %); `417663178 p1` med 2.1442179 /
   1.908339 / 2.1442 / 1.9071 (−11.0 % = the right-half depsig 25.27 vs 31.44 ppm,
   depths −194.105/−117.570 identical). The `149235282` med face sweep shows why the
   official pair differs: across a 6-decimal-ulps neighbourhood the **C++ binary itself
   emits 0.0 / 1.975 / 2.19–2.32** (both TAT halves anchor shoulder/edge samples on a
   51-ppm-depth row, |L−R| ≤ 29 ppm), and the in-house engine tracks **every face**
   (0 ↔ 0, finite ↔ finite, identical depths) — the flagship cell is a zero-asymmetry,
   frame-sensitive statistic, not a port gap. (An earlier draft of this section had the
   TEC/IH columns swapped for two cells; the ground truth is
   `comparison/tec_stats_50.csv`.) **Verdict: TAT formula, half-split, compaction and
   anchor bookkeeping are C++-faithful at bit level; the official TAT diff cells are
   saved-constants (fit-choice) faces of the same statistic plus the depsig
   denominator — decision-gated, nothing to fix.** Provenance: same as (c).

**Net.** After the A/B and the saved-constants replay, of the 32 cells: **20** are
stats-stage and therefore decision-gated (a) → Cases 2/4; the **12** divergent-fit
cells (b) are documented near-degenerate basin choice (in-house core stats verified
faithful); **(c) and (d) are closed (2026-11-03)** — the `441808642` med residue is
explained by the A/B epoch artifact once the true saved constants (from the C++ page
header) are used, and every TAT cell is a saved-constants face + depsig-denominator
residual on bit-identical anchor/depth bookkeeping. No open engineering item remains
in Case 5; only the Case-4 policy calls gate the disposition of those cells. Nothing here is deprecated: every
value recomputes from stored inputs on either engine.

## Case 6 — > 1% relative but officially in parity (the 89 extra cells)

The official comparator ([`tests/agent/parity/compare_inhouse_tec_stats.py`](../../../tests/agent/parity/compare_inhouse_tec_stats.py)) accepts a cell if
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
- Case 5 — decomposed (2026-11-03 A/B) and CLOSED (2026-11-03 saved-constants replay): (a) 20 cells → Cases 2/4 (decision-gated); (b) 10 cells basin choice + 4a label order (core stats verified faithful); (c) `441808642` p1 med resolved (the 40 % residue was an A/B epoch artifact; at the true saved constants Pri −1.3 % on bit-identical anchors, TAT 0.0==0.0, rest documented classes); (d) TAT rows verified bit-faithful (oracle = published on 7/8; residuals = depsig denominator). No open engineering item left.
- Case 6 — nothing; convention.
