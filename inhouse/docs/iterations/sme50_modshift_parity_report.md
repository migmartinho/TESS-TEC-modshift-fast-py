# SME‑50 Modshift Parity Report — In‑House Engine vs TEC (S14‑86 federate)

Date: 2026‑10‑31 (updated 2026‑11‑02 after the midti/constants fix round)
Scope: 50‑row SME comparison batch, TESS SPOC 2‑min, sectors 14‑86 federate, DV 00971
Batch list: `data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv`
Status: **head‑to‑head complete; parity quantified; three in‑house deviations root‑caused and fixed (§4 fit, §5 DMM, §6.1 midti/constants); remaining classes characterized (near‑degenerate multi‑dip placement, reported gate class, C++ stale‑state OE zeros)**

---

## 1. Executive summary

The in‑house modshift engine was run on all **50 rows** of the SME batch and compared
stat‑by‑stat against the TEC chain's published results (15 tests × {alt, med} = 30
statistics per row; tolerance |Δ| ≤ 0.05 σ *or* ≤ 1 % relative):

| Outcome | Rows | Share |
|---|---|---|
| **Full parity — all 30 stats within tolerance** | **23** | 46 % |
| **TEC gate row — TEC produces no modshift stats** (by pipeline policy; in‑house does) | **3** | 6 % |
| Residual divergences, characterized (see §5–§6) | 24 | 48 % |

(stat‑level differences excluding the 3 gate rows: **179**; before the §5 DMM fix it
was 206, before the 2026‑11‑02 midti/constants fix 183. Canonical comparator:
`RESULT: FAIL (269, 0 missing)` — was 273.)

Key facts for the decision:

1. **The engine's statistics machinery reproduces TEC's to < 1 % whenever the two
   engines are comparing like‑for‑like** — 23/50 rows are fully clean (up from 21
   after the 2026‑11‑02 midti/constants fix, up from 18 after the §5 DMM fix), and
   the worst previously divergent row (`198281011`, the box‑vs‑trapezoid case) now
   agrees on all 30 stats within 0.42 % after the fit fix in §4. The former
   flag‑ship residual `427240420` (Pri 49 % off) is root‑caused and fixed in §6.1:
   Pri is now 953.8 vs 927.09 (alt, 2.8 %) / 784.0 vs 772.7 (med, 1.4 %) — the
   remainder sits in the *reported* TEC gate class, and its TAT zero‑side cells are
   now in parity.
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
5. **The former TAT = 0 boundary cells are resolved** by the 2026‑11‑02
   `midti`/constants fix (§5.2(a), §6.1): on `427240420` and `286380389` the
   in‑house left‑half now lands on the same zero‑model point C++ does (compacted
   anchor), so TAT is in parity (0.0 == 0.0) and the old in‑house finite values
   (189.96 / 112.53) remain recorded as the documented well‑posed alternative.
   The remaining **OE = 0 boundary rows** (`289451806`, `298290403`,
   `389765689`, `63126950 p3`) are the C++ stale‑state class (measured with an
   instrumented build of the production `modshift.cpp`: C++'s early return leaves a
   stale `tdepth` from the previous call, so `sigoe` is computed from that —
   in‑house `sigoe = 0` is the well‑posed value). Per AGENTS.md these are
   **reported, not ported** (§5.3/§6.2).
6. **In‑house is faster on all 50 rows** (median ~7.3 s per TCE post‑speedup vs ~1529 s of TEC
   core work — median per‑row speedup ~128×, best ~1560× on the largest, worst
   ~5.8× on the two smallest two‑sector targets). In‑house time is nearly flat per
   row; TEC's cost is dominated by a `ses_mes` detrend that scales with light‑curve
   length. After the 2026‑11‑01 speedups (verified bit‑identical: 50/50
   statistics CSV zero‑diff, canonical comparator 273), the slowest multi‑dip rows
   take 30–82 s in‑house; the remaining block there is the matplotlib page render
   (§time). See the time‑comparison section.

**Recommendation (§7):** the in‑house engine is ready to replace TEC for the
modshift statistics on standard single‑dip SPOC systems (46 % of the batch is
essentially exact; the fixed `198281011` class, the §5 DMM class and the
`427240420` flag‑ship residual are now clean or inside the reported gate class).
The remaining 24 rows are characterized (§5–§6): the OE=0 boundary rows are C++
stale‑state behavior (in‑house is the well‑posed value), and the rest are
multi‑dip / EB‑like systems with secondary‑feature placement residuals. Until a
geometry/feature‑pairing decision (and a gate/tie‑break disposition) is made for
that class, annotate those rows with "engine‑differences pending".

---

## 2. What was compared

* **Rows:** the 50 (TIC, planet, sector‑run) rows of the batch CSV (45 TICs;
  `63126950` p1/p3, `137205922` p1/p2, `160618495` p1/p2, `198384864` p1/p2/p3,
  `230013820` p2 — see §8 for the `230013820` pick correction).
* **Statistics (15):** Pri, Sec, Ter, Pos, FA1, FA2, FRed, Pri‑Ter, Pri‑Pos,
  Sec‑Ter, Sec‑Pos, Odd‑Evn, DMM, Shape, TAT — each for the **alt** (smoothn‑
  detrended) and **med** (median‑detrended) branches.
