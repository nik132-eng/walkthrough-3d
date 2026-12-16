"""Walk-through audit for any plan.json (docs/collision-contract.md).

usage: audit_collision.py PLAN.json [--png OUT.png] [--json OUT.json] [--quick] [--seed N] [--strict]

Two halves:
  1. exact geometry (here, shapely): seams and gaps between wall pieces (L-corners and T-junctions whose ends do not meet,
     collinear pieces with a slit), openings in the walls with no door, rooms open to the outside, windows not on a wall,
     walls the camera passes through (bottom between 1.0 m and eye height) or the body walks over (top between 0.3 and 0.5 m),
     doors narrower than 0.8 m clear, rooms that a 0.6 m walker cannot reach from the entry (doors open);
  2. the viewer's own collision code (viewer/src/nav.js through node, tools/audit_collision.mjs): thousands of pushes against
     every side and corner of every solid, seeded random walkers, the start and jump points, the path grid, routes to every
     room, straight walks through every door, stairs, and the camera's near plane.
Prints per-class counts with coordinates; writes an annotated overlay (--png): leaks red, stand-inside orange, off the slab
purple, camera magenta, doors yellow, seams dark red, door-less openings cyan, unreachable rooms hatched grey.
Exit 1 when there is a leak, a stand-inside, an off-slab or camera finding, an unreachable room, a blocked door or an open
stair (errors); warnings (seams, openings, narrow doors) do not fail unless --strict."""
import argparse
import json
import math
import pathlib
import subprocess
import sys

from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

ROOT = pathlib.Path(__file__).resolve().parent.parent
R = 0.3
BODY = (0.3, 1.75)
ERRORS = ("leak", "inside", "outside", "camera", "spawn", "stair", "unreachable", "door_blocked", "window", "low_wall",
          "high_wall")
WARNINGS = ("ghost", "seam", "opening", "exterior_opening", "door_narrow", "door_leaf")


def blocking(plan):
    """Pieces that stop the walker in the viewer's truth (what the house shows in the body band)."""
    out = []
    for w in plan["walls"]:
        if w["z0"] < BODY[1] and w["z1"] > BODY[0]:
            out.append(("wall", w["id"], w["rect"]))
    for w in plan["windows"]:
        out.append(("window", w["id"], w["rect"]))
    for d in plan["doors"]:
        if d["state"] == "closed":
            out.append(("door", d["id"], d["rect"]))
    return out


def rect_ok(r):
    return r[2] - r[0] > 1e-6 and r[3] - r[1] > 1e-6


def long_axis(r):
    return (1.0, 0.0) if (r[2] - r[0]) >= (r[3] - r[1]) else (0.0, 1.0)


def on_end(r, p, tol=1e-3):
    """Is point p on a short end face of rect r (the end of a wall piece)?"""
    if (r[2] - r[0]) >= (r[3] - r[1]):
        return abs(p.x - r[0]) < tol or abs(p.x - r[2]) < tol
    return abs(p.y - r[1]) < tol or abs(p.y - r[3]) < tol


def rect_nearest(a, b):
    """Closest points of two axis-aligned rects, in the middle of the overlap where their extents overlap."""
    def axis(a0, a1, b0, b1):
        if a1 < b0:
            return a1, b0
        if b1 < a0:
            return a0, b1
        m = (max(a0, b0) + min(a1, b1)) / 2
        return m, m
    px, qx = axis(a[0], a[2], b[0], b[2])
    py, qy = axis(a[1], a[3], b[1], b[3])
    return Point(px, py), Point(qx, qy)


def room_of(plan, x, y, pad=0.05):
    for r in plan["rooms"]:
        for q in r["rects"]:
            if q[0] - pad <= x <= q[2] + pad and q[1] - pad <= y <= q[3] + pad:
                return r
    return None


