"""config.py -- tunable-parameter configuration for the in-house pipeline.

Single source of truth for every user-visible knob: the statistical-test
thresholds, the window parameters, the detrending/conditioning arguments and
the model/fit settings that the in-house modshift engine applies.

Design rules
------------
* :data:`DEFAULTS` carries the EXACT values the engine has always used
  (the parity-verified behaviour).  Every engine function reads its
  parameters from the resolved config with these literals as fallback, so
  code paths that are never given a config are bit-identical to before.
* :func:`load_config` validates a YAML file (unknown keys and type
  errors are hard errors -- a silently-ignored typo would corrupt a
  parity run) and returns a FULLY RESOLVED dict (every key present,
  defaults filled in), so callers may index freely.
* :func:`snapshot_config` writes the resolved config (plus provenance
  metadata) as YAML next to a run's outputs, so the exact settings that
  produced a page travel with the page.

Usage
-----
    from config import load_config, snapshot_config
    cfg = load_config("inhouse/config.yaml")          # or None -> DEFAULTS
    st, fitcfg = cfg["stats"], cfg["fit"]
    ...
    snapshot_config(cfg, "out/config.yaml", meta={...})
"""
from __future__ import annotations

import copy
import os
from typing import Any

import yaml

__all__ = [
    "DEFAULTS", "ConfigError", "load_config", "snapshot_config",
    "section", "overrides_count",
]


class ConfigError(ValueError):
    """A configuration file failed validation (bad key, type, or value)."""


# ============================================================================
#  Defaults -- the parity-verified values (do not change without re-paring)
# ============================================================================
DEFAULTS: dict[str, Any] = {
    # Flux conditioning (dvt_fluxes.make_fluxes / tec_detrend.detrend_with_smoothn_edgefix)
    "conditioning": {
        "cad_per_hour": 6,             # sesmes cadence/hour (TESS 2-min SPOC)
        "resamp": None,                # dvts resample factor; None = auto ~10-min grid
        "median_filter_scale": 10,     # initial medfilt window = durat * this
        "gap_threshold_cadences": 5,   # cadence gaps bigger than this split the smooth
        "edge_examine_window_cadences": 8,
        "edge_outlier_sigma": 6.0,     # positive-outlier trigger for edge correction
        "edge_min_cadences": 50,       # min cadences in a block for edge detection
        "fix_edge": True,              # apply bad-edge correction
        "smoothing_circular_shift": 20,  # filterCircularShift (smthparm scaling)
        "edge_resmooth_divisor": 100.0,  # edge re-smooth uses smthparm / this
        "max_search_duration_hours": 15.0,  # cap on max(pulsedur, fitdur) window
    },

    # DV-median-filter flux emulation (driver --lc path, _median_condition)
    "median_conditioning": {
        "window_half_points": 2,           # local median over this many points each side
        "outlier_sigma": 4.0,              # replace points > this * local MAD
        "width_phase_dur_factor": 1.5,     # transit width in phase = this * (T14 / P)
        "protect_width_factor": 2.5,       # protect |phase| < this * width (near 0 and 0.5)
    },

    # Model-shift statistics engine (modshift_page)
    "stats": {
        "outlier_rejection_window_days": 0.02043981,  # DO_SHIFT MAD-reject neighbourhood (C++ L602)
        "flat_model_gate": 1.0e-10,        # in-transit model floor ("no signal" gate)
        "fallback_half_duration_days": 0.0208333,  # geometry fallback half-duration (= 30 min)
        "scan_pri_sec_width_fac": 4.0,     # primary/secondary search band (x transit width)
        "scan_tertiary_width_fac": 4.0,    # tertiary: outside x-width bands of pri & sec
        "scan_positive_width_fac": 6.0,    # positive peak: outside x-width bands
        "pool_width_fac_start": 2.0,       # chi2med/FRed pool band start (x transit width)
        "pool_width_fac_step": 0.01,       # per-pass shrink step if pool too small
        "pool_min_data_fraction": 0.1,     # pool must hold >= this fraction of points
        "fa1_trials": 20000,               # false-alarm trials underlying FA1
        "fa2_trials": 1,                   # false-alarm trials underlying FA2
        "dmm_width_dur_fac": 1.5,          # DMM per-event window = this x transit width
        "dmm_min_in_transit_points": 2,    # per-event in-transit points required to count
        "flag_dmm_max": 1.5,               # DMM red-flag threshold (dmm > this flags)
        "flag_shape_max": 0.3,             # Shape red-flag threshold (shape > this flags)
        "bin_min_width_phase": 1.0e-4,     # floor on the binned-curve bin width (period units)
    },

    # Trapezoid model fit (modshift_page.trpz_fit, the TEC minimiser port)
    "fit": {
        "n_random_starts": 6,              # multi-start Nelder-Mead (chain: 6)
        "rng_seed": 20261026,              # determinism seed (chain re-seeds with this)
        "cadence_subsample": 15,           # per-cadence subsamples inside transit
        "fit_region_dur_fac": 4.0,         # fit region = this x transit width (phase)
        "subsample_window_dur_fac": 1.5,   # points within this x width get subsampled
        "oot_exclude_phase": 0.25,         # |phase| beyond this (cycles) is excluded
        "littleT_seed_frac": 0.3,          # littleT seed = this x BigT seed
        "depth_seed_fallback_frac": 0.002, # depth seed when the dip is immeasurable
        "depth_dip_half_width_dur_fac": 0.5,  # dip window |phase| < this x T14/P (cycles)
        "depth_oot_band_phase": [0.1, 0.25],  # OOT band (|phase| cycles) for the dip estimate
        "min_points": 20,                  # minimum (time, flux) points to attempt
        "period_bound_days": 0.1,          # fixed period +/- this (days)
        "epoch_bound_dur_fac": 1.0,        # To bounds = seed +/- this x duration
        "depth_bound_max_seed_fac": 10.0,  # depth bounds = 0 .. this x seed (ratio)
        "bigT_bound_min_dur_fac": 0.1,     # BigT bounds = this x seed .. (below)
        "bigT_bound_max_dur_fac": 3.0,
        "minimizer_xtol": 1.0e-5,
        "minimizer_ftol": 1.0e-5,
        "minimizer_maxiter": 2000,
        "minimizer_maxfev": 2000,
    },

    # Fallback models (SPOC/TLS limb-darkened fit + analytic trapezoid)
    "model": {
        "limb_u_default": [0.5, 0.35],    # limb-darkening when the DV XML gives none
        "limb_law_default": "quadratic",
        "fit_window_half_dur_fac": 3.0,   # (b, rp) fit near the primary: this x half-width
        "fit_window_half_dur_fac_wide": 6.0,  # wider retry window
        "fit_min_points": 8,              # minimum points in the (b, rp) window
        "b_range": [0.02, 1.6],
        "rp_range": [0.01, 0.12],
        "starts_b_rp": [                  # (b, rp) multi-start points for the fit
            [0.20, 0.030], [0.35, 0.040], [0.50, 0.045], [0.70, 0.050], [0.85, 0.055],
        ],
        "fit_xtol": 5.0e-4,
        "fit_fatol": 1.0e-9,
        "fit_maxiter": 250,
        "trapezoid_ingress_frac": 0.3,    # littleT/BigT of the analytic trapezoid
    },

    # Page rendering (modshift_page.make_modshift_page)
    "page": {
        "bins_per_transit": 10,          # binned-curve resolution per transit width
        "figsize": [8.5, 13.8],          # inches
        "dpi": 150,
    },
}


