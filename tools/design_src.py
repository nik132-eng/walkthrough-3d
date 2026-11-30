"""Interior design: one style for the whole house, furniture footprints and lights.

Furniture is authored on the plan image in pixels (same frame as plan_src.py) as
axis-aligned footprints: F(id, room, type, x0, y0, x1, y1, h, face=..., z0=..., solid=...).
`face` is the direction the piece looks at (n/e/s/w). Heights are metres.
"""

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

_items = []


def F(id, room, type, x0, y0, x1, y1, h, face="s", z0=0.0, solid=None, **kw):
    if solid is None:
        solid = (z0 < 1.7) and (z0 + h > 0.3)
    _items.append(dict(id=id, room=room, type=type, px=(x0, y0, x1, y1), h=h, face=face, z0=z0, solid=solid, **kw))


# ------------------------------------------------------------------ living
F("liv_rug", "living", "rug", 770, 505, 1005, 715, 0.012, pattern="border")
F("liv_tv_panel", "living", "slat_panel", 818, 380, 960, 386, 2.55, face="s", z0=0.0, solid=False)
F("liv_tv_unit", "living", "tv_unit", 818, 386, 960, 424, 0.42, face="s")
F("liv_tv", "living", "tv", 833, 387, 945, 392, 0.68, face="s", z0=0.78, solid=False)
F("liv_sofa", "living", "sofa", 787, 688, 990, 771, 0.8, face="n", seats=3)
F("liv_loveseat", "living", "sofa", 993, 556, 1071, 684, 0.8, face="w", seats=2)
F("liv_coffee", "living", "coffee_table", 838, 580, 940, 634, 0.4)
F("liv_side", "living", "side_table", 1012, 706, 1054, 748, 0.5)
F("liv_floor_lamp", "living", "floor_lamp", 1018, 712, 1048, 742, 1.55, z0=0.5, solid=False)
F("liv_console", "living", "console", 666, 275, 698, 372, 0.8, face="e")
F("liv_mirror", "living", "wall_art", 665, 290, 668, 357, 0.9, face="e", z0=1.05, solid=False, kind="mirror")
F("liv_plant", "living", "plant", 668, 384, 704, 420, 1.5)
F("liv_fan", "living", "fan", 830, 545, 950, 665, 0.5, z0=2.5, solid=False)
F("liv_rod", "living", "curtain_rod", 1071, 512, 1075, 706, 0.03, face="w", z0=2.56, solid=False)
F("liv_plant2", "living", "plant", 770, 236, 806, 272, 1.25)
F("liv_curtain_a", "living", "curtain", 1070, 520, 1077, 549, 2.5, face="w", z0=0.05, solid=False)
F("liv_curtain_b", "living", "curtain", 1070, 669, 1077, 698, 2.5, face="w", z0=0.05, solid=False)
F("liv_art", "living", "wall_art", 915, 776, 1005, 779, 0.6, face="n", z0=1.3, solid=False, kind="abstract")
F("liv_pouf", "living", "pouf", 946, 640, 982, 676, 0.4)

# ------------------------------------------------------------------ pooja
F("pj_mandir", "pooja", "mandir", 1034, 244, 1077, 354, 2.1, face="w")
F("pj_mat", "pooja", "rug", 895, 264, 1005, 334, 0.012, pattern="pooja")
F("pj_lamp_a", "pooja", "samai", 1040, 230, 1054, 243, 1.0)
F("pj_lamp_b", "pooja", "samai", 1040, 355, 1054, 368, 1.0)
F("pj_bell", "pooja", "bell", 1008, 292, 1022, 306, 0.5, z0=1.95, solid=False)

