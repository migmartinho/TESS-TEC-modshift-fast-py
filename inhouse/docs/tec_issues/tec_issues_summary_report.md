# TEC Modshift: the issues that prevent full parity

**Date:** 2026‑11‑02 · **Status:** each issue verified against the production
[`code/modshift.cpp`](../../../code/modshift.cpp) source, with measured TCE examples attached.

**Framing.** TEC statistics are the reference for our port. Where we can show that a
published TEC number is a by‑product of a defect in [`code/modshift.cpp`](../../../code/modshift.cpp), project policy
is to **report it and not replicate it in our engine** (we compute the well‑posed value
on those cells) — [`inhouse/docs/iterations/decision_inhouse_vs_tec.md`](../iterations/decision_inhouse_vs_tec.md). This document consolidates
all four confirmed TEC‑side issues plus one under‑specified interface, in order of
impact (and one candidate, Issue 5, the silent stat‑row void — see below). Each entry gives: the code (line‑cited), what it does vs. what it should do,
1–2 measured examples, and where the reproduction lives.

**Where we stand (official 2026‑11‑02 tally).** 23 of 50 SME sample rows are in full
parity. The 269 remaining stat‑cell differences decompose into: 90 gate‑class cells
(Issue 1), 17 clause‑class cells (Issue 3), 7 stale‑state cells (Issue 4), and the
balance in the under‑specified ordering class discussed under "Not a bug." Issue 2 is a
defect in both engines (we implement its effective behavior deterministically) and
contributes no parity gap.

---

## Issue 1 — the transit‑window scan sees only half the samples and invents the missing half

**In plain terms.** Before any statistic is computed, the code finds the start/end edges
of the primary transit by walking the phase‑sorted array. Two problems:

1. **The walk skips every other sample.** The loop increments `i` twice per pass — once
   in the `for`, once in the body — so only even array indices (0, 2, 4, …) are ever
   examined. Whether an edge sample "exists" to the scan depends on which array slot it
   happens to land in, not on the data.
2. **If the transit is seen on only one side of the midpoint, the other side is
   fabricated.** The code mirrors it (`tstart = −tend`), making the window symmetric by
   construction even when the pipeline's own model is asymmetric — silently, with no flag.

The window then propagates everywhere: the in‑transit point count (`nintrans`, L739),
the noise estimate `depsig = rmsmin/√nintrans` (L863) that scales Pri/Sec/Ter/Pos, and
every "outside the transit" band used to locate the secondary, tertiary, and positive
events (`widthfac × window`, L754, L789, L803, L818, L834).

**The code** ([`code/modshift.cpp`](../../../code/modshift.cpp) L196‑L222):

```cpp
  sw1=0;
  for(i=0;i<ndat;i++)
    {
    if(sw1==0 && data[i].model!=results.baseflux)
      { tstart=data[i].phase; sw1=1; }       // first in-transit sample -> start edge
    if(sw1==1 && data[i].model==results.baseflux)
      { tend=data[i-1].phase; sw1=2; }       // end edge, read from an index never visited
    if(sw2==0 && data[i].phase > 0)
      { tmpint1 = i; sw2=1; }                // anchor (first point past phase 0)
    i++;                                     // <-- second increment: i advances by 2 per pass
    }

  if(tstart>0)  tstart = -1.0*tend;          // "no model before center" -> mirror
  if(tend<0)    tend   = -1.0*tstart;
```

and its downstream consumers (L739‑L740, L863‑L864):

```cpp
    if(data[i+midti].phase > tstart && data[i+midti].phase < tend)
      nintrans++;
  ...
  results.depsig = rmsmin/sqrt(nintrans);    // pri/sec/ter/pos all scale with this
```

