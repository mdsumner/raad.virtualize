"""render_icechunk.py -- step 5: flat refs store -> Icechunk virtual store.

Reads the flat refs store written by R/render.R (arrays.json beside
refs_<array>.parquet) and writes a local Icechunk repository in which every
present chunk is a virtual reference (url, offset, length) to the source
bytes, coordinates are small materialised arrays, and absent chunks are
left unwritten (they read as the fill value).

Usage:
  python render_icechunk.py FLAT_DIR REPO_DIR [--target public] [--batch 200000]
                            [--commit-every 1000000] [--split 365]
                            [--cache-refs 2000000] [--relocatable]
                            [--levels multiscales|siblings]

--target picks the remap rules in arrays.json that turn the verbatim
sources into URLs Icechunk can fetch (https://, s3://, or file:// for a
local path). One virtual chunk container is registered per scheme+host
(or bucket), with anonymous access; edit `container_for` for credentials.

Manifests are split every --split chunks along the first axis and the
session is committed every --commit-every refs, so the pending change set and
each commit stay bounded: the 22.8M refs of the GHRSST MUR daily series in one
session or one manifest need more than 14 GB.

The repository is rebuilt from scratch on every run, so the default split
(365) suits this one-shot render. The split is stored in the repository
config and applies to later commits too: a repository that is then extended
one append unit at a time (a day along time) should be rendered with --split
set to that unit. Over one year of daily commits on the GHRSST MUR COGs,
manifests measured 22 MB with a 1-day split, 116 MB with 30 days and 1.84 GB
with 365 days (wxylib/design m16).

While writing, the repository is reopened with an ingest-only cache
(--cache-refs chunk refs, two snapshots) so memory stays flat across many
commits; it is not saved to the repository config, so readers keep the
defaults. The split and cache choices follow the GOES-16 ingest in
Earthmover's icechunk-datacube-ingestion agent skill
(https://github.com/earth-mover/agent-skills/tree/main/icechunk-datacube-ingestion,
notebook https://gist.github.com/TomNicholas/6e908090583c3c4bbed1a305ac8c3bfd).
That skill calls kerchunk deprecated; here it stays an output, because GDAL
and other non-Python readers need it.

--relocatable writes every ref under a remap root as a relative
vcc://<root>/<rest> location against a named virtual chunk container
(Icechunk named containers), instead of an absolute URL. The roots are the
distinct verbatim `prefix` values of the remap rules in arrays.json, across
all targets; a rule's optional `root` field names one, else the name is a
slug of the prefix (/g/data/gb6/ -> g-data-gb6). For the chosen --target a
root's container prefix is that target's replacement (or the root itself
when the target has no rule for it). A reader elsewhere reopens the
repository with a container of the same name and its own prefix and store,
for example file:///g/data/gb6/ on NCI, and reads in place with no rewrite.
The root group attribute `byterefs_roots` lists, per root, its verbatim
prefix and its prefix under every target. Icechunk keys containers by URL
prefix, so roots whose prefixes coincide under the chosen target share the
container of the first such root in name order; `byterefs_roots` records it
as `container` on the others. Sources under no root stay absolute. Readers that ignore container names cannot resolve vcc:// refs.

--levels says where the overview levels of an array go (arrays with the
attribute overview_of, named <name>_x<f>; byterefs decision 0006). With
`multiscales` (the default) each level is the array <name> in a child group
x<f>, beside the base array, and the root group carries a zarr-conventions
`multiscales` layout (v0.1) whose first entry is the base array: the layout
GDAL's own Zarr BuildOverviews writes, which GDAL 3.13 reads as overviews and
group-aware readers (rio-tiler, xarray with group=) open level by level.
Level dimensions lose their _x<f> suffix inside the group (y_x2 -> x2/y), so
every level has the base array's dimension names. A level's regular (affine)
coordinates are not written: its position is `spatial:transform`, on the
level array, the level group and its layout entry, which rasterix and GDAL
read; the table still holds them as affine rows. Irregular level coordinates
are written into the level group. Non-spatial coordinates (time) are written
once, at the root. Every level array is listed, name -> path, in the root
attribute `byterefs_levels` (py/verify.py reads it). A root has one
`multiscales` layout: with several leveled arrays it names the first in
name order, and GDAL resolves overviews for that one only; the others'
levels are in the same groups. `siblings` writes every level as a sibling
array <name>_x<f> with its own coordinate arrays, as before.

Zarr v2 codec ids map to Zarr v3: imagecodecs_delta (array to array, TIFF
PREDICTOR=2; needs imagecodecs, and so does every reader), then bytes (dtype
byte order), then numcodecs.shuffle, then numcodecs.zlib / gzip, or zstd,
the core Zarr v3 codec (GDAL 3.13.4 refuses numcodecs.zstd).
Anything else stops.
"""
import argparse
import base64
import json
import os
import re
import shutil
import struct
import sys
import time
from urllib.parse import urlparse

