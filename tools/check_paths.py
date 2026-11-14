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
plan = json.loads((ROOT / "data/plan.json").read_text())
CELL = 0.05
OX, OY = -1.0, -1.0
W, H = int(16.5 / CELL), int(14.5 / CELL)


def c(v, o):
    return (v - o) / CELL


def check(width):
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
    dist = ndimage.distance_transform_edt(~blocked) * CELL
    free = dist >= width / 2 - 1e-6
    lab, _ = ndimage.label(free)
    start = lab[int(c(2.55, OY)), int(c(9.1, OX))]   # just inside the main door
    res = {}
    for room in plan["rooms"]:
        # the room's jump point (plus 0.4 m of slack) must be connected to the entrance
        vx, vy = plan["views"][room["id"]]["pos"]
        sub = lab[int(c(vy - 0.4, OY)):int(c(vy + 0.4, OY)) + 1, int(c(vx - 0.4, OX)):int(c(vx + 0.4, OX)) + 1]
        res[room["id"]] = bool(start and (sub == start).any())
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
