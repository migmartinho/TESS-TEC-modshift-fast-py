# SME decision needed: transit-window on lopsided transits

**Date:** 2026-11-03 · **Status:** open (pending SME decision)
**Related:** [`decision_inhouse_vs_tec.md`](decision_inhouse_vs_tec.md), [`sme50_modshift_parity_report.md`](sme50_modshift_parity_report.md)
**Blocked:** nothing in-house has been changed — this is a policy call on
which window to adopt before any code moves.

## The issue (one sentence)

On **lopsided** transits (one limb longer than the other — a real property of the
folded data, not floating‑point noise) the two pipelines disagree about where the
egress edge is, and because the in‑transit **point count** is the denominator of
the depth‑noise and of almost every significance number, that single edge
difference shows up as a systematic offset in Pri, Sec, TAT and FRed on the
affected transits.

## What TEC does

- **Default** — reports the dip's own ingress→egress extent (`tstart` = first
  point off baseline, `tend` = last off-baseline point before it returns to
  baseline; `modshift.cpp` L196-208). No mirroring — same intent as our port.
- **Fallback, only when that extent falls entirely on one side of the epoch**
  (no data straddling the midpoint; L219-222) — re-centres the window on the
  epoch and assumes symmetry (`tstart>0` → mirror the start; `tend<0` → mirror
  the end). The window then comes out **wider than the actual dip**.
- **Second fallback** (< 2 off-baseline points; L224-227) — a fixed width of
  `±0.0208333 d` (≈ one cadence).

## What our port does

Takes the **min/max of the off-baseline points** — the dip's measured extent as
it is (lopsided), no re-centring. Where we diverge from TEC: (1) we do not apply
the one-sided re-centre fallback; (2) we take min/max rather than TEC's forward
scan, which stops at the first baseline return.

## Decision

- **(A) Match TEC** — our page reproduces TEC exactly; closes the open
  Sec/Ter/Pos + depsig red items at their root.
- **(B) Keep ours** — arguably more physical, but stays offset from TEC on the
  lopsided transits.

## Note

On a normal transit that straddles the epoch, TEC and our port **agree** (both
report the dip's extent). The divergence is limited to transits that fold
**one-sided** relative to the epoch, where TEC's re-centre fallback widens the
window and can count baseline beyond the real egress as in-transit — slightly
**overstating significance** for exactly those transits. So this is *"intended
behaviour or known limitation?"* My lean is **(A)** by default (fidelity), then
**(B) + a written note** if that fallback is accepted.

**Need from the SMEs:** (A) or (B)?

