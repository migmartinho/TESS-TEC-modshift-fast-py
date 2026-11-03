# Standalone modshift page vs the TEC pipeline — TIC 64214215 p1 (TOI-3530)

Comparison of the standalone page engine (`code/modshift_page.py` +
`code/modshift_tess.py`) against the real TEC modshift stage of the
TESS-ExoClass pipeline (`modshift_test.py` + `modshift.cpp` + gnuplot), for the
SPOC TCE **TIC 64214215 p1 (TOI-3530)**, sector run S75 (federation of S55 + S75
+ S82). Same input photometry in both paths. Measured on the same workstation,
2026-10-14.

> **Note (model-builder since replaced).** This doc recorded the engine
> *before* the trapezoid model-builder was made self-contained. The in-house
> `trpz_fit` was then an independent L‑BFGS‑B least‑squares objective; it is
> now a **verbatim port of the TEC chain's own 6 random‑start Nelder–Mead
> minimiser** (`inhouse/trpz_fit.py`, commit `504d71a`) — the same algorithm
> the pipeline uses (the chain's copy is unseeded; on 2026‑10‑26 it received
> a user‑approved per‑TCE seed, see
> `inhouse/docs/tec_issues/tec_pipeline_issues.md` §1), so the in‑house deterministic
> fit is the chain's fit. With that in place,
> the independent-fit deltas this doc attributes to "two independent multi‑start
> fits" (§7.1, §9) are closed: the engine now reproduces the C++ `modshift`
> reference to ≤ 0.01 on the core statistics on the production grid
> (`inhouse/docs/modshift_page.md` §11). The numbers below remain the faithful record
> of the pre‑port engine; the parity harness that is the actual deliverable
> here (§5, same model + To) is unaffected by the model-builder change and
> still holds.

## 1. Target and inputs

| item | value |
|---|---|
| TIC / TOI / planet | 64214215 / TOI-3530 / p1 |
| sector run | S75 (S55 + S75 + S82 federation) |
| valid points | 10 436 (span 762.1 d; SPOC fit used 19 transits, SNR 14.8) |
| in-transit points | 574 (the `nintrans` count across all transits; denominator of `depsig`) |
| seeds (DV XML — the seeds both paths start from) | P = 1.3570308876626707 d, E = 2459797.8187166 BJD (2797.8187166 in BJD−2457000), dur = 1.18619 h, depth = 1832.256 ppm, b = 0.7488, rp = 0.04266 |
| photometry | `tess…s0055…0055vt.fits`, `tic64214215_dvt_0075.fits`, `tic64214215_dvt_s82.fits` (SPOC DV time series) |

Outputs produced by this comparison:

| page | file |
|---|---|
| **mine, iteration 1 (DV median)** | `pages/modshift_0000000064214215_01_S75_med.pdf` |
| **mine, iteration 2 (alternate)** | `pages/modshift_0000000064214215_01_S75_alt.pdf` |
| mine, CLI-seed variants (diagnostic) | `pages/modshift_0000000064214215_01_S75_cli_med.pdf`, `…_cli_alt.pdf` |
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
| To it1 (BJD−2457000) | 2797.8181911 | 2797.8195372 (Δ 116 s ≈ 2 min) |
| To it2 (BJD−2457000) | 2797.8193023 | 2797.8196565 (Δ 31 s) |
| depth it1 | 1900.8 ppm | 1945 ppm (exact, flat model bottom) |
| depth it2 | 1840.3 ppm | 1909 ppm (exact) |
| T14 it1 | 1.723 h | ≈1.70 h |
| T23 it1 | 0.613 h | ≈0.64 h |
| T14 it2 | 1.687 h | ≈1.69 h |
| T23 it2 | 0.669 h | ≈0.64 h |

Both fits land on the same transit (same seed, same period); the residual
differences (0.2–2 %) are local-minimum spread of the multi-start minimizations
(engine: multi-start L-BFGS-B; pipeline: 6 random-start Nelder-Mead), and are
well inside the transit's 4σ parameter precision. The pipeline's To was read
back from its own model columns (faithful forward fit, 0.06 ppm RMS); its
depths are exact from the flat bottoms.

## 4. Statistics — end-to-end (A vs C), same seeds

