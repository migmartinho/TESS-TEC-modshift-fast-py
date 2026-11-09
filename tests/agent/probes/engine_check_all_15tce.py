#!/usr/bin/env python
"""Per-TCE DO_SHIFT engine-fidelity check across the whole 15-TCE anchor batch.

Protocol v2 (per TCE, per page in {med: file _01_1, alt: file _01_2}):
  1. Read the TEC trpzdfit datafile (time, flux-1, model-1).  The trapezoid
     in the model column carries the chain's FIT output (P_fit, To_fit);
     the ``modshift_*_runstart.pkl`` files only hold the pre-fit seeds
     (identical for both pages), so P_fit/To_fit are extracted from the
     trapezoid itself (group span centers + pair-ratio period).
  2. Run the as-is job-directory C++ binary on that file with the chain's
     own (P_fit, To_fit).  Verify the C++ row reproduces the recorded
     oracle row (pri within LOCK_TOL, else a fine local To lock-in scan).
  3. Run the in-house engine (``inhouse/modshift_page.py``) on the SAME
     file with the SAME (P_fit, To_fit).
  4. engine_gap = in-house - C++  (the port-fidelity residual, apples to
     apples);  fit_gap = in-house production (batch value) - oracle.

History / why v2:
  * v1 compared the ALT page with C++ at (P/2, seed_To).  That premise is
    wrong:  code/modshift_test.py L289-305 shows iteration 1 is the median
    light curve ("med" page, file _01_1) and iteration 2 is the alternate
    detrended light curve (alt page, file _01_2); both iterations fit at
    the full period P (L346, L466, L475-476) and the C++ call uses the
    fitted (bestphysvals[0], bestphysvals[1]) (L528).  The period-halved
    call (L550-551) is only a hail-mary fallback for failed C++ returns.
  * The C++ "pri" statistic samples the model depth at the data point
    closest to the epoch phase (midti, modshift.cpp L551-560, L667,
    L863-864), which is a coin flip under P/2 folding when an out-of-
    transit point beats the transit by seconds of phase; the in-house
    engine mirrors the same midti sampling (modshift_page.py L252-270).
    Comparing both engines at the chain's real (P_fit, To_fit) removes
    that artifact.
  * The spocvet sub-directory is ``tic // 1000`` (TIC with its last three
    digits dropped), not a fixed character slice (v1 bug that skipped all
    9-digit TICs).

If engine_gap is tiny for every TCE/page, all remaining batch residuals
are fit-basin (To/shape of the trapezoid fit), not engine-port, differences.

Read-only: no TEC code is modified; C++ is only *executed* as-is.
"""

from __future__ import annotations

import csv
import json
import os
import pickle
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
SCRATCH = agent_env.scratch()
# Batch parameters (env-overridable so the same harness serves any batch:
# the S14-86 extended sample uses EC_CHAIN / EC_ARTS / EC_CSV / EC_OUT).
# Resolved to absolute paths: the as-is C++ binary runs with
# ``cwd=WORKDIR`` (not the caller's CWD), so a relative EC_ARTS/EC_CHAIN
# would not resolve.
CHAIN = os.path.abspath(os.environ.get(
    "EC_CHAIN", os.path.join(SCRATCH, "chain_15tce_seeded")))
ARTS = os.path.abspath(os.environ.get(
    "EC_ARTS", os.path.join(
        REPO, "runs", "archive", "tec_chain_15tce_seeded_2026-10-26")))
CSVF = os.path.abspath(os.environ.get(
    "EC_CSV", os.path.join(
        REPO, "data", "tec_run_inputs_10-15-2026_1056.csv")))
OUT = os.path.abspath(os.environ.get(
    "EC_OUT", os.path.join(SCRATCH, "engine_check_15tce_v2.json")))
WORKDIR = SCRATCH  # C++ writes asrun-outfile*.dat into the CWD
LOCK_TOL = 0.25   # |C++pri - oracle_pri| gate before a To lock-in scan
LOCK1_HALF = 0.002  # first lock-in window, days (+/- ~1.7 min)
LOCK1_STEP = 0.0002  # ~10 s
LOCK2_HALF = 0.0204  # fallback window, days (+/- ~29 min)
LOCK2_STEP = 0.001   # ~43 s

sys.path.insert(0, os.path.join(REPO, "inhouse"))

