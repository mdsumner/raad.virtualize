#!/usr/bin/env python3
"""
Monthly composites for the 2025-26 HIMI voyages, 55-95 E, 42-72.5 S.

Request and method: requests/himi-composites.md.

    himi_composites.py fetch chl_5day --out DIR     cache the source fields
    himi_composites.py compose --out DIR            data GeoTIFFs, layers.tsv
    himi_composites.py gebco --out DIR              GEBCO elevation: data,
                                                    render, map, layers.tsv row
    himi_composites.py render --out DIR --land SHP  RGBA GeoTIFFs, PNG maps
    himi_composites.py check --out DIR              checks against upstream

Sources (fetch): chl_5day chl_month kd_5day kd_month sst adt sla mld sss
mld_month sss_month. Each field is cached once in DIR/cache, so an
interrupted fetch continues where it stopped, and sources can be fetched in
parallel processes. Every source is read on its native grid; nothing is
resampled in the data files.
"""
import argparse
import datetime as dt
import glob
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from osgeo import gdal, osr

gdal.UseExceptions()
for k, v in {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "5",
             "GDAL_HTTP_RETRY_DELAY": "2", "GDAL_HTTP_TIMEOUT": "60"}.items():
    gdal.SetConfigOption(k, v)

STORE = "/vsicurl/https://data.source.coop/ausantarctic/ausantarctic-scratch"
BRAN_MONTH = "/vsicurl/https://thredds.nci.org.au/thredds/fileServer/gb6/BRAN/BRAN2023/month"
DUACS = ("/rdsi/PUBLIC/raad/data/data.marine.copernicus.eu/SEALEVEL_GLO_PHY_L4_MY_008_047/"
         "cmems_obs-sl_glo_phy-ssh_my_allsat-l4-duacs-0.125deg_P1D_202411")
GEBCO = "/vsicurl/https://data.source.coop/ausantarctic/gebco/GEBCO_2026.tif"
XMIN, XMAX, YMIN, YMAX = 55.0, 95.0, -72.5, -42.0
D = dt.date

# 30 days each: the ESA CCI 5-day periods that centre on each voyage's
# sampling dates, used for every variable
WINDOWS = {
    "voyage1_20251003-20251101": (D(2025, 10, 3), D(2025, 11, 1)),
    "voyage2_20251227-20260125": (D(2025, 12, 27), D(2026, 1, 25)),
}
MONTHS = {
    "month_202510": (D(2025, 10, 1), D(2025, 10, 31)),
    "month_202512": (D(2025, 12, 1), D(2025, 12, 31)),
    "month_202601": (D(2026, 1, 1), D(2026, 1, 31)),
}


def days(a, b, step=1):
    return [a + dt.timedelta(i) for i in range(0, (b - a).days + 1, step)]


DAILY = sorted({d for w in (*WINDOWS.values(), *MONTHS.values()) for d in days(*w)})
# V2 periods start on day of year 361 and then 1, 6, 11, 16, 21: 5 days apart
FIVEDAY = [d for w in WINDOWS.values() for d in days(*w, 5)]
MONTH1 = [w[0] for w in MONTHS.values()]


# source: store or reader, array, dates, processes. THREDDS (BRAN) resets
# connections under load, so those sources use few.
SOURCES = {
    "chl_5day": ("oceancolour/esacci-oc-v6.0-5day-chlor_a", "chlor_a", FIVEDAY, 4),
    "chl_month": ("oceancolour/esacci-oc-v6.0-monthly-chlor_a", "chlor_a", MONTH1, 3),
    "kd_5day": ("oceancolour/esacci-oc-v6.0-5day-kd_490", "kd_490", FIVEDAY, 4),
    "kd_month": ("oceancolour/esacci-oc-v6.0-monthly-kd_490", "kd_490", MONTH1, 3),
    "sst": ("ghrsst/ghrsst-mur-cog-analysed_sst", "analysed_sst", DAILY, 6),
    "mld": ("bluelink/bluelink-daily-mld", "mld", DAILY, 2),
    "sss": ("bluelink/bluelink-daily-salt", "salt", DAILY, 2),
    "adt": ("duacs", "adt", DAILY, 6),
    "sla": ("duacs", "sla", DAILY, 6),
    "mld_month": ("bran_month", "mld", MONTH1[:2], 2),
    "sss_month": ("bran_month", "salt", MONTH1[:2], 2),
}


