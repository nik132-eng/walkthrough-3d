"""Hand trace of plan/floor-plan.png, authored in image pixels.

Everything here is in pixel coordinates of the source image (x right, y down).
build_plan.py converts to metres (origin = outer NW corner of the house,
x east, y south) and writes data/plan.json.

Scale: outer walls span x 193..1099 (906 px) for the written 32'3" and
y 208..1198 (990 px) for the written 35'3"  ->  28.09 px/ft both ways.
"""

PX_PER_FT = 906 / 32.25
PX_PER_M = PX_PER_FT / 0.3048
ORIGIN = (193, 208)

SLAB = 3.0          # structural ceiling (underside of roof slab)
SLAB_T = 0.15
DOOR_HEAD = 2.1
GROUND_Z = -0.6     # outside ground, 4 risers below the plinth

# ---------------------------------------------------------------- walls
# (id, x0, y0, x1, y1[, z0, z1])  full height unless z given
WALLS = [
    ("out_n_a", 193, 208, 686, 229),
    ("out_n_b", 783, 208, 1099, 229),
    ("out_w", 193, 208, 214, 1198),
    ("out_s", 193, 1177, 980, 1198),
    ("out_e_a", 1078, 208, 1099, 380),
    ("out_e_b", 1078, 492, 1099, 1198),
    ("bed_liv", 642, 229, 664, 560),
    ("bed_s", 214, 538, 544, 548),
    ("alcove_n", 439, 548, 544, 559),
    ("alcove_e", 534, 538, 544, 680),
    ("ct_e_stub", 439, 548, 449, 592),
    ("ct_s", 214, 668, 449, 678),
    ("t_e", 439, 678, 449, 831),
    ("t_s", 214, 819, 363, 829),
    ("lobby_s", 449, 780, 566, 801),
    ("col_mid", 663, 780, 685, 824),
    ("mbed_e", 663, 824, 684, 1177),
    ("kit_n", 909, 780, 1078, 801),
    ("pooja_w_a", 814, 229, 825, 276),
    ("pooja_w_b", 814, 359, 825, 380),
    ("pooja_s", 814, 369, 1078, 380),
    # wash area (CB1): drawn as single lines on W and S -> 115 mm yard walls, 1.8 m high, open to sky
    ("wash_w", 652, 1198, 663, 1321, GROUND_Z, 1.5),
    ("wash_s", 652, 1310, 1099, 1321, GROUND_Z, 1.5),
    ("wash_e", 1078, 1198, 1099, 1321, GROUND_Z, 1.5),
]

# headers over door gaps / open archways and drop beams at open-plan boundaries
HEADERS = [
    ("hd_north", 686, 208, 783, 229, DOOR_HEAD, SLAB),
    ("hd_main", 1078, 380, 1099, 492, 2.25, SLAB),
    ("hd_wash", 980, 1177, 1078, 1198, DOOR_HEAD, SLAB),
    ("hd_bed", 544, 538, 642, 548, DOOR_HEAD, SLAB),
    ("hd_mbed", 566, 780, 663, 801, DOOR_HEAD, SLAB),
    ("hd_ct", 439, 592, 449, 668, DOOR_HEAD, SLAB),
    ("hd_t", 363, 819, 439, 829, DOOR_HEAD, SLAB),
    ("hd_pooja", 814, 276, 825, 359, DOOR_HEAD, SLAB),
    ("beam_liv_din", 685, 780, 909, 801, 2.4, SLAB),
    ("beam_liv_lobby", 642, 560, 664, 780, 2.4, SLAB),
]

# ---------------------------------------------------------------- openings
# windows: (id, tag, x0, y0, x1, y1, sill, head)   cut through the wall
WINDOWS = [
    ("w_bed_w", "W1", 193, 294, 214, 474, 0.9, 2.1),
    ("w_bed_n", "W2", 511, 208, 579, 229, 0.9, 2.1),
    ("w_pooja_n", "W2", 920, 208, 988, 229, 1.2, 2.1),
    ("w_liv_e", "W3", 1078, 547, 1099, 671, 0.75, 2.1),
    ("w_kit_e", "W4", 1078, 868, 1099, 1048, 1.02, 2.1),
    ("w_mbed_w", "W2", 193, 870, 214, 938, 0.9, 2.1),
    ("w_mbed_s", "W1", 349, 1177, 529, 1198, 0.9, 2.1),
    ("w_kit_s", "W2", 872, 1177, 940, 1198, 1.05, 2.1),
    ("v_ct", "V1", 193, 577, 214, 633, 1.75, 2.25),
    ("v_t", "V1", 193, 724, 214, 777, 1.75, 2.25),
]

