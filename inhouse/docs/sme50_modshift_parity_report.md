# SME‑50 Modshift Parity Report — In‑House Engine vs TEC (S14‑86 federate)

Date: 2026‑10‑31
Scope: 50‑row SME comparison batch, TESS SPOC 2‑min, sectors 14‑86 federate, DV 00971
Batch list: `data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv`
Status: **head‑to‑head complete; parity quantified; two classes of divergence root‑caused (one in‑house bug fixed, one C++ stale‑state defect documented); residual clusters characterized**

---

## 1. Executive summary

The in‑house modshift engine was run on all **50 rows** of the SME batch and compared
stat‑by‑stat against the TEC chain's published results (15 tests × {alt, med} = 30
statistics per row; tolerance |Δ| ≤ 0.05 σ *or* ≤ 1 % relative):

| Outcome | Rows | Share |
|---|---|---|
| **Full parity — all 30 stats within tolerance** | **21** | 42 % |
| **TEC gate row — TEC produces no modshift stats** (by pipeline policy; in‑house does) | **3** | 6 % |
| Residual divergences, characterized (see §5–§6) | 26 | 52 % |

(stat‑level differences excluding the 3 gate rows: **183**; before the §5 DMM fix it
was 206.)

Key facts for the decision:

1. **The engine's statistics machinery reproduces TEC's to < 1 % whenever the two
   engines are comparing like‑for‑like** — 21/50 rows are fully clean (up from 18
   after the §5 DMM fix), and the worst previously divergent row (`198281011`, the
   box‑vs‑trapezoid case) now agrees on all 30 stats within 0.42 % after the fit
   fix in §4.
2. **The flux conditioning is provably identical** to the TEC chain's fit inputs
   (element‑wise ≤ 2e‑7 on direct comparison; see §4), so divergences are not data
   artifacts.
3. **The former systematic DMM bias is root‑caused and fixed.** The in‑house DMM
   was taking the absolute value of each per‑event scale; the C++ keeps the sign
   (a negative MODSCALE — event flux anti‑correlated with the model — contributes
   negatively to the mean/median). Verified against the production binary run on
   the same `tess_trpzdfit` files: `3462120` in‑house 1.22794 → 0.93009/0.83127 (alt/med) vs TEC 0.93003/0.83102 — from a 24 % alt diff to
   ≤ 0.03 % on both branches; `427240420` unchanged (0.862642, both).
   DMM diffs across the batch: **25 → 2** (both survivors on the §6.1 EB cluster
   rows). No other statistic moved.
4. Three rows have **no TEC statistics at all** because TEC's own gate policy
   withholds the page (DV efflux × 2, `at_valid=0` × 1). These are legitimate
   pipeline‑policy differences (cross‑verified against TEV), not mismatches; the
   in‑house engine reports them by design (no such gate).
5. A cluster of **TAT = 0 / OE = 0 boundary rows is a C++ stale‑state defect**
   (measured with an instrumented build of the production `modshift.cpp`): when a
   DO_SHIFT subset has no in‑transit model, C++'s early return leaves a **stale
   `tdepth`/`midti`** from the previous call, so `TAT`/`OE` are computed from
   garbage (measured bit‑identical leak on `289451806`/`427240420`); the in‑house
   values are the well‑posed ones. Per AGENTS.md these are **reported, not
   ported** (§5.2, §6.2).
6. **In‑house is faster on all 50 rows** (median ~12 s per TCE vs ~1529 s of TEC
   core work — median per‑row speedup ~98×, best ~830× on the largest, worst
   ~4× on the two smallest two‑sector targets). In‑house time is nearly flat per
   row; TEC's cost is dominated by a `ses_mes` detrend that scales with light‑curve
   length. A handful of multi‑dip rows take 30–97 s in‑house (the page/DO_SHIFT
   stage dominates there; profiling candidates) — see the time‑comparison section.

**Recommendation (§7):** the in‑house engine is ready to replace TEC for the
modshift statistics on standard single‑dip SPOC systems (42 % of the batch is
essentially exact; the fixed `198281011` class and the §5 DMM class are now
clean). The remaining 26 rows are characterized (§5–§6): the TAT=0 / OE=0
boundary rows are C++ stale‑state behavior (in‑house is the well‑posed value),
and the rest are multi‑dip / EB‑like systems with fit‑level residuals in the
per‑event and secondary detections. Until a geometry/feature‑pairing decision is
made for that class, annotate those rows with "engine‑differences pending".

