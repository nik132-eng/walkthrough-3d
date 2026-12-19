"""The upper level of a SaaS house: what is above the stair that auto_trace found.

A drawing of one floor says nothing about the floor above, so the upper level is the part every house has and every
stair reaches: the roof terrace. For the first stair inside the house this module

  * lets tools/stair_climb.py work out the treads (straight, or a U with winders) from the floor to the terrace,
  * cuts the stairwell out of the roof slab over the stair box and puts a stair head (a walled, roofed room, the
    "mumty") on the terrace round it, open through one archway where the stair comes out,
  * puts a parapet round the edge of the roof (1.0 m, 0.15 m thick),
  * writes plan["upper"] (terrace + stair head rooms, parapet, stair head walls, collision, a view), the stair's
    `climb` (treads, walk line, enter/exit lines, well, side walls) and a ground-floor collision that closes the box except
    at the foot of the way up.

Where the box cannot be made to code, nothing is built: the stair stays a closed obstacle and meta.warnings says why.
A traced first-floor plan would replace the terrace rooms of plan["upper"] and nothing else (docs/upper-floor.md)."""
import math

import stair_climb as SC

WALL_T = 0.20           # stair head walls
HEAD_H = 2.4            # clear height inside the stair head, from the terrace
DOOR_H = 2.1
ROOF_T = 0.15           # stair head roof slab
PARAPET_H, PARAPET_T = 1.0, 0.15
BODY = (0.3, 1.75)      # the walker's body band (generic_plan.BODY)


def _rect_segs(r):
    x0, y0, x1, y1 = r
    return [[x0, y0, x1, y0], [x1, y0, x1, y1], [x1, y1, x0, y1], [x0, y1, x0, y0]]


def _inside(p, r, pad=0.0):
    return r[0] - pad <= p[0] <= r[2] + pad and r[1] - pad <= p[1] <= r[3] + pad


def _walled(plan, p):
    return any(_inside(p, w["rect"]) and w["z0"] < BODY[1] and w["z1"] > BODY[0] for w in plan["walls"]) \
        or any(_inside(p, c) for c in plan.get("columns", []))


def _stair_box(plan):
    """[(box, stair, flight run)] for every stair inside the house: the flight plus the landing it climbs to."""
    out = []
    by_id = {st["id"]: st for st in plan.get("stairs", [])}
    for st in plan.get("stairs", []):
        if st.get("outside") or st["runs"][0]["id"] == "landing" or st["id"].endswith("_landing"):
            continue
        run = st["runs"][0]
        box = list(run["rect"])
        land = by_id.get(st["id"] + "_landing")
        if land:
            lr = land["runs"][0]["rect"]
            box = [min(box[0], lr[0]), min(box[1], lr[1]), max(box[2], lr[2]), max(box[3], lr[3])]
        out.append((box, st, run))
    return out


def _foot_ok(plan, box, frm, mirror, climb):
    """Can a person step from a room onto the first tread? -> (ok, the standing point 0.45 m outside the foot)."""
    enter = climb["enter_line"]
    mid = [(enter[0][0] + enter[1][0]) / 2, (enter[0][1] + enter[1][1]) / 2]
    a_out = SC.local_point(box, frm, mirror, -0.45, 0.0)             # outward from the foot edge is -a
    a_in = SC.local_point(box, frm, mirror, 0.0, 0.0)
    ox, oy = a_out[0] - a_in[0], a_out[1] - a_in[1]
    n = math.hypot(ox, oy) or 1.0
    p = [mid[0] + ox / n * 0.45, mid[1] + oy / n * 0.45]
    in_room = any(_inside(p, q, 0.05) for r in plan["rooms"] for q in r["rects"]) or any(_inside(p, d["rect"], 0.05) for d in plan["doors"])
    return in_room and not _walled(plan, p), p