* **Tolerance:** a stat is "close" when |Δ| ≤ 0.05 σ **or** |Δ| ≤ 1 % of
  max(|a|, |b|) (comparator [`tests/agent/parity/compare_inhouse_tec_stats.py`](../../../tests/agent/parity/compare_inhouse_tec_stats.py)).
* **Ground truth:** the TEC chain's published rows
  (`spoc_modshift_sector-14-86_*.txt` / `..._med_*.txt` in the job dirs under
  `runs/analysis/tec_chain_sme50_20261029/`). Suspected TEC defects are documented, never
  ported (AGENTS.md).

### How each engine was run

* **TEC:** [`code/tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py) (the reference chain wrapper) — one federate job per row,
  job dirs + summaries under `runs/analysis/tec_chain_sme50_20261029/tec/` (47 of 50 rows produced stats; the 3
  gate rows in §6.3 produced triage only).
* **In‑house:** [`inhouse/inhouse_page_wrapper.py`](../../inhouse_page_wrapper.py) per‑row jobs (`--dvt` flux path,
  same detrend/resampling as before). **Official pass: the 2026-11-02 round**
  (after the §6.1 midti-anchor + constants fixes) — 50/50 jobs: 44 ok in the
  batch log, plus 6 same-pass timeout completions from the pending-log re-runs.
  The two 2026-10-31 re-runs (after the §4 fit fix, and after the DMM-sign fix)
  were intermediate rounds (their comparison snapshots are kept as `*_pre20261102.*`).
  Durable job dirs, `summary.json` and driver logs:
  `runs/analysis/tec_chain_sme50_20261029/inhouse/`.
* **Comparison harness:**
  [`inhouse/batch_stats_csv.py`](../../batch_stats_csv.py) (in‑house table),
  [`inhouse/tec_stats_table.py`](../../tec_stats_table.py) (TEC table in the same layout),
  [`tests/agent/parity/compare_inhouse_tec_stats.py`](../../../tests/agent/parity/compare_inhouse_tec_stats.py) (join + diff).
* **Persistent evidence copies:** `runs/analysis/tec_chain_sme50_20261029/comparison/`
  (`inhouse_50_stats.csv`, `tec_stats_50.csv`, `sme50_full_comparison.txt`,
  `sme50_metadata.csv`, plus the `*_pre*.*` round snapshots (now in
  `runs/archive/sme50_20261029_pre_snapshots/`).

---

## 3. Result tally (after the §4 fit, §5 DMM, and §6.1 midti/constants fixes)

```
rows joined 50/50
  full parity (30/30 stats within tolerance)     23
  TEC gate rows (no TEC stats; policy)            3
  residual divergences (≥1 stat out of tolerance) 24
stat‑level differences (excl. gate rows)         179   (206 pre-DMM-fix, 183 pre-midti-fix)
canonical comparator  RESULT: FAIL (269, 0 missing)  (was 273)
worst row overall         427240420 p1 (EB-like; 15 stats, up to 84.8 %)
parity gained vs. previous round: 160618495 p01, 230013820 p02 (none lost)
```

Stat‑level frequency post-midti/constants-fix (2026‑11‑02; all rows except the
gate rows; the direction columns are among the differing cells):

| stat    | diffs | ih > TEC | ih < TEC |
|---|---|---|---|
| FRed    | 21   | 15     | 6 |
| Sec     | 19   | 8      | **11** |
| Sec‑Pos | 18   | 6      | **12** |
| Pri‑Ter | 17   | 11     | 6 |
| Sec‑Ter | 17   | 4      | **13** |
| Pri‑Pos | 16   | 11     | 5 |
| Pri     | 15   | 10     | 5  (was 13; `427240420` 49 % → 2.8 %) |
| Ter     | 15   | 10     | 5 |
| Odd‑Evn | 12   | 4      | **8** (6 of these are the §5.2/§6.2 zero‑side cells) |
| Pos     | 11   | 5      | 6 |
| TAT     | 11   | 5      | 6  (was 27 — the `427240420`/`286380389` zero‑side cells are now in parity) |
| **DMM** | **2**| 1      | 1  (was 25 — see §5.1) |
| Shape   | 2    | 2      | 0 |
| FA2     | 2    | 2      | 0 |
| FA1     | 1    | 1      | 0 |

FA1/FA2/Shape remain effectively exact (5/179), confirming the flux handling.
The residual distribution is now concentrated in the secondary‑feature
placement cells (Sec/Ter/Pos and the pair tests) — i.e. the
near‑degenerate multi‑dip + reported gate/tie‑break classes of §6.1, not the
primary detection.

### Full‑parity rows (23)

```
0000000006312695 p01   00000000154304816 p01   00000000158316612 p01
00000000158489095 p01   00000000160618495 p01   00000000162179096 p01
00000000187685079 p01   00000000198281011 p01   00000000198384864 p01
00000000198384864 p03   00000000199162630 p01   00000000199710583 p01
00000000229713401 p01   00000000230013820 p02   00000000233409941 p01
00000000233719825 p01   00000000237101326 p01   00000000298783705 p01
00000000336006777 p01   00000000380517859 p01   00000000399787571 p01
00000000417604820 p01   00000000459873029 p01
```

(`187685079`, `198384864 p3`, `298783705` are the three rows the §5 DMM fix moved
from divergent to full parity; `160618495 p01` and `230013820 p02` were moved by
the 2026‑11‑02 midti/constants fix.)

(Per‑row detail for the 24 divergent rows: `comparison/sme50_full_comparison.txt`;
previous‑round snapshot: `runs/archive/sme50_20261029_pre_snapshots/sme50_full_comparison_pre20261102.txt`;
pre‑DMM‑fix snapshot: `runs/archive/sme50_20261029_pre_snapshots/sme50_full_comparison_predmmfix.txt`; context
metadata: `comparison/sme50_metadata.csv`.)

---

## Time and resource comparison (per TCE)

*Question: for a similar amount of resources, how much time does each pipeline
take to produce the modshift page and its results, per TCE?*

**Method.** In-house: wall time of the single per-row job (one conditioning pass
covering both the alt and med branches + two trapezoid fits + two modshift
pages/stats), from the two pre-speedup 50-row runs (2026-10-30 / 2026-10-31,
kept in the CSV as `inhouse_s_run1/run2`) and a post-speedup run
(2026-11-01, `inhouse_s_perf`); shared-node contention inflated several
pre-speedup observations by up to 50x on individual rows (Finding 4).
**Post-speedup is the official in-house time below**: the speedups are verified
numerically invisible (equivalence checks + zero-diff 50/50 statistics CSV +
identical 273-comparator result), so wall time dropped without changing any
statistic. TEC: sum of the *required*
chain steps that actually produce the page + results (`gather, dvts, ses_mes,
flux_triage, modshift1, modshift2`) from the chain wrapper's per-step wall time;
"full job" additionally includes product resolution/staging and the optional
federation/report steps. Sectors observed per target are the DV-XML sector
blocks (the same input both engines consume). Per-TCE wall time is independent
of batch parallelism, so the two are like-for-like on that axis; absolute
seconds are machine-specific.

**Headline (50 rows).**

| metric (in-house = post-speedup, 2026-11-01) | in-house    | TEC (core) | TEC (full job) |
|----------------------------------------------|------------:|-----------:|---------------:|
| mean                                         | 12.5 s      | 2031 s     | 2272 s         |
| median                                       | **7.3 s**   | 1529 s     | 1741 s         |
| range                                        | 3.0-82.0 s  | 26-7229 s  | 45-7540 s      |
| median per-row speedup (TEC / in-house)      | -           | **~128x**  | -              |
| median per observed sector                   | 0.9 s       | 123 s      | -              |
| pre-speedup baseline (median, max)           | 11.9 / 97.3 s | -        | -              |

**Findings.**

1. **In-house time is essentially flat per TCE** (median ~7 s post-speedup,
   range 3.0-82.0 s) - it is dominated by a fixed per-row cost (interpreter
   start + one conditioning pass + two fits + two pages), not by the amount of
   data.
2. **TEC time scales strongly with light-curve length/density.** The dominant
   step is `ses_mes` (the median detrend): ~18-26 s on the two shortest targets,
   ~800 s on a typical mid-size target, and up to ~1466 s on the longest. The
   trapezoid fit + C++ stats + page (`modshift1/2`) are a minor part (~10-90 s).
3. **In-house is faster on all 50 rows** (post-speedup): median per-row
   speedup ~128x (98x pre-speedup); the two smallest two-sector targets are the
   slowest margin (~5.8-5.9x: `305160955` 5.2 s vs 30.8 s TEC core;
   `380517859` 6.9 s vs 40.2 s); 50-1560x on the larger multi-sector targets
   (e.g. 63126950 p1/p3: ~7200 s TEC core vs 4.6-4.9 s in-house).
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
   EB-like rows of §6.1; in-house slowness there is concentrated in the
   conditioning/fit/page stages. As of 2026-11-01 the two vectorizable blocks
   (conditioning's per-point `_secnum_for`, formerly 285k `np.unique` calls;
   and the trapezoid fit's per-eval full-light-curve scan) are optimized and
   **verified bit-identical** ([`tests/agent/probes/perf_secnum_equiv.py`](../../../tests/agent/probes/perf_secnum_equiv.py) PASSED;
   [`tests/agent/probes/perf_fit_equiv_check.py`](../../../tests/agent/probes/perf_fit_equiv_check.py) 5/5 probe rows with identical
   objective call counts; full 50-row re-run statistics CSV zero-diff;
   comparator still canonical 273). Post-speedup the consistently-slow set is
   `230013820 p2` 82.0 s, `219099369` 72.2 s, `230088977` 61.9 s,
   `160618495 p2` 30.7 s (median 7.3 s, was 11.9 s). The remaining block is the
   matplotlib page render of ~285k-point curves; decimating the plotted curve
   would change the page, so that is an SME decision, not a silent change.

Per-TCE table: `comparison/sme50_time_comparison.csv` (in-house best s, the
two pre-speedup raw run columns `inhouse_s_run1/run2`, the post-speedup
columns `inhouse_s_perf` / `speedup_core_perf`, TEC core s, TEC full s, sectors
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
  [`inhouse/docs/iterations/reproduce_evidence.md`](reproduce_evidence.md)).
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

The chain's `pgmcmc_setup` (teccode [`pgmcmc.py`](../../../code/pgmcmc.py)) executes, between the seed and
the 6‑start minimizer, a **"test mcmc step"** (`pgmcmc_one_mcmc_step`, [`pgmcmc.py`](../../../code/pgmcmc.py)
L65‑120, called at L560) — a single Metropolis walk over the 4 free parameters
that **consumes RNG** (one `randn` per free parameter, plus a conditional `rand`
in the acceptance test; the accept/reject outcome depends on the data). Our
in‑house port had trimmed exactly that step from `pgmcmc_setup`, so **every one of
the 6 random starts was shifted** and the multi‑start best‑selector picked a
different basin on flat, few‑transit landscapes.

### 4.4 Fix (in‑house)

* [`inhouse/trpz_fit.py`](../../trpz_fit.py): `pgmcmc_one_mcmc_step` ported verbatim (L65‑120); the
  setup tail (parallel‑tempering init, "Test prior", "Test likelihood", "Test
  mcmc step"; L520‑560) replayed verbatim — only the chain's state‑save call
  omitted (documented).
* [`inhouse/modshift_page.py`](../../modshift_page.py) (`trpz_fit` driver): seed moved to **before**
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

**Fix:** [`inhouse/modshift_page.py`](../../modshift_page.py) `_dmm` — `fullmd = abs(fullmoddepth)` (C++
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

**(a) TEC TAT = 0.0 — the `midti` compaction reads a zero-model point
(measured; in‑house now matches).** `427240420` p1 (old in‑house alt 189.96 /
med 169.88 vs TEC 0.0), `286380389` p1 (alt 112.53 vs 0). Mechanism, verified
2026‑11‑01 against [`code/modshift.cpp`](../../../code/modshift.cpp): `results.tdepth = data[midti].model`
(L667) is read at the **compacted** anchor index (L636‑650 — pure index
arithmetic, no re‑selection). On `427240420`'s TAT left half the anchor
(smallest `|phase|` point) is outlier‑rejected, so the compaction slot falls on
the first kept point after it in phase order — an out‑of‑transit point with
`model = 0` → `tdepth = 0` → the `leftdepth != 0 && rightdepth != 0` guard
zeroes `siglr` (the left half's `depsig` is finite — 7.2379e‑05 — so the half
passes the `nintrans` gate; only the anchor's model is zero). The in‑house port
previously **re‑ran argmin over the kept array** (a deviation, `L313`) and
picked a kept in‑transit point instead — −72.9 ppm / σ 72.4 ppm → TAT 189.96,
the well‑posed alternative. After the in‑house deviation was fixed (this
campaign) the in‑house left half takes the same compaction slot → TAT **0.0
== TEC 0.0** on `427240420` (both pages). The well‑posed value (finite
left‑depth/σ) remains on record as the documented alternative for the SME page.

**(b) Both sides finite (24 cells, 3–99 %) — fit‑level residuals, dominated by
in‑house < TEC (16 of 27 directionally).** `160618495 p2` (98.8 %/69 %,
in‑house near a gate: 0.0024/0.049 vs 0.19/0.16), `230088977` (79 %/27 %),
`219099369` alt (49 %), `198384864 p2` alt (38 %), `230013820 p2` (28 %/16 %),
plus ~5–13 % cells on `3462120`, `149235282`, `158387021`, `171201989`,
`137205922 p2`, `302386283`, `346302587`, `305160955`, `417663178` (ih > TEC).
These all sit on the §6.1 multi‑dip / EB‑like rows, where TAT compares the two
half‑phase subsets and the sec/ter/pos label orderings over comparable features
differ (mechanism verified per row for this class in §6.1; corrected
2026‑11‑01: the fit basins do **not** differ on the checked rows — the residual
is in the stats computed from the same fit + the tie‑break). This is the
remaining **stats‑input‑flux parity (tdepth/depsig/conditioning) +
label‑ordering (tie‑break) decision** to make for that class (see §7).

**(c) Saved-constants closure (2026‑11‑03): the TAT rows are bit-faithful.**
Every TAT-diff row/page was replayed at the chain's own saved 6-decimal constants
(recovered from the C++ page headers, `P = ... / E = ... Days`) on the
chain-published `tess_trpzdfit` arrays, both engines. A debug build of
[`code/modshift.cpp`](../../../code/modshift.cpp) (scratch copy, anchor/half-depth prints) reproduces the
published TAT exactly on 7 of 8 (the 8th, `219099369` alt, matches within 7e‑5 —
the noise floor, where the official C++ chain and the oracle differ at the 5th
digit). At every identical input the in-house left/right half **depths and
anchor bookkeeping are bit-identical** to C++ (e.g. `149235282` med:
-37.1197/-65.3011 ppm both engines; `198384864` p2 alt: -1031.32/-1056.51 ppm
both; `417663178` med: -194.105/-117.570 ppm both), and the engine-to-engine
TAT residual is exactly the depsig (chi2-med) denominator (0.00 % to −11.0 %
across the rows, all in the documented chi2med/depsig family). The flagship
`149235282` med official pair (TEC 1.9754 / in-house 2.1333) is a face of the
same frame-sensitive statistic: across a 6-decimal-ulps neighbourhood the C++
binary itself emits 0.0 / 1.975 / 2.19–2.32 (both halves anchor shoulder/edge
samples on a 51-ppm-depth row), and in-house tracks every face (0 ↔ 0, finite
↔ finite, identical depths). No port gap; the cells stay decision-gated
(fit-choice face + depsig family) per Case‑5 (d) of
[`inhouse/docs/iterations/sme50_discrepancy_cases.md`](sme50_discrepancy_cases.md). Provenance:
[`tests/agent/probes/tat_replay_saved_constants.py`](../../../tests/agent/probes/tat_replay_saved_constants.py); evidence
`runs/analysis/tec_chain_sme50_20261029/comparison/tat_replay/tat_replay_20261103.txt`.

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

Post-midti/constants-fix residual list (2026‑11‑02 re-run; 24 rows):

* **EB‑like / multi‑dip cluster, multi‑stat, larger amplitude:** `171201989`
  (19 diffs, up to 94.5 %), `3462120` (~4 % depth, 1.11 d; 16 diffs,
  1.05–159.9 %), `427240420` (41.6 % depth; **15 diffs, up to 84.8 % – was 20
  diffs, up to 154 %**; Pri/Sec/Ter/Pos now off by 1.4–3.2 %, inside the
  *reported* gate class; §5.2(a)/§6.4 TAT cells in parity), `441808642` (8.9 %
  depth; 13 diffs on med, incl. the §6.4 degenerate cells), `417663178`
  (13 diffs, 1.2–63.9 %), `137205922` p1/p2 (12/5 diffs, up to 42.4 %),
  `198384864 p2` (10 diffs, 2.8–38 %), `160618495 p2` (10 diffs, up to
  31.9 % – `p1` is now in full parity), `219777401` (5 diffs, up to 70.4 %),
  `302386283` (5 diffs, 1.1–22 %), `305160955` (3 diffs, incl. in‑house
  `med_ter = 0` vs TEC 2.67).
* **Small‑amplitude / near‑tolerance rows (all cells ≤ ~15 %):** `149235282`
  (12, ≤7.4 %), `346302587` (9), `158387021` (7), `176058371` (4 cells,
  1.1–1.2 % – marginally over the 1 % relative gate), `298787492` (3),
  `219099369` (2), `230088977` (2); `230013820 p2` is now in full parity.
* **C++ stale‑state / one‑sided rows (in‑house is the well‑posed value):**
  `289451806` (2 OE cells, 100 %), `298290403` (2 OE cells, 100 %),
  `389765689` (1 OE cell, 100 %), `63126950 p3` (8, incl. the OE class);
  `286380389` (1: `alt_ter` 92.6 % – its TAT cell is now in parity, §5.2(a))

**Mechanism (data‑verified per row on 2026‑11‑01, all 13 cluster rows; the
2026‑11‑02 round moved `160618495 p1` and `230013820 p2` into full parity).**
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
| **Stats from the (same) fit** — mechanism RESOLVED 2026‑11‑01 ⚠ | On `427240420` **both engines fit the same basin** (plateau 117 382 / 118 376 ppm; To agrees to ~4e‑6 d) and the flux/model/time inputs agree to ≤5e‑7, yet Pri was 49 % off (ih 1386.66 vs TEC 927.0887 alt / 1136.42 vs 772.73 med). The gap is **decomposed fully** into in‑house deviations from what the C++ tool actually consumed: **(i) `midti` anchor bookkeeping** — C++ *compacts* the pre‑rejection anchor index (kept successor in phase order); the in‑house port re‑ran argmin over the kept array. On this multi‑dip page the anchor itself is outlier‑rejected, so the two rules land on *different transits* (t=1761.659, model 51 391 ppm, vs t=3566.561, model 75 763 ppm) — scales and kept sets are identical (s1 0.999988, 2485 rejected, s2 1.025568); **(ii) stats‑stage constants** — the chain invokes the C++ binary with period/epoch in Python `{:f}` (6 decimals: **0.694208 / 1738.728885**, `teccode/modshift_test.py` L528‑529; epoch = the fitted To), which set every phase window; in‑house phased at full precision; **(iii) the `tstart/tend` gate class** (C++ stride‑2 scan + mirror fallback — the *already‑reported* TEC gate defect, [`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](../tec_issues/tec_modshift_gate_bug.md), dispositioned **not ported**). Fixed (i)+(ii) in‑house: Pri → **953.81 (alt, was 1386.66) / 784.04 (med, was 1136.42)**; the residual 2.9 %/1.5 % sits inside the reported gate class (a C++‑faithful replay at the true syscall constants reproduces the published 927.0887 / depsig 56.8493 ppm exactly — provenance [`tests/agent/probes/s1_flux_parity_427240420.py`](../../../tests/agent/probes/s1_flux_parity_427240420.py)). The formerly documented TAT gap (old in‑house 189.96 / 169.88 vs TEC 0) is also closed by the compaction fix — §5.2(a): the in‑house left half now lands on the same zero‑model point (compacted anchor), giving TAT 0.0 == TEC 0.0 on both pages; the `Sec−Ter` sign remains the tie‑break class. And `137205922 p2` Pri is **in agreement** in the official comparison — its earlier "91 % off" was a planet↔candidate misalign; its real residual is `med_sec` −34 %. |
| **One‑sided gating of marginal features** | Feature present on one side, absent on the other: `305160955` med ter 2.67 vs 0; `3462120` med; `160618495 p2` sec (sign flip); `441808642` med 7–8 vs 63–96. |