import icechunk
import numpy as np
import pyarrow.parquet as pq
import zarr
from zarr.codecs import numcodecs as nc3
from zarr.codecs import BytesCodec, ZstdCodec

# byterefs decision 0003: mdim-refs/0.2 is the same layout, read until byterefs/0.2
FORMATS_READ = ("byterefs/0.1", "mdim-refs/0.2")


def remap_rules(doc, target):
    if not target:
        return []
    rules = [(r["prefix"], r["replacement"]) for r in doc.get("remap", []) if r["target"] == target]
    if not rules:
        sys.exit(f"no remap rules for target {target!r} in arrays.json")
    return sorted(rules, key=lambda r: -len(r[0]))


def resolve(path, rules):
    for prefix, rep in rules:
        if path.startswith(prefix):
            path = rep + path[len(prefix):]
            break
    if path.startswith("/vsi"):
        sys.exit(f"{path}: still a GDAL /vsi path after remap; pick a --target that gives a URL")
    if path.startswith("/"):
        path = "file://" + path
    return path


def root_name(rule_prefix, given=None):
    if given:
        if not all(c.isascii() and (c.isalnum() or c == "-") for c in given):
            sys.exit(f"remap root name {given!r} for {rule_prefix!r}: [A-Za-z0-9-]+ (byterefs decision 0014)")
        return given
    # decision 0014: any scheme:// removed, each run of other characters than
    # ASCII letters and digits one "-", no leading or trailing "-"
    # (/g/data/gb6/ -> g-data-gb6, /vsicurl/https:// -> vsicurl)
    rest = re.sub(r"[A-Za-z][A-Za-z0-9+.-]*://", "", rule_prefix)
    return re.sub(r"[^A-Za-z0-9]+", "-", rest).strip("-") or "root"


def remap_roots(doc, target):
    """Named roots for --relocatable: {name: (verbatim_prefix, url_prefix)}
    for `target`, plus the per-target table written to `byterefs_roots`."""
    rules = doc.get("remap", [])
    roots, table = {}, {}
    for pre in sorted({r["prefix"] for r in rules}, key=len, reverse=True):
        given = next((r.get("root") for r in rules if r["prefix"] == pre and r.get("root")), None)
        name = root_name(pre, given)
        if name in roots:
            sys.exit(f"remap root name {name!r} used by two prefixes; name them with `root`")
        by_target = {r["target"]: r["replacement"] for r in rules if r["prefix"] == pre}
        url = resolve(by_target.get(target, pre), [])
        if not url.endswith("/"):
            sys.exit(f"remap root {pre!r}: prefix for target {target!r} ({url}) must end in '/'")
        roots[name] = (pre, url)
        table[name] = {"prefix": pre, "targets": by_target}  # as written in arrays.json
    return roots, table


