#!/usr/bin/env bash
# End-to-end write: sources -> plan (mdim mosaic VRT) -> byte-ref harvest ->
# byterefs/0.1 store -> flat refs store -> MDIM VRT, kerchunk Parquet,
# Icechunk -> verify. See README.md.
#
#   ./run.sh config/oisst.sh                 all steps
#   ./run.sh config/bran.sh harvest collate  some steps
#   ./run.sh config/bran.sh config/aadc-transfer.sh publish verify-published
#
# Every leading *.sh argument is sourced, in order (dataset, then a publish
# target). Steps: deps plan harvest collate assert render icechunk browser grist stac verify, and
# prepare publish publish-stac verify-published stale remap sources (not run by default).
# sources writes the listing alone (sources.txt, and sources.meta.tsv where
# the lister writes one), as the plan step makes it, for a standing check of
# a published store against its upstream (py/behind.py, hpc/vm/standing.sh).
# remap sets the config's REMAPS in an existing store, for a republish that
# starts from the published store.sqlite instead of a collate.
# assert applies the storecard assertion documents in assertions/<dataset>/
# (py/assertions.py; ASSERT_DATASET, default DATASET, names the directory):
# each is checked against the store and the plan and recorded in the store,
# and every render writes it. A dataset with no directory renders as before.
# stale compares the build record (sources.meta.tsv) with the listing corpus
# (or the config's stale_check, for a source the corpus does not list).
# verify records a pass in out/verify.json (py/verify_record.py); publish
# refuses without one for the store as it is, and any step that changes the
# store or a verified form removes it.
# publish-stac republishes only stac/ and thumbnail.png. prepare runs the
# config's prepare function, for a dataset that writes its sources first.
# Env: E2E_WORK (default ./work/<DATASET>), PYTHON, RSCRIPT, GDAL, WORKERS,
#      HARVEST_LIMIT (scan only the first N sources; for a smoke test),
#      HARVEST_ENGINE (auto | gdal | h5py; see py/harvest.py),
#      R_LIB (default ./r-lib: R packages installed by the deps step),
#      ICECHUNK_ARGS (extra py/render_icechunk.py options, e.g. "--split 0"),
#      BROWSER_TARGET (remap target for out/browser/icechunk, a relocatable
#      Icechunk whose chunk URLs send CORS headers, e.g. through a CORS relay;
#      unset, the browser step does nothing),
#      FLAT_ROW_GROUP_ROWS (rows a row group of flat/refs_*.parquet, whole
#      leading steps; default 20000, 0 = writer default of about 1M),
#      PUBLISH (a /vsis3/ prefix; set by config/aadc-transfer.sh),
#      PUBLISH_WITH (gdal, or obstore for py/s3_sync.py),
#      S3_SYNC_ARGS (extra py/s3_sync.py options, e.g. --skip-same-size to
#      resume a publish cut off by an expired token),
#      SOURCE_READ_REMAP (space separated FROM=TO path prefixes: the steps
#      that open the plan's sources themselves, verify, verify-published and
#      the stac thumbnail, read FROM as TO, for a plan built where its
#      sources are mounted and run elsewhere; config/bluelink.sh sets it
#      where /g/data/gb6 is not mounted),
#      STAC_TARGET (remap target for STAC item hrefs; default KERCHUNK_TARGET),
#      STAC_BASE (public URL of the published dataset prefix, for absolute
#      STAC asset hrefs and GDAL open strings), STAC_ITEM_FILES (see
#      R/stac.R), STAC_GEOPARQUET, STAC_THUMBNAIL and STAC_THUMB_* (see the
#      stac step),
#      GRIST_LEVELS, GRIST_ARRAYS, GRIST_TARGET (default VRT_TARGET),
#      GRIST_BASE (default STAC_BASE), GRIST_VERIFY_BOUNDARIES,
#      GRIST_VERIFY_WINDOW (see R/grist.R and py/verify_grist.py),
#      DEFAULT_STEPS (steps when none are named; set by a config with no time
#      axis, which leaves out grist).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ $# -ge 1 ] || { sed -n '2,26p' "$0"; exit 1; }
CONFIGS=()
while [ $# -ge 1 ] && [[ $1 == *.sh ]]; do source "$1"; CONFIGS+=("$(basename "$1")"); shift; done
# Provenance stamped into the store meta (and so into every rendered form).
# safe.directory: a container running as root may not own the checkout.
REV=$(git -c safe.directory="$HERE" -C "$HERE" describe --always --dirty 2>/dev/null || echo unversioned)
# || true: in a git worktree mounted into a container the .git file points
# outside the mount, git exits 128, and pipefail would end the run silently
REPO=$(git -c safe.directory="$HERE" -C "$HERE" remote get-url origin 2>/dev/null | sed -E "s#//[^@/]*@#//#" || true)
export E2E_GENERATOR="${E2E_REPO:-${REPO:-local}} $REV" E2E_CONFIG="${CONFIGS[*]}"
STEPS=${*:-${DEFAULT_STEPS:-plan harvest collate assert render icechunk browser grist stac verify}}
# python, or python3 where there is no python (the image has python only)
PYTHON=${PYTHON:-$(command -v python || command -v python3 || echo python)}; RSCRIPT=${RSCRIPT:-Rscript}; GDAL=${GDAL:-gdal}
WORK=${E2E_WORK:-$HERE/work/$DATASET}
mkdir -p "$WORK"
R_LIB=${R_LIB:-$HERE/r-lib}
export R_LIBS="$R_LIB${R_LIBS:+:$R_LIBS}"
PUB=${PUBLISH:+${PUBLISH%/}/$DATASET}
LOG="$WORK/log.txt"
# unbuffered Python, so log.txt shows each verify window as it finishes
export PYTHONUNBUFFERED=1
export GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR GDAL_HTTP_MAX_RETRY=${GDAL_HTTP_MAX_RETRY:-5} \
       GDAL_HTTP_RETRY_DELAY=${GDAL_HTTP_RETRY_DELAY:-2}

# one OPTION FROM=TO pair per SOURCE_READ_REMAP rule (py/verify.py
# --plan-remap, py/thumbnail.py --source-remap)
read_remap() {
  local r
  for r in ${SOURCE_READ_REMAP:-}; do printf -- '%s\n%s\n' "$1" "$r"; done
}

step() {
  local name=$1; shift
  local t0=$SECONDS
  echo "== $name: $*" | tee -a "$LOG"
  "$@" 2>&1 | tee -a "$LOG"
  echo "== $name done in $((SECONDS - t0)) s" | tee -a "$LOG"
}

arr_flags=(); for a in $ARRAYS; do arr_flags+=(--array "$a"); done
for s in $STEPS; do
  # the publish gate (py/verify_record.py): a step that changes the store or
  # a form that verify checks removes the record of the last pass, so
  # publish needs a verify after it
  case $s in plan|harvest|collate|remap|assert|render|icechunk|grist) rm -f "$WORK/out/verify.json" ;; esac
  case $s in
    deps)
      step deps "$RSCRIPT" "$HERE/R/install-deps.R" "$R_LIB" ;;
    prepare)
      declare -F prepare > /dev/null || { echo "prepare: the config defines no prepare"; exit 1; }
      step prepare prepare ;;
    sources)
      rm -f "$WORK/sources.meta.tsv"
      list_sources() { sources > "$WORK/sources.txt"; }
      step sources list_sources
      [ -s "$WORK/sources.txt" ] || { echo "sources: no sources"; exit 1; }
      echo "sources: $(wc -l < "$WORK/sources.txt") listed" | tee -a "$LOG" ;;
    plan)
      # sources go to the mosaic as a response file (@file): a full GHRSST
      # or multi-year BRAN listing is longer than the argument limit
      # sources() may also write the build record (sources.meta.tsv, for the
      # stale step); drop the last one so a lister that writes none leaves none
      rm -f "$WORK/sources.meta.tsv"
      sources > "$WORK/sources.txt"
      [ -s "$WORK/sources.txt" ] || { echo "plan: no sources"; exit 1; }
      # a config may define make_plan (sources.txt -> plan.vrt) for sources
      # the mosaic does not take, such as GeoTIFF
      if declare -F make_plan > /dev/null; then step plan make_plan
      else step plan "$GDAL" mdim mosaic --overwrite "${arr_flags[@]}" "@$WORK/sources.txt" "$WORK/plan.vrt"
      fi ;;
    harvest)
      step harvest "$PYTHON" "$HERE/py/harvest.py" --plan "$WORK/plan.vrt" --out "$WORK/scan" \
        "${arr_flags[@]}" --workers "$WORKERS" --engine "${HARVEST_ENGINE:-auto}" \
        ${HARVEST_LIMIT:+--limit "$HARVEST_LIMIT"} ${HARVEST_RECHECK:+--recheck "$HARVEST_RECHECK"} ;;
    remap)
      # the config's REMAPS into a store built elsewhere (a republish from the
      # published store.sqlite skips collate): rules added or replaced, root
      # names included (byterefs decision 0014)
      step remap "$RSCRIPT" "$HERE/R/remap.R" "$WORK/store.sqlite" ${REMAPS[@]+"${REMAPS[@]}"} ;;
    collate)
      # byterefs decision 0004: the target readers apply when told none;
      # a config may set DEFAULT_TARGET, else the kerchunk target ("" = verbatim)
      export DEFAULT_TARGET="${DEFAULT_TARGET-${KERCHUNK_TARGET:-}}"
      step collate "$RSCRIPT" "$HERE/R/collate.R" "$WORK/scan" "$WORK/plan.vrt" \
        "$WORK/store.sqlite" "$DATASET" ${REMAPS[@]+"${REMAPS[@]}"} ;;
    assert)
      step assert "$PYTHON" "$HERE/py/assertions.py" apply --store "$WORK/store.sqlite" \
        --plan "$WORK/plan.vrt" "$HERE/assertions/${ASSERT_DATASET:-$DATASET}" ;;
    render)
      step render "$RSCRIPT" "$HERE/R/render.R" "$WORK/store.sqlite" "$WORK/out" \
        "$KERCHUNK_TARGET" "$VRT_TARGET" ;;
    icechunk)
      step icechunk "$PYTHON" "$HERE/py/render_icechunk.py" "$WORK/out/flat" \
        "$WORK/out/icechunk" --target "$ICECHUNK_TARGET" ${ICECHUNK_ARGS:-} ;;
    browser)
      # the icechunk form again for readers in a web page: relocatable, with
      # each root's container at its BROWSER_TARGET prefix (a host that sends
      # CORS headers, or a CORS relay in front of one). Before stac, which
      # lists it. A dataset whose hosts send CORS headers needs none
      rm -rf "$WORK/out/browser"
      if [ -n "${BROWSER_TARGET:-}" ]; then
        step browser "$PYTHON" "$HERE/py/render_icechunk.py" "$WORK/out/flat" \
          "$WORK/out/browser/icechunk" --target "$BROWSER_TARGET" --relocatable ${ICECHUNK_ARGS:-}
      else
        echo "== browser: no BROWSER_TARGET, skipped" | tee -a "$LOG"
      fi ;;
    grist)
      # grist catalog (hypertidy/grist mdim contract): one row per date and
      # level, dsn the published mdim.vrt; before stac, which lists it
      step grist "$RSCRIPT" "$HERE/R/grist.R" "$WORK/store.sqlite" "$WORK/out" \
        "${GRIST_TARGET-$VRT_TARGET}" "${GRIST_BASE-${STAC_BASE:-}}" ;;
    stac)
      # after icechunk and grist: the collection lists every form present in out/.
      # A projected grid's lon/lat box comes from the plan (GDAL/OSR in Python)
      if [ -z "${STAC_BBOX:-}" ] && [ -f "$WORK/plan.vrt" ]; then
        STAC_BBOX=$("$PYTHON" "$HERE/py/plan_bbox.py" "$WORK/plan.vrt" || true)
        [ -z "$STAC_BBOX" ] || echo "stac: bbox $STAC_BBOX (py/plan_bbox.py)" | tee -a "$LOG"
      fi
      export STAC_BBOX
      # collection title: the dataset's row in its group's datasets.tsv
      # where the config sets none
      if [ -z "${STAC_TITLE:-}" ] && [ -n "${PRODUCT_GROUP:-}" ] && [ -f "$HERE/products/$PRODUCT_GROUP/datasets.tsv" ]; then
        STAC_TITLE=$(awk -F'\t' -v d="$DATASET" '!/^#/ && $1 == d {print $4; exit}' "$HERE/products/$PRODUCT_GROUP/datasets.tsv")
        export STAC_TITLE
      fi
      # overview image of one field (py/thumbnail.py), a collection asset;
      # a failure leaves the collection without one. STAC_THUMBNAIL=0 skips,
      # STAC_THUMB_ARRAY (default the first of ARRAYS), STAC_THUMB_PALETTE,
      # STAC_THUMB_LOG10=1, STAC_THUMB_WIDTH, STAC_THUMB_SOURCE (regex on the
      # source path) and STAC_THUMB_TRANSPOSE=1 choose what is drawn.
      # Where the config sets no STAC_RENDERS, the thumbnail's stretch is
      # also the collection's `renders` entry (py/thumbnail.py --render), for
      # the icechunk asset and the browser asset where they exist;
      # STAC_THUMB_RENDER=0 leaves it out
      rm -f "$WORK/out/thumbnail.png" "$WORK/thumbnail-render.json"
      render_assets=$(for k in icechunk browser/icechunk; do if [ -d "$WORK/out/$k" ]; then echo "${k%%/*}"; fi; done | paste -sd, -)
      if [ "${STAC_THUMBNAIL:-1}" = 1 ]; then
        if desc=$("$PYTHON" "$HERE/py/thumbnail.py" "$WORK/store.sqlite" "$WORK/out/thumbnail.png" \
              --array "${STAC_THUMB_ARRAY:-${ARRAYS%% *}}" --palette "${STAC_THUMB_PALETTE:-viridis}" \
              --width "${STAC_THUMB_WIDTH:-512}" $([ "${STAC_THUMB_LOG10:-0}" = 1 ] && echo --log10) \
              ${STAC_THUMB_SOURCE:+--source "$STAC_THUMB_SOURCE"} $([ "${STAC_THUMB_TRANSPOSE:-0}" = 1 ] && echo --transpose) \
              $(read_remap --source-remap) \
              ${render_assets:+--render "$WORK/thumbnail-render.json" --render-assets "$render_assets"} \
              2>> "$LOG"); then
          export STAC_THUMB_DESCRIPTION="Overview of $desc (py/thumbnail.py)."
          echo "stac: thumbnail $desc" | tee -a "$LOG"
        else
          rm -f "$WORK/out/thumbnail.png"; echo "stac: no thumbnail (py/thumbnail.py failed, see $LOG)" | tee -a "$LOG"
        fi
      fi
      if [ -z "${STAC_RENDERS:-}" ] && [ "${STAC_THUMB_RENDER:-1}" = 1 ] && [ -s "$WORK/thumbnail-render.json" ]; then
        STAC_RENDERS=$(cat "$WORK/thumbnail-render.json")
        export STAC_RENDERS
        echo "stac: renders from the thumbnail stretch: $STAC_RENDERS" | tee -a "$LOG"
      fi
      # items as stac-geoparquet (rustac); the collection lists it only when
      # it is written. STAC_GEOPARQUET=0 skips
      want=${STAC_GEOPARQUET:-1}; STAC_GEOPARQUET=0
      if [ "$want" = 1 ] && "$PYTHON" "$HERE/py/stac_geoparquet.py" --check; then
        STAC_GEOPARQUET=1
      else
        echo "stac: no stac-geoparquet (pip install rustac)" | tee -a "$LOG"
      fi
      export STAC_GEOPARQUET
      export BROWSER_TARGET="${BROWSER_TARGET:-}"
      step stac "$RSCRIPT" "$HERE/R/stac.R" "$WORK/store.sqlite" "$WORK/out" \
        "${STAC_TARGET-$KERCHUNK_TARGET}" "${STAC_BASE:-}"
      if [ "$STAC_GEOPARQUET" = 1 ]; then
        step stac "$PYTHON" "$HERE/py/stac_geoparquet.py" "$WORK/out/stac/items.ndjson" "$WORK/out/stac/items.parquet"
      fi ;;
    verify)
      rm -f "$WORK/out/verify.json"
      step verify "$PYTHON" "$HERE/py/verify.py" --plan "$WORK/plan.vrt" --out "$WORK/out" $(read_remap --plan-remap) \
        ${VERIFY_WINDOWS:-}
      checks=(--check verify.py)
      # the catalog rows against their source granules, through the local VRT
      if [ -f "$WORK/out/grist/catalog.parquet" ]; then
        step verify "$PYTHON" "$HERE/py/verify_grist.py" --catalog "$WORK/out/grist/catalog.parquet" \
          --vrt "$WORK/out/mdim.vrt" --boundaries "${GRIST_VERIFY_BOUNDARIES:-8}" \
          --window "${GRIST_VERIFY_WINDOW:-0}"
        checks+=(--check verify_grist.py)
      fi
      # reached only when every check passed (set -o pipefail): the record
      # publish requires, published with out/
      "$PYTHON" "$HERE/py/verify_record.py" write "$WORK" "${checks[@]}" | tee -a "$LOG" ;;
    publish)
      [ -n "$PUB" ] || { echo "publish: set PUBLISH or source a publish config"; exit 1; }
      # the gate: a verify pass recorded for this store (out/verify.json)
      "$PYTHON" "$HERE/py/verify_record.py" check "$WORK" | tee -a "$LOG"
      # PUBLISH_WITH=obstore (config/source-coop.sh): py/s3_sync.py, for
      # endpoints that reject GDAL's request signing
      if [ "${PUBLISH_WITH:-gdal}" = obstore ]; then
        step publish "$PYTHON" "$HERE/py/s3_sync.py" ${S3_SYNC_ARGS:-} "$WORK/out" "$PUB"
        for f in plan.vrt store.sqlite sources.meta.tsv; do
          [ -f "$WORK/$f" ] && step publish "$PYTHON" "$HERE/py/s3_sync.py" ${S3_SYNC_ARGS:-} "$WORK/$f" "$PUB/$f"
        done
      else
        step publish "$GDAL" vsi sync -r -j 8 "$WORK/out/" "$PUB/"
        for f in plan.vrt store.sqlite sources.meta.tsv; do
          [ -f "$WORK/$f" ] && step publish "$GDAL" vsi copy "$WORK/$f" "$PUB/$f"
        done
      fi ;;
    publish-stac)
      # the STAC render and thumbnail only, after a stac step on a dataset
      # whose other forms are already published
      [ -n "$PUB" ] || { echo "publish-stac: set PUBLISH or source a publish config"; exit 1; }
      [ -f "$WORK/out/stac/collection.json" ] || { echo "publish-stac: no $WORK/out/stac; run the stac step"; exit 1; }
      if [ "${PUBLISH_WITH:-gdal}" = obstore ]; then
        step publish-stac "$PYTHON" "$HERE/py/s3_sync.py" ${S3_SYNC_ARGS:-} "$WORK/out/stac" "$PUB/stac"
        [ ! -f "$WORK/out/thumbnail.png" ] ||
          step publish-stac "$PYTHON" "$HERE/py/s3_sync.py" "$WORK/out/thumbnail.png" "$PUB/thumbnail.png"
      else
        step publish-stac "$GDAL" vsi sync -r "$WORK/out/stac/" "$PUB/stac/"
        [ ! -f "$WORK/out/thumbnail.png" ] ||
          step publish-stac "$GDAL" vsi copy "$WORK/out/thumbnail.png" "$PUB/thumbnail.png"
      fi ;;
    verify-published)
      [ -n "$PUB" ] || { echo "verify-published: set PUBLISH or source a publish config"; exit 1; }
      # obstore targets (source.coop) are public and their proxy rejects
      # GDAL's request signing: read back anonymously, as a public reader
      anon=; [ "${PUBLISH_WITH:-gdal}" = obstore ] && anon=AWS_NO_SIGN_REQUEST=YES
      step verify-published env $anon "$PYTHON" "$HERE/py/verify.py" --plan "$WORK/plan.vrt" --out "$WORK/out" $(read_remap --plan-remap) \
        --published "$PUB" ${VERIFY_WINDOWS:-}
      # the published catalog read back from its public URL, each row's dsn
      # opened as written (as grist opens it)
      if [ -f "$WORK/out/grist/catalog.parquet" ]; then
        gcat=${GRIST_BASE-${STAC_BASE:-}}; gcat=${gcat:-$PUB}
        step verify-published "$PYTHON" "$HERE/py/verify_grist.py" \
          --catalog "${gcat%/}/grist/catalog.parquet" --require-url \
          --boundaries "${GRIST_VERIFY_BOUNDARIES:-8}" --window "${GRIST_VERIFY_WINDOW:-0}"
      fi ;;
    stale)
      # source files that changed or went away since the build, against the
      # listing corpus now (py/stale.py); STALE_ARGS e.g. --warn
      [ -f "$WORK/sources.meta.tsv" ] || { echo "stale: no $WORK/sources.meta.tsv (a config whose lister writes no build record)"; exit 1; }
      # a config whose sources are not in the corpus (its own lister, such
      # as GHRSST from ghrsst-cogger's bucket) defines stale_check instead
      if declare -F stale_check > /dev/null; then step stale stale_check
      else
        step stale "$PYTHON" "$HERE/py/stale.py" --meta "$WORK/sources.meta.tsv" \
          --out "$WORK/stale.tsv" ${STALE_ARGS:-}
      fi ;;
    *) echo "unknown step $s"; exit 1 ;;
  esac
done
du -sh "$WORK"/{plan.vrt,scan,store.sqlite,out/*} 2>/dev/null | tee -a "$LOG" || true