Seeding is **already shared and proven**: both engines seed `20261026`, and
`ab_basin_diag` shows the in‑house minimizer reproducing the chain's basin and
6 Nelder–Mead starts **bit‑for‑bit** on the chain's own arrays (§6.4). The
former "bit‑identical stats‑input flux" lever (§7, pre‑2026‑11‑01) is
**refuted** on `427240420`: driving the in‑house DO_SHIFT engine on TEC's own
*p published* tess arrays gives the same (pre‑fix) 1386 — the flux was never
the carrier; the DO_SHIFT bookkeeping/consumption (i)–(iii) above was. The
remaining levers for this class are therefore: (a) a **declared
`sec/ter/pos` tie‑break** (SME decision), (b) the **gate class** (reported TEC
defect, dispositioned not‑ported — re‑disposition needed if parity on those
cells is wanted), and (c) the **stale‑state TAT/OE** zeros (documented; **not
ported**, AGENTS.md). The remaining multi‑dip rows that were earlier labelled
"primary‑basin choice" should be **re‑verified row‑by‑row against the published
`tess_trpzdfit`** (the two checked, `427240420` now fully decomposed and
`137205922 p2`, contradict a basin split).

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
| `427240420` p1 | alt TAT, med TAT | 0 | 189.96 / 169.88 (old) → **in‑house now 0.0, matches** | `midti` compaction rule (C++ L636‑650) lands the left‑half anchor on a zero‑model point → `tdepth = 0` — §5.2(a); the in‑house port previously deviated (re‑argmin over kept points); fixed in the 2026‑11‑02 round, both pages now match |
| `286380389` p1 | alt TAT (was 0 vs 112.53) | 0 | **in‑house now 0.0, matches** | same compaction‑anchor mechanism — §5.2(a); the row's only remaining diff is `alt_ter` (92.6 %, a §6.1 secondary‑placement residual) |
| `441808642` p1 | med DMM | 0 | 1.0 | TEC med branch is the §6.1 degenerate EB cluster (Sec/Ter/Pos at 5.8–16 vs in‑house 33–96); the faithful C++‑on‑file DMM reproduces 1.0, so the published 0.0 is a stale‑state/gate artifact of that branch |
| `441808642` p1 | med `Sec‑Ter` (in‑house 0, TEC 1.68) | 1.68 | 0 | inverse case: in‑house ternary gated (no tertiary found) while TEC's §6.1‑cluster geometry yields one |

