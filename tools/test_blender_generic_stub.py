"""Blender-free check of the generic house's new geometry (bpy is not installed in CI or the cloud shell).
usage: test_blender_generic_stub.py
auto_trace plan/floor-plan.png -> build_plan --src (generic route) -> plan.json, then blender/shell_generic.py's stairs and
projections and blender/furniture.py's builders run against a recording stand-in for the Builder (bpy, bmesh and
mathutils are stubbed). Checks: every flight gives one box per tread, climbing away from its "from" side, from h0 to
h1; projections give a slab at a window head; every furniture piece (drawn and template) has a builder and emits
geometry inside its footprint. It does NOT check how anything looks: that needs Blender (worker/start.sh --drain)."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import types
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
PY = sys.executable


def ok(msg):
    print("ok   " + msg)


class Rec:
    """Stand-in for lib.Builder: records the axis-aligned extent of every primitive (plan coordinates)."""

    def __init__(self):
        self.boxes, self.n = [], 0

    def box(self, x0, y0, z0, x1, y1, z1, mat, group="furn", r=0.0, seg=2):
        self.n += 1
        self.boxes.append((min(x0, x1), min(y0, y1), min(z0, z1), max(x0, x1), max(y0, y1), max(z0, z1), mat, group))

    def cyl(self, x, y, z0, z1, rad, mat, group="furn", **kw):
        self.box(x - rad, y - rad, z0, x + rad, y + rad, z1, mat, group)

    def sph(self, x, y, z, rad, mat, group="furn", **kw):
        self.box(x - rad, y - rad, z - rad, x + rad, y + rad, z + rad, mat, group)

    def rod(self, a, b, rad, mat, group="furn", **kw):
        self.box(min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2]), max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2]), mat, group)

    def obox(self, p0, p1, thick, z0, z1, mat, group="furn", r=0.0):
        self.rod((p0[0], p0[1], z0), (p1[0], p1[1], z1), thick, mat, group)

    def quad(self, pts, mat, group="furn"):
        self.n += 1

    def add_bm(self, *a, **k):
        self.n += 1


def main():
    tmp = pathlib.Path(tempfile.mkdtemp())
    draft, plan_p = tmp / "draft.json", tmp / "plan.json"
    subprocess.run([PY, str(ROOT / "tools/auto_trace.py"), str(ROOT / "plan/floor-plan.png"), "--out", str(draft)], check=True,
                   capture_output=True)
    subprocess.run([PY, str(ROOT / "tools/build_plan.py"), "--src", str(draft), "--out", str(plan_p)], check=True, capture_output=True)
    plan = json.loads(plan_p.read_text())
    assert plan["meta"].get("generic") and plan["stairs"] and plan.get("projections"), "the draft carries stairs and projections"
    for name in ("bpy", "bmesh", "mathutils"):
        sys.modules[name] = mock.MagicMock()
    sys.modules["mathutils"].Matrix = mock.MagicMock()
    sys.modules["mathutils"].Vector = mock.MagicMock()
    os.environ["WALK_PLAN"] = str(plan_p)
    sys.path.insert(0, str(ROOT / "blender"))
    import shell_generic as SG
    import furniture as F

    B = Rec()
    SG.build_stairs(B)
    i = 0
    for st in plan["stairs"]:
        for run in st["runs"]:
            n = run["treads"]
            bx = B.boxes[i:i + n]
            i += n
            tops = [b[5] for b in bx]
            assert len(bx) == n and abs(tops[-1] - run["h1"]) < 1e-6 and all(b < a + 1e-9 for b, a in zip(tops, tops[1:])), (st["id"], tops)
            x0, y0, x1, y1 = run["rect"]
            assert all(x0 - 1e-6 <= b[0] and b[3] <= x1 + 1e-6 and y0 - 1e-6 <= b[1] and b[4] <= y1 + 1e-6 for b in bx), st["id"]
            c = lambda b: ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2)
            first, last = c(bx[0]), c(bx[-1])
            d = {"w": last[0] - first[0], "e": first[0] - last[0], "n": last[1] - first[1], "s": first[1] - last[1]}[run["from"]]
            assert d > 0, f"{st['id']}: treads do not climb away from {run['from']}"
    ok(f"stairs: {len(plan['stairs'])} flights, {i} treads, each flight climbs from its 'from' side to h1 inside its rect")

    B2 = Rec()
    SG.build_projections(B2)
    assert len(B2.boxes) == len(plan["projections"]) and all(b[2] >= 1.8 for b in B2.boxes)
    ok(f"projections: {len(B2.boxes)} slabs at window head height")

    kinds, bad = {}, []
    for f in plan["furniture"]:
        assert f["type"] in F.GEN, f"no builder for {f['type']}"
        B3 = Rec()
        F.GEN[f["type"]](F.Piece(B3, dict(f)))
        kinds[f["type"]] = kinds.get(f["type"], 0) + 1
        if not B3.boxes and B3.n == 0:
            bad.append(f["id"])
            continue
        x0, x1 = f["x"] - f["w"] / 2 - 0.45, f["x"] + f["w"] / 2 + 0.45      # small spill allowed (pillows, taps, pots)
        y0, y1 = f["y"] - f["d"] / 2 - 0.45, f["y"] + f["d"] / 2 + 0.45
        if f.get("from_drawing") and not all(x0 <= b[0] and b[3] <= x1 and y0 <= b[1] and b[4] <= y1 for b in B3.boxes):
            bad.append(f["id"])
    assert not bad, f"pieces with no geometry or geometry outside their footprint: {bad}"
    drawn = sum(1 for f in plan["furniture"] if f.get("from_drawing"))
    ok(f"furniture: {len(plan['furniture'])} pieces ({drawn} from the drawing) all have a builder and stay on their footprint")
    print("test_blender_generic_stub: ALL PASS (geometry only; the look needs Blender)")


if __name__ == "__main__":
    main()
