"""Interior design: one style for the whole house, which furniture template runs in which room, the exceptions to the
templates, and the lights.

Furniture comes from tools/furnish.py, which places each room's pieces from its polygon, doors and windows. Everything
here is about this house: ROOMS (the template per room) and OVERRIDES (patches by item id, applied as a piece is
created so pieces placed relative to it follow). Heights are metres.
"""

import furnish

STYLE = {
    "name": "Warm Modern",
    "palette": {
        "warm_white": "#F1EADF",   # walls, ceilings
        "greige": "#B8AA98",       # upholstery, secondary walls
        "charcoal": "#38373A",     # contrast: frames, TV wall, fixtures
        "accent_terracotta": "#B9603A",
    },
    "woods": {"oak": "#C49A63", "walnut": "#6A4A33"},
    "metal": {"brushed_brass": "#B58E55"},
    "variants": [
        {"id": "warm", "name": "Warm Modern", "floor": "tile_beige", "wall": "#F1EADF", "accent": "#B9603A", "fabric": "#B8AA98", "wood": "#C49A63"},
        {"id": "cool", "name": "Cool Minimal", "floor": "tile_grey", "wall": "#ECEEEF", "accent": "#4F6D7A", "fabric": "#8E99A3", "wood": "#D8C3A0"},
        {"id": "earthy", "name": "Earthy Wood", "floor": "wood_oak", "wall": "#EFE3D0", "accent": "#5E7153", "fabric": "#A9896B", "wood": "#8A5A3A"},
    ],
}


# ------------------------------------------------------------------ furniture
# room id -> [(template, id prefix[, options])]. Templates: bedroom, living, kitchen, dining, toilet, pooja, wash, lobby,
# verandah. A template's options: bedroom(bed="queen"|"king", extras=plant|bench|dresser|armchair), toilet(pan="squat"|"wc").
ROOMS = {
    "living": [("living", "liv")],
    "pooja": [("pooja", "pj")],
    "lobby": [("lobby", "lb", dict(basin="n"))],
    "bedroom": [("bedroom", "bd", dict(bed="queen", extras=("plant",)))],
    "mbed": [("bedroom", "mb", dict(bed="king", extras=("bench", "dresser", "armchair")))],
    "ctoilet": [("toilet", "ct", dict(pan="squat"))],
    "toilet": [("toilet", "t", dict(pan="wc"))],
    "kitchen": [("kitchen", "kt"), ("dining", "dn")],
    "verandah": [("verandah", "vr")],
    "wash": [("wash", "ws")],
}

# Exceptions, by item id: fields to replace (x, y, w, d are the footprint's centre and extents), or skip=True.
OVERRIDES = {
    # the alcove's console and second plant overlap the open leaf of D2 a little (waived in data/rule_waivers.json)
    "liv_console": dict(x=5.306, y=1.253, w=0.347, d=1.052),
    "liv_plant2": dict(x=6.455, y=0.499, w=0.391, d=0.39),
    # lobby: runner and art as authored; both end 0.217 m short of the south end of their wall, the template centres them
    "lb_runner": dict(x=4.351, y=5.121, w=0.608, d=1.736),
    "lb_art": dict(x=3.825, y=4.524, w=0.033, d=0.759),
    # master bedroom AC as authored; the template centres it on the fan (x 2.66)
    "mb_ac": dict(x=1.611),
    # dining set as authored: the table's north edge lines up with the fridge's south edge (y 7.096)
    "dn_table": dict(x=6.564, y=7.79, w=0.824, d=1.388),
    "dn_chair_e0": dict(skip=True),                       # a north-east chair narrowed the walk from the living room to 0.9 m
    "dn_pendant_a": dict(x=6.792),                        # hang at the kitchen's two 'lamp' lights (x 6.79), not on the table's axis
    "dn_pendant_b": dict(x=6.792),
}


def furniture(plan):
    return furnish.furnish(plan, ROOMS, OVERRIDES)


# ------------------------------------------------------------------ lights
# (room, kind, x, y, z, watts-ish strength, warm?)  three layers per room:
#   ambient = recessed downlights, task = lamps/strips at work spots, accent = wall wash / glow
_L = []


