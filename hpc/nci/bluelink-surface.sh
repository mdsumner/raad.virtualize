# Names shared by bluelink-pack.pbs and bluelink-push.pbs (sourced). DAYS gives
# a dataset of its own, so a test never lands in the full one.
BLUELINK_VAR=${BLUELINK_VAR:-temp}
LEVELS=${LEVELS:-1}
DATASET=bluelink-daily-$BLUELINK_VAR-$([ "$LEVELS" = 1 ] && echo surface || echo "top$LEVELS")
if [ -n "${DAYS:-}" ]; then
  d=${DAYS//-/}
  DATASET=$DATASET-test-${d/:/-}
fi
WORK=${WORK:-/scratch/$PROJECT/$USER/raad.virtualize/$DATASET}
