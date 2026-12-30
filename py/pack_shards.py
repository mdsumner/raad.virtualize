"""pack_shards.py -- a material copy of the top levels of one indexed array:
a native Zarr v3 store with the source's chunks, packed into shards.

  python py/pack_shards.py pack  FLAT OUT --array temp [--levels 1]
         [--days 2024-01-01:2024-01-31] [--shard-days 32] [--workers 4]
         [--source-remap FROM=TO]
  python py/pack_shards.py check OUT [--store URL] [--days-checked 12]
         [--source-remap FROM=TO]
  python py/pack_shards.py refs  OUT --base /vsicurl/URL

FLAT is a flat refs store (arrays.json, refs_<array>.parquet and
sources.parquet) of an array with dims (time, level, y, x), chunked one time
and one level at a time (Bluelink daily: 1 x 1 x 300 x 300).

pack writes OUT/zarr. One shard holds --shard-days times of one level over
the whole grid. Its inner chunks are the source chunks with the same stored
integers, compressed again with Blosc (zstd, shuffle). The source codec
(shuffle and zlib) is not kept: in Zarr v3 GDAL 3.13.4 answers "Unsupported
codec: numcodecs.shuffle". Reading a source chunk tests its length and zlib
checksum, and each new chunk is decoded again and compared. A whole shard
already in OUT is kept, so a stopped run continues when it is run again. The
root zarr.json is written last. A source whose size differs from the one the
index recorded stops the run. --days takes part of the time axis (a test);
the store then has only those days.

check reads whole fields back with zarr-python and compares them with GDAL
reads of the source netCDF. The time step in the source is found from the
file's own time values, not from the index. It takes the first and last
time, both sides of every change of source directory (BRAN2020 to BRAN2023)
and random times. --store checks a published copy of OUT/zarr. A pass on the
local copy writes OUT/check.json.

refs writes the virtual forms over the store's own objects: OUT/flat, byte
references with the offset and length of each chunk inside its shard, and
OUT/mdim.vrt, a GDAL multidimensional VRT. BASE is where OUT/zarr will be
read (the VRT needs none, its path is relative). A day read through each is
compared with the store first. check --vrt reads a published mdim.vrt too.

--source-remap rewrites a path prefix to read the sources elsewhere, e.g.
/g/data/gb6/=/vsicurl/https://thredds.nci.org.au/thredds/fileServer/gb6/
"""
import argparse
import datetime as dt
import json
import os
import struct
import sys
import threading
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor

import google_crc32c
import numcodecs
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

EPOCH = dt.date(1979, 1, 1)
ABSENT = 2**64 - 1
BLOSC = {"cname": "zstd", "clevel": 5, "shuffle": "shuffle"}
GAP = 65536  # refs this close in one file are read with one request


def die(msg):
    sys.exit(f"pack_shards: {msg}")


def remapped(path, rules):
    for r in rules or []:
        frm, _, to = r.partition("=")
        if path.startswith(frm):
            return to + path[len(frm):]
    return path


def get_range(path, start, size, tries=5):
    """SIZE bytes of PATH (a file or /vsicurl/ URL) from START."""
    if not path.startswith("/vsicurl/"):
        with open(path, "rb") as f:
            b = os.pread(f.fileno(), size, start)
        if len(b) != size:
            raise OSError(f"{path}: {len(b)} of {size} bytes at {start}")
        return b
    req = urllib.request.Request(path[len("/vsicurl/"):],
                                 headers={"Range": f"bytes={start}-{start + size - 1}"})
    for k in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                b = r.read()
                if r.status != 206 or len(b) != size:
                    raise OSError(f"{path}: status {r.status}, {len(b)} of {size} bytes")
                return b
        except OSError:
            if k == tries - 1:
                raise
            time.sleep(2 ** k)