def cache_file(out, source, date):
    return f"{out}/cache/{source}/{date:%Y%m%d}.npz"


def crop(centres, lo, hi):
    """Start and count of the cells whose centres are in [lo, hi]."""
    i = np.flatnonzero((centres >= lo - 1e-6) & (centres <= hi + 1e-6))
    return int(i[0]), int(i.size)


def read_mdim(path, name, date):
    """One field of a multidimensional dataset, north up, NaN where missing."""
    ds = gdal.OpenEx(path, gdal.OF_MULTIDIM_RASTER)
    rg = ds.GetRootGroup()
    a = rg.OpenMDArray(name)
    dims = [d.GetName() for d in a.GetDimensions()]
    coord = [np.asarray(rg.OpenMDArray(d).ReadAsArray(), float).ravel() for d in dims]
    y, x = coord[-2], coord[-1]
    start, count = [0] * len(dims), [1] * len(dims)   # depth: the first level
    if len(coord[0]) > 1:
        unit = rg.OpenMDArray(dims[0]).GetUnit()       # "days since YYYY-MM-DD"
        assert unit.startswith("days since "), unit
        epoch = D.fromisoformat(unit.split()[2])
        hit = np.flatnonzero(np.floor(coord[0]) == (date - epoch).days)
        assert hit.size == 1, f"{path}: {hit.size} steps on {date}"
        start[0] = int(hit[0])
    (start[-2], count[-2]), (start[-1], count[-1]) = crop(y, YMIN, YMAX), crop(x, XMIN, XMAX)
    v = a.ReadAsArray(array_start_idx=start, count=count).reshape(count[-2:])
    nodata = a.GetNoDataValue()
    bad = ~np.isfinite(v) if v.dtype.kind == "f" else np.zeros(v.shape, bool)
    if nodata is not None and np.isfinite(nodata):
        bad |= np.isclose(v, nodata, rtol=1e-6) if v.dtype.kind == "f" else v == nodata
    v = v.astype("float64") * (a.GetScale() or 1.0) + (a.GetOffset() or 0.0)
    v[bad] = np.nan
    y, x = y[start[-2]:][:count[-2]], x[start[-1]:][:count[-1]]
    if y[1] > y[0]:
        y, v = y[::-1], v[::-1]
    return v.astype("float32"), x, y


def fetch_one(job):
    out, source, date = job
    f = cache_file(out, source, date)
    if os.path.exists(f):
        return f
    where, name, _, _ = SOURCES[source]
    if where == "duacs":
        hit = glob.glob(f"{DUACS}/{date:%Y/%m}/dt_global_allsat_phy_l4_{date:%Y%m%d}_*.nc")
        assert len(hit) == 1, (date, hit)
        path, name = hit[0], name
    elif where == "bran_month":
        path = f"{BRAN_MONTH}/ocean_{name}_mth_{date:%Y_%m}.nc"
    else:
        path = f"{STORE}/{where}/mdim.vrt"
    v, x, y = read_mdim(path, name, date)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    np.savez(f + ".part.npz", v=v, x=x, y=y)
    os.replace(f + ".part.npz", f)
    return f


def fetch(out, source):
    _, _, dates, workers = SOURCES[source]
    with ProcessPoolExecutor(workers) as ex:
        n = len(list(ex.map(fetch_one, [(out, source, d) for d in dates])))
    print(f"{source}: {n} fields")


def stack_mean(out, source, dates):
    """Arithmetic mean of the valid values, and their count per cell."""
    total = n = None
    for d in dates:
        z = np.load(cache_file(out, source, d))
        v = z["v"]
        ok = np.isfinite(v)
        if total is None:
            total, n, x, y = np.zeros(v.shape), np.zeros(v.shape, "uint8"), z["x"], z["y"]
        total += np.where(ok, v, 0)
        n += ok
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0, total / n, np.nan).astype("float32"), n, x, y


