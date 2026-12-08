# COSIMA ACCESS-OM2: virtual stores

Byte-reference indexes of COSIMA ACCESS-OM2-01 model output (0.1 degree
MOM5-CICE5, JRA55-do v1.4.0 interannual forcing), experiment
`01deg_jra55v140_iaf_cycle4`, 1958 to 2018, held by NCI in project cj50. No
data is copied: every form reads the original netCDF files from NCI THREDDS
(`https://thredds.nci.org.au/thredds/fileServer/cj50/`).

`catalog.json` lists one STAC collection per dataset, each in its own
directory with the forms common to every group (`mdim.vrt`, `kerchunk/`,
`icechunk/`, `flat/`, `grist/`, `stac/`).

- `access-om2-01.iaf-cycle4.ocean-2d-surface_pot_temp-1-daily-mean`: MOM
  `surface_pot_temp`, daily means on the 0.1 degree tripolar grid (2700 x
  3600), 22,280 days. The 1D axes `xt_ocean` and `yt_ocean` are nominal
  north of about 65N; the true cell centres are the 2D arrays `geolon_t`
  and `geolat_t`, joined from `output732/ocean/ocean-2d-geolon_t.nc` and
  `ocean-2d-geolat_t.nc`.

Raw payu output: names and attributes are as the model wrote them. The
2019 to 2023 extension of the experiment is in NCI project ik11, which NCI
does not publish, and is not indexed.

## Licence and citation

The model output is licensed under the Creative Commons
Attribution-NonCommercial-NoDerivatives 4.0 International License
(https://creativecommons.org/licenses/by-nc-nd/4.0/), as stated in
`access-om2/license.txt` in cj50. That licence applies to any data read
through these indexes. The file states no citation; the citation and
acknowledgement below follow COSIMA's published requests. The indexes hold byte offsets and lengths and no
data values; they are published with the agreement of an author of the
dataset.

Work that uses the data cites the model description:

Kiss, A. E., Hogg, A. McC., Hannah, N., et al. (2020). ACCESS-OM2 v1.0: a
global ocean-sea ice model at three resolutions. Geoscientific Model
Development, 13, 401-442. https://doi.org/10.5194/gmd-13-401-2020

and acknowledges COSIMA, the Consortium for Ocean-Sea Ice Modelling in
Australia (https://cosima.org.au), and NCI, with the wording COSIMA gives
at https://cosima.org.au/index.php/get-involved/.

## Reading

```sh
gdal mdim info /vsicurl/https://data.source.coop/ausantarctic/ausantarctic-scratch/cosima/access-om2-01.iaf-cycle4.ocean-2d-surface_pot_temp-1-daily-mean/mdim.vrt
```

## Provenance

Built with [raad.virtualize](https://github.com/mdsumner/raad.virtualize)
on NCI Gadi, in situ from `/g/data/cj50`, and verified against GDAL reads
of the source files before and after publication. The store meta records
the code revision and configuration.
