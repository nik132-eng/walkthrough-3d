"""Self-check for check_rules.py: the current plan passes, and deliberately broken copies fail with a message
that names the item. usage: test_check_rules.py"""
import copy
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_rules as cr

plan = json.loads((ROOT / "data/plan.json").read_text())
waived = json.loads((ROOT / "data/rule_waivers.json").read_text())
base = [m for m in cr.run(plan) if m not in waived]
assert not base, base

door = next(d for d in plan["doors"] if d["id"] == "d_main")   # hinge (9.58, 1.91); leaf opens west, closes south


def chair(x, y):
    return {"id": "t_chair", "room": "living", "type": "chair", "x": x, "y": y, "w": 0.4, "d": 0.4, "h": 0.9, "z0": 0.0, "solid": True, "face": "s"}


for x, y, hit in [(9.0, 2.5, True), (9.0, 1.3, False), (9.0, 3.6, False), (8.0, 2.5, False)]:
    assert cr.swing_hits(door, cr.rect(chair(x, y))) == hit, (x, y, hit)

broken = copy.deepcopy(plan)
broken["furniture"].append(chair(9.0, 2.5))
msgs = cr.run(broken)
assert any("t_chair at (9.00, 2.50)" in m and "d_main" in m for m in msgs), msgs

dark = copy.deepcopy(plan)
dark["lights"] = [light for light in dark["lights"] if light["room"] != "pooja"]
assert any("room pooja has no light" in m for m in cr.run(dark))

out = copy.deepcopy(plan)
out["furniture"].append(dict(chair(30.0, 30.0), id="t_far"))
assert any("t_far" in m and "sticks out" in m for m in cr.run(out))
print("test_check_rules: ALL PASS")
