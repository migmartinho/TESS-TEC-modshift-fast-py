# TEC Modshift: suspected bug in the tstart/tend scan (`modshift.cpp`)

**Status:** reported to the TEC team per project policy (TEC statistics are the
reference, but suspected TEC bugs are reported, not replicated, in our code).

**Affected code:** [`code/modshift.cpp`](../../../code/modshift.cpp), the transit-window scan at
L196–L215 ("Record width in phase space") and the mirror fallback at
L219–L222. The window `(tstart, tend)` feeds `nintrans` (L739), therefore
`depsig = rmsmin/√nintrans` (L875), therefore `pri`, `sec`, `ter`, `pos`,
and every statistic that pools data outside `widthfac × (tstart, tend)`
(`widthfac = 4`), i.e. `DMM`, `OE`, `fred`.

## What the scan does

The data are sorted by phase and walked **with a stride of 2** — the loop at
L197 already increments `i` per iteration and the body contains an additional
`i++` at L214, so only **even array indices** are ever examined:

```cpp
for(i=0;i<ndat;i++)            // loop increment: i -> i+1
  {
  ...
    i++;                       // L214: body increment — i advances by 2 per pass
  }
```

The scan then stops at the **first base point it happens to visit**
(`tend = data[i-1].phase`), and, if it finds the blob only on one side of
phase 0, **mirrors** it (`tstart = -tend` / `tend = -tstart`, L219–L222).

## Evidence A — the stride depends on unrelated data (347538174, alt page)

For `tess_trpzdfit_0000000347538174_01_2.txt` at `P = 6.802646186`,
`To = 2698.971860576`, the leading edge of the transit model has three
consecutive deviant points at phases −0.062334134, −0.061254594,
−0.060737692. In the phase-sorted array they sit at indices

| phase          | array index | model (rel.) | seen by scan? |
|----------------|-------------|--------------|---------------|
| −0.062334134   | 1745 (odd)  | −4e-6        | **skipped**   |
| −0.061254594   | 1746 (even) | −54e-6       | yes (tstart)  |
| −0.060737692   | 1747 (odd)  | −98e-6       | skipped       |

So the outermost (4 ppm) edge point — part of the model transit — is invisible
to the scan purely because of its index parity, and `tstart` lands one cadence
inside the model edge. The in-transit count is `nintrans = 120` instead of 121.

**Invariance demo.** Remove exactly one out-of-transit base point located far
outside the transit (t = 3438.956868, phase −1.50 d from center; no change to
any transit point, same model, same `P`, same `To`). All sorted indices after
the dropped point shift by one, the parity of the dev region flips, and the
as-run binary now reports (*same transit*):

| run              | pri            | sec          | ter          | pos        |
|------------------|----------------|--------------|--------------|------------|
| original file    | 210.3453896920 | 16.445636818 | 8.8791998623 | 3.6807617594 |
| one OOT pt. dropped | 211.2359356895 | 16.515528546 | 8.9170676784 | 3.6960522686 |

i.e. the published statistics change (pri by +0.42%) when the dataset is
perturbed in a region that does not contain the transit. A well-defined
measurement of the transit should be invariant to such perturbations; the
change happens because whether a dev point is "seen" depends on how many
*unrelated* points sort before it.

Repro: `modshift tess_trpzdfit_0000000347538174_01_2.txt <base> <obj>
6.802646186 2698.971860576 0` on the original and the 7907-line variant
(variant file: [`tests/agent/probes/c_gate_sim.py`](../../../tests/agent/probes/c_gate_sim.py) regenerates it; the transit region
is byte-identical).

## Evidence B — early stop + mirror contradict the model (38680052, both pages)

`38680052`'s convolved trapezoid has "holey" edges (exact-zero model samples
interspersed among small-deviation samples). The scan stops at the first base
sample it visits and, on both pages, activates the mirror fallback, producing
a **symmetric** gate while the pipeline's own model column is asymmetric:

| page | C++ gate (phase)         | model dev extent (phase)      | nintrans C++ vs model-faithful |
|------|--------------------------|-------------------------------|--------------------------------|
| alt  | [−0.020126758, +0.020126758] (mirrored) | [−0.020126758, +0.023946614] | 3307 vs 3625 |
| med  | [−0.025523640, +0.025523640] (mirrored) | [−0.025571560, +0.018257596] | 4195 vs 3606 |

On med the mirrored gate extends to +0.025524 although the pipeline's own
model has no transit signal beyond +0.018258 (≈10 min of phantom in-transit
extent); on alt it under-counts (model signal to +0.023947 vs gate
+0.020127). All other internals at the same (P, To) agree to <0.1%
(tdepth, rmsmin, keep-set, mid point, scale) — the entire pri difference
(≈ ±11 … −18 units) is `nintrans`.

## Batch impact (15-TCE comparison batch, 2-min files)