# Oracle row statistic order: tic pn pri sec ter pos oe dmm shape
# lr fa1 fa2 fred  (modshift.cpp L258 writer order)
ROW_ORDER = ["pri", "sec", "ter", "pos", "oe", "dmm", "shape",
             "lr", "fa1", "fa2", "fred"]

# pgmcmc is imported by the pickles; any job dir's teccode provides it.
PGM = None


def jobdir_of(tic16: str, lab: str, planet: int = 1) -> str:
    """Chain working directory for a TCE (has binary, pkls, oracle rows)."""
    return os.path.join(CHAIN, "%s_p%d_S%s_2min" % (tic16, planet, lab))


def trpz_file(tic16: str, lab: str, idx: int, planet: int = 1) -> str:
    """TEC trpzdfit datafile (time, flux-1, model-1) for a page.

    The spocvet sub-directory under ``S-1`` is the TIC with its last three
    digits dropped (``tic // 1000``; e.g. 0000000038680052 -> ``S-1/38680``,
    0000000347538174 -> ``S-1/347538``), matching the TEC layout.  The
    ``_NN_`` token is the TCE planet number (1-based, zero-padded).
    """
    d = os.path.join(
        ARTS, "%s_p%d_S%s_2min" % (tic16, planet, lab), "artifacts",
        "spocvet", "sector%s" % lab, "S-1", str(int(tic16) // 1000),
    )
    return os.path.join(d, "tess_trpzdfit_%s_%02d_%d.txt" % (tic16, planet,
                                                             idx))


def oracle_row(jobdir: str, page: str, tic16: str,
               planet: int = 1) -> dict | None:
    """Recorded TEC oracle statistics for a page (row file in jobdir).

    The med page row file is ``spoc_modshift_med_*`` and the alt page
    ``spoc_modshift_*`` (code/modshift_test.py L295-302).  Rows are
    ``<tic> <pn> <pri..fred ...>``; the p2+ pages live in the same file
    as p1, so the planet number (column 1) must also match.
    """
    prefix = "spoc_modshift_med_" if page == "med" else "spoc_modshift_"
    want_pn = "%02d" % planet
    if os.path.isdir(jobdir):
        for f in sorted(os.listdir(jobdir)):
            if not f.startswith(prefix) or not f.endswith(".txt"):
                continue
            if page == "alt" and "_med" in f:
                continue
            for ln in open(os.path.join(jobdir, f)):
                t = ln.split()
                if (t and t[0] == tic16 and len(t) >= 13
                        and t[1] in (want_pn, planet, str(planet))):
                    return {k: float(t[2 + i])
                            for i, k in enumerate(ROW_ORDER)}
    return None


def _ensure_pgmcmc() -> None:
    """Put a job dir's teccode/ on sys.path so the pkls can unpickle."""
    global PGM
    if PGM is not None:
        return
    for c in sorted(os.listdir(CHAIN)):
        tc = os.path.join(CHAIN, c, "teccode")
        if os.path.isdir(tc):
            sys.path.insert(0, tc)
            import pgmcmc  # noqa: F401  (register class module for pickle)
            PGM = "pgmcmc"
            return
    raise RuntimeError("no teccode/ dir found under %s" % CHAIN)


def seed_params(jobdir: str) -> tuple[float, float]:
    """(P_seed, To_seed) from the chain's pre-fit snapshot (pkl).

    Both pages carry the same seed; used only as a sanity reference for
    the trapezoid-extracted (P_fit, To_fit).  (nan, nan) when the chain
    never reached the fit stage (e.g. flux-triage rejected the TCE).
    """
    _ensure_pgmcmc()
    pkl = os.path.join(jobdir, "modshift_1_runstart.pkl")
    if not os.path.exists(pkl):
        return float("nan"), float("nan")
    with open(pkl, "rb") as fh:
        d = pickle.load(fh)
    bp = np.asarray(d.bestphysvals, float)
    return float(bp[0]), float(bp[1])


def estimate_fit(a: np.ndarray, p_seed: float) -> tuple[float, float]:
    """Extract (P_fit, To_fit) from the trapezoid model column of a file.

    In-transit groups (model below the modal base flux) are split on time
    gaps; each group's span center is a transit center
    ``To_fit + m*P_fit``.  The fitted period is the median of the pair
    ratios ``(c_j - c_i)/n`` with integer ``n`` (>= 2) relative to the
    seed period; the fitted epoch is the first group's center.
    """
    m = a[:, 2]
    base = float(np.median(m[np.abs(m) < 1e-6])) if (np.abs(m) < 1e-6).any() \
        else 0.0
    tr = a[m < base - 1e-9]
    if len(tr) < 4:
        raise ValueError("too few in-transit points to extract a trapezoid")
    t, mm = tr[:, 0], tr[:, 1]
    d = np.diff(t)
    cad = float(np.median(d))
    gap = max(4.0 * cad, 0.05)
    brk = np.where(d > gap)[0]
    centers: list[float] = []
    lo = 0
    for b in list(brk) + [len(t) - 1]:
        centers.append(0.5 * (t[lo] + t[b]))
        lo = b + 1
    if len(centers) < 2:
        raise ValueError("need >=2 transit groups; got %d" % len(centers))
    ratios: list[float] = []
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            base_span = centers[j] - centers[i]
            n = int(round(base_span / p_seed))
            if n < 2 or abs(base_span / p_seed - n) > 0.05 * n:
                continue
            r = base_span / n
            if abs(r - p_seed) <= max(0.1, 0.1 * p_seed):
                ratios.append(r)
    p_fit = float(np.median(ratios)) if ratios else p_seed
    return p_fit, centers[0]


def cpp_asrun(jobdir: str, tfile: str, p_eff: float, to: float,
              tic16: str, planet: int = 1) -> dict | None:
    """Run the as-is job-directory C++ binary; return the full row.

    Returns the 11 statistics (pri..fred) plus the diagnostic tail
    (prilow..depsig) that the asrun print carries (modshift.cpp L258).
    """
    token = "%s_%02d" % (tic16, planet)
    cmd = [os.path.join(jobdir, "modshift"), tfile, "asrun",
           token, "%.15f" % p_eff, "%.15f" % to, "0"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600,
                           cwd=WORKDIR)
    except (subprocess.TimeoutExpired, OSError) as exc:
        print("   cpp_asrun FAILED (%.9f/%.9f): %s" % (p_eff, to, exc),
              flush=True)
        return None
    if r.returncode != 0:
        print("   cpp_asrun NONZERO rc=%s (%.9f/%.9f): %s"
              % (r.returncode, p_eff, to, r.stderr.strip()[-400:]),
              flush=True)
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("asrun")]
    if not lines:
        return None
    tok = lines[-1].split()
    out: dict = {k: float(v) for k, v in
                 zip(ROW_ORDER, tok[1:1 + len(ROW_ORDER)])}
    if len(tok) >= 18:
        out["_prilow"] = float(tok[12])
        out["_seclow"] = float(tok[13])
        out["_terlow"] = float(tok[14])
        out["_sechi"] = float(tok[15])
        out["_depth"] = float(tok[16])
        out["_depsig"] = float(tok[17])
    return out


