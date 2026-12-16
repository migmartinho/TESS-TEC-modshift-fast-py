# How to run the TEC (TESS-ExoClass) pipeline — inputs, steps, outputs

Reference doc for running the TESS-ExoClass (TEC) pipeline — in particular its
**modshift stage**, which produces the `tess_<tic>_<pn>[-_med]-modshift.pdf`
pages and the `spoc_modshift[_med]_*.txt` statistic tables. Written for the
S75 run (TIC 64214215 / TOI-3530); the same steps apply to any sector.
Companion to [`inhouse/docs/iterations/comparison_TIC64214215.md`](iterations/comparison_TIC64214215.md).

> **Running it locally (2026-10-26 onward, official reference path):**
> [`code/tec_chain_wrapper.py`](../../code/tec_chain_wrapper.py) runs the chain **as-is** per job (federated
> products, production multi-sector params), in the reference condition
> `--no-skyline`, with per-step wall caps `--req-timeout` / `--opt-timeout`
> set above the per-TCE `ses_mes` wall time, and a user-approved per-TCE RNG
> seed in [`code/modshift_test.py`](../../code/modshift_test.py) (the only TEC-source change). See
> [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](tec_issues/tec_pipeline_issues.md) §1/§5.8/§6 and
> [`inhouse/docs/iterations/decision_inhouse_vs_tec.md`](iterations/decision_inhouse_vs_tec.md). The manual per-sector steps
> below document the production sequence itself ([`code/tec_commands.dat`](../../code/tec_commands.dat)).

## 1. What the pipeline is

TEC is a per-sector batch pipeline that vetts **every** SPOC Threshold
Crossing Event (TCE) and known planet (TOI): it re-conditions the fluxes,
re-fits transits, and runs a battery of independent tests (skyline,
self-match, MES statistics, flux triage, **model-shift (modshift)**, Sweet
search, centroid form, ranking) before merging results into the T-EV
catalogs. It runs in production on a cluster over `/pdo/spoc-data` (the
per-sector data directories are listed in [`code/tec_datafile_paths.dat`](../../code/tec_datafile_paths.dat)) with
`parallel -n 20` jobs per stage.

The canonical command sequence (from [`code/tec_commands.dat`](../../code/tec_commands.dat)):

```bash
git clone https://github.com/christopherburke/TESS-ExoClass.git
python gather_tce_fromdvxml.py     # TCE seeds (from DV XMLs) -> sector*_tce.h5
python dump_tce_info.py
python dvts_bulk_resamp.py         # resample SPOC _dvt.fits -> tess_dvts_*.h5d
python skyline_spoc.py
python selfMatch_spoc.py
python federate_toiWtce.py         # TOI federation
python tpf_bulk_resamp.py
seq 0 19 | parallel -n 20 python ses_mes_stats.py -w {}   # SES/MES stats + smoothn detrend
python flux_triage.py              # -> spoc_fluxtriage_*.txt
python modshift_test.py 1          # <<< iteration 1: DV-median (LC_DETREND) flux
python sweet_test.py
python grab_flxwcent.py
python modump_check.py
python gen_twexo.py
python modshift_test.py 2          # <<< iteration 2: alternate (altDetrend) flux
seq 0 19 | parallel -n 20 python centroid_form_basic.py -w {}
python rank_tces.py
seq 0 19 | parallel -n 20 python merge4tev.py -w {}
```

**Iteration 1 vs 2** (the two modshift pages): the pipeline re-runs the
trapezoid fit *and* the model-shift statistics **twice per target**, on two
different conditionings of the same photometry:

| iteration | input flux | stats file | page |
|---|---|---|---|
| 1 | `1 + LC_DETREND` (DV-median detrend) | `spoc_modshift_med_{tecfile}.txt` | `tess_<tic>_<pn>_med-modshift.pdf` |
| 2 | `altDetrend` (SES/smoothn edge-detrend of PDCSAP) | `spoc_modshift_{tecfile}.txt` | `tess_<tic>_<pn>-modshift.pdf` |

