#!/usr/bin/env python
"""Probe: which ``_do_shift`` chi2-band branch does each TAT half hit?

For every TCE/page in the seeded 15-TCE anchor batch, split the folded
curve the same way as ``inhouse/modshift_page.py::_tat`` (left =
phase <= 0 or phase > 0.5; right = 0 < phase <= 0.5) and re-run the
``_do_shift`` gate scan (``modshift_page.py``, PARITY CRITICAL block)
on each half with outlier-keep applied, to determine which chi2 branch
executes:

  normal            0 <= s < e : in-transit model terms (sane path)
  s = -1            s < 0      : the one-sided case -- C++'s inner loop
                                 starts at j=-1 (reads data[-1], an OOB
                                 global that is zero in practice); the
                                 in-house engine takes that j=-1 term
                                 without the OOB read
  empty / overlap   s >= e     : empty in-transit loop; the before and
                                 after flat windows overlap (double
                                 counted)

On the anchored batch the RIGHT half always lands in the s = -1 branch
(entry gate fires at j=0 because the first sorted point is already
in-transit; egress gate fires at the first OOT point, so e > 0).

Read-only: nothing is written.
"""

import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
sys.path.insert(0, os.path.join(REPO, "tests", "agent"))
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import engine_check_all_15tce as ec  # noqa: E402
import modshift_page as mp  # noqa: E402

WINDOW = 0.02043981  # modshift_page.py (C++ L602 fixed detrenddur, days)


def half_branch(tic16: str, lab: str, idx: int) -> dict:
    """Gate-branch (s, e) for the TAT left/right halves of one page."""
    f = ec.trpz_file(tic16, lab, idx)
    a = np.loadtxt(f)
    t, fl, m = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
    p0, _ = ec.seed_params(ec.jobdir_of(tic16, lab))
    p, to = ec.estimate_fit(a, p0)
    geom = mp._center_and_geometry(t, fl, m, p, to)
    pu = mp._phase_c_unit(t, p, geom["epoch"])
    left = (pu <= 0.0) | (pu > 0.5)
    right = (pu > 0.0) & (pu <= 0.5)
    hw = 0.5 * geom["duration"]
    out = {}
    for name, sel in (("left", left), ("right", right)):
        tr = t[sel]
        fr = geom["flux_rel"][sel]
        mr = geom["model_rel"][sel]
        ph = p * mp._phase_c_unit(tr, p, geom["epoch"])
        order = np.argsort(ph)
        fr, mr, ph = fr[order], mr[order], ph[order]
        mr = mr * mp._scale(fr, mr)
        resid = fr - mr
        keep = mp._outlier_keep(resid, ph, WINDOW)
        fr, mr, ph = fr[keep], mr[keep], ph[keep]
        n = int(ph.size)
        sw1, s, e = 0, 0, 0
        for j in range(n):
            if sw1 == 0 and ph[j] > -hw:
                s = j - 1
                sw1 = 1
            if sw1 == 1 and abs(ph[j]) > hw:
                e = j
                sw1 = 2
        if 0 <= s < e:
            b = "normal (in-transit model terms)"
        elif s < 0:
            b = "s=-1 (one-sided; C++ data[-1] -> 0 in practice)"
        else:
            b = "s>=e (empty in-transit loop; flat overlap)"
        out[name] = "n=%d s=%d e=%d -> %s" % (n, s, e, b)
    return out


def main() -> None:
    tcs = [d for d in sorted(os.listdir(ec.CHAIN))
           if re.match(r"^0+\d+_p1_S.+_2min$", d)]
    for ticlab in tcs:
        m = re.match(r"^(.+)_p1_S(.+)_2min$", ticlab)
        tic, lab = m.group(1), m.group(2)
        for page, idx in (("med", 1), ("alt", 2)):
            try:
                r = half_branch(tic, lab, idx)
            except (FileNotFoundError, OSError) as exc:
                print("%s %-3s FILE MISSING (%s)" % (tic, page, exc))
                continue
            print("%s %-3s | %s | %s" % (tic, page, r["left"], r["right"]))


if __name__ == "__main__":
    main()
