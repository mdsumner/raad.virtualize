#!/bin/bash --login
#SBATCH --job-name=esacci-cog-weekly
#SBATCH --account=pawsey1362
#SBATCH --partition=work
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --time=03:00:00
#SBATCH --output=esacci-cog-weekly-%j.out
# Weekly update of the ESA CCI COGs on Acacia: chlor_a and kd, monthly and
# 5-day, through hpc/pawsey/esacci-cog.slurm one after another in one
# allocation. Each run lists its THREDDS catalog and converts only the
# netCDF files with no COGs under ESACCI_REMOTE, so a week with nothing new
# takes a few minutes. Run by hpc/pawsey/scrontab.txt, or by hand from the
# repository root:
#
#   sbatch hpc/pawsey/esacci-cog-weekly.sh
#
# A failed run is reported and the next one still runs; the exit status is
# 1 when any run failed.
cd "${SLURM_SUBMIT_DIR:-$PWD}"
export SLURM_SUBMIT_DIR="$PWD"
echo "esacci-cog weekly: $(date -u +%FT%TZ) in $PWD at $(git rev-parse --short HEAD 2>/dev/null)"
status=0
for product in chlor_a kd; do
  for cadence in monthly 5day; do
    echo "== $product $cadence"
    ESACCI_PRODUCT=$product ESACCI_CADENCE=$cadence bash -l hpc/pawsey/esacci-cog.slurm \
      || { echo "esacci-cog weekly: $product $cadence FAILED" >&2; status=1; }
  done
done
echo "esacci-cog weekly: done $(date -u +%FT%TZ), status $status"
exit $status
