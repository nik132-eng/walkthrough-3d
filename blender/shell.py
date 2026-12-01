"""Building shell from data/plan.json: walls, floors, ceilings, roof, stair, doors, windows, site.

The wall/floor/ceiling mass is built as boxes on a compressed grid (solids minus voids), and
only the faces between solid and empty cells are emitted. That gives a clean closed shell
with correct window and door cuts and no hidden interior faces to waste lightmap space.
"""
import bmesh
import numpy as np

from lib import PLAN, Piece
import trees

SLAB = PLAN["meta"]["slab"]
SLAB_T = PLAN["meta"]["slab_t"]
GZ = PLAN["meta"]["ground_z"]
ROOMS = PLAN["rooms"]
HOUSE = PLAN["floor_slabs"][0]

# basement (chunk 3): everything below the ground floor. See docs/phase2-plan.md.
BS = PLAN["basement"]
FZ, TOP = BS["floor_z"], BS["slab_underside_z"]            # floor level and underside of the ground-floor slab
BW = {w["id"]: w["rect"] for w in BS["walls"]}
HALL = next(r for r in BS["rooms"] if r["id"] == "basement")["rects"][0]
STRIP = next(r for r in BS["rooms"] if r["id"] == "bstair")["rects"][0]       # stair block north of the hall
OUTER = (BW["b_w"][0], BW["b_e"][1], BW["b_e"][2], BW["b_s"][3])
OPEN = BS["opening"]["rect"]
PIT = (OPEN[0] - 0.23, BS["ramp"]["rect"][1] - 0.23, OUTER[2], 0.0)           # ramp + its retaining walls
PLAT = BS["stair"]["platform"]
R_ST = BS["stair"]["riser"]
FLIGHT = next(r for r in BS["stair"]["runs"] if r["id"] == "flight")["rect"]
SOFFIT0 = FZ + 5 * R_ST + 2.1                              # stair soffit over the landing and the first tread (2.1 m clear)
SOFFIT_SLOPE = R_ST / ((FLIGHT[2] - FLIGHT[0]) / 11)       # follows the stair pitch
ROOF_T = 0.15
ROAD_Y, ROAD_Z = BS["ramp"]["rect"][1], BS["road_z"]        # road edge (plot's north line) and its level
ROAD_W = PLAN["site"]["road_w"]                            # asphalt width; the drawing only shows the near lane
SITE = PLAN["site"]
PX0, PX1, PY1 = SITE["plot"][0], SITE["plot"][2], SITE["plot"][3]   # plot outer faces (west, east, south); north is the road
WALL_S, WALL_N = SITE["wall_side"], SITE["wall_road"]      # side wall and road retaining wall thickness
LAND_Y = ROAD_Y + WALL_N                                   # first land behind the road wall
# (kind, x, y, height, seed): b broadleaf, r rust-coloured broadleaf, c cypress, p coconut palm. Outside the plot walls.
TREES = [("b", -8.0, 1.5, 7.5, 1), ("c", -7.0, 6.5, 10.0, 2), ("c", -8.5, 10.5, 11.0, 3),
         ("r", -3.0, -17.0, 9.0, 9), ("c", 25.0, 21.0, 10.5, 10), ("p", 30.0, 1.5, 10.5, 13), ("p", -7.0, -1.0, 8.5, 14), ("c", -14.0, 4.0, 11.0, 15), ("b", -15.0, 13.0, 9.0, 16),
         ("b", 27.0, 16.0, 9.0, 18), ("c", 18.0, 24.0, 12.0, 19)]


def _far_trees():
    """A treeline all round, so the horizon is not bare: three sides of the plot plus the bank across the road."""
    import random
    rng = random.Random(99)
    out = []
    spots = [(x, -17 - rng.uniform(0, 7)) for x in range(-50, 72, 7)]                     # across the road
    spots += [(-18 - rng.uniform(0, 7), y) for y in range(-8, 64, 7)]                    # west
    spots += [(34 + rng.uniform(0, 7), y) for y in range(-2, 64, 7)]                     # east
    spots += [(x, 28 + rng.uniform(0, 8)) for x in range(-16, 36, 7)]                    # south
    spots += [(x + 3.5 + rng.uniform(-2, 2), y + (-9 if y < 0 else 9 if x > 0 else 0) + rng.uniform(-2, 2)) for (x, y) in list(spots)[::2]]   # second row behind, every other spot
    spots = [(x, y) for (x, y) in spots if not (-4 < x < 22 and 16 < y < 45)]       # keep the sky behind the house clear
    for i, (x, y) in enumerate(spots):
        out.append((("c", "b", "b", "c", "b", "c", "b", "c", "c", "b")[rng.randrange(10)], x + rng.uniform(-2, 2), y, rng.uniform(9, 14), 100 + i))
    return out


TREES += _far_trees()
BEAM_D = 0.40                                              # drop beams: 2.30 m clear under them


def soffit(x):
    return SOFFIT0 + max(0.0, x - FLIGHT[0]) * SOFFIT_SLOPE


def room_at(x, y):
    for r in ROOMS:
        for q in r["rects"]:
            if q[0] <= x <= q[2] and q[1] <= y <= q[3]:
                return r
    return None


def in_rect(x, y, q, pad=0.0):
    return q[0] - pad <= x <= q[2] + pad and q[1] - pad <= y <= q[3] + pad


