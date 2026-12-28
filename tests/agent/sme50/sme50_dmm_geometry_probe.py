#!/usr/bin/env python
"""C++-exact DMM/TAT geometry probe for the SME-50 residual rows.

Re-implements, from the C++ source (``teccode/modshift.cpp``, verified line
by line against the per-jobdir copies), exactly what the TEC C++ tool computes
for DMM on the *same input file* (the ``tess_trpzdfit_*`` table) that both
engines consume:

  * baseflux      = MODE(model)   (mode; strict '>' tie-break -> smallest)
  * tstart/tend   = the FIRST contiguous deviating SEGMENT in phase order
                    (phase in [-0.25P, +0.75P), units DAYS), with the
                    one-sided mirror fallback (L219-222); events/geometry are
                    derived from that single segment only
  * fullmoddepth  = |model - baseflux| at the FIRST point with phase > 0
  * events        = epoch stepped back (L161) + k*P, k = 0,1,2,... <= last t
  * window        = 1.5*duration, STRICT inequalities
  * per-event     = MODSCALE(flux, model) * fullmoddepth  (MODSCALE =
                    least-squares scale; the C++ convergence hits the same
                    closed form sum(fx*mo)/sum(mo^2) to its 1e-8 cutoff)
  * DMM           = MEAN/MEDIAN (or 0 when MEDIAN == 0 / no events)

and prints, per batch row and branch (med = trpzdfit ``_1``, alt = ``_2``):

  * C++ geometry    vs the in-house geometry (deviants within +/-0.25P only,
                     min/max of that set, NO mirror -- the deliberate
                     in-house deviation, inhouse/docs/iterations/decision_inhouse_vs_tec.md)
  * C++-exact DMM   vs the TEC page value (spoc_modshift* txt, field 6)
                     vs the in-house stats.json DMM

so every residual DMM diff is attributed to a specific mechanism: duration
(first-segment+mirror vs min/max-near), fullmoddepth (first point after
phase 0 vs closest-to-phase-0), event set, or MODSCALE.  When C++-exact is
equal to the in-house value but not the TEC value, the input (epoch/period)
is wrong; when equal to the TEC value, the geometry difference is the cause.

Usage::

    .venv/bin/python tests/agent/sme50/sme50_dmm_geometry_probe.py \
        --tec-workdir runs/analysis/tec_chain_sme50_20261029 \
        --inhouse-workdir /tmp/opencode/sme_batch/workdir \
        --batch-csv data/tec_run_sample-spoc-s14s86-from-tev_10-28-2026_0955.csv \
        [--only-diff]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
from typing import Dict, List, Optional, Tuple

import numpy as np


def _tic16(t: str) -> str:
    return t.zfill(16)


def load_batch(path: str) -> List[Tuple[str, int]]:
    rows: List[Tuple[str, int]] = []
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^\s*(\d+)-(\d+)-", line)
        if m:
            rows.append((_tic16(m.group(1)), int(m.group(2))))
    return rows


def inhouse_inputs(workdir: str, tic16: str, planet: int) -> Tuple[float, float]:
    """(epoch, period) driver inputs from the in-house run log (== the CLI
    values the TEC wrapper hands to the C++ tool for the same TCE)."""
    folder = sorted(glob.glob(os.path.join(workdir, "%s_*_2min" % tic16)))
    if not folder:
        return float("nan"), float("nan")
    cands = sorted(glob.glob(os.path.join(folder[0], "run_*_p%d.log" % planet)))
    if not cands:
        return float("nan"), float("nan")
    txt = open(cands[0], encoding="utf-8", errors="replace").read()
    pe = re.search(r"^\s*epoch\s*=\s*([0-9.eE+-]+)", txt, re.MULTILINE)
    pp = re.search(r"^\s*period\s*=\s*([0-9.eE+-]+)", txt, re.MULTILINE)
    return (float(pe.group(1)) if pe else float("nan"),
            float(pp.group(1)) if pp else float("nan"))


def path_in(tec_workdir: str, tic16: str, planet: int, suffix: str
            ) -> Optional[str]:
    """Find a file under the batch row's TEC jobdir by name suffix."""
    pat = os.path.join(tec_workdir, "%s_p%d_*" % (tic16, planet), "**",
                       "*" + suffix)
    cands = glob.glob(pat, recursive=True)
    return cands[0] if cands else None