Per AGENTS.md these are recorded as TEC‑side behavior (or, in the last case, an
in‑house gate on a row that is otherwise a fit‑level §6.1 disagreement) and are
**not** ported into the in‑house engine.

### 6.5 The secondary‑band `+period` clause (quantified 2026‑11‑02; disposition pending)

**Mechanism (new).** All four C++ scans that select the tertiary (`L789`),
the positive peak (`L803`), the `chi2median` pool (`L818`) and the FRed pool
(`L834`) test "outside primary **and** secondary" with the secondary band
`[seclo+wf·tstart, seclo+wf·tend]` plus its `±period` copies. The `+period`
clause in every one of them is written

```
( phase < seclo+wf·tstart+period || phase > seclo+wf·tend ) + period
```

i.e. `+period` binds to the *boolean* (`(A||B)+period` promotes to
`1+P`/`0+P`, both nonzero, **always true**) — the `+period` copy of the
secondary band is never excluded.  C++ therefore keeps points inside
`sec band + P` in the ter/pos/pool selections, while the in‑house port
implements the *intended* three‑copy exclusion
([`inhouse/modshift_page.py`](../../modshift_page.py) L505–L524) — the two engines diverge exactly when
the `+period` copy of the secondary band falls inside the C++ phase frame
`[−0.25, 0.75)·P`.  This is a candidate TEC defect (C operator‑precedence
typo), formally reported in [`inhouse/docs/tec_issues/tec_modshift_secplus_clause_bug.md`](../tec_issues/tec_modshift_secplus_clause_bug.md) — the
same disposition class as the reported gate defect.

