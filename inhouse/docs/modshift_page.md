# TEC modshift page — what the code produces

This document describes, panel by panel, the page(s) produced by
[`inhouse/modshift_tess.py`](../modshift_tess.py) (driver) + [`inhouse/modshift_page.py`](../modshift_page.py) (page engine).
The pages are a **standalone reproduction of the TEC modshift pages** for a
SPOC Threshold Crossing Event (TCE) using public SPOC products — no TEC
binary or TEC flux product is needed.

For a SPOC TCE the run produces **two** pages:

| page | file | iteration | input flux |
|---|---|---|---|
| plain | `<out>.pdf` | iteration 2 | `tess_sesmes` **altDetrend** — the SES robust-GCV (“smoothn”) edge‑fixing detrend of the PDCSAP column |
| `_med` | `<out>_med.pdf` | iteration 1 | `tess_dvts` **`1 + LC_DETREND`** (the DV median‑filtered detrended column) |

**What “iteration 1 / iteration 2” means.** That is the pipeline’s own
numbering ([`modshift_test.py`](../../code/modshift_test.py): `Iteration #  1=DV median filtered LC;
2=alternate detrended LC`): the pipeline re-runs the trapezoid fit and the
modshift statistics **twice** per target, each time on a different flux
conditioning of the same photometry — iteration 1 on the DV-median (
`LC_DETREND`) conditioning (its output file is `spoc_modshift_med_*` → the
`_med` page), iteration 2 on the alternate (`altDetrend`) conditioning
(`spoc_modshift_*` → the plain page). The two pages therefore show slightly
different fits (`To`, depth, duration) and statistics; whichever conditioning
best removes stellar/systematic signal will give the more secure statistics.

## 0. Pipeline flow (module map)

The in‑house engine is a one‑to‑one mirror of the TEC chain's modshift
backbone (the required path of
[`running_tec_pipeline.md` §1.1](running_tec_pipeline.md)), with no upstream
chain and no C++ binary: the same public SPOC products in (the run's
`_dvt.fits` + `_dvr.xml` pair — the only automatic flux input since the
2026‑11‑20 DVT contract; a plain light curve is available only via the
manual `--lc` parity tool), the same two flux conditionings, the
same trapezoid fit — done deterministically — and the same two pages and
statistics out. Colour key (also in the legend box): **inputs** blue,
**in‑house modules** green (dark = the per‑job driver), **per‑iteration data
artifacts** amber, **outputs** teal.

```mermaid
flowchart TB
    classDef in fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a;
    classDef mod fill:#dcfce7,stroke:#16a34a,color:#14532d;
    classDef drv fill:#a7f3d0,stroke:#047857,color:#064e3b,stroke-width:2px;
    classDef data fill:#fef9c3,stroke:#a16207,color:#713f12;
    classDef out fill:#ccfbf1,stroke:#0e7490,color:#155e75,stroke-width:2px;

    subgraph IN["Inputs - public SPOC products"]
        CSV["TCE list CSV<br/>uid, planet, run, mode"]:::in
        FITS["SPOC 2-min DVT<br/>..._dvt.fits - federated"]:::in
        DVX["SPOC DV XML ..._dvr.xml<br/>ephemeris seeds - or CLI"]:::in
    end

    subgraph BATCH["Batch layer"]
        WR["inhouse_page_wrapper.py<br/>CSV to per-TCE jobs - N workers - per-job summary.json"]:::drv
    end

    subgraph JOB["Per-TCE job - driver: modshift_tess.py"]
        RES["tec_products.py<br/>resolve DVT + DV XML<br/>user dir, cache, MAST"]:::mod
        SEED["parse_dvxml - or CLI seeds<br/>period, epoch, duration, depth, b, rp, limb law"]:::mod
        subgraph FLUX["Flux conditioning - dvt_fluxes.py"]
            RS["resample to 10-min point grid<br/>per-sector blocks + valid mask"]:::mod
            FT["tec_detrend.py<br/>robust smoothn edge-detrend - port of ses_mes"]:::mod
            F1["iteration 1 flux<br/>1 + LC_DETREND - DV median"]:::data
            F2["iteration 2 flux<br/>altDetrend - smoothn on PDCSAP"]:::data
        end
        FIT["trpz_fit.py - runs once per flux variant<br/>deterministic 6-start Nelder-Mead trapezoid fit<br/>port of pgmcmc_run_minimizer, seeded"]:::mod
        subgraph PG["Statistics + page - modshift_page.py - runs once per flux variant"]
            BAT["stat battery - Pri Sec Ter Pos, FA1 FA2 FRed,<br/>OE, DMM, Shape, TAT (left-right) + Pri-Ter / Pri-Pos<br/>(full 11-col TEC row, see modshift_page.py)"]:::mod
            REN["render 5-row page<br/>gnuplot-faithful ticks - black conv line - steelblue FA1"]:::mod
        end
    end

    subgraph OUT["Outputs - mirror of the TEC pages"]
        PA["plain page - iteration 2 - alt flux<br/>...pdf + .stats.json"]:::out
        PM["_med page - iteration 1 - median flux<br/>..._med.pdf + .stats.json"]:::out
        SM["per-job summary.json + stage timing"]:::out
    end

    subgraph LEGEND["Legend"]
        K1["input product"]:::in
        K2["in-house module"]:::mod
        K3["data artifact - per iteration"]:::data
        K4["output - page + stats"]:::out
    end

    CSV --> WR
    FITS --> RES
    DVX --> RES
    WR -->|one job per TCE row| RES
    RES --> SEED
    RES --> RS
    SEED --> RS
    RS --> F1
    RS --> F2
    FT -.->|altDetrend detrend core| F2
    F1 --> FIT
    F2 --> FIT
    SEED --> FIT
    FIT --> BAT
    BAT --> REN
    REN --> PA
    REN --> PM
    WR --> SM
```

Mapping to the TEC chain it mirrors:

