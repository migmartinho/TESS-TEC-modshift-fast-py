# Configuration — tunable parameters ([`inhouse/config.yaml`](../config.yaml))

One job per file (see the TOC, [`README.md`](README.md)): **this is the
reference for the engine's tunable parameters.** Related: the page/stat spec
this config drives is [`modshift_page.md`](modshift_page.md); the run manual
(and the `--config` flag) is [`running_inhouse_pipeline.md`](running_inhouse_pipeline.md)
§3; the design decision record is
[`iterations/decision_inhouse_vs_tec.md`](iterations/decision_inhouse_vs_tec.md).

Every decision the in-house engine makes that is **not** forced by the input
data — the statistical-test thresholds, the window parameters, the
detrending/conditioning arguments, the trapezoid-fit settings and the
fallback-model / page-rendering settings — is **explicit** in one documented
file and nowhere else as a hidden literal:

- **[`inhouse/config.yaml`](../config.yaml)** — the user-visible knob set, one commented
  section per stage (processing order):

  | section | what it controls |
  |---|---|
  | `conditioning` | the smoothn/edge detection of the `alt` flux (cadPerHr, resamp, medfilt scale, gap/edge windows, `fixEdge`, the 15 h search-duration cap, …) |
  | `median_conditioning` | the DV-median-emulated `med` flux on the `--lc` path (window, outlier σ, transit protection) |
  | `stats` | the DO_SHIFT engine: the outlier-rejection window, the no-signal gate, the pri/sec/ter/pos scan bands, the χ²med/FRed pool, **FA1/FA2 trial counts**, DMM window, **red-flag thresholds** (dmm, shape), binning |
  | `fit` | the TEC trapezoid minimiser: random starts, **RNG seed (parity)**, subsampling, fit region, OOT cut, seeds/bounds, Nelder–Mead tolerances |
  | `model` | fallback models (limb-darkened fit: window, points, ranges, starts; analytic trapezoid ingress) |
  | `page` | rendering (bins/transit, figsize, dpi) |

- **Semantics.** The driver ([`modshift_tess.py`](../modshift_tess.py)) loads the bundled
  [`inhouse/config.yaml`](../config.yaml) by default; `--config OTHER.yaml` points it at an
  override file (any **subset** of the keys — absent keys fall back). The
  values in the bundled file are **identical** to the engine's built-in
  defaults (`inhouse/config.py: DEFAULTS`), so the default behaviour is
  exactly the parity-verified one. Unknown keys and type errors are hard
  errors (a silently-ignored typo would corrupt a parity run).
- **Parity marker.** Knobs that mirror the TEC chain's own constants are
  commented `(parity)` (e.g. `fit.rng_seed: 20261026`, the FA trial counts,
  the scan band factors). Changing them moves the in-house result **away**
  from the TEC chain by design — use them only for sensitivity studies.
- **Shared with the outputs.** Every run **ships its effective config**:
  - `<page-stem>.config.yaml` is written next to the page PDFs — the
    fully-resolved values plus a provenance block (source file, git commit,
    target, timestamp, override count);
  - `run.config.yaml` is written at the **run-directory top level** (next to
    `summary.json`) — the whole run's resolved config for the batch, with a
    `_meta` provenance block that also carries the **CLI invocation** under
    `_meta.inputs` (nproc, mode, local_only, retries, timeout_s, csv, workdir,
    cache-dir, extra dirs — the same dict as `summary.json`'s `run.inputs`);
    `summary.json` also carries a run-level
    `run` block (start/end, duration, tally, inputs, config source, git);
  - each `<page>.stats.json` carries the resolved config under its
    `config` key and the source under `config_source`, so page,
    statistics and knobs travel together into handoff;
  - the batch wrapper (`inhouse_page_wrapper.py --config …`) forwards a
    config file to every job and records it in the job summary; the
    stats-CSV flag rules read each page's own `flag_dmm_max` /
    `flag_shape_max` when embedded (parity defaults otherwise).
- **Verification.** [`tests/agent/testing/test_config_parity.py`](../../tests/agent/testing/test_config_parity.py): the bundled file
  validates and equals the engine defaults; bad keys/types are rejected;
  partial overrides merge; **cfg=None vs bundled config give identical
  statistics** on a synthetic light curve; and liveness — a threshold
  override flips the red flag without moving any statistic, and a
  window override moves them (the engine provably reads the file).

## Example — override a single knob for a sensitivity run

Everything not named below stays at the engine's (parity) default:

```bash
cat > /tmp/myrun.yaml <<YAML
stats:
  flag_dmm_max: 0.5
YAML
.venv/bin/python inhouse/modshift_tess.py --dvt DVT --dvxml XML --tic TIC \
  --planet 1 --config /tmp/myrun.yaml -o /tmp/out/alt.pdf
# -> /tmp/out/alt.pdf + alt_med.pdf + *.stats.json + alt.config.yaml
```

## Where else it appears
- **Engine defaults (source of truth for parity):** [`inhouse/config.py`](../config.py) (`DEFAULTS`).
- **Bundled file:** [`inhouse/config.yaml`](../config.yaml) (what `--config` overrides; every run
  copies its *resolved* result to `<page-stem>.config.yaml`).
- **How to run / `--config` flag:** [`running_inhouse_pipeline.md`](running_inhouse_pipeline.md) §3.
- **The page/statistics the knobs drive:** [`modshift_page.md`](modshift_page.md).