def _slab_union_edges(slabs):
    """Boundary of a union of axis-aligned rects as [(x0, y0, x1, y1, side)] with side in n/s/e/w (the side that is outside)."""
    xs = sorted({round(v, 4) for q in slabs for v in (q[0], q[2])})
    ys = sorted({round(v, 4) for q in slabs for v in (q[1], q[3])})

    def cell(i, j):
        if i < 0 or j < 0 or i >= len(xs) - 1 or j >= len(ys) - 1:
            return False
        cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
        return any(q[0] <= cx <= q[2] and q[1] <= cy <= q[3] for q in slabs)

    edges = []
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            if not cell(i, j):
                continue
            if not cell(i, j - 1):
                edges.append([xs[i], ys[j], xs[i + 1], ys[j], "n"])
            if not cell(i, j + 1):
                edges.append([xs[i], ys[j + 1], xs[i + 1], ys[j + 1], "s"])
            if not cell(i - 1, j):
                edges.append([xs[i], ys[j], xs[i], ys[j + 1], "w"])
            if not cell(i + 1, j):
                edges.append([xs[i + 1], ys[j], xs[i + 1], ys[j + 1], "e"])
    # merge neighbours on the same line
    merged = []
    for e in sorted(edges, key=lambda e: (e[4], e[0] if e[4] in "we" else e[1], e[1] if e[4] in "we" else e[0])):
        if merged:
            m = merged[-1]
            if m[4] == e[4]:
                if e[4] in "ns" and abs(m[1] - e[1]) < 1e-6 and abs(m[2] - e[0]) < 1e-6:
                    m[2] = e[2]
                    continue
                if e[4] in "we" and abs(m[0] - e[0]) < 1e-6 and abs(m[3] - e[1]) < 1e-6:
                    m[3] = e[3]
                    continue
        merged.append(list(e))
    return merged


def _parapet(slabs, t=PARAPET_T):
    out = []
    for x0, y0, x1, y1, side in _slab_union_edges(slabs):
        if side == "n":
            out.append([x0, y0, x1, y0 + t])
        elif side == "s":
            out.append([x0, y1 - t, x1, y1])
        elif side == "w":
            out.append([x0, y0, x0 + t, y1])
        else:
            out.append([x1 - t, y0, x1, y1])
    return [[round(v, 3) for v in r] for r in out]


def _on_roof(slabs, p):
    return any(_inside(p, q) for q in slabs)


def _exit_ok(plan, box, climb, par, outer):
    """Can a person step off the top tread onto the terrace? The stair head must stand on the roof slab, and a 1 m wide, 1.2 m deep
    patch beyond the archway must be roof, clear of the parapet. -> (ok, why)"""
    slabs = plan["roof_slabs"]
    ex, d = climb["exit_line"], climb["exit_dir"]
    mid = [(ex[0][0] + ex[1][0]) / 2, (ex[0][1] + ex[1][1]) / 2]
    n = (-d[1], d[0])
    for q in ((outer[0], outer[1]), (outer[2], outer[1]), (outer[0], outer[3]), (outer[2], outer[3])):
        if not _inside(q, [min(r[0] for r in slabs), min(r[1] for r in slabs), max(r[2] for r in slabs), max(r[3] for r in slabs)], 0.0):
            return False, "the stair head would stick out over the edge of the roof"
    if any(box[0] < r[2] and r[0] < box[2] and box[1] < r[3] and r[1] < box[3] for r in par):
        return False, "the stairwell would cut the parapet"
    for a in (0.2, 0.5, 0.8, 1.2):
        for c in (-0.5, 0.0, 0.5):
            p = [mid[0] + d[0] * (a + 0.2) + n[0] * c, mid[1] + d[1] * (a + 0.2) + n[1] * c]
            if not _on_roof(slabs, p) or any(_inside(p, r, 0.12) for r in par):
                return False, "the top of the stair opens onto the parapet or off the roof"
    return True, ""


def _terrace_view(plan, up, exit_pt):
    """A standing spot on the terrace near the stair head, clear of the parapet and the stair head, looking over the roof."""
    slabs = plan["roof_slabs"]
    blocks = [r for r in up["parapet"]["rects"]] + [w["rect"] for w in up["head"]["walls"]]
    best, bd = None, 1e9
    xs = [q[0] for q in slabs] + [q[2] for q in slabs]
    ys = [q[1] for q in slabs] + [q[3] for q in slabs]
    x = min(xs)
    while x <= max(xs):
        y = min(ys)
        while y <= max(ys):
            p = (x, y)
            if any(_inside(p, q) for q in slabs) and not any(_inside(p, b, 0.7) for b in blocks) and not _inside(p, up["head"]["outer"], 0.7):
                d = math.hypot(x - exit_pt[0], y - exit_pt[1])
                if d < bd and d > 1.2:
                    best, bd = [round(x, 2), round(y, 2)], d
            y += 0.25
        x += 0.25
    return best


