"""plan_src.json: the trace as JSON (schemas/plan_src.schema.json), an alternative to tools/plan_src.py.

The JSON holds exactly what plan_src.py holds, in the same image pixels (x right, y down), with named fields instead of
tuples. `namespace(doc)` turns a document back into an object with plan_src.py's attribute names and tuple shapes, so
build_plan.py runs unchanged on it. `from_module(plan_src)` is the reverse (tools/plan_src_to_json.py).

The click-to-trace editor (apps/web /admin/trace/<houseId>) exports only what it traces: scale, origin, walls, headers,
windows, doors, rooms. `merge(trace, base)` fills the sections it lacks (stairs, verandah, basement, site, slabs) from a
full document such as data/plan_src.json, after moving the trace into the base document's pixel frame through metres
(both origins are the outer NW corner of the house), so design_src.py's pixel-authored lights and views still line up.
"""
import json
import pathlib
import re
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schemas/plan_src.schema.json"
FORMAT = "plan_src/1"
TRACE_KEYS = ("walls", "headers", "windows", "doors", "rooms")
DEFAULTS = {"slab": 3.0, "slab_t": 0.15, "door_head": 2.1, "ground_z": -0.6, "riser": 0.175}

L = list

# optional "type" of a room (schemas/plan_src.schema.json); room_type() infers it from the name when missing
ROOM_TYPES = ("bedroom", "living", "kitchen", "dining", "toilet", "pooja", "wash", "lobby", "verandah", "other")
_TYPE_WORDS = (("bed", "bedroom"), ("living", "living"), ("hall", "living"), ("lounge", "living"), ("kitchen", "kitchen"),
               ("dining", "dining"), ("toilet", "toilet"), ("bath", "toilet"), ("wc", "toilet"), ("pooja", "pooja"),
               ("puja", "pooja"), ("wash", "wash"), ("utility", "wash"), ("lobby", "lobby"), ("passage", "lobby"),
               ("corridor", "lobby"), ("verandah", "verandah"), ("veranda", "verandah"), ("balcony", "verandah"),
               ("porch", "verandah"))


def room_type(room):
    """The room's "type", or one inferred from its name by keyword (case-insensitive), else "other"."""
    if room.get("type") in ROOM_TYPES:
        return room["type"]
    name = str(room.get("name", "")).lower()
    return next((t for w, t in _TYPE_WORDS if w in name), "other")


