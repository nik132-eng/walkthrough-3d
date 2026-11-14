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
F("liv_tv", "living", "tv", 836, 387, 942, 392, 0.66, face="s", z0=1.0, solid=False)
F("liv_sofa", "living", "sofa", 787, 688, 990, 771, 0.8, face="n", seats=3)
F("liv_loveseat", "living", "sofa", 993, 556, 1071, 684, 0.8, face="w", seats=2)
F("liv_coffee", "living", "coffee_table", 838, 580, 940, 634, 0.4)
F("liv_side", "living", "side_table", 1012, 706, 1054, 748, 0.5)
F("liv_floor_lamp", "living", "floor_lamp", 1018, 712, 1048, 742, 1.55, z0=0.5, solid=False)
F("liv_console", "living", "console", 666, 275, 698, 372, 0.8, face="e")
F("liv_mirror", "living", "wall_art", 665, 290, 668, 357, 0.9, face="e", z0=1.05, solid=False, kind="mirror")
F("liv_plant", "living", "plant", 672, 500, 710, 538, 1.5)
F("liv_plant2", "living", "plant", 770, 236, 806, 272, 1.25)
F("liv_curtain_a", "living", "curtain", 1070, 520, 1077, 549, 2.5, face="w", z0=0.05, solid=False)
F("liv_curtain_b", "living", "curtain", 1070, 669, 1077, 698, 2.5, face="w", z0=0.05, solid=False)
F("liv_art", "living", "wall_art", 930, 776, 1040, 779, 0.7, face="n", z0=1.25, solid=False, kind="abstract")
F("liv_pouf", "living", "pouf", 800, 590, 838, 628, 0.4)

# ------------------------------------------------------------------ pooja
F("pj_mandir", "pooja", "mandir", 1034, 248, 1077, 350, 2.1, face="w")
F("pj_mat", "pooja", "rug", 930, 262, 985, 338, 0.012, pattern="pooja")
F("pj_lamp_a", "pooja", "samai", 1012, 244, 1030, 262, 0.75)
F("pj_lamp_b", "pooja", "samai", 1012, 336, 1030, 354, 0.75)
F("pj_bell", "pooja", "bell", 990, 292, 1004, 306, 0.5, z0=1.9, solid=False)
F("pj_shelf", "pooja", "wall_shelf", 860, 364, 930, 369, 0.04, face="n", z0=1.2, solid=False)

# ------------------------------------------------------------------ lobby + basin alcove
F("lb_vanity", "lobby", "vanity", 453, 560, 531, 603, 0.85, face="s")
F("lb_mirror", "lobby", "wall_art", 462, 559, 522, 562, 0.8, face="s", z0=1.1, solid=False, kind="mirror_lit")
F("lb_runner", "lobby", "rug", 556, 590, 632, 760, 0.012, pattern="runner")
F("lb_art", "lobby", "wall_art", 544, 590, 547, 660, 0.6, face="e", z0=1.2, solid=False, kind="abstract")

# ------------------------------------------------------------------ bedroom
F("bd_rug", "bedroom", "rug", 300, 275, 480, 498, 0.012, pattern="plain")
F("bd_bed", "bedroom", "bed", 216, 309, 404, 464, 0.95, face="e", headboard_w=2.9)
F("bd_side_a", "bedroom", "bedside", 216, 262, 258, 304, 0.5, face="e")
F("bd_side_b", "bedroom", "bedside", 216, 469, 258, 511, 0.5, face="e")
F("bd_lamp_a", "bedroom", "table_lamp", 225, 271, 249, 295, 0.42, z0=0.5, solid=False)
F("bd_lamp_b", "bedroom", "table_lamp", 225, 478, 249, 502, 0.42, z0=0.5, solid=False)
F("bd_wardrobe", "bedroom", "wardrobe", 587, 231, 641, 415, 2.3, face="w")
F("bd_desk", "bedroom", "desk", 372, 492, 486, 537, 0.75, face="n")
F("bd_chair", "bedroom", "chair", 408, 452, 450, 494, 0.82, face="s")
F("bd_art", "bedroom", "wall_art", 392, 534, 468, 537, 0.5, face="n", z0=1.25, solid=False, kind="abstract")
F("bd_curtain_a", "bedroom", "curtain", 488, 230, 511, 237, 2.5, face="s", z0=0.05, solid=False)
F("bd_curtain_b", "bedroom", "curtain", 579, 230, 586, 237, 2.5, face="s", z0=0.05, solid=False)
F("bd_blind", "bedroom", "blind", 215, 288, 219, 480, 0.45, face="e", z0=1.72, solid=False)
F("bd_plant", "bedroom", "plant", 548, 236, 580, 268, 1.1)

