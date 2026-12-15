# Why the in-house pipeline is far faster than the TEC chain (per TCE)

**Date:** 2026-10-26 · **Branch:** `fix-dmm-parity` ·
**Status:** measured on this node (Grace Hopper class, 240 GB), same products, same 15-TCE anchor batch

## Headline (measured)

| Pipeline | Per-TCE wall time (both `_med` + `alt` pages) |
|---|---|
| **In-house** ([`inhouse/inhouse_page_wrapper.py`](../../inhouse_page_wrapper.py), 15-TCE framefix batch) | **mean 10.9 s / median 7.1 s / min 5.1 s / max 27.3 s** |
| **TEC chain** (as-is production chain via [`code/tec_chain_wrapper.py`](../../../code/tec_chain_wrapper.py)) | **SES stage alone 133–591 s uncontended; 2521 s under 6-worker contention**; first 15-TCE pass lost **7/15 TCEs** to the 600 s required-step cap (silent drop — no page, no error) |

So the in-house run is **~60–100× faster per TCE**, and the gap is a
property of the *architecture*, not of Python-vs-C++ (see §"What it is not").

Evidence:
- `runs/archive/inhouse_15tce_2026-10-26_framefix/summary.json` (`wall_s` per job)
  and per-job `timing.json` (per-stage split: conditioning 2.1–3.7 s,
  fits 1.4–11.2 s, pages 2.1–12.0 s).
- `runs/archive/tec_chain_15tce_seeded_2026-10-26/README.md` (chain batch run +
  retry round with `--req-timeout 3600`).
- [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md) §5.8 (SES wall time 132.92–590.77 s;
  7× `ses_mes` FAIL at `wall_s≈600.01`; "per-visit work is serial and
  unlogged, so a wall budget shorter than the per-TCE cost aborts mid-SES and
  *silently drops the TCE*").

## 1. One in-process pipeline vs. a ~15-stage orchestrated chain

The TEC chain is a sequence of independent stateful programs
(`gather_tce_fromdvxml` → `dvts_bulk_resamp` → `ses_mes_stats` → `flux_triage`
→ `federate_*` → `modshift_test` (fit) → C++ `modshift` + gnuplot page …) that
hand results to each other through **scratch files on disk** (h5 / pkl / tce
tables) and hardcoded path contracts (`/pdo`; per-stage workdirs; implicit
`S{sector}` / `cadPerHr=6` handoffs — catalogue:
[`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md)). Every stage pays process spin-up,
disk round-trips, and handshake; any stage under budget aborts the TCE
silently.

The in-house wrapper is a **single Python driver per TCE**: product
resolution → flux conditioning → trapezoid fit → modshift statistics → page
render are plain function calls on in-memory arrays
([`inhouse/inhouse_page_wrapper.py`](../../inhouse_page_wrapper.py) → [`modshift_tess.py`](../../modshift_tess.py) →
[`dvt_fluxes.py`](../../dvt_fluxes.py) / `trpz_fit` → [`modshift_page.py`](../../modshift_page.py)). No intermediate files are
required for the product (the `stats.json` + PDF are the *outputs*).

## 2. Conditioning isolated, single pass

The chain's SES stage (`ses_mes_stats`) is the documented bottleneck
(§5.8 above): 133–591 s per TCE, serial per-visit work. The in-house port
computes the **same conditioning math** — "byte-for-byte the TEC logic"
([`inhouse/tec_detrend.py`](../../tec_detrend.py), reusing TEC's smoothn — now vendored as the
byte-for-byte [`inhouse/smoothn.py`](../../smoothn.py) copy of [`code/smoothn.py`](../../../code/smoothn.py)) — but runs it
once, in-process, with no debug plots, over the whole array
(numpy/scipy vectorized kernels, e.g. `medfilt2d`, whose cost is linear in
the number of points). Result: **2.1–3.7 s/TCE** for both flux conditionings
(`timing.json`).

## 3. Product resolution happens once

[`inhouse/tec_products.py`](../../tec_products.py) resolves **once per TCE**: seed DV XML →
derived deterministic federated `_dvt.fits` name (run timestamp +
`run_dvt_name`) → single portal direct-download into a shared cache
(`--cache-dir`), with exact-name probing that never needs the (flaky)
MAST search index. The chain instead performs product handling inside
multiple stages, each with its own directory contracts and retries.

## 4. Pages rendered directly

The in-house page is drawn by matplotlib (Agg backend) straight from the
computed arrays — 5-row layout, TEC gnuplot tick convention, in 0.6–6.0 s per
page (`timing.json`). The C++ path stages a large gnuplot batch file
(hundreds of KB to MB on 55k-point TCEs) and shells out to gnuplot per
page — an extra external process plus data staging per page.

## 5. One deterministic fit pass

The in-house trapezoid fit is a seeded multi-start Nelder–Mead
(`trpz_fit`, seed `20261026`, user-approved) that lands in **1.4–11.2 s** per
page. The chain pays for an unseeded 6×Nelder–Mead (tolerances silently
ignored — [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md) §2) *plus* the wall-cap/retry semantics:
the 15-TCE chain batch needed a **second run** (`--req-timeout 3600`,
`--nproc 3`) to finish the 7 TCEs the first pass had silently dropped.

## What it is not

- **Not parallelism**: both wrappers parallelize the same way (per-TCE
  process pool, `--nproc`). The 60–100× advantage is *per TCE*.
- **Not a C++-core advantage**: the C++ `modshift` statistics core itself is
  fast (a few seconds), and the in-house statistics engine is a faithful
  Python port that runs the same DO_SHIFT/OE/TAT/FA work in 1–6 s on these
  sizes — the engine was never the bottleneck on either side. It is verified
  faithful to ~1e-6 on oracle input files
  ([`tests/agent/probes/frame_confirm_347538174.py`](../../../tests/agent/probes/frame_confirm_347538174.py), CHANGELOG 2026-10-26).
- The gap is dominated by **chain structure**: the SES stage + orchestration
  + per-stage handoffs, versus a single deterministic in-process pass.

## Guardrails

- Speed was never bought with approximation: flux conditioning is
  byte-for-byte TEC logic (§2), the statistics engine is parity-verified,
  and both pipelines are fed by the same products (§3).
- If the TEC chain is re-run or its SES stage changes upstream, re-run the
  parity gate ([`tests/agent/parity/tec_ref_compare_15tce.py`](../../../tests/agent/parity/tec_ref_compare_15tce.py)) before re-citing
  these numbers (per [`decision_inhouse_vs_tec.md`](decision_inhouse_vs_tec.md) guardrail 5).

## Related records

- Production/oracle decision: [`inhouse/docs/iterations/decision_inhouse_vs_tec.md`](decision_inhouse_vs_tec.md)
- TEC chain issue catalogue: [`inhouse/docs/tec_issues/tec_pipeline_issues.md`](../tec_issues/tec_pipeline_issues.md)
  (§2 tolerances, §5.4 grid handoff, §5.8 SES wall time)
- Measurements: `runs/archive/inhouse_15tce_2026-10-26_framefix/`,
  `runs/archive/tec_chain_15tce_seeded_2026-10-26/`