# ------------------------------------------------------------------ lobby + basin alcove
# vanity kept 0.66 x 0.40 m and clear of the common-toilet jamb: wider/deeper cut the viewer grid route through D3 (round 3)
F("lb_vanity", "lobby", "vanity", 470, 560, 531, 596, 0.85, face="s")
F("lb_mirror", "lobby", "wall_art", 473, 559, 528, 562, 0.8, face="s", z0=1.1, solid=False, kind="mirror_lit")
F("lb_runner", "lobby", "rug", 566, 600, 622, 760, 0.012, pattern="runner")
F("lb_art", "lobby", "wall_art", 544, 590, 547, 660, 0.6, face="e", z0=1.2, solid=False, kind="abstract")

# ------------------------------------------------------------------ bedroom
F("bd_rug", "bedroom", "rug", 300, 275, 480, 498, 0.012, pattern="plain")
F("bd_bed", "bedroom", "bed", 216, 309, 404, 464, 0.95, face="e", headboard_w=2.9)
F("bd_side_a", "bedroom", "bedside", 216, 262, 258, 304, 0.5, face="e")
F("bd_side_b", "bedroom", "bedside", 216, 469, 258, 511, 0.5, face="e")
F("bd_lamp_a", "bedroom", "table_lamp", 225, 271, 249, 295, 0.42, z0=0.5, solid=False)
F("bd_lamp_b", "bedroom", "table_lamp", 225, 478, 249, 502, 0.42, z0=0.5, solid=False)
F("bd_wardrobe", "bedroom", "wardrobe", 587, 231, 641, 415, 2.3, face="w")
F("bd_art_n", "bedroom", "wall_art", 300, 230, 383, 233, 0.6, face="s", z0=1.2, solid=False, kind="abstract")
F("bd_fan", "bedroom", "fan", 370, 325, 490, 445, 0.32, z0=2.38, solid=False)
F("bd_ac", "bedroom", "ac", 380, 230, 463, 236, 0.28, face="s", z0=2.25, solid=False)
F("bd_rod", "bedroom", "curtain_rod", 482, 232, 592, 236, 0.03, face="s", z0=2.56, solid=False)
F("bd_curtain_a", "bedroom", "curtain", 488, 230, 511, 237, 2.5, face="s", z0=0.05, solid=False)
F("bd_curtain_b", "bedroom", "curtain", 579, 230, 586, 237, 2.5, face="s", z0=0.05, solid=False)
F("bd_blind", "bedroom", "blind", 215, 288, 219, 480, 0.45, face="e", z0=1.72, solid=False)
F("bd_plant", "bedroom", "plant", 548, 236, 580, 268, 1.1)

# ------------------------------------------------------------------ master bedroom
F("mb_rug", "mbed", "rug", 300, 905, 490, 1145, 0.012, pattern="plain")
F("mb_bed", "mbed", "bed", 216, 943, 404, 1109, 0.95, face="e", headboard_w=1.86, tall=True)
F("mb_side_a", "mbed", "bedside", 216, 896, 258, 938, 0.5, face="e")
F("mb_side_b", "mbed", "bedside", 216, 1114, 258, 1156, 0.5, face="e")
F("mb_lamp_a", "mbed", "table_lamp", 225, 905, 249, 929, 0.42, z0=0.5, solid=False)
F("mb_lamp_b", "mbed", "table_lamp", 225, 1123, 249, 1147, 0.42, z0=0.5, solid=False)
F("mb_bench", "mbed", "bench", 410, 968, 446, 1084, 0.45, face="e")
F("mb_wardrobe", "mbed", "wardrobe", 608, 978, 662, 1176, 2.3, face="w")
F("mb_dresser", "mbed", "dresser", 455, 802, 550, 844, 0.78, face="s")
F("mb_dresser_mirror", "mbed", "wall_art", 470, 801, 535, 804, 0.8, face="s", z0=0.95, solid=False, kind="mirror")
F("mb_armchair", "mbed", "armchair", 456, 1068, 530, 1142, 0.8, face="n")
F("mb_fan", "mbed", "fan", 380, 970, 500, 1090, 0.32, z0=2.38, solid=False)
F("mb_ac", "mbed", "ac", 300, 1170, 383, 1176, 0.28, face="n", z0=2.25, solid=False)
F("mb_floor_lamp", "mbed", "floor_lamp", 536, 1108, 566, 1138, 1.55, solid=False)
F("mb_curtain_a", "mbed", "curtain", 322, 1169, 349, 1176, 2.5, face="n", z0=0.05, solid=False)
F("mb_rod", "mbed", "curtain_rod", 316, 1170, 562, 1174, 0.03, face="n", z0=2.56, solid=False)
F("mb_curtain_b", "mbed", "curtain", 529, 1169, 556, 1176, 2.5, face="n", z0=0.05, solid=False)
F("mb_blind", "mbed", "blind", 215, 864, 219, 944, 0.45, face="e", z0=1.72, solid=False)
F("mb_art", "mbed", "wall_art", 215, 985, 218, 1067, 0.55, face="e", z0=1.35, solid=False, kind="abstract")

