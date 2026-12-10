"""Architect check: can a person reach every room with a clear path of WIDTH metres?
Rasterises walls, closed doors, door leaves and solid furniture from data/plan.json at 5 cm,
grows them by WIDTH/2 and flood fills from the main entrance."""
import json
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

ROOT = pathlib.Path(__file__).resolve().parent.parent
_PLAN = ROOT / (sys.argv[1] if len(sys.argv) > 1 and __name__ == "__main__" else "data/plan.json")
plan = json.loads(_PLAN.read_text()) if _PLAN.exists() else None     # callers (check_rules) set check_paths.plan themselves
CELL = 0.05
OX, OY = -1.0, -1.0
W, H = int(16.5 / CELL), int(14.5 / CELL)
HOUSE1 = (OX, OY, W, H)


def c(v, o):
    return (v - o) / CELL


def check(width):
    global OX, OY, W, H
    entry = plan["meta"].get("entry")            # SaaS plans (tools/generic_plan.py): bounds from the walls, start at meta.entry
    if entry:
        xs = [v for w in plan["walls"] for v in (w["rect"][0], w["rect"][2])]
        ys = [v for w in plan["walls"] for v in (w["rect"][1], w["rect"][3])]
        OX, OY = min(xs) - 1.0, min(ys) - 1.0
        W, H = int((max(xs) - OX + 1.0) / CELL), int((max(ys) - OY + 1.0) / CELL)
    else:
        OX, OY, W, H = HOUSE1
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    for s in plan["collision"]["segments"]:
        d.line([c(s[0], OX), c(s[1], OY), c(s[2], OX), c(s[3], OY)], fill=255, width=1)
    for w in plan["walls"]:
        if w["z0"] <= 1.0 and w["z1"] >= 0.5:
            r = w["rect"]
            d.rectangle([c(r[0], OX), c(r[1], OY), c(r[2], OX), c(r[3], OY)], fill=255)
    for f in plan["furniture"]:
        if f["solid"]:
            d.rectangle([c(f["x"] - f["w"] / 2, OX), c(f["y"] - f["d"] / 2, OY), c(f["x"] + f["w"] / 2, OX), c(f["y"] + f["d"] / 2, OY)], fill=255)
    for st in plan["stairs"]:
        for run in st["runs"]:
            r = list(run["rect"])
            if run["id"] == "upper":
                r[1] = st["headroom_block_from_y"]
            d.rectangle([c(r[0], OX), c(r[1], OY), c(r[2], OX), c(r[3], OY)], fill=255)
    blocked = np.array(img) > 0
    if entry and plan.get("floor_slabs"):      # SaaS house: the viewer fences the walker to the floor slab (no stepping off the
        on = Image.new("L", (W, H), 0)         # plinth), so a path round the outside of the house does not count
        do = ImageDraw.Draw(on)
        for q in plan["floor_slabs"]:
            do.rectangle([c(q[0], OX), c(q[1], OY), c(q[2], OX) - 1, c(q[3], OY) - 1], fill=255)
        blocked |= np.array(on) == 0
    dist = ndimage.distance_transform_edt(~blocked) * CELL
    free = dist >= width / 2 - 1e-6
    lab, _ = ndimage.label(free)
    ex, ey = entry or (9.1, 2.55)                    # just inside the main door
    start = lab[int(c(ey, OY)), int(c(ex, OX))]
    check.reach_m2 = float((lab == start).sum()) * CELL * CELL if start else 0.0   # floor reachable from the entrance
    res = {}
    for room in plan["rooms"]:
        # the room's jump point (plus 0.4 m of slack) must be connected to the entrance
        vx, vy = plan["views"][room["id"]]["pos"]
        sub = lab[int(c(vy - 0.4, OY)):int(c(vy + 0.4, OY)) + 1, int(c(vx - 0.4, OX)):int(c(vx + 0.4, OX)) + 1]
        res[room["id"]] = bool(start and (sub == start).any())
        if entry and res[room["id"]]:        # SaaS: and a walker can stand somewhere in the room, not only in its doorway
            inside = np.zeros_like(free)     # (tools/audit_collision.py calls a room unreachable under 0.3 m2)
            for q in room["rects"]:
                inside[int(c(q[1], OY)):int(c(q[3], OY)), int(c(q[0], OX)):int(c(q[2], OX))] = True
            got = float((inside & (lab == start)).sum()) * CELL * CELL
            res[room["id"]] = got >= min(0.3, 0.1 * float(inside.sum()) * CELL * CELL)
    return res, start != 0


if __name__ == "__main__":
    bad = False
    for width in (0.8, 0.68, 0.6):
        res, ok = check(width)
        fails = [k for k, v in res.items() if not v]
        print(f"clear width {width} m: start ok={ok} unreachable={fails}")
        if width == 0.68 and fails:
            bad = True
    sys.exit(1 if bad else 0)
