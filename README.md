# raad.virtualize

Virtualization of archival array collections (local file mirrors and online
datasets): one central store of byte references, from which published
cloud-native forms (kerchunk, Icechunk, VRT) are derived as projections.

This repo is a working stage and will change shape and name. This README
documents the model and the pipeline that implements it.

Project site (worked examples, published datasets, reader coverage):
<https://mdsumner.github.io/raad.virtualize/>, a Quarto website in `docs/`
rendered by `.github/workflows/pages.yml` (`quarto render docs`; new
examples go in `docs/examples/<slug>/index.qmd`, from `_template/`).


## Design

Every array dataset consists of granules (netCDF, HDF5, COG, GRIB) in which
each chunk of each array occupies a byte range. Cloud-native access to
archival data (kerchunk, VirtualiZarr, Icechunk, GDAL multidim VRT) reduces
to knowing those byte ranges and pointing readers at them, but the tools
store the information in memory or in bespoke file stores.

In this project each granule is scanned once into a durable store. Every
published form is then a projection of the store: a remap of URIs, a
selection of files, an assignment of a global index, a serialization. The
expensive operation (reading chunk indexes out of thousands of HDF5 files)
runs once per granule.

## The store

The store is a SQLite database in the byterefs/0.1 layout (specification:
[byterefs/spec](https://github.com/byterefs/spec), `spec/byterefs-0.1.md`;
stores built before 2026-11 say `mdim-refs/0.2`, the same layout). It has three layers:

- **physical**: `sources` (one row per granule, the URI as harvested, size,
  mtime) and one chunk table per array, keyed on (source, within-source
  chunk coordinate), with `present`, `offset`, `size`
- **plan**: `arrays` (shape, chunks, dtype, codec, fill, attributes) and
  `placements` (where each source's slab lands in the global array), both
  taken from a `gdal mdim mosaic` VRT
- **view**: `refs_<array>` views that join the two into global chunk
  coordinates

`meta` records the dataset name, format version, creation time, the plan
file, and the code revision and configuration that built the store.
`remap` holds URI rewrite rules per publish target.

### The source rule

A source is the URI at harvest time (`/g/data/...`, `https://...`,
`/vsicurl/...`, `/vsis3/...`) recorded verbatim. That URI is the key that
byte offsets are bound to. Remap rules are stored beside the chunk tables
and applied only when a form is rendered (local root to public https,
/vsicurl/ to https, mirror to mirror); the chunk tables are never rewritten.

Because prelim/final churn arrives as *renamed files*, a given source string
is immutable content. Incremental harvest is "scan the sources not already in
the store". Preliminary and final versions of a day coexist in the store as
distinct sources; choosing between them is a projection.

## Projections

Dataset-specific logic lives in projections, applied at publish time:

- date extraction and global index assignment, delegated to `gdal mdim
  mosaic` (the plan)
- dedup policy (prefer final over preliminary, or keep both as two canons)
- URI remapping to whichever endpoint a published form should reference
- array metadata (dtype, chunk shape, codec, fill, coordinates), read from
  the plan and the first source

A "canon" is the store plus a projection: the OISST daily cube is the store
joined with the mosaic concatenation. One store can carry many canons.

## Published forms

Six renderings, all from the store and none derived from another:

1. **Flat refs store**: `arrays.json`, `refs_<array>.parquet` and
   `sources.parquet`. Read by wxylib (`wxy-refs`) and by any Parquet reader.
   `arrays.json` also states dimension types and directions and, per array,
   the chunk grid size, present and absent chunks and referenced bytes.
2. **GDAL multidim VRT**: rebuilt from `placements`, so it can be remapped.
   An array with overview levels (arrays whose `overview_of` names it)
   lists them in `<Overviews>`, finest first; GDAL 3.13 and later read them
   as the array's overviews and as the band overviews of its classic view,
   and earlier GDAL ignores the element.
3. **kerchunk Parquet**: fsspec layout, readable by xarray and by GDAL
   (`ZARR:"/vsikerchunk_parquet_ref/{DIR}"`).
4. **Icechunk**: virtual references, one virtual chunk container per source
   host.
5. **STAC**: one collection per dataset (`stac/collection.json`) with
   the items in one stac-geoparquet file (`stac/items.parquet`, written
   with the `rustac` Python package, collection asset `geoparquet-items`)
   and as `stac/items.ndjson`. The collection describes the whole cube
   with the datacube extension, each variable's fill value as its
   `nodata`, and carries one asset per form above (VRT,
   kerchunk, Icechunk, flat refs, store, plan) and a `thumbnail` PNG of one
   field (`py/thumbnail.py`). An item is one source granule, or the sources
   that share a time and footprint, with one asset per source: a static
   grid of one file per array (Bedmap3, IBCSO) is one item with an asset
   per array. Items carry the time range from the plan placement, the
   bbox, and the projection fields where the grid is affine and the SRS
   known. Per-item JSON files (`stac/items/`) are written only for a
   collection of one item. The forms
   in 1 to 4 serve readers of the cube; STAC serves search, discovery and
   the granule-level readers (GDAL STACIT and GTI, gdalcubes, odc-stac,
   stackstac).
6. **grist catalog**: `grist/catalog.parquet`, the mdim catalog of the
   [hypertidy/grist](https://github.com/hypertidy/grist) catalog contract,
   one row per 2D field: `date` (date32), `dsn` (GDAL open string of the
   published `mdim.vrt`), `array`, `index` (coordinate values of every
   non-spatial dimension, `Time=1993-01-01,st_ocean=2.5`, never positions)
   and `source` (the granule behind the field, remapped to `GRIST_TARGET`,
   default `VRT_TARGET`). Derived from placements and the coordinate arrays;
   no granule is opened. Levels of the vertical dimension are a projection
   setting, `GRIST_LEVELS` (comma separated values, or `all`; default the
   first value). The STAC collection lists it as an asset with role
   `index`. The Parquet key-value metadata carries `contract` and the store
   `meta` (as `rv:<key>`).

Each form carries the store's `meta` as root attributes (STAC: `rv:meta` on
the collection).

## Pipeline

```
sources --(plan: gdal mdim mosaic)------> plan.vrt
        --(harvest: py/harvest.py)------> scan/   one Parquet fragment per source
        --(collate: R/collate.R)--------> store.sqlite   byterefs/0.1
        --(render: R/render.R)----------> out/flat/  out/mdim.vrt  out/kerchunk/
        --(icechunk: py/render_icechunk.py, from out/flat)--> out/icechunk/
        --(grist: R/grist.R, from the store)----------------> out/grist/catalog.parquet
        --(stac: R/stac.R, from the store and plan)---------> out/stac/
        --(verify: py/verify.py, py/verify_grist.py)--> every form against GDAL on the sources
        --(publish, verify-published)---> object storage, then read back and verified
```

```sh
bash run.sh config/bransynth.sh                  # synthetic BRAN-shaped, local, about 10 s
OISST_MONTHS=198109 bash run.sh config/oisst.sh  # OISST Sept 1981 from NOAA S3, about 1 min
bash run.sh config/oisst.sh                      # OISST full daily series (about 16,500 files)
BRAN_VAR=salt BRAN_MONTHS="01 02" bash run.sh config/bran.sh   # BRAN smoke test over THREDDS
BRAN_YEARS=2010 bash run.sh config/bran.sh       # one BRAN year, about 1.1M refs
bash run.sh config/bran.sh config/aadc-transfer.sh publish verify-published
GHRSST_ROOT=/path/to/MUR/v4.1 GHRSST_YEARS=2024 bash run.sh config/ghrsst.sh   # MUR netCDF, local
GHRSST_YEARS=2024 bash run.sh config/ghrsst-cog.sh   # MUR COGs on source.coop, one year
SEAICE_FIRST=20241225 SEAICE_LAST=20250105 bash run.sh config/seaice-g02202.sh   # G02202 v6 south, F17 to AMSR2
SEAICE_FIRST=20120801 SEAICE_LAST=20120814 bash run.sh config/seaice-asi-amsr2.sh   # Bremen ASI AMSR2 3.125 km south
bash run.sh config/imos-meop.sh                  # IMOS seal CTD profiles, 2024 release as one cube, about 4 min
MEOP_CANON=tags bash run.sh config/imos-meop.sh  # every tag of both releases as a group of its own
bash run.sh config/imos-sattag-nrt.sh prepare    # IMOS near real time CTD CSVs to netCDF, about 5 s
SATTAG_LOCAL=1 bash run.sh config/imos-sattag-nrt.sh   # and the store of them, one group per tag, about 1 min
```

Every leading `*.sh` argument is sourced in order (a dataset, then
optionally a publish target). Steps can be named to run a subset
(`bash run.sh config/bran.sh collate render`). Work goes to
`work/<DATASET>/` (or `$E2E_WORK`), and each step logs to `log.txt` there.
Harvest is restartable: a source whose fragments exist is skipped.

| Variable | Meaning |
|---|---|
| `WORKERS` | parallel harvest workers |
| `HARVEST_ENGINE` | `auto` (the header for classic netCDF, h5py for local netCDF4/HDF5, GDAL for remote), `gdal`, `h5py`, `cdf` |
| `HARVEST_LIMIT` | scan only the first N sources |
| `ICECHUNK_ARGS` | extra `py/render_icechunk.py` options: `--split N` chunks along the first axis per manifest (default 365, 0 for none; set it to the append unit, such as 1 for daily, for a repository that later takes incremental commits), `--commit-every N` refs (default 1M) |
| `BRAN_YEARS`, `BRAN_MONTHS`, `BRAN_VAR`, `BRAN_ROOT` | BRAN selection; a month subset gets its own dataset name |
| `GHRSST_VAR`, `GHRSST_YEARS`, `GHRSST_COG_ROOT`, `GHRSST_LISTER`, `GHRSST_QUIET_DAYS`, `GHRSST_HOLD_BACK` | GHRSST COG selection and hold-back of recent days (`config/ghrsst-cog.sh`) |
| `SEAICE_HEM`, `SEAICE_FREQ`, `SEAICE_FIRST`, `SEAICE_LAST`, `SEAICE_ARRAYS`, `SEAICE_MIRROR` | G02202 v6 selection (`config/seaice-g02202.sh`); the source list is source `cdr_sic_G02202_V6` of the aad-filelist listing corpus, read by `py/corpus.py` (`SEAICE_LISTING` for another listing, `CORPUS_BASE` for another corpus) |
| `SEAICE_HEM`, `SEAICE_FIRST`, `SEAICE_LAST`, `SEAICE_ARRAYS`, `SEAICE_MIRROR`, `SEAICE_OFFLINE`, `SEAICE_SRS` | Bremen ASI AMSR2 3.125 km selection (`config/seaice-asi-amsr2.sh`); sources listed from the Bremen server by `py/bremen_sources.py` (mirror files used only when their size matches), plan by `py/plan_lift.py` (2D files stacked on a new time axis) |
| `MEOP_CANON`, `MEOP_MATCH`, `MEOP_INLINE`, `MEOP_LAT_MAX` | IMOS MEOP CTD selection (`config/imos-meop.sh`): `cube` (the 2024 release, py/plan_concat.py) or `tags` (one group per file, py/plan_groups.py), a regex on the S3 key, the per-profile variables inlined in the cube, the latitude at and north of which positions are left out of the STAC extents; the source list is an anonymous listing of imos-data, read by `py/s3_sources.py` |
| `SATTAG_CAMPAIGNS`, `SATTAG_RAW`, `SATTAG_NC`, `SATTAG_NC_URL`, `SATTAG_LOCAL` | IMOS near real time CTD selection (`config/imos-sattag-nrt.sh`): the campaigns, the CSVs, the netCDF files written from them by `py/sattag_nrt_nc.py` and their public URL, and `1` to reference the local files |
| `KERCHUNK_RECORD_SIZE` | refs per kerchunk Parquet file (default 100000); a store of many one-chunk arrays takes 1 |
| `STAC_EXTENTS` | per-source bbox and time range (TSV from the planners' `--extents`), for sources that are not grids |
| `STAC_THUMB_SOURCE`, `STAC_THUMB_TRANSPOSE` | the thumbnail's source (regex on its path; default the last placement) and `1` to draw the last dimension down |
| `OISST_MONTHS`, `OISST_PRELIMINARY`, `OISST_MIRROR`, `OISST_MD5` | OISST v2.1 selection (`config/oisst.sh`); the source list is an anonymous listing of the NOAA bucket, read by `py/oisst_sources.py` |
| `VERIFY_WINDOWS` | explicit `--window ARRAY:START:COUNT` checks |
| `STAC_TARGET` | remap target for STAC item hrefs (default `KERCHUNK_TARGET`) |
| `STAC_BASE` | URL of the published dataset prefix; collection asset hrefs become absolute and carry a GDAL open string (`rv:gdal`). Without it the hrefs are relative to the published layout. |
| `STAC_ITEM_FILES` | `auto` (default) writes `stac/items/<id>.json` only for a collection of one item; `1` always, `0` never. The ndjson and stac-geoparquet forms are always written |
| `STAC_GEOPARQUET` | `0` skips `stac/items.parquet`; otherwise written where the `rustac` Python package (or command) is installed, and listed as the collection asset `geoparquet-items` |
| `STAC_THUMBNAIL`, `STAC_THUMB_ARRAY`, `STAC_THUMB_PALETTE`, `STAC_THUMB_LOG10`, `STAC_THUMB_WIDTH` | the collection's `thumbnail.png` (`py/thumbnail.py`): `0` skips; the array (default the first of `ARRAYS`), palette (`viridis`, `topo`, `ice`), log10 stretch, width in pixels (512) |
| `GRIST_LEVELS` | values of the vertical dimension in the grist catalog, comma separated, or `all` (default the first value) |
| `GRIST_ARRAYS` | arrays in the grist catalog (default every referenced array) |
| `GRIST_TARGET` | remap target for the grist `source` column (default `VRT_TARGET`) |
| `GRIST_BASE` | URL of the published dataset prefix for the grist `dsn` (default `STAC_BASE`; without either, dsn is the local `out/mdim.vrt`) |
| `GRIST_VERIFY_BOUNDARIES` | source changes checked per array and level by `py/verify_grist.py` (default 8, plus every change of source directory; `all` for every one) |
| `GRIST_VERIFY_WINDOW` | side of the window `py/verify_grist.py` reads from each checked field (default 0, the whole field; 2048 in `config/ghrsst-cog.sh`) |
| `S3_SYNC_ARGS` | extra `py/s3_sync.py` options for an obstore publish, e.g. `--skip-same-size` to resume after an expired token |
| `PYTHON`, `RSCRIPT`, `GDAL` | executables (`PYTHON` defaults to `python`, or `python3` where there is no `python`) |
| `R_LIB` | R library used ahead of the system one (default `./r-lib`) |
| `PUBLISH`, `AADC_PREFIX` | publish prefix (`/vsis3/...`), set by a publish config |
| `SOURCECOOP_REPO`, `SOURCECOOP_PREFIX`, `SOURCECOOP_PRODUCTION` | source.coop publish target (`config/source-coop.sh`) |

### Environment

conda-forge:

```sh
micromamba create -n rv -c conda-forge python=3.12 "gdal>=3.12" libgdal-netcdf \
  libgdal-hdf5 libgdal-arrow-parquet pyarrow numpy h5py fsspec aiohttp netcdf4 \
  icechunk zarr xarray r-base r-dbi r-rsqlite r-jsonlite r-xml2 r-arrow r-blob \
  imagecodecs fastparquet
```

`imagecodecs` and `fastparquet` are needed only for TIFF sources with a
predictor (the GHRSST COGs): the Icechunk render and the Python kerchunk
check in verify use them. In the docker image, `pip install imagecodecs
fastparquet`.

Or the hypertidy image, with the missing R packages installed once into
`./r-lib` by the `deps` step:

```sh
docker run --rm -ti -v $(pwd):$(pwd) -w $(pwd) \
  -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY ghcr.io/hypertidy/gdal-r-python:dev bash
bash run.sh config/bran.sh deps
```

The container runs as root, so `work/` and `r-lib/` are root-owned on the
host. `deps` installs Posit Package Manager binaries for the distro where it
can, so arrow does not build from source.

### Publishing

`config/aadc-transfer.sh` targets the AADC transfer bucket
(`transfer.data.aad.gov.au`, path style; private, keys from the AADC
website). Credentials come from `AWS_ACCESS_KEY_ID` and
`AWS_SECRET_ACCESS_KEY` in the environment and are not stored. `publish`
syncs `out/`, `plan.vrt`, `store.sqlite` and `sources.meta.tsv` (when the
config's lister wrote one) to `<prefix>/<DATASET>/`.
`verify-published` reads the VRT, kerchunk and Icechunk forms back from the
bucket and checks them against GDAL on the sources.

`publish` is gated on `verify`. When every check of the `verify` step passes
(`py/verify.py`, and `py/verify_grist.py` where there is a grist catalog),
`py/verify_record.py` writes `out/verify.json`: the result, the checks, the
time, and the store it checked (size, mtime, and the meta `created`,
`generator` and `dataset`). The steps `plan`, `harvest`, `collate`, `render`,
`icechunk` and `grist` remove that record before they run, and `publish`
stops unless a record matches the store as it is now. A failed verify
therefore blocks a publish run as a separate invocation. The record is
published with `out/`, so the product carries the verify outcome of its
build.

The grist catalog check (`py/verify_grist.py`, in `verify` and
`verify-published`) takes the first and last row of each array and level and
the first row after a change of `source`, opens `dsn` with the GDAL
multidimensional API, resolves `index` against the dsn's indexing variables
(dates at day resolution, numbers within a relative 1e-6), reads the 2D slice,
and compares its checksum and values with the same field read from `source`,
resolved against the source's own coordinates. `verify` opens the local
`out/mdim.vrt` in place of dsn; `verify-published` reads the catalog from
`GRIST_BASE` (or `STAC_BASE`) and opens each dsn as written. `grist` and `stac`
both depend on the published URL, so rerun them with the publish config
sourced before `publish`.

`config/source-coop.sh` targets a source.coop product (`SOURCECOOP_REPO`,
default `ausantarctic/ausantarctic-scratch`, the drafting product for all
index families) through the data proxy S3 API, with the product's temporary
credentials in the same variables plus `AWS_SESSION_TOKEN`.
In the scratch product each dataset goes under its group's prefix
(`PRODUCT_GROUP` in the dataset config: `bluelink/`, `ghrsst/`, `oisst/`,
`seaice/`, one per `products/<group>/`), with the root catalog at the
product root (`bash catalog.sh products config/source-coop.sh check publish`).
In any other product `SOURCECOOP_PREFIX` defaults to `virtual`. Any other
`ausantarctic/` product is refused unless `SOURCECOOP_PRODUCTION=1`.
`py/s3_rm.py` empties a prefix one object at a time (the proxy has no batch
delete).
`py/sourcecoop_check.py ACCOUNT/PRODUCT` checks that a product takes the
writes publish and Icechunk need. `verify-published` with `AWS_NO_SIGN_REQUEST=YES`
reads the forms back anonymously. Layout and promotion:
[docs/ghrsst-source-coop.md](docs/ghrsst-source-coop.md).

`catalog.sh products/<product>` builds the root STAC catalog of a product
(`product.json`, `datasets.tsv`, `README.md` under `products/`), one child
per dataset; `check` fails when a dataset has no published collection, and
`publish` writes the product files at the prefix root.
`hpc/nci/submit-product.sh` submits the build and publish jobs for every row.
Template and layout: [docs/indexes-only-product.md](docs/indexes-only-product.md).

### Stale sources

A config whose sources come from the aad-filelist listing corpus
(seaice-g02202, oisst, seaice-asi-amsr2) writes a build record,
`sources.meta.tsv`: one row per source file with the corpus source id, the
path as harvested, the URL as listed, and the size, mtime, etag and
`last_changed` known at build time. The `stale` step (not run by default)
compares it with the corpus now and lists every referenced file the corpus
no longer lists (`removed`) or lists with a different etag, else a different
size (`changed`): a file replaced at the same URL leaves the store's byte
offsets pointing at the wrong bytes. It writes `stale.tsv` and exits 1 when
anything is stale (`STALE_ARGS=--warn` to report only). The published copy
of the record works the same way, from anywhere:

```bash
python py/stale.py --meta https://data.source.coop/ausantarctic/ausantarctic-scratch/oisst/oisst-v2.1-daily/sources.meta.tsv
```

### Reading the outputs

```python
import icechunk, xarray as xr, zarr
zarr.config.set({"async.concurrency": 4})   # THREDDS resets connections at the default of 10
st = icechunk.local_filesystem_storage("work/bran2023-daily-temp/out/icechunk")
repo = icechunk.Repository.open(st, authorize_virtual_chunk_access={
    "https://thredds.nci.org.au/": icechunk.credentials.HttpAccess})
ds = xr.open_zarr(repo.readonly_session("main").store, consolidated=False)
```

A published dataset read from source.coop, as Icechunk with concurrency
capped ([examples/read_bluelink_icechunk.py](examples/read_bluelink_icechunk.py))
and as mdim VRT through gdalxarray
([examples/read_bluelink_mdimvrt.py](examples/read_bluelink_mdimvrt.py)),
described in [docs/reading-published-stores.md](docs/reading-published-stores.md).

```sh
gdal mdim info /vsis3/aadc-transfer/michae_sum/e2e/bran2023-daily-temp/mdim.vrt
gdal mdim info 'ZARR:"/vsikerchunk_parquet_ref/{work/bran2023-daily-temp/out/kerchunk}"'
```

The STAC catalog, in R (rstac, gdalcubes) and from GDAL:

```r
coll  <- jsonlite::fromJSON("work/ghrsst-mur-cog-analysed_sst-2024/out/stac/collection.json")
coll$assets$icechunk$`rv:virtual_chunk_containers`   # prefixes to authorize
feats <- lapply(readLines(".../out/stac/items.ndjson"), jsonlite::fromJSON, simplifyVector = FALSE)
ic <- gdalcubes::stac_image_collection(feats, asset_names = "data", url_fun = identity)
```

```sh
gdal raster info GTI:work/ghrsst-mur-cog-analysed_sst-2024/out/stac/items.parquet   # 2D mosaic
ogrinfo -so work/ghrsst-mur-cog-analysed_sst-2024/out/stac/items.parquet items      # items as a vector layer
```

`url_fun = identity` because gdalcubes prefixes `/vsicurl/` to every href
by default, which breaks local paths. rstac `read_items()` on a local static
catalog resolves item links to `:///path` and fails; over https it is
unaffected.

Known limits for readers: TIFF `PREDICTOR=2` (horizontal differencing,
restarted on every row) is written as the `imagecodecs_delta` filter, as
tifffile writes it; numcodecs `delta` runs over the flattened chunk and
decodes the first value of every row wrongly. Readers of the kerchunk and
Icechunk forms then need imagecodecs (`imagecodecs.numcodecs.register_codecs()`
or `imagecodecs.zarr.register_codecs()`), and GDAL's Zarr driver reads
neither form; the VRT form reads the TIFFs directly and is unaffected.
fsspec's reference filesystem, given no `remote_protocol`, takes the protocol
of the chunks from the first reference it iterates. In a store with absent
chunks that can be an empty path, which reads back as NaN, and the open fails
("argument of type 'float' is not a container or iterable"). Pass
`remote_protocol="https"` for the published kerchunk forms (`py/verify.py`
states it). GDAL's Zarr v3 reader has no `numcodecs.shuffle`,
so GDAL does not read shuffled arrays from the Icechunk store (kerchunk is
Zarr v2 and is read). xarray decodes packed int16 to float64 from the
Icechunk and kerchunk stores, because the JSON attributes do not keep the
float32 type of `scale_factor`. In the VRT form a TIFF source is a
`<SourceBand>`, and GDAL (3.12.3 to current master) reads it with a RasterIO
window of `count * step` cells per axis. An index view (`GetView("[0]")`)
then returns the array's no-data value (0 where none is set) without an
error, and a strided view (`[::2,::2]`) fails at the raster edge or returns
decimated or overview values in place of every second element. Contiguous
slices are read correctly: use `[0:1]` in place of `[0]`, read the
contiguous window and subsample it for a strided selection, and use the
declared overviews for a reduced view. Results and findings are in
[docs/results.md](docs/results.md).

## Files

- `catalog.sh`, `py/catalog.py`: product catalog. `products/*/`: products
  (dataset lists, no code).
- `py/corpus.py`: source lists from the aad-filelist listing corpus, and
  the build record; `py/stale.py`: the record against the corpus now.
- `run.sh`: driver. `config/*.sh`: datasets (sources, arrays, remap rules,
  render targets) and publish targets.
- `py/harvest.py`: harvest engines (GDAL `GetRawBlockInfo`, h5py
  `chunk_iter`, the TIFF tile index for GeoTIFF sources, and the header of a
  classic netCDF file, `py/cdf.py`). `py/plan_concat.py`: the plan that
  joins classic netCDF files along a dimension with no coordinate (Argo-style
  profile files), 1D variables inlined; `py/plan_groups.py`: the plan of one
  group per file, each variable whole. `py/s3_sources.py`: source list,
  build record and stale check from an anonymous S3 listing.
  `py/plan_cog.py`: the plan for a daily GeoTIFF series, in the
  hypertidy/vrtstack form (`gdal mdim mosaic` does not take GeoTIFF). `py/probe_harvest.py`: request and byte counts for one
  source. `R/stac.R`: the STAC render. `py/render_icechunk.py`, `py/verify.py`: Icechunk render and
  verification. `py/make_bran_synth.py`: BRAN-shaped synthetic files with
  unwritten chunks.
- `R/mdimrefs.R`: the byterefs/0.1 reference implementation, copied with a
  JSON precision fix. `R/mdimrefs_pipeline.R`: directory ingest, flat store,
  VRT renderer and the kerchunk writer from blocklist (vendored with the
  same fix). `R/collate.R`, `R/render.R`: steps 3 and 4.
  `R/install-deps.R`: the `deps` step.
- `examples/`: reader scripts for published stores.
- `sql/chunk_index.sql`: DuckDB chunk index over the leading two dims of
  any flat refs store (local or https); worked example on the site under
  Examples.
- `legacy/`: the earlier two-table OISST store (`store.R`, `oisst_harvest.R`,
  `oisst_to_icechunk.py`). The release artifact `oisst-refs.sqlite` and
  [with-oisst-gdal.md](with-oisst-gdal.md) use that layout.

## Current state

Release `v0.1.0` (2026-11-26). 31 datasets in 11 product groups are
published; the [Datasets](docs/published.md) page lists them with their
freshness.

- **Scratch product** `ausantarctic/ausantarctic-scratch` (drafts):
  - sea ice (G02202 v6 daily south and north, ASI AMSR2 v5.4 daily south);
  - OISST v2.1 daily;
  - GHRSST MUR `analysed_sst`;
  - Bluelink BRAN daily, nine variables;
  - IMOS MEOP CTD profiles, the 2024 cube and one group per tag;
  - IMOS near real time CTD profiles, campaigns ct189 and ct190;
  - ESA CCI ocean colour v6.0, six datasets;
  - ACCESS-ESM1.6 historical ocean temperature.
- **Product repositories on source.coop**, the virtual forms beside the
  COGs:
  - Bedmap3 (`ausantarctic/bedmap`);
  - BedMachine v4.1 (`ausantarctic/bedmachine`);
  - IBCSO v1 (an archive), v2 and the 2024, 2025 and 2026 annual releases (`ausantarctic/ibcso`);
  - GEBCO 2024 to 2026 (`ausantarctic/gebco`).
- A plan of nested groups (the MEOP per-tag store) is a store whose arrays
  and dimensions are named by path (`g/TEMP`), rendered as nested groups in
  every form.
- The legacy two-table OISST store is the release artifact
  `oisst-refs.sqlite` (16,387 files, `legacy/`).

[STATUS.md](STATUS.md) holds the pull requests in flight, the republish
queue for the new schemes (assertions, VRT overviews, the viewer), open
issues, decisions and dangling threads. [LEDGER.md](LEDGER.md) holds facts
learned, each with its check, including build timings and scale limits.
The [viewer strategy](docs/viewer-strategy.md) and the plan for
[production jobs](docs/production.md) are on the site.

## Roadmap

- Feed the store from local file mirrors (the raad collection on openstack):
  the schema is dataset-agnostic.
- GHRSST COGs (source.coop): the full `analysed_sst` series (about 22.8M
  refs) as the Icechunk scale test, then the other variables. An async-tiff
  harvest engine would read the tile indexes faster than GDAL.
- Further BRAN variables and years. Beyond a few years of BRAN, materialise `refs_<array>` (the
  view has no index) and batch the mosaic.
- Record attribute types in the store, so readers keep float32 packing.
- Production jobs that keep each store current and up to standard
  ([docs/production.md](docs/production.md)).
- Longer term this store is a prototype of the reference-extraction model
  proposed for GDAL itself (`gdal mdim` chunk-reference extraction, built on
  `GDALMDArray::GetRawBlockInfo`): the same table, produced by one code path
  for every driver, consumable as a virtual multidim store.

---

![Arrays and tables, better together](docs/images/high-five.jpg)

## Code of Conduct

Please note that the raad.virtualize project is released with a [Contributor Code of Conduct](https://contributor-covenant.org/version/2/1/CODE_OF_CONDUCT.html). By contributing to this project, you agree to abide by its terms.