def zeu_from_chl(chl):
    """Depth (m) of 1% surface PAR, Morel et al. 2007 (RSE 111) Eq. 10."""
    with np.errstate(invalid="ignore", divide="ignore"):
        X = np.log10(np.where((chl >= 0.01) & (chl <= 100), chl, np.nan))
    return (10 ** (1.524 - 0.436 * X - 0.0145 * X**2 + 0.0186 * X**3)).astype("float32")


def zeu_from_kd(kd):
    """Eq. 10 on the chlorophyll that Kd(490) = 0.0166 + 0.077298 chl^0.67155
    gives (the same paper, Table 4, merged data); none at or below pure water."""
    with np.errstate(invalid="ignore"):
        chl = (np.where(kd > 0.0166, kd - 0.0166, np.nan) / 0.077298) ** (1 / 0.67155)
    return zeu_from_chl(chl)


CCI = "ESA Ocean Colour CCI v6.0"
BRAN = "BRAN2023 (CSIRO Bluelink), ocean model reanalysis"
# output name: units, long name, source
LAYERS = {
    "chlor_a": ("mg m-3", "Chlorophyll-a", CCI),
    "ssh_adt": ("m", "Sea surface height above geoid (ADT)", "Copernicus Marine DUACS L4 MY 008_047"),
    "ssh_sla": ("m", "Sea level anomaly (1993-2012 mean)", "Copernicus Marine DUACS L4 MY 008_047"),
    "sst": ("degC", "Sea surface temperature (foundation)", "GHRSST MUR v4.1"),
    "mld": ("m", "Mixed layer depth (density criterion)", BRAN),
    "sss": ("psu", "Sea surface salinity (2.5 m)", BRAN),
    "zeu_chl": ("m", "Euphotic depth from chlorophyll-a", CCI + "; Morel et al. 2007 Eq. 10"),
    "zeu_kd490": ("m", "Euphotic depth from Kd490", CCI + "; Morel et al. 2007 Eqs 3, 10"),
}


def write_tif(path, v, x, y, tags, nodata=np.nan, alpha=False):
    """A COG in EPSG:4326 on the source's cells."""
    bands = v if v.ndim == 3 else v[None]
    # cells per degree is a whole number on every source (24, 8, 10, 100); the
    # coordinates are float32 in some, so the grid is restated from it
    per = round((len(x) - 1) / (x[-1] - x[0]))
    x0, y0 = (round(c * 2 * per) / (2 * per) for c in (x[0], y[0]))
    assert abs(x0 - x[0]) < 0.01 / per and abs(y0 - y[0]) < 0.01 / per
    gt = [x0 - 0.5 / per, 1 / per, 0, y0 + 0.5 / per, 0, -1 / per]
    typ = {"float32": gdal.GDT_Float32, "int16": gdal.GDT_Int16}.get(v.dtype.name, gdal.GDT_Byte)
    mem = gdal.GetDriverByName("MEM").Create("", len(x), len(y), len(bands), typ)
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    mem.SetGeoTransform(gt)
    mem.SetSpatialRef(srs)
    mem.SetMetadata({k: str(t) for k, t in tags.items()})
    for i, b in enumerate(bands, 1):
        band = mem.GetRasterBand(i)
        band.WriteArray(b)
        if alpha:
            band.SetColorInterpretation([gdal.GCI_RedBand, gdal.GCI_GreenBand,
                                         gdal.GCI_BlueBand, gdal.GCI_AlphaBand][i - 1])
        else:
            band.SetDescription(tags.get("variable", ""))
            band.SetUnitType(tags.get("units", ""))
            if nodata is not None:
                band.SetNoDataValue(float(nodata))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    gdal.GetDriverByName("COG").CreateCopy(
        path, mem, options=["COMPRESS=DEFLATE", "PREDICTOR=YES", "OVERVIEWS=AUTO",
                            "RESAMPLING=" + ("NEAREST" if alpha else "AVERAGE")])