| in-house module | TEC chain stage mirrored |
|---|---|
| [`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py) | batch/staging layer (`parallel -n 20`) + [`code/tec_chain_wrapper.py`](../../code/tec_chain_wrapper.py) for the reference run |
| [`tec_products.py`](../tec_products.py) | product staging: DV XML + federated DVT (one per TCE per run) |
| [`dvt_fluxes.py`](../dvt_fluxes.py) (resample, masks) | [`dvts_bulk_resamp.py`](../../code/dvts_bulk_resamp.py) |
| [`dvt_fluxes.py`](../dvt_fluxes.py) `1 + LC_DETREND` conditioning | iteration 1 flux of `modshift_test.py 1` |
| [`tec_detrend.py`](../tec_detrend.py) + [`dvt_fluxes.py`](../dvt_fluxes.py) `altDetrend` | [`ses_mes_stats.py`](../../code/ses_mes_stats.py) (smoothn edge‑detrend of PDCSAP) |
| [`trpz_fit.py`](../trpz_fit.py) | `pgmcmc_run_minimizer` (6‑start Nelder‑Mead) inside [`modshift_test.py`](../../code/modshift_test.py) — ported to be **deterministic/seeding‑capable**, unlike the unseeded TEC original (see [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](tec_issues/tec_pipeline_issues.md) §1) |
| [`modshift_page.py`](../modshift_page.py) (stats + render) | the C++ `modshift` binary (chi‑square battery + gnuplot page) |

What the engine deliberately does **not** do: run the upstream vetting
context steps (skyline, federation, TPF, Sweet, ranking) — none of them feed
the modshift statistics (see
[`running_tec_pipeline.md` §1.1](running_tec_pipeline.md)).

---

## 1. Required inputs for a SPOC TCE

| input | where it comes from | used for |
|---|---|---|
| SPOC **DV time‑series** `tess...-sNNNN-<TIC>_NNNNdvt.fits` (one or more **sectors**; the pipeline code calls a single sector's observation of the target a “visit”) | MAST, the SPOC `_dvt.fits` release | **all** photometry. Both flux variants are reproduced from this product: `TCE_{pn}/LC_DETREND` (candidate-specific extension; the chain reads one extension per candidate) (+ `LC_INIT`, `CADENCENO`) feed iteration 1; `Statistics/PDCSAP_FLUX` feeds iteration 2. Must contain the `TCE_1` and `Statistics` extensions. **No ephemeris lives in this file** — it carries the photometry (plus a `PHASE` column already folded at the TCE period); the ephemeris comes from the DV XML (or the CLI). |
| SPOC **DV XML** (`...dvr.xml`) | MAST | **the ephemeris / seeds only**: period, transit epoch `E`, transit duration (→ T14 seed), depth, plus shape parameters `b`, `rp`, limb‑darkening coefficients. Note the CLI wins: `--period/--epoch/--duration/--depth`, when given, override the XML values (the epoch is then taken in the light‑curve's time reference). |
| nothing else | — | Python ≥3 with `numpy`, `scipy`, `matplotlib`, `astropy`. The pipeline stages are ported in [`inhouse/dvt_fluxes.py`](../dvt_fluxes.py) (dvts bulk resample + ses_mes smoothn detrend; see [`code/dvts_bulk_resamp.py`](../../code/dvts_bulk_resamp.py), [`code/ses_mes_stats.py`](../../code/ses_mes_stats.py) L404‑559), [`inhouse/tec_detrend.py`](../tec_detrend.py) (smoothn detrend, `robust_mad = 1.4826·MAD`). |

Example (TOI‑3530 / TIC 64214215, s55+s75+s82 federation).  Page file naming
convention (see §10): `modshift_<tic_id>_<planet>_<sector_run>_<detrend>.pdf`.
The **canonical** pages use the DV‑XML seeds (the seeds the TEC pipeline uses):

| page (files in [`inhouse/pages/`](../pages/)) | detrend |
|---|---|
| `modshift_0000000064214215_01_S75_med.pdf`  | iteration 1 (DV median) |
| `modshift_0000000064214215_01_S75_alt.pdf`  | iteration 2 (alternate) |
| `modshift_0000000064214215_01_S75_cli_med.pdf` (diagnostic: CLI ephemeris) | 1 |
| `modshift_0000000064214215_01_S75_cli_alt.pdf` (diagnostic: CLI ephemeris) | 2 |

```bash
# from the repo root (project venv = .venv/)
uv run python inhouse/modshift_tess.py \
  --dvt tess...s0055..._0055vt.fits tic64214215_dvt_0075.fits tic64214215_dvt_s82.fits \
  --dvxml tess...s0055..._0055dvr.xml \
  --label "TIC 64214215 TCE p1" \
  -o inhouse/pages/modshift_0000000064214215_01_S75_alt.pdf
# -> inhouse/pages/modshift_0000000064214215_01_S75_alt.pdf  (iteration 2: alternate detrend)
# -> inhouse/pages/modshift_0000000064214215_01_S75_med.pdf  (iteration 1: DV median)

# diagnostic run -- CLI seeds override the XML:
uv run python inhouse/modshift_tess.py --dvt ... --dvxml ... \
  --epoch 2459796.457956 --period 1.357045 \
  -o inhouse/pages/modshift_0000000064214215_01_S75_cli_alt.pdf
```

(The driver writes the iteration‑1 page **itself**: the `_alt`/`_med`
suffix of –o is swapped for the sibling page; a stem without either
suffix falls back to the legacy `<stem>_med.pdf`.)

Useful options: `--period/--epoch/--duration/--depth` (override the DV‑XML
seeds; epoch in the light‑curve’s time reference), `--resamp` (dvts bulk
resample factor, default 5), `--planet` (planet number in the XML),
`--name/--tic/--sector` (auto‑fetch of the seed DV XML from MAST;
`--mode {2min,ffi}` selects the product family — default 2‑min; the
manual `--lc` route accepts a user light curve),
`-o` output stem.

**Time reference.** The `_dvt` time column is `BJD − 2457000` (the TEC native
reduced reference). Everything stays in that reference internally; the header
therefore displays epochs the way TEC pages show them
(e.g. `E = 2796.457956 Days`), not full BJD.

---

## 2. Data conditioning (what the “data” are)

Per sector, exactly as the pipeline does (the pipeline code calls one sector's
observation of the target a “visit”):

1. `dvts_bulk_resamp` (resample factor 5): bulk‑resample `TIME`/`LC_INIT`/
   `LC_DETREND`/PDCSAP, drop invalid/resampled cadences.
2. ses_mes selection: keep finite flux points → the valid mask.
3. **Iteration 1 flux** = `1 + LC_DETREND` (already normalized ~1.0).
4. **Iteration 2 flux** = `detrend_with_smoothn_edgefix(PDCSAP)` with in‑transit
   points de‑weighted during detrending (points within half the seed duration
   of the transit phase are protected, as in the pipeline).

Multiple sectors are each conditioned **separately** and then concatenated in
time order (federation); each sector keeps its own flux level — there is no
inter‑sector re‑leveling. In‑transit points are *not* protected in the
statistics — only during the smoothn detrend. The flux is used as‑is (baseline ~1.0), so ppm
units are true relative ppm.

---

## 3. The transit model (drawn in every panel)

A **flat‑bottom trapezoid** — the exact model shape the SPOC/TEC pipeline
runs ([`modshift_test.py`](../../code/modshift_test.py) L421‑488), fit to the detrended flux with:

- **period fixed** (the DV‑XML period),
- fitted parameters: **`To`** (transit centre), **depth** (relative),
  **`BigT` = T14** (full width, days), **`littleT` = T23** (flat‑bottom
  width); shape = `littleT/BigT`,
- `chi² = Σ ((flux − trapezoid)/σ)²` with `σ = 1.4826·MAD(flux)`
  (the pipeline’s robust MAD),
- fit region `|phase| < min(4·T14/P, 0.25)`,
- seeds: `To = E` (DV XML), depth = discovery depth, `BigT =` seed duration,
  `littleT = 0.3·BigT`; bounds `To ± T14`, depth `0..10×`, `BigT 0.1..3×`,
  `littleT/BigT ∈ [0, 1]`,
- **fit: a 6 random‑start Nelder–Mead** over the free parameters `(To,
  depth, BigT, littleT/BigT)` in the pipeline's bounded (logistic) space,
  period fixed — a **verbatim in‑house port of the TEC chain's own trapezoid
  minimiser** ([`inhouse/trpz_fit.py`](../trpz_fit.py), the minimiser path of [`modshift_test.py`](../../code/modshift_test.py)
  L48–284 + [`pgmcmc.py`](../../code/pgmcmc.py) L816–890). The chain's MCMC / parallel‑tempering /
  state‑save side‑effects of `pgmcmc_setup` are **not** exercised.

The plotted model is that fitted trapezoid: **flat at ~0 ppm out of transit,
straight ingress/egress ramps, flat in‑transit bottom**; it is drawn over the
full phase (it is *never* a straight line across a transit). The page’s
reported duration is the fitted `BigT` (the header’s “Duration”), so header,
zoom windows and stats all agree. For TOI‑3530: `Duration ≈ 0.0695–0.0726 d`
(1.67–1.72 h) across the pages.

> **What is fit, and what is only scaled (important).** There is exactly **one
> shape fit**: the primary trapezoid (`To`, depth, `T14`, `littleT`), fit to
> the whole light curve. **Every other quantity on the page is a *model‑shift*
> measurement using that same model shape**: the engine (i) *scales* the model
> to the points at hand (one scalar — the pipeline's `MODSCALE`), and
> (ii) *shift‑scans* it (χ² at every phase shift in the window — the
> “model shift”) to find the best position, reading the depth off the scale.
> Concretely: the Odd/Even class depths, the per‑event depths (DMM), the
> Secondary/Tertiary/Positive detections, and the left/right (TAT) depths are
> all measured *position + scale* of the primary shape — **no independent
> (To, depth, T14, littleT) re‑fit is run for any of them**, and the zoom
> panels draw the primary trapezoid scaled by those measured depths
> (Primary 1×, Odd/Even by the odd/even depth, Sec/Ter/Pos by the local
> feature magnitude; the red/green Primary halves by the ingress/egress
> depths). That is the pipeline's own design (`modshift` = *model* shift; its
> pages likewise scale the primary model for every other panel) and it is
> deliberate: the secondary/tertiary/positive features of a TCE are
> sub‑percent residual wiggles, for which a full shape fit would be
> under‑determined — the statistic measured is instead “how well does the
> scaled model explain this fluctuation, relative to the out‑of‑transit χ²
> distribution”.

---

## 4. Page layout

```
┌──────────────────────────────────────────────────────────────┐
│  line 1: <label>   (TCE ID)                                  │
│  line 2: P = … Days, E = … Days, Duration = … Days           │
├──────────────────────────────────────────────────────────────┤
│  statistics table (one row of names, one row of values)      │
├──────────────────────────────────────────────────────────────┤
│  row 1:  full‑phase — data points + binned + model           │
├──────────────────────────────────────────────────────────────┤
│  row 2:  convolved depth (model‑shift) + FA1 significance    │
├────────────────────┬───────────────────┬─────────────────────┤
│  Primary (zoom)    │  Odd (zoom)       │  Even (zoom)         │
├────────────────────┼───────────────────┼─────────────────────┤
│  Secondary (zoom)  │  Tertiary (zoom)  │  Positive (zoom)     │
└────────────────────┴───────────────────┴─────────────────────┘
```

### Header
Two centred lines (auto‑shrinking to fit the page margins): the TCE/target
label, then the ephemeris — period, transit epoch `E` (the fitted `To` on the
page’s time reference), and the transit **Duration** (fitted T14, days).

### Statistics table
15 columns; the top row is the statistic name, the bottom row its value;
**red text = flagged** (see §6). “red = flagged” is noted at the right of the
box.

### Axis labels and composition (SME direction, 2026-10-27)

- **Shared y-range:** the Primary, Odd and Even zoom panels all use ONE
  common y-range — the union of the three per-panel autoscaled ranges —
  so the three fluxes compare directly (TEC autoscales each panel to its
  own extremes, which visually exaggerates or hides the odd/even depth
  asymmetry the OE statistic measures). The Secondary/Tertiary/Positive
  row keeps per-panel autoscaling (different features, different depths).
- **Axis labels:** the `Phase` x‑axis label is printed **only on the
  bottom row**, and the `Flux (ppm)` y‑axis label **only on the leftmost
  panel of each zoom row** (Primary, Secondary). The y‑tick **numbers**
  remain on **every** zoom panel (SME re‑check 2026‑10‑27: keep them) so
  each per‑panel window still reads standalone. The full‑phase and
  convolved rows keep their y‑labels but no x‑label.
- **Real‑estate:** the freed label space is used to enlarge the plots —
  figure 8.5×13.8 in (was 8.5×12.8), zoom rows carry the largest height
  ratios (3.3 vs 2.7 for the full/conv rows), and the inter‑row/column
  gutters shrank (hspace 0.62→0.50, wspace 0.90→0.60).
- Display‑only: none of this touches the statistics (verified: a baseline
  render and a re‑render with the new layout are identical in every stats
  JSON field — [`tests/agent/testing/test_sme_page_layout.py`](../../tests/agent/testing/test_sme_page_layout.py)).

---

## 5. The plots

### 5.1 Row 1 — “Full phase: data (points) + model fit”

| series | style | meaning |
|---|---|---|
| detrended data | **red** faint haze of tiny dots (α≈0.4) | every valid point, phase‑folded on the fitted `To` (phase 0 = primary). Drawn faint because per‑point noise is comparable to the transit; shows full scatter. |
| binned curve | **blue** dots (≈3× larger) | the data binned (§5.4) on the same phase grid. |
| transit model | **black** solid line | the fitted trapezoid, drawn twice (phase 0 and phase 1 copies) so it crosses the full `[−0.25, 1.25]` window. |

- **X axis:** phase, `[−0.25, 1.25]`, ticks every 0.25 from −0.25 to 1.25.
  Phase 0 = the fitted primary transit; phase 0.5 = mid‑orbit. The region
  `[0.75, 1.25]` is a *copy* of `[−0.25, 0.25]` (data plotted at +1 period) —
  it is shaded **grey** (α 0.35) to mark the wrap‑around copy, as in TEC.
- **Feature markers** (at the bottom/top edges, the engine’s detected
  positions from the χ² scan, §6): **▲ black** = primary, **▲ black** =
  secondary, **▲ white** (black outline) = tertiary, **▼ black** = positive
  peak.
- **Y axis:** ppm (relative ×10⁶). Range = binned‑curve min/max ± 0.5× its
  span, widened to cover all data points and the model; 9 integer ticks.
- **Centering:** x on the fitted `To` (phase 0); y on the data/model spread
  (no forced zero — the OOT baseline of the data/model is the reference).

### 5.2 Row 2 — “Convolved depth + FA1 significance”

TEC’s second plot is the **convolved‑depth (model‑shift) χ² profile** — *not* a
smoothed phase‑folded average of the flux.  For each shift position *i* the
engine scores how well the fixed transit model fits the data when the data are
shifted by *i* points, producing a ≈0 out‑of‑transit baseline and a clean depth
at each orbital feature:

`conv[i]  =  tdepth · (χ²[i] − χ²med) / (χ²inlow − χ²med)`  (ppm)

it dips to `−tdepth` at the **primary**, `−tdepth·depfacsec` at the
**secondary**, and carries the `+Pos` peak plus the low OOT wobble that real
stellar variability leaves in the global χ² surface.  Because the per‑shift χ²
is a **global sum** of squared residuals (`before + middle + after`) it is
smooth by construction, not a per‑point scatter.  Ground truth: `modshift.cpp`
writes `convolveddepth` to the 4th plot column (L892‑894) and the produced
gnuplot draws exactly that (`plot 'outfile3.dat' u 1:(1E6*$4)`, e.g.
`pp1‑ModShift.gnu` L91).  The in‑house `_do_shift` already computes this
(`M["conv_ppm"]` / `M["conv_phase"]`); the only requirement for a clean line is
to **sort by phase** (the C++ does this with `sort` on outfile2→outfile3) —
unsorted the rotated array zig‑zags at the wrap and reads as “high frequency”.

| series | style | meaning |
|---|---|---|
| convolved depth | **black** solid curve (TEC draws the equivalent `lc 7` red) | the **model‑shift χ² depth profile** in ppm vs phase: `tdepth·(χ²−χ²med)/(χ²inlow−χ²med)` (see below). ≈0 out of transit, dipping to `−tdepth` (primary) and `−tdepth·depfacsec` (secondary), with the `+Pos` peak and the low OOT wobble from real stellar variability. Built in `_do_shift` (`M["conv_ppm"]`/`M["conv_phase"]`) — *not* a smoothn/robust‑GCV average of the folded flux. The in‑house engine and the C++ agree on it to ≤0.007 on all derived stats. |
| flux‑0 baseline | **red** solid horizontal line at 0 (TEC: `lc 1` magenta) | the zero baseline. The conv curve is re‑centred so its *out‑of‑transit median* sits exactly on this line (median over points > 3.5×T14/P from any detected feature) — a small ≈depsig correction; the dip is preserved. |
| ±FA1 lines | **steelblue** solid, symmetric at ±`FA1 × depsig` (ppm) (TEC: `lc 3` blue) | the 1‑sigma false‑alarm significance level: a deviation this large anywhere on the OOT curve is significant at the FA1 threshold (§6). |

- **X axis / markers / grey box:** identical to row 1 (same phase grid, same
  ▲▲▲▼ markers, same grey wrap box) so the two rows read as one figure.
- **Y axis:** ppm. Centred on 0 (red line by construction); range = conv
  curve ± ~14% padding, kept symmetric so 0 and the ±FA1 lines stay in frame;
  9 integer ticks.

### 5.3 The six zoom panels

Each zoom shows the same three ingredients — binned data (blue dots **with
error bars**, one σ), the transit model (black line), and the axis
conventions — but over a narrow phase window.

**Window (all panels):** `[centre − 1.5·T14/P, centre + 1.5·T14/P]`
(symmetric; the TEC formula `feat + 3·tstart/P … feat + 3·tend/P`). Three
x‑ticks, exactly at `centre − T14/P`, `centre`, `centre + T14/P`.

**Centres (`centre`):**
- **Primary / Odd / Even** — exactly **phase 0.0** (the folded reference
  transit), so the middle tick reads `0.000`. The data are already folded to
  this transit, and the model is drawn at its **native phase** (the C++
  `plot 'outfile1.dat' u 1` construction — no dip-centre re-centring), so
  the model’s x positions are the retained data’s x positions and the model
  rides the data, exactly as on the TEC pages.
- **Secondary / Tertiary / Positive** — the **visible extremum in the binned
  curve** (lowest bin, or highest bin for Positive) within ±0.5·T14/P of the
  engine’s χ²‑detected feature phase; the model is shifted by **exactly that
  feature phase** (the C++ `u ($1 + lowtime/period)` construction — no
  dip-centre re-centring), and a noise bin far away cannot capture the
  centre.

**Models:**
- Primary: the fitted trapezoid at its fitted depth (scale 1.0).
- Odd / Even: the same trapezoid **scaled to the measured odd‑transit /
  even‑transit depth** respectively (so each panel’s model depth matches that
  parity class, as TEC does).
- Secondary / Tertiary / Positive: the same trapezoid **scaled to the binned
  extremum’s magnitude** at that feature relative to the primary depth
  (so the drawn depth is what the data show there).

**Primary only — ingress/egress (LR/TAT) half‑models** (TEC draws these in
its Primary zoom): the same trapezoid scaled to the **ingress‑side‑only**
and **egress‑side‑only** measured depths, drawn **red** on the left (ingress)
half of the dip and **green** on the right (egress) half, each clipped to its
own side of the centre. If ingress ≈ egress they overlap the black model;
any systematic or genuine asymmetry shows as one half lifting off. This
visualises the TAT statistic (§6).

**Y axis (all zooms):** ppm; autoscaled to the window content (data ± error
bars, all model curves, and the 0 baseline) with ~14% padding and fine
integer ticks — so even shallow features read with fine ppm resolution.
**Exception (SME 2026-10-27):** Primary/Odd/Even then get a *shared*
common y-range (union of the three), see §4.

---

## 6. The statistics table

Every statistic is evaluated by the **model‑shift** engine (`_do_shift`):
shift the reference transit in small phase steps, score each position by its
χ² improvement `conv = tdepth·(χ²(p) − χ²_med)/(χ²_inlow − χ²_med)`, and read
off the best dips (fluctuations). `χ²_med` is the out‑of‑transit χ² median;
`χ²_inlow` the in‑transit (primary) χ². Significances are these
improvements expressed in units of `depsig = rms / √n_intrans` (the 1‑σ of a
single in‑transit point’s depth measurement).

**Exact definitions (verified against the C++ tool):**

- **Baseline rule.** The C++ reads its input file *as-is*: the flux is
  relative (OOT ≈ 0), the model is relative with base exactly 0.0, hence
  `baseflux = MODE(model) = 0.0`. The engine therefore analyses
  `flux − MODE(model)` (not the flux median-relevelled first — offsetting by
  the flux median would bias every scale by ~`offset·Σ(model)`, a few % here,
  corrupting depths, FRed and the TAT/OE splits). All depths are in ppm
  relative to the *model* baseline, as in TEC.
- **`tstart`/`tend` (the primary band).** In phase order, the first and last
  point of the *phase-0 transit* whose model deviates from the base (the
  engine restricts deviating points to |phase| < 0.25·P so other transits or
  wrap copies cannot leak in). This band sizes the 2×(tstart,tend) exclusion
  region, the shift-scan window, the zoom windows (1.5×) and `depsig`
  (n in-band points ≈ 574 for TOI-3530 it1).
- **the `χ²_med` / FRed pool.** All points **outside** a fixed 2·(tstart,tend)
  band around the found primary **and** around the found secondary, each with
  its ±P wrap copies (six half-plane clauses). The C++ `widthfac` while-loop
  (starts at 2.00, decrements **once per pass**, not per point) is a
  shrink-until-10%-of-n safety valve; the first pass already holds far more
  than 10 % on real data, so the pool is exactly the fixed-2× description
  (ntmp ≈ 8107 for TOI-3530 it1; the engine reproduces the C++ pool values
  to 0.1-1.5 %).
- **Odd/Even parity.** `while(epoch > tmin) epoch -= P` (C++ MAIN) steps the
  epoch back to just past the first data point by *whole periods* before the
  OE test; the “odd” class is the transit on that normalized epoch. The
  engine does the same, so odd/even depths are labelled exactly as in TEC
  (otherwise label-swapped).
- **Phase frame.** The engine works in (−0.5, 0.5]; the C++ historical frame
  is (−0.25, 0.75] — a feature at −0.222396 (engine) is 0.777604 (C++),
  identical mod 1: engine phases are the same physical phases.

| column | meaning | flagged (red) when |
|---|---|---|
| **Pri** | primary transit significance (σ). | **not secured**: `sigpri / FRed < FA1` — the primary is weak against the OOT fluctuation level. |
| **Sec** | best *secondary* (negative, out‑of‑transit) fluctuation significance. | `sigsec / FRed > FA1` — a significant secondary dip (eclipse → false‑alarm candidate). |
| **Ter** | best *tertiary* fluctuation significance (best χ² point outside 4×T14‑wide windows around both Pri and Sec). | `sigter / FRed > FA1`. |
| **Pos** | biggest *positive* peak significance (best χ² **maximum** outside 6×T14‑wide windows around Pri and Sec). | `sigpos / FRed > FA1`. |
| **FA1** | false‑alarm significance threshold 1: `√2·erfc⁻¹(T14/(20000·P))` — the σ at which a random OOT fluctuation is unlikely given ~20 000‑periods of trial data. | — (threshold column) |
| **FA2** | false‑alarm significance threshold 2: `√2·erfc⁻¹(T14/P)` — ~one period of trials. | — (threshold column) |
| **FRed** | OOT residual coherence: `√n_intrans · stdev(“depths” of OOT points)/rms(oot residuals)` — how strongly out‑of‑transit points themselves mimic transits (high = poor detrending / systematics). | — (reference column) |
| **Pri‑Ter** | `sigpri − sigter` (separation of the primary from the tertiary in σ). | `< FA2` — the two are *not* significantly distinct (possible aliasing/same signal). |
| **Pri‑Pos** | `sigpri − sigpos`. | `< FA2`. |
| **Sec‑Ter** | `sigsec − sigter`. | `> FA2` — the secondary is significantly *different* from the tertiary (distinct features; consistent with a real sec + ter pair). |
| **Sec‑Pos** | `sigsec − sigpos`. | `> FA2`. |
| **Odd‑Evn** | `|depth_odd − depth_even| / √(σ_o² + σ_e²)` — odd‑vs‑even transit depth difference (even = `2·P` parity classes, each folded on its own grid). | `> FA1` — odd/even transits inconsistent (e.g. ellipsoidal‑like or systematics tied to cadence). |
| **DMM** | per‑event depth **mean/median** (`depthsmean/depthsmed`, C++ L326): each transit is measured individually (model scaled to that event, ±1.5·T14 window) and the ~55 per-transit depths are reported as their mean/median. | `> 1.5` — event depths scatter strongly (variable signal / clipped / systematics). |
| **Shape** | sharpness of the model‑shift χ² profile: `max(conv)/ (max(conv) − min(conv))` (a sharp transit gives a deep, narrow χ² dip at the transit → small ratio). | `> 0.3` — the shift signal is weak/flat (box‑like or poorly detrended signal). |
| **TAT** | **transit‑asymmetry (left/right) test**: `|depth_left − depth_right| / √(σ_L² + σ_R²)`, where each half is the depth measured using only the left (ingress, phase ≤0 ∪ >0.5) or right (egress) side data. | `> FA1` — ingress/egress depths disagree (asymmetry; visualised by the red/green halves in the Primary zoom). |

Typical flag semantics: **red on Pri** = “the transit itself is not
secured”; **red on Sec/Ter/Pos** = “there is another significant feature”
(false‑alarm / eclipse warnings); red on the pairwise columns = “these two
features are (or are not) consistent”; red on Odd‑Evn/DMM/Shape/TAT =
“the signal is self‑inconsistent”.

### 6.1 Difference cells when a partner event was not found (dagger)

When the shift scan finds **no** point outside the widened Pri/Sec band for
the tertiary (4×T14) or the positive peak (6×T14) — i.e. the light curve
has no out‑of‑transit candidate there — that event is **absent**, not merely
weak: its χ² sentinel is replaced by the χ² median, so `SIG = 0` and the
zoom panel is omitted (both engines: C++ `modshift.cpp` L849‑855, L1155,
L1178 ⇔ `_do_shift` in [`modshift_page.py`](../modshift_page.py)). The port marks such a zero with
a dagger **`0†`** (“not run — not a measured zero”; TEC prints a plain 0).

The four difference cells are always plain subtractions of the
noise‑normalised significances (`Sec−Ter = SIG(sec) − SIG(ter)` etc., computed
*after* the zero‑fill), so in that state they **degenerate to the surviving
term**:

| daggered partner | degenerate cells |
|---|---|
| `Ter = 0†` | `Sec−Ter = SIG(sec)`, `Pri−Ter = SIG(pri)` |
| `Pos = 0†` | `Sec−Pos = SIG(sec)`, `Pri−Pos = SIG(pri)` |
| `Sec = 0†` | `Sec−Ter = −SIG(ter)`, `Sec−Pos = −SIG(pos)` |

Consequently a **red** `Sec−Ter` / `Sec−Pos` in that state only restates
“SIG(sec) clears FA2” (a genuine, but *degenerate* signal of a secondary
feature) — it is *not* evidence that the secondary is “much stronger than
the tertiary”.  On the inhouse page each such difference cell is marked with
an asterisk directly on its value — `Sec−Ter → 2.32*` (value unchanged; a
symbol *distinct from* the partner’s `†`) — and the legend above the table
carries the matching line `* = computed with a † (not-run) partner`, shown
only when at least one cell is marked (TEC pages have neither marker; this
is a display-only port extension — parity holds on numbers, flags and
panels).  The batch `summary.md` marks such jobs accordingly.

Worked reference (parity‑verified 2026‑12‑02 against a TEC chain run,
[`inhouse/docs/iterations/comparison_TIC61724376_S105_20261202.md`](iterations/comparison_TIC61724376_S105_20261202.md)):
TCE `0000000061724376-1` S105, 2‑min, alt page — `SIG(sec) = 2.3178`
(unflagged: 2.32/FRed < FA1), `Ter = 0†`, `Pos = 0†`, `FA2 = 1.4636`, so
`Sec−Ter = Sec−Pos = 2.3178* > FA2` → **both red cells on both engines**
(inhouse cells starred, `Pri−Ter/Pri−Pos` starred too), identically
flagged, with the same (blank) Ter/Pos panels.

For TOI‑3530 (this run, canonical DV‑XML seeds): the primary is strong
(`Pri 43.4 / 43.0` on alt / med; **not flagged**: `sigpri/FRed` = 36–39 ≫ FA1),
while a **significant secondary** at phase ≈ 0.50 is flagged on both pages
(`Sec 5.49 / 8.56`, `Ter 2.93 / 2.73`, `Pos 1.65 / 2.46`, `FA1 4.68`, `FA2 1.90–1.91`,
`FRed 1.11 / 1.20`, `Odd‑Evn 2.91 / 1.15`, `DMM 1.00 / 1.01`, `Shape 0.068 / 0.055`,
`TAT 0.0055 / 0.031` — TAT is the To-sensitive one, see §12 and
inhouse/docs/iterations/comparison_TIC64214215.md §7.1). Flags: `Sec`, `Sec–Ter`, `Sec–Pos`.

---

## 7. Binning (the blue “binned” series)

- **bin width** = transit full width / 10 (10 bins across T14; ≈10 min for
  TOI‑3530) in phase, aligned to the data’s phase range,
- bin value = **mean** of the points in the bin; bin error = standard
  deviation / √n,
- used for: row 1 (blue dots), all zoom panels
  (blue dots + error bars), and the feature‑position/depth read‑offs for the
  zoom centres and model scalings.  (Row 2 is the χ² model‑shift convolved‑depth
  profile, §5.2 — not the binned curve.)

---

## 8. Odd/Even, DMM and TAT tests (how they select data)

- **Odd/Even** (`_oe`): fold onto the `2·P` grid, wrap phase > 0.75 → −0.25
  side, and keep `phase < 0.25` of every same‑parity transit (both halves of
  each transit are retained). The epoch is first normalized
  (`while epoch > tmin: epoch −= P`, C++ MAIN) so the **“odd” class is the
  transit on the normalized epoch** — the engine reproduces this, giving
  TEC-identical odd/even labelling. Odd class folds on the normalized `E`,
  even on `E − P`; each is depth‑measured separately (a model-shift on
  that subset — no separate shape fit).
- **DMM** (`_dmm`): for every transit in the light curve, measure its
  individual depth (model scaled to the event, window ±1.5·T14); report
  mean/median of those depths (and collect the per‑event depths for the row‑1
  per‑event binned curves).
- **TAT** (`_tat`): full model‑shift run on the left‑side‑only points
  (phase ≤ 0 or > 0.5) and on the right‑side‑only points (0 < phase ≤ 0.5);
  the two depths and their σ’s give the asymmetry statistic and the red/green
  half‑model scalings in the Primary zoom. TAT is the **most To-dependent**
  statistic on the page — its numerator is the difference of two correlated
  ~full-depth half-transit measurements, so a sub-second epoch spread between
  independently fitted epochs can change it from 0.03 to ~1 while every other
  statistic moves < 1 % (see inhouse/docs/iterations/comparison_TIC64214215.md §7.1).

---

## 9. Worked example: TOI‑3530 / TIC 64214215 (SPOC TCE)

Built from the public SPOC products, three sectors (s55 + s75 + s82,
762 d baseline, 10 436 valid points, SPOC fit: 19 transits, SNR 14.8):

- photometry: `tess...s0055...0055vt.fits`, `tic64214215_dvt_0075.fits`,
  `tic64214215_dvt_s82.fits`
- seeds: `tess...s0055...0055dvr.xml` (DV XML: `P = 1.3570308877 d`,
  `E = 2459797.8187 BJD` = 2797.8187 in BJD−2457000, duration 1.186 h,
  depth 1832 ppm, `b = 0.749`, `rp = 0.0427`)

Canonical pages (DV‑XML seeds — the seeds the TEC pipeline uses):

| quantity | `_alt` (it2) | `_med` (it1) |
|---|---|---|
| To (BJD−2457000) | 2797.8196560 | 2797.8195375 |
| depth (fit) | 1909.1 ppm | 1945.3 ppm |
| T14 / T23 / ratio | 1.694 h / 0.641 h / 0.378 | 1.698 h / 0.636 h / 0.375 |
| sig Pri/Sec/Ter/Pos | 43.4 / **5.49** / 2.93 / 1.65 | 43.0 / **8.56** / 2.73 / 2.46 |
| Odd‑Evn / DMM / Shape / TAT | 2.91 / 1.001 / 0.0680 / 0.0055 | 1.15 / 1.006 / 0.0550 / 0.0308 |
| FA1 / FA2 / FRed | 4.68 / 1.91 / 1.11 | 4.68 / 1.90 / 1.20 |
| **pri / sec / ter / pos phase** | −0.0001 / **0.5039** / −0.2209 / 0.1909 | −0.0002 / **0.5031** / −0.2228 / 0.1916 |
| flags | Sec, Sec‑Ter, Sec‑Pos | Sec, Sec‑Ter, Sec‑Pos |
| tdepth / depsig | 1909 ppm / 44.0 ppm | 1945 ppm / 45.2 ppm |

Both fits now land within **0.05 s of To** and **0.02 % of depth** of the
TEC‑pipeline fit (the ported seeded Nelder–Mead minimiser, commit `504d71a`) —
see the agreement table below.  (Rendered 2026‑12‑15 on the current engine;
companion `<stem>.stats.json` / `.config.yaml` sidecars sit beside each page.)

The same run, with the CLI ephemeris (`--epoch 2459796.457956 --period 1.357045`,
i.e. a transit 5.4 min off the XML seed (mod P) and a +1.2 s period) — the diagnostic
`..._S75_cli_{alt,med}.pdf` pages: Pri stays at 42.5–42.7 (within ~1.5 % of the
canonical 43.4/43.0), depths within 3 % (1860/1902 ppm), and sec/ter/pos
identities and phases stay stable (sec ≈ 0.504 on both fluxes, ter ≈ −0.221;
only pos moves, ≈0.191–0.192 → ≈0.199–0.205), with the identical flag set
(`Sec`, `Sec‑Ter`, `Sec‑Pos`). So for this TCE every *conclusion* on the page
(primary strong; significant mid‑orbit feature at phase ≈ 0.50, i.e. the
pipeline's albedo/dayside candidate, `calbedo` ≈ 183–420 ppm) is seed-robust.

**Agreement with the real TEC output for this TCE** (full tables, timing and
verdict in [`inhouse/docs/iterations/comparison_TIC64214215.md`](iterations/comparison_TIC64214215.md)):

| | mine (this page) | TEC pipeline | engine vs C++ *with TEC's own model/To* |
|---|---|---|---|
| sig Pri (alt / med) | 43.4 / 43.0 | 43.33 / 42.91 | 43.31 / 43.00 (−0.03 %/+0.06 %) |
| sig Sec (alt / med) | 5.49 / 8.56 | 5.48 / 8.54 | 5.49 / 8.56 (+0.2 %/+0.01 %) |
| odd/even class depths (med) | — (zoom-scaling input) | — | −1997.06/−1893.28 vs −1997.03/−1893.27 ppm (**<0.0015 %**) |
| FA1/FA2 | 4.68 / 1.91 | 4.6827 / 1.9063 | **10⁻⁵ %** |
| verdict | primary good; significant sec @ ≈0.50 (Sec-flagged) | primary good (`primaryGd=1`); significant sec → **albedo override** (calbedo 183–420 ppm) | — |

Re-rendered **2026‑12‑15** on the current engine (the chain's own seeded
Nelder–Mead minimiser, commit `504d71a` — see the comparison doc's header note):
the engine's independent fit now lands within **0.05 s of To** / **0.02 % of
depth** of the pipeline's, so the end-to-end significance spread is **≤ 0.5 %**
(TAT ≤ 10 %, its known To-sensitivity) instead of the pre-port 2–6 %
(31–116 s epoch spread).  The right-hand column is the port-fidelity check
(C++ parity with TEC's own model/To) — sub-percent throughout.

---

## 10. File naming convention (pages)

The standalone pages are named:

```
modshift_<tic_id>_<planet_number>_<sector_run>_<detrend_option>.pdf
```

- `<tic_id>`: the 16-digit zero-padded TIC (SPOC/TEC house style, as in TEC's
  own `tess_0000000064214215_01-modshift.pdf`);
- `<planet_number>`: zero-padded (01, 02, …);
- `<sector_run>`: the sector run, e.g. `S75`;
- `<detrend_option>`: `med` (iteration 1, DV‑median conditioning) or
  `alt` (iteration 2, alternate conditioning).

The driver derives the sibling page name itself (giving the iteration‑2
file as `..._alt.pdf` writes `..._med.pdf`, and vice-versa). Variants that
differ in a second axis (e.g. CLI vs XML ephemeris) get an infix before the
detrend suffix — see the `..._S75_cli_med.pdf` / `..._S75_cli_alt.pdf`
diagnostics for TOI‑3530.

---

## 11. Parity with the C++ tool, performance, and code map

**Parity (same inputs, ground truth).** Feeding the engine *the pipeline's own
fitted model and To* (its trpzdfit file), the engine reproduces the C++
`modshift` binary's numbers in the same run: primary/secondary/tertiary
significances to **0.01–1 %**; FA1/FA2 to **10⁻⁵ %**; odd/even class depths
to **<0.0015 %** (−1997.06 vs −1997.03 ppm, etc.); ingress/egress
(TAT) depths to **<0.003 %**; feature phases to ~10⁻⁴. The 1–6 % residuals sit
only in the noisy subset statistics (DMM, sigpos, FRed) — consistent with the
engine keeping 10 435 vs the C++ 's 10 436 points in that harness (one-point
σ-window difference at JD 2459797.12–.24, the data artifact) and the
ensemble nature of those statistics.

**Performance (this TCE, same machine, hot caches).** Standalone page:
**5.75 s wall for both pages** (flux conditioning + 2 trapezoid fits + 2
statistics runs + 2 matplotlib renders; 36 s CPU multi-threaded). TEC
pipeline modshift stage: **4.32 s (it1) + 4.65 s (it2) = 8.97 s** for fit +
C++ + gnuplot per iteration, *excluding* the flux-conditioning stage that the
engine includes. So the standalone path is ≈1.6× faster than the pipeline's
modshift stage alone for one TCE — a modest gain, not an order of magnitude
(see [`inhouse/docs/iterations/comparison_TIC64214215.md`](iterations/comparison_TIC64214215.md) §8–9 for the measured breakdown and the
run-TEC-vs-use-page verdict at scale).

**Fair batch comparison — “up to the modshift page” only (2026-10-27).**
Counting the TEC chain **only up to and including the two modshift page
steps** (everything from run start through `ses_mes`, flux triage,
`modshift1` + `modshift2`; the steps after the page add ≤ 5 s in our
recorded runs): from the per-step wall times in the chain `summary.json`s
(shared 72-core node, under contention):

| batch | chain min | chain median | chain max | did not reach the page within a 1 h budget |
|---|---|---|---|---|
| 15-TCE (10-26) | 10.7 min | **18 min** | 42 min | 0/7 |
| wave-1 (10-27) | 52 s | **13 min** | 45 min | 3/12 |
| strata (10-27) | 60 s | **14 min** | 52 min | 8/25 |

`ses_mes` alone is 85–95 % of the chain total per TCE (multi-candidate
shallow targets are the ones that blow past 1 h). The in-house engine’s
entire run *is* “up to the page”: median 5.5 s, 3–19.6 s typical on the
15-TCE batch, 20–106 s on the multi-candidate/shallow corner (7 s and
31 s for anchor 64214215 and TIC 258827113 p2 re-rendered 2026-10-27).
Fair ratio: **≈ 100–200× typical, ≈ 30–500× in the slow corner, and the
chain silently drops a TCE at any fixed wall budget below its own per-TCE
cost while the in-house engine completes it** (11/37 rows hit the 1 h
timeout this week). Caveat: both sides on the same contended node —
`ses_mes` is serial and unlogged, so its wall time is the most
contention-sensitive piece (observed 2 min–40 min for similar TCEs);
quote the band, not the point.

The wrapper can now break that wall time down natively: `modshift_tess.py
--timing-out` times conditioning / trapezoid fit / page render per detrend
into a per-job `timing_p<nn>.json` (planet‑named since the F27 fix, so
concurrent candidate jobs of the same target no longer clobber each
other's stage timings), and (since 2026‑11‑06) a `substeps` section
splits each page into the five DO_SHIFT passes (main / TAT halves / OE
parity) with the outlier-keep vs correlation split, plus fit internals
(setup / minimizer / model) and the med detrend — enough to locate the cost
centre of a demanding TCE without an external profiler
([`inhouse/docs/inhouse_page_wrapper.md`](inhouse_page_wrapper.md) §3–4). And `inhouse_page_wrapper.py --timing` prints a
cost‑centre table across the batch. The heavy-tail cost centre itself (the
in-window MAD rejection, `_outlier_keep`) is memory-bounded (≤32 M-element
bands, ~0.8 GiB scratch each) and worked with bounded concurrency (2 bands
in flight, hard-capped at 4 — ~2× on the heavy tail, bit-identical, peak
~3 GiB per heavy job): see the README "When things go wrong" section and
`reproduce_evidence.md` §12 for the failure mode this prevents and the
16‑32 GiB sizing rule.

On the
15‑TCE 2min batch (production ~10‑min grid, 3 workers) the per-job
end‑to‑end wall is **3.0–19.6 s** (median 5.5 s) — flux conditioning is the
largest single stage (≈1.8 s/job), the two trapezoid fits together are
≈2.9 s/job, and the two page renders + statistics ≈2.3 s/job
(`runs/archive/inhouse_15tce_2026-10-16/TIMING_REPORT.md`; current page-parity
batch: `runs/archive/inhouse_15tce_2026-10-25_ticksfix/`).

**Model-builder = the chain's own minimiser (a self-contained port).**
`trpz_fit` ([`modshift_page.py`](../modshift_page.py) L710) was originally an independent
least‑squares objective; it is now a **verbatim port of the TEC chain's
trapezoid minimiser** — the 6 random‑start Nelder–Mead in the bounded
(logistic) space over `(To, depth, BigT, littleT/BigT)` (period fixed) in
[`inhouse/trpz_fit.py`](../trpz_fit.py), with the chain's subsampled trapezoid model and its
`1.4826·MAD`-weighted χ² likelihood, copied from [`modshift_test.py`](../../code/modshift_test.py) L48–284
+ [`pgmcmc.py`](../../code/pgmcmc.py) L816–890. Seeds and bounds mirror the chain's ioblk exactly,
and because this is the *same* algorithm the pipeline uses, the fitted
trapezoid is the chain's — the "two independent multi-start fits" delta the
pre‑port engine showed is closed. On the production grid the in-house page
now reproduces the C++ `modshift` reference to **≤ 0.01** across the core
significance stats (anchor TIC 64214215: in-house Pri **42.398** vs C++
**42.404**; the TEC report reads 42.3) and to ~0.1 on the coarser 50‑min
grid (Pri 44.621 vs 44.513). The RNG is seeded deterministically before the 6
random starts so the outcome is reproducible; the chain does not seed here,
but the anchor's χ² landscape has a clear global minimum, so the optimum is
unchanged (the `OptimizeWarning: Unknown solver options: xtol, ftol` our
scipy prints is inherited verbatim from the chain — Nelder–Mead ignores them,
not a regression).

---

## 12. Reproducibility notes

- **Environment.** Plain Python (no build step). Dependencies are `numpy`,
  `scipy`, `matplotlib`, `astropy` and `statsmodels` (the engine uses
  `statsmodels.robust.mad` as the robust σ — the pipeline's `1.4826·MAD`).
  [`pyproject.toml`](../../pyproject.toml) + the committed `uv.lock` pin the full environment;
  `bash scripts/setup_env.sh` bootstraps `.venv` and installs **exactly the
  locked versions** (`uv sync --frozen` — the lock is authoritative, no
  re-resolution beyond the pinned set), then run with `uv run python …`
  (with direnv enabled, the committed [`.envrc`](../../.envrc) auto-activates on `cd`).
- **Deterministic fit.** `trpz_fit` seeds `np.random` (a fixed constant)
  before the 6 random‑start Nelder–Mead, so a given (input, code) pair
  reproduces the same trapezoid and the same page on every run. The TEC
  chain runs this minimiser un‑seeded (non‑deterministic); the only effect of
  the in‑house seed is the order of the random starts, and the anchor's χ²
  landscape has a clear global minimum, so the optimum is unchanged.
- **Reference parity.** With TEC's own fitted model + To, the engine
  reproduces the C++ `modshift` outputs to 0.01–1 % on the core statistics,
  10⁻⁵ % on the FA thresholds and <0.0015 % on the odd/even class depths
  ([`inhouse/docs/iterations/comparison_TIC64214215.md`](iterations/comparison_TIC64214215.md) §5). End‑to‑end (own fit, same seeds) the
  self‑contained model‑builder now closes the independent‑fit delta — the page
  matches the chain to ≤ 0.01 on the core stats on the production grid (§11).
- **Batch repro & timing.** [`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py) folds the driver's
  per‑stage timing into each job's `summary.json` (and prints a cost‑centre
  table with `--timing`; [`inhouse/docs/inhouse_page_wrapper.md`](inhouse_page_wrapper.md) §3–4). A complete 15‑TCE
  2min batch run with per‐stage timings lives under
  `runs/archive/inhouse_15tce_2026-10-16/` (`summary.json` + `TIMING_REPORT.md`; the
  latest parity batch is `runs/archive/inhouse_15tce_2026-10-25_ticksfix/`).