# doors: (id, tag, gap rect x0,y0,x1,y1, head, state, hinge(x,y), leaf_end(x,y) when open)
# leaf positions follow the swings drawn on the plan.
DOORS = [
    ("d_main", "D1", 1078, 380, 1099, 492, 2.25, "open", (1076, 384), (968, 388)),
    ("d_north", "D2", 686, 208, 783, 229, 2.1, "closed", (686, 218), (783, 218)),
    ("d_wash", "D2", 980, 1177, 1078, 1198, 2.1, "open", (1074, 1200), (1066, 1296)),
    ("d_bed", "D2", 544, 538, 642, 548, 2.1, "open", (639, 536), (631, 440)),
    ("d_mbed", "D2", 566, 780, 663, 801, 2.1, "open", (660, 803), (651, 899)),
    ("d_ct", "D3", 439, 592, 449, 668, 2.1, "open", (441, 666), (368, 647)),
    ("d_t", "D3", 363, 819, 439, 829, 2.1, "open", (437, 817), (436, 743)),
]

# ---------------------------------------------------------------- rooms
# (id, label, written size, [rects], ceiling height, floor material, label point)
ROOMS = [
    ("living", "Living Room", "14'9\" x 14'3\"", [(664, 380, 1078, 780), (664, 229, 814, 380)], 3.0, "floor_main", (870, 580)),
    ("pooja", "Pooja", "9'0\" x 5'0\"", [(825, 229, 1078, 369)], 2.7, "floor_pooja", (950, 300)),
    ("lobby", "Lobby", "", [(449, 559, 534, 780), (534, 680, 544, 780), (544, 548, 664, 780)], 2.7, "floor_main", (595, 670)),
    ("bedroom", "Bedroom", "15'3\" x 11'0\"", [(214, 229, 642, 538)], 2.7, "floor_bed", (430, 385)),
    ("ctoilet", "Common Toilet", "8'0\" x 4'3\"", [(214, 548, 439, 668)], 2.7, "floor_wet", (330, 608)),
    ("toilet", "Toilet", "8'0\" x 5'0\"", [(214, 678, 439, 819)], 2.7, "floor_wet", (330, 748)),
    ("mbed", "Master Bedroom", "16'0\" x 12'4.5\"", [(214, 829, 663, 1177), (449, 801, 663, 829)], 2.7, "floor_bed", (440, 1005)),
    ("kitchen", "Kitchen / Dining", "14'0\" x 13'4.5\"", [(684, 801, 1078, 1177)], 2.7, "floor_main", (900, 990)),
    ("verandah", "Verandah", "8'0\" x 12'1.5\"", [(1099, 359, 1324, 700)], 3.0, "floor_out", (1210, 530)),
    ("wash", "Wash Area", "14'9\" x 4'0\"", [(663, 1198, 1078, 1310)], 0.0, "floor_out", (860, 1255)),
]

# floor/roof slab footprints
FLOOR_SLABS = [(193, 208, 1099, 1198), (1099, 359, 1324, 700), (652, 1198, 1099, 1321)]
ROOF_SLABS = [(180, 195, 1112, 1211), (1099, 346, 1337, 713)]

# ---------------------------------------------------------------- stairs
# Internal dog-leg stair in the kitchen/dining room. Plan arrow: start at the
# east end of the south flight, walk west, turn on the corner landing, go north.
RISER = 0.175
STAIR = {
    "id": "stair_main",
    "width_px": (1079, 1177),
    # each run: rect, axis along which height changes, (h at start edge, h at end edge)
    "runs": [
        {"id": "lower", "rect": (783, 1079, 930, 1177), "from": "e", "h0": 0.0, "h1": 6 * RISER, "treads": 6},
        {"id": "landing", "rect": (684, 1079, 783, 1177), "from": "e", "h0": 6 * RISER, "h1": 8 * RISER, "treads": 2},
        {"id": "upper", "rect": (684, 833, 783, 1079), "from": "s", "h0": 8 * RISER, "h1": 18 * RISER, "treads": 10},
    ],
    "entry": ((930, 1079), (930, 1177)),
    "well": (684, 833, 783, 1177),
    "headroom_block_from_y": 985,
    "shaft": {"z1": 5.6, "rect": (663, 812, 804, 1198)},
}

# verandah: columns, parapets and entry steps
VERANDAH = {
    "columns": [(1282, 360, 1324, 381), (1282, 680, 1324, 700)],
    "parapets": [(1099, 352, 1282, 360, 0.9), (1099, 699, 1282, 707, 0.9), (1316, 521, 1324, 680, 0.9)],
    "steps": {"rect": (1324, 380, 1437, 521), "treads": 4},
}

# external stair on the north side (to the terrace), drawn x 214..570, y 124..208
EXT_STAIR = {"rect": (258, 124, 570, 208), "from": "w", "h1": 3.15}

# structural columns drawn hatched on the plan (for docs/human-check)
COLUMNS = [
    (193, 208, 215, 250), (642, 208, 664, 250), (1078, 208, 1100, 250),
    (642, 388, 664, 430), (193, 678, 215, 720), (1078, 680, 1100, 722),
    (663, 780, 685, 822), (193, 1156, 215, 1198), (642, 1177, 686, 1198),
    (1078, 1156, 1100, 1198), (1282, 360, 1324, 381), (1282, 680, 1324, 700),
]
