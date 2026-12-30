# Bluelink ReANalysis: daily surface temperature

**In preparation: no data is published yet.** Daily mean ocean temperature at
2.5 m depth from the Bluelink ReANalysis (BRAN, CSIRO), 1 January 1993 to
31 July 2026, near-global at 0.1 degree. One Zarr v3 store, in Sydney
(ap-southeast-2).

The values are a copy, unlike the
[virtual stores](https://source.coop/ausantarctic/ausantarctic-scratch) of
Bluelink, which refer to the netCDF files at NCI and hold every depth and
eight more variables.

## Reading

```python
import xarray as xr
ds = xr.open_zarr("https://data.source.coop/ausantarctic/bluelink-surface/bluelink-daily-temp-surface/zarr")
ds.temp.sel(Time="2024-01-15").isel(st_ocean=0)
```

```sh
gdal mdim info /vsicurl/https://data.source.coop/ausantarctic/bluelink-surface/bluelink-daily-temp-surface/mdim.vrt
```

## Contents

| | |
|---|---|
| Array | `temp`, 12,265 days x 1 level x 1,500 x 3,600, int16 with scale and offset, degrees C |
| Source | BRAN2020 before 2010, BRAN2023 from 2010 |
| Chunks | 1 day x 300 x 300 cells, Blosc (zstd, shuffle) |
| `zarr/` | the store: 384 shards, each 32 days of the whole grid, about 120 MB |
| `mdim.vrt` | GDAL multidimensional VRT over `zarr/`, by relative path |
| `flat/` | byte references (Parquet): the offset and length of each chunk inside its shard |

`mdim.vrt` and `flat/` are virtual forms of this product's own objects, not of
the files at NCI.

The layout suits maps: one day is 60 chunks of one object. A time series at
a point reads one chunk for every day.

## Technical note: what the copy involves

The surface is 44 GB of the 2,051 GB of daily `temp` files, spread through
403 of them. The index behind the virtual store already lists the file,
offset and length of every chunk, so the copy reads those bytes and no
others.

1. **Index.** Select the surface rows: 735,900 chunks of 37.5 million.
2. **Pack.** Read each day's chunks, decompress them (which tests the zlib
   checksum), compress them with Blosc, and write 32 days to an object. The
   stored integers do not change. The source compression is not kept because
   GDAL (3.13.4) does not read its shuffle filter in Zarr v3.
3. **Check.** Compare whole days with the netCDF: the first and last, both
   sides of the change from BRAN2020 to BRAN2023, and random ones.
4. **Push.** Write `flat/` and `mdim.vrt` from the shards, upload, compare
   the ETag of every object with its file, and compare days read back from
   the public address with the netCDF.

Steps 1 to 3 are one job on NCI Gadi and step 4 another, both on the data
mover queue (one core).

| Step | January 2024, VM over THREDDS | January 2024, Gadi | Full series, Gadi |
|---|---|---|---|
| Store size | 0.11 GB | | |
| Pack | 50 s | not run yet | not run yet |
| Check | 15 s (6 days) | not run yet | not run yet |
| Push to Sydney | not run | not run yet | not run yet |
| Read back | not run | not run yet | not run yet |

The VM column is a test of the jobs away from NCI, where each read crosses
the network. Times are from the `timings.tsv` that the jobs write.

## Provenance and terms

Source: BRAN2023, https://dx.doi.org/10.25914/2wxj-vt48, and BRAN2020, on
NCI project gb6. BRAN output is made freely available by CSIRO Bluelink and
is supported by the Bluelink Partnership: a collaboration between the
Australian Department of Defence, Bureau of Meteorology and CSIRO.

Terms for redistribution: to be confirmed with CSIRO Bluelink before
publication.

Built with [raad.virtualize](https://github.com/mdsumner/raad.virtualize)
(`py/pack_shards.py`, `hpc/nci/bluelink-pack.pbs`, `hpc/nci/bluelink-push.pbs`).