## 13. Batch statistics CSV (`modshift_stats.csv`)

[`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py) writes, right after `summary.json`, a machine-readable
CSV of the page statistics (module spec: [`inhouse/modshift_stats_csv.py`](../modshift_stats_csv.py)):

- **One data row per TCE (per job)** — both pages are collapsed onto the
  same row: identity `tic` (16-digit), `planet` (TCE planet number),
  `sector_run` (e.g. `14-86`), then the input file names `dvt_fits` and
  `dv_xml` (DV-TCE FITS / DV XML used for the job);
- **a 15-column statistics block per page, in page order**:
  `alt_pri … alt_tat` (the `alt` page, as-delivered DV-TCE flux) followed
  by `med_pri … med_tat` (the `med` page, median-conditioned flux), all at
  full working precision (`%.10g`); a variant's block is empty when that
  page was not produced;
- **`failures`:** the flagged (red) tests across both pages, each token
  carrying its source page — `<test>-ALT` / `<test>-MED` (e.g.
  `TAT-ALT_TAT-MED` when TAT fails on both pages, `Sec-ALT` when only
  the alt page fails) — in page order (ALT before MED per test), names
  joined by underscores; `PASS` when none is flagged on either page.

The header is a `#`-comment block carrying the run timestamp, the git
commit (versioning), a description of every column, and the fail
thresholds — the reading that flags a statistic (rules mirrored from TEC,
[`code/modshift.cpp`](../../code/modshift.cpp) PLOT L984-L1024, identical to `modshift_page._flags`).
`git_dirty` is `yes` only when the working tree had uncommitted changes
to **tracked** files at write time (untracked/scratch files are ignored),
so `no` means the recorded commit exactly reproduces the run.

The per-statistic flags are:

| statistic | flagged when | statistic | flagged when |
|---|---|---|---|
| pri | `pri/fred < fa1` | sec_ter | `sec_ter > fa2` |
| sec | `sec/fred > fa1` | sec_pos | `sec_pos > fa2` |
| ter | `ter/fred > fa1` | odd_evn | `odd_evn > fa1` |
| pos | `pos/fred > fa1` | dmm | `dmm > 1.5` |
| pri_ter | `pri_ter < fa2` | shape | `shape > 0.3` |
| pri_pos | `pri_pos < fa2` | tat | `tat > fa1` |

`fa1`/`fa2`/`fred` are reference thresholds and are never flagged. The CSV
parses with standard tools (`pandas.read_csv(path, comment="#")`).

An existing batch can be re-emitted without re-running the pages:

```bash
uv run python inhouse/modshift_stats_csv.py <workdir-or-summary.json> [-o OUT.csv]
```

Regression tests: [`tests/agent/testing/test_stats_csv.py`](../../tests/agent/testing/test_stats_csv.py) (rules vs. the engine's
recorded `flags` on the 15‑TCE batch, boundary semantics, CSV structure).

## 14. Configuration (tunable parameters) — see [`configuration.md`](configuration.md)

The engine's tunable parameters ([`inhouse/config.yaml`](../config.yaml)) — the full knob
table, the `--config OTHER.yaml` override semantics, the `(parity)` markers,
and the "every run ships its resolved config" rule — live in their own file,
[`configuration.md`](configuration.md). It drives the page/statistics defined
in §5–§8 above.