def exact(plan):
    """Findings from the geometry alone: [{class, at, msg}]."""
    out = []
    add = lambda cls, x, y, msg: out.append({"class": cls, "at": [round(x, 3), round(y, 3)], "msg": msg})
    bl = blocking(plan)
    wallish = [(k, i, r) for k, i, r in bl if rect_ok(r)]
    doors = [(d["id"], box(*d["rect"])) for d in plan["doors"] if rect_ok(d["rect"])]
    U = unary_union([box(*r) for _, _, r in wallish] + [g for _, g in doors])
    # 1. seams and door-less openings at wall ends
    polys = [(k, i, r, box(*r)) for k, i, r in wallish]
    for a in range(len(polys)):
        ka, ia, ra, pa = polys[a]
        for b in range(a + 1, len(polys)):
            kb, ib, rb, pb = polys[b]
            d = pa.distance(pb)
            if d < 1e-4 or d > 2.6:
                continue
            p, q = rect_nearest(ra, rb)
            v = (q.x - p.x, q.y - p.y)
            along = lambda r: abs(v[0] * long_axis(r)[0] + v[1] * long_axis(r)[1]) >= 0.7 * d
            if not ((on_end(ra, p) and along(ra)) or (on_end(rb, q) and along(rb))):
                continue                                          # parallel faces across a room or corridor: not a gap
            line = LineString([p, q])
            if line.difference(U).length < 0.5 * d:              # something else fills it (another piece)
                continue
            if any(line.distance(g) < 0.02 for _, g in doors):    # the gap of a door (its jambs face each other)
                continue
            mx, my = (p.x + q.x) / 2, (p.y + q.y) / 2
            if d < 2 * R:
                add("seam", mx, my, f"{d * 100:.0f} cm slit between {ka} {ia} and {kb} {ib} (not walkable, but you see through it)")
                continue
            if any(g.distance(Point(mx, my)) < 0.05 for _, g in doors):
                continue
            # which side is which: sample across the gap, perpendicular to the bridge
            nx, ny = -v[1] / d, v[0] / d
            if LineString([(mx + nx * 0.4, my + ny * 0.4), (mx - nx * 0.4, my - ny * 0.4)]).intersects(U):
                continue                                          # runs along a wall face: a wall already separates the sides
            s1, s2 = room_of(plan, mx + nx * 0.4, my + ny * 0.4), room_of(plan, mx - nx * 0.4, my - ny * 0.4)
            n1, n2 = (s1["id"] if s1 else "outside"), (s2["id"] if s2 else "outside")
            if n1 == n2:
                continue                                          # a gap inside one room (a free-standing stub)
            if "outside" in (n1, n2) and not any(s and s.get("type") == "verandah" for s in (s1, s2)):
                add("exterior_opening", mx, my, f"{d:.2f} m gap with no door between {n1} and {n2} ({ka} {ia} .. {kb} {ib})")
            else:
                add("opening", mx, my, f"{d:.2f} m opening with no door between {n1} and {n2}")
    # 2. windows must sit on a wall line (their sill wall blocks the walker)
    for w in plan["windows"]:
        g = box(*w["rect"])
        if not rect_ok(w["rect"]):
            c = g.centroid
            add("window", c.x, c.y, f"window {w['id']} has no thickness (rect {w['rect']}): nothing blocks it")
    # 3. walls and windows the collision list leaves out although the house shows them in the body band
    have = {tuple(round(v, 3) for v in s) for s in plan.get("collision", {}).get("segments", [])}
    edges = lambda r: [(r[0], r[1], r[2], r[1]), (r[2], r[1], r[2], r[3]), (r[2], r[3], r[0], r[3]), (r[0], r[3], r[0], r[1])]
    listed = lambda r: all(tuple(round(v, 3) for v in e) in have for e in edges(r))
    generic = "basement" not in plan
    for w in plan["windows"]:
        if generic and rect_ok(w["rect"]) and not listed(w["rect"]):
            x0, y0, x1, y1 = w["rect"]
            covered = unary_union([box(*q["rect"]) for q in plan["walls"] if q["z0"] < BODY[1] and q["z1"] > BODY[0] and rect_ok(q["rect"])])
            if box(*w["rect"]).difference(covered).area > 0.01 * box(*w["rect"]).area:
                add("window", (x0 + x1) / 2, (y0 + y1) / 2, f"window {w['id']} is not in the collision and no wall runs under it: "
                                                         f"you walk through the glass")
    for w in plan["walls"]:
        x0, y0, x1, y1 = w["rect"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        inc = listed(w["rect"]) if rect_ok(w["rect"]) else True
        if not inc and w["z0"] < BODY[1] and w["z1"] > BODY[0]:
            cls = "high_wall" if w["z0"] > 1.0 else "low_wall"
            add(cls, cx, cy, f"wall {w['id']} z {w['z0']}..{w['z1']} is not in the collision but reaches the body/eye band "
                             f"{BODY[0]}..{BODY[1]} m: you walk (or your eye passes) through it")
    # 4. doors
    for d in plan["doors"]:
        x0, y0, x1, y1 = d["rect"]
        width = max(x1 - x0, y1 - y0)
        if d["state"] != "closed" and width < 2 * R + 0.02:
            add("door_blocked", (x0 + x1) / 2, (y0 + y1) / 2, f"door {d['id']} opening {width:.2f} m: narrower than the walker")
    # 5. reachability with every door open, exact: free space shrunk by the walker radius, from the entry
    slabs = unary_union([box(*q) for q in plan.get("floor_slabs", [])]) if plan.get("floor_slabs") else None
    if slabs is not None and plan["meta"].get("entry"):
        solid = [box(*r) for _, _, r in wallish]
        for d in plan["doors"]:
            if d["state"] != "closed":
                solid.append(LineString([d["hinge"], d["leaf_end"]]).buffer(0.02, cap_style=2))
        for f in plan.get("furniture", []):
            if f.get("solid"):
                solid.append(box(f["x"] - f["w"] / 2, f["y"] - f["d"] / 2, f["x"] + f["w"] / 2, f["y"] + f["d"] / 2))
        for c in plan.get("columns", []):
            if rect_ok(c):
                solid.append(box(*c))
        for st in plan.get("stairs", []):
            for run in st["runs"]:
                solid.append(box(*run["rect"]))
        free = slabs.difference(unary_union(solid)).buffer(-(R + 0.02))   # the path grid keeps R + 2 cm (nav.js)
        parts = list(getattr(free, "geoms", [free]))
        e = Point(*plan["meta"]["entry"])
        home = min(parts, key=lambda g: g.distance(e)) if parts else None
        if home is None or home.distance(e) > 1.0:
            add("unreachable", e.x, e.y, "the entry point is not on walkable floor")
        else:
            for r in plan["rooms"]:
                rg = unary_union([box(*q) for q in r["rects"]])
                if home.intersection(rg).area < 0.05:
                    c = rg.representative_point()
                    add("unreachable", c.x, c.y, f"room {r['id']} ({r['name']}): a 0.6 m walker cannot get in from the entry "
                                                 f"(doors open, furniture in place)")
    return out


def sim(plan_path, seed, quick):
    cmd = ["node", str(ROOT / "tools/audit_collision.mjs"), str(plan_path), "--seed", str(seed)]
    if quick:
        cmd += ["--walkers", "2", "--frames", "1200"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if p.returncode:
        raise RuntimeError(f"audit_collision.mjs failed: {p.stderr[-800:]}")
    return json.loads(p.stdout)


def merge(ex, sm):
    """One list of findings with the classes of both halves (sim door kinds renamed)."""
    out = [dict(f, source="geometry") for f in ex]
    for f in sm["findings"]:
        cls = f["class"]
        if cls == "door":
            cls = {"narrow": "door_narrow", "blocked": "door_blocked", "leaf": "door_leaf"}[f["kind"]]
        out.append({"class": cls, "at": f["at"], "msg": f["msg"], "hits": f.get("hits", 1), "source": "viewer"})
    # the exact and the simulated check agree on narrow doors / unreachable rooms: keep one of each per spot
    seen, uniq = set(), []
    for f in out:
        k = (f["class"], round(f["at"][0], 1), round(f["at"][1], 1))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(f)
    return uniq


def overlay(plan, findings, path, px=70):
    from PIL import Image, ImageDraw, ImageFont
    xs = [v for w in plan["walls"] for v in (w["rect"][0], w["rect"][2])] + [v for q in plan.get("floor_slabs", []) for v in (q[0], q[2])]
    ys = [v for w in plan["walls"] for v in (w["rect"][1], w["rect"][3])] + [v for q in plan.get("floor_slabs", []) for v in (q[1], q[3])]
    x0, y0, x1, y1 = min(xs) - 1, min(ys) - 1.4, max(xs) + 1, max(ys) + 1
    px = min(px, 2400 / max(x1 - x0, y1 - y0))
    W, H = int((x1 - x0) * px), int((y1 - y0) * px)
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im, "RGBA")
    P = lambda x, y: ((x - x0) * px, (y - y0) * px)
    Q = lambda r: [*P(r[0], r[1]), *P(r[2], r[3])]
    for q in plan.get("floor_slabs", []):
        d.rectangle(Q(q), fill=(242, 238, 230))
    bad_rooms = {f["msg"].split()[1] for f in findings if f["class"] == "unreachable" and f["msg"].startswith("room ")}
    for r in plan["rooms"]:
        for q in r["rects"]:
            d.rectangle(Q(q), fill=(150, 150, 150, 120) if r["id"] in bad_rooms else (90, 160, 255, 30))
        c = r["rects"][0]
        d.text(P(c[0] + 0.1, c[1] + 0.1), r["id"][:18], fill=(40, 60, 120))
    for f in plan.get("furniture", []):
        if f.get("solid"):
            d.rectangle(Q([f["x"] - f["w"] / 2, f["y"] - f["d"] / 2, f["x"] + f["w"] / 2, f["y"] + f["d"] / 2]), outline=(200, 140, 60))
    for st in plan.get("stairs", []):
        for run in st["runs"]:
            d.rectangle(Q(run["rect"]), outline=(150, 0, 200), width=2)
    for c in plan.get("columns", []):
        d.rectangle(Q(c), fill=(90, 90, 90))
    for w in plan["walls"]:
        d.rectangle(Q(w["rect"]), fill=(40, 40, 40) if w["z0"] <= 1.0 and w["z1"] >= 0.5 else (160, 160, 160))
    for w in plan["windows"]:
        d.rectangle(Q(w["rect"]), fill=(60, 140, 255))
    for dd in plan["doors"]:
        d.rectangle(Q(dd["rect"]), fill=(60, 200, 90) if dd["state"] != "closed" else (20, 110, 40))
        d.line([P(*dd["hinge"]), P(*dd["leaf_end"])], fill=(0, 120, 50), width=2)
    col = {"leak": (230, 0, 0), "inside": (255, 140, 0), "ghost": (255, 200, 120), "outside": (150, 0, 200), "camera": (230, 0, 200), "spawn": (255, 140, 0),
           "door_blocked": (220, 190, 0), "door_narrow": (220, 190, 0), "door_leaf": (220, 190, 0), "seam": (140, 0, 0),
           "opening": (0, 190, 200), "exterior_opening": (0, 120, 200), "stair": (150, 0, 200), "unreachable": (90, 90, 90),
           "window": (230, 0, 0), "low_wall": (230, 0, 0), "high_wall": (230, 0, 0)}
    for f in findings:
        x, y = P(*f["at"])
        c = col.get(f["class"], (0, 0, 0))
        rr = 7 if f["class"] in ("seam", "opening", "door_narrow") else 9
        if f["class"] in ("leak", "inside", "window", "low_wall", "high_wall"):
            d.line([x - rr, y - rr, x + rr, y + rr], fill=c, width=3)
            d.line([x - rr, y + rr, x + rr, y - rr], fill=c, width=3)
        else:
            d.ellipse([x - rr, y - rr, x + rr, y + rr], outline=c, width=3)
    counts = {}
    for f in findings:
        counts[f["class"]] = counts.get(f["class"], 0) + 1
    try:
        font = ImageFont.load_default(size=14)
    except TypeError:
        font = ImageFont.load_default()
    d.rectangle([0, 0, W, 0.9 * px + 8], fill=(255, 255, 255, 235))
    d.text((6, 4), "audit_collision: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "no findings"), fill=(0, 0, 0), font=font)
    d.text((6, 22), "X red leak  X orange stand-inside  o purple off-slab  o magenta camera  o yellow door  o dark-red seam  "
                    "o cyan opening  grey room unreachable", fill=(60, 60, 60), font=font)
    im.save(path)


def audit(plan_path, seed=7, quick=False):
    plan = json.loads(pathlib.Path(plan_path).read_text())
    ex = exact(plan)
    sm = sim(plan_path, seed, quick)
    findings = merge(ex, sm)
    counts = {c: sum(f["class"] == c for f in findings) for c in ERRORS + WARNINGS}
    return {"plan": str(plan_path), "counts": counts, "errors": sum(counts[c] for c in ERRORS),
            "warnings": sum(counts[c] for c in WARNINGS), "findings": findings, "sim": {k: sm[k] for k in (
                "probes", "min_eye_to_wall_m", "camera_need_m", "rooms", "doors", "stairs", "climb", "seconds") if k in sm}}


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("plan")
    ap.add_argument("--png")
    ap.add_argument("--json")
    ap.add_argument("--quick", action="store_true", help="fewer random walkers (CI)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--strict", action="store_true", help="warnings fail too")
    a = ap.parse_args(argv)
    res = audit(a.plan, a.seed, a.quick)
    plan = json.loads(pathlib.Path(a.plan).read_text())
    s = res["sim"]
    print(f"audit_collision {a.plan}: {s['probes']['frames']} viewer frames ({s['probes']}), {s['seconds']:.1f} s; "
          f"closest eye-to-wall {s['min_eye_to_wall_m']} m (near plane needs {s['camera_need_m']} m)")
    for c in ERRORS + WARNINGS:
        fs = [f for f in res["findings"] if f["class"] == c]
        if not fs:
            continue
        print(f"  {'ERROR' if c in ERRORS else 'warn '} {c:16} {len(fs):3}")
        for f in fs[:12]:
            print(f"      at ({f['at'][0]:.2f}, {f['at'][1]:.2f}) {f['msg']}" + (f"  [x{f['hits']}]" if f.get("hits", 1) > 1 else ""))
        if len(fs) > 12:
            print(f"      ... {len(fs) - 12} more")
    print(f"  total: {res['errors']} errors, {res['warnings']} warnings")
    if a.png:
        overlay(plan, res["findings"], a.png)
        print(f"  overlay {a.png}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(res, indent=1))
    bad = res["errors"] or (a.strict and res["warnings"])
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