# ------------------------------------------------------------------------------------------------ module -> JSON
def from_module(S, image="plan/floor-plan.png", basement_image="plan/basement-plan.png"):
    doc = {
        "$schema": "../schemas/plan_src.schema.json",
        "format": FORMAT,
        "image": image,
        "px_per_m": S.PX_PER_M,
        "origin": L(S.ORIGIN),
        "slab": S.SLAB, "slab_t": S.SLAB_T, "door_head": S.DOOR_HEAD, "ground_z": S.GROUND_Z, "riser": S.RISER,
        "walls": [], "headers": [], "windows": [], "doors": [], "rooms": [],
    }
    for w in S.WALLS:
        e = {"id": w[0], "rect": L(w[1:5])}
        if len(w) > 5:
            e["z0"], e["z1"] = w[5], w[6]
        doc["walls"].append(e)
    doc["headers"] = [{"id": h[0], "rect": L(h[1:5]), "z0": h[5], "z1": h[6]} for h in S.HEADERS]
    doc["windows"] = [{"id": w[0], "tag": w[1], "rect": L(w[2:6]), "sill": w[6], "head": w[7]} for w in S.WINDOWS]
    doc["doors"] = [{"id": d[0], "tag": d[1], "rect": L(d[2:6]), "head": d[6], "state": d[7], "hinge": L(d[8]), "leaf_end": L(d[9])}
                    for d in S.DOORS]
    doc["rooms"] = [{"id": r[0], "name": r[1], "written_size": r[2], "rects": [L(q) for q in r[3]], "ceiling": r[4],
                     "floor": r[5], "label": L(r[6])} for r in S.ROOMS]
    doc["floor_slabs"] = [L(q) for q in S.FLOOR_SLABS]
    doc["roof_slabs"] = [L(q) for q in S.ROOF_SLABS]
    doc["columns"] = [L(q) for q in S.COLUMNS]
    st = S.STAIR
    doc["stair"] = {
        "id": st["id"], "width_px": L(st["width_px"]),
        "runs": [{"id": r["id"], "rect": L(r["rect"]), "from": r["from"], "h0": r["h0"], "h1": r["h1"], "treads": r["treads"]} for r in st["runs"]],
        "entry": [L(p) for p in st["entry"]], "well": L(st["well"]), "headroom_block_from_y": st["headroom_block_from_y"],
        "shaft": {"z1": st["shaft"]["z1"], "rect": L(st["shaft"]["rect"])},
    }
    v = S.VERANDAH
    doc["verandah"] = {"columns": [L(c) for c in v["columns"]], "parapets": [{"rect": L(p[:4]), "h": p[4]} for p in v["parapets"]],
                       "steps": {"rect": L(v["steps"]["rect"]), "treads": v["steps"]["treads"]}}
    doc["ext_stair"] = {"rect": L(S.EXT_STAIR["rect"]), "from": S.EXT_STAIR["from"], "h1": S.EXT_STAIR["h1"]}
    doc["basement"] = {
        "image": basement_image, "px_per_m": S.B_PX_PER_M, "origin": L(S.B_ORIGIN), "floor_z": S.B_FLOOR_Z, "road_z": S.B_ROAD_Z,
        "wall": S.B_WALL, "riser": S.B_RISER,
        "walls": [{"id": w[0], "rect": L(w[1:5])} for w in S.B_WALLS],
        "opening": L(S.B_OPENING), "opening_head": S.B_OPENING_HEAD, "ramp": L(S.B_RAMP), "road": dict(S.B_ROAD),
        "tank": {"outer": L(S.B_TANK_OUTER), "inner": L(S.B_TANK_INNER), "depth": S.B_TANK_DEPTH},
        "columns": [L(c) for c in S.B_COLUMNS],
        "stair": {"runs": [{"id": r["id"], "rect": L(r["rect"]), "from": r["from"], "treads": r["treads"], "n0": r["n0"]} for r in S.B_STAIR["runs"]],
                  "platform": L(S.B_STAIR["platform"]), "risers": S.B_STAIR["risers"]},
        "car": L(S.B_CAR),
        "rooms": [{"id": r[0], "name": r[1], "rects": [L(q) for q in r[2]]} for r in S.B_ROOMS],
    }
    doc["site"] = json.loads(json.dumps(S.SITE))
    return doc


