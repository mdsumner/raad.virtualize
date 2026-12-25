---
title: "ESA Ocean Colour CCI on source.coop"
---

Build of the ESA Ocean Colour CCI v6.0 indexes in the `oceancolour/` group of
`ausantarctic/ausantarctic-scratch`. The THREDDS server at
www.oceancolour.org is distant and slow for range reads, so the selected
variables are copied once as COGs to Pawsey Acacia and the virtual forms
reference the COGs (the GHRSST pattern), not the netCDF files. The
datasets are `chlor_a` with its log10 bias and RMSD, and `kd_490` with its
bias and RMSD (published 2026-12-03), each monthly and 5-day.

## Products

Each THREDDS product folder (`v6.0-release/geographic/<cadence>/<product>/`)
holds one netCDF per time step with three data variables on the same grid,
and per-sensor observation counts that are not converted:

| Product | Variables (units) | Algorithm tag in the file name |
|---|---|---|
| `chlor_a` | `chlor_a` (mg m-3), `chlor_a_log10_bias`, `chlor_a_log10_rmsd` | `OCx` |
| `kd` | `kd_490`, `kd_490_bias`, `kd_490_rmsd` (m-1) | `KD490_Lee` |

`kd_490` is the diffuse attenuation coefficient of downwelling irradiance
at 490 nm (Lee 2005, with pure-water backscatter from Zhang 2009, as the
SeaDAS `Kd_lee` algorithm). Both products have 349 monthly files (1997-09
to 2026-09) and 2,127 5-day files (to 2026-09-18). In a kd file `kd_490`
has valid pixels where its bias and RMSD are fill (6,949 in 2025-01). The
release has no euphotic depth variable: the files' `history` lists the
variables composited from the daily files (Rrs, adg, aph, atot, bbp,
chlor_a, kd_490 and the water classes), and a euphotic depth computed from
`kd_490` is a derived field, not a reference to upstream values.

## COG settings

`py/esacci_cog.py` writes one COG per variable per netCDF file:

| Setting | Value | Reason |
|---|---|---|
| Compression | ZSTD level 17 | write-once product |
| Predictor | none | a predictor is written as a filter GDAL's Zarr driver does not read |
| Tiles | 512 x 512 | one tile is one Zarr chunk; 17 x 9 tiles per grid |
| `SPARSE_OK` | FALSE | every tile has a reference; an all-NaN tile is a few hundred bytes |
| Type and values | as in the netCDF (Float32 for every variable) | |
| Nodata | NaN, from the netCDF `_FillValue` 9.96921e+36 | becomes the Zarr `fill_value`; `--fill source` keeps the netCDF value |
| CRS, geotransform | EPSG:4326, (-180, 1/24, 0, 90, 0, -1/24) | the netCDF's grid mapping (`crs`, `latitude_longitude`) has no datum and no data variable refers to it; the Product User Guide (D4.2, issue 6.5, section 7.4) gives WGS 84. Its coordinates are checked to 1e-6 degree |
| Overviews | AVERAGE, x2 to x32 | indexed as arrays `<var>_x2` .. `<var>_x32` on dims `y_x<f>`, `x_x<f>` (`ESACCI_OVERVIEWS`, default 1; py/plan_cog.py --overviews) |

Each COG is read back and compared with the netCDF array before it is
renamed into place; the NaN pixels must be exactly the netCDF fill pixels.
The COG metadata records the source URL, size and SHA-256 of the netCDF, and
each run writes `manifest/<UTC time>.tsv` under the COG root (COG, source,
sizes, checksums, pixel counts).

Layout under the COG root, from the THREDDS path, with the upstream product
folder (`chlor_a`) replaced by the variable:

```
v6.0-release/geographic/monthly/chlor_a/1997/ESACCI-OC-L3S-CHLOR_A-MERGED-1M_MONTHLY_4km_GEO_PML_OCx-199709-fv6.0_chlor_a.tif
v6.0-release/geographic/monthly/kd_490/1997/ESACCI-OC-L3S-K_490-MERGED-1M_MONTHLY_4km_GEO_PML_KD490_Lee-199709-fv6.0_kd_490.tif
```

## Time axis

`ESACCI_CADENCE` (monthly, 5day, daily) selects the THREDDS folder and the
`py/plan_cog.py --cadence`:

- `month`: one step per calendar month, the first day of the month as days
  since 1970-01-01 (`InlineValues`)
- `5day`: one step per 5-day period. The calendar is taken from the file
  dates: periods starting on days 1, 6, 11, 16, 21 and 26 of each month,
  on day of year 1, 6, ..., 361 (the OC-CCI 5-day product, restarting each
  1 January), or a continuous 5-day sequence. Dates fitting none stop the
  plan.
- `day`: one step per day

A step with no file is a hole, listed by the plan step; `ESACCI_MAX_MISSING`
stops the plan when there are more (default 0 monthly, 60 5-day, 300 daily,
since the early SeaWiFS record has real gaps). The 5-day and daily datasets publish STAC items
as ndjson and stac-geoparquet only (`STAC_ITEM_FILES=0`).

## Procedure on Setonix

