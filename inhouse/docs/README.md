# Table of Contents

**Layout**

- Top level — how to run the pipelines + stable references:
  - [`running_tec_pipeline.md`](running_tec_pipeline.md) — how to run the TEC (ground-truth) pipeline:
    inputs, steps, outputs (modshift stage in particular)
  - [`running_inhouse_pipeline.md`](running_inhouse_pipeline.md) — how to run the **in-house** modshift
    pipeline end to end (inputs, run, outputs, official-batch conventions)
  - [`inhouse_page_wrapper.md`](inhouse_page_wrapper.md) — detailed CLI reference for the in-house
    wrapper ([`inhouse/inhouse_page_wrapper.py`](../inhouse_page_wrapper.py)), paired with the reference
    TEC chain wrapper ([`code/tec_chain_wrapper.py`](../../code/tec_chain_wrapper.py))
  - [`modshift_page.md`](modshift_page.md) — panel-by-panel spec of the modshift pages our code
    produces (the plots, the 15-statistics table, binning, the OOT/parity notes)
  - [`stat_tests.md`](stat_tests.md) — reference definitions of the 15 modshift statistics
   - [`configuration.md`](configuration.md) — the **tunable parameters**: the [`inhouse/config.yaml`](../config.yaml)
     knob set, `--config` override semantics, `(parity)` markers, and "every run
     ships its resolved config"
- [`tec_issues/`](tec_issues/) — about the **TEC pipeline's issues** (ground-truth code;
  not the subject of our iterations): the confirmed-defect reports (gate
  mirror, TAT out-of-bounds term, `+period` clause), the consolidated SME
  handoff report, and the TEC pipeline issues catalogue
- [`iterations/`](iterations/) — our engine's worklog: the SME-50 parity report, the
  **production readiness plan** (benchmark design, acceptance gates,
  phase sequencing through shadow run), per-TCE case studies, decision
  records (e.g. the open **SME decision briefs** such as
  `sme_decision_lopsided_transit_window.md`), the evidence trail, and
  speed analyses

All paths cited in the docs are relative to the repository root.