def relative_location(source, roots, alias=None):
    """vcc://<name>/<rest> for a verbatim source under a root, else None.
    `alias` maps a root to the root whose container it shares."""
    for name, (pre, _) in roots.items():  # longest prefix first
        if source.startswith(pre):
            name = (alias or {}).get(name, name)
            return f"vcc://{name}/{source[len(pre):]}"
    return None


def shared_containers(roots, table):
    """Icechunk keys virtual chunk containers by URL prefix, so two roots whose
    prefixes are the same under the chosen target share one container: the
    first root in name order names it. Returns {root: container root} for the
    roots that share, and records `container` on them in `table`."""
    first, alias = {}, {}
    for name in sorted(roots):
        url = roots[name][1]
        if url in first:
            alias[name] = first[url]
            table[name]["container"] = first[url]
        else:
            first[url] = name
    return alias


def container_for(url):
    u = urlparse(url)
    if u.scheme in ("http", "https"):
        return f"{u.scheme}://{u.netloc}/", icechunk.http_store(), icechunk.credentials.HttpAccess
    if u.scheme == "s3":
        return (f"s3://{u.netloc}/", icechunk.s3_store(region=os.environ.get("AWS_REGION", "us-east-1")),
                icechunk.s3_anonymous_credentials())
    if u.scheme == "file":
        d = os.path.dirname(u.path).rstrip("/") + "/"
        return "file://" + d, icechunk.local_filesystem_store(d), icechunk.credentials.LocalFileSystemAccess
    sys.exit(f"{url}: no virtual chunk container for scheme {u.scheme!r}")


def v3_codecs(row):
    dt = np.dtype(row["dtype"])
    endian = "big" if dt.byteorder == ">" else "little"
    codec = row.get("codec") or {}
    out, pre = [], []
    for f in codec.get("filters") or []:
        if f["id"] == "shuffle":
            out.append(nc3.Shuffle(elementsize=int(f.get("elementsize", dt.itemsize))))
        elif f["id"] == "imagecodecs_delta":
            from imagecodecs.zarr import Delta, register_codecs
            register_codecs(verbose=False)
            pre.append(Delta(axis=int(f.get("axis", -1)), dist=int(f.get("dist", 1))))
        else:
            sys.exit(f"{row['array']}: unsupported filter {f}")
    c = codec.get("compressor")
    if c:
        if c["id"] == "zlib":
            out.append(nc3.Zlib(level=int(c.get("level", 1))))
        elif c["id"] == "gzip":
            out.append(nc3.GZip(level=int(c.get("level", 1))))
        elif c["id"] == "zstd":
            out.append(ZstdCodec(level=int(c.get("level", 1)), checksum=False))
        else:
            sys.exit(f"{row['array']}: unsupported compressor {c}")
    return pre, BytesCodec(endian=endian) if dt.itemsize > 1 else BytesCodec(), out


