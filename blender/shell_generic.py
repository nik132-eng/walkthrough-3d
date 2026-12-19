"""Building shell for a SaaS house (plan.json from tools/generic_plan.py): walls, floors, ceilings, roof slab, plinth,
doors, windows, columns, a plain ground plane, and what auto_trace read from the drawing: stair flights (tread by
tread) and box-window / sunshade projections. Single floor, no basement, verandah or site.

Same method as shell.py (solids minus voids on a compressed grid, only faces between solid and empty cells), without
the house-specific materials and pieces, so shell.py (and the original house's look) stays untouched."""
import bmesh
import numpy as np
from mathutils import Vector

from lib import PLAN

SLAB = PLAN["meta"]["slab"]
SLAB_T = PLAN["meta"]["slab_t"]
GZ = PLAN["meta"]["ground_z"]
ROOMS = PLAN["rooms"]
HOUSE = PLAN["floor_slabs"][0]
WET = {"toilet", "wash"}


def room_at(x, y):
    for r in ROOMS:
        for q in r["rects"]:
            if q[0] <= x <= q[2] and q[1] <= y <= q[3]:
                return r
    return None


def in_rect(x, y, q, pad=0.0):
    return q[0] - pad <= x <= q[2] + pad and q[1] - pad <= y <= q[3] + pad


def shell_grid():
    """The shell as an occupancy grid on the breakpoints of every solid and void: -> (xs, ys, zs, occ)."""
    solids, voids = [], []
    for q in PLAN["floor_slabs"]:
        solids.append((*q, GZ, 0.0))                            # plinth + floor slab: the house stands on it
    for w in PLAN["walls"]:
        z0 = w["z0"] if w["z0"] > 0.3 else min(w["z0"], 0.0)     # a beam traced as a wall hangs from its z0, not the floor
        solids.append((*w["rect"], z0, w["z1"]))
    for h in PLAN["headers"]:
        solids.append((*h["rect"], h["z0"], h["z1"]))
    for r in ROOMS:
        if 0 < r["ceiling"] < SLAB:
            for q in r["rects"]:
                solids.append((*q, r["ceiling"], SLAB))
    for q in PLAN["roof_slabs"]:
        solids.append((*q, SLAB, SLAB + SLAB_T))
    for c in PLAN.get("columns", []):
        solids.append((*c, 0.0, SLAB))
    for w in PLAN["windows"]:
        voids.append((*w["rect"], w["sill"], w["head"]))
    UP = PLAN.get("upper")
    if UP:                                                      # the roof terrace: stairwell, parapet, the stair head
        for r in UP["parapet"]["rects"]:
            solids.append((*r, SLAB + SLAB_T, SLAB + SLAB_T + UP["parapet"]["h"]))
        for w in UP["head"]["walls"]:
            solids.append((*w["rect"], w["z0"], w["z1"]))
        hr = UP["head"]["roof"]
        solids.append((*hr["rect"], hr["z0"], hr["z1"]))
        voids.append((*UP["opening"], 2.2, SLAB + SLAB_T))      # the stair comes up through the slab (and any ceiling there)

    xs = sorted({round(v, 4) for b in solids + voids for v in (b[0], b[2])})
    ys = sorted({round(v, 4) for b in solids + voids for v in (b[1], b[3])})
    zs = sorted({round(v, 4) for b in solids + voids for v in (b[4], b[5])} | {0.9, 1.45, 2.1, GZ})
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
    return xs, ys, zs, occ


