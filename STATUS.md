# Status

Open work for raad.virtualize and the stores it publishes: pull requests in
flight, the republish queue, open issues, decisions and dangling threads. A
PR that starts, finishes or parks a thread updates this file. Facts learned
on the way, each with its check, are in [LEDGER.md](LEDGER.md).

Last updated 2026-12-30.

## Pull requests in flight

- `imos-nrt-ctd`: dataset `sattag-ctd-nrt` in `imos-tracking`, the near real
  time CTD profiles of campaigns ct189 and ct190 (33 tags, 19,894 profiles).
  Published 2026-12-25 from build `4926466`: `verify` and `verify-published`
  936 SAME, 0 DIFFERENT each, so the catalog row can merge. `verify` runs on
  the host (`hpc/vm/imos-sattag-nrt-publish.sh`). Open: the licence (the
  CSVs state none), a rebuild when the CSVs change (`stale`), and the
  dataset's retirement once MEOP releases the two campaigns.
- #163 (`standing-review-2026-12`): the review of 2026-12-17 (Production
  jobs): GHRSST MUR joins `hpc/vm/standing.tsv`, `py/behind.py` reads
  the dates of MUR file names, two LEDGER rows. MUR was published
  through the job on 2026-12-17, so the row can merge.
- aad-filelist #15: `recheck_days` 60 for `amsr2_asi_s3125` (was 7).
  Merged before 2026-12-21 02:00 UTC, that day's corpus run records the
  37 rewritten ASI files before the standing job.

Merged since the last update: #125 (assertion step), #128 (header-signed
DeleteObject in `s3_sync.py`), #129 (`verify --plan-remap`), #130 (named
remap roots, the `remap` step), #131 (`SOURCE_READ_REMAP` for the
thumbnail), #132 (`thumbnail.py` reads 4D HDF5 fields and CF packing),
#134 (assertion documents for the COG products), #135 (`spatial:`
registration at `v0.1`, Portolan findings), #136 and #137 (the VM's
portolan-browser site with `fix/geozarr-0.10`), #138 (a `renders` entry
from the thumbnail stretch), #139 (step 5 published), #140 (`nodata` from
the store's fill, Bluelink republished), #141 (step 5 leftovers deleted,
sea ice browser forms), #142 (the Portolan drafts on main), #143 (step 7:
ESA CCI documents, exact `plan_cog.py` coordinates, the public-COG build),
#144 (step 7 published; why no raad pyramid reaches Portolan), #145 (the
weekly published check), #146 (its report on the Datasets page), #147
(the standing job for the `append` datasets), #148 (OISST through the
job, the weekly schedule), #149 (G02202 south through the job), #150 (G02202 north through the
job), #151 (ASI south through the job), #152 (the ASI grist window, the
G02202 south test copy retired), #153 (the ESA CCI `kd` product), #154
(the ESA CCI COG job weekly on Setonix, a lock on the download directory),
#155 (the six ESA CCI `kd` datasets, published 2026-12-03), #157
(the ACCESS-OM2-01 standing row enabled), #158 (its dry run on Gadi), #159
(its rebuild, verify and release), #166 (IBCSO 2026, published 2026-12-24;
convention names `spatial` and `proj`; the core `zstd` codec in Icechunk).
#126 (viewer, browser step, STAC renders and viewer link) and #127 (this
file) merged on 2026-11-27. xpystac, checked before #126 merged,
opens an asset by media type: `application/vnd+zarr` opened the kerchunk
Parquet folder as a plain Zarr store, and `application/x-kerchunk-parquet`
matches no reader, so nothing that opened before stopped opening; the
Icechunk asset is unchanged.

## Republish queue

Each dataset is republished once per batch of new schemes: every Icechunk
republish leaves the previous build's objects behind (LEDGER, 2026-11-26),
and each removal is one more pass with `s3_sync.py --delete`. The schemes:

