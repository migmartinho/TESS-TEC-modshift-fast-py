# Failure Modes Diagnosis

## Resource exhaustion (the failure mode to watch at scale)

**Symptom:** a cluster of `timed out after Ns` **together with** a few
`driver exit=-9`; `free -h` shows memory pinned high; `cat /proc/loadavg` shows
load ≫ core count.

**Cause:** `--nproc W` spawns W worker processes, and by default each worker's
linear-algebra calls can in turn spawn up to ~`nproc` BLAS/OpenMP threads — so
the box is doing ~**W × nproc** threads of work on **nproc** cores, with W large
photometry workspaces competing for RAM. High W → oversubscription → cache/lock
thrash (jobs crawl to the timeout) **and** memory pressure (the OOM killer takes
a worker or two out). This is a **launch-parameter** problem, not a data problem.

**Diagnose in one pass:**

```bash
ps -eo pid,nlwp,rss,comm | awk '$4 ~ /python/'   # nlwp=threads, rss=bytes, per worker
free -h; cat /proc/loadavg
tr '\0' '\n' < /proc/<worker-pid>/environ | grep -E 'OMP_NUM|OPENBLAS|MKL'  # caps in effect?
```

**Fix / prevent** (the exact recipe that rescued the 1000-TCE S14–86 run):

- **Don't saturate the box.** `--nproc` defaults to a modest 4 (`min(4, cores)`);
  **8 ran clean** on a 72-core node. "Max out the cores" is the wrong instinct here.
- **Cap the intra-job threads** for the whole launch, so each worker does not
  also start its own thread pool:
  `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1`
- **Raise `--timeout-s`** (default 1800 s → e.g. 3600–7200 s). Some federated
  TCEs (a target observed across ~40 sectors folded into one light curve) are
  genuinely slow — don't let the wall cap eat them.
- **Work in slices:** run a small subset first, confirm it is clean, then scale up.

**Worked example — 2026-11-05, the S14–86 2-min 1000-TCE run.** `--nproc 48`
(default thread counts) → of the first 391 rows, ~160 did not page: **58
timeouts + 6 OOM kills** (real, a launch-parameter problem) **+ ~96
"flat/zero-depth" rejections** (correct, a no-signal answer). Capping the three
thread env-vars + `--nproc 8` + `--timeout-s 7200` → the remaining rows page
cleanly, with **zero** OOM kills and **zero** spurious timeouts.

## When a *single* demanding TCE exhausts the machine (independent of `--nproc`)

**Symptom:** one job dies with `driver exit=-9` (OOM kill), or its log ends in
a Python traceback whose last frame is
`numpy._core._exceptions._ArrayMemoryError: Unable to allocate NN GiB …`;
`dmesg -T | grep -i oom` shows `Killed process (python)` with `total-vm` in the
tens-to-hundreds of GiB — far beyond the job's steady-state RSS (~1 GiB).
This class happens **even at `--nproc 1`**: it is a per-job peak-memory
problem, not a concurrency one.

**Cause (the classic shape, seen in the 2026-11-05 1000-TCE pass):** the
model-shift statistics' per-window MAD rejection
(`inhouse/modshift_page.py::_outlier_keep`) originally materialized **one**
`n_points × densest_window` float64 matrix. On a federated multi-sector light
curve (thousands of transits folded into one phase) the densest ±29-minute
window can hold over 100 k points — **TIC383648251 p4
(629,925 points, densest window 103,621) requested 486 GiB** and the kernel
killed it. A 16–32 GiB workstation could never have started that job; no
launch parameter makes it fit.

**Shape of the fix (shipped 2026-11-06):**

- The gather is now processed in **bands of ≤32 M elements**
  (`_OUTLIER_KEEP_MAX_ELMS`); each band's working set is ≈ **0.8 GiB
  regardless of curve length**.
- Bands are worked with **bounded concurrency**: at most
  `_OUTLIER_KEEP_CONCURRENT_BANDS` (**2**, hard-capped at 4) in flight →
  ≈1.6 GiB of scratch on top of the baseline. Measured on a demanding
  TCE: **2.0× faster than serial, bit-identical output** (the bands are
  independent and use exact per-row order statistics, so parallelism is a
  resource policy, not a parity knob).
- Net: **a single heavy job now peaks at ≈3 GiB** (≈1 GiB process base +
  2×0.8 GiB scratch) instead of unbounded.

