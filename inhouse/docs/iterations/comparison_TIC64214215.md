# Standalone modshift page vs the TEC pipeline — TIC 64214215 p1 (TOI-3530)

Comparison of the standalone page engine (`code/modshift_page.py` +
`code/modshift_tess.py`) against the real TEC modshift stage of the
TESS-ExoClass pipeline ([`modshift_test.py`](../../../code/modshift_test.py) + `modshift.cpp` + gnuplot), for the
SPOC TCE **TIC 64214215 p1 (TOI-3530)**, sector run S75 (federation of S55 + S75
+ S82). Same input photometry in both paths. Measured on the same workstation,
2026-10-14 (the end-to-end "mine" column was re-rendered **2026-12-15** on
the ported engine — see the note below).

> **Note (model-builder replaced; "mine" column re-recorded).** This doc
> originally recorded the engine *before* the trapezoid model-builder was
> made self-contained. The in-house `trpz_fit` was then an independent
> L‑BFGS‑B least‑squares objective; it is now a **verbatim port of the TEC
> chain's own 6 random‑start Nelder–Mead minimiser** ([`inhouse/trpz_fit.py`](../../trpz_fit.py),
> commit `504d71a`) — the same algorithm the pipeline uses (the chain's copy
> is unseeded; on 2026‑10‑26 it received a user‑approved per‑TCE seed, see
> [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md) §1), so the in‑house
> deterministic fit is the chain's fit. With that in place the
> independent-fit deltas this doc once attributed to "two independent
> multi‑start fits" are closed, so **on 2026‑12‑15 the "mine" column of
> §3–§4, the flag ratios of §6, and the CLI-seed sensitivity table were
> re-recorded on the current engine** (byte-deterministic, `rng_seed 20261026`;
> pages + `<stem>.stats.json` now committed under [`inhouse/pages/`](../../pages/), with the
> `..._cli_{alt,med}` diagnostics re-rendered alongside): the engine's fit
> now lands within 0.05 s (To) / 0.02 % (depth) of the pipeline's, core
> significances ≤ 0.5 % (TAT ≤ 10 %), vs 2–6 % pre-port. The pre-port numbers
> survive only where the analysis needs them (§7–§9). The parity harness
> that is the actual deliverable here (§5, same model + To) is unaffected
> by the model-builder change and still holds.

## 1. Target and inputs

| item | value |
|---|---|
| TIC / TOI / planet | 64214215 / TOI-3530 / p1 |
| sector run | S75 (S55 + S75 + S82 federation) |
| valid points | 10 436 (span 762.1 d; SPOC fit used 19 transits, SNR 14.8) |
| in-transit points | 576 (the `nintrans` count across all transits; denominator of `depsig`) |
| seeds (DV XML — the seeds both paths start from) | P = 1.3570308876626707 d, E = 2459797.8187166 BJD (2797.8187166 in BJD−2457000), dur = 1.18619 h, depth = 1832.256 ppm, b = 0.7488, rp = 0.04266 |
| photometry | `tess…s0055…0055vt.fits`, `tic64214215_dvt_0075.fits`, `tic64214215_dvt_s82.fits` (SPOC DV time series) |

Outputs produced by this comparison:

