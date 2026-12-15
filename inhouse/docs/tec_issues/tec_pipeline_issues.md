# TEC pipeline — known issues, reproducibility limits, and potential bugs

Catalogue of defects and weaknesses found in the TEC (TESS SPOC) chain
([`code/`](../../../code/): `gather_tce_fromdvxml.py → dvts_bulk_resamp.py → ses_mes_stats.py →
flux_triage.py → modshift_test.py → modshift.cpp (C++)`) while building a
bit-level parity against it (Sept–Oct 2026, anchor TIC 64214215 S14‑86 and
the 15‑TCE batch).

Conventions:

- **[REPROD‑BUG]** — non‑deterministic / unreproducible behaviour, demonstrated.
- **[BUG]** — crash or wrong behaviour, reproduced in our environment.
- **[LATENT]** — fragile coupling; correct today, breaks under a small change.
- **[OPT]** — step that could be done better and isn't.
- **[DOCS]** — documentation is wrong or misleading.

Evidence lives in [`CHANGELOG.md`](../../../CHANGELOG.md), [`tests/agent/`](../../../tests/agent/), `runs/`, and the
`/tmp/opencode/chain_anchor_*` job trees. Lines cited refer to the pristine
[`code/`](../../../code/) sources (unpatched).

---

## TL;DR

| # | Issue | Class | Severity |
|---|-------|-------|----------|
| 1 | Trapezoid fit is stochastic (random starts, **no seed anywhere**); occasionally settles in a worse local minimum (anchor ALT Pri 33.4 / 40.9 vs correct 42.3) | [REPROD‑BUG] | High — reference values not reproducible |
| 2 | Minimizer tolerances (`xtol`,`ftol`) silently **ignored** by scipy Nelder‑Mead (warning, not error) | [BUG] | Medium — intended convergence control never applied |
| 3 | A full MCMC + parallel‑tempering engine ships with the chain but is **unused** for the modshift fit (plain 6× Nelder‑Mead used instead) | [OPT] | Medium — robustness + speed opportunity |
| 4 | numpy≥2: `genfromtxt` single‑row → 0‑d crash in `flux_triage` vet parse and in the **re‑run** branch of `modshift_test` (crashes on any single‑TCE output file) | [BUG] | Medium — chain cannot be re‑run on modern numpy |
| 5 | `modshift.cpp` missing `#include <cmath>` (uses `sqrt`); fresh compile fails | [BUG] | Low (known; workaround `-include cmath`) |
| 6 | `modshift.cpp` **deletes its own scratch data** (`-outfile*.dat`, `-bin*dat`, `*.gnu`) after plotting → not auditable post‑hoc | [OPT] | Low–Med |
| 7 | All I/O paths hardcoded to `/pdo/...` production mounts → chain runs only there or with patching (5 sites in required steps) | [LATENT] | Medium — portability |
| 8 | `S{sector}` hands‑off is a single implicit contract (`dvts` writes `S-1`/`S75`; `ses_mes_stats`/`modshift_test` read `tp.sector`) — a param mismatch is a silent miss | [LATENT] | Medium — caused the 2026‑10‑23 15/15 failure |
| 9 | `ses_mes_stats` hardcodes `cadPerHr = 6` (10‑min grid) while the grid is set by a *different* stage (`resamp`); wrong grid ≈ silently wrong stats (verified: 50‑min grid halves OE/sec‑depths) | [LATENT] | Medium |
| 10 | Skyline/badTimes step degenerates on single‑candidate runs: it vetoes the **transits themselves** (all in‑transit cadences exceed the MAD threshold) → trapezoid fit cannot converge, while production pages keep the transits | [BUG] | Medium — reference mode must run skyline‑off |
| 11 | Re‑run is stateful (`OVERWRITE=False`; resume "after last TIC in file", skip logic) and fragile | [LATENT] | Low–Med |
| 12 | Secondary‑depth Monte‑Carlo trials (`np.random.normal`) also unseeded → secondary stats non‑reproducible | [REPROD‑BUG] | Low (small effect) |
| 13 | `dvts_resamp` stores `pdc_flux` as group **SUM** (scale convention implicit; only self‑consistent because downstream ratios cancel it) | [LATENT] | Low |
| 14 | Docstring compile command is wrong (`-O3 … -O`, missing `<cmath>` fix) | [DOCS] | Low |
| 15 | `print('hello')` debug leftover in [`modshift_test.py`](../../../code/modshift_test.py) | [DOCS] | Trivial |

