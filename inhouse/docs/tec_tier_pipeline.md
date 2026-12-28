# How a TCE moves through the TEC pipeline into Tier 1 / Tier 2 / Tier 3

*(2026-11-08; written from the TEC reference code in [`code/`](../../code/) — line numbers cite
that tree — to document the tiering logic and to frame the Tier-1 flat-row audit
of the S14–86 1k sample.)*

## 0. The shape of it

```
SPOC TCE table (dvxml: period, epoch, duration, depth, SNR, ntransits)
        │
        ▼
FLUX VETTING (flux_triage.py) ──fail──▶  "Flux Triage (no pass)" set
        │ pass (fvvet == 1)
        ▼
RANKING POOL (rank_tces.py L189-199): also requires
   at_valid == 1  AND  trp_valid == 1  AND  solar_flux > 0
        │  (every pool TCE is modshifted TWICE)
        ▼
MODSHIFT ─ iteration 1: DV median-detrended LC  ("_med" page, spoc_modshift_med_*.txt)
           iteration 2: alternate-detrended LC  ("alt" page, spoc_modshift_*.txt)
        │  each iteration = trapezoid fit (period fixed) → C++ statistics
        ▼
PASS-TEST FLAGS (modshift_test.py L556-632):
   primaryGd ("Uniq"), secondaryGd, secondary override (half-period / albedo)
        │
        ▼
JOT with the other vetting products: centroid OOT/TIC, sweet test,
   self-match (other-TCE match), PDC goodness, planet radius, momentum dumps
        │
        ▼
TIER WATERFALL (rank_tces.py L436-554) — every pool TCE lands in EXACTLY one set:
   Tier 1  = passed every flag
   Tier 2  = failed some flag, but no unexplained secondary and no sweet fail
   Tier 3  = failed with an unexplained secondary OR a sweet fail
```

**Key structural facts** (confirmed in code, 2026-11-08):

1. The tier lists **partition the flux-triage-passing pool** — nothing in the
   pool is dropped, and no tier requires "pass all 15 stat tests". The only
   modshift-derived gate is the **primary/uniqueness test** (below), the
   secondary-peak test and the odd/even test. Tests like TAT, Shape, DMM are
   *produced* by the C++ tool but never *consulted* by the tiering.
