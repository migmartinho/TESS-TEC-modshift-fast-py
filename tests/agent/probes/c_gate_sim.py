#!/usr/bin/env python
"""Exact simulation of the TEC C++ tstart/tend scan (code/modshift.cpp
L193-228) plus the full-stride nintrans count (L733-741).

Reproduces, for a given file and (P, To):
  * the parity-stride ("double i++") deviation-blob scan,
  * the mirror fallback,
  * nintrans = count of points with tstart < phase < tend (full stride).

Verified 1:1 against the as-is C++ binary (gate values to 1e-9):
  347538174 alt  (6.802646186, 2698.971860576):
      gate [-0.061254594, +0.061469494]
  38680052  alt  (0.674349706, 2036.439166500): gate
      [-0.020126758, +0.020126758] (mirror)
  38680052  med  (0.674349682, 2036.444766000): gate
      [-0.025523640, +0.025523640] (mirror)

Run directly for the parity diagnostic + invariance demo on 347538174
(delete one far OOT base point -> the gate flips even though the transit
region is untouched; confirmed with the real C++ binary: pri
210.345389692 -> 211.235935690).
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
SCRATCH = agent_env.scratch()
ART = REPO + "/runs/archive/tec_chain_15tce_seeded_2026-10-26"


def load(tic16: str, lab: str, idx: int) -> np.ndarray:
    """Load a trpzdfit file: time, flux_rel, model_rel."""
    f = os.path.join(
        ART, f"{tic16}_p1_S{lab}_2min", "artifacts", "spocvet",
        f"sector{lab}", "S-1", str(int(tic16) // 1000),
        f"tess_trpzdfit_{tic16}_01_{idx}.txt")
    return np.loadtxt(f)


def c_phase(t: np.ndarray, period: float, epoch: float) -> np.ndarray:
    """C++ phase convention (modshift.cpp L161-176), incl. epoch folding."""
    epoch = float(epoch)
    while epoch > t[0]:
        epoch -= period
    x = (t - epoch) / period
    phase = period * (x - np.trunc(x))  # C int(): truncation toward zero
    return np.where(phase > 0.75 * period, phase - period, phase)


def cpp_scan(a: np.ndarray, period: float, epoch: float) -> dict:
    """Simulate the C++ tstart/tend scan exactly (even-index stride)."""
    t, model = a[:, 0], a[:, 2]

    phase = c_phase(t, period, epoch)
    order = np.argsort(phase, kind="stable")
    ph = phase[order]
    md = model[order]

    # L180-182: baseflux = MODE(model column) (run-length mode).
    vals, counts = np.unique(md, return_counts=True)
    baseflux = float(vals[np.argmax(counts)])

    # L196-215: scan, i = 0, 2, 4, ... ("double i++").
    sw1 = 0
    tstart = tend = np.nan
    n = len(ph)
    i = 0
    first_dev_i = None
    stop_i = None
    while i < n:
        if sw1 == 0 and md[i] != baseflux:
            tstart = ph[i]
            sw1 = 1
            if first_dev_i is None:
                first_dev_i = i
        if sw1 == 1 and md[i] == baseflux:
            tend = ph[i - 1]
            sw1 = 2
            stop_i = i
        i += 2  # body i++ + loop i++

    # L219-222: mirror fallback.
    mirrored = False
    if np.isfinite(tstart) and tstart > 0:
        tstart = -tend
        mirrored = True
    if tend < 0:
        tend = -tstart
        mirrored = True

    # DO_SHIFT nintrans count (L739-740): full stride, strict inequalities.
    nraw = int(np.sum((ph > tstart) & (ph < tend)))

    return {
        "ndat": int(n), "baseflux": baseflux,
        "tstart": float(tstart), "tend": float(tend),
        "mirrored": mirrored, "first_dev_idx": first_dev_i,
        "stop_idx": stop_i, "nintrans_raw": nraw,
        "tstart_par": ("even" if first_dev_i is not None
                       and first_dev_i % 2 == 0 else "odd"),
    }


def ih_gate(a: np.ndarray, period: float, epoch: float) -> tuple:
    """In-house gate: min/max of dev points of the transit near phase 0."""
    t, model = a[:, 0], a[:, 2]
    phase = c_phase(t, period, epoch)
    dev = np.abs(model) > 1e-12
    near = np.abs(phase) < 0.25 * period
    dev_ph = phase[dev & near]
    return float(dev_ph.min()), float(dev_ph.max())


def main() -> None:
    """Verification against the C++ binary + 347538174 demos."""
    cases = [
        ("0000000347538174", "14-86", 2, 6.802646186, 2698.971860576,
         -0.061254594, 0.061469494, 120),
        ("0000000038680052", "1-69", 2, 0.674349706, 2036.4391665,
         -0.020126758, 0.020126758, 3307),
        ("0000000038680052", "1-69", 1, 0.674349682, 2036.444766,
         -0.025523640, 0.025523640, 4195),
    ]

    print("=== gate simulation vs C++ binary ===")
    for tic16, lab, idx, p, to, ts_exp, te_exp, nt_exp in cases:
        a = load(tic16, lab, idx)
        r = cpp_scan(a, p, to)
        ts_ih, te_ih = ih_gate(a, p, to)
        ok = (abs(r["tstart"] - ts_exp) < 1e-9
              and abs(r["tend"] - te_exp) < 1e-9
              and r["nintrans_raw"] == nt_exp)
        print(f"{tic16[-6:]} f{idx}: sim gate "
              f"[{r['tstart']:.9f}, {r['tend']:.9f}] mirror={r['mirrored']} "
              "nintrans=%d first_dev@idx=%d (%s)"
              % (r['nintrans_raw'], r['first_dev_idx'], r['tstart_par']))
        print(f"     C++ gate [{ts_exp:.9f}, {te_exp:.9f}] nintrans={nt_exp}")
        print(f"     -> {'REPRODUCED' if ok else 'MISMATCH (gate only raw)'}")
        print(f"     in-house gate [{ts_ih:.9f}, {te_ih:.9f}]")

    print()
    print("=== parity diagnostic: where do the leading dev points sit? ===")
    a = load("0000000347538174", "14-86", 2)
    p, to = 6.802646186, 2698.971860576
    _phase = c_phase(a[:, 0], p, to)
    _order = np.argsort(_phase, kind="stable")
    _ph = _phase[_order]
    _md = a[_order, 2]
    for target in (-0.062334134, -0.061254594, -0.060737690):
        k = int(np.argmin(np.abs(_ph - target)))
        print(f"  phase ~{_ph[k]:+.9f} at sorted-index {k}")
        tag = ("EVEN -> seen by C++" if k % 2 == 0
               else "ODD -> SKIPPED by C++")
        print("    %s  model=%+.6f" % (tag, _md[k]))

    print()
    print("=== invariance demo: 347538174 alt, delete one OOT base point ===")
    a = load("0000000347538174", "14-86", 2)
    p, to = 6.802646186, 2698.971860576
    phase = c_phase(a[:, 0], p, to)
    base = np.abs(a[:, 2]) <= 1e-12
    # A base point that sorts BEFORE the leading-edge dev point (phase <
    # -0.07): dropping it shifts the index parity of the whole dev region.
    cands = np.where(base & (phase < -0.07))[0]
    idx = int(cands[len(cands) // 2])
    t_drop, ph_drop, m_drop = a[idx, 0], phase[idx], a[idx, 2]
    print(f"dropping point t={t_drop:.6f} phase={ph_drop:.6f} "
          f"model={m_drop:.6f} (sorts BEFORE the leading edge)")
    a2 = np.delete(a, idx, axis=0)
    r2 = cpp_scan(a2, p, to)
    print(f"after drop: sim gate [{r2['tstart']:.9f}, {r2['tend']:.9f}] "
          f"mirror={r2['mirrored']} nintrans={r2['nintrans_raw']}")

    # Variant file (same 6-dp format) for the real C++ binary.
    out = os.path.join(SCRATCH, "parity_demo",
                       "tess_trpzdfit_0000000347538174_01_2_drop1.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    np.savetxt(out, a2, fmt="%.6f")
    print("WROTE", out)


if __name__ == "__main__":
    main()