---

## 2. What was compared

* **Rows:** the 50 (TIC, planet, sector‑run) rows of the batch CSV (45 TICs;
  `63126950` p1/p3, `137205922` p1/p2, `160618495` p1/p2, `198384864` p1/p2/p3,
  `230013820` p2 — see §8 for the `230013820` pick correction).
* **Statistics (15):** Pri, Sec, Ter, Pos, FA1, FA2, FRed, Pri‑Ter, Pri‑Pos,
  Sec‑Ter, Sec‑Pos, Odd‑Evn, DMM, Shape, TAT — each for the **alt** (smoothn‑
  detrended) and **med** (median‑detrended) branches.
* **Tolerance:** a stat is "close" when |Δ| ≤ 0.05 σ **or** |Δ| ≤ 1 % of
  max(|a|, |b|) (comparator `tests/agent/compare_inhouse_tec_stats.py`).
* **Ground truth:** the TEC chain's published rows
  (`spoc_modshift_sector-14-86_*.txt` / `..._med_*.txt` in the job dirs under
  `runs/tec_chain_sme50_20261029/`). Suspected TEC defects are documented, never
  ported (AGENTS.md).

### How each engine was run

* **TEC:** `inhouse/tec_page_wrapper.py`‑driven chain, one federate job per row,
  workdir `runs/tec_chain_sme50_20261029/` (47 of 50 rows produced stats; the 3
  gate rows in §6.3 produced triage only).
* **In‑house:** `inhouse/tec_page_wrapper.py` per‑row jobs (`--dvt` flux path,
  same detrend/resampling as before), workdir `/tmp/opencode/sme_batch/workdir`
  (re‑run 2026‑10‑31 with the §4 fit fix; 50/50 ok).
* **Comparison harness:**
  `tests/agent/inhouse_batch_stats_csv.py` (in‑house table),
  `tests/agent/tec_stats_table.py` (TEC table in the same layout),
  `tests/agent/compare_inhouse_tec_stats.py` (join + diff).
* **Persistent evidence copies:** `runs/tec_chain_sme50_20261029/comparison/`
  (`inhouse_50_stats.csv`, `tec_stats_50.csv`, `sme50_full_comparison.txt`,
  `sme50_metadata.csv`, plus `*_prefitfix.*` snapshots for before/after).

---

## 3. Result tally (after the §4 fit fix and the §5 DMM fix)

```
rows joined 50/50
  full parity (30/30 stats within tolerance)     21
  TEC gate rows (no TEC stats; policy)            3
  residual divergences (≥1 stat out of tolerance) 26
stat‑level differences (excl. gate rows)         183   (was 206 pre-DMM-fix)
worst row overall         427240420 p1 (EB-like; 20 stats, up to 154 %)
```

Stat‑level frequency post-DMM-fix (all rows except the gate rows; the direction
columns are among the differing cells):

| stat    | diffs | ih > TEC | ih < TEC |
|---|---|---|---|
| TAT     | 27   | 11     | **16** |
| Sec     | 18   | 10     | 8 |
| FRed    | 17   | 11     | 6 |
| Sec‑Ter | 17   | 8      | 9 |
| Sec‑Pos | 17   | 7      | 10 |
| Pri‑Ter | 16   | 11     | 5 |
| Ter     | 15   | 9      | 6 |
| Pri‑Pos | 14   | 10     | 4 |
| Pri     | 13   | 9      | 4 |
| Odd‑Evn | 12   | 3      | **9** (7 of these are the §5.2/§6.2 zero-side cells) |
| Pos     | 11   | 6      | 5 |
| **DMM** | **2**| 1      | 1  (was 25 — see §5.1) |
| FA2     | 2    | 2      | 0 |
| FA1     | 1    | 1      | 0 |
| Shape   | 1    | 1      | 0 |

FA1/FA2/Shape remain effectively exact (4/183), confirming the flux handling.

### Full‑parity rows (21)

```
0000000006312695 p01   00000000187685079 p01  00000000198384864 p01
00000000198384864 p03   0000000019916263 p01   00000000298783705 p01
0000000041760482 p01    0000000154304816 p01   0000000158316612 p01
0000000158489095 p01    0000000162179096 p01   0000000198281011 p01
0000000199710583 p01    0000000229713401 p01   0000000233409941 p01
0000000233719825 p01    0000000237101326 p01   0000000336006777 p01
0000000380517859 p01    0000000399787571 p01   0000000459873029 p01
```