**Example 1 — `347538174` (alt page): the "same transit, different numbers" demo.**
The transit's leading edge has three consecutive in‑transit model samples at array
indices 1745, 1746, 1747; only 1746 is even, so the outermost (4 ppm) edge sample is
invisible to the scan and the window is one cadence narrower than the model
(`nintrans` 120 instead of 121). The clincher: **delete exactly one out‑of‑transit
sample 1.5 days away from the transit** (transit region byte‑identical, same P, same
To). Every index after it shifts by one, the parity of the transit region flips, and
the *same transit* publishes Pri **210.3454 → 211.2359** (+0.42 %). A well‑defined
measurement of a transit should not change when the dataset is perturbed far from the
transit. It does, because the window is decided by array position, not by the data.

**Example 2 — `38680052` (both pages): the mirror fires against an asymmetric model.**
The model's own deviant extent is asymmetric, yet the published gate is exactly
antisymmetric — the fingerprint of `tstart = −tend`:

| page | model deviant extent (phase) | C++ gate (published) | nintrans: C++ vs model‑faithful |
|---|---|---|---|
| med | [−0.02557, +0.01826] | ±0.02552 (mirrored) | 4195 vs 3606 |
| alt | [−0.02013, +0.02395] | ±0.02013 (mirrored) | 3307 vs 3625 |

On med, ≈10 min of the + side is counted as "in‑transit" although the pipeline's own
model has no signal there; on alt the window under‑covers the model. All other
internals at the same (P, To) agree to <0.1 % — the entire Pri gap (≈ 11–18 units) is
the window.

**SME‑50 tie‑in — `427240420` (p1):** a C++‑faithful replay under this gate reproduces
the published **Pri 927.0887 / depsig 56.8493 ppm exactly**; the model‑faithful window
(min/max of the deviant extent) gives Pri 953.81. The window is the entire remaining
gap on that row.

