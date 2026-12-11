"""render_icechunk --levels multiscales on a stand-in COG series with
overviews: levels land in x<f>/<name>, no affine level coordinates are
written, every level carries spatial:transform, the root carries a
multiscales layout, and level values equal GDAL's overview reads.

    python tests/multiscales_render.py WORKDIR

Needs GDAL (osgeo), icechunk, zarr, numpy, pyarrow; xarray and rasterix are
checked when installed. Writes the COGs, a flat store and two repositories
under WORKDIR."""
import json
import os
import subprocess
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from osgeo import gdal

gdal.UseExceptions()
HERE = os.path.dirname(os.path.abspath(__file__))
RENDER = os.path.join(HERE, "..", "py", "render_icechunk.py")
NY, NX, B, NT = 600, 1000, 256, 2
DX, X0, Y0 = 0.25, -125.0, 75.0  # cell corner origin, north up


def make_cogs(work):
    paths = []
    for t in range(NT):
        tmp = os.path.join(work, f"tmp{t}.tif")
        ds = gdal.GetDriverByName("GTiff").Create(tmp, NX, NY, 1, gdal.GDT_Int16)
        ds.SetGeoTransform([X0, DX, 0, Y0, 0, -DX])
        ds.SetProjection("EPSG:4326")
        yy, xx = np.mgrid[0:NY, 0:NX]
        ds.GetRasterBand(1).WriteArray(((xx + 3 * yy + 100 * t) % 3000).astype("i2"))
        ds = None
        out = os.path.join(work, f"day{t}.tif")
        gdal.Translate(out, tmp, format="COG", creationOptions=[
            f"BLOCKSIZE={B}", "COMPRESS=DEFLATE", "PREDICTOR=NO", "OVERVIEWS=IGNORE_EXISTING",
            "RESAMPLING=AVERAGE", "OVERVIEW_COUNT=2"])
        os.remove(tmp)
        paths.append(out)
    return paths