def source_size(path):
    if not path.startswith("/vsicurl/"):
        return os.path.getsize(path)
    req = urllib.request.Request(path[len("/vsicurl/"):], headers={"Range": "bytes=0-0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return int(r.headers["Content-Range"].rpartition("/")[2])


def coord(row):
    """The values of an affine or inline coordinate."""
    if row["storage"] == "affine":
        return row["affine"]["start"] + row["affine"]["step"] * np.arange(row["shape"][0], dtype="f8")
    if row["storage"] == "inline":
        return np.asarray(row["values"], dtype="f8")
    die(f"{row['array']}: coordinate storage {row['storage']} is not supported")


class Plan:
    """The selection: which refs go where in which shard."""

    def __init__(self, flat, array, levels, days, shard_days):
        self.doc = doc = json.load(open(os.path.join(flat, "arrays.json")))
        rows = {r["array"]: r for r in doc["arrays"]}
        self.row = row = rows.get(array) or die(f"no array {array} in {flat}")
        if len(row["dims"]) != 4 or row["chunks"][:2] != [1, 1]:
            die(f"{array}: dims {row['dims']} chunks {row['chunks']}, expected 4 dims and chunks 1 x 1 x y x x")
        if any(n % c for n, c in zip(row["shape"][2:], row["chunks"][2:])):
            die(f"{array}: the grid {row['shape'][2:]} is not a whole number of chunks")
        codec = row["codec"]
        if codec["compressor"]["id"] != "zlib" or [f["id"] for f in codec["filters"]] != ["shuffle"]:
            die(f"{array}: codec {codec}, expected shuffle and zlib")
        self.array, self.dims = array, row["dims"]
        self.coords = {d: rows[d] for d in self.dims}
        if not self.coords[self.dims[0]]["attrs"]["units"].startswith("days since 1979-01-01"):
            die("time units are not days since 1979-01-01")
        t = coord(self.coords[self.dims[0]])
        self.t0, t1 = 0, len(t)
        if days:
            a, _, b = days.partition(":")
            n = [(dt.date.fromisoformat(x) - EPOCH).days for x in (a, b or a)]
            hit = np.flatnonzero((t >= n[0]) & (t < n[1] + 1))
            if len(hit) != n[1] - n[0] + 1:
                die(f"--days {days}: {len(hit)} of {n[1] - n[0] + 1} days are in the index")
            self.t0, t1 = int(hit[0]), int(hit[-1]) + 1
        self.time = t[self.t0:t1]
        self.nt, self.nl, self.sd = t1 - self.t0, levels, shard_days
        if not 1 <= levels <= row["shape"][1]:
            die(f"--levels {levels}: the array has {row['shape'][1]}")
        self.ny, self.nx = (n // c for n, c in zip(row["shape"][2:], row["chunks"][2:]))
        self.shape = [self.nt, self.nl, *row["shape"][2:]]
        self.per_day = self.ny * self.nx
        self.slots = self.sd * self.per_day
        self.chunk_bytes = int(np.prod(row["chunks"])) * np.dtype(row["dtype"]).itemsize
        self.nshard = -(-self.nt // self.sd)

        tab = pq.read_table(os.path.join(flat, f"refs_{array}.parquet"),
                            columns=["dim_0", "dim_1", "dim_2", "dim_3", "present", "path", "offset", "size", "info"],
                            filters=[("dim_1", "<", levels), ("dim_0", ">=", self.t0), ("dim_0", "<", t1)])
        tab = tab.sort_by([(f"dim_{i}", "ascending") for i in range(4)])
        want = self.nt * self.nl * self.per_day
        if tab.num_rows != want or pc.min(tab["present"]).as_py() != 1:
            die(f"{tab.num_rows} refs, some may be absent; expected {want}, all present")
        info = pc.unique(tab["info"]).to_pylist()
        if info != ["COMPRESSION=DEFLATE; FILTER=SHUFFLE; ENDIANNESS=LITTLE"]:
            die(f"chunk codecs are not all shuffle and deflate, little endian: {info}")
        d = [tab[f"dim_{i}"].to_numpy() for i in range(4)]
        key = (((d[0] - self.t0) * self.nl + d[1]) * self.ny + d[2]) * self.nx + d[3]
        if not np.array_equal(key, np.arange(want)):
            die("refs are not one per chunk")
        path = tab["path"].combine_chunks().dictionary_encode()
        self.paths = path.dictionary.to_pylist()
        full = (self.nt, self.nl, self.per_day)
        self.pid = path.indices.to_numpy().reshape(full)
        self.off = tab["offset"].to_numpy().astype("i8").reshape(full)
        self.size = tab["size"].to_numpy().astype("i8").reshape(full)
        src = pq.read_table(os.path.join(flat, "sources.parquet")).to_pydict()
        self.src_size = dict(zip(src["source"], src["size"]))

    def key(self, s, z):
        return f"{self.array}/c/{s}/{z}/0/0"


def shard_index(sizes, slots):
    """The encoded chunk index of a shard whose first chunks have these sizes."""
    at = np.concatenate([[0], np.cumsum(sizes)])
    idx = np.full((slots, 2), ABSENT, dtype="<u8")
    idx[:len(sizes), 0], idx[:len(sizes), 1] = at[:-1], sizes
    b = idx.tobytes()
    return b + struct.pack("<I", google_crc32c.value(b))


def whole_shard(path, slots, present):
    """PATH is a finished shard with this many chunks, by its size and index."""
    n = 16 * slots + 4
    if not os.path.exists(path) or os.path.getsize(path) < n:
        return False
    total = os.path.getsize(path)
    tail = get_range(path, total - n, n)
    sizes = np.frombuffer(tail[:-4], dtype="<u8").reshape(slots, 2)[:present, 1]
    if (sizes == ABSENT).any() or int(sizes.sum()) != total - n:
        return False
    return shard_index(sizes, slots) == tail


def write_shard(plan, s, z, root, rules):
    path = os.path.join(root, plan.key(s, z))
    sl = slice(s * plan.sd, (s + 1) * plan.sd)
    pid, off, size = (v[sl, z].ravel() for v in (plan.pid, plan.off, plan.size))
    if whole_shard(path, plan.slots, len(pid)):
        return "kept", os.path.getsize(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    unshuffle = numcodecs.Shuffle(2).decode
    blosc = numcodecs.Blosc(BLOSC["cname"], BLOSC["clevel"], numcodecs.Blosc.SHUFFLE)
    # refs in file order, joined where they are close: a day is about one read
    order = np.lexsort((off, pid))
    out = [None] * len(order)
    i = 0
    while i < len(order):
        j, start, end = i, off[order[i]], off[order[i]] + size[order[i]]
        while (j + 1 < len(order) and pid[order[j + 1]] == pid[order[i]]
               and 0 <= off[order[j + 1]] - end <= GAP):
            j += 1
            end = off[order[j]] + size[order[j]]
        src = plan.paths[pid[order[i]]]
        buf = memoryview(get_range(remapped(src, rules), int(start), int(end - start)))
        for k in order[i:j + 1]:
            try:
                raw = zlib.decompress(buf[off[k] - start:off[k] - start + size[k]])
            except zlib.error as e:
                raise RuntimeError(f"{src}: chunk at {off[k]}: {e}") from None
            if len(raw) != plan.chunk_bytes:
                raise RuntimeError(f"{src}: chunk at {off[k]}: {len(raw)} bytes, expected {plan.chunk_bytes}")
            v = np.frombuffer(unshuffle(raw), dtype="<i2")
            out[k] = blosc.encode(v)
            if not np.array_equal(np.frombuffer(blosc.decode(out[k]), dtype="<i2"), v):
                raise RuntimeError(f"{src}: chunk at {off[k]}: differs after compression")
        i = j + 1
    tail = shard_index(np.array([len(b) for b in out], dtype="i8"), plan.slots)
    tmp = f"{path}.part"
    with open(tmp, "wb") as f:
        for b in out:
            f.write(b)
        f.write(tail)
    total = sum(map(len, out)) + len(tail)
    if os.path.getsize(tmp) != total:
        raise RuntimeError(f"{path}: short write")
    os.replace(tmp, path)
    return "written", total


def open_source(path):
    from osgeo import gdal
    gdal.UseExceptions()
    gdal.SetConfigOption("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    # the netCDF driver cannot read /vsicurl/ in every build; HDF5 can
    ds = gdal.OpenEx(path, gdal.OF_MULTIDIM_RASTER, allowed_drivers=["HDF5"])
    return ds, ds.GetRootGroup()


def write_metadata(plan, root, title, rules):
    """The group, coordinates and array metadata, as zarr-python writes them."""
    import warnings

    import zarr
    from zarr.codecs import BloscCodec, BytesCodec
    warnings.filterwarnings("ignore")
    row = plan.row
    # built aside and moved in, zarr.json at the root last
    tmp = root.rstrip("/") + ".meta"
    g = zarr.open_group(tmp, mode="w", zarr_format=3)
    # bounds, geolon_t and the like are not in this store
    drop = {"bounds", "edges", "coordinates", "time_avg_info", "domain_decomposition"}
    # level, y and x as the source holds them: the index has y and x as
    # regular steps, up to 3e-5 degrees from the file
    ds, rg = open_source(remapped(plan.paths[plan.pid[-1, 0, 0]], rules))
    for i, d in enumerate(plan.dims):
        c = plan.coords[d]
        v = plan.time if i == 0 else rg.OpenMDArray(d).ReadAsArray()[:plan.shape[i]]
        if i and not np.allclose(v, coord(c)[:plan.shape[i]], rtol=0, atol=1e-4):
            die(f"{d} differs between the source and the index")
        z = g.create_array(d, shape=v.shape, chunks=v.shape, dtype="f8", compressors=None, fill_value=0.0,
                           dimension_names=[d], attributes={k: x for k, x in c["attrs"].items() if k not in drop})
        z[:] = v
    attrs = {k: x for k, x in row["attrs"].items() if k not in drop}
    g.create_array(plan.array, shape=plan.shape, chunks=row["chunks"],
                   shards=[plan.sd, 1, *plan.shape[2:]], dtype="i2", fill_value=int(row["fill"]),
                   serializer=BytesCodec(endian="little"),
                   compressors=[BloscCodec(**BLOSC, typesize=2)],
                   dimension_names=plan.dims, attributes=attrs)
    g.attrs.update({
        "title": title,
        "source": "BRAN2020 before 2010 and BRAN2023 from 2010 (CSIRO Bluelink), daily means, "
                  "NCI project gb6, https://dx.doi.org/10.25914/2wxj-vt48",
        "acknowledgement": "BRAN output is made freely available by CSIRO Bluelink and is supported by the "
                           "Bluelink Partnership: a collaboration between the Australian Department of Defence, "
                           "Bureau of Meteorology and CSIRO.",
        "history": "source values copied unchanged and compressed again by raad.virtualize py/pack_shards.py from the index "
                   f"{plan.doc['meta']['dataset']} of {plan.doc['meta']['created']}"})
    zarr.consolidate_metadata(g.store)
    files = sorted(os.path.relpath(os.path.join(r, f), tmp) for r, _, fs in os.walk(tmp) for f in fs)
    files.sort(key=lambda f: f == "zarr.json")
    for f in files:
        os.makedirs(os.path.dirname(os.path.join(root, f)), exist_ok=True)
        os.replace(os.path.join(tmp, f), os.path.join(root, f))
    import shutil
    shutil.rmtree(tmp)


def cmd_pack(a):
    t0 = time.time()
    plan = Plan(a.flat, a.array, a.levels, a.days, a.shard_days)
    used = [plan.paths[i] for i in np.unique(plan.pid)]
    print(f"pack: {plan.shape} {plan.array}, {len(used)} sources, {plan.size.sum() / 1e9:.2f} GB "
          f"in {plan.nshard * plan.nl} shards", flush=True)
    with ThreadPoolExecutor(a.workers) as ex:
        sizes = list(ex.map(lambda p: source_size(remapped(p, a.source_remap)), used))
    bad = [p for p, n in zip(used, sizes) if n != plan.src_size.get(p)]
    if bad:
        die(f"{len(bad)} sources differ in size from the index (rebuild it): {bad[:3]}")
    root = os.path.join(a.out, "zarr")
    want = {"shape": plan.shape, "shard_days": plan.sd, "first_time": float(plan.time[0]), "array": plan.array}
    rec = os.path.join(a.out, "pack.json")
    if os.path.exists(rec):
        have = json.load(open(rec))
        if any(have[k] != want[k] for k in ("shard_days", "first_time", "array")) or have["shape"][1:] != plan.shape[1:]:
            die(f"{a.out} holds another selection ({have}); use another folder")
    os.makedirs(root, exist_ok=True)
    for f in ("zarr/zarr.json", "check.json"):  # not a finished store until the end
        if os.path.exists(os.path.join(a.out, f)):
            os.remove(os.path.join(a.out, f))
    json.dump(want, open(rec, "w"))
    done, lock = {"written": 0, "kept": 0, "bytes": 0, "n": 0}, threading.Lock()

    def one(sz):
        how, n = write_shard(plan, *sz, root, a.source_remap)
        with lock:
            done[how] += 1
            done["bytes"] += n
            done["n"] += 1
            if done["n"] % 10 == 0 or done["n"] == plan.nshard * plan.nl:
                print(f"pack: {done['n']}/{plan.nshard * plan.nl} shards, {done['bytes'] / 1e9:.2f} GB, "
                      f"{time.time() - t0:.0f} s", flush=True)
    with ThreadPoolExecutor(a.workers) as ex:
        for _ in ex.map(one, [(s, z) for s in range(plan.nshard) for z in range(plan.nl)]):
            pass
    lev = "surface (2.5 m)" if plan.nl == 1 else f"top {plan.nl} levels"
    write_metadata(plan, root, a.title or f"Bluelink ReANalysis daily {plan.array}, {lev}", a.source_remap)
    json.dump({**want, "flat": os.path.abspath(a.flat), "sources": len(used), "source_bytes": int(plan.size.sum()),
               "shards": plan.nshard * plan.nl}, open(rec, "w"), indent=1)
    print(f"pack: {done['written']} shards written, {done['kept']} kept, {time.time() - t0:.0f} s")


def saved_plan(out):
    rec = json.load(open(os.path.join(out, "pack.json")))
    if "flat" not in rec:
        die(f"{out}: the pack did not finish; run it again")
    first = EPOCH + dt.timedelta(days=int(rec["first_time"]))
    last = first + dt.timedelta(days=rec["shape"][0] - 1)
    return Plan(rec["flat"], rec["array"], rec["shape"][1], f"{first}:{last}", rec["shard_days"])


def cmd_check(a):
    import zarr
    plan = saved_plan(a.out)
    where = a.store or os.path.join(a.out, "zarr")
    g = zarr.open_group(where, mode="r")
    z = g[plan.array]
    if list(z.shape) != plan.shape:
        die(f"{where}: shape {z.shape}, expected {plan.shape}")
    stime = g[plan.dims[0]][:]
    folder = np.array([os.path.dirname(p) for p in plan.paths])[plan.pid[:, 0, 0]]
    turn = np.flatnonzero(folder[1:] != folder[:-1])
    rng = np.random.default_rng(a.seed)
    days = {0, plan.nt - 1, *turn.tolist(), *(turn + 1).tolist()}
    days |= set(rng.choice(plan.nt, min(a.days_checked, plan.nt), replace=False).tolist())
    bad = 0
    for t in sorted(days):
        lev = int(rng.integers(plan.nl))
        src = remapped(plan.paths[plan.pid[t, lev, 0]], a.source_remap)
        ds, rg = open_source(src)
        k = np.flatnonzero(rg.OpenMDArray(plan.dims[0]).ReadAsArray() == stime[t])
        if len(k) != 1:
            die(f"{src}: time {stime[t]} found {len(k)} times")
        v = rg.OpenMDArray(plan.array)
        ref = v.ReadAsArray(array_start_idx=[int(k[0]), lev, 0, 0], count=[1, 1, *plan.shape[2:]])
        got = z[t, lev]
        off = [] if np.array_equal(ref.reshape(got.shape), got) and (got != int(plan.row["fill"])).any() else [plan.array]
        off += [d for d, n in zip(plan.dims[1:], plan.shape[1:])
                if not np.array_equal(rg.OpenMDArray(d).ReadAsArray()[:n], g[d][:])]
        bad += bool(off)
        print(f"check: {EPOCH + dt.timedelta(days=int(stime[t]))} level {lev} "
              f"{'DIFFERENT in ' + ', '.join(off) if off else 'SAME'} {os.path.basename(src)}", flush=True)
    if a.vrt:
        t = plan.nt // 2
        same = np.array_equal(vrt_day(a.vrt, plan, t), z[t, 0])
        bad += not same
        print(f"check: {a.vrt} {'SAME' if same else 'DIFFERENT'}")
        days.add("vrt")
    print(f"check: {len(days) - bad} SAME, {bad} DIFFERENT at {where}")
    if bad:
        sys.exit(1)
    if not a.store:
        json.dump({"days": len(days), "different": 0}, open(os.path.join(a.out, "check.json"), "w"))


def vrt_day(path, plan, t):
    """Time T of the first level, through a multidimensional VRT."""
    from osgeo import gdal
    gdal.UseExceptions()
    ds = gdal.OpenEx(path, gdal.OF_MULTIDIM_RASTER)
    v = ds.GetRootGroup().OpenMDArray(plan.array)
    return v.ReadAsArray(array_start_idx=[t, 0, 0, 0], count=[1, 1, *plan.shape[2:]]).reshape(plan.shape[2:])


def cmd_refs(a):
    import zarr
    from osgeo import gdal
    gdal.UseExceptions()
    plan = saved_plan(a.out)
    local, base, dest = os.path.join(a.out, "zarr"), a.base.rstrip("/"), os.path.join(a.out, "flat")
    g = zarr.open_group(local, mode="r")
    mid = plan.nt // 2
    day = g[plan.array][mid, 0]

    # flat: the chunk index of every shard, as a table
    shape = (plan.nt, plan.nl, plan.per_day)
    off, size = np.empty(shape, "i8"), np.empty(shape, "i8")
    sources, sizes = [], []
    tail = 16 * plan.slots + 4
    for s in range(plan.nshard):
        for lev in range(plan.nl):
            f = os.path.join(local, plan.key(s, lev))
            n = min(plan.sd, plan.nt - s * plan.sd)
            if not whole_shard(f, plan.slots, n * plan.per_day):
                die(f"{f}: not a whole shard; run pack again")
            total = os.path.getsize(f)
            idx = np.frombuffer(get_range(f, total - tail, tail - 4), dtype="<u8")
            idx = idx.reshape(plan.sd, plan.per_day, 2)[:n].astype("i8")
            off[s * plan.sd:s * plan.sd + n, lev], size[s * plan.sd:s * plan.sd + n, lev] = idx[..., 0], idx[..., 1]
            sources.append(f"{base}/{plan.key(s, lev)}")
            sizes.append(total)
    f = os.path.join(local, plan.key(mid // plan.sd, 0))
    blosc = numcodecs.Blosc()
    got = [np.frombuffer(blosc.decode(get_range(f, int(o), int(n))), "<i2").reshape(plan.row["chunks"][2:])
           for o, n in zip(off[mid, 0], size[mid, 0])]
    got = np.block([[got[y * plan.nx + x] for x in range(plan.nx)] for y in range(plan.ny)])
    if not np.array_equal(got, day):
        die("a day read through the flat refs differs from the store")
    os.makedirs(dest, exist_ok=True)
    t, z, c = (v.ravel() for v in np.indices(shape))
    n = len(t)
    which = pa.array((t // plan.sd) * plan.nl + z)
    pq.write_table(pa.table({
        "dim_0": t, "dim_1": z, "dim_2": c // plan.nx, "dim_3": c % plan.nx, "present": np.ones(n, "i1"),
        "path": pa.DictionaryArray.from_arrays(which, pa.array(sources)).cast(pa.string()),
        "offset": off.ravel(), "size": size.ravel(),
        "info": pa.array(["COMPRESSION=BLOSC; ENDIANNESS=LITTLE"] * n), "data": pa.nulls(n, pa.binary())}),
        os.path.join(dest, f"refs_{plan.array}.parquet"), compression="zstd")
    m = len(sources)
    pq.write_table(pa.table({"source_id": np.arange(1, m + 1), "source": sources, "size": sizes,
                             "mtime": pa.nulls(m, pa.int64()), "etag": pa.nulls(m, pa.string())}),
                   os.path.join(dest, "sources.parquet"), compression="zstd")
    doc = json.loads(json.dumps(plan.doc))
    doc["arrays"] = [r for r in doc["arrays"] if r["array"] in (plan.array, *plan.dims)]
    for r in doc["arrays"]:
        # the store's attributes, but a plain _FillValue on the data array
        r["attrs"] = dict(g[r["array"]].attrs)
        r["shape"] = list(g[r["array"]].shape)
        if r["array"] == plan.array:
            r["codec"] = {"compressor": {"id": "blosc", "cname": BLOSC["cname"], "clevel": BLOSC["clevel"],
                                         "shuffle": 1, "blocksize": 0}, "filters": None}
            r["summary"] = {"chunks": n, "present": n, "absent": 0, "bytes": int(size.sum())}
        else:
            r["chunks"] = r["shape"]
            if r["array"] == plan.dims[0]:
                r["affine"]["start"] = float(plan.time[0])
            else:  # the values of the source, which are not quite regular
                r.update(storage="inline", affine=None, values=g[r["array"]][:].tolist())
    doc["remap"] = [{"target": "public", "prefix": "/vsicurl/https://", "replacement": "https://"}]
    doc["meta"] = {k: v for k, v in doc["meta"].items() if k not in ("plan", "config", "dataset")}
    doc["meta"].update(dataset=a.dataset, copied_from=plan.doc["meta"]["dataset"],
                       created=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"))
    json.dump(doc, open(os.path.join(dest, "arrays.json"), "w"), indent=2)

    # mdim.vrt: its source is the store beside it, a relative path, so
    # it reads the store wherever the two are together
    vrt = os.path.join(a.out, "mdim.vrt")
    gdal.MultiDimTranslate(vrt, local, format="VRT")
    # over HTTP GDAL does not recognize a bare folder, so it names zarr.json
    xml, was = open(vrt).read(), 'relativetoVRT="1">zarr</SourceFilename>'
    if was not in xml:
        die(f"{vrt}: the source is not the relative path zarr")
    open(vrt, "w").write(xml.replace(was, was.replace("zarr<", "zarr/zarr.json<")))
    if not np.array_equal(vrt_day(vrt, plan, mid), day):
        die("a day read through mdim.vrt differs from the store")
    print(f"refs: {n} refs into {m} shards in {dest}; {vrt}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("pack")
    q.add_argument("flat")
    q.add_argument("out")
    q.add_argument("--array", required=True)
    q.add_argument("--levels", type=int, default=1)
    q.add_argument("--days", default="")
    q.add_argument("--shard-days", type=int, default=32)
    q.add_argument("--workers", type=int, default=4)
    q.add_argument("--title", default="")
    q.set_defaults(run=cmd_pack)
    c = sub.add_parser("check")
    c.add_argument("out")
    c.add_argument("--store", default="")
    c.add_argument("--days-checked", type=int, default=12)
    c.add_argument("--seed", type=int, default=1)
    c.add_argument("--vrt", default="", help="an mdim.vrt to compare with the store too")
    c.set_defaults(run=cmd_check)
    r = sub.add_parser("refs")
    r.add_argument("out")
    r.add_argument("--base", required=True)
    r.add_argument("--dataset", required=True)
    r.set_defaults(run=cmd_refs)
    for s in (q, c):
        s.add_argument("--source-remap", action="append", default=[], metavar="FROM=TO")
    a = p.parse_args()
    a.run(a)


if __name__ == "__main__":
    main()