def periods():
    """period, first and last day, {output: (source, dates, method)}."""
    for name, (a, b) in {**WINDOWS, **MONTHS}.items():
        monthly = name.startswith("month")
        oc = ("month", [a]) if monthly else ("5day", days(a, b, 5))
        plan = {k: (s, days(a, b), "mean of daily fields") for k, s in
                (("ssh_adt", "adt"), ("ssh_sla", "sla"), ("sst", "sst"), ("mld", "mld"), ("sss", "sss"))}
        how = "upstream monthly product" if monthly else "mean of six 5-day composites"
        plan["chlor_a"] = (f"chl_{oc[0]}", oc[1], how)
        plan["kd490"] = (f"kd_{oc[0]}", oc[1], how)
        if monthly and a in MONTH1[:2]:
            for k in ("mld", "sss"):
                plan[k] = (f"{k}_month", [a], "upstream monthly product")
        yield name, a, b, plan


def compose_period(job):
    out, (period, a, b, plan) = job
    rows = []
    for var, (source, dates, how) in plan.items():
        v, n, x, y = stack_mean(out, source, dates)
        made = {var: v}
        if var == "chlor_a":
            made["zeu_chl"] = zeu_from_chl(v)
        if var == "kd490":
            made = {"zeu_kd490": zeu_from_kd(v)}
        for k, f in made.items():
            units, title, src = LAYERS[k]
            tags = {"variable": k, "units": units, "long_name": title, "source": src,
                    "period_start": a, "period_end": b, "method": how}
            path = f"{out}/data/{period}/{k}_{period}.tif"
            write_tif(path, f, x, y, tags)
            ok = np.isfinite(f)
            q = np.percentile(f[ok], [0, 2, 50, 98, 100])
            rows.append([os.path.relpath(path, out), k, units, a, b, how, src, len(dates),
                         f"{100 * ok.mean():.1f}"] + [f"{t:.4g}" for t in q])
        if var in ("chlor_a", "kd490") and len(dates) > 1:
            write_tif(f"{out}/data/{period}/{var}_count_{period}.tif", n, x, y,
                      {"variable": f"{var}_count", "units": "1",
                       "long_name": "5-day composites with a value, of 6"}, nodata=None)
    return rows


def compose(out):
    with ProcessPoolExecutor(5) as ex:
        rows = sum(ex.map(compose_period, [(out, p) for p in periods()]), [])
    head = ("file variable units start end method source n_fields percent_valid "
            "min p2 median p98 max").split()
    with open(f"{out}/layers.tsv", "w") as f:
        for r in [head] + sorted(rows):
            f.write("\t".join(map(str, r)) + "\n")


def gebco(out):
    """The GEBCO 2026 cells of the region, unchanged (Int16, 15 arc-seconds)."""
    src = gdal.Open(GEBCO)
    gt = src.GetGeoTransform()
    x = gt[0] + gt[1] * (np.arange(src.RasterXSize) + 0.5)
    y = gt[3] + gt[5] * (np.arange(src.RasterYSize) + 0.5)
    (i, nx), (j, ny) = crop(x, XMIN, XMAX), crop(y, YMIN, YMAX)
    v = src.ReadAsArray(i, j, nx, ny)
    nodata = src.GetRasterBand(1).GetNoDataValue()
    assert v.dtype == np.int16 and not (v == nodata).any()
    title, how = "Elevation relative to sea level", "source cells, not resampled"
    path = f"{out}/data/static/elevation_gebco_2026.tif"
    write_tif(path, v, x[i:i + nx], y[j:j + ny],
              {"variable": "elevation", "units": "m", "long_name": title,
               "source": "GEBCO Compilation Group (2026) GEBCO 2026 Grid, "
                         "doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa",
               "method": how, "comment": "Not for navigation"}, nodata=nodata)
    row = [os.path.relpath(path, out), "elevation", "m", "", "", how, "GEBCO 2026 Grid", 1, "100.0"]
    row += [f"{t:.4g}" for t in np.percentile(v, [0, 2, 50, 98, 100])]
    with open(f"{out}/layers.tsv") as f:
        head, *rows = f.read().splitlines()
    rows = [t for t in rows if not t.startswith(row[0] + "\t")] + ["\t".join(map(str, row))]
    with open(f"{out}/layers.tsv", "w") as f:
        f.write("\n".join([head] + sorted(rows)) + "\n")
    print(render_one((out, path, None)))


