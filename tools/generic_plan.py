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
    "verandah": [[("porch", {})]],              # furnish.verandah is house 1's (its parapets): KeyError on any other house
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


def furniture(plan, log=print, drawn=None):
    """Each room on its own (one bad room does not stop the house), then drop what check_rules flags. A room with
    furniture read from the drawing (drawn: room id -> pieces) gets those pieces instead of its template (plus the
    template's fan, AC and curtains)."""
    import furnish
    items = []
    drawn = drawn or {}
    source = {}
    for r in plan["rooms"]:
        if r["id"] in drawn:
            source[r["id"]] = "drawing"
            items += drawn[r["id"]]
            try:
                extra = furnish.furnish(plan, {r["id"]: [(t, "tpl" + r["id"][:9], o) for t, o in (PROGRAM.get(r["type"]) or [[]])[0]]}, {})
            except Exception:
                extra = []
            items += [f for f in extra if f["type"] in KEEP_FROM_TEMPLATE]
            continue
        source[r["id"]] = "template"
        prefix = re.sub(r"[^A-Za-z0-9]", "", r["id"])[:12] or "r"
        chains = PROGRAM.get(r["type"], [])
        placed = None
        errs = []
        for chain in chains:
            try:
                placed = furnish.furnish(plan, {r["id"]: [(t, prefix, o) for t, o in chain]}, {})
                flat = [f["id"] for f in placed if not (f["w"] > 0.01 and f["d"] > 0.01)]
                if flat:                            # a template squeezed past its limits in a tiny room
                    placed = None
                    raise ValueError(f"pieces of no size: {', '.join(flat[:4])}")
                break
            except Exception as e:                  # a template that cannot cope with this room's shape (e.g. an
                errs.append(f"{type(e).__name__}: {e}")   # auto-traced draft) leaves the room empty, not the build failed
        if placed is None and chains:
            log(f"furnish: room {r['id']} ({r['type']}) left empty: {errs[-1][:160]}")
        items += placed or []
    plan["furniture"] = items
    if drawn:
        plan["meta"]["furniture_source"] = source
        free_views(plan)
    dropped = prune(plan, log)
    return plan["furniture"], dropped


# what auto_trace reads from the drawing -> plan.json furniture: (plan type, height, solid, movable, z0)
DRAWN = {"bed": ("bed", 0.95, True, True, 0.0), "bedside": ("bedside", 0.5, True, True, 0.0),
         "wardrobe": ("wardrobe", 2.3, True, False, 0.0), "sofa": ("sofa", 0.8, True, True, 0.0),
         "coffee_table": ("coffee_table", 0.4, True, True, 0.0), "tv_unit": ("tv_unit", 0.42, True, True, 0.0),
         "mandir": ("mandir", 2.1, True, False, 0.0), "rug": ("rug", 0.012, False, False, 0.0),
         "dining_table": ("dining_table", 0.75, True, True, 0.0), "chair": ("chair", 0.82, True, True, 0.0),
         "counter": ("base_cabinet", 0.9, True, False, 0.0), "fridge": ("fridge", 1.85, True, False, 0.0),
         "wc": ("wc", 0.8, True, False, 0.0), "squat_pan": ("squat_pan", 0.2, True, False, 0.0),
         "basin": ("vanity", 0.85, True, False, 0.0), "shelf": ("wall_shelf", 0.04, False, False, 1.4)}
KEEP_FROM_TEMPLATE = {"fan", "ac", "curtain_rod", "curtain", "blind"}   # ceiling and window dressing beside drawn pieces
OPP = {"n": "s", "s": "n", "e": "w", "w": "e"}


def _face_from_walls(r, plan):
    """Front of a piece with no drawn front: away from the closest wall."""
    best = (9e9, "s")
    for w in plan["walls"]:
        q = w["rect"]
        if q[1] < r[3] and r[1] < q[3]:                       # wall beside the piece east/west
            best = min(best, (abs(r[0] - q[2]), "e"), (abs(q[0] - r[2]), "w"))
        if q[0] < r[2] and r[0] < q[2]:
            best = min(best, (abs(r[1] - q[3]), "s"), (abs(q[1] - r[3]), "n"))
    return best[1]


def _trim_into(q, rects, step=0.02, keep=0.6):
    """Shrink rect q side by side (the side with most of its edge outside the room first) until it lies in the union
    of the room's rects, keeping at least `keep` of each dimension; q unchanged if that is not enough."""
    import check_rules
    if check_rules.inside(q, rects):
        return q
    w0, d0 = q[2] - q[0], q[3] - q[1]
    r = list(q)

    def out_share(side):
        n = 12
        pts = {"w": [(r[0], r[1] + (r[3] - r[1]) * k / n) for k in range(n + 1)], "e": [(r[2], r[1] + (r[3] - r[1]) * k / n) for k in range(n + 1)],
               "n": [(r[0] + (r[2] - r[0]) * k / n, r[1]) for k in range(n + 1)], "s": [(r[0] + (r[2] - r[0]) * k / n, r[3]) for k in range(n + 1)]}[side]
        return sum(not in_rects(x, y, rects, 0.06) for x, y in pts) / (n + 1)

    for _ in range(400):
        if check_rules.inside(r, rects):
            return [round(v, 3) for v in r]
        side = max("wens", key=out_share)
        if out_share(side) == 0:
            break
        i, sgn = {"w": (0, 1), "e": (2, -1), "n": (1, 1), "s": (3, -1)}[side]
        r[i] += sgn * step
        if r[2] - r[0] < keep * w0 or r[3] - r[1] < keep * d0:
            break
    return q