**Screen (all 27 residual rows / 269 cells).**
[`tests/agent/probes/secband_plus_copy_sweep.py`](../../../tests/agent/probes/secband_plus_copy_sweep.py) flags exactly these non‑gate page
instances, where the TEC‑published `ter`/`pos` phase sits inside the
`+period` copy of the in‑house secondary band and the in‑house selection
differs:

| row | page | TEC feature in the +P copy | diff cells on that page |
|---|---|---|---|
| `137205922` p1 | alt | pos 0.4875 (in‑house pos 0.3368); ter at the same dip, 14 % magnitude via pool | 6 |
| `137205922` p1 | med | pos 0.4839 (same dip; pool‑driven magnitudes) | 6 |
| `137205922` p2 | alt / med | — **ruled out by A/B** (variants CXX ≡ IH, Evidence B below) | 2 / 3 |
| `219777401` p1 | med | pos 0.65256 (in‑house pos 0.49614) | 5 |
| `427240420` p1 | med | pos 0.68638 (in‑house pos 0.53224) | 7 of 15 |

Cell budget **after the A/B replay (Evidence B below):** the clause is
verified as carrier of **17 cells** — `137205922 p1` alt+med (6 + 6, the row’s
entire residual) and `219777401 p1` med (5, its entire residual).
`427240420 p1` med (7 cells) keeps the geometry signature but is unsigned in
the replay; `137205922 p2` (5 cells: `med_sec` 30 %, `alt_fred`, `alt_tat`,
pairs) is **ruled out** — the two replay variants are identical there, so
those diffs belong to the fit/tie-break class.