**Reproduce:** [`tests/agent/probes/c_gate_sim.py`](../../../tests/agent/probes/c_gate_sim.py) (exact scan simulation; reproduces the
binary's gates 1:1), [`tests/agent/probes/d_gate_inventory.py`](../../../tests/agent/probes/d_gate_inventory.py) (per‑page table: 22 of 30 pages
disagree, 19 by exactly one in‑transit point), [`tests/agent/probes/s1_flux_parity_427240420.py`](../../../tests/agent/probes/s1_flux_parity_427240420.py).
Full detail + suggested fix: [`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](tec_modshift_gate_bug.md).

---

## Issue 2 — TAT: one term of the right‑half noise estimate reads out of bounds (index −1)

**In plain terms.** TAT compares the ingress side of the transit against the egress
side, each with its own noise estimate. The noise estimate scores every trial slide of
the fit. For the *right‑half* of the data the array starts inside the transit, so the
"one point before the transit" boundary comes out as index **−1** — one element before
the array begins. In C that reads the 40 bytes that happen to sit before the global
array (static storage; zero on these builds). So one term of every right‑half slide
score silently becomes "that data point compared against **zero**", where the zero is
a memory‑layout accident, not a number. Small in size (measured ≤ ~0.1 in TAT, inside
the statistic's own quantization noise) but formally undefined behavior, and present on
**every** TCE's right half (30/30 pages) — the one‑sided geometry of the right subset
guarantees the path, no data quirk required.

**The code** ([`code/modshift.cpp`](../../../code/modshift.cpp)):

```cpp
L46   datastruct data[2*N], dataorig[2*N];        // the global array

// boundary scan (L689-L699): "last point before the transit"
if(sw1==0 && data[j].phase > -halfwidth)
  { startti = j-1;  sw1=1; }                      // right subset fires at j=0 -> startti = -1

// per-slide score, in-transit part (L716-L717)
for(j=startti; j<endti; j++)
  tmpsum2 += pow(data[j+i].flux - data[j].model, 2);    // j = -1 -> data[-1].model: out of bounds
```

The left subset begins out‑of‑transit so `startti ≥ 0` there; the right subset
(`0 < phase ≤ 0.5`, L368) begins in‑transit, which forces `startti = −1`.

**Example — `251878904` (med page):** right‑half re‑computation — without the
out‑of‑bounds term: TAT 3.003; including the genuine in‑transit terms: ≈ 2.98; the
C++ as‑run oracle: **3.014** — within 0.03–0.06 of both, consistent with the phantom
term (a ±1‑point boundary change alone moves TAT by ~0.04–0.06). A controlled flux
perturbation of the right in‑transit points makes the C++ binary and our engine
co‑move within 0.08 — no other surface mismatch is visible at batch parity precision.
Note: our in‑house engine implements the *same effective zero deterministically*
(documented `PARITY CRITICAL` block in [`inhouse/modshift_page.py`](../../modshift_page.py)), so this defect
produces no TEC-vs‑in‑house gap on SME‑50 — it is a defect in both and should be fixed
upstream, with a TAT re‑baseline, since published values inherit the term.

**Reproduce:** [`tests/agent/probes/gate_branch_probe.py`](../../../tests/agent/probes/gate_branch_probe.py) (shows `startti = −1` on all 30
pages), [`tests/agent/probes/tat_sminus1_perturb.py`](../../../tests/agent/probes/tat_sminus1_perturb.py). Full detail + suggested fixes:
[`inhouse/docs/tec_issues/tec_tat_oob_bug.md`](tec_tat_oob_bug.md) (status "ready to forward", 2026‑10‑26).

---

## Issue 3 — the `+period` clause: a parenthesis typo that lets the secondary band leak in

**In plain terms.** To find the tertiary event, the brightest (positive) peak, the
median, and FRed, the code must exclude everything inside the primary *and* secondary
eclipse — including the secondary's copies one period earlier and later. Each band is
checked in three copies (base, +1 period, −1 period), and the eight well‑formed
clauses all have the shape `x < A+period || x > B+period`. Only the secondary band's
**+period** clause — at all four sites — has `+period` *outside* the parenthesis:

**The code** ([`code/modshift.cpp`](../../../code/modshift.cpp) L789; identical malformed clause at L803, L818,
L834; shown trimmed to the secondary clauses):

```cpp
...(data[i+midti].phase < results.seclowtime+widthfac*tstart
    || data[i+midti].phase > results.seclowtime+widthfac*tend)                        // base copy  (well formed)
&& (data[i+midti].phase < results.seclowtime+widthfac*tstart+period
    || data[i+midti].phase > results.seclowtime+widthfac*tend)+period                 // +P copy  (MALFORMED)
&& (data[i+midti].phase < results.seclowtime+widthfac*tstart-period
    || data[i+midti].phase > results.seclowtime+widthfac*tend-period)                 // -P copy  (well formed)
...
```

**Why that is always true:** in C a comparison evaluates to 0 or 1, and `+` has higher
precedence than `||`, so the clause as written is `(boolean) + period` — a number
`period` or `period+1` — non‑zero, hence truthy in the surrounding `&&`. The clause
therefore excludes **nothing**: points inside the +1‑period copy of the secondary band
can be picked as the "tertiary" dip or the "positive" peak, and they drag the
median/FRed pools toward them. The primary band's three clauses on the same line are
all well formed, as is the secondary's −period twin — the malformation is
specific to the secondary's +period copy.

**The proof (A/B replay).** We re‑ran the ter/pos/median selections in the same C++
flow two ways — clause left as written, and clause fixed — on the flagged pages. Each
variant reproduces the pipeline that behaves that way, and *only* that one:

| page | clause as written (TEC's behavior) | TEC published (pri/sec/ter/pos) | clause fixed (in‑house's behavior) | in‑house published |
|---|---|---|---|---|
| `137205922` p1, med | 401.6943 / 15.0064 / 14.1943 / 11.7748 | 401.8445 / 15.0137 / 14.2013 / 11.7772 | 398.0320 / 15.4313 / 14.6278 / 11.0669 | 398.3122 / 15.4420 / 14.6378 / 11.0744 |
| `137205922` p1, alt | 610.1259 / 11.2317 / 10.9240 / 5.1634 | 610.0834 / 11.1956 / 10.9259 / 5.1604 | 608.9335 / 10.0680 / 9.7603 / 4.3696 | 609.2385 / 9.8896 / 9.4212 / 4.2405 |
| `219777401` p1, med | 160.6059 / 4.8851 / 4.6444 / 4.0444 | 160.5999 / 4.8856 / 4.6455 / 4.0434 | 160.6044 / 4.9799 / 4.7397 / 2.1343 | 160.6983 / 4.9834 / 4.7439 / 2.1349 |

TEC's published values are reproduced only when the clause stays broken; the in‑house
published values only when the clause is fixed. The two pipelines literally disagree
on the syntax of this one expression. (Ruled out elsewhere: on `137205922` **p2**
the two variants give identical results — that row's residual is not this issue.)

**Suggested fix (one parenthesis, four sites):** move `+period` inside the second
comparison — `… || data[i+midti].phase > results.seclowtime+widthfac*tend+period)`.

**Reproduce:** [`tests/agent/probes/secband_clause_ab_sweep.py`](../../../tests/agent/probes/secband_clause_ab_sweep.py) (the table above),
[`tests/agent/probes/secband_clause_probe_219777401.py`](../../../tests/agent/probes/secband_clause_probe_219777401.py) (single‑row mechanism),
[`tests/agent/probes/secband_plus_copy_sweep.py`](../../../tests/agent/probes/secband_plus_copy_sweep.py) (signature screen across the 27 residual
rows). Full detail: [`inhouse/docs/tec_issues/tec_modshift_secplus_clause_bug.md`](tec_modshift_secplus_clause_bug.md).

---

## Issue 4 — Odd‑Even: "not computed" is stored as whatever the previous run left behind

**In plain terms.** Odd‑Even compares the odd‑numbered transits' depth against the
even‑numbered ones' by re‑running the full fit engine (`DO_SHIFT`) on the odd‑parity
subset and the even‑parity subset. When a subset has *no* in‑transit model points, the
engine exits early — and **that branch writes no results at all, not even zeros**.
`results` is a single global struct shared across runs (L56), so the depth that the
Odd‑Even code then copies ("the odd depth") is still whatever the *previous* run left
there — which, by the order of `main`, is the TAT right‑half run. That stale,
non‑zero value passes the "non‑zero" guard, and a finite Odd‑Even (0.03–20) is
published that superficially reads as "odd and even transits have nearly equal depth"
— when in fact the odd side was never measured.

**The code** ([`code/modshift.cpp`](../../../code/modshift.cpp)):

```cpp
// main() order (L236-L252):  TAT();  ->  OE();  ->  DMM();  ->  DO_SHIFT();
//   so when OE() starts, results.tdepth holds the TAT-right run's depth (L378), untouched.