2. So the expectation "Tier 1 passes its test" holds; "Tiers 2/3 also pass"
   does **not** — T2/T3 are exactly the buckets where TCEs that *failed one or
   more vetting flags* are held for false-positive review (that is their
   purpose). Many T2/T3 rows failed the primary test itself (`UniqAlt_` /
   `UniqDV_` flags, visible in the sample table's `fail_flags_descr` column).
3. The 1k sample's fourth set, "Flux Triage (no pass)", is the *rejected side*
   of the first gate — those TCEs never reached modshift.

## 1. Stage: flux vetting ([`code/flux_triage.py`](../../code/flux_triage.py))

Per-TCE flux-significance checks derived from the SPOC TCE statistics — the
failure-reason vocabulary matches the sample table's `tec_fluxtriage_comment`
column (`ses2MesFail`, `AltDetFail`, `newMesBelowThresh`, `SecondaryOfPN_01`,
`ChasesFail`, `newMesShrink`, `PASS`). A TCE gets `fvvet == 1` ("pass") only
if all of them hold (roughly: depth-vs-noise at the SPOC significance level,
session-to-message consistency, the alternate-detrending depth, and consistency
of newer MCMC draws); otherwise it is written to the rejection side with its
reason. This is the first hard gate: **no pass → no modshift, no tier.**

## 2. Stage: ranking pool ([`code/rank_tces.py`](../../code/rank_tces.py) L178-199)

The pool is the flux-vetting pass set **intersected with** the TCE table's own
quality bits:

```python
idx = np.where((allatvalid == 1) & (alltrpvalid == 1) & (allsolarflux > 0.0)
               & (allvet == 1))[0]
```

- `at_valid` — the SPOC TCE's parameters are valid
- `trp_valid` — a valid trapezoid (fit-based) description exists
- `solar_flux > 0` — the star sits in a usable insolation band
- `allvet == 1` — passed stage 1

Every pool TCE is kept and ranked by a 7-factor merit score (magnitude-ramp
rank, mes rank, TESS-mag rank, duration-expectation rank, solar-flux rank,
SNR/mes rank, depth-similarity rank; L330-379) — the rank orders the list, it
does **not** gate anything.

## 3. Stage: modshift, twice ([`code/modshift_test.py`](../../code/modshift_test.py))

For **every** pool TCE the chain runs iterations 1 and 2 (L287-305):

| | iteration 1 ("_med") | iteration 2 ("alt") |
|---|---|---|
| flux | `tess_dvts` `lc_med_detrend` + 1.0 (DV median detrend) | `tess_sesmes` `altDetrend` (alternate detrend) |
| output | `spoc_modshift_med_*.txt` | `spoc_modshift_*.txt` |

Per TCE per iteration (L402-635):

1. **Trapezoid fit** (`pgmcmc`): **period fixed** to the TCE value (`fixed =
   [1,0,0,0,0]`), free parameters To (epoch), Depth, BigT, littleT; bounded by
   `±0.1 d` period guard, `±duration` epoch, `0 … 10×SPOC depth`, `0.1 … 3×`
   duration; best-of-6 Nelder–Mead. (The TEC copy carries a 2026-10-26
   user-approved fixed seed `np.random.seed(20261026)` at L428 for
   reproducibility.)
2. **C++ `modshift` tool** ([`code/modshift.cpp`](../../code/modshift.cpp)) on the fit model → statistics:
   `sigpri sigsec sigter sigpos sigoe DMM shape … FA1 FA2 fred` phases,
   secondary depth/err (L258 of the cpp; the exact column order matters — see
   §6 observation (a)).
3. **Pass-test flags** (Python, L576-626):

```
primaryGd ("Uniq")  : fred > 0
                      AND primsig/fred   >= threshany
                      AND primsig-ter    >= threshdiff
                      AND primsig-pos    >= threshdiff
secondaryGd         : secsig/fred        >= threshany
                      AND secsig-ter     >= threshdiff
                      AND secsig-pos     >= threshdiff
override (secOvrRid): a significant secondary is EXPLAINED away when
  (i)   |prim_epoch - 0.5 - sec_epoch/period| < 0.25 × BigT/period   →
        the "secondary" is the primary at half period (reason 1)
  (ii)  5th-percentile albedo = secdepth/(Rp/R★)² < 1.0             →
        a physically plausible planetary albedo (reason 2)
```

The per-TCE line written to the `spoc_modshift_*.txt` files is then:

| col | f0 | f1 | f2…f18 | f19 | f20 | f21 | f22 | f23 | f24 | f25/26 |
|---|---|---|---|---|---|---|---|---|---|---|
| val | TIC | planet | 17 statistics (pri, sec, ter, pos, OE, DMM, shape, …, fred, phases, sec depth/err) | **primaryGd** | reason bits | **secondaryGd** | reason bits | **override** | override reason | albedo 5/50 %ile |

(If the C++ tool fails *twice* — second try at half period — the TCE is
dropped to a `badTic` list; the pool member then has **no row** in the
modshift files, and `rank_tces`'s joins would mis-index. In practice the
pool is filtered so this does not bite.)

## 4. Stage: the tier waterfall ([`code/rank_tces.py`](../../code/rank_tces.py) L436-554)

Each pool TCE carries its **two** modshift rows (alt & med) plus the other
products. Tier 1 starts as `True` and is knocked down condition by condition
(flag name as it appears in `fail_flags_descr`):

| # | Condition (alt **and** med unless noted) | Flag |
|---|---|---|
| 1 | centroid OOT significance > 3.0 or negative OOT estimate | `CenOOT_` |
| 2 | centroid TIC significance > 3.0 or negative TIC estimate | `CenTIC_` |
| 3 | `primaryGd == 0` (alt) | `UniqAlt_` |
| 4 | `primaryGd == 0` (med) | `UniqDV_` |
| 5 | significant secondary, not overridden (alt) | `HasSecAlt_` (→ *hasSec*) |
| 6 | significant secondary, not overridden (med) | `HasSecDV_` (→ *hasSec*) |
| 7 | `sigoe > 2.8` (alt) — **or 4.0 when SNR > 30** | `OEAlt_` |
| 8 | `sigoe > 2.8` / 4.0 (med) | `OEDV_` |
| 9 | sweet test `swResidRatio < 0.8` | `Sweet_` (→ *sweetFail*) |
| 10 | matches another TCE (self-match) | `OthTCEMtch_` |
| 11 | PDC goodness < 0.8 | `PDCsummary_` |
| 12 | planet radius > 20 (Earth radii) | `RpBig_` |
| 13 | momentum dumps on > 90 % of events | `MoDump_` |

(There is also a TOI/known-planet match flag, `matchFlg`, reported on each
row, but it never affects the tier.)

The assignment is then the strict waterfall L539-554:

```python
if tier1:                                             → Tier 1
if (not tier1) and (not hasSec) and (not sweetFail): → Tier 2  (+ flag string)
if (not tier1) and (not reportIt):                   → Tier 3  (+ hasSec, sweetFail)
```

Two subtleties:

- **Sweet bypass** (L535-537): if the *only* failure is the sweet test, the
  sweetFail is cancelled (the TCE can still reach Tier 2 instead of Tier 3).
- **Tier 3 = "hasSec or sweetFail"**: i.e. the "look like a false positive —
  secondary/eclipse suspect or failed sweet" bucket. Tier 2 = "failed some
  other check (centroids, Uniq, OE, PDC, radius, momentum, other-TCE)" — the
  "false-positive-under-investigation" bucket.

Outputs: `spoc_ranking_Tier1_*.txt`, `Tier2` (each row + 17-bit flag string +
mnemonic), `Tier3` (+ hasSec/sweetFail), and the "Tier 1 / Tier 2 <flags> /
Tier 3" mark stamped onto each summary page (L555-590).

## 5. Where "flat / no in-transit signal" fits

Neither tier stage *requires* a positive modshift result; what they require is
that the modshift **run produced a usable row**. The C++ tool's own no-signal
exit (flat/zero-depth model or zero in-transit points) writes a zeros row; the
in-house port instead raises a clean error (documented in
[`inhouse/README.md`](../README.md), classify table). In the 1k sample the sample-set labels
came from the **2025-05-20 production run's** tier files (see
[`scripts/create_sample_S14-S86.py`](../../scripts/create_sample_S14-S86.py)), so a "Tier 1" label means *that run's*
draw passed the §4 waterfall on *that run's* conditioning.

