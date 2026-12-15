"""Convert the pixel trace (plan_src.py) + furniture (design_src.py) into data/plan.json,
draw docs/overlay.png and measure how well the traced walls sit on the drawn linework.

Overlap metric: every pixel on the outline of the traced wall mass (walls incl. windows,
door gaps left open) counts as matched when plan linework lies within TOL px of it.

usage: build_plan.py                                  plan_src.py -> data/plan.json + docs/overlay*.png
       build_plan.py --src T.json [--base B.json] [--out P.json] [--no-overlay] [--geometry-only]
         --src: read a plan_src.json (schemas/plan_src.schema.json) instead of plan_src.py
         --base: fill the sections the trace lacks (stairs, basement, site...) from a full plan_src.json
         --geometry-only: walls, doors, windows, rooms, slabs only (no furniture, lights, views: design_src.py is
           written for the current house)
         --style warm|cool|natural: finish preset put first (generic route only)
       A --src without stair, verandah, basement and site (an editor export of a new house) takes the generic route
       (tools/generic_plan.py): room types, template furniture, lights, one view per room, entry, style, collision.
"""
import argparse
import json
import math
import os
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import plan_src as S  # noqa: E402  (replaced by a plan_src.json namespace under --src)

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOL = 3


def mx(px):
    return round((px - S.ORIGIN[0]) / S.PX_PER_M, 3)


def my(py):
    return round((py - S.ORIGIN[1]) / S.PX_PER_M, 3)


def rect_m(r):
    return [mx(r[0]), my(r[1]), mx(r[2]), my(r[3])]


def bmx(px):
    return round((px - S.B_ORIGIN[0]) / S.B_PX_PER_M, 3)


def bmy(py):
    return round((py - S.B_ORIGIN[1]) / S.B_PX_PER_M, 3)


def brect(r):
    return [bmx(r[0]), bmy(r[1]), bmx(r[2]), bmy(r[3])]