def build_shell(B):
    xs, ys, zs, occ = shell_grid()
    UP = PLAN.get("upper")
    quads = {}

    def emit(group, mat, pts, n):
        quads.setdefault((group, mat), []).append((pts, n))

    nx, ny, nz = occ.shape
    for i in range(nx):
        for j in range(ny):
            for k in range(nz):
                if not occ[i, j, k]:
                    continue
                x0, x1, y0, y1, z0, z1 = xs[i], xs[i + 1], ys[j], ys[j + 1], zs[k], zs[k + 1]
                cx, cy, cz = (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2
                if k == nz - 1 or not occ[i, j, k + 1]:                       # +z
                    pts = [(x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (x0, y0, z1)]
                    if abs(z1) < 1e-6:
                        r = room_at(cx, cy)
                        emit("fc", r["floor"] if r else "floor_main" if in_rect(cx, cy, HOUSE) else "floor_out", pts, (0, 0, 1))
                    elif UP and abs(z1 - (SLAB + SLAB_T)) < 1e-6:
                        emit("fc", "floor_out", pts, (0, 0, 1))                 # the roof terrace people walk on
                    elif UP and z1 <= SLAB + SLAB_T + UP["parapet"]["h"] + 1e-6:
                        emit("walls", "stone_sill", pts, (0, 0, 1))             # parapet coping, seen from the terrace
                    elif z1 >= SLAB + SLAB_T - 1e-6:
                        emit("occ", "roof", pts, (0, 0, 1))
                    else:
                        emit("walls", "stone_sill", pts, (0, 0, 1))
                if k > 0 and not occ[i, j, k - 1]:                              # -z
                    pts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)]
                    emit("fc", "ceiling" if z0 >= 2.39 else "wall", pts, (0, 0, -1))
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
                    if cz < 0:
                        mat = "ext_dado"                                        # plinth
                    elif cz >= SLAB + SLAB_T and r is None:
                        mat = "ext_wall"                                        # parapet and stair head, seen from the terrace
                    elif r is None:
                        mat = "wall" if in_rect(px, py, HOUSE, -0.02) else "ext_wall"
                    elif r.get("type") in WET and cz < 2.1:
                        mat = "tile_wall"
                    elif r.get("type") == "kitchen" and 0.9 <= cz <= 1.45:
                        mat = "backsplash"
                    else:
                        mat = "wall"
                    emit("walls", mat, pts, (n[0], -n[1], 0))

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


def horizontal(rect):
    return (rect[2] - rect[0]) > (rect[3] - rect[1])


def build_doors(B):
    entry = PLAN["meta"].get("entry_door")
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

        def along(s):
            return (a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s)
        if d["id"] == entry:
            B.obox(along(0.84), along(0.87), 0.12, 0.85, 1.55, "brass")
        else:
            B.obox(along(0.82), along(0.92), 0.10, 0.99, 1.02, "brass")


def build_windows(B):
    for w in PLAN["windows"]:
        x0, y0, x1, y1 = w["rect"]
        s, h = w["sill"], w["head"]
        f, dep = 0.045, 0.07
        hz = horizontal(w["rect"])
        fm = "walnut"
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
        n = max(1, round((a1 - a0) / 0.65))
        for k in range(1, n):
            u = a0 + k * (a1 - a0) / n
            bar(u - 0.02, u + 0.02, s, h)
        if hz:
            B.quad([(x0, c, s), (x1, c, s), (x1, c, h), (x0, c, h)], "glass", "glass")
        else:
            B.quad([(c, y0, s), (c, y1, s), (c, y1, h), (c, y0, h)], "glass", "glass")


def build_ground(B, margin=8.0):
    """Lawn around the plinth (unbaked group `land`, so it costs no lightmap)."""
    x0, y0, x1, y1 = HOUSE
    X0, Y0, X1, Y1 = x0 - margin, y0 - margin, x1 + margin, y1 + margin
    for q in ((X0, Y0, X1, y0), (X0, y1, X1, Y1), (X0, y0, x0, y1), (x1, y0, X1, y1)):
        B.box(q[0], q[1], GZ - 0.05, q[2], q[3], GZ, "grass", "land")


