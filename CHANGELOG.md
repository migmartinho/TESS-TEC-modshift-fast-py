# Changelog

Historical record of major changes and milestones, with the associated
commits and (where relevant) the `runs/` evidence. Newest first.

Conventions: commit hashes are from this repo's history; `runs/…` folders are
git-ignored disk artifacts (kept on the compute node) that hold the parity
evidence. Branch policy: feature branches only; direct pushes to `main` are
disallowed (AGENTS.md).

---

## 2026‑10‑26

### Decision: in-house pipeline = production; TEC chain = oracle (user‑approved)
Project decision recorded in **`inhouse/docs/decision_inhouse_vs_tec.md`**: the
in‑house engine (`inhouse/`) is the production path for stats *and* page;
the TEC chain (`code/`, as‑is via `tec_chain_wrapper.py`) stays the
reproducibility oracle / regression gate. Consequences: (a) the 15‑TCE
parity harness re‑runs as a gate after any in‑house stat/fit/conditioning
change; (b) no TEC‑side "optimizations" — the one TEC‑source change stays
the user‑approved per‑TCE seed (`0cec43e`); (c) remaining stat gaps are
closed by **porting formulas** into `inhouse/` (347538174 Med Pri next,
then left‑right, then the 156002449 class); `modshift.cpp` may serve as a
second‑opinion oracle for those formulas but never as a runtime
dependency; (d) accepted residuals (22 s width; left‑right ~0.1–0.3) stay
accepted unless re‑opened with evidence.

### Code split: TEC chain in `code/`, in-house pipeline in `inhouse/`
- The in-house pipeline was separated from the TEC production chain, per
  project decision: TEC code stays untouched in `code/`; in-house code moved
  to `inhouse/`: `modshift_page.py`, `modshift_tess.py`, `trpz_fit.py`,
  `dvt_fluxes.py`, `tlc_model.py`, `tec_detrend.py`, `tec_page_wrapper.py`,
  `tec_products.py`.
- Wrappers kept with their pipelines: `inhouse/tec_page_wrapper.py` (in-house
  page stage), `code/tec_chain_wrapper.py` (TEC production chain).
- Import bootstraps added: `tests/conftest.py` (inhouse + code on sys.path),
  `code/tec_chain_wrapper.py` (inhouse CSV/product layer),
  `inhouse/tec_detrend.py` (TEC `smoothn` from `code/`).
- Live doc references updated (`README.md`, `scripts/setup_env.sh`,
  `inhouse/docs/tec_page_wrapper.md`, `inhouse/docs/modshift_page.md`,
  `inhouse/docs/running_tec_pipeline.md`).
- Test suite moved to `tests/agent/` (new AGENTS.md rule); the salvaged
  TEC-reference build scripts from `/tmp/opencode` were preserved there
  (see `tests/agent/README.md`).

### Policy: TEC references must come from the TEC pipeline as-is
User decision (2026‑10‑26): reference values for parity comparisons must be
produced by running the TEC production chain unmodified (driver + pgmcmc +
C++ `modshift`), not from hand-built staging. Consequences:
- `code/tec_chain_wrapper.py` becomes the official TEC-reference path and
  must be fixed to run on federated/multi-sector products (see Open items).
- The 10‑16/10‑25 manual staging recipes are demoted to **historical
  evidence** (preserved in `tests/agent/tec_ref_*.py`).

### `tec_chain_wrapper.py` fixed + validated on the anchor (official TEC‑reference path)
The TEC‑chain wrapper was rebuilt to run the production chain as‑is on
federated (multi‑sector) products, replacing the 10‑23 per‑sector
resolution that failed 15/15:
- **Run‑level (federated) resolution** — one DV XML + one federated DVT per
  run, resolved via the in‑house proven recipes (`resolve_seed_xml` +
  `tec_products.resolve_run_dvt`), not one product per member sector.