Both use the **same fixed period** (the DV-XML/TCE-seed period) and the same
epoch seed; they land at slightly different `To`, which is why the two pages
differ slightly.

### 1.1 Pipeline flow — TEC chain (modshift path)

One TCE job through the production chain, as executed by the reference
wrapper [`code/tec_chain_wrapper.py`](../../code/tec_chain_wrapper.py) (steps in `CHAIN` order). Colour key:
**inputs** blue/teal, **required stages** grey, **C++ engine** red,
**optional/context steps** dashed purple (best-effort, and — verified — none
of them feeds the modshift statistics), **intermediate artifacts** amber,
**final outputs** bold green. `flux_triage` is a veto gate: a FAIL line means
the TCE is dropped with **no modshift page** (a genuine TEC decision;
[`code/tec_chain_wrapper.py`](../../code/tec_chain_wrapper.py) reports such jobs `ok-vetted-out`).
`modshift_test 1/2` each run the trapezoid fit in Python and hand the result
to the C++ `modshift` binary, which computes the statistic rows (chi-square
Pri/Sec/Ter/Pos, OE, DMM, Shape, siglr, FA1/FA2, FRed) and draws the gnuplot
PDF.

```mermaid
flowchart TB
    classDef inData fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a;
    classDef inSeed fill:#ccfbf1,stroke:#0f766e,color:#134e4a;
    classDef ctxIn fill:#e0e7ff,stroke:#4f46e5,color:#312e81;
    classDef mod fill:#f1f5f9,stroke:#475569,color:#0f172a;
    classDef cpp fill:#fee2e2,stroke:#dc2626,color:#7f1d1d;
    classDef opt fill:#f3e8ff,stroke:#9333ea,color:#581c87,stroke-dasharray:5 5;
    classDef gate fill:#ffedd5,stroke:#ea580c,color:#7c2d12;
    classDef data fill:#fef9c3,stroke:#ca8a04,color:#713f12;
    classDef out fill:#bbf7d0,stroke:#15803d,color:#052e16,stroke-width:2px;

    subgraph IN["INPUTS - SPOC products, one DVT + one DV XML per TCE per run"]
        DVT2["SPOC 2-min DVT<br/>_dvt.fits (federated)"]:::inData
        DVX["SPOC DV XML<br/>_dvr.xml - ephemeris seeds"]:::inSeed
    end
    subgraph CTX["EXTERNAL CONTEXT (optional)"]
        TOI["TOI / known-planet caches<br/>knownP and knownTOI"]:::ctxIn
        SKYI["skyline badTimes<br/>off in reference mode"]:::ctxIn
    end
    subgraph REQ["REQUIRED CHAIN - per TCE job"]
        GA["gather_tce_fromdvxml"]:::mod
        DV["dvts_bulk_resamp"]:::mod
        SE["ses_mes_stats<br/>smoothn detrend + MES stats"]:::mod
        TA{"flux_triage<br/>PASS?"}:::gate
        M1["modshift_test 1<br/>trapezoid fit + stats<br/>median LC, iteration 1"]:::mod
        C1["modshift - C++ binary<br/>chi-square stats + gnuplot page"]:::cpp
        M2["modshift_test 2<br/>trapezoid fit + stats<br/>altDetrend, iteration 2"]:::mod
        C2["modshift - C++ binary<br/>chi-square stats + gnuplot page"]:::cpp
    end
    subgraph OPT["OPTIONAL CONTEXT STEPS (best effort - none feeds modshift stats)"]
        SK["skyline_spoc"]:::opt
        FK["federate_knownPWtce"]:::opt
        SM2["selfMatch_spoc"]:::opt
        DR["get_dv_report_page"]:::opt
        FO["federate_toiWtce"]:::opt
        TP2["tpf_bulk_resamp"]:::opt
        DI["dump_tce_info"]:::opt
        SW["sweet_test / grab_flxwcent<br/>modump_check / gen_twexo"]:::opt
        DOWN["beyond modshift, full production only:<br/>centroid_form_basic, rank_tces, merge4tev<br/>(T-EV catalogs)"]:::opt
    end
    subgraph ART["INTERMEDIATE ARTIFACTS (per TCE)"]
        TCEA[["sector*_tce.h5 / .txt seeds"]]:::data
        DVA[["tess_dvts_*.h5d"]]:::data
        SEA[["tess_sesmes_*.h5d<br/>altDetrend"]]:::data
        FTA[["spoc_fluxtriage_*.txt"]]:::data
        FITA[["trapezoid fit records<br/>tess_trpzdfit_*"]]:::data
    end
    subgraph OUT["OUTPUT (per TCE)"]
        PM["MED modshift page - PDF<br/>+ spoc_modshift_med_*.txt row"]:::out
        PA["plain modshift page - PDF<br/>+ spoc_modshift_*.txt row"]:::out
        VETO["TCE vetoed<br/>no modshift page"]:::gate
    end

    DVX --> GA
    DVX --> DI
    GA --> TCEA
    DVT2 --> DV
    TCEA --> DV
    TCEA --> SE
    DVA --> SE
    SKYI -.-> SE
    SE --> TA
    TA --> FTA
    TA -->|PASS| M1
    TA -->|PASS| M2
    TA -.->|FAIL| VETO
    TCEA --> M1
    DVA --> M1
    FTA --> M1
    M1 --> FITA
    FITA --> C1
    C1 --> PM
    TCEA --> M2
    SEA --> M2
    FTA --> M2
    M2 --> FITA
    FITA --> C2
    C2 --> PA
    M1 -.-> SW
    SW -.-> M2
    GA -.-> DI
    TOI -.-> SK
    TOI -.-> FK
    TOI -.-> SM2
    TOI -.-> FO
    DVA -.-> TP2
    TCEA -.-> DR
    C2 -.-> DOWN
```

