# TEC Modshift: suspected bug in the secondary-band `+period` clause (`modshift.cpp`)

**Status:** candidate TEC defect per project policy (TEC statistics are the
reference; suspected TEC bugs are reported, not silently replicated).
Quantification evidence for the SME-50 batch is in sections "Evidence A/B"
below and in [`tests/agent/probes/secband_clause_ab_sweep.py`](../../../tests/agent/probes/secband_clause_ab_sweep.py) (A/B replay) and
[`tests/agent/probes/secband_plus_copy_sweep.py`](../../../tests/agent/probes/secband_plus_copy_sweep.py) (batch signature screen).

**Disposition (pending SME):** identical decision class to the reported
`tstart/tend` gate defect
([`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](tec_modshift_gate_bug.md)) — either (i) adopt the C++-actual
clause semantics in the in-house engine for full parity, or (ii) keep the
*intended* three-copy semantics and document the divergence on the affected
rows. In-house currently implements the intended semantics (see
[`inhouse/modshift_page.py`](../../modshift_page.py) L502–L524).

## What the clause does

After the primary (`prilowtime`) and secondary (`seclowtime`) eclipses are
located, the tertiary, positive-peak, `chi2median`-pool and FRed-pool
selections all test "points outside primary AND secondary" with a band of
`widthfac × (tstart, tend)` around each eclipse, each band accompanied by its
`±period` copies. For the **secondary** band, the `+period` clause in all
four places is written as:

```cpp
(data[i+midti].phase < results.seclowtime+widthfac*tstart+period
 || data[i+midti].phase > results.seclowtime+widthfac*tend)+period
//                                                               ^^^^^^^^^^^
```

The closing parenthesis sits **before** `+period` (compare the well-formed
clause one word earlier, `... > results.prilowtime+widthfac*tend+period )`),
so the clause evaluates `(bool || bool) + period` → in C++ a `bool` promotes
to `double`, giving `1 + period` when the inner test is false and
`0 + period` when it is true — **both nonzero, i.e. always true**.  The
`+period` copy of the secondary band is therefore *never* excluded.

Occurrence sites (identical clause, `widthfac` = 4 / 6 / 2 / 2):

| scan            | line   | role                                          |
|-----------------|--------|-----------------------------------------------|
| tertiary search | L789   | `chi2terlow` / `terlowtime` (→ `sigter`)      |
| positive search | L803   | `chiouthigh` / `sechightime` (→ `sigpos`)     |
| chi2median pool | L818   | `chi2med` (→ all `sig*`, `OE`, `TAT`)         |
| FRed pool       | L834   | pool rms (→ `fred`)                           |

**Consequence:** C++ actual behavior excludes the secondary band's *base*
and *−period* copies but permits its *+period* copy; the in-house engine
excludes all three copies (the evident intent).  The two engines diverge
whenever the `+period` copy of the secondary band falls inside the C++
phase frame `[−0.25, 0.75)·P` — i.e. when the secondary eclipse sits near
phase 0 with a wide band (`widthfac·tend ≥ 0.25`) or near phase −0.25 with
a wide band (the copy lands in the top of the frame).

In-house comment status: [`inhouse/modshift_page.py`](../../modshift_page.py) L502–L504 correctly
documents the tautology ("so the secondary contributes only its base and
-period window tests"); the later comment at L512–L518 ("NOT a tautology as
a stale comment once claimed") is in fact the wrong one — all four sites
carry the `...tend)+period` pattern shown above.

## Evidence A — 219777401 p1, med page (mechanism proven)

A/B replay on the chain-published tess arrays at the 6-decimal syscall
constants (`P = 4.608595`, med `To` bin `1933.073342`), both variants
differing **only** in the secondary-band `+period` exclusion
([`tests/agent/probes/secband_clause_probe_219777401.py`](../../../tests/agent/probes/secband_clause_probe_219777401.py),
[`tests/agent/probes/secband_clause_ab_sweep.py`](../../../tests/agent/probes/secband_clause_ab_sweep.py)):

| quantity        | CXX variant (base,−P)   | TEC published         | IH variant (base,±P)  | in-house published    |
|-----------------|-------------------------|-----------------------|-----------------------|-----------------------|
| sec (sigsec)    | 4.8852                  | **4.88557**           | 4.9800                | 4.98341               |
| ter (sigter)    | 4.6450                  | **4.64553**           | 4.7399                | 4.74389               |
| pos (sigpos)    | 4.0444                  | **4.04336**           | 2.1341                | 2.13489               |
| sechightime     | +0.652389               | **+0.652564**         | +0.495940             | +0.496141             |

Both engines' published values are reproduced (≤0.05 % class, the same
residual level as the `427240420` To-plateau replays) by — and only by —
their respective clause semantics.  Geometry check: the secondary is at
−0.235876·P, so the `+period` copy of its 6× band spans
[sec−3d+1, sec+3d+1] ≈ [0.636, 0.892] (frame-truncated at 0.75), which
**contains** the TEC-chosen positive peak at +0.652564 — allowed by C++
actual semantics, excluded by the in-house three-copy mask (which then
selects the next chi2-maximum at +0.4961).

## Evidence B — 137205922 (p1, p2) and 427240420 (med) — signature + A/B

`secband_plus_copy_sweep.py` screens all 27 residual rows: the
TEC-published `terlowtime`/`sechightime` sits inside the `+period` copy of
the in-house secondary band (and the in-house selection differs) on exactly
these page instances:

| tic          | planet | page | features in +P copy |
|--------------|--------|------|---------------------|
| 137205922    | p1     | alt  | pos, ter            |
| 137205922    | p1     | med  | pos                 |
| 137205922    | p2     | alt  | pos                 |
| 137205922    | p2     | med  | pos                 |
| 219777401    | p1     | med  | pos                 |
| 427240420    | p1     | med  | pos                 |

A/B replay of the C++-faithful `DO_SHIFT` (chain-published tess arrays,
6-decimal constants, C++ gate + midti compaction) for the flagged pages —
only the secondary-band copy set differs between variants
([`tests/agent/probes/secband_clause_ab_sweep.py`](../../../tests/agent/probes/secband_clause_ab_sweep.py), output 2026-11-02):

| target              | variant | pri       | sec       | ter        | pos        | verdict                                |
|---------------------|---------|-----------|-----------|------------|------------|----------------------------------------|
| `137205922` p1 med  | CXX     | 401.6943  | 15.0064   | 14.1943    | 11.7748    | vs TEC 401.8445/15.0137/14.2013/11.7772 — **≤0.05 %** |
|                     | IH      | 398.0320  | 15.4313   | 14.6278    | 11.0669    | vs in-house 398.3122/15.4420/14.6378/11.0744 — **≤0.07 %** |
| `137205922` p1 alt  | CXX     | 610.1259  | 11.2317   | 10.9240    | 5.1634     | vs TEC 610.0834/11.1956/10.9259/5.1604 — **≤0.32 %** |
|                     | IH      | 608.9335  | 10.0680   | 9.7603     | 4.3696     | vs in-house 609.2385/9.8896/9.4212/4.2405 — 0.05–3.6 % (CXX clearly closer) |
| `137205922` p2 med  | CXX ≡ IH | 32.6689  | 4.8743    | 0          | 0          | **clause has no effect** (variants identical); TEC 32.706/6.358 — *another* class |
| `137205922` p2 alt  | CXX ≡ IH | 57.4399  | −21.1841  | 0          | 0          | **clause has no effect**; TEC 57.247/−21.505 (0.3 %/1.5 %) — *another* class |
| `427240420` p1 med  | CXX     | 0 (degenerate replay) | | | | CXX sechigh pick **0.64578** (inside the +P copy; TEC 0.68638) vs IH **0.53189** (outside; in-house 0.53224) — selection geometry **consistent**, magnitudes undeterminable in this replay (both variants hit the zero-`tdepth` anchor path) → *inconclusive* |

**Verified carriers: `137205922` p1 (both pages) and `219777401` p1 med.**
On both, the CXX variant matches TEC to ≤0.32 % and the IH three-copy
variant matches the in-house published values to ≤3.6 % — each engine's
published output is reproduced by, and only by, its own clause semantics.
`137205922` p2 is *ruled out* for this class (CXX ≡ IH identical, the p2
diffs sit elsewhere — fit/tie-break class). `427240420` med remains a
signature-level candidate (selection geometry consistent, magnitudes
blocked by a degenerate anchor path in the replay).

**Cell budget (2026-11-02 round):** the residual set is 27 rows / 269 stat
diffs = 24 non-gate rows / 179 cells + 3 gate rows / 90 cells
(`24059530`, `89281405`, `428735978`, 30 cells each — the gate class).  The
A/B replay verifies the clause as the carrier of **17 cells**:
`137205922 p1` alt+med (6 + 6, the row's entire residual) and `219777401 p1`
med (5, its entire residual); a further 7 cells (`427240420 p1` med) carry
the geometry signature but are unsigned by the replay; `137205922 p2` (5
cells) is **ruled out** (CXX ≡ IH).  Adopting the C++-actual clause can
therefore close the rows `137205922 p1` and `219777401 p1` outright
(23 → 25/50 full parity), and (together with the gate re-disposition)
`427240420`; `137205922 p2` stays residual in a different class (fit /
tie-break) per [`inhouse/docs/iterations/sme50_modshift_parity_report.md`](../iterations/sme50_modshift_parity_report.md).

## Why in-house deliberately differs

The clause is a C operator-precedence typo (the `+period` binds to the
boolean, not to the band edge).  The in-house port implements the evident
*intent* (exclude the band and both `±period` copies), which is also the
more well-defined choice; it is flagged in-code
([`inhouse/modshift_page.py`](../../modshift_page.py) L502–L524).  Whether to replicate the C++
actual behavior in order to match the TEC-published statistics on the
affected rows is a disposition call for the SME, per the same policy that
governed the gate defect (see [`inhouse/docs/iterations/decision_inhouse_vs_tec.md`](../iterations/decision_inhouse_vs_tec.md)).

## Suggested fix (upstream, for the TEC team)

In all four sites (L789, L803, L818, L834) move the closing parenthesis
after the `+period`:

```cpp
(data[i+midti].phase < results.seclowtime+widthfac*tstart+period
 || data[i+midti].phase > results.seclowtime+widthfac*tend+period)
```

(If instead the band copies are deliberately redundant in the C++ phase
frame, the clauses could be dropped outright; either way the current form
is not the apparent intent.)
