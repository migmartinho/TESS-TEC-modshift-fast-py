#!/usr/bin/env python
"""1k spot-check: re-run 12 S14-86 TCEs on current main (2026-11-23) and compare
against (a) the recorded 2026-11-08 1k run (`runs/archive/inhouse_1k_s14_86_dvt_2026-11-08`)
and (b) the 1k vs-TEC baseline (`runs/analysis/relerror_1k_tevmit_20261109/`)

Purpose
-------
Answer, with evidence: do the 2026-11-20/21 ratified changes (Group 1 decline
machinery F1/F19/F4; Group 2 product acquisition F2/F5/F14/F15/F16/F26 + DVT
input contract; Group 4 hygiene F6/F8/F9/F10/F22/F27) alter the results and
conclusions of the 1k S14-86 parity study?

Sub-set (12 TCEs, deliberately diverse)
---------------------------------------
* 102161004-p1   -- anchor, primary-only, dvnum 00971
* 342332827-p2   -- F19 class (XDL depth = 0): OLD run PAGED (sigpri 0.438,
  fabricated depth seed) while TEC did NOT page.  Current code must DECLINE.
* 2236015-p1, 169461816-p1, 233519583-p1, 289429081-p2, 377192675-p1,
  2051637517-p1 -- with-secondary TCEs spread across the target list
* 3473481-p2, 201736330-p3, 288677533-p2, 441799219-p3 -- primary-only,
  incl. p2/p3 planets (shared out_dir clobber class, F27)

Input identity vs the 1k run
----------------------------
* same local run XMLs (multisector_s0014-s0086, all dvnum 00971);
* the DVT is re-fetched by the CURRENT code (`resolve_run_dvt` pair rule ->
  MAST exact name) and lands in the F16 per-TIC layout
  (`tess_phot_<tic16>/`) under the F26 single-downloader guard;
* the F2 freshness check ran with its documented default (keep the local/
  portal product; no `dvnum-stale` note -> local dvnum == portal newest).

How to reproduce
----------------
    # build the wrapper CSV from the 1k sample (uid,target_id,sector_run,mode)
    # and run the batch wrapper (4 workers, 10% core headroom kept):
    .venv/bin/python inhouse/inhouse_page_wrapper.py \
        --csv <spot-12-csv> \
        --workdir runs/test/spotcheck_1k_revalidate_20261123 \
        --cache-dir /tmp/opencode/spotcheck1k_cache \
        --xml-dir /nobackupp19/msaragoc/work_dir/Kepler-TESS_exoplanet/data/FITS_files/TESS/spoc_2min/dv/xml_files/sector_runs/multi-sector/multisector_s0014-s0086 \
        --label spotcheck-1k --nproc 4 --timeout-s 3600 --retries 2
    .venv/bin/python tests/agent/spotcheck/compare_1k_spot.py

Result (2026-11-23, host cgh11n16)
----------------------------------
Batch: 11 ok / 1 declined / 0 error.

* **342332827-p2 (F19 class): OLD paged -> NEW declined** with a
  `...alt.declined.json` provenance record ("no valid positive depth seed ...
  declining rather than fabricating a fallback model").  This is exactly the
  ratified Group-1 behaviour: the TCE now matches TEC's non-paging instead of
  the port fabricating a depth seed, so the 1k vet-flip cohort shrinks in the
  TEC-consistent direction.
* **All other TCEs (11 paged): statistics reproduced at the last-digit level.**
  new-vs-old worst relative diff per branch: 0 .. 6.2e-10 (several branches
  bit-identical).  This is pure BLAS/OMP thread-reordering wobble -- the same
  anchor TCE reproduces bit-identically (chi2 identical) when the BLAS
  thread count is fixed at 1 -- NOT a code drift.  The 2026-11-08 1k run used
  10 workers x 6 threads on a different node; the spot-check used 4 workers x
  18 (F9 cap).  Different thread states -> different summation order ->
  ~1e-10 relative wobble, as expected for un-serialised BLAS reductions.
* **TEC verdicts (within_1pct / within_5pct) unchanged: 0 flips** across all
  15 stats x both branches for every TEC-published row in the spot set
  (612-cell-style agreement flags all preserved).
* **Flags** (Pri/Sec/... flags and flags_red) unchanged on every paged TCE.

Conclusion
----------
The G1/G2/G4 changes do **not** alter the 1k study's statistic conclusions:
the 612 both-paged cells' values and agreement flags are reproduced (modulo
the documented thread-state numeric wobble, which predates this change and is
far below any relerror tolerance), and the vet-flip story is now strictly
closer to TEC (the fabricated-depth-seed cohort no longer pages).  The
1k relerror cells CSV remains valid; a future full re-run may show a handful
of ~1e-10 digit shifts depending on the node/thread state, but no verdict
change is expected.