- **Production staging semantics** (`code/tec_make_params.py`): federated
  runs use `singlesector=False`, `sector=-1`, `tecdir=sectorS1-S2`,
  `resamp=1`; single‑sector runs use `sector=S`, `resamp=5`. The run's
  federated DVT is staged **once** under its production basename; `dvnum`
  comes from the DV product name. This is what makes the chain's
  `S{sector}` hand‑off (`dvts_bulk_resamp`→`S-1`, `ses_mes_stats`,
  `modshift_test`) line up.
- `--no-skyline` mode (the reference condition of the proven 10‑16 batch).
- `collect_outcomes` now finds the pages correctly: the C++ `modshift`
  emits **PDFs** under `spocvet/<tecdir>/S<sec>/<epic>/` (not CWD PNGs), so
  those are detected ⇒ job reports `ok-paged` (was a false `vetted-out`).
- **Anchor 64214215 (S14‑86, 00971) validated:** the full production chain
  (gather→dvts→SES→flux‑triage→`modshift_test 1`/`2`) runs clean and
  reproduces the TEC reference on **both** iterations — MED
  `42.92/6.62/2.90/1.82/2.21` and ALT `42.33/5.82/2.91/1.56/3.27` (verdicts
  `priGd=1 secGd=1`, Δ≈1e‑3 vs the 10‑16 reference row that matches the
  production TEC PDF 42.3). Evidence: `/tmp/opencode/chain_anchor_full/`,
  checker `tests/agent/tec_ref_verify_anchor.py`.
- **Finding — the TEC trapezoid fit is non‑deterministic (reproducibility
  bug).** `modshift_test` fits each TCE with `pgmcmc_run_minimizer(ioblk, 6)`:
  **6 Nelder‑Mead minimizations from random starts, with no random seed set
  anywhere in the chain**. Re‑running the *same* `modshift_test 2` on the
  *identical* flux + seeds gave ALT Pri = **42.33 (×8)** but also **40.89
  (×1)** and **33.37 (×1)** — the pipeline settles in a sub‑optimal local
  minimum on some draws. The in‑house deterministic fit and the production
  page both give ≈42.3, i.e. *that* is the correct mode. This is the concrete
  instance of the AGENTS.md "TEC fit sometimes different" known issue.
  *(Reported; no TEC-side change made, per the report-before-changing rule.)*
- **Conditioning ruled out:** the in‑house `dvt_fluxes.make_fluxes` alt flux
  and the chain's real SES `altDetrend` are bit‑equivalent on the anchor
  (mean|Δ|=3.6e‑08, corr=1.0, same 10 439 valid points, same ~1.8e‑3 depth),
  so the ALT variance is purely in the MCMC fit, not the conditioning or
  seed (AT depth 1942.23 ppm / epoch 2797.8173 / dur 1.1755 h are identical
  across in‑house, SES, and the chain).

### Parity state snapshot (15‑TCE anchor batch, matched inputs)
- In-house batches: `runs/inhouse_15tce_2026-10-25_ticksfix` (15/15, 30 PDFs;
  stats JSONs identical to `…_zoomfix` — the zoom fix is drawing-only).
- vs TEC reference (`runs/tec_chain_15tce_2026-10-23/`): DMM ≤ 0.086,
  OE ≤ 0.132, FA1 ≤ 0.05 across 30 TCE×iteration cells; verdicts agree in all
  30 cases.
