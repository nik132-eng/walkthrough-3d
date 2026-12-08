"""Self-check for furnish.py. usage: test_furnish.py
1. data/plan.json holds what design_src's templates and overrides give today (else: rebuild with build_plan.py).
2. Every room of the house passes check_rules.
3. Overrides patch, skip and refuse unknown ids; pieces positioned from a patched one follow it.
4. The templates do not care which way a wall faces: the house turned by quarter turns gets the turned layout.
5. A bedroom of another shape, with its door in each wall in turn, comes out inside the room and clear of the swing."""
import copy
import json
import pathlib
import re
import sys
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_rules as cr
import design_src as D
import furnish as F

plan = json.loads((ROOT / "data/plan.json").read_text())

# 1 and 2
assert D.furniture(plan) == plan["furniture"], "data/plan.json is stale: run tools/build_plan.py"
assert not F.failing_rooms(plan), F.failing_rooms(plan)

# 3
by = {f["id"]: f for f in F.furnish(plan, D.ROOMS, {})}
moved = {f["id"]: f for f in F.furnish(plan, D.ROOMS, {"dn_table": {"x": by["dn_table"]["x"] + 0.1}})}
assert abs(moved["dn_table"]["x"] - by["dn_table"]["x"] - 0.1) < 1e-9
chairs = [i for i in by if i.startswith("dn_chair") and i in moved]
assert chairs and all(abs(moved[i]["x"] - by[i]["x"] - 0.1) < 1e-9 for i in chairs), "chairs follow the table"
assert "liv_sofa" not in {f["id"] for f in F.furnish(plan, D.ROOMS, {"liv_sofa": {"skip": True}})}
patched = {f["id"]: f for f in F.furnish(plan, D.ROOMS, {"bd_bed": {"rect": (0.3, 1.0, 2.3, 2.7)}})}
assert (patched["bd_bed"]["x"], patched["bd_bed"]["w"]) == (1.3, 2.0), patched["bd_bed"]
assert patched["bd_side_a"]["y"] < patched["bd_bed"]["y"] - 0.85, "bedsides follow the bed"
try:
    F.furnish(plan, D.ROOMS, {"no_such_piece": {"x": 1.0}})
    raise AssertionError("an override for an unknown id was accepted")
except ValueError as e:
    assert "no_such_piece" in str(e), e

# 4: rotate the whole plan by a quarter turn, (x, y) -> (-y, x); a vector pointing north then points east
TURN = {"n": "e", "e": "s", "s": "w", "w": "n"}


def pt(p):
    return [-p[1], p[0]]


def rc(r):
    a, b = pt(r[:2]), pt(r[2:])
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]


def turn(p):
    p = copy.deepcopy(p)
    for w in p["walls"] + p["windows"]:
        w["rect"] = rc(w["rect"])
    for d in p["doors"]:
        d["rect"], d["hinge"], d["leaf_end"] = rc(d["rect"]), pt(d["hinge"]), pt(d["leaf_end"])
    for r in p["rooms"]:
        r["rects"] = [rc(q) for q in r["rects"]]
    p["columns"] = [rc(c) for c in p["columns"]]
    p["verandah"]["columns"] = [rc(c) for c in p["verandah"]["columns"]]
    for q in p["verandah"]["parapets"]:
        q["rect"] = rc(q["rect"])
    return p


def groups(items):
    """Pieces by id without its a/b/c, n/e/s/w or digit suffix (those labels swap places when a plan is turned);
    each group as sorted centres and sorted sizes."""
    g = defaultdict(lambda: ([], []))
    for f in items:
        k = re.sub(r"(_[abcnesw]|\d)$", "", f["id"])
        g[k][0].append((round(f["x"], 2), round(f["y"], 2)))
        g[k][1].append((round(f["w"], 2), round(f["d"], 2)))
    return {k: (sorted(c), sorted(s)) for k, (c, s) in g.items()}


def close(a, b, tol=0.011):
    return len(a) == len(b) and all(abs(x - y) <= tol for p, q in zip(a, b) for x, y in zip(p, q))


no_kitchen = {k: v for k, v in D.ROOMS.items() if k != "kitchen"}       # its stair headroom line is a y value, which does not turn
p, ref, basin = dict(plan, stairs=[]), F.furnish(dict(plan, stairs=[]), no_kitchen, {}), "n"
for k in range(3):
    p, basin = turn(p), TURN[basin]
    prog = dict(no_kitchen, lobby=[("lobby", "lb", dict(basin=basin))])
    got = F.furnish(p, prog, {})
    ref = [dict(f, x=round(-f["y"], 3), y=f["x"], w=f["d"], d=f["w"], face=TURN[f["face"]]) for f in ref]
    g, r = groups(got), groups(ref)
    assert set(g) == set(r), (set(g) ^ set(r))
    bad = [key for key in r if not (close(g[key][0], r[key][0]) and close(g[key][1], r[key][1]))]
    assert not bad, f"turn {k + 1}: not the turned layout: {bad}"
    gi, ri = {f["id"]: f for f in got}, {f["id"]: f for f in ref}
    for i in ("bd_bed", "mb_bed", "liv_sofa", "liv_tv_unit", "bd_wardrobe", "mb_wardrobe", "pj_mandir", "t_wc", "ws_machine"):
        assert gi[i]["face"] == ri[i]["face"], (k + 1, i, gi[i]["face"], ri[i]["face"])

