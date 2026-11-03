# inhouse/docs — documentation index

**Layout**

- Top level — how to run the pipelines + stable references:
  - `running_tec_pipeline.md` — how to run the TEC (ground-truth) pipeline:
    inputs, steps, outputs (modshift stage in particular)
  - `tec_page_wrapper.md` — how to run the **in-house** modshift-page wrapper
    (`inhouse/tec_page_wrapper.py`) and compare it head-to-head against the
    reference TEC chain wrapper (`code/tec_chain_wrapper.py`)
  - `modshift_page.md` — panel-by-panel spec of the modshift pages our code
    produces
  - `stat_tests.md` — reference definitions of the 15 modshift statistics
- `iterations/` — worklog artifacts from the parity / defect work: per-TCE
  case studies, the SME-50 parity report, the confirmed TEC defect reports
  (gate, TAT out-of-bounds, `+period` clause), the consolidated issues report
  for the SME handoff, decision records, the evidence trail, and speed
  analyses

All paths cited in the docs are relative to the repository root.
