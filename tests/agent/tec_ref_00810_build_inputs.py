#!/usr/bin/env python
"""TEC chain inputs for the 6 S1-69 TCEs on the CURRENT (00810) DV products --
same design as the proven 10-16 batch (build_inputs.py), so the C++ chain sees
bit-identical fluxes/seeds to the in-house 10-23/10-25 runs (identical
dvt+xml per TCE and the identical dvt_fluxes.make_fluxes call).
"""
import os, sys, json, gzip
import xml.etree.cElementTree as ET
import numpy as np
import h5py

CODE = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass/code"
BASE = "/tmp/opencode/tecbatch6"
XMLDIR = ("/u/msaragoc/work_dir/Kepler-TESS_exoplanet/data/FITS_files/TESS/"
          "spoc_2min/dv/xml_files/sector_runs/multi-sector/multisector_s0001-s0069")
CACHE = "/tmp/opencode/mastcache"
sys.path.insert(0, CODE)
os.makedirs(BASE, exist_ok=True)
os.chdir(BASE)

from gather_tce_fromdvxml import tce_seed   # noqa: E402
import dvt_fluxes as dvtf                   # noqa: E402

NS = {"ns": "http://www.nasa.gov/2018/TESS/DV"}
TECDIR, TECFILE, SEC = "run_s1s69b", "batch_s1s69b", 69
TICS = ["0000000038680052", "0000000070785910", "0000000156002449",
        "0000000251878904", "0000000280830734", "0000000299897516"]

def _f(el, attr, default=np.nan):
    if el is None:
        return default
    v = el.get(attr)
    return float(v) if v is not None else default

def _mp(pres, name):
    for el in pres.iter():
        if el.tag.rsplit("}", 1)[-1] == "modelParameter" and el.get("name") == name:
            return el
    return None