def drawn_furniture(plan, S, log=print):
    """Furniture symbols auto_trace found in the drawing (plan_src.json "furniture", image pixels) as plan.json pieces,
    by room id. A hob or sink inside a counter becomes the counter's hob/sink range; one on its own gets a short counter."""
    det = getattr(S, "DET_FURNITURE", None) or []
    if not det:
        return {}
    k, (ox, oy) = S.PX_PER_M, S.ORIGIN
    R = lambda q: [round((q[0] - ox) / k, 3), round((q[1] - oy) / k, 3), round((q[2] - ox) / k, 3), round((q[3] - oy) / k, 3)]
    by_id = {r["id"]: r for r in plan["rooms"]}
    pieces = [dict(f, m=R(f["rect"])) for f in det]
    counters = [f for f in pieces if f["type"] == "counter"]
    for f in pieces:                                          # hob / sink -> the counter they sit in
        if f["type"] in ("hob", "sink"):
            cx, cy = (f["m"][0] + f["m"][2]) / 2, (f["m"][1] + f["m"][3]) / 2
            host = next((c for c in counters if in_rects(cx, cy, [c["m"]], 0.05)), None)
            if host is None:                                  # drawn on its own: a counter 0.6 m deep around it
                q = f["m"]
                face = f.get("face") or _face_from_walls(q, plan)
                if face in "ns":
                    q = [q[0] - 0.05, min(q[1], q[3] - 0.6) if face == "n" else q[1], q[2] + 0.05, max(q[3], q[1] + 0.6) if face == "s" else q[3]]
                else:
                    q = [min(q[0], q[2] - 0.6) if face == "w" else q[0], q[1] - 0.05, max(q[2], q[0] + 0.6) if face == "e" else q[2], q[3] + 0.05]
                host = {"id": f["id"] + "_counter", "type": "counter", "m": q, "face": face, "room": f.get("room")}
                counters.append(host)
                pieces.append(host)
            host.setdefault("parts", []).append(f)
    out = {}
    n = 0
    for f in pieces:
        if f["type"] not in DRAWN:
            continue
        q = f["m"]
        q = [q[0], q[1], max(q[2], q[0] + 0.15), max(q[3], q[1] + 0.15)]
        cx, cy = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
        room = room_at(plan, cx, cy) or by_id.get(f.get("room"))
        if room is None:
            continue
        q = _trim_into(q, room["rects"])                         # drawn into a wall or past the room's edge: trim
        cx, cy = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
        typ, h, solid, movable, z0 = DRAWN[f["type"]]
        face = f.get("face") or _face_from_walls(q, plan)
        it = {"id": "dr_" + re.sub(r"[^A-Za-z0-9_]", "", f["id"]), "room": room["id"], "type": typ, "h": h, "face": face,
              "z0": z0, "solid": solid, "movable": movable, "x": round(cx, 3), "y": round(cy, 3),
              "w": round(q[2] - q[0], 3), "d": round(q[3] - q[1], 3), "from_drawing": True}
        if typ == "sofa":
            it["seats"] = max(1, min(4, round((max(it["w"], it["d"]) - 0.32) / 0.6)))
        for part in f.get("parts", []):                       # hob / sink ranges along the counter
            pq = part["m"]
            if face in "ew":
                it[part["type"]] = [round(pq[1], 3), round(pq[3], 3)]
            else:
                it[part["type"] + "_x"] = [round(pq[0], 3), round(pq[2], 3)]
        items = out.setdefault(room["id"], [])
        items.append(it)
        n += 1
        if typ == "tv_unit":                                  # the screen on the wall above the unit
            W = it["w"] if face in "ns" else it["d"]
            back = {"n": (0, 1), "s": (0, -1), "e": (-1, 0), "w": (1, 0)}[face]
            D = min(it["w"], it["d"])
            tx, ty = cx + back[0] * (D / 2 - 0.03), cy + back[1] * (D / 2 - 0.03)
            sw, sd = (0.8 * W, 0.054) if face in "ns" else (0.054, 0.8 * W)
            items.append({"id": it["id"] + "_tv", "room": room["id"], "type": "tv", "h": 0.68, "face": face, "z0": 0.78,
                          "solid": False, "movable": False, "x": round(tx, 3), "y": round(ty, 3), "w": round(sw, 3),
                          "d": round(sd, 3), "from_drawing": True})
    log(f"furnish: {n} pieces from the drawing in {len(out)} rooms ({', '.join(sorted(out))})")
    return out


