"""verify.remapped_plan rewrites the path of an overview level's source,
GTIFF_DIR:<k>:<path> (py/plan_cog.py, py/plan_static.py), as it does a
plain source: a plan built from a local COG copy reads the public COGs at
every level, not only at full resolution. Run from the repository root:
  python tests/verify_plan_remap.py
"""
import os
import sys
import tempfile

sys.path.insert(0, "py")
from verify import remapped_plan  # noqa: E402

LOCAL, PUBLIC = "/home/u/work/bedmap3-cog", "/vsicurl/https://data.source.coop/ausantarctic/bedmap/bedmap3/cog"
plan = f"""<VRTDataset>
  <Group name="/">
    <Array name="bed">
      <Source><SourceFilename>{LOCAL}/bed.tif</SourceFilename><SourceBand>1</SourceBand></Source>
    </Array>
    <Array name="bed_x2">
      <Source><SourceFilename relativeToVRT="0">GTIFF_DIR:2:{LOCAL}/bed.tif</SourceFilename><SourceBand>1</SourceBand></Source>
    </Array>
    <Array name="other">
      <Source><SourceFilename>/elsewhere{LOCAL}/x.tif</SourceFilename><SourceBand>1</SourceBand></Source>
    </Array>
  </Group>
</VRTDataset>
"""
with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "plan.vrt")
    open(p, "w").write(plan)
    out = open(remapped_plan(p, [f"{LOCAL}={PUBLIC}"])).read()
    # the plan itself is left as published
    assert open(p).read() == plan
assert f"<SourceFilename>{PUBLIC}/bed.tif</SourceFilename>" in out, out
assert f'<SourceFilename relativeToVRT="0">GTIFF_DIR:2:{PUBLIC}/bed.tif</SourceFilename>' in out, out
# a rule matches at the start of the path only
assert f"<SourceFilename>/elsewhere{LOCAL}/x.tif</SourceFilename>" in out, out
print("verify_plan_remap: ok")
