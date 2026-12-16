"""Rule-based furniture templates (M4). Furnishes each room from its polygon, doors and windows and returns items in the
format design_src used to hand-author: id, room, type, h, face, z0, solid, [extras], x, y, w, d (metres, plan frame;
`face` is the way a piece looks, w and d are its x and y extents).

A template is a function of one Room. It finds walls (Edge: u runs along the wall, v away from it) and the doors, windows
and openings in them, then stands pieces against a wall or relative to a piece already placed. design_src.OVERRIDES patch
single items by id as they are created, so pieces positioned from a patched one (bedsides from the bed, chairs from the
table, a mirror from its console) follow it.

usage: furnish.py [--diff [plan.json]]
  places the house from design_src (ROOMS + OVERRIDES), runs check_rules on the result and prints the failing rooms only
  (exit 1 if any). --diff also lists what differs from plan.json (default data/plan.json): pieces moved more than 3 cm,
  resized, turned, added or removed."""
import json
import math
import pathlib
import re
import sys
from collections import namedtuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from check_rules import BLOCK_FRAC, OPEN, overlap, rect as item_rect, solid, swing_hits  # noqa: E402  (stdlib only until run())

GAP = 0.015          # m between a piece and the wall behind it
TOUCH = 0.03         # m: a wall, door or window rect this close to an edge line belongs to that edge
AISLE = 0.6          # m clear beside a bed, both sides
FOOT = 0.9           # m of room wanted beyond the foot of a bed
LANDING = 0.99       # m kept clear in front of an outside door
OPP = dict(n="s", s="n", e="w", w="e")      # opposite side; also the way a piece with its back to a wall looks
# M5: loose pieces standing on the floor that a client may move in the viewer's Rearrange mode. Everything else (kitchen
# counters, wardrobes, sanitary ware, the mandir, wall-mounted and ceiling pieces, rugs, curtains) stays fixed.
# viewer/src/rearrange.js holds the same list as a fallback for bundles packed before the flag existed (keep them equal;
# tools/test_furnish.py checks it).
MOVABLE = {"bed", "sofa", "armchair", "chair", "coffee_table", "side_table", "dining_table", "bedside", "pouf", "bench",
           "plant", "floor_lamp", "dresser", "tv_unit", "console", "clothes_rack"}


def movable(typ, z0):
    return typ in MOVABLE and z0 == 0
Span = namedtuple("Span", "lo hi kind ref")  # kind: wall | window | door | open

BEDS = {   # W across, D head to foot, rug (along the bed, across it); the bedroom's wide headboard spans both bedsides
    "queen": dict(W=1.682, D=2.039, headboard_w=2.9, rug=(1.953, 2.419)),
    "king": dict(W=1.801, D=2.039, headboard_w=1.86, tall=True, rug=(2.061, 2.604)),
}


def area(q):
    return (q[2] - q[0]) * (q[3] - q[1])


def ctr(cx, cy, w, d):
    return (cx - w / 2, cy - d / 2, cx + w / 2, cy + d / 2)


def grow(r, m):
    return (r[0] - m, r[1] - m, r[2] + m, r[3] + m)


def centre(r):
    return ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)


def seg(a, n, s):
    """Interval of length n starting at a and running in direction s (+1 up, -1 down)."""
    return (a, a + n) if s > 0 else (a - n, a)


def rect_dist(p, r):
    return math.hypot(max(r[0] - p[0], 0, p[0] - r[2]), max(r[1] - p[1], 0, p[1] - r[3]))


class Item(dict):
    @property
    def r(self):
        return item_rect(self)


class Edge:
    """A straight piece of a room's boundary: the wall on side `name` of rect q, between lo and hi along it."""

    def __init__(self, room, name, q, lo=None, hi=None):
        self.room, self.name, self.q = room, name, q
        self.horiz = name in "ns"
        a, b = (q[0], q[2]) if self.horiz else (q[1], q[3])
        self.lo, self.hi = (a if lo is None else lo), (b if hi is None else hi)
        self.line = {"n": q[1], "s": q[3], "w": q[0], "e": q[2]}[name]
        self.sign = 1 if name in "nw" else -1       # +1: v grows with the plan coordinate
        self.face = OPP[name]
        self._spans = None

    length = property(lambda s: s.hi - s.lo)
    mid = property(lambda s: (s.lo + s.hi) / 2)
    depth = property(lambda s: (s.q[3] - s.q[1]) if s.horiz else (s.q[2] - s.q[0]))      # room extent away from this wall

    def at(self, v):
        """Plan coordinate (y for n/s walls, x for e/w walls) at distance v from the wall."""
        return self.line + self.sign * v

    def box(self, u0, u1, v0, v1):
        n = self.name
        if n == "n":
            return (u0, self.line + v0, u1, self.line + v1)
        if n == "s":
            return (u0, self.line - v1, u1, self.line - v0)
        if n == "w":
            return (self.line + v0, u0, self.line + v1, u1)
        return (self.line - v1, u0, self.line - v0, u1)

    def rect(self, a, b, depth, gap=GAP):
        """Footprint of a piece with its back to the wall: along a..b, `depth` thick, `gap` off the wall."""
        return self.box(a, b, gap, gap + depth)

    def uv(self, r):
        n = self.name
        if n == "n":
            return r[0], r[2], r[1] - self.line, r[3] - self.line
        if n == "s":
            return r[0], r[2], self.line - r[3], self.line - r[1]
        if n == "w":
            return r[1], r[3], r[0] - self.line, r[2] - self.line
        return r[1], r[3], self.line - r[2], self.line - r[0]

    def pt(self, u, v=0.0):
        b = self.box(u, u, v, v)
        return (b[0], b[1])

    @property
    def spans(self):
        if self._spans is None:
            self._spans = self.room.spans_of(self)
        return self._spans

    def span_at(self, u):
        return next((s for s in self.spans if s.lo <= u <= s.hi), self.spans[-1])

    def of_kind(self, kind):
        return [s for s in self.spans if s.kind == kind]

    def widest(self, *kinds):
        return max([s.hi - s.lo for s in self.spans if s.kind in kinds] + [0.0])


