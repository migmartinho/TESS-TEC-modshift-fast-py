#!/usr/bin/env python
"""F2/F5/F15/F16/F26 -- DV product acquisition (ratified 2026-11-20).

Locks the ratified Group-2 product-acquisition rules, fully OFFLINE:

F2  -- "newer" = the dvnum near the END of the 2-min DV product name; the
       DV XML and DV-TCE FITS SHARE that dvnum (a pair); a LOCAL seed XML
       older than the portal's newest run reprocessing is KEPT by default
       (+ a dvnum-stale note) and UPGRADED only with --use-latest-dv-products;
       the FFI family has no dvnum (fixed _tess_v1_ version) so the check
       does not apply; a portal blip skips the check.  Also: product_dvnum,
       run_dvt_name pairing (2-min + FFI official _tess_v1_ + legacy),
       and the FFI _tess_v1_ candidate grammar.
F5  -- fetch_dvxml threads the family (no more hardcoded "2min").
F15 -- a still-EMPTY MAST portal result is returned but NOT cached (the next
       lookup re-queries); a populated result IS cached.
F16 -- downloads land in the per-TIC layout <cache>/tess_phot_<tic16>/.
F26 -- concurrent downloads of the SAME product are serialized: exactly one
       downloader per file, unique in-flight names, complete file at the end,
       no .part litter (local HTTP server + 16 threads).

Run: ``python tests/agent/testing/test_product_acquisition_g2.py``
"""

import http.server
import os
import shutil
import sys
import tempfile
import threading
import types

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   os.pardir, os.pardir, os.pardir))
sys.path.insert(0, os.path.join(ROOT, "inhouse"))

import tec_products as tp  # noqa: E402
import inhouse_page_wrapper as w  # noqa: E402
import modshift_tess as drv  # noqa: E402

FAILS: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print("%-4s %-72s %s" % ("OK" if ok else "FAIL", label, detail))
    if not ok:
        FAILS.append(label)


# ---------------------------------------------------------------------------
# A real population seed XML (dvnum 971, planet 1) for the wrapper scenarios
# ---------------------------------------------------------------------------
XML_DIR = os.path.join(ROOT, "runs/tec/tec_asis_2tce_20261113/jobs",
                       "0000000102161004_p1_S14-86_2min/spoc-data/sector-014-086",
                       "dv-results")
SEED_XML = os.path.join(XML_DIR,
                        "tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.xml")

# ---------------------------------------------------------------------------
# F2 -- version-token helpers
# ---------------------------------------------------------------------------
print("== F2: product_dvnum (the dvnum is a 2-min concept; FFI has none) ==")
check("2min XML dvnum", tp.product_dvnum(
    "tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.xml") == 971)
check("2min FITS dvnum", tp.product_dvnum(
    "tess2019199201929-s0014-s0086-0000000102161004-00971_dvt.fits") == 971)
check("2min dvnum width 5 (production 00971)", tp.product_dvnum(
    "tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.xml") == 971)
check("FFI v1 XML -> None", tp.product_dvnum(
    "hlsp_tess-spoc_tess_phot_0000000034123456-s0056-s0069_tess_v1_dvr.xml") is None)
check("FFI v1 FITS -> None", tp.product_dvnum(
    "hlsp_tess-spoc_tess_phot_0000000034123456-s0036-s0036_tess_v1_dvt.fits") is None)
check("2-min LC -> None (lcnum is a different token)", tp.product_dvnum(
    "tess2025101123456-s0050-0000000064214215-0512-s_lc.fits") is None)
check("internal name -> None", tp.product_dvnum("modshift_tic_p1_S14-86_alt.pdf") is None)

print("\n== F2: run_dvt_name pairing (the DV XML and FITS share the dvnum) ==")
check("2-min pair", tp.run_dvt_name(
    "tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.xml")
    == "tess2019199201929-s0014-s0086-0000000102161004-00971_dvt.fits")
check("FFI official v1 pair", tp.run_dvt_name(
    "hlsp_tess-spoc_tess_phot_0000000034123456-s0056-s0069_tess_v1_dvr.xml")
    == "hlsp_tess-spoc_tess_phot_0000000034123456-s0056-s0069_tess_v1_dvt.fits")