# ============================================================================
#  Validation
# ============================================================================
def _is_num(v: Any) -> bool:
    """True for int/float (not bool)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _num_list(v: Any) -> bool:
    """True for a non-empty list of numbers."""
    return isinstance(v, (list, tuple)) and bool(v) and all(_is_num(x) for x in v)


def _num_matrix(v: Any) -> bool:
    """True for a non-empty list of non-empty number lists (uniform row width)."""
    if not isinstance(v, (list, tuple)) or not v:
        return False
    rows = v
    if _num_list(v):                      # flat matrix = list of numbers
        return True
    if not all(isinstance(r, (list, tuple)) for r in rows):
        return False
    widths = {len(r) for r in rows}
    return len(widths) == 1 and all(all(_is_num(x) for x in r) for r in rows)


def _validate(node: Any, default: Any, prefix: str, where: str) -> None:
    """Recursively check `node` against the shape of `default`."""
    path = prefix if prefix else where
    if isinstance(default, dict):
        if not isinstance(node, dict):
            raise ConfigError("%s: expected a mapping, got %s" % (path, type(node).__name__))
        for key, val in node.items():
            if key not in default:
                raise ConfigError("%s.%s: unknown key (allowed: %s)"
                                  % (path, key, ", ".join(sorted(default))))
            _validate(val, default[key], "%s.%s" % (prefix, key), where)
        return
    if default is None:
        # "optional" key (e.g. conditioning.resamp): null or a number
        if node is None or _is_num(node):
            return
        raise ConfigError("%s: expected null or a number, got %r" % (path, node))
    if node is None:
        raise ConfigError("%s: null is not allowed (expected %s)"
                          % (path, type(default).__name__))
    if isinstance(default, bool):
        if not isinstance(node, bool):
            raise ConfigError("%s: expected bool (true/false), got %r" % (path, node))
        return
    if isinstance(default, (int, float)):
        if not _is_num(node):
            raise ConfigError("%s: expected a number, got %r" % (path, node))
        if isinstance(default, int) and isinstance(node, float) and node.is_integer() is False:
            raise ConfigError("%s: expected an integer, got %r" % (path, node))
        return
    if isinstance(default, str):
        if not isinstance(node, str):
            raise ConfigError("%s: expected a string, got %r" % (path, node))
        return
    if isinstance(default, (list, tuple)):
        if default and all(isinstance(x, (list, tuple)) for x in default):
            # matrix default (e.g. starts_b_rp): require a same-shape matrix
            ok = (isinstance(node, (list, tuple)) and bool(node)
                  and all(isinstance(r, (list, tuple)) and r
                          and all(_is_num(x) for x in r) for r in node)
                  and len({len(r) for r in node}) == 1)
            if not ok:
                raise ConfigError(
                    "%s: expected a list of equal-width number rows, got %r" % (path, node))
        elif not _num_list(node):
            raise ConfigError("%s: expected a non-empty list of numbers, got %r"
                              % (path, node))
        return
    raise ConfigError("%s: unexpected default type %s" % (path, type(default).__name__))


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Merge `override` over `base` (dicts recursively, scalars replaced)."""
    out = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], val)
        else:
            out[key] = copy.deepcopy(val)
    return out