# colour map, limits, log scale: one scale per variable over every period
STYLE = {
    "chlor_a": ("YlGn", 0.05, 5, True), "ssh_adt": ("viridis", -1.6, 0.8, False),
    "ssh_sla": ("RdBu_r", -0.4, 0.4, False), "sst": ("inferno", -2, 16, False),
    "mld": ("PuBu", 10, 400, True), "sss": ("BuPu", 33, 35.5, False),
    "zeu_chl": ("YlGnBu", 20, 120, False), "zeu_kd490": ("YlGnBu", 20, 120, False),
    "elevation": ("Blues_r below 0, copper above", -6000, 3500, False),
}
LAEA = "+proj=laea +lat_0=-58 +lon_0=75 +datum=WGS84 +units=m"


def render_one(job):
    out, tif, land = job
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap, LogNorm, Normalize, TwoSlopeNorm
    ds = gdal.Open(tif)
    tags = ds.GetMetadata()
    var = tags["variable"]
    period = os.path.basename(os.path.dirname(tif))
    cmap, lo, hi, log = STYLE[var]
    if var == "elevation":                             # the colours change at 0 m
        cmap = LinearSegmentedColormap.from_list(cmap, np.vstack([
            plt.get_cmap("Blues_r")(np.linspace(0, 0.9, 128)),
            plt.get_cmap("copper")(np.linspace(0.25, 1, 128))]), N=256)
        norm = TwoSlopeNorm(0, lo, hi)
    else:
        cmap, norm = plt.get_cmap(cmap), (LogNorm if log else Normalize)(lo, hi, clip=True)
    v = ds.ReadAsArray()
    gt = ds.GetGeoTransform()
    x = gt[0] + gt[1] * (np.arange(ds.RasterXSize) + 0.5)
    y = gt[3] + gt[5] * (np.arange(ds.RasterYSize) + 0.5)
    rgba = cmap(norm(np.ma.masked_invalid(v)), bytes=True)
    rgba[~np.isfinite(v)] = 0
    stem = os.path.basename(tif)[:-4]
    write_tif(f"{out}/rendered/{period}/{stem}_rgba.tif", np.moveaxis(rgba, -1, 0), x, y,
              {**tags, "colour_map": cmap.name, "colour_min": lo, "colour_max": hi,
               "colour_scale": "log10" if log else "linear, 0 at the middle" if var == "elevation"
               else "linear"}, alpha=True)

    # the map: the region in an equal-area projection
    ll, m = osr.SpatialReference(), osr.SpatialReference()
    ll.ImportFromEPSG(4326)
    ll.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    m.ImportFromProj4(LAEA)
    fwd = osr.CoordinateTransformation(ll, m)

    def line(lon, lat):
        lon, lat = np.broadcast_arrays(np.asarray(lon, float), np.asarray(lat, float))
        return np.array(fwd.TransformPoints(np.c_[lon, lat]))[:, :2].T

    lons, lats = np.linspace(XMIN, XMAX, 81), np.linspace(YMIN, YMAX, 61)
    edge = np.hstack([line(lons, YMAX), line(XMAX, lats[::-1]), line(lons[::-1], YMIN), line(XMIN, lats)])
    box = [edge[0].min(), edge[1].min(), edge[0].max(), edge[1].max()]
    warped = gdal.Warp("", ds, format="MEM", dstSRS=LAEA, outputBounds=box, xRes=4000, yRes=4000,
                       resampleAlg="average" if gt[1] < 0.03 else "near", dstNodata=float("nan"),
                       outputType=gdal.GDT_Float32)
    w = warped.ReadAsArray()
    if land:
        land_ds = gdal.GetDriverByName("MEM").Create("", w.shape[1] * 2, w.shape[0] * 2, 1, gdal.GDT_Byte)
        land_ds.SetGeoTransform([box[0], 2000, 0, box[3], 0, -2000])
        land_ds.SetProjection(m.ExportToWkt())
        # clipped before projecting: the Antarctica polygon runs to the pole and
        # the antimeridian, and turns inside out in this projection
        near = gdal.VectorTranslate("", land, format="MEM", layerName="land", clipSrc=[45, -80, 105, -35])
        poly = gdal.VectorTranslate("", near, format="MEM", dstSRS=LAEA, layerName="land",
                                    segmentizeMaxDist=0.25)
        gdal.RasterizeLayer(land_ds, [1], poly.GetLayer(0), burn_values=[1])
        mask = np.ma.masked_equal(land_ds.ReadAsArray(), 0)

    ink, muted = "#0b0b0b", "#52514e"
    fig, ax = plt.subplots(figsize=(8, 9), dpi=150)
    ext = [box[0], box[0] + w.shape[1] * 4000, box[3] - w.shape[0] * 4000, box[3]]
    clip = plt.Polygon(edge.T, facecolor="#e4e3df", edgecolor=muted, lw=1, zorder=0)
    ax.add_patch(clip)
    im = ax.imshow(np.ma.masked_invalid(w), extent=ext, cmap=cmap, norm=norm, zorder=1,
                   interpolation="nearest")
    im.set_clip_path(clip)
    if land:
        lm = ax.imshow(mask, extent=ext, cmap=matplotlib.colors.ListedColormap(["#8a8984"]), zorder=2)
        lm.set_clip_path(clip)
    for g in range(60, 95, 10):
        ax.plot(*line(g, lats), color=muted, lw=0.4, alpha=0.6, zorder=3)
        ax.annotate(f"{g}°E", line([g], [YMIN])[:, 0], (0, -4), textcoords="offset points",
                    ha="center", va="top", fontsize=8, color=muted)
    for g in range(-70, -42, 5):
        ax.plot(*line(lons, g), color=muted, lw=0.4, alpha=0.6, zorder=3)
        ax.annotate(f"{-g}°S", line([XMIN], [g])[:, 0], (-4, 0), textcoords="offset points",
                    ha="right", va="center", fontsize=8, color=muted)
    p = line([73.5], [-53.1])[:, 0]
    ax.plot(*p, marker="o", ms=8, mfc="none", mec="white", mew=3, zorder=4)
    ax.plot(*p, marker="o", ms=8, mfc="none", mec=ink, mew=1.3, zorder=5)
    ax.annotate("HIMI", p, (8, 5), textcoords="offset points", fontsize=9, color=ink, zorder=5,
                bbox=dict(fc="white", ec="none", alpha=0.75, pad=1))
    ax.set_xlim(box[0] - 5e4, box[2] + 5e4)
    ax.set_ylim(box[1] - 5e4, box[3] + 5e4)
    ax.set_aspect("equal")
    ax.axis("off")
    ok = v[np.isfinite(v)]
    ends = {(0, 0): "neither", (1, 0): "min", (0, 1): "max", (1, 1): "both"}[
        (int((ok < lo).any()), int((ok > hi).any()))]
    cb = fig.colorbar(im, ax=ax, orientation="horizontal", shrink=0.6, pad=0.03, aspect=35, extend=ends)
    cb.set_label(f"{tags['units']}" + (" (log scale)" if log else ""), color=ink)
    if log:
        ticks = [t for t in (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 400) if lo <= t <= hi]
        cb.set_ticks(ticks, labels=[f"{t:g}" for t in ticks])
        cb.minorticks_off()
    cb.outline.set_visible(False)
    if var == "elevation":
        when, source = "GEBCO 2026 Grid", tags["source"].replace(", doi", "\ndoi")
        note = "Colours change at 0 m. Not for navigation."
    else:
        a, b = (D.fromisoformat(tags[k]) for k in ("period_start", "period_end"))
        when, source = f"{a:%-d %b %Y} to {b:%-d %b %Y}", f"{tags['source']}; {tags['method']}"
        note = "Pale grey: no data. Dark grey: land (Natural Earth)."
    ax.set_title(f"{tags['long_name']}\n{when}", loc="left", fontsize=13, color=ink)
    cb.ax.annotate(f"{source}.\n{note}",
                   (0.5, 0), (0, -38), xycoords="axes fraction", textcoords="offset points",
                   ha="center", va="top", fontsize=7.5, color=muted)
    png = f"{out}/maps/{period}/{stem}.png"
    os.makedirs(os.path.dirname(png), exist_ok=True)
    fig.savefig(png, facecolor="white", bbox_inches="tight")
    plt.close(fig)
    return png


