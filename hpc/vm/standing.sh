#!/usr/bin/env bash
# The standing VM job (production jobs, increment 3; docs/production.md):
# keep the append datasets of hpc/vm/standing.tsv current on source.coop.
#
#   check    list the config's sources now (run.sh sources) and compare them
#            with the published store (py/behind.py): `current`, or
#            `rebuild` when sources are new, gone or changed in size
#   build    every default run.sh step, with the publish config (so the
#            collection gets its base URL), in a fresh work/standing-<dataset>/build;
#            the verify step must pass
#   publish  CLI credentials (source-coop creds) with at least
#            STANDING_MIN_MINUTES left (default 30; a publish takes up to
#            about 10): with less left, waits for them to expire, as creds
#            renews only then. Then publish and verify-published,
#            s3_sync.py --delete on icechunk/ (and browser/icechunk/), and
#            the product group's catalog
#   run      check, then build and publish when the check says rebuild
#
#   bash hpc/vm/standing.sh check oisst-v2.1-daily
#   bash hpc/vm/standing.sh run all
#   STANDING_DRY=1 bash hpc/vm/standing.sh run all          check only
#   STANDING_NO_PUBLISH=1 bash hpc/vm/standing.sh run all   no publish
#
# Run from a plain clone (not a git worktree: run.sh stamps the commit) with
# R packages in r-lib/ (run.sh ... deps). Each run appends one line per
# dataset to work/standing.log; the last check is work/standing-<dataset>/behind.json.
# Writes only to the dataset's prefix and its group catalog on source.coop
# scratch (config/source-coop.sh refuses production products).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$HERE"
[ $# -ge 2 ] || { sed -n '2,29p' "$0"; exit 1; }
phase=$1; shift
[ -d "$HERE/.git" ] || { echo "standing: $HERE is not a plain clone (a worktree's .git is a file)"; exit 1; }
[ -d "$HERE/r-lib" ] || { echo "standing: no r-lib/; run: bash hpc/vm/docker-run.sh run.sh <config> deps"; exit 1; }
TSV=${STANDING_TSV:-$HERE/hpc/vm/standing.tsv}
rows() { grep -v '^#' "$TSV" | awk -F'\t' 'NF >= 4 && $1 != "dataset"'; }
names=("$@")
[ "${names[0]}" = all ] && mapfile -t names < <(rows | cut -f1)
LOGF=$HERE/work/standing.log
mkdir -p "$HERE/work"
note() { echo "$(date -u +%FT%TZ) $*" | tee -a "$LOGF"; }
# dr [VAR=value ...] SCRIPT|-c COMMAND: run in the image; the settings go in
# as exported variables (docker-run.sh passes them by name)
dr() { local kv=(); while [[ ${1:-} == *=* ]]; do kv+=("$1"); shift; done
  env ${kv[@]+"${kv[@]}"} bash "$HERE/hpc/vm/docker-run.sh" "$@"; }

MIN_LEFT=${STANDING_MIN_MINUTES:-30}
# whole minutes left on the CLI credentials; empty when there are none
creds_left() { source-coop creds --format credential-process 2>/dev/null | python3 -c '
import datetime as dt, json, sys
e = json.load(sys.stdin)["Expiration"]
print(int((dt.datetime.fromisoformat(e.replace("Z", "+00:00")) - dt.datetime.now(dt.timezone.utc)).total_seconds() // 60))' 2>/dev/null || true; }

check() {   # sets decision
  local C=$W/check
  dr -c "rm -rf '$C'"
  mkdir -p "$C"
  curl -fsSL -o "$C/published.sqlite" "$BASE/store.sqlite"
  dr E2E_WORK="$C" run.sh "$config" sources > "$C.log" 2>&1 ||
    { note "$ds check: listing failed (log $C.log)"; return 1; }
  local meta=(); [ -f "$C/sources.meta.tsv" ] && meta=(--meta "$C/sources.meta.tsv")
  python3 "$HERE/py/behind.py" --store "$C/published.sqlite" --listing "$C/sources.txt" \
    ${meta[@]+"${meta[@]}"} --out "$W/behind.json" | tee -a "$C.log"
  decision=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["decision"])' "$W/behind.json")
  note "$ds check: $(tail -1 "$C.log")"
}

build() {
  local B=$W/build
  dr -c "rm -rf '$B'"
  mkdir -p "$B"
  if ! dr E2E_WORK="$B" run.sh "$config" config/source-coop.sh > "$B.log" 2>&1; then
    note "$ds build: failed (log $B.log)"; return 1
  fi
  [ -f "$B/out/verify.json" ] || { note "$ds build: no verify pass (log $B.log)"; return 1; }
  note "$ds build: verified ($(grep -c ' SAME' "$B.log") SAME, $(grep -c 'DIFFERENT' "$B.log") DIFFERENT)"
}

publish() {
  local B=$W/build left
  [ -f "$B/out/verify.json" ] || { note "$ds publish: no verified build"; return 1; }
  left=$(creds_left)
  if [ "${left:-0}" -lt "$MIN_LEFT" ]; then
    # creds renews only once the credentials have expired (LEDGER, 2026-11-28)
    if [ -n "$left" ] && [ "$left" -ge 0 ]; then
      note "$ds publish: credentials expire in $left min; waiting to renew them"
      sleep "$(((left + 1) * 60))"
      left=$(creds_left)
    fi
    if [ "${left:-0}" -lt "$MIN_LEFT" ]; then
      note "$ds publish: credentials have ${left:-?} min left after renewal, $MIN_LEFT needed; not published (source-coop login --duration 12h)"
      return 1
    fi
  fi
  eval "$(source-coop creds --format env)"
  if ! dr E2E_WORK="$B" run.sh "$config" config/source-coop.sh publish verify-published > "$B.publish.log" 2>&1 ||
     grep -q DIFFERENT "$B.publish.log"; then
    note "$ds publish: publish or verify-published failed (log $B.publish.log); nothing deleted"
    return 1
  fi
  local f removed=()
  for f in icechunk browser/icechunk; do
    [ -d "$B/out/$f" ] || continue
    dr AWS_S3_ENDPOINT=data.source.coop AWS_HTTPS=YES AWS_VIRTUAL_HOSTING=FALSE AWS_REGION=us-west-2 \
      -c "python py/s3_sync.py --delete --skip-same-size '$B/out/$f' '$S3/$f'" > "$B.delete.log" 2>&1 ||
      { note "$ds publish: delete pass on $f failed (log $B.delete.log)"; return 1; }
    removed+=("$f: $(grep -Eo 'removed [0-9]+' "$B.delete.log" | tail -1)")
  done
  dr catalog.sh "products/$group" config/source-coop.sh check publish > "$B.catalog.log" 2>&1 ||
    { note "$ds publish: catalog failed (log $B.catalog.log)"; return 1; }
  note "$ds publish: published; verify-published $(grep -c ' SAME' "$B.publish.log") SAME, 0 DIFFERENT; ${removed[*]:-no Icechunk}; catalog products/$group"
}

status=0
for ds in "${names[@]}"; do
  row=$(rows | awk -F'\t' -v d="$ds" '$1 == d')
  [ -n "$row" ] || { echo "standing: $ds is not in $TSV"; exit 1; }
  IFS=$'\t' read -r _ group config envs <<< "$row"
  BASE=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["public_base"].rstrip("/"))' \
    "$HERE/products/$group/product.json")/$ds
  S3=/vsis3/${BASE#https://data.source.coop/}
  W=$HERE/work/standing-$ds
  mkdir -p "$W"
  (
    if [ "$envs" != - ]; then IFS=, read -r -a kvs <<< "$envs"; for kv in "${kvs[@]}"; do export "${kv?}"; done; fi
    decision=
    case $phase in
      check) check ;;
      build) build ;;
      publish) publish ;;
      run)
        check
        if [ "$decision" = rebuild ] && [ "${STANDING_DRY:-0}" != 1 ]; then
          build
          [ "${STANDING_NO_PUBLISH:-0}" = 1 ] || publish
        fi ;;
      *) echo "standing: phase is check, build, publish or run"; exit 1 ;;
    esac
  ) || status=1
done
exit $status
