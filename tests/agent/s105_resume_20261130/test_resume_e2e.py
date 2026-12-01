#!/usr/bin/env python3
"""End-to-end ``--resume`` test on synthetic job folders (offline).

Builds a fake run dir with 5 TCEs:
  A  both pages ok            -> resumed, status ok, stats row in CSV
  B  alt ok / med declined    -> resumed, status ok, per-page med decline
  C  both declined            -> resumed, status declined, no CSV row
  D  alt pdf only (no med, no decl record) -> INCOMPLETE: must re-run
  E  empty folder             -> INCOMPLETE (no folder even)
Runs the wrapper with --nproc 1 --resume --local-only and asserts the full
finalization still happens: summary.json has all 5 results, summary.md has
the resumed-jobs note, modshift_stats.csv has rows for A + B from disk,
``_report_one`` did not crash on wall_s=None, and the exit code reflects
D/E failing their (offline) product resolution.
"""
from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
PY = os.path.join(REPO, ".venv", "bin", "python")

TICS = {  # planet 1 each; distinct fake TICs
    "A": "1000000000000001",
    "B": "1000000000000002",
    "C": "1000000000000003",
    "D": "1000000000000004",
    "E": "1000000000000005",
}
STAT_DOC = {
    "label": "synthetic", "period_days": 1.0, "epoch_days": 3000.0,
    "epoch_reference": "synthetic", 
    "fit": {"depth": 0.01, "To": 3000.1},
    "stats": {"sigpri": 1.0, "sigsec": 1.0, "sigter": 1.0, "sigpos": 1.0,
              "sigfa1": 1.0, "sigfa2": 1.0, "fred": 1.0,
              "sigpri_sigter": 1.0, "sigpri_sigpos": 1.0,
              "sigsec_sigter": 1.0, "sigsec_sigpos": 1.0, "sigoe": 1.0,
              "dmm": 0.1, "shape": 0.1, "siglr": 1.0},
    "flags": [], "flags_red": [], "pdf": "synthetic",
    "config_source": "synthetic", "config": {},
}


def job_dir(root: str, tic: str) -> str:
    return os.path.join(root, "targets", "%s_S99_2min" % tic)


def stem(tic: str, det: str) -> str:
    return "modshift_%s_01_S99_2min_%s" % (tic, det)