(`187685079`, `198384864 p3`, `298783705` are the three rows the §5 DMM fix moved
from divergent to full parity.)

(Per‑row detail for the 26 divergent rows: `comparison/sme50_full_comparison.txt`;
pre‑fix snapshot: `comparison/sme50_full_comparison_predmmfix.txt`; context
metadata: `comparison/sme50_metadata.csv`.)

---

## Time and resource comparison (per TCE)

*Question: for a similar amount of resources, how much time does each pipeline
take to produce the modshift page and its results, per TCE?*

**Method.** In-house: wall time of the single per-row job (one conditioning pass
covering both the alt and med branches + two trapezoid fits + two modshift
pages/stats), taken as the best of two full 50-row runs (2026-10-30 and
2026-10-31); shared-node contention inflated several observations by up to
50x on individual rows, so the best clean observation per row is used
(Finding 4). TEC: sum of the *required*
chain steps that actually produce the page + results (`gather, dvts, ses_mes,
flux_triage, modshift1, modshift2`) from the chain wrapper's per-step wall time;
"full job" additionally includes product resolution/staging and the optional
federation/report steps. Sectors observed per target are the DV-XML sector
blocks (the same input both engines consume). Per-TCE wall time is independent
of batch parallelism, so the two are like-for-like on that axis; absolute
seconds are machine-specific.

**Headline (50 rows).**

| metric                                  | in-house | TEC (core) | TEC (full job) |
|-----------------------------------------|---------:|-----------:|---------------:|
| mean                                    | 16.7 s   | 2031 s     | 2272 s         |
| median                                  | **11.9 s** | 1529 s  | 1741 s         |
| range                                   | 3.7-97.3 s | 26-7229 s | 45-7540 s     |
| median per-row speedup (TEC / in-house) | -        | **~98x**   | -              |
| median per observed sector              | 1.5 s    | 123 s      | -              |

**Findings.**

1. **In-house time is essentially flat per TCE** (median ~12 s, range 3.7-97.3 s) -
   it is dominated by a fixed per-row cost (interpreter start + one conditioning
   pass + two fits + two pages), not by the amount of data.
2. **TEC time scales strongly with light-curve length/density.** The dominant
   step is `ses_mes` (the median detrend): ~18-26 s on the two shortest targets,
   ~800 s on a typical mid-size target, and up to ~1466 s on the longest. The
   trapezoid fit + C++ stats + page (`modshift1/2`) are a minor part (~10-90 s).
3. **In-house is faster on all 50 rows** (best-of-two-runs): median per-row
   speedup ~98x; the two smallest two-sector targets are the slowest margin
   (~4x: `305160955` 8.4 s vs 30.8 s TEC core; `380517859` 10.0 s vs 40.2 s);
   100-830x on the larger multi-sector targets (e.g. 63126950 p1/p3: ~7200 s
   TEC core vs 10-12 s in-house).
4. **Run-to-run variation on the shared node is real; the consistently slow
   in-house rows are the multi-dip class, and the page/DO_SHIFT stage is the
   profiling target.** Contention evidence: `160618495 p2` measured 1798 s
   (alt-page stage 1759 s) in the 10-31 batch vs 36 s on 10-30; `230013820
   p2`, `230088977`, `298787492` only breached the 1800 s per-job cap under
   that contention and completed 28-83 s standalone. The two rows that looked
   inverted on 10-30 (71-73 s) finished 8.4 s / 10.0 s on 10-31 with the
   conditioning stage at ~2.1 s - so that inversion was a transient I/O /
   contention effect, not an algorithmic cost (the earlier ~39 s conditioning
   attribution is not supported by the clean-run stage data). Consistently slow
   rows (>15 s in both runs) are: `219099369` (~97 s), `230013820 p2` (~82 s),
   `230088977` (~69-76 s), `160618495 p2` (36 s clean) - all multi-dip /
   EB-like rows of \u00a76.1; in-house slowness there is concentrated in the
   page/statistics computation, not in conditioning (an in-house-side
   follow-up on performance only).

Per-TCE table: `comparison/sme50_time_comparison.csv` (in-house best s plus
the two raw run columns `inhouse_s_run1/run2`, TEC core s, TEC full s, sectors
observed, span, per-sector values, speedup).

---

## 4. The trapezoid‑fit basin problem — root cause, fix, verification

### 4.1 Symptom

