#!/usr/bin/env python
"""not-applicable flag + page dagger-overlay check (2026-11-10).

Proves the "did not run" vs "ran, measured 0" distinction end to end, so a
``0.0`` on a modshift page / in the stats sidecar can no longer be read two
ways:

  1. Render (deterministic): a significance cell whose 0.0 is *not
     applicable* shows a dagger; a 0.0 that *ran* does not; the printed
     NUMBER is unchanged (the value is the same string, only a meaning is
     overlaid -- exactly like ``red = flagged``).
  2. Data sidecar: the per-stat ``na_*`` flags are present and boolean, and
     the invariant ``not_applicable => value == 0.0`` and
     ``value != 0.0 => not_applicable is False`` holds for a real run.
  3. Generator: a real light curve produces at least one not-applicable
     significance statistic (flag True, value 0.0) AND at least one that
     ran (flag False, value > 0), i.e. both meanings are actually emitted.

Read-only apart from scratch PDFs/JSON under the TEC_SCRATCH dir
(default ``/tmp/opencode``).
"""

import os
import sys

import numpy as np

# Headless render for _draw_table (set before modshift_page imports pyplot).
os.environ.setdefault("MPLBACKEND", "Agg")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
SCRATCH = agent_env.scratch()
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import modshift_page as mp  # noqa: E402
import modshift_tess as mt  # noqa: E402

T0 = 2459000.0
FAILS: list[str] = []

# (value key, not-applicable key) for the six significance statistics.
SIG = (
    ("sigpri", "na_sigpri"),
    ("sigsec", "na_sigsec"),
    ("sigter", "na_sigter"),
    ("sigpos", "na_sigpos"),
    ("sigoe", "na_sigoe"),
    ("siglr", "na_siglr"),
)


def check(name: str, ok: bool, note: str = "") -> None:
    """Record and print one assertion."""
    print("%-4s %-46s %s" % ("OK" if ok else "FAIL", name, note))
    if not ok:
        FAILS.append(name)