Notes on the flow:

- The **required backbone** is `gather → dvts → ses_mes → flux_triage →
  modshift_test 1 → modshift_test 2`; every other step in the `CHAIN` list
  above is optional, and a skipped/failed optional step does not block the
  pages.
- `flux_triage` reads the MES/SES statistics (from `ses_mes_stats`) plus the
  seeds and writes a per-planet PASS/FAIL verdict — that line is the only
  chain decision that removes a TCE from the modshift output.
- `modshift_test 1` consumes `tess_dvts` (the `1 + LC_DETREND` conditioning),
  `modshift_test 2` consumes `tess_sesmes` (`altDetrend`); both also read the
  seeds (`sector*_tce.h5`) and the flux-triage line.
- See [`inhouse/docs/modshift_page.md`](modshift_page.md) §0 for the **in-house** engine's flow,
  which mirrors this backbone one-to-one (minus the C++ binary).

## 2. Inputs needed

### Per sector (all stages)

| input | source |
|---|---|
| SPOC 2-min DV time series (flux) — **one file per TCE per run**, the run's sector range (e.g. `sNNNN-sNNNN`) folded into a single "federated" product: `tess…sNNNN-sNNNN-<TIC>_<NNNN>_dvt.fits` (e.g. `tess2019199201929-s0014-s0086-0000000277507814-00971_dvt.fits`) | MAST SPOC release; in production under `/pdo/spoc-data/sector-NNN` (sector→path + work-chunk map in [`code/tec_datafile_paths.dat`](../../code/tec_datafile_paths.dat)). Note: the range *is* the federation — single‑sector `-sNNNN-` DVTs are **different files with different content**, not chunks of this one |
| SPOC DV XML: `…sNNNN-sNNNN-<TIC>_<NNNN>_dvr.xml` (ephemeris seeds: P, E, duration, depth, b, rp, …) — the paired product above, also one per TCE per run | MAST SPOC release |
| Per-run TCE seed catalog: `<tecfile>_tce.{h5,txt}` — written by [`gather_tce_fromdvxml.py`](../../code/gather_tce_fromdvxml.py) **from the DV XML above**; the *only* TCE parameter source the modshift stage consumes (period — fixed — epoch, duration, depth, b, rp) | derived (the DV XML of this run) |
| TOI/known‑planet match context: `knownP_cache.pkl`, `knownTOI_cache.pkl` (period+phase matchers, [`toidb_federate.py`](../../code/toidb_federate.py); [`federate_knownPWtce.py`](../../code/federate_knownPWtce.py) / [`federate_toiWtce.py`](../../code/federate_toiWtce.py) / [`selfMatch_spoc.py`](../../code/selfMatch_spoc.py)) — used by the vet/federation/ranking stages (skyline, rank, T‑EV merge), **not** by the modshift statistics | a distinct known‑planet source (TOI DB/caches), *not* this TCE's SPOC release |