def main() -> int:
    tmp = tempfile.mkdtemp(dir="/tmp/opencode", prefix="resume_e2e_")
    root = os.path.join(tmp, "run_root")
    os.makedirs(root, exist_ok=True)
    failures: list[str] = []

    def check(name: str, cond: bool) -> None:
        print(("PASS  " if cond else "FAIL  ") + name)
        if not cond:
            failures.append(name)

    def mk(tic: str) -> str:
        j = job_dir(root, tic)
        os.makedirs(j, exist_ok=True)
        return j

    # A: both pages ok
    jA = mk(TICS["A"])
    for det in ("alt", "med"):
        open(os.path.join(jA, stem(TICS["A"], det) + ".pdf"), "w").close()
        stats = os.path.join(jA, stem(TICS["A"], det) + ".stats.json")
        with open(stats, "w") as fh:
            json.dump(STAT_DOC, fh)
    # B: alt ok, med declined
    jB = mk(TICS["B"])
    open(os.path.join(jB, stem(TICS["B"], "alt") + ".pdf"), "w").close()
    with open(os.path.join(jB, stem(TICS["B"], "alt") + ".stats.json"), "w") as fh:
        json.dump(STAT_DOC, fh)
    with open(os.path.join(jB, stem(TICS["B"], "med") + ".declined.json"), "w") as fh:
        json.dump({"reason": "synthetic med decline"}, fh)
    # C: both declined
    jC = mk(TICS["C"])
    for det in ("alt", "med"):
        with open(os.path.join(jC, stem(TICS["C"], det) + ".declined.json"), "w") as fh:
            json.dump({"reason": "synthetic %s decline" % det}, fh)
    # D: incomplete: alt pdf but med absent + no decline record
    jD = mk(TICS["D"])
    open(os.path.join(jD, stem(TICS["D"], "alt") + ".pdf"), "w").close()
    with open(os.path.join(jD, stem(TICS["D"], "alt") + ".stats.json"), "w") as fh:
        json.dump(STAT_DOC, fh)
    # E: empty folder (page absent, no decline record)
    os.makedirs(job_dir(root, TICS["E"]), exist_ok=True)

    # CSV
    csv_path = os.path.join(tmp, "tces.csv")
    with open(csv_path, "w") as fh:
        fh.write("uid,target_id,sector_run,mode\n")
        for k in ("A", "B", "C", "D", "E"):
            t = TICS[k]
            fh.write("%s-1-S99,%s,99,2min\n" % (t, t))

    cmd = [PY, "-m", "inhouse.inhouse_page_wrapper",
           "--resume", "--local-only", "--nproc", "1",
           "--csv", csv_path, "--workdir", root,
           "--cache-dir", os.path.join(tmp, "cache")]
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True,
                          timeout=300)
    out, err = proc.stdout, proc.stderr

    # --- summary.json ---
    check("exit code 1 (D/E error out offline)", proc.returncode == 1)
    sp = os.path.join(root, "summary.json")
    check("summary.json written", os.path.exists(sp))
    summary = json.load(open(sp))
    res = {(r["tic"], r["planet"]): r for r in summary["results"]}
    check("summary has all 5 jobs", len(res) == 5)
    a = res.get((TICS["A"], 1))
    b = res.get((TICS["B"], 1))
    c = res.get((TICS["C"], 1))
    d = res.get((TICS["D"], 1))
    e = res.get((TICS["E"], 1))
    check("A resumed+ok, wall_s null, resumed_from_disk",
          a and a["status"] == "ok" and a.get("wall_s") is None
          and a.get("resumed_from_disk") is True)
    check("A stats present (alt+med) from disk",
          a and set(a.get("stats") or {}) == {"alt", "med"})
    check("B resumed+ok with med declined (per-page)",
          b and b["status"] == "ok" and b["page_status"] == {"alt": "ok", "med": "declined"}
          and (b.get("page_reasons") or {}).get("med") == "synthetic med decline")
    check("C resumed+declined with reasons",
          c and c["status"] == "declined"
          and c.get("decline_reason") in ("synthetic alt decline", "synthetic med decline"))
    check("D fell through and re-ran (error offline, has wall_s float)",
          d and d["status"] == "error" and isinstance(d.get("wall_s"), (int, float))
          and not d.get("resumed_from_disk"))
    check("E fell through and re-ran (error offline)",
          e and e["status"] == "error" and not e.get("resumed_from_disk"))

    # --- summary.md ---
    mdp = os.path.join(root, "summary.md")
    check("summary.md written", os.path.exists(mdp))
    md = open(mdp).read()
    check("report has the resumed-jobs note", "resumed from pre-existing outputs" in md)
    check("report excludes null wall times from averages (no crash)",
          "Average wall time per TCE" in md)

    # --- run.config.yaml ---
    check("run.config.yaml written", os.path.exists(os.path.join(root, "run.config.yaml")))

    # --- modshift_stats.csv ---
    scv = os.path.join(root, "modshift_stats.csv")
    check("modshift_stats.csv written", os.path.exists(scv))
    with open(scv) as fh:
        text = fh.read()
    data_rows = [l for l in text.splitlines() if l and not l.startswith("#")]
    rdr = list(csv.DictReader(io.StringIO("\n".join(data_rows))))
    csv_tics = {r["tic"] for r in rdr}
    check("stats CSV has rows for A and B (resumed, from on-disk stats.json)",
          csv_tics == {TICS["A"], TICS["B"]})
    rowA = [r for r in rdr if r["tic"] == TICS["A"]][0]
    check("stats CSV A alt_pri populated", rowA.get("alt_pri", "") == "1")
    check("stats CSV A med_pri populated", rowA.get("med_pri", "") == "1")

    # --- _report_one printed wall "-" for resumed jobs (no None-format crash) ---
    check("progress lines present for all 5 jobs",
          all("[%d/5]" % i in out for i in range(1, 6)))

    print()
    shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print("FAILURES: %d" % len(failures))
        for f in failures:
            print("  - " + f)
        print("---- last 30 lines of stdout ----")
        print("\n".join(out.splitlines()[-30:]))
        print("---- last 15 lines of stderr ----")
        print("\n".join(err.splitlines()[-15:]))
        return 1
    print("ALL OK: --resume end-to-end (synthetic)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