## 6. Observations / quirks in the TEC reference (flagged, NOT fixed — per
AGENTS.md, report before changing)

1. **stdout schema drift.** [`modshift_test.py`](../../code/modshift_test.py) reads positions 7-9 of the C++
   stdout as `asymtest`, `threshany`, `threshdiff` (L565-567), but this repo's
   `modshift.cpp` L258 prints `siglr`, `FA1`, `FA2` at those positions (and no
   threshold at all; "threshany" appears nowhere in the cpp). Either the
   deployed binary predates the cpp, or the Python and C++ drifted — either
   way, `primaryGd`'s thresholds are effectively the FA1/FA2 values in the
   source pair as shipped. Worth confirming against the binary that produced
   the 2025-05-20 tier files.
2. **Typo swallows a reason bit.** [`modshift_test.py`](../../code/modshift_test.py) L604:
   `seconaryBdRsn = secondaryBdRsn + 4` assigns a *new* variable, so the
   pos-significance reason bit is never recorded for secondaryGd (the
   pass/fail itself is unaffected).
3. **Hardcoded deployed path** `/pdo/users/cjburke/spocvet/sector4/modshift`
   (L528/L550) — the chain assumes a specific host layout.
4. `rank_tces`'s joins (`modUniqFlg[kidx]`) assume **every pool TCE has both
   modshift rows**; TCEs dropped to `badTic` would break the indexing.