def basement():
    """Basement block of plan.json, in the same metres as the ground floor (decision D3: NW outer corners coincide)."""
    fz, top = S.B_FLOOR_Z, -S.SLAB_T          # walls rise to the underside of the ground-floor slab
    R = S.B_RISER
    runs = []
    for r in S.B_STAIR["runs"]:
        n, n0 = r["treads"], r["n0"]
        runs.append({"id": r["id"], "rect": brect(r["rect"]), "from": r["from"], "treads": n,
                     "h0": round(n0 * R, 3), "h1": round((n0 + n) * R, 3)})   # heights above the basement floor
    to = S.B_TANK_OUTER
    tank_walls = [(to[0], to[1], to[0] + 17, to[3]), (to[2] - 17, to[1], to[2], to[3]),
                  (to[0], to[1], to[2], to[1] + 17), (to[0], to[3] - 17, to[2], to[3])]
    rooms = []
    for rid, name, rects in S.B_ROOMS:
        rr = [brect(q) for q in rects]
        rooms.append({"id": rid, "name": name, "rects": rr, "area_m2": round(sum((q[2] - q[0]) * (q[3] - q[1]) for q in rr), 2)})
    return {
        "units": "metres, same origin and axes as the ground floor",
        "px_per_m": round(S.B_PX_PER_M, 3), "px_origin": list(S.B_ORIGIN),
        "floor_z": fz, "slab_underside_z": top, "clear_h": round(top - fz, 3), "road_z": S.B_ROAD_Z,
        "walls": [{"id": w[0], "rect": brect(w[1:5]), "z0": fz, "z1": top} for w in S.B_WALLS],
        "opening": {"rect": brect(S.B_OPENING), "head": S.B_OPENING_HEAD, "sill_z": S.B_ROAD_Z},
        "ramp": {"rect": brect(S.B_RAMP), "z_north": S.B_ROAD_Z, "z_south": fz},
        "road": {"boundary_y": bmy(S.B_ROAD["boundary_y"]), "centre_y": bmy(S.B_ROAD["centre_y"]), "far_y": bmy(S.B_ROAD["far_y"])},
        "tank": {"outer": brect(to), "inner": brect(S.B_TANK_INNER), "walls": [brect(w) for w in tank_walls],
                 "depth": S.B_TANK_DEPTH, "below_floor": True, "cover_z": fz, "manhole": 0.6},
        "columns": [brect(c) for c in S.B_COLUMNS],
        "stair": {"riser": round(R, 4), "risers": S.B_STAIR["risers"], "runs": runs,
                  "platform": brect(S.B_STAIR["platform"]), "platform_z": round(fz + S.B_STAIR["risers"] * R, 3)},
        "car_bay": brect(S.B_CAR),
        "rooms": rooms,
        "assumed": ["floor_z (D2)", "road_z / ramp levels (D4)", "tank depth", "opening head", "tank is below the floor (D1)"],
    }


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
    if GEOMETRY_ONLY:
        plan["stairs"] = []
        if S.STAIR:
            plan["stairs"] = [stair()]
        plan["columns"] = [rect_m(c) for c in S.COLUMNS]
        plan["stairs"] += detected_stairs()
        if getattr(S, "PROJECTIONS", None):          # box windows / sunshades read from the drawing (auto_trace)
            plan["projections"] = [dict({"id": p["id"], "rect": rect_m(p["rect"])}, **({"tag": p["tag"]} if p.get("tag") else {}))
                                   for p in S.PROJECTIONS]
        if getattr(S, "NORTH", None):
            plan["meta"]["north_deg"] = S.NORTH["deg"]
        plan["furniture"], plan["lights"], plan["views"] = [], [], {}
        plan["collision"] = collision(plan)
        return plan
    plan["stairs"] = [stair()]
    v = S.VERANDAH
    plan["verandah"] = {
        "columns": [rect_m(c) for c in v["columns"]],
        "parapets": [{"rect": rect_m(p[:4]), "h": p[4]} for p in v["parapets"]],
        "steps": {"rect": rect_m(v["steps"]["rect"]), "treads": v["steps"]["treads"]},
    }
    plan["ext_stair"] = {"rect": rect_m(S.EXT_STAIR["rect"]), "from": S.EXT_STAIR["from"], "h1": S.EXT_STAIR["h1"]}
    plan["columns"] = [rect_m(c) for c in S.COLUMNS]
    plan["basement"] = basement()
    site = dict(S.SITE)
    site["plot"] = [S.SITE["plot"][0], plan["basement"]["ramp"]["rect"][1], S.SITE["plot"][2], S.SITE["plot"][3]]
    site["road_z"], site["ground_z"] = plan["basement"]["ramp"]["z_north"], plan["meta"]["ground_z"]
    plan["site"] = site
    import design_src as D              # furniture is placed from the geometry built above (tools/furnish.py)
    plan["style"] = D.STYLE
    plan["furniture"] = D.furniture(plan)
    plan["lights"] = D.lights(mx, my)
    plan["views"] = D.views(mx, my)
    plan["collision"] = collision(plan)
    if "furniture_b" in dir(D):
        plan["basement"]["furniture"] = D.furniture_b(bmx, bmy, S.B_FLOOR_Z)
    return plan


def stair():
    st = S.STAIR
    return {
        "id": st["id"], "riser": S.RISER,
        "runs": [{"id": r["id"], "rect": rect_m(r["rect"]), "from": r["from"], "h0": round(r["h0"], 3),
                  "h1": round(r["h1"], 3), "treads": r["treads"]} for r in st["runs"]],
        "entry": [[mx(st["entry"][0][0]), my(st["entry"][0][1])], [mx(st["entry"][1][0]), my(st["entry"][1][1])]],
        "well": rect_m(st["well"]),
        "headroom_block_from_y": my(st["headroom_block_from_y"]),
        "shaft": {"z1": st["shaft"]["z1"], "rect": rect_m(st["shaft"]["rect"])},
    }