def lock_to(jobdir: str, tfile: str, p_eff: float, to0: float,
            target: float, tic16: str) -> tuple[float, dict, list]:
    """Local To search that minimizes |C++pri - oracle_pri|.

    The C++ pri(To) surface is plateaus (midti nearest-point flips) with
    smooth statistics inside, so bracketing/bisecting does not apply; a
    local argmin on a fine grid lands inside the chain's plateau.
    Returns (best_to, best_row, scan_log).
    """
    def pri_at(to: float) -> float | None:
        row = cpp_asrun(jobdir, tfile, p_eff, to, tic16)
        return row["pri"] if row else None

    log: list = []
    best = None
    for half, step in ((LOCK1_HALF, LOCK1_STEP), (LOCK2_HALF, LOCK2_STEP)):
        tag = "LOCK1" if half == LOCK1_HALF else "LOCK2"
        grid = np.arange(to0 - half, to0 + half + step, step)
        for i, x in enumerate(grid):
            p1 = pri_at(float(x))
            if p1 is None:
                line = "%s[%d] To=%.7f: C++ call failed" % (tag, i, float(x))
            else:
                line = "%s[%02d] To=%.7f: pri=%.6f |dPri|=%.4f" % (
                    tag, i, float(x), p1, abs(p1 - target))
                if best is None or abs(p1 - target) < best[1]:
                    best = (float(x), abs(p1 - target), p1)
            log.append(line)
            print("   " + line, flush=True)
        if best is not None and best[1] <= LOCK_TOL:
            break
    if best is None:
        log.append("lock scan FAILED: no C++ point succeeded")
        return to0, None, log
    to_best, _, pri_best = best
    return to_best, {"pri": pri_best}, log