# ------------------------------------------------------------------ toilets
F("ct_pan", "ctoilet", "squat_pan", 235, 583, 283, 639, 0.2, face="e", solid=True)
F("ct_tap", "ctoilet", "shower_set", 360, 549, 384, 556, 1.2, face="s", z0=0.5, solid=False)
F("ct_bucket", "ctoilet", "bucket", 402, 553, 426, 577, 0.28)
# single 0.10 m pan platform to the plan's 0.93 m line, built as strips framing the pan so its bowl can sink
for i, r in enumerate(((214, 549, 235, 667), (283, 549, 303, 667), (235, 549, 283, 583), (235, 639, 283, 667))):
    F(f"ct_kerb{i}", "ctoilet", "kerb", *r, 0.10, solid=False)
F("ct_drain", "ctoilet", "drain", 364, 600, 376, 612, 0.004, solid=False)
F("ct_rail", "ctoilet", "towel_rail", 306, 664, 346, 668, 0.05, face="n", z0=1.3, solid=False)   # south wall, away from the shower
F("t_wc", "toilet", "wc", 237, 745, 273, 808, 0.8, face="n")
F("t_ledge", "toilet", "kerb", 214, 808, 298, 819, 0.9)            # tiled ledge behind the WC, as drawn
F("t_basin", "toilet", "vanity", 300, 776, 362, 818, 0.85, face="n")
F("t_mirror", "toilet", "wall_art", 304, 816, 358, 819, 0.7, face="n", z0=1.1, solid=False, kind="mirror_lit")
F("t_shower", "toilet", "shower_set", 314, 679, 338, 686, 1.5, face="s", z0=0.6, solid=False)
F("t_drain", "toilet", "drain", 320, 712, 332, 724, 0.004, solid=False)
F("t_paper", "toilet", "paper_holder", 215, 742, 219, 756, 0.12, face="e", z0=0.62, solid=False)
F("t_rail", "toilet", "towel_rail", 436, 684, 439, 725, 0.05, face="w", z0=1.2, solid=False)