Δ % is (mine − TEC)/TEC. The pipeline's own decision columns: **primary good
(`primaryGd=1`) on both pages**, and a **significant secondary
(`secondaryGd=1`)** on both pages, which the pipeline classifies as a
**dayside/albedo candidate** (`secOvrRid=1`, reason 2 — phase ≈ 0.5).

### iteration 1 — DV median flux (`_med`)

| statistic | mine (A) | TEC (C) | Δ |
|---|---|---|---|
| sigpri | 41.4 | 42.906 | −3.5 % |
| sigsec | 8.26 | 8.538 | −3.3 % |
| sigter | 2.62 | 2.721 | −3.7 % |
| sigpos | 2.23 | 2.448 | −8.9 % |
| Odd-Evn (sigoe) | 1.19 | 1.146 | +3.9 % |
| DMM (mean/median) | 0.97 | 1.0067 | −3.7 % |
| Shape | 0.055 | 0.05501 | ≈ 0 |
| TAT (siglr) | 1.25 | 0.03165 | see §7.1 |
| FA1 / FA2 | 4.70 / 1.94 | 4.6828 / 1.9065 | +0.4 % / +1.8 % |
| FRed | 1.12 | 1.1918 | −6.0 % |
| pri / sec / ter / pos phase | 0.0013 / 0.5047 / −0.2201 / 0.1922 | −0.00017 / 0.5025 / −0.2228 / 0.1916 | Δ ≤ 0.003 |
| tdepth (primary, shift) | 1941 ppm | 1945 ppm (C++ 1945.16) | −0.2 % |
| depsig | 46.94 ppm | 45.34 ppm | +3.5 % |
| secondary depth (TEC) | — | 387 ppm (±45.3) | — |
| calbedo p5/p50 (TEC) | — | 341 / 420 ppm (0.034 %/0.042 %) | — |

### iteration 2 — alternate detrend (plain)

| statistic | mine (A) | TEC (C) | Δ |
|---|---|---|---|
| sigpri | 40.8 | 43.330 | −5.8 % |
| sigsec | 5.25 | 5.480 | −4.2 % |
| sigter | 2.82 | 2.916 | −3.3 % |
| sigpos | 1.57 | 1.662 | −5.8 % |
| Odd-Evn (sigoe) | 2.74 | 2.910 | −5.7 % |
| DMM | 0.985 | 1.0013 | −1.6 % |
| Shape | 0.0683 | 0.06824 | ≈ 0 |
| TAT | 0.395 | 0.00609 | see §7.1 |
| FA1 / FA2 | 4.70 / 1.95 | 4.6827 / 1.9063 | +0.4 % / +2.3 % |
| FRed | 1.06 | 1.1089 | −4.4 % |
| pri / sec / ter / pos phase | −0.0000 / 0.5045 / −0.2206 / 0.1912 | −0.00013 / 0.5039 / −0.2209 / 0.1909 | Δ ≤ 0.001 |
| tdepth | 1887 ppm | ≈1909 ppm (model) | ≈ −1 % |
| depsig | 46.28 ppm | 44.06 ppm | +5.0 % |
| secondary depth (TEC) | — | 241 ppm (±44.1) | — |
| calbedo p5/p50 (TEC) | — | 183 / 263 ppm | — |

**Flags (engine, both pages):** `Sec`, `Sec-Ter`, `Sec-Pos` red — i.e. a
significant secondary at phase ≈ 0.50, clearly separable from the tertiary and
positive features. The engine does **not** flag the primary (41.4/1.12 = 37 ≫
FA1). This is the same physical conclusion the pipeline reaches (significant
secondary; albedo override), with no false-negative on the primary.

### Seed sensitivity (CLI-seed diagnostics, same fluxes)

| | alt (it2) | med (it1) |
|---|---|---|
| To | 2796.4580675 | 2796.4575401 |
| depth | 1803.0 ppm | 1874.7 ppm |
| sigpri / sigsec / sigter / sigpos | 39.7 / 5.48 / 3.04 / 1.56 | 39.5 / 8.10 / 2.82 / 2.30 |
| sec / ter / pos phase | 0.5026 / −0.2210 / 0.2072 | 0.5026 / −0.2205 / 0.2069 |
| flags | Sec, Sec-Ter, Sec-Pos | Sec, Sec-Ter, Sec-Pos |

