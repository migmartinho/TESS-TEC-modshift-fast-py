# TESS TEC Modshift Fast-PY

*Author: Miguel Martinho (NASA Ames @ Code TI Data Sciences Group/KBR, Inc.), miguel.martinho@nasa.gov*

**Goal**: The main goal of this project is to provide a port of the TESS-Exoclass (TEC) modshift stage. With that in mind, the efforts focused on replicating the methods and algorithms in the original modshift stage and at the same time strived to optimize the code and as a consequence increase the throughput of the port modshift pipeline.

**Motivation**: The creation of this pipeline was motivated by talks with TESS MIT researchers who wanted to use a combination of ExoMiner results along with the modshift page report produced by the TEC pipeline to vet TESS SPOC TCEs. With that in mind, we strived to replicate those reports without incurring in the quirks/bugs of the original pipeline. This pipeline only replicates the modshift stage of TEC and is by no means a replica of the full pipeline (e.g., centroid offset vetting stage).

**Method**: This work was a collaboration between the researcher and a local open-weights AI/large language agent model. The researcher delineated a plan of action to be executed by the agent. This plan defined goals, successful metrics (e.g., use TEC modshift results as ground truth), course of action when things did not match, coding standards, current "TO DO" list, output data structure standards, guardrails, and codebase overall structure. You can see the guidance file in [AGENTS.md](../AGENTS.md). This was an iterative process that finished when we got to a point where the software was mature enough and was validated against a representative population of TESS SPOC TCEs. The researcher takes full responsibility for the code here provided.

Given a CSV of SPOC Threshold-Crossing Events (TCEs) and SPOC
products, it produces, per TCE, the **two modshift pages** (`_med` / `_alt`)
and **all 15 page statistics**. It mirrors the TEC modshift stage and is
validated against the ground-truth TEC pipeline, which lives read-only in
`../code/` and `../doc/`. The original TEC pipeline and its README are one
level up (`../README.md`, `../code/`, `../doc/`).

## Quick start (from a fresh clone)