def free_views(plan, clear=0.45, step=0.1):
    """Move a room's jump point off furniture, door leaves, columns and stairs: the nearest spot in the room clear of them
    and the walls by `clear` m (views are placed before the furniture; a drawn bed can sit where the template expected floor).
    The viewer starts on the default view's position as it is (main.js), so it must be standable."""
    walls = [w["rect"] for w in plan["walls"] if w["z0"] < BODY[1] and w["z1"] > BODY[0]] + [w["rect"] for w in plan["windows"]]
    walls += [[min(d["hinge"][0], d["leaf_end"][0]) - 0.02, min(d["hinge"][1], d["leaf_end"][1]) - 0.02,
               max(d["hinge"][0], d["leaf_end"][0]) + 0.02, max(d["hinge"][1], d["leaf_end"][1]) + 0.02]
              for d in plan["doors"] if d["state"] != "closed"]
    walls += [list(c) for c in plan.get("columns", [])] + [run["rect"] for st in plan.get("stairs", []) for run in st["runs"]]
    for r in plan["rooms"]:
        v = plan["views"][r["id"]]
        sol = [[f["x"] - f["w"] / 2, f["y"] - f["d"] / 2, f["x"] + f["w"] / 2, f["y"] + f["d"] / 2]
               for f in plan["furniture"] if f.get("solid")]
        blocked = lambda x, y: any(q[0] - clear < x < q[2] + clear and q[1] - clear < y < q[3] + clear for q in sol + walls)
        px, py = v["pos"]
        if not blocked(px, py):
            continue
        best = None
        for q in r["rects"]:
            nx, ny = int((q[2] - q[0]) / step), int((q[3] - q[1]) / step)
            for i in range(nx + 1):
                for j in range(ny + 1):
                    x, y = q[0] + i * step, q[1] + j * step
                    if in_rects(x, y, r["rects"], -clear + 0.05) and not blocked(x, y):
                        d = math.dist((x, y), (px, py))
                        if best is None or d < best[0] - 1e-9:
                            best = (d, x, y)
        if best:
            v["pos"] = [round(best[1], 3), round(best[2], 3)]
            if math.dist(v["pos"], v["look"]) < 0.5:
                main = max(r["rects"], key=area)
                v["look"] = [round((main[0] + main[2]) / 2, 3), round((main[1] + main[3]) / 2, 3)]


HERO = {"bed": 3.0, "sofa": 3.0, "dining_table": 3.0, "mandir": 2.5, "tv_unit": 2.0, "wardrobe": 1.5, "base_cabinet": 2.0,
        "wc": 2.0, "vanity": 2.0, "coffee_table": 1.5, "study_table": 2.0, "desk": 2.0, "armchair": 1.5}
HALF_FOV = math.radians(22.0)         # the viewer's horizontal half angle on a phone held upright (84 deg vertical, 390 x 844)


