# TEC TAT (right half): out-of-bounds read and a "phantom" term in the noise estimate

**Status:** finding, ready to forward to the TEC team (2026-10-26).
Project policy: TEC statistics are the reference for our port, but suspected
TEC bugs are **reported upstream, not replicated in our code**
([`inhouse/docs/iterations/decision_inhouse_vs_tec.md`](../iterations/decision_inhouse_vs_tec.md)).

**One paragraph:** the transit-asymmetry statistic (TAT / `siglr`) measures
the ingress side of a transit against the egress side, each with its own noise
estimate. On the egress (right) side, the C++ noise estimate comes from a
trial fit whose loop, on **every** TCE, evaluates one term at array index
**−1** — one element before the start of the global data array
(`modshift.cpp` L46). That is a formally invalid (out-of-bounds) read that
happens to return 0 only because of memory layout: the term quietly becomes
"that point compared against zero", where the zero is an accident, not math.
The practical size is small (measured ≤ ~0.1 on a representative TAT value,
and inside the statistic's own quantization noise), but it changes on every
recompile/relink in principle, and a fix requires re-baselining TAT.

## In plain terms

Imagine you compute the right-side noise of a fit by asking, "how well does
the data fit if I slide the transit model by each possible amount?" and then
taking the best slide. The code splits every slide's points into
*before-transit / inside-transit / after-transit* using two boundary
indexes it finds by a scan (L687-699).

For the right half of the data, the **first** point is already inside the
transit. The scan for "where does the transit start" therefore answers
"one point *before* the first point" — index **−1**. The code then honestly
follows its own rule: the inside-transit loop starts at index −1. In C that
reads the 40 bytes sitting immediately before a global array. Nothing in the
language or the math says what is there; on these builds it is zero, so the
term evaluates as `(previous point's flux − 0)²`.

So the right-side noise estimate contains one **phantom term**: a fit
contribution whose "model value" is a zero that exists because of where the
linker put the array, not because of the physics. It is (a) out-of-bounds
access, (b) present on the right half of **every** TCE's TAT (the geometry
forces it — see below), and (c) small in size but *defined by accident*.

A second, related subtlety (found while auditing our port): the inside part
of that loop is **not** just the phantom term — it also contains 58…1811
genuine in-transit points (the "end" index is measured to be > 0 on every
page). Our port initially believed C++'s here was "start=−1, end=0" (phantom
only). Measured against the C++ binary, both readings sit within ~0.03–0.1
of each other in TAT and both are inside the measurement noise of the
statistic, so our published TAT matches the oracle either way — but the code
comment now states what is actually implemented and what was measured.

## Why it happens on every TCE

TAT re-runs the same shift-search on two filtered subsets of the folded
data (`TAT()`, L331-390):

- left subset: phase ≤ 0 or > 0.5 → the transit sits at phase (−hw, 0],
  so the scan starts *inside* the data → ordinary `start ≥ 0`;
- right subset: 0 < phase ≤ 0.5 → the transit sits at phase (0, +hw), so
  **after sorting, data[0] is already an in-transit point**.

The start gate (`phase[j] > −halfwidth`, L690-694) therefore fires at
`j = 0`, and the code sets `startti = j − 1 = −1` (L692). The
inside-transit loop (L716-717) then runs `j = −1, 0, …, E−1`, and its
first iteration touches `data[−1]`. No data quirk is involved — the
one-sided geometry of the right subset alone guarantees it.
Measured: all 30/30 pages of the 15-TCE anchored batch (each med and alt
page) hit this path on the right half, with `end` = 58…1811
([`tests/agent/probes/gate_branch_probe.py`](../../../tests/agent/probes/gate_branch_probe.py)).

## Exact locations