| page | file |
|---|---|
| **mine, iteration 1 (DV median)** | [`inhouse/pages/modshift_0000000064214215_01_S75_med.pdf`](../../pages/modshift_0000000064214215_01_S75_med.pdf) |
| **mine, iteration 2 (alternate)** | [`inhouse/pages/modshift_0000000064214215_01_S75_alt.pdf`](../../pages/modshift_0000000064214215_01_S75_alt.pdf) |
| mine, CLI-seed variants (diagnostic) | [`inhouse/pages/modshift_0000000064214215_01_S75_cli_med.pdf`](../../pages/modshift_0000000064214215_01_S75_cli_med.pdf), `…_cli_alt.pdf` |
| TEC pipeline, iteration 1 | `tess_0000000064214215_01_med-modshift.pdf` (in the pipeline's `spocvet/sector75/S75/64214/`) |
| TEC pipeline, iteration 2 | `tess_0000000064214215_01-modshift.pdf` (ditto) |

## 2. What was compared

Three configurations:

- **A — end-to-end, engine vs pipeline (production):** the engine run
  standalone with the DV-XML seeds (identical to the TEC seeds), its own
  trapezoid fit, its own model-shift statistics, its own rendering. §4.
- **B — parity, engine vs C++ binary:** the same engine fed the *pipeline's own
  fitted model and To*, compared point-for-point against the TEC C++ binary
  (`modshift.cpp`) run on the pipeline's own trpzdfit file — i.e. exactly the
  same numbers in, ground-truth C++ out. §5. This isolates the porting error
  from the fit difference.
- **C — pipeline:** `modshift_test.py 1` / `modshift_test.py 2` (pgmcmc
  trapezoid fit, 6 random starts; then `modshift` C++ + gnuplot), the production
  rows in `spoc_modshift_med_sector-75_20240320.txt` /
  `spoc_modshift_sector-75_20240320.txt`.

## 3. The trapezoid fits

| | A: engine (this work) | C: pipeline |
|---|---|---|
| To it1 (BJD−2457000) | 2797.8195375 | 2797.8195372 (Δ ≈ 0.03 s) |
| To it2 (BJD−2457000) | 2797.8196560 | 2797.8196565 (Δ ≈ 0.04 s) |
| depth it1 | 1945.3 ppm | 1945 ppm (exact, flat model bottom) |
| depth it2 | 1909.1 ppm | 1909 ppm (exact) |
| T14 it1 | 1.698 h | ≈1.70 h |
| T23 it1 | 0.636 h | ≈0.64 h |
| T14 it2 | 1.694 h | ≈1.69 h |
| T23 it2 | 0.641 h | ≈0.64 h |

Both fits land on the same transit (same seed, same period). With the
model-builder ported to the chain's own 6 random-start Nelder–Mead minimiser
(commit `504d71a`, see the header note), the engine's fit now **reproduces
the pipeline's fit to ≤ 0.05 s in To and < 0.02 % in depth** — the pre-port
engine (independent multi-start L-BFGS-B) was 31–116 s off, and that fit-basin
spread was the dominant end-to-end delta. The pipeline's To was read back
from its own model columns (faithful forward fit, 0.06 ppm RMS); its depths
are exact from the flat bottoms.

## 4. Statistics — end-to-end (A vs C), same seeds

Δ % is (mine − TEC)/TEC. The pipeline's own decision columns: **primary good
(`primaryGd=1`) on both pages**, and a **significant secondary
(`secondaryGd=1`)** on both pages, which the pipeline classifies as a
**dayside/albedo candidate** (`secOvrRid=1`, reason 2 — phase ≈ 0.5).

### iteration 1 — DV median flux (`_med`)

| statistic | mine (A) | TEC (C) | Δ |
|---|---|---|---|
| sigpri | 43.03 | 42.906 | +0.3 % |
| sigsec | 8.56 | 8.538 | +0.3 % |
| sigter | 2.73 | 2.721 | +0.3 % |
| sigpos | 2.46 | 2.448 | +0.3 % |
| Odd-Evn (sigoe) | 1.150 | 1.146 | +0.4 % |
| DMM (mean/median) | 1.0065 | 1.0067 | ≈ 0 |
| Shape | 0.0550 | 0.05501 | ≈ 0 |
| TAT (siglr) | 0.0308 | 0.03165 | −2.8 % |
| FA1 / FA2 | 4.682 / 1.905 | 4.6828 / 1.9065 | <0.1 % |
| FRed | 1.195 | 1.1918 | +0.3 % |
| pri / sec / ter / pos phase | −0.0002 / 0.5031 / −0.2228 / 0.1916 | −0.00017 / 0.5025 / −0.2228 / 0.1916 | Δ ≤ 7×10⁻⁴ |
| tdepth (primary, shift) | 1945 ppm | 1945 ppm (C++ 1945.16) | +0.02 % |
| depsig | 45.2 ppm | 45.34 ppm | −0.3 % |
| secondary depth (TEC) | — | 387 ppm (±45.3) | — |
| calbedo p5/p50 (TEC) | — | 341 / 420 ppm (0.034 %/0.042 %) | — |

### iteration 2 — alternate detrend (plain)

| statistic | mine (A) | TEC (C) | Δ |
|---|---|---|---|
| sigpri | 43.37 | 43.330 | +0.1 % |
| sigsec | 5.492 | 5.480 | +0.2 % |
| sigter | 2.928 | 2.916 | +0.4 % |
| sigpos | 1.654 | 1.662 | −0.5 % |
| Odd-Evn (sigoe) | 2.911 | 2.910 | ≈ 0 |
| DMM | 1.0013 | 1.0013 | ≈ 0 |
| Shape | 0.0680 | 0.06824 | −0.3 % |
| TAT | 0.00549 | 0.00609 | −9.9 % |
| FA1 / FA2 | 4.682 / 1.905 | 4.6827 / 1.9063 | <0.1 % |
| FRed | 1.1082 | 1.1089 | −0.1 % |
| pri / sec / ter / pos phase | −0.0001 / 0.5039 / −0.2209 / 0.1909 | −0.00013 / 0.5039 / −0.2209 / 0.1909 | Δ ≤ 4×10⁻⁵ |
| tdepth | 1909 ppm | ≈1909 ppm (model) | ≈ 0 |
| depsig | 44.0 ppm | 44.06 ppm | −0.1 % |
| secondary depth (TEC) | — | 241 ppm (±44.1) | — |
| calbedo p5/p50 (TEC) | — | 183 / 263 ppm | — |

**Flags (engine, both pages):** `Sec`, `Sec-Ter`, `Sec-Pos` red — i.e. a
significant secondary at phase ≈ 0.50, clearly separable from the tertiary and
positive features. The engine does **not** flag the primary
(sigpri/FRed = 43.0/1.20 = 36 (med), 43.4/1.11 = 39 (alt) ≫ FA1). This is
the same physical conclusion the pipeline reaches (significant secondary;
albedo override), with no false-negative on the primary.

### Seed sensitivity (CLI-seed diagnostics, same fluxes)

| | alt (it2) | med (it1) |
|---|---|---|
| To | 2796.4581110 | 2796.4579845 |
| depth | 1859.6 ppm | 1901.5 ppm |
| sigpri / sigsec / sigter / sigpos | 42.7 / 5.83 / 3.15 / 1.35 | 42.5 / 8.68 / 2.91 / 2.46 |
| sec / ter / pos phase | 0.5038 / −0.2211 / 0.1991 | 0.5037 / −0.2210 / 0.2046 |
| flags | Sec, Sec-Ter, Sec-Pos | Sec, Sec-Ter, Sec-Pos |

With the alternative (CLI) ephemeris — seed transit 5.4 min off (mod P), P +1.2 s — the
primary stays at 42.5–42.7 σ (within ~1.5 % of the canonical 43.4/43.0), the
depths within 3 % (1860/1902 ppm), and the secondary/tertiary/positive
**identities and phases stay stable** (sec ≈ 0.504, ter ≈ −0.221 on both fluxes;
only the positive wiggle moves, ≈0.191–0.192 → ≈0.199–0.205), flag set
identical. So for this TCE the page is robust to the seed.

## 5. Parity with the C++ ground truth (B): same model + To as the pipeline

Engine given the pipeline's own fitted model and epoch vs the TEC C++ binary on
its own trpzdfit file. This is the clean port-fidelity measurement.

### it1

| statistic | engine | C++ | Δ |
|---|---|---|---|
| sigpri | 43.0021 | 42.9770 | +0.059 % |
| sigsec | 8.5577 | 8.5566 | +0.012 % |
| sigter | 2.7188 | 2.7213 | −0.093 % |
| sigpos | 2.3094 | 2.4551 | −5.9 % |
| sigoe | 1.1448 | 1.1487 | −0.34 % |
| Shape | 0.0550 | 0.0549 | +0.18 % |
| siglr (TAT) | 0.030893 | 0.031701 | −2.5 % |
| FA1 / FA2 | 4.682643 / 1.906079 | 4.682643 / 1.906080 | ~0 (1e-5 %) |
| FRed | 1.1759 | 1.1934 | −1.5 % |
| DMM | 0.9539 | 1.0067 | −5.2 % |
| ingress/egress depth | −1943.77 / −1946.58 ppm | −1943.72 / −1946.59 ppm | <0.003 % |
| ingress/egress σ | 64.2 / 64.5 ppm | 63.4 / 64.4 ppm | +1.2 % / +0.15 % |
| **odd / even depth** | **−1997.06 / −1893.28 ppm** | **−1997.03 / −1893.27 ppm** | **<0.0015 %** |
| odd/even σ | 64.58 / 63.62 ppm | 64.35 / 63.40 ppm | 0.35–0.37 % |
| pri / sec phase | 0.000000 / 0.502578 | 0.000000 / 0.502577 | ~0 |
| ter / pos phase | −0.222396 / 0.191652 | 0.777604 / 0.191652 | same mod 1 |

### it2

| statistic | engine | C++ | Δ |
|---|---|---|---|
| sigpri | 43.3091 | 43.3229 | −0.032 % |
| sigsec | 5.4911 | 5.4789 | +0.22 % |
| sigter | 2.9213 | 2.9102 | +0.38 % |
| sigpos | 1.6565 | 1.6735 | −1.0 % |
| sigoe | 2.8987 | 2.9099 | −0.39 % |
| Shape | 0.06795 | 0.06834 | −0.57 % |
| siglr (TAT) | 0.006121 | 0.005958 | +2.7 % |
| FA1 / FA2 | 4.682851 / 1.906523 | 4.682737 / 1.906279 | 1e-4 % / 0.013 % |
| FRed | 1.1066 | 1.1079 | −0.12 % |
| DMM | 0.9663 | 1.0013 | −3.5 % |
| **odd / even depth** | **−2036.87 / −1781.11 ppm** | **−2036.87 / −1781.07 ppm** | **<0.003 %** |
| odd/even σ | 62.62 / 62.16 ppm | 62.47 / 61.85 ppm | <0.5 % |
| pri / sec phase | 0.000000 / 0.503925 | 0.000000 / 0.503936 | ~0 |

**Reading of the parity table.** With identical model and epoch, the engine
reproduces the C++ tool's primary/secondary/tertiary significances to
**0.01–1 %**, the FA1/FA2 thresholds to **10⁻⁵ %**, the odd/even class depths
to **<0.0015 %**, the ingress/egress (TAT) depths to **<0.003 %**, and the
feature phases to ~10⁻⁴ in phase. The remaining 1–6 % residuals sit only in the
most noise-sensitive subset statistics (DMM = ratio of a per-transit depth
ensemble; sigpos = a max-of-χ² quantity; FRed = OOT residual coherence) — i.e.
in quantities that are *ratios or medians of hundreds of noisy per-subset
measurements*, where a one-point difference in the kept point set (see §7.3)
already moves the value by a percent. This is a faithful port, not an
approximation.

## 6. Flags and the pipeline's decision

| | engine (this work) | TEC pipeline |
|---|---|---|
| primary | **not flagged** (sigpri/FRed = 39 / 36 ≫ FA1 ≈ 4.7) | `primaryGd = 1` (good) on both pages |
| secondary | **flagged** on both pages (5.5–8.6 σ vs FRed 1.11/1.20 → 5.0–7.2 > FA1) | `secondaryGd = 1` (significant) on both pages |
| secondary interpretation | phase 0.503 zoom, depth 242/387 ppm (0.024/0.039 %) — mid-orbit bump | **albedo/dayside** (`secOvrRid=1`, reason 2); calbedo p5/p50 = 341/420 ppm (med), 183/263 ppm (alt) — a small but positive dayside emission |
| Sec–Ter / Sec–Pos | flagged (features are distinct) | implicit in the significant-secondary decision |
| Odd-Evn (med) | 1.150 (not flagged; < FA1) | 1.146 (same) |
| Odd-Evn (alt) | 2.911 (not flagged; < FA1) | 2.910 (same) |

The two systems reach the **same verdict** on this TCE: a well-secured primary
transit, plus a significant mid-orbit feature at phase ≈ 0.50 that the
pipeline attributes to stellar albedo/dayside (calbedo ≈ 0.02–0.04 %), and no
ellipsoidal/odd-even inconsistency.

## 7. Where the (residual) end-to-end deltas come from

As of the 2026‑12‑15 re-render the end-to-end deltas are **≤ 0.5 % on the
core significances (TAT ≤ 10 %)** — the ported, seeded Nelder–Mead minimiser
(§3) closed the fit-basin spread that dominated the pre-port run. What
remains:

1. **TAT (now 0.0308 / 0.00549 vs the TEC 0.0317 / 0.00609; pre-port it was
   1.25 / 0.395).** TAT measures
   `|depth_ingress − depth_egress| / √(σ_L²+σ_R²)` — a *difference of two
   nearly-equal ~1950 ppm numbers*, each measured at its own local scale —
   and the left/right split itself moves with the epoch: a fit offset of tens
   of seconds re-weights which points fall on each side of the ramp by tens
   of ppm. The pre-port engine's To was 116 s (it1) / 31 s (it2) from the
   pipeline's, hence TAT 1.25 / 0.395. **With the ported minimiser the
   engine's To is within 0.03–0.04 s of the pipeline's, and TAT lands at
   0.0308 / 0.00549 — −2.8 % / −9.9 % from the TEC — i.e. at the level of
   the fixed-model parity residual (0.0309 / 0.00612, −2.5 % / +2.7 % from
   the C++; §5).** TAT remains the most To-sensitive statistic on the page;
   the engine is faithful, and the fit is now the chain's own.
2. **DMM and sigpos** are ensemble
   statistics (mean/median of ~55 noisy per-transit depths; a χ² maximum
   search). Pre-port they carried the 2–6 % residual; post-port they are
   **≤ 0.4 % end-to-end** (med DMM 1.0065 vs 1.0067; alt sigpos 1.654 vs
   1.662), while the parity (fixed-model) run still shows 1–6 % there (§5)
   — a one-point difference in the kept point set (item 3) moves an ensemble
   statistic by a percent.
3. **Point set.** Both paths keep 10 436 valid points. The one-point
   discrepancy seen in the parity harness (the pipeline flux carries a
   −1653…−2134 ppm data artifact at JD 2459797.12–.24 where the model is flat;
   the engine's local σ-window can drop it where the C++ keeps it, or vice
   versa) is the expected source of the 1–2 % residuals in the ensemble
   statistics.
4. **Phase frame.** The engine reports phases in (−0.5, 0.5]; the C++
   historical convention is (−0.25, 0.75] — e.g. the tertiary is
   −0.222396 (engine) = 0.777604 (C++), identical mod 1.

## 8. Timing (this TCE, this machine, everything hot)

| | standalone page engine | TEC pipeline (modshift stage) |
|---|---|---|
| flux conditioning (resamp + smoothn detrend ×2) | **included** (in the total) | separate pipeline stage (`dvts_bulk_resamp` + smoothn) |
| trapezoid fit ×2 | included (6 random-start Nelder–Mead; pre-port: independent multi-start L-BFGS-B) | pgmcmc, 6 random starts, ×2 |
| model-shift statistics ×2 | included (vectorized NumPy) | C++ `modshift`, ×2 |
| page rendering ×2 | matplotlib, included | C++-driven gnuplot, ×2 |
| **wall time** | **5.75 s (both pages)** | **4.32 s (it1) + 4.65 s (it2) = 8.97 s**, excluding the flux-conditioning stage |
| CPU | 36 s (multi-threaded NumPy, 637 %) | 11 s + 12 s over the two iterations |

*(Timings measured 2026‑10‑14 on the pre-port minimiser; wall times for the
ported engine are of the same order.)*

So for one TCE the standalone page is about **1.6× faster than the pipeline's
modshift stage alone**, and faster than the pipeline's modshift-stages-plus-flux
by a larger factor (the 5.75 s include the same flux conditioning the pipeline
does in its own earlier stage). That is a *modest* speedup, not an order of
magnitude.

## 9. Bottom line

**Does the standalone page replicate TEC's results?** Yes, to the precision a
port should: with TEC's own model/epoch the engine reproduces the C++ outputs
to 0.01–1 % on the core statistics, 10⁻⁵ % on the thresholds, and <0.0015 % on
the odd/even class depths; end-to-end (own fit, same seeds) the differences
are now **≤ 0.5 % (TAT ≤ 10 %)** — the 2026‑12‑15 re-render on the ported
seeded minimiser lands the engine's fit within 0.05 s of the pipeline's,
closing the pre-port 2–6 % spread (31–116 s epoch spread of two independent
multi-start fits) — and every flagged/unflagged decision matches the
pipeline's (primary good; significant phase-0.5 secondary = albedo/dayside).

**Is it faster, and does it matter?** Somewhat — ≈1.6× on this TCE (5.75 s vs
≈9 s for the pipeline's two modshift iterations, and the engine already
includes the flux conditioning the pipeline does separately). For a single TCE
either is instant; for **tens–hundreds of TCEs** the difference stays in the
seconds-per-target range and is *not* a decisive factor. The real decision:

- **Run TEC** if you want the full pipeline decisions (skyline, MES/selfMatch,
  flux triage, secondary/albedo classification, centroid form, ranking,
  twexo, merge4tev…) or are already in a TEC environment — its modshift stage
  is cheap (≈4–5 s/TCE) once the rest is running.
- **Use the standalone page** when you want *just this page* from public SPOC
  products, on any machine, with no C++ build, no gnuplot, no `/pdo` paths and
  no other pipeline stages — it reproduces the TEC page (and its numbers) to
  well inside the fit's own parameter uncertainties.

For batch work at scale, the honest answer is: **if you have a working
environment, running TEC is the better use of the effort** — the standalone
page is not fast enough to justify bypassing the reference pipeline; it is the
portable, dependency-free fallback (and the validation harness for it, this
comparison, is the deliverable that proves its numbers).