class Room:
    def __init__(self, plan, rid, prefix, ov, items):
        self.plan, self.id, self.prefix, self.ov, self.items = plan, rid, prefix, ov, items
        room = next(r for r in plan["rooms"] if r["id"] == rid)
        self.rects = [tuple(q) for q in room["rects"]]
        self.main = max(self.rects, key=area)
        self.ceiling = room["ceiling"]
        self.by_id = {}
        veranda = plan.get("verandah") or {}
        self.walls = [w["rect"] for w in plan["walls"] if w["z0"] <= 1.0 and w["z1"] >= 0.5]
        self.walls += list(veranda.get("columns", [])) + [q["rect"] for q in veranda.get("parapets", [])]
        self.edges = self._edges()
        doors = {}
        for e in self.edges:
            for s in e.of_kind("door"):
                doors[s.ref["id"]] = s.ref
        self.doors = list(doors.values())
        # the entrance is the widest door; narrower ones lead to an attached toilet or a store
        self.door = max(self.doors, key=lambda d: d["width"]) if self.doors else None
        self.entry = centre(self.door["rect"]) if self.door else centre(self.main)
        self.stair = []                                       # stair runs as check_rules sees them (low headroom part only for the upper)
        for st in plan.get("stairs", []):
            for run in st["runs"]:
                r = list(run["rect"])
                if run["id"] == "upper":
                    r[1] = st["headroom_block_from_y"]
                self.stair.append(tuple(r))
            cl = st.get("climb")
            if cl:                                            # a stair people climb: keep its foot free (a 1 m deep patch in front of the first tread)
                en, E = cl["enter_line"], cl["E"]
                mx, my = (en[0][0] + en[1][0]) / 2, (en[0][1] + en[1][1]) / 2
                dx, dy = E[0] - mx, E[1] - my
                n = math.hypot(dx, dy) or 1.0
                dx, dy = dx / n, dy / n
                if abs(dx) < 0.5:                                 # the foot faces north or south
                    x0, x1 = min(en[0][0], en[1][0]) - 0.05, max(en[0][0], en[1][0]) + 0.05
                    y0, y1 = sorted((my, my + dy))
                else:
                    y0, y1 = min(en[0][1], en[1][1]) - 0.05, max(en[0][1], en[1][1]) + 0.05
                    x0, x1 = sorted((mx, mx + dx))
                self.stair.append((x0, y0, x1, y1))
        obs = [tuple(o) for o in self.walls + list(plan.get("columns", []))] + self.stair
        self.fixed = [o for o in obs if any(min(o[2], q[2]) - max(o[0], q[0]) > 0.03 and min(o[3], q[3]) - max(o[1], q[1]) > 0.03 for q in self.rects)]

    # ------------------------------------------------------------ boundary
    def _edges(self):
        """Boundary pieces of the polygon: each side of each rect minus the parts another rect of the room continues across."""
        out = []
        for q in self.rects:
            for name in "nesw":
                e = Edge(self, name, q)
                cover = []
                for p in self.rects:
                    if p is q:
                        continue
                    if name == "n" and p[3] >= e.line - 0.01 and p[1] < e.line - 0.01:
                        cover.append((p[0], p[2]))
                    elif name == "s" and p[1] <= e.line + 0.01 and p[3] > e.line + 0.01:
                        cover.append((p[0], p[2]))
                    elif name == "w" and p[2] >= e.line - 0.01 and p[0] < e.line - 0.01:
                        cover.append((p[1], p[3]))
                    elif name == "e" and p[0] <= e.line + 0.01 and p[2] > e.line + 0.01:
                        cover.append((p[1], p[3]))
                pieces = [(e.lo, e.hi)]
                for a, b in cover:
                    pieces = [x for (u, v) in pieces for x in ((u, min(v, a)), (max(u, b), v)) if x[1] - x[0] > 0.05]
                out += [Edge(self, name, q, u, v) for u, v in pieces]
        return out

    def side(self, q, name):
        """The whole side `name` of rect q as one Edge (also where another rect of the room continues across it)."""
        return Edge(self, name, q)

    def spans_of(self, e):
        def mark(r):
            lo, hi = (r[1], r[3]) if e.horiz else (r[0], r[2])      # extent across the wall line
            a, b = (r[0], r[2]) if e.horiz else (r[1], r[3])
            return (a, b) if lo - TOUCH <= e.line <= hi + TOUCH and min(b, e.hi) - max(a, e.lo) > 0.005 else None

        marks = []
        for kind, rects in (("wall", [(None, w) for w in self.walls]),
                            ("door", [(d, d["rect"]) for d in self.plan["doors"]]),
                            ("window", [(w, w["rect"]) for w in self.plan["windows"]])):
            for ref, r in rects:
                m = mark(r)
                if m:
                    marks.append((m[0], m[1], kind, ref))
        cuts = sorted({e.lo, e.hi} | {min(max(v, e.lo), e.hi) for m in marks for v in m[:2]})
        out = []
        for a, b in zip(cuts, cuts[1:]):
            if b - a < 1e-6:
                continue
            hit = [m for m in marks if m[0] <= (a + b) / 2 <= m[1]]
            kind, ref = "open", None
            for k in ("door", "window", "wall"):
                h = next((m for m in hit if m[2] == k), None)
                if h:
                    kind, ref = k, h[3]
                    break
            if out and out[-1].kind == kind and out[-1].ref is ref:
                out[-1] = out[-1]._replace(hi=b)
            else:
                out.append(Span(a, b, kind, ref))
        return out

    def longest_wall(self, edges=None):
        """The edge holding the longest bare wall span (no door, window or opening)."""
        return max(edges or self.edges, key=lambda e: e.widest("wall"))

    def door_edge(self):
        """The wall holding the entrance (the widest door)."""
        return next((e for e in self.edges if any(s.ref is self.door for s in e.of_kind("door"))), None)

    def entrance_edge(self, template):
        """door_edge() for a template that lays the room out from its door; a room without a door (a traced draft that
        missed it) cannot be laid out that way: ValueError, so the caller leaves the room empty with this reason."""
        e = self.door_edge()
        if e is None:
            raise ValueError(f"{template}: room {self.id} has no door on its walls (trace its door)")
        return e

    def doors_of(self, q):
        return [s.ref for n in "nesw" for s in self.side(q, n).of_kind("door")]

    # ------------------------------------------------------------ searching a wall
    def blockers(self):
        return list(self.fixed) + [f.r for f in self.items if f["room"] == self.id and solid(f)]

    def clear(self, e, depth, h, margin=0.0, typ="", step=0.01):
        """Intervals (a, b) along e where a piece `depth` deep and `h` tall can stand: on bare wall, or under a window it
        would not hide, outside every door swing (grown by `margin`), clear of fixed things and of solids placed before."""
        zones = []
        for d in self.doors:
            hx, hy = d["hinge"]
            w = d["width"] + margin
            zones.append((d, (hx - w, hy - w, hx + w, hy + w)))
        blockers = self.blockers()
        out, start = [], None
        for i in range(max(1, int(round(e.length / step)))):
            a, b = e.lo + i * step, min(e.lo + (i + 1) * step, e.hi)
            s = e.span_at((a + b) / 2)
            ok = s.kind == "wall" or (s.kind == "window" and (typ in OPEN or h <= s.ref["sill"] + BLOCK_FRAC * (s.ref["head"] - s.ref["sill"])))
            if ok:
                r = e.rect(a, b, depth)
                g = grow(r, margin)
                ok = not any(overlap(r, o) for o in blockers) and not any(overlap(g, z) and swing_hits(d, g) for d, z in zones)
            if ok and start is None:
                start = a
            if not ok and start is not None:
                out.append((start, a))
                start = None
        if start is not None:
            out.append((start, e.hi))
        return out

    def run(self, e, depth, h, length, margin=0.0, lo=None, hi=None, off=GAP):
        """A piece up to `length` long against e (within lo..hi if given), starting `off` from the end of the wall that is
        farthest from the entrance. Returns (u0, u1) or None."""
        lo = e.lo if lo is None else max(lo, e.lo)
        hi = e.hi if hi is None else min(hi, e.hi)
        ivs = [(max(a, lo), min(b, hi)) for a, b in self.clear(e, depth, h, margin)]
        ivs = [i for i in ivs if i[1] - i[0] > 0.05]
        if not ivs:
            return None
        far = max((lo, hi), key=lambda u: math.dist(e.pt(u), self.entry))
        a, b = min(ivs, key=lambda i: min(abs(i[0] - far), abs(i[1] - far)))
        if far == lo:
            u0 = a + (off if a <= lo + 1e-6 else 0.0)
            return u0, min(u0 + length, b)
        u1 = b - (off if b >= hi - 1e-6 else 0.0)
        return max(a, u1 - length), u1

    def room_beside(self, e, u, direction, width, depth=0.087):
        """How much of `width` is free of tall solids going `direction` (+1/-1) along e from u, within `depth` of the wall."""
        out = width
        for f in self.items:
            if f["room"] != self.id or not solid(f) or f["h"] < 1.2:
                continue
            u0, u1, v0, v1 = e.uv(f.r)
            if v0 >= depth:
                continue
            if direction > 0 and u1 > u:
                out = min(out, u0 - 0.011 - u)
            elif direction < 0 and u0 < u:
                out = min(out, u - u1 - 0.011)
        return max(out, 0.0)

    def open_spot(self, step=0.05):
        """The point of the main rect with the most clear floor around it (walls, fixed things, solids placed before)."""
        q, obs = self.main, self.blockers()
        best, at = -1.0, None
        x = q[0]
        while x <= q[2]:
            y = q[1]
            while y <= q[3]:
                d = min([x - q[0], q[2] - x, y - q[1], q[3] - y] + [rect_dist((x, y), o) for o in obs])
                if d > best:
                    best, at = d, (x, y)
                y += step
            x += step
        return at

    # ------------------------------------------------------------ placing
    def add(self, name, typ, rect, face="s", h=0.0, z0=0.0, solid_=None, **extra):
        iid = f"{self.prefix}_{name}"
        if iid in self.by_id:
            raise ValueError(f"duplicate item id {iid}")
        if solid_ is None:
            solid_ = z0 < 1.7 and z0 + h > 0.3         # same default as design_src.F: reaches below 1.7 m and above 0.3 m
        x0, y0, x1, y1 = rect
        it = Item(id=iid, room=self.id, type=typ, h=h, face=face, z0=z0, solid=solid_, movable=movable(typ, z0))
        it.update(extra)
        it.update(x=round((x0 + x1) / 2, 3), y=round((y0 + y1) / 2, 3), w=round(x1 - x0, 3), d=round(y1 - y0, 3))
        patch = self.ov.pop(iid, None)
        skip = False
        if patch:
            patch = dict(patch)
            if "rect" in patch:
                x0, y0, x1, y1 = patch.pop("rect")
                patch.update(x=round((x0 + x1) / 2, 3), y=round((y0 + y1) / 2, 3), w=round(x1 - x0, 3), d=round(y1 - y0, 3))
            skip = patch.pop("skip", False)
            it.update(patch)
            if "movable" not in patch:
                it["movable"] = movable(it["type"], it["z0"])
        self.by_id[iid] = it
        if not skip:
            self.items.append(it)
        return it


