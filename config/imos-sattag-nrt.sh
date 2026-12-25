# IMOS Animal Tracking Facility: near real time CTD profiles of satellite-relay
# tags, before MEOP quality control. IMOS publishes them as one CSV per
# campaign under s3://imos-data/IMOS/AATAMS/satellite_tagging/ATF_Location_QC_NRT/
# and rewrites the file while the tags transmit.
#
# The levels of a profile are comma separated text in one CSV field, so the
# CSV has no byte range to reference. `prepare` (py/sattag_nrt_nc.py) writes
# the values to one classic netCDF file per tag, published beside the forms
# (nc/), and the store references those: the bytes are a copy, unlike the
# MEOP stores of this group. The variables keep the MEOP names. One group per
# tag, as meop-ctd-tags; a profile has at most 16 levels (64 bytes), so a
# cube of one profile a chunk would have references larger than its data.
#
#   SATTAG_CAMPAIGNS  default "ct189 ct190" (southern elephant seals, Iles
#                     Kerguelen, December 2025 to October 2026). tu126
#                     (turtles) is in the same prefix and is left out
#   SATTAG_RAW        the CSVs and fetch.tsv (default work/imos-sattag-nrt-raw)
#   SATTAG_NC         local netCDF directory (default work/imos-sattag-nrt-nc)
#   SATTAG_NC_URL     public URL of the netCDF files
#   SATTAG_LOCAL      1: forms reference the local files, so verify runs
#                     before any upload (a separate work directory)
#
#   bash hpc/vm/docker-run.sh run.sh config/imos-sattag-nrt.sh prepare
#   SATTAG_LOCAL=1 bash hpc/vm/docker-run.sh run.sh config/imos-sattag-nrt.sh
#   bash hpc/vm/imos-sattag-nrt-publish.sh
#
# `stale` compares the CSVs with the bucket now. After a change, remove
# SATTAG_RAW and SATTAG_NC and run every step again.
DATASET=sattag-ctd-nrt
PRODUCT_GROUP=imos-tracking
SATTAG_CAMPAIGNS=${SATTAG_CAMPAIGNS:-ct189 ct190}
SATTAG_RAW=${SATTAG_RAW:-$HERE/work/imos-sattag-nrt-raw}
SATTAG_NC=${SATTAG_NC:-$HERE/work/imos-sattag-nrt-nc}
SATTAG_NC_URL=${SATTAG_NC_URL:-https://data.source.coop/ausantarctic/ausantarctic-scratch/imos-tracking/sattag-ctd-nrt/nc}
ARRAYS=@plan
prepare() { "$PYTHON" "$HERE/py/sattag_nrt_nc.py" --raw "$SATTAG_RAW" --out "$SATTAG_NC" $SATTAG_CAMPAIGNS; }
# the build record holds the CSVs, not the netCDF files written from them
sources() { cp "$SATTAG_RAW/fetch.tsv" "$WORK/sources.meta.tsv"; ls "$SATTAG_NC"/*_nrt_prof.nc; }
stale_check() {
  "$PYTHON" "$HERE/py/s3_sources.py" --bucket imos-data --region ap-southeast-2 \
    --prefix IMOS/AATAMS/satellite_tagging/ATF_Location_QC_NRT/ --stale "$WORK/sources.meta.tsv"
}
make_plan() {
  "$PYTHON" "$HERE/py/plan_groups.py" --sources "$WORK/sources.txt" --strip '_nrt_prof$' \
    --extents "$WORK/extents.tsv" --lat LATITUDE --lon LONGITUDE --time JULD --lat-max 0 \
    --workers "$WORKERS" "$WORK/plan.vrt"
}
# target|prefix|replacement, applied at publish only (sources stay verbatim)
REMAPS=("public|$SATTAG_NC|$SATTAG_NC_URL" "gdal|$SATTAG_NC|/vsicurl/$SATTAG_NC_URL")
if [ "${SATTAG_LOCAL:-0}" = 1 ]; then REMAPS=("public|$SATTAG_NC|file://$SATTAG_NC"); DATASET=$DATASET-local; fi
KERCHUNK_TARGET=public
ICECHUNK_TARGET=public
VRT_TARGET=gdal
export STAC_EXTENTS=${STAC_EXTENTS:-${E2E_WORK:-$HERE/work/$DATASET}/extents.tsv}
export STAC_TITLE="${STAC_TITLE:-IMOS satellite-relay tag CTD profiles, near real time (no quality control), campaigns $SATTAG_CAMPAIGNS, one group per tag}"
# the CSVs state no licence
export STAC_LICENSE=${STAC_LICENSE:-other}
export STAC_ITEM_FILES=${STAC_ITEM_FILES:-0}
export STAC_THUMB_ARRAY=${STAC_THUMB_ARRAY:-ct189-594-25/TEMP}
export STAC_THUMB_TRANSPOSE=${STAC_THUMB_TRANSPOSE:-1}
# one-chunk arrays: one ref per kerchunk Parquet file, not 100000 padded
export KERCHUNK_RECORD_SIZE=${KERCHUNK_RECORD_SIZE:-1}
DEFAULT_STEPS="plan harvest collate assert render icechunk stac verify"
WORKERS=${WORKERS:-8}