# ------------------------------------------------------------------------------------------------ JSON -> module-like
def namespace(doc):
    """An object with plan_src.py's names and shapes. Sections the document leaves out become None / empty."""
    T = tuple
    g = lambda k: doc.get(k, DEFAULTS.get(k))
    S = SimpleNamespace()
    S.PX_PER_M = doc["px_per_m"]
    S.PX_PER_FT = S.PX_PER_M * 0.3048
    S.ORIGIN = T(doc["origin"])
    S.SLAB, S.SLAB_T, S.DOOR_HEAD, S.GROUND_Z, S.RISER = g("slab"), g("slab_t"), g("door_head"), g("ground_z"), g("riser")
    S.WALLS = [T([w["id"], *w["rect"]] + ([w["z0"], w["z1"]] if "z0" in w else [])) for w in doc["walls"]]
    S.HEADERS = [(h["id"], *h["rect"], h["z0"], h["z1"]) for h in doc.get("headers", [])]
    S.WINDOWS = [(w["id"], w["tag"], *w["rect"], w["sill"], w["head"]) for w in doc["windows"]]
    S.DOORS = [(d["id"], d["tag"], *d["rect"], d["head"], d["state"], T(d["hinge"]), T(d["leaf_end"])) for d in doc["doors"]]
    S.ROOMS = [(r["id"], r["name"], r.get("written_size", ""), [T(q) for q in r["rects"]], r["ceiling"], r["floor"], T(r["label"]))
               for r in doc["rooms"]]
    S.ROOM_TYPES = {r["id"]: r["type"] for r in doc["rooms"] if r.get("type")}   # optional (SaaS intake); else inferred
    # a trace without slabs (editor export): one slab over the walls and every room (a verandah may lie outside the walls)
    box = _bbox(doc["walls"] + [{"rect": q} for r in doc["rooms"] for q in r["rects"]])
    S.FLOOR_SLABS = [T(q) for q in doc["floor_slabs"]] if "floor_slabs" in doc else [box]
    S.ROOF_SLABS = [T(q) for q in doc["roof_slabs"]] if "roof_slabs" in doc else [_grow(box, 0.14 * S.PX_PER_M)]
    S.COLUMNS = [T(q) for q in doc.get("columns", [])]
    st = doc.get("stair")
    S.STAIR = None if not st else {
        "id": st["id"], "width_px": T(st["width_px"]),
        "runs": [{"id": r["id"], "rect": T(r["rect"]), "from": r["from"], "h0": r["h0"], "h1": r["h1"], "treads": r["treads"]} for r in st["runs"]],
        "entry": T(T(p) for p in st["entry"]), "well": T(st["well"]), "headroom_block_from_y": st["headroom_block_from_y"],
        "shaft": {"z1": st["shaft"]["z1"], "rect": T(st["shaft"]["rect"])},
    }
    v = doc.get("verandah")
    S.VERANDAH = None if not v else {
        "columns": [T(c) for c in v["columns"]], "parapets": [(*p["rect"], p["h"]) for p in v["parapets"]],
        "steps": {"rect": T(v["steps"]["rect"]), "treads": v["steps"]["treads"]},
    }
    e = doc.get("ext_stair")
    S.EXT_STAIR = None if not e else {"rect": T(e["rect"]), "from": e["from"], "h1": e["h1"]}
    b = doc.get("basement")
    S.HAS_BASEMENT = bool(b)
    if b:
        S.B_PX_PER_M, S.B_ORIGIN = b["px_per_m"], T(b["origin"])
        S.B_FLOOR_Z, S.B_ROAD_Z, S.B_WALL, S.B_RISER = b["floor_z"], b["road_z"], b["wall"], b["riser"]
        S.B_WALLS = [(w["id"], *w["rect"]) for w in b["walls"]]
        S.B_OPENING, S.B_OPENING_HEAD, S.B_RAMP, S.B_ROAD = T(b["opening"]), b["opening_head"], T(b["ramp"]), dict(b["road"])
        S.B_TANK_OUTER, S.B_TANK_INNER, S.B_TANK_DEPTH = T(b["tank"]["outer"]), T(b["tank"]["inner"]), b["tank"]["depth"]
        S.B_COLUMNS = [T(c) for c in b["columns"]]
        S.B_STAIR = {"runs": [{"id": r["id"], "rect": T(r["rect"]), "from": r["from"], "treads": r["treads"], "n0": r["n0"]} for r in b["stair"]["runs"]],
                     "platform": T(b["stair"]["platform"]), "risers": b["stair"]["risers"]}
        S.B_CAR = T(b["car"])
        S.B_ROOMS = [(r["id"], r["name"], [T(q) for q in r["rects"]]) for r in b["rooms"]]
    S.SITE = json.loads(json.dumps(doc["site"])) if doc.get("site") else None
    S.IMAGE = doc.get("image")
    # what auto_trace read from the drawing beyond walls/openings/rooms (optional; plan_src.py has none of it)
    S.DET_STAIRS = json.loads(json.dumps(doc.get("stairs", [])))
    S.DET_FURNITURE = json.loads(json.dumps(doc.get("furniture", [])))
    S.PROJECTIONS = json.loads(json.dumps(doc.get("projections", [])))
    S.NORTH = json.loads(json.dumps(doc["north"])) if doc.get("north") else None
    return S


def _bbox(walls):
    rs = [w["rect"] for w in walls]
    return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))


def _grow(r, d):
    return (r[0] - d, r[1] - d, r[2] + d, r[3] + d)


# ------------------------------------------------------------------------------------------------ merge
def to_frame(doc, px_per_m, origin):
    """Copy of the traced sections of doc, moved into another pixel frame through metres."""
    k = px_per_m / doc["px_per_m"]
    ox, oy = doc["origin"]
    fx = lambda x: round(origin[0] + (x - ox) * k, 4)
    fy = lambda y: round(origin[1] + (y - oy) * k, 4)
    rect = lambda r: [fx(r[0]), fy(r[1]), fx(r[2]), fy(r[3])]
    pt = lambda p: [fx(p[0]), fy(p[1])]
    out = {}
    for key in TRACE_KEYS:
        if key not in doc:
            continue
        items = []
        for it in doc[key]:
            it = dict(it)
            if key == "rooms":
                it["rects"] = [rect(q) for q in it["rects"]]
                it["label"] = pt(it["label"])
            else:
                it["rect"] = rect(it["rect"])
            if key == "doors":
                it["hinge"], it["leaf_end"] = pt(it["hinge"]), pt(it["leaf_end"])
            items.append(it)
        out[key] = items
    return out