# ====================================================================================================== shared pieces
def ceiling_fan(R, cx, cy):
    h = 0.5 if R.ceiling > 2.9 else 0.32
    return R.add("fan", "fan", ctr(cx, cy, 1.302, 1.302), h=h, z0=round(R.ceiling - h, 2), solid_=False)


def dress_windows(R, head=None):
    """Curtains (two panels and a rod) on every window of the room, a blind on a window behind a bed head.
    Returns the curtained windows as (edge, span)."""
    curtained = []
    for e in R.edges:
        for s in e.of_kind("window"):
            if s.ref["sill"] > 1.2:                                  # a ventilator
                continue
            if head is not None and e.name == head.name and e.q == head.q:
                R.add("blind", "blind", e.rect(s.lo - 0.065, s.hi + 0.065, 0.043, 0.011), e.face, h=0.45, z0=1.72, solid_=False)
                continue
            wa = R.room_beside(e, s.lo, -1, 0.293)
            wb = R.room_beside(e, s.hi, 1, 0.293)
            n = str(len(curtained) + 1) if curtained else ""
            R.add(f"rod{n}", "curtain_rod", e.rect(s.lo - wa - 0.065, s.hi + wb + 0.065, 0.043, 0.033), e.face, h=0.03, z0=2.56, solid_=False)
            R.add(f"curtain{n}_a", "curtain", e.rect(s.lo - wa, s.lo, 0.076, 0.011), e.face, h=2.5, z0=0.05, solid_=False)
            R.add(f"curtain{n}_b", "curtain", e.rect(s.hi, s.hi + wb, 0.076, 0.011), e.face, h=2.5, z0=0.05, solid_=False)
            curtained.append((e, s))
    return curtained