def compose_views(plan, clear=0.45, step=0.25, yaws=24):
    """Where a room's view stands and looks, chosen like a photographer would: among the standable spots of the room
    (clear of walls, leaves and solid furniture by `clear`), the spot and direction that see the most of the room's floor
    (seen = inside the phone's narrow upright view cone and in line of sight inside the room) and of its main pieces
    (a bed, a sofa, the dining table count most), from as far back as the room allows; a spot near the door it is entered
    by wins ties (the natural first look). Deterministic. Rooms too small to have a standable spot keep their view."""
    walls = [w["rect"] for w in plan["walls"] if w["z0"] < BODY[1] and w["z1"] > BODY[0]] + [w["rect"] for w in plan["windows"]]
    walls += [[min(d["hinge"][0], d["leaf_end"][0]) - 0.02, min(d["hinge"][1], d["leaf_end"][1]) - 0.02,
               max(d["hinge"][0], d["leaf_end"][0]) + 0.02, max(d["hinge"][1], d["leaf_end"][1]) + 0.02]
              for d in plan["doors"] if d["state"] != "closed"]
    walls += [list(c) for c in plan.get("columns", [])] + [run["rect"] for st in plan.get("stairs", []) for run in st["runs"]]
    sol = [[f["x"] - f["w"] / 2, f["y"] - f["d"] / 2, f["x"] + f["w"] / 2, f["y"] + f["d"] / 2] for f in plan["furniture"] if f.get("solid")]
    blocked = lambda x, y: any(q[0] - clear < x < q[2] + clear and q[1] - clear < y < q[3] + clear for q in sol + walls)
    for r in plan["rooms"]:
        v = plan["views"].get(r["id"])
        if not v:
            continue
        rects = r["rects"]
        inside = lambda x, y: in_rects(x, y, rects, 0.02)

        def sight(a, b):
            n = max(2, min(60, int(math.dist(a, b) / 0.15)))
            return all(inside(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n))

        cands, samples = [], []
        area = sum((q[2] - q[0]) * (q[3] - q[1]) for q in rects)
        st = max(step, math.sqrt(area / 400))                # a hall of a huge drawing: coarser grids, same choice
        sg = max(0.35, math.sqrt(area / 250))
        for q in rects:
            nx, ny = int((q[2] - q[0]) / st), int((q[3] - q[1]) / st)
            for i in range(nx + 1):
                for j in range(ny + 1):
                    x, y = q[0] + i * st, q[1] + j * st
                    if in_rects(x, y, rects, -clear + 0.05) and not blocked(x, y):
                        cands.append((round(x, 3), round(y, 3)))
            sx, sy = max(1, int((q[2] - q[0]) / sg)), max(1, int((q[3] - q[1]) / sg))
            for i in range(sx):
                for j in range(sy):
                    samples.append((q[0] + (i + 0.5) * (q[2] - q[0]) / sx, q[1] + (j + 0.5) * (q[3] - q[1]) / sy, (q[2] - q[0]) * (q[3] - q[1]) / (sx * sy)))
        if not cands or not samples:
            continue
        cands = sorted(set(cands))
        pieces = [(f["x"], f["y"], HERO.get(f["type"], 0.6 if f.get("solid") else 0.0)) for f in plan["furniture"]
                  if f.get("room") == r["id"] and f["type"] not in ("curtain", "curtain_rod", "blind", "fan", "pendant", "drain")]
        pieces = [p for p in pieces if p[2] > 0]
        doors = [c for d in plan["doors"] for c in door_sides(d, 0.6) if in_rects(c[0], c[1], rects, 0.05)]
        total = sum(s[2] for s in samples)
        near = 0.9 if total > 6 else 0.5                     # in a toilet the WC is never far away
        best = None
        for c in cands:
            vis = [(s, math.atan2(s[1] - c[1], s[0] - c[0]), math.dist(c, s[:2])) for s in samples if math.dist(c, s[:2]) > 0.6 and sight(c, s[:2])]
            pv = [(p, math.atan2(p[1] - c[1], p[0] - c[0]), math.dist(c, p[:2])) for p in pieces if math.dist(c, p[:2]) > near and sight(c, p[:2])]
            near_door = min((math.dist(c, d) for d in doors), default=9.0)
            for k in range(yaws):
                a = -math.pi + 2 * math.pi * k / yaws
                inc = lambda ang: abs((ang - a + math.pi) % (2 * math.pi) - math.pi) < HALF_FOV
                seen = sum(s[2] for s, ang, d in vis if inc(ang)) / total
                hero = sum(p[2] for p, ang, d in pv if inc(ang) and d < 7.0)
                depth = max((d for s, ang, d in vis if inc(ang)), default=0.0)
                score = seen * 10 + hero + min(depth, 6.0) * 0.4 - min(near_door, 4.0) * 0.15
                key = (round(score, 6), -c[0], -c[1], -k)
                if best is None or key > best[0]:
                    best = (key, c, a, depth)
        if best and best[3] > 1.2:
            _, c, a, depth = best
            look_d = max(1.0, min(depth, 4.0))
            v["pos"] = [c[0], c[1]]
            v["look"] = [round(c[0] + math.cos(a) * look_d, 3), round(c[1] + math.sin(a) * look_d, 3)]


def rule_failures(plan):
    import check_rules
    return [m for m in check_rules.run(plan, repo=False)]


def prune(plan, log=print, rounds=10):
    """Drop template pieces that break a rule. Pieces read from the drawing stay (the drawing is the owner's design):
    their conflicts go to meta.drawn_conflicts, and they are dropped only when a room cannot be reached at all."""
    dropped = []
    drawn = {f["id"] for f in plan["furniture"] if f.get("from_drawing")}
    conflicts = []
    for _ in range(rounds):
        fails = rule_failures(plan)
        if not fails:
            break
        named = {i for i in map(_ids_in, fails) if i}
        conflicts = [m for m in fails if _ids_in(m) in drawn]
        kill = named - drawn                                  # template pieces named by a rule go first
        if not kill:                                          # then, for paths still blocked, the room's solid pieces
            for m in fails:
                g = re.match(r"path: room (\S+) unreachable", m)
                if g:
                    kill |= _blockers(plan, g.group(1))
                if m.startswith("path: entrance blocked"):
                    er = room_at(plan, *plan["meta"]["entry"])
                    kill |= _blockers(plan, er["id"]) if er else set()
        if not kill:
            break
        # a lamp or a piece positioned on a dropped one goes with it (bedside -> lamp share the suffix)
        kill |= {f["id"] for f in plan["furniture"] if any(f["id"].startswith(k.rsplit("_", 1)[0] + "_lamp") for k in kill if "_side" in k)}
        kill |= _stacked(plan, kill)
        dropped += sorted(kill)
        plan["furniture"] = [f for f in plan["furniture"] if f["id"] not in kill]
    if dropped:
        log(f"furnish: dropped {len(dropped)} pieces that broke a design rule: {', '.join(dropped[:20])}")
    if drawn:
        conflicts = [m for m in rule_failures(plan) if _ids_in(m) in drawn]
        plan["meta"]["drawn_conflicts"] = conflicts
        plan["meta"]["drawn_dropped"] = sorted(set(dropped) & drawn)
        if conflicts:
            log(f"furnish: {len(conflicts)} drawn pieces kept although a rule flags them: " + "; ".join(conflicts[:6]))
    return dropped


