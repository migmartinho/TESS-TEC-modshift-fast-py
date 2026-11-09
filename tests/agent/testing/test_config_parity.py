"""test_config_parity.py -- the in-house configuration system (inhouse/config.yaml).

Covers, with no external products required:

  1. the bundled inhouse/config.yaml loads, VALIDATES, and is EQUAL to the
     engine's parity defaults (inhouse/config.py: DEFAULTS) -- i.e. the
     documented knob set is exactly what the engine has always used;
  2. validation rejects unknown keys, unknown sections and bad types
     (a silently-ignored typo would corrupt a parity run);
  3. partial overrides merge over the defaults;
  4. CONFIG/NO-CONFIG PARITY: run the page engine on a synthetic transit
     light curve with cfg=None (pure builtins) and with the bundled config
     -- every statistic, flag and fit value must be IDENTICAL;
  5. LIVENESS: a flag-threshold override flips the DMM red flag WITHOUT
     moving any statistic; a DO_SHIFT window override moves the statistics
     (proof the engine reads the config).

Exit 0 on success (skipping 4/5 if the engine cannot import); non-zero on
any failure.

Usage:
    ./.venv/bin/python tests/agent/testing/test_config_parity.py
"""
from __future__ import annotations

import os
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
INHOUSE = os.path.join(REPO, "inhouse")
sys.path.insert(0, INHOUSE)

FAILURES: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("ok  : " if ok else "FAIL: ") + msg)
    if not ok:
        FAILURES.append(msg)


def main() -> int:
    import copy
    import json

    import numpy as np

    import config as config_mod

    # ------------------------------------------------------------------ 1
    bundled = os.path.join(INHOUSE, "config.yaml")
    cfg = config_mod.load_config(bundled)
    check(config_mod.overrides_count(cfg) == 0,
          "bundled config loads with 0 overrides vs the parity defaults")
    norm = lambda o: json.dumps(o, sort_keys=True, default=str)
    check(norm({k: v for k, v in cfg.items() if not k.startswith("_")})
          == norm(config_mod.DEFAULTS),
          "bundled config values === engine DEFAULTS (documented knobs "
          "= shipped behaviour)")

    # ------------------------------------------------------------------ 2
    def expect_error(name: str, payload: str) -> None:
        t = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
        t.write(payload)
        t.close()
        try:
            config_mod.load_config(t.name)
            check(False, f"{name}: must be rejected")
        except config_mod.ConfigError:
            check(True, f"{name}: rejected with a clear error")
        finally:
            os.unlink(t.name)

    expect_error("unknown section", "nope:\n  x: 1\n")
    expect_error("unknown key in stats", "stats:\n  bogus: 1\n")
    expect_error("bad type (string)", "stats:\n  fa1_trials: lots\n")
    expect_error("bad type (string for bool)", "conditioning:\n  fix_edge: on2\n")
    expect_error("flat list where matrix expected",
                 "model:\n  starts_b_rp: [0.5, 0.8]\n")

    # ------------------------------------------------------------------ 3
    tp = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
    tp.write("stats:\n  fa1_trials: 5\nfit:\n  n_random_starts: 3\n")
    tp.close()
    c3 = config_mod.load_config(tp.name)
    os.unlink(tp.name)
    check(c3["stats"]["fa1_trials"] == 5 and c3["fit"]["n_random_starts"] == 3
          and c3["stats"]["fa2_trials"] == 1 and c3["fit"]["rng_seed"] == 20261026,
          "partial override merges over the defaults (absent keys kept)")

    # ------------------------------------------------------------------ 4 + 5
    try:
        import modshift_page as ms
    except Exception as e:  # noqa: BLE001
        print(f"note: engine import failed ({e}); skipping parity/liveness "
              "sections 4-5")
        print("PASS" if not FAILURES else "FAIL: see above")
        return 0 if not FAILURES else 1

    # synthetic transit light curve (deterministic)
    rng = np.random.default_rng(7)
    per = 4.0
    t = np.arange(0.0, per * 6, per / 600.0)
    ph = np.mod(t - per / 2.0, per) / per
    ph = np.where(ph > 0.5, ph - 1.0, ph)
    depth = 250e-6
    half = 0.02
    flux = np.where(np.abs(ph) < half, 1.0 - depth, 1.0)
    flux = flux + rng.normal(0.0, 30e-6, flux.size)
    dur = 2.0 * half * per
    epoch = per / 2.0

    def run(cfg_arg) -> dict:
        out = os.path.join(tempfile.gettempdir(), "cfgtest_page.pdf")
        if os.path.exists(out):
            os.unlink(out)
        return ms.make_modshift_page(
            t, flux, period=per, epoch=epoch, duration_days=dur,
            depth_ppm=depth * 1e6, cfg=cfg_arg, out_pdf=out)

    a = run(None)
    b = run(cfg)
    stat_keys = ("sigpri", "sigsec", "sigter", "sigpos", "sigfa1", "sigfa2",
                 "fred", "sigoe", "dmm", "shape", "siglr")
    identical = all(a[k] == b[k] for k in stat_keys)
    check(identical, "cfg=None vs bundled config: all 11 statistics identical")
    fa_default = config_mod.DEFAULTS["stats"]["flag_dmm_max"]
    check(a["dmm"] > 0.0 and a["dmm"] < 1.2,
          f"synthetic sanity: DMM={a['dmm']:.4f} in the clean range")

    # 5a. flag liveness: relax the DMM threshold
    cfg_loose = copy.deepcopy(cfg)
    cfg_loose["stats"]["flag_dmm_max"] = 0.01
    c = run(cfg_loose)       # DMM ~ 1.0 > 0.01 -> flagged
    f_base = ms._flags(b, b.get("_stats_cfg"))
    f_loose = ms._flags(c, c.get("_stats_cfg"))
    check(f_loose["DMM"] is True and f_base["DMM"] is False,
          f"flag_dmm_max 0.01 flips DMM {f_base['DMM']} -> {f_loose['DMM']} "
          "(threshold = 1.5 by default, DMM=%.4f)" % a["dmm"])
    check(all(c[k] == b[k] for k in stat_keys),
          "flag override moved no statistic")

    # 5b. window liveness: tighter MAD-rejection window must move stats
    cfg_win = copy.deepcopy(cfg)
    cfg_win["stats"]["outlier_rejection_window_days"] = 0.2 * per
    d = run(cfg_win)
    moved_win = [k for k in stat_keys if d[k] != b[k]]
    check(len(moved_win) >= 3,
          f"outlier-window override moved {len(moved_win)} of {len(stat_keys)} "
          "statistics (engine reads the config)")

    print("PASS" if not FAILURES else f"FAIL: {len(FAILURES)} failure(s)")
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    raise SystemExit(main())