# ============================================================================
#  Public API
# ============================================================================
def load_config(path: str | None = None) -> dict[str, Any]:
    """Load and validate a YAML configuration file.

    Parameters
    ----------
    path : str or None
        Path to a YAML config file.  When missing or None, the resolved
        defaults are returned (the engine's parity-verified behaviour).
        A partial file is allowed: absent keys take their :data:`DEFAULTS`
        value.

    Returns
    -------
    dict
        Fully resolved configuration (every key present).
    """
    if path is None:
        return copy.deepcopy(DEFAULTS)
    if not os.path.isfile(path):
        raise ConfigError("config file not found: %s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        try:
            raw = yaml.safe_load(fh)
        except yaml.YAMLError as e:
            raise ConfigError("config file %s: YAML parse error: %s" % (path, e)) from e
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("config file %s: top level must be a mapping" % path)
    # Provenance headers from snapshot_config (any `_`-prefixed key,
    # e.g. `_meta`) are informational: not validated, not merged.
    underscore = {k: raw.pop(k) for k in list(raw) if str(k).startswith("_")}
    _validate(raw, DEFAULTS, "", path)
    resolved = _deep_merge(DEFAULTS, raw)
    if underscore:
        # Normalise to a single _meta mapping (a bare _meta mapping is kept
        # as-is; other `_`-keys are folded into it).
        if set(underscore) == {"_meta"} and isinstance(underscore["_meta"], dict):
            resolved["_meta"] = underscore["_meta"]
        else:
            resolved["_meta"] = underscore
    return resolved


def section(cfg: dict[str, Any] | None, name: str) -> dict[str, Any]:
    """Return the named section of a (possibly absent) config, fully
    resolved against the defaults for that section."""
    if cfg is not None and name in cfg:
        sec = cfg[name]
        if isinstance(sec, dict):
            return sec
    return copy.deepcopy(DEFAULTS.get(name, {}))


def cfgget(sec: dict[str, Any] | None, key: str, default: Any) -> Any:
    """Read one key from a section dict, falling back to `default` when the
    section is absent or the key is missing/null (defensive: engine code
    keeps working even with a hand-built section dict)."""
    if sec is not None and key in sec and sec[key] is not None:
        return sec[key]
    return default


def overrides_count(cfg: dict[str, Any]) -> int:
    """Count the config leaves that differ from the shipped defaults."""
    def _walk(ov: Any, de: Any, n: list[int]) -> None:
        if isinstance(de, dict):
            if isinstance(ov, dict):
                for k in de:
                    if k in ov:
                        _walk(ov[k], de[k], n)
            return
        if ov is None:
            return
        try:
            if ov != de:
                n[0] += 1
        except Exception:
            n[0] += 1
    n = [0]
    _walk(cfg, DEFAULTS, n)
    return n[0]


def snapshot_config(cfg: dict[str, Any], out_path: str,
                    meta: dict[str, Any] | None = None) -> str:
    """Write the fully resolved config (plus provenance metadata) as a YAML
    file so it can be kept next to a run's outputs.

    Parameters
    ----------
    cfg : dict
        Resolved configuration (as returned by :func:`load_config`).
    out_path : str
        Destination path (parent directories created if missing).
    meta : dict or None
        Provenance (source file, git commit, target, timestamp, ...).

    Returns
    -------
    str
        The path written.
    """
    doc: dict[str, Any] = {}
    if meta:
        doc["_meta"] = meta
    doc.update(cfg)
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("# Effective configuration for this run (resolved: defaults + overrides)\n")
        yaml.safe_dump(doc, fh, default_flow_style=False, sort_keys=True,
                       allow_unicode=True, width=100)
    return out_path