### Per TCE, for the modshift stage specifically

| input | produced by | used for |
|---|---|---|
| `sector-NN_YYYYMMDD_tce.h5` | [`gather_tce_fromdvxml.py`](../../code/gather_tce_fromdvxml.py) | seeds: period (fixed), epoch, duration, depth, stellar parameters |
| `spoc_fluxtriage_sector-NN_YYYYMMDD.txt` | [`flux_triage.py`](../../code/flux_triage.py) | the list of TCEs that pass flux triage (only these get the modshift stage) |
| `spocvet/{tecdir}/S{NN}/{epic/1000:04d}/{tic:04d}/tess_dvts_*.h5d` | [`dvts_bulk_resamp.py`](../../code/dvts_bulk_resamp.py) | resampled flux columns (`LC_INIT`, `LC_DETREND`, PDCSAP) |
| `…/tess_sesmes_*.h5d` | [`ses_mes_stats.py`](../../code/ses_mes_stats.py) (+ [`tec_detrend.py`](../tec_detrend.py)) | the **`altDetrend`** column (smoothn edge-detrend, in-transit points de-weighted) — the iteration-2 flux |
| `modshift` (C++ binary) | compiled from [`code/modshift.cpp`](../../code/modshift.cpp) | the statistics + the gnuplot page |
| [`tec_used_params.py`](../../code/tec_used_params.py) + sector config | per-sector run setup | `sector`, `tecdir`, `tecfile`, `resamp = 5`, data prefixes |

### Software environment

- Python 3 with `numpy`, `scipy`, `h5py`, `statsmodels`, `matplotlib`
  (+ the bundled `pgmcmc` in [`code/`](../../code/)), `astropy` for the FITS products.
- `g++` (≥11) to compile `modshift.cpp`; `gnuplot` for the page; `sort`,
  `parallel` (GNU) for the batch stages.
- NumPy version matters for one legacy re-run path (see §5, note 5).

## 3. What one TCE's modshift stage actually does

`python modshift_test.py {1|2}` loops over every triage-passing TCE; for the
TIC 64214215 run, per TCE:

1. **Seeds in** — from the TCE h5: epic/planet, **fixed period**
   (`ioblk.fixed[0] = 1`), epoch seed, duration, depth, r★, logg, …
2. **Flux in** — valid (finite) points of the iteration's flux column
   (`altDetrend[idxGd]` for it2, `1 + LC_DETREND` for it1) with their times,
   cadence = median step of the kept points.
3. **Trapezoid fit** (`pgmcmc` χ² minimizer, *not* MCMC): free
   **To, depth, BigT (T14), littleT (T23)**; period fixed; `fitregion = 4.0`
   (fit |phase| < 4·T14/P); `samplen = 15` (model subsampled: 15 points per
   cadence interval — the model file is that box-averaged trapezoid); σ =
   robust MAD; 6 random-start minimizations; bounds on To/depth/BigT/littleT.
   Output: `tess_trpzdfit_<tic>_<pn>_{1|2}.txt` = `time, flux−1, model−1`
   (flux relative to 1.0; **model relative to its base 1.0 → baseflux = 0.0**).
   The pgmcmc state at start is pickled to
   `modshift_{1|2}_runstart.{pkl,hd5}` (a debug snapshot, not the result).