def L(room, kind, x, y, z, power, layer, **kw):
    _L.append(dict(room=room, kind=kind, px=(x, y), z=z, power=power, layer=layer, **kw))


def grid(room, xs, ys, z, power):
    for x in xs:
        for y in ys:
            L(room, "down", x, y, z, power, "ambient")


grid("living", (760, 870, 980), (470, 600, 730), 2.98, 26)
grid("living", (740,), (300,), 2.98, 22)
L("living", "strip", 889, 392, 2.5, 30, "accent", size=(1.5, 0.04))       # wash down the slat wall
L("living", "lamp", 1033, 727, 1.92, 22, "task")                          # floor lamp
grid("pooja", (900, 1000), (300,), 2.68, 14)
L("pooja", "strip", 1040, 299, 1.9, 11, "accent", size=(0.04, 0.9))       # backlit mandir panel
L("pooja", "lamp", 1047, 236, 1.06, 4, "task")
L("pooja", "lamp", 1047, 362, 1.06, 4, "task")
grid("lobby", (596,), (600, 720), 2.68, 16)
L("lobby", "strip", 500, 566, 2.0, 12, "task", size=(0.55, 0.04))          # mirror light
grid("bedroom", (330, 500), (300, 470), 2.68, 18)
L("bedroom", "lamp", 237, 283, 0.86, 9, "task")
L("bedroom", "lamp", 237, 490, 0.86, 9, "task")
L("bedroom", "strip", 221, 386, 0.845, 5, "accent", size=(0.03, 1.9))     # glow above headboard
grid("mbed", (330, 510), (900, 1090), 2.68, 18)
L("mbed", "lamp", 237, 917, 0.86, 9, "task")
L("mbed", "lamp", 237, 1135, 0.86, 9, "task")
L("mbed", "lamp", 483, 1123, 1.45, 18, "task")
L("mbed", "strip", 222, 1026, 1.38, 12, "accent", size=(0.04, 1.7))
grid("ctoilet", (260, 370), (608,), 2.68, 16)
grid("toilet", (270, 380), (725,), 2.68, 15)
L("toilet", "strip", 331, 812, 1.85, 10, "task", size=(0.5, 0.04))
grid("kitchen", (880, 990), (900, 1010, 1120), 2.68, 20)
L("kitchen", "strip", 1060, 834, 1.43, 12, "task", size=(0.04, 0.6))      # under-cabinet light over the corner
L("kitchen", "strip", 1060, 1068, 1.43, 8, "task", size=(0.04, 0.35))
L("kitchen", "lamp", 819, 896, 1.6, 14, "accent")                         # dining pendants
L("kitchen", "lamp", 819, 956, 1.6, 14, "accent")
L("kitchen", "strip", 1048, 931, 1.79, 8, "task", size=(0.3, 0.3))
L("kitchen", "down", 733, 1128, 5.5, 30, "ambient")                       # stair shaft
grid("verandah", (1160, 1260), (440, 620), 2.98, 16)
L("verandah", "lamp", 1108, 506, 1.85, 8, "accent")
L("wash", "lamp", 870, 1204, 2.3, 26, "ambient")


def lights(mx, my):
    out = []
    for l in _L:
        e = {k: v for k, v in l.items() if k != "px"}
        e["x"], e["y"] = mx(l["px"][0]), my(l["px"][1])
        out.append(e)
    return out


# ------------------------------------------------------------------ jump points
# room id -> (stand px x, y, look-at px x, y): where "jump to room" puts you in the viewer
VIEWS = {
    "living": (700, 740, 930, 480),
    "pooja": (845, 318, 1060, 300),
    "lobby": (610, 740, 500, 575),
    "bedroom": (560, 500, 290, 370),
    "ctoilet": (410, 630, 250, 590),
    "toilet": (405, 715, 262, 800),
    "mbed": (600, 880, 300, 1040),
    "kitchen": (890, 880, 1010, 1010),
    "verandah": (1250, 430, 1130, 640),
    "wash": (990, 1235, 760, 1240),
}