def refs(paths, level):
    rows = {k: [] for k in ("dim_0", "dim_1", "dim_2", "present", "path", "offset", "size")}
    for t, p in enumerate(paths):
        ds = gdal.Open(p)
        band = ds.GetRasterBand(1) if level == 0 else ds.GetRasterBand(1).GetOverview(level - 1)
        ny, nx = band.YSize, band.XSize
        for i in range(-(-ny // B)):
            for j in range(-(-nx // B)):
                off = band.GetMetadataItem(f"BLOCK_OFFSET_{j}_{i}", "TIFF")
                size = band.GetMetadataItem(f"BLOCK_SIZE_{j}_{i}", "TIFF")
                for k, v in zip(rows, (t, i, j, 1, p, int(off), int(size))):
                    rows[k].append(v)
    return pa.table(rows), (ny, nx)


def flat(work, paths):
    d = os.path.join(work, "flat")
    os.makedirs(d, exist_ok=True)
    codec = {"compressor": {"id": "zlib", "level": 6}, "filters": []}
    arrays = [{"array": "time", "kind": "coord", "storage": "affine", "dims": ["time"], "shape": [NT],
               "chunks": [NT], "dtype": "<f8", "fill": None, "codec": None,
               "attrs": {"units": "days since 2000-01-01"}, "affine": {"start": 0, "step": 1}, "values": None}]
    for lvl, f in enumerate((1, 2, 4)):
        t, (ny, nx) = refs(paths, lvl)
        sfx = "" if f == 1 else f"_x{f}"
        name = "sst" + sfx
        pq.write_table(t, os.path.join(d, f"refs_{name}.parquet"))
        dy, dx = -DX * NY / ny, DX * NX / nx
        arrays += [
            {"array": "y" + sfx, "kind": "coord", "storage": "affine", "dims": ["y" + sfx], "shape": [ny],
             "chunks": [ny], "dtype": "<f8", "fill": None, "codec": None, "attrs": {},
             "affine": {"start": Y0 + dy / 2, "step": dy}, "values": None},
            {"array": "x" + sfx, "kind": "coord", "storage": "affine", "dims": ["x" + sfx], "shape": [nx],
             "chunks": [nx], "dtype": "<f8", "fill": None, "codec": None, "attrs": {},
             "affine": {"start": X0 + dx / 2, "step": dx}, "values": None}]
        at = {"units": "K"}
        if f > 1:
            at.update(overview_of="sst", overview_factor=[NY / ny, NX / nx], overview_resampling="AVERAGE")
        arrays.append({"array": name, "kind": "data", "storage": "referenced",
                       "dims": ["time", "y" + sfx, "x" + sfx], "shape": [NT, ny, nx], "chunks": [1, B, B],
                       "dtype": "<i2", "fill": None, "codec": codec, "attrs": at})
    doc = {"format_version": "byterefs/0.1", "meta": {"dataset": "multiscales-test"},
           "arrays": arrays, "remap": []}
    json.dump(doc, open(os.path.join(d, "arrays.json"), "w"))
    return d


def open_repo(path):
    import icechunk
    import zarr
    st = icechunk.local_filesystem_storage(path)
    cfg = icechunk.Repository.fetch_config(st)
    auth = {c.url_prefix: icechunk.credentials.LocalFileSystemAccess for c in cfg.virtual_chunk_containers.values()}
    repo = icechunk.Repository.open(st, authorize_virtual_chunk_access=auth)
    return repo, zarr.open_group(repo.readonly_session("main").store, mode="r")


def main():
    work = os.path.abspath(sys.argv[1])
    os.makedirs(work, exist_ok=True)
    paths = make_cogs(work)
    fd = flat(work, paths)
    fails = []
    check = lambda ok, msg: (print(("ok   " if ok else "FAIL ") + msg), ok or fails.append(msg))
    for mode in ("multiscales", "siblings"):
        repo_dir = os.path.join(work, f"ic-{mode}")
        subprocess.run([sys.executable, RENDER, fd, repo_dir, "--target", "", "--levels", mode, "--split", "0"],
                       check=True)
        _, g = open_repo(repo_dir)
        names = sorted(k for k, _ in g.members(max_depth=None))
        print(mode, names)
        if mode == "siblings":
            check({"sst_x2", "y_x2", "x_x4"} <= set(names), "siblings: level arrays and coords as before")
            continue
        check(not any(n in names for n in ("y_x2", "x_x2", "y_x4", "x_x4", "sst_x2")),
              "multiscales: no sibling levels, no affine level coords")
        check({"sst", "x", "y", "time", "x2/sst", "x4/sst"} <= set(names), "multiscales: x2/sst, x4/sst")
        lay = g.attrs["multiscales"]["layout"]
        check([e["asset"] for e in lay] == ["sst", "x2", "x4"], "layout assets sst, x2, x4")
        check(g.attrs["byterefs_levels"] == {"sst_x2": "x2/sst", "sst_x4": "x4/sst"}, "byterefs_levels")
        for lvl, f in ((1, 2), (2, 4)):
            a = g[f"x{f}/sst"]
            src = gdal.Open(paths[1])
            ov = src.GetRasterBand(1).GetOverview(lvl - 1)
            want = ov.ReadAsArray()
            check(np.array_equal(a[1], want), f"x{f}/sst values == GDAL overview {lvl}")
            gt = src.GetGeoTransform()
            exp = [gt[1] * NX / ov.XSize, 0.0, gt[0], 0.0, gt[5] * NY / ov.YSize, gt[3]]
            got = a.attrs["spatial:transform"]
            check(np.allclose(got, exp), f"x{f}/sst spatial:transform {got}")
            check(list(a.metadata.dimension_names) == ["time", "y", "x"], f"x{f}/sst dims time, y, x")
            check(lay[lvl]["spatial:transform"] == got and g[f"x{f}"].attrs["spatial:transform"] == got,
                  f"x{f} transform on layout entry and group")
        try:
            import rasterix
            import xarray as xr
            repo, _ = open_repo(repo_dir)
            ds = xr.open_zarr(repo.readonly_session("main").store, group="x4", consolidated=False)
            ds = rasterix.assign_index(ds)
            want_x0 = X0 + DX * 4 / 2
            check(abs(float(ds.x[0]) - want_x0) < 1e-9 and ds.sizes["x"] == NX // 4,
                  f"rasterix on group x4: x[0] {float(ds.x[0])} (want {want_x0})")
        except ImportError as e:
            print(f"skip xarray/rasterix: {e}")
    if fails:
        sys.exit(f"{len(fails)} failed")
    print("all ok")


if __name__ == "__main__":
    main()