> **Run every command below from the repository root** (the clone's top level).
> The env-setup script is at **`scripts/setup_env.sh`** — one level **above**
> `inhouse/`, at the repo root (there is **no** copy inside `inhouse/`) — and it
> creates `.venv` there. So the `scripts/…`, `./.venv/…`, and `inhouse/…` paths
> below are all relative to the repo root.

```bash
# 0) set up the Python environment (Python >= 3.12, no build step)
bash scripts/setup_env.sh

# 1) see the plan (parse + group, run nothing)
./.venv/bin/python inhouse/inhouse_page_wrapper.py --csv <tce_list.csv> --dry-run

# 2) the batch
./.venv/bin/python inhouse/inhouse_page_wrapper.py \
     --csv <tce_list.csv> --workdir <workdir> --nproc 8
```

- **Zero-network run:** add `--xml-dir … --fits-dir … --local-only`.
- **SPOC products** come from local dirs → the MAST cache → a live MAST
  download. The MAST cache is **optional, shared, and git-ignored**; point
  `--cache-dir` at a shared location to reuse SPOC downloads across runs/machines.
- **Tunable parameters** — the red-flag thresholds, window/search parameters,
  detrending/conditioning arguments, trapezoid-fit settings and rendering knobs
  all live in **`config.yaml`** (bundled = the parity-verified defaults, no
  hidden literals). Override a subset with `--config OTHER.yaml` (a typo is a
  hard error, never silently ignored), and **every run ships its resolved
  config + manifest** — `run.config.yaml` (the run's effective config) at the top
   of the workdir, the per-page `<page>.config.yaml` next to the PDFs, the config
   embedded in each `.stats.json`, and a run manifest (start/end, duration,
   success/failure tally, inputs, git) in `summary.json`.
  Full knob table: [`docs/configuration.md`](docs/configuration.md).
- **Exit codes:** `0` all jobs produced pages **or were legitimately
  declined** (the TCE genuinely has no pageable in-transit model) · `1` some job
  failed (isolated; see `summary.json` + its log) · `2` CSV/argument error.
  (`declined` jobs are an expected scientific outcome, not failures.)

**For everything else — the full CSV contract, per-job steps, every CLI flag,
the timeout-retry pattern, outputs, and the parity status — read the manual:**
[`running_inhouse_pipeline.md`](docs/running_inhouse_pipeline.md).

## When things go wrong — diagnose, fix, prevent

> The driver runs each TCE in its own subprocess and records **every** job's
> outcome in `summary.json` plus a per-job log, so "some rows did not page" is
> survivable, not catastrophic. Almost every "failure" you will meet is one of
> two things: **(A) the correct scientific answer** (that TCE genuinely has no
> in-transit signal), or **(B) you squeezed the machine too hard** (resource
> exhaustion). Very few are bugs. Classify before you "fix."

### Read what actually happened (1 min)

1. **Tally** — `workdir/summary.json`: the `run.tally` block
   (`n_tasks` / `n_ok` / `n_declined` / `n_error`) and each job's `status`
   (`ok` / `declined` / `error`).
2. **Per job** — `workdir/<ticket>_S<run>_<mode>/run_<run>_<mode>_p<planet>.log`
   is the driver's captured output; the real reason (a Python traceback, or a
   one-line verdict) is at the **bottom**.
3. **Classify** each non-ok row with the table below — then act.

### Classify each non-ok row

| Symptom (log / exit) | What it means | Do this |
|---|---|---|
| `status: ok` | paged | nothing |
| `status: declined` (driver exit 3) — final line **"flat/zero-depth model: no in-transit signal"** | **Correct, expected.** That TCE has no in-transit signal, so all 15 statistics are undefined. The C++ ground truth emits all-zeros + a NaN convolved profile here (it even breaks its own gnuplot); the port **declines** (writes `<stem>.declined.json`) rather than emitting a fabricated zero row. | **Count it as a no-page TCE. Do not "fix" it into a page** — that would diverge from TEC. See the note in §"right answer" below. |
| `status: declined` (driver exit 3) — final line **"model-shift failed: no in-transit points for the fitted trapezoid"** | **Correct, expected (rare).** The trapezoid fit wandered into a spurious solution (measured once: a ≈2927-day period on a 1979-day span, `Bounded Vals Bad`) with zero in-transit points. The C++ ground truth returns early with an all-zero stat row here, so "undefined statistics" is the faithful answer; the port declines. | **Count it as a no-page TCE** (same treatment as the flat row). Seen on 1 of 1000 rows (TIC 428251130, S14–86 1k sample, 2026‑11‑07). |
| `status: declined` (driver exit 3) — final line **"trapezoid fit produced no usable solution … (no valid positive depth seed, or the minimiser did not converge)"** | **Correct, expected.** Either the DV-XML depth seed is ≤ 0 (the fabricated dip/2e-3 seed was removed by the ratified F19 policy — TEC does **not** page these), or the minimiser failed. No depth-0/fabricated-depth pages are emitted. | **Count it as a no-page TCE.** Provenance: `<stem>.declined.json` in the job's out_dir (TIC 342332827 S14–86 p2 class). |
| `status: error` — *some other* traceback (driver exit 1) | A real issue (an in-house bug, or a bad input row). | Read that job's log; reproduce the single row with `--nproc 1 --timeout-s <bigger>`; triage against `docs/`. |
| `driver exit=-9` | The **OS killed** the worker (Linux OOM killer / cgroup memory limit). | It is resource exhaustion — go to the next section. |
| **"timed out after Ns"** | The job hit the per-job wall cap (`--timeout-s`, default **1800 s**). | Either genuinely slow, or thrashing. Rule out thrashing in the next section. |

### Resource exhaustion (the failure mode to watch at scale)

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

### When a *single* demanding TCE exhausts the machine (independent of `--nproc`)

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

*Evidence:* `inhouse/docs/iterations/reproduce_evidence.md` §12,
`tests/agent/probes/band_outlier_keep_check.py` (keep-sets bit-identical for band=1
through the default and for concurrency K=1 through the K=4 cap; big case
old 94 s / serial 64 s / K=2 52 s / K=4 26 s with identical rejected sets),
CHANGELOG 2026-11-06.

### That "failure" is actually the right answer (the flat-model case)

When the trapezoid fit converges to a **flat (zero-depth) model**, the TCE has
no in-transit signal and every statistic is undefined. The port refuses to
render a page for it and raises a clean, explicit `ValueError`. (The C++
reference instead writes all-zero statistics plus a NaN convolved profile, which
breaks its own gnuplot script — the Python error is strictly better.) The gate
is `flat_model_gate` in `inhouse/config.yaml` (default `1e-10`); the code comment
and evidence live at `inhouse/modshift_page.py` near the `raise`, with the
sweep in `tests/agent/probes/degenerate_sweep.py`.

**How to confirm a cluster of failures is *this* class (and not a bug):** the
last non-warning line in each affected job's log is the same
`"flat/zero-depth model: no in-transit signal …"` message. If that uniform
message is your "failure," you have **correct behavior** — these TCEs should
simply have **no** modshift page and **no** statistics in the outputs. Forcing a
page onto one of them would take you **off** the TEC ground truth.

### A `0.0` that means "did not run" vs a measured 0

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
`tests/agent/probes/na_flag_and_page_overlay_check.py` (page + data + a
single-transit case where `Odd-Evn`/`TAT` are `0 †` while `Pri/Sec/Ter/Pos`
ran).

### Stopping & re-running a run (two gotchas)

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
  `scripts/run_tec_750_robust.py`, *does* skip pages already on disk — those are
  two different tools; don't mix them up.)

## Documentation map (one job each)

| file | role |
|---|---|
| **`inhouse/README.md` (this)** | **front door** — what the port is, quick start, **when-things-go-wrong (diagnose / fix / prevent)**, repo map, self-containment |
| **`docs/running_inhouse_pipeline.md`** | **the how-to (authoritative)** — inputs, per-job steps, all flags, outputs, known deviations |
| **`docs/inhouse_page_wrapper.md`** | detailed CLI reference + mode / SPOC-family rules |
| **`docs/README.md`** | table of contents of `docs/` |
| **`docs/modshift_page.md`** | the two pages defined (plots, the 15-statistics table, binning) |
| **`docs/stat_tests.md`** | the 15 statistics defined |
| **`docs/configuration.md`** | the **tunable parameters** — `config.yaml` knob set, `--config`, `(parity)` markers |
| **`docs/iterations/`, `docs/tec_issues/`** | the parity worklog + the TEC-defect reports |

## What you need (and why it's self-contained)
- **CPython ≥ 3.12** only — plain Python, **no build step / no system packages**.
  Deps (numpy, scipy, matplotlib, astropy, astroquery, lightkurve, h5py, …) are
  pinned in `pyproject.toml` + the committed `uv.lock`.
- **Fully self-contained:** the TEC `smoothn` detrend is **vendored in
  `smoothn.py`** — a byte-for-byte copy of `../code/smoothn.py` — so the port
  does **not** reach into `../code/` at runtime.

## Layout (top level)
- **Run it:** `inhouse_page_wrapper.py` (batch driver) → `modshift_tess.py` → `modshift_page.py`
- **Numerical core:** `smoothn.py` (TEC smoothn, vendored) · `tec_detrend.py` (edge-detrend) · `trpz_fit.py` (trapezoid fit)
- **Product acquisition:** `tec_products.py` · **config:** `config.py` + `config.yaml`
- **Stats / CSV:** `modshift_stats_csv.py`
- **Porting shim:** `tec_page_wrapper.py` (re-exports the CSV contract also used by the `code/` reference wrapper)
- One-off analysis/reporting tools (page-index builders, bench sampling, SME-50
  one-shot reports) live in **`tests/agent/`** (organized into folders — see
  `tests/agent/README.md`), not here.