check("FFI v1 .gz pair", tp.run_dvt_name(
    "hlsp_tess-spoc_tess_phot_0000000034123456-s0036-s0036_tess_v1_dvr.xml.gz")
    == "hlsp_tess-spoc_tess_phot_0000000034123456-s0036-s0036_tess_v1_dvt.fits")
check("FFI legacy attached pair", tp.run_dvt_name(
    "hlsp_tess-spoc_tess_phot_0000000064214215-s0050_0050dvr.xml")
    == "hlsp_tess-spoc_tess_phot_0000000064214215-s0050_0050dvt.fits")
check("non-XML input -> None", tp.run_dvt_name(
    "tess2019199201929-s0014-s0086-0000000102161004-00971_dvt.fits") is None)

print("\n== F2: FFI _tess_v1_ candidate grammar (official first, legacy last) ==")
c = tp.mast_name_candidates("0000000034123456", 36, "xml", family="ffi")
check("FFI xml candidate[0] = v1 grammar",
      c[0] == "hlsp_tess-spoc_tess_phot_0000000034123456-s0036-s0036_tess_v1_dvr.xml",
      str(c))
c = tp.mast_name_candidates("0000000034123456", 36, "fits", family="ffi")
check("FFI fits candidate[0] = v1 dvt",
      c[0] == "hlsp_tess-spoc_tess_phot_0000000034123456-s0036-s0036_tess_v1_dvt.fits",
      str(c))

print("\n== F2: mast_newest_dvnum (portal list -> largest dvnum of the exact run) ==")
_PORTAL = [
    {"obs_id": "t-1", "products": [
        {"filename": "tess2019199201929-s0014-s0086-0000000102161004-00850_dvr.xml"},
        {"filename": "tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.xml"},
        {"filename": "tess2019199201929-s0014-s0086-0000000102161004-00971_dvt.fits"},
        {"filename": "tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.pdf"},
        # a DIFFERENT run (single-sector token) must not count for run 14-86
        {"filename": "tess2022190092448-s0054-s0054-0000000102161004-00645_dvr.xml"},
        # FFI product: no dvnum
        {"filename": "hlsp_tess-spoc_tess_phot_0000000102161004-s0036-s0036_tess_v1_dvr.xml"},
    ]},
]
tp._TIC_OBS_CACHE.clear()
_real_obs_fn = tp.mast_tic_observations  # type: ignore[assignment]
try:
    tp.mast_tic_observations = (  # type: ignore[assignment]
        lambda tic16: _PORTAL if "102161004" in str(tic16) else [])  # offline
    check("newest dvnum of run 14-86 == 971",
          tp.mast_newest_dvnum("0000000102161004", 14, 86) == 971)
    check("family=2min filter also 971",
          tp.mast_newest_dvnum("0000000102161004", 14, 86, family="2min") == 971)
    check("family=ffi -> None (no dvnum in FFI names)",
          tp.mast_newest_dvnum("0000000102161004", 14, 86, family="ffi") is None)
    check("different run (54-54) -> its own dvnum 645",
          tp.mast_newest_dvnum("0000000102161004", 54, 54) == 645)
    check("unknown TIC -> None",
          tp.mast_newest_dvnum("0000000999999999", 14, 86) is None)
finally:
    tp.mast_tic_observations = _real_obs_fn  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# F2 -- wrapper decision: local XML vs portal newest (run_one_page, offline)
# ---------------------------------------------------------------------------
print("\n== F2: wrapper decision (default keep+note / upgrade / FFI skip / blip) ==")


def _base_task(workdir: str, use_latest: bool, mode: str = "2min") -> dict:
    return {
        "tic": "102161004", "planet": 1,
        "run_start": 14, "run_end": 86, "run_label": "14-86", "mode": mode,
        "sectors": None,
        "cache_dir": os.path.join(workdir, "cache"),
        "fits_dirs": [], "xml_dirs": [XML_DIR],
        "workdir": workdir, "label": "probe",
        "local_only": False, "retries": 1, "timeout_s": 60,
        "config_path": None, "use_latest_dv": use_latest,
    }