def _mode_c(arr: np.ndarray) -> float:
    """MODE() (L1297): most frequent exact value; strict '>' so ties go to
    the smallest value (earliest in ascending order)."""
    vals, counts = np.unique(arr, return_counts=True)
    return float(vals[counts == int(counts.max())][0])


def analyze(path: str, epoch: float, period: float) -> Dict[str, object]:
    """C++-exact DMM reproduction + in-house geometry for one trpzdfit file."""
    a = np.loadtxt(path, dtype=float)
    t, flux, model = a[:, 0], a[:, 1], a[:, 2]
    order = np.argsort(t, kind="stable")
    t, flux, model = t[order], flux[order], model[order]

    ep = epoch                                    # main L161-162
    while ep > t[0]:
        ep -= period

    ph = period * (((t - ep) / period) - np.floor((t - ep) / period))
    ph = np.where(ph > 0.75 * period, ph - period, ph)     # [-0.25P, 0.75P)

    base = _mode_c(model)
    dev = model != base

    out: Dict[str, object] = dict(base=base, n_dev=int(dev.sum()),
                                  n=int(t.size), ep_adj=ep)
    if int(dev.sum()) > 1:                        # L193
        po = ph[dev][np.argsort(ph[dev], kind="stable")]
        # first contiguous deviant SEGMENT (L199-217)
        order_ph = np.argsort(ph, kind="stable")
        p_ph, p_m = ph[order_ph], model[order_ph]
        first = int(np.argmax(dev[order_ph]))
        last = first
        while last + 1 < len(p_ph) and p_m[last + 1] != base:
            last += 1
        ts, te = float(p_ph[first]), float(p_ph[last])
        mirrored = False
        if ts > 0:                                # L219-220
            ts = -te
            mirrored = True
        if te < 0:                                # L221-222
            te = -ts
            mirrored = True
        kpos = int(np.argmax(p_ph > 0)) if (p_ph > 0).any() else first
        ful = abs(float(p_m[kpos]) - base)
        dur = te - ts
    else:                                         # L224-228
        ts, te, dur, ful, mirrored = -0.0208333, 0.0208333, 0.0416666, 0.0, False
    out.update(ts_c=ts, te_c=te, dur_c=dur, ful_c=ful, mirrored=mirrored)

    # in-house geometry: deviants within +/-0.25P, min/max, no mirror
    near = dev & (np.abs(ph) < 0.25 * period)
    sel = near if near.any() else dev
    tsi, tei = float(ph[sel].min()), float(ph[sel].max())
    mid_all = int(np.argmin(np.abs(ph)))
    out.update(ts_i=tsi, te_i=tei, dur_i=tei - tsi,
               ful_i=abs(float(model[mid_all]) - base))

    # C++-exact DMM (L269-327)
    dmmwidth = 1.5 * dur
    depths: List[float] = []
    k, evcount = 0, 0
    while evcount < 5000 and ep + k * period <= t[-1]:
        e = ep + k * period
        w = (t > e - dmmwidth) & (t < e + dmmwidth)
        jw = int(np.sum((model[w] != base) & (np.abs(model[w]) > 1e-10)))
        if w.any() and jw > 1:
            fx, mo = flux[w], model[w]
            den = float(np.sum(mo * mo))
            s = float(np.sum(fx * mo) / den) if den > 0 else 1.0
            depths.append(s * ful)
        k += 1
        evcount += 1
    out["n_ok"] = len(depths)
    out["depths"] = depths
    out["dmm_c"] = (float(np.mean(depths)) / float(np.median(depths))
                    if depths and float(np.median(depths)) != 0 else 0.0)
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tec-workdir", required=True)
    ap.add_argument("--inhouse-workdir", required=True)
    ap.add_argument("--batch-csv", required=True)
    args = ap.parse_args(argv)

    batch = load_batch(args.batch_csv)
    for tic16, planet in batch:
        epoch, period = inhouse_inputs(args.inhouse_workdir, tic16, planet)
        if not sorted(glob.glob(os.path.join(args.tec_workdir,
                                             "%s_p%d_*" % (tic16, planet)))):
            print("%s p%d  NO JOBDIR" % (tic16, planet))
            continue
        line = "%s p%d" % (tic16, planet)
        for branch, kind in ((2, "alt"), (1, "med")):
            fn = path_in(args.tec_workdir, tic16, planet,
                         "tess_trpzdfit_%s_%02d_%d.txt" % (tic16, planet, branch))
            if fn is None:
                print("%s  %s: NO trpzdfit FILE (TEC gate?)" % (line, kind))
                continue
            if not (np.isfinite(epoch) and np.isfinite(period)):
                print("%s  %s: NO epoch/period" % (line, kind))
                continue
            r = analyze(fn, epoch, period)
            tec_txt = path_in(args.tec_workdir, tic16, planet,
                              ("spoc_modshift_sector*" if kind == "alt"
                               else "spoc_modshift_med_sector*") + ".txt")
            tec_dmm = tec_tat = float("nan")
            if tec_txt:
                tok = open(tec_txt, encoding="utf-8", errors="replace").read().split()
                # toks[2:19] = 17-stat row: 0 pri 1 sec 2 ter 3 pos 4 oe
                # 5 DMM 6 shape 7 TAT 8 fa1 9 fa2 10 fred ...
                if len(tok) >= 19:
                    tec_dmm, tec_tat = float(tok[7]), float(tok[9])
            ih_dmm = ih_tat = float("nan")
            ih_cands = []
            for f in sorted(glob.glob(os.path.join(
                    args.inhouse_workdir, "%s_*_2min" % tic16))):
                ih_cands = sorted(glob.glob(os.path.join(
                    f, "modshift_%s_%02d_*_%s.stats.json" % (tic16, planet, kind))))
                if ih_cands:
                    break
            if ih_cands:
                st = json.load(open(ih_cands[0], encoding="utf-8"))\
                    .get("stats", {})
                ih_dmm = float(st.get("dmm", float("nan")))
                ih_tat = float(st.get("tat", float("nan")))
            dc = r["dmm_c"]
            close_tec = (np.isfinite(tec_dmm) and abs(dc - tec_dmm)
                         <= 1e-6 * max(1.0, abs(tec_dmm)))
            close_ih = (np.isfinite(ih_dmm) and abs(dc - ih_dmm)
                        <= 1e-6 * max(1.0, abs(ih_dmm)))
            if close_tec and not close_ih:
                verdict = ("C++==TEC, IH differs -> "
                           + ("MIRROR " if r["mirrored"] else "")
                           + ("DUR(%s vs %s) " % (r["dur_c"], r["dur_i"])
                              if abs(r["dur_c"] - r["dur_i"]) > 1e-9 else "same-dur ")
                           + ("FULLMOD(%s vs %s)" % (r["ful_c"], r["ful_i"])
                              if abs(r["ful_c"] - r["ful_i"]) > 1e-9 else "same-fulmod ")
                           + ("NOK=%d" % r["n_ok"]))
            elif close_ih and not close_tec:
                verdict = "C++==IH (inputs/algorithm?)"
            else:
                verdict = "C++ matches NEITHER"
            print("%s %s: ndev=%d" % (line, kind, r["n_dev"]))
            print("   C++  ts=%.1f te=%.1f dur=%.5f ful=%g mir=%s ev_ok=%d DMM_c=%.6f"
                  % (r["ts_c"], r["te_c"], r["dur_c"], r["ful_c"],
                     r["mirrored"], r["n_ok"], dc))
            print("   IH   ts=%.1f te=%.1f dur=%.5f ful=%g"
                  % (r["ts_i"], r["te_i"], r["dur_i"], r["ful_i"]))
            print("   rep  tecDMM=%.6f ihDMM=%.6f | tecTAT=%.6f ihTAT=%.6f -> %s"
                  % (tec_dmm, ih_dmm, tec_tat, ih_tat, verdict))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