# ====================================================================================================== templates
def bedroom(R, bed="queen", extras=()):
    """Bed head on the wall farthest from the door (no door in it, 0.6 m beside the bed, room for the foot), centred under
    a window as wide as the bed or slid clear of a narrower one. Bedsides with lamps, the wardrobe on the opposite wall in
    the corner away from the door, rug, fan, AC, art, curtains or blind. extras: plant, bench, dresser, armchair."""
    p = BEDS[bed]
    W, D = p["W"], p["D"]
    heads = [e for e in R.edges if e.length >= W + 2 * AISLE and not e.of_kind("door") and e.depth >= D + FOOT]
    if not heads:
        raise ValueError(f"no wall is long enough for a {W} m bed with {AISLE} m beside it and {FOOT} m at the foot")
    head = max(heads, key=lambda e: math.dist(e.pt(e.mid), R.entry))
    c = head.mid
    wins = head.of_kind("window")
    wide = next((s for s in wins if s.hi - s.lo >= W - 0.02), None)
    if wide:
        c = (wide.lo + wide.hi) / 2
    else:
        for s in wins:
            if s.lo - 0.1 < c + W / 2 and c - W / 2 < s.hi + 0.1:      # a narrow window must not hide behind the headboard:
                c = s.hi + 0.054 + W / 2 if (s.lo + s.hi) / 2 < head.mid else s.lo - 0.054 - W / 2    # slide away from it
    ra, rw = p["rug"]
    R.add("rug", "rug", head.box(c - rw / 2, c + rw / 2, 0.933, 0.933 + ra), h=0.012, pattern="plain")
    bd = R.add("bed", "bed", head.rect(c - W / 2, c + W / 2, D), head.face, h=0.95, **{k: p[k] for k in ("headboard_w", "tall") if k in p})
    b0, b1, _, bv1 = head.uv(bd.r)
    for k, lo in (("a", b0 - 0.054 - 0.456), ("b", b1 + 0.054)):
        t = R.add(f"side_{k}", "bedside", head.rect(lo, lo + 0.456, 0.456), head.face, h=0.5)
        R.add(f"lamp_{k}", "table_lamp", ctr(*centre(t.r), 0.261, 0.261), h=0.42, z0=0.5, solid_=False)
    opp = R.side(head.q, OPP[head.name])
    fit = R.run(opp, 0.586, 2.3, 2.15, margin=0.25)                  # keep 0.25 m clear of the door's swing
    if fit:
        R.add("wardrobe", "wardrobe", opp.rect(fit[0], fit[1], 0.586), opp.face, h=2.3)
    fx, fy = head.pt(c, head.depth / 2)
    ceiling_fan(R, fx, fy)
    perp = [R.side(head.q, n) for n in ("ns" if not head.horiz else "ew")]
    side = next((e for e in perp if e.of_kind("window") and not e.of_kind("door")), None) or next(e for e in perp if not e.of_kind("door"))
    if any(s.hi > b0 + 0.05 and s.lo < b1 - 0.05 for s in wins):    # a window behind the bed: art goes on the side wall
        u = head.at(0.933)
        a, b = seg(u, 0.9, head.sign)
        R.add(f"art_{side.name}", "wall_art", side.rect(a, b, 0.032, 0.011), side.face, h=0.6, z0=1.2, solid_=False, kind="abstract")
    else:
        R.add("art", "wall_art", head.rect(c - 0.445, c + 0.445, 0.032, 0.011), head.face, h=0.55, z0=1.35, solid_=False, kind="abstract")
    au = fx if side.horiz else fy
    R.add("ac", "ac", side.rect(au - 0.45, au + 0.45, 0.065, 0.011), side.face, h=0.28, z0=2.25, solid_=False)
    curtained = dress_windows(R, head)
    if curtained:
        e, s = curtained[0]
        end, d = (s.hi, 1) if abs(s.hi - head.line) > abs(s.lo - head.line) else (s.lo, -1)      # the window's end away from the bed
    if "plant" in extras and curtained:
        R.add("plant", "plant", e.rect(*seg(end + d * 0.011, 0.347, -d), 0.347, 0.076), h=1.1)
    if "bench" in extras:
        R.add("bench", "bench", head.box(c - 0.63, c + 0.63, bv1 + 0.064, bv1 + 0.064 + 0.391), head.face, h=0.45)
    if "dresser" in extras:
        de = R.entrance_edge("bedroom dresser")
        a, b = max(R.clear(de, 0.455, 0.78), key=lambda i: i[1] - i[0])
        dc = (a + b) / 2
        R.add("dresser", "dresser", de.rect(dc - 0.515, dc + 0.515, 0.455, 0.012), de.face, h=0.78)
        R.add("dresser_mirror", "wall_art", de.rect(dc - 0.353, dc + 0.353, 0.032, 0.0), de.face, h=0.8, z0=0.95, solid_=False, kind="mirror")
    if "armchair" in extras and curtained:
        arm = R.add("armchair", "armchair", e.rect(*seg(end + d * 0.011, 0.803, -d), 0.803, 0.38), e.face, h=0.8)
        au0, au1, av0, _ = e.uv(arm.r)
        R.add("floor_lamp", "floor_lamp", e.box(*seg((au1 if d > 0 else au0) + d * 0.065, 0.326, d), av0 + 0.042, av0 + 0.042 + 0.325), h=1.55, solid_=False)