---

## 1. Reproducibility: the trapezoid fit is not deterministic

**Where.** [`modshift_test.py`](../../../code/modshift_test.py) L488 → `pgmcmc_run_minimizer(ioblk, 6)`.
[`pgmcmc.py`](../../../code/pgmcmc.py) L834–852: six independent `scipy.optimize.minimize(method=
'Nelder-Mead')` runs, each starting from a **uniform random point** in the
parameter box (L836–838 `np.random.rand(...) * (maxs - mins)`); the best
chi2 of the 6 is kept. **No `np.random.seed(...)` call exists anywhere in the
chain** (verified by grep across `code/*.py`).

**Demonstration (anchor TIC 64214215, S14‑86, product 00971).** Identical
flux, identical TCE seeds (AT: P=1.3570448251 d, E=2797.8173265,
T14=1.17546 h, depth 1942.23 ppm) — only the RNG state differs:

| run source                    | ALT Pri | note |
|-------------------------------|---------|------|
| original full‑chain run       | **33.37** | sub‑optimal minimum |
| 8 fresh re‑runs of `modshift_test 2` | 42.328–42.330 | the mode |
| 1 re‑run                      | **40.89** | intermediate minimum |

Correct value (the mode) = **42.33**, which is what the production TEC page
(42.3) and the in‑house deterministic fit (42.40) give. So production was
lucky on its draws; any TEC reference value carries an unknown
draw‑lottery. MED iteration is subject to the same mechanism (same fit loop,
`medianInputFlux` branch) — only ALT was observed flanking.

**Mitigation applied locally (user‑approved 2026‑10‑26):** a per‑TCE
`np.random.seed(20261026)` was added in [`code/modshift_test.py`](../../../code/modshift_test.py) immediately
before the fit (one line, algorithm‑neutral: identical draws every run).
With it, two independent re‑runs are bit‑identical (42.3294 ALT / 42.9170
MED, zero drift) and the wrapper's single draw *is* the reproducible
reference. Re‑production command:

```
# fresh chain (deterministic now)
.venv/bin/python code/tec_chain_wrapper.py --csv <csv> --workdir <abs> \
   --xml-dir <xmlfiles> --fits-dir <dvt-cache> --cache-dir <cache> \
   --local-only --no-skyline
# or re-draw only the fit inside an existing job dir
<jobdir>/  $ rm spoc_modshift*.txt
           PYTHONPATH=<jobdir>/teccode .venv/bin/python teccode/modshift_test.py 2
```

**Not done upstream:** the fix lives in our copy only; production TEC code
remains unseeded (AGENTS.md: report before changing; decision recorded in
[`CHANGELOG.md`](../../../CHANGELOG.md) Open items).

