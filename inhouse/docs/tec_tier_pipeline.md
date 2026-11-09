# How a TCE moves through the TEC pipeline into Tier 1 / Tier 2 / Tier 3

*(2026-11-08; written from the TEC reference code in `code/` — line numbers cite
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

## 1. Stage: flux vetting (`code/flux_triage.py`)

Per-TCE flux-significance checks derived from the SPOC TCE statistics — the
failure-reason vocabulary matches the sample table's `tec_fluxtriage_comment`
column (`ses2MesFail`, `AltDetFail`, `newMesBelowThresh`, `SecondaryOfPN_01`,
`ChasesFail`, `newMesShrink`, `PASS`). A TCE gets `fvvet == 1` ("pass") only
if all of them hold (roughly: depth-vs-noise at the SPOC significance level,
session-to-message consistency, the alternate-detrending depth, and consistency
of newer MCMC draws); otherwise it is written to the rejection side with its
reason. This is the first hard gate: **no pass → no modshift, no tier.**

## 2. Stage: ranking pool (`code/rank_tces.py` L178-199)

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

## 3. Stage: modshift, twice (`code/modshift_test.py`)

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
2. **C++ `modshift` tool** (`code/modshift.cpp`) on the fit model → statistics:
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

## 4. Stage: the tier waterfall (`code/rank_tces.py` L436-554)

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
`inhouse/README.md`, classify table). In the 1k sample the sample-set labels
came from the **2025-05-20 production run's** tier files (see
`scripts/create_sample_S14-S86.py`), so a "Tier 1" label means *that run's*
draw passed the §4 waterfall on *that run's* conditioning.

## 6. Observations / quirks in the TEC reference (flagged, NOT fixed — per
AGENTS.md, report before changing)

1. **stdout schema drift.** `modshift_test.py` reads positions 7-9 of the C++
   stdout as `asymtest`, `threshany`, `threshdiff` (L565-567), but this repo's
   `modshift.cpp` L258 prints `siglr`, `FA1`, `FA2` at those positions (and no
   threshold at all; "threshany" appears nowhere in the cpp). Either the
   deployed binary predates the cpp, or the Python and C++ drifted — either
   way, `primaryGd`'s thresholds are effectively the FA1/FA2 values in the
   source pair as shipped. Worth confirming against the binary that produced
   the 2025-05-20 tier files.
2. **Typo swallows a reason bit.** `modshift_test.py` L604:
   `seconaryBdRsn = secondaryBdRsn + 4` assigns a *new* variable, so the
   pos-significance reason bit is never recorded for secondaryGd (the
   pass/fail itself is unaffected).
3. **Hardcoded deployed path** `/pdo/users/cjburke/spocvet/sector4/modshift`
   (L528/L550) — the chain assumes a specific host layout.
4. `rank_tces`'s joins (`modUniqFlg[kidx]`) assume **every pool TCE has both
   modshift rows**; TCEs dropped to `badTic` would break the indexing.

## 7. Tier‑1 flat-row audit (S14–86 1k sample, 2026-11-08)

Method: `tests/agent/tier1_flat_audit.py` — for a chosen row, normalize the
saved batch LC (exactly as the driver does), fold with the SPOC ephemeris
(binned, 200 bins; off-transit scatter as noise proxy), run the engine's own
seeded trapezoid fit, and repeat after the engine's median conditioning; plus
a per-transit depth sweep.

| TCE | SPOC (depth, SNR, ntrans) | Dip in saved flux? | Engine fit | Verdict |
|---|---|---|---|---|
| 329170577 p1 | 33 ppm, 6.7, 595 | none (folded depth −437 ppm vs 190 ppm scatter; deepest "window" is a +316 ppm bump at half phase) | depth = 0 | **flat justified** — a 33 ppm signal is inside this flux's noise floor; the Tier-1 label rests on that run's draw through its conditioning |
| 356980226 p3 | 41 ppm, 6.9, 89 | none (−314 ppm vs 241 ppm scatter) | depth = 0 | **flat justified** — same class |
| 233680607 p2 | 534 ppm, 7.6, **2** | not resolvable (2 transits, ~1.1 % point scatter) | depth = 0 | **flat justified** — 2 transits on a variable star; no robust pooled signal |
| **115182469 p1** | 1027 ppm, 13.2, 18 | **yes — 13/19 transits show ≥300 ppm dips, median 455 ppm, max 1016 ppm** at the predicted phase | **depth = 0** (bigT 0.011 d) | **FIT-BASIN DIVERGENCE** — a real recurring dip exists in *both* fluxes yet every fit start settled at zero depth |
| **428251130 p1** | 5879 ppm, 35.3, **2** | **yes — both (2) transits show ~1200/1700 ppm dips** | depth 33381 ppm, bigT 0.502 d = littleT (zero ingress), "Bounded Vals Bad" | **FIT DIVERGENCE on an ntrans=2 case** → the degenerate-main verdict; the fit rode a spurious huge-depth, zero-ingress solution |

**Read-across.** Of 5 audited: 3/5 no-page rows have *no* usable signal in the
saved flux (flat is the honest answer; the label is a product of the reference
run's conditioning + stochastic draw), while **2/5 contain a real recurring
dip that our seeded fit does not recover** — that class is the one to chase on
parity (fit basin / conditioning difference), and per AGENTS.md it is reported
here rather than silently "fixed". The 2-transit cases (both diverging rows and
233680607) are intrinsically the weakest class: with ≤2 in-transit events the
free-epoch fit has little power to pin the geometry, so basin choice dominates.