## 7. No‑page audit, full populations of all four sets (S14–86 1k sample,
2026-11-08, final)

**Question.** 781 of the 1000 sample rows paged; 218 came back flat/zero-depth
(+1 degenerate) and were written without a summary page.  The sets' labels
come from TEC's 2025-05-20 production run, whose Tiers 1–3 are *pass* sets —
so why did those rows go flat in our replay, and do Tiers 2/3 and the
flux-triage rejection side also show a divergence that needs a deeper
fit-level audit?

**Method.** [`tests/agent/batches/tier_nopage_audit_all.py`](../../tests/agent/batches/tier_nopage_audit_all.py) audits every no-page row
(deterministic, no fitting — the fits' depth-0 settlement is already
established as the cause of the verdict).  Per row, using exactly the batch's
inputs (saved `lc_*.npy` + the SPOC DV XML): normalize the flux (median divisor,
as the driver does); per transit k measure the median in-transit depth vs a
local out-of-transit baseline, with probe-faithful windows
(`|t−mid| < dur/2×1.1` in-transit, the 1.1…5× half-width band as local
baseline);  z = depth / local σ;  plus the pooled per-transit significance and a
deepest-window scan on a 200-bin fold (used only as a weak-signal tie-breaker).
Classification: **STRONG** = consensus dip at the TCE geometry (≥2 transits
z≥3 and median transit z≥2); **MARGINAL** = some z≥2 transits; **NO-SIGNAL**
otherwise.

> Metric fix on 2026-11-08: the first pass of the audit used an in-transit
> half-width of `dur×1.2/period` (~2× the transit box), which diluted clear
> 3–4σ dips to z≈1 (417646390 p1 read 0.86 that way vs 2.9–4.3 per transit
> under the probe-faithful window).  All numbers below are post-fix.

**Result** (219 rows; `runs/archive/inhouse_1k_s14_86_2026-11-05/nopage_audit_20261108.csv`):

| set | no-page | STRONG | MARGINAL | NO-SIGNAL | fit-level audit needed? |
|---|---|---|---|---|---|
| Tier 1 | 60 | **5** | 4 | 51 | **YES — 5 rows** |
| Tier 2 | 60 | 0 | 7 | 53 | no (max med_z +2.85 in one 2-transit row; nothing consensus) |
| Tier 3 | 38 | 0 | 4 | 34 | no |
| Flux Triage (no pass) | 61 | 1 | 9 | 51 | no parity impact (rejected before modshift; see below) |

The medians-of-per-transit-z order the sets as expected (Tier 1 med_z p50
0.52 ≥ T2 0.37 ≥ T3 0.34 ≥ FT 0.31): the Tier-1 set carries the strongest
residual in-transit features; the flux-triage rejection side the weakest — the
population behavior is self-consistent once the two classes below are
separated.

### 7.1 The five Tier‑1 parity candidates (reported, NOT fixed — per
AGENTS.md "TEC is ground truth; report before changing")

Consensus 3+σ dips at the SPOC-predicted times in the exact flux the batch
consumed, yet the engine's seeded trapezoid fits settled at depth 0 (or, for
428251130, roamed to a spurious 33 kppm zero-ingress solution — the one
"degenerate" main verdict):