def _run_scenario(label: str, use_latest: bool, mode: str,
                  newest: object) -> dict:
    workdir = tempfile.mkdtemp(prefix="g2f2_")
    task = _base_task(workdir, use_latest, mode)
    import tec_products as _tp
    import inhouse_page_wrapper as _w
    # save + restore so later sections see the REAL download/resolve code
    saved = {
        "newest": _tp.mast_newest_dvnum,
        "rsv": _tp.resolve_run_dvt,
        "rrp": _tp.resolve_run_product,
        "dm": _tp.download_mast,
    }
    try:
        _tp.mast_newest_dvnum = (
            (lambda *a, **k: (_ for _ in ()).throw(newest()))
            if (isinstance(newest, type) and issubclass(newest, BaseException))
            else
            (lambda *a, **k: (_ for _ in ()).throw(newest))
            if isinstance(newest, BaseException)
            else (lambda *a, **k: newest))
        # force the DVT step to a clean setup error AFTER the F2 decision, so
        # the driver (and the network) are never touched
        _tp.resolve_run_dvt = (lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError("probe: dvt step (expected)")))
        # F2-upgrade path pieces (only exercised when use_latest + newer exists)
        _tp.resolve_run_product = lambda *a, **k: (
            "tess2019199201929-s0014-s0086-0000000102161004-00999_dvr.xml")
        _tp.download_mast = lambda name, dest_dir, **k: SEED_XML
        result = _w.run_one_page(task)
        shutil.rmtree(workdir, ignore_errors=True)
        return result
    finally:
        _tp.mast_newest_dvnum = saved["newest"]
        _tp.resolve_run_dvt = saved["rsv"]
        _tp.resolve_run_product = saved["rrp"]
        _tp.download_mast = saved["dm"]


_r = _run_scenario("default: keep local + dvnum-stale note", False, "2min", 999)
notes = "; ".join(_r.get("notes", []))
check("F2 default: dvnum-stale note recorded", "dvnum-stale" in notes, notes)
check("F2 default: local seed kept",
      os.path.basename(_r.get("seed_xml", "")) == "tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.xml",
      _r.get("seed_xml", ""))
check("F2 default: status is still the (expected) DVT setup error",
      _r.get("status") == "error", str(_r.get("status")))

_r = _run_scenario("flag: upgrade to portal newest", True, "2min", 999)
notes = "; ".join(_r.get("notes", []))
check("F2 flag: dvnum-upgraded note recorded",
      any("dvnum-upgraded 971 -> 999" in n for n in _r.get("notes", [])), notes)
check("F2 flag: seed XML upgraded to the portal product",
      os.path.basename(_r.get("seed_xml", "")) == os.path.basename(SEED_XML),
      _r.get("seed_xml", ""))

_r = _run_scenario("no newer on portal: silent", False, "2min", 971)
check("F2 no-newer: no dvnum note",
      not any("dvnum" in n for n in _r.get("notes", [])), str(_r.get("notes")))

_r = _run_scenario("portal blip: check skipped, no crash", False, "2min",
                   RuntimeError("mast down"))
check("F2 blip: no dvnum note (and job reached the DVT step)",
      not any("dvnum" in n for n in _r.get("notes", [])), str(_r.get("notes")))
check("F2 blip: DVT setup error still reached (job flow intact)",
      _r.get("status") == "error" and "dvt step" in str(_r.get("error", "")),
      str(_r.get("error")))

_r = _run_scenario("FFI mode: dvnum check does not apply", False, "ffi", 999)
check("F2 FFI: no dvnum note (single fixed v1 version)",
      not any("dvnum" in n for n in _r.get("notes", [])), str(_r.get("notes")))

# ---------------------------------------------------------------------------
# F5 -- fetch_dvxml threads the family (no hardcoded "2min")
# ---------------------------------------------------------------------------
print("\n== F5: fetch_dvxml family threading ==")
import astroquery.mast as _am  # noqa: E402


class _NoObs:
    """astroquery stand-in: query returns nothing, get_product_list is empty."""

    @staticmethod
    def query_criteria(**kw):
        return []

    @staticmethod
    def get_product_list(obs):
        return []


_real_obs_f5 = _am.Observations
_captured: dict = {}


def _fake_latest(tic16, sub, sector=None, family=None):
    _captured["family"] = family
    raise RuntimeError("probe: portal down")