**Evidence A — proven (219777401 p1, med).** A/B replay of the C++‑faithful
`DO_SHIFT` on the chain‑published tess arrays at the 6‑decimal syscall
constants, the only difference being the secondary‑band copy set, reproduces
(TEC = C++ semantics; in‑house = three‑copy semantics) to within the 0.05 %
To‑plateau class:

| quantity | C++ semantics | TEC published | 3‑copy | in‑house |
|---|---|---|---|---|
| sigsec  | 4.8852 | **4.88557** | 4.9800 | 4.98341 |
| sigter  | 4.6450 | **4.64553** | 4.7399 | 4.74389 |
| sigpos  | 4.0444 | **4.04336** | 2.1341 | 2.13489 |
| sechigh | +0.65239 | **+0.652564** | +0.49594 | +0.496141 |

([`tests/agent/probes/secband_clause_probe_219777401.py`](../../../tests/agent/probes/secband_clause_probe_219777401.py).)

**Evidence B — A/B replay across the flagged pages (2026‑11‑02, [`tests/agent/probes/secband_clause_ab_sweep.py`](../../../tests/agent/probes/secband_clause_ab_sweep.py)).**  CXX variant = C++ actual clause (base + −P copies excluded); IH = three‑copy.  Each target replayed at the 6‑decimal syscall constants with the C++ gate; only the clause differs.


