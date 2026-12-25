#!/usr/bin/env bash
# Publish sattag-ctd-nrt (config/imos-sattag-nrt.sh) to the scratch product:
# the netCDF files, verify against their public URLs, the forms, an anonymous
# read-back, then the imos-tracking catalog and README. Needs the AWS_* keys of
# ausantarctic/ausantarctic-scratch exported, the prepare step done, and on the
# host a GDAL (3.12 or later) with the netCDF driver, obstore and icechunk.
# Stops at the first failure.
#
#   bash hpc/vm/imos-sattag-nrt-publish.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$HERE"
export RV_MOUNTS=
: "${AWS_ACCESS_KEY_ID:?export the source.coop keys of ausantarctic/ausantarctic-scratch}"
dr() { bash hpc/vm/docker-run.sh "$@"; }
cat > work/sattag-upload.sh <<'INNER'
set -euo pipefail
export AWS_S3_ENDPOINT=data.source.coop AWS_HTTPS=YES AWS_VIRTUAL_HOSTING=FALSE AWS_REGION=us-west-2
python py/s3_sync.py work/imos-sattag-nrt-nc /vsis3/ausantarctic/ausantarctic-scratch/imos-tracking/sattag-ctd-nrt/nc
INNER
dr work/sattag-upload.sh
dr run.sh config/imos-sattag-nrt.sh config/source-coop.sh plan harvest collate assert render icechunk stac
# verify, publish and verify-published run on the host: GDAL in the image does
# not open netCDF-3 files over /vsicurl/ (LEDGER, 2026-11-29), so the VRT form
# fails there. The build is root-owned; the host works on a copy
export E2E_WORK=$HERE/work/sattag-ctd-nrt-host
rm -rf "$E2E_WORK"
cp -r work/sattag-ctd-nrt "$E2E_WORK"
bash run.sh config/imos-sattag-nrt.sh config/source-coop.sh verify publish verify-published
unset E2E_WORK
dr catalog.sh products/imos-tracking config/source-coop.sh check publish
