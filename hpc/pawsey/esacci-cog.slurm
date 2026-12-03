#!/bin/bash --login
#SBATCH --job-name=esacci-cog
#SBATCH --account=pawsey1362
#SBATCH --partition=work
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --time=08:00:00
#SBATCH --output=esacci-cog-%j.out
# ESA CCI Ocean Colour netCDF -> COG (py/esacci_cog.py) on Pawsey Setonix,
# then upload of the COGs to Acacia with rclone. Submit from the repository
# root; see docs/esacci-oc.md.
#
#   sbatch hpc/pawsey/esacci-cog.slurm
#   sbatch --export=ALL,ESACCI_YEARS="2024 2025",ESACCI_LIMIT=2 hpc/pawsey/esacci-cog.slurm
#   sbatch --export=ALL,ESACCI_CADENCE=5day hpc/pawsey/esacci-cog.slurm
#   sbatch --export=ALL,ESACCI_PRODUCT=kd hpc/pawsey/esacci-cog.slurm
#
#   ESACCI_CADENCE  monthly (default), 5day or daily: the THREDDS folder
#   ESACCI_PRODUCT  THREDDS product folder: chlor_a (default) or kd
#   ESACCI_CATALOG  THREDDS catalog.xml (default the v6.0 geographic
#                   catalog of ESACCI_PRODUCT and ESACCI_CADENCE)
#   ESACCI_VARS     netCDF variables, space separated (default chlor_a
#                   chlor_a_log10_bias chlor_a_log10_rmsd for chlor_a,
#                   kd_490 kd_490_bias kd_490_rmsd for kd)
#   ESACCI_YEARS    years, space separated (default every year)
#   ESACCI_LIMIT    convert at most N netCDF files (smoke test)
#   ESACCI_OUT      local COG root (default $MYSCRATCH/esacci-oc/cog)
#   ESACCI_REMOTE   rclone destination of the COG root (default
#                   pawsey1197:aad-derived/esacci-oc); empty: no upload
#   ESACCI_WORKERS  files at once (default 8: the downloads, not the CPUs,
#                   set the pace). Job 52031902 (8 workers, 28.75 GB) peaked
#                   at 99.96% of its memory before the GDAL cache was capped
#   SIF             container image (default the gdal-r-python-extras SIF
#                   in $MYSOFTWARE/sif_lib)
#   SINGULARITY_MODULE  module providing singularity when it is not already
#                   on PATH (default singularity/4.3.5-slurm)
#   RCLONE_MODULE   the same for rclone (default rclone/1.68.1; Setonix
#                   modules need an explicit version)
#
# COGs already under ESACCI_OUT, or listed under ESACCI_REMOTE, are skipped,
# so a job that runs out of time is resubmitted as is. hpc/pawsey/scrontab.txt
# runs all four product and cadence pairs weekly (esacci-cog-weekly.sh). rclone runs on the
# host with its own configuration (no keys in the job or the environment).
set -uo pipefail
cd "${SLURM_SUBMIT_DIR:-$PWD}"
command -v singularity > /dev/null || module load "${SINGULARITY_MODULE:-singularity/4.3.5-slurm}"
command -v singularity > /dev/null || { echo "esacci-cog: no singularity (set SINGULARITY_MODULE)" >&2; exit 1; }
command -v rclone > /dev/null || module load "${RCLONE_MODULE:-rclone/1.68.1}"
command -v rclone > /dev/null || { echo "esacci-cog: no rclone" >&2; exit 1; }

CADENCE=${ESACCI_CADENCE:-monthly}
PRODUCT=${ESACCI_PRODUCT:-chlor_a}
case "$PRODUCT" in
  chlor_a) DEFAULT_VARS="chlor_a chlor_a_log10_bias chlor_a_log10_rmsd" ;;
  kd)      DEFAULT_VARS="kd_490 kd_490_bias kd_490_rmsd" ;;
  *) echo "esacci-cog: ESACCI_PRODUCT must be chlor_a or kd" >&2; exit 1 ;;
esac
CATALOG=${ESACCI_CATALOG:-https://www.oceancolour.org/thredds/catalog/cci/v6.0-release/geographic/$CADENCE/$PRODUCT/catalog.xml}
VARS=${ESACCI_VARS:-$DEFAULT_VARS}
OUT=${ESACCI_OUT:-$MYSCRATCH/esacci-oc/cog}
TMP=$(dirname "$OUT")/download
REMOTE=${ESACCI_REMOTE-pawsey1197:aad-derived/esacci-oc}
WORKERS=${ESACCI_WORKERS:-8}
SIF=${SIF:-$MYSOFTWARE/sif_lib/gdal-r-python-extras_2026-10-25.sif}
mkdir -p "$OUT" "$TMP"

# one run at a time: runs share the download directory and done.txt, so a
# second run (the weekly job, or another submitted by hand) waits up to an
# hour for the first
LOCK=$(dirname "$OUT")/esacci-cog.lock
exec 9> "$LOCK"
flock -w 3600 9 || { echo "esacci-cog: another run holds $LOCK" >&2; exit 1; }

# COGs already in the bucket, by name
DONE=$(dirname "$OUT")/done.txt
: > "$DONE"
if [ -n "$REMOTE" ]; then
  rclone lsf -R --files-only --include '*.tif' "$REMOTE" > "$DONE" 2>/dev/null || true
  echo "esacci-cog: $(wc -l < "$DONE") COGs already under $REMOTE"
fi

var_flags=(); for v in $VARS; do var_flags+=(--var "$v"); done
singularity exec "$SIF" python "$PWD/py/esacci_cog.py" \
  --catalog "$CATALOG" "${var_flags[@]}" --out "$OUT" --tmp "$TMP" --done "$DONE" \
  --workers "$WORKERS" --threads 2 ${ESACCI_YEARS:+--years $ESACCI_YEARS} \
  ${ESACCI_LIMIT:+--limit "$ESACCI_LIMIT"}
rc=$?

# upload what was written, also after a partial run; *.part are unfinished
if [ -n "$REMOTE" ]; then
  rclone copy "$OUT" "$REMOTE" --exclude '*.part' --transfers 8 --checkers 16 || rc=1
  rclone check "$OUT" "$REMOTE" --one-way --size-only --exclude '*.part' || rc=1
fi
echo "esacci-cog: exit $rc"
exit $rc