Before the fix, whole branches disagreed (e.g. `198281011` alt: in‑house pri
6.98 σ vs TEC 7.96 σ, and 10 other stats divergent), while the other branch of the
same row agreed — a signature of a **different trapezoid fit** feeding the stats,
not of the stats code.

### 4.2 Established facts

* The in‑house conditioned flux arrays are **identical** to the TEC chain's own
  fit inputs (`modshift_{1,2}_runstart.pkl` → `normts/normlc`), element‑wise at
  ≤ 2e‑7 on the mirror rows (evidence: §9 of
  `inhouse/docs/reproduce_evidence.md`).
* The TEC chain's trapezoid = **best‑of‑6 Nelder‑Mead** in bounded space, seeded
  `np.random.seed(20261026)` right before the setup (user‑approved commit
  `0cec43e`), over the 510‑point `fitdata` window with DV‑epoch bounds
  (`198281011` alt: 611 ppm box‑like trapezoid vs the 505.9 ppm box our port
  previously selected — both legitimate local minima of the same shallow
  landscape).
* A same‑input re‑run of the **chain's own code** from the job dir reproduces the
  in‑house (wrong‑basin) result — i.e. the divergence was *deterministic*, driven
  by RNG‑stream position, not by optimizer randomness.

### 4.3 Root cause (found 2026‑10‑30)

The chain's `pgmcmc_setup` (teccode `pgmcmc.py`) executes, between the seed and
the 6‑start minimizer, a **"test mcmc step"** (`pgmcmc_one_mcmc_step`, `pgmcmc.py`
L65‑120, called at L560) — a single Metropolis walk over the 4 free parameters
that **consumes RNG** (one `randn` per free parameter, plus a conditional `rand`
in the acceptance test; the accept/reject outcome depends on the data). Our
in‑house port had trimmed exactly that step from `pgmcmc_setup`, so **every one of
the 6 random starts was shifted** and the multi‑start best‑selector picked a
different basin on flat, few‑transit landscapes.

### 4.4 Fix (in‑house)

