"""Random but valid single-floor traces (plan_src.json, as the editor exports them) for robustness tests of the generic route.

usage: gen_layouts.py SEED [--out X.json] [--kind rect|L|T|diag|one|many|tiny|any]

A seeded binary space partition of a footprint (rectangle, L, T, or a rectangle with a diagonal corner built from stepped
wall blocks) into 1..12 rooms; walls on every cell boundary (interior 0.04 m "single-line" .. 0.3 m, exterior 0.15..0.3 m);
a door on a spanning tree of the room adjacency (some right at a corner, leaves swinging into the deeper side), one front door,
windows on outside walls (some touching a door, some with the wall split around them), an open verandah now and then, and
sloppy joints (wall ends a few cm short of the wall they meet, or past it). Same seed, same file."""
import argparse
import json
import math
import pathlib
import random
import sys

NAMES = ["Living Room", "Bedroom", "Kitchen", "Toilet", "Master Bedroom", "Dining", "Pooja", "Passage", "Store", "Wash Area",
         "Bath", "Study", "Bedroom 3", "Utility"]
KINDS = ("rect", "L", "T", "diag", "one", "many", "tiny")


def bsp(rng, cell, n, min_side):
    cells = [cell]
    for _ in range(200):
        if len(cells) >= n:
            break
        cells.sort(key=lambda c: -(c[2] - c[0]) * (c[3] - c[1]))
        for i, c in enumerate(cells):
            w, h = c[2] - c[0], c[3] - c[1]
            vert = w > h if abs(w - h) > 0.5 else rng.random() < 0.5
            L = w if vert else h
            if L < 2 * min_side:
                vert = not vert
                L = w if vert else h
                if L < 2 * min_side:
                    continue
            cut = round(rng.uniform(min_side, L - min_side), 2)
            if vert:
                a, b = [c[0], c[1], c[0] + cut, c[3]], [c[0] + cut, c[1], c[2], c[3]]
            else:
                a, b = [c[0], c[1], c[2], c[1] + cut], [c[0], c[1] + cut, c[2], c[3]]
            cells[i:i + 1] = [a, b]
            break
        else:
            break
    return cells


def shared(a, b):
    """Shared boundary of two cells: ('v', x, y0, y1) / ('h', y, x0, x1) or None."""
    e = 1e-6
    for x in (a[2],) if abs(a[2] - b[0]) < e else (a[0],) if abs(a[0] - b[2]) < e else ():
        lo, hi = max(a[1], b[1]), min(a[3], b[3])
        if hi - lo > e:
            return ("v", x, lo, hi)
    for y in (a[3],) if abs(a[3] - b[1]) < e else (a[1],) if abs(a[1] - b[3]) < e else ():
        lo, hi = max(a[0], b[0]), min(a[2], b[2])
        if hi - lo > e:
            return ("h", y, lo, hi)
    return None


def minus(lo, hi, cuts):
    out, cur = [], lo
    for a, b in sorted(cuts):
        if a > cur + 1e-6:
            out.append((cur, min(a, hi)))
        cur = max(cur, b)
    if hi > cur + 1e-6:
        out.append((cur, hi))
    return out


