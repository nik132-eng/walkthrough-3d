"""tools/plan2house.py end to end on plan/floor-plan.png, up to plan.json (CI has no Blender's Python).
usage: test_plan2house.py
WALK_BPY points at a Python without bpy, so the command must stop cleanly with exit 3 after the rule check, having
written plan_src.json, report.json, overlay.png, captured.txt and work/plan.json with the drawn furniture in it."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
out = pathlib.Path(tempfile.mkdtemp()) / "house"
env = dict(os.environ, WALK_BPY=sys.executable)          # no bpy here
p = subprocess.run([sys.executable, str(ROOT / "tools/plan2house.py"), str(ROOT / "plan/floor-plan.png"), "--out", str(out), "--fast"],
                   capture_output=True, text=True, env=env, timeout=300)
assert p.returncode == 3, (p.returncode, p.stdout[-2000:], p.stderr[-2000:])
assert "Stopped before the 3D build" in p.stdout and "Traceback" not in p.stdout + p.stderr
for f in ("plan_src.json", "report.json", "overlay.png", "captured.txt", "work/plan.json"):
    assert (out / f).is_file(), f
lines = [x for x in p.stdout.splitlines() if x.startswith("[") and "%" in x]
assert len(lines) >= 2, lines                            # progress lines from the worker's progress_line
plan = json.loads((out / "work/plan.json").read_text())
drawn = [f for f in plan["furniture"] if f.get("from_drawing")]
assert len(drawn) >= 25 and len(plan["stairs"]) == 4 and len(plan["columns"]) >= 10 and plan.get("projections")
assert "Captured from your drawing" in (out / "captured.txt").read_text()
print(f"ok   plan2house: exit 3 without bpy after plan.json ({len(drawn)} drawn pieces, {len(plan['stairs'])} stair flights); "
      "overlay, report, checklist written")
bad = subprocess.run([sys.executable, str(ROOT / "tools/plan2house.py"), str(out / "nope.png"), "--out", str(out / "x")],
                     capture_output=True, text=True)
assert bad.returncode == 2 and "Traceback" not in bad.stderr
print("ok   plan2house: a missing image exits 2 without a traceback")
print("test_plan2house: ALL PASS")