def merge(trace, base):
    """The base document with the trace's walls, headers, windows, doors and rooms (in the base pixel frame)."""
    doc = json.loads(json.dumps(base))
    doc.update(to_frame(trace, base["px_per_m"], base["origin"]))
    for k in ("slab", "slab_t", "door_head", "ground_z"):
        if k in trace:
            doc[k] = trace[k]
    doc["merged_from"] = {"trace_px_per_m": trace["px_per_m"], "trace_origin": trace["origin"], "trace_image": trace.get("image")}
    return doc


# ------------------------------------------------------------------------------------------------ validation
def validate(doc, schema=None):
    """Problems with doc against schemas/plan_src.schema.json (the subset of JSON Schema it uses), plus unique ids."""
    schema = schema or json.loads(SCHEMA.read_text())
    errs = []
    _check(doc, schema, schema, "$", errs)
    for key in TRACE_KEYS:
        ids = [it.get("id") for it in doc.get(key, []) if isinstance(it, dict)]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            errs.append(f"$.{key}: duplicate ids {dup}")
        for i, it in enumerate(doc.get(key, [])):
            rects = it.get("rects", []) if key == "rooms" else [it.get("rect")]
            for r in rects:
                if isinstance(r, list) and len(r) == 4 and all(isinstance(v, (int, float)) for v in r) and (r[0] > r[2] or r[1] > r[3]):
                    errs.append(f"$.{key}[{i}]: rect must be [x0, y0, x1, y1] with x0 <= x1 and y0 <= y1")
    return errs


def _check(v, s, root, path, errs):
    if "$ref" in s:
        s = root["$defs"][s["$ref"].split("/")[-1]]
    if "anyOf" in s:
        sub = [[] for _ in s["anyOf"]]
        for i, alt in enumerate(s["anyOf"]):
            _check(v, alt, root, path, sub[i])
        if all(sub):
            errs.append(f"{path}: matches no allowed form ({sub[0][0]})")
        return
    t = s.get("type")
    types = t if isinstance(t, list) else [t] if t else []
    ok = {"object": lambda x: isinstance(x, dict), "array": lambda x: isinstance(x, list), "string": lambda x: isinstance(x, str),
          "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf"),
          "integer": lambda x: isinstance(x, int) and not isinstance(x, bool), "null": lambda x: x is None,
          "boolean": lambda x: isinstance(x, bool)}
    if types and not any(ok[k](v) for k in types):
        errs.append(f"{path}: expected {'/'.join(types)}")
        return
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: must be one of {s['enum']}")
    if "const" in s and v != s["const"]:
        errs.append(f"{path}: must be {s['const']!r}")
    if isinstance(v, str):
        if "maxLength" in s and len(v) > s["maxLength"]:
            errs.append(f"{path}: longer than {s['maxLength']}")
        if "pattern" in s and not re.search(s["pattern"], v):
            errs.append(f"{path}: does not match {s['pattern']}")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in s and v < s["minimum"]:
            errs.append(f"{path}: below {s['minimum']}")
        if "maximum" in s and v > s["maximum"]:
            errs.append(f"{path}: above {s['maximum']}")
        if "exclusiveMinimum" in s and v <= s["exclusiveMinimum"]:
            errs.append(f"{path}: must be above {s['exclusiveMinimum']}")
    if isinstance(v, list):
        if "minItems" in s and len(v) < s["minItems"]:
            errs.append(f"{path}: fewer than {s['minItems']} items")
        if "maxItems" in s and len(v) > s["maxItems"]:
            errs.append(f"{path}: more than {s['maxItems']} items")
        if "items" in s:
            for i, x in enumerate(v):
                _check(x, s["items"], root, f"{path}[{i}]", errs)
    if isinstance(v, dict):
        for k in s.get("required", []):
            if k not in v:
                errs.append(f"{path}: missing {k}")
        props = s.get("properties", {})
        for k, x in v.items():
            if k in props:
                _check(x, props[k], root, f"{path}.{k}", errs)
            elif s.get("additionalProperties") is False:
                errs.append(f"{path}: unknown key {k}")


