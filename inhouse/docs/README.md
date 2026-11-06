# inhouse/docs — table of contents

> How these connect: **`../README.md`** is the *front door* (what the port is,
> a 3-command quick start, a **when-things-go-wrong** ops/troubleshooting
> section — *classify a failed row before you "fix" it* — and the repo map) →
> **`running_inhouse_pipeline.md`** is the *authoritative how-to / manual* →
> **this file** is the *index of the docs below*. This index does not
> re-explain how to run anything.

**Layout**

- Top level — how to run the pipelines + stable references:
  - `running_tec_pipeline.md` — how to run the TEC (ground-truth) pipeline:
    inputs, steps, outputs (modshift stage in particular)
  - `running_inhouse_pipeline.md` — how to run the **in-house** modshift
    pipeline end to end (inputs, run, outputs, official-batch conventions)
  - `inhouse_page_wrapper.md` — detailed CLI reference for the in-house
    wrapper (`inhouse/inhouse_page_wrapper.py`), paired with the reference
    TEC chain wrapper (`code/tec_chain_wrapper.py`)
  - `modshift_page.md` — panel-by-panel spec of the modshift pages our code
    produces (the plots, the 15-statistics table, binning, the OOT/parity notes)
  - `stat_tests.md` — reference definitions of the 15 modshift statistics
   - `configuration.md` — the **tunable parameters**: the `inhouse/config.yaml`
     knob set, `--config` override semantics, `(parity)` markers, and "every run
     ships its resolved config"
- `tec_issues/` — about the **TEC pipeline's issues** (ground-truth code;
  not the subject of our iterations): the confirmed-defect reports (gate
  mirror, TAT out-of-bounds term, `+period` clause), the consolidated SME
  handoff report, and the TEC pipeline issues catalogue
- `iterations/` — our engine's worklog: the SME-50 parity report, the
  **production readiness plan** (benchmark design, acceptance gates,
  phase sequencing through shadow run), per-TCE case studies, decision
  records (e.g. the open **SME decision briefs** such as
  `sme_decision_lopsided_transit_window.md`), the evidence trail, and
  speed analyses

All paths cited in the docs are relative to the repository root.