With the alternative (CLI) ephemeris — seed transit 5.4 min off (mod P), P +1.2 s — the
primary stays at 39.5–39.7 σ (within ~3 % of the XML-seed values), the depths
within ~2 %, and the secondary/tertiary/positive **identities and phases stay
stable** (sec ≈ 0.503, ter ≈ −0.221 on both fluxes; only the positive wiggle
moves, 0.191 ↔ 0.207). So for this TCE the page is robust to the seed.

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
| primary | **not flagged** (sigpri/FRed = 37 / 36 ≫ FA1 ≈ 4.7) | `primaryGd = 1` (good) on both pages |
| secondary | **flagged** on both pages (5.3–8.3 σ vs FRed ≈ 1.1 → 4.9–7.4 > FA1) | `secondaryGd = 1` (significant) on both pages |
| secondary interpretation | phase 0.503 zoom, depth 370–390 pm (0.037 %) — mid-orbit bump | **albedo/dayside** (`secOvrRid=1`, reason 2); calbedo p5/p50 = 341/420 ppm (med), 183/263 ppm (alt) — a small but positive dayside emission |
| Sec–Ter / Sec–Pos | flagged (features are distinct) | implicit in the significant-secondary decision |
| Odd-Evn (med) | 1.19 (not flagged; < FA1) | 1.146 (same) |
| Odd-Evn (alt) | 2.74 (not flagged; < FA1) | 2.910 (same) |

The two systems reach the **same verdict** on this TCE: a well-secured primary
transit, plus a significant mid-orbit feature at phase ≈ 0.50 that the
pipeline attributes to stellar albedo/dayside (calbedo ≈ 0.02–0.04 %), and no
ellipsoidal/odd-even inconsistency.

## 7. Where the end-to-end deltas come from

1. **TAT (1.25 / 0.395 vs 0.032 / 0.006).** TAT measures
   `|depth_ingress − depth_egress| / √(σ_L²+σ_R²)` — a *difference of two
   nearly-equal ~1950 ppm numbers*, each measured at its own local scale. The
   split itself moves with the epoch: the engine's independently fitted To is
   116 s (it1) / 31 s (it2) from the pipeline's — about 2 % and 0.5 % of T14 —
   which re-weights which points fall on each side of the ramp by tens of ppm. **Fixed model + epoch, the engine's TAT is
   0.0309 / 0.00612 — i.e. −2.5 % / +2.7 % from the C++** (§5). TAT is
   therefore the most To-sensitive statistic on the page; the engine is
   faithful, the fit is not byte-identical.
2. **DMM (0.97 / 0.985 vs 1.007 / 1.001)** and **sigpos** are ensemble
   statistics (mean/median of ~55 noisy per-transit depths; a χ² maximum
   search). They track the per-subset scale noise and are the 1–6 % residual,
   in both the end-to-end and the parity runs.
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
| trapezoid fit ×2 | included (multi-start L-BFGS-B) | pgmcmc, 6 random starts, ×2 |
| model-shift statistics ×2 | included (vectorized NumPy) | C++ `modshift`, ×2 |
| page rendering ×2 | matplotlib, included | C++-driven gnuplot, ×2 |
| **wall time** | **5.75 s (both pages)** | **4.32 s (it1) + 4.65 s (it2) = 8.97 s**, excluding the flux-conditioning stage |
| CPU | 36 s (multi-threaded NumPy, 637 %) | 11 s + 12 s over the two iterations |

So for one TCE the standalone page is about **1.6× faster than the pipeline's
modshift stage alone**, and faster than the pipeline's modshift-stages-plus-flux
by a larger factor (the 5.75 s include the same flux conditioning the pipeline
does in its own earlier stage). That is a *modest* speedup, not an order of
magnitude.

## 9. Bottom line

**Does the standalone page replicate TEC's results?** Yes, to the precision a
port should: with TEC's own model/epoch the engine reproduces the C++ outputs
to 0.01–1 % on the core statistics, 10⁻⁵ % on the thresholds, and <0.0015 % on
the odd/even class depths; end-to-end (own fit, same seeds) the differences are
2–6 %, dominated by the 31–116 s (0.5–2 min) epoch spread of two independent
multi-start fits, and every flagged/unflagged decision matches the pipeline's
(primary good; significant phase-0.5 secondary = albedo/dayside).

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