# ------------------------------------------------------------------ master bedroom
F("mb_rug", "mbed", "rug", 300, 905, 490, 1145, 0.012, pattern="plain")
F("mb_bed", "mbed", "bed", 216, 943, 404, 1109, 0.95, face="e", headboard_w=3.0, tall=True)
F("mb_side_a", "mbed", "bedside", 216, 896, 258, 938, 0.5, face="e")
F("mb_side_b", "mbed", "bedside", 216, 1114, 258, 1156, 0.5, face="e")
F("mb_lamp_a", "mbed", "table_lamp", 225, 905, 249, 929, 0.42, z0=0.5, solid=False)
F("mb_lamp_b", "mbed", "table_lamp", 225, 1123, 249, 1147, 0.42, z0=0.5, solid=False)
F("mb_bench", "mbed", "bench", 410, 968, 446, 1084, 0.45, face="e")
F("mb_wardrobe", "mbed", "wardrobe", 608, 978, 662, 1176, 2.3, face="w")
F("mb_dresser", "mbed", "dresser", 455, 802, 550, 844, 0.78, face="s")
F("mb_dresser_mirror", "mbed", "wall_art", 470, 801, 535, 804, 0.8, face="s", z0=0.95, solid=False, kind="mirror")
F("mb_armchair", "mbed", "armchair", 520, 1096, 594, 1170, 0.8, face="n")
F("mb_floor_lamp", "mbed", "floor_lamp", 468, 1138, 498, 1168, 1.55, solid=False)
F("mb_curtain_a", "mbed", "curtain", 322, 1169, 349, 1176, 2.5, face="n", z0=0.05, solid=False)
F("mb_curtain_b", "mbed", "curtain", 529, 1169, 556, 1176, 2.5, face="n", z0=0.05, solid=False)
F("mb_blind", "mbed", "blind", 215, 864, 219, 944, 0.45, face="e", z0=1.72, solid=False)
F("mb_art", "mbed", "wall_art", 215, 985, 218, 1067, 0.55, face="e", z0=1.35, solid=False, kind="abstract")

# ------------------------------------------------------------------ toilets
F("ct_pan", "ctoilet", "squat_pan", 235, 583, 283, 639, 0.2, face="e", solid=True)
F("ct_tap", "ctoilet", "shower_set", 360, 549, 384, 556, 1.2, face="s", z0=0.5, solid=False)
F("ct_bucket", "ctoilet", "bucket", 330, 560, 358, 588, 0.32)
F("ct_rail", "ctoilet", "towel_rail", 330, 664, 400, 668, 0.05, face="n", z0=1.2, solid=False)
F("t_wc", "toilet", "wc", 240, 752, 282, 818, 0.78, face="n")
F("t_basin", "toilet", "vanity", 300, 776, 362, 818, 0.85, face="n")
F("t_mirror", "toilet", "wall_art", 304, 816, 358, 819, 0.7, face="n", z0=1.1, solid=False, kind="mirror_lit")
F("t_shower", "toilet", "shower_set", 254, 679, 278, 686, 1.5, face="s", z0=0.6, solid=False)
F("t_screen", "toilet", "glass_screen", 318, 679, 322, 742, 2.0, face="w")
F("t_rail", "toilet", "towel_rail", 436, 690, 439, 740, 0.05, face="w", z0=1.2, solid=False)

# ------------------------------------------------------------------ kitchen / dining
F("kt_fridge", "kitchen", "fridge", 1011, 802, 1077, 872, 1.85, face="s")
F("kt_base_n", "kitchen", "base_cabinet", 940, 802, 1011, 859, 0.9, face="s")
F("kt_base_e", "kitchen", "base_cabinet", 1021, 872, 1077, 1086, 0.9, face="w", hob=(908, 954), sink=(996, 1052))
F("kt_wall_n", "kitchen", "wall_cabinet", 940, 802, 1011, 836, 0.75, face="s", z0=1.45, solid=False)
F("kt_wall_e", "kitchen", "wall_cabinet", 1043, 1050, 1077, 1086, 0.75, face="w", z0=1.45, solid=False)
F("dn_table", "kitchen", "dining_table", 742, 862, 818, 990, 0.75)
for i, cy in enumerate((884, 926, 968)):
    F(f"dn_chair_w{i}", "kitchen", "chair", 704, cy - 21, 748, cy + 21, 0.82, face="e")
    F(f"dn_chair_e{i}", "kitchen", "chair", 812, cy - 21, 856, cy + 21, 0.82, face="w")