- **A**: assertions (#125). Needs `assertions/<dataset>/`.
- **O**: `<Overviews>` in the mdim VRT (#122, merged). Any `render` from
  `93f68a3` on.
- **V**: viewer (#126). The STAC link comes from the `stac` step. A
  `browser` asset is needed only where the chunk host sends no CORS header
  (the relay).
- **R**: the float `_FillValue` fix (#117, closed). Bluelink only. The
  relocatable default was dropped (Open issues).

`#121` (Icechunk `repo` file uploaded last) applies to every republish and
needs no step.

| Group | Dataset | A | O | V | State |
|---|---|---|---|---|---|
| seaice | g02202-v6-daily-south | done | n/a | done (relay) | Rebuilt and published 2026-11-29 through `hpc/vm/standing.sh` (`1243283`), to 2026-11-16: `verify-published` 27 SAME, 0 DIFFERENT; 58 old objects deleted in each of `icechunk/` and `browser/icechunk/`; the time axis is now regular daily, with 2026-08-09/10 as holes. Republished 2026-11-28 (step 6) with the browser form: `assertion-republish.sh build`, then `publish`. `verify-published` 27 SAME, 0 DIFFERENT. Old objects deleted: 58 in `icechunk/`, and 116 of the `browser/` test copy in `browser/icechunk/` (retired by Michael, 2026-11-28). The test copy's `browser/collection.json` was kept at step 6, as links outside this repository pointed at it, and retired on 2026-11-30 (Michael): deleted, now 404. Render `nodata` 255 only. The store equals its build apart from that collection |
| seaice | g02202-v6-daily-north | done | n/a | done (relay) | Rebuilt and published 2026-11-29 through `hpc/vm/standing.sh` (`761fc8c`), to 2026-11-16: `verify-published` 27 SAME, 0 DIFFERENT; 58 old objects deleted in each of `icechunk/` and `browser/icechunk/`. Republished 2026-11-28 (step 6) with the browser form, as south. `verify-published` 27 SAME, 0 DIFFERENT; 58 old Icechunk objects deleted. Render `nodata` 255 only. The store equals its build |
| seaice | asi-amsr2-v5.4-daily-south | done | n/a | done (relay) | Rebuilt and published 2026-11-29 through `hpc/vm/standing.sh` (`c24955c`), to 2026-11-21: `verify-published` 41 SAME, 0 DIFFERENT; 76 old objects deleted in each of `icechunk/` and `browser/icechunk/`; the published prefix equals the build. Republished 2026-11-28 (step 6) with the browser rules, the browser form and a render (`z`, 0 to 100, `nodata` `"nan"`). `verify-published` 41 SAME, 0 DIFFERENT, and the grist rows agree; 76 old Icechunk objects deleted. The store equals its build. Row chunks: 2,656 requests per field through the relay |
| oisst | oisst-v2.1-daily | done | n/a | done (link) | Republished with A; Icechunk cleaned 2026-11-27. Collection republished 2026-11-29 (`stac`, `publish-stac`, main `ba09768`): the viewer link, the kerchunk media type, `nodata` -999 and an `sst` render. Rebuilt and published 2026-11-29 through `hpc/vm/standing.sh` (`29517da`), to 2026-11-02: `verify-published` 108 SAME, 0 DIFFERENT; 193 old Icechunk objects deleted; on the weekly schedule from 2026-11-30 |
| ghrsst | ghrsst-mur-cog-analysed_sst | done | done | done (link) | Republished 2026-11-27 from main `44e6bc0` (A, O, V): `verify-published` passes, 299 old Icechunk objects deleted, 644 files match the build with nothing extra, the repository opens anonymously at `main` `PXBQEF86` |
| bluelink | bluelink-daily-{temp, salt, eta_t, mld, u, v, w, tx_trans_int_z, ty_trans_int_z} | done | n/a | direct, untested (THREDDS answers 403 to HEAD with an Origin) | Republished 2026-11-28 from main `9e747fc` (A, the `_FillValue` fix, absolute Icechunk refs, root `bran2023`), built on the VM through THREDDS (`SOURCE_READ_REMAP`). `verify` and `verify-published`: 29 SAME, 0 DIFFERENT for each. Old Icechunk objects deleted (43 each for the four 3D stores, 192 each for `temp`, `salt`, `u`, `v`, 163 for `w`). Thumbnails and collections republished (`publish-stac`): `eta_t`, `mld`, `tx_trans_int_z`, `ty_trans_int_z` from main `3896ff4`, `temp`, `salt`, `u`, `v`, `w` from main `f905e24`. Each store matches its build by ETag with nothing extra. Collections republished again 2026-11-28 (`publish-stac`, branch `bluelink-nodata` `6abda1f`) with each variable's fill as `nodata` in `cube:variables` and the render (datacube v2.3.0): `-32768` for `temp`, `salt`, `u`, `v`, `-1.0000000200408773e+20` for the rest. Only `collection.json` changed; each store again matches its build with nothing extra |
| bedmap | bedmap3 | done (EPSG:3031, 7 arrays) | done | direct | Republished 2026-11-28 from main `c764490` (A, O): fresh builds in `work/step5-<dataset>`, then the publish script's steps after the COG upload (the published COGs equal the local ones by ETag). `verify` and `verify-published` pass; every build file is published with the same ETag. The 83 old Icechunk objects were deleted 2026-11-28 (CLI credentials); the store equals its build, and `verify-published` passes again |
| bedmachine | bedmachine-v4.1 | done (EPSG:3031, 10 arrays) | done | direct | Republished 2026-11-28 from main `c764490` (A, O): fresh builds in `work/step5-<dataset>`, then the publish script's steps after the COG upload (the published COGs equal the local ones by ETag). `verify` and `verify-published` pass; every build file is published with the same ETag. The local COGs were fetched from the product (LEDGER, 2026-11-28). The 87 old Icechunk objects were deleted 2026-11-28 (CLI credentials); the store equals its build, and `verify-published` passes again |
| ibcso | ibcso-v2, ibcso-annual-2024, ibcso-annual-2025, ibcso-annual-2026 | done (EPSG:9354, 4 arrays each) | done | direct | Annual 2026 published and the other three republished 2026-12-24 (#166, build `48935f7` for the three, `afeda07` for 2026): multiscales groups, convention names, `zstd` codec. `verify` and `verify-published`: 468 SAME, 0 DIFFERENT for each. The 59 old Icechunk objects in each of the three were deleted (Michael, 2026-12-24); no Icechunk object is left outside the build, and `verify-published` passes again. Before that: republished 2026-11-28 from main `c764490` (A, O): fresh builds in `work/step5-<dataset>`, then the publish script's steps after the COG upload (the published COGs equal the local ones by ETag). `verify` and `verify-published` pass; every build file is published with the same ETag. Deleted 2026-11-28 (CLI credentials): 70 old Icechunk objects and 4 per-array STAC items (`stac/items/{bed,ice_surface,rid,tid}.json`) in each, and the two `v2/cog/` `.aux.xml` sidecars, after a check that every leftover predated the step 5 publish. Without the sidecars, `bed.tif` and `ice_surface.tif` report the band description `elevation`, as the annual COGs do (LEDGER, 2026-11-28). Each store equals its build, and `verify-published` passes again |
| ibcso | ibcso-v1 | done (EPSG:3031, 3 arrays) | done | direct | Republished 2026-12-25 from build `90e074e`: `verify` and `verify-published` 297 SAME, 0 DIFFERENT each. The COGs are unchanged (equal to the local ones by ETag) |
| gebco | gebco-2024, gebco-2025, gebco-2026 | done (EPSG:4326, `elevation`) | done | direct | Republished 2026-11-28 from main `c764490` (A, O): fresh builds in `work/step5-<dataset>`, then the publish script's steps after the COG upload (the published COGs equal the local ones by ETag). `verify` and `verify-published` pass; every build file is published with the same ETag. The 48, 43 and 43 old Icechunk objects were deleted 2026-11-28 (CLI credentials); each store equals its build, and `verify-published` passes again. The COGs at the product root are not touched Collections republished 2026-11-29 (`stac`, then `publish-stac`, main `ba09768`): the step 5 build ran without the product's publish config, so the collections had relative hrefs and no `self` or viewer link. Now absolute, with the viewer link and `nodata` -32767 (datacube v2.3.0); the stores are unchanged |
| oceancolour | esacci-oc-v6.0-{monthly, 5day}-{chlor_a, chlor_a_log10_bias, chlor_a_log10_rmsd} | done (EPSG:4326, 6 documents) | done | direct (Acacia), viewer link | Republished 2026-11-28 from main `7ab63b8` (A, O, V), built on the VM from the public COGs (`ESACCI_COG_ROOT=public`, plain clone), every step with `config/source-coop.sh`: `verify` and `verify-published` 117 SAME, 0 DIFFERENT for each, six assertions applied to each (the base array and five overview levels). The sources are public HTTPS paths in place of Setonix scratch paths, and the coordinates are exact (LEDGER, 2026-11-28). `chlor_a_log10_bias` and `chlor_a_log10_rmsd` have a render; `chlor_a` has a log10 stretch, which a render cannot state. Old Icechunk objects deleted (115 monthly `chlor_a`, 80 each for the other monthly, 65 each 5-day); each store equals its build with nothing extra. The group catalog republished (`catalog.sh products/oceancolour config/source-coop.sh check publish`). The published `mdim.vrt` and Icechunk forms read anonymously as EPSG:4326 with the asserted transform. Republished 2026-12-25 through the standing job (build `8a88e2f`), 117 SAME, 0 DIFFERENT for each |
| oceancolour | esacci-oc-v6.0-{monthly, 5day}-{kd_490, kd_490_bias, kd_490_rmsd} | done (EPSG:4326, 6 documents) | done | direct (Acacia), viewer link | First published 2026-12-03, built on the VM from the public COGs (plain clone at `72fd574` with the documents): `verify` and `verify-published` 117 SAME, 0 DIFFERENT for each. `kd_490` has a log10 stretch and no render; `kd_490_bias` and `kd_490_rmsd` have a render. Republished 2026-12-25 through the standing job (build `8a88e2f`), 117 SAME, 0 DIFFERENT for each |
| imos-tracking | meop-ctd-2024, meop-ctd-tags | n/a (profiles) | n/a | n/a (not a grid) | Nothing to republish |
| imos-tracking | sattag-ctd-nrt | n/a (profiles) | n/a | n/a (not a grid) | First published 2026-12-25 from build `4926466` |
| access-esm | access-esm1-6.historical.ocean-3d-temp-1mon-mean | n/a (tripolar ocean grid) | n/a | not drawable as an affine grid | Nothing to republish |

The four republished stores held the previous build's Icechunk objects
(58, 58, 152 and 193). They were deleted on 2026-11-27 with `aws s3 rm` and
CLI credentials, after checking that each published `repo` file equals the
build's and every build file is published. Afterwards each store matches
its build by ETag with nothing extra (G02202 south keeps its 120 `browser/`
objects), and each repository opens anonymously at the build's `main`
snapshot, array tree and first chunk.

Suggested order:

1. Merge #125 and #126, so each later republish carries A, O and V
   together. Done 2026-11-27.
2. Remove the old Icechunk objects of the four republished stores. Done
   2026-11-27.
3. MUR: `assertion-republish.sh build` then `publish`. Done 2026-11-27.
4. Bluelink, nine variables: one republish each with A and the
   `_FillValue` fix, absolute refs, verified on the VM through THREDDS.
   Done 2026-11-28, thumbnails included.
5. COG products (Bedmap3, BedMachine, IBCSO, GEBCO): write assertion
   documents from each COG's CRS, then use each product's publish script.
   Documents written 2026-11-28 (32, one per base array; each applies to
   the published store and plan, overview levels included); the cards
   workflow covers the eight datasets. Published 2026-11-28 (see the
   table). The published mdim.vrt and Icechunk forms read anonymously
   with the asserted CRS: EPSG:3031 and EPSG:9354 with axis mapping 2,1,
   EPSG:4326 with 1,2.
6. Sea ice viewer pass: the browser rules for ASI, then the browser form
   and a publish for each sea ice store. Done 2026-11-28 (see the table).
   `remap` alone does not reach the browser form: `browser` reads the rules
   from `out/flat`, which `render` writes (LEDGER, 2026-11-28). So each store
   ran the build phase of `hpc/vm/assertion-republish.sh` (`remap assert
   render icechunk grist browser stac verify`, `SEAICE_MIRROR` set), then
   `publish` with `/rdsi` mounted, then `s3_sync.py --delete` on
   `icechunk/` and `browser/icechunk/`.
7. ESA CCI: assertion documents, then a rebuild. Documents written
   2026-11-28, one per dataset. Each asserts the COGs' geotransform, and
   the CRS from the source's `latitude_longitude` grid mapping with the
   WGS 84 datum its user guide states (LEDGER, 2026-11-28).
   `py/assertions.py apply` passes on copies of the six published stores.
   The rebuild ran on the VM from the public COGs, not on Pawsey: it needs
   no Setonix scratch copy, and with `py/plan_cog.py` writing 17 digits the
   coordinates are exact. Published 2026-11-28 after #143 merged (see the
   table): publish, `verify-published`, the `icechunk/` delete pass and the
   group catalog.

Credentials: `eval "$(source-coop creds --format env)"` on the VM (CLI 0.3.0,
signed in 2026-11-27; credentials for 12 hours, renewed by `creds` only
once expired, so read their `Expiration` before a long publish; LEDGER,
2026-11-28). They also delete in the production products (step 5
leftovers, 2026-11-28). Each
publish that replaces an Icechunk repository ends with `s3_sync.py --delete`
on its `icechunk/` prefix (`delete_one` sends a header-signed DeleteObject
through boto3; the proxy refuses the presigned DELETE it sent before). See [docs/production.md](docs/production.md).

## Open issues

#117 (relocatable Icechunk by default, Bluelink re-render) closed
2026-11-28. GDAL's Icechunk driver does not resolve `vcc://` refs
(icechunk-python and icechunk-js do), so the published stores keep absolute
refs. On NCI, read the netCDF in place or render a local relocatable
Icechunk from the flat refs (root `bran2023`). The re-render fixed the
float `_FillValue`: the published `w`, `mld` and `tx_trans_int_z` open with
plain `xr.open_zarr(..., chunks=None)`.

| Issue | What | Next |
|---|---|---|
| - | portolan-browser draws the G02202 flag values 251 to 254 (pole hole, coast, land) in the ramp's top colour. The collections declare one `nodata` value (255), as render v2.0.0 requires, and the browser's Zarr path reads neither `valid_range` nor classification classes (LEDGER, 2026-11-28) | Michael files [upstream/portolan/classification-nodata-issue.md](upstream/portolan/classification-nodata-issue.md); then the classes on the G02202 asset `bands` (`R/stac.R`) |
| #99 | storecard findings on the scratch stores | 1 (no CRS): fixed by A where republished. 2 (BRAN `coordinates` names absent arrays): open. 3 (kerchunk form drops CF `_FillValue`): open. 4 (hosts without CORS): the relay (#126) |

## Decisions

- IBCSO: the product move into AustralianAntarcticDivision/ibcso pins
  `v0.1.0`; a licence for that repo.
- IBCSO v1 (`ibcso/v1/`, `ibcso/virtual/ibcso-v1/`) is kept, as a
  raad-legacy archive of the files in the raad collection (Michael,
  2026-12-24). Its build code is on main (`IBCSO_RELEASE=v1`,
  `py/ibcso_v1_cog.py`, `py/ibcso_chart.py`, `py/ibcso_background.py`).
  Its index was republished 2026-12-25 (build `90e074e`): three assertion
  documents (EPSG:3031), overview levels, the +inf `_FillValue`, a catalog
  row. `verify` and `verify-published`: 297 SAME, 0 DIFFERENT each. The 13
  leftover objects of the 2026-11-03 index (10 Icechunk, 3 per-array STAC
  items) were deleted 2026-12-25 (Michael); the prefix equals the build.
  Open: the owner column says `research`, a choice to confirm.
- `multiscales` allows one pyramid per group, so the Icechunk root names
  `bed` only (first in name order); `ice_surface`, `rid` and `tid` levels
  are in the same `x<f>` groups, and GDAL lists overviews for `bed` alone.
  The mdim VRT declares overviews for all four. Open: one group per
  variable, or as it is.
- zarr-conventions `spatial` v1.0 is dated 2027-01-08 in its changelog and
  not tagged. The stores write v0.1. After the tag: the new `schema_url`
  and `spec_url` in `R/mdimrefs_pipeline.R` and `py/render_icechunk.py`.
- BedMachine owner: `research` in `products/bedmachine/datasets.tsv` until
  it joins the production set.
- Nesting option A to D (per-product repo map). The GHRSST index beside its
  bytes (`ghrsst-mur-v2/virtual/`) is option B.
- Bluelink combined store (one group, nine variables): sets which repos go
  to production first.
- Spec decision 0015 (`srs` per array) is not in byterefs/spec. #125 carries
  the CRS into every form, including `<SRS>` in the VRT. Either record the
  assertion route in 0015 or drop it. The Bluelink brief that proposed 0015
  has not been seen by these sessions.
- `mdstest/uploadtest.tif` (2024): keep or delete.
- Root names for the G02202 browser rules. Unnamed, the browser root
  `/vsicurl/https://` takes the slug `vsicurl`; proposed: name the NSIDC
  product path (for example `nsidc-g02202-v6`). The step 6 publish
  (2026-11-28) uses the unnamed slugs, for ASI too; a name changes the
  browser form, so it needs one more republish of it.

## Dangling threads

Publishing:

- Stores in Sydney (2026-12-28, to explore; nothing copied).
  `ausantarctic-scratch` has a second, empty data connection,
  ap-southeast-2; us-west-2 stays primary (LEDGER, 2026-12-28).
  - The proxy serves the primary only, so making Sydney primary before the
    objects are there breaks the scratch product's public URLs. A new
    product created on the Sydney connection avoids that;
    `oceancolour-l3bin` is one.
  - First candidates: the IMOS stores whose sources are in `imos-data`
    (ap-southeast-2), where the index and the chunks would then share a
    region. For other virtual stores only the index reads change region.
  - Bluelink, a material copy (Michael, 2026-12-30): surface `temp`, daily,
    1993 on, 44 GB, in a product of its own (`ausantarctic/bluelink-surface`
    created 2026-12-30, unlisted, empty) beside the virtual stores, which stay and still
    need a permanent home. Jobs: `hpc/nci/bluelink-pack.pbs` and
    `bluelink-push.pbs` (hpc/nci/README.md), tested on the VM for January
    2024 over THREDDS and against a local S3 server; not run on Gadi. To
    settle before a push: the terms for redistributing BRAN output (none
    found in the files or the DOI record; NCI's catalogue answered 503 on
    2026-12-30), and the terms line of the product
    README (`products/bluelink-surface/`, with a table for the job times). Open: a second copy chunked along
    time for point series.
  - To find out: whether objects can be written to a connection that is not
    primary, and the read time of one store from each region.
  - Paths that name the us-west-2 bucket and need an edit if a store they
    read moves: `docs/reading-published-stores.md`,
    `examples/read_bluelink_icechunk.py`, two `docs/examples/bluelink-*`
    pages, `products/imos-tracking/README.md` and the CORS list in
    `docs/viewer/index.html`. The old objects stay, so a missed path reads
    the old copy with no error.
- Every Icechunk republish leaves the previous build's objects behind (new
  local repository per build, random object names). They are removable now
  (`s3_sync.py --delete` with CLI credentials). Committing into the
  published repository would avoid them.
- A source-coop CLI session also exists for the `ubuntu` account (the
  2026-11-27 sign-in was first made there). Remove it if unused: 0.3.0 has
  no logout command, so delete that account's `~/.cache/source-coop`.
- `~/Git/rv-assert2` (#125 branch at `c343c41`, untracked
  `work-build-rest.out`) and `~/Git/rv-thumb` (#131 branch) are no longer
  needed: #125 and #131 merged and the old objects are cleaned.
- Credentials were printed into a session transcript on 2026-11-23 (CMEMS,
  Earthdata, GitHub, TERN). Rotate them if the transcript is shared or kept.

Products and sources:

- HIMI voyage composites (2026-12-21): a data request met from the
  published stores with `examples/himi_composites.py`
  ([requests/himi-composites.md](requests/himi-composites.md)), uploaded
  2026-12-22 to `aad-derived/requests/himi-derived/` on Acacia,
  with GEBCO 2026 elevation added 2026-12-23. It found
  two gaps: no DUACS sea level store (the script reads the raad mirror),
  and no published `bluelink-month-*` datasets.
- ESA CCI `kd` (2026-12-02): `kd_490`, `kd_490_bias` and `kd_490_rmsd`
  as six datasets, monthly and 5-day, as for chlor_a
  (`docs/esacci-oc.md`, Products). A trial on the VM converted two 2025
  monthly files (six COGs, each equal to its netCDF) and built
  `kd_490` and `kd_490_bias` over them, every step but `verify`.
  - COGs on Acacia (2026-12-03): monthly 1,047 from 349 files (job
    54042359), 5-day 6,381 from 2,127 (job 54042360, which failed on one
    download, 2001-11-22; job 54101971 converted it). Each upload check
    found 0 differences. The weekly job (#154) keeps them current.
  - Assertion documents (2026-12-03): `gdal.Open` on all 7,428 kd COGs
    (GDAL 3.13.3) gives EPSG:4326, 8640 x 4320, the geotransform
    (-180, 1/24, 0, 90, 0, -1/24) and `AREA_OR_POINT=Area` in each; the kd
    netCDF files hold the `crs` variable with no datum and no
    `grid_mapping` attribute on the kd variables (OPeNDAP DAS).
  - Published 2026-12-03 (Michael's go), built on the VM from the public
    COGs in a plain clone (`72fd574` with the documents): `verify` and
    `verify-published` 117 SAME, 0 DIFFERENT for each, grist rows agree,
    the documents applied to the base array and five overview levels. The
    `oceancolour` catalog lists 12 datasets, 12 published.

  The release has no euphotic depth variable. A euphotic depth computed
  from `kd_490` would be a derived product, not an index.
- GHRSST:
  - The trend.sst provisional tail (ten days) is shorter than the upstream
    changes observed (granules 5 to 16 days old).
  - ghrsst-cogger rewrites each COG once, about 5 days after the date.
    Upstream granules changed later than that (2026-10-31 to 11-04) without
    a COG rewrite. For the production team to check whether those were data
    changes.
- ACCESS-OM2-01 (`config/access-om2-01.sh`, cj50 licence CC BY-NC-ND 4.0):
  an author of the dataset confirmed to Michael that the index is welcome
  and may be published (relayed 2026-12-08; the hold dated from #116). The
  `hpc/nci/standing.tsv` row is enabled (#157).
  - Dry run on Gadi, 2026-12-08 (job 186337225, `STANDING_DRY=1`,
    `STANDING_ONCE=1`, storage with `gdata/cj50`, 13 min): the cj50 listing
    holds 131,990 files, 44.29 TB, unchanged since the listing of
    2026-11-24 (`20261124T005552Z`). The stale check found a build record
    (`sources.meta.tsv`) in the dataset's scratch directory with 0 stale
    files, so the action was `none`: the standing job submits no build and
    no hand-off for it.
  - That build dates from 2026-11-24 (the #116 branch, before #117 to
    #156) and is complete: 734 source files (732 months and the two grid
    files), `store.sqlite` 43 MB, every form in `out/` and `verify.json`,
    written between 15:08 and 15:13 AEDT. No hand-off ran:
    bowerbird-byterefs has no release for the dataset.
  - Rebuilt from `main` by hand, 2026-12-08 (`bran-build.pbs`, job
    186342380, 48 cores, 2 min 20 s, exit 0): every form in `out/`. The
    build of 2026-11-24 is kept beside it with the suffix `.20261124`.
  - Verified 2026-12-08 (`standing-handoff.pbs` with `HANDOFF_PR=0`, job
    186365950, 1 min 53 s): build `20261208T070001Z-5b9614d`, 557,050 refs
    over 734 sources. 18 windows (six each of `surface_pot_temp`,
    `geolon_t`, `geolat_t`) SAME in the VRT, kerchunk and Icechunk forms
    against the plan, 0 DIFFERENT; scale and fill agree; 10 of the 22,280
    grist rows checked, all agreeing. THREDDS answered some first requests
    with HTTP error code 0, and the retries read.
  - Released 2026-12-08 (20:51 UTC) in mdsumner/bowerbird-byterefs, by
    hand with `gh` installed in a local directory on Gadi (the host has
    none): `<dataset>@20261208T070001Z-5b9614d`, six files (`plan.vrt`,
    the three `refs_*.parquet`, `sources.parquet`, `sources.meta.tsv`).
    The git record is the branch
    `standing/<dataset>-20261208T070001Z-5b9614d` (`cce2719`), pull
    request bowerbird-byterefs #6, merged 2026-12-08 (`ddddb31`): the build
    is adopted.
  - Two earlier hand-off submits stopped before `verify`: no
    bowerbird-byterefs clone on Gadi (186342394), and a cut-off `SIF`
    path (186358803).
  - The dry run reported `would-build` for `bluelink-daily-temp`: the
    listing directory held no earlier `gdata_gb6_bran` listing and the
    scratch directory `bluelink-daily-temp` no build record. No
    `rv-standing` job was queued. So the standing chain has not run for
    Bluelink on Gadi; starting it builds `temp` and hands it off.
  - Not published to source.coop. Michael's go, 2026-12-08, on the
    assumption that the citation statements were covered; they were not
    (the published forms carried the licence identifier only). The group
    `products/cosima/` now holds them (`README.md`, "Licence and
    citation"): the licence, the model description paper (Kiss et al.
    2020) and the COSIMA acknowledgement. No data DOI for the 0.1 degree
    cycle 4 output in cj50 was found, and
    `/g/data/cj50/access-om2/license.txt` (read 2026-12-08) is one
    sentence that names the licence and its URL, with no citation. The
    readme of the cf-compliant collection in cj50
    (`cf-compliant/access-om2-025/v20191202/readme.txt`) cites Kiss et al.
    by the discussion paper (doi:10.5194/gmd-2019-106); the group README
    cites the final paper. The author asked for the usual statements
    (Michael, 2026-12-08), which the README carries.
  - Publish, when the wording is settled: `hpc/nci/publish-login.sh
    config/access-om2-01.sh` on a Gadi login node with the scratch
    product's keys (dry run tested on the VM only), then `catalog.sh
    products/cosima config/source-coop.sh check publish` and the root
    catalog.
  - The name of the author and the form of the confirmation are not
    recorded here.
- Listing corpus (aad-filelist):
  - BRAN2020 is a THREDDS dry run with no sizes. A size check of the
    Bluelink stores before 2010 waits for THREDDS HEAD access.
  - Ocean colour monthly: `oceancolour_cci_v6_chlor_a` dropped all 349
    monthly files on 2026-11-16. Michael is checking it on Pawsey.
  - `cordex-polarres-ant12-metum-bas` listed 0 URLs in the 2026-11-23 run.
    Michael's clone has an uncommitted edit to `sources/metum_bas.R`.

Metadata and specification:

- byterefs/spec decision 0014 (named remap roots, proposed): its heading
  reads "0011". raad.virtualize follows it: `REMAPS` take an optional fourth
  field `root`, the store's `remap` table has a `root` column, and the slug
  rule is the decision's text.
- storecard (from #125): its MUR document is stale (overview levels came
  later). Moving `assertions/ausantarctic` to settled is still to do.
- Attribute types in the store: xarray decodes packed int16 to float64,
  because the JSON attributes do not keep the float32 type of
  `scale_factor`.

Upstream:

- GDAL, index and strided reads of `<SourceBand>` VRT sources (README known
  limit, #123). The issue draft is in mdsumner/osgeo-upstream
  `notes/2026-11-26-mdim-classic-strided-read-issue.md`; not filed.
- GDAL, `numcodecs.shuffle` in Zarr v3 (OSGeo/gdal#15565, open). Needed for
  GDAL to read the shuffled arrays of the Icechunk form.
- deck.gl-raster does not draw polar grids, which blocks Portolan for the
  sea ice, Bedmap3, BedMachine and IBCSO stores
  ([docs/viewer-strategy.md](docs/viewer-strategy.md)).
- icechunk-js does not merge chunk requests (ASI: 2,656 requests per field).
- Portolan browser: the Bluelink stores fail its georeference check because
  `@developmentseed/geozarr` 0.9.0 matches `spatial:dimensions` by label
  (`yt_ocean`, `xt_ocean` rejected). Fixed upstream in geozarr 0.10.0
  (deck.gl-raster #785); portolan-browser needs `@developmentseed/geozarr`
  and `@developmentseed/deck.gl-zarr` raised to `^0.10.0` (LEDGER,
  2026-11-28), a 0.10 upgrade with breaking API changes on the Zarr and COG
  paths. The sea ice Icechunk assets pass the same check. Renovate's
  grouped non-major update carries the four packages at 0.10 and would merge
  them with the old props, which blanks every COG and Zarr layer without an
  error; on 2026-11-28 the Dependency Dashboard (portolan-browser #116)
  lists it as awaiting its Monday 2026-11-30 (UTC) window. The fork branch
  `fix/geozarr-0.10` (`2755c5cd`) makes the 0.10 change and runs on the
  VM's `/portolan/` site, where Bluelink `eta_t` draws with its render
  (2026-11-28). Drafts in `upstream/portolan/`: the hold (issue and PR, rule
  on the fork branch `chore/hold-deck-gl-raster-0.10`, `f2d0b58c`) and the
  geozarr issue, with their check scripts. None is filed, and the
  `fix/geozarr-0.10` pull request is not opened.
- Overviews in Portolan: no raad store's pyramid reaches it (ESA CCI draws
  from zoom 4, "no overviews"). Three readers stand between the store and
  the draw (LEDGER, 2026-11-28): deck.gl-zarr (deck.gl-raster) needs to
  accept levels whose y and x names differ while their other names (time)
  and the y, x positions match, taking each level's names from its own
  `spatial:dimensions` (which the `multiscales` README allows per level)
  or by position; geozarr needs to keep them; portolan-browser needs to
  draw the `multiscales` of the variable's group when the variable is a
  level of it. Then a store can declare one root `multiscales` over its
  sibling level arrays (a byterefs decision; one pyramid per group, so
  ESA CCI, MUR and GEBCO, not Bedmap3, BedMachine or IBCSO). The spatial
  convention could state per-level `spatial:dimensions`. Check script in
  `upstream/deck.gl-raster/`; no draft written.
- GDAL's Icechunk driver does not resolve relocatable `vcc://<container>/`
  refs through the repository's named containers ("Cannot open vcc://..."),
  so relocatable stores are for icechunk-python and icechunk-js readers.
  Reproducer and issue draft in mdsumner/osgeo-upstream
  `notes/2026-11-27-icechunk-vcc-*` (gap G of
  `notes/2026-11-16-icechunk-driver-gaps.md`); not filed.
- THREDDS reset the connection ("Connection reset by peer") when
  icechunk-python read nine chunks of one `mld` field at once from the
  published store, and the Python process then crashed in its exception
  handler. One chunk at a time reads. Whether THREDDS limits concurrent
  connections is not separated.

## Production jobs

The plan is in [docs/production.md](docs/production.md). Increment 1 (CLI
credentials) has been in place since 2026-11-27. Increment 2, the read-only
check, is `.github/workflows/published-check.yml` (`py/check_published.py`),
weekly, with the assertion cards on the same day; its report is on the
Datasets page (first published 2026-11-29: 29 pass, 2 partial). Increment 3,
rebuild jobs for the `append` datasets, is `hpc/vm/standing.sh` over
`hpc/vm/standing.tsv`, OISST first:

- Check, 2026-11-29 (corpus run 2026-11-23): OISST 17 days behind
  (published to 2026-10-16, listed to 2026-11-02), nothing gone or
  changed.
- Build, 2026-11-29 (`29517da`, plain clone, 24 min): verify 108 SAME, 0
  DIFFERENT, grist rows agree; the published arrays, codecs and remap
  rules, 17 more days, four assertions applied.
- Publish, 2026-11-29 (Michael's go; `standing.sh publish`, main
  `ac5fa7c`): `verify-published` 108 SAME, 0 DIFFERENT, grist rows agree;
  193 old Icechunk objects deleted; the group catalog republished. The
  published store's `generator` is `29517da` and its collection ends
  2026-11-02. A check right after: `current`, 16,499 listed and published.
- Schedule, from 2026-11-30 (Michael's go): a crontab entry on the VM,
  Mondays 04:00 UTC, in the clone `~/Git/rv-standing` that pulls `main`
  first (`docs/production.md`). Its command ran once, check only, under
  cron's environment (`env -i`, `PATH=/usr/bin:/bin`): `current`.
- G02202 daily south, 2026-11-29 (Michael's go), the second row of
  `standing.tsv`, from the raad mirror as published
  (`SEAICE_MIRROR=/rdsi/PUBLIC/raad/data`):
  - Check: 22 new (2026-10-26 to 2026-11-16), nothing gone or changed.
  - Build (`1243283`, 15 min): verify 27 SAME, 0 DIFFERENT, grist rows
    agree. Against the published store: the same arrays, codecs, remap
    rules, assertion, collection links and assets. The format name is
    `byterefs/0.1` in place of `mdim-refs/0.2` (the same layout, byterefs
    decision 0003). The time axis is regular daily (`step` P1D), with
    2026-08-09 and 2026-08-10, which upstream does not have, as holes that
    read as the fill. The published store skipped them, so each day after
    2026-08-08 now sits two positions later (LEDGER, 2026-11-29).
  - Publish: `verify-published` 27 SAME, 0 DIFFERENT; 58 old objects
    deleted in each of `icechunk/` and `browser/icechunk/`; the seaice
    catalog republished. A check right after: `current`, 17,553 listed and
    published.
  - The kept test copy `browser/collection.json`
    (`g02202-v6-daily-south-browser-test`, step 6) still stated the extent
    to 2026-10-25, as the job does not write it. Retired 2026-11-30
    (Michael): deleted with CLI credentials, 404 anonymously;
    `browser/icechunk/` and `stac/collection.json` unchanged.
- G02202 daily north, 2026-11-29 (Michael's go), the third row, from the
  raad mirror as published:
  - Check: 22 new (2026-10-26 to 2026-11-16), nothing gone or changed.
  - Build (`761fc8c`, 15 min): verify 27 SAME, 0 DIFFERENT, grist rows
    agree. Against the published store: the same arrays, codecs, remap
    rules, assertion, collection links and assets; the format name
    `byterefs/0.1`. The time axis was already regular daily (17,533
    steps); the published values are the first 17,533 of the 17,555.
  - Publish: `verify-published` 27 SAME, 0 DIFFERENT; 58 old objects
    deleted in each of `icechunk/` and `browser/icechunk/`; the seaice
    catalog republished. A check right after: `current`, 17,553 listed and
    published.
- ASI AMSR2 daily south, 2026-11-29 (Michael's go), the fourth row, from
  the raad mirror as published:
  - Check: 18 new (2026-11-04 to 2026-11-21), nothing gone or changed.
  - Build (`c24955c`, 43 min, 26 of them the grist verify): verify 41
    SAME, 0 DIFFERENT, grist rows agree. Against the published store: the
    same arrays, codecs, remap rules, assertion, collection links and
    assets; `time` gains `calendar` `standard`. The time axis is affine
    (start 15553, step 1) in both, so the published 5,208 steps are the
    first of the 5,226, with the same three holes. The three newest
    published sources (2026-11-01 to 2026-11-03) were Bremen URLs, as the
    mirror lacked them at that build; they are now mirror paths, the same
    sizes as on the server.
  - Publish after the credentials renewed (they had 98 minutes left after
    the build, under the job's two hours; `creds` renewed them at expiry,
    09:24 UTC): `verify-published` 41 SAME, 0 DIFFERENT, grist rows agree
    (26 min); 76 old objects deleted in each of `icechunk/` and
    `browser/icechunk/`; the seaice catalog republished. The published
    prefix holds the build's files and nothing else. A check right after:
    `current`, 5,223 listed and published.
- The four VM `append` datasets are in `standing.tsv` (OISST, G02202
  south and north, ASI south). The first scheduled run, 2026-11-30 04:00
  UTC (corpus run of the same day), rebuilt and published all four
  (`work/standing.log` in `~/Git/rv-standing`), in 1 h 43 min:
  - OISST: 11 new, to 2026-11-13; verify and `verify-published` 108 SAME;
    193 old objects deleted.
  - G02202 south and north: 6 new each, to 2026-11-22; 27 SAME; 58 old
    objects deleted in each Icechunk prefix.
  - ASI south: 7 new, to 2026-11-28; 41 SAME; 76 old objects deleted in
    each Icechunk prefix.

  Every DIFFERENT count was 0. ESA CCI (Pawsey) is current. Bluelink
  (NCI) was republished by hand on 2026-11-28; `hpc/nci/standing.pbs` has
  not run for it (dry run of 2026-12-08, dangling threads).
- The ESA CCI COGs on Acacia had no update job; the COG job ran by hand.
  #154 runs it weekly on Setonix (`hpc/pawsey/scrontab.txt`, Sundays 00:47
  AWST) for chlor_a and kd, monthly and 5-day. Test run, job 54104066
  (2026-12-03, from the branch): 2 min 57 s, all four current, status 0.
  Installed 2026-12-03 with `scron` (`05-raad.virtualize`), scrontab job
  54118184; first run Sunday 2026-12-06.
  Runs of 2026-12-06, 12-13 and 12-20 completed with exit code 0 in under
  3 minutes each (`sacct` on Setonix, 2026-12-25). The job id is 54308272
  since 2026-12-08; next run Sunday 2026-12-27 00:47 AWST. Look it up by
  name, as the id can change (LEDGER, 2026-12-25).
- The twelve ESA CCI indexes join the VM standing job
  (`hpc/vm/standing.tsv`, 2026-12-25), built from the public COGs, so no
  Setonix step is needed. Through the job by hand at `8a88e2f`: `check`
  gives `current` for all twelve; `build` verifies each with 117 SAME, 0
  DIFFERENT (21 min, four at a time). Each built `store.sqlite` equals the
  published one in every table but `meta` (build time and commit).
  Published through the job by hand on 2026-12-25 (Michael's go): all
  twelve `verify-published` 117 SAME, 0 DIFFERENT, the group catalog
  republished, 588 objects of the previous Icechunk repositories deleted
  (64 for each 5-day dataset, 34 for each monthly). The Icechunk forms now
  have the core `zstd` codec and the convention names `spatial` and `proj`.
- #172 merged into `ibcso-v1-publish` after that branch had merged to
  `main` (#171), so `main` lacked it; #174 took it to `main` on
  2026-12-25. First scheduled run with the twelve: Monday 2026-12-28
  04:00 UTC.
- `standing.sh` needs 30 minutes of credentials in place of 120, and waits
  for a renewal when less is left (`tests/standing_credentials.sh`). The
  VM login of 2026-12-23 (CLI 0.4.1) was made without `--duration`, so
  credentials last one hour, and the old minimum would have refused every
  publish. Open: `source-coop login --port 8400 --duration 12h`, optional.
- The grist verify read whole fields of `mdim.vrt` from the upstream
  server (LEDGER, 2026-11-29): about 26 minutes for ASI in `verify` and
  again in `verify-published`. `config/seaice-asi-amsr2.sh` now sets
  `GRIST_VERIFY_WINDOW` to 512 (Michael, 2026-11-30): 428 s for the 24
  checked fields of the ASI build, all agreeing. A 512 window is about 4%
  of a field, placed differently for each checked row;
  `GRIST_VERIFY_WINDOW=0` reads whole fields again.

- Review, 2026-12-17, from bowerbird-byterefs freshness (corpus run
  2026-12-14) and the published check of 2026-12-15 (38 datasets: 36
  pass, 2 partial, 0 fail; MEOP partial as before):
  - The VM was down from 2026-12-06 23:29 to 2026-12-11 05:40 UTC
    (Nectar outage), so the run of 2026-12-07 did not start. The run of
    2026-12-14 rebuilt and published all four, each `verify` and
    `verify-published` 0 DIFFERENT: OISST 1 new (to 2026-11-14), G02202
    south and north 14 new each (to 2026-12-06), ASI south 14 new (to
    2026-12-12). aad-filelist's `sync_file_db.R` (VM crontab, 06:15)
    failed on 2026-12-11, before `/rdsi` was mounted, and has run daily
    since.
  - OISST ends 2026-11-14 because NOAA's bucket held no later final
    file at the corpus run; the finals to 2026-11-28 arrived on
    2026-12-15 (LEDGER, 2026-12-17). The run of 2026-12-21 adds them.
  - ASI: Bremen rewrote the files of 2026-10-30 to 2026-12-05 on
    2026-12-10 to 12-13. The store holds the new sizes; the corpus kept
    the old ones, outside its 7-day recheck (LEDGER, 2026-12-17), so
    freshness lists 37 changed sources. aad-filelist #15 widens the
    recheck to 60 days. Until its sync runs, each check reports the 37
    as changed and each build reads them from the server.
  - GHRSST MUR had no job since its build of 2026-11-23: index to
    2026-11-15, cogger's COGs to 2026-12-12 (freshness). It joins
    `standing.tsv` (Michael's go, 2026-12-17), through the job by hand
    in `~/Git/rv-standing` (`f7d1779`) with the row in a separate table:
    - Check: 24 new (cogger final and quiet to 2026-12-09), nothing
      gone or changed.
    - Build (81 min of steps, 56 of them the harvest of 8,958 COGs in a
      fresh directory): verify 117 SAME, 0 DIFFERENT; the kerchunk form
      in GDAL is the known `imagecodecs_delta` limit. Against the
      published store: the same 19 arrays and codecs, 24 more time
      steps; `y` and the `y_x<f>` levels hold the doubles computed
      from the COG geotransform (`plan_cog.py` writes 17 digits, LEDGER
      2026-11-28; `y` starts at 89.990000000000009, was
      89.989999999999995), and the `remap` table gains the `root`
      column (#130), with the same rule.
    - Publish: `verify-published` 81 SAME, 0 DIFFERENT; 299 old Icechunk
      objects deleted; the ghrsst catalog republished; the collection
      extent 2002-06-01 to 2026-12-09. A check right after: `current`,
      8,958 listed and published.
    - Each Monday run grows by about 90 minutes with MUR, as the job
      harvests every COG again.
  - `py/behind.py` read no date from MUR file names (the date runs into
    the time, `20261209090000-JPL-...`), so the job logged "newest listed
    None". It now takes a time after a full date (`tests/behind_dates.py`).
    The decision did not depend on it.
  - No job rebuilt the ESA CCI indexes or Bluelink then (ESA CCI:
    2026-12-25, above). Both were current:
    THREDDS ends at 2026-09 (monthly) and 2026-09-18 (5-day), as the
    stores do; BRAN ends at 2026-07, as the stores do. The Setonix COG
    job's runs of 2026-12-06 and 2026-12-13 completed (above).

First run, 2026-11-28/29 on the VM, all 31 datasets, read anonymously: 29
pass, 2 partial, 0 fail.

| Finding | Datasets | Next |
|---|---|---|
| The build container cannot read netCDF-3 sources over `/vsicurl/` ("not recognized as being in a supported file format"); the host's GDAL reads them, and the files are unchanged (size, time, ETag). The windows that need them are unchecked, not different (LEDGER, 2026-11-29) | meop-ctd-2024 (90 unchecked), meop-ctd-tags (390 unchecked) | Left partial (Michael, 2026-11-29) |
| The collection predated the viewer link (#126) and typed the kerchunk asset `application/vnd+zarr` | oisst-v2.1-daily | Fixed 2026-11-29: `stac` on the 2026-11-27 build (main `ba09768`), then `publish-stac`: viewer link, `application/x-kerchunk-parquet`, `nodata` -999, an `sst` render; the store is unchanged |
| The store records its sources under the VM's home directory (`/perm_storage/home/.../work/<product>-cog`), remapped to the public COG URL at render | bedmap3, bedmachine-v4.1, ibcso-v2, ibcso-annual-2024, ibcso-annual-2025 | Accepted (Michael, 2026-11-29) |
| The build commit is stamped `-dirty` | oisst-v2.1-daily (`07e3416-dirty`, 2026-11-02) | Cleared 2026-11-29: the standing job's rebuild at `29517da` |
| The viewer link was missing (GEBCO step 5 build) | gebco-2024, 2025, 2026 | Fixed 2026-11-29 (see the table above) |

The report is also published (Michael, 2026-11-29): a full run on main
uploads it to the `published-check` release, and the Datasets page shows it.
Open: the viewer check in the same job.