def build_mass(B):
    st = PLAN["stairs"][0]
    well = st["well"]
    lower = st["runs"][0]["rect"]
    shaft = st["shaft"]
    solids, voids = [], []
    for n, q in enumerate(PLAN["floor_slabs"]):
        solids.append((*q, TOP if n == 0 else GZ, 0.0))     # the house slab is 0.15 m; the basement is under it
    late = []                                               # solids added after the voids carve the hall
    solids.append((*OUTER, FZ - 0.15, FZ))                  # basement floor slab
    solids.append((*OUTER, TOP, 0.0))                       # roof of the basement, also under the 0.3 / 0.67 m ledge beyond the house
    for w in BS["walls"]:
        r = w["rect"]
        if w["id"] == "bs_n":
            r = [FLIGHT[2], r[1], r[2], r[3]]               # over the flight the north wall is the sloped stair wall (build_site)
        elif w["id"] == "bs_e":
            r = [r[2] - 0.23, r[1], r[2], r[3]]             # same 0.23 m as the retaining wall it continues
        elif w["id"] == "b_w":
            r = [r[0], BW["b_n"][1], r[2], r[3]]            # its part north of the hall is built in build_site with the stair wall
        solids.append((*r, w["z0"], 3.0 if w["id"] in ("bs_n", "bs_e") else w["z1"]))
    solids.append((PLAT[0], BW["bs_n"][1], BW["bs_e"][2], 0.0, 3.0, 3.0 + SLAB_T))    # roof over the platform
    solids.append((*OPEN, BS["opening"]["sill_z"] + BS["opening"]["head"], TOP))      # lintel over the vehicle opening
    voids_hall = (*HALL, FZ, TOP)
    for c in BS["columns"]:
        late.append((*c, FZ, TOP))
    bc = BS["columns"]
    late.append((bc[0][0], bc[0][1], bc[0][2], bc[4][3], TOP - BEAM_D, TOP))          # drop beams on the column lines
    late.append((bc[0][0], bc[4][1], bc[5][2], bc[4][3], TOP - BEAM_D, TOP))
    for w in PLAN["walls"]:
        solids.append((*w["rect"], min(w["z0"], 0.0), w["z1"]))
    for h in PLAN["headers"]:
        solids.append((*h["rect"], h["z0"], h["z1"]))
    for r in ROOMS:
        if 0 < r["ceiling"] < SLAB:
            for q in r["rects"]:
                solids.append((*q, r["ceiling"], SLAB))
    for q in PLAN["roof_slabs"]:
        solids.append((*q, SLAB, SLAB + SLAB_T))
    for c in PLAN["verandah"]["columns"]:
        solids.append((*c, 0.0, SLAB))
    for p in PLAN["verandah"]["parapets"]:
        solids.append((*p["rect"], 0.0, p["h"]))
    solids.append((*shaft["rect"], SLAB + SLAB_T, shaft["z1"] + SLAB_T))
    for w in PLAN["windows"]:
        voids.append((*w["rect"], w["sill"], w["head"]))
    voids.append(voids_hall)
    voids.append((*well, 2.7, SLAB + SLAB_T))
    voids.append((*lower, 2.7, SLAB))
    voids.append((*well, SLAB + SLAB_T, shaft["z1"]))
    sr = shaft["rect"]
    voids.append((sr[0], well[1] + 1.0, well[0], well[3] - 1.0, 4.0, 5.2))   # shaft window (west)

    xs = sorted({round(v, 4) for b in solids + voids + late for v in (b[0], b[2])})
    ys = sorted({round(v, 4) for b in solids + voids + late for v in (b[1], b[3])})
    zs = sorted({round(v, 4) for b in solids + voids + late for v in (b[4], b[5])} | {0.9, 1.45, 2.1, GZ})
    ix = {v: i for i, v in enumerate(xs)}
    iy = {v: i for i, v in enumerate(ys)}
    iz = {v: i for i, v in enumerate(zs)}
    occ = np.zeros((len(xs) - 1, len(ys) - 1, len(zs) - 1), bool)

    def sl(b):
        return (slice(ix[round(b[0], 4)], ix[round(b[2], 4)]), slice(iy[round(b[1], 4)], iy[round(b[3], 4)]),
                slice(iz[round(b[4], 4)], iz[round(b[5], 4)]))

    for b in solids:
        occ[sl(b)] = True
    for b in voids:
        occ[sl(b)] = False
    for b in late:
        occ[sl(b)] = True

    quads = {}   # (group, mat) -> list of 4-point quads (plan coords)

    def emit(group, mat, pts, n):
        quads.setdefault((group, mat), []).append((pts, n))

    kit = next(r for r in ROOMS if r["id"] == "kitchen")["rects"][0]
    nx, ny, nz = occ.shape
    for i in range(nx):
        for j in range(ny):
            for k in range(nz):
                if not occ[i, j, k]:
                    continue
                x0, x1, y0, y1, z0, z1 = xs[i], xs[i + 1], ys[j], ys[j + 1], zs[k], zs[k + 1]
                cx, cy, cz = (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2
                # +z
                if k == nz - 1 or not occ[i, j, k + 1]:
                    pts = [(x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (x0, y0, z1)]
                    if abs(z1) < 1e-6:
                        r = room_at(cx, cy)
                        emit("fc", r["floor"] if r else "floor_main" if in_rect(cx, cy, HOUSE) else "floor_out", pts, (0, 0, 1))
                    elif abs(z1 - FZ) < 1e-6:
                        emit("fc", "bsmt_floor", pts, (0, 0, 1))
                    elif z1 >= SLAB + SLAB_T - 1e-6:
                        emit("occ", "roof", pts, (0, 0, 1))
                    else:
                        emit("walls", "stone_sill", pts, (0, 0, 1))
                # -z
                if k > 0 and not occ[i, j, k - 1]:
                    if z0 < FZ - 1e-3:
                        continue                                           # underside of the basement floor: underground
                    pts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)]
                    if z0 < 0:
                        emit("fc", "ceiling" if abs(z0 - TOP) < 1e-6 else "bsmt_wall", pts, (0, 0, -1))
                    else:
                        emit("fc", "ceiling" if z0 >= 2.39 else "wall", pts, (0, 0, -1))
                # sides: (di, dj, normal, quad)
                for di, dj, n, pts in (
                    (-1, 0, (-1, 0), [(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)]),
                    (1, 0, (1, 0), [(x1, y1, z0), (x1, y0, z0), (x1, y0, z1), (x1, y1, z1)]),
                    (0, -1, (0, -1), [(x1, y0, z0), (x0, y0, z0), (x0, y0, z1), (x1, y0, z1)]),
                    (0, 1, (0, 1), [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)]),
                ):
                    a, b = i + di, j + dj
                    if 0 <= a < nx and 0 <= b < ny and occ[a, b, k]:
                        continue
                    fx = (x0 if di < 0 else x1 if di > 0 else cx)
                    fy = (y0 if dj < 0 else y1 if dj > 0 else cy)
                    px, py = fx + n[0] * 0.03, fy + n[1] * 0.03
                    r = room_at(px, py)
                    rid = r["id"] if r else None
                    if cz < 0:
                        if in_rect(px, py, HALL) or in_rect(px, py, STRIP):
                            mat = "bsmt_wall"
                        elif z1 <= GZ + 1e-6 and not in_rect(px, py, PIT):
                            continue                                       # buried basement wall: never seen, keep it out of the lightmap
                        else:
                            mat = "ext_wall"
                    elif cz > SLAB:
                        mat = "wall" if in_rect(px, py, well) else "ext_wall"
                    elif 0 < cz < SLAB and any(c[0] - 0.06 <= px <= c[2] + 0.06 and c[1] - 0.06 <= py <= c[3] + 0.06 for c in PLAN["verandah"]["columns"]):
                        mat = "ext_wood"                                       # all four faces of the porch columns are timber clad, as on the exterior render
                    elif rid in ("ctoilet", "toilet"):
                        north = rid == "toilet" and n == (0, 1) and fy < r["rects"][0][1] + 0.05   # common toilet: one tile all round
                        mat = ("tile_feature" if north else "tile_wall") if cz < 2.1 else "wall"
                    # kitchen backsplash: north wall over the corner counter only, then the whole east wall
                    elif rid == "kitchen" and 0.9 <= cz <= 1.45 and ((n == (0, 1) and fy < kit[1] + 0.05 and 8.98 < fx < 9.6) or (n == (-1, 0) and fx > kit[2] - 0.05)):
                        mat = "backsplash"
                    elif rid in ("bedroom", "mbed") and n == (1, 0) and fx < 0.3:
                        mat = "wall_feature"
                    elif rid == "pooja" and n == (-1, 0) and fx > 9.5:
                        mat = "marble"
                    elif rid is None and n == (1, 0) and fx > 9.8 and 0.85 < fy < 1.62 and cz > 0:
                        mat = "ext_accent"                                     # rough stone pier beside the verandah, as on the exterior render
                    elif rid == "verandah":
                        if fx > 11.7:
                            mat = "ext_wood"                                   # the two porch columns, wood clad as on the exterior render
                        elif n == (1, 0) and fx < 10.0 and 3.05 < fy < 3.72:
                            mat = "ext_accent"                                 # stone strip between door and window
                        else:
                            mat = "ext_wall"
                    elif rid == "wash":
                        mat = "ext_dado" if cz < 1.2 else "ext_warm"
                    elif rid == "living" and n == (0, -1) and 6.1 < fy < 6.3:
                        mat = "wall_feature"                                   # wall behind the long sofa
                    elif rid is None:
                        mat = "wall" if in_rect(px, py, HOUSE, -0.02) else "ext_wall"
                    else:
                        mat = "wall"
                    emit("walls", mat, pts, (n[0], -n[1], 0))

    from mathutils import Vector
    for (group, mat), qs in quads.items():
        bm = bmesh.new()
        for q, n in qs:
            vs = [bm.verts.new((p[0], -p[1], p[2])) for p in q]
            f = bm.faces.new(vs)
            f.normal_update()
            if f.normal.dot(Vector(n)) < 0:
                f.normal_flip()
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
        bmesh.ops.dissolve_limit(bm, angle_limit=0.01, verts=bm.verts[:], edges=bm.edges[:], delimit={'NORMAL'})
        B.add_bm(bm, mat, group)
    return quads