**Extension (2026-10-27, out-of-batch S14-86):** the non-determinism is
not confined to the trapezoid fit — a **flux-triage decision flipped
between two full chain runs on identical inputs**: TIC 461498857 p1
(8.4 ppm, 2 co-detected candidates) was `AltDetFail` in one run and
`PASS` (paged) in a re-run an hour later — same seed XML (s0014-s0050,
dvnum 00611), same DVT, same code, 12 then 4 workers
(evidence: `/tmp/opencode/chain_s14_86_ext_20261027/0000000461498857_
p1_S14-86_2min/spoc_fluxtriage_*.txt` [AltDetFail, wave 1] vs
`/tmp/opencode/chain_s14_86_retry4/0000000461498857_p1_S14-86_2min/
spoc_fluxtriage_*.txt` [PASS]). Root cause (upstream-step randomness vs
triage's own stochasticity) not yet isolated.

## 2. Fit‑implementation weaknesses

- **[BUG] Tolerances not applied.** [`pgmcmc.py`](../../../code/pgmcmc.py) L848–852 passes
  `options={'xtol':1e-5,'ftol':1e-5,'maxiter':2000,'maxfev':2000}` to
  Nelder‑Mead; scipy Nelder‑Mead uses `xatol/fatol` and *ignores*
  `xtol/ftol` (every run prints `OptimizeWarning: Unknown solver options:
  xtol, ftol`). The intended 1e‑5 convergence control is never in effect —
  fits stop on scipy defaults. Because the "best of 6" is scored on the
  (default‑tolerance) chi2, the selection itself is slightly off‑spec.
- **[OPT] The robust sampler is unused.** [`pgmcmc.py`](../../../code/pgmcmc.py) ships a full MCMC with
  optional parallel tempering (`pgmcmc_run_mcmc`, `ntemp`, swap logic at
  L297+), but [`modshift_test.py`](../../../code/modshift_test.py) calls only `pgmcmc_run_minimizer` (6 local
  Nelder‑Mead restarts). For a multimodal transit‑shape likelihood (observed
  bad minima in §1), a tempered‑MCMC or "minimize from the MCMC mode" scheme
  is strictly more robust; the machinery is already in the codebase.
- **[LATENT] Period frozen.** [`modshift_test.py`](../../../code/modshift_test.py) L460 `fixed=[1,0,0,0,0]`
  freezes the period (±0.1 d box) — fine for TCEs, but the fit then cannot
  self‑correct systematic period errors; combined with §1, a slightly off
  seed biases all five primary sigmas.
- **[LATENT] Noise estimate = `robust.mad` of the *whole* in‑use flux**
  ([`modshift_test.py`](../../../code/modshift_test.py) L431 `ioblk.normes = robust.mad(ioblk.normlc)`),
  including in‑transit points and any systematic detrend residuals: it is a
  crude error for the chi2 and for the significance (a deep transit inflates
  the "noise" estimate, mildly depressing sigmas; the C++ side recomputes
  OOT‑based sigmas later, but the *fit* itself used the biased error).
- **[REPROD‑BUG] Secondary‑depth trials unseeded.** [`modshift_test.py`](../../../code/modshift_test.py)
  L610–611 `np.random.normal(...)` Monte‑Carlo draws for secondary/FA
  statistics — same non‑determinism class as §1 (covered by our per‑TCE
  seed).

## 3. Bugs / crashes reproduced

- **[BUG] numpy≥2 0‑d array crashes (two sites).**
  1. [`flux_triage.py`](../../../code/flux_triage.py) / [`modshift_test.py`](../../../code/modshift_test.py) vet parse:
     `dataBlock = np.genfromtxt(vetFile, dtype=[int,int,int,'S1'])` returns a
     **0‑d record array for a single‑TCE vet file**; downstream indexing
     crashes. (Our production chain is single‑TCE per job → always hits this.
     Worked around job‑locally by the wrapper's `NP_PATCHES`:
     `np.atleast_1d(...)` and `fvvet[idx][0]`.)
  2. [`modshift_test.py`](../../../code/modshift_test.py) re‑run branch L317–330 (`OVERWRITE=False`): reads the
     last TIC of an existing output file; for a single‑row file
     `modTic[-1]` raises `IndexError: too many indices for array: array is
     0-dimensional` (reproduced: any re‑run over a 1‑TCE output). The chain
     therefore **cannot be re‑run on modern numpy** without first deleting
     outputs — the intended "resume" mode is broken.
- **[BUG] `modshift.cpp` does not include `<cmath>`** yet calls `sqrt`
  (e.g. L1493 `STDEV(...)/sqrt(n)`); includes at L11–15 are iostream/iomanip/
  fstream/algorithm/sstream only. Fresh compiles fail; the wrapper forces
  `-include cmath` ([`tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py) L361–364, documented in‑line).
- **[BUG] Self‑deleting scratch data.** `modshift.cpp` L1211–1215
  (`rm …‑outfile*.dat`, `rm …‑bin*dat`, `rm …‑ModShift.gnu`): after a page
  is drawn the binned/odd‑even/left‑right data files used to *compute* the
  plotted curves and statistics are deleted. Post‑hoc audit of a page
  (e.g. "why did OE come out this value?") requires re‑running the whole
  job; the page is not self‑documenting.
- **[BUG] Skyline step vetoes the signal on single‑candidate runs.**
  [`skyline_spoc.py`](../../../code/skyline_spoc.py) flags cadences whose sky count exceeds median+σ·MAD; with
  one candidate every in‑transit cadence is a loud one, so the badTimes list
  degenerates to *all transit windows*. [`ses_mes_stats.py`](../../../code/ses_mes_stats.py) then excises a
  window around each bad time → zero in‑transit points → the trapezoid fit
  cannot converge (reproduced in‑house as `KeyError(conv_ppm)`; documented in
  [`inhouse/dvt_fluxes.py`](../../dvt_fluxes.py) module docstring and
  `runs/archive/tecref_10-16-2026/README.md` "Local sky caveat"). The production
  pages for the same runs *keep* the transits (pri ≈ 42), i.e. production
  effectively does not excise — so the faithful local condition is
  skyline‑off (wrapper `--no-skyline`), which is now also the reference mode.

## 4. Latent couplings (correct today, fragile by construction)

- **[LATENT] `S{sector}` is an implicit, dual‑sided contract.**
  [`dvts_bulk_resamp.py`](../../../code/dvts_bulk_resamp.py) writes `spocvet/{tecdir}/S{0:02d}/…` with sector =
  `tp.sector`, *or* `-1` for multi (`S-1`); [`ses_mes_stats.py`](../../../code/ses_mes_stats.py) L304 and
  [`modshift_test.py`](../../../code/modshift_test.py) L310/L407 read with `SECTOR = tp.sector`. Any
  mismatch (e.g. `sector=14` for a federated run while dvts writes `S-1`) is
  a **silent file miss**: no data, no vet line, TCE drops. This broken
  pairing was one half of the 2026‑10‑23 15/15 failure (the other half being
  per‑sector product resolution against federated products).
- **[LATENT] Grid cadence is implicit.** [`ses_mes_stats.py`](../../../code/ses_mes_stats.py) L326 hardcodes
  `cadPerHr = 6` (i.e. assumes exactly a 10‑minute point grid); the actual
  grid is set by a different stage (`tp.resamp`: 5 for single‑sector 2‑min
  inputs, 1 for federated already‑10‑min DVTs — [`tec_make_params.py`](../../../code/tec_make_params.py)
  L61/L86). A mis‑pairing (e.g. resamp 5 on a 10‑min fed DVT → 50‑min grid)
  silently changes every window‑based statistic — verified on the anchor:
  50‑min points give Sec 10.14 / OE 2.67 vs correct Sec 5.5–5.8 / OE
  3.15–3.27 (≈2× depth‑search suppression). No error, no warning.
- **[LATENT] SES data gates + gap excision.** [`ses_mes_stats.py`](../../../code/ses_mes_stats.py) L500–523:
  data blocks around gaps > 7 days are *deleted* and the series is truncated
  at the last valid time; otherwise the run is refused unless
  `n(vd)>200 ∧ P>0.3 d ∧ width<0.2 P ∧ validFrac>validFrac`. All thresholds
  are undocumented in the chain and interact with the federation gap pattern —
  a DVT with one long gap can silently lose a visit's worth of data before
  any statistic is computed.
- **[LATENT] `dvts_resamp` scale convention.** The h5d `pdc_flux` is the
  group **sum** over `resamp` (documented in the in‑house port
  `inhouse/dvt_fluxes.py::_resamp_dvts`), so the field's magnitude depends on
  `resamp`; consumers survive only because they form ratios/normalized
  quantities. Any future consumer expecting flux≈1.0 breaks.
- **[LATENT] Stateful re‑run.** [`modshift_test.py`](../../../code/modshift_test.py) L311/L317–330:
  `OVERWRITE=False`, resume at "last TIC already in the file". Combined with
  §3's 0‑d crash, re‑processing is effectively unsupported.
- **[LATENT] Network in "local" steps.** [`skyline_spoc.py`](../../../code/skyline_spoc.py),
  [`federate_knownPWtce.py`](../../../code/federate_knownPWtce.py), [`federate_toiWtce.py`](../../../code/federate_toiWtce.py) import
  `toidb_federate` (remote TOI DB). In a local batch these either hang or
  fail; the wrapper treats them as optional with a 30 s cap — but a chain run
  *without* such a cap can stall indefinitely.

## 5. Steps that could be optimized (and aren't)

1. **Fit search**: 6 fixed local restarts → tempered MCMC already in
   [`pgmcmc.py`](../../../code/pgmcmc.py) (§2), or ≥ the 20‑restart budget scaled by dimension; the
   current "best‑of‑6 from uniform random starts in a ±10× depth box" is what
   §1's bad draws exploit.
2. **Apply the intended tolerances**: switch options to `xatol/fatol` (one
   line) so the 1e‑5 convergence control actually works.
3. **Deterministic references**: one `np.random.seed(...)` per TCE (already
   shown neutral to results) makes the whole chain re‑runable — currently
   only our copy has it.
4. **Auditable pages**: keep `-bin*dat`/`-outfile*.dat` (or write the fit
   model + binned table into the page's data block) instead of `rm`-ing them
   (§3).
5. **Grid contract**: express the cadence assumption once
   (`cadPerHr = f(tp.resamp, base cadence)`) instead of hardcoding 6 next to
   a `resamp` set in another file (§4).
6. **Re‑run mode**: `OVERWRITE`/resume logic is both broken (numpy 0‑d) and
   unnecessary — a plain overwrite per TCE is simpler and correct.
7. **`modshift_test`**: drops the `print('hello')` debug (L417); uses
   `robust.mad` on *out‑of‑transit* flux (or the C++'s OOT sigma) for the
   fit's error instead of the whole series (§2).
 8. **SES wall time**: `ses_mes_stats` on the federated S1‑69 / S14‑86
   series needs **>10 minutes per TCE** on our node (2026‑10‑26 batch: 7 of
   15 TCEs exceeded a 600 s wall cap under 6‑worker CPU contention; the
   completed ones took 132.9–590.8 s, i.e. one barely survived). The
   per‑visit work is serial and unlogged, so a wall budget shorter than the
   per‑TCE cost aborts mid‑SES and *silently drops the TCE* (no page, no vet
   line, no error in the usual sense) — any operator must set the step
   budget well above the observed maximum (the wrapper now exposes
   `--req-timeout`/`--opt-timeout` for exactly this).

  9. **SES wall time, worse corner (2026-10-27, S14-86 out-batch)**:
     multi-candidate targets with shallow signals push `ses_mes` *past a
     full hour budget* -- TIC 219788862 (2 candidates, 25 ppm, 1.0 d) and
     TIC 259002982 (4 candidates, P=98.9 d) exceeded the 3600 s request
     timeout in **both consecutive waves** (48-67 min wall; empty
     `ses_mes.log`; no triage output at all), while borderliner 461498857
     (2 candidates, 8.4 ppm) passed only in the slower, less-contended
     wave (see the 2026-10-27 extension in section 1). Pattern: `ses_mes` cost grows
     with the number of co-detected candidates on a weak signal; the step is
     serial and unlogged, so the stall cannot be attributed. Any run of a
     multi-candidate TCC list must budget accordingly (or the step needs
     per-visit logging upstream).

## 6. What we run locally (adaptations, all job‑scoped)

Per AGENTS.md ("report before changing TEC"), the pristine chain is run
through [`code/tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py), which per job:

- stages production layout from federated products (one DVT + one XML per
  run; params mirror the [`tec_make_params.py`](../../../code/tec_make_params.py) multi‑branch:
  `sector=-1 / tecdir=sectorS1-S2 / resamp=1`);
- remaps the five `/pdo/…` sites to the job dir (L109–119 region of the
  wrapper + `pat1..pat3` in `stage_job`);
- applies two numpy‑compat fixes to the **job copy only**:
  `np.atleast_1d(genfromtxt(vetFile, …))` and `fvvet[idx][0]`
  (`NP_PATCHES`, with in‑comment rationale) — repo source untouched;
- compiles `modshift.cpp` with `-std=c++11 -Wno-unused-result -O3 -include
  cmath` (works around the missing `#include <cmath>`);
- caps the TOI‑DB‑dependent optional steps at 30 s (configurable via
  `--opt-timeout`; the 600 s required‑step budget is `--req-timeout` —
  both must be set above the observed per‑TCE `ses_mes` wall time, §5.8)
  and supports `--no-skyline` (the faithful reference condition, §3);
- and contains the user‑approved per‑TCE RNG seed in [`code/modshift_test.py`](../../../code/modshift_test.py)
  (the **single** TEC‑source modification in the repo; see CHANGELOG
  2026‑10‑26 entry and Open item 2 for the open upstream question).

---

## Evidence index

| Claim | Evidence |
|-------|----------|
| §1 stochastic fit | [`pgmcmc.py`](../../../code/pgmcmc.py) L816–859; [`modshift_test.py`](../../../code/modshift_test.py) L488; draw table in [`CHANGELOG.md`](../../../CHANGELOG.md) (2026‑10‑26); repro: "re‑draw only the fit" block above; 10 draws logged in `/tmp/alt_*.log`, `/tmp/seedA/B_*.log` |
| §1 conditioning ruled out | in‑house `make_fluxes` alt vs chain SES `altDetrend`: mean\|Δ\|=3.6e‑08, corr 1.0, n=10439 (2026‑10‑26 session, anchor) |
| §1 production parity | `data/tec-s1086-0000000064214215-00001_dvm_modshift.pdf` (42.3/5.83/2.91/1.56/3.27); `runs/archive/tec_chain_15tce_2026-10-16/0000000064214215_S14-86_2min/spoc_modshift_row_{med,alt}.txt` |
| §2 ignored tolerances | [`pgmcmc.py`](../../../code/pgmcmc.py) L848–852; `OptimizeWarning: Unknown solver options: xtol, ftol` in every `steps/modshift{1,2}.log` |
| §3 numpy 0‑d | `NP_PATCHES` in [`code/tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py); reproduced `IndexError` trace in `/tmp/alt_rerun_*.log`; [`modshift_test.py`](../../../code/modshift_test.py) L317–330 |
| §3 `<cmath>` | `modshift.cpp` L11–15 vs L1493; [`tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py) L361–364 |
| §3 self‑deletion | `modshift.cpp` L1211–1215 |
| §3 skyline degeneracy | [`inhouse/dvt_fluxes.py`](../../dvt_fluxes.py) docstring (repro `KeyError(conv_ppm)`); `runs/archive/tecref_10-16-2026/README.md` §Local sky caveat; [`skyline_spoc.py`](../../../code/skyline_spoc.py) L99–126 |
| §4 S{sector} | [`dvts_bulk_resamp.py`](../../../code/dvts_bulk_resamp.py) `S{0:02d}` write; [`ses_mes_stats.py`](../../../code/ses_mes_stats.py) L304; [`modshift_test.py`](../../../code/modshift_test.py) L310/L407; 2026‑10‑23 failure: `runs/archive/tec_chain_15tce_2026-10-23/README.md` |
| §4 cadence | [`ses_mes_stats.py`](../../../code/ses_mes_stats.py) L326; [`tec_make_params.py`](../../../code/tec_make_params.py) L61/L86; 50‑min degeneration A/B in `inhouse/dvt_fluxes.py::_auto_resamp` docstring |
| seed fix + validation | per‑TCE seed in [`code/modshift_test.py`](../../../code/modshift_test.py) (commit `0cec43e`); [`tests/agent/parity/tec_ref_verify_anchor.py`](../../../tests/agent/parity/tec_ref_verify_anchor.py), [`tests/agent/parity/tec_ref_compare_15tce.py`](../../../tests/agent/parity/tec_ref_compare_15tce.py); `/tmp/opencode/chain_anchor_seeded/` (deterministic: two re‑runs bit‑identical at 42.3294/42.9170) |
| §5.8 SES wall time | `/tmp/opencode/chain_15tce_seeded/summary.json` (7× `ses_mes` FAIL, `rc=None`, `wall_s≈600.01`; completed jobs 132.92–590.77 s per `summary.json`); `steps/ses_mes.log` of 12938488 (cut mid‑detrend, `fluxts_conditioning.py:40` warning) |
