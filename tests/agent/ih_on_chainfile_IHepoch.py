#!/usr/bin/env python
"""In-house DO_SHIFT engine on the CHAIN trpzdfit files at the in-house
production (P_IH, To_IH) epochs -- completes the engine-vs-fit-stage split
for the large pri residuals.

Pairs (tic16, lab, page, P, To):
  347538174 S14-86 alt  6.802646186  2698.971860576   (engine gap +0.862?)
  277507814 S14-86 med  0.616695299  1711.5293108015  (engine +0.247)
  277507814 S14-86 alt  0.616695299  1711.5292869984  (engine +0.282)
  38680052  S1-69  med  0.674349772  2036.441024127   (engine +0.076)
  38680052  S1-69  alt  0.674349772  2036.441028177   (engine +0.064)
"""

import json
import os
import sys

REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
sys.path.insert(0, os.path.join(REPO, "inhouse"))

import numpy as np  # noqa: E402
import modshift_page as mp  # noqa: E402

PAIRS = [
    ("0000000347538174", "14-86", "alt", 6.802646186, 2698.971860576),
    ("0000000277507814", "14-86", "med", 0.616695299, 1711.5293108015),
    ("0000000277507814", "14-86", "alt", 0.616695299, 1711.5292869984),
    ("0000000038680052", "1-69", "med", 0.674349772, 2036.441024127),
    ("0000000038680052", "1-69", "alt", 0.674349772, 2036.441028177),
]
IDX = {"med": 1, "alt": 2}
STATS = ("pri", "lr", "pos", "sec", "ter", "oe")

out = {}
for tic16, lab, page, p, to in PAIRS:
    f = os.path.join(
        REPO, "runs", "archive", f"tec_chain_15tce_seeded_2026-10-26",
        f"{tic16}_p1_S{lab}_2min", "artifacts", "spocvet",
        f"sector{lab}", "S-1", str(int(tic16) // 1000),
        f"tess_trpzdfit_{tic16}_01_{IDX[page]}.txt")
    a = np.loadtxt(f)
    t, fl, m = a[:, 0], 1.0 + a[:, 1], 1.0 + a[:, 2]
    r = mp.make_modshift_page(t, fl, model=m, period=p, epoch=to,
                              out_pdf="/tmp/opencode/ih_chainfile_%s_%s.pdf"
                              % (tic16[-6:], page))
    rec = {s: (r.get("sig" + s) or r.get(s)) for s in STATS}
    rec = {s: (v if v is not None else 0.0) for s, v in rec.items()}
    print(f"== IH-on-chain-file {tic16} {page} @ (P={p}, To={to}): "
          + " ".join(f"{s}={rec[s]:.4f}" for s in STATS), flush=True)
    out[f"{tic16}_{page}"] = rec

with open("/tmp/opencode/ih_on_chainfile_at_IHepoch.json", "w") as fh:
    json.dump(out, fh, indent=1)
print("WROTE /tmp/opencode/ih_on_chainfile_at_IHepoch.json")
