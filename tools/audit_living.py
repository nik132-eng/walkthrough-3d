"""Resident audit for any plan.json: can a person actually live in this house? (works on every plan the pipeline builds)

usage: audit_living.py PLAN.json [--md OUT.md] [--json OUT.json] [--png OUT.png] [--cell 0.05] [--strict]

A 0.6 m walker (meta.radius) starts at the entry and the audit asks what a resident asks, deterministically, on a 5 cm grid
of the same blocked cells the viewer uses (walls in the body band, windows, closed doors, open door leaves, columns, solid
furniture, stair flights and landings):
  rooms     every room reachable? the way in (rooms passed, doors used, length, narrowest point);
  doors     both sides of every door on walkable floor (an inside door must join two reachable places);
  items     every solid piece of furniture usable: a reachable standing spot within 0.9 m of its front (beds, sofas, wardrobes,
            counters, WCs, basins: the side it faces; pieces without a face: any side);
  windows   reachable from inside within 0.9 m (to open, clean, look out);
  stairs    the foot opens onto reachable floor, the top (landing) height, and what is above (nothing modelled: a note);
  pockets   walkable floor in a room that the walker cannot reach (behind furniture, a closed-off corner), and enclosed
            gaps inside the footprint that belong to no room (a lost corner);
  narrow    bottleneck of every route below 0.66 m (warning; the walker needs 0.64 m);
  architect one storey height everywhere (ceilings, wall tops, door heads, lintel line), stairs to code (riser 100-190 mm, going
            >= 250 mm, 2R+G 550-700 mm, width >= 0.9 m, landing, 2.0 m headroom, handrail above 0.6 m).
Errors (exit 1): unreachable room, unusable door, stair foot not reachable, unreachable item, entry not on floor.
Warnings: narrow route, unreachable window, pocket >= 0.25 m2, gap >= 0.3 m2.
--strict: warnings fail too."""
import argparse
import collections
import json
import math
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

BODY = (0.3, 1.75)
REACH = 0.9
ANY_SIDE = {"chair", "stool", "kerb", "bench", "pouf", "ottoman"}        # a seat tucked to a table is used from any side
DECOR = {"plant", "bucket", "pouf", "rug", "planter", "vase", "stool", "shoe_rack"}      # unreachable = a warning, not an error
NARROW = 0.66


class Grid:
    def __init__(self, plan, cell):
        self.plan = plan
        self.c = cell
        self.R = plan["meta"].get("radius", 0.3)
        slabs = plan.get("floor_slabs") or [[min(q[0] for r in plan["rooms"] for q in r["rects"]) - 0.5,
                                             min(q[1] for r in plan["rooms"] for q in r["rects"]) - 0.5,
                                             max(q[2] for r in plan["rooms"] for q in r["rects"]) + 0.5,
                                             max(q[3] for r in plan["rooms"] for q in r["rects"]) + 0.5]]
        self.slabs = slabs
        self.x0 = min(s[0] for s in slabs) - 0.5
        self.y0 = min(s[1] for s in slabs) - 0.5
        self.w = int(math.ceil((max(s[2] for s in slabs) + 0.5 - self.x0) / cell))
        self.h = int(math.ceil((max(s[3] for s in slabs) + 0.5 - self.y0) / cell))
        self.solid = np.zeros((self.h, self.w), bool)
        self.stair = np.zeros((self.h, self.w), bool)
        self.roomid = np.full((self.h, self.w), -1, np.int16)
        self.slab = np.zeros((self.h, self.w), bool)
        self.build()

    # ---- raster helpers
    def ix(self, x):
        return int(math.floor((x - self.x0) / self.c))

    def iy(self, y):
        return int(math.floor((y - self.y0) / self.c))

    def px(self, i):
        return self.x0 + (i + 0.5) * self.c

    def py(self, j):
        return self.y0 + (j + 0.5) * self.c

    def fill(self, arr, r, v=True, grow=0.0):
        i0, i1 = max(0, self.ix(r[0] - grow)), min(self.w - 1, self.ix(r[2] + grow - 1e-9))
        j0, j1 = max(0, self.iy(r[1] - grow)), min(self.h - 1, self.iy(r[3] + grow - 1e-9))
        if i1 >= i0 and j1 >= j0:
            arr[j0:j1 + 1, i0:i1 + 1] = v

    def segment(self, arr, a, b, grow):
        n = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (self.c * 0.5)))
        for k in range(n + 1):
            t = k / n
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            self.fill(arr, [x, y, x, y], True, grow)

    def build(self):
        p = self.plan
        for s in self.slabs:
            self.fill(self.slab, s)
        for w in p["walls"]:
            if w["z0"] < BODY[1] and w["z1"] > BODY[0]:
                self.fill(self.solid, w["rect"])
        for w in p["windows"]:
            self.fill(self.solid, w["rect"])
        for d in p["doors"]:
            if d["state"] == "closed":
                self.fill(self.solid, d["rect"])
            else:
                self.segment(self.solid, d["hinge"], d["leaf_end"], 0.02)
        for c in p.get("columns", []):
            self.fill(self.solid, c)
        for f in p["furniture"]:
            if f.get("solid"):
                self.fill(self.solid, [f["x"] - f["w"] / 2, f["y"] - f["d"] / 2, f["x"] + f["w"] / 2, f["y"] + f["d"] / 2])
        for st in p.get("stairs", []):
            for r in st["runs"]:
                self.fill(self.stair, r["rect"])
        self.solid |= self.stair
        for k, r in enumerate(p["rooms"]):
            for q in r["rects"]:
                self.fill(self.roomid, q, k)
        # the walker may stand in a room, in a door, or in a strip no wider than a wall between two rooms (nav.js indoor())
        walk = self.roomid >= 0
        walk = ndimage.binary_dilation(walk, iterations=int(round(0.36 / self.c))) & self.slab
        door = np.zeros_like(walk)
        for d in p["doors"]:
            self.fill(door, d["rect"], True, 0.05)
        self.walk = (walk | door) & self.slab
        free_src = self.walk & ~self.solid
        self.dt = ndimage.distance_transform_edt(~self.solid) * self.c
        self.free = free_src & (self.dt >= self.R + 0.02 - 1e-9)

    def cell(self, x, y):
        return self.iy(y), self.ix(x)

    def room_at(self, x, y):
        j, i = self.cell(x, y)
        return int(self.roomid[j, i]) if 0 <= j < self.h and 0 <= i < self.w else -1

    def nearest_free(self, x, y, maxr=2.0):
        j, i = self.cell(x, y)
        best, bd = None, 1e9
        rr = int(maxr / self.c)
        for dj in range(-rr, rr + 1):
            for di in range(-rr, rr + 1):
                jj, ii = j + dj, i + di
                if 0 <= jj < self.h and 0 <= ii < self.w and self.free[jj, ii]:
                    d = dj * dj + di * di
                    if d < bd:
                        best, bd = (jj, ii), d
        return best


