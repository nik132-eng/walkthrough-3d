"""Convert the pixel trace (plan_src.py) + furniture (design_src.py) into data/plan.json,
draw docs/overlay.png and measure how well the traced walls sit on the drawn linework.

Overlap metric: every pixel on the outline of the traced wall mass (walls incl. windows,
door gaps left open) counts as matched when plan linework lies within TOL px of it.
"""
import json
import math
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import plan_src as S  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOL = 3


def mx(px):
    return round((px - S.ORIGIN[0]) / S.PX_PER_M, 3)


def my(py):
    return round((py - S.ORIGIN[1]) / S.PX_PER_M, 3)


def rect_m(r):
    return [mx(r[0]), my(r[1]), mx(r[2]), my(r[3])]


def build():
    plan = {
        "meta": {
            "units": "metres",
            "origin": "outer NW corner of the house; x east, y south, z up",
            "px_per_m": round(S.PX_PER_M, 3),
            "px_origin": list(S.ORIGIN),
            "slab": S.SLAB, "slab_t": S.SLAB_T, "ground_z": S.GROUND_Z,
            "eye": 1.6, "radius": 0.3,
        },
        "walls": [], "headers": [], "windows": [], "doors": [], "rooms": [],
    }
    for w in S.WALLS:
        z0, z1 = (w[5], w[6]) if len(w) > 5 else (0.0, S.SLAB)
        plan["walls"].append({"id": w[0], "rect": rect_m(w[1:5]), "z0": z0, "z1": z1})
    for h in S.HEADERS:
        plan["headers"].append({"id": h[0], "rect": rect_m(h[1:5]), "z0": h[5], "z1": h[6]})
    for w in S.WINDOWS:
        plan["windows"].append({"id": w[0], "tag": w[1], "rect": rect_m(w[2:6]), "sill": w[6], "head": w[7]})
    for d in S.DOORS:
        r = rect_m(d[2:6])
        width = max(r[2] - r[0], r[3] - r[1])
        plan["doors"].append({
            "id": d[0], "tag": d[1], "rect": r, "head": d[6], "state": d[7], "width": round(width, 3),
            "hinge": [mx(d[8][0]), my(d[8][1])], "leaf_end": [mx(d[9][0]), my(d[9][1])],
        })
    for r in S.ROOMS:
        rects = [rect_m(q) for q in r[3]]
        area = sum((q[2] - q[0]) * (q[3] - q[1]) for q in rects)
        plan["rooms"].append({
            "id": r[0], "name": r[1], "written_size": r[2], "rects": rects, "ceiling": r[4],
            "floor": r[5], "label": [mx(r[6][0]), my(r[6][1])], "area_m2": round(area, 2),
        })
    plan["floor_slabs"] = [rect_m(q) for q in S.FLOOR_SLABS]
    plan["roof_slabs"] = [rect_m(q) for q in S.ROOF_SLABS]
    st = S.STAIR
    plan["stairs"] = [{
        "id": st["id"], "riser": S.RISER,
        "runs": [{"id": r["id"], "rect": rect_m(r["rect"]), "from": r["from"], "h0": round(r["h0"], 3),
                  "h1": round(r["h1"], 3), "treads": r["treads"]} for r in st["runs"]],
        "entry": [[mx(st["entry"][0][0]), my(st["entry"][0][1])], [mx(st["entry"][1][0]), my(st["entry"][1][1])]],
        "well": rect_m(st["well"]),
        "headroom_block_from_y": my(st["headroom_block_from_y"]),
        "shaft": {"z1": st["shaft"]["z1"], "rect": rect_m(st["shaft"]["rect"])},
    }]
    v = S.VERANDAH
    plan["verandah"] = {
        "columns": [rect_m(c) for c in v["columns"]],
        "parapets": [{"rect": rect_m(p[:4]), "h": p[4]} for p in v["parapets"]],
        "steps": {"rect": rect_m(v["steps"]["rect"]), "treads": v["steps"]["treads"]},
    }
    plan["ext_stair"] = {"rect": rect_m(S.EXT_STAIR["rect"]), "from": S.EXT_STAIR["from"], "h1": S.EXT_STAIR["h1"]}
    plan["columns"] = [rect_m(c) for c in S.COLUMNS]
    try:
        import design_src as D
        plan["style"] = D.STYLE
        plan["furniture"] = D.furniture(mx, my, S.PX_PER_M)
        plan["lights"] = D.lights(mx, my)
        plan["views"] = D.views(mx, my)
    except ImportError:
        plan["furniture"] = []
    plan["collision"] = collision(plan)
    return plan


def rect_segments(r):
    x0, y0, x1, y1 = r
    return [[x0, y0, x1, y0], [x1, y0, x1, y1], [x1, y1, x0, y1], [x0, y1, x0, y0]]