def stair_treads(run, gz=GZ):
    """Boxes (x0, y0, z0, x1, y1, z1), Builder.box's order, for one flight: n treads climbing away from run["from"], h0 -> h1. Steps that
    start at or below the floor are solid down to their base; a flight that starts higher keeps 0.2 m of waist, so
    the space under it stays open."""
    x0, y0, x1, y1 = run["rect"]
    n = max(1, int(run["treads"]))
    h0, h1 = run["h0"], run["h1"]
    base = gz if h0 < 0 else 0.0
    out = []
    for k in range(n):
        z = h0 + (h1 - h0) * (k + 1) / n
        a, b = k / n, (k + 1) / n
        fr = run["from"]
        if fr == "w":
            q = (x0 + (x1 - x0) * a, y0, x0 + (x1 - x0) * b, y1)
        elif fr == "e":
            q = (x1 - (x1 - x0) * b, y0, x1 - (x1 - x0) * a, y1)
        elif fr == "n":
            q = (x0, y0 + (y1 - y0) * a, x1, y0 + (y1 - y0) * b)
        else:
            q = (x0, y1 - (y1 - y0) * b, x1, y1 - (y1 - y0) * a)
        z0 = base if h0 <= 0.01 else max(base, z - 0.2)
        out.append((q[0], q[1], z0, q[2], q[3], z))
    return out


def build_climb(B, st):
    """A stair people can climb (plan.json stair["climb"], tools/stair_climb.py): every tread is a prism from the floor up to
    its top (a masonry stair), the well between the two flights of a U is a guard wall 0.9 m above the treads beside it."""
    cl = st["climb"]
    mat = "stone_sill"
    for t in cl["treads"]:
        B.prism([tuple(p) for p in t["poly"]], 0.0, t["z"], mat, "walls")
    if cl.get("well"):
        wx0, wy0, wx1, wy1 = cl["well"]
        vert = cl["from"] in "ns"                                    # the flights run along y when the foot is north or south
        fl = lambda f: [t for t in cl["treads"] if t["flight"] == f]

        def rng(t):
            xs, ys = [p[0] for p in t["poly"]], [p[1] for p in t["poly"]]
            return (min(ys), max(ys)) if vert else (min(xs), max(xs))
        for a in fl("A"):
            lo, hi = rng(a)
            mid = (lo + hi) / 2
            zb = max([b["z"] for b in fl("B") if rng(b)[0] <= mid <= rng(b)[1]] or [0.0])
            top = max(a["z"], zb) + 0.9
            if vert:
                B.box(wx0, lo, 0.0, wx1, hi, top, "wall", "walls")
            else:
                B.box(lo, wy0, 0.0, hi, wy1, top, "wall", "walls")


def build_stairs(B):
    climbs = {st["id"] for st in PLAN.get("stairs", []) if st.get("climb")}
    for st in PLAN.get("stairs", []):
        if st.get("climb"):
            build_climb(B, st)
            continue
        if st["id"].removesuffix("_landing") in climbs:               # the landing is part of the climbable box
            continue
        for run in st["runs"]:
            mat = "step_stone" if st.get("outside") else "stone_sill"
            if run["id"] == "landing":                      # a platform: solid from the floor to the top of the flight below
                x0, y0, x1, y1 = run["rect"]
                B.box(x0, y0, GZ if run["h1"] < 0 else 0.0, x1, y1, run["h1"], mat, "walls")
                continue
            for q in stair_treads(run):
                B.box(*q, mat, "walls")


def build_projections(B, t=0.1):
    """Box windows / sunshades: a slab at the window head height over the projection's footprint."""
    for p in PLAN.get("projections", []):
        x0, y0, x1, y1 = p["rect"]
        heads = [w["head"] for w in PLAN["windows"] if w["rect"][0] < x1 + 0.3 and x0 - 0.3 < w["rect"][2]
                 and w["rect"][1] < y1 + 0.3 and y0 - 0.3 < w["rect"][3]]
        z = max(heads) if heads else PLAN["meta"].get("door_head", 2.1)
        B.box(x0, y0, z, x1, y1, z + t, "ext_accent", "walls")


def build(B):
    build_shell(B)
    build_doors(B)
    build_windows(B)
    build_stairs(B)
    build_projections(B)
    build_ground(B)