F("dn_pendant_a", "kitchen", "pendant", 790, 885, 812, 907, 0.3, z0=1.55, solid=False)
F("dn_pendant_b", "kitchen", "pendant", 790, 945, 812, 967, 0.3, z0=1.55, solid=False)
F("kt_plant", "kitchen", "plant", 936, 1104, 968, 1136, 0.0, solid=False, skip=True)

# ------------------------------------------------------------------ verandah
F("vr_swing", "verandah", "swing", 1118, 548, 1172, 672, 2.95, face="e")
F("vr_table", "verandah", "side_table", 1200, 590, 1238, 628, 0.45)
F("vr_planter_a", "verandah", "plant", 1284, 632, 1318, 666, 1.3)
F("vr_planter_b", "verandah", "plant", 1106, 364, 1134, 392, 0.9, skip=True)
F("vr_planter_c", "verandah", "plant", 1284, 536, 1314, 566, 1.0)
F("vr_mat", "verandah", "rug", 1104, 404, 1150, 470, 0.012, pattern="mat")
F("vr_lantern", "verandah", "wall_light", 1099, 500, 1104, 512, 0.25, face="e", z0=1.8, solid=False)

# ------------------------------------------------------------------ wash area
F("ws_machine", "wash", "washing_machine", 672, 1204, 732, 1264, 0.85, face="e")
F("ws_sink", "wash", "wash_platform", 760, 1270, 900, 1309, 0.8, face="n")
F("ws_rack", "wash", "drying_rack", 915, 1279, 1010, 1307, 1.1, face="n")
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
L("pooja", "strip", 1040, 299, 1.9, 22, "accent", size=(0.04, 0.9))       # backlit mandir panel
L("pooja", "lamp", 1021, 253, 0.8, 4, "task")
L("pooja", "lamp", 1021, 345, 0.8, 4, "task")
grid("lobby", (596,), (600, 720), 2.68, 16)
L("lobby", "strip", 492, 566, 2.0, 12, "task", size=(0.6, 0.04))          # mirror light
grid("bedroom", (330, 500), (300, 470), 2.68, 18)
L("bedroom", "lamp", 237, 283, 0.86, 9, "task")
L("bedroom", "lamp", 237, 490, 0.86, 9, "task")
L("bedroom", "strip", 222, 386, 1.02, 18, "accent", size=(0.04, 2.6))     # glow above headboard
grid("mbed", (330, 510), (900, 1090), 2.68, 18)
L("mbed", "lamp", 237, 917, 0.86, 9, "task")
L("mbed", "lamp", 237, 1135, 0.86, 9, "task")
L("mbed", "lamp", 483, 1153, 1.45, 18, "task")
L("mbed", "strip", 222, 1026, 1.42, 18, "accent", size=(0.04, 2.7))
grid("ctoilet", (330,), (608,), 2.68, 14)
grid("toilet", (330,), (735,), 2.68, 14)
L("toilet", "strip", 331, 812, 1.85, 10, "task", size=(0.5, 0.04))
grid("kitchen", (880, 990), (900, 1010, 1120), 2.68, 20)
L("kitchen", "strip", 975, 838, 1.43, 14, "task", size=(0.7, 0.04))      # under-cabinet light
L("kitchen", "strip", 1060, 1068, 1.43, 8, "task", size=(0.04, 0.35))
L("kitchen", "lamp", 801, 896, 1.6, 14, "accent")                         # dining pendants
L("kitchen", "lamp", 801, 956, 1.6, 14, "accent")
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
    "mbed": (600, 870, 300, 1040),
    "kitchen": (890, 880, 1010, 1010),
    "verandah": (1250, 430, 1130, 640),
    "wash": (990, 1235, 760, 1240),
}


def views(mx, my):
    return {k: {"pos": [mx(v[0]), my(v[1])], "look": [mx(v[2]), my(v[3])]} for k, v in VIEWS.items()}
