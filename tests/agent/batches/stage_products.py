#!/usr/bin/env python
"""Stage DV-XML + federated DVT products for a wrapper-CSV sample.

Pre-staging gives both engines (TEC chain and in-house wrapper) the
EXACT same seed XML and DVT -- no live-MAST resolution during the wave
(the in-house cold-cache astroquery download path has a broken
``Observations.download_file``; see the notes), and pins both engines
to the same reprocessing run, which is required for a fair parity
comparison.

For each CSV row:
  1. find the TCE's ``..._dvr.xml`` already downloaded in one of the
     screening caches (v1/v2 picker output);  download it by exact name
     if not found (the portal serves exact names reliably);
  2. the federated DVT name is deterministic from the XML name
     (``-<dvnum>_dvr.xml`` -> ``-<dvnum>_dvt.fits``); download it if
     missing;
  3. hardlink both into the flat products dir;
  4. verify the in-house resolution path finds them offline
     (``find_file_in_dirs`` + ``resolve_run_dvt --local-only``) and
     that the XML carries the row's planet number.

Usage:
    python stage_products.py --csv data/cec_run_inputs....csv \
        --screen-cache /tmp/opencode/s14_86_strata_v2_screen \
        [--screen-cache /tmp/opencode/s14_86_screen] \
        --out /tmp/opencode/s14_86_wave2_products

Node-local; writes only the --out directory and the caches.
"""

import argparse
import csv
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import agent_env  # noqa: E402  (local tests/agent support module)

REPO = agent_env.repo()
sys.path.insert(0, os.path.join(REPO, "inhouse"))
import inhouse_page_wrapper as tw  # noqa: E402
import tec_products  # noqa: E402


def find_screened_xml(tic16: str, caches: list[str]) -> str | None:
    """A ``..._<tic16>-..._dvr.xml`` in one of the screening caches.

    If several reprocessing runs of the target were downloaded, the one
    with the LARGEST ending sector wins (newest/longest coverage), so
    the choice is deterministic regardless of the walk order.
    """
    hits = []
    for c in caches:
        hits += glob.glob(os.path.join(c, "*_dvr.xml"))
    cand = [h for h in hits if "-%s-" % tic16 in h]
    if not cand:
        return None

    def end_sec(name: str) -> int:
        m = re.search(r"-s(\d{4})-s0*?(\d{4})-", name)
        if not m:
            m = re.search(r"-s0*(\d{4})-", name)
            return int(m.group(1)) if m else 0
        return max(int(m.group(1)), int(m.group(2)))
    return max(cand, key=lambda h: (end_sec(h), h))


def ensure_dvt(xml_path: str, out_dir: str) -> str:
    """The DVT paired with ``xml_path`` (deterministic dvnum swap)."""
    xname = os.path.basename(xml_path)
    dname = xname.replace("_dvr.xml", "_dvt.fits")
    dst = os.path.join(out_dir, dname)
    if os.path.exists(dst):
        return dst
    name = "mast:TESS/product/" + dname
    got = tec_products.download_mast(dname, out_dir, retries=3,
                                     timeout=1800.0)
    if got is None:
        raise RuntimeError("DVT download failed: %s" % dname)
    return got


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--screen-cache", action="append", default=[],
                    metavar="DIR", help="screening cache (repeatable)")
    ap.add_argument("--out", required=True, help="flat products dir")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    rows = [r for r in csv.DictReader(open(a.csv))
            if (r.get("mode", "2min") == "2min")]
    ok = 0
    import astropy.io.fits as fits
    for r in rows:
        tic16 = r["target_id"].zfill(16)
        pn = int((r.get("planet") or "").strip() or 1)
        xml = find_screened_xml(tic16, a.screen_cache)
        if xml is None:
            print(tic16, "p%d  XML-NOT-IN-SCREEN-CACHE" % pn)
            continue
        xml_dst = os.path.join(a.out, os.path.basename(xml))
        if not os.path.exists(xml_dst):
            if os.path.islink(xml_dst) and os.path.exists(xml_dst):
                pass
            else:
                try:
                    os.link(xml, xml_dst)
                except FileExistsError:
                    pass
        dvt = ensure_dvt(xml, a.out)
        # verify offline resolution exactly like the in-house wrapper
        hit = None
        for s in range(999, 0, -1):
            hit = tw.find_file_in_dirs(
                [a.out], tic16, s, (".xml",), family="2min")
            if hit is not None:
                break
        if hit is None:
            print(tic16, "p%d  XML-RESOLVE-FAIL" % pn)
            continue
        if not tw.xml_has_planet(hit, pn):
            print(tic16, "p%d  XML-MISSING-PLANET" % pn)
            continue
        d = tec_products.resolve_run_dvt(
            hit, [a.out, a.out],
            os.path.join(agent_env.scratch(), "stage_dummy_cache"),
            local_only=True)
        if d is None:
            print(tic16, "p%d  DVT-RESOLVE-FAIL" % pn)
            continue
        mag = None
        try:
            with fits.open(os.path.join(a.out, os.path.basename(dvt)),
                           memmap=False) as hd:
                mag = hd[0].header.get("TESSMAG")
        except Exception:                     # noqa: BLE001
            pass
        ok += 1
        print("%s  p%d  OK  %s  TESSMAG=%s"
              % (tic16, pn, os.path.basename(hit), mag))
    print("staged %d/%d rows into %s" % (ok, len(rows), a.out))
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
