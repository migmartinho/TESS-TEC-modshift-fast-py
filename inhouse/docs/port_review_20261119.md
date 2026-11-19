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
- `code/` + `doc/` (TEC ground truth) are **read-only**. Anything that looks
  like a TEC-side defect is reported as an observation, never "fixed".
- TEC/production remains the statistical ground truth (barring confirmed
  TEC bugs, which are reported first).
- **Input semantics rule (owner-confirmed):** user-provided input data is
  authoritative and used as-is; if a product must be downloaded from MAST,
  the most recent reprocessing wins.
- Measured claims only; every repro pointer below is runnable.

**Parity gate for any later fix:** the 1k S14-86 relerror suite
(`runs/relerror_1k_tevmit_20261109/onek_tevmit_fullprec_relerror_cells.csv`,
18 353 defined cells; severity totals 12 633 / 3 639 / 2 081; plus the
5-band column sums 12 633 / 2 861 / 778 / 1 864 / 217 used by the figure
sets). Any numeric change must leave this suite unchanged.

**Evidence anchors for context** (known, explained families — a finding here
must be distinct from these to be new):
- 39-difference family adjudication: `runs/sme_family39_20261114/`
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
- Battery tests: `tests/agent/port_review_battery/`.
- Measurement artifacts: `runs/port_review_20261119/` (git-ignored).
- Git: branch `port-review-report-20261119`; committed after every phase.

---

## PROGRESS TABLE (restart anchor)

| # | Phase | Status | Evidence / notes |
|---|---|---|---|
| P0 | Architecture map + stage contracts | **in progress** | this doc §P0 |
| P1.1 | Fit engine: `trpz_fit.py`, `tlc_model.py` | not started | |
| P1.2 | 15-statistic engine: `modshift_page.py`, `tec_stats_table.py`, `smoothn.py` | not started | |
| P1.3 | Flux + conditioning: `dvt_fluxes.py`, `tec_detrend.py`, `tec_products.py` | not started | |
| P1.4 | Page + tier-flag emission: `modshift_page.py` (output half) | not started | |
| P1.5 | Product resolution / cache semantics (stale-cache shadowing, mixed-release) | not started | |
| P1.6 | Orchestration: `inhouse_page_wrapper.py`, `modshift_tess.py`, `config.py` | not started | |
| P2 | Integration seams (params, double-computation, flags→tier, output contract, input matrix) | not started | |
| P3 | Edge-case battery (`tests/agent/port_review_battery/`) | not started | |
| P4 | Sub-optimized routines audit (performance, parity-gated proposals only) | not started | |
| P5 | Findings finalization + severity re-grade + fix plan | not started | |

Status vocabulary: `not started` → `in progress` → `done` (→ `done+findings:N`).

---

## FINDINGS (living table — new findings appended, never renumbered)

Severity: **B** = block deployment, **M** = must-fix before wide use,
**m** = minor/robustness, **o** = observation (incl. TEC-side and
sub-optimality), **i** = info/context.

| # | Sev | Stage | Location | Summary | Evidence | Recommended action | Parity risk |
|---|---|---|---|---|---|---|---|
| — | — | — | — | (none yet — P0 in progress) | — | — | — |

---

## P0 — Architecture map and stage contracts

*(being written)*