def living(R):
    """TV unit centred on the longest bare wall, clear of door swings. Sofa facing it across the room, a loveseat in an L
    at the sofa's end on the window wall, coffee table, rug and fan over the group. Console and plants in the alcove."""
    M = R.main
    tv = R.longest_wall()
    a, b = max(R.clear(tv, 0.479, 0.42), key=lambda i: i[1] - i[0])
    c = (a + b) / 2
    V = tv.depth                                                      # room extent away from the TV wall
    win = next(e for e in (R.side(M, n) for n in ("ew" if tv.horiz else "ns")) if e.of_kind("window"))
    ws = 1 if win.line > c else -1                                    # which way the window wall lies along the TV wall
    sw, sd = 2.202, 0.9
    front = V - 0.10 - sd                                             # v of the sofa's seat edge (sofa 10 cm off its wall)
    R.add("tv_panel", "slat_panel", tv.box(c - 0.7705, c + 0.7705, 0.001, 0.066), tv.face, h=2.55, solid_=False)
    R.add("tv_unit", "tv_unit", tv.box(c - 0.7705, c + 0.7705, 0.066, 0.479), tv.face, h=0.42)
    R.add("tv", "tv", tv.box(c - 0.6075, c + 0.6075, 0.076, 0.130), tv.face, h=0.68, z0=0.78, solid_=False)
    R.add("sofa", "sofa", tv.box(c - sw / 2, c + sw / 2, front, V - 0.10), tv.name, h=0.8, seats=3)
    lu0, lu1 = seg(win.line - ws * 0.076, 0.846, -ws)                 # loveseat: back to the window wall, 7.6 cm off its curtains
    R.add("loveseat", "sofa", tv.box(lu0, lu1, front - 0.044 - 1.388, front - 0.044), win.face, h=0.8, seats=2)
    cof = tv.box(c - 0.5535, c + 0.5535, front - 0.586 - 0.586, front - 0.586)
    R.add("coffee", "coffee_table", cof, h=0.4)
    R.add("rug", "rug", tv.box(c - 1.275, c + 1.275, front + 0.294 - 2.279, front + 0.294), h=0.012, pattern="border")
    t0, t1 = seg(c + ws * (sw / 2 + 0.239), 0.456, ws)                # side table in the corner of the L
    side = R.add("side", "side_table", tv.box(t0, t1, front + 0.195, front + 0.195 + 0.456), h=0.5)
    R.add("floor_lamp", "floor_lamp", ctr(*centre(side.r), 0.325, 0.326), h=1.55, z0=0.5, solid_=False)
    alc = max((q for q in R.rects if q is not M), key=area, default=None)
    if alc:
        aw = R.longest_wall([e for e in R.edges if e.q == alc])
        con = R.add("console", "console", aw.rect(aw.mid - 0.526, aw.mid + 0.526, 0.347, 0.023), aw.face, h=0.8)
        k0, k1, _, _ = aw.uv(con.r)
        kc = (k0 + k1) / 2
        R.add("mirror", "wall_art", aw.rect(kc - 0.3635, kc + 0.3635, 0.032, 0.012), aw.face, h=0.9, z0=1.05, solid_=False, kind="mirror")
        mw = next((e for e in R.edges if e.q == M and e.name == aw.name and abs(e.line - aw.line) < 0.02), None)
        if mw:                                                        # a plant where the console's wall runs on into the room
            end = min((mw.lo, mw.hi), key=lambda u: min(abs(u - aw.lo), abs(u - aw.hi)))
            d = 1 if end == mw.lo else -1
            R.add("plant", "plant", mw.rect(*seg(end + d * 0.044, 0.39, d), 0.39, 0.044), h=1.5)
    ceiling_fan(R, *centre(cof))
    if alc:                                                           # and one in the far corner of the alcove, away from the console
        attach = next(n for n in "nesw" if not any(e.q == alc and e.name == n for e in R.edges))
        far = R.side(alc, OPP[attach])
        end = max((far.lo, far.hi), key=lambda u: abs(u - aw.line))
        d = -1 if end == far.hi else 1
        R.add("plant2", "plant", far.rect(*seg(end + d * 0.044, 0.39, d), 0.39, 0.044), h=1.25)
    dress_windows(R)
    ss = R.side(M, OPP[tv.name])
    span = max(ss.of_kind("wall"), key=lambda s: s.hi - s.lo)         # art over the sofa, slid onto the nearest bare wall
    uc = min(max(c, span.lo + 0.065 + 0.4885), span.hi - 0.065 - 0.4885)
    R.add("art", "wall_art", ss.rect(uc - 0.4885, uc + 0.4885, 0.032, 0.011), ss.face, h=0.6, z0=1.3, solid_=False, kind="abstract")
    pu = (c + ws * 0.5535 + win.line - ws * (0.076 + 0.846)) / 2      # pouf between the coffee table and the loveseat
    pv = front - 0.293
    R.add("pouf", "pouf", tv.box(pu - 0.195, pu + 0.195, pv - 0.195, pv + 0.195), h=0.4)


def pooja(R):
    """Mandir centred on the wall opposite the entrance (the widest opening), brass lamps at its ends, a mat in front,
    a bell hung over the mat."""
    M = R.main
    ent = max(R.edges, key=lambda e: e.widest("door", "open"))
    wall = R.side(M, OPP[ent.name])
    c = wall.mid
    m = R.add("mandir", "mandir", wall.rect(c - 0.5965, c + 0.5965, 0.466, 0.011), wall.face, h=2.1)
    mu0, mu1, mv0, mv1 = wall.uv(m.r)
    R.add("mat", "rug", wall.box(c - 0.3795, c + 0.3795, mv1 + 0.315, mv1 + 0.315 + 1.194), h=0.012, pattern="pooja")
    R.add("lamp_a", "samai", wall.box(mu0 - 0.011 - 0.141, mu0 - 0.011, mv1 - 0.065 - 0.152, mv1 - 0.065), h=1.0)
    R.add("lamp_b", "samai", wall.box(mu1 + 0.01, mu1 + 0.01 + 0.141, mv1 - 0.065 - 0.152, mv1 - 0.065), h=1.0)
    R.add("bell", "bell", wall.box(c - 0.076, c + 0.076, mv1 + 0.207 - 0.076, mv1 + 0.207 + 0.076), h=0.5, z0=1.95, solid_=False)


def lobby(R, basin="n"):
    """Basin alcove: vanity and mirror on wall `basin` of the smallest recess wide enough, at the end away from its
    door (a vanity 0.66 x 0.39 m: a wider or deeper one cut the viewer's route through D3). Runner down the middle of the
    passage, art on the passage wall that faces the alcove."""
    M = R.main
    alc = min((q for q in R.rects if min(q[2] - q[0], q[3] - q[1]) >= 0.7), key=area)
    ve = R.side(alc, basin)
    ends = [centre(d["rect"]) for d in R.doors_of(alc)] or [R.entry]
    far = max((ve.lo, ve.hi), key=lambda u: min(math.dist(ve.pt(u), p) for p in ends))
    u0, u1 = seg(far - 0.02 if far == ve.hi else far + 0.02, 0.662, -1 if far == ve.hi else 1)
    van = R.add("vanity", "vanity", ve.rect(u0, u1, 0.391), ve.face, h=0.85)
    vc = (u0 + u1) / 2
    R.add("mirror", "wall_art", ve.rect(vc - 0.2985, vc + 0.2985, 0.033, 0.0), ve.face, h=0.8, z0=1.1, solid_=False, kind="mirror_lit")
    cx, cy = centre(M)
    long_y = M[3] - M[1] >= M[2] - M[0]
    L = (M[3] - M[1] if long_y else M[2] - M[0]) - 0.781
    R.add("runner", "rug", ctr(cx, cy, 0.608, L) if long_y else ctr(cx, cy, L, 0.608), h=0.012, pattern="runner")
    dx, dy = centre(alc)[0] - cx, centre(alc)[1] - cy
    toward = ("e" if dx > 0 else "w") if abs(dx) > abs(dy) else ("s" if dy > 0 else "n")
    pw = next(e for e in R.edges if e.q == M and e.name == toward)
    R.add("art", "wall_art", pw.rect(pw.mid - 0.3795, pw.mid + 0.3795, 0.033, 0.0), pw.face, h=0.6, z0=1.2, solid_=False, kind="abstract")