_orig_latest = tp.mast_latest_product
try:
    tp.mast_latest_product = _fake_latest  # type: ignore[assignment]
    _am.Observations = _NoObs  # type: ignore[assignment]
    for fam_expect in ("ffi", "2min"):
        _captured.clear()
        try:
            drv.fetch_dvxml("34123456", 36, family=fam_expect)
        except Exception as e:      # noqa: BLE001 - expected: portal+astroquery down
            assert isinstance(e, (RuntimeError, SystemExit)), repr(e)
        except SystemExit:
            pass                    # expected: "no _dvr.xml found"
        check("F5: family=%s forwarded to portal lookup" % fam_expect,
              _captured.get("family") == fam_expect, str(_captured))
    _captured.clear()
    _am.Observations = _NoObs  # type: ignore[assignment]

    def _fake_latest_def(tic16, sub, sector=None, family=None):
        _captured["family"] = family
        raise RuntimeError("probe: portal down")

    tp.mast_latest_product = _fake_latest_def  # type: ignore[assignment]
    try:
        drv.fetch_dvxml("34123456", 36)      # no family given
    except Exception as e:      # noqa: BLE001 - expected
        assert isinstance(e, (RuntimeError, SystemExit)), repr(e)
    except SystemExit:
        pass
    check("F5: default (no --mode) -> 2min lookup",
          _captured.get("family") == "2min", str(_captured))
    # CLI wiring present
    import subprocess
    p = subprocess.run([sys.executable, "inhouse/modshift_tess.py", "--help"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    check("F5: driver --help shows --mode {2min, ffi}",
          p.returncode == 0 and "--mode" in p.stdout and "2min" in p.stdout)
finally:
    tp.mast_latest_product = _orig_latest  # type: ignore[assignment]
    _am.Observations = _real_obs_f5  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# F15 -- empty portal results are NOT cached; populated results ARE
# ---------------------------------------------------------------------------
print("\n== F15: do-not-cache-empty MAST discovery ==")
import astroquery.mast  # noqa: E402  (real package present in the venv)

tp._TIC_OBS_CACHE.clear()
_qc = {"count": 0}


class _EmptyObs:
    @staticmethod
    def query_criteria(**kw):
        _qc["count"] += 1
        return []

    @staticmethod
    def get_product_list(obs):
        return []


class _PopObs:
    @staticmethod
    def query_criteria(**kw):
        _qc["count"] += 1
        return [{"obs_id": "o1", "get": lambda k, d=None: d}]

    @staticmethod
    def get_product_list(obs):
        _qc["count"] += 1
        return [{
            "productFilename": "tess2019199201929-s0014-s0086-0102161004-00971_dvr.xml",
            "size": 1234,
        }]


_real_obs = astroquery.mast.Observations
_real_sleep = tp.time.sleep
try:
    astroquery.mast.Observations = _EmptyObs  # type: ignore[assignment]
    tp.time.sleep = lambda *a: None  # type: ignore[assignment]
    tp._TIC_OBS_CACHE.clear()
    r1 = tp.mast_tic_observations("0000000034123456")
    in_cache = "34123456" in tp._TIC_OBS_CACHE
    r2 = tp.mast_tic_observations("0000000034123456")
    check("F15: empty result returned (both lookups)", r1 == [] and r2 == [])
    check("F15: empty result NOT cached", in_cache is False
          and "34123456" not in tp._TIC_OBS_CACHE,
          "in_cache=%s after2=%s" % (in_cache, "34123456" in tp._TIC_OBS_CACHE))
    check("F15: second lookup RE-QUERIED the portal",
          _qc["count"] >= 10, "portal queries=%d" % _qc["count"])

    astroquery.mast.Observations = _PopObs  # type: ignore[assignment]
    _qc["count"] = 0
    tp._TIC_OBS_CACHE.clear()
    r1 = tp.mast_tic_observations("0000000034123456")
    c1 = _qc["count"]
    r2 = tp.mast_tic_observations("0000000034123456")
    c2 = _qc["count"]
    check("F15: populated result cached",
          "34123456" in tp._TIC_OBS_CACHE and c2 == c1,
          "queries first=%d second=%d" % (c1, c2))
finally:
    astroquery.mast.Observations = _real_obs  # type: ignore[assignment]
    tp.time.sleep = _real_sleep  # type: ignore[assignment]
    tp._TIC_OBS_CACHE.clear()

# ---------------------------------------------------------------------------
# F16 -- unified download destination: <cache>/tess_phot_<tic16>/
# ---------------------------------------------------------------------------
print("\n== F16: download destination is the per-TIC layout ==")
_orig_candidates = tp.mast_name_candidates
_orig_dmc = tp.download_mast_candidates
_captured_dest: dict = {}
try:
    def _fake_candidates(*a, **k):
        return ["some_dvr.xml"]
    def _fake_dmc(names, dest_dir, **kw):
        _captured_dest["dest"] = dest_dir
        return os.path.join(dest_dir, names[0])
    tp.mast_name_candidates = _fake_candidates  # type: ignore[assignment]
    tp.download_mast_candidates = _fake_dmc  # type: ignore[assignment]
    cache = tempfile.mkdtemp(prefix="g2f16_")
    try:
        tp.resolve_product("0000000034123456", 36, "xml",
                           user_dirs=[], cache_dir=cache, local_only=False,
                           family="ffi")
    finally:
        shutil.rmtree(cache, ignore_errors=True)
    check("F16: resolve_product downloads into <cache>/tess_phot_<tic16>/",
          _captured_dest["dest"].endswith("tess_phot_0000000034123456"),
          str(_captured_dest))
finally:
    tp.mast_name_candidates = _orig_candidates  # type: ignore[assignment]
    tp.download_mast_candidates = _orig_dmc  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# F26 -- exactly one downloader per file; complete file; no .part litter
# ---------------------------------------------------------------------------
print("\n== F26: concurrent downloads of the same product ==")


class _Handler(http.server.BaseHTTPRequestHandler):
    PAYLOAD = b"Y" * (256 << 10)

    def do_GET(self):  # noqa: N802 - http.server API
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.PAYLOAD)))
        self.end_headers()
        self.wfile.write(self.PAYLOAD)

    def log_message(self, *a):  # noqa: A003 - silence
        pass