// DO_SHIFT() — the early exit (L568-L582):
if(j==0)                                  // no in-transit model points
  {
  ... write diagnostic files ...
  return;                                 // <-- leaves every results.* field unchanged
  }
// ... the normal path only reaches this (L667) ...
results.tdepth = data[midti].model - results.baseflux;

// OE() — copies unconditionally (L420-L422):
DO_SHIFT();
results.odddepth    = results.tdepth;     // if the run early-exited: the TAT-right value
results.odddeptherr = results.depsig;

// combine (L461-L462):
if(results.odddepth!=0 && results.evndepth!=0)   // passes: odddepth is stale but non-zero
  results.sigoe = fabs(results.odddepth - results.evndepth)
                  /sqrt(pow(results.odddeptherr,2) + pow(results.evndeptherr,2));
```

**Example — `289451806` (measured with an instrumented build of the production
source; print‑only, no engine changes).** The OE-odd sub‑run's `tdepth` prints as
**−0.000668233511 — bit‑identical** to the immediately preceding TAT‑right depth. A
value carried forward by a missing reset is identical *by construction*; two
independent computations agreeing to 16 decimal places would be a coincidence. The
published finite Odd‑Even on this row (and on `298290403`, `389765689`, `63126950 p3` —
7 cells total) is therefore not an odd/even detection at all. Our engine computes
`Odd‑Even = 0` on these rows — the well‑posed value ("no in‑transit signal in the odd
parity class") — and records the finite TEC numbers as the stale‑state by‑product.
All other statistics on these rows are within ~2 %.

**Where it lives:** instrumented build source [`tests/agent/modshift_dbg.cpp`](../../../tests/agent/modshift_dbg.cpp) (built
binary kept under `/tmp/opencode/dbg/`); measured evidence:
[`inhouse/docs/iterations/sme50_modshift_parity_report.md`](../iterations/sme50_modshift_parity_report.md) §§ 5.3 and 6.2.

---

## Not a bug — the ordering of comparable features (sec/ter/pos) is not specified

The bulk of the remaining residual sits on multi‑dip / EB‑like rows where the two
engines **agree on the feature set** and disagree only on which comparable feature is
labeled secondary vs. tertiary. That is because these slots are *ranks*: the code
walks the chi² curve and keeps the best dip outside the primary (`sec`), then the next
best dip (`ter`), and the brightest peak (`pos`), with strict inequalities that break
exact ties by array order:

```cpp
  if(chi2[i]<chi2outlow) { chi2outlow=chi2[i];  results.seclowtime  = data[i+midti].phase; } // L756
  if(chi2[i]<chi2terlow) { chi2terlow=chi2[i];  results.terlowtime  = data[i+midti].phase; } // L790
  if(chi2[i]>chi2outhigh){ chi2outhigh=chi2[i]; results.sechightime = data[i+midti].phase; } // L804