# 5: a 4.0 x 3.5 m bedroom, door in the south wall at the east end, a window in the north wall; turned so the door is in each wall
mini = {
    "rooms": [{"id": "r", "rects": [[0, 0, 4.0, 3.5]], "ceiling": 2.7}],
    "walls": [{"id": "w", "rect": r, "z0": 0.0, "z1": 3.0} for r in ([-0.2, -0.2, 4.2, 0], [-0.2, 3.5, 4.2, 3.7], [-0.2, -0.2, 0, 3.7], [4.0, -0.2, 4.2, 3.7])],
    "doors": [{"id": "d", "rect": [2.9, 3.5, 3.9, 3.7], "width": 1.0, "hinge": [3.87, 3.48], "leaf_end": [3.78, 2.44], "state": "open"}],
    "windows": [{"id": "v", "rect": [1.4, -0.2, 2.6, 0], "sill": 0.9, "head": 2.1}],
    "columns": [], "stairs": [], "verandah": {"columns": [], "parapets": []},
}
for k in range(4):
    items = [F.Item(f) for f in F.furnish(mini, {"r": [("bedroom", "b", dict(bed="queen", extras=("plant",)))]}, {})]
    ids = [f["id"] for f in items]
    assert len(ids) == len(set(ids)) and {"b_bed", "b_wardrobe", "b_side_a", "b_side_b", "b_fan"} <= set(ids), ids
    bed = next(f for f in items if f["id"] == "b_bed")
    door = mini["doors"][0]
    for f in items:
        if cr.solid(f):
            assert cr.inside(cr.rect(f), [mini["rooms"][0]["rects"][0]]), (k, f["id"])
            assert not cr.swing_hits(door, cr.rect(f)), (k, f["id"], "in the door's swing")
    hx, hy = F.centre(door["rect"])
    assert (bed["x"] - hx) ** 2 + (bed["y"] - hy) ** 2 > 4.0, "the bed is far from the door"
    mini = turn(mini)

# 6 (regression, auto-traced toilets): a 2.44 x 1.41 m toilet whose 1.54 m door swing covers the whole side wall used to
# end in TypeError (no room for the towel rail: R.run -> None), and a toilet without a door in AttributeError
# ('NoneType' object has no attribute 'name'). Now: furnished without the rail; no door -> ValueError naming the door.
wet = {
    "rooms": [{"id": "t", "rects": [[0, 0, 2.44, 1.41]], "ceiling": 2.7}],
    "walls": [{"id": "w", "rect": r, "z0": 0.0, "z1": 3.0} for r in ([-0.24, -0.24, 2.68, 0], [-0.24, 1.41, 0.9, 1.65], [-0.24, -0.24, 0, 1.65], [2.44, -0.24, 2.68, 1.65])],
    "doors": [{"id": "d", "rect": [0.9, 1.41, 2.44, 1.65], "width": 1.54, "hinge": [2.44, 1.41], "leaf_end": [2.44, -0.13], "state": "open"}],
    "windows": [], "columns": [], "stairs": [], "verandah": {"columns": [], "parapets": []},
}
for k in range(4):
    for pan, core in (("wc", {"t_wc", "t_basin", "t_shower"}), ("squat", {"t_pan", "t_tap", "t_bucket"})):
        items = F.furnish(wet, {"t": [("toilet", "t", dict(pan=pan))]}, {})
        ids = {f["id"] for f in items}
        assert core <= ids and "t_rail" not in ids, (k, pan, sorted(ids))
        for f in map(F.Item, items):
            if cr.solid(f):
                assert cr.inside(cr.rect(f), [wet["rooms"][0]["rects"][0]]), (k, pan, f["id"])
        try:
            F.furnish(dict(wet, doors=[]), {"t": [("toilet", "t", dict(pan=pan))]}, {})
            raise AssertionError("a toilet without a door was furnished")
        except ValueError as e:
            assert "no door" in str(e), e
    for name in ("wash", "verandah"):
        try:
            F.furnish(dict(wet, doors=[]), {"t": [(name, "t")]}, {})
            raise AssertionError(f"a {name} without a door was furnished")
        except ValueError as e:
            assert "no door" in str(e), e
    wet = turn(wet)

# M5: the viewer's fallback list of movable types equals furnish.MOVABLE, and every item carries the flag
js = (ROOT / "viewer/src/layout_rules.js").read_text()
jl = set(re.findall(r"'([a-z_]+)'", re.search(r"MOVABLE_TYPES = \[([^\]]*)\]", js).group(1)))
assert jl == F.MOVABLE, (jl ^ F.MOVABLE)
bl = (ROOT / "blender/furniture.py").read_text()        # the Blender export's copy (bpy is not needed to read it)
assert set(re.findall(r'"([a-z_]+)"', re.search(r"MOVABLE = \{([^}]*)\}", bl).group(1))) == F.MOVABLE
plan = json.loads((ROOT / "data/plan.json").read_text())
assert all(isinstance(f.get("movable"), bool) for f in plan["furniture"])
assert all(f["movable"] == F.movable(f["type"], f["z0"]) for f in plan["furniture"])
print("test_furnish: ALL PASS")