4. **C++ model-shift** —
   `modshift <trpzdfit.txt> <pngprefix> <tic>_<pn> <period> <To> 1`:
   - `DO_SHIFT()`: scale the model to the data (one scalar, `MODSCALE =
     Σ(fx·mo)/Σ(mo²)`), then shift-scan the model by phase and score every
     position by χ² improvement `conv = tdepth·(χ²−χ²med)/(χ²inlow−χ²med)`;
     the primary, then the strongest secondary/tertiary/positive features are
     read off that profile, with exclusion windows (2×T14 for the primary
     band; 4×/6×T14 windows for ter/pos searches).
   - `TAT()`, `OE()`, `DMM()` sub-tests on left/right, odd/even and
     per-transit subsets (each = a model-shift measurement on a subset).
   - `χ²med` **pool**: all points outside a fixed `2·(tstart…tend)` band around
      the found primary *and* secondary (each band with its +P and −P wrap
      copies); the C++ `widthfac` while-loop (start 2.00, decrement once per
      pass) is a shrink-until-10%-of-n safety valve that in practice never
      triggers (the first pass already holds ≫10 % of the data). `FRed` =
      coherence of that OOT pool.
   - stdout: 17 values — `sigpri sigsec sigter sigpos sigoe DMM Shape siglr
     FA1 FA2 FRed priPhase secPhase terPhase posPhase secDepth depsig`.
   - `PLOT()` → gnuplot one-page PDF under the pngprefix (stat table +
     full-phase + folded-average + six zoom panels), sorting/cleaning its
     `-outfile2/3.dat` profile files (on re-run it `rm`s the basenames' old
     `.dat` first).
5. **Decisions** — the driver turns the numbers into pass/fail reasons:
   - `primaryGd` / `primaryBdRsn`: primary OK unless
     `sigpri/FRed < FA1` (r1) or `sigpri − sigter < FA2` (r+2) or
     `sigpri − sigpos < FA2` (r+4); `FRed == 0` forces bad (r8).
   - `secondaryGd` / `secondaryBdRsn`: same tests on the secondary.
   - **albedo override**: if a significant secondary exists near mid-orbit,
     its depth is interpreted as stellar albedo — `secOvrRid`,
     `secOvrRidRsn` (reason 2 = albedo), and `calbedo` percentiles (p5/p50)
     are written — this is how a phase-0.5 feature is *not* a false-alarm
     companion.
6. **Hail-mary**: if the C++ call fails, retry once with **P/2** (halved
   period); failing that the TIC goes on the `badTic` list.
7. **Row out** — appended to `spoc_modshift[_med]_{tecfile}.txt`:
   `tic pn <the 17 C++ values> primaryGd primaryBdRsn secondaryGd
   secondaryBdRsn secOvrRid secOvrRidRsn calbedo_p5 calbedo_p50`.

## 4. Outputs (per TCE, modshift stage)

