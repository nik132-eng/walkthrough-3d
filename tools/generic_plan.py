"""Design for a house the pipeline has never seen (SaaS route): build_plan.py --src X.json without --base.

tools/design_src.py is written for one house (pixel-authored lights, views and overrides). This module derives the same
plan.json sections from the geometry alone, so any traced plan_src.json (single floor, no basement) becomes a complete
plan.json the Blender scripts and the viewer can use:
  - room types: the room's "type" (plan_src.json, optional) or inferred from its name (SaaS contract keywords)
  - furniture: tools/furnish.py templates per room type, each room on its own; a room whose template cannot fit gets none;
    pieces check_rules.py flags (door swing, window, path...) are dropped, at most three rounds
  - lights: a grid of ceiling downlights over each room part (about one per 2.2 m), plus one per extra part
  - views: one jump point per room, 0.7 m inside its widest door, looking at the room's centre
  - meta.entry: just inside the widest door to the outside (check_paths.py floods from here)
  - style: the three finish variants of design_src.STYLE, the intake's preset first
Nothing here runs for the original house (its plan_src has a stair, verandah, basement and site), so data/plan.json is
unchanged."""
import json
import math
import re

TYPES = ("bedroom", "living", "kitchen", "dining", "toilet", "pooja", "wash", "lobby", "verandah", "other")
KEYWORDS = [   # SaaS contract: case-insensitive keywords, first match wins
    (("bed",), "bedroom"), (("living", "hall", "lounge"), "living"), (("kitchen",), "kitchen"), (("dining",), "dining"),
    (("toilet", "bath", "wc"), "toilet"), (("pooja", "puja"), "pooja"), (("wash", "utility"), "wash"),
    (("lobby", "passage", "corridor"), "lobby"), (("verandah", "veranda", "balcony", "porch"), "verandah"),
]
FLOOR_BY_TYPE = {"bedroom": "floor_bed", "toilet": "floor_wet", "wash": "floor_wet", "pooja": "floor_pooja", "verandah": "floor_out"}
KNOWN_FLOORS = {"floor_main", "floor_bed", "floor_wet", "floor_pooja", "floor_out"}
# room type -> template chains to try in order: [(template, options), ...] runs together; the first chain that fits wins
PROGRAM = {
    "bedroom": [[("bedroom", dict(bed="queen", extras=("plant",)))], [("bedroom", dict(bed="queen"))]],
    "living": [[("living", {})]],
    "kitchen": [[("kitchen", {}), ("dining", {})], [("kitchen", {})]],
    "dining": [[("dining", {})]],
    "toilet": [[("toilet", dict(pan="wc"))], [("toilet", dict(pan="squat"))]],
    "pooja": [[("pooja", {})]],
    "wash": [[("wash", {})]],
    "lobby": [],
    "verandah": [[("verandah", {})]],
    "other": [],
}
STYLE_IDS = {"warm": "warm", "cool": "cool", "natural": "earthy", "earthy": "earthy"}
STYLE = {
    "name": "Warm Modern",
    "palette": {"warm_white": "#F1EADF", "greige": "#B8AA98", "charcoal": "#38373A", "accent_terracotta": "#B9603A"},
    "woods": {"oak": "#C49A63", "walnut": "#6A4A33"},
    "metal": {"brushed_brass": "#B58E55"},
    "variants": [
        {"id": "warm", "name": "Warm Modern", "floor": "tile_beige", "wall": "#F1EADF", "accent": "#B9603A", "fabric": "#B8AA98", "wood": "#C49A63"},
        {"id": "cool", "name": "Cool Minimal", "floor": "tile_grey", "wall": "#ECEEEF", "accent": "#4F6D7A", "fabric": "#8E99A3", "wood": "#D8C3A0"},
        {"id": "earthy", "name": "Earthy Wood", "floor": "wood_oak", "wall": "#EFE3D0", "accent": "#5E7153", "fabric": "#A9896B", "wood": "#8A5A3A"},
    ],
}


def infer_type(name):
    n = (name or "").lower()
    for keys, t in KEYWORDS:
        if any(k in n for k in keys):
            return t
    return "other"


def style(preset=None):
    s = json.loads(json.dumps(STYLE))
    want = STYLE_IDS.get(preset or "warm", "warm")
    s["variants"].sort(key=lambda v: v["id"] != want)
    s["name"] = s["variants"][0]["name"]
    return s


def area(q):
    return (q[2] - q[0]) * (q[3] - q[1])


def in_rects(x, y, rects, pad=0.0):
    return any(q[0] - pad <= x <= q[2] + pad and q[1] - pad <= y <= q[3] + pad for q in rects)


def room_at(plan, x, y):
    return next((r for r in plan["rooms"] if in_rects(x, y, r["rects"])), None)


def door_sides(d, off):
    """The two points `off` metres either side of a door's opening, on its centre line."""
    r = d["rect"]
    cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
    if (r[2] - r[0]) >= (r[3] - r[1]):          # opening in a wall running east-west
        return (cx, r[1] - off), (cx, r[3] + off)
    return (r[0] - off, cy), (r[2] + off, cy)


def entry(plan):
    """Just inside the widest door between a room and the outside or a verandah (the front door); else the first room's view."""
    best = None
    for d in plan["doors"]:
        a, b = door_sides(d, 0.5)
        ra, rb = room_at(plan, *a), room_at(plan, *b)
        out_a, out_b = (ra is None or ra["type"] == "verandah"), (rb is None or rb["type"] == "verandah")   # a porch counts as outside
        if out_a != out_b and (best is None or d["width"] > best[0]["width"]):
            best = (d, b if out_a else a)
    if best:
        return best[0]["id"], [round(best[1][0], 3), round(best[1][1], 3)]
    v = plan["views"][plan["rooms"][0]["id"]]
    return None, list(v["pos"])