At each page's own fit (P, To), the stride-2 gate differs from the
model-faithful gate (min/max of the model-deviant extent of the blob crossing
phase 0) on **22 of 30 pages**: 19 pages off by exactly one in-transit point
(0.02–0.23% in pri), 3 pages with a different gate but the same raw count.
The remaining 8 pages match. The mismatch is (P, To)- and composition-
dependent, as shown by Evidence A/B.

## Evidence C — `427240420` p1 (SME‑50 batch, 2026‑11‑02)

On the flag‑ship residual row, all *other* in‑house deviations were fixed
(midti compaction + 6‑decimal syscall constants; see the SME parity report
§6.1 and [`tests/agent/probes/s1_flux_parity_427240420.py`](../../../tests/agent/probes/s1_flux_parity_427240420.py)), and the only remaining
carrier is the gate rule itself:

* C++ gate (stride‑2 + mirror): `tstart/tend = ±0.031252` → nintrans 561 →
  Pri 927.0887 / depsig 56.8493 ppm (published values, reproduced exactly by
  a C++‑faithful replay at the true syscall constants).
* In‑house gate (min/max): `tstart/tend = −0.031474/+0.031948` →
  nintrans ≈ 597 → Pri 953.81 / depsig 55.26 ppm (2.8 % / 1.4 % on med).
* Same arrays, same constants, same midti/depsig machinery — the gate window
  is the entire remaining gap on this row. Per the disposition
  (`decision_inhouse_vs_tec.md`) the in‑house min/max gate stands; this row
  is carried as "engine‑differences pending (gate class)".

## Evidence D — `102161004` p1 med: a distant transit's baseline point truncates the blob (S14‑86 2‑min, 2026‑11‑13)

New trigger flavor, found in the 1k S14‑86 parity work (SUMMARY §4.5 of
`runs/analysis/relerror_1k_tevmit_20261109/`): a **short-period (P = 0.313253 d),
long-span (1875.9 d), 627-transit** target (TIC 0000000102161004 p1,
`To = 1683.599555`, depth 508.33 ppm).  Here the model blob crossing phase 0
is **asymmetric in the shared input** — deviating model samples at
(−0.03764, +0.06926) d around To (a property of the resampled/convolved
input, identical in both engines: the MAD keep-set is bitwise identical
between engines) — and **baseline points of distant, unrelated transits
phase-fold onto the same grid**.  In phase order the first deviating point
(transit k = +66, phase −0.037530 d) is immediately followed by the baseline
point of transit **k = +3533** at phase −0.037528 d.  The stride-2 scan stops
there, `tend < 0` fires the mirror fallback, and the window collapses to the
symmetric sliver (−0.03753, +0.03753) d instead of the blob extent
(−0.03764, +0.06926) d.  Same input, same constants, keep-set bitwise
identical — the entire downstream gap is the window:

| quantity (C++ vs in-house model-faithful) | C++ (as reported) | in-house |
|---|---|---|
| window (days), duration | (−0.03753, +0.03753), 0.07506 d | (−0.03764, +0.06926), 0.10690 d |
| nintrans | 6 449 | 9 200 |
| sig(Pri) / sig(Sec) | 54.581 / −36.147 | 49.470 / −39.215 |
| FRed | 11.952 | 14.348 |
| χ²-profile argmin | 24 484 | 25 238 |

The same C++/in-house pair on the **alt** branch of the identical target
(To 1683.640217 basin) comes out within 0.5–8 % (Pri 64.633 vs 64.922,
FRed 27.123 vs 25.064, same argmin) — the degeneracy is configuration-
conditional, consistent with the (P, To)-dependence of evidence A/B.  A
±2 s epoch nudge does not move either engine (below cadence), so this is
pure scan-rule behavior, not epoch provenance.

Full same-input oracle diff (in-house vs C++ vs production, Test A/B/C):
`runs/analysis/relerror_1k_tevmit_20261109/SUMMARY.md` §4.5 +
`runs/test/cpp_oracle_2tce_20261112/cpp_oracle_0000000102161004_p1_med.csv`;
driver [`tests/agent/parity/cpp_oracle_2tce.py`](../../../tests/agent/parity/cpp_oracle_2tce.py); instrumented engine
[`tests/agent/modshift_dbg.cpp`](../../../tests/agent/modshift_dbg.cpp) (diff-clean vs [`code/modshift.cpp`](../../../code/modshift.cpp)).

## Suggested fix

1. Remove the extra `i++` (L214) so the scan examines every sample.
2. Define the in-transit window by the **outermost deviant samples** of the
   blob crossing phase 0 (min/max of `model != baseflux` in that blob) rather
   than by "first base sample seen", so holey model edges do not truncate it.
3. Reconsider the mirror fallback: it asserts left/right symmetry of the
   transit even when the pipeline's own model is asymmetric.

*Reproduction/verification scripts: [`tests/agent/probes/c_gate_sim.py`](../../../tests/agent/probes/c_gate_sim.py) (exact scan
simulation, verified to reproduce the binary's gates 1:1),
[`tests/agent/probes/d_gate_inventory.py`](../../../tests/agent/probes/d_gate_inventory.py) (per-page gate comparison).*