def ih_engine(tfile: str, p_eff: float, to: float) -> dict:
    """Full in-house engine on a TEC trpzdfit file (same page path).

    Uses the in-house production entry point (``make_modshift_page``) with
    the file's own trapezoid model column, so all 11 TEC-row stats are
    available for the apples-to-apples comparison.
    """
    import modshift_page as mp
    a = np.loadtxt(tfile)
    t, f, m = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
    full = mp.make_modshift_page(
        t, f, model=m, period=p_eff, epoch=to,
        out_pdf=os.path.join(WORKDIR, "ih_engine_page.pdf"))
    return {
        "pri": full["sigpri"], "sec": full["sigsec"], "ter": full["sigter"],
        "pos": full["sigpos"], "oe": full["sigoe"], "dmm": full["dmm"],
        "shape": full["shape"], "lr": full["siglr"], "fa1": full["sigfa1"],
        "fa2": full["sigfa2"], "fred": full["fred"],
        "nintrans": full["nintrans"], "chi2inlow": full["chi2inlow"],
    }


def ih_production(jobdir_arts: str, page: str) -> dict:
    """In-house production stats (framefix batch) for a TCE page.

    Empty dict when the production run dir does not exist (e.g. the
    out-of-batch extended sample, which has no earlier production run).
    """
    if not os.path.isdir(jobdir_arts):
        return {}
    for f in sorted(os.listdir(jobdir_arts)):
        if f.startswith("modshift_") and f.endswith("_%s.stats.json" % page):
            d = json.load(open(os.path.join(jobdir_arts, f)))
            st = d.get("stats", {})
            return {
                "pri": st.get("sigpri"), "sec": st.get("sigsec"),
                "ter": st.get("sigter"), "pos": st.get("sigpos"),
                "oe": st.get("sigoe"), "lr": st.get("siglr"),
                "fred": st.get("fred"),
            }
    return {}


def load_prior() -> dict:
    """Previously completed (tic, run, page) results, for resuming.

    Pages already verified in an earlier run are carried over unchanged,
    so only skipped or never-attempted pages are re-run.
    """
    if not os.path.exists(OUT):
        return {}
    try:
        with open(OUT) as fh:
            recs = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for rec in recs:
        for page, pd in (rec.get("pages") or {}).items():
            if (isinstance(pd, dict) and "skip" not in pd
                    and pd.get("ih_engine")):
                key = (rec["tic"], rec.get("pn", 1), rec["run"])
                out.setdefault(key, {})[page] = pd
    return out


def save(results: list) -> None:
    """Persist partial progress atomically so a crash never loses pages."""
    tmp = OUT + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(results, fh, indent=1)
    os.replace(tmp, OUT)


