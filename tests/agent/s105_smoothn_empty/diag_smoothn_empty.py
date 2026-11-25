"""Replay the three S105 ``IndexError`` TCEs at the flux-conditioning stage.

Goal: for each failing TCE (whose driver job crashed with
``IndexError: index 2 is out of bounds for axis 0 with size 0`` at
``inhouse/tec_detrend.py:150``), reproduce the *exact* driver data path
(``modshift_tess.parse_dvxml`` ephemerides -> ``dvt_fluxes.make_fluxes``) and
report, per candidate:

  * n_flux        : resampled DVT rows fed to the PDCSAP detrender
  * n_vd          : valid PDCSAP rows  (``valid & isfinite(PDCSAP) & isfinite(LC_DETREND)``)
  * n_ootvd       : out-of-transit rows
  * n_combvd      : ``vd & ootvd``  -- the ``tmpflux`` array that is linregressed,
                    median-filtered and handed to ``smoothn`` (this is the one
                    that is empty in the crash)
  * span / in-transit estimate

A spy on ``tec_detrend.detrend_with_smoothn_edgefix`` captures those counts
without altering the logic, and then re-invokes the real routine to confirm the
``IndexError`` still fires at the same line for these inputs (and not for a
well-populated contrast case).

Read-only: this script only reads the DVT FITS and DV XML, and writes nothing.
"""
from __future__ import annotations

import json
import os
import sys
import warnings

import numpy as np

_HERE = os.path.dirname(__file__)
_REPO = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
_INHOUSE = os.path.join(_REPO, "inhouse")
sys.path.insert(0, _INHOUSE)

RUN_DIR = "runs/tec-modshift-fast-py_tess-spoc-2min-tces_S105_11-24-2026_1620"
_SUMMARY = os.path.join(_REPO, RUN_DIR, "summary.json")

# The three S105 error TCEs (the "Errored" jobs) + one well-populated contrast
# case (p1 of 144495867, which succeeded / TEC parity holds on it).
CASES = [
    "144495867 p3",
    "209405585 p2",
    "61965938  p2",
    "144495867 p1 (OK contrast)",
]


def _input_lookup() -> dict:
    """Map ``"tic planet"`` -> (dvt_path, dvxml_path) from the run's summary."""
    j = json.load(open(_SUMMARY))
    out = {}
    for r in j["results"]:
        label = "%s p%d" % (r["tic"], r["planet"])
        dvt = (r.get("dvt") or {}).get("path")
        if dvt and r.get("seed_xml"):
            out[label] = (dvt, r["seed_xml"])
    return out


def replay_case(label: str, dvt: str, dvxml: str, planet: int) -> dict:
    import tec_detrend as td  # noqa: PLC0415
    import dvt_fluxes as dvtf  # noqa: PLC0415
    import modshift_tess as mt  # noqa: PLC0415

    tic16 = os.path.basename(os.path.dirname(dvt))  # tess_phot_<tic16>
    ep = mt.parse_dvxml(dvxml, planet)
    period = ep["period"]
    epoch_reduced = ep["epoch_reduced"]
    dur_h = ep["duration_hours"]
    pulse = ep.get("pulse_dur_hours")

    # Spy: capture the exact counts the real detrend routine sees.
    captured: dict = {}
    real = td.detrend_with_smoothn_edgefix

    def spy(flux, vd, ootvd, durat, *args, **kwargs):
        combvd = np.logical_and(vd, ootvd)
        captured.update(
            n_flux=len(flux),
            n_vd=int(np.count_nonzero(vd)),
            n_ootvd=int(np.count_nonzero(ootvd)),
            n_combvd=int(np.count_nonzero(combvd)),
            durat=int(durat),
            finite_flux=int(np.count_nonzero(np.isfinite(flux))),
            finite_flux_combvd=int(np.count_nonzero(np.isfinite(flux[combvd]))
                                  if len(combvd) else 0),
        )
        # Confirm the behaviour: pre-fix this raised IndexError; post-fix it
        # raises the new SmoothnUnderflow (a clean, decline-able ValueError).
        try:
            real(flux, vd, ootvd, durat, *args, **kwargs)
            captured["crashed"] = False
        except (IndexError, td.SmoothnUnderflow) as e:
            captured["crashed"] = True
            captured["error"] = "%s: %s" % (type(e).__name__, str(e)[:80])
        # Return a benign payload so make_fluxes can complete (we only need the counts).
        return np.ones_like(flux, dtype=float), np.zeros_like(flux, dtype=float)

    td.detrend_with_smoothn_edgefix = spy
    results: dict = {"label": label, "tic": tic16, "planet": planet,
                     "period": period, "epoch_reduced": epoch_reduced,
                     "duration_hours": dur_h, "pulse_dur_hours": pulse,
                     "dvt": os.path.basename(dvt), "dvxml": os.path.basename(dvxml)}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            dvtf.make_fluxes(
                dvt, period, epoch_reduced, dur_h,
                resamp=None, cadPerHr=6,
                dvxml=dvxml, planet=planet,
                pulse_dur_hours=pulse, cond_cfg={})
    except Exception as e:  # noqa: BLE001 - expected for the failing trio
        results["outer_exception"] = type(e).__name__ + ": " + str(e)[:120]
    finally:
        td.detrend_with_smoothn_edgefix = real
    results.update(captured)
    return results


def _key_of(label: str) -> str:
    """``"144495867 p3 (OK contrast)"`` -> ``"144495867 p3"`` (a lookup key)."""
    parts = label.replace("  ", " ").split()
    return "%s %s" % (parts[0], parts[1])


def main() -> int:
    lookup = _input_lookup()
    allres = []
    for lbl in CASES:
        dvt, dvxml = lookup[_key_of(lbl)]
        planet = int(_key_of(lbl).split()[-1][1:])
        allres.append(replay_case(lbl, dvt, dvxml, planet))

    def r(x):
        return f"{int(x):>7d}"

    hdr = (f"{'case':<24} {'p':>2} {'dur_h':>7} {'n_flux':>8} {'n_vd':>8} "
           f"{'n_ootvd':>8} {'n_combvd':>9} {'finite_in_comb':>15} {'crashed':>8}")
    print("\n==== S105 smoothn-empty replay ====\n")
    print(hdr)
    print("-" * len(hdr))
    for a in allres:
        if "n_flux" not in a:
            print(f"{a['label']:<24} p{a['planet']:>1}  (no detrend call: "
                  f"{a.get('outer_exception','?')})")
            continue
        print(f"{a['label']:<24} p{a['planet']:>1} {a['duration_hours']:>7.3f} "
              f"{r(a.get('n_flux'))} {r(a.get('n_vd'))} {r(a.get('n_ootvd'))} "
              f"{r(a.get('n_combvd'))} {r(a.get('finite_flux_combvd'))} "
              f"{str(a.get('crashed')):>8}")
    print("\nnotes:")
    for a in allres:
        if a.get("n_combvd") in (0, 1, 2):
            print(f"  {a['label']}: combvd (detrend input) ~{a.get('n_combvd')} "
                  f"-> degenerate detrend input guarded; raised={a.get('error','?')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