def render(out, land):
    tifs = [t for t in sorted(glob.glob(f"{out}/data/*/*.tif")) if "_count_" not in t and "/static/" not in t]
    with ProcessPoolExecutor(8) as ex:
        print(len(list(ex.map(render_one, [(out, t, land) for t in tifs]))), "layers rendered")


def check(out):
    """Composites against the upstream monthly products, and file checks."""
    bad = 0
    for var in ("mld", "sss"):
        for d in MONTH1[:2]:
            a, b = MONTHS[f"month_{d:%Y%m}"]
            ours, _, _, _ = stack_mean(out, var, days(a, b))
            theirs = np.load(cache_file(out, f"{var}_month", d))["v"]
            diff = np.abs(ours - theirs)
            same = (np.isfinite(ours) == np.isfinite(theirs)).all()
            worst = np.nanmax(diff)
            ok = same and worst < {"mld": 0.05, "sss": 0.002}[var]
            bad += not ok
            print(f"{var} {d:%Y-%m}: daily mean against the BRAN month: max difference {worst:.2g}, "
                  f"same mask {same}: {'ok' if ok else 'FAIL'}")
    for var in ("chl", "kd"):
        w = stack_mean(out, f"{var}_5day", FIVEDAY[:6])[0]
        m = np.load(cache_file(out, f"{var}_month", MONTH1[0]))["v"]
        both = np.isfinite(w) & np.isfinite(m) & (w > 0) & (m > 0)
        r = np.corrcoef(np.log10(w[both]), np.log10(m[both]))[0, 1]
        ratio = np.median(w[both] / m[both])
        print(f"{var}: 3 Oct-1 Nov composite against October: log10 r {r:.3f}, median ratio {ratio:.3f}, "
              f"{both.sum()} cells (29 shared days: report only)")
    tifs = sorted(glob.glob(f"{out}/data/*/*.tif") + glob.glob(f"{out}/rendered/*/*.tif"))
    for t in tifs:
        ds = gdal.Open(t)
        gt, half = ds.GetGeoTransform(), ds.GetGeoTransform()[1] * 0.51
        e = (gt[0], gt[0] + gt[1] * ds.RasterXSize, gt[3] + gt[5] * ds.RasterYSize, gt[3])
        ok = ds.GetSpatialRef().GetAuthorityCode(None) == "4326" and gt[5] < 0 and all(
            abs(p - q) <= half for p, q in zip(e, (XMIN, XMAX, YMIN, YMAX)))
        bad += not ok
        if not ok:
            print("FAIL extent", t, e)
    print(f"{len(tifs)} GeoTIFFs: EPSG:4326, north up, extent checked; {bad} failures")
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["fetch", "compose", "gebco", "render", "check"])
    ap.add_argument("source", nargs="*", help="fetch: " + " ".join(SOURCES))
    ap.add_argument("--out", required=True)
    ap.add_argument("--land", help="render: Natural Earth 10m land polygons")
    a = ap.parse_args()
    if a.step == "fetch":
        for s in a.source or SOURCES:
            fetch(a.out, s)
    elif a.step == "compose":
        compose(a.out)
    elif a.step == "gebco":
        gebco(a.out)
    elif a.step == "render":
        render(a.out, a.land)
    else:
        sys.exit(1 if check(a.out) else 0)