def bfs(g, start, free=None):
    """Shortest 8-neighbour path tree from `start` over the free cells: (dist, parent) arrays."""
    free = g.free if free is None else free
    dist = np.full((g.h, g.w), -1.0, np.float32)
    par = np.full((g.h, g.w, 2), -1, np.int32)
    dq = collections.deque([start])
    dist[start] = 0
    nb = [(-1, 0, 1), (1, 0, 1), (0, -1, 1), (0, 1, 1), (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]
    # Dijkstra-ish: plain BFS with 8-neighbours is good enough for lengths (+-4 %); corners cut only through free cells
    while dq:
        j, i = dq.popleft()
        d0 = dist[j, i]
        for dj, di, w in nb:
            jj, ii = j + dj, i + di
            if 0 <= jj < g.h and 0 <= ii < g.w and free[jj, ii] and dist[jj, ii] < 0:
                if dj and di and not (free[j, ii] and free[jj, i]):
                    continue
                dist[jj, ii] = d0 + w * g.c
                par[jj, ii] = (j, i)
                dq.append((jj, ii))
    return dist, par


def trace_path(par, end):
    out = [end]
    while par[out[-1][0], out[-1][1]][0] >= 0:
        out.append(tuple(int(v) for v in par[out[-1][0], out[-1][1]]))
    return out[::-1]


def front_points(f):
    """Where a person stands to use a piece: the face side (or all four sides), as rects 0.9 m deep beyond the piece."""
    x0, y0, x1, y1 = f["x"] - f["w"] / 2, f["y"] - f["d"] / 2, f["x"] + f["w"] / 2, f["y"] + f["d"] / 2
    L = 0.6          # a person stands beside a small piece too: the strip is widened by an arm's length along the face
    sides = {"n": [x0 - L, y0 - REACH, x1 + L, y0], "s": [x0 - L, y1, x1 + L, y1 + REACH],
             "w": [x0 - REACH, y0 - L, x0, y1 + L], "e": [x1, y0 - L, x1 + REACH, y1 + L]}
    face = f.get("face")
    if f["type"] in ANY_SIDE:
        return list(sides.values())
    return [sides[face]] if face in sides else list(sides.values())


def terrace_walk(plan, cell=0.1, R=0.3):
    """Walkable area of the roof terrace reachable from the stair head's door, and the area that is walkable but not reachable."""
    up = plan["upper"]
    slabs = plan["roof_slabs"]
    x0, y0 = min(q[0] for q in slabs), min(q[1] for q in slabs)
    x1, y1 = max(q[2] for q in slabs), max(q[3] for q in slabs)
    w, h = int(math.ceil((x1 - x0) / cell)) + 1, int(math.ceil((y1 - y0) / cell)) + 1
    free = np.zeros((h, w), bool)
    for q in slabs:
        free[int((q[1] - y0) / cell):int((q[3] - y0) / cell) + 1, int((q[0] - x0) / cell):int((q[2] - x0) / cell) + 1] = True
    block = np.zeros_like(free)
    solids = [r for r in up["parapet"]["rects"]] + [wl["rect"] for wl in up["head"]["walls"] if wl["z0"] < up["z"] + 1.75 and wl["z1"] > up["z"] + 0.3]
    for r in solids + [up["head"]["inner"]]:
        block[max(0, int((r[1] - y0 - R) / cell)):int((r[3] - y0 + R) / cell) + 1, max(0, int((r[0] - x0 - R) / cell)):int((r[2] - x0 + R) / cell) + 1] = True
    inner = up["head"]["inner"]
    block[max(0, int((inner[1] - y0) / cell)):int((inner[3] - y0) / cell) + 1, max(0, int((inner[0] - x0) / cell)):int((inner[2] - x0) / cell) + 1] = True
    free &= ~block
    st = next(s for s in plan["stairs"] if s.get("climb"))
    xx, yy = st["climb"]["X"]
    lab, n = ndimage.label(free, structure=np.ones((3, 3)))
    i, j = int((xx - x0) / cell), int((yy - y0) / cell)
    best = None
    for di in range(-4, 5):
        for dj in range(-4, 5):
            a, b = j + dj, i + di
            if 0 <= a < h and 0 <= b < w and lab[a, b]:
                best = lab[a, b]
                break
        if best:
            break
    if not best:
        return 0.0, float(free.sum()) * cell * cell
    reached = float((lab == best).sum()) * cell * cell
    return round(reached, 2), round(float(free.sum()) * cell * cell - reached, 2)


def audit(plan, cell=0.05, paths=True):
    """paths=False: reachability only (no routes, no bottlenecks): about 10x faster, for the repair loop."""
    g = Grid(plan, cell)
    rep = {"errors": [], "warnings": [], "architecture": [], "rooms": [], "doors": [], "items": [], "windows": [], "stairs": [], "pockets": [], "gaps": []}
    err = lambda kind, msg, x=None, y=None: rep["errors"].append({"kind": kind, "msg": msg, "at": None if x is None else [round(x, 2), round(y, 2)]})
    warn = lambda kind, msg, x=None, y=None: rep["warnings"].append({"kind": kind, "msg": msg, "at": None if x is None else [round(x, 2), round(y, 2)]})
    if plan.get("basement"):
        rep["warnings"].append({"kind": "legacy", "msg": "house 1 (basement, own stair, own collision rule) is audited by tools/audit_nav.mjs", "at": None})
        rep["summary"] = None
        return g, rep, None
    ex, ey = plan["meta"].get("entry") or list(plan["views"].values())[0]["pos"]
    s0 = g.nearest_free(ex, ey, 1.5)
    if s0 is None:
        err("entry", f"the entry point ({ex:.2f}, {ey:.2f}) is not on floor a {2 * g.R:.1f} m walker can stand on", ex, ey)
        return g, rep, None
    lab, _n = ndimage.label(g.free, structure=np.ones((3, 3)))        # 8-connected, like the viewer's path grid
    reach = lab == lab[s0]
    dist = par = None
    if paths:
        dist, par = bfs(g, s0)
    g.reach = reach
    g.start = s0
    rooms = plan["rooms"]
    ent_room = None
    j, i = s0
    if g.room_at(g.px(i), g.py(j)) >= 0:
        ent_room = rooms[g.roomid[j, i]]["name"]
    # ---------------- rooms: way in
    door_cells = [(d, np.zeros((g.h, g.w), bool)) for d in plan["doors"]]
    for d, m in door_cells:
        g.fill(m, d["rect"], True, 0.06)
    for k, r in enumerate(rooms):
        inroom = g.roomid == k
        tot = int((inroom & g.free).sum()) * g.c * g.c
        got = int((inroom & reach).sum()) * g.c * g.c
        v = plan["views"].get(r["id"])
        tgt = g.nearest_free(*v["pos"], 1.0) if v else None
        if tgt is None or not reach[tgt]:
            cand = np.argwhere(inroom & reach)
            tgt = tuple(cand[len(cand) // 2]) if len(cand) else None
        info = {"id": r["id"], "name": r["name"], "free_m2": round(tot, 2), "reachable_m2": round(got, 2)}
        if tgt is None or got < min(0.5, 0.5 * tot) or got < 0.15:      # a 1.5 m pooja has 0.5 m2 of standing floor
            info["reachable"] = False
            err("room_unreachable", f"room {r['name']} ({r['id']}): a {2 * g.R:.1f} m walker cannot get in from the entry "
                f"({got:.2f} of {tot:.2f} m2 reachable)", *r["label"])
        elif not paths:
            info["reachable"] = True
        else:
            path = trace_path(par, tgt)
            seq, doors_used, last = [], [], None
            for (jj, ii) in path:
                rid = g.roomid[jj, ii]
                nm = rooms[rid]["name"] if rid >= 0 else None
                if nm and nm != last and (not seq or seq[-1] != nm):
                    seq.append(nm)
                    last = nm
                for d, m in door_cells:
                    if m[jj, ii] and d["id"] not in doors_used:
                        doors_used.append(d["id"])
            width = 2 * float(min(g.dt[jj, ii] for jj, ii in path[::4] or path)) if path else 0
            info.update(reachable=True, route=seq, doors=doors_used, metres=round(float(dist[tgt]), 1),
                        narrowest_m=round(width, 2))
            if width < NARROW and len(path) > 8:
                pj = min(path[::4] or path, key=lambda q: g.dt[q])
                warn("narrow", f"route to {r['name']}: narrowest point {width:.2f} m (< {NARROW} m)", g.px(pj[1]), g.py(pj[0]))
        rep["rooms"].append(info)
    # ---------------- doors: both sides on reachable floor
    for d in plan["doors"]:
        x0, y0, x1, y1 = d["rect"]
        horiz = (x1 - x0) >= (y1 - y0)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        sides = []
        for sg in (-1, 1):
            px, py = (cx, cy + sg * 0.6) if horiz else (cx + sg * 0.6, cy)
            near = g.nearest_free(px, py, 0.5)
            sides.append(near is not None and bool(reach[near]) and
                         math.hypot(g.px(near[1]) - px, g.py(near[0]) - py) < 0.5)
        inside = [g.room_at(cx + (0 if horiz else sg * 0.6), cy + (sg * 0.6 if horiz else 0)) >= 0 for sg in (-1, 1)]
        ok = all(s for s, ins in zip(sides, inside) if ins) and any(sides)
        info = {"id": d["id"], "tag": d.get("tag"), "state": d["state"], "width_m": round(d.get("width", max(x1 - x0, y1 - y0)), 2),
                "usable": bool(ok), "sides_reachable": sides}
        rep["doors"].append(info)
        if not ok:
            err("door_unusable", f"door {d['id']} ({d.get('tag')}): one side is not on floor the walker can reach "
                f"(sides {sides}, inside {inside})", cx, cy)
    # ---------------- items
    bad = 0
    for f in plan["furniture"]:
        if not f.get("solid"):
            continue
        reachable_by = None
        for q in front_points(f):
            sub = reach[max(0, g.iy(q[1])):g.iy(q[3]) + 1, max(0, g.ix(q[0])):g.ix(q[2]) + 1]
            if sub.size and sub.any():
                jj, ii = np.argwhere(sub)[0]
                reachable_by = True
                break
        info = {"id": f["id"], "type": f["type"], "room": f["room"], "usable": bool(reachable_by)}
        rep["items"].append(info)
        if not reachable_by:
            bad += 1
            (warn if f["type"] in DECOR else err)("item_unreachable", f"{f['type']} {f['id']} in {f['room']}: no reachable standing spot within {REACH} m of its "
                f"{'front (' + f['face'] + ')' if f.get('face') else 'sides'}", f["x"], f["y"])
    # ---------------- windows
    for w in plan["windows"]:
        r = w["rect"]
        q = [r[0] - REACH, r[1] - REACH, r[2] + REACH, r[3] + REACH]
        sub = reach[max(0, g.iy(q[1])):g.iy(q[3]) + 1, max(0, g.ix(q[0])):g.ix(q[2]) + 1]
        ok = bool(sub.size and sub.any())
        rep["windows"].append({"id": w["id"], "tag": w.get("tag"), "reachable": ok})
        if not ok:
            warn("window", f"window {w['id']} ({w.get('tag')}) cannot be reached from inside (nothing to stand on within {REACH} m)",
                 (r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
    # ---------------- stairs
    climbs = {st["id"] for st in plan.get("stairs", []) if st.get("climb")}
    for st in plan.get("stairs", []):
        if st["id"].removesuffix("_landing") in climbs and not st.get("climb"):
            rep["stairs"].append({"id": st["id"], "run": "landing", "top_m": None, "note": "part of the climbable stair's box"})
            continue
        if st.get("climb"):                         # a stair people climb to the roof terrace: foot reachable, terrace reachable
            cl = st["climb"]
            ex, ey = cl["E"]
            sub = reach[max(0, g.iy(ey - 0.15)):g.iy(ey + 0.15) + 1, max(0, g.ix(ex - 0.15)):g.ix(ex + 0.15) + 1]
            ok = bool(sub.size and sub.any())
            t_m2, t_unreached = terrace_walk(plan)
            info = {"id": st["id"], "run": "climb", "foot": cl["from"], "foot_reachable": ok, "outside": False, "layout": cl["layout"],
                    "risers": cl["risers"], "riser_mm": round(cl["riser"] * 1000, 1), "going_mm": round(cl["going"] * 1000), "width_m": cl["width"],
                    "winders": cl["winders"], "terrace_m2": t_m2, "rises_m": cl["z1"],
                    "note": f"climbs to the roof terrace ({cl['risers']} risers of {cl['riser'] * 1000:.0f} mm, going {cl['going'] * 1000:.0f} mm"
                            f"{', ' + str(cl['winders']) + ' winders' if cl['winders'] else ''}); {t_m2} m2 to walk on up there"}
            rep["stairs"].append(info)
            if not ok:
                err("stair_foot", f"stair {st['id']}: its foot does not open onto floor the walker can reach", ex, ey)
            if t_m2 < 4.0:
                err("terrace", f"the roof terrace has only {t_m2} m2 to walk on", cl["X"][0], cl["X"][1])
            if t_unreached > 1.0:
                warn("terrace", f"{t_unreached:.1f} m2 of the terrace cannot be walked to from the stair head", cl["X"][0], cl["X"][1])
            continue
        for run in st["runs"]:
            if run["id"] == "landing":
                rep["stairs"].append({"id": st["id"], "run": "landing", "top_m": run.get("h1"), "note": "platform at the top of the flight below"})
                continue
            x0, y0, x1, y1 = run["rect"]
            fr = run["from"]
            foot = {"n": [x0, y0 - REACH, x1, y0], "s": [x0, y1, x1, y1 + REACH], "w": [x0 - REACH, y0, x0, y1], "e": [x1, y0, x1 + REACH, y1]}[fr]
            sub = reach[max(0, g.iy(foot[1])):g.iy(foot[3]) + 1, max(0, g.ix(foot[0])):g.ix(foot[2]) + 1]
            ok = bool(sub.size and sub.any())
            outside = bool(st.get("outside"))
            info = {"id": st["id"], "run": run["id"], "foot": fr, "rises_m": round((run.get("h1") or 0) - (run.get("h0") or 0), 2),
                    "foot_reachable": ok, "outside": outside,
                    "note": "single-storey model: the flight is solid, nothing above the top is built"}
            rep["stairs"].append(info)
            if not ok and not outside:
                err("stair_foot", f"stair {st['id']}: its foot ({fr} end) does not open onto floor the walker can reach", (x0 + x1) / 2, (y0 + y1) / 2)
    # ---------------- pockets: free floor in a room that the walker cannot reach
    lab, n = ndimage.label(g.free & ~reach, structure=np.ones((3, 3)))
    for k in range(1, n + 1):
        m = lab == k
        a = int(m.sum()) * g.c * g.c
        if a >= 0.25 and (g.roomid[m] >= 0).any():
            jj, ii = np.argwhere(m).mean(0)
            rep["pockets"].append({"m2": round(a, 2), "at": [round(g.px(ii), 2), round(g.py(jj), 2)]})
            warn("pocket", f"{a:.2f} m2 of floor in {rooms[int(np.bincount(g.roomid[m][g.roomid[m] >= 0]).argmax())]['name']} cannot be reached "
                 "(closed off by furniture or walls)", g.px(ii), g.py(jj))
    # ---------------- gaps: enclosed ground inside the footprint that is neither a room nor a wall, column, stair, door or window
    cov = (g.roomid >= 0) | g.solid
    for d in plan["doors"]:
        g.fill(cov, d["rect"], True, 0.02)
    empty = g.slab & ~cov
    lab2, n2 = ndimage.label(empty)
    border = set(np.unique(np.concatenate([lab2[0], lab2[-1], lab2[:, 0], lab2[:, -1]])))
    for k in range(1, n2 + 1):
        if k in border:
            continue
        m = lab2 == k
        if (ndimage.binary_dilation(m, iterations=2) & ~g.slab).any():
            continue                                  # open to the ground outside the footprint, not a lost corner
        a = int(m.sum()) * g.c * g.c
        if a >= 0.3:
            jj, ii = np.argwhere(m).mean(0)
            rep["gaps"].append({"m2": round(a, 2), "at": [round(g.px(ii), 2), round(g.py(jj), 2)]})
            warn("gap", f"{a:.2f} m2 enclosed inside the footprint belongs to no room (a lost corner)", g.px(ii), g.py(jj))
    rep["architecture"] = architecture(plan)
    for a in rep["architecture"]:
        if a["severity"] == "error":
            err(a["kind"], a["msg"], *(a["at"] or [None, None]))
        elif a["severity"] == "warning":
            warn(a["kind"], a["msg"], *(a["at"] or [None, None]))
    rep["summary"] = {"rooms": len(rooms), "rooms_reachable": sum(1 for r in rep["rooms"] if r.get("reachable")),
                      "doors": len(rep["doors"]), "doors_usable": sum(1 for d in rep["doors"] if d["usable"]),
                      "items": len(rep["items"]), "items_usable": sum(1 for i in rep["items"] if i["usable"]),
                      "windows": len(rep["windows"]), "windows_reachable": sum(1 for w in rep["windows"] if w["reachable"]),
                      "stairs": len([s for s in rep["stairs"] if s["run"] != "landing"]), "entry_room": ent_room,
                      "errors": len(rep["errors"]), "warnings": len(rep["warnings"])}
    return g, rep, (dist, par)


# ---------------------------------------------------------------------------------------------- architect's checks
RISER_MAX, RISER_MIN = 0.19, 0.10          # NBC 2016 / most codes: riser <= 190 mm for dwellings, comfort 150-180 mm
GOING_MIN, GOING_HARD = 0.25, 0.22         # tread going >= 250 mm (dwelling minimum 250), below 220 mm is a ladder
WIDTH_MIN, WIDTH_HARD = 0.90, 0.75         # flight clear width: 900 mm dwelling minimum
HEADROOM = 2.0                             # clear height above every tread nosing
TOL = 0.03


def architecture(plan):
    """What an architect checks before a drawing is built: one storey height everywhere, aligned lintels, standard stairs.
    Returns [{kind, severity (error|warning|note), msg, at}]."""
    out = []
    add = lambda sev, kind, msg, at=None: out.append({"severity": sev, "kind": kind, "msg": msg, "at": at})
    m = plan["meta"]
    slab, st_ = m.get("slab", 3.0), m.get("slab_t", 0.15)
    under = slab                                         # the roof slab sits on top of it (SLAB .. SLAB + slab_t): its underside
    # ---- heights: one storey height, the same everywhere
    ceil = collections.Counter(round(r["ceiling"], 2) for r in plan["rooms"])
    if len(ceil) > 1:
        top, n = ceil.most_common(1)[0]
        odd = [r["name"] for r in plan["rooms"] if abs(r["ceiling"] - top) > TOL]
        add("warning", "ceiling", f"room ceilings differ: {n} rooms at {top} m, others ({', '.join(odd)}) at "
            f"{sorted(set(round(r['ceiling'], 2) for r in plan['rooms'] if abs(r['ceiling'] - top) > TOL))} m")
    for r in plan["rooms"]:
        if r["ceiling"] > under + TOL:
            add("error", "ceiling", f"{r['name']}: ceiling {r['ceiling']} m is above the roof slab's underside ({under:.2f} m)", r["label"])
    short = [w["id"] for w in plan["walls"] if w["z1"] < min(r["ceiling"] for r in plan["rooms"]) - TOL and w["z0"] <= 0.05]
    if short:
        add("warning", "wall_top", f"{len(short)} walls end below the ceiling (a gap above them): {', '.join(short[:6])}")
    tall = [w["id"] for w in plan["walls"] if w["z1"] > slab + TOL]
    if tall:
        add("warning", "wall_top", f"{len(tall)} walls rise above the roof slab: {', '.join(tall[:6])}")
    heads = collections.Counter(round(d["head"], 2) for d in plan["doors"])
    if len(heads) > 1:
        add("warning", "door_head", f"door heights differ: {dict(heads)} m (lintels should line up)")
    dh = heads.most_common(1)[0][0] if heads else None
    lint = [f"{w.get('tag') or w['id']} ({w['head']})" for w in plan["windows"]
            if dh and abs(w["head"] - dh) > TOL and w["sill"] < 1.5]
    if lint:
        add("warning", "lintel", f"window heads off the door-head line {dh} m: {', '.join(lint[:8])}")
    for w in plan["windows"]:
        if w["head"] > under - 0.1:
            add("error", "window", f"window {w.get('tag') or w['id']} head {w['head']} m reaches the slab", None)
        if w["sill"] < 0.2:
            add("warning", "window", f"window {w.get('tag') or w['id']} sill {w['sill']} m is at the floor (a door?)", None)
    # ---- stairs: riser, going, 2R+G, width, landing, headroom, handrail
    climbs = {st["id"] for st in plan.get("stairs", []) if st.get("climb")}
    for stair in plan.get("stairs", []):
        if stair["id"].removesuffix("_landing") in climbs and not stair.get("climb"):
            continue                                  # the landing belongs to the climbable stair's box
        if stair.get("climb"):
            climb_rules(plan, stair, add)
            continue
        for run in stair["runs"]:
            sid = f"{stair['id']}/{run['id']}"
            x0, y0, x1, y1 = run["rect"]
            along_x = run["from"] in "ew"
            length, width = ((x1 - x0), (y1 - y0)) if along_x else ((y1 - y0), (x1 - x0))
            if run["id"] == "landing":
                if min(length, width) < WIDTH_MIN - 0.05:
                    add("warning", "stair_landing", f"{sid}: landing {length:.2f} x {width:.2f} m is smaller than the {WIDTH_MIN} m stair width (turning space)")
                continue
            n = max(1, int(run.get("treads", 1)))
            rise = (run.get("h1") or 0) - (run.get("h0") or 0)
            riser, going = rise / n, length / n
            if riser > RISER_MAX + 1e-6 or riser < RISER_MIN - 1e-6:
                add("error", "stair_riser", f"{sid}: riser {riser * 1000:.0f} mm (allowed {RISER_MIN * 1000:.0f}-{RISER_MAX * 1000:.0f})")
            if going < GOING_HARD:
                add("error", "stair_going", f"{sid}: tread {going * 1000:.0f} mm is a ladder, not a stair (minimum {GOING_MIN * 1000:.0f})")
            elif going < GOING_MIN - 0.005:
                add("warning", "stair_going", f"{sid}: tread {going * 1000:.0f} mm (dwelling minimum {GOING_MIN * 1000:.0f} mm)")
            if not 0.55 <= 2 * riser + going <= 0.70:
                add("warning", "stair_comfort", f"{sid}: 2 x riser + going = {(2 * riser + going) * 1000:.0f} mm (comfort 550-700 mm)")
            if width < WIDTH_HARD:
                add("error", "stair_width", f"{sid}: width {width:.2f} m (minimum {WIDTH_MIN} m, never under {WIDTH_HARD} m)")
            elif width < WIDTH_MIN - 0.03:
                add("warning", "stair_width", f"{sid}: width {width:.2f} m (dwelling minimum {WIDTH_MIN} m)")
            if not stair.get("outside"):
                head = under - (run.get("h1") or 0)
                if head < HEADROOM:
                    add("error", "stair_headroom", f"{sid}: only {head:.2f} m of headroom at the top (roof slab underside {under:.2f} m, "
                        f"top tread {(run.get('h1') or 0):.2f} m; needs {HEADROOM} m): the flight must pass through a stairwell opening "
                        "in the slab above, which this single-storey model does not have")
                if rise > 0.6:
                    add("warning", "stair_handrail", f"{sid}: rises {rise:.2f} m and no handrail is modelled (needed above 0.6 m, 900 mm high)")
            else:
                if rise > 0.6:
                    add("warning", "stair_handrail", f"{sid}: outside steps rise {rise:.2f} m: handrail needed above 0.6 m")
            if n > 18:
                add("warning", "stair_flight", f"{sid}: {n} risers in one flight (a landing every 12-16 risers)")
    return out


def climb_rules(plan, stair, add):
    """The stair people climb to the roof terrace, checked like an architect would: equal risers within the code, goings on the
    flights and on the walk line of the winders, width, headroom to the stair head's roof and under its lintel, a guard along the
    well, a parapet on every open roof edge, one floor level for the terrace (the top of the roof slab)."""
    cl, up = stair["climb"], plan["upper"]
    sid = f"{stair['id']}/climb"
    zs = sorted(t["z"] for t in cl["treads"])
    steps = [b - a for a, b in zip([0.0] + zs, zs)] + [cl["z1"] - zs[-1]]
    if max(steps) - min(steps) > 0.006:
        add("error", "stair_uneven", f"{sid}: risers differ by {(max(steps) - min(steps)) * 1000:.0f} mm (equal risers: a stumble on the stair)")
    r = cl["riser"]
    if r > RISER_MAX + 1e-6 or r < RISER_MIN - 1e-6:
        add("error", "stair_riser", f"{sid}: riser {r * 1000:.0f} mm (allowed {RISER_MIN * 1000:.0f}-{RISER_MAX * 1000:.0f})")
    g = cl["going"]
    if g < GOING_HARD:
        add("error", "stair_going", f"{sid}: tread {g * 1000:.0f} mm is a ladder, not a stair (minimum {GOING_MIN * 1000:.0f})")
    elif g < GOING_MIN - 0.005:
        add("warning", "stair_going", f"{sid}: tread {g * 1000:.0f} mm (dwelling minimum {GOING_MIN * 1000:.0f} mm)")
    if not 0.55 <= 2 * r + g <= 0.70:
        add("warning", "stair_comfort", f"{sid}: 2 x riser + going = {(2 * r + g) * 1000:.0f} mm (comfort 550-700 mm)")
    if cl["winders"] and cl["winder_walk_going"] < 0.20:
        add("error" if cl["winder_walk_going"] < 0.15 else "warning", "stair_winder",
            f"{sid}: winders only {cl['winder_walk_going'] * 1000:.0f} mm deep on the walk line (200 mm needed)")
    w = cl["width"]
    if w < WIDTH_HARD:
        add("error", "stair_width", f"{sid}: width {w:.2f} m (minimum {WIDTH_MIN} m, never under {WIDTH_HARD} m)")
    elif w < WIDTH_MIN - 0.03:
        add("warning", "stair_width", f"{sid}: width {w:.2f} m (dwelling minimum {WIDTH_MIN} m)")
    top = max(t["z"] for t in cl["treads"])
    if up["head"]["z1"] - top < HEADROOM:
        add("error", "stair_headroom", f"{sid}: only {up['head']['z1'] - top:.2f} m of headroom above the top tread")
    door = up["head"].get("door")
    if door:
        lint = [wl for wl in up["head"]["walls"] if wl["rect"] == door]
        if lint and lint[0]["z0"] - up["z"] < HEADROOM:
            add("error", "stair_headroom", f"{sid}: stair head door only {lint[0]['z0'] - up['z']:.2f} m high")
    if cl["layout"] == "u" and not cl.get("well"):
        add("error", "stair_guard", f"{sid}: a U stair without a guard along its well")
    elif cl["layout"] == "u":
        add("warning", "stair_handrail", f"{sid}: the well has a guard wall; a handrail on the outer wall (900 mm high) is not modelled")
    else:
        add("warning", "stair_handrail", f"{sid}: rises {cl['z1']:.2f} m and no handrail is modelled (needed above 0.6 m, 900 mm high)")
    if abs(up["z"] - (plan["meta"]["slab"] + plan["meta"]["slab_t"])) > 1e-3:
        add("error", "storey_height", f"terrace floor at {up['z']} m is not the top of the roof slab ({plan['meta']['slab'] + plan['meta']['slab_t']:.2f} m)")
    if up["parapet"]["h"] < 0.9:
        add("error", "terrace_edge", f"parapet only {up['parapet']['h']} m high (900 mm needed on a roof edge)")
    # every open edge of the roof carries a parapet
    slabs = plan["roof_slabs"]
    miss = []
    xs = sorted({q[0] for q in slabs} | {q[2] for q in slabs})
    ys = sorted({q[1] for q in slabs} | {q[3] for q in slabs})

    def on_roof(x, y):
        return any(q[0] - 1e-6 <= x <= q[2] + 1e-6 and q[1] - 1e-6 <= y <= q[3] + 1e-6 for q in slabs)

    def guarded(x, y):
        return any(r_[0] - 0.02 <= x <= r_[2] + 0.02 and r_[1] - 0.02 <= y <= r_[3] + 0.02 for r_ in up["parapet"]["rects"])
    for q in slabs:
        for t in range(int((q[2] - q[0]) / 0.25) + 1):
            x = q[0] + t * 0.25
            for y, dy in ((q[1], -0.05), (q[3], 0.05)):
                if not on_roof(x, y + dy) and not guarded(x, y + (0.07 if dy < 0 else -0.07)):
                    miss.append((x, y))
        for t in range(int((q[3] - q[1]) / 0.25) + 1):
            y = q[1] + t * 0.25
            for x, dx in ((q[0], -0.05), (q[2], 0.05)):
                if not on_roof(x + dx, y) and not guarded(x + (0.07 if dx < 0 else -0.07), y):
                    miss.append((x, y))
    if miss:
        add("error", "terrace_edge", f"unguarded roof edge near ({miss[0][0]:.1f}, {miss[0][1]:.1f}) and {len(miss) - 1} more spots")


def narrative(plan, rep):
    L = ["# Living in this house: a resident's walk", ""]
    s = rep.get("summary")
    if not s and rep["warnings"] and rep["warnings"][0]["kind"] == "legacy":
        return "\n".join(L + [rep["warnings"][0]["msg"]]) + "\n"
    if not s:
        return "\n".join(L + ["The entry is not on walkable floor: " + rep["errors"][0]["msg"]])
    L.append(f"You come in at the entry ({s['entry_room'] or 'outside a room'}). {s['rooms_reachable']} of {s['rooms']} rooms can be "
             f"reached, {s['doors_usable']} of {s['doors']} doors are usable, {s['items_usable']} of {s['items']} solid pieces have a "
             f"standing spot, {s['windows_reachable']} of {s['windows']} windows can be reached.")
    L += ["", "## Rooms, in the order you would walk to them", ""]
    for r in sorted(rep["rooms"], key=lambda r: r.get("metres", 1e9)):
        if r.get("reachable"):
            via = " -> ".join(r["route"])
            L.append(f"- **{r['name']}**: {r['metres']} m from the entry, via {via}; doors {', '.join(r['doors']) or 'none'}; "
                     f"narrowest point {r['narrowest_m']} m; {r['reachable_m2']} of {r['free_m2']} m2 of floor reachable.")
        else:
            L.append(f"- **{r['name']}**: NOT REACHABLE ({r['reachable_m2']} of {r['free_m2']} m2).")
    L += ["", "## Items you cannot use", ""]
    bad = [i for i in rep["items"] if not i["usable"]]
    L += [f"- {i['type']} {i['id']} in {i['room']}" for i in bad] or ["- none: every solid piece has a standing spot in front of it."]
    L += ["", "## Stairs", ""]
    for t in rep["stairs"]:
        if t["run"] == "landing":
            L.append(f"- {t['id']}: " + (f"landing platform {t['top_m']} m above the floor." if t.get("top_m") is not None else t["note"] + "."))
        elif t["run"] == "climb":
            L.append(f"- {t['id']}: foot {'reachable' if t['foot_reachable'] else 'NOT reachable'}; {t['note']}.")
        else:
            L.append(f"- {t['id']}: foot at the {t['foot']} end {'reachable' if t['foot_reachable'] else 'NOT reachable'}"
                     f"{' (outside steps)' if t['outside'] else ''}, rises {t['rises_m']} m. {t['note']}.")
    if not rep["stairs"]:
        L.append("- none drawn.")
    L += ["", "## Errors and warnings", ""]
    L += [f"- ERROR {e['kind']}: {e['msg']}" for e in rep["errors"]] + [f"- warning {w['kind']}: {w['msg']}" for w in rep["warnings"]]
    if not rep["errors"] and not rep["warnings"]:
        L.append("- none.")
    return "\n".join(L) + "\n"


def draw(plan, g, rep, path, scale=60):
    """Floor plan: reachable floor green, unreachable free floor red, solids grey, routes to rooms, items by access, errors circled."""
    W, H = g.w, g.h
    k = scale * g.c
    img = Image.new("RGB", (int(W * k), int(H * k)), (250, 250, 250))
    d = ImageDraw.Draw(img, "RGBA")
    P = lambda x, y: ((x - g.x0) * scale, (y - g.y0) * scale)
    ys, xs = np.nonzero(g.free)
    reach = getattr(g, "reach", np.zeros_like(g.free))
    for j, i in zip(ys[::2], xs[::2]):
        x, y = P(g.px(i), g.py(j))
        d.rectangle([x, y, x + k * 2, y + k * 2], fill=(60, 180, 90, 60) if reach[j, i] else (230, 60, 60, 150))
    for w in plan["walls"]:
        d.rectangle([*P(w["rect"][0], w["rect"][1]), *P(w["rect"][2], w["rect"][3])], fill=(50, 50, 50, 255))
    for w in plan["windows"]:
        d.rectangle([*P(w["rect"][0], w["rect"][1]), *P(w["rect"][2], w["rect"][3])], fill=(60, 140, 255, 255))
    for dd in plan["doors"]:
        d.rectangle([*P(dd["rect"][0], dd["rect"][1]), *P(dd["rect"][2], dd["rect"][3])], fill=(60, 200, 90, 255))
        d.line([*P(*dd["hinge"]), *P(*dd["leaf_end"])], fill=(120, 80, 20, 255), width=2)
    bad = {i["id"] for i in rep["items"] if not i["usable"]}
    for f in plan["furniture"]:
        if f.get("solid"):
            col = (230, 0, 0, 255) if f["id"] in bad else (200, 140, 60, 255)
            d.rectangle([*P(f["x"] - f["w"] / 2, f["y"] - f["d"] / 2), *P(f["x"] + f["w"] / 2, f["y"] + f["d"] / 2)], outline=col, width=2)
    for st in plan.get("stairs", []):
        if st.get("climb"):
            for t in st["climb"]["treads"]:
                d.polygon([P(*q) for q in t["poly"]], outline=(150, 0, 200, 255))
            continue
        for r in st["runs"]:
            d.rectangle([*P(r["rect"][0], r["rect"][1]), *P(r["rect"][2], r["rect"][3])], outline=(150, 0, 200, 255), width=3)
    for r in plan["rooms"]:
        d.text(P(r["label"][0] - 0.4, r["label"][1]), r["name"], fill=(20, 40, 120, 255))
    for e in rep["errors"] + rep["warnings"]:
        if e["at"]:
            x, y = P(*e["at"])
            col = (220, 0, 0, 255) if e in rep["errors"] else (230, 150, 0, 255)
            d.ellipse([x - 14, y - 14, x + 14, y + 14], outline=col, width=3)
    ex, ey = plan["meta"].get("entry") or (0, 0)
    x, y = P(ex, ey)
    d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=(0, 0, 0, 255))
    d.text((x + 10, y - 6), "entry", fill=(0, 0, 0, 255))
    img.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Resident audit for a plan.json")
    ap.add_argument("plan")
    ap.add_argument("--md")
    ap.add_argument("--json")
    ap.add_argument("--png")
    ap.add_argument("--cell", type=float, default=0.05)
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    plan = json.loads(pathlib.Path(a.plan).read_text())
    g, rep, _ = audit(plan, a.cell)
    text = narrative(plan, rep)
    print(text)
    if a.md:
        pathlib.Path(a.md).write_text(text)
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rep, indent=1))
    if a.png:
        draw(plan, g, rep, a.png)
    bad = len(rep["errors"]) + (len(rep["warnings"]) if a.strict else 0)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