def toilet(R, pan="wc"):
    """A wet room. pan='squat': pan on a platform on the wall opposite the door, tap and drain on the farther side wall,
    bucket in the corner, towel rail opposite. pan='wc': WC on a ledge in the corner of the door wall away from the door,
    basin and mirror between it and the door, shower and drain opposite, paper holder and towel rail on the side walls."""
    Q = R.main
    door = R.entrance_edge("toilet")
    if pan == "squat":
        w = R.side(Q, OPP[door.name])
        c, P = w.mid, 0.966                                           # pan platform out to the plan's 0.93 m line
        u0, u1 = w.lo + 0.011, w.hi - 0.011
        pn = R.add("pan", "squat_pan", w.box(c - 0.3035, c + 0.3035, 0.228, 0.748), w.face, h=0.2, solid_=True)
        a, b, _, _ = w.uv(pn.r)
        for i, r in enumerate(((u0, u1, 0.0, 0.228), (u0, u1, 0.748, P), (u0, a, 0.228, 0.748), (b, u1, 0.228, 0.748))):
            R.add(f"kerb{i}", "kerb", w.box(*r), h=0.10, solid_=False)
        perp = [R.side(Q, n) for n in ("ns" if not w.horiz else "ew")]
        sh = max(perp, key=lambda e: math.dist(e.pt(e.mid), R.entry))
        ws = 1 if door.line > w.line else -1                          # which way the door wall lies along the tap wall
        uc = (w.at(P) + door.line) / 2                                # tap and drain centred between the platform and the door wall
        R.add("tap", "shower_set", sh.rect(uc - 0.13, uc + 0.13, 0.076, 0.011), sh.face, h=1.2, z0=0.5, solid_=False)
        ba, bb = seg(door.line - ws * 0.141, 0.26, -ws)
        R.add("bucket", "bucket", sh.box(ba, bb, 0.054, 0.314), h=0.28)
        R.add("drain", "drain", sh.box(uc - 0.065, uc + 0.065, 0.564, 0.694), h=0.004, solid_=False)
        ow = R.side(Q, OPP[sh.name])
        fit = R.run(ow, 0.044, 1.35, 0.434, lo=w.at(P) if w.sign > 0 else None, hi=w.at(P) if w.sign < 0 else None, off=0.05)
        if fit:                                                       # no rail when a door swing covers that whole wall
            R.add("rail", "towel_rail", ow.box(fit[0], fit[1], 0.0, 0.044), ow.face, h=0.05, z0=1.3, solid_=False)    # beside the platform
        return
    w = door                                                          # fixtures stand along the door wall
    d = w.of_kind("door")[0]
    far = w.lo if abs(d.lo - w.lo) > abs(d.hi - w.hi) else w.hi       # its end away from the door
    s = 1 if far == w.lo else -1
    la, lb = seg(far, 0.911, s)
    R.add("ledge", "kerb", w.box(la, lb, 0.001, 0.12), h=0.9)
    lc = (la + lb) / 2
    R.add("wc", "wc", w.box(lc - 0.1955, lc + 0.1955, 0.12, 0.804), w.face, h=0.8)
    bc = ((lb, d.lo) if s > 0 else (d.hi, la))
    bc = (bc[0] + bc[1]) / 2                                          # basin centred between the ledge and the door jamb
    R.add("basin", "vanity", w.box(bc - 0.3365, bc + 0.3365, 0.01, 0.465), w.face, h=0.85)
    R.add("mirror", "wall_art", w.box(bc - 0.293, bc + 0.293, 0.0, 0.032), w.face, h=0.7, z0=1.1, solid_=False, kind="mirror_lit")
    ow = R.side(Q, OPP[w.name])
    oc = ow.mid
    R.add("shower", "shower_set", ow.rect(oc - 0.13, oc + 0.13, 0.076, 0.011), ow.face, h=1.5, z0=0.6, solid_=False)
    R.add("drain", "drain", ow.box(oc - 0.065, oc + 0.065, 0.369, 0.499), h=0.004, solid_=False)
    names = ("w", "e") if w.horiz else ("n", "s")
    sw = R.side(Q, names[0] if far == w.lo else names[1])
    pc = w.at(0.804 - 0.044)                                          # paper holder level with the front of the WC
    R.add("paper", "paper_holder", sw.rect(pc - 0.076, pc + 0.076, 0.043, 0.011), sw.face, h=0.12, z0=0.62, solid_=False)
    tw = R.side(Q, OPP[sw.name])
    fit = R.run(tw, 0.033, 1.25, 0.446, off=0.05)                    # up to the door's swing
    if fit:                                                           # a wide door's swing can cover that whole wall: no rail
        R.add("rail", "towel_rail", tw.box(fit[0], fit[1], 0.0, 0.033), tw.face, h=0.05, z0=1.2, solid_=False)