def collision(plan):
    """Wall segments at walking height. Door gaps are real gaps; closed doors add a segment."""
    segs = []
    for w in plan["walls"]:
        if w["z0"] <= 1.0 and w["z1"] >= 0.5:
            segs += rect_segments(w["rect"])
    for d in plan["doors"]:
        if d["state"] == "closed":
            segs += rect_segments(d["rect"])
        else:
            segs.append(d["hinge"] + d["leaf_end"])
    for c in plan["verandah"]["columns"]:
        segs += rect_segments(c)
    for p in plan["verandah"]["parapets"]:
        segs += rect_segments(p["rect"])
    # verandah steps are not walkable: close the gap at the top of the steps
    s = plan["verandah"]["steps"]["rect"]
    segs.append([s[0], s[1] - 0.25, s[0], s[3] + 0.05])
    return {"segments": [[round(v, 3) for v in s_] for s_ in segs]}


def overlay(plan):
    src = Image.open(ROOT / "plan/floor-plan.png").convert("RGBA")
    W, H = src.size
    arr = np.array(src).astype(int)
    # plan ink of any colour (walls are black, yard walls purple, columns hatched red)
    line = (arr[..., :3].min(axis=2) < 170) & (arr[..., 3] > 128)

    mask = np.zeros((H, W), bool)
    for w in S.WALLS:
        mask[w[2]:w[4] + 1, w[1]:w[3] + 1] = True
    edge = mask & ~ndimage.binary_erosion(mask)
    near = ndimage.binary_dilation(line, iterations=TOL)
    matched = edge & near
    score = matched.sum() / edge.sum()

    # per wall score helps find bad traces
    per = {}
    for w in S.WALLS:
        m = np.zeros((H, W), bool)
        m[w[2]:w[4] + 1, w[1]:w[3] + 1] = True
        e = edge & m
        per[w[0]] = round(float((e & near).sum() / max(1, e.sum())), 3)

    ov = Image.new("RGBA", src.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for r in S.ROOMS:
        for q in r[3]:
            d.rectangle(q, fill=(60, 160, 255, 28))
    for w in S.WALLS:
        d.rectangle(w[1:5], fill=(255, 40, 40, 110))
    for w in S.WINDOWS:
        d.rectangle(w[2:6], fill=(0, 120, 255, 200))
    for dd in S.DOORS:
        d.rectangle(dd[2:6], fill=(0, 200, 80, 150))
        d.line([dd[8], dd[9]], fill=(0, 150, 60, 255), width=3)
    for run in S.STAIR["runs"]:
        d.rectangle(run["rect"], outline=(160, 0, 200, 255), width=2)
    for f in plan.get("furniture", []):
        cx = f["x"] * S.PX_PER_M + S.ORIGIN[0]
        cy = f["y"] * S.PX_PER_M + S.ORIGIN[1]
        hw, hd = f["w"] * S.PX_PER_M / 2, f["d"] * S.PX_PER_M / 2
        a = math.radians(f.get("rot", 0))
        pts = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            px, py = sx * hw, sy * hd
            pts.append((cx + px * math.cos(a) - py * math.sin(a), cy + px * math.sin(a) + py * math.cos(a)))
        col = (255, 150, 0, 255) if f.get("solid", True) else (255, 150, 0, 110)
        d.polygon(pts, outline=col)
    out = Image.alpha_composite(src, ov)
    d2 = ImageDraw.Draw(out)
    ys, xs = np.where(edge & ~near)
    for x, y in zip(xs, ys):
        d2.point((x, y), fill=(255, 0, 255, 255))
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 20)
    except OSError:
        font = ImageFont.load_default()
    d2.rectangle((20, 20, 760, 100), fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    d2.text((30, 26), f"Traced walls vs plan linework: {score * 100:.1f}% of wall outline within {TOL}px", fill=(0, 0, 0, 255), font=font)
    d2.text((30, 52), "red=walls  blue=windows  green=doors+leaf  purple=stairs  orange=furniture", fill=(0, 0, 0, 255), font=font)
    d2.text((30, 76), "magenta dots = traced outline with no plan line under it", fill=(200, 0, 200, 255), font=font)
    out.convert("RGB").save(ROOT / "docs/overlay.png")
    return score, per


if __name__ == "__main__":
    plan = build()
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data/plan.json").write_text(json.dumps(plan, indent=1))
    score, per = overlay(plan)
    print(f"overlap {score * 100:.2f}%")
    print("low walls:", {k: v for k, v in per.items() if v < 0.93})
    print("rooms:", {r['id']: r['area_m2'] for r in plan['rooms']})
    print("furniture:", len(plan["furniture"]), "segments:", len(plan["collision"]["segments"]))