def build_seed(xml_path, planet_num=1):
    tree = ET.parse(gzip.open(xml_path) if xml_path.endswith(".gz") else open(xml_path))
    root = tree.getroot()
    d = tce_seed()
    d.epicId = int(root.get("ticId"))
    d.totPlanetNum = int(root.get("planetCandidateCount"))
    d.data_start = int(root.get("startCadence"))
    d.data_end = int(root.get("endCadence"))
    d.sourceId = b"SPOC"
    d.decDeg = _f(root.find("ns:decDegrees", NS), "value")
    d.raDeg = _f(root.find("ns:raDegrees", NS), "value")
    d.teff = _f(root.find("ns:effectiveTemp", NS), "value")
    d.teff_e = _f(root.find("ns:effectiveTemp", NS), "uncertainty")
    ld = root.find("ns:limbDarkeningModel", NS)
    if ld is not None:
        d.limbc = np.array([_f(ld, "coefficient%s" % k) for k in range(1, 5)])
    dm = root.find("ns:log10Metallicity", NS)
    d.feh = _f(dm, "value")
    d.logg = _f(dm, "value")
    d.pmra = _f(root.find("ns:pmRa", NS), "value")
    d.pmdec = _f(root.find("ns:pmDec", NS), "value")
    d.rstar = _f(root.find("ns:radius", NS), "value")
    d.rstar_e = _f(root.find("ns:radius", NS), "uncertainty")
    d.tmag = _f(root.find("ns:tessMag", NS), "value")

    tmp = root.find("ns:planetResults[@planetNumber='%d']/ns:differenceImageResults" % planet_num, NS)
    if tmp is not None:
        d.sector = int(tmp.get("sector"))
        d.ccd = int(tmp[0].get("ccdNumber"))
        d.camera = int(tmp[0].get("cameraNumber"))
        tmp2 = tmp.find("ns:ticReferenceCentroid", NS)
        d.row = float(tmp2[0].get("value"))
        d.col = float(tmp2[1].get("value"))
        if np.isfinite(d.row) and np.isfinite(d.col) and d.row > 0 and d.col > 0:
            d.pixposvalid = 1
    for idx, itmp in enumerate(root.findall(
            "ns:planetResults[@planetNumber='%d']/ns:differenceImageResults" % planet_num, NS)):
        d.all_sectors[idx] = int(itmp.get("sector"))
        d.all_cadstart[idx] = int(itmp.get("startCadence"))
        d.all_cadend[idx] = int(itmp.get("endCadence"))

    pres = root.find("ns:planetResults[@planetNumber='%d']" % planet_num, NS)
    d.planetNum = planet_num
    atfit = pres.find("ns:allTransitsFit", NS)
    d.at_valid = int(atfit.get("fullConvergence") == "true")
    d.at_snr = _f(atfit, "modelFitSnr")
    # MAST DV XML transitEpochBtjd is in the BJD-2457000 reference; the chain
    # needs FULL BJD (same learning as the 10-16 batch).
    d.at_epochbtjd = _f(_mp(atfit, "transitEpochBtjd"), "value") + 2457000.0
    d.at_epochbtjd_e = _f(_mp(atfit, "transitEpochBtjd"), "uncertainty")
    d.at_rp = _f(_mp(atfit, "planetRadiusEarthRadii"), "value")
    d.at_rp_e = _f(_mp(atfit, "planetRadiusEarthRadii"), "uncertainty")
    d.at_imp = _f(_mp(atfit, "minImpactParameter"), "value")
    d.at_dur = _f(_mp(atfit, "transitDurationHours"), "value")
    d.at_depth = _f(_mp(atfit, "transitDepthPpm"), "value")
    d.at_depth_e = _f(_mp(atfit, "transitDepthPpm"), "uncertainty")
    d.at_period = _f(_mp(atfit, "orbitalPeriodDays"), "value")
    d.at_period_e = _f(_mp(atfit, "orbitalPeriodDays"), "uncertainty")
    d.at_rpDrstar = _f(_mp(atfit, "ratioPlanetRadiusToStarRadius"), "value")
    d.at_rpDrstar_e = _f(_mp(atfit, "ratioPlanetRadiusToStarRadius"), "uncertainty")
    d.at_aDrstar = _f(_mp(atfit, "ratioSemiMajorAxisToStarRadius"), "value")
    d.at_eqtemp = _f(_mp(atfit, "equilibriumTempKelvin"), "value")
    d.at_effflux = _f(_mp(atfit, "effectiveStellarFlux"), "value")

    gd = pres.find("ns:ghostDiagnosticResults", NS)
    if gd is not None:
        d.ghostcoreval = _f(gd.find("ns:coreApertureCorrelationStatistic", NS), "value")
        d.ghostcoresig = _f(gd.find("ns:coreApertureCorrelationStatistic", NS), "significance")
        d.ghosthaloval = _f(gd.find("ns:haloApertureCorrelationStatistic", NS), "value")
        d.ghosthalosig = _f(gd.find("ns:haloApertureCorrelationStatistic", NS), "significance")
    pc = pres.find("ns:planetCandidate", NS)
    if pc is not None:
        d.modchi2 = _f(pc, "modelChiSquare2") / np.sqrt(_f(pc, "modelChiSquareDof2"))
        d.ntran = int(pc.get("observedTransitCount"))
        d.chi2 = _f(pc, "chiSquare2") / np.sqrt(_f(pc, "chiSquareDof2"))
        d.tce_epoch = _f(pc, "epochTjd")
        d.mes = _f(pc, "maxMultipleEventSigma")
        d.maxsesinmes = _f(pc, "maxSesInMES")
        d.tce_period = _f(pc, "orbitalPeriodInDays")
        d.robstat = _f(pc, "robustStatistic")
        d.pulsedur = _f(pc, "trialTransitPulseDurationInHours")
    trp = pres.find("ns:trapezoidalFit", NS)
    d.trp_valid = int(trp.get("fullConvergence") == "true")
    d.trp_snr = _f(trp, "modelFitSnr")
    if d.trp_valid:
        d.trp_epochbtjd = _f(_mp(trp, "transitEpochBtjd"), "value") + 2457000.0
        d.trp_dur = _f(_mp(trp, "transitDurationHours"), "value")
        d.trp_depth = _f(_mp(trp, "transitDepthPpm"), "value")
    cd = pres.find("ns:centroidResults", NS)
    if cd is not None:
        d.cent_tic_offset = _f(cd.find("ns:differenceImageMotionResults/ns:msTicCentroidOffsets/ns:meanSkyOffset", NS), "value")
        d.cent_tic_offset_e = _f(cd.find("ns:differenceImageMotionResults/ns:msTicCentroidOffsets/ns:meanSkyOffset", NS), "uncertainty")
        d.cent_oot_offset = _f(cd.find("ns:differenceImageMotionResults/ns:msControlCentroidOffsets/ns:meanSkyOffset", NS), "value")
        d.cent_oot_offset_e = _f(cd.find("ns:differenceImageMotionResults/ns:msControlCentroidOffsets/ns:meanSkyOffset", NS), "uncertainty")
    bd = pres.find("ns:binaryDiscriminationResults", NS)
    if bd is not None:
        d.oe_signif = _f(bd.find("ns:oddEvenTransitDepthComparisonStatistic", NS), "significance")
    return d

