"""py/behind.py reads the newest date from the file names of each standing
dataset: YYYYMM (ESA CCI monthly), YYYYMMDD between separators (OISST,
G02202, ASI), and YYYYMMDD followed by a time HHMMSS (GHRSST MUR), which
read as no date before 2026-12-17. A run of digits that is not a date reads
as none.
Run from the repository root:
  python tests/behind_dates.py
"""
import sys

sys.path.insert(0, "py")
from behind import newest_date  # noqa: E402

cases = [
    (["oisst-avhrr-v02r01.20261113.nc", "oisst-avhrr-v02r01.20261114.nc"], "2026-11-14"),
    (["sic_pss25_20261206_f17_v06r00.nc"], "2026-12-06"),
    (["asi-AMSR2-s3125-20261212-v5.4.nc"], "2026-12-12"),
    (["2026/12/08/20261208090000-JPL-L4_GHRSST-SSTfnd-MUR-GLOB-v02.0-fv04.1_analysed_sst.tif",
      "2026/12/09/20261209090000-JPL-L4_GHRSST-SSTfnd-MUR-GLOB-v02.0-fv04.1_analysed_sst.tif"], "2026-12-09"),
    (["ESACCI-OC-L3S-CHLOR_A-MERGED-1M_MONTHLY_4km_GEO_PML_OCx-202609-fv6.0_chlor_a.tif"], "2026-09"),
    (["ocean_temp_2026_07.nc"], None),
    (["file-2026120912345.nc"], None),
]
for paths, want in cases:
    got = newest_date(paths)
    assert got == want, (paths, got, want)
print(f"behind_dates: {len(cases)} cases pass")
