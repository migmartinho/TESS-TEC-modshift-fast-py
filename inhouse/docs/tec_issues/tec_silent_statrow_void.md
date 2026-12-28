# TEC pipeline issue (candidate): silent stat-row void on flux-triage-PASS TCEs

**Date:** 2026-11-09
**Status:** candidate — reproduced locally **7/7** (4 runs × 2 flux
flavors, incl. 230086768 p1 via the 16-core 2026‑11‑09 retry);
**production‑CONFIRMED** — TEV/MIT's own reports carry no modshift page for
the same class (81/1000 sampled rows, incl. all locally-reproduced rows)
**Severity:** high (tier-ladder coverage hole that is invisible in all
persistent production artifacts; affects at least one *known* planet)
**Source of truth checked:** [`code/modshift_test.py`](../../../code/modshift_test.py) L542–555, L633–643
(read-only ground truth; no changes made here or in [`code/`](../../../code/))

---

## What happens (observed, local TEC chain runs)

For a set of TCEs **that pass flux triage**, the chain's stat stage
([`modshift_test.py`](../../../code/modshift_test.py) calling the C++ `modshift` binary) returns no valid stat
row **on both flux flavors** (DV-median and alt-detrended). The driver's
built-in "hail-mary" retry at half the period also fails. The row is then
dropped entirely:

```
steps/modshift1.log | steps/modshift2.log   (both iterations, same result):
    Bad modshift return values        <-  modshift_test.py L544:  if not sysreturn:
    (half-period retry runs)
    Still Bad TIC: <tic>              <-  retry also failed (L635 appends badTic)
```

Consequences chain (verified in artifacts):

1. `spoc_modshift_med_*` / `spoc_modshift_*` stat tables are **empty**
   (0 rows) for that (TIC, planet);
2. no modshift page (PDF) is rendered for it;
3. the TCE's production label is **Tier 1 / no adverse flags** — because the
   tier ladder records *negative findings only*, and a void row produces
   none;
4. the cause is never recorded in any persistent artifact: `badTic` is
   **printed to stdout only** (L642–643) — absent from the stat tables, the
   TCE table, the tier labels, and the pages.

## Evidence (six reproduced rows, two independent TEC-chain runs)

| run | TIC-planet | triage | local TEC outcome | in-house port outcome |
|---|---|---|---|---|
| 8-row ref (2026-11-09) | **199688472 p1** | PASS | void (both pages, retry failed) | full stat set, **known planet** (`known_flag=1`), depth ≈−12 520 ppm, odd −12 953 / even −12 133 ppm; `sigoe` formula-consistent (0.2 % check) |
| 8-row ref (2026-11-09) | **199688420 p1** | PASS | void, both pages, retry failed | full stat set; **odd parity flat (0.0 ppm)** vs even −200.7 ppm; `sigoe` guard → 0 (defined); Uniq/SigSec gates computable |
| 8-row ref (2026-11-09) | **229799691 p1** | PASS | void, both pages, retry failed | full stat set; **pos parity negative (−10.6)** vs sec 64.4 |
| SME-50 (2026-10-29) | **24059530 p1** | PASS (`p2` = AltDetFail) | void, wrapper `ok-vetted-out` | paged (in `inhouse_50_stats.csv`) |
| SME-50 (2026-10-29) | **89281405 p1** | PASS | void, wrapper `ok-vetted-out` | paged |
| SME-50 (2026-10-29) | **428735978 p1** | PASS | void, wrapper `ok-vetted-out` | paged |

Common pattern: **degenerate sub-event sub-samples** — in every row where we
could inspect our per-parity numbers, at least one sub-event (odd/even parity
or a non-primary event) is flat, empty, or negative. The in-house port
re-computes the same statistics on the same flux with explicit guards and
produces a full, internally consistent stat set; the TEC C++ stage emits
nothing.

## Why this is a pipeline issue (not a user error)

- Flux triage *passed* — the row legitimately entered the stat stage.
- The stat stage has **no defined "no verdict" output**: either it prints a
  full stat row, or it prints nothing and the row evaporates.
- The failure is **invisible downstream**: production labels cannot
  distinguish "void" from "clean" (both = Tier 1, no flags); `badTic` is
  stdout-only.
- Real-world impact: a known, deep (~1.25 % depth) validated planet
  (199688472 p1) can carry **no modshift verdict at all** in production.

## Candidate root cause (unconfirmed — marked as such)

The C++ `modshift` binary derives the OE/DMM machinery from per-parity
sub-samples and its internal bookkeeping (6-decimal syscall constants,
mirror/stride gating — the same class implicated in the documented
[`tec_modshift_gate_bug.md`](tec_modshift_gate_bug.md), [`tec_modshift_secplus_clause_bug.md`](tec_modshift_secplus_clause_bug.md),
[`tec_tat_oob_bug.md`](tec_tat_oob_bug.md)) may hit an unguarded division/empty set when one
sub-sample is degenerate (≈0 points, depth ≈ 0, or negative). **Not yet
proven for these rows** — the discriminating check is replaying the local
`modshift` binary with stderr visible (queued).

## In-house position (our port)