def generate(seed, kind="any"):
    rng = random.Random(seed)
    if kind == "any":
        kind = KINDS[seed % len(KINDS)]
    W, H = round(rng.uniform(6, 16), 2), round(rng.uniform(5, 13), 2)
    n = {"one": 1, "many": 12, "tiny": rng.randint(5, 8)}.get(kind, rng.randint(2, 9))
    if kind == "tiny":
        W, H = round(rng.uniform(4.5, 7), 2), round(rng.uniform(4, 6), 2)
    if kind == "many":
        W, H = round(rng.uniform(13, 19), 2), round(rng.uniform(10, 14), 2)
    min_side = 1.1 if kind == "tiny" else 1.6
    cells = bsp(rng, [0.0, 0.0, W, H], n, min_side)
    if kind in ("L", "T") and len(cells) >= 3:          # drop corner cells (L) or both top corners (T): the rest is the house
        corner = lambda c, x, y: (abs(c[0] - x) < 1e-6 or abs(c[2] - x) < 1e-6) and (abs(c[1] - y) < 1e-6 or abs(c[3] - y) < 1e-6)
        drop = [c for c in cells if corner(c, W, 0.0)][:1]
        if kind == "T":
            drop += [c for c in cells if corner(c, 0.0, 0.0) and c not in drop][:1]
        if len(cells) - len(drop) >= 2:
            cells = [c for c in cells if c not in drop]
    ti = rng.choice([0.04, 0.075, 0.1, 0.115, 0.15, 0.23])     # interior walls; 4 cm = a single-line wall
    te = rng.choice([0.15, 0.2, 0.23, 0.3])
    # adjacency through long enough shared walls
    N = len(cells)
    edges = []
    for i in range(N):
        for j in range(i + 1, N):
            s = shared(cells[i], cells[j])
            if s:
                edges.append((i, j, s))
    # spanning tree over edges where a door fits (>= 0.8 m clear + wall faces), random order
    rng.shuffle(edges)
    parent = list(range(N))
    find = lambda k: k if parent[k] == k else find(parent[k])
    tree = []
    for i, j, s in edges:
        if s[3] - s[2] >= 0.9 + ti + 0.05 and find(i) != find(j):
            parent[find(i)] = find(j)
            tree.append((i, j, s))
    if len({find(k) for k in range(N)}) > 1:
        return None                                         # some room has no wall long enough for a door: caller tries the next seed
    # exterior boundary pieces per cell
    ext = []
    for i, c in enumerate(cells):
        for side in ("n", "s", "w", "e"):
            if side in "ns":
                y = c[1] if side == "n" else c[3]
                cuts = [(s[2], s[3]) for a, b, s in edges if i in (a, b) and s[0] == "h" and abs(s[1] - y) < 1e-6]
                for lo, hi in minus(c[0], c[2], cuts):
                    ext.append((i, side, ("h", y, lo, hi)))
            else:
                x = c[0] if side == "w" else c[2]
                cuts = [(s[2], s[3]) for a, b, s in edges if i in (a, b) and s[0] == "v" and abs(s[1] - x) < 1e-6]
                for lo, hi in minus(c[1], c[3], cuts):
                    ext.append((i, side, ("v", x, lo, hi)))
    names = NAMES[:]
    rng.shuffle(names[1:])
    names = names[:N]
    verandah = None
    if N >= 3 and rng.random() < 0.25:
        cand = [k for k in range(1, N) if sum(1 for e in ext if e[0] == k) >= 2]
        if cand:
            verandah = rng.choice(cand)
            names[verandah] = "Verandah"
    walls, doors, windows, headers = [], [], [], []

    def piece(line, lo, hi, t, tag, jit=(0.0, 0.0)):
        kind_, c, _, _ = line
        a, b = lo - t / 2 + jit[0], hi + t / 2 + jit[1]
        if b - a < 0.02:
            return
        r = [a, c - t / 2, b, c + t / 2] if kind_ == "h" else [c - t / 2, a, c + t / 2, b]
        walls.append({"id": f"w{len(walls)}_{tag}", "rect": r})

    def door(line, u0, u1, t, cells_ij):
        kind_, c, _, _ = line
        r = [u0, c - t / 2, u1, c + t / 2] if kind_ == "h" else [c - t / 2, u0, c + t / 2, u1]
        # swing into the deeper side (or the inside for a front door)
        depth = {}
        for sgn in (-1, 1):
            best = 0.0
            for k in cells_ij:
                q = cells[k]
                if kind_ == "h" and q[0] <= u0 + 1e-6 and q[2] >= u1 - 1e-6:
                    if sgn < 0 and abs(q[3] - c) < 1e-6:
                        best = max(best, q[3] - q[1])
                    if sgn > 0 and abs(q[1] - c) < 1e-6:
                        best = max(best, q[3] - q[1])
                if kind_ == "v" and q[1] <= u0 + 1e-6 and q[3] >= u1 - 1e-6:
                    if sgn < 0 and abs(q[2] - c) < 1e-6:
                        best = max(best, q[2] - q[0])
                    if sgn > 0 and abs(q[0] - c) < 1e-6:
                        best = max(best, q[2] - q[0])
            depth[sgn] = best
        sgn = max((-1, 1), key=lambda s_: depth[s_])
        w = u1 - u0
        hinge_u = u0 if rng.random() < 0.5 else u1
        off = sgn * (t / 2 + 0.02)
        if kind_ == "h":
            hinge, leaf = [hinge_u, c + off], [hinge_u, c + off + sgn * min(w, max(0.3, depth[sgn] - t - 0.05))]
        else:
            hinge, leaf = [c + off, hinge_u], [c + off + sgn * min(w, max(0.3, depth[sgn] - t - 0.05)), hinge_u]
        did = f"d{len(doors)}"
        doors.append({"id": did, "tag": "D", "rect": r, "head": 2.1, "state": "open", "hinge": hinge, "leaf_end": leaf})
        headers.append({"id": f"hd_{did}", "rect": r, "z0": 2.1, "z1": 3.0})

    def sloppy():
        if rng.random() < 0.3:
            return (rng.choice([-1, 1]) * rng.uniform(0.005, 0.04), rng.choice([-1, 1]) * rng.uniform(0.005, 0.04))
        return (0.0, 0.0)

    tree_set = {(i, j) for i, j, _ in tree}
    for i, j, s in edges:
        lo, hi = s[2] + max(ti, te) / 2, s[3] - max(ti, te) / 2      # clear of the wall faces at both ends
        if (i, j) in tree_set:
            w = round(rng.uniform(0.85, min(1.2, hi - lo - 0.02)), 2)
            at = rng.random()
            u0 = lo + 0.01 if at < 0.3 else hi - 0.01 - w if at < 0.5 else round(rng.uniform(lo + 0.01, hi - 0.01 - w), 2)   # some at a corner
            door(s, u0, u0 + w, ti, (i, j))
            piece(s, s[2], u0, ti, "i", (sloppy()[0], -ti / 2))
            piece(s, u0 + w, s[3], ti, "i", (ti / 2, sloppy()[1]))
        else:
            piece(s, s[2], s[3], ti, "i", sloppy())
    front = None
    dc = next((k for k, c in enumerate(cells) if abs(c[0]) < 1e-6 and abs(c[1]) < 1e-6), None) if kind == "diag" else None
    plain = lambda i, side: i == dc and side in "nw"           # the diagonal corner's outside walls: one piece, no openings
    order = sorted(range(len(ext)), key=lambda k: (ext[k][0] != 0, -(ext[k][2][3] - ext[k][2][2])))
    for k in order:
        i, side, s = ext[k]
        if i != verandah and not plain(i, side) and s[3] - s[2] >= 1.2 + te:
            front = k
            break
    if front is None:
        return None
    for k, (i, side, s) in enumerate(ext):
        if i == verandah and side in ("s", "e") and s[3] - s[2] > 0.5:
            continue                                            # the verandah is open on its south/east outside sides
        lo, hi = s[2] + te / 2, s[3] - te / 2
        spans = []
        if k == front:
            w = round(rng.uniform(0.9, min(1.2, hi - lo - 0.02)), 2)
            u0 = round(rng.uniform(lo + 0.01, hi - 0.01 - w), 2)
            door(s, u0, u0 + w, te, (i,))
            spans.append((u0, u0 + w))
            if rng.random() < 0.5 and u0 - lo > 0.7:              # a window right beside the front door
                spans.append((u0 - 0.6, u0))
                windows.append({"id": f"win{len(windows)}", "tag": "W", "rect": None, "line": s, "u": (u0 - 0.6, u0), "t": te})
        elif hi - lo > 1.4 and not plain(i, side) and rng.random() < 0.8:
            ww = round(rng.uniform(0.6, min(1.8, hi - lo - 0.4)), 2)
            u0 = round(rng.uniform(lo + 0.2, hi - 0.2 - ww), 2)
            spans.append((u0, u0 + ww))
            windows.append({"id": f"win{len(windows)}", "tag": "W", "rect": None, "line": s, "u": (u0, u0 + ww), "t": te})
        split = rng.random() < 0.25                               # wall split around its windows (the window alone blocks there)
        cuts = spans if split else spans[:1] if k == front else []
        parts = minus(s[2], s[3], cuts)
        for lo2, hi2 in parts:
            piece(s, lo2, hi2, te, "e", (te / 2 if abs(lo2 - s[2]) > 1e-6 else 0.0, -te / 2 if abs(hi2 - s[3]) > 1e-6 else 0.0))
    for w in windows:
        kind_, c, _, _ = w.pop("line")
        u0, u1 = w.pop("u")
        t = w.pop("t")
        w["rect"] = [u0, c - t / 2, u1, c + t / 2] if kind_ == "h" else [c - t / 2, u0, c + t / 2, u1]
        w["sill"], w["head"] = (0.9, 2.1) if rng.random() < 0.8 else (1.75, 2.1)
    rooms = []
    for i, c in enumerate(cells):
        def face(v, line_kind, at_ext, sgn):
            return v + sgn * ((te if at_ext else ti) / 2)
        q = [face(c[0], "v", abs(c[0]) < 1e-6, 1), face(c[1], "h", abs(c[1]) < 1e-6, 1),
             face(c[2], "v", abs(c[2] - W) < 1e-6, -1), face(c[3], "h", abs(c[3] - H) < 1e-6, -1)]
        # outside walls of a cell next to a dropped (L/T) cell sit on interior coordinates: use the exterior thickness there
        for k_, (ii, side, s) in enumerate(ext):
            if ii != i:
                continue
            idx = {"w": 0, "n": 1, "e": 2, "s": 3}[side]
            q[idx] = c[idx] + (te / 2 if idx < 2 else -te / 2)
        rooms.append({"id": f"r{i}", "name": names[i], "rects": [q], "ceiling": 3.0, "floor": "floor_main",
                      "label": [(q[0] + q[2]) / 2, (q[1] + q[3]) / 2]})
    if kind == "diag" and dc is not None:                      # a diagonal outside corner: stepped wall blocks across the NW cell
        c = cells[dc]
        L = round(min(c[2] - c[0], c[3] - c[1]) * 0.45, 2)
        if L >= 0.8:
            st = 0.2
            n_ = int(L / st)
            q = rooms[dc]["rects"][0]
            for k in range(n_):
                x = c[0] + L - (k + 1) * st
                y = c[1] + k * st
                walls.append({"id": f"wd{k}", "rect": [x, y, x + st + te, y + st + te]})
            walls[:] = [w for w in walls if not (w["rect"][0] < c[0] + L - 0.01 and w["rect"][1] < c[1] + L - 0.01
                                                  and w["rect"][2] <= c[0] + L + te and w["rect"][3] <= c[1] + L + te
                                                  and not w["id"].startswith("wd"))]
            # keep the outside walls that run past the cut; shorten the ones that cross it
            for w in walls:
                r = w["rect"]
                if w["id"].startswith("wd"):
                    continue
                if r[2] - r[0] > r[3] - r[1] and abs(r[1] - (c[1] - te / 2)) < 1e-6 and r[0] < c[0] + L:      # north wall: start after the cut
                    r[0] = max(r[0], c[0] + L)
                if r[3] - r[1] > r[2] - r[0] and abs(r[0] - (c[0] - te / 2)) < 1e-6 and r[1] < c[1] + L:      # west wall: start below the cut
                    r[1] = max(r[1], c[1] + L)
            walls[:] = [w for w in walls if w["rect"][2] - w["rect"][0] > 0.02 and w["rect"][3] - w["rect"][1] > 0.02]
            windows[:] = [w for w in windows if not (w["rect"][0] < c[0] + L + 0.3 and w["rect"][1] < c[1] + L + 0.3)]
            doors_out = [d for d in doors if d["rect"][0] < c[0] + L + 0.3 and d["rect"][1] < c[1] + L + 0.3 and len(d) and d["id"]]
            if doors_out:
                return None
            # the room: stepped rows beside the diagonal, then the rest
            rows = []
            for k in range(n_):
                y0, y1 = c[1] + k * st + te, c[1] + (k + 1) * st + te
                x0 = c[0] + L - k * st + te
                if x0 < q[2] - 0.05:
                    rows.append([round(x0, 3), round(max(q[1], y0), 3), q[2], round(y1, 3)])
            rows = [r for r in rows if r[3] > r[1] + 1e-3]
            yb = c[1] + n_ * st + te
            rows.append([q[0], round(yb, 3), q[2], q[3]])
            rooms[dc]["rects"] = rows
    k = 100.0 if seed % 3 else rng.choice([40.0, 57.3, 120.0])
    ox, oy = 50.0, 50.0
    xs = [v for w in walls for v in (w["rect"][0], w["rect"][2])]
    ys = [v for w in walls for v in (w["rect"][1], w["rect"][3])]
    mx, my = min(xs), min(ys)
    P = lambda x, y: [round(ox + (x - mx) * k, 2), round(oy + (y - my) * k, 2)]
    PR = lambda r: P(r[0], r[1]) + P(r[2], r[3])
    doc = {"$schema": "../schemas/plan_src.schema.json", "format": "plan_src/1", "image": f"gen_{seed}_{kind}.png", "px_per_m": k,
           "origin": [ox, oy], "slab": 3.0, "slab_t": 0.15, "door_head": 2.1, "ground_z": -0.45,
           "walls": [{"id": w["id"], "rect": PR(w["rect"])} for w in walls],
           "headers": [{"id": h["id"], "rect": PR(h["rect"]), "z0": h["z0"], "z1": h["z1"]} for h in headers],
           "windows": [{"id": w["id"], "tag": w["tag"], "rect": PR(w["rect"]), "sill": w["sill"], "head": w["head"]} for w in windows],
           "doors": [dict(d, rect=PR(d["rect"]), hinge=P(*d["hinge"]), leaf_end=P(*d["leaf_end"])) for d in doors],
           "rooms": [dict(r, rects=[PR(q) for q in r["rects"]], label=P(*r["label"])) for r in rooms]}
    info = {"seed": seed, "kind": kind, "rooms": N, "interior_wall_m": ti, "exterior_wall_m": te, "px_per_m": k}
    return doc, info