| target | variant | pri | sec | ter | pos | vs. that side’s published |
|---|---|---|---|---|---|---|
| `137205922` p1 med | CXX | 401.6943 | 15.0064 | 14.1943 | 11.7748 | TEC 401.8445/15.0137/14.2013/11.7772 — **≤0.05 %** |
| | IH | 398.0320 | 15.4313 | 14.6278 | 11.0669 | in‑house 398.3122/15.4420/14.6378/11.0744 — **≤0.07 %** |
| `137205922` p1 alt | CXX | 610.1259 | 11.2317 | 10.9240 | 5.1634 | TEC 610.0834/11.1956/10.9259/5.1604 — **≤0.32 %** |
| | IH | 608.9335 | 10.0680 | 9.7603 | 4.3696 | in‑house 609.2385/9.8896/9.4212/4.2405 — 0.05–3.6 % (CXX clearly closer) |
| `137205922` p2 med / alt | CXX ≡ IH | 32.6689 / 57.4399 | 4.8743 / −21.1841 | 0 / 0 | 0 / 0 | **clause has no effect** — p2 diffs sit in the fit/tie-break class |
| `427240420` p1 med | CXX vs IH | all 0 (degenerate anchor path) | | | | selection geometry **consistent** (CXX picks sechigh 0.64578 inside the +P copy; TEC 0.68638, in‑house 0.53224) but magnitudes unsigned — *inconclusive* |

**Verified carriers: `137205922 p1` (both pages) and `219777401 p1` med.**  Each engine’s published output is reproduced by — and only by — its own clause semantics; the clause is the carrier of **17 of the 179 non-gate residual cells**.

**Disposition (SME, same class as the gate).** Option (i): adopt the
C++‑actual two‑copy exclusion in the in‑house engine (small localized change
to the four band masks) → re‑run the batch; `137205922` p1 and `219777401`
p1 close to full parity (23 → 25/50; the verified 17 cells), and
`427240420` med would close together with the gate re‑disposition;
`137205922` p2 stays residual (ruled out of this class, Evidence B).  Option (ii): keep the intended
three‑copy semantics (as today) and annotate these cells "clause‑class
residual — see report", consistent with the *not‑ported* gate disposition.

---

## 7. Recommendation

* **Standard single‑dip SPOC systems:** in‑house modshift stats are at parity
  with TEC (23/50 exact; the previously worst row `198281011` is < 0.5 %; the
  DMM class is fixed; the `427240420` flag‑ship residual is root‑caused and
  fixed). The engine is ready to replace TEC for the modshift page and its 15
  statistics on this population.
* **C++ stale‑state OE rows (`289451806`, `298290403`, `389765689`,
  `63126950 p3`):** the in‑house values are the well‑posed ones and the TEC
  stale‑state values are a documented defect (§5.3, §6.2, §6.4). Recommend
  annotating these specific cells on the SME page as "TEC zero‑class edge
  (stale state — see report)" rather than treating them as in‑house mismatches;
  per AGENTS.md, **not ported**. (The former TAT members of this list,
  `427240420` and `286380389`, are in parity after the 2026‑11‑02 fix —
  §5.2(a).)
