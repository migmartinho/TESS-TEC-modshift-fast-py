# Production port — pre-deployment review (2026-11-19)

**Purpose.** Final comprehensive review of the in-house modshift port
(`inhouse/*.py`, ~9.7 kloc) before it replaces the TEC stage counterpart for
generating the modshift page + statistics, in the search for logic bugs,
failure-mode weaknesses, and sub-optimized routines.

**Policy (agreed with the project owner, 2026-11-19):**
- **Report-first, then fix.** This pass makes **zero production-code
  changes**. Every finding gets severity, file:line, evidence, and a
  recommended action. Fixes happen later, per finding, on their own branch,
  each re-validated on the 1k parity suite.
- [`code/`](../../code/) + [`doc/`](../../doc/) (TEC ground truth) are **read-only**. Anything that looks
  like a TEC-side defect is reported as an observation, never "fixed".
- TEC/production remains the statistical ground truth (barring confirmed
  TEC bugs, which are reported first).
- **Input semantics rule (owner-confirmed):** user-provided input data is
  authoritative and used as-is; if a product must be downloaded from MAST,
  the most recent reprocessing wins.
- Measured claims only; every repro pointer below is runnable.

**Parity gate for any later fix:** the 1k S14-86 relerror suite
(`runs/analysis/relerror_1k_tevmit_20261109/onek_tevmit_fullprec_relerror_cells.csv`,
18 353 defined cells; severity totals 12 633 / 3 639 / 2 081; plus the
5-band column sums 12 633 / 2 861 / 778 / 1 864 / 217 used by the figure
sets). Any numeric change must leave this suite unchanged.

**Evidence anchors for context** (known, explained families — a finding here
must be distinct from these to be new):
- 39-difference family adjudication: `runs/analysis/sme_family39_20261114/`
  (21 PROVENANCE + 5 ENGINE-SIDE + 1 NO-ASIS + 6 OE-adjacent + borderline).
- 5 TCEs with no port page in the 11-05 LC run: 374963778-p1,
  193627658-p5, 359677968-p1 (degenerate pinned fits; explained),
  455896112-p1 (flat), 102223217-p3 (no in-transit points).
- Zero-class conventions: `both_zero` (rel defined as 0.0), `denom_zero`
  (TEC prints 0, rel undefined; 7 of 18 360 cells).
- OE threshold: 2.8 default / 4.0 when the badge fired OE at SPOC SNR > 30.

**Working locations:**
- Findings: this document (written incrementally; PROGRESS TABLE below is
  the restart anchor — a resumed session reads the table and continues at
  the first not-done phase).
- Battery tests: [`tests/agent/port_review_battery/`](../../tests/agent/port_review_battery/).
- Measurement artifacts: `runs/port_review_20261119/` (git-ignored).
- Git: branch `port-review-report-20261119`; committed after every phase.

---

## STATUS — RATIFIED DECISIONS (owner sign-off, 2026-11-20)

**Scope lock (owner):** the port replicates **only the modshift stage**
(fit → 15 statistics → page). It does **not** port the chain's population
pre-selection gate ([`modshift_test.py`](../../code/modshift_test.py) L370-380: `atvalid & trpvalid &
solarflux & vet`) — *"skip the selection; the port is cheaper to run even for
potentially bad TCEs"* — and it does **not** reproduce the sesMes / flux-triage
vetoes (F23). Where TEC has a bug or quirk we **do not copy it** (report-first;
[`code/`](../../code/)+[`doc/`](../../doc/) stay read-only): so **F20** stays report-only, **F21's** C++
sub-1e-2 sig-zeroing is **not added**, and **F25's** `_fmt` stays in-house (pinned
by the P3 battery).

### Group 1 — IMPLEMENTED this pass (branch `port-ratified-G1-decline-20261120`)
- **F1** fit→page: a trapezoid fit with no usable solution now **declines**
  (distinct status, driver exit 3), never falling back to the SPOC
  limb-darkened model. [`modshift_tess.py`](../modshift_tess.py): F1 decline block + `except
  ModshiftDeclined` handler (writes `<stem>.declined.json`).
- **F19** depth seed: the port's *"dip-at-seed-epoch / 2e-3"* invented-depth
  branch is **removed**; `trpz_fit` returns `None` when the DV-XML depth is not
  a positive finite value → the driver declines (the 342332827-p2 class, which
  TEC did not page, now matches). `modshift_page.py::trpz_fit`.
- **F4** distinct status: the engine raises `ModshiftDeclined` (a `ValueError`
  subclass, so existing `except ValueError` probes such as `degenerate_sweep.py`
  keep working); the driver emits a provenance artifact + exit 3; the wrapper
  maps exit 3 → `status="declined"` (distinct from `"ok"` / `"error"`), counted
  separately in the summary tally + `modshift_stats.csv` header.
  [`modshift_page.py`](../modshift_page.py), [`modshift_tess.py`](../modshift_tess.py), [`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py).
- **F3** light-curve fallback **removed** from the production batch path: a
  missing per-sector DVT FITS is now a hard setup ERROR (*"required DV-TCE FITS
  missing for sector(s)…"*), because inputs are per-sector DVT FITS + DV XML.
  `lc_fallback_product` / the driver `--lc` route remain only as an explicit
  manual parity tool. [`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py).
- **F23** triage / paging population: **documented port-policy** — the port
  pages the gated-out cohort (it does not port sesMes / flux-triage); F19/F1
  align to the TEC-consistent *decline* for depth≤0 and fit-fail.

**Validated this pass:** [`tests/agent/probes/degenerate_sweep.py`](../../tests/agent/probes/degenerate_sweep.py) (flat /
no-in-transit declines still fire; good models still render) **ALL OK**; P3
battery `port_review_battery/run_battery.py` **ALL PASS**; direct `trpz_fit`
decline probe (F19 invariant: only a valid positive seed fits). None of these
is a *numeric* change, so the 1k 18 353-cell suite is not the gate here (it
remains the gate for any later numeric change).

### Group 2 — product resolution / input (RATIFIED + IMPLEMENTED 2026-11-20)
- **Implemented (branch `port-ratified-G2-product-acquisition-20261120`):**
  F2 (dvnum freshness rule: local product wins + `dvnum-stale` note by default;
  `--use-latest-dv-products` upgrades to the portal product — DVT follows via the
  shared-dvnum pair rule; FFI/portal-blip exempt), F14 (`name_sectors` = only the
  `s`-prefixed 4-digit token; FFI official `_tess_v1_` grammar verified against the
  TESS-SPOC HLSP page 2026-11-11, legacy spellings last), F15 (do-not-cache-empty),
  F16 (unified per-TIC `tess_phot_<tic16>/` cache layout), F5 (family
  parameterised: `--mode` > product-name inference > `2min`; no hardcoded family),
  F26 (exactly one downloader per file: per-destination `flock` + dedup-first
  re-check + unique in-flight name `<dst>.part.<pid>.<hex>` + atomic replace).
  **Gates:** G2 probe [`tests/agent/testing/test_product_acquisition_g2.py`](../../tests/agent/testing/test_product_acquisition_g2.py) ALL OK
  (6 wrapper scenarios + units + 16-thread download race), F14 probe ALL OK, P3
  battery ALL PASS, `degenerate_sweep.py` ALL OK; driver standalone regression on
  `0000000102161004-p1` (dvnum 971 pair) EXIT 0 with fit identical to the
  pre-change run — no numeric change, so the 1k suite is not the gate here.
  F7 (LC-path only → moot once F3 holds; not exercised in production) — no code
  change needed.
- **Resolved through the ratified DVT input contract:** the run's single
  federated (XML, DVT) dvnum-paired product is the only auto input; **no light
  curve (F3), no per-sector auto reconstruction** (branch b removed); clean setup
  ERROR if the pair is unresolvable. `lc_fallback_product` remains an explicit
  manual parity tool.
- **Owner Q&A items carried from the walkthrough (not G2 code items):**
  F11 (what the "seed XML" is — answered by the ratified DVT input contract: it is
  the run's federated `dvr.xml` that carries the dvnum) · F12 (elaboration — the
  per-sector 404 round-trip is resolved by the dvnum-pair contract: the DVT name is
  derived from the seed XML, so no separate per-sector guess) · F24 (what a "row"
  is — potential no-op per run, no code change ratified).

### Group 3 — already settled / no-quirk (owner: "no relevant issue here")
F13 CLOSED · F17 ENFORCED · F18 CLOSED · F21 not added (no-quirk rule) · F25 stays
in-house (pinned by the P3 battery). **No action.**

### Group 4 — "fix all of them" (owner) — RATIFIED + IMPLEMENTED 2026-11-21
F6 (close the sniff fd) · F8 (thread `--retries` or drop the knob) · F9 (cap
BLAS/OMP threads) · F10 (worker-exception → write a partial summary) · F22 (move
`smoothn`'s `matplotlib` import into its `__main__`) · F27 (per-planet `out_dir` /
planet-named timing). **Implemented** on branch
`port-ratified-G4-hygiene-20261121` (2026-11-21): F6 `with`-scoped sniff in
`_open_xml`; F8 `--retries` threaded through all five wrapper download entry
points (probe: `retries: 7` reaches `download_mast`); F9 driver env caps the
BLAS/OMP pools at `floor((cores × 0.9) / nproc)`; F10 a worker-external
exception becomes a per-job error result — batch + summary survive (nproc=1 and
pool paths, probe-verified with a forced raise); F22 the matplotlib import moved
into `smoothn`'s `__main__` (body byte-identical to the ground truth —
`max|d|=0`); F27 `timing.json` → planet-named `timing_p<nn>.json`. Gates:
[`tests/agent/testing/test_group4_hygiene.py`](../../tests/agent/testing/test_group4_hygiene.py) ALL OK (offline), P3 battery ALL
PASS, `degenerate_sweep.py` ALL OK, G2 probe still ALL OK on the same tree — no
numeric change (hygiene/ops only).