def json_safe(x):
    """X with non-finite floats as the strings "NaN", "Infinity", "-Infinity"
    (the Zarr spelling): attributes are written as JSON, which has no NaN."""
    if isinstance(x, float) and not np.isfinite(x):
        return "NaN" if np.isnan(x) else ("Infinity" if x > 0 else "-Infinity")
    if isinstance(x, dict):
        return {k: json_safe(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [json_safe(v) for v in x]
    return x


def xr_fill(value, dtype):
    """A _FillValue attribute as xarray reads it from Zarr v3
    (FillValueCoder): a float one as base64 of the little-endian float64
    bytes (a plain number stops xarray with "Failed to decode fill_value:
    expected str or bytes"), an integer one as is."""
    if np.dtype(dtype).kind != "f":
        return value
    return base64.standard_b64encode(struct.pack("<d", float(value))).decode()


SPATIAL_CONV = {"uuid": "689b58e2-cf7b-45e0-9fff-9cfc0883d6b4",
                "schema_url": "https://raw.githubusercontent.com/zarr-conventions/spatial/refs/tags/v0.1/schema.json",
                "spec_url": "https://github.com/zarr-conventions/spatial/blob/v0.1/README.md",
                "name": "spatial", "description": "Spatial coordinate information"}
MULTISCALES_CONV = {"uuid": "d35379db-88df-4056-af3a-620245f8e347",
                    "schema_url": "https://raw.githubusercontent.com/zarr-conventions/multiscales/refs/tags/v0.1/schema.json",
                    "spec_url": "https://github.com/zarr-conventions/multiscales/blob/v0.1/README.md",
                    "name": "multiscales", "description": "Multiscale layout of zarr datasets"}
LEVEL_RE = re.compile(r"_x(\d+)$")


def with_conventions(attrs, *convs):
    """attrs with each convention registered in zarr_conventions once (by uuid)."""
    have = list(attrs.get("zarr_conventions") or [])
    ids = {c.get("uuid") for c in have}
    have += [c for c in convs if c["uuid"] not in ids]
    return dict(attrs, zarr_conventions=have)


def affine_transform(r, by_name):
    """spatial:transform of an array from the affine rows of its last two
    dimensions (cell corners, pixel registration), or None."""
    if len(r["dims"]) < 2:
        return None
    yc, xc = by_name.get(r["dims"][-2]), by_name.get(r["dims"][-1])
    if not (yc and xc and yc["storage"] == "affine" and xc["storage"] == "affine"):
        return None
    (y0, dy), (x0, dx) = [(c["affine"]["start"], c["affine"]["step"]) for c in (yc, xc)]
    return [dx, 0.0, x0 - dx / 2, 0.0, dy, y0 - dy / 2]


def multiscales_layout(rows):
    """Where each overview level goes in the multiscales layout (--levels).

    Returns (path, dims, groups, drop, root_attrs): path {level array: x<f>/<name>},
    dims {level array: its dimension names in the group}, groups {x<f>: group
    attributes}, drop (level coordinates not written: affine, carried by the
    transform), moved {level coordinate: x<f>/<name>} for irregular ones, and the
    root attributes to add. Empty when no array has levels."""
    by_name = {r["array"]: r for r in rows}
    levels = {}
    for r in rows:
        of = (r.get("attrs") or {}).get("overview_of")
        of = of[0] if isinstance(of, list) else of
        m = LEVEL_RE.search(r["array"])
        if of and "/" in of:  # levels in a store of subgroups stay siblings
            continue
        if r["storage"] == "referenced" and of in by_name and m and r["array"] == f"{of}_x{m.group(1)}":
            levels.setdefault(of, []).append((int(m.group(1)), r))
    if not levels:
        return {}, {}, {}, set(), {}, {}
    path, dims, groups, drop, moved = {}, {}, {}, set(), {}
    level_dims = set()
    for base, lv in levels.items():
        for f, r in lv:
            sfx = f"_x{f}"
            g = f"x{f}"
            path[r["array"]] = f"{g}/{base}"
            dims[r["array"]] = [d[: -len(sfx)] if d.endswith(sfx) else d for d in r["dims"]]
            level_dims |= {d for d in r["dims"] if d.endswith(sfx)}
            at = r.get("attrs") or {}
            tr = at.get("spatial:transform") or affine_transform(r, by_name)
            if tr is not None:
                sd = dims[r["array"]][-2:]
                ga = {"spatial:transform": tr, "spatial:shape": r["shape"][-2:],
                      "spatial:dimensions": sd, "spatial:registration": "pixel"}
                for k in ("proj:code", "proj:wkt2", "proj:projjson"):
                    if k in at:
                        ga[k] = at[k]
                convs = [SPATIAL_CONV] + [c for c in (at.get("zarr_conventions") or [])
                                          if c.get("uuid") == "f17cb550-5864-4468-aeb7-f3180cfb622f"]
                groups.setdefault(g, with_conventions(ga, *convs))
    for d in level_dims:
        c = by_name.get(d)
        if c is None or c["storage"] == "referenced":
            continue
        f = int(LEVEL_RE.search(d).group(1))
        # affine: its transform says it; irregular: written in the group
        if c["storage"] == "affine" and f"x{f}" in groups:
            drop.add(d)
        else:
            moved[d] = f"x{f}/{LEVEL_RE.sub('', d)}"
    first = sorted(levels)[0]
    b = by_name[first]
    layout = [{"asset": first, "transform": {"scale": [1.0] * len(b["dims"]),
                                              "translation": [0.0] * len(b["dims"])}}]
    btr = (b.get("attrs") or {}).get("spatial:transform") or affine_transform(b, by_name)
    if btr is not None:
        layout[0]["spatial:transform"] = btr
        layout[0]["spatial:shape"] = b["shape"][-2:]
    for f, r in sorted(levels[first], key=lambda x: x[0]):
        at = r.get("attrs") or {}
        fac = [float(x) for x in at.get("overview_factor") or [f, f]]
        scale = [1.0] * (len(r["dims"]) - len(fac)) + fac
        e = {"asset": f"x{f}", "derived_from": first,
             "transform": {"scale": scale, "translation": [0.0] * len(scale)}}
        g = groups.get(f"x{f}")
        if g:
            e["spatial:transform"] = g["spatial:transform"]
            e["spatial:shape"] = g["spatial:shape"]
        rs = at.get("overview_resampling")
        if rs and rs != "unknown":
            e["resampling_method"] = str(rs).lower()
        layout.append(e)
    root_attrs = {"multiscales": {"layout": layout},
                  "byterefs_levels": dict(sorted(path.items()))}
    convs = [MULTISCALES_CONV]
    if btr is not None:
        root_attrs["spatial:dimensions"] = [LEVEL_RE.sub("", d) for d in b["dims"][-2:]]
        convs.append(SPATIAL_CONV)
    root_attrs = with_conventions(root_attrs, *convs)
    return path, dims, groups, drop, moved, root_attrs


def fill_of(row):
    if row.get("fill") is None:
        return None
    v = float(row["fill"])
    return int(v) if np.dtype(row["dtype"]).kind in "iu" else v


def coord_values(row):
    n = row["shape"][0]
    if row["storage"] == "affine":
        a = row["affine"]
        return a["start"] + a["step"] * np.arange(n, dtype="f8")
    return np.asarray(row["values"], dtype="f8")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("flat")
    p.add_argument("repo")
    p.add_argument("--target", default=None,
                   help="remap target (default: meta.default_target, else public)")
    p.add_argument("--batch", type=int, default=200_000)
    p.add_argument("--commit-every", type=int, default=1_000_000)
    p.add_argument("--split", type=int, default=365,
                   help="chunks along the first axis per manifest (0: no splitting)")
    p.add_argument("--relocatable", action="store_true",
                   help="write refs under remap roots as vcc://<root>/... against named containers")
    p.add_argument("--cache-refs", type=int, default=2_000_000,
                   help="chunk refs held in the write-time manifest cache (0: icechunk default)")
    p.add_argument("--levels", choices=("multiscales", "siblings"), default="multiscales",
                   help="overview levels as multiscales groups x<f>/<name> (default) or sibling arrays <name>_x<f>")
    a = p.parse_args()

    doc = json.load(open(os.path.join(a.flat, "arrays.json")))
    if doc.get("format_version") not in FORMATS_READ:
        sys.exit(f"not a byterefs flat store: format_version {doc.get('format_version')!r}")
    if a.target is None:
        a.target = doc.get("meta", {}).get("default_target", "public")
    rules = remap_rules(doc, a.target)
    rows = doc["arrays"]
    lpath, ldims, lgroups, ldrop, lmoved, lroot = (multiscales_layout(rows) if a.levels == "multiscales"
                                                   else ({}, {}, {}, set(), {}, {}))

    roots, roots_table = remap_roots(doc, a.target) if a.relocatable else ({}, {})
    alias = shared_containers(roots, roots_table)
    names = {}  # url_prefix -> container name
    for name, (_, url) in roots.items():
        if name not in alias:
            names[url] = name

    def location(path):
        if roots:
            rel = relative_location(path, roots, alias)
            if rel:
                return rel
        return resolve(path, rules)

    # containers from the distinct source prefixes of every referenced array
    containers, auth = {}, {}
    for r in rows:
        if r["storage"] != "referenced":
            continue
        t = pq.read_table(os.path.join(a.flat, f"refs_{r['array']}.parquet"), columns=["path"])
        for path in set(x for x in t.column("path").to_pylist() if x):
            rel = relative_location(path, roots, alias) if roots else None
            if rel:
                name = rel[len("vcc://"):].split("/", 1)[0]
                url = roots[name][1]
                _, store, cred = container_for(url + "x")
                containers[url] = store
            else:
                url, store, cred = container_for(resolve(path, rules))
                containers[url] = store
            auth[url] = cred
    cfg = icechunk.RepositoryConfig.default()
    if a.split > 0:
        cfg.manifest = icechunk.ManifestConfig(splitting=icechunk.ManifestSplittingConfig.from_dict(
            {icechunk.ManifestSplitCondition.AnyArray(): {icechunk.ManifestSplitDimCondition.Axis(0): a.split}}))
    for prefix, store in containers.items():
        cfg.set_virtual_chunk_container(icechunk.VirtualChunkContainer(prefix, store, name=names.get(prefix)))
    shutil.rmtree(a.repo, ignore_errors=True)
    storage = icechunk.local_filesystem_storage(a.repo)
    repo = icechunk.Repository.create(storage, config=cfg, authorize_virtual_chunk_access=auth)
    if a.cache_refs > 0:
        # write-time only: keep the current and previous snapshot and about
        # two commits of refs, so cached manifests do not pile up across
        # commits; reopen does not save it to the repository config
        cfg.caching = icechunk.CachingConfig(num_snapshot_nodes=2, num_chunk_refs=a.cache_refs)
        repo = repo.reopen(config=cfg, authorize_virtual_chunk_access=auth)
    session = repo.writable_session("main")
    store = session.store
    attrs0 = dict(doc.get("meta") or {})
    if roots_table:
        attrs0["byterefs_roots"] = roots_table
    # the assertions applied at render (py/assertions.py), as the flat and
    # kerchunk forms record them; their keys are on the arrays' attributes
    if doc.get("assertions"):
        attrs0["assertions"] = doc["assertions"]
    attrs0.update(json_safe(lroot))
    root = zarr.open_group(store, mode="w", attributes=attrs0)

    t0 = time.time()
    # subgroups (a plan of one group per source, py/plan_groups.py), parents
    # first, with their attributes; arrays are named by path (g/TEMP)
    for gp, at in sorted((doc.get("groups") or {}).items()):
        root.require_group(gp).attrs.update(json_safe(at or {}))
    leaf = lambda dims: [d.split("/")[-1] for d in dims]
    for g, at in sorted(lgroups.items()):
        root.require_group(g).attrs.update(json_safe(at))
    coords = [r for r in rows if r["storage"] != "referenced" and r["array"] not in ldrop]
    for r in coords:
        v = coord_values(r).astype(np.dtype(r["dtype"]).newbyteorder("="))
        at = json_safe(r.get("attrs") or {})
        if at.get("_FillValue") is not None:
            at["_FillValue"] = xr_fill(at["_FillValue"], v.dtype)
        cpath, cdims = r["array"], r["dims"]
        if cpath in lmoved:  # an irregular level coordinate, in its level group
            cpath, cdims = lmoved[cpath], [LEVEL_RE.sub("", d) for d in cdims]
            root.require_group(cpath.split("/")[0])
        z = root.create_array(cpath, shape=v.shape, chunks=v.shape, dtype=v.dtype,
                              dimension_names=leaf(cdims), attributes=at,
                              fill_value=None)
        z[:] = v
    nref, pending, ncommit = 0, 0, 0
    for r in rows:
        if r["storage"] != "referenced":
            continue
        pre, ser, comp = v3_codecs(r)
        attrs = dict(r.get("attrs") or {})
        attrs.pop("_FillValue", None)
        fill = fill_of(r)
        # xarray masks on this attribute for Zarr v3. A NaN fill is left out:
        # zarr writes attributes with bare NaN tokens, which is not JSON and
        # which Icechunk rejects ("bad metadata"), and NaN needs no mask.
        # xarray (FillValueCoder) reads a float one as base64 of the
        # little-endian float64 bytes, and stops on a plain number
        # ("Failed to decode fill_value: expected str or bytes").
        # An infinite fill is kept (IBCSO v1 elevation, +inf): base64 carries it.
        if fill is not None and not np.isnan(fill):
            attrs["_FillValue"] = xr_fill(fill, r["dtype"])
        if r["array"] in lpath:
            g = lpath[r["array"]].split("/")[0]
            ga = lgroups.get(g)
            if ga:  # the level's position, as on its group, under the group's dimension names
                attrs.update({k: v for k, v in ga.items() if k != "zarr_conventions"})
                attrs = with_conventions(attrs, *ga["zarr_conventions"])
        attrs = json_safe(attrs)
        # no fill: 0 for numbers; zarr's default (an empty byte) for a char
        # array, where 0 would be the character "0" (a QC flag value)
        kind = np.dtype(r["dtype"]).kind
        apath = lpath.get(r["array"], r["array"])
        if "/" in apath and r["array"] in lpath:
            root.require_group(apath.split("/")[0])
        root.create_array(apath, shape=r["shape"], chunks=r["chunks"],
                          dtype=np.dtype(r["dtype"]).newbyteorder("="),
                          serializer=ser, compressors=comp, filters=pre or None,
                          fill_value=fill if fill is not None else (None if kind == "S" else 0),
                          dimension_names=leaf(ldims.get(r["array"], r["dims"])), attributes=attrs)
        n = len(r["dims"])
        pf = pq.ParquetFile(os.path.join(a.flat, f"refs_{r['array']}.parquet"))
        cols = [f"dim_{i}" for i in range(n)] + ["present", "path", "offset", "size"]
        for b in pf.iter_batches(batch_size=a.batch, columns=cols):
            d = b.to_pydict()
            specs = [icechunk.VirtualChunkSpec(index=[d[f"dim_{i}"][j] for i in range(n)],
                                               location=location(d["path"][j]),
                                               offset=d["offset"][j], length=d["size"][j])
                     for j in range(b.num_rows) if d["present"][j] == 1 and d["path"][j]]
            failed = store.set_virtual_refs(apath, specs, validate_containers=True)
            if failed:
                sys.exit(f"{r['array']}: {len(failed)} refs rejected, first {failed[:3]}")
            nref += len(specs)
            pending += len(specs)
            if pending >= a.commit_every:
                snap = session.commit(f"byterefs flat store refs to {nref}")
                session = repo.writable_session("main")
                store = session.store
                root = zarr.open_group(store, mode="r+")
                pending, ncommit = 0, ncommit + 1
        if len(rows) <= 200:
            print(f"  {r['array']}: shape {r['shape']} chunks {r['chunks']}", file=sys.stderr)
    if pending or not ncommit:  # a batch commit may already hold every ref
        snap = session.commit(f"byterefs flat store {os.path.abspath(a.flat)}, target {a.target}")
        ncommit += 1
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(a.repo) for f in fs)
    if lpath:
        print(f"icechunk: {len(lpath)} overview levels in multiscales groups "
              f"{sorted(lgroups) or sorted({p.split('/')[0] for p in lpath.values()})}, "
              f"{len(ldrop)} affine level coords as spatial:transform", file=sys.stderr)
    print(f"icechunk: {nref} virtual refs, {len(coords)} coords, containers {sorted(containers)}, "
          f"snapshot {snap} ({ncommit} commits), {size / 1e6:.1f} MB, {time.time() - t0:.1f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