def kitchen(R):
    """Counter run on the longest clear wall, from the end without an outside door to a landing short of the one with it.
    Hob and sink on the run, a hood over the hob, wall cabinets between the windows, fridge on the cross wall beside the
    counter's start with a loft and a side panel."""
    K = R.main
    ce = max((e for e in R.edges if e.q == K), key=lambda e: max([b - a for a, b in R.clear(e, 0.607, 0.9)] + [0]))
    lo_x, hi_x = (R.side(K, n) for n in (("n", "s") if not ce.horiz else ("w", "e")))    # cross walls at the two ends of the run
    d = -1 if lo_x.of_kind("door") and not hi_x.of_kind("door") else 1                 # the run starts at the end without a door
    start_wall = hi_x if d < 0 else lo_x
    u0 = ce.lo + (LANDING if lo_x.of_kind("door") else GAP)
    u1 = ce.hi - (LANDING if hi_x.of_kind("door") else GAP)
    hob = seg((u0 if d > 0 else u1) + d * 1.149, 0.499, d)
    sink = seg(hob[1 if d > 0 else 0] + d * 0.651, 0.564, d)
    cn = R.add("base_" + ce.name, "base_cabinet", ce.rect(u0, u1, 0.607, 0.011), ce.face, h=0.9,
               hob=[round(v, 3) for v in hob], sink=[round(v, 3) for v in sink])
    _, _, _, cv1 = ce.uv(cn.r)
    fa, fb = seg(ce.at(cv1), 0.717, ce.sign)                          # fridge on the cross wall, against the counter's end
    R.add("fridge", "fridge", start_wall.rect(fa, fb, 0.651, 0.012), start_wall.face, h=1.85)
    R.add("loft", "wall_cabinet", start_wall.rect(fa, fb, 0.629, 0.012), start_wall.face, h=0.3, z0=1.9, solid_=False)
    pa, pb = seg(fa if ce.sign < 0 else fb, 0.043, ce.sign)
    R.add("fridge_side", "panel", start_wall.rect(pa, pb, 0.651, 0.012), start_wall.face, h=2.2, solid_=False)
    cuts = [u0] + [x for s in ce.of_kind("window") for x in (s.lo - 0.022, s.hi + 0.022)] + [u1]
    for sfx, (a, b) in zip("ne", [(cuts[i], cuts[i + 1]) for i in range(0, len(cuts) - 1, 2)]):
        if b - a > 0.3:
            R.add("wall_" + sfx, "wall_cabinet", ce.rect(a, b, 0.369, 0.011), ce.face, h=0.75, z0=1.45, solid_=False)
    hc = (hob[0] + hob[1]) / 2
    R.add("hood", "hood", ce.rect(hc - 0.293, hc + 0.293, 0.566, 0.043), h=0.9, z0=1.8, solid_=False)    # hung from the ceiling: symmetric, face unused


def dining(R, seats=3):
    """Table parallel to the counter run, where the floor is most open. `seats` chairs a side, tucked 6.5 cm under the
    table and left out where a seat would sit under the stair's low headroom. Two pendants over the table."""
    K = R.main
    cn = next((f for f in R.items if f["type"] == "base_cabinet"), None)
    vertical = (cn["d"] >= cn["w"]) if cn else (K[3] - K[1] >= K[2] - K[0])
    ox, oy = R.open_spot()
    tl, tw_ = 1.388, 0.824                                           # table length along its axis, width across
    along = (lambda ua, ub, va, vb: (va, ua, vb, ub)) if vertical else (lambda ua, ub, va, vb: (ua, va, ub, vb))
    ac, vc = (oy, ox) if vertical else (ox, oy)
    t = R.add("table", "dining_table", along(ac - tl / 2, ac + tl / 2, vc - tw_ / 2, vc + tw_ / 2), h=0.75)
    x0, y0, x1, y1 = t.r
    ta0, ta1, tv0, tv1 = (y0, y1, x0, x1) if vertical else (x0, x1, y0, y1)       # the table as placed, overrides included
    ac, vm = (ta0 + ta1) / 2, (tv0 + tv1) / 2
    lo_side, hi_side = ("w", "e") if vertical else ("n", "s")
    for side, face, (c0, c1) in ((lo_side, hi_side, (tv0 - 0.413, tv0 + 0.065)), (hi_side, lo_side, (tv1 - 0.065, tv1 + 0.413))):
        for k in range(seats):
            uc = ac + (k - (seats - 1) / 2) * 0.4555
            r = along(uc - 0.228, uc + 0.228, c0, c1)
            if any(overlap(r, s) for s in R.stair):                  # a seat under the stair's low part
                continue
            R.add(f"chair_{side}{k}", "chair", r, face, h=0.82)
    for k, n in ((-1, "a"), (1, "b")):
        R.add(f"pendant_{n}", "pendant", along(ac + k * 0.3255 - 0.119, ac + k * 0.3255 + 0.119, vm - 0.119, vm + 0.119), h=0.3, z0=1.55, solid_=False)


def verandah(R):
    """Doormat and lantern at the house door, a swing near the far end of the house wall with a side table toward the
    door, two planters flanking the middle of the far parapet."""
    V = R.main
    de = R.entrance_edge("verandah")
    d = de.of_kind("door")[0]
    dc = (d.lo + d.hi) / 2
    R.add("mat", "rug", de.box(dc - 0.358, dc + 0.358, 0.053, 0.552), h=0.012, pattern="mat")
    beside = [s for s in de.of_kind("wall") if abs(s.hi - d.lo) < 0.01 or abs(s.lo - d.hi) < 0.01]
    wl = max(beside, key=lambda s: s.hi - s.lo)                       # lantern on the wider bare wall beside the door
    lc = wl.lo + 0.152 if abs(wl.lo - d.hi) < 0.01 else wl.hi - 0.152
    R.add("lantern", "wall_light", de.box(lc - 0.065, lc + 0.065, 0.0, 0.054), de.face, h=0.25, z0=1.8, solid_=False)
    far = max((de.lo, de.hi), key=lambda u: abs(u - dc))
    sg = 1 if far == de.hi else -1
    sa, sb = seg(far - sg * 0.108, 1.216, -sg)
    R.add("swing", "swing", de.box(sa, sb, 0.662, 1.248), de.face, h=2.95)
    ta, tb = seg((sa if sg > 0 else sb) - sg * 0.152, 0.39, -sg)      # side table at the swing's end toward the door
    R.add("table", "side_table", de.box(ta, tb, 0.771, 1.161), h=0.45)
    fe = R.side(V, OPP[de.name])
    pars = [fe.uv(p["rect"]) for p in R.plan["verandah"]["parapets"]]
    pu0, pu1, _, _ = max((q for q in pars if q[2] < 0.02), key=lambda q: q[1] - q[0])       # the parapet along the far edge
    pc = (pu0 + pu1) / 2
    for n, du, size, h in (("a", 0.53, 0.369, 1.3), ("c", -0.53, 0.325, 1.0)):
        R.add("planter_" + n, "plant", fe.box(pc + du - size / 2, pc + du + size / 2, 0.24 - size / 2, 0.24 + size / 2), h=h)


