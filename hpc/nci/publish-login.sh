#!/usr/bin/env bash
# Publish one built and verified dataset to source.coop from a Gadi login
# node (internet, no queue): the STAC collection again with the public
# hrefs of the target, verify, publish, verify-published.
#
#   bash hpc/nci/publish-login.sh config/access-om2-01.sh
#
# Run from the repository root. Needs the product's temporary keys exported
# (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_SESSION_TOKEN; one hour).
# Env: PUBLISH_CONFIG (default config/source-coop.sh, the scratch product),
#      SIF, LISTINGS (default /g/data/$PROJECT/$USER/listings), E2E_WORK
#      (default /scratch/$PROJECT/$USER/raad.virtualize/<dataset>), and the
#      dataset settings of the config. DRY_RUN=1 prints the target and stops.
set -euo pipefail
[ $# -eq 1 ] || { sed -n '2,13p' "$0"; exit 1; }
CONFIG=$1
: "${PROJECT:?set PROJECT}"
PUBLISH_CONFIG=${PUBLISH_CONFIG:-config/source-coop.sh}
SIF=${SIF:-/g/data/$PROJECT/$USER/sif_lib/gdal-r-python-extras_latest.sif}
[ -f "$SIF" ] || { echo "no image at $SIF" >&2; exit 1; }
export GDATA_LISTINGS=${GDATA_LISTINGS:-${LISTINGS:-/g/data/$PROJECT/$USER/listings}}
DATASET=$(source "$CONFIG"; echo "$DATASET")
export E2E_WORK=${E2E_WORK:-/scratch/$PROJECT/$USER/raad.virtualize/$DATASET}
[ -f "$E2E_WORK/store.sqlite" ] || { echo "no build in $E2E_WORK" >&2; exit 1; }
target=$(HERE=$PWD; source "$CONFIG"; source "$PUBLISH_CONFIG"; echo "$PUBLISH/$DATASET")
echo "publish $E2E_WORK to $target"
[ "${DRY_RUN:-0}" != 1 ] || exit 0
: "${AWS_ACCESS_KEY_ID:?export the product keys}" "${AWS_SECRET_ACCESS_KEY:?export the product keys}"
[[ $PUBLISH_CONFIG != *source-coop* ]] || : "${AWS_SESSION_TOKEN:?source.coop keys need AWS_SESSION_TOKEN}"
module load singularity
export SINGULARITYENV_R_LIBS_USER=/nonexistent SINGULARITYENV_R_LIBS= \
       SINGULARITYENV_PYTHONNOUSERSITE=1
singularity exec -B /g/data,/scratch "$SIF" \
  bash run.sh "$CONFIG" "$PUBLISH_CONFIG" stac verify publish verify-published
