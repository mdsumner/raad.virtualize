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
# timed STEP COMMAND...: run it, then add a row to $WORK/timings.tsv (start in
# UTC, step, seconds, exit status, GB in the store, host, job). The product
# README reports these. A continued run adds rows: a step's time is their sum.
timed() {
  local step=$1 t0=$SECONDS at rc=0 gb
  shift
  at=$(date -u +%FT%TZ)
  "$@" || rc=$?
  gb=$(du -sb "$WORK/out/zarr" 2>/dev/null | awk '{printf "%.3f", $1 / 1e9}') || gb=0
  [ -s "$WORK/timings.tsv" ] || printf 'start\tstep\tseconds\texit\tstore_gb\thost\tjob\n' > "$WORK/timings.tsv"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$at" "$step" $((SECONDS - t0)) "$rc" "$gb" "$(hostname -s)" "${PBS_JOBID:-}" >> "$WORK/timings.tsv"
  return "$rc"
}