def main() -> None:
    rows = list(csv.DictReader(open(CSVF)))
    rows = [r for r in rows if r.get("mode", "2min") == "2min"]
    prior = load_prior()
    results = []
    for r in rows:
        tic16 = r["target_id"].zfill(16)
        lab = r["sector_run"]
        pn = int((r.get("planet") or "").strip() or 1)
        jd = jobdir_of(tic16, lab, pn)
        # in-house production batch dir for the fit-gap column
        ih_art = os.path.join(
            REPO, "runs", "archive", "inhouse_15tce_2026-10-26_framefix",
            "%s_S%s_2min" % (tic16, lab),
        )
        p_seed, to_seed = seed_params(jd)
        rec = {"tic": tic16, "pn": pn, "run": lab,
               "P_seed": p_seed, "To_seed": to_seed, "pages": {}}
        results.append(rec)
        if not np.isfinite(p_seed):
            for page, _idx in (("med", 1), ("alt", 2)):
                rec["pages"][page] = {"skip": "chain never reached the "
                                              "fit stage (flux-triage "
                                              "reject?)"}
            save(results)
            continue
        for page, idx in (("med", 1), ("alt", 2)):
            done = prior.get((tic16, pn, lab), {}).get(page)
            if done is not None:
                rec["pages"][page] = done
                print("== %s %s: RESUMED (already complete)" % (tic16, page),
                      flush=True)
                continue
            ora = oracle_row(jd, page, tic16, pn)
            if ora is None or not os.path.exists(
                    os.path.join(jd, "modshift")):
                rec["pages"][page] = {"skip": "missing oracle/jobdir"}
                save(results)
                continue
            tfile = trpz_file(tic16, lab, idx, pn)
            a = np.loadtxt(tfile)
            try:
                p_fit, to_fit = estimate_fit(a, p_seed)
            except ValueError as exc:
                rec["pages"][page] = {"skip": "trapezoid: %s" % exc}
                print("== %s %s: SKIP %s" % (tic16, page, exc), flush=True)
                save(results)
                continue
            print("== %s %s: P_fit=%.9f To_fit=%.9f "
                  "(seed %.9f/%.9f) C++ run ..." % (
                      tic16, page, p_fit, to_fit, p_seed, to_seed),
                  flush=True)
            c0 = cpp_asrun(jd, tfile, p_fit, to_fit, tic16)
            if c0 is None:
                rec["pages"][page] = {"skip": "asrun failed"}
                save(results)
                continue
            locklog: list = []
            if abs(c0["pri"] - float(ora["pri"])) > LOCK_TOL:
                to_fit, cstar_pri, locklog = lock_to(
                    jd, tfile, p_fit, to_fit, float(ora["pri"]), tic16)
                if cstar_pri is None:
                    locklog.append(
                        "lock scan found nothing; keeping first fit")
                    print("   WARN: lock scan found no successful C++ "
                          "point; keeping first fit", flush=True)
                else:
                    print("   locked To (%.6f): pri diff now %.4f" % (
                        to_fit,
                        abs(cstar_pri["pri"] - float(ora["pri"]))),
                        flush=True)
                    c0 = cpp_asrun(jd, tfile, p_fit, to_fit, tic16) or c0
            t0 = time.time()
            ih = ih_engine(tfile, p_fit, to_fit)
            print("   in-house engine done (%.1fs): pri=%.6f" % (
                time.time() - t0, ih["pri"]), flush=True)
            ihp = ih_production(ih_art, page)
            rec["pages"][page] = {
                "npts": int(a.shape[0]),
                "P_fit": p_fit, "To_fit": to_fit, "lock_log": locklog,
                "oracle": {k: float(v) for k, v in ora.items()},
                "cpp": {k: (float(v) if isinstance(v, (int, float)) else v)
                        for k, v in c0.items()},
                "ih_engine": {k: (float(v) if isinstance(v, (int, float))
                                  else v) for k, v in ih.items()},
                "ih_production": ihp,
            }
            save(results)

    with open(OUT, "w") as fh:
        json.dump(results, fh, indent=1)

    print("\n" + "=" * 108)
    print("%-16s %-4s  %-9s %-9s %-9s  %-9s %-7s  %s" % (
        "tic", "pg", "oracle_pri", "C++pri", "IH_pri", "pri_gap",
        "fit_gap", "engine max|d| over common stats"))
    for rec in results:
        for page, d in rec["pages"].items():
            if "skip" in d:
                print("%-16s %-4s  SKIP %s" % (rec["tic"], page, d["skip"]))
                continue
            op, cp, ihp = (d["oracle"]["pri"], d["cpp"]["pri"],
                           d["ih_engine"]["pri"])
            i_pro = d["ih_production"].get("pri")
            f_d = (i_pro - op) if i_pro is not None else float("nan")
            # IH returns the full 11-stat row via make_modshift_page;
            # compare on the stats present in both.
            gaps = {}
            for k in ROW_ORDER:
                if k in d["cpp"] and k in d["ih_engine"]:
                    gaps[k] = d["ih_engine"][k] - d["cpp"][k]
            mg = max(abs(v) for v in gaps.values())
            kmax = max(gaps, key=lambda k: abs(gaps[k]))
            print("%-16s %-4s  %-9.4f %-9.4f %-9.4f  %-9.4f %+7.3f  %9.4f"
                  " (%s, %d/%d stats)" % (
                      rec["tic"], page, op, cp, ihp, ihp - cp, f_d, mg,
                      kmax, len(gaps), len(ROW_ORDER)))
    print("\nresults -> %s" % OUT)


if __name__ == "__main__":
    main()