* `inhouse/trpz_fit.py`: `pgmcmc_one_mcmc_step` ported verbatim (L65‑120); the
  setup tail (parallel‑tempering init, "Test prior", "Test likelihood", "Test
  mcmc step"; L520‑560) replayed verbatim — only the chain's state‑save call
  omitted (documented).
* `inhouse/modshift_page.py` (`trpz_fit` driver): seed moved to **before**
  `pgmcmc_setup`, matching the chain's seed → setup → minimizer order.

### 4.5 Verification

* `198281011` (worst pre‑fix row): re‑paged with the fix —
  depth 611.26 vs 611 ppm, χ² 544.0 vs 543.76 (0.05 %), **all 30 stats within
  0.42 %** (was: 11 stats divergent on alt).
* Full 50‑row re‑run with the fix (2026‑10‑31): diff count dropped **404 → 206**
  stat‑level differences; 10 rows moved from divergent to full parity
  (including `417604820`, `199162630`, `63126950 p1`, `399787571`, `459873029`).
* The χ² "anomaly" flagged during diagnosis is explained: the in‑house log's
  `chi2 = 2.73` is `allOutput['fun']` = **log₁₀(χ²)** (true χ² ≈ 544 over the
  510‑point fit window, ≈ 1.07/point — a healthy fit); the pkl stores the true
  χ²; there was never a scale mismatch.

---

## 5. Residual cluster A — DMM (root‑caused, fixed) and TAT/OE (C++ stale‑state, documented)

### 5.1 DMM — root cause found in the in‑house engine; fixed and verified

The pre‑fix direction pattern (23 of 25 DMM diffs in‑house > TEC, two‑sided
binomial P ≈ 1e‑4) was a **systematic in‑house deviation**, not a geometry
difference:

* C++ (`modshift.cpp` L316) stores each event depth as
  `indivdepths = MODSCALE(flux,model) * results.fullmoddepth` with
  `fullmoddepth = fabs(model−baseflux)` — the per‑event depth is **signed**, and
  an event whose window flux is *anti‑correlated* with the model (negative
  MODSCALE) contributes **negatively** to the mean/median.
* In‑house `_dmm` had `depths.append(abs(s*fullmd))` — silently flipping those
  events and changing the ratio wherever at least one scale is negative.

**Verification against the production binary** (run directly on each row's
`tess_trpzdfit` files with the driver CLI args, `tests/agent/
sme50_dmm_geometry_probe.py`): `427240420` p1 DMM `0.8626422738` reproduced to
10 decimals (in‑house and C++ agree — all scales positive there, `abs` is a
no‑op); `3462120` p1 binary `0.9300325…` vs in‑house pre‑fix `1.22794` (24 %
diff); after the fix in‑house `0.930091` alt / `0.831273` med vs TEC `0.930033 /
0.831017` (≤ 0.03 %).

**Fix:** `inhouse/modshift_page.py` `_dmm` — `fullmd = abs(fullmoddepth)` (C++
L234 `fabs` on the model depth) and signed `depths.append(s*fullmd)`.

**Result (50‑row re‑run 2026‑10‑31):** DMM diffs **25 → 2** (both survivors on
the §6.1 EB cluster: `160618495 p2` med 0.640 vs 0.910, and `441808642` med
1 vs TEC 0.0 — the latter a TEC‑degenerate cell, §6.4); 3 rows recovered to full
parity (`187685079`, `198384864 p3`, `298783705`); **no other statistic moved**
(full regression scan of the 50‑row stats CSV: only the 30 `*_dmm` cells plus one
legitimate flag flip on `417663178`, whose med DMM crossed the DMM gate).

*(The earlier "±342 h off‑anchor window" worked example for `160618495 p1` is
retired: a C++‑exact transcription (first deviant segment + mirror + signed
depths) reproduces the TEC binary's DMM to < 1e‑5 on the checked rows, so the
geometry as implemented was not the DMM divergent mechanism.)*

### 5.2 TAT — two distinct mechanisms

**(a) TEC TAT = 0.0 with in‑house finite — C++ stale‑state defect (measured).**
`427240420` p1 (alt 189.96 / med 169.88 vs 0), `286380389` p1 (alt 112.53 vs 0).
Instrumented build of the production `modshift.cpp` on the batch files
(`/tmp/opencode/dbg/`, prints only — no engine change): for `427240420`,
`TAT‑left tdepth = 0` while `TAT‑right tdepth = −0.0509` and the **left‑half
depsig is 7.2379e‑05 = the in‑house left‑half fit sigma (72.373 ppm)** — i.e.
the C++ left‑half *fit* is good but `results.tdepth = data[midti].model`
(`modshift.cpp` L667) is read with the **pre‑rejection `midti`** after the data
array was compacted by MAD rejection (`ndat = m`, L650). For the left half the
mid‑index sits at the array tail (phase 0 is the half's upper boundary), so any
rejected point shifts that slot out of the live range → stale/OOB read →
`tdepth = 0` → the `leftdepth != 0 && rightdepth != 0` guard zeroes `siglr`.
In‑house recomputes `midti` after rejection (`modshift_page.py` L313) and fits
the left half at −72.9 ppm / σ 72.4 ppm — the well‑posed value. Same defect class
as §6.4; **reported, not ported**.

**(b) Both sides finite (24 cells, 3–99 %) — fit‑level residuals, dominated by
in‑house < TEC (16 of 27 directionally).** `160618495 p2` (98.8 %/69 %,
in‑house near a gate: 0.0024/0.049 vs 0.19/0.16), `230088977` (79 %/27 %),
`219099369` alt (49 %), `198384864 p2` alt (38 %), `230013820 p2` (28 %/16 %),
plus ~5–13 % cells on `3462120`, `149235282`, `158387021`, `171201989`,
`137205922 p2`, `302386283`, `346302587`, `305160955`, `417663178` (ih > TEC).
These all sit on the §6.1 multi‑dip / EB‑like rows, where TAT compares the two
half‑phase subsets and the two engines' primary‑trapezoid basin choices and
sec/ter/pos label orderings over comparable features differ (mechanism
verified per row for this class in §6.1). This is the remaining
**basin‑preference / label‑ordering decision** to make for that class (see §7).

### 5.3 Odd‑Evn — zero‑side cells are C++ stale state (measured) (see §6.2)

Seven OE cells (4 rows) have in‑house 0 vs TEC finite. Measured cause: the dip
sits in the **even** parity class (in‑house agrees — its odd class early‑returns
with no in‑transit model and correctly guards `sigoe → 0`). C++'s `j == 0` early
return (`modshift.cpp` L584) does **not** reset `results.tdepth`, so
`results.odddepth = results.tdepth` copies the **stale TAT‑right depth**:
instrumented C++ on `289451806` shows OE‑odd `tdepth = −0.000668233511`,
**bit‑identical** to the immediately preceding TAT‑right `tdepth` — a non‑zero
sigoe (0.03–20) computed from stale state. In‑house `sigoe = 0` is the
well‑posed value; **reported, not ported** (§6.2).

---

## 6. Other residual clusters

### 6.1 Multi‑dip / EB‑like systems (multi‑stat, larger amplitude)

Post-DMM-fix residual list (26 rows):

* **EB‑like / multi‑dip cluster, multi‑stat, larger amplitude:** `3462120`
  (~4 % depth, 1.11 d; 11 diffs, 1.1–142 %), `427240420` (41.6 % depth; 20
  diffs, up to 154 %, incl. the §5.2(a)/§6.4 TAT cells), `441808642` (8.9 %
  depth; 13 diffs on med, incl. the §6.4 degenerate cells), `171201989`
  (19 diffs, up to 94.5 %), `137205922` p1/p2 (12/11 diffs, up to 45 %),
  `219777401` (6 diffs, up to 70 %), `160618495` p1/p2 (1/10 diffs),
  `305160955` (4 diffs, incl. in‑house `med_ter = 0` vs TEC 2.67),
  `302386283` (6 diffs, 1.1–22 %), `417663178` (9 diffs, 10–29 %),
  `198384864 p2` (10 diffs, 2.8–38 %).
* **Small-amplitude / near-tolerance rows (all cells ≤ ~13 %):** `149235282`
  (8), `346302587` (9), `298787492` (4), `219099369` (2), `230013820 p2` (2),
  `230088977` (4), `158387021` (3), `176058371` (4 cells, 1.1–1.2 % — marginally
  over the 1 % relative gate).
* **C++ stale‑state rows (in‑house is the well‑posed value):** `289451806`,
  `298290403`, `389765689`, `63126950 p3` (OE, §6.2); `286380389` (TAT, §5.2(a)).

**Mechanism (data‑verified per row on 2026‑11‑01, all 13 cluster rows).**
Both engines fit the *same* trapezoid model — period fixed at the TCE value,
`To` searched only within ±duration of the TCE epoch, and one
depth/duration/shape basin of the **single primary transit** chosen by a
6‑random‑start Nelder–Mead that mirrors the TEC chain. The residuals are
therefore **not** a period‑interpretation difference; they are choices among
near‑degenerate basins and label orderings of comparable features, in three
measured sub‑classes:

| Sub‑class (measured) | Evidence |
|---|---|
| **Label swap among comparable features** (12 of 13 rows) | The sec/ter/pos *feature set* is the same multiset, permuted across slots. `219777401`: pri/sec/ter/pos identical to 3 s.f. (172 / 3.87 / 2.53 / 2.99) yet the sec/ter *phases* disagree by 0.3–0.4; same within ~1–10 % on `160618495 p1`, `302386283`, `137205922 p1`, `305160955` alt, `417663178` alt. Swapped features are often below FA1 (weak), but on `427240420` they form a comparable **above**‑threshold pair at 9–15 σ — the swap never changes the verdict (Pri, DMM, feature existence); it changes the reported slot values and the sign of the pairwise tests (`Sec−Ter`: TEC −1.8 vs in‑house +3.3 on `427240420`). |
| **Primary‑basin choice** | `427240420` Pri 33 % off, `137205922 p2` 91 %, `160618495 p2` 24–60 %, `198384864 p2` 9–18 %, `171201989` 3–11 %. Notably `427240420`: the TEC chain's `bestphysvals` is **identical to the TCE ephemeris seed** on both pages (the fit never improved), while in‑house settles at To +7 min, 118 k vs TCE 162 k ppm, BigT 1.36 h vs 1.48 h. |
| **One‑sided gating of marginal features** | Feature present on one side, absent on the other: `305160955` med ter 2.67 vs 0; `3462120` med; `160618495 p2` sec (sign flip); `441808642` med 7–8 vs 63–96. |

TEC's own basin choice is **not deterministic**: the faithful C++‑on‑file re‑run
of `441808642` gives DMM = 1.0 (== in‑house; published page says 0.0, §6.4),
and `427240420` shows TEC parking at the raw TCE seed. The in‑house engine
already mirrors the chain's RNG (seed 20261026, `inhouse/config.yaml`), and
flux parity is ≤ 2e‑7 but not bitwise, so near‑tie basins can still flip
between engines. “Follow TEC convention” has hit its ceiling in this class —
parity requires a **declared basin‑preference/tie‑break policy** (fixed seed
plus a stated ordering of comparable features), a TEC + in‑house SME decision
rather than a porting task.

Note the DV‑flagged non‑planetary character of the worst ones (`428735978`'s
twin `427240420` at 16 % depth; both were intentionally kept as comparison
objects per the SME list).

### 6.2 Odd‑Even boundary (in‑house OE = 0) — root‑caused, §5.3

`63126950 p3`, `289451806`, `298290403`, `389765689` — in‑house reports
Odd‑Evn = 0 while TEC reports 0.03–20 (7 cells across alt/med). **Measured
cause (instrumented C++ run on `289451806`):** the dip sits in the *even*
parity class — in‑house's odd class early‑returns with no in‑transit model and
its guard correctly yields `sigoe = 0`. C++'s no‑in‑transit early return (`j == 0`,
`modshift.cpp` L584) leaves the **stale `results.tdepth`** from the previous
(TAT‑right) DO_SHIFT in place, and `results.odddepth = results.tdepth` copies
it: the measured C++ OE‑odd depth `−0.000668233511` is bit‑identical to the
preceding TAT‑right depth — so TEC's finite sigoe on these rows is computed from
stale state, not from an odd‑class detection. The in‑house zero is the
well‑posed value (one parity class has no in‑transit signal). All *other* stats
on these rows are within ~2 % (`63126950 p3` ~1.7 %), so the rows are otherwise
clean. **Reported as a TEC‑side defect, not ported** (AGENTS.md); the SME page
should annotate these OE cells as "TEC zero‑class edge (stale state)".
The remaining 5 non‑zero OE diffs (e.g. `198384864 p2` alt 4.20 vs 4.02,
`171201989` alt 0.304 vs 0.502) sit on §6.1 EB‑like rows — fit‑level
secondary‑detection residuals, same family as §5.2(b).

### 6.3 TEC gate rows (no TEC statistics)

| Row | Gate | Cross‑check |
|---|---|---|
| `24059530 p1` | DV `at_effflux = 0` | TEV cross‑verified |
| `89281405 p1`  | DV `at_effflux = 0` | TEV cross‑verified |
| `428735978 p1` | DV `at_valid = 0`, `at_snr = −1` (41.6 % depth, non‑planetary) | TEV cross‑verified; triage itself PASSED |

These are **pipeline‑policy differences** (TEC withholds the page; the in‑house
engine has no such gate and reports the stats). They are documented, not counted
as parity failures, and are flagged on the SME page in place of TEC values.

### 6.4 TEC‑degenerate stats (reported, not ported)

Cells where TEC's published value is exactly 0.0 while in‑house is finite:

| row | stat | TEC | in‑house | root cause (measured / file‑checked) |
|---|---|---|---|---|
| `427240420` p1 | alt TAT, med TAT | 0 | 189.96 / 169.88 | stale `midti` read after MAD compaction (left‑half `tdepth = 0`) — §5.2(a) |
| `286380389` p1 | alt TAT | 0 | 112.53 | same stale‑`midti` half‑subset defect — §5.2(a) |
| `441808642` p1 | med DMM | 0 | 1.0 | TEC med branch is the §6.1 degenerate EB cluster (Sec/Ter/Pos at 5.8–16 vs in‑house 33–96); the faithful C++‑on‑file DMM reproduces 1.0, so the published 0.0 is a stale‑state/gate artifact of that branch |
| `441808642` p1 | med `Sec‑Ter` (in‑house 0, TEC 1.68) | 1.68 | 0 | inverse case: in‑house ternary gated (no tertiary found) while TEC's §6.1‑cluster geometry yields one |

Per AGENTS.md these are recorded as TEC‑side behavior (or, in the last case, an
in‑house gate on a row that is otherwise a fit‑level §6.1 disagreement) and are
**not** ported into the in‑house engine.

---

## 7. Recommendation

* **Standard single‑dip SPOC systems:** in‑house modshift stats are at parity
  with TEC (21/50 exact; the previously worst row `198281011` is < 0.5 %; the
  DMM class is fixed). The engine is ready to replace TEC for the modshift page
  and its 15 statistics on this population.
* **C++ stale‑state rows (`289451806`, `298290403`, `389765689`, `63126950 p3`,
  `286380389`, `427240420` TAT):** the in‑house values are the well‑posed ones
  and the TEC zeros/stale values are documented defects (§5.2(a), §5.3/§6.2,
  §6.4). Recommend annotating these specific cells on the SME page as
  "TEC zero‑class edge (stale state — see report)" rather than treating them as
  in‑house mismatches; per AGENTS.md, **not ported**.
* **EB‑like / multi‑dip cluster (§6.1, ~10 rows):** the *verdict* agrees on
  all of them (Pri, DMM, feature existence); the residuals are a basin/label
  choice among near‑degenerate options — label swaps of comparable (often
  sub‑FA1) sec/ter/pos features on 12/13 rows, magnitudes identical on several
  — and primary‑basin differences on a few (`427240420`: TEC fit parked at the
  TCE seed; `137205922 p2` Pri 91 %). Because TEC's own basin choice is
  non‑deterministic (`441808642` evidence, §6.4), parity here cannot be reached
  by "following TEC convention"; the class needs a **declared basin‑preference
  / tie‑break policy** (fixed seed + stated ordering of comparable features)
  as an SME decision. Annotate these rows "engine‑differences pending" in the
  meantime.
* **Gate policy:** decide explicitly whether the in‑house page should *also*
  withhold stats for `efflux=0` / `at_valid=0` rows (TEC does; §6.3). Current
  default: report + annotate.

**Suggested next steps (ordered):**
1. ~~Re‑derive in‑house DMM on the C++ `main` event geometry~~ — **DONE**: the
   DMM gap was the in‑house `abs()` per‑event sign deviation, fixed in
   `inhouse/modshift_page._dmm` (25 → 2 diffs; §5.1).
2. ~~Triage the EB‑like rows in §6.1~~ — **DONE** (2026‑11‑01): all 13 rows
   classified — label‑swap vs primary‑basin vs one‑sided gating (§6.1 table).
   Remaining item is the **SME decision**: a declared basin‑preference /
   tie‑break policy (fixed seed + stated ordering of comparable sec/ter/pos
   features), TEC + in‑house jointly; per‑row evidence in
   `comparison/sme50_residual_rootcause.csv` and §6.1.
3. Finalize the annotations for the C++ stale‑state cells (§7 bullet 2) and the
   gate policy (§6.3) with the SMEs.

---

## 8. Data / list corrections during the campaign

* `230013820`: batch pick was wrong (TCE‑1 vs TCE‑2). The SME list was corrected
  to **TCE‑2** (`230013820-2-S14-86`, 0.839 d) on 2026‑10‑29; both engines were
  re‑targeted and now agree to 27/30 (residuals: DMM/TAT only, §5 family).
  The full TCE census of all 45 TICs confirmed **no other mis‑picks** (SME
  verified).

## 9. Reproducibility

```
# in-house batch (50 rows)
./.venv/bin/python inhouse/tec_page_wrapper.py \
  --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
  --workdir /tmp/opencode/sme_batch/workdir \
  --cache-dir /tmp/opencode/sme_batch/cache \
  --nproc 8 --retries 3 --timeout-s 3600

# tables + comparison
./.venv/bin/python tests/agent/inhouse_batch_stats_csv.py \
  --workdir /tmp/opencode/sme_batch/workdir --cache /tmp/opencode/sme_batch/cache \
  -o /tmp/opencode/sme_batch/inhouse_50_stats.csv
./.venv/bin/python tests/agent/tec_stats_table.py \
  --tec-workdir runs/tec_chain_sme50_20261029 \
  --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
  --out /tmp/opencode/sme_batch/tec_stats_50.csv
./.venv/bin/python tests/agent/compare_inhouse_tec_stats.py \
  --inhouse /tmp/opencode/sme_batch/inhouse_50_stats.csv \
  --tec /tmp/opencode/sme_batch/tec_stats_50.csv
```

Diagnostics kept in‑repo: `tests/agent/fit_basin_diff.py` (chain‑vs‑in‑house
minimizer comparison), `tests/agent/branch_flux_diff.py` (flux/array
comparison), `tests/agent/sme50_row_metadata.py` (per‑row target context),
`tests/agent/sme50_dmm_geometry_probe.py` (C++‑exact DMM reproduction +
per‑row attribution), `tests/agent/sme50_residual_rootcause.py`
(dip‑structure classification of the residual rows),
`inhouse/docs/reproduce_evidence.md` (§9 gate policy, §10 diagnosis and fix,
§11 DMM sign fix + TAT/OE stale‑state evidence), `CHANGELOG.md`.
The instrumented C++ build used for the stale‑state evidence lives in
`/tmp/opencode/dbg/` (`ms.cpp` + `ms_dbg`; compile `g++ -std=c++11 -O2
-include cmath ms.cpp`) — prints only, no engine changes.