def write_driver(gdir):
    src = open(os.path.join(CODE, "modshift_test.py")).read()
    out = src.replace("'/pdo/users/cjburke/spocvet/{0}'.format(tp.tecdir)",
                      "'%s/spocvet/{0}'.format(tp.tecdir)" % BASE)
    out = out.replace("'/pdo/users/cjburke/spocvet/sector4/modshift ",
                      "'%s/modshift " % BASE)
    out = out.replace("            allvet[i] = fvvet[idx]",
                      "            allvet[i] = fvvet[idx][0]  # numpy>=2 scalar fix")
    out = out.replace("dataBlock = np.genfromtxt(vetFile, dtype=[int,int,int,'S1'])",
                      "dataBlock = np.atleast_1d(np.genfromtxt(vetFile, dtype=[int,int,int,'S1']))")
    assert out != src
    open(os.path.join(gdir, "modshift_local.py"), "w").write(out)

def main():
    gdir = os.path.join(BASE, "S1-69")
    os.makedirs(gdir, exist_ok=True)
    open(os.path.join(gdir, "tec_used_params.py"), "w").write(
        """class tec_use_params:
    def __init__(self):
        self.singlesector = True
        self.sector = %d
        self.sector1 = %d
        self.sector2 = %d
        self.tecdir = '%s'
        self.spocdir = 'batch'
        self.tecfile = '%s'
        self.toifile = 'FIXED'
        self.lcpre = 'x'
        self.lcnum = 'x'
        self.dvpre = 'x'
        self.dvnum = 'x'
        self.resamp = 1
""" % (SEC, SEC, SEC, TECDIR, TECFILE))
    write_driver(gdir)

    seeds, vet = [], []
    for tic16 in TICS:
        xml = os.path.join(XMLDIR, "tess2018206190142-s0001-s0069-%s-00810_dvr.xml" % tic16)
        dvt = os.path.join(CACHE, "tess_phot_%s" % tic16,
                           "tess2018206190142-s0001-s0069-%s-00810_dvt.fits" % tic16)
        assert os.path.exists(xml) and os.path.exists(dvt), (xml, dvt)
        d = build_seed(xml, 1)
        assert d.at_effflux > 0.0
        seeds.append(d)
        vet.append("%d 1 1 x" % int(tic16))

        # EXACTLY the in-house conditioning call (bit-identical fluxes)
        dvtout = dvtf.make_fluxes([dvt], d.at_period, d.at_epochbtjd - 2457000.0,
                                  d.at_dur, resamp=None, dvxml=xml)
        time = dvtout["time"] + 2457000.0
        vd = dvtout["vd"]
        dataDir = os.path.join(BASE, "spocvet", TECDIR, "S%02d" % SEC,
                               "%04d" % (int(tic16) // 1000))
        os.makedirs(dataDir, exist_ok=True)
        with h5py.File(os.path.join(dataDir, "tess_sesmes_%s_01.h5d" % tic16), "w") as f:
            f.create_dataset("time", data=time)
            f.create_dataset("altDetrend", data=dvtout["flux_alt"])
            f.create_dataset("validData", data=vd.astype(bool))
        with h5py.File(os.path.join(dataDir, "tess_dvts_%s_01.h5d" % tic16), "w") as f:
            f.create_dataset("lc_med_detrend", data=dvtout["flux_med"] - 1.0)
            f.create_dataset("validData", data=vd.astype(bool))
        print("%-16s ok  n=%d valid=%d  P=%.9f E=%.7f dur=%.4fh dep=%.1fppm"
              % (tic16, time.size, int(vd.sum()), d.at_period, d.at_epochbtjd,
                 d.at_dur, d.at_depth))
    tce_seed().store_objlist_as_hd5f(seeds, os.path.join(gdir, "%s_tce.h5" % TECFILE))
    open(os.path.join(gdir, "spoc_fluxtriage_%s.txt" % TECFILE), "w").write("\n".join(vet) + "\n")
    print("BUILT %d TCE (00810) inputs -> %s" % (len(seeds), BASE))

if __name__ == "__main__":
    main()
