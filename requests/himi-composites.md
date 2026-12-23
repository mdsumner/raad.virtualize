# Request: monthly composites for the 2025-26 HIMI voyages

Status: built 2026-12-21, uploaded 2026-12-22 to Acacia, GEBCO
elevation added 2026-12-23, public:
`https://projects.pawsey.org.au/aad-derived/requests/himi-derived/`
(`README.md`, `layers.tsv`, `data/`, `rendered/`, `maps/`, and
`himi-voyages-2025-26.zip` with all of them; 130 files, 524.8 MiB, each
equal to the local file by `rclone check`). The bucket serves no listing
over HTTPS, so links name a file. Code: `examples/himi_composites.py`.

## Request

Chlorophyll, sea surface height, sea surface temperature, mixed layer depth,
sea surface salinity and euphotic depth, as monthly composites centred on two
voyages (sampling 2025-10-10 to 2025-10-24 and 2025-12-27 to 2026-01-24), for
42-72.5 S, 55-95 E. Delivered as data GeoTIFFs and rendered GeoTIFFs.

## Sources

| Variable | Voyage periods (30 days) | Calendar months |
|---|---|---|
| Chlorophyll, Kd490 | `esacci-oc-v6.0-5day-*` | `esacci-oc-v6.0-monthly-*` |
| Sea surface temperature | `ghrsst-mur-cog-analysed_sst` | the same, daily |
| Mixed layer depth, salinity | `bluelink-daily-mld`, `bluelink-daily-salt` | BRAN2023 `month/` files; daily for 2026-01, which has no monthly file |
| Sea surface height | DUACS MY 1/8 degree daily, raad mirror | the same; the mirrored monthly product ends in 2024 |

Elevation (added on request, no period) is the region's cells of
`GEBCO_2026.tif` in `ausantarctic/gebco`, not resampled. Over Antarctica it
is the ice surface: within 25 m of Bedmap3 `surface_topography` at six points.

Two gaps: there is no DUACS store, and `bluelink-month-*` is not published.

## Method

The voyage periods are 2025-10-03 to 2025-11-01 and 2025-12-27 to 2026-01-25:
the six ESA CCI 5-day periods centred on each voyage, applied to every
variable. A file dated D covers D to D+4 (`time_coverage_start` and
`time_coverage_end`). Composites are arithmetic means, as in the ESA CCI
files. Euphotic depth is Morel et al. 2007 Eq. 10. Their Eqs 9 and 9' give
Kd(PAR) for the first one or two attenuation lengths only, so 4.6 / Kd(PAR)
is not used.

## Run

```sh
O=work/himi-composites
for s in chl_5day chl_month kd_5day kd_month sst adt sla mld mld_month sss sss_month; do
  python3 examples/himi_composites.py fetch $s --out $O &
done; wait
python3 examples/himi_composites.py compose --out $O
python3 examples/himi_composites.py gebco --out $O
python3 examples/himi_composites.py check --out $O
python3 examples/himi_composites.py render --out $O --land ne_10m_land.shp
```

## Checks, 2026-12-21

- BRAN daily means equal the BRAN monthly files for October and December 2025:
  maximum difference 0 m (`mld`) and 4e-6 psu (`sss`), same mask.
- ESA CCI 3 October to 1 November composite against the October product: log10
  correlation 0.984 (`chlor_a`) and 0.976 (`kd_490`), median ratio 1.000.
- Extent, CRS and orientation of all 86 GeoTIFFs.