### Group 5 — F20 (owner: "elaborate on this bug")
Suspected **live** C++ display quirk in `BIN_NOERR` — called 3× from `PLOT`
(`modshift.cpp` L920-922) to bin the total/odd/even convolved-residual profile;
every binned row's error column is written as `bindat[2].resid` (bin 3's SEM)
instead of that row's own. Display-only (the binned-panel error bars) — none of
the 15 statistics — and the port's `_bin` is correct by design. **Report-only** to
the chain owner; no change on our side (see Q&A #5).

---

## PROGRESS TABLE (restart anchor)

| # | Phase | Status | Evidence / notes |
|---|---|---|---|
| P0 | Architecture map + stage contracts | **done+findings:F1–F18** | this doc §P0.1–P0.5; 4 modules read in full (modshift_tess 986, wrapper 2032, tec_products 992, config 350) |
| P1.1 | Fit engine: [`trpz_fit.py`](../trpz_fit.py), [`tlc_model.py`](../tlc_model.py) | **done+findings:F1(corrected),F19** | §P1.1; full verbatim diff vs [`code/`](../../code/) table; band speedup soundness proof; tlc_model ≤ 7e-11 vs analytic |
| P1.2 | 15-statistic engine: [`modshift_page.py`](../modshift_page.py), [`tec_stats_table.py`](../tec_stats_table.py), [`smoothn.py`](../smoothn.py) | **done+findings:F20,F21,F22** | §P1.2; function-by-function diff vs [`code/modshift.cpp`](../../code/modshift.cpp) (15 stat paths ALL VERIFIED); MODE/INVERFC/MAD verbatim; C++ `bindat[2]` defect found (LIVE in `PLOT` L920-922; display-only binned-panel error bars); C++ sub-1e-2 sig zeroing absent in port (latent, 0/1k cells) |
| P1.3 | Flux + conditioning: [`dvt_fluxes.py`](../dvt_fluxes.py), [`tec_detrend.py`](../tec_detrend.py), [`tec_products.py`](../tec_products.py) | **done+findings:F23,F24** | §P1.3; tec_detrend verbatim vs fluxts_conditioning; dvt_fluxes vs dvts_bulk_resamp/ses_mes_stats/dvts claims each verified; F23 chain pre-stat gates (ses_mes_stats L523 + flux_triage) not reproduced (247/250, 55/57 cohorts); F24 dvts time trim 0/37 latent; 99-cell zero-divergence cohort (85 A: 77 OE / 7 B / 7 C) quantified + 123408849-p1 mechanism instance |
| P1.4 | Page + tier-flag emission: [`modshift_page.py`](../modshift_page.py) (output half) | **done+findings:F25** | §P1.4; 12/12 flag rules verbatim vs PLOT L984-1024; stats box/dagger semantics (design-intent); full + conv + zoom panels vs PLOT L1026-1215; provenance ✓; F25 = `_fmt` vs C++ FORMAT (10–100 extra digit: 10 091 cells; 1000–10000 ".0": 640 cells; ≥1e6 structurally broken, latent) |
| P1.5 | Product resolution / cache semantics (stale-cache shadowing, mixed-release) | **done+findings:F26** | §P1.5; atomic-rename intent verified (per-file atomic; shared temp name = F26); F26 `.part` race — no lock anywhere, one-row-per-job pool, 31 multi-candidate targets / 63 shared rows in the 1k population; F2/F14/F15/F16 consolidated with status |
| P1.6 | Orchestration: [`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py), [`modshift_tess.py`](../modshift_tess.py), [`config.py`](../config.py) | **done+findings:F27** | §P1.6; config subsystem verified end-to-end (strict validation, 0-override bundled yaml, run+per-page snapshots); F1/F3/F4/F8/F10 re-verified in current code; F8 confirmed still open (retries not threaded to the two wrapper download calls); F27 = shared `timing.json` across candidate jobs of one target (31 targets / 63 rows; diagnostics-only clobber); `.npy` LC-fallback write noted under F26 scope |
| P2 | Integration seams (params, double-computation, flags→tier, output contract, input matrix) | **done — 0 new findings** | §P2; 6 seams each verified; F13 CLOSED (60/60 XMLs: port LUT == TEC per-planet DI rows, [`tests/agent/probes/p2_sectordecode_scan.py`](../../tests/agent/probes/p2_sectordecode_scan.py)); F18 CLOSED (60/60 XMLs carry finite limb coefs, [`tests/agent/probes/p2_limb_default_scan.py`](../../tests/agent/probes/p2_limb_default_scan.py)); flags→CSV→engine triple-locked (12 rules, existing regression test on 30 real pages + boundaries); fit→page→stats single-source epoch/period/depth (no double-compute); the 6-dp period/epoch round is a documented C++-replay constant (probe reproduces published sigpri exactly); 1k dvt parity run homogeneous: 995 paged / 5 flat / 0 error, 968 dvt products, 0 LC-fallback |
| P3 | Edge-case battery ([`tests/agent/port_review_battery/`](../../tests/agent/port_review_battery/)) | **done — 2 new guards + runner, ALL PASS** | §P3; `battery_F17_config_drift.py` turns F17's documented drift vector into an AST invariant (53/53 `cfgget` sites checked, zero drift), `battery_F25_fmt_bands.py` pins every `_fmt` band incl. the confirmed latent ≥1e6 break (`"%.1fE"`=fixed-point+literal E, 1234567→"1234567.0E"), `run_battery.py` is the CI gate (ALL PASS). Existing coverage referenced not duplicated: degenerate_sweep (flat/near-zero-depth — the 5-flat cohort), test_stats_csv (flag boundaries + fred=0, PASSED), p13_timeanomaly_scan (F24 0/37), s1_flux_parity_427240420 (6-dp rounding) |
| P4 | Sub-optimized routines audit (performance, parity-gated proposals only) | **done — audit of 3 applied+parity-proven speedups + opportunity triage, 0 unproven changes** | §P4; all applied speedups are bit-exact with verbatim-reference proofs (trpz_fit._perf_precompute → perf_fit_equiv_check; dvt_fluxes._secnum_for bincount → perf_secnum_equiv; modshift_page._outlier_keep banding+np.partition → band_outlier_keep_check, the 486 GiB OOM→~0.8 GiB fix on 383648251-p4); no unproven numeric change is on the table — remaining opportunities are classified parity-preserving (provably) vs numerically-risky (excluded) with the 1k 18 353-cell suite as the gate for any numeric change |
| P5 | Findings finalization + severity re-grade + fix plan | **done — audit closed + Group 1 fixed (2026-11-20)** | §P5; 27 findings → F13/F18 CLOSED, F17 ENFORCED, F25 PINNED; M-class isolated to 4 policy calls (F1/F19/F23 paging-pop family, F2/F3 input provenance) + 2 cheap input fixes (F14/F26); deferred 6-step fix plan sequenced and each step gated on the 1k 18 353-cell suite + P3 battery; statistic engine verified verbatim. **2026-11-20:** owner ratified the Group 1 policy + scope (modshift-stage-only, no TEC-quirk port, skip the population selection); F1/F19/F4/F3 **implemented** (decline machinery + LC fallback removed) and validated — `degenerate_sweep.py` ALL OK, P3 battery ALL PASS, direct `trpz_fit` decline probe; branch `port-ratified-G1-decline-20261120` merged to main. **2026-11-20 (G2):** owner ratified the Group-2 product-acquisition set — F2 (dvnum freshness + `--use-latest-dv-products`), F5 (family parameterised / `--mode`), F14 (structured sector tokens + official FFI `_tess_v1_` grammar), F15 (do-not-cache-empty), F16 (unified `tess_phot_<tic16>/` layout), F26 (single-downloader: flock + unique part name) — **implemented** on branch `port-ratified-G2-product-acquisition-20261120` (input-path only; G2 + F14 probes ALL OK, P3 battery ALL PASS, `degenerate_sweep` ALL OK, driver regression fit-identical) merged to main. **2026-11-21 (G4):** the six hygiene fixes F6/F8/F9/F10/F22/F27 **implemented** on branch `port-ratified-G4-hygiene-20261121` (G4 hygiene probe ALL OK, all other gates green; hygiene/ops only) |

Status vocabulary: `not started` → `in progress` → `done` (→ `done+findings:N`).

---

## FINDINGS (living table — new findings appended, never renumbered)

Severity: **B** = block deployment, **M** = must-fix before wide use,
**m** = minor/robustness, **o** = observation (incl. TEC-side and
sub-optimality), **i** = info/context.

| # | Sev | Stage | Location | Summary | Evidence | Recommended action | Parity risk |
|---|---|---|---|---|---|---|---|
| F1 | M (latent) **→ RATIFIED 2026-11-20 (decline)** | fit→page (driver) | modshift_tess.py L852-858; modshift_page.py L1052-1078 | C1 = W1: `trpz_fit`→`None` → page from the **SPOC limb-darkened (TLS) model** built from the XML's b/rp/u (falls to the analytic trapezoid only when the XML lacks b or rp), exit 0, status `ok`; `"fit": null` + log only | P0.1 C1 / P0.2 W1 (P1.1 corrected the model identity) | **RATIFIED → decline:** no-fit now raises `ModshiftDeclined` → driver exit 3 → wrapper `status="declined"`; the SPOC-TLS fallback was not used. `do_fit=False` (explicit `--model`) still uses the supplied model. **[IMPL 2026-11-20]** | none (decline is clean: no fabricated value; the 0/3678-firred population is unaffected where a real fit existed) |
| F2 | M **→ RATIFIED 2026-11-20 (dvnum freshness rule)** | product resolution (wrapper/tec_products) | wrapper `run_one_page` (freshness block), `group_tasks`, CLI; `tec_products.product_dvnum`/`mast_newest_dvnum` | W2: stale shared cache shadows "most recent MAST reprocessing" (owner rule: MAST ⇒ newest wins); recorded, not enforced. **Rule ratified with owner 2026-11-20:** "newer" = the **dvnum** (2-min concept — the number near the END of a 2-min DV name; the XML and DVT **share** it, so the pair upgrades together); FFI has **no** dvnum (fixed `_tess_v1_` version) so the check does not apply; a portal blip skips the check | P0.2 W2 | **RATIFIED + IMPL [2026-11-20]:** after the seed DV XML resolves, the job asks the portal for the newest dvnum of that exact (TIC, run) 2-min family: local dvnum **older** than the portal's newest → default **keeps the local product + a `dvnum-stale: using local dvnum X … --use-latest-dv-products` note** in the result; `--use-latest-dv-products` (default off) **upgrades** the seed XML to the portal product (DVT follows via the shared-dvnum pair rule, `xml_has_planet` re-verified, `dvnum-upgraded X -> Y` note). FFI, portal blip, and local-only paths record no note. Proven: [`tests/agent/testing/test_product_acquisition_g2.py`](../../tests/agent/testing/test_product_acquisition_g2.py) (6 wrapper scenarios on the real 971 seed XML + `product_dvnum`/`run_dvt_name`/FFI-v1-grammar units) | none (inputs-only; the upgrade path re-derives the DVT by the pair rule) |
| F3 | M **→ RATIFIED 2026-11-20 (remove LC path)** | orchestration (wrapper) | wrapper L1416-1447, L1116-1210 | W3: LC fallback on any one sector miss + partial-sector pages, still `ok`; consumer must filter `lc_fallback` | P0.2 W3 | **RATIFIED → no LC ever:** missing per-sector DVT FITS is now a hard setup ERROR in the batch path; `lc_fallback_product` + the driver `--lc` route are kept only as an explicit manual parity tool, never the batch default. **[IMPL 2026-11-20]** | none (inputs-only) |
| F4 | M **→ RATIFIED 2026-11-20 (declined status)** | orchestration (wrapper/driver) | modshift_tess.py L982; modshift_page.py L1113-1114; wrapper L1484-1486 | W4: clean rejects (flat gate etc.) = uncaught exception → `error`, indistinguishable from infra failure; no `declined/flat` class | P0.2 W4 | **RATIFIED → distinct `declined` class:** engine raises `ModshiftDeclined` (`ValueError` subclass → existing probes keep working); driver exits **3** + writes a `<stem>.declined.json` provenance record; wrapper maps exit 3 → `status="declined"` (distinct from `"ok"`/`"error"`), counts it separately in the summary tally + `modshift_stats.csv` header. **[IMPL 2026-11-20]** | none |
| F5 | m **→ RATIFIED 2026-11-20 (family parameterised)** | driver CLI | modshift_tess.py `--mode`/`fetch_dvxml`; wrapper `--use-latest-dv-products` wiring | C2: `--tic --sector` MAST fetch hardcodes `family="2min"` (standalone path; wrapper unaffected — always passes `--dvxml`) | P0.1 C2 | **RATIFIED + IMPL [2026-11-20]:** the family is inferred as `--mode {2min,ffi}` > the `family_of` of the supplied `--dvxml`/`--dvt` name > `"2min"`, and threaded through `fetch_dvxml(family=)` to both the portal and the astroquery fallback; no hardcoded family remains on the standalone path. Proven: G2 probe (family=ffi/2min forwarded; default → 2min; `--help` shows `--mode`) + a mocked end-to-end `drv.main` inference check (FFI-named DVT → ffi, 2-min-named → 2min, explicit `--mode ffi` wins) | none |
| F6 | m **→ RATIFIED 2026-11-20 (G4) — FIXED** | driver | modshift_tess.py `_open_xml` | C3: `_open_xml` sniff handle never closed (fd leak per call) | P0.1 C3 | **RATIFIED + IMPL [2026-11-21, Group 4]:** the gzip-sniff stream is opened, read and **closed** before the real handle is returned (plain + gz both still work). Proven: G4 probe (plain + gz XML open and read identically; fd count stable over 240 open/close cycles — `fds before=4 after=4`) | none |
| F7 | m | driver (LC path) | modshift_tess.py L396-406 | C4: `_median_condition` `except Exception: return flux` (silent no-op conditioning; DVT path unaffected) | P0.1 C4 | catch + log, or narrow | none |
| F8 | m **→ RATIFIED 2026-11-20 (G4) — FIXED** | orchestration (wrapper) | wrapper `resolve_seed_xml`/`_mast_xml`/`lc_fallback_product` + the F2-upgrade and run-DVT downloads; `tec_products.resolve_run_dvt`/`resolve_product` | W5: `--retries` stored + manifested but never passed to any download call (fixed internal retries) | P0.2 W5 | **RATIFIED + IMPL [2026-11-21, Group 4]:** `--retries` is threaded through every wrapper download path (`resolve_seed_xml` → `_mast_xml` → `download_mast{,_candidates}`; `lc_fallback_product` → `resolve_product`; the F2-upgrade download; the run-DVT resolution → `resolve_run_dvt` → `download_mast`). Proven: G4 probe (signatures of all five entry points carry `retries`; a `run_one_page` task with `retries: 7` delivers `retries=7` to `download_mast`) | none |
| F9 | m **→ RATIFIED 2026-11-20 (G4) — FIXED** | orchestration (wrapper) | wrapper `_run_driver` env (driver subprocess) | W6: no BLAS/OMP pinning; N workers × core-count threads oversubscribes shared nodes (perf only) | P0.2 W6 | **RATIFIED + IMPL [2026-11-21, Group 4]:** the driver subprocess env caps the BLAS/OMP pools at `floor((cores × 0.9) / nproc)` (the "keep 10% free" rule applied per worker; ≥ 1) via `OMP/OPENBLAS/MKL/VECLIB/NUMEXPR_NUM_THREADS`. Proven: G4 probe (with `nproc=4`, all five vars == the expected cap in the driver env for both planets) | none (perf only) |
| F10 | m **→ RATIFIED 2026-11-20 (G4) — FIXED** | orchestration (wrapper) | wrapper `main` run loop (nproc=1 and pool paths) | W7: worker-external exception (e.g. `makedirs` on broken fs) aborts whole batch without summary write | P0.2 W7 | **RATIFIED + IMPL [2026-11-21, Group 4]:** a worker-external exception (one `run_one_page` itself did not catch) becomes a per-job `status="error"` result carrying `worker exception (F10): …` — the batch keeps running the remaining jobs and still writes `summary.json` + the stats CSV for every finished job (both the nproc=1 and `ProcessPoolExecutor` paths). Proven: G4 probe (forced `run_one_page` raise on the one-row CSV, nproc=1 and nproc=2: rc=1, exactly 1 error result, summary + CSV present, error text recorded) | none |
| F11 | m (latent) | product resolution (wrapper) | wrapper L934-952, L1287-1290 | W8: per-sector-scoped seed XML from user dirs/cache silently shrinks `data_sectors` without flag | P0.2 W8 | flag when seed XML covers < run range; battery test (P3) | possible (different flux input) — gate on 1k |
| F12 | i | product resolution (wrapper) | wrapper L1352-1362 | W9: per-sector FITS exact-name attempt from seed run_ts usually 404s (harmless round-trip) | P0.2 W9 | optional: skip when run_ts known run-scoped | none |
| F13 | i **→ CLOSED (no action)** | product resolution (wrapper) | wrapper L723-770 (`xml_observed_sectors` + `xml_planet_sectors`) vs [`code/gather_tce_fromdvxml.py`](../../code/gather_tce_fromdvxml.py) L270-279 | W10: `sectorsObserved` position-LUT decode (leftmost=sector 0) is the port PRIMARY; the per-planet `differenceImageResults/sector` rows (the TEC chain's source) are the port's documented fallback. **P2 CLOSED**: the 60 on-disk S14-86 dvr.xmls show PRIMARY == TEC-source on 60/60 and == per-planet rows on every planet present ([`tests/agent/probes/p2_sectordecode_scan.py`](../../tests/agent/probes/p2_sectordecode_scan.py)); encodings are the same set (LUT bit-count == DI-row count TEC cross-checks). The latent wrong-sector risk is not realized on the population | P0.2 W10 + §P2.1 (P2 probe) | none — closed |
| F14 | M (latent) **→ RATIFIED 2026-11-20 (G2) — FIXED** | product resolution (tec_products) | tec_products `name_sectors` (wrapper `_name_sectors` mirrors); probe [`tests/agent/testing/test_name_sectors_f14.py`](../../tests/agent/testing/test_name_sectors_f14.py) | T1: `name_sectors` loose digit-run matcher absorbs per-product numbers ≤600 as phantom sectors → (a) exact-run portal selection skipped, (b) wrong-sector product possible; measured repro: `-0055_dvr.xml` → {14,55,86}; 1k run clean (dvnum 971) | P0.3 T1 (repro) | **RATIFIED + IMPL [2026-11-20, commit `a6684e7`]:** `name_sectors` = only the `s`-prefixed 4-digit token, so the phantom-dvnum/lcnum repro is fixed. **FFI grammar (verified 2026-11-20 from the official TESS-SPOC HLSP page, updated 2026-11-11):** FFI DV = `hlsp_tess-spoc_tess_phot_<tid>-s<start>-s<end>_tess_v1_{dvm\|dvr\|dvs-<tce>\|dvt}.{xml\|fits}` (multi-sector FFI runs exist, 56-69 first) — `mast_name_candidates` emits the official `_tess_v1_` grammar FIRST with the stale legacy attached spelling last, and `run_dvt_name` pairs `…_tess_v1_dvr.xml` → `…_tess_v1_dvt.fits` (legacy attached spelling also paired). Proven: F14 probe ALL OK (incl. FFI official v1 + legacy + .gz) | none (inputs-only) |
| F15 | m (ops) **→ RATIFIED 2026-11-20 (G2) — FIXED** | product resolution (tec_products) | tec_products `mast_tic_observations` loop | T2: transient empty MAST result cached for process lifetime (no TTL) → worker's MAST discovery dead for that TIC for the rest of the batch | P0.3 T2 | **RATIFIED + IMPL [2026-11-20, commit `4fe64c7`]:** still-empty portal results are returned **without** being cached (re-queried on the next lookup); populated results are cached as before. Proven: G2 probe (empty → returned twice, `in_cache=False`, portal hit again; populated → cached, query count flat) | none |
| F16 | i **→ RATIFIED 2026-11-20 (G2) — FIXED** | product resolution (tec_products) | tec_products `resolve_product` dest; wrapper `lc_fallback_product` MAST fallback | T4: dual cache layout (`tess_phot_<tic>/` vs `cache/mast/`); `discover_sectors` misses the flat one | P0.3 T4 | **RATIFIED + IMPL [2026-11-20]:** downloads now land uniformly in the per-TIC layout `\<cache\>/tess_phot_<tic16>/` (both `resolve_product` and the `lc_fallback_product` MAST fallback), so the cache is single-layout and `discover_sectors` sees everything. Proven: G2 probe (resolve_product dest == `<cache>/tess_phot_<tic16>/`) | none |
| F17 | i **→ ENFORCED** | config/engine seam | config.py L50-142 vs `cfgget` literals | T5: dual-source parity literals (documented); drift = silent parity break. **P3 ENFORCED**: [`tests/agent/port_review_battery/battery_F17_config_drift.py`](../../tests/agent/port_review_battery/battery_F17_config_drift.py) AST-checks all 53 `cfgget` sites against `config.DEFAULTS` — zero drift today, non-zero exit on any future drift (CI/pre-commit gate) | P0.3 T5 + §P3.1 (P3 battery) | none — now an automated invariant |
| F18 | i **→ CLOSED (no action)** | config (model fallback) | config.py L120; modshift_tess.py ephemeris read | G1: `limb_u_default [0.5,0.35]` used only when the DV XML lacks limb-darkening. **P2 CLOSED**: all 60 on-disk S14-86 dvr.xmls carry a `limbDarkeningModel` with finite, non-zero `coefficient1..4` ([`tests/agent/probes/p2_limb_default_scan.py`](../../tests/agent/probes/p2_limb_default_scan.py)) — the fallback is never active on the population | P0.4 G1 + §P2.2 (P2 probe) | none — closed |
| F19 | M (documented) **→ RATIFIED 2026-11-20 (decline depth≤0)** | fit engine (depth seed) | modshift_page.py L1400-1417; code/modshift_test.py L466 | depth seed: chain **always** uses the tce-seed depth (`at_depth` from tce.h5; bounds 0…10×seed); the port added a dip-estimate branch that fires only when the DV-XML depth is ≤ 0 (never in the 612 both-paged cells — all have positive XML depths). Population case: **342332827-p2** XML depth = 0 ppm → port dip-seeded, fit pinned at its 10× bound (255 197 ppm; Pri 0.44, Sec 33.6, FRed 0.227), page emitted; **TEC did not page this TCE** (`no_tec/NO-REPORT` in the 1k cells CSV). So for this class the divergence decides the paging population, not just a value | P1.1 + repro evidence in §P1.1; 1k cells CSV row 342332827 | **RATIFIED → decline depth≤0:** the invented dip-estimate/2e-3 depth branch was REMOVED — `trpz_fit` now returns `None` when the DV-XML depth is not a positive finite value, and the driver declines (exit 3). 342332827-p2-class TCEs now match TEC; the 612 both-paged cells are untouched (all have positive XML depth). **Proven by a direct probe: valid seed fits; None/0/negative all decline.** **[IMPL 2026-11-20]** | none for the both-paged 612 (suite gate) |
| F20 | o (report) | ground-truth defect (no port action) | code/modshift.cpp L1502 (`BIN_NOERR`, called L920-922); port `_bin` L981-1002 | Suspected TEC-side **display** quirk: `BIN_NOERR` writes `bindat[2].resid` (LITERAL index 2, L1502) on every output row instead of `bindat[i].resid` → every binned row carries bin 3's SEM (0.0 when <3 bins — `bindat` is a zero-init global, L52). **NOT dead code**: `PLOT` calls it 3× (L920-922) to bin the total/odd/even convolved-residual profile for the binned-profile panel, so only the binned-panel **error bars** are wrong — none of the 15 statistics, none of the parity-gated cells are. The in-house `_bin` (L981-1002) computes the per-bin SEM correctly (`std/sqrt(n)`), so the port does **not** replicate the quirk by design. Per report-first + no-quirk rule: report to the chain owner, no port change | P1.2 C-scan (bin call sites L920-922) | none (display-only — not a 15-stat / not parity-gated) |
| F21 | m (latent parity gap) | stat engine (reproducibility of C++ reporting) | modshift_page.py `_do_shift` sig path L737-762 vs code/modshift.cpp L870-873 | C++ zeroes low significances after the sig* computation — `if(fabs(sig<1E-2)) sig=0` for pri/sec/ter/pos (the reported-row values); the port returns them un-zeroed. "Detected-but-negligible" events would therefore differ in sign of agreement (TEC row: 0.000000 vs port: e.g. 3e-3). **Empirical: 0 affected cells** in the 1k full-precision suite (scanned all 30 000 cells: no pri/sec/ter/pos cell on either side with 0<\|v\|<0.01, and no one-side-zero cells) → no observed divergence, latent only. Adding the zeroing is provably suite-neutral (it would only ever change values the gate already sees as identical-0 or ≥0.01) | P1.2 (C++ L870-873 read; 1k cells CSV scan) | none for the 1k suite; would change any future TCE landing in that corner |
| F22 | i **→ RATIFIED 2026-11-20 (G4) — FIXED** | conditioning/vendor (import cost) | inhouse/smoothn.py (former L19 `import matplotlib.pyplot as plt`) | `smoothn` is imported by `tec_detrend` (and hence into every page-generation worker); the module pulled in matplotlib at import time although `plt` is used only in its `__main__` self-test. Adds ~seconds to every worker start and a backend dependency on headless nodes. Functionally inert otherwise (vendor copy verified against [`code/smoothn.py`](../../code/smoothn.py): sole textual diff is trailing whitespace on one docstring line — see §P1.2) | P1.2 (diff) | **RATIFIED + IMPL [2026-11-21, Group 4]:** the module-level `import matplotlib.pyplot as plt` moved into the `__main__` self-test (the only place `plt` is used); the `smoothn()` body is untouched — numerically identical to [`code/smoothn.py`](../../code/smoothn.py). Proven: G4 probe (`matplotlib.pyplot` NOT in `sys.modules` after importing `smoothn`; `smoothn(..., robust=True)` output matches the ground-truth [`code/smoothn.py`](../../code/smoothn.py) on the same input, `max|d|=0`; `tec_detrend` still imports) | none (inputs-only) |

| F23 | M (documented) **→ RATIFIED 2026-11-20 (documented port-policy)** | paging population (policy) | code/ses_mes_stats.py L521-523 + L470-520 (vdfrac), code/flux_triage.py L133-198; inhouse has no equivalent | The chain's pre-statistic gates are **not** reproduced by the port. (a) ses_mes_stats L523 emits the sesMes modshift inputs only if `n_valid > 200 ∧ P > 0.3 d ∧ T/P < 0.2 ∧ vdfrac > 0.56` (vdfrac after the >7 d gap deletion, L500-515); (b) flux_triage.py then vetoes via the Coughlin set (AltDetFail, SesStatFail, newMes<4.5, newMesShrink, ses2MesFail, ChasesFail, SecondaryOfPN). The port pages unconditionally: 247/250 flux-triage no-pass rows + 55/57 unfiled Tier-3 rows are port-paged (runs/analysis/relerror_1k_tevmit_20261109/README §1) — same class as F19 (the divergence decides the paging population, not a value) | P1.3 (chain L521-523 + L404-570 read; flux_triage L110-199 read; 1k README cohort counts) | **RATIFIED → documented port-policy:** the port pages the gated-out cohort (it does **not** port sesMes / flux-triage vetoes). No selection-gate port either (owner: "skip the selection"). F19/F1 align to the TEC-consistent *decline* for depth≤0 / fit-fail. **No code change — documentation only.** **[DOC 2026-11-20]** | 612-cell suite untouched either way |
| F24 | m (latent) | flux conditioning (input set) | inhouse/dvt_fluxes.py `_resamp_dvts` L71-114 vs code/dvts_bulk_resamp.py L98-104 | Chain pre-trim absent in the port: dvts_resamp NULLs out times `< min(valid time) − 30 d` before resampling ("Fix the issue of having times close to zero"); the port's `_resamp_dvts` keeps such rows → they enter the group grid, secnum and gap detection. Measured on the S14-86 population: **0 / 37 cached dvt files** carry a row > 30 d before the earliest valid time ([`tests/agent/probes/p13_timeanomaly_scan.py`](../../tests/agent/probes/p13_timeanomaly_scan.py); uniform minGd−fin_min ≤ 1 d on all 37) → latent, not observed | P1.3 (probe) | none while absent; if ever hit, the point set silently diverges from the chain |
| F25 | m (display) | page (statistics box) | inhouse/modshift_page.py `_fmt` L1541-1552 vs code/modshift.cpp `FORMAT` | `_fmt` departs from the TEC `FORMAT` digit rules in two bands: (a) **10 ≤ \|v\| < 100**: port `%.2f` ("64.92") vs C++ `%.1f` ("64.9") — one extra digit; **10 091 of 30 000** population cells sit in the band (nearly every 10–99 σ value on a page); (b) **1000 ≤ \|v\| < 10000**: "9999.0" vs "9999" (640 cells); the remaining bands match, incl. 10 000–1e6 ("21185" = the population max, 412638697-p1 alt Pri). **\|v\| ≥ 1e6 the port is structurally wrong**: `"%.1fE"` yields fixed-point + literal "E" (e.g. "1234567.0E") vs C++ "1.2E6" — latent (no population stat reaches 1e6; verified max = 21 184.8). Display-only — no statistic, flag, parity cell or vet is affected | P1.4 (FORMAT read; 1k cells magnitude scan) | none (display); align `_fmt` to `FORMAT` for exactness |
| F26 | M (latent race) | product resolution (cache integrity) | inhouse/tec_products.py L841-847 (`.part` write + `os.replace`); no `fcntl`/`filelock` anywhere in [`inhouse/`](../); wrapper `ProcessPoolExecutor` one-row-per-job (L1885) | Concurrent-download race on the shared cache: two workers resolving the SAME (tic, sector, kind) product stream to the SAME deterministic `dst + ".part"` path — one truncates the other's in-flight stream (or interleaves chunks) and each worker's `os.replace(part, dst)` can then install the rival's PARTIAL file; a truncated-but-parseable FITS/XML then feeds the engine as valid input (silent wrong flux) or the job dies loud. Not observed to date (the 1k runs' caches were pre-seeded / single-run), but structurally live: in the 1k population **31 targets carry ≥2 candidates (63 rows)** — all of them share one dvt.fits + one dvr.xml per sector, so any two of them landing in different pool workers on a cold cache trigger it (and two jobs on the shared GH filesystem can too). F15 (empty-result caching) is related but distinct. **Fix (ratified):** exactly ONE downloader per file — a per-destination `flock` (per-TIC `<name>.lock`) + dedup-first re-check (re-look for a complete product before downloading) + a unique in-flight name `\<dst\>.part.<pid>.<hex>` + the existing atomic `os.replace` install. No numeric change (input resolution) | P1.5 (grep for locking: none; 1k population multi-candidate scan; .part path code) | **RATIFIED + IMPL [2026-11-20, Group 2]:** `_http_get` now takes a per-destination lock, re-checks for a complete product under the lock, and downloads to a unique per-process temp name before atomic replace. Proven: G2 probe (16 threads racing the same 256 KiB product over a local HTTP server → all 16 return the identical complete file, no `.part*` litter, `.lock` remains) — the exact scenario the finding predicted (multi-candidate targets sharing one product path on a cold cache) | none numeric (input path); suite gate not required (resolution order unchanged) |
| F27 | m (diagnostics) **→ RATIFIED 2026-11-20 (G4) — FIXED** | orchestration (wrapper) | wrapper build_driver_cmd / run_one_page / `_timing_report`; driver `--timing-out` | Per-(tic,run,mode) `out_dir` is shared by all candidate jobs of the same target; every per-planet artifact is planet-named EXCEPT `timing.json`, so two concurrent candidate jobs (the 31 multi-candidate targets / 63 rows in the 1k population) overwrite each other's per-stage timing — a job's `summary.json "timing"` block can be the sibling job's stage breakdown (wall_s, exit codes, page presence are per-job and correct). Diagnostics only: no statistics, pages, flags or inputs are affected. Same root cause as F26 (planet-less shared path) | P1.6 (L1249, L1461, build_driver_cmd `--timing-out`, 31-target scan) | **RATIFIED + IMPL [2026-11-21, Group 4]:** the per-stage timing file is now planet-named `timing_p<nn>.json` (written by the driver via `--timing-out`, folded into `run_one_page`'s summary) so concurrent candidate jobs of the same target no longer clobber each other's stage timings. Proven: G4 probe (two planets → `timing_p01.json` / `timing_p02.json` in the driver cmd, distinct per planet, shared out_dir) | none numeric |
*Severity vocabulary: M-deploy-class findings above are "must decide before
deployment"; none are known-active on the current TCE population (the 1k run's
pages are unaffected where noted). P5 re-grades all rows.*

---

## P0 — Architecture map and stage contracts

### P0.1 Per-target engine driver — [`inhouse/modshift_tess.py`](../modshift_tess.py) (read 2026-11-19, 986 LOC)

**Contract.** Inputs: DV-XML ephemeris (SPOC namespace: `orbitalPeriodDays`,
`transitEpochBtjd` stored reduced BJD−2457000, `transitDurationHours`,
`transitDepthPpm`, planetCandidate `observedTransitCount` +
`trialTransitPulseDurationInHours`, `limbDarkeningModel` coefficients) **or**
manual overrides; LC from one of: (a) `--chain-lc-dir` (TEC sesMes products
`{tess_sesmes|tess_dvts}_{TIC16}_{PN}.h5d` — the definitive parity source),
(b) `--dvt` SPOC DV time-series (pipeline-exact fluxes, TEC native time ref
BJD−2457000), (c) `--lc` user file (2/3-col; 3rd col auto-detected as model
iff median≈1.0 with spread), (d) MAST via lightkurve. Config: bundled
[`inhouse/config.yaml`](../config.yaml) or `--config`; resolved config snapshotted to
`<stem>.config.yaml` (source git commit + timestamp + override count) and
embedded in `.stats.json`.

**Flow.** ephemeris → flux conditioning (DVT path: `dvt_fluxes.make_fluxes*`
validData mask, epoch anchor TEC-native; LC path: `_median_condition` for the
`_med` branch) → **two trapezoid fits** (`ms.trpz_fit`, one per branch:
iteration 2 = alt/`_alt` page is the PRIMARY output; iteration 1 =
`_med` sibling) → **two pages** (`ms.make_modshift_page`) each writing
`<stem>.pdf` + `<stem>.stats.json` (fit params, full stat vector, flags
red-set, resolved config). `_match_time_ref` picks the LC time reference
(BJD-TDB / reduced / MJD) by "which base puts a transit inside the span with
smallest |k|" — sound: the base closest in days wins; ambiguous only if the
span width approaches 57 000 days (not a realistic case).

**Candidate findings (severity assigned after P1/P3 verification):**

| cand | Sev? | What | Location |
|---|---|---|---|
| C1 (=F1) | M? | **Fit-failure fallback:** if `ms.trpz_fit` returns `None` (not raises), `_one_page` falls back to the caller model and, on the DVT/LC production paths that model is **None** → `make_modshift_page(model=None, depth_ppm=SPOC depth, b, rp, u, law)` renders a page whose stats sit on the **SPOC ephemeris model, not a fit** — while the wrapper would still classify the TCE as paged/ok. Only `.stats.json` `fit: null` reveals it. Needs: (a) does `trpz_fit` ever return None vs raise, (b) does TEC's [`modshift_test.py`](../../code/modshift_test.py) have an analogous fallback (ground truth), (c) is the status distinguishable | modshift_tess.py L852-858; stats L486 |
| C2 (=F5) | M? (deployment) | MAST DV-XML fetch hardcodes `family="2min"`; a 20-min cadence deployment would pull/pattern-match the wrong product family (or fail to the astroquery fallback) | modshift_tess.py L291-292 |
| C3 (=F6) | m | `_open_xml` opens the file to sniff the magic bytes and never closes that handle (per-call fd leak; also re-opens for parse) | modshift_tess.py L122-129 |
| C4 (=F7) | i | standalone `--lc` path only (DVT path unaffected): `_median_condition` swallows *all* exceptions with `except Exception: return flux` (silent no-op conditioning) | modshift_tess.py L396-406 |
| − | ok | verified *not* a bug: `_median_condition` in-transit protection mask is applied in sorted-position order consistently (`ap[order]`), correct even for unsorted input LCs | L408-415 |

### P0.2 Batch driver — [`inhouse/inhouse_page_wrapper.py`](../inhouse_page_wrapper.py) (read 2026-11-19, 2 032 LOC)

**Contract.** CSV of TCE rows (`uid,target_id,sector_run,mode[,planet,sectors]`)
→ one job per unique (tic, run, planet, mode). Per job:
(1) **seed XML** — first XML (user dirs → MAST cache → live MAST) in the run
range, newest sector first, that carries the TCE (`xml_has_planet`); same-mode
family pass first, any-XML pass flagged `seed-family-fallback`; the MAST path's
mechanism (0) (`tec_products.resolve_run_product`) resolves the *exact run*
(newest reprocessing of that run) before per-sector candidates;
(2) **data sectors** — `--sectors` user override > DV-XML `sectorsObserved`
(position-i LUT, leftmost char = sector 0, cross-checked against
`differenceImageResults` on 47 SME rows) > per-planet
`differenceImageResults` (flagged `sectors-from-differenceImageResults`) >
local+MAST auto-discovery (flagged `sectors-auto-discovered`);
(3) **flux products** — prefer the run's single *federated* dvt
(`tec_products.resolve_run_dvt`), else per-sector dvt/vt FITS (user dirs →
cache → MAST exact-name → portal search → astroquery), family-pass-strict with
any-family fallback flagged `fits-family-fallback`; if any sector's FITS is
missing → **LC fallback** (2-min SPOC LCs federalized to one (time, flux)
`.npy`; `lc_fallback=True` + note; missing LC sectors omitted, `_missing_sectors`
recorded, job proceeds);
(4) driver launch ([`modshift_tess.py`](../modshift_tess.py), `cwd=inhouse/`, per-job wall timeout,
log per job); (5) post-run: page/stat existence scan, `timing.json` fold-in,
status `"ok"` = (returncode 0 AND pages non-empty) else `"error"`; batch outputs
`summary.json` (run manifest first: inputs, config snapshot+tally, git
identity, timing distribution) + `modshift_stats.csv` (documented `#`-header
mirroring the manifest; one row per TCE, alt_/med_ 15-stat columns, failures
column; write failure = warning only).

**Candidate findings (severity finalised at P5):**

| cand | Sev? | What | Evidence |
|---|---|---|---|
| W1 | M (deploy semantics, latent; **not observed** in the 2026-11-05 / 2026-11-08 1k runs — `"fit": null` count = 0 of 1 688 + 1 990 stats.json) | **Fit-failure → `ok`:** if `trpz_fit` returns `None` (min points < 20, or `pgmcmc_model` err/invalid), the driver falls back to the SPOC-ephemeris trapezoid model (all production paths start with `model=None`) and still exits 0 → wrapper status `ok`, page pair rendered; only `.stats.json` `"fit": null` + a log warning distinguish it. One page of a pair can silently use a *different model source* than the other (fit None on alt, ok on med) | modshift_tess.py L852-858, L865-868; modshift_page.py L1397-1398/1496-1498; wrapper L1483 |
| W2 | M (deploy semantics) | **Stale-cache shadowing "most recent":** user dirs → cache hit *always* short-circuits MAST. The owner's rule is "MAST-sourced ⇒ most recent reprocessing wins"; the shared cache is a MAST artifact, so a stale cached reprocessing of a TIC/sector will be served without ever asking the portal. Provenance is *recorded* (`fits_detail.family/dversion`, `seed_task_id`) but not *enforced* | wrapper L936-945 (seed XML), L1005-1040, L1343-1390 (FITS); `find_file_in_dirs` L601-642 |
| W3 | M (deploy semantics) | **LC fallback + partial-sector pages still `ok`:** any one sector's FITS miss flips the *entire job* to the 2-min-LC flux source (different conditioning than the dvt/production flux — the code itself flags this), and LC-missing sectors are simply *dropped* while the job still completes `ok` with `_missing_sectors` recorded. A consumer filtering only on `status=="ok"` gets a different-scientific-input page as if it were the production one | wrapper L1416-1447, L1116-1210; note L1437-1443 |
| W4 | M (ops semantics) | **No `declined/flat` status class:** the driver's clean rejects (e.g. the flat-model gate, `make_modshift_page` raising) surface as an *uncaught traceback → exit 1 → `"error"`*, indistinguishable from an infrastructure failure in `summary.json`; the earlier `paged/flat/error` tallies were derived by log parsing at analysis time. For deployment the TCE populations (81 silent + 250 FT-no-pass in the 1k) are *expected* outcomes, not errors | modshift_page.py L1113-1114; modshift_tess.py L982 (main returns 0 only on full success, exceptions propagate); wrapper L1484-1486 |
| W5 | m | **`--retries` is decorative:** the CLI value is stored in the task dict + manifest, but no download call in the pass reads `task["retries"]`; actual retry behaviour is fixed inside `tec_products` (`_portal_call` retries=4, `_http_get` `RETRIES_DEFAULT`) | wrapper L1562 (store), L1659 (manifest), L1811 (CLI); tec_products.py L520-562, L815-902 |
| W6 | m | **No BLAS/OMP thread pinning anywhere in [`inhouse/`](../):** N pool workers × numpy default threads (≈ physical cores) → oversubscription (10 workers × 72 threads on the GH node ≈ 720 BLAS threads). Prior runs pinned it externally (11-08 DVT run: 6 BLAS threads via env). Deployment relying on bare CLI defaults will thrash on big shared nodes (perf, not correctness; AGENTS 10 % headroom rule) | greps: zero OMP/BLAS refs in `inhouse/*.py`; wrapper L1885 (`ProcessPoolExecutor(nproc)`) |
| W7 | m | **Batch abort on worker-external exception:** `run_one_page`'s internal `try` starts at L1259; an exception before it (e.g. `os.makedirs(out_dir)` at L1250 on a full/broken filesystem) propagates through `fut.result()` (L1888) and kills the whole batch with partial (unwritten) summary | wrapper L1250 vs L1259; L1885-1890 |
| W8 | m (latent) | **Seed XML sectors-scope:** `resolve_seed_xml` takes the first planet-carrying XML, newest sector first. If that XML is *per-sector* scoped (not the run's federated XML), `sectorsObserved` covers only its sector(s) → `data_sectors` silently shrinks with `sector_source="dv-xml sectorsObserved"` and no flag. The MAST path is guarded (mechanism 0 = exact run); the risk is user-dir/cache content only | wrapper L934-952, L1287-1290; battery test planned (P3) |
| W9 | i | Per-sector FITS "fast path" builds exact-name candidates from the *seed XML's* `run_ts`; per-sector 2-min SPOC products normally carry their own (different) reprocessing stamps, so this attempt usually 404s before the correct portal-search path runs (harmless; one wasted round-trip per miss) | wrapper L1352-1362 |
| W10 | i | `sectorsObserved` decoded as a **position-LUT** (leftmost char = sector 0), explicitly NOT binary; the two encodings agree on all 47 SME-batch rows (per the docstring); direction to be re-verified against [`code/gather_tce_fromdvxml.py`](../../code/gather_tce_fromdvxml.py) at P2 | wrapper L723-750 (docstring cites the 47-row cross-check) |
| − | ok | verified: `find_file_in_dirs` keeps the owner semantics for *user* dirs (first dir with a match wins, newest-in-dir by `pipelineTaskId`/`DVVERSN` → mtime → name); `lc_fallback_product` correctly ignores a 3rd sector-ID column, drops non-finite points, sorts by arrival time | wrapper L569-598, L1186-1206 |

### P0.3 Shared product acquisition — [`inhouse/tec_products.py`](../tec_products.py) (read 2026-11-19, 992 LOC)

**Contract.** Single acquisition path for both wrappers, per (TIC, sector,
kind): user dirs (recursive walk, stat-free name pre-filter) → product cache
→ live MAST: (a) portal exact-name download endpoint
(`…/Download/file/?uri=mast:TESS/product/<name>`, atomic `.part` + `os.replace`,
no search index needed), (b) astroquery search fallback. Recency keys:
`pipelineTaskId` (XML), `DVVERSN` (FITS), `_prod_recency` (MAST names: run-ts
then per-product num; FFI = (0,0) → portal-order ties). Authoritative rule
(`resolve_run_product`): the run in the TCE table is fixed; "newest" only
disambiguates reprocessings of that *same* run.

**Candidate/verified:**

| cand | Sev? | What | Evidence |
|---|---|---|---|
| T1 | M (latent; **not observed** — 1k run: 320 run products, dvnum uniformly 971, zero per-product numbers ≤ 600; risk materialises for old reprocessings / LC lcnums with small numbers) | **`name_sectors` loose matcher absorbs per-product numbers:** it extracts 1–4 digit runs (1–600) anywhere in the name, so a dvnum/lcnum in [1,600] becomes a *phantom sector*. Verified empirically: `tess2025245102025-s0014-s0086-…-0055_dvr.xml` → sectors {14, 55, 86}; `…-0512-s_lc.fits` → {55, 512}. Two failure directions: (a) the run's XML/dvt **fails** `resolve_run_product`'s `name_sectors(fn) != {run}` test → the authoritative run selection is skipped; (b) `find_product_in_dirs` may serve a file to a sector request equal to its dvnum/lcnum (wrong-sector product). Affects wrapper sector auto-discovery (`_available_sectors_local`) too | tec_products L96-116, L288, L804; wrapper L688-690; measured repro in this doc §P0.3 |
| T2 | m (ops) | **Empty MAST portal result is cached with no TTL:** `mast_tic_observations` caches a transient empty product list for the process lifetime (the pool workers live for the whole batch) → every later lookup for that TIC in that worker silently skips MAST discovery for the rest of the run | tec_products L596-631 |
| T3 | i | FFI recency tie-breaks are portal-order-dependent (`_prod_recency` = (0,0) for all FFI names, `mast_latest_product` keeps the first on ties) | tec_products L680-692, L739-743 |
| T4 | i (layout) | Two cache layouts coexist: wrapper per-target `cache/tess_phot_<tic>/` vs `resolve_product`'s flat `cache/mast/`; recursive cache scans find both, but `discover_sectors` only scans the per-target subdir (future discovery of LC fallback products in `cache/mast` would miss them) | wrapper L687-691, L832-836; tec_products L982 |
| T5 | i (dual-source) | Engine fallback literals are a *second* copy of the `DEFAULTS` (e.g. `flag_dmm_max 1.5`, `flat_model_gate 1e-10`); intentional and documented, but a drift between the two is a silent parity break — P3 battery: automated `cfgget`-literal vs `DEFAULTS` cross-check | config.py L50-142 vs all `cfgget` literals in the engines |
| − | ok | verified: atomic downloads (`.part` → `os.replace`), `download_mast` size>0 re-use, recency ordering key, strict-vs-relaxed family passes, FFI/2-min naming regexes against real names, `resolve_run_dvt` exact-basename pairing (`…-00971_dvr.xml` → `…-00971_dvt.fits`) | tec_products L437-446, L569-743, L815-913 |

### P0.4 Configuration — [`inhouse/config.py`](../config.py) (read 2026-11-19, 350 LOC)

**Contract.** `DEFAULTS` = the parity-verified values (explicit "do not
change without re-paring"); YAML `load_config` hard-errors on unknown keys /
type errors (a silently-ignored typo would corrupt a parity run — accepted
design trade-off: partial files allowed, absent keys take defaults);
`_`-prefixed provenance keys (`_meta` from `snapshot_config`) are preserved
unvalidated; every page embeds the fully-resolved config + source + git
commit (`.stats.json["config"]`, `<stem>.config.yaml` sibling, and the
run-level `run.config.yaml`).

| cand | Sev? | What | Evidence |
|---|---|---|---|
| G1 | i | `DEFAULTS` includes `model.limb_u_default [0.5,0.35]` quadratic — used only when the DV XML carries no limb-darkening; parity of that specific knob against TEC's SPOC-derived values is an input-side question (TEC gets u from SPOC fits in the XML, as we do) — verify at P2 that the port never *uses* this default on the 1k population (all XMLs carried `allTransitsFit` limbDarkeningModel) | config.py L120; modshift_tess ephemeris read (L799-813) |
| − | ok | verified: strict key/type validation incl. bool-vs-number, matrix-shape checks, `overrides_count` (manifest "N knobs != defaults"), snapshot round-trip (`_meta` preserved), defensive `cfgget` for hand-built sections | config.py L171-219, L290-297, L320-350 |

### P0.5 Stage map and TEC correspondence (summary)

```
CSV rows ─▶ WRAPPER (inhouse_page_wrapper)          job = (tic, run, planet, mode)
             ├─ product resolution: tec_products (user dirs → cache → MAST)  §P0.2 §P0.3
             ├─ seed DV-XML ─▶ ephemeris (modshift_tess._read_eph: period, epoch
             │    (sectorsObserved LUT / differenceImageResults)   BJD-2457000, T14, depth, b/rp/u, law, snr)
             └─ driver subprocess (modshift_tess.main)
                 ├─ conditioning: dvt_fluxes.make_fluxes  [dvts 1+LC_DETREND → flux_med;
                 │                sesmes smoothn edge-detrend → flux_alt]   (TEC: fluxts_conditioning.py)
                 │                or driver _median_condition (LC path only)
                 ├─ fit: modshift_page.trpz_fit → trpz_fit.py (pgmcmc port)  (TEC: pgmcmc.py + modshift_test.py)
                 ├─ stats + render: modshift_page.make_modshift_page
                 │    (pri/sec/ter/pos scans, FRed pool, FA1/FA2 trials,
                 │     Odd-Even, DMM, Shape, TAT via smoothn.convolve,
                 │     cell table via tec_stats_table)              (TEC: modshift.cpp + tlc_model)
                 └─ outputs: <stem>_{alt,med}.pdf + .stats.json (_write_page_stats, _flags)
             wrapper: summary.json (run manifest) + modshift_stats.csv (modshift_stats_csv)
tier/flags downstream: TEC rank_tces.py (NOT part of the port; P2 replays vs runs)
```

*P0 complete — all four driver-cluster modules read in full + the config
layer; findings F1–F13 (+F14–F17 below). P1.1 (fit engine) next.*

#### P0.5 addendum — findings F14–F18

The following living-table rows correspond to the P0.3/P0.4 candidates above
(T1, T2, T4, T5 → F14–F17; G1 → F18) and are appended to the living table
above this section. (F19 was added from P1.1.)

---

## P1.1 Fit engine — [`inhouse/trpz_fit.py`](../trpz_fit.py) (680 LOC) + [`tlc_model.py`](../tlc_model.py) (218 LOC) + `modshift_page.trpz_fit` glue (read 2026-11-19)

### Verbatim-diff result vs the chain (all PASS)

Function-by-function diff of the port against [`code/pgmcmc.py`](../../code/pgmcmc.py) +
[`code/modshift_test.py`](../../code/modshift_test.py):

| Port function | Chain source | Diff result |
|---|---|---|
| `pgmcmc_one_mcmc_step` | pgmcmc.py L65-120 | verbatim (RNG draws: 4×`randn` + conditional `rand` per free param — replay fidelity critical, see below) |
| `pgmcmc_setup` | pgmcmc.py L472-572 | verbatim **except** the debug-figure block (pgmcmc.py L541-546) and `pgmcmc_save_state` (L570) — both provably inert in the chain: the chain driver sets `ioblk.parm.debugLevel = 3` at L438 **then `= 0` at L487 before** `pgmcmc_setup` (L495), so the figure/print branches never run in the production chain. Port omits them; faithful |
| `boundedvals` / `unboundedvals` | pgmcmc.py L775-814 | verbatim (logistic map, same prints on non-finite) |
| `pgmcmc_run_minimizer` | pgmcmc.py L816-881 | verbatim; tolerances 1e-5/1e-5/2000/2000 lifted to kwargs with the same parity defaults; 6 starts |
| `minimizer_likehood` | pgmcmc.py L883-890 | verbatim |
| `phaseData` / `trapezoid` | modshift_test.py L48-89 | verbatim (incl. the `bigT==littleT` → `depth/0` branch: both sides produce inf that `np.where` discards because the branch condition is empty — parity, no NaN in `modellc`) |
| `pgmcmc_model` | modshift_test.py L91-140 | verbatim **plus** the 2026-11-01 parity-preserving band speedup (below) |
| `pgmcmc_likehood` | modshift_test.py L142-181 | verbatim **plus** the same speedup (precomputed `fitdata` index + normlc/errData slices; `likecount++`, chi2, log10, best-tracking identical) |
| `pgmcmc_calcvals` / `pgmcmc_physvals` / `pgmcmc_prior` | modshift_test.py L188-284 | verbatim (littleT = ratio×BigT at index 4; bounds = calcval+physval double check; flat log-prior) |
| ioblk build (seeds, bounds, sampleit, fitdata, fixed, errData, scls) | modshift_test.py L432-490 | matches 1:1 (samplen 15; cadlen median-diff; fitregion 4; sampleit =\|phi\|<1.5·T/P; fitdata =\|phi\|<4·T/P and ≤0.25; fixed [1,0,0,0,0]; seeds [Per, To, Depth/1e6, T14, 0.3·T14]; bounds Per±0.1 / To±T14 / 0…10·depth / 0.1T14…3T14 / ratio≤1); `np.random.seed(20261026)` **before** setup, setup before the 6-start minimizer — same order as chain L428→L495→L497 |

### Band speedup — independent soundness analysis (the one genuine deviation)

`_perf_precompute` restricts the trapezoid evaluation to
`|phase(t, seed_To)| ≤ (to_shift + ½·BigTmax + cadlen)/P`, where the chain
evaluates the full light curve and relies on the trapezoid returning exactly
1.0 outside `|t−To| ≤ ½·BigT`.

- Excluded points get model 1.0 in **both** codes **iff** no minimizer
  iterate puts them in support. With To ∈ [seed−to_shift, seed+to_shift]
  and ½·BigT < ½·`physval_maxs[3]` (logistic bounds), a point is in support
  for some iterate only if its **circular distance** from seed_To
  (≤ ½·cycle, exactly what `phaseData` returns) is `≤ to_shift + ½·BigTmax`.
  The circular-distance triangle inequality (`d(t,To) ≤ d(t,seed)+d(seed,To)`)
  makes the band test necessary-and-sufficient. The `+ cadlen` margin covers
  subsampled offsets (≤ cadlen/2 each side; the chain's block spans ±cadlen/2
  around the sample point). ✓ Sound for all NM iterates (bounds are fixed).
- Residuals sum the **same** index set (`fitdata & band` ⊃ `fitdata` outside
  the band only where the model is identically 1.0), same summands, same
  order → bit-identical chi2 per evaluation → identical NM trajectory. ✓
  (Consistent with the 2026-11-01 verification probe
  [`tests/agent/probes/perf_fit_equiv_check.py`](../../tests/agent/probes/perf_fit_equiv_check.py), incl. the near-tie 441808642.)
- One standing assumption: `P ≫ duration` (a ½-cycle point is far from
  support: needs ½P > to_shift + ½·BigTmax = 2.5·T14, i.e. P > 5×T14).
  Holds for TESS TCEs (T14 ≤ few hours, P ≥ hours–years); a TCE with
  P < ~5×T14 is not in this population. **Noted as a standing assumption,
  not a finding** (the 1k suite would catch drift if it ever fired).

### `tlc_model` (fallback-page model only)

`occulted_fraction` verified against an **independent analytic annulus
integration** (scipy.quad) for all 8 limb-darkening laws at 6 (z, p)
combinations (central, partial, out-of-transit): agreement ≤ 7e-11.
Used only when `make_modshift_page(model=None, b, rp)` (the F1 fit-failure
fallback and any b/rp-carrying no-model call) — **not** in the fitted
trapezoid path that produces the parity-verified statistics. Verified OK.

### Depth seed — divergence from the chain (finding F19)

Chain: depth seed is unconditionally `at_depth` from `tce.h5`
(modshift_test.py L466; bounds 0…10×seed). Port: same value when the DV-XML
depth is > 0 (always true for the 612 both-paged TCEs — confirmed by the
1k suite), but a **dip-estimate branch** takes over when the XML depth ≤ 0
(modshift_page.py L1400-1417). Empirical case: **342332827-p2**
(XML depth 0 ppm): port fit pinned at its 10× bound → 255 197 ppm depth
page; TEC's side is `no_tec/NO-REPORT` (TEC did not page this TCE). → F19.

### Noted (no finding)

- `mode(model)` vs C++ `1.0` subtraction on the fitted trapezoid: the model
  is 1.0 out of transit (trapezoid) so the two coincide for the fit path;
  the F1 fallback (TLS model) is likewise 1.0 OOT. P1.2 will re-verify the
  baseline handling in the stat engine.
- `period/epoch` truncated to `%.6f` inside the page engine
  (modshift_page.py L1093-1094) to replay the C++ invocation constants
  ([`modshift_test.py`](../../code/modshift_test.py) L528-529 `{:f}`) — verified in place; exercised by the
  427240420 p1 probe (927.0887 replay) cited at L1087-1092.

---

*P1.1 complete — findings: F1 (corrected), F19.*

---

## P1.2 15-statistic engine — [`inhouse/modshift_page.py`](../modshift_page.py) stat core (L114-1236), [`tec_stats_table.py`](../tec_stats_table.py), [`smoothn.py`](../smoothn.py) (read 2026-11-19)

The port's statistics core is a function-by-function transcription of the
C++ `modshift.cpp` engine (the chain's actual stat producer, compiled and run
by [`modshift_test.py`](../../code/modshift_test.py)). Every one of the 15 statistics plus the FA/FRed/
depth-factor/times constants was diffed against the ground truth.

### Function-by-function diff vs [`code/modshift.cpp`](../../code/modshift.cpp) (ALL VERIFIED)

| Port symbol (location) | C++ source | Diff result |
|---|---|---|
| `_phase_c_unit` (L142) | MAIN L162-167 (epoch step-back) + L179-182 / DO_SHIFT L540-546 | frame [−0.25,0.75) with `>0.75 → −1` wrap, verbatim. C++ `int(x)` truncation ≡ Python `%1` because the epoch step-back (both sides) guarantees `t−epoch ≥ 0` for TAT/OE as well (even epoch − P stays ≥ 0) → identical frames |
| `_center_and_geometry` (L335) | MAIN L165-234 | epoch step-back ✓; `baseflux=MODE(model)` ✓; zero-baseline on the model's own OOT level for BOTH flux and model (MODSCALE-consistent) ✓; documented deliberate deviations: (a) tstart/tend = min/max of the in-transit blob restricted to ±0.25 · P, vs C++ first/last scan whose `for(...) { ...; i++; }` has a **double increment** (L197-215, visits every second point) — audited as a C++ gate-scan defect and fixed deliberately ([`inhouse/docs/iterations/decision_inhouse_vs_tec.md`](iterations/decision_inhouse_vs_tec.md), "Edge-behavior audit"; unreachable anyway: symmetric trapezoid blob always surrounds phase 0, [`tests/agent/probes/gate_branch_probe.py`](../../tests/agent/probes/gate_branch_probe.py)); (b) `fullmoddepth` at min-\|phase\| point vs C++ first phase>0 point (skipped scan) — equal for models symmetric about 0 (verified; C++ L234 `fabs`) ✓; flat fallback ±0.0208333 d = 1/24 d ✓ L224-228 |
| `_mode` (L135) | MODE (~L1285) | sort + longest run of strictly-equal doubles; first longest-run wins ties → smallest among tied modes. `np.unique`+`argmax` is the same rule and same equality semantics ✓ |
| `_mad`/`_inverfc` (L129/114) | MAD/MEDIAN/INVERFC (L1263/1339/1289) | verbatim: even-median average rule, 2-Newton `INVERFC` with the same p≥2/p≤0 branch ✓ |
| `_scale` (L155) | MODSCALE (L471) | C++ is a 1e-8-tolerance line search about the RMS optimum; port uses the closed form `Σ(fm)/Σ(mm)` = the exact optimum C++ converges to ≲1e-8 (documented in docstring) ✓ |
| `_outlier_keep` (L199) | DO_SHIFT L604-651 | vectorised then banded; exact k-th selection ≡ `np.sort` middles, bit-identical (probes `band_outlier_keep_check.py`, `vectorize_outlier_keep_check.py`); band size = memory policy only (documented; 486 GiB crash class removed) ✓ |
| `_do_shift` primary/sec/ter/pos scans (L540-650) | DO_SHIFT L529-810 | shift grid, `chi2inlow` min / `chi2outlow` min / `chi2outhigh` max away from pri/sec, `chi2terlow` min away from pri/sec with the 4·widthfac band — structure, sentinels (±BIG ↔ 9E9/−9E9) and event-phase wraps (`>−0.25` → +P) all match ✓ |
| chi2med + FRed pool (L652-718) | DO_SHIFT L811-843 | the `widthfac -= 0.01` is a **sibling after the for-loop** in C++ (once per while-pass; band fixed within a pass) — the port reproduces exactly that (documented at L652-663, the stale "tautology" comment corrected at L674-680); pool mask ≡ C++ (±P copies are vacuous in the C++ frame but preserved for frame-independence) ✓; FRed = `sqrt(nintrans)·STDEV(convpool)/RMS(residpool)` with the L842 `rmsmin` overwrite feeding `depsig` at L863 ✓ (RMS = population; STDEV = population — both ≡ `np` defaults) |
| FA thresholds (L720-724) | L846-847 | `sqrt(2)·INVERFC(dur/(P·20000))` / `INVERFC(dur/P)` verbatim ✓ |
| depfacs + sig* (L726-762) | L849-873 | sentinel → chi2med mapping ≡ C++ `if(==9E9)` zeroing; `sigpos = −tdepth·(2·chi2med−chiouthigh)/den/depsig` ✓; **the C++ sub-1e-2 zeroing (`if(|sig|<1E-2) sig=0`) is NOT reproduced — F21** (latent: 0/30 000 suite cells affected, scanned) |
| `conv` / shape (L774, L1155-1158) | L890-894 + L253-255 | conv = `tdepth·(chi2−chi2med)/(chi2inlow−chi2med)` over the main scan; shape = `max/(max−min)` with the same ≠0 guard — port computes it on the main-pass conv only, matching the C++ post-`DO_SHIFT` ordering (TAT/OE/DMM run before, each with their own DO_SHIFT; the conv the shape uses is the final main-scan one) ✓ |
| `_tat` (L808) | TAT L332-393 | split `ph≤0 ∨ ph>0.5` vs `0<ph≤0.5` verbatim; `siglr = |L−R|/sqrt(Lerr²+Rerr²)` verbatim; port adds a depsig≠0 guard (C++ would 0/0 → inf on the exactly-flat edge; port returns "not run" — strictly safer, measure-zero difference, documented in code) ✓ |
| `_oe` (L853) | OE L394-463 | 2·P fold, `>0.75 → −1` wrap, keep `ph<0.25`; odd at epoch / even at epoch−P; `sigoe` formula verbatim; the wrap is load-bearing (keeps BOTH halves of each parity transit; a raw `%1` would drop the negative half) — reproduced ✓ |
| `_dmm` (L911) | DMM L269-327 | events at epoch+k·P ≤ tlast; strict window `±1.5·duration`; `j>1` in-transit (`model≠baseflux ∧ |model|>1e-10`); per-event depth = MODSCALE × fullmoddepth with the **signed** scale (C++ L316) ≡ port dot/dot × \|fullmoddepth\| (C++ L234 `fabs`) ✓; `mean/median` with median≠0 else 0 ✓ |
| `_bin` (L981) | BIN_NOERR L1444 (**live** in `PLOT` L920-922) | display-only binned profile (page render L1612-1620); per-bin mean + SEM (`stdev/sqrt(n)`) — the CORRECT reading of the C++ comment header; the C++ implementation itself has the `bindat[2]` defect (L1502) — **F20** ✓ (port correct; TEC's binned-panel error bars wrong) |
| 17-float row order | L258 `cout` | [`tec_stats_table.py`](../tec_stats_table.py) TEC_INDEX/DERIVED verified field-by-field against the C++ emission order (pri,sec,ter,pos,oe,dmm,shape,TAT,fa1,fa2,fred, 4×φ, −secfac·tdepth, depsig); the four difference stats are correctly flagged DERIVED; uid parse `split("-")[1]` checked against the batch CSV layout (`277507814-1-S14-86`) ✓ (read-only comparison tool; no engine risk) |

### [`smoothn.py`](../smoothn.py) vendor copy

`diff` against [`code/smoothn.py`](../../code/smoothn.py): the **only** textual difference is a
trailing-whitespace character on one docstring line (L6 of the copy). The
functional body is byte-identical, so the detrended/masked flux path is
numerically indistinguishable from the chain's. Only concern is F22
(matplotlib at import).

### Flat/degenerate model — documented behaviour (ties to F4)

C++ main is UNCONDITIONAL about the stats row (L258): even the j≤1 flat-model
path (tstart/tend defaulted to ±1/24 d, L224-228) runs TAT/OE/DMM/DO_SHIFT and
emits the row (zeros + a NaN convolved profile; probed:
[`tests/agent/probes/degenerate_sweep.py`](../../tests/agent/probes/degenerate_sweep.py)). The port instead raises
`flat_model_gate` (modshift_page.py L1113-1118) → no page → status `error`.
Population instance: **455896112-p1** (flat, declined; in the known
"5 declined TCEs" set). This is the paging-population consequence of F4's
clean-decline-vs-infra-failure status gap — carried under F4, not a new
finding (report-first: no change this pass).

### Sub-threshold notes (no findings)

- C++ `MODE` initial-run subtlety (first value only adopted via the
  count-change branch) reduces to the same tie rule as the port's
  `np.unique`/`argmax` — verified above.
- MODSCALE tolerance (≲1e-8 in scale) and the closed-form identity — a
  <ppm-level absolute effect at 1000 ppm depths, inside the gate's exact/
  10-σ buckets.
- The TAT/OE extra depsig≠0 guards (vs C++ 0/0 → inf) — measure-zero,
  safer direction, documented in code.

---

*P1.2 complete — findings: **F20** (C++ `BIN_NOERR` `bindat[2]` defect, live in `PLOT` L920-922, display quirk, report-only), **F21** (missing sub-1e-2 sig zeroing — latent,
0/1k cells), **F22** (smoothn matplotlib-at-import).*

---

## P1.3 Flux + conditioning — [`inhouse/dvt_fluxes.py`](../dvt_fluxes.py) (645 LOC), [`inhouse/tec_detrend.py`](../tec_detrend.py) (266 LOC) (read 2026-11-19)

Ground truth: `code/dvts_bulk_resamp.py::dvts_resamp` (iteration-1 build) and
[`code/ses_mes_stats.py`](../../code/ses_mes_stats.py) L404-570 (iteration-2 detrend + the L523 emission gate)
feeding [`code/flux_triage.py`](../../code/flux_triage.py), which the C++ [`modshift_test.py`](../../code/modshift_test.py) consumes via
the `tess_sesmes`/`tess_dvts` h5d pair (L407-421). `tec_detrend` + `smoothn`
were verified in P1.2 (vendor-faithful).

### `tec_detrend.py::detrend_with_smoothn_edgefix` vs [`code/fluxts_conditioning.py`](../../code/fluxts_conditioning.py) L117-310

Line-by-line diff: **verbatim**, except (a) the two hard-coded constants
`filterCircularShift=20` / `smthparm/100.0` lifted to kwargs with the same
defaults; (b) `statsmodels.robust.mad` → local `robust_mad`
(C=1.4826, `1.4826·median(|a−med|)` — the identity quantity; the only
behavioural difference, NaN-filtering, is unreachable: the edge windows are
drawn from the finite detrended flux by construction); (c)
`if secNum is not None` vs `if not secNum is None` (equivalent).
Parity-preserving copy — no finding.

### [`dvt_fluxes.py`](../dvt_fluxes.py) vs the chain (dvts_bulk_resamp + ses_mes_stats)

| Claim (in-house) | Ground truth | Verdict |
|---|---|---|
| `_resamp_dvts` ≡ `dvts_resamp` grouping | dvts_bulk_resamp L98-145 | trim-to-integral ✓; group-MAIN for time/lc_init/lc_med_detrend ✓ (in-house keeps MEAN); chain group-**SUMs** `pdc_flux` (global factor ≈ RESAMP: the detrend is a ratio of the same array → cancels; verified by the 1k alt-branch parity + the anchor A/B of dvt_fluxes L599-604: med bit-identical, alt ≤1e-6 rel) ✓; valid mask `finite(time)∧finite(lc_init)∧finite(pdc)` + leading-invalid-group trim ≡ L127-160 ✓; **the chain's pre-trim `time < min−30d → NaN` (L98-104) is absent in the port — F24 (latent, 0/37 measured)** |
| ootvd / phase | ses_mes_stats L444-447; `phaseData` | `\|φ\| < T/2/24/P` strict, same phase frame ✓ verbatim |
| `durat` + search window | ses_mes_stats L377-379, L326, L557 | `int(ceil(6·min(max(pulsedur, fitdur), 15.0)))`, cadPerHr = 6 (chain L326) ✓; the Issue-2b pulsedur evidence (18269802 p2) is reproduced correctly ✓ |
| detrend call + args | ses_mes_stats L556-558 | fixEdge=True, medfiltScaleFac=10, gapThreshold=5, edgeExamWindow=8, edgeSig=6.0, edgeMinCad=50, secNum ✓ verbatim |
| secNum assignment | ses_mes_stats L430-440 | chain: `ones` fallback + per-sector `(cad≥start)∧(cad≤end)` overwrite (last wins) on the RESAMPLED cadence; port: same window rule mapped to resample groups by majority vote (documented L262-306; identical for non-seam groups, differs only on visit-seam-straddling groups where the chain's mean-cadence test falls in the seam gap → fallback 1 — sub-threshold: a single mis-leveled point out of thousands, absorbed by the smoothn local fit; no suite evidence of impact) — noted, no finding |
| `flux_med = 1 + LC_DETREND` | modshift_test L416-421 | ✓ verbatim (+ the h5d-consumption path `make_fluxes_from_sesmes` ≡ the same read: time/validData/altDetrend) |
| skyline loud-cadence excision NOT applied | ses_mes_stats L417-421 | module docstring documents the A/B anchor evidence (TOI-3530 S14-86: production keeps the transits) — deliberate, verified-in-place; kept as reference (`skyline_badtimes`) |
| candidate-specific extension `TCE_{pn}` | dvts_bulk_resamp L68, L77 | ✓ chain loops one h5d per candidate; the 18269802 p2 evidence (valid set 10877→8122, in-transit Δ up to 4.7e4 ppm) is accurate against the loop |
| chain emission gate **not** reproduced | ses_mes_stats L521-523 + flux_triage L133-198 | **F23** — the port pages the cohort TEC never stats (247/250 FT-no-pass, 55/57 unfiled T3, README §1); policy decision required (same class as F19) |

### Zero-divergence cohorts (population evidence tying into the known open issue)

From the 1k full-precision cells CSV (30 000 cells; 612 both-paged):

| cohort | cells (TCEs) | stats | mechanism (measured) |
|---|---|---|---|
| A: port = 0, TEC ≠ 0, both paged | **85** (44) | odd_evn **77**, tat 4, ter 3, pos 1 | port declares the subtest not-applicable (a sub-fold fails its ≥1-in-transit/ok gate) → the stat is set to its 0.0 with `na_=True`; C++ has no "not run" concept — it always runs the sub DO_SHIFT (j≤1 → default ±1/24 d window) and emits a finite value. Live instance **123408849-p1 alt**: port `odddepth_ppm = 0.0` (odd parity sub-fold empty of in-transit points) → sigoe 0.0 (na) vs TEC odd_evn 1.035 (0.787 med). stats.json: `runs/archive/inhouse_1k_s14_86_dvt_2026-11-08/per-target-results/0000000123408849_S14-86_2min/..._alt.stats.json` |
| B: TEC = 0, port ≠ 0, both paged | **7** (6) | tat 4, ter 2, pos 1 | mirror image: the C++ sub-computation degraded to its 0 and the port's did not (314213956-p1 tat alt 2.16, 324596129-p1 tat med 48.85, 388219627-p2 tat med 8.48, 85896197-p3 tat alt 4.42, 376080406-p1 ter med 1.94, 171510762-p1 ter alt −72.5, pos med 22.4) |
| C: denom_zero (excluded from relerror) | 7 | ter 2, pos 2, tat 3 | same B/A families; relative error undefined, excluded from all severity totals |

Cohorts A+B+C = **99 cells / ~55 TCEs** = the entire residual of the
known issue "TAT and the chi-square fits of secondary/tertiary/positive do
not match" plus the OE-degeneracy class (the 77 OE cells of A dominate).
The structural difference is the subtest **degeneracy handling**
(port's explicit `na_` gates vs C++'s always-compute with the ±1/24 d
default window), not the core scan. Root-causing WHY each side's sub-fold
degrades (point-set vs scan vs gate) is the next engineering step; this
review scopes it and quantifies it. (F21's sub-1e-2 zeroing is a
separately-proved micro-gap that does **not** explain any of these cells —
verified: no A/B/C cell has a nonzero value < 0.01 on pri/sec/ter/pos.)

---

*P1.3 complete — findings: **F23** (chain pre-stat gates/triage not
reproduced — paging population, policy), **F24** (dvts time-anomaly pre-trim
absent — latent, 0/37 measured); 99-cell zero-divergence cohort quantified
and attributed.*

---

## P1.4 Page + tier-flag emission — output half of [`inhouse/modshift_page.py`](../modshift_page.py) (read 2026-11-19)

### Flag rules — 12/12 verbatim vs C++ PLOT L984-1024 (`_flags` L1513-1538)

| cell | rule (port and C++, verbatim) |
|---|---|
| Pri | `sigpri / fred < sigfa1` |
| Sec, Ter, Pos | `sigx / fred > sigfa1` |
| Pri-Ter, Pri-Pos | `(sigpri − sigx) < sigfa2` |
| Sec-Ter, Sec-Pos | `(sigsec − sigx) > sigfa2` |
| Odd-Evn | `sigoe > sigfa1` |
| DMM | `depthmedmeanrat > 1.5` |
| Shape | `shape > 0.3` |
| TAT | `siglr > sigfa1` |
| FA1 / FA2 / FRed | always neutral (no flag), as in C++ |

Edge note (not a finding): the port's `(fred or 1e-9)` divisor guard keeps
the boolean identical to C++ in every C++-defined case; the ONLY divergence
is `fred == 0 ∧ sig == 0` where C++'s NaN comparisons are all false but the
port's `0/1e-9 < sigfa1` makes the **Pri** flag red. Measure-zero corner
(fred 0 requires a flat residual or an empty pool), not observed in the
population (no 0/0 cells in the 30 000-cell scan — every zero-class cell
above has one finite side).

The driver's consumer metadata `flags_red` (modshift_tess.py L498) is the
same `_flags` filtered to truthy — consistent; the in-page red colouring uses
the same dict (`_draw_table` L1854).

### Statistics box, panels, provenance

- **Statistics box** (`_draw_table` L1834-1879): 15 columns in the TEC
  value order; flagged values red; the **dagger (†)** on a 0.0 that did not
  run (the `na_` set: Pri/Sec/Ter/Pos/Odd-Evn/TAT) is a documented in-house
  *additive* meaning overlay — the printed value is unchanged. ✓ design-intent
  (distinguishes "not applicable" from "measured 0"; see the F21/§P1.3 cohort
  work — it is exactly the mechanism that makes the 85+7 zero cells
  interpretable on the page).
- **Full-phase panel** (`_draw_full` L1882-1960) ≡ C++ PLOT L1026-1043:
  red faint data haze (ps 0.1), blue binned curve, single black model line,
  grey wrap box [0.75,1.25], event markers (pri/sec up, ter white up, pos
  down; absent events omitted — equivalent to TEC's off-axis −2P markers),
  two cycle copies, y-range from the binned span then widened to the data
  (= C++'s `set autoscale y` semantics, documented L1913-1916). ✓
- **Convolved-depth panel** (`_draw_conv` L1961-2044) ≡ C++ 2nd plot
  (`plot 'binned3'`… `outfile3 u 1:(1E6*$4)` with the `±sigfa1·depsig` and 0
  lines): same curve definition (P1.2-verified `conv`), black profile, red
  0 baseline, steelblue ±FA1 (1-σ) lines at `sigfa1·depsig_ppm`, grey box +
  markers; OOT-median re-centring (L1976-1999) is a documented display
  correction of the small OOT drift (≤|depsig|) that leaves every feature —
  the tdepth dip, the sec/ter/pos levels — intact. ✓
- **Zoom rows** (Pri/Odd/Even/Sec/Ter/Pos; `_zoom` L2112+) map to the C++
  zoom panels L1068+; the Pri zoom carries the TAT left/right overlay
  (`-outfile1-left/right.dat` ≡ the port's `Tat[left|right]` keep-sets) and
  the Odd/Even zooms scale the profile by the C++ `odddepth/tdepth` ratio
  semantics as documented in-page. ✓ structure, per-panel content verified.
- **Provenance** (`_provenance_lines` L1555-1582): generator, author, port
  credit, UTC timestamp, git commit at render — satisfies the AGENTS output
  rule for the page product; the per-CSV header rule is honoured by the
  table emitters ([`tec_stats_table.py`](../tec_stats_table.py) block, `stats.json` provenance lines,
  `inhouse_*.csv` generators). ✓
- `trpz_fit` glue (L1341-1512): scope of P1.1 (verbatim-diffed); the
  fit-failure fallback model identity is the corrected F1. ✓

### Number formatting — F25

`_fmt` vs C++ `FORMAT`: digit bands [0,10) ✓, [100,1000) ✓, [10 000, 1e6) ✓
(population max 21 184.8 formats identically: "21185"); **divergent in
[10,100) (10 091 cells) and [1000,10000) (640 cells); structurally broken
(invisible, latent) at ≥1e6** — see F25.

---

*P1.4 complete — findings: **F25** (`_fmt` vs C++ FORMAT — two cosmetic
bands + one latent ≥1e6 break; display-only). 12/12 flag rules, statistics
box, all panels and provenance verified against PLOT L902-1215.*

---

## P1.5 Product resolution / cache semantics (read 2026-11-19)

The product-resolution subsystem ([`inhouse/tec_products.py`](../tec_products.py) 992 LOC, the
wrapper's cache handling, the driver's MAST fetch) was read in full in P0;
this pass consolidates its findings, re-verified the cache-write mechanics
against a concurrency question the P0 reading left open, and adds F26.

| finding | status |
|---|---|
| F2 — stale shared cache shadows "most recent MAST reprocessing" (the owner's MAST⇒newest-wins rule is recorded but not enforced) | **DONE (ratified 2026-11-20):** the dvnum freshness rule is in place — local seed wins + `dvnum-stale` note by default, `--use-latest-dv-products` upgrades to the portal product (DVT by the shared-dvnum pair rule); FFI/blip exempt |
| F14 — `name_sectors` absorbs per-product numbers ≤600 as phantom sectors (measured: `-0055_dvr.xml`→{14,55,86}; 1k run clean) | **DONE (ratified 2026-11-20, `a6684e7`):** `name_sectors` = only the `s`-prefixed 4-digit token; FFI official `_tess_v1_` grammar added (verified against the TESS-SPOC HLSP page 2026-11-11), legacy spellings kept only as last candidates |
| F15 — transient empty MAST result cached for process lifetime | **DONE (ratified 2026-11-20, `4fe64c7`):** empty portal results are no longer cached (re-queried on the next lookup) |
| F16 — dual cache layout misses the flat one in `discover_sectors` | **DONE (ratified 2026-11-20):** unified per-TIC layout `\<cache\>/tess_phot_<tic16>/` for all downloads |
| F26 — **new this pass**: concurrent-download `.part` race (deterministic temp path, no lock, one-row-per-job pool; 31 multi-candidate targets / 63 rows in the 1k population share product paths; no fcntl/filelock anywhere in [`inhouse/`](../)) | **DONE (ratified 2026-11-20, Group 2):** per-destination flock + dedup-first re-check + unique in-flight name + atomic replace (16-thread race probe: all copies complete, no litter) |

Verification done in this pass (no new issue beyond F26):
- **Atomic-rename intent**: `open(part,"wb")` + `os.replace(part,dst)`
  (L843-847) and the `cache_name` rename (L982-988) are individually atomic —
  the correctness gap is the SHARED temp name, which is what the race needs.
- **Failure containment**: a torn product fails the downstream FITS/XML parse
  (loud) unless the corruption truncates only trailing HDUs — in which case it
  parses and feeds bad flux silently; there is no content/size cross-check
  after `os.replace` (F26 scope).
- **Single-run evidence**: the 1k DVT batch downloaded to a temp dir
  (`/tmp/oc_msaragoc/dvt1k`) and the 11-05/11-08 pages came out paged
  995/1000 with no parse failures — consistent with the race not having
  landed (cold-cache + same-moment overlap required for 63 shared rows), not
  with its absence as a code property.

---

*P1.5 complete — findings: **F26** (shared-cache download race, latent,
cheap atomic fix); P0 findings F2/F14/F15/F16 consolidated.*

---

## P1.6 Orchestration — [`inhouse_page_wrapper.py`](../inhouse_page_wrapper.py) (2032 LOC), [`modshift_tess.py`](../modshift_tess.py) (986 LOC), [`config.py`](../config.py) (350 LOC) (read 2026-11-19)

### Configuration subsystem — end-to-end verified (no new finding)

Single source of truth confirmed by re-walking every consumer:

- **Validation is strict**: `load_config` hard-errors on unknown keys and
  wrong types (no silently-ignored typos can corrupt a parity run); a
  partial YAML fills in `DEFAULTS`; `_meta`-prefixed provenance keys are
  accepted unvalidated (snapshot round-trip).
- **The bundled [`inhouse/config.yaml`](../config.yaml) is 0-override** vs `DEFAULTS`
  (verified by direct diff — `config.overrides_count` = 0), so "bundle
  default" and "built-in default" cannot drift at this moment.
- **Both entry points resolve through the same module**: the driver
  (`--config` → bundle default) and the wrapper (run-level snapshot to
  `workdir/run.config.yaml` + per-forward to each driver as `--config`)
  both call `config.load_config` → one `DEFAULTS` table. F17's residual
  (engine code-fallback literals duplicating `DEFAULTS`) remains the
  documented drift vector → P3 automated cross-check battery.
- **Provenance travels with the product**: per-page `<stem>.config.yaml`
  snapshot (driver L897-900) + `run.config.yaml` (wrapper) + the run-manifest
  `#`-header block in `modshift_stats.csv` + the stats.json block —
  satisfies the AGENTS "documented header" rule for the batch products.

### Wrapper orchestration — re-verified in current code

- **Task shape**: one job per `(tic, run_start, run_end, mode)` **per planet**
  (CSV row = uid/planet); `out_dir = workdir/<tic>_<runlabel>_<mode>` is
  shared across planets of a target (F27's root cause).
- **Pool**: `ProcessPoolExecutor(max_workers=nproc)`, default
  `min(4, cpu_count)`; the driver runs a per-job **subprocess** with
  `stdout=log_file`, `cwd=CODE_DIR`, `MPLBACKEND=Agg`, wall-timeout
  `--timeout-s` (default 1800 s). Subprocess kill-on-timeout is handled by
  `subprocess.run` (kills the child before re-raising) → no orphaned engine.
- **Result classification**: job ok ⇔ exit 0 AND both pages exist; anything
  else → `status=error` (+ the log path). Per-job `wall_s`, `timing`
  (shared-file caveat: F27), and `config` provenance are folded in.
- **Batch outputs** (all planet-safe EXCEPT timing.json): `summary.json`,
  `modshift_stats.csv` (run-header block + per-row failure-name column),
  `run.config.yaml`, per-job `*.pdf`/`*.stats.json`/`<stem>.config.yaml`.
- **Exit code**: 0 iff all jobs ok, 1 if any failed, 2 on CSV/arg errors —
  usable as a deploy gate.

### Driver entry paths — re-verified

- **Three flux entry paths** are all in current code and mutually
  exclusive by flag: `--chain-lc-dir` (exact TEC sesMes product — the
  parity oracle input), `--dvt` (standalone re-derivation — the
  production path), `--lc` (LC fallback / user-supplied). The
  `--chain-lc-dir` docstring carries the measured 18269802-p2 evidence
  (10 877 vs 8 122 valid points, ~0.4–0.5 % in-transit offset,
  basin-confused fit) — the documented reason the two standalone
  paths are "close but not exact."
- **Config → engine plumbing** (L638-680): `cfg` →
  `cond_cfg/med_cfg/fit_cfg/…` → the engine functions' `fc=`/`st=`
  kwargs. The P1.2-verified `_stats_cfg` is the same resolved
  `cfg["stats"]` section reaching `make_modshift_page`.
- **Fit-failure semantics**: `trpz_fit → None` → the SPOC
  limb-darkened model (or analytic trapezoid if the XML lacks b or rp)
  feeds the page, driver prints a warning and exits 0 (F1's
  mechanism, unchanged; `"fit": null` in the stats.json is the
  observable).
- **Flat/declined semantics**: the stats engine's 1e-10 flat-model
  gate (modshift_page L1413-1420) raises `ValueError` — the driver
  has no `try/except` around the stats call → uncaught → non-zero
  exit → wrapper `status=error`. F4's mechanism, unchanged.

### P0 findings — status in current code

| P0 row | Status | Note |
|---|---|---|
| F1 (fit fallback) | unchanged | verified in L852-860 + `_fit_ts` sink + `"fit": null` |
| F3 (LC fallback) | unchanged | wrapper L1427-1448 + `lc_fallback_product` L1116-1210 |
| F4 (decline vs error) | unchanged | modshift_page L1413-1420 (flat gate) + no driver catch |
| F8 (`--retries` unused) | **confirmed still open** | wrapper task dict + manifest carry it; the two live download call sites (`download_mast_candidates` L1361, `download_mast` L1370) do not forward it — internal `RETRIES_DEFAULT` is used, the manifest value is misleading |
| F10 (worker exception → batch abort) | unchanged | `setup/download failed` catch only inside the L1405-1456 block; `os.makedirs(L1249)` and earlier XML/product resolution are outside it |
| F13 (sectorsObserved LUT) | unchanged | pending P2 cross-check against [`gather_tce_fromdvxml.py`](../../code/gather_tce_fromdvxml.py) |

### New this pass — F27

See the findings table. Additionally: the `lc_fallback_<tic>_<sectors>.npy`
write (wrapper L1207) is a **narrower sibling of F26** — the same
deterministic-path + concurrent-write + no-lock pattern, but the content
is fully deterministic (two jobs writing the identical bytes from the
same MAST LC), and it only fires when the dvt FITS is missing (the
rare LC-fallback path). No separate finding; the F26 fix (unique
temp name) covers it if extended to `lc_fallback_product`.

---

*P1.6 complete — findings: **F27** (shared `timing.json` across candidate
jobs — diagnostics-only clobber). F1/F3/F4/F8/F10 re-verified in current
code; F8 confirmed still open; the config subsystem verified end-to-end.
P1 engine review (P1.1–P1.6) complete; **P2 (seams) next — param flow across
module boundaries, flags→tier mapping, the output contract, the input matrix
and the P2 re-checks F13 (sectorsObserved LUT) + F18 (limb-u default) owe.*

---

## P2 Integration seams (verified 2026-11-19) — **no new findings**

Every cross-module seam the audit has accumulated is cross-checked below. Each
is either closed with empirical evidence or confirmed as a single, documented,
parity-verified line. No new finding is introduced by this pass.

### 1. Input → sector set (F13) — CLOSED

The in-house wrapper's PRIMARY sector source is the DV XML root
`sectorsObserved` decoded as a position-lookup-table (char `i` = sector `i`,
`xml_observed_sectors`). The TEC ground truth
([`code/gather_tce_fromdvxml.py`](../../code/gather_tce_fromdvxml.py) L270-273) reads the per-planet
`differenceImageResults/sector` rows and uses `sectorsObserved` only as a
COUNT cross-check (L274-279). The port's per-planet *fallback*
(`xml_planet_sectors`) is exactly the TEC source.

**Probe [`tests/agent/probes/p2_sectordecode_scan.py`](../../tests/agent/probes/p2_sectordecode_scan.py)** over the 60 S14-86
dvr.xml files still on disk (the 968-row population XMLs were rotated out):
`A (port LUT) == B1 (TEC planet-1 DI rows)` on **60/60**, and
`A == Bn (that planet's own DI rows)` on **every planet present**. The two
encodings are the same set (the LUT bit-count equals the DI-row count that
TEC cross-checks). F13's "latent wrong-sector" risk is not realized on this
population and the sources are provably equivalent. **F13 closed.**

### 2. Limb-darkening default (F18) — CLOSED

The driver falls back to `limb_u_default = [0.5, 0.35]`
([`inhouse/config.py`](../config.py) L120) only when the DV XML lacks a
`limbDarkeningModel`. **Probe [`tests/agent/probes/p2_limb_default_scan.py`](../../tests/agent/probes/p2_limb_default_scan.py)**
over the same 60 on-disk XMLs: every file carries a `limbDarkeningModel` with
finite, non-zero `coefficient1..4`. The default is never active on this
population. **F18 closed** (matches the P0 expectation).

### 3. flags → stats-CSV → engine triple-lock — VERIFIED

`modshift_page._flags` (the in-page red flag),
`modshift_stats_csv.flagged` (the `failures` column), and the C++ PLOT
thresholds (L984-1024) all express the **same 12 rules** with the **same
`fred or 1e-9` zero-guard** and the **same thresholds** (`fa1`, `fa2`,
`dmm_max`, `shape_max` from the run's config). The pre-existing regression
test [`tests/agent/testing/test_stats_csv.py`](../../tests/agent/testing/test_stats_csv.py) asserts `flagged() == engine
flags` on a real 30-page batch **and** the strict-boundary cases (fred=0,
`==` at fa1/fa2/1.5/0.3, page order) — **ALL TESTS PASSED** this pass. The
flags→tier seam is locked; no divergence is possible without that test
failing first.

### 4. fit → page → stats hand-off (no double-computation) — VERIFIED

Single source per quantity across the three stages:

| quantity | fit stage source | page/stats stage source | divergence |
|---|---|---|---|
| epoch | `fit.To_days` (refined) | `ep_page = fit.To_days` (falls to XML anchor only on fit-fail, F1) | none — one value threaded through |
| duration | `fit.bigT` (T14) | `duration_days = fit.bigT` | none |
| model curve | `fit.model` (evaluated at `fit.To`) | `model_page = fit.model` | none — same array, same To |
| depth | `fit.depth_ppm` | derived from the model (not re-fit) | none |

The stats engine does **not** re-fit and does not re-read the XML epoch for
the fold — it consumes the fit's `To`/`bigT`/`model`. There is no second
epoch/duration/depth computation that could desynchronise from the first.
(Fit-failure is the *only* path that substitutes the XML anchor + SPOC
TLS model — that is F1, documented, and the 5-flat cohort in the 1k run.)

### 5. period / epoch 6-decimal rounding — DOCUMENTED C++ replay constant

`modshift_page` rounds the period and epoch it is *given* to 6 decimals
(`float("%.6f")`, L1093-1094) before the geometry/centre step. This is not
an accidental precision loss: it is the documented C++-faithful replay
constant — the probe that replays the in-house constants reproduces the
published TEC `sigpri`/`depsig` **exactly** (evidence
[`tests/agent/probes/s1_flux_parity_427240420.py`](../../tests/agent/probes/s1_flux_parity_427240420.py); the in-house 953.81/784.04
alt/med vs the published 927.0887 is the reported gate class, not a bug).
Informational (i): a precision seam, parity-verified, do-not-touch.

### 6. Input matrix of the parity gate — HOMOGENEOUS

The 1k S14-86 DVT parity run (`onek_dvt_summary_20261108.json`):
**1000 jobs = 995 paged / 5 flat / 0 error**, 968 distinct targets, 968 dvt
products fetched (one per target), **0 LC-fallback**. Both sides of the
parity gate consumed the *same* dvt.fits + dvr.xml (the in-house `--dvt` path
emulates the chain's sesMes stage; the C++ TEC reference reads the same
products). The population therefore has a single, audited input matrix and
the 5 flat rows are exactly the F4/F19 decline cohort. No mixed-input
ambiguity is admitted into the 18 353-cell gate.

---

*P2 complete — **no new findings**; F13 and F18 closed with empirical probe
evidence; the flags, hand-off, rounding and input-matrix seams all verified
as single, documented, parity-verified lines.*

---

## P3 Edge-case battery (built 2026-11-19) — [`tests/agent/port_review_battery/`](../../tests/agent/port_review_battery/)

The audit's plan called for an automated **battery** turning each
"parity-verified by hand" property into a repeatable, gate-able invariant.
Two new guards were added; the remaining known edges are already covered by
pre-existing probes/tests and are referenced here (not duplicated).

### New guards (this pass)

#### 1. `battery_F17_config_drift.py` — F17 drift made an invariant (PASS, 53/53)

AST-scans every `inhouse/*.py` for `config.cfgget(<sec-var>, "<key>",
<literal>)` sites, resolves the section variable to a `config.DEFAULTS`
section (`st→stats, mc→model, pg→page, fc→fit` — verified: every site uses one
of these), evaluates the in-line parity-fallback literal, and asserts it
**equals** the matching `config.DEFAULTS` entry (numeric-insensitive;
sequences element-wise; `int 20000` == `float 20000.0`). Any drift → non-zero
exit, so it can gate CI/pre-commit. Current state: **53 sites resolved, 53
drift-checked, zero drift, no missing key, no non-literal default**. This
promotes F17 from "documented duplication, drift = silent parity break" to an
**automated invariant** — the top-value P3 deliverable.

#### 2. `battery_F25_fmt_bands.py` — F25 bands pinned, incl. the latent break (PASS)

Pins every `_fmt` band's exact output, including the two documented C++
divergence bands (`[10,100)` extra digit, `[1000,10000)` literal `.0`) and —
importantly — the **structurally-broken ≥1e6 band**: the `"%.1fE"` format
string is a fixed-point `f` conversion with a stray literal `E`, so
`1234567 → "1234567.0E"` (the C++ `FORMAT` would give `"1.2E6"`). The guard
pins the *current* behaviour and labels each divergence, so an intentional fix
(alignment to `FORMAT`, or repairing the ≥1e6 band) is forced to update this
file first — the F25 policy decision becomes visible rather than a silent
behaviour change. **PASS** (one expectation — `123.45 → 123.5` — was
corrected this pass to the true Python rounding; the guard caught it).

#### 3. `run_battery.py` — the CI gate (ALL PASS)

Runs every `battery_*.py` in its own subprocess, prints a summary, and exits
non-zero if any module fails. Currently runs the two guards above: **BATTERY
RESULT: ALL PASS**.

### Pre-existing edge coverage (referenced, not duplicated)

| edge | covered by | status |
|---|---|---|
| flat / near-zero-depth decline (the 5-flat F4/F19 cohort) | [`tests/agent/probes/degenerate_sweep.py`](../../tests/agent/probes/degenerate_sweep.py) (flat-depth-0 → the documented clean `ValueError`; near-zero depth, single-transit, extreme-duration, short-LC, NaN) | present, targets the same `flat_model_gate` 1e-10 line verified in §P1.4/§P1.6 |
| flag red-rule boundaries + `fred=0` zero-guard | [`tests/agent/testing/test_stats_csv.py`](../../tests/agent/testing/test_stats_csv.py) (asserts `flagged()==_flags` on a real 30-page batch + strict-boundary + page-order cases) | **ALL PASSED** this pass |
| F24 dvts time-anomaly trim (latent) | [`tests/agent/probes/p13_timeanomaly_scan.py`](../../tests/agent/probes/p13_timeanomaly_scan.py) (0/37 measured) | present |
| 6-dp period/epoch rounding constant (the C++-replay seam) | [`tests/agent/probes/s1_flux_parity_427240420.py`](../../tests/agent/probes/s1_flux_parity_427240420.py) (replays the constants, reproduces the published TEC sigpri/depsig exactly) | present |
| not-applicable (0.0) dagger overlay semantics | [`tests/agent/probes/na_flag_and_page_overlay_check.py`](../../tests/agent/probes/na_flag_and_page_overlay_check.py) | present |

No NEW finding is introduced by building the battery; it converts F17 into an
enforced invariant and pins F25's documented divergence (including the exact
≥1e6 break) so neither can silently regress.

---

*P3 complete — **2 new guards + runner, ALL PASS**; F17 is now an automated
drift invariant, F25's bands (incl. the latent ≥1e6 break) are pinned.*

---

## P4 Sub-optimized routines audit (performed 2026-11-19) — **parity-gated, 0 unproven changes**

Policy (from the audit plan): only speedups that are **provably
parity-preserving** are admissible; anything that could change a statistic
must stay gated behind the 1k 18 353-cell relative-error suite. This pass
audits the speedups already in the tree, confirms each carries a verbatim-
reference bit-exact proof, and triages remaining opportunities. No new
producing finding and **no unproven numeric change is proposed**.

### Speedups already applied — each has a bit-exact parity proof

| routine | what it does | why it's parity-safe (proof) |
|---|---|---|
| `trpz_fit._perf_precompute` (inhouse/trpz_fit.py L389) | Evaluates the trapezoid/likelihood only on points that can ever be in Nelder-Mead support; precomputes the per-evaluation `np.where`/normlc/errData slices once | Points outside the support have model value **exactly 1.0 in both** the original and reduced code → every chi2 and the whole NM trajectory + basin are unchanged. Proof: [`tests/agent/probes/perf_fit_equiv_check.py`](../../tests/agent/probes/perf_fit_equiv_check.py) (runs driver in `ref`=verbatim-old vs `new`, records chi2-per-call, asserts identical trajectory) |
| `dvt_fluxes._secnum_for` (inhouse/dvt_fluxes.py L262-310) | Replaces the per-resample-group `np.unique(...,return_counts)`+`argmax` loop with a `np.bincount` table | `np.unique` is ascending and `argmax` takes the FIRST max ⇒ the mode is the SMALLEST sector ID among ties; the bincount is indexed by the same ascending uniques with the same argmax ⇒ bit-identical. Proof: [`tests/agent/probes/perf_secnum_equiv.py`](../../tests/agent/probes/perf_secnum_equiv.py) (synthetic grids + a 285 044-row realistic grid vs a kept verbatim loop) |
| `modshift_page._outlier_keep` banding (L183, L221-301) + `np.partition` | Processes the per-window gather in bands of ≤ `_OUTLIER_KEEP_MAX_ELMS(32M)/wmax` rows and fetches the two middle values with `np.partition` (exact selection) instead of a full `np.sort` of one unbounded `n×wmax` matrix | Binds peak memory to ~0.8 GiB for arbitrarily long curves; `np.partition` returns the *exact* k-th order statistic the median rule needs, so the keep-set is unchanged. Proof: [`tests/agent/probes/band_outlier_keep_check.py`](../../tests/agent/probes/band_outlier_keep_check.py). This is the fix for **383648251-p4 (629 925 pts, max window 103 621) → 486 GiB `ArrayMemoryError`** |

Batch cost is consistent with the audit (1k S14-86 DVT parity run): 1000 rows,
**2.48 h wall** (parallel), 50.6 min download, 83 926 s total driver compute
(serial-equivalent). The heaviest single row is what drove the banding fix.

### Remaining opportunities — classified, none admitted without proof

| opportunity | parity class | decision |
|---|---|---|
| Further banding/tiling inside the other `DO_SHIFT` scans (sec/ter/pos, TAT/OE halves) | **parity-preserving** only if the reduction (sum/median) order and the exact `np.partition`/selection invariants are preserved as in `_outlier_keep` | *Admissible* **only** with a verbatim-reference bit-exact probe of the same kind as the three above; not done this pass (no correctness pressure — the banding already bounds memory) |
| Vectorizing additional per-point detrend conditioning loops | **boundary** — some are order-sensitive (medfilt / smoothn local windows); a reorder can change bits | *Excluded* absent a proof; `tec_detrend` is a verbatim P1.3-verified copy, so a "speedup" here would also break that provenance |
| Reusing a single fit across the alt/med pages of one TCE | **numerically risky** — alt and med condition the flux differently, so the correct fit CAN differ; a shared fit would silently change statistics | *Excluded* — this is exactly the class the parity gate forbids |
| BLAS/OMP thread pinning (F9/W6) | **parity-safe** (deterministic single-threaded math once caps are set) | *Admissible* perf-only; tracked under **F9**, not a producing fix |
| `smoothn` matplotlib-at-import removal (F22) | **parity-safe** (`plt` is only used in the `__main__` self-test) | *Admissible* ops fix; tracked under **F22** |

The two **admissible perf-only** items (F9 OMP pinning, F22 import cost) are
already logged as findings with their cheap fixes; neither touches a
statistic. No speedup that carries any numeric risk is proposed.

---

*P4 complete — **audit of 3 applied bit-exact speedups (each with a verbatim-
reference parity proof) + a parity-gated opportunity triage**; no unproven
numeric change is admitted, the remaining perf-only items are the already-
logged F9/F22.*

---

## P5 Findings finalisation + severity re-grade + fix plan (finalised 2026-11-19)

Multi-day audit complete. 27 findings (F1–F27) were issued across P0–P4.
After the P2/P3/P4 passes:

* **2 CLOSED** with empirical probe evidence — **F13** (sector decode == the
  TEC chain's source, 60/60), **F18** (limb-darkening fallback unreachable,
  60/60). No action, risk retired for the population.
* **1 → ENFORCED** — **F17** is now an automated no-drift invariant
  (53/53 `cfgget` sites gate-checked).
* **The 18 353-cell parity gate is the arbiter for every numeric change**.
  The current 1k S14-86 pages are unaffected by any open finding where the
  row notes it; none of the open items is active on a both-paged cell.
* All **M (deploy-class)** open findings are **policy / input-resolution
  decisions**, not engine defects: they decide *which* TCEs get paged or
  *which* byte sequence is the flux input, and each has a parity-neutral,
  1k-gated cheap fix or a documented runbook action.

### Final severity re-grade (post-closure)

| class | findings | disposition |
|---|---|---|
| **M — decide before deploy** | F1 (fit-fallback policy), F2 (stale-cache shadowing), F3 (LC-fallback partial-sector pages), F4 (clean-reject vs infra-error), F14 (phantom-sector matcher), F19 (depth≤0 paging), F23 (chain pre-stat gates not reproduced), F26 (shared-cache `.part` race) | 5 are **policy calls** (F1, F19, F23 are all the same "paging-population" family; F2/F3 are input provenance), 2 are **cheap input-resolution fixes** (F14 structured sector-match, F26 unique-temp atomic download) |
| **m — robustness, gated** | F5 (hardcoded fam), F6 (fd leak), F7 (silent no-op conditioning), F8 (`--retries` not threaded), F9 (OMP/BLAS pin), F10 (worker-exception batch abort), F15 (empty-MAST cache TTL), F21 (sub-1e-2 sig zeroing, 0 cells), F24 (dvts time-trim, 0/37) | each has a parity-gated fix; F21/F24 are latent (zero population impact) and safe to leave; F6/F8/F15 are small hygiene |
| **o — report** | F20 (C++ `BIN_NOERR` `bindat[2]` display quirk, live in `PLOT` L920-922) | report to the chain owner; **no port change** (the in-house `_bin` is already correct — the quirk is not replicated) |
| **i — informational** | F12 (harmless 404 round-trip), F16 (dual-cache layout) | document; no action required |
| **closed / enforced** | F13, F18 (closed) · F17 (enforced) · F25 (display, **pinned** by P3 battery) | none — see status rows |

### Deployment-readiness statement

The **statistic engine** (fit + 15-stat) is **verified verbatim** against the
C++/chain ground truth and is **parity-gated** to 18 353 cells (12 633 ≤ 1%,
3 639 ≤ 10%, 2 081 > 10%). The residual live divergences are the **99-cell
zero-class / OE-degeneracy cohort** (77 Odd-Evn + TAT/ter/pos families) — a
**subtest-degeneracy-handling** difference (the port's explicit
`not-applicable` gates vs the C++'s always-compute), scoped and quantified in
§P1.3, **not** a core-scan defect. The **M-class open items** are the paging-
population and input-provenance policy calls above; none corrupts a statistic
on the current population, and each has a parity-neutral fix or a documented
runbook action.

### Deferred fix plan (to be sequenced AFTER this report is reviewed)

Ordered by (deploy-criticality, then risk). Every step is gated on the
1k 18 353-cell suite **and** the P3 battery before it may land.

| # | fix | findings touched | parity gate | expected numeric impact |
|---|---|---|---|---|
| 1 | **Policy: paging population.** Adopt "port pages the gated-out cohort (F23/F19/F1) as a documented port-extra" **or** reproduce the chain's pre-stat gates + decline depth≤0 (TEC-consistent). Decide once; implement driver-side. | F1, F19, F23 | 1k suite **must stay** 18 353/18 353 (the both-paged 612 are untouched either way); P3 battery | none for the both-paged cells |
| 2 | **Policy: input provenance.** Enforce MAST⇒newest (provenance vs `pipelineTaskId`/`DVVERSN`) or a documented cache-pin for F2; add `--allow-lc-fallback`/distinct status for F3. | F2, F3 | 1k suite (inputs may shift — re-run) | input-only |
| 3 | **Cheap input-resolution (parity-neutral).** F26 unique-temp atomic download (uuid/pid + existing `os.replace`, or `flock`); F14 structured `-s(\d{4})-` sector match to kill phantom sectors. | F26, F14 | 1k suite (must be byte-identical inputs → no numeric change); P3 battery | none (input path) |
| 4 | **Robustness hygiene.** F6 close sniff fd; F8 thread `--retries`; F15 empty-MAST TTL; F7 log instead of silent no-op; F10 partial-summary on abort. | F6, F7, F8, F10, F15 | P3 battery + a dry-run smoke | none (ops) |
| 5 | **Optional display alignment.** F25 align `_fmt` to the C++ `FORMAT` **if** an SME wants byte-identical page text (else keep the pinned, documented in-house bands). F22 drop the `smoothn` matplotlib import; F9 OMP/BLAS thread cap. | F25, F22, F9 | 1k suite + P3 battery (F25 must update `battery_F25_fmt_bands.py`) | display-only / perf-only |
| 6 | **Report only.** File F20 (C++ `BIN_NOERR` defect) with the chain owner. | F20 | n/a | none — [`code/`](../../code/) stays read-only |

Nothing in the deferred plan touches [`code/`](../../code/) or [`doc/`](../../doc/). Steps 3 and 4 are
independently shippable; steps 1–2 are the user's policy calls and should be
ratified before implementation.

---

*P5 complete — **audit closed**: 27 findings, F13/F18 closed, F17 enforced,
F25 pinned, M-class items isolated to 4 policy calls + 2 cheap input fixes,
statistic engine verified verbatim and parity-gated to 18 353 cells. The
multi-day port review is complete; the deferred fix plan above is staged for
post-review implementation, each step gated on the 1k suite + P3 battery.*