# ------------------------------------------------------------------ kitchen / dining
# North run: fridge (doors face the room) then the corner, which joins the east run as one continuous counter. The plan
# draws an L counter and no fridge, so the fridge is a design choice (chunk 1 of docs/phase2-plan.md). Keep the fridge
# at px x >= 955: the 0.5 m between the pier face (px 909) and the fridge is part of the walk-in route from the living
# room (a fridge against the pier closed it in the viewer's grid). A timber side panel and a loft make it read as built in.
F("kt_fridge", "kitchen", "fridge", 955, 802, 1021, 862, 1.85, face="s")
F("kt_loft", "kitchen", "wall_cabinet", 955, 802, 1021, 860, 0.3, face="s", z0=1.9, solid=False)   # top level with the wall cabinets (2.2 m)
F("kt_fridge_side", "kitchen", "panel", 951, 802, 955, 862, 2.2, solid=False)
F("kt_base_e", "kitchen", "base_cabinet", 1021, 802, 1077, 1086, 0.9, face="w", hob=(908, 954), sink=(1014, 1066))
F("kt_wall_n", "kitchen", "wall_cabinet", 1043, 802, 1077, 866, 0.75, face="w", z0=1.45, solid=False)   # over the corner, clear of W4 (y 868-1048)
F("kt_hood", "kitchen", "hood", 1022, 904, 1074, 958, 0.9, z0=1.8, solid=False)
F("kt_wall_e", "kitchen", "wall_cabinet", 1043, 1050, 1077, 1086, 0.75, face="w", z0=1.45, solid=False)
F("dn_table", "kitchen", "dining_table", 760, 862, 836, 990, 0.75)
for i, cy in enumerate((884, 926, 968)):
    if cy != 968:
        F(f"dn_chair_w{i}", "kitchen", "chair", 722, cy - 21, 766, cy + 21, 0.82, face="e")
    if cy != 884:   # north-east chair removed: it narrowed the walk from the living room to 0.9 m
        F(f"dn_chair_e{i}", "kitchen", "chair", 830, cy - 21, 874, cy + 21, 0.82, face="w")
F("dn_pendant_a", "kitchen", "pendant", 808, 885, 830, 907, 0.3, z0=1.55, solid=False)
F("dn_pendant_b", "kitchen", "pendant", 808, 945, 830, 967, 0.3, z0=1.55, solid=False)
F("kt_plant", "kitchen", "plant", 936, 1104, 968, 1136, 0.0, solid=False, skip=True)

# ------------------------------------------------------------------ verandah
F("vr_swing", "verandah", "swing", 1160, 578, 1214, 690, 2.95, face="e")
F("vr_table", "verandah", "side_table", 1170, 528, 1206, 564, 0.45)
F("vr_planter_a", "verandah", "plant", 1284, 632, 1318, 666, 1.3)
F("vr_planter_b", "verandah", "plant", 1106, 364, 1134, 392, 0.9, skip=True)
F("vr_planter_c", "verandah", "plant", 1284, 536, 1314, 566, 1.0)
F("vr_mat", "verandah", "rug", 1104, 404, 1150, 470, 0.012, pattern="mat")
F("vr_lantern", "verandah", "wall_light", 1099, 500, 1104, 512, 0.25, face="e", z0=1.8, solid=False)

# ------------------------------------------------------------------ wash area
F("ws_machine", "wash", "washing_machine", 672, 1204, 732, 1264, 0.85, face="e")
F("ws_sink", "wash", "wash_platform", 750, 1277, 890, 1309, 0.8, face="n")
# drying rack removed in round 3: it stood beside door D2 and its board read as stray clutter
F("ws_line", "wash", "clothes_rack", 760, 1199, 1000, 1245, 0.02, z0=2.1, solid=False)
F("ws_drain", "wash", "drain", 900, 1240, 912, 1252, 0.004, solid=False)
F("ws_bucket", "wash", "bucket", 700, 1275, 728, 1303, 0.32)


def furniture(mx, my, px_per_m):
    out = []
    for it in _items:
        if it.get("skip"):
            continue
        x0, y0, x1, y1 = it["px"]
        e = {k: v for k, v in it.items() if k not in ("px", "skip")}
        e["x"] = round((mx(x0) + mx(x1)) / 2, 3)
        e["y"] = round((my(y0) + my(y1)) / 2, 3)
        e["w"] = round(mx(x1) - mx(x0), 3)
        e["d"] = round(my(y1) - my(y0), 3)
        for k in ("hob", "sink"):
            if k in e:
                e[k] = [my(e[k][0]), my(e[k][1])]
        out.append(e)
    return out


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
for _y in (2.4, 3.3, 4.2):                                                  # recessed lights under the upper-room chajja (exterior)
    L("terrace", "down", round(193 + 10.3 * 92.169, 1), round(208 + _y * 92.169, 1), 5.40, 8, "ambient")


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