def _stacked(plan, kill):
    """Pieces standing on a dropped one (a lamp on a bedside table): their base sits at its top, their centre over it."""
    by = {f["id"]: f for f in plan["furniture"]}
    out = set()
    for k in kill:
        b = by.get(k)
        if not b:
            continue
        top = b.get("z0", 0) + b["h"]
        for f in plan["furniture"]:
            if f["id"] not in kill and abs(f.get("z0", 0) - top) < 0.12 and abs(f["x"] - b["x"]) < b["w"] / 2 and abs(f["y"] - b["y"]) < b["d"] / 2:
                out.add(f["id"])
    return out


def _blockers(plan, room_id):
    """Solid pieces of a room to drop when it cannot be reached: the template's first, the drawing's only if none."""
    sol = [f for f in plan["furniture"] if f["room"] == room_id and f.get("solid")]
    tpl = {f["id"] for f in sol if not f.get("from_drawing")}
    # the fewest pieces that open the way: one piece (template first, then the drawing's, nearest the room's doors first),
    # else every template piece, else everything
    import check_paths
    doors = [((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2) for d in plan["doors"]]
    near = lambda f: min((math.dist((f["x"], f["y"]), p) for p in doors), default=0.0)
    # the piece in the way may stand in another room on the way there (a pouf by the front door): every solid piece is a
    # candidate, the room's own and template pieces first, then by distance to a door
    alls = [f for f in plan["furniture"] if f.get("solid")]
    order = sorted(alls, key=lambda f: (f.get("from_drawing", False), f["room"] != room_id, near(f)))
    keep = plan["furniture"]
    try:
        def opens(ids):
            plan["furniture"] = [g for g in keep if g["id"] not in ids]
            check_paths.plan = plan
            res, ok = check_paths.check(0.68)
            return ok and res.get(room_id)
        for f in order[:24]:
            if opens({f["id"]}):
                return {f["id"]}
        for i, f in enumerate(order[:8]):                     # two pieces together (a wc and its ledge across a door)
            for g in order[i + 1:8]:
                if opens({f["id"], g["id"]}):
                    return {f["id"], g["id"]}
    finally:
        plan["furniture"] = keep
    if tpl or sol:
        return tpl or {f["id"] for f in sol}
    return {f["id"] for f in order if not f.get("from_drawing") and near(f) < 1.5}   # the template pieces by the doors


def complete(plan, S, preset=None, log=print):
    """Fill the design sections of a geometry-only plan (build_plan.build with GEOMETRY_ONLY) in place."""
    types = getattr(S, "ROOM_TYPES", {})
    for r in plan["rooms"]:
        t = types.get(r["id"]) or infer_type(r["name"])
        r["type"] = t if t in TYPES else "other"
        if r["floor"] not in KNOWN_FLOORS or (r["floor"] == "floor_main" and r["type"] in FLOOR_BY_TYPE):
            r["floor"] = FLOOR_BY_TYPE.get(r["type"], "floor_main")
    plan["meta"]["generic"] = True
    heal_seams(plan, log)
    plan["style"] = style(preset)
    plan["views"] = views(plan)
    plan["meta"]["entry_door"], plan["meta"]["entry"] = entry(plan)
    plan["lights"] = lights(plan, plan["meta"]["slab"])
    plan["furniture"] = []
    import build_plan
    import upper_floor
    upper_floor.build(plan, log)           # a stair inside the house climbs to the roof terrace (docs/upper-floor.md)
    plan["collision"] = collision(plan, build_plan)
    fix_leaves(plan, build_plan, log)
    furniture(plan, log, drawn_furniture(plan, S, log))
    free_views(plan)
    repair_access(plan, build_plan, log)
    free_views(plan)
    compose_views(plan)
    plan["collision"] = collision(plan, build_plan)
    plan["meta"].setdefault("warnings", []).extend(owner_warnings(plan))
    return plan


def repair_access(plan, build_plan, log=print, rounds=8):
    """Last pass, after the furniture: the resident audit (tools/audit_living.py, reachability only) must find every room,
    door and (non-decor) piece usable. While it does not, try the one change that helps most: turn an open door leaf to
    another of leaf_options(), or drop one template piece (a drawn piece goes last). Each candidate is scored by the audit itself
    (rooms unreachable, doors unusable, pieces unusable, then reachable floor), so what is kept is what a person can use."""
    import audit_living as AL
    walls = [w["rect"] for w in plan["walls"] if w["z0"] < BODY[1] and w["z1"] > BODY[0]] + [w["rect"] for w in plan["windows"]]
    rects = [q for r in plan["rooms"] for q in r["rects"]]

    def score(pl):
        _, rep, _ = AL.audit(pl, 0.05, paths=False)
        if rep["summary"] is None:
            return (99, 99, 99, 0.0)
        bad_items = sum(1 for e in rep["errors"] if e["kind"] == "item_unreachable")
        bad_rooms = sum(1 for e in rep["errors"] if e["kind"] == "room_unreachable")
        bad_doors = sum(1 for e in rep["errors"] if e["kind"] in ("door_unusable", "stair_foot"))      # a stair nobody can step onto counts as a door
        area = sum(r["reachable_m2"] for r in rep["rooms"])
        return (bad_rooms, bad_doors, bad_items, -area)

    def leaf_ok(a, b):
        n = max(4, int(math.dist(a, b) / 0.03))
        for k in range(n + 1):
            x, y = a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
            if any(q[0] < x < q[2] and q[1] < y < q[3] for q in walls):
                return False
            if not in_rects(x, y, rects, 0.05) and not any(d["rect"][0] - 0.1 < x < d["rect"][2] + 0.1 and d["rect"][1] - 0.1 < y < d["rect"][3] + 0.1 for d in plan["doors"]):
                return False
        return True

    best = score(plan)
    changes = []
    for _ in range(rounds):
        if best[:3] == (0, 0, 0):
            break
        cands = []
        for d in plan["doors"]:
            if d["state"] == "closed":
                continue
            for a, b in leaf_options(d)[1:]:
                if (a, b) != (d["hinge"], d["leaf_end"]) and leaf_ok(a, b):
                    cands.append(("leaf", d["id"], a, b))
        order = sorted((f for f in plan["furniture"] if f.get("solid")), key=lambda f: (f.get("from_drawing", False), f["type"] not in AL.DECOR))
        for f in order[:30]:
            cands.append(("drop", f["id"], None, None))
        pick = None
        for kind, ident, a, b in cands:
            if kind == "leaf":
                d = next(x for x in plan["doors"] if x["id"] == ident)
                old = (d["hinge"], d["leaf_end"])
                d["hinge"], d["leaf_end"] = a, b
                sc = score(plan)
                d["hinge"], d["leaf_end"] = old
            else:
                keep = plan["furniture"]
                plan["furniture"] = [f for f in keep if f["id"] != ident]
                sc = score(plan)
                plan["furniture"] = keep
            # a drop only when it fixes a room or door; a turned leaf whenever the score improves
            if sc < best and (kind == "leaf" or sc[:2] < best[:2] or sc[2] < best[2]) and (pick is None or sc < pick[0]):
                pick = (sc, kind, ident, a, b)
        if not pick:
            break
        sc, kind, ident, a, b = pick
        if kind == "leaf":
            d = next(x for x in plan["doors"] if x["id"] == ident)
            d["hinge"], d["leaf_end"] = a, b
            changes.append(f"turned the leaf of {ident}")
        else:
            plan["furniture"] = [f for f in plan["furniture"] if f["id"] != ident]
            changes.append(f"dropped {ident}")
        best = sc
    if changes:
        log("access: " + "; ".join(changes))
        plan["meta"]["access_repairs"] = changes
    left = best[:3]
    if left != (0, 0, 0):
        plan["meta"].setdefault("warnings", []).append(
            f"resident audit: {left[0]} rooms, {left[1]} doors and {left[2]} pieces still cannot be used (tools/audit_living.py shows where)")
    return changes


def owner_warnings(plan):
    """What the owner should look at in the trace: rooms no door opens into, no front door, rooms a walker cannot reach."""
    import check_paths
    out = []
    for r in plan["rooms"]:
        if not any(room_at(plan, *p) is r for d in plan["doors"] for p in door_sides(d, 0.5)):
            out.append(f"room {r['id']} ({r['name']}) has no door: add one in the trace or the walker only sees it from outside")
    walls = [w for w in plan["walls"] if w["z0"] < BODY[1] and w["z1"] > BODY[0]]
    for d in plan["doors"]:
        hit = next((w["id"] for p in door_sides(d, 0.15) for w in walls if in_rects(*p, [w["rect"]], -0.01)), None)
        if hit:
            out.append(f"door {d['id']} opens straight onto wall {hit}: a doubled wall in the trace? the door cannot be walked through")
    if plan["meta"].get("entry_door") is None:
        out.append("no door to the outside: the walk starts inside the first room")
    check_paths.plan = plan
    res, ok = check_paths.check(0.68)
    bad = [k for k, v in res.items() if not v]
    if bad or not ok:
        out.append(f"rooms a 0.68 m walker cannot reach from the entry: {', '.join(bad) or 'all (the entry is blocked)'}")
    return out


def _rect_nearest(a, b):
    def axis(a0, a1, b0, b1):
        if a1 < b0:
            return a1, b0
        if b1 < a0:
            return a0, b1
        m = (max(a0, b0) + min(a1, b1)) / 2
        return m, m
    px, qx = axis(a[0], a[2], b[0], b[2])
    py, qy = axis(a[1], a[3], b[1], b[3])
    return (px, py), (qx, qy)


def seam_fillers(walls, doors, gap=0.6):
    """Wall pieces that close the slits between the ends of wall pieces (and windows) narrower than the walker (2 x 0.3 m):
    a wall stopping a few cm short of the wall it meets at a T-junction, two collinear pieces with a crack between them, an
    L-corner whose ends miss each other. The viewer cannot walk through such a slit, but you see the garden through it.
    A gap a door stands in, or one at least `gap` wide (a doorway the trace left without a door), stays open."""
    from shapely.geometry import LineString, box
    from shapely.ops import unary_union
    rs = [r for r in walls if r[2] - r[0] > 1e-6 and r[3] - r[1] > 1e-6]
    U = unary_union([box(*r) for r in rs] + [box(*d) for d in doors if d[2] - d[0] > 1e-6 and d[3] - d[1] > 1e-6])
    dg = [box(*d) for d in doors]
    horiz = lambda r: (r[2] - r[0]) >= (r[3] - r[1])

    def on_end(r, p):
        return (abs(p[0] - r[0]) < 1e-6 or abs(p[0] - r[2]) < 1e-6) if horiz(r) else (abs(p[1] - r[1]) < 1e-6 or abs(p[1] - r[3]) < 1e-6)

    out = []
    for i, a in enumerate(rs):
        for b in rs[i + 1:]:
            p, q = _rect_nearest(a, b)
            d = math.dist(p, q)
            if d < 1e-4 or d >= gap:
                continue
            v = (q[0] - p[0], q[1] - p[1])
            along = lambda r: abs(v[0] if horiz(r) else v[1]) >= 0.7 * d
            if not ((on_end(a, p) and along(a)) or (on_end(b, q) and along(b))):
                continue
            line = LineString([p, q])
            if line.difference(U).length < 0.5 * d or any(line.distance(g) < 0.02 for g in dg):
                continue
            xs, ys = [p[0], q[0]], [p[1], q[1]]
            for r in (a, b):
                if horiz(r):
                    ys += [r[1], r[3]]
                else:
                    xs += [r[0], r[2]]
            f = [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]
            if any(box(*f).intersects(g) and box(*f).intersection(g).area > 1e-6 for g in dg):
                continue
            out.append(f)
    return out


def heal_seams(plan, log=print):
    """Add seam_fillers() as walls (full height), so the shell and the collision both close the slit."""
    pieces = [w["rect"] for w in plan["walls"] if w["z0"] < BODY[1] and w["z1"] > BODY[0]] + [w["rect"] for w in plan["windows"]]
    fill = seam_fillers(pieces, [d["rect"] for d in plan["doors"]])
    z1 = max([w["z1"] for w in plan["walls"]] + [plan["meta"]["slab"]])
    for k, r in enumerate(fill):
        plan["walls"].append({"id": f"seam{k}", "rect": [round(v, 3) for v in r], "z0": 0.0, "z1": z1})
    if fill:
        log(f"walls: closed {len(fill)} slits under 0.6 m between wall ends (T-junctions, corners, cracks)")
    plan["meta"]["seams_closed"] = len(fill)
    return fill


def leaf_options(d):
    """Where an open leaf can stand: hinged at either jamb, on either side, at 90 degrees to the wall or folded back
    against it (180 degrees). The drawn one first."""
    x0, y0, x1, y1 = d["rect"]
    horiz = (x1 - x0) >= (y1 - y0)
    w = (x1 - x0) if horiz else (y1 - y0)
    out = [(list(d["hinge"]), list(d["leaf_end"]))]
    for side in (-1, 1):
        for end in (0, 1):
            if horiz:
                hx, face = (x0, x1)[end], (y0, y1)[side > 0]
                away = -1 if end == 0 else 1
                out.append(([hx, face + side * 0.02], [hx, face + side * (0.02 + w)]))
                out.append(([hx, face + side * 0.03], [hx + away * w, face + side * 0.03]))
            else:
                hy, face = (y0, y1)[end], (x0, x1)[side > 0]
                away = -1 if end == 0 else 1
                out.append(([face + side * 0.02, hy], [face + side * (0.02 + w), hy]))
                out.append(([face + side * 0.03, hy], [face + side * 0.03, hy + away * w]))
    return [([round(v, 3) for v in a], [round(v, 3) for v in b]) for a, b in out]


def fix_leaves(plan, build_plan, log=print):
    """An open door leaf drawn where it shuts a room off (a front door swinging across a small hall, a leaf through a
    wall) is turned to another of leaf_options(): the first that lets more rooms be reached at 0.68 m and does not cross a
    wall. Furniture is not placed yet, so this is the walls and leaves alone."""
    import check_paths
    walls = [w["rect"] for w in plan["walls"] if w["z0"] < BODY[1] and w["z1"] > BODY[0]] + [w["rect"] for w in plan["windows"]]

    rects = [q for r in plan["rooms"] for q in r["rects"]]

    def exterior(d):
        x0, y0, x1, y1 = d["rect"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ux, uy, half = (1, 0, (x1 - x0) / 2) if x1 - x0 < y1 - y0 else (0, 1, (y1 - y0) / 2)
        far = half + 0.3
        return not (in_rects(cx + ux * far, cy + uy * far, rects) and in_rects(cx - ux * far, cy - uy * far, rects))

    def through_wall(a, b, outside_ok=False):
        """The leaf would cross a wall or window, or stand outside every room (out of the house; an outer door may)."""
        n = max(4, int(math.dist(a, b) / 0.02))
        for k in range(1, n + 1):
            t = k / n
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            if any(q[0] + 0.005 < x < q[2] - 0.005 and q[1] + 0.005 < y < q[3] - 0.005 for q in walls):
                return True
            if t >= 0.2 and not outside_ok and not in_rects(x, y, rects, 0.06):
                return True
        return False

    from shapely.geometry import LineString

    def crossings():
        """Straight walks through each open door (0.6 m each side of its middle) that another door's leaf cuts."""
        out = []
        for d in plan["doors"]:
            if d["state"] == "closed":
                continue
            a, b = door_sides(d, 0.6)
            out.append((d["id"], LineString([a, b])))
        return out

    def score():
        plan["collision"] = collision(plan, build_plan)
        check_paths.plan = plan
        res, ok = check_paths.check(0.68)
        bad = (0 if ok else 1000) + sum(not v for v in res.values())
        leaves = [(e["id"], LineString([e["hinge"], e["leaf_end"]])) for e in plan["doors"] if e["state"] != "closed"]
        bad += sum(any(i != j and w.intersects(l) for j, l in leaves) for i, w in crossings())   # a leaf across another door
        return (bad, -round(check_paths.check.reach_m2, 2)) if bad else (0, 0)   # more floor reached breaks a tie

    best = score()
    turned = []
    for _ in range(3):
        if best[0] == 0:
            break
        before = best
        for d in plan["doors"]:
            if d["state"] == "closed":
                continue
            here = (list(d["hinge"]), list(d["leaf_end"]))
            for a, b in leaf_options(d)[1:]:
                if through_wall(a, b, exterior(d)):
                    continue
                d["hinge"], d["leaf_end"] = a, b
                s = score()
                if s < best:
                    best, here = s, (a, b)
                    turned.append(d["id"])
                    break
            d["hinge"], d["leaf_end"] = here
            if best[0] == 0:
                break
        if best == before:
            best = turn_pair(plan, best, score, lambda d, o: through_wall(*o, exterior(d)), turned)
            if best == before:
                break
    plan["collision"] = collision(plan, build_plan)
    if turned:
        log(f"doors: turned the open leaf of {', '.join(sorted(set(turned)))} so it does not shut a room off")
    return turned


def turn_pair(plan, best, score, through_wall, turned):
    """Two leaves that together close a small hall (a front door and a side door both swinging in) and that neither
    alone can open: try both turned at once, for leaves less than 0.9 m apart. Returns the new best score."""
    from shapely.geometry import LineString
    open_ = [d for d in plan["doors"] if d["state"] != "closed"]
    seg = {d["id"]: LineString([d["hinge"], d["leaf_end"]]) for d in open_}
    for i, d in enumerate(open_):
        for e in open_[i + 1:]:
            if seg[d["id"]].distance(seg[e["id"]]) > 0.9:
                continue
            here_d, here_e = (d["hinge"], d["leaf_end"]), (e["hinge"], e["leaf_end"])
            od = [o for o in leaf_options(d)[1:] if not through_wall(d, o)]
            oe = [o for o in leaf_options(e)[1:] if not through_wall(e, o)]
            for a in od:
                for b in oe:
                    (d["hinge"], d["leaf_end"]), (e["hinge"], e["leaf_end"]) = a, b
                    s = score()
                    if s < best:
                        turned += [d["id"], e["id"]]
                        return s
            (d["hinge"], d["leaf_end"]), (e["hinge"], e["leaf_end"]) = here_d, here_e
    return best


BODY = (0.3, 1.75)      # a wall felt by the walker: its top above 0.3 m and its bottom below eye height + 0.15 m


def collision(plan, build_plan):
    """What stops the walker in a SaaS house (docs/collision-contract.md): every wall piece the shell shows in the body
    band (blender/shell_generic.py builds a wall from the floor up unless it starts above 0.3 m), every window (its sill wall
    and glass, also where the trace split the wall round it), closed doors and open leaves, columns and every stair flight.
    build_plan.collision (house 1) keeps its own rule (z0 <= 1.0, z1 >= 0.5, no windows) so data/plan.json is unchanged."""
    segs = []
    for w in plan["walls"]:
        if w["z0"] < BODY[1] and w["z1"] > BODY[0]:
            segs += build_plan.rect_segments(w["rect"])
    for w in plan["windows"]:
        segs += build_plan.rect_segments(w["rect"])
    for d in plan["doors"]:
        if d["state"] == "closed":
            segs += build_plan.rect_segments(d["rect"])
        else:
            segs.append(d["hinge"] + d["leaf_end"])
    climbs = {st["id"] for st in plan.get("stairs", []) if st.get("climb")}
    for st in plan.get("stairs", []):
        if st["id"] in climbs or st["id"].removesuffix("_landing") in climbs:     # a stair people can climb is not an obstacle: its box
            if st.get("climb"):                                                    # is closed on three sides and at the well
                segs += list(st["climb"]["sides"]) + list(st["climb"]["far"]) + list(st["climb"]["foot_block"])
            continue
        for run in st["runs"]:
            segs += build_plan.rect_segments(run["rect"])
    for q in plan.get("columns", []):
        segs += build_plan.rect_segments(q)
    out, seen = [], set()
    for s in segs:
        s = [round(v, 3) for v in s]
        k = tuple(s)
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return {"segments": out}