def synth(n: int = 2000, p: float = 3.0, dur: float = 0.12,
          depth: float = 2000.0, seed: int = 7
          ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(time, flux 1+rel, model 1+rel) synthetic trapezoid light curve."""
    rng = np.random.default_rng(seed)
    span = 60.0
    t = T0 + np.linspace(0.0, span, n)
    ph = ((t - T0) / p) % 1.0
    ph = np.where(ph > 0.75, ph - 1.0, ph)
    half = dur / 2.0 / p
    core = dur / 4.0 / p
    model = np.zeros(n)
    inb = np.abs(ph) < half
    core_mask = np.abs(ph) < core
    model[core_mask] = -depth * 1e-6
    ramp = np.logical_and(inb, ~core_mask)
    xr = (np.abs(ph)[ramp] - core) / (half - core)
    model[ramp] = -depth * 1e-6 * (1.0 - xr)
    flux = 1.0 + model + rng.normal(0.0, 3e-5, n)
    return t, flux, 1.0 + model


# ---------------------------------------------------------------------------
# 1. Render: dagger only on not-applicable zeros; number unchanged
# ---------------------------------------------------------------------------
def render_check() -> None:
    import matplotlib
    # backend already set via env; keep matplotlib quiet
    import matplotlib.pyplot as plt

    full = {
        "sigpri": 5.0, "sigsec": 0.0, "sigter": 0.0, "sigpos": 0.0,
        "sigfa1": 4.0, "sigfa2": 1.0, "fred": 1.0,
        "sigpri_sigter": 5.0, "sigpri_sigpos": 5.0,
        "sigsec_sigter": 0.0, "sigsec_sigpos": 0.0,
        "sigoe": 2.5, "dmm": 1.2, "shape": 0.1, "siglr": 0.0,
        # Ter + Pos are "did not run" (0.0); sec + TAT zero are "ran".
        "na_sigpri": False, "na_sigsec": False, "na_sigter": True,
        "na_sigpos": True, "na_sigoe": False, "na_siglr": False,
        "duration_days": 0.12,
    }
    fig, ax = plt.subplots()
    mp._draw_table(ax, full, "probe")
    texts = [t.get_text() for t in ax.texts]
    plt.close(fig)

    daggered_cells = [s for s in texts if s == "0 \u2020"]
    has_legend = any(("\u2020" in s) and ("red = flagged" in s) for s in texts)
    check("render: exactly 2 daggered VALUE cells (Ter, Pos)",
          len(daggered_cells) == 2, "value cells=%s" % daggered_cells)
    check("render: daggered numeric value stays '0' (value unchanged)",
          "0 \u2020" in texts and "5.00" in texts, "texts=%s" % sorted(texts))
    check("render: a *ran* zero (sec/TAT) has no dagger",
          "0" in texts, "bare '0' present alongside '0 \u2020'")
    check("render: legend explains the dagger", has_legend,
          "legend has dagger + 'red = flagged' in one line")


# ---------------------------------------------------------------------------
# 2. Generator: both meanings emitted + invariant on a real run
# ---------------------------------------------------------------------------
def _invariant_ok(full: dict) -> tuple[bool, str]:
    """For every significance stat: NA => 0.0 and !=0.0 => not-NA."""
    for vkey, nakey in SIG:
        v, na = full.get(vkey, 0.0), bool(full.get(nakey, False))
        if na and not (v == 0.0):
            return False, "%s: not-applicable but value=%g" % (nakey, v)
        if (v != 0.0) and na:
            return False, "%s: value=%g but flagged not-applicable" % (nakey, v)
    return True, ""


def synth1(n: int = 1600, p: float = 3.0, dur: float = 0.12,
           depth: float = 2000.0, seed: int = 7
           ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Single-transit trapezoid (span < one period): the opposite OE parity
    class has no events, so the Odd-Even test is genuinely not applicable."""
    rng = np.random.default_rng(seed)
    span = 0.85 * p                      # one transit centred on the epoch
    t = T0 + np.linspace(0.0, span, n)
    ph = ((t - T0) / p) % 1.0
    ph = np.where(ph > 0.75, ph - 1.0, ph)
    half = dur / 2.0 / p
    core = dur / 4.0 / p
    model = np.zeros(n)
    inb = np.abs(ph) < half
    core_mask = np.abs(ph) < core
    model[core_mask] = -depth * 1e-6
    ramp = np.logical_and(inb, ~core_mask)
    xr = (np.abs(ph)[ramp] - core) / (half - core)
    model[ramp] = -depth * 1e-6 * (1.0 - xr)
    flux = 1.0 + model + rng.normal(0.0, 3e-5, n)
    return t, flux, 1.0 + model


def generator_check() -> None:
    pdf = os.path.join(SCRATCH, "na_probe_%s.pdf")
    for name, kw in (
        ("clean-single-transit", dict(n=1600, p=3.0, dur=0.12, depth=2000.0)),
        ("near-zero-depth", dict(n=1600, p=3.0, dur=0.12, depth=8.0)),
    ):
        t, flux, model = synth(**kw)
        try:
            full = mp.make_modshift_page(t, flux, model=model,
                                         period=kw["p"], epoch=T0,
                                         out_pdf=pdf % name)
        except ValueError as e:
            check("gen %s" % name, False, "unexpected ValueError: %s" % str(e)[:90])
            continue
        check("gen %s: all 6 na_* keys present" % name,
              all(nk in full for _vk, nk in SIG),
              {nk: full.get(nk) for _vk, nk in SIG})
        ok, note = _invariant_ok(full)
        check("gen %s: invariant (NA=>0.0, !0.0=>not-NA)" % name, ok, note)
        pri_ok = (full.get("na_sigpri") is False) and full["sigpri"] > 0.0
        check("gen %s: primary ran (not NA, > 0)" % name, bool(pri_ok),
              "pri=%g na_pri=%s" % (full["sigpri"], full.get("na_sigpri")))

    # a single-transit page must actually exhibit at least one not-applicable
    # significance stat (flag True, value 0.0) -- proves the flag can be True
    # on a real run (here Odd-Even: the opposite parity class has no events).
    t, flux, model = synth1()
    try:
        nz = mp.make_modshift_page(t, flux, model=model, period=3.0,
                                   epoch=T0, out_pdf=pdf % "single-transit-na")
    except ValueError as e:
        check("gen single-transit: produced a page (not a no-signal flat)",
              False, str(e)[:90])
        return
    ok, note = _invariant_ok(nz)
    check("gen single-transit: invariant (NA=>0.0, !0.0=>not-NA)", ok, note)
    any_na = any(bool(nz.get(nk, False)) for _vk, nk in SIG)
    check("gen single-transit: >=1 significance stat not-applicable (flag True)",
          any_na, {nk: (nz.get(vk), nz.get(nk)) for vk, nk in SIG})


# ---------------------------------------------------------------------------
# 3. Data sidecar: stats.json carries the boolean na_* flags
# ---------------------------------------------------------------------------
def sidecar_check() -> None:
    import json
    t, flux, model = synth(n=1600, p=3.0, dur=0.12, depth=2000.0)
    full = mp.make_modshift_page(t, flux, model=model, period=3.0, epoch=T0,
                                 out_pdf=os.path.join(SCRATCH, "na_probe_sc.pdf"))
    stats_json = mt._write_page_stats(
        os.path.join(SCRATCH, "na_probe_sc.pdf"), 3.0, T0, "BJD-TDB",
        "probe", None, full, cfg=None, cfg_source=None)
    with open(stats_json) as fh:
        js = json.load(fh)["stats"]
    check("sidecar: na_* keys present & boolean",
          all(isinstance(js.get(nk), bool) for _vk, nk in SIG),
          {nk: js.get(nk) for _vk, nk in SIG})
    check("sidecar: invariants still hold in JSON", *_invariant_ok(js))


def main() -> int:
    render_check()
    generator_check()
    sidecar_check()
    print()
    if FAILS:
        print("FAIL: %d case(s): %s" % (len(FAILS), ", ".join(FAILS)))
        return 1
    print("ALL OK: 'did not run' and 'ran, measured 0' are distinguishable")
    print("        in the page, the data sidecar, and the generator")
    return 0


if __name__ == "__main__":
    sys.exit(main())