* **EB‑like / multi‑dip cluster (§6.1, ~10 rows):** the *verdict* agrees on
  all of them (Pri, DMM, feature existence); the residuals are label swaps of
  comparable (often sub‑FA1) sec/ter/pos features on 12/13 rows (magnitudes
  identical on several), plus — on `427240420` — **the DO_SHIFT bookkeeping
  gap, now decomposed**: the in‑house `midti`‑anchor rule and the
  full‑precision stats‑stage constants were deviations from what the C++ tool
  actually consumed (the chain passes period/epoch at 6 decimals, and C++
  compacts the anchor index after outlier rejection). Both are fixed in‑house
  (2026‑11‑02); `427240420` Pri moved 1386.66 → 953.81 (alt) / 1136.42 →
  784.04 (med) vs TEC 927.09/772.73, with the remainder inside the *reported*
  gate class ([`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](../tec_issues/tec_modshift_gate_bug.md)); its TAT zero‑side cells are in
  parity and the OE cells on the other §6.2 rows are the documented stale‑state
  class. Because the fits already agree and the seed is shared +
  proven (§6.4), the remaining parity calls here are: (a) the
  **`sec/ter/pos` tie‑break policy** (stated ordering of comparable features)
  — an SME decision, not "following TEC convention"; (b) a possible
  **re‑disposition of the gate class** if exact parity on those cells is
  wanted; (c) the **secondary‑band `+period` clause** (reported
  candidate TEC defect, §6.5) — adopt the C++‑actual exclusion for
  parity or annotate as documented divergence. In the meantime,
  annotate these rows "engine‑differences pending" (gate, clause,
  and tie‑break class separately; §6.1/§6.5).
* **Gate policy:** decide explicitly whether the in‑house page should *also*
  withhold stats for `efflux=0` / `at_valid=0` rows (TEC does; §6.3). Current
  default: report + annotate.

**Suggested next steps (ordered):**
1. ~~Re‑derive in‑house DMM on the C++ `main` event geometry~~ — **DONE**: the
   DMM gap was the in‑house `abs()` per‑event sign deviation, fixed in
   `inhouse/modshift_page._dmm` (25 → 2 diffs; §5.1).
2. ~~Triage the EB‑like rows in §6.1~~ — **DONE** (2026‑11‑01): all 13 rows
   classified — label–swap vs stats‑from‑the‑same‑fit vs one‑sided gating
   (§6.1 table). ~~Quantify the `427240420` DO_SHIFT stats‑input gap~~ —
   **RESOLVED** (2026‑11‑01): the gap was not the flux inputs (they agree to
   ≤5e‑7) but the `midti` anchor bookkeeping + the 6‑decimal stats‑stage
   constants the chain passed the C++ tool; both fixed in‑house, and the
   residual sits inside the *reported* gate class (§6.1). Remaining items are
   the **SME decisions**: (a) a declared sec/ter/pos tie‑break policy (stated
   ordering of comparable features), TEC + in‑house jointly; (b) whether to
   re–disposition the reported gate class; (c) the reported secondary‑band
   `+period` clause (port the C++‑actual exclusion or keep the intended
   three‑copy semantics) — §6.5; per‑row evidence in
   `comparison/sme50_residual_rootcause.csv`, §6.1 and §6.5. The §6.5
   A/B replay is complete ([`tests/agent/probes/secband_clause_ab_sweep.py`](../../../tests/agent/probes/secband_clause_ab_sweep.py),
   Evidence B of §6.5): the clause is verified as carrier of 17 of the
   179 non-gate residual cells (137205922 p1, 219777401 p1); the
   candidate-defect report is
   [`inhouse/docs/tec_issues/tec_modshift_secplus_clause_bug.md`](../tec_issues/tec_modshift_secplus_clause_bug.md).
3. Finalize the annotations for the C++ stale‑state cells (§7 bullet 2), the
   gate policy (§6.3), and the clause‑class cells (§6.5) with the SMEs.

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
./.venv/bin/python inhouse/inhouse_page_wrapper.py \
  --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
  --workdir /tmp/opencode/sme_batch/workdir \
  --cache-dir /tmp/opencode/sme_batch/cache \
  --nproc 8 --retries 3 --timeout-s 3600

# tables + comparison
./.venv/bin/python inhouse/batch_stats_csv.py \
  --workdir runs/analysis/tec_chain_sme50_20261029/inhouse --cache <shared MAST product cache> \
  -o runs/analysis/tec_chain_sme50_20261029/comparison/inhouse_50_stats.csv
./.venv/bin/python inhouse/tec_stats_table.py \
  --tec-workdir runs/analysis/tec_chain_sme50_20261029/tec \
  --csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
  --out runs/analysis/tec_chain_sme50_20261029/comparison/tec_stats_50.csv
./.venv/bin/python tests/agent/parity/compare_inhouse_tec_stats.py \
  --inhouse /tmp/opencode/sme_batch/inhouse_50_stats.csv \
  --tec /tmp/opencode/sme_batch/tec_stats_50.csv
```

Diagnostics kept in‑repo: [`tests/agent/probes/fit_basin_diff.py`](../../../tests/agent/probes/fit_basin_diff.py) (chain‑vs‑in‑house
minimizer comparison), [`tests/agent/probes/branch_flux_diff.py`](../../../tests/agent/probes/branch_flux_diff.py) (flux/array
comparison), [`tests/agent/sme50/sme50_row_metadata.py`](../../../tests/agent/sme50/sme50_row_metadata.py) (per‑row target context),
[`tests/agent/sme50/sme50_dmm_geometry_probe.py`](../../../tests/agent/sme50/sme50_dmm_geometry_probe.py) (C++‑exact DMM reproduction +
per‑row attribution), [`tests/agent/sme50/sme50_residual_rootcause.py`](../../../tests/agent/sme50/sme50_residual_rootcause.py)
(dip‑structure classification of the residual rows),
[`inhouse/docs/iterations/reproduce_evidence.md`](reproduce_evidence.md) (§9 gate policy, §10 diagnosis and fix,
§11 DMM sign fix + TAT/OE stale‑state evidence), [`CHANGELOG.md`](../../../CHANGELOG.md).
The instrumented C++ build used for the stale‑state evidence lives in
`/tmp/opencode/dbg/` (`ms.cpp` + `ms_dbg`; compile `g++ -std=c++11 -O2
-include cmath ms.cpp`) — prints only, no engine changes.
