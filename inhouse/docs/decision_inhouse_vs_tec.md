# Decision: in-house pipeline is production; the TEC chain is the oracle

**Date:** 2026-10-26 · **Status:** decided (user-approved 2026-10-26) ·
**Branch:** `fix-dmm-parity` · **Record:** see CHANGELOG 2026-10-26 entries

## Decision

For the TESS-ExoClass modshift product, **the in-house pipeline
(`inhouse/`) is the production path — stats and page**. The TEC production
chain (`code/`, run as-is via `code/tec_chain_wrapper.py`) is retained
**exclusively as the reproducibility oracle and regression gate** for TEC
statistics. We do **not** optimize the TEC chain into a production
runtime, and we do **not** depend on the TEC C++ engine
(`code/modshift.cpp`) for either stats or page drawing.

Rationale for the three options considered:

| Option | Verdict | Why |
|--------|---------|-----|
| 1. In-house code | **adopted** | Deterministic fast single pass; owns its numerics; page already drawing-faithful; stats parity demonstrated (§Evidence) |
| 2. TEC code, optimized | rejected | A reference is an oracle only while it is *fixed*; optimizing TEC's sampling/numerics makes the reference move, and we inherit 15 stateful stages + C++ handshakes as maintenance surface at ~10 min/TCE |
| 3. Mix (our code + TEC C++) | rejected as a dependency; **C++ kept as an audit oracle** | Both C++ jobs (stats math, gnuplot page) are already matched in-house; the remaining gaps are *formula* gaps, closed by porting math, not by calling the C++ |

## Evidence (as of 2026-10-26)

- **Parity:** seeded TEC chain (official reference path, `--no-skyline`,
  seeded per-TCE fit) vs in-house batch, 8 paged TCE×2 iterations
  (`/tmp/opencode/chain_15tce_seeded/` vs
  `runs/inhouse_15tce_2026-10-25_ticksfix/`):

  | TCE (S14‑86) | vs 10‑16 TEC ref (max headline Δ) | vs in‑house (max headline Δ) |
  |---|---|---|
  | 347538174 | 0.00–0.005 | **Med Pri +1.84** (IH 207.9), else ≤ 0.61 |
  | 64214215 (anchor) | 0.00 | ≤ 0.07 (left‑right 0.12–0.13) |
  | 311703724 | 0.00 | ≤ 0.47 |
  | 207425203 | ≤ 0.06 | ≤ 0.14 |
  | 416368336 | ≤ 0.005 | ≤ 0.31 (left‑right, both iterations) |

  (7 further TCEs pending: the first seeded batch cut all 7 of them at
  `ses_mes` on a 600 s wall cap — a budget issue, not a TEC verdict;
  re‑run in progress with `--req-timeout 3600`.)
- **Accepted residuals** (documented, not gaps): 22 s / 0.33 % in‑transit
  width (3rd‑decimal sec/ter/pos tick labels only); left‑right
  sigmas ~0.1–0.3 off.
- **Open residual:** 347538174 MED Pri (IH low ~1.8) — formula to be
  ported from the TEC side; 156002449 med pri/TAT class (one of the 7
  pending; re-judge with the seeded reference).
- **TEC chain quality** (why it is not a production candidate): non‑
  deterministic stochastic fit (unseeded 6×Nelder‑Mead; the single TEC-
  source change we make is the user-approved per-TCE seed), `xtol/ftol`
  silently ignored by Nelder‑Mead, SES >10 min/TCE with silent-drop
  under any shorter wall cap, numpy≥2 0-d crashes, hardcoded `/pdo`
  contracts, `S{sector}` and `cadPerHr=6` implicit handoffs, self-
  deleting plot scratch. Full catalogue: `inhouse/docs/tec_pipeline_issues.md`.
- **Goal fit:** the project exists to *port* the TEC modshift page into
  the in-house TESS-ExoClass engine; the TEC chain is the ground-truth
  yardstick for that port (AGENTS.md: TEC statistics are the ground
  truth).

## Consequences / guardrails

1. **Parity is a regression gate.** `tests/agent/tec_ref_compare_15tce.py`
   (seeded TEC batch vs 10‑16 TEC ref vs in-house) must be re-run after
   any in-house change to flux conditioning, the trapezoid fit, or any
   statistic; a delta beyond the accepted residuals blocks the change or
   gets a documented exception.
2. **TEC chain stays as-is.** The only TEC-source modification in the
   repo is the per-TCE RNG seed (`code/modshift_test.py`, commit
   `0cec43e`, user-approved, algorithm-neutral). No sampling,
   tolerance, or performance "optimizations" to TEC code — that would
   move the reference.
3. **Close gaps by porting math, not machinery.** Remaining stat
   differences (347538174 Med Pri; left-right; 156002449 class) are
   resolved by reading the TEC formulas (Python + `modshift.cpp`) and
   implementing them in `inhouse/` (fit/stats modules). `modshift.cpp`
   may be used as a **second-opinion oracle** for the specific
   left‑right/TAT/FA formulas while debugging — never as a runtime
   dependency.
4. **Accepted residuals** stay accepted unless re-opened with evidence;
   they live in the in-house docs and the CHANGELOG.
5. **Re-validate when TEC changes.** If the TEC pipeline code or
   versions (DV rev, `ses_mes_stats`, `pgmcmc`) are updated upstream,
   re-run the oracle batch before claiming parity.

## Related records

- Non-determinism finding + draw table: `inhouse/docs/tec_pipeline_issues.md` §1,
  CHANGELOG 2026-10-26.
- SES wall-time / silent-drop: `inhouse/docs/tec_pipeline_issues.md` §5.8
  (2026-10-26 batch evidence).
- Seed change + validation: commit `0cec43e`,
  `tests/agent/tec_ref_verify_anchor.py`.
- 15-TCE parity harness: `tests/agent/tec_ref_compare_15tce.py`
  (commit `4fd41a4`), summary JSON
  `/tmp/opencode/parity_15tce_seeded.json`.