| artifact | meaning |
|---|---|
| `spoc_modshift_{tecfile}.txt`, `spoc_modshift_med_{tecfile}.txt` | the two statistics + decision rows (one line per TCE; columns above) |
| `tess_<tic>_<pn>-modshift.pdf`, `tess_<tic>_<pn>_med-modshift.pdf` | the two TEC pages (this is the reference the standalone page replicates) |
| `tess_trpzdfit_<tic>_<pn>_{1|2}.txt` | time / flux−1 / model−1 — the exact fluxes + fitted trapezoid the C++ ran on |
| `modshift_{1|2}_runstart.{pkl,hd5}` | pgmcmc state at fit start (debug snapshot; contains seeds, ioblk config) |
| `<basename>-outfile{1,2,3}.dat`, `-binned2*.dat`, `-bininput*.dat`, `ModShift.gnu` | C++ shift-scan profiles + gnuplot script (intermediate; re-runs clean the basenames' `.dat`) |

## 5. Notes and gotchas (learned by running it locally)

1. **Paths are baked in.** [`modshift_test.py`](../../code/modshift_test.py) references
   `/pdo/users/cjburke/spocvet/{tecdir}` and a hard-coded `modshift` binary
   path. A local run means copying the script and `sed`-rewriting those two
   (exactly what was done for the S75 local run: `modshift_local.py` with
   `/tmp` paths). [`tec_used_params.py`](../../code/tec_used_params.py) (in [`code/`](../../code/)) carries the sector
   (`75`), `tecdir` (`sector75`), `tecfile` (`sector-75_20240320`),
   `resamp 5` — one instance per sector run.
2. **Compile line**: `g++ -std=c++11 -Wno-unused-result -O3 -o modshift
   modshift.cpp`. On a modern toolchain `std::erfc` may not resolve without
   `<cmath>` in scope — an `-include mathfix.h` shim (17 bytes:
   `#include <cmath>`) fixes it (see `mathfix.h` in the local run dir).
3. **C++ frame conventions**: phases are reported in (−0.25, 0.75]; the
   driver's `while(epoch > data[0].time) epoch -= period;` shifts the epoch by
   a whole period before the odd/even test — the OE "odd" class is the transit
   on the *normalized* epoch. The standalone engine reproduces both.
4. **Model baseline**: the C++ reads the trpzdfit file **as-is**: flux is
   relative (OOT ≈ 0 but not exactly), the model is relative with base 0.0 →
   `baseflux = MODE(model) = 0.0`. `MODSCALE` and all depths are measured
   against *that* baseline — offsetting the flux by its own median first
   biases every depth by ~offset·Σ(model) (a few percent here).
5. **NumPy ≥ 2 re-run crash**: on re-run (with an existing
   `spoc_modshift*.txt`) the driver does
   `np.genfromtxt(fileOut, dtype=[…27 fields…])` and indexes
   `dataBlock['f0'][-1]`; on a one-row output file NumPy 2.x returns a 0-d
   array → `IndexError`. The production first-run path (file absent → open
   `'w'`) is unaffected. Workaround: delete the two `spoc_modshift*.txt`
   before a re-run (as was done for the local timing runs), or patch the
   re-run branch with `np.atleast_1d(...)`.
6. **Determinism check**: re-running `modshift_test.py {1|2}` on the same
   inputs reproduced the production rows to the 4th–5th significant figure
   (it1 `sigpri` 42.90570 vs production 42.90556; it2 43.33023 vs 43.32966) —
   the multi-start fits land on the same minimum here; do not assume that for
   pathological light curves (the period-halved hail-mary exists exactly
   because some do not).
7. **Cost per TCE (one modern workstation, hot caches)**: iteration ≈
   4.3–4.7 s each (trapezoid fit + C++ statistics + gnuplot page). Flux
   conditioning (resample + detrend) is a separate earlier stage. In
   production this is amortized over all TCEs of the sector across 20
   parallel chunks.

## 6. The standalone alternative (for reference)

[`inhouse/modshift_tess.py`](../modshift_tess.py) + [`inhouse/modshift_page.py`](../modshift_page.py) reproduce the two TEC pages
(and their numbers, to well inside the fit's own parameter uncertainties —
see [`inhouse/docs/iterations/comparison_TIC64214215.md`](iterations/comparison_TIC64214215.md)) from public SPOC products with
**no** C++ build, **no** gnuplot, **no** `/pdo`, and **no** other pipeline
stages:

```bash
# from the repo root
uv run python inhouse/modshift_tess.py \
  --dvt <s55 vt.fits> <s75 dvt.fits> <s82 dvt.fits> \
  --dvxml <SPOC dvr.xml> \
  -o inhouse/pages/modshift_0000000064214215_01_S75_alt.pdf
# -> inhouse/pages/modshift_0000000064214215_01_S75_alt.pdf   (iteration 2)
# -> inhouse/pages/modshift_0000000064214215_01_S75_med.pdf   (iteration 1)
```

It does **not** produce the decision layer (albedo override, twexo, skyline,
rank…), and at scale it is only ≈1.6× faster for one TCE — so: run TEC when
you have an environment and want the full vetting; use the standalone page
when you want just the page, with no pipeline, on any machine.