_srv = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
_port = _srv.server_address[1]
threading.Thread(target=_srv.serve_forever, daemon=True).start()

_orig_dl = tp.MAST_DOWNLOAD
_dst_dir = tempfile.mkdtemp(prefix="g2f26_")
_NAME = "tess2019199201929-s0014-s0086-0000000102161004-00971_dvr.xml"
_errors: list = []
try:
    tp.MAST_DOWNLOAD = "http://127.0.0.1:%d/%s" % (_port, "{name}")

    def _worker():
        try:
            p = tp.download_mast(_NAME, _dst_dir, timeout=30, retries=3)
            if p is None:
                _errors.append("download returned None")
        except Exception as e:      # noqa: BLE001
            _errors.append("%s: %s" % (type(e).__name__, e))

    threads = [threading.Thread(target=_worker) for _ in range(16)]
    t0 = os.times()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    alive = [t for t in threads if t.is_alive()]
    check("F26: all 16 concurrent downloads completed", not alive and not _errors,
          "errors=%r" % _errors[:2])
    final = os.path.join(_dst_dir, _NAME)
    size = os.path.getsize(final) if os.path.exists(final) else -1
    check("F26: complete file installed (256 KiB)", size == len(_Handler.PAYLOAD),
          "size=%d want=%d" % (size, len(_Handler.PAYLOAD)))
    litter = [f for f in os.listdir(_dst_dir) if f.endswith(".part")
              or (".part." in f)]
    check("F26: no in-flight .part litter (only the product + .lock)",
          not litter, "dir=%r" % os.listdir(_dst_dir))
finally:
    tp.MAST_DOWNLOAD = _orig_dl
    _srv.shutdown()
    shutil.rmtree(_dst_dir, ignore_errors=True)

# ---------------------------------------------------------------------------
print()
if FAILS:
    print("FAIL: %d check(s): %s" % (len(FAILS), "; ".join(FAILS)))
    sys.exit(1)
print("ALL OK: F2/F5/F15/F16/F26 product-acquisition rules hold (offline)")
sys.exit(0)