- We **do not mirror the void**: the in-house pipeline emits a full,
  guarded, internally consistent stat set (degenerate sub-samples → defined
  values, e.g. `sigoe = 0` with the reason recorded in timing artifacts).
- **We distinguish "did not run" from a measured 0.**  Each significance
  generator carries a `not_applicable` flag (`na_sig*`, `na_sigoe`,
  `na_siglr`); the page renders a not-applicable cell as `0 †` (the number is
  still `0`, value-faithful to the reference; see [`inhouse/README.md`](../../README.md)
  "A `0.0` that means 'did not run' vs a measured 0") and the page's
  `*.stats.json` carries the boolean flags.  This is the in-house analogue of
  the *"void bit"* suggested to TEC below — the mechanism that makes
  "no verdict" distinguishable from "clean".
- This is a **robustness advantage / coverage hole in TEC**, documented here
  per the report-first rule — **no in-house code change made to reproduce
  the void**, and no TEC-side change made (read-only).
- For tier-comparison purposes, rows in this class must be classified as
  "TEC-silent → Tier-1 by default", not as statistic disagreements.

## Suggestions (TEC side, for the issue filing)

1. Persist the `badTic` list (with reason and retry outcome) into the
   artifacts (e.g. `spoc_modshift_bad_<run>.txt`) and surface it in the
   tier/flag vocabulary (a `ModshiftVoid` marker) so "no verdict" is
   distinguishable from "clean".
2. Emit a zero-stat sentinel row (with a "void" bit in the 6-int block)
   instead of no row, so downstream consumers can count the case.
3. Add a degenerate-input test (flat/negative parity sub-sample) to the
   C++ stage.

## Production confirmation (2026-11-09)

TEV/MIT shared their own per-planet report PDFs for the 1k S14-S86 sample
(963 files, `data/tev-mit-tec_1k-tces_s14s86_11-9-2026/`).  Extracting the
modshift page (or its absence) from every report —
[`tests/agent/parity/tevmit_1k_extract_15stats.py`](../../../tests/agent/parity/tevmit_1k_extract_15stats.py) — finds the same class
**in production itself**:

- **107 of 963 reported planets (81 of the 1000 sampled 1k rows) have no
  modshift page at all** in the TEV report: no stats, no page, no modshift
  flag.  Of those 81 rows: **47 are Tier 1 with zero flags** (the ladder
  default — indistinguishable from "clean"), **32 are Tier 2** flagged only
  by **non-modshift** stages (centroid `CenOOT_/CenTIC_` 25-lead, `RpBig_`
  13, `PDCsummary_` 8, `OthTCEMtch_` 2), and **2 are Tier 3** (232634196 p1,
  353939279 p1; no modshift mark, no captured adverse-flag token — the
  ladder's internal `sweetFail` branch).  **0 of the 81 carry a modshift-
  derived mark** (`UniqAlt/UniqDV/HasSecAlt/HasSecDV/OEAlt/OEDV` all absent
  across all 81, verified against `prod_flags` + `badge` +
  `prod_alt_{uniq_bad,sigsec,oe}` in
  `runs/analysis/tevmit_1k_20261109/tevmit_1k_master_20261109.csv`).  So the tier of
  every silent-void row is set by stages *other than* modshift — which is
  exactly why the void is invisible downstream.
- **23 known-planet rows are silent**, including 199688472 p1 — the same
  deep validated planet whose local TEC chain void we reproduced.
- All three of the 1k-set rows confirmed void locally in the 8-row reference
  run (199688472 p1, 199688420 p1, 229799691 p1) are silently absent from
  their production reports as well; **230086768 p1 is now the 7th
  local reproduction** — the 16-core 2026‑11‑09 retry completed `ses_mes`
  (15 059 s), flux triage PASSED, and the C++ stat stage then returned
  "Bad modshift return values" → no row, no page (both variants) — while
  the in-house engine computes a full stat set on the same DVT flux
  (Pri 452/445, Sec 422/413, OE 2.19/1.97); the row is silent in
  production too, so all three sides show no page and the divergence is
  exactly this class: our engine computes where TEC computes nothing.
- The 22 production-silent rows among the 34 Tier-1 gate "conflicts"
  therefore dissolve: the production tier-1 label IS the silent-void
  default (bad-news-only ladder, [`code/rank_tces.py`](../../../code/rank_tces.py) L539-553), exactly as
  argued for the local chain.

Full adjudication record: `runs/analysis/tevmit_1k_20261109/SUMMARY.md`.

## Related

- [`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](tec_modshift_gate_bug.md),
  [`tec_modshift_secplus_clause_bug.md`](tec_modshift_secplus_clause_bug.md), [`tec_tat_oob_bug.md`](tec_tat_oob_bug.md) (defect class of
  the same C++ stage).
- Adjudication of the 8-row reference run:
  `runs/archive/tier1_gate_tecref_20261109/ADJUDICATION_20261109.md`.
- Production label schema evidence (Tier-1 = no-adverse-findings default):
  `data/tess-spoc-2min-tces_sample-1k_*.csv` columns
  `sampled_set`/`fail_flags_descr`/`tec_fluxtriage_pass`.