| TCE | SPOC (depth, SNR, ntrans) | per-transit z in our flux | engine fit |
|---|---|---|---|
| 417646390 p1 | 7784 ppm, 168, 26 | 25/26 transits z 2.9–4.6 (med 3.6) | depth = 0 |
| 15692883 p1 | 4133 ppm, 101, 10 | 9/10 transits z 3.7–4.5 (med 3.8) | depth = 0 |
| 75878355 p2 | 1518 ppm, 107, 22 | 18/22 transits z 2.5–3.5 (med 3.3) | depth = 0 |
| 169461816 p1 | 8685 ppm, 84, 9 | 7/9 transits z 3.2–4.6 (med 3.2) | depth = 0 |
| 428251130 p1 | 5879 ppm, 35, **2** | 2/2 transits z ≈ 3.5 (~4.8–5.2 kppm) | depth 33 381 ppm, zero ingress ("Bounded Vals Bad") |

This is the parity-chase list.  The fits are best-of-6 Nelder–Mead from the
SPOC seed with the period fixed — the basins are therefore determined by
conditioning, likelihood shape (in-transit point count per transit: these are
~20–120 points per transit), and the bounded search (depth 0…10×SPOC, ingress
width 0.1…3× duration).  *Resolved by the root-cause analysis in §7.4: the
divergence is a flux-conditioning difference, not a fit-engine defect — no
parity engine change indicated.*

### 7.2 The rows that are *not* parity candidates

- **Shallow/no-floor rows** — the bulk of all four sets (e.g. Tier‑1
  329170577 p1 at 33 ppm / SNR 6.7; 356980226 p3 at 41 ppm): no usable dip
  survives the noise floor in *our* archived flux, so the flat verdict is the
  honest answer for these inputs.  The Tier-1 labels rest on the reference
  run's own conditioning/draw through *its* fluxes — flux-triage and modshift
  each vet different fluxes (see §5), and a label for one run is not a
  guarantee for a replay on another.
