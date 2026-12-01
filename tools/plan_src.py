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
    ("wash_e", 1078, 1198, 1099, 1321, GROUND_Z, 2.4),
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
    ("d_north", "D2", 686, 208, 783, 229, 2.1, "open", (688, 231), (696, 328)),   # drawn closed; shown open (leaf swung into the living alcove) so the basement stair is reachable on foot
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


# =====================================================================================================
# BASEMENT: hand trace of plan/basement-plan.png (a separate drawing, its own pixel scale and origin).
# Written size 33'3" x 37'4.5" = outer walls x 336..1052 (716 px), y 437..1242 (805 px) -> 21.5 px/ft both ways.
# Metres use the basement NW outer corner as origin; with decision D3 (docs/phase2-plan.md) that corner coincides
# with the ground-floor NW outer corner, so basement and ground-floor metres share one coordinate system.
# Line positions below were measured with pixel scans of the drawing (dark, cyan and magenta runs), not eyeballed.
# =====================================================================================================
B_PX_PER_M = (21.5 / 0.3048)
B_ORIGIN = (336.0, 437.0)    # the west wall's outer line is at px x 336, so basement metres start at 0.000 there
B_FLOOR_Z = -2.85       # D2: owner default, not on the drawing (2.7 m clear under the 0.15 m ground-floor slab)
B_ROAD_Z = -2.70        # D4 (revised in chunk 2): road level at the ramp top; the render shows the opening's sill at road level
B_WALL = 16             # px, 0.227 m (outer 336..352 west, 1036..1052 east, 1225..1242 south, 437..453 north)
B_RISER = 6.75 * 0.0254  # "6 3/4" written beside the stair

# walls (id, x0, y0, x1, y1) in basement pixels
B_WALLS = [
    ("b_w", 336, 364, 352, 1242),      # west wall, runs up past the north wall along the stair block
    ("b_s", 336, 1225, 1052, 1242),
    ("b_e", 1036, 437, 1052, 1242),
    ("b_n", 418, 437, 799, 453),       # north wall from the stair opening east to the vehicle opening (x 418..799)
    ("bs_n", 336, 364, 799, 372),      # stair block: north wall (8 px, 0.11 m)
    ("bs_e", 790, 364, 799, 437),      # stair block: east wall
]
# opening in the north wall for vehicles: drawn 768..1035, but the stair block's east face (799) intrudes
B_OPENING = (799, 437, 1036, 453)
B_OPENING_HEAD = 2.4    # assumed
# the drawing shows dashed driveway lines from the road line to the wall and a 0.7 m trapezoid at the wall. A 0.15 m drop over
# 0.7 m would be a 21% slope, so the model slopes the whole 2.68 m run from the road line (5.6%).
B_RAMP = (799, 248, 1036, 437)
# road lines drawn north of the building: kerb/boundary y 248 (broken at the driveway), dashed centreline y 137, far edge y 33
B_ROAD = {"boundary_y": 248, "centre_y": 137, "far_y": 33}

# rainwater tank: cyan double outline, inner 285 x 344 px = 13'3" x 16'0" (the drawing also labels it BEDROOM 13'3"x16'0")
# Owner confirmed it is the rainwater tank. Treated as a covered tank sunk BELOW the basement floor: the drawn car sits on
# the entrance axis, so vehicles drive over its cover (a tank with walls up to the ceiling would block the entrance).
B_TANK_OUTER = (718, 453, 1036, 830)
B_TANK_INNER = (734, 469, 1019, 813)
B_TANK_DEPTH = 2.0      # assumed (about 39 m3)
# six hatched columns on the tank walls (17 px, 0.24 m)
B_COLUMNS = [(x, y, x + 17, y + 17) for y in (453, 625, 813) for x in (718, 1019)]

# stair from the basement (arrow = up, 16 risers of 6 3/4"). Foot at the south end of the 3-tread run; turns at the corner
# landing; the 11-tread flight runs east to a platform in front of the ground-floor north door (D2).
B_STAIR = {
    "runs": [
        {"id": "south", "rect": (352, 437, 418, 494), "from": "s", "treads": 3, "n0": 0},
        {"id": "landing", "rect": (352, 372, 417, 437), "from": "s", "treads": 1, "n0": 3},
        {"id": "flight", "rect": (417, 372, 625, 437), "from": "w", "treads": 11, "n0": 4},
    ],
    "platform": (625, 372, 790, 437),
    "risers": 16,
}
B_CAR = (808, 891, 956, 1173)    # parked car drawn in the south bay
# rooms: (id, name, rects, note)
B_ROOMS = [
    ("basement", "Basement / Parking", [(352, 453, 1036, 1225)]),
    ("bstair", "Basement Stair", [(352, 372, 790, 437)]),
]


# ---------------------------------------------------------------- site (chunk 5/6)
# The plot is assumed, not drawn: x -4.5..17, road edge at the basement ramp's top (y = -2.679), south wall at y 14.15.
# blender/shell.py reads these; viewer/src/nav.js uses them for walls and obstacles. Obstacle rects are placed in shell.build_site.
SITE = {
    "plot": [-4.5, None, 17.0, 14.15],   # y0 (the road edge) is filled in by build_plan from the basement ramp
    "wall_side": 0.15, "wall_road": 0.23, "road_w": 6.3,
    "solids": [[14.65, 6.3, 16.65, 10.5],                             # parked car
               [10.6, -2.43, 16.5, -1.98],                            # planter bed against the road wall
               [13.75, 4.65, 14.25, 5.15], [13.75, 5.95, 14.25, 6.45], [13.75, 7.25, 14.25, 7.75], [13.75, 8.55, 14.25, 9.05],   # pots
               [12.75, 1.05, 13.25, 1.55], [12.6, 4.15, 13.1, 4.65],  # big-leaf plants
               [10.2, -2.43, 13.6, -2.33]],                           # gate leaf parked open
}