def porch(R):
    """A verandah, porch or balcony of any house (the verandah template needs house 1's parapets): a doormat at its door and
    two planters at the ends of the far side."""
    V = R.main
    de = R.entrance_edge("porch")
    d = de.of_kind("door")[0]
    dc = (d.lo + d.hi) / 2
    R.add("mat", "rug", de.box(dc - 0.358, dc + 0.358, 0.053, 0.552), h=0.012, pattern="mat")
    fe = R.side(V, OPP[de.name])
    if fe.hi - fe.lo >= 1.6 and min(V[2] - V[0], V[3] - V[1]) >= 1.4:
        for n, u in (("a", fe.lo + 0.3), ("b", fe.hi - 0.3)):
            R.add("planter_" + n, "plant", fe.box(u - 0.17, u + 0.17, 0.06, 0.4), h=1.0)


def wash(R):
    """Washing machine in the corner of the door wall away from the door, wash platform along the opposite wall beside it,
    a clothes line along the door wall, a floor drain past the platform and a bucket in the far corner."""
    Wr = R.main
    de = R.entrance_edge("wash")
    d = de.of_kind("door")[0]
    far = max((de.lo, de.hi), key=lambda u: abs(u - (d.lo + d.hi) / 2))
    s = 1 if far == de.lo else -1
    ma, mb = seg(far + s * 0.098, 0.651, s)
    along = ("e" if s > 0 else "w") if de.horiz else ("s" if s > 0 else "n")       # faces along the wall, away from its corner
    mach = R.add("machine", "washing_machine", de.box(ma, mb, 0.065, 0.716), along, h=0.85)
    mu0, mu1, _, _ = de.uv(mach.r)
    se = R.side(Wr, OPP[de.name])
    pa, pb = seg((mu1 if s > 0 else mu0) + s * 0.195, 1.519, s)
    R.add("sink", "wash_platform", se.rect(pa, pb, 0.347, 0.011), se.face, h=0.8)
    la, lb = seg((pa if s > 0 else pb) + s * 0.109, 2.604, s)
    R.add("line", "clothes_rack", de.box(la, lb, 0.012, 0.511), h=0.02, z0=2.1, solid_=False)
    da, db = seg((pb if s > 0 else pa) + s * 0.109, 0.13, s)
    R.add("drain", "drain", de.box(da, db, 0.456, 0.586), h=0.004, solid_=False)
    ba, bb = seg(far + s * 0.402, 0.304, s)
    R.add("bucket", "bucket", se.box(ba, bb, 0.076, 0.379), h=0.32)


TEMPLATES = dict(bedroom=bedroom, living=living, kitchen=kitchen, dining=dining, toilet=toilet, pooja=pooja, wash=wash, lobby=lobby, verandah=verandah, porch=porch)


def furnish(plan, program, overrides=None):
    """Place the house. program: {room id: [(template, id prefix[, options]), ...]}; overrides: {item id: patch}, a patch
    being fields to replace (x, y, w, d, h, z0, face, solid, ...), a footprint as rect=(x0, y0, x1, y1), or skip=True."""
    ov = {k: dict(v) for k, v in (overrides or {}).items()}
    items = []
    for rid, entries in program.items():
        for name, prefix, *opt in entries:
            try:
                TEMPLATES[name](Room(plan, rid, prefix, ov, items), **(opt[0] if opt else {}))
            except (ValueError, KeyError, StopIteration, IndexError) as e:
                raise ValueError(f"room {rid}, template {name}: {e!r}") from e
    if ov:
        raise ValueError("overrides for ids no template produced: " + ", ".join(sorted(ov)))
    return [dict(it) for it in items]


# ====================================================================================================== checking
def failing_rooms(plan):
    """check_rules failures (waived ones left out) grouped by room. Payload messages are about assets, not furniture."""
    import check_rules
    waived = json.loads((ROOT / "data/rule_waivers.json").read_text())
    room_of = {f["id"]: f["room"] for f in plan["furniture"]}
    out = {}
    for m in check_rules.run(plan):
        if m in waived or m.startswith("payload:"):
            continue
        g = re.match(r"(?:door swing|window|room|front clearance|headroom): (\S+) at ", m)
        rid = room_of.get(g.group(1), "?") if g else (re.match(r"(?:path|lights): room (\S+)", m) or [None, "(house)"])[1]
        out.setdefault(rid, []).append(m)
    return out


def same(a, b, tol):
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= tol
    return a == b


def diff(new, old, tol=0.03):
    """(room, id, what) for every piece of `new` that is not in `old`, is not in `new`, or differs: moved or resized by
    more than tol metres, or any other field changed."""
    o, n, rows = {f["id"]: f for f in old}, {f["id"]: f for f in new}, []
    for i, f in n.items():
        g = o.get(i)
        if g is None:
            rows.append((f["room"], i, "added"))
            continue
        move = math.hypot(f["x"] - g["x"], f["y"] - g["y"])
        size = max(abs(f["w"] - g["w"]), abs(f["d"] - g["d"]))
        other = sorted(k for k in set(f) | set(g) if k not in ("x", "y", "w", "d") and not same(f.get(k), g.get(k), tol))
        what = ([f"moved {move:.3f} m ({g['x']:.3f}, {g['y']:.3f}) -> ({f['x']:.3f}, {f['y']:.3f})"] if move > tol else []) \
            + ([f"resized {size:.3f} m ({g['w']:.3f}x{g['d']:.3f} -> {f['w']:.3f}x{f['d']:.3f})"] if size > tol else []) \
            + [f"{k}: {g.get(k)} -> {f.get(k)}" for k in other]
        if what:
            rows.append((f["room"], i, "; ".join(what)))
    rows += [(g["room"], i, "removed") for i, g in o.items() if i not in n]
    return rows


def main(argv):
    import design_src as D                                           # which template runs in which room, and the overrides
    plan = json.loads((ROOT / "data/plan.json").read_text())
    old = plan["furniture"]
    plan["furniture"] = D.furniture(plan)
    if "--diff" in argv:
        k = argv.index("--diff") + 1
        if k < len(argv):
            old = json.loads(pathlib.Path(argv[k]).read_text())["furniture"]
        rows = diff(plan["furniture"], old)
        for room, i, what in rows:
            print(f"DIFF {room:9s} {i:18s} {what}")
        print(f"furnish --diff: {len(rows)} of {len(plan['furniture'])} pieces differ")
    bad = failing_rooms(plan)
    for room, msgs in bad.items():
        print(f"FAIL {room}")
        for m in msgs:
            print("     " + m)
    n = len(plan["furniture"])
    print(f"furnish: {n} pieces in {len(D.ROOMS)} rooms, {len(D.OVERRIDES)} overrides, {len(bad)} failing rooms")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