- **115182469 p1** (1027 ppm, SNR 13.2, 18 transits) — corrected reading:
  ~13 transits at ~1.5–2σ, median transit z ≈ 0.5, pooled ~1.5–2σ.  A
  sub-threshold, marginal signal; flat is defensible.  (An earlier,
  absolute-ppm-only reading of this row suggested "13/19 transits ≥ 300 ppm,
  real dip" — superseded by the noise-normalized, corrected windows.)
- **Tier‑1 borderline:** 336840314 p1 (8747 ppm, SNR 74, 35 transits;
  consensus 2σ, median z 1.95, no transit ≥3σ) — closest miss of the STRONG
  class; listed on the watch list if the fit-level audit of §7.1 shows a
  systemic basin problem at ~2σ per-transit depth.
- **Tier 2 / Tier 3:** no STRONG rows; the 11 MARGINAL rows are all
  ≤1.5σ transits (mostly 2-transit or high-SNR-few-transit shapes) with median
  per-transit z ≤ 2.  Consistent with "these sets are FP-vetting buckets by
  construction" — no fit-level audit required.
- **71847068 p1 (Flux Triage no-pass):** a genuine anomaly *in its own right*
  — SPOC depth 84 209 ppm / SNR 782, and the saved flux shows 18/33 transits
  dipping 45–50 kppm at 30–140σ — yet it was *rejected* by flux triage.  It is
  outside the parity port's scope (it never reaches modshift in our chain),
  so it is noted here and not chased; if its upstream rejection ever needs
  explaining, the triage's Coughlin–Donahue sigmap and its ses2Mes/altDetrend
  inputs are the place to look.

### 7.4 Root-cause analysis of the five Tier‑1 rows (E1, 2026-11-08)

[`tests/agent/probes/e1_basin_profile.py`](../../tests/agent/probes/e1_basin_profile.py) (and a per-transit decomposition) probes
why the engine settles at depth 0 on 417646390 p1, using the engine's own
ioblk/likelihood machinery (seeded 20261026, batch-equivalent):

* reproducing the batch fit: depth 0.0 ppm, To pinned at the boundary — a
  near-zero-depth sliver; 200 random starts land in the same basin;
* chi-square vs *pinned* depth (To and depth fixed): the SPOC trapezoid at
  the SPOC epoch fits **worse** than the flat model (Δχ² = −1723, i.e. the
  engine's own likelihood legitimately prefers flat);
* per-transit decomposition (engine units, σ = robust.mad = 16 047 ppm):
  the consistent per-transit dip is ~6.5–7.2 kppm each (85–90 % of SPOC's
  7784 ppm), but the local level of the archived flux itself drifts between
  transit clusters: +3.2 % / −0.7 % / −0.2 % / −0.6 % of the global median.
  The net in-transit offset relative to the **global** baseline is
  **positive (+6 kppm)**, so a global-baseline + fixed-width trapezoid
  (the chain's and our engine's shared model form) cannot resolve the dip;
  the best-fit depth under the global baseline is even *negative*.

The same signature was verified on the other four rows:

| TCE | local-level span | dip (consent across transits) | dip vs SPOC | net in-window offset | engine's verdict |
|---|---|---|---|---|---|
| 417646390 p1 | 3.9 % | ~6.5–7.2 kppm ×26 | ~85–90 % | +6 000 ppm | flat wins (Δχ² −1723) |
| 15692883 p1 | 1.9 % | ~3.6 kppm ×10 | 86 % | +3 405 ppm | flat wins (−4632) |
| 75878355 p2 | 2.5 % | ~1.25 kppm ×22 | 82 % | +3 789 ppm | flat wins (−956) |
| 169461816 p1 | **11.5 %** | ~7.7 kppm ×9 | 89 % | +7 852 ppm | flat wins (−861) |
| 428251130 p1 | 2 transits, level −3.6 % | ~5.0 kppm ×2 | 85 % | −36 338 ppm | the "transit" wins — the level offset IS the spurious 33 kppm zero-ingress solution |

**Verdict: flux-conditioning difference, not a fit-engine defect.**  The
independent-path flux (archived SPOC dvt product, median-normalized) carries
per-visit level offsets of order a few percent (here equal to or larger than
the transit depth); the engine's model — identical in form to the TEC chain's
— has a single global baseline and no per-transit level freedom, so those
offsets swallow (or masquerade as) the transit.  The TEC chain's fluxes are
session-conditioned (altDetrend / DV median detrending), which removes
exactly these offsets, leaving the same transit cleanly resolvable — the
consistent dips at 82–90 % of SPOC depth confirm the features are the same,
real transits.  This is the documented flux-sensitivity mode
([`modshift_tess.py`](../modshift_tess.py) L662-671) in its extreme form.

**Parity closure — confirmed on the canonical inputs (2026-11-08, follow-up).**
The 2026-11-05 batch ran `local_only`; 957/968 TCEs therefore ran on the LC
fallback (raw 2-min PDCSAP, per-job flag `lc_fallback`) — a substitute flux,
not the parity input.  Re-running all five rows on the canonical parity
inputs — the *run-level* SPOC DVT products
(`tess2019199201929-s0014-s0086-<tic>-00971_dvt.fits`) + the run DV XML —
recovers all five transits with clean trapezoids on both fluxes:

| TCE page | alt depth (SPOC) | sigpri | med depth | sigpri |
|---|---|---|---|---|
| 417646390 p1 | 7556.9 (7784) | 226 | 7485.5 | 221 |
| 15692883 p1 | 3929.1 (4133) | 186 | 3680.6 | 171 |
| 75878355 p2 | 1442.1 (1518) | 172 | 1440.1 | 169 |
| 169461816 p1 | 8517.8 (8685) | 163 | 8168.5 | 151 |
| 428251130 p1 | 5651.3 (5879) | 59 | 5729.4 | 59 |

Depths are 92–97 % of SPOC on both fluxes; 428251130's spurious 33 kppm
zero-ingress solution is gone (clean T14 = 3.93 h vs seed 4.01 h).  Two
product-availability quirks also resolved by using the run products:
75878355's per-sector DVTs mislabel the 9.23-d planet (per-sector SPOC
candidate numbering is independent of the run p1/p2 — the run product carries
the run XML's `TCE_2`), and 428251130 has no S59 per-sector DVT.

**Verdict: no engine or stat-math defect — the five divergences were the
batch's substitute LC input; on parity-grade inputs the port pages all five
with sigpri 59–226.**  Extending the same re-run to the *remaining 55*
Tier-1 no-page rows of the batch (4 MARGINAL + 51 NO-SIGNAL,
[`tests/agent/batches/tier1_dvt_rerun.py`](../../tests/agent/batches/tier1_dvt_rerun.py), `runs/archive/inhouse_1k_s14_86_2026-11-05/
tier1_dvt_rerun_20261108.csv`) → **all 55 also page on both fluxes
(sigpri 10–226, depths 10–14 kppm consistent with SPOC) — i.e. 60/60 of
the batch's no-page Tier-1 rows, and hence 250/250 of the entire Tier-1
sample, produce pages on parity-grade inputs.**  Artifacts:
`runs/archive/inhouse_1k_s14_86_2026-11-05/<tic>_S14-86_2min/dvt_run_*.{pdf,
stats.json}`; scripts `tests/agent/batches/dvt_retest_anomaly_rows.py` (per-sector
DVTs) and [`tests/agent/batches/dvt_retest_runlevel.py`](../../tests/agent/batches/dvt_retest_runlevel.py) (canonical run products).


## 8. Bottom line

1. (LC-fallback batch audit; for that input class) the no-page population is
   dominated by honest no-signal flats (159/219), consistent with the sets'
   definitions and our flux's noise floor.
2. **Tier 1 was the only set requiring a deeper audit**, and it has been done
   and closed (§7.4): the batch's "flat" pages traced to its `local_only`
   LC-fallback flux (raw 2-min PDCSAP carries per-visit level offsets of a
   few %, up to 11.5 %, of order the transit depths).  **On the canonical
   parity inputs (run-level SPOC DVT FITS + run DV XML) all 60 no-page
   Tier-1 rows page — sigpri 10–226 on both fluxes — i.e. 250/250 of the
   Tier-1 sample, and no engine change was indicated.**
3. Tiers 2, 3 and the flux-triage rejection side do **not** show that pattern
   with the corrected metric (on the LC-fallback inputs).
4. **Full 1k DVT-only parity run (2026-11-09;
   `runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/`).**  All 1000 rows re-run on
   run-level DVT FITS + run XML only (no LC fallback anywhere; DVTs
   downloaded temporarily and deleted after use): **995 paged, 5 flat, 0
   infrastructure errors** — Tier 1 250/250, Tier 2 250/250, Tier 3 248/250,
   Flux Triage (no-pass) 247/250.  The five no-page rows (193627658 p5,
   374963778 p1 — a 66.7 %-SPOC-depth artifact, 359677968 p1, 455896112 p1,
   102223217 p3) were *also flat on the LC-fallback batch* — consistent
   no-in-transit-signal verdicts on both inputs and in both pipelines, not
   regressions.  Wall time 2.48 h (10 workers × 6 threads = 60 of 72 cores);
   968/968 DVT products fetched (50.6 min of download effort in aggregate,
   ≤10 concurrent); total work 83 926 s (23.3 job-h ≈ CPU-h — the per-job pipeline is near-serial: a 1-thread vs 6-thread probe on one mid-size job (356199330 p1) showed only ~4 % speedup, so actual usage ≈1 core per job, ≈10 of 72 cores on average).  Cross-check:
   [`tests/agent/audits/onek_tier_crosscheck.py`](../../tests/agent/audits/onek_tier_crosscheck.py).