Conversion, from the repository root (`rclone` uses its own configuration for
the `pawsey1197` remote; no keys are set in the job):

```sh
# smoke test: two files of 2025
sbatch --export=ALL,ESACCI_YEARS=2025,ESACCI_LIMIT=2 hpc/pawsey/esacci-cog.slurm
# the full monthly series; resubmit as is after a timeout
sbatch hpc/pawsey/esacci-cog.slurm
# the 5-day series (index with ESACCI_CADENCE=5day as well)
sbatch --export=ALL,ESACCI_CADENCE=5day hpc/pawsey/esacci-cog.slurm
# the kd product (kd_490 and its bias and RMSD), monthly and 5-day
sbatch --export=ALL,ESACCI_PRODUCT=kd hpc/pawsey/esacci-cog.slurm
sbatch --export=ALL,ESACCI_PRODUCT=kd,ESACCI_CADENCE=5day hpc/pawsey/esacci-cog.slurm
```

Runs take a lock (`esacci-cog.lock` beside the COG root), since they share
the download directory and the list of COGs already uploaded: a second run
waits up to an hour for the first, then fails.

### Weekly update

v6.0 is extended by new files, and nothing else adds them to Acacia. The
scrontab fragment `hpc/pawsey/scrontab.txt` runs `esacci-cog-weekly.sh`
on Sundays at 00:47 AWST: the four product and cadence pairs one after
another, each converting only the files with no COGs in the bucket. It
runs ahead of trend.chl's weekly run (04:29 AWST), which reads the 5-day
`chlor_a` COGs. The command pulls `main` in `$MYSOFTWARE/raad.virtualize`
first. Installed with scron (AustralianAntarcticDivision/trend,
`tools/scron`):

```sh
cd $MYSOFTWARE/raad.virtualize
scron enable 05-raad.virtualize hpc/pawsey/scrontab.txt
scron diff
scron install
```

The weekly job updates the COGs only. The indexes on source.coop are rebuilt
from them by the standing job on the VM (`hpc/vm/standing.sh`, Mondays 04:00
UTC; [Production](production.md)), for each dataset whose COG listing differs
from its published store.

`ESACCI_PRODUCT` selects the THREDDS product folder and its three
variables (`ESACCI_VARS` overrides them). The COGs of the three kd
variables are about 75 GB monthly and 330 GB 5-day, from the sizes of the
chlor_a COGs (25 and 110 GB per variable) and the kd trial (about 75 MB
per monthly COG).

Index over the local COGs, remapped to the public Acacia URL, then publish to
scratch from a login node (the source.coop keys last one hour):

```sh
bash hpc/pawsey/singularity-run.sh run.sh config/esacci-oc.sh
bash hpc/pawsey/singularity-run.sh run.sh config/esacci-oc.sh config/source-coop.sh publish verify-published
bash hpc/pawsey/singularity-run.sh catalog.sh products/oceancolour config/source-coop.sh publish
```

The build steps can also run as a batch job sized for the harvest (4 cores,
no `--mem`; see the header of `hpc/pawsey/run.slurm` for the measurements):

```sh
sbatch --export=ALL,ESACCI_CADENCE=5day,RUN_ARGS="config/esacci-oc.sh config/source-coop.sh" hpc/pawsey/run.slurm
```

The local `verify` step reads the forms, which reference the public URL, so
the COGs are uploaded before the index is built.

## Build from the public COGs

`ESACCI_COG_ROOT=public` reads the COGs at `ESACCI_COG_URL` over HTTPS, so
the index builds on any host with the image (the Nectar VM, for example) and
does not depend on the Setonix scratch copy. The bucket serves no listing
over HTTPS, so `sources` lists it once through its S3 API, anonymously;
every other step reads `/vsicurl/<ESACCI_COG_URL>/...`, the path each source
is stored as, and needs no S3 settings beside the publish config's own:

```sh
export ESACCI_COG_ROOT=public ESACCI_CADENCE=5day ESACCI_VAR=chlor_a
bash hpc/vm/docker-run.sh run.sh config/esacci-oc.sh config/source-coop.sh
# with source.coop credentials exported
bash hpc/vm/docker-run.sh run.sh config/esacci-oc.sh config/source-coop.sh publish verify-published
```

A republish leaves the previous Icechunk repository's objects behind:
`py/s3_sync.py --delete` on the dataset's `icechunk/` prefix removes them
(the republish queue in `STATUS.md` of the repository).

## Open points

- Variables: the job converts the three data variables of a product from
  each download (`ESACCI_PRODUCT`, `ESACCI_VARS`); the per-sensor
  observation counts in the same files are not converted. Each variable is
  its own dataset (`ESACCI_VAR`). The `iop` and `rrs` products are not
  converted.
- Thumbnails: `chlor_a` and `kd_490` are drawn on a log10 stretch, so
  their collections have no `renders` entry; the bias and RMSD variables
  are stretched linearly and have one.
- Annual and 8-day cadences are not planned.
- Re-runs skip COGs already written; a file changed upstream under the same
  name is not detected (v6.0 is a fixed release, extended by new files).
- Coverage is global.