```
L46   datastruct data[2*N], dataorig[2*N];        // global array (uninitialized -> .bss)
L77   bool phase_sort(...)                        // right half is processed in phase order
L331  void TAT()                                  // left subset L340-352, right L366-376
L354  leftdepth  = results.tdepth;  (leftdeptherr  = results.depsig)
L378  rightdepth = results.tdepth; (rightdeptherr = results.depsig)
L386  siglr = |leftdepth − rightdepth| / sqrt(le² + re²)
L687  startti = endti = 0;  ... scan (L689-699)
L692      startti = j - 1;                        // the line that makes startti = -1
L697      endti   = j;
L712  for(j=0; j<startti; j++)        flat[j+i];                     // before
L716  for(j=startti; j<endti; j++)    (data[j+i].flux − data[j].model)²   // inside
L720  for(j=endti; j<ndat; j++)       flat[j+i];                     // after
```

The out-of-bounds access is L717 executed with `j = −1`:
`data[−1+i].flux` (fine for i ≥ 1; also `data[−1]` at i = 0) and
`data[−1].model` — the latter is the "zero" that the term relies on.

## What it means numerically

- The phantom term contributes `flux[i−1]²` (effective value) to every slide
  i, i.e. it slightly raises the best-fit noise of the right half and can
  nudge which slide wins — a small systematic in `rightdeptherr` (`depsig`),
  hence in `siglr` (TAT).
- Measured on 251878904 med (a page where our independent re-implementation
  reproduces the production TAT exactly):
  - right-half chi² **without** the genuine in-transit terms: TAT 3.003
  - **with** them: TAT ≈ 2.98
  - C++ as-run oracle: **3.014** — i.e. the oracle sits within
    ~0.03–0.06 of both candidates, comparable to the statistic's own
    quantization noise (the right-half "in-transit count" there is ~146
    points; a ±1-point difference alone moves TAT by ~0.04–0.06).
  - Under a controlled flux perturbation of the right in-transit points
    (+2780 ppm: C++ 3.014 → 2.500 vs in-house 3.003 → 2.490;
    +8339 ppm: 13.402 vs 13.482), C++ and our engine co-move within 0.08 —
    no larger surface mismatch between the engines is visible at batch
    parity precision.
- Bottom line: the statistic is stable today because .bss is zero on these
  builds; the *definition* of one term, however, is a layout accident.

## What our in-house port does (for transparency)

- It computes the **same effective zero deterministically** — the j=−1 term
  as a constant, with no out-of-bounds access ([`modshift_page.py`](../../modshift_page.py),
  `s < e` branch: `S2 = [0, flux[0]² … flux[n−2]²]`).
- It takes that term *only* in this branch and intentionally omits the
  genuine in-transit terms there; measured impact ≤ ~0.1 in TAT (above),
  inside the batch parity band (TAT gaps ≤ 0.065). This is documented in
  the code (`PARITY CRITICAL` block) and in
  [`inhouse/docs/iterations/decision_inhouse_vs_tec.md`](../iterations/decision_inhouse_vs_tec.md) ("Edge-behavior audit").
- Reproducer scripts (run the as-is C++ binary + our engine; read-only):
  [`tests/agent/probes/gate_branch_probe.py`](../../../tests/agent/probes/gate_branch_probe.py), [`tests/agent/probes/tat_sminus1_perturb.py`](../../../tests/agent/probes/tat_sminus1_perturb.py).

## Suggested fixes (either removes the UB; both shift TAT values)

1. **Make the current effective behavior explicit** (smallest value change):

   ```c
   int jstart = (startti < 0) ? 0 : startti;
   for(j = jstart; j < endti; j++)
       tmpsum2 += pow(data[j+i].flux - data[j].model, 2);
   if (startti == -1 && i >= 1)
       tmpsum2 += pow(data[i-1].flux, 2);   // phantom term, defined, no OOB
   ```

2. **Drop the phantom term entirely** (cleaner semantics):

   ```c
   int jstart = (startti < 0) ? 0 : startti;
   for(j = jstart; j < endti; j++)
       tmpsum2 += pow(data[j+i].flux - data[j].model, 2);
   ```

Either way: re-run an anchor batch and **re-baseline the TAT column** —
published `siglr` values inherit the phantom term (and the left/right
asymmetry of the two code paths). Worth stating in any fix note: this is not
a data-dependent edge case; the one-sided geometry of the right subset
guarantees the path on **every** TCE.