def detected_stairs():
    """Stairs auto_trace read from the drawing (plan_src.json "stairs"), as plan.json stairs. A flight inside the rooms'
    bounding box rises from the floor (0 m); a short one outside (verandah steps, up to 6 treads) climbs from the ground to the
    floor, a longer one outside (to the roof) from the ground up. Flights that meet
    through a landing chain: the next starts one riser above the last tread of the previous one. Run ids are not
    "upper", so check_paths/check_rules block the whole flight."""
    det = getattr(S, "DET_STAIRS", None) or []
    if not det:
        return []
    R = S.RISER
    rr = [rect_m(q) for r in S.ROOMS for q in r[3]] or [rect_m(q) for q in S.FLOOR_SLABS]
    house = [[min(q[0] for q in rr), min(q[1] for q in rr), max(q[2] for q in rr), max(q[3] for q in rr)]]
    flights = []
    for st in det:
        for run in st["runs"]:
            if run["id"] == "landing":              # the platform at the top of a dog-leg's lower flight: added below
                continue
            r = rect_m(run["rect"])
            cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            inside = any(q[0] <= cx <= q[2] and q[1] <= cy <= q[3] for q in house)
            if "inside" in st:                      # auto_trace judged it by the walls beside it
                inside = bool(st["inside"]) and inside
            flights.append({"st": st, "run": run, "rect": r, "inside": inside})

    def top_zone(f):                               # where the next flight (or a landing) starts: past the top end
        r, fr = f["rect"], f["run"]["from"]
        wid = (r[3] - r[1]) if fr in "ew" else (r[2] - r[0])
        L, t = min(wid, 1.2) + 0.15, 0.15
        return {"w": [r[2] - t, r[1] - t, r[2] + L, r[3] + t], "e": [r[0] - L, r[1] - t, r[0] + t, r[3] + t],
                "n": [r[0] - t, r[3] - t, r[2] + t, r[3] + L], "s": [r[0] - t, r[1] - L, r[2] + t, r[1] + t]}[fr]

    def touches(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    nxt = {}
    for i, a in enumerate(flights):
        for j, b in enumerate(flights):
            if i != j and a["inside"] and b["inside"] and j not in nxt.values() and touches(top_zone(a), b["rect"]) \
                    and not touches(top_zone(b), a["rect"]):
                nxt[i] = j
                break
    h0 = {}
    for i, f in enumerate(flights):
        if f["inside"] and i not in nxt.values():
            z, k, seen = 0.0, i, set()
            while k is not None and k not in seen:
                seen.add(k)
                h0[k] = z
                z += (flights[k]["run"]["treads"] + 1) * R
                k = nxt.get(k)
    out = []
    for i, f in enumerate(flights):
        n = int(f["run"]["treads"])
        if f["inside"]:
            a = round(h0.get(i, 0.0), 3)
            b = round(min(a + n * R, S.SLAB - S.SLAB_T), 3)
        elif n <= 6:                                  # steps up to the floor (verandah, porch)
            b = 0.0
            a = round(max(S.GROUND_Z, -n * R), 3)
        else:                                         # an outside stair to the roof: from the ground up
            a = S.GROUND_Z
            b = round(a + n * R, 3)
        sid = f["st"]["id"]
        out.append({"id": sid, "riser": R, "detected": True, "outside": not f["inside"],
                    "runs": [{"id": f["run"]["id"], "rect": f["rect"], "from": f["run"]["from"], "h0": a, "h1": b, "treads": n}]})
        for lr in f["st"]["runs"]:                  # the landing the flight climbs to: a solid platform, its top is the last tread
            if lr["id"] == "landing":
                out.append({"id": f"{sid}_landing", "riser": R, "detected": True, "outside": not f["inside"],
                            "runs": [{"id": "landing", "rect": rect_m(lr["rect"]), "from": lr["from"], "h0": b, "h1": b, "treads": 1}]})
    return out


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
    if "verandah" in plan:
        for c in plan["verandah"]["columns"]:
            segs += rect_segments(c)
        for p in plan["verandah"]["parapets"]:
            segs += rect_segments(p["rect"])
        # verandah steps are not walkable: close the gap at the top of the steps
        s = plan["verandah"]["steps"]["rect"]
        segs.append([s[0], s[1] - 0.25, s[0], s[3] + 0.05])
    return {"segments": [[round(v, 3) for v in s_] for s_ in segs]}


def ink(path):
    """Plan ink of any colour (walls are black, yard walls purple, columns hatched red)."""
    arr = np.array(Image.open(path).convert("RGBA")).astype(int)
    return (arr[..., :3].min(axis=2) < 170) & (arr[..., 3] > 128)


def outline_score(walls, line, tol=TOL):
    """Share of the traced wall mass's outline within tol px of plan ink; also per wall, the outline and the ink zone.
    walls: [(id, (x0, y0, x1, y1))] in image pixels (inclusive edges, rounded to whole pixels)."""
    H, W = line.shape
    rs = [(k, [int(round(v)) for v in r]) for k, r in walls]
    mask = np.zeros((H, W), bool)
    for _, r in rs:
        mask[max(0, r[1]):r[3] + 1, max(0, r[0]):r[2] + 1] = True
    edge = mask & ~ndimage.binary_erosion(mask)
    near = ndimage.binary_dilation(line, iterations=tol)
    score = float((edge & near).sum() / max(1, edge.sum()))
    per = {}                                    # per wall score helps find bad traces
    for k, r in rs:
        m = np.zeros((H, W), bool)
        m[max(0, r[1]):r[3] + 1, max(0, r[0]):r[2] + 1] = True
        e = edge & m
        per[k] = round(float((e & near).sum() / max(1, e.sum())), 3)
    return score, per, edge, near


def overlay(plan):
    src = Image.open(ROOT / "plan/floor-plan.png").convert("RGBA")
    W, H = src.size
    arr = np.array(src).astype(int)
    # plan ink of any colour (walls are black, yard walls purple, columns hatched red)
    line = (arr[..., :3].min(axis=2) < 170) & (arr[..., 3] > 128)

    score, per, edge, near = outline_score([(w[0], w[1:5]) for w in S.WALLS], line)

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


def overlay_basement(plan):
    """Draw the basement trace on plan/basement-plan.png and score how well traced outlines sit on drawn lines."""
    src = Image.open(ROOT / "plan/basement-plan.png").convert("RGBA")
    W, H = src.size
    arr = np.array(src).astype(int)
    line = (arr[..., :3].min(axis=2) < 170) & (arr[..., 3] > 128)
    rects = {w[0]: w[1:5] for w in S.B_WALLS}
    to = S.B_TANK_OUTER
    for i, w in enumerate(((to[0], to[1], to[0] + 17, to[3]), (to[2] - 17, to[1], to[2], to[3]),
                           (to[0], to[1], to[2], to[1] + 17), (to[0], to[3] - 17, to[2], to[3]))):
        rects[f"tank{i}"] = w
    for i, c in enumerate(S.B_COLUMNS):
        rects[f"col{i}"] = c
    near = ndimage.binary_dilation(line, iterations=TOL)
    mask = np.zeros((H, W), bool)
    per = {}
    for k, r in rects.items():
        m = np.zeros((H, W), bool)
        m[r[1]:r[3] + 1, r[0]:r[2] + 1] = True
        mask |= m
        e = m & ~ndimage.binary_erosion(m)
        per[k] = round(float((e & near).sum() / max(1, e.sum())), 3)
    edge = mask & ~ndimage.binary_erosion(mask)
    score = float((edge & near).sum() / edge.sum())

    ov = Image.new("RGBA", src.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for rid, _, rr in S.B_ROOMS:
        for q in rr:
            d.rectangle(q, fill=(60, 160, 255, 28))
    d.rectangle(S.B_TANK_INNER, fill=(0, 200, 200, 40))
    for k, r in rects.items():
        d.rectangle(r, fill=(255, 40, 40, 110) if k.startswith(("b", "tank")) else (255, 0, 255, 130))
    d.rectangle(S.B_OPENING, fill=(0, 200, 80, 150))
    d.rectangle(S.B_RAMP, outline=(0, 150, 60, 255), width=2)
    d.rectangle(S.B_CAR, outline=(255, 150, 0, 255), width=2)
    for r in S.B_STAIR["runs"]:
        d.rectangle(r["rect"], outline=(160, 0, 200, 255), width=2)
    d.rectangle(S.B_STAIR["platform"], outline=(160, 0, 200, 255), width=2)
    out = Image.alpha_composite(src, ov)
    d2 = ImageDraw.Draw(out)
    ys, xs = np.where(edge & ~near)
    for x, y in zip(xs, ys):
        d2.point((x, y), fill=(255, 0, 255, 255))
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 20)
    except OSError:
        font = ImageFont.load_default()
    d2.rectangle((20, 20, 780, 100), fill=(255, 255, 255, 235), outline=(0, 0, 0, 255))
    d2.text((30, 26), f"Basement trace vs plan linework: {score * 100:.1f}% of outline within {TOL}px", fill=(0, 0, 0, 255), font=font)
    d2.text((30, 52), "red=walls+tank  magenta=columns  green=opening+ramp  purple=stair  orange=car", fill=(0, 0, 0, 255), font=font)
    d2.text((30, 76), "magenta dots = traced outline with no plan line under it", fill=(200, 0, 200, 255), font=font)
    out.convert("RGB").save(ROOT / "docs/overlay-basement.png")
    return score, per


GEOMETRY_ONLY = False


def use_json(src, base=None):
    """Point this module (and design_src.py, which imports plan_src) at a plan_src.json instead of plan_src.py."""
    global S
    import plan_src_json as P
    S = P.namespace(P.load(src, base))
    sys.modules["plan_src"] = S
    return S


def main(argv):
    global GEOMETRY_ONLY
    ap = argparse.ArgumentParser(description="plan_src -> plan.json")
    ap.add_argument("--src", help="plan_src.json to read instead of tools/plan_src.py")
    ap.add_argument("--base", help="full plan_src.json that fills the sections --src lacks")
    ap.add_argument("--out", help="plan.json to write (default data/plan.json)")
    ap.add_argument("--no-overlay", action="store_true", help="skip docs/overlay*.png")
    ap.add_argument("--geometry-only", action="store_true", help="no furniture, lights, views, basement or site")
    ap.add_argument("--style", help="generic route: finish preset first (warm, cool, natural)")
    a = ap.parse_args(argv)
    if a.base and not a.src:
        ap.error("--base needs --src")
    if a.src:
        try:
            use_json(a.src, a.base)
        except (ValueError, KeyError, TypeError) as e:     # a bad trace: say why, write nothing
            print(f"error: {e}", file=sys.stderr)
            return 2
    GEOMETRY_ONLY = a.geometry_only or not (S.STAIR and S.VERANDAH and S.EXT_STAIR and S.SITE and getattr(S, "HAS_BASEMENT", True))
    plan = build()
    generic = GEOMETRY_ONLY and not a.geometry_only
    if generic:                              # a new house: derive the design from the geometry (tools/generic_plan.py)
        import generic_plan
        import plan_src_json
        plan["meta"]["warnings"] = list(getattr(plan_src_json.load, "warnings", []))
        generic_plan.complete(plan, S, a.style)
        GEOMETRY_ONLY = False
        for w in plan["meta"]["warnings"]:
            print(f"warning: {w}")
    out = pathlib.Path(a.out) if a.out else ROOT / "data/plan.json"
    out.parent.mkdir(exist_ok=True, parents=True)
    tmp = out.with_name(out.name + ".tmp")   # never leave a half-written plan.json behind
    tmp.write_text(json.dumps(plan, indent=1))
    os.replace(tmp, out)
    if not a.src and not a.out:              # keep the JSON copy of plan_src.py in step (CI: plan_src_to_json.py --check)
        import plan_src_to_json
        (ROOT / "data/plan_src.json").write_text(plan_src_to_json.text())
    if GEOMETRY_ONLY:
        print(f"wrote {out} (geometry only: {len(plan['walls'])} walls, {len(plan['doors'])} doors, {len(plan['windows'])} windows, {len(plan['rooms'])} rooms)")
        return
    if a.no_overlay or generic:
        print(f"wrote {out}", "rooms:", {r['id']: r['area_m2'] for r in plan['rooms']}, "furniture:", len(plan["furniture"]))
        return
    score, per = overlay(plan)
    print(f"overlap {score * 100:.2f}%")
    print("low walls:", {k: v for k, v in per.items() if v < 0.93})
    print("rooms:", {r['id']: r['area_m2'] for r in plan['rooms']})
    print("furniture:", len(plan["furniture"]), "segments:", len(plan["collision"]["segments"]))
    bscore, bper = overlay_basement(plan)
    b = plan["basement"]
    print(f"basement overlap {bscore * 100:.2f}%", "low:", {k: v for k, v in bper.items() if v < 0.93})
    print("basement rooms:", {r['id']: r['area_m2'] for r in b['rooms']}, "stair platform z", b["stair"]["platform_z"], "clear h", b["clear_h"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