def views(mx, my):
    return {k: {"pos": [mx(v[0]), my(v[1])], "look": [mx(v[2]), my(v[3])]} for k, v in VIEWS.items()}


# =====================================================================================================
# BASEMENT (chunk 3 of docs/phase2-plan.md). Authored in pixels of plan/basement-plan.png (plan_src.B_*).
# Furniture goes to plan["basement"]["furniture"], NOT plan["furniture"], so the ground-floor collision
# and path checks never see it. Lights join the common list, converted to the ground-floor pixel frame
# (metres are shared between the two drawings, decision D3).
# =====================================================================================================
import plan_src as _S  # noqa: E402

_B = []


def Fb(id, type, x0, y0, x1, y1, h, face="s", z0=0.0, solid=True, **kw):
    """Basement piece; z0 is height above the basement floor."""
    _B.append(dict(id=id, room="basement", type=type, px=(x0, y0, x1, y1), h=h, face=face, z0=z0, solid=solid, **kw))


def furniture_b(bmx, bmy, floor_z):
    out = []
    for it in _B:
        x0, y0, x1, y1 = it["px"]
        e = {k: v for k, v in it.items() if k != "px"}
        e["x"], e["y"] = round((bmx(x0) + bmx(x1)) / 2, 3), round((bmy(y0) + bmy(y1)) / 2, 3)
        e["w"], e["d"] = round(bmx(x1) - bmx(x0), 3), round(bmy(y1) - bmy(y0), 3)
        e["z0"] = round(floor_z + it["z0"], 3)
        out.append(e)
    return out


def _b2g(x, y):
    """basement-drawing pixel -> ground-floor pixel (same metres)."""
    k = _S.PX_PER_M / _S.B_PX_PER_M
    return (_S.ORIGIN[0] + (x - _S.B_ORIGIN[0]) * k, _S.ORIGIN[1] + (y - _S.B_ORIGIN[1]) * k)


def Lb(kind, x, y, z, power, layer, **kw):
    gx, gy = _b2g(x, y)
    L("basement", kind, round(gx, 1), round(gy, 1), z, power, layer, **kw)


def _stair_floor_z(xpx):
    """Finished stair level at a point of the 11-tread east flight (basement px x)."""
    j = min(10, max(0, int((xpx - 417) // ((625 - 417) / 11))))
    return _S.B_FLOOR_Z + (5 + j) * _S.B_RISER


_FZ = _S.B_FLOOR_Z
_TOP = -0.15 - 0.02                  # fittings hang 2 cm below the slab soffit
Fb("b_car", "car", 808, 891, 956, 1173, 1.45, face="s")
Fb("b_bay", "bay_lines", 790, 880, 975, 1190, 0.004, solid=False)
Fb("b_tank_cover", "tank_cover", 734, 469, 1019, 813, 0.006, solid=False)    # flush: cars drive over it
Fb("b_manhole", "manhole", 851, 612, 894, 655, 0.012, solid=False)
Fb("b_db", "dist_board", 353, 690, 360, 745, 0.75, face="e", z0=1.25, solid=False)

# batten tubes over the hall, a pair of downlights on the stair and the platform
for _x in (440, 620):
    for _y in (520, 760, 1000, 1190):
        Lb("strip", _x, _y, _TOP, 16, "task", size=(1.2, 0.08))
for _x in (790, 975):
    for _y in (960, 1130):
        Lb("strip", _x, _y, _TOP, 16, "task", size=(1.2, 0.08))
for _y in (560, 740):
    Lb("strip", 880, _y, _TOP, 16, "task", size=(1.2, 0.08))
Lb("down", 385, 404, _TOP, 10, "ambient")                       # corner landing
Lb("down", 385, 470, _TOP, 10, "ambient")                       # foot of the stair, inside the hall
for _x in (500, 580):
    Lb("down", _x, 404, _stair_floor_z(_x) + 2.0 - 0.03, 10, "ambient")   # under the sloped soffit
Lb("down", 705, 404, 2.97, 12, "ambient")                       # platform in front of D2
Lb("down", 900, 360, -0.35, 12, "ambient")                      # ramp, just inside the opening lintel