def add_stair(doc, W=2.0, L=2.9, treads=7):
    """A copy of the doc with an inside stair box (W x L m, the foot on the room's side) in the biggest room that has the space,
    clear of doors (and their leaves) and windows: what auto_trace hands over for a stair room. None when no room fits."""
    import copy
    d = copy.deepcopy(doc)
    k, (ox, oy) = d["px_per_m"], d["origin"]
    m = lambda r: [(r[0] - ox) / k, (r[1] - oy) / k, (r[2] - ox) / k, (r[3] - oy) / k]
    px = lambda r: [round(r[0] * k + ox, 2), round(r[1] * k + oy, 2), round(r[2] * k + ox, 2), round(r[3] * k + oy, 2)]
    rects = sorted((m(q) for r in d["rooms"] for q in r["rects"]), key=lambda q: -(q[2] - q[0]) * (q[3] - q[1]))
    avoid = [(m(dd["rect"]), 0.9) for dd in d["doors"]] + [(m(w["rect"]), 0.5) for w in d["windows"]]
    for dd in d["doors"]:                                                   # an open leaf: its swept square
        hx, hy = (dd["hinge"][0] - ox) / k, (dd["hinge"][1] - oy) / k
        lx, ly = (dd["leaf_end"][0] - ox) / k, (dd["leaf_end"][1] - oy) / k
        avoid.append(([min(hx, lx), min(hy, ly), max(hx, lx), max(hy, ly)], 0.5))
    hit = lambda b: any(b[0] < a[2] + e and a[0] - e < b[2] and b[1] < a[3] + e and a[1] - e < b[3] for a, e in avoid)
    for q in rects:
        w, h = q[2] - q[0], q[3] - q[1]
        for frm in ("n", "s", "w", "e"):
            bw, bl = (W, L) if frm in "ns" else (L, W)                      # box size along x and y
            if (h if frm in "ns" else w) < L + 1.3 or (w if frm in "ns" else h) < W + 0.6:
                continue
            for corner in (0, 1):
                if frm == "n":
                    x0 = q[0] + 0.05 if not corner else q[2] - 0.05 - bw
                    b = [x0, q[3] - 0.03 - bl, x0 + bw, q[3] - 0.03]
                elif frm == "s":
                    x0 = q[0] + 0.05 if not corner else q[2] - 0.05 - bw
                    b = [x0, q[1] + 0.03, x0 + bw, q[1] + 0.03 + bl]
                elif frm == "w":
                    y0 = q[3] - 0.05 - W if corner else q[1] + 0.05
                    b = [q[2] - 0.03 - bw, y0, q[2] - 0.03, y0 + W]
                else:
                    y0 = q[3] - 0.05 - W if corner else q[1] + 0.05
                    b = [q[0] + 0.03, y0, q[0] + 0.03 + bw, y0 + W]
                if hit(b):
                    continue
                d["stairs"] = [{"id": "stair1", "inside": True, "runs": [{"id": "flight", "rect": px(b), "from": frm, "treads": treads}]}]
                return d
    return None


def make(seed, kind="any"):
    """(plan_src.json doc, info) for this seed (the next sub-seeds' when one gives no valid layout), deterministic."""
    for k in range(50):
        d = generate(seed * 1000 + k, kind)
        if d:
            d[1]["seed"] = seed
            return d
    raise RuntimeError(f"no valid layout for seed {seed}")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("seed", type=int)
    ap.add_argument("--out")
    ap.add_argument("--kind", default="any", choices=KINDS + ("any",))
    a = ap.parse_args(argv)
    kind = a.kind if a.kind != "any" else KINDS[a.seed % len(KINDS)]
    doc, info = make(a.seed, kind)
    txt = json.dumps(doc, indent=1) + "\n"
    if a.out:
        pathlib.Path(a.out).write_text(txt)
        print(f"wrote {a.out}: {info}")
    else:
        sys.stdout.write(txt)


if __name__ == "__main__":
    main(sys.argv[1:])