LINE_WALL = 0.08      # m: a wall (window, door) traced as a single line is given this thickness


def sanity(doc):
    """Geometry problems the schema cannot see, in metres. Returns (errors, warnings); fixes single-line walls, doors and
    windows in place (thickened to LINE_WALL about their line). Errors: nothing to build, a wall or door of no length, a
    room of no area, two rooms on top of each other, a house under 2.5 m or over 200 m across (px_per_m is wrong)."""
    errs, warns = [], []
    ppm = doc["px_per_m"]
    m = lambda v: v / ppm
    if doc.get("walls"):
        xs = [v for w in doc["walls"] for v in (w["rect"][0], w["rect"][2])]
        ys = [v for w in doc["walls"] for v in (w["rect"][1], w["rect"][3])]
        span = max(m(max(xs) - min(xs)), m(max(ys) - min(ys)))
        if span < 2.5 or span > 200:
            return [f"the house is {span:.1f} m across at {ppm:g} px/m: check the scale (px_per_m)"], []   # the rest would follow
        elif span < 4 or span > 60:
            warns.append(f"the house is {span:.1f} m across at {ppm:g} px/m: check the scale (px_per_m) is right")
    if not doc.get("walls"):
        errs.append("no walls: trace the walls before building")
    if not doc.get("rooms"):
        errs.append("no rooms: mark at least one room before building")
    thin = []
    for key in ("walls", "doors", "windows", "headers"):
        for it in doc.get(key, []):
            r = it["rect"]
            w, h = m(r[2] - r[0]), m(r[3] - r[1])
            if max(w, h) < 0.05:
                if key in ("walls", "doors", "windows"):
                    errs.append(f"{key[:-1]} {it['id']} has no length ({max(w, h) * 100:.1f} cm)")
                continue
            if min(w, h) < 0.02:              # drawn as a line: give it a body the walker and the shell can use
                half = LINE_WALL * ppm / 2
                if w < h:
                    cx = (r[0] + r[2]) / 2
                    it["rect"] = [cx - half, r[1], cx + half, r[3]]
                else:
                    cy = (r[1] + r[3]) / 2
                    it["rect"] = [r[0], cy - half, r[2], cy + half]
                thin.append(it["id"])
            if key == "doors" and max(w, h) < 0.5:
                warns.append(f"door {it['id']} is only {max(w, h):.2f} m wide: a 0.6 m walker cannot pass it")
    if thin:
        warns.append(f"{len(thin)} pieces traced as single lines were given {LINE_WALL} m thickness: {', '.join(thin[:12])}")
    rooms = doc.get("rooms", [])
    for r in rooms:
        if sum(m(q[2] - q[0]) * m(q[3] - q[1]) for q in r["rects"]) < 0.25:
            errs.append(f"room {r['id']} has no area (under 0.25 m2)")
    for i, a in enumerate(rooms):
        for b in rooms[i + 1:]:
            over = sum(max(0, min(p[2], q[2]) - max(p[0], q[0])) * max(0, min(p[3], q[3]) - max(p[1], q[1]))
                       for p in a["rects"] for q in b["rects"]) / ppm / ppm
            small = min(sum((q[2] - q[0]) * (q[3] - q[1]) for q in r["rects"]) for r in (a, b)) / ppm / ppm
            if over > 0.5 and over > 0.3 * small:
                errs.append(f"rooms {a['id']} and {b['id']} overlap by {over:.1f} m2: one floor area belongs to one room")
    return errs, warns


def load(path, base=None):
    """Read and validate a plan_src.json; with base (a path), merge the trace into that full document.
    load.warnings: what sanity() found worth telling the owner (the build goes on)."""
    doc = json.loads(pathlib.Path(path).read_text())
    errs = validate(doc)
    if errs:
        raise ValueError(f"{path}: " + "; ".join(errs[:8]))
    errs, load.warnings = sanity(doc)
    if errs:
        raise ValueError(f"{path}: " + "; ".join(errs[:8]))
    if base:
        b = json.loads(pathlib.Path(base).read_text())
        errs = validate(b)
        if errs:
            raise ValueError(f"{base}: " + "; ".join(errs[:8]))
        doc = merge(doc, b)
    return doc


load.warnings = []