def build_stair(B):
    st = PLAN["stairs"][0]
    R = st["riser"]
    lo, la, up = st["runs"]
    x0, y0, x1, y1 = lo["rect"]
    t = (x1 - x0) / lo["treads"]
    for i in range(lo["treads"]):
        top = (i + 1) * R
        xa, xb = x1 - (i + 1) * t, x1 - i * t
        B.box(xa, y0, 0, xb, y1, top - 0.03, "wall", "furn")
        B.box(xa - 0.02, y0, top - 0.03, xb, y1, top, "oak", "furn")
    lx0, ly0, lx1, ly1 = la["rect"]
    h1, h2 = lo["h1"] + R, lo["h1"] + 2 * R
    B.prism([(lx1, ly0), (lx1, ly1), (lx0, ly1)], 0, h1 - 0.03, "wall")
    B.prism([(lx1, ly0), (lx1, ly1), (lx0, ly1)], h1 - 0.03, h1, "oak")
    B.prism([(lx0, ly0), (lx1, ly0), (lx0, ly1)], 0, h2 - 0.03, "wall")
    B.prism([(lx0, ly0), (lx1, ly0), (lx0, ly1)], h2 - 0.03, h2, "oak")
    ux0, uy0, ux1, uy1 = up["rect"]
    t = (uy1 - uy0) / up["treads"]
    for j in range(up["treads"]):
        top = up["h0"] + (j + 1) * R
        ya, yb = uy1 - (j + 1) * t, uy1 - j * t
        B.box(ux0, ya, top - R - 0.02, ux1, yb, top - 0.03, "wall", "furn")
        B.box(ux0, ya - 0.02, top - 0.03, ux1, yb, top, "oak", "furn")
    # continuous 0.2 m waist slab under the upper flight so it does not read as floating blocks
    bm = bmesh.new()
    vs = [bm.verts.new((x, -y, z)) for x in (ux0 + 0.01, ux1 - 0.01) for (y, z) in   # inset: coplanar sides render black
          ((uy1, up["h0"]), (uy1, up["h0"] - 0.2), (uy0, up["h1"]), (uy0, up["h1"] - 0.2))]
    bmesh.ops.convex_hull(bm, input=vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    B.add_bm(bm, "wall", "furn")
    # handrail at 0.9 m with balusters every 110 mm on the open (east) side, plus a wall rail on the west
    B.beam((ux1 - 0.03, uy1 - 0.02, up["h0"] + 0.93), (ux1 - 0.03, uy0 + 0.02, up["h1"] + 0.93), 0.05, 0.05, "walnut")
    B.beam((ux0 + 0.05, uy1 - 0.02, up["h0"] + 0.93), (ux0 + 0.05, uy0 + 0.02, up["h1"] + 0.93), 0.04, 0.04, "walnut")
    nb = int((uy1 - uy0) / 0.11)
    for j in range(nb + 1):
        s_ = j / nb
        y = uy1 - 0.02 - s_ * (uy1 - uy0 - 0.04)
        z = up["h0"] + s_ * (up["h1"] - up["h0"])
        B.rod((ux1 - 0.03, y, z - 0.12), (ux1 - 0.03, y, z + 0.91), 0.007, "metal_dark", seg=6)
    # handrail on the room side of the lower flight
    B.beam((x1, y0 + 0.03, 0.93), (x0 + 0.03, y0 + 0.03, lo["h1"] + 0.93), 0.05, 0.05, "walnut")
    nb = int((x1 - x0) / 0.11)
    for i in range(nb + 1):
        s_ = i / nb
        x = x1 - 0.02 - s_ * (x1 - x0 - 0.05)
        B.rod((x, y0 + 0.03, s_ * lo["h1"]), (x, y0 + 0.03, s_ * lo["h1"] + 0.91), 0.007, "metal_dark", seg=6)
    B.box(lx1 - 0.05, ly0, 0, lx1, ly0 + 0.05, h2 + 0.95, "charcoal")   # newel post at the turn
    # closed terrace door at the top of the shaft (upper floor is not part of the tour)
    wx0, wy0, wx1, wy1 = st["well"]
    top = up["h1"]
    B.box(wx0 + 0.05, wy0, top, wx1 - 0.05, wy0 + 0.04, top + 2.1, "door_wood")
    B.box(wx1 - 0.2, wy0 + 0.04, top + 0.95, wx1 - 0.17, wy0 + 0.09, top + 1.1, "brass")


def horizontal(rect):
    return (rect[2] - rect[0]) > (rect[3] - rect[1])


def build_doors(B):
    for d in PLAN["doors"]:
        x0, y0, x1, y1 = d["rect"]
        head = d["head"]
        f = 0.05
        if horizontal(d["rect"]):
            B.box(x0, y0 - 0.01, 0, x0 + f, y1 + 0.01, head - f, "walnut")
            B.box(x1 - f, y0 - 0.01, 0, x1, y1 + 0.01, head - f, "walnut")
            B.box(x0, y0 - 0.01, head - f, x1, y1 + 0.01, head, "walnut")
        else:
            B.box(x0 - 0.01, y0, 0, x1 + 0.01, y0 + f, head - f, "walnut")
            B.box(x0 - 0.01, y1 - f, 0, x1 + 0.01, y1, head - f, "walnut")
            B.box(x0 - 0.01, y0, head - f, x1 + 0.01, y1, head, "walnut")
        a, b = d["hinge"], d["leaf_end"]
        if d["state"] == "closed":
            if horizontal(d["rect"]):
                a, b = (x0 + f, (y0 + y1) / 2), (x1 - f, (y0 + y1) / 2)
            else:
                a, b = ((x0 + x1) / 2, y0 + f), ((x0 + x1) / 2, y1 - f)
        B.obox(a, b, 0.04, 0.004, head - f - 0.005, "door_wood", r=0.004)
        if d["id"] in ("d_ct", "d_t"):   # stone threshold at the wet rooms
            B.box(x0, y0, 0, x1, y1, 0.02, "granite")

        def along(s):
            return (a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s)
        if d["id"] == "d_main":
            B.obox(along(0.84), along(0.87), 0.12, 0.85, 1.55, "brass")
            for s in (0.25, 0.45, 0.65):
                B.obox(along(s), along(s + 0.06), 0.05, 0.5, 1.8, "charcoal")
        else:
            B.obox(along(0.82), along(0.92), 0.10, 0.99, 1.02, "brass")


def build_windows(B):
    for w in PLAN["windows"]:
        x0, y0, x1, y1 = w["rect"]
        s, h = w["sill"], w["head"]
        f, dep = 0.045, 0.07
        hz = horizontal(w["rect"])
        fm = "metal_dark" if w["tag"] == "V1" else "walnut"        # timber frames as on the exterior render; ventilator louvres stay dark
        if hz:
            c = (y0 + y1) / 2
            a0, a1 = x0, x1
            def bar(u0, u1, z0, z1, mat=fm, d=dep):
                B.box(u0, c - d / 2, z0, u1, c + d / 2, z1, mat)
        else:
            c = (x0 + x1) / 2
            a0, a1 = y0, y1
            def bar(u0, u1, z0, z1, mat=fm, d=dep):
                B.box(c - d / 2, u0, z0, c + d / 2, u1, z1, mat)
        bar(a0, a1, s, s + f); bar(a0, a1, h - f, h)
        bar(a0, a0 + f, s, h); bar(a1 - f, a1, s, h)
        if w["tag"] == "V1":
            for k in range(1, 5):
                z = s + k * (h - s) / 5
                bar(a0, a1, z - 0.008, z + 0.008, d=0.1)
        else:
            n = max(1, round((a1 - a0) / 0.65))
            for k in range(1, n):
                u = a0 + k * (a1 - a0) / n
                bar(u - 0.02, u + 0.02, s, h)
        if hz:
            B.quad([(x0, c, s), (x1, c, s), (x1, c, h), (x0, c, h)], "glass", "glass")
        else:
            B.quad([(c, y0, s), (c, y1, s), (c, y1, h), (c, y0, h)], "glass", "glass")


def build_site(B):
    # plot: x PX0..PX1, y LAND_Y..PY1 at ground level GZ; the road runs north of it at ROAD_Z, 2.1 m lower (decision D4)
    holes = [(OUTER[0], OUTER[1], OUTER[2], OUTER[3]), (OUTER[0], BW["bs_n"][1], BW["bs_e"][2], 0.0), PIT]
    X0, X1, Y1 = PX0 + WALL_S, PX1 - WALL_S, PY1 - WALL_S            # inner faces of the boundary walls
    xs = sorted({X0, X1, *(min(max(v, X0), X1) for h in holes for v in (h[0], h[2]))})
    ys = sorted({LAND_Y, Y1, *(min(max(v, LAND_Y), Y1) for h in holes for v in (h[1], h[3]))})
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if not any(in_rect(cx, cy, h) for h in holes):
                B.box(x0, y0, GZ - 0.2, x1, y1, GZ, "ground", "site")
    for x0, y0, x1, y1 in ((X0, LAND_Y, -2.0, Y1), (15.5, LAND_Y, X1, 1.4), (-2.0, 12.8, X1, Y1),
                           (13.7, LAND_Y, 15.5, 1.4)):          # lawn so the windows do not look onto bare paving
        B.box(x0, y0, GZ, x1, y1, GZ + 0.02, "grass", "site")
    # neighbouring land, road, kerb and the grass bank beyond it
    for x0, y0, x1, y1 in ((-90, LAND_Y, PX0, 100), (PX1, LAND_Y, 100, 100), (PX0, PY1, PX1, 100)):
        B.box(x0, y0, ROAD_Z - 0.3, x1, y1, GZ + 0.02, "grass", "site")
    B.box(-90, ROAD_Y - ROAD_W, ROAD_Z - 0.3, 100, ROAD_Y, ROAD_Z, "asphalt", "site")
    B.box(-90, ROAD_Y - ROAD_W - 0.2, ROAD_Z - 0.3, 100, ROAD_Y - ROAD_W, ROAD_Z + 0.12, "kerb", "site")
    for x0, x1 in ((-90, PIT[0]), (PIT[2], 100)):
        B.box(x0, ROAD_Y - 0.2, ROAD_Z, x1, ROAD_Y, ROAD_Z + 0.12, "kerb", "site")
    yb = ROAD_Y - ROAD_W - 0.2
    bm = bmesh.new()
    vs = [bm.verts.new((x, -y, z)) for x in (-90, 100) for (y, z) in ((yb, ROAD_Z + 0.12), (yb - 16, GZ + 0.02), (yb - 16, ROAD_Z - 0.3), (yb, ROAD_Z - 0.3))]
    bmesh.ops.convex_hull(bm, input=vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    B.add_bm(bm, "grass", "site")
    B.box(-90, -90, ROAD_Z - 0.3, 100, yb - 16, GZ + 0.02, "grass", "site")
    for k in range(-10, 16):                                            # dashed centre line
        B.box(k * 4.0, ROAD_Y - ROAD_W / 2 - 0.06, ROAD_Z, k * 4.0 + 2.0, ROAD_Y - ROAD_W / 2 + 0.06, ROAD_Z + 0.004, "paint_white", "site")
    s = PLAN["verandah"]["steps"]
    x0, y0, x1, y1 = s["rect"]
    n = s["treads"]
    t = (x1 - x0) / n
    rise = -GZ / (n + 1)
    for k in range(n):
        B.box(x0 + k * t, y0, GZ, x0 + (k + 1) * t, y1, -(k + 1) * rise - 0.04, "marble", "site")
        B.box(x0 + k * t, y0, -(k + 1) * rise - 0.04, x0 + (k + 1) * t, y1, -(k + 1) * rise, "step_black", "site")
    for k in range(-1, n - 1):   # dark nosing on the verandah edge and each tread edge so the drops read
        xe, ze = x0 + (k + 1) * t, -(k + 1) * rise
        B.box(xe - 0.05, y0, ze - 0.03, xe - 0.001, y1, ze + 0.003, "charcoal", "site")
    e = PLAN["ext_stair"]
    x0, y0, x1, y1 = e["rect"]
    n = 20
    t = (x1 - x0) / n
    rise = (e["h1"] - GZ) / n
    wy0, wy1 = BW["bs_n"][1], BW["bs_n"][3]                 # the stair's north wall, same plane as the stairwell wall below
    for i in range(n):
        top = GZ + (i + 1) * rise
        xa, xb = x0 + i * t, x0 + (i + 1) * t
        roof_top = lambda x: soffit(x) + ROOF_T if x <= FLIGHT[2] else 0.0   # the basement stair roof sits under this stair
        if top <= roof_top(xb):
            continue                                                        # tread would be buried inside that roof
        B.box(xa, wy1, max(GZ, top - 0.4, roof_top(xa)), xb, y1, top, "step_stone", "site")
    # solid sloped wall along the stair (the wedge in the reference render): top follows the stair line + 0.9 m guard height
    line = lambda x: GZ + (x - x0) * (e["h1"] - GZ) / (x1 - x0)
    B.box(BW["b_w"][0], wy0, FZ, x0, wy1, line(x0) + 0.9, "ext_wall", "walls")
    B.box(BW["b_w"][0], wy1, FZ, BW["b_w"][2], BW["b_n"][1], line(x0) + 0.9 - 0.2, "bsmt_wall", "walls")   # west end wall of the stairwell
    bm = bmesh.new()
    vs = [bm.verts.new((x, -y, z)) for y in (wy0, wy1) for (x, z) in ((x0, FZ), (x1, FZ), (x1, line(x1) + 0.9), (x0, line(x0) + 0.9))]
    bmesh.ops.convex_hull(bm, input=vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    B.add_bm(bm, "ext_wall", "walls")
    bm = bmesh.new()                                        # grey coping along the sloped top of the stair wall
    vs = [bm.verts.new((x, -y, z)) for y in (wy0 - 0.03, wy1 + 0.03) for (x, z) in ((x0, line(x0) + 0.898), (x1, line(x1) + 0.898), (x1, line(x1) + 0.95), (x0, line(x0) + 0.95))]
    bmesh.ops.convex_hull(bm, input=vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    B.add_bm(bm, "ext_dado", "walls")
    for xc in (1.55, 2.55, 3.45):                           # three tall slit windows stepping up the wall
        zc = line(xc) - 0.55
        B.box(xc - 0.19, wy0 - 0.03, zc - 1.05, xc + 0.19, wy0, zc + 1.05, "step_black", "walls")      # dark frame
        B.box(xc - 0.15, wy0 - 0.035, zc - 1.01, xc + 0.15, wy0 - 0.03, zc + 1.01, "glass_blue", "walls")
    # compound wall: the retaining wall along the road (gap = the vehicle entrance), then low side and rear walls
    top_n = GZ + 0.3
    for x0, x1, top in ((-90, PX0, GZ + 0.02), (PX0, PIT[0], top_n), (PIT[2], PX1, top_n), (PX1, 100, GZ + 0.02)):
        B.box(x0, ROAD_Y, ROAD_Z, x1, LAND_Y, top, "ext_wall", "site")
    for q in ((PX0, LAND_Y, PX0 + WALL_S, PY1 - WALL_S), (PX0, PY1 - WALL_S, PX1, PY1), (PX1 - WALL_S, LAND_Y, PX1, PY1 - WALL_S)):
        B.box(q[0], q[1], GZ - 0.2, q[2], q[3], GZ + 0.6, "ext_wall", "site")
    # sliding gate, parked open against the inside of the east wall
    gx0, gx1 = PIT[2] + 0.05, PIT[2] + 0.05 + (OPEN[2] - OPEN[0])
    gy = LAND_Y + 0.04
    B.box(gx0, gy, GZ + 0.05, gx1, gy + 0.05, GZ + 0.11, "metal_dark", "site")
    B.box(gx0, gy, GZ + 1.05, gx1, gy + 0.05, GZ + 1.11, "metal_dark", "site")
    for i in range(int((gx1 - gx0) / 0.14) + 1):
        xb = gx0 + 0.03 + i * 0.14
        if xb < gx1:
            B.rod((xb, gy + 0.025, GZ + 0.11), (xb, gy + 0.025, GZ + 1.05), 0.012, "metal_dark", "site", seg=6)
    # planting: potted topiary along the forecourt edge, a big-leaf plant by the verandah steps, a planter bed by the road wall
    for i, py in enumerate((4.9, 6.2, 7.5, 8.8)):
        trees.topiary(B, 14.0, py, GZ, 1.4, seed=i)
    import furniture
    furniture.car(Piece(B, {"x": 15.65, "y": 8.4, "w": 1.9, "d": 4.2, "h": 1.45, "z0": GZ, "face": "s"}))
    trees.flower_bed(B, 27.0, 0.5, GZ, seed=21)
    trees.broad_plant(B, 13.0, 1.3, GZ, 1.0, seed=11)
    trees.broad_plant(B, 11.95, 3.9, GZ, 0.8, seed=12)
    B.box(10.6, LAND_Y + 0.02, GZ + 0.02, 16.5, LAND_Y + 0.47, GZ + 0.32, "ext_wall", "site")
    B.box(10.7, LAND_Y + 0.07, GZ + 0.32, 16.4, LAND_Y + 0.42, GZ + 0.35, "soil", "site")
    import random
    rng = random.Random(5)
    for i in range(7):
        trees._blob(B, 10.95 + i * 0.82, LAND_Y + 0.22, GZ + 0.55, 0.3, 0.2, 0.22, ("leaf", "leaf_light")[i % 2], rng, jit=0.15)
    # trees: a ring behind and beside the plot (not on the road side) and a treeline across the road
    for kind, tx, ty, th, seed in TREES:
        if kind == "b":
            trees.broadleaf(B, tx, ty, GZ, th, seed)
        elif kind == "r":
            trees.broadleaf(B, tx, ty, GZ, th, seed, mat_set=("leaf_rust", "leaf_rust", "leaf"))
        elif kind == "c":
            trees.conifer(B, tx, ty, GZ, th, seed)
        else:
            trees.palm(B, tx, ty, GZ, th, seed)


def build_basement(B):
    """Stair, its roof, the entrance ramp and pit, shutter. Walls, slabs, columns and beams come from build_mass."""
    runs = {r["id"]: r for r in BS["stair"]["runs"]}

    def solid_step(x0, y0, x1, y1, top):
        B.box(x0, y0, FZ, x1, y1, top - 0.03, "bsmt_wall", "furn")
        B.box(x0, y0, top - 0.03, x1, y1, top, "step_stone", "furn")

    r = runs["south"]["rect"]                                   # three treads climbing north out of the hall
    t = (r[3] - r[1]) / 3
    for i in range(3):
        solid_step(r[0], r[3] - (i + 1) * t, r[2], r[3] - i * t, FZ + (i + 1) * R_ST)
    r = runs["landing"]["rect"]
    solid_step(*r, FZ + 4 * R_ST)
    r = runs["flight"]["rect"]                                  # eleven treads climbing east
    t = (r[2] - r[0]) / 11
    for j in range(11):
        solid_step(r[0] + j * t, r[1], r[0] + (j + 1) * t, r[3], FZ + (5 + j) * R_ST)
    solid_step(*PLAT, BS["stair"]["platform_z"])
    # roof over landing and flight, following the stair pitch (2.1 m clear), then a flat roof over the platform (in build_mass)
    y0, y1 = BW["bs_n"][1] + 0.01, 0.0                          # 1 cm inside the wall's north face: coincident faces render black
    x0, x1 = BW["b_w"][0] + 0.01, FLIGHT[0]
    B.box(x0, y0, SOFFIT0, x1, y1, SOFFIT0 + ROOF_T, "bsmt_wall", "walls")
    bm = bmesh.new()
    vs = [bm.verts.new((x, -y, z)) for y in (y0, y1)
          for (x, z) in ((x1, SOFFIT0), (FLIGHT[2], soffit(FLIGHT[2])), (FLIGHT[2], soffit(FLIGHT[2]) + ROOF_T), (x1, SOFFIT0 + ROOF_T))]
    bmesh.ops.convex_hull(bm, input=vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    B.add_bm(bm, "bsmt_wall", "walls")
    # handrails: wall rail along the flight, balustrade on the open side of the three hall treads
    B.beam((FLIGHT[0], -0.05, FZ + 5 * R_ST + 0.93), (FLIGHT[2], -0.05, FZ + 15 * R_ST + 0.93), 0.045, 0.045, "walnut")
    rs = runs["south"]["rect"]
    xr = rs[2] - 0.03
    B.beam((xr, rs[3] - 0.02, FZ + 0.93), (xr, rs[1] + 0.02, FZ + 4 * R_ST + 0.93), 0.05, 0.05, "walnut")
    nb = int((rs[3] - rs[1]) / 0.11)
    for i in range(nb + 1):
        f = i / nb
        y = rs[3] - 0.02 - f * (rs[3] - rs[1] - 0.04)
        z = FZ + f * 3 * R_ST
        B.rod((xr, y, z + 0.02), (xr, y, z + 0.92), 0.007, "metal_dark", seg=6)
    B.box(xr - 0.03, rs[3] - 0.05, FZ, xr + 0.02, rs[3] + 0.01, FZ + 0.99, "charcoal")     # newel post at the foot
    # entrance: one ramp from the road line (road level) down to the hall floor, retaining walls 0.23 m thick along both sides, shutter drum
    rp = BS["ramp"]["rect"]
    bm = bmesh.new()
    vs = [bm.verts.new((x, -y, z)) for x in (rp[0], rp[2])
          for (y, z) in ((rp[1], BS["road_z"]), (rp[3], FZ), (rp[3], FZ - 0.15), (rp[1], FZ - 0.15))]
    bmesh.ops.convex_hull(bm, input=vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    B.add_bm(bm, "ground", "site")
    # pieces abut and stay inside the ground hole: overlapping coplanar faces render black
    B.box(PIT[0], PIT[1] + 0.23, FZ - 0.15, rp[0], BW["bs_n"][1], GZ + 0.3, "ext_wall", "site")             # west retaining wall up to the stair block
    B.box(OUTER[2] - 0.23, PIT[1] + 0.23, FZ - 0.15, OUTER[2], 0.0, GZ + 0.3, "ext_wall", "site")           # east retaining wall
    head = BS["opening"]["sill_z"] + BS["opening"]["head"]
    B.box(OPEN[0] + 0.05, 0.02, head - 0.2, OPEN[2] - 0.30, 0.2, head - 0.01, "metal_dark", "furn")   # rolled-up shutter


def build_upper(B):
    """Visual-only upper floor (decision D5), matching plan/exterior-reference.webp: roof parapets, the terrace over the
    verandah with its glass balustrade, the set-back upper room with chajja, stone panel and door, the stair landing
    railing, a chajja over the north window and the water tank on the stair-head room. None of it is walkable or collidable."""
    TS = SLAB + SLAB_T
    hr, vr = PLAN["roof_slabs"]
    PH, PT = 0.55, 0.15                                       # roof parapet height and thickness

    def parapet(x0, y0, x1, y1):
        B.box(x0, y0, TS, x1, y1, TS + PH, "ext_wall", "walls")
        B.box(x0, y0, TS + PH, x1, y1, TS + PH + 0.04, "ext_dado", "walls")      # grey coping, same footprint (no overlaps: they render black)

    def railing(x0, y0, x1, y1):
        """White kerb with three black bars: the south wing of the reference render has this instead of a solid parapet."""
        B.box(x0, y0, TS, x1, y1, TS + 0.25, "ext_wall", "walls")
        B.box(x0, y0, TS + 0.25, x1, y1, TS + 0.29, "ext_dado", "walls")
        horiz = (x1 - x0) > (y1 - y0)
        L = (x1 - x0) if horiz else (y1 - y0)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for z in (TS + 0.55, TS + 0.8, TS + 1.05):
            if horiz:
                B.box(x0, cy - 0.015, z, x1, cy + 0.015, z + 0.03, "metal_dark", "walls")
            else:
                B.box(cx - 0.015, y0, z, cx + 0.015, y1, z + 0.03, "metal_dark", "walls")
        for i in range(int(L / 1.2) + 2):
            u = min(L, i * L / (int(L / 1.2) + 1))
            if horiz:
                B.box(x0 + u - 0.02, cy - 0.02, TS + 0.29, x0 + u + 0.02, cy + 0.02, TS + 1.08, "metal_dark", "walls")
            else:
                B.box(cx - 0.02, y0 + u - 0.02, TS + 0.29, cx + 0.02, y0 + u + 0.02, TS + 1.08, "metal_dark", "walls")

    gap = (4.0, 6.65)                                         # the external stair arrives here: no parapet
    parapet(hr[0], hr[1], gap[0], hr[1] + PT)
    parapet(gap[1], hr[1], hr[2], hr[1] + PT)                  # north edge, either side of the stair landing (owns both corners)
    railing(hr[0], hr[3] - PT, hr[2], hr[3])                   # south edge (owns both corners)
    parapet(hr[0], hr[1] + PT, hr[0] + PT, 2.0)                # west edge: solid up to the stair, railing along the south wing
    railing(hr[0], 2.0, hr[0] + PT, hr[3] - PT)
    parapet(hr[2] - PT, hr[1] + PT, hr[2], vr[1])              # east edge north of the verandah terrace
    railing(hr[2] - PT, vr[3], hr[2], hr[3] - PT)              # east edge south of the verandah terrace
    # terrace over the verandah: solid parapet on the sides, parapet plus glass balustrade on the front (pieces abut)
    parapet(hr[2], vr[1], vr[2], vr[1] + PT)
    parapet(hr[2], vr[3] - PT, vr[2], vr[3])
    fy0, fy1 = vr[1] + PT, vr[3] - PT
    B.box(vr[2] - PT, fy0, TS, vr[2], fy1, TS + 0.45, "ext_wall", "walls")
    B.box(vr[2] - PT, fy0, TS + 0.45, vr[2], fy1, TS + 0.5, "ext_dado", "walls")
    B.box(vr[2] - 0.1, fy0, TS + 0.5, vr[2] - 0.06, fy1, TS + 1.2, "glass", "glass")
    for y in (fy0, (fy0 + fy1) / 2 - 0.02, fy1 - 0.04):
        B.box(vr[2] - 0.11, y, TS + 0.5, vr[2] - 0.05, y + 0.04, TS + 1.2, "steel", "walls")             # glass clamps
    B.box(vr[2] - 0.11, fy0, TS + 1.2, vr[2] - 0.05, fy1, TS + 1.23, "steel", "walls")
    B.box(vr[2] - PT, vr[1], TS - 0.25, vr[2], vr[3], TS - 0.15, "ext_dado", "walls")                   # grey band under the white fascia
    # upper room set back from the terrace edge (east face flush with the house east edge)
    ux0, uy0, ux1, uy1, uz1 = 5.2, 0.3, hr[2] - 0.02, 4.7, TS + 2.4          # east face 2 cm behind the parapet below: no shared plane
    B.box(ux0, uy0, TS, ux1, uy1, uz1, "ext_wall", "walls")
    B.box(ux1, 1.9, TS, ux1 + 0.03, 3.0, uz1, "ext_dado", "walls")                                      # grey stone-tile panel
    B.box(ux1, 3.85, TS, ux1 + 0.03, 4.6, TS + 2.0, "door_wood", "walls")                                # door
    B.box(ux1 + 0.03, 4.45, TS + 0.85, ux1 + 0.05, 4.48, TS + 1.75, "brass", "walls")                     # long handle
    B.box(5.5, uy0 - 0.03, TS, 6.3, uy0, TS + 2.0, "door_wood", "walls")                                 # door onto the stair landing
    B.box(6.2, uy0 - 0.05, TS + 0.85, 6.23, uy0 - 0.03, TS + 1.75, "brass", "walls")
    B.box(7.2, uy0 - 0.04, TS + 0.9, 7.9, uy0, TS + 1.9, "walnut", "walls")                              # window beside it
    B.box(7.26, uy0 - 0.045, TS + 0.96, 7.84, uy0 - 0.04, TS + 1.84, "glass_blue", "walls")
    B.box(ux0 - 0.1, uy0 - 0.15, uz1, ux1 + 0.75, uy1 + 0.15, uz1 + 0.15, "ext_wall", "walls")         # roof slab with chajja overhang
    B.box(ux1 + 0.6, uy0 - 0.15, uz1 - 0.06, ux1 + 0.75, uy1 + 0.15, uz1, "ext_dado", "walls")        # grey band under its edge
    for c in PLAN["verandah"]["columns"]:                    # timber slats: dark grooves every 0.15 m on all four faces
        for k in range(1, 20):
            z = k * 0.15
            B.box(c[2], c[1] + 0.01, z, c[2] + 0.006, c[3] - 0.01, z + 0.012, "walnut", "walls")
            B.box(c[0] - 0.006, c[1] + 0.01, z, c[0], c[3] - 0.01, z + 0.012, "walnut", "walls")
            B.box(c[0] + 0.01, c[1] - 0.006, z, c[2] - 0.01, c[1], z + 0.012, "walnut", "walls")
            B.box(c[0] + 0.01, c[3], z, c[2] - 0.01, c[3] + 0.006, z + 0.012, "walnut", "walls")
    # stair landing railing (the external stair arrives on the platform roof)
    px0, px1, py = PLAT[0] + 0.05, BW["bs_e"][2] - 0.05, BW["bs_n"][1] + 0.03
    for z in (TS + 0.35, TS + 0.7, TS + 1.05):
        B.box(px0 + 0.002, py + 0.005, z, px1 - 0.002, py + 0.035, z + 0.03, "metal_dark", "walls")
        B.box(px1 - 0.035, py + 0.04, z, px1 - 0.005, -0.1, z + 0.03, "metal_dark", "walls")
    for x in (px0, px0 + 0.8, px0 + 1.6, px1 - 0.04):
        B.box(x, py, TS, x + 0.04, py + 0.04, TS + 1.08, "metal_dark", "walls")
    B.box(9.83, 1.18, 1.75, 9.93, 1.32, 2.0, "charcoal", "walls")                                      # wall light on the stone pier
    B.box(9.93, 1.2, 1.78, 9.95, 1.3, 1.97, "brass", "walls")
    # chajja over the north window W2 (pooja)
    wn = next(w for w in PLAN["windows"] if w["id"] == "w_pooja_n")
    B.box(wn["rect"][0] - 0.1, -0.45, wn["head"] + 0.08, wn["rect"][2] + 0.1, 0.0, wn["head"] + 0.2, "ext_wall", "walls")
    # water tank on the stair-head room
    sh = PLAN["stairs"][0]["shaft"]
    tx, ty, tz = (sh["rect"][0] + sh["rect"][2]) / 2, sh["rect"][1] + 1.6, sh["z1"] + SLAB_T
    B.cyl(tx, ty, tz, tz + 1.0, 0.62, "cab_white", "walls", seg=28)
    B.cyl(tx, ty, tz + 1.0, tz + 1.12, 0.46, "cab_white", "walls", seg=28)
    for dz in (0.30, 0.65):
        B.cyl(tx, ty, tz + dz, tz + dz + 0.04, 0.645, "cab_white", "walls", seg=28)


def build_shell(B):
    build_mass(B)
    build_basement(B)
    build_stair(B)
    build_doors(B)
    build_windows(B)
    build_site(B)
    build_upper(B)