```

When two candidate features differ by less than the engine‑to‑engine numerical
spread (the two agree on the basin to ~1e‑6 d on the checked rows, but the outlier
keep‑sets, scale iterations, and summation orders differ slightly), the *order* of
their chi² values is decided by last‑digit differences that are pure implementation
noise — different in each engine. Examples: `219777401` — pri/sec/ter/pos identical to
3 significant figures in both engines (172 / 3.87 / 2.53 / 2.99) yet the sec/ter
**phases** disagree by 0.3–0.4 (a label swap); `427240420` — the same comparable pair
swaps slots and `Sec−Ter` flips sign (TEC −1.8 vs in‑house +3.3), while Pri and the
feature set agree. Neither engine is wrong: the order is simply **not specified
anywhere** in either pipeline. This is an SME decision, not a code fix: (a) annotate
such comparable pairs on the page; (b) declare a canonical tie‑break rule (e.g. deeper
first, phase distance from primary as the tie‑break) that both engines would then
follow; or (c) accept and document the swaps — the swapped pairs are mostly below the
FA1 threshold and no verdict‑level statistic (Pri, DMM, feature existence) ever
changes.

**Reproduce:** [`tests/agent/sme50/sme50_residual_rootcause.py`](../../../tests/agent/sme50/sme50_residual_rootcause.py) (per‑row dip‑structure
classification); context: [`inhouse/docs/iterations/sme50_modshift_parity_report.md`](../iterations/sme50_modshift_parity_report.md) § 6.1.

---

## Impact summary (SME‑50 batch)

| class | rows (SME‑50) | cells | status |
|---|---|---|---|
| Issue 1 — gate scan + mirror | `24059530`, `89281405`, `428735978` (3 gate rows) + `427240420` Pri cells | 90 (3 × 30) + part of 427240420's residual | reported; not ported |
| Issue 2 — TAT out‑of‑bounds term | none in SME‑50 (in‑house implements the same effective value) | 0 (affects every TCE's right half) | reported upstream; fix requires TAT re‑baseline |
| Issue 3 — `+period` tautology | `137205922 p1` (12 cells), `219777401 p1` (5 cells) | 17 | reported; not ported |
| Issue 4 — OE stale state | `289451806` (2), `298290403` (2), `389765689` (1), `63126950 p3` (2) | 7 | reported; not ported |
| Not a bug — label ordering | the ~12 multi‑dip rows in SME‑report § 6.1 | the balance of the remaining ~150 non‑gate cells | SME decision requested (tie‑break policy) |

23/50 rows in full parity; 269 stat‑cell differences = 90 gate + 17 clause + 7
stale‑state + the ordering/fit‑level class above. Once the SME rules on the ordering
question, **every residual cell has a name, a code line, a measured cost, and a
disposition**.

## Issue 5 (candidate) — silent stat-row void on flux-triage-PASS TCEs

**Status (2026‑11‑09):** reproduced locally 7/7 (4 runs × 2 flux flavors —
3 rows in the 2026‑11‑09 8‑row reference run: 199688472 p1 [known planet],
199688420 p1, 229799691 p1; the 3 identical voids in the SME‑50 run:
24059530 p1, 89281405 p1, 428735978 p1; and 230086768 p1, closed by the
16‑core 2026‑11‑09 retry: flux‑triage PASS then "Bad modshift return
values" → no row/page), on **both** flux flavors, with the built‑in half‑period retry
also failing. Root cause at the C++ line level not yet pinned; the signature
(only rows with flat/negative/empty parity sub‑samples) matches this defect
class. **Production confirmation (2026‑11‑09):** the TEV/MIT 1k report PDFs
show the same class live — 81 of the 1k rows (107 of 963 reported planets)
carry **no modshift page at all**, 47 of them Tier‑1 with zero catalog flags and
23 of them *known planets* — so production is silently voiding these TCEs too,
and the hole is invisible in the TCE catalog on both sides. Unlike Issues 1–4
this one is about **absence of output**: rows that
pass flux triage enter the stat stage, the C++ stage returns no numbers at
all (`Bad modshift return values`), and [`code/modshift_test.py`](../../../code/modshift_test.py) drops the row
into a `badTic` array that is **printed to stdout only** (L642–643) — no stat
row, no page, no flag, no artifact. In production's tier vocabulary this is
indistinguishable from "clean" (Tier 1, no adverse findings), so the hole is
invisible in the TCE catalog; the in‑house port computes a full, guarded,
internally consistent stat set on the same flux. Filed per report‑first
policy; no in‑house or TEC code changed.

Full detail + suggestions: [`inhouse/docs/tec_issues/tec_silent_statrow_void.md`](tec_silent_statrow_void.md);
adjudication context: `runs/archive/tier1_gate_tecref_20261109/ADJUDICATION_20261109.md`.

## Evidence index

- Per‑issue docs (all in [`inhouse/docs/`](../)): [`tec_modshift_gate_bug.md`](tec_modshift_gate_bug.md),
  [`tec_tat_oob_bug.md`](tec_tat_oob_bug.md), [`tec_modshift_secplus_clause_bug.md`](tec_modshift_secplus_clause_bug.md),
  [`tec_silent_statrow_void.md`](tec_silent_statrow_void.md) (Issue 5, candidate).
- Master context and per‑row attribution: `sme50_modshift_parity_report.md`.
- Reproduction scripts: [`tests/agent/`](../../../tests/agent/) (per section above; [`tests/agent/README.md`](../../../tests/agent/README.md)
  carries the provenance list). The instrumented OE‑stale build source:
  [`tests/agent/modshift_dbg.cpp`](../../../tests/agent/modshift_dbg.cpp).
- Canonical 50‑row numbers: `runs/analysis/tec_chain_sme50_20261029/comparison/`
  (`tec_stats_50.csv`, `inhouse_50_stats.csv`, `sme50_full_comparison.txt`).