**Size your concurrency for the memory, not just the cores.** A 16 GiB
workstation fits **~4–5** heavy jobs in flight (leave headroom for the OS and
page cache); 32 GiB fits **~8–10**. This is the memory-side complement to the
CPU rule above ("don't saturate the box") — the two together are the real
operating envelope for 16–32 GiB machines.

*Evidence:* [`inhouse/docs/iterations/reproduce_evidence.md`](iterations/reproduce_evidence.md) §12,
[`tests/agent/probes/band_outlier_keep_check.py`](../../tests/agent/probes/band_outlier_keep_check.py) (keep-sets bit-identical for band=1
through the default and for concurrency K=1 through the K=4 cap; big case
old 94 s / serial 64 s / K=2 52 s / K=4 26 s with identical rejected sets),
CHANGELOG 2026-11-06.

## That "failure" is actually the right answer (the flat-model case)

When the trapezoid fit converges to a **flat (zero-depth) model**, the TCE has
no in-transit signal and every statistic is undefined. The port refuses to
render a page for it and raises a clean, explicit `ValueError`. (The C++
reference instead writes all-zero statistics plus a NaN convolved profile, which
breaks its own gnuplot script — the Python error is strictly better.) The gate
is `flat_model_gate` in [`inhouse/config.yaml`](../config.yaml) (default `1e-10`); the code comment
and evidence live at [`inhouse/modshift_page.py`](../modshift_page.py) near the `raise`, with the
sweep in [`tests/agent/probes/degenerate_sweep.py`](../../tests/agent/probes/degenerate_sweep.py).

**How to confirm a cluster of failures is *this* class (and not a bug):** the
last non-warning line in each affected job's log is the same
`"flat/zero-depth model: no in-transit signal …"` message. If that uniform
message is your "failure," you have **correct behavior** — these TCEs should
simply have **no** modshift page and **no** statistics in the outputs. Forcing a
page onto one of them would take you **off** the TEC ground truth.

## A `0.0` that means "did not run" vs a measured 0

A significance statistic can be `0.0` two different ways: **(a)** the test ran
and the result is a clean `0` (a valid "no deviation" verdict), or **(b)** the
test could not be computed (no / flat in-transit sub-sample — e.g. no tertiary
event, an empty parity class, a flat residual).  Reading them identically is
exactly the conflation behind the TEC silent-void issue.

The port separates them **without changing any number** (parity preserved):

- Each significance generator carries a `not_applicable` flag
  (`na_sigpri/sec/ter/pos`, `na_sigoe`, `na_siglr`) — `True` when the `0.0`
  was left by a guard-skip, `False` when a real `0` was measured.
- The **page** renders a not-applicable cell as `0 †` (the number is still
  `0`; the dagger only overlays a meaning, like `red = flagged`), with the
  legend `red = flagged    † = not run (0.0 shown; stat did not apply here)`.
- Each page's `*.stats.json` carries the boolean `na_*` fields, so a
  consumer never has to guess which `0` a `0` is.

Invariant: `not_applicable ⇒ value == 0.0` and `value != 0.0 ⇒
not_applicable is False`. Verified by
[`tests/agent/probes/na_flag_and_page_overlay_check.py`](../../tests/agent/probes/na_flag_and_page_overlay_check.py) (page + data + a
single-transit case where `Odd-Evn`/`TAT` are `0 †` while `Pri/Sec/Ter/Pos`
ran).

## Stopping & re-running a run (two gotchas)

- **Don't kill by a broad name match.** `pkill -f inhouse_page_wrapper.py` also
  matches a shell whose *own* command line contains that string — and will
  `KILL` that shell (your monitoring shell if you run the check from it). List
  the real processes first and kill by PID:
  `ps -eo pid,args | awk '$2 ~ /python/' | grep -F inhouse_page_wrapper` → then
  `kill <pid>`… on the listed PIDs.
- **The wrapper re-runs every row of the CSV it is given** — it does **not**
  auto-skip TCEs that already have pages (completed pages are harmlessly
  overwritten). To retry only the rows that did not page, feed it a **filtered
  CSV** of those rows. (A separate TEC-side runner,
  [`scripts/run_tec_750_robust.py`](../../scripts/run_tec_750_robust.py), *does* skip pages already on disk — those are
  two different tools; don't mix them up.)
