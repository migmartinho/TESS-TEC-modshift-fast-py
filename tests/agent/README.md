# tests/agent/

Per project convention (AGENTS.md): **test scripts and agent working scripts
live here**, so nothing important is lost in volatile `/tmp`.

## Committed test suite

- `test_engine_parity.py` — the in-house model-shift engine parity suite
  (5 tests; ground truth = the TEC C++ `code/modshift.cpp`, compiled and run
  live for `test_dmm_matches_cxx_live`). Moved from `tests/` on 2026-10-26
  when the code split separated the in-house pipeline into `inhouse/`.
- `s1_flux_parity_427240420.py` — the `427240420` flag-ship bisection
  (2026-11-02): drives the in-house `_center_and_geometry` + `_do_shift` on
  (A) in-house flux+model and (B) TEC's published tess arrays at the `{:.6f}`
  syscall constants, plus a C++-faithful replay of `modshift.cpp` main+DO_SHIFT
  (stride-2 gate + mirror) proving the in-house residual sits entirely in the
  reported gate class. Reproduces the published 927.0887 / 56.8493 ppm
  exactly. Provenance for the SME report §6.1 "RESOLVED" finding.
- `secband_clause_probe_219777401.py` — single-row proof (2026-11-02) that
  the C++ secondary-band `+period` clause tautology
  (`(<A+P || >B)+period`, always truthy — `+period` binds to the boolean)
  carries the `219777401` med residual: C++ semantics (base + −P copies
  only) replay reproduces the TEC-published sec/ter/pos to ≤0.05 %;
  in-house three-copy semantics reproduces the in-house values. Provenance
  for `inhouse/docs/iterations/tec_modshift_secplus_clause_bug.md` Evidence A.
- `secband_clause_ab_sweep.py` — A/B replay of the C++-faithful DO_SHIFT
  across the clause-flagged pages (`219777401 p1`, `137205922 p1/p2`,
  `427240420 med`), variants differing only in the secondary-band copy set.
  Verified carriers: `137205922 p1` (both pages) and `219777401 p1` med
  (17 of the 179 non-gate residual cells); `137205922 p2` ruled out (CXX ≡
  IH); `427240420 med` inconclusive (degenerate anchor path in replay).
  Evidence B of the same report.
- `secband_plus_copy_sweep.py` — batch screen: for every residual row/page,
  tests whether the TEC-published `ter`/`pos` phase sits inside the `+P`
  copy of the in-house secondary band (the region excluded only by the
  in-house three-copy semantics). Produces the §6.5 flagged-page table.

## Salvaged TEC-reference build scripts (from `/tmp/opencode`, 2026-10-26)

These are the **exact scripts that produced the TEC reference batches** that
the comparison docs cite. They are preserved verbatim (paths frozen at run
time — `/tmp/opencode/...`, absolute repo paths — do not "fix" them; they are
evidence, not live tooling).

| file | original location | purpose | produced |
|---|---|---|---|
| `tec_ref_00810_build_inputs.py` | `/tmp/opencode/tecbatch6/build_inputs.py` | Build the TEC-chain inputs (seeds h5, vet file, `tec_used_params` with `singlesector=True`, sector 69, `resamp=1`, flux under `spocvet/run_s1s69b/S69/`) for the 6 S1‑69 TCEs on the 00810 products — bit‑identical flux to the in‑house runs (same `dvt_fluxes.make_fluxes` call) | the TEC chain runs inside `runs/archive/tec_chain_15tce_2026-10-23/` (S1‑69 rows) |
| `tec_ref_modshift_local.py` | `/tmp/opencode/tecbatch6/S1-69/modshift_local.py` | Local copy of the TEC `modshift_test.py` driver used to launch the pgmcmc fit + C++ `modshift` for those inputs (3 documented local patches: spocvet path, binary path, numpy≥2 0‑d guard) | the `tess_trpzdfit_*` + `spoc_modshift_row_*.txt` artifacts |
| `tec_ref_1023_assemble.py` | `/tmp/opencode/build_tec_chain_1023.py` | Assemble `runs/tec_chain_15tce_2026-10-23/` (pair TEC rows with IH16/IH23/IH25) | the comparison rows in `summary.json` |
| `tec_ref_1023_finalize.py` | `/tmp/opencode/finalize_tec_chain_1023.py` | Final layout of the 10‑23 reference folder + one‑to‑one comparison writeup | `runs/tec_chain_15tce_2026-10-23/` incl. `COMPARISON_vs_inhouse_2026-10-23.md` |

**Policy note (2026-10-26, user decision):** TEC reference values must come
from **running the TEC pipeline as‑is** (the production chain, e.g. via
`code/tec_chain_wrapper.py`), not from hand‑built staging like the scripts
above. These scripts therefore stand as **historical evidence** of how the
10‑16/10‑25 reference batches were actually produced — and as the reference
for what a faithful staging of federated products looks like (single‑sector
job, `resamp=1`, `dvnum` dummies, flux under `S69/`) when the chain wrapper
itself is validated.

Related history (unchanged, in `runs/archive/`):
- `runs/archive/tecref_10-16-2026/` — anchor head‑to‑head (C++ vs in‑house, same
  conditioning + model), incl. the "Local sky caveat" (full chain with
  skyline vetted the anchor out).
- `runs/archive/tec_chain_15tce_2026-10-16/` — the 10‑16 chain batch (TEC reference
  for 9 TCEs) — its staging script (`chainrun.py`) is **lost** (was in
  `/tmp/opencode`); the 10‑23 README records what it did.
- `runs/archive/tec_chain_15tce_2026-10-23/` — failed `tec_chain_wrapper.py` 10‑23
  attempt (15/15 product‑resolution misses) + the 00810 chain reference.