def views(plan):
    out = {}
    for r in plan["rooms"]:
        main = max(r["rects"], key=area)
        cx, cy = (main[0] + main[2]) / 2, (main[1] + main[3]) / 2
        pos = None
        for d in sorted(plan["doors"], key=lambda d: -d["width"]):
            for p in door_sides(d, 0.7):
                if in_rects(p[0], p[1], r["rects"], -0.25):
                    pos = p
                    break
            if pos:
                break
        if pos is None or math.dist(pos, (cx, cy)) < 0.5:
            pos = (cx, cy) if pos is None else pos
            look = (main[2], cy) if pos == (cx, cy) else (cx, cy)
        else:
            look = (cx, cy)
        if math.dist(pos, look) < 0.5:          # door at the centre of a small room: look past the centre
            look = (2 * cx - pos[0] + 0.01, 2 * cy - pos[1])
        out[r["id"]] = {"pos": [round(pos[0], 3), round(pos[1], 3)], "look": [round(look[0], 3), round(look[1], 3)]}
    return out


def lights(plan, slab):
    out = []
    for r in plan["rooms"]:
        z = round(min(r["ceiling"], slab) - 0.02, 3)
        rects = sorted(r["rects"], key=area, reverse=True)
        for k, q in enumerate(rects):
            w, d = q[2] - q[0], q[3] - q[1]
            if k and area(q) < 0.8:
                continue                             # slivers of a room get no light of their own
            nx, ny = max(1, round(w / 2.2)), max(1, round(d / 2.2))
            for i in range(nx):
                for j in range(ny):
                    x, y = q[0] + w * (i + 0.5) / nx, q[1] + d * (j + 0.5) / ny
                    out.append({"room": r["id"], "kind": "down", "z": z, "power": 18 if r["type"] != "toilet" else 15,
                                "layer": "ambient", "x": round(x, 3), "y": round(y, 3)})
    return out


def _ids_in(msg):
    m = re.match(r"(?:door swing|window|room|front clearance|headroom): (\S+) at ", msg)
    return m.group(1) if m else None


def furniture(plan, log=print):
    """Each room on its own (one bad room does not stop the house), then drop what check_rules flags."""
    import furnish
    items = []
    for r in plan["rooms"]:
        prefix = re.sub(r"[^A-Za-z0-9]", "", r["id"])[:12] or "r"
        chains = PROGRAM.get(r["type"], [])
        placed = None
        errs = []
        for chain in chains:
            try:
                placed = furnish.furnish(plan, {r["id"]: [(t, prefix, o) for t, o in chain]}, {})
                break
            except Exception as e:                  # a template that cannot cope with this room's shape (e.g. an
                errs.append(f"{type(e).__name__}: {e}")   # auto-traced draft) leaves the room empty, not the build failed
        if placed is None and chains:
            log(f"furnish: room {r['id']} ({r['type']}) left empty: {errs[-1][:160]}")
        items += placed or []
    plan["furniture"] = items
    dropped = prune(plan, log)
    return plan["furniture"], dropped


def rule_failures(plan):
    import check_rules
    return [m for m in check_rules.run(plan, repo=False)]


def prune(plan, log=print, rounds=6):
    dropped = []
    for _ in range(rounds):
        fails = rule_failures(plan)
        if not fails:
            break
        kill = {i for i in map(_ids_in, fails) if i}          # pieces named by a rule go first
        if not kill:                                          # then, for paths still blocked, the room's solid pieces
            for m in fails:
                g = re.match(r"path: room (\S+) unreachable", m)
                if g:
                    kill |= {f["id"] for f in plan["furniture"] if f["room"] == g.group(1) and f.get("solid")}
                if m.startswith("path: entrance blocked"):
                    er = room_at(plan, *plan["meta"]["entry"])
                    kill |= {f["id"] for f in plan["furniture"] if er and f["room"] == er["id"] and f.get("solid")}
        if not kill:
            break
        # a lamp or a piece positioned on a dropped one goes with it (bedside -> lamp share the suffix)
        kill |= {f["id"] for f in plan["furniture"] if any(f["id"].startswith(k.rsplit("_", 1)[0] + "_lamp") for k in kill if "_side" in k)}
        dropped += sorted(kill)
        plan["furniture"] = [f for f in plan["furniture"] if f["id"] not in kill]
    if dropped:
        log(f"furnish: dropped {len(dropped)} pieces that broke a design rule: {', '.join(dropped[:20])}")
    return dropped


def complete(plan, S, preset=None, log=print):
    """Fill the design sections of a geometry-only plan (build_plan.build with GEOMETRY_ONLY) in place."""
    types = getattr(S, "ROOM_TYPES", {})
    for r in plan["rooms"]:
        t = types.get(r["id"]) or infer_type(r["name"])
        r["type"] = t if t in TYPES else "other"
        if r["floor"] not in KNOWN_FLOORS or (r["floor"] == "floor_main" and r["type"] in FLOOR_BY_TYPE):
            r["floor"] = FLOOR_BY_TYPE.get(r["type"], "floor_main")
    plan["meta"]["generic"] = True
    plan["style"] = style(preset)
    plan["views"] = views(plan)
    plan["meta"]["entry_door"], plan["meta"]["entry"] = entry(plan)
    plan["lights"] = lights(plan, plan["meta"]["slab"])
    plan["furniture"] = []
    import build_plan
    plan["collision"] = build_plan.collision(plan)
    furniture(plan, log)
    plan["collision"] = build_plan.collision(plan)
    return plan
