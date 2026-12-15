# The modshift statistical tests (Pri, Sec, …, TAT)

Reference definitions for the 15 numbers on the TESS SPOC modshift summary
page, as implemented by the TEC C++ engine
([`code/modshift.cpp`](../../code/modshift.cpp), line references below) and mirrored by the in-house
port ([`inhouse/modshift_page.py`](../modshift_page.py)). The TEC output is the ground truth.

## Common machinery

All statistics are built from the **model-shift search** (DO_SHIFT): for each
candidate shift of the flux curve relative to the trapezoid model, the total
χ² is computed — in-transit points as `flux−model`, out-of-transit points as
`flux−baseflux` (out-of-transit assumed flat; `modshift.cpp` L702-726). Let

- `tdepth` = model depth at the epoch (mid-transit) phase — the model value
  of the data point closest to phase 0 (`L551-560`, `L667`);
 - `nintrans` = number of in‑transit points, i.e. the points whose phase lies
   in the transit window `(tstart, tend)` (`L729-741`); the window itself is
   set by the deviation‑blob scan at `L193-228` — see
   [`inhouse/docs/tec_issues/tec_modshift_gate_bug.md`](tec_issues/tec_modshift_gate_bug.md) for the identified defect in that
   scan (index‑parity stride + first‑base stop + mirror) and the fact that
   the in‑house engine instead uses the model‑faithful window (outermost
   deviant extent of the blob crossing phase 0);
- `rmsmin` = best (minimum) rms of the shift search (`L703-726`);
- `depsig = rmsmin/√nintrans` — per-point noise level (`L863`);
- `χ²inlow` = χ² minimum inside the primary band (the primary transit;
  `L752-770`); `χ²outlow` = χ² minimum outside the primary band (secondary
  candidate); `χ²terlow` = χ² minimum outside primary+secondary;
  `χ²outhigh` = largest χ² maximum outside primary+secondary (positive peak;
  `L783-809`); `χ²med` = median of the out-of-transit χ² (`L811-825`);
- the **convolved depth** curve (page row 2):
  `conv = tdepth·(χ²−χ²med)/(χ²inlow−χ²med)` (`L893`) — it dips to
  `−tdepth` at the primary and to `−tdepth·depfac…` at the other dips, and
  rises above zero at the positive peak.

Significances are feature-depths divided by `depsig` (`L857-873`):

| Page label | TEC field | Definition (C++) | What it measures |
|---|---|---|---|
| **Pri** | `sigpri` | `−tdepth·(χ²inlow−χ²med)/(χ²inlow−χ²med)/depsig` = `tdepth/depsig` (`L864`) | primary-transit depth significance (depth in noise units) |
| **Sec** | `sigsec` | `−tdepth·(χ²outlow−χ²med)/(χ²inlow−χ²med)/depsig` (`L865`) | secondary-eclipse significance (dip at phase ≈ 0.5) |
| **Ter** | `sigter` | `−tdepth·(χ²terlow−χ²med)/(χ²inlow−χ²med)/depsig` (`L866`) | tertiary-eclipse significance (third dip feature) |
| **Pos** | `sigpos` | `−tdepth·((2χ²med−χ²outhigh)−χ²med)/(χ²inlow−χ²med)/depsig` (`L867`) | largest positive-peak (flux bump) significance |
| **FA1** | `sigfa1` | `√2·INVERFC(T14/(P·20000))` (`L846`) | fixed false-alarm threshold, "assume 20,000 transits" trials |
| **FA2** | `sigfa2` | `√2·INVERFC(T14/P)` (`L847`) | fixed false-alarm threshold, single-transit trials |
| **FRed** | `fred` | `√nintrans·STDEV(oot)/rmsmin` (`L843`) | ratio of Gaussian (white) to systematic noise out of transit |
| **Pri−Ter** | — | `sigpri−sigter` | primary vs tertiary magnitude (page threshold check vs FA2) |
| **Pri−Pos** | — | `sigpri−sigpos` | primary vs positive-peak magnitude |
| **Sec−Ter** | — | `sigsec−sigter` | secondary vs tertiary |
| **Sec−Pos** | — | `sigsec−sigpos` | secondary vs positive-peak |
| **Odd-Evn** | `sigoe` | `|odddepth−evndepth|/√(odderr²+evnerr²)` (`L461-462`) | odd- vs even-transit depth asymmetry (individual-event depths in `L420-455`) |
| **DMM** | `depthmedmeanrat` | `MEAN/MEDIAN` of the per-transit depth measurements — each transit is individually model-scale-fitted within a ±1.5·T14 window (`DMM()`, `L269-327`) | depth consistency: 1 = consistent population; ≠1 = depth trend or outliers |
| **Shape** | `shape` | `MAX(conv)/(MAX(conv)−MIN(conv))` over the convolved-depth curve (`L255`) | asymmetry of the convolved feature curve about 0 (0.5 = balanced negative/positive) |
| **TAT** | `siglr` | `|leftdepth−rightdepth|/√(lefterr²+righterr²)` (`L387`) | ingress-side vs egress-side (left/right) depth asymmetry of the primary — the transit asymmetry test |

Notes:

- The six "difference" statistics (Pri−Ter, Pri−Pos, Sec−Ter, Sec−Pos) and
  the FA1/FA2 lines are *decision aids* on the page: a feature (or its
  difference from a reference feature) that clears the appropriate false‑alarm
  threshold is highlighted (TEC colors labels red/green against FA1/FA2,
  `L984-1006`).
- **Degenerate difference cells.** When a partner event was *not found at
  all* (no out‑of‑band candidate point), its chi2 sentinel is zero‑filled
  against the median (`L849-855`) so `SIG = 0` (not a measured zero — the
  port marks it `0†`). The difference is then `other − 0` (or `0 − other`),
  i.e. **the cell equals the surviving term** and its red flag only restates
  that the found term clears FA2 — it is not a comparison between real
  features (e.g. `Sec−Ter = Sec−Pos = SIG(sec)` when Ter & Pos are absent).
  On the inhouse page such a cell carries an asterisk on its value
  (`Sec−Ter → 2.32*`), defined in the legend as
  `* = computed with a † (not-run) partner` (display-only; TEC marks
  neither).  See [`inhouse/docs/modshift_page.md`](modshift_page.md) §6.1 for the worked
  reference case.
- **Pri is sensitive to the epoch**: `tdepth` samples the model at the data
  point *closest to phase 0* (`L551-560`); if that nearest point is an
  out-of-transit point (possible when the epoch is slightly off, or under a
  halved folding), `tdepth = 0` and Pri reports 0 (`L870` zeroes |Pri| < 1e‑2).
  The in-house engine mirrors this exactly ([`modshift_page.py`](../modshift_page.py) L252-270), so
  both engines must be compared at the chain's actual (period, epoch), i.e.
  the trapezoid-center epoch of the page's own file.
- DMM, Odd-Evn, and TAT (per-event / left-right depths) are computed on
  **individual events** in the time domain (not the folded phase space), so
  they do not inherit the folded-plateau sensitivity of Pri/Sec/Ter/Pos.