def build(plan, log=print):
    """Add plan["upper"] and the stair's `climb` in place. -> True when an upper level was built."""
    m = plan["meta"]
    SLAB, SLAB_T = m["slab"], m["slab_t"]
    zt = round(SLAB + SLAB_T, 4)
    cands = _stair_box(plan)
    if not cands:
        return False
    cands.sort(key=lambda c: -((c[0][2] - c[0][0]) * (c[0][3] - c[0][1])))
    reasons = []
    for box, st, run in cands:
        frm = run["from"]
        picked = None
        par = _parapet(plan["roof_slabs"])
        for mirror in (False, True):
            climb, why = SC.solve(box, frm, zt, mirror)
            if climb is None:
                reasons.append(f"{st['id']}: {why}")
                break
            ok, p = _foot_ok(plan, box, frm, mirror, climb)
            if not ok:
                continue
            tt = WALL_T
            outer0 = SC.local_rect(box, frm, mirror, -tt, -tt, climb["L"] + tt, climb["W"] + tt)
            ok2, why2 = _exit_ok(plan, box, climb, par, outer0)
            if ok2:
                picked = (climb, mirror, p)
                break
            reasons.append(f"{st['id']}: {why2}")
        if not picked:
            if not any(r.startswith(st["id"]) for r in reasons):
                reasons.append(f"{st['id']}: nobody can step from a room onto its first tread (a wall or the outside is there)")
            continue
        climb, mirror, foot_pt = picked
        L, W = climb["L"], climb["W"]
        wf = climb["width"]
        ex_a, ex_dir = (0.0, -1) if climb["layout"] == "u" else (L, 1)
        c0, c1 = (W - wf, W) if climb["layout"] == "u" else (0.0, W)
        R = lambda a0, c0_, a1, c1_: SC.local_rect(box, frm, mirror, a0, c0_, a1, c1_)
        t = WALL_T
        walls, door = [], None
        z_lo, z_hi, z_door = SLAB, round(zt + HEAD_H, 3), round(zt + DOOR_H, 3)

        def wall(a0, c0_, a1, c1_, lo=z_lo, hi=z_hi):
            walls.append({"rect": R(a0, c0_, a1, c1_), "z0": lo, "z1": hi})

        wall(-t, -t, L + t, 0.0)                       # the two sides (full length, with both corners)
        wall(-t, W, L + t, W + t)
        for end_a0, end_a1, is_exit in ((-t, 0.0, ex_dir < 0), (L, L + t, ex_dir > 0)):
            if not is_exit:
                wall(end_a0, 0.0, end_a1, W)
            else:                                      # the archway: the wall each side of it, and the lintel
                if c0 > 1e-6:
                    wall(end_a0, 0.0, end_a1, c0)
                if c1 < W - 1e-6:
                    wall(end_a0, c1, end_a1, W)
                wall(end_a0, c0, end_a1, c1, lo=z_door)
                door = R(end_a0, c0, end_a1, c1)
        outer = R(-t, -t, L + t, W + t)
        head_roof = {"rect": outer, "z0": z_hi, "z1": round(z_hi + ROOF_T, 3)}
        slabs = plan["roof_slabs"]
        par = _parapet(slabs)
        # parapet pieces the stair head would swallow stay: the head sits inside the slab, the parapet is on its edge
        up = {
            "z": zt, "level": "u", "opening": climb["box"], "head_h": HEAD_H,
            "parapet": {"rects": par, "h": PARAPET_H, "t": PARAPET_T},
            "head": {"inner": climb["box"], "outer": outer, "walls": walls, "roof": head_roof, "door": door, "z0": SLAB, "z1": z_hi},
            "rooms": [],
        }
        # the walker's collision on the terrace (every piece is taller than the body band)
        segs = []
        for r in par:
            segs += _rect_segs(r)
        for w in walls:
            if w["z1"] > zt + BODY[0] and w["z0"] < zt + BODY[1]:
                segs += _rect_segs(w["rect"])
        up["collision"] = {"segments": _dedupe(segs)}
        up["rooms"] = [
            {"id": "stairhead", "name": "Stair head", "rects": [climb["box"]], "written_size": "", "type": "stair_head"},
            {"id": "terrace", "name": "Terrace", "rects": [list(q) for q in slabs], "written_size": "", "type": "terrace"},
        ]
        ex_pt = SC.local_point(box, frm, mirror, ex_a + ex_dir * 1.6, (c0 + c1) / 2)
        up["exit_point"] = ex_pt
        view = _terrace_view(plan, up, ex_pt)
        if view:
            cx = sum(q[0] + q[2] for q in slabs) / (2 * len(slabs))
            cy = sum(q[1] + q[3] for q in slabs) / (2 * len(slabs))
            up["views"] = {"terrace": {"pos": view, "look": [round(cx, 2), round(cy, 2)], "level": "u"}}
        # the stair's closed sides: ground floor collision is the box minus the way in; stair mode adds the well
        sides = [SC.local_rect(box, frm, mirror, 0.0, 0.0, L, 0.0), SC.local_rect(box, frm, mirror, 0.0, W, L, W)]
        far = [SC.local_rect(box, frm, mirror, L, 0.0, L, W)]
        foot = []
        if climb["layout"] == "u":
            foot = [SC.local_rect(box, frm, mirror, 0.0, wf, 0.0, W)]       # the well and flight B are no way in
        climb["sides"] = [_seg_of(r) for r in sides]                        # the two long sides (a balustrade where no wall is)
        climb["far"] = [_seg_of(r) for r in far]                            # the end opposite the foot (the way out of a straight stair)
        climb["foot_block"] = [_seg_of(r) for r in foot]
        en, ex = climb["enter_line"], climb["exit_line"]
        out_dir = climb["exit_dir"] if climb["layout"] == "u" else [-climb["exit_dir"][0], -climb["exit_dir"][1]]
        climb["E"] = [round((en[0][0] + en[1][0]) / 2 + out_dir[0] * 0.45, 3), round((en[0][1] + en[1][1]) / 2 + out_dir[1] * 0.45, 3)]
        climb["X"] = [round((ex[0][0] + ex[1][0]) / 2 + climb["exit_dir"][0] * 0.45, 3),
                      round((ex[0][1] + ex[1][1]) / 2 + climb["exit_dir"][1] * 0.45, 3)]
        if climb.get("well"):
            climb["well_segs"] = _rect_segs(climb["well"])
        climb["stair_id"] = st["id"]
        climb["head_door"] = door
        st["climb"] = climb
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        for z, kind_room in ((SLAB - 0.15, "stair"), (round(z_hi - 0.05, 3), "stairhead")):    # the shaft and the stair head are in no room
            plan["lights"].append({"room": kind_room, "kind": "down", "z": z, "power": 18, "layer": "ambient",
                                   "x": round(cx, 3), "y": round(cy, 3)})
        plan["upper"] = up
        m["levels"] = ["g", "u"]
        log(f"upper floor: {climb['layout']} stair {st['id']}, {climb['risers']} risers of {climb['riser'] * 100:.1f} cm, "
            f"going {climb['going'] * 100:.0f} cm, {climb['winders']} winders, width {climb['width']:.2f} m; terrace "
            f"{len(par)} parapet pieces, stair head {len(walls)} walls")
        return True
    # a stair drawn as linked flights (an L or a dog-leg: a flight that starts above the floor continues another one) is
    # one stair, not boxes too small to climb: say that once, in an architect's words
    chain = [st["id"] for _, st, _ in cands if any(r.get("h0", 0) > 0.05 for r in st["runs"])]
    if chain:
        ids = [st["id"] for _, st, _ in cands]
        reasons = [r for r in reasons if r.split(":")[0] not in ids]
        reasons.insert(0, f"{' + '.join(ids)}: an L-shaped or dog-leg stair drawn as {len(ids)} flights; it is built as solid "
                          "steps at their true heights, but climbing it to the terrace is not supported yet")
    for r in reasons:
        plan["meta"].setdefault("warnings", []).append(f"No way up to the roof: {r}")
        log("upper floor: " + r)
    return False


def _seg_of(r):
    """A degenerate rect from SC.local_rect (a line) as one segment [x0, y0, x1, y1]."""
    return [r[0], r[1], r[2], r[3]]


def _dedupe(segs):
    out, seen = [], set()
    for s in segs:
        s = [round(v, 3) for v in s]
        k = tuple(s)
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out