- Residuals: 22 s / 0.33 % in-transit-width (fit/sampling level, accepted —
  documented in `runs/tecref_10-16-2026/README.md` § "Zoom-panel
  (tick-label) parity" and the 10‑23 COMPARISON doc); 156002449 med
  pri/TAT (open, see below).

### 15‑TCE seeded fan‑out: SES wall‑time timeouts found & budget raised
- **Non‑determinism fix (user‑approved):** `np.random.seed(20261026)` per TCE
  immediately before the trapezoid fit in `code/modshift_test.py` — same
  draws every run, algorithm‑neutral; validated deterministic (two re‑runs
  bit‑identical at 42.9170 MED / 42.3294 ALT) and matching the TEC
  reference. Commit `0cec43e`; catalogued in `inhouse/docs/tec_pipeline_issues.md`
  §1 (commit `4fd41a4` with the doc + the 15‑TCE comparison harness).
- **15‑TCE seeded run (`/tmp/opencode/chain_15tce_seeded/`, nproc 6):**
  8 jobs completed end‑to‑end with pages; **7 jobs died at `ses_mes` with
  `rc=None`, wall_s=600.01s — the wrapper's hard‑coded 600 s required‑step
  budget, hit exactly** (`summary.json` records `status FAIL` + timeout).
  These are **not** TEC vet decisions: the jobs were mid‑computation when
  cut (12938488's log ends mid‑detrend in `fluxts_conditioning.py:40`), and
  the same 7 include strong‑signal TCEs (277507814, 219854519: Pri ~95–110
  in the 10‑16 reference). The completed jobs took 132–590 s in SES (one at
  590 s — razor‑thin); under 6‑worker CPU contention several exceeded 600 s.
- **Fix:** `code/tec_chain_wrapper.py` now exposes `--req-timeout` (default
  600) and `--opt-timeout` (default 30) CLI flags (previously hard‑coded in
  `build_tasks`), and the 7 TCEs are being re‑run with `--req-timeout 3600
  --nproc 3` into the same job dirs (SES re‑computes; `ses_mes_stats` has
  no skip‑if‑exists logic; none of the 7 had modshift rows yet, so the
  fragile `OVERWRITE=False` resume path is not triggered).
- **Retry completed: 15/15 paged, 0 errors, 0 flux-triage vet-outs**
  (7/7 on the retry pass; per-job wall 646-2521 s, corroborating the SES
  wall-time finding). Records: `runs/tec_chain_15tce_seeded_2026-10-26/`
  (per-job artifacts: both modshift rows, both PDFs, trpzdfit records,
  flux-triage lines, step logs) + `parity_summary.json`.
- **Parity verdict (full 15-TCE, 30 cells):**
  - *S14-86 + S1-65 (9 TCEs):* the seeded as-is TEC chain reproduces the
    10-16 TEC reference to <= 0.06 on all five headline stats, and the
    in-house engine agrees with the TEC chain to <= 0.5 (anchor 6421421:
    <= 0.07). Only the accepted small residuals remain (left-right ~0.1-0.5;
    in-transit width 22 s / 0.33 %).
  - *S1-69 (6 TCEs):* the **10-16 manual reference is the outlier** - its
    Pri/OE sit ~20-180 (Pri) / ~10 (OE) below both the seeded as-is chain
    and in-house (e.g. 38680052 MED Pri 64.5 ref16 vs 243.7 chain / 250.1
    in-house). In-house agrees with the seeded chain within <= 1.7
    (38680052: 6.4). Per the as-is policy, the seeded chain is the
    reference; the 10-16 manual staging is historical evidence only.
  - ***156002449 pri/TAT residue - RESOLVED***: the earlier delta was an
    artifact of the unseeded/manual reference. Seeded as-is chain: MED
    Pri **112.37** (delta 0.47 vs in-house 112.84) and left-right
    **0.049** (== in-house 0.049); the "TEC ~102.6 / 1.24" figures were an
    unlucky 10-16 manual draw. Not an in-house fit gap.
  - *Remaining in-house gaps (next formula-port work, decision doc section
    3):* 347538174 MED Pri (in-house 1.84 lower; both TEC references agree
    at 209.76), 12938488 MED/ALT Sec (in-house -19.3/-16.7 vs TEC
    -4.2/-3.3; plus Pri -2.4/-2.5), 38680052 MED Pri (in-house +6.4, 2.6 %).

## 2026‑10‑26 (earlier)

- `6e50441` — **Zoom panels: gnuplot-faithful tick anchoring (TEC rule).**
  Ticks are integer multiples of the panel transit-width anchored at phase 0,
  clipped to `feat + 3*tstart/P .. 3*tend/P` (modshift.cpp
  L1075/1096/1116/1136/1162/1185 windows; L1076/1097/1117/1137/1160/1183
  ticks). Anchor page now reproduces the TEC reference to the printed
  decimals on all four zoom panels.
- `9252279` — zoom panels use the sampled-model width for ticks/window, as
  the C++ does.
- `e0b1c86` — aligned Sec/Ter/Pos zoom-panel drawing with `modshift.cpp`
  (windows, autoscale, labels).

## 2026‑10‑25

- `f251000` — **model-shift engine parity with C++ (DMM, TAT chi2, MAD
  window):** closed the DMM ≤ 0.086 / TAT ≤ 0.31 residual class vs
  `modshift.cpp` (30‑cell batch). Milestone: engine statistics parity at
  fit-level deltas only.
- `fc92d6f` — replaced broken tests with C++-grounded parity tests (the
  5-test `tests/agent/test_engine_parity.py` suite; live-compile
  `modshift.cpp` for the DMM golden check).
- Parity batch `runs/inhouse_15tce_2026-10-25` (IH25 in the 10‑23 comparison
  doc): established the 30‑cell DMM/OE/FA1 headline and the 31170374
  alt‑iteration verdict flip (8.44/1.80 → 4.69σ just under FA1; TEC misses,
  in‑house flags; med iteration agrees) — a 1 %‑threshold flip from the
  different trapezoids.

## 2026‑10‑23

- `215866e` — **chi2 fix: remove W\* factor from Rconst term.** Closed the
  secondary/tertiary chi-square deviation class in the 10‑23 batch (e.g.
  12938488 med sec −19.33 → the P/2-twin encoding; sec deltas across the
  batch dropped from ≤ 15 to ≤ 0.6).
- 10‑23 comparison assembled: `runs/tec_chain_15tce_2026-10-23/
  COMPARISON_vs_inhouse_2026-10-23.md` — per-stat max/mean deltas across
  IH16/IH23/IH25 for both DV vintages (00803/00810 for the six S1‑69 TCEs).
- 10‑23 chain-wrapper attempt **failed 15/15 at product resolution**
  (`failed_chain_wrapper_attempt_2026-10-23_summary.json`): per-sector
  product demands (73 sectors) vs federated per-run products in this
  environment. Staging recipes recorded in `tests/agent/`.

## 2026‑10‑16

- `504d71a` — **trapezoid model-builder parity: in-house port of the TEC
  chain's minimiser** (`trpz_fit.py`: chain's `pgmcmc_ioblk` layout,
  subsampled trapezoid model, `robust.mad`-weighted likelihood, bounded
  Nelder–Mead, RNG-seeded). Closed the ~2σ anchor Pri gap: in‑house 42.40
  vs chain 42.3 vs production TEC PDF 42.3 on the anchor (TOI‑3530), both
  grids. Milestone: the in‑house fit *is* the chain's fit.
- Anchor head-to-head: `runs/tecref_10-16-2026/` (6 pages, C++ vs in-house
  at identical conditioning + model; "Local sky caveat" — full chain with
  skyline legitimately vetted the single-candidate anchor out).
- 15‑TCE chain batch: `runs/tec_chain_15tce_2026-10-16/` (TEC reference for
  9 TCEs; 30/30 primary-verdict agreement vs in-house in the first batch).

## 2026‑10‑15 / 10‑14

- `b1b5f12` / `7690ecd` — `dvt_fluxes`: auto-normalise to the chain's
  ~10‑min point grid; drop skyline excision, keep sector re-leveling
  (faithful v0 anchor).
- `5bfa8f6` — hide absent Ter/Pos panels and markers, as TEC does.
- `4f9da54` — MAST v1 product path: run-dvt first, live search, engine
  robustness fixes.
- `3b644b2` — `--timing` mode with per-stage breakdown (both wrappers).
- `2b24b78` — docs: self-contained trpz model-builder + `--timing` mode.
- `f53771b` / `422bcb2` / `9cb7535` — row‑2 drawing: TEC convolved
  (model-shift) profile (black conv line, red 0‑line, steelblue FA1);
  single uniform `hspace`; bottom margin 0.055.
- `c4cce38` — gitignore `/runs` (batch output).
- `fa7b213` — local LLM (ollama + qwen3.5:9b) environment test
  (experimental; not part of the pipeline).

## 2026‑10‑13 (project start)

- `1f921b5` — standalone TEC modshift page for SPOC TCEs (first working
  port).
- `cad4b90` — complete modshift port (parity fixes, TOI‑3530 validation,
  page naming).
- `5436f09` / `9b53e0a` — docs: worked example (TOI‑3530, CLI‑seed vs
  XML‑seed runs) and TCE/sector/iteration-glossary corrections.
- `e41591e` — TCE‑list batch wrapper, page stats‑JSON, output-invariant fit
  optimization.
- `d77cfef` / `f3d639b` — mode-aware product families; newest‑SPOC-run
  selection; DV‑XML sector defaults; user product dirs.
- `244161b` — complete `pyproject.toml` + `uv.lock` pin + one‑command setup
  (`scripts/setup_env.sh`).
- `7c70cad` — `tlc_model.py` engine dependency added.
- `37bdb79` / `4732170` — TEC-chain wrapper + shared SPOC product layer;
  wrappers renamed by what they run (`tec_page_wrapper` /
  `tec_chain_wrapper`).
- `4191026` — AGENTS.md (ground-truth rule, known issues, batch command,
  branch policy).
- Earlier history (`5e0018c`…`491419d`, Sept–Oct 2026): per-sector SPOC TEC
  runs (S69–S75) that supplied the pipeline code in `code/`.

---

## Open items (as of 2026-10-26)

1. **`tec_chain_wrapper.py` fix + validation** - **DONE (2026-10-26).** The
   wrapper now runs the production chain as-is on federated products
   (federated run-level resolution, production multi-sector params,
   `--no-skyline`, corrected page detection) and validates on anchor
   64214215: MED and ALT both match the TEC reference / production page
   (see the 2026-10-26 milestone above). **Status: 15/15 paged
   (2026-10-26)** — full parity verdict and per-TCE deltas recorded in
   `runs/tec_chain_15tce_seeded_2026-10-26/` (README + `parity_summary.json`);
   `tests/agent/tec_ref_compare_15tce.py` is the regression gate.
2. **Decided (2026-10-26): fixed per-TCE seed.** User approved the
   deterministic-reference option: `np.random.seed(20261026)` per TCE added
   in `code/modshift_test.py` (the single TEC-source change in the repo;
   commit `0cec43e`). Two re-runs bit-identical (42.3294 ALT / 42.9170 MED).
   Upstream question stays open: production TEC remains unseeded — reported
   in `inhouse/docs/tec_pipeline_issues.md` §1/§5, no upstream change made.
3. **156002449 med pri/TAT residue - RESOLVED (2026-10-26).** The earlier
    delta (Pri IH 112.84 vs ~102.6; TAT IH 0.05 vs ~1.24) was an artifact
    of the unseeded/manual 10-16/23 TEC references, not an in-house fit
    gap: the seeded as-is chain gives MED Pri **112.37** (delta 0.47 vs
    in-house) and left-right **0.049** (== in-house). See the 2026-10-26
    verdict entry and `runs/tec_chain_15tce_seeded_2026-10-26/`.
4. **22 s / 0.33 % in-transit-width residual** - *accepted and documented*
    (2026-10-26): only 3rd-decimal sec/ter/pos tick labels shift; centres
    agree to 4-6 digits; pri/odd/even byte-identical.
5. **In-house gaps to close (formula-ports from the TEC side, 2026-10-26):**
    347538174 MED Pri (in-house 1.84 low; both TEC references agree at
    209.76); 12938488 MED/ALT Sec (in-house -19.3/-16.7 vs TEC
    -4.2/-3.3, same sign; Pri -2.4/-2.5); 38680052 MED Pri (in-house +6.4,
    2.6 %); plus the general ~0.1-0.5 left-right residual. Everything else
    in the 30-cell batch is within <= 0.5. These are in-house bugs/gaps per
    the decision doc (`inhouse/docs/decision_inhouse_vs_tec.md` section 3).


## Branches

- `fix-dmm-parity` — active feature branch (parity fixes `f251000` …
  `6e50441`, engine zoom/tick alignment, and this reorganization).
- `main` — integration target; direct pushes disallowed.
