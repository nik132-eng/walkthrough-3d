"""What a CAD floor plan draws besides walls, doors and windows: tools/auto_trace.py calls detect() once the walls,
openings, rooms and scale are known.

Classical computer vision only (OpenCV morphology, connected components, contours, line profiles) plus the OCR text the
tracer already read; no cloud service, no learned weights beyond the OCR's. Every size is in metres (the scale is known by
now), so the same rules work on a small or blurred copy. Every detection carries a confidence 0..1; the tracer draws
(writes into the plan_src.json) only those at or above SHOW, and lists the rest in its report.

  columns      hatched red/orange squares at wall corners and free-standing (0.15..0.7 m a side, hatch density 15..75 %)
  stairs       runs of >= 4 parallel, equally long tread lines 0.18..0.45 m apart (a flight); the walking direction from
               an arrow along the flight (the end with an arrowhead is the top; a flight whose arrow turns into the next
               flight rises toward the turn); steps without an arrow rise toward the room they touch
  projections  box windows / sunshades: a single-line box outside an exterior window, 0.2..0.9 m deep
  north        a star-shaped symbol with four or eight spikes; north is the spike toward the largest letter beside it (N)
  annotations  every tag (D1, W2, V1, B1, CB1), dimension string and sill note read, with its position
  furniture    see furniture(): beds (pillows), bedsides, wardrobes (hatch), sofas (cushion runs), coffee and dining
               tables with chairs, TV units, mandir, rugs, kitchen counters with hob (2x2 burners) and sink, western and
               Indian WCs, wash basins."""
import math

import cv2
import numpy as np

SHOW = 0.5            # confidence at which a detection is written into the draft (lower ones: report only)


# ------------------------------------------------------------------------------------------------ helpers
def _clip(r, W, H):
    return [max(0, int(math.floor(r[0]))), max(0, int(math.floor(r[1]))), min(W, int(math.ceil(r[2]))), min(H, int(math.ceil(r[3])))]


def _box_mask(shape, rects, grow=0):
    H, W = shape
    out = np.zeros((H, W), bool)
    for r in rects:
        x0, y0, x1, y1 = _clip([r[0] - grow, r[1] - grow, r[2] + grow, r[3] + grow], W, H)
        out[y0:y1 + 1, x0:x1 + 1] = True
    return out


def _centre(r):
    return ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)


def _inside(p, r, pad=0.0):
    return r[0] - pad <= p[0] <= r[2] + pad and r[1] - pad <= p[1] <= r[3] + pad


def _inter(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _ov(a, b):
    """Intersection area / the smaller rect's area."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / max(1e-9, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def _runs1d(v):
    d = np.diff(np.concatenate([[0], v.astype(np.int8), [0]]))
    return np.nonzero(d == 1)[0], np.nonzero(d == -1)[0] - 1


def room_of(rooms, p, pad=0.0):
    for r in rooms:
        if any(_inside(p, q, pad) for q in r["rects"]):
            return r
    return None


# ------------------------------------------------------------------------------------------------ columns
def columns(m, T, ppm, walls):
    """[{rect, conf}]: hatched squares drawn in red (or the door-leaf orange of some plans) with an outline."""
    H, W = m["ink"].shape
    red = m["red"].astype(np.uint8)
    k = max(3, int(round(0.3 * T))) | 1
    cl = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(cl, connectivity=8)
    out = []
    lo, hi = max(0.6 * T, 0.12 * ppm), max(3.2 * T, 0.75 * ppm)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if not (lo <= w <= hi and lo <= h <= hi) or max(w, h) > 2.6 * min(w, h):
            continue
        sub = red[y:y + h, x:x + w]
        # trim columns/rows with little red (a door stop or leaf touching the column box)
        cs, rs = sub.mean(0), sub.mean(1)
        xs, ys = np.nonzero(cs >= 0.18)[0], np.nonzero(rs >= 0.18)[0]
        if not len(xs) or not len(ys):
            continue
        x0, x1, y0, y1 = x + xs[0], x + xs[-1] + 1, y + ys[0], y + ys[-1] + 1
        w2, h2 = x1 - x0, y1 - y0
        if not (lo <= w2 and lo <= h2):
            continue
        dens = red[y0:y1, x0:x1].mean()
        fill = (lab[y0:y1, x0:x1] == i).mean()
        if not (0.15 <= dens <= 0.8) or fill < 0.6:
            continue                        # a solid red block (a mat, a filled symbol) is not a hatched column
        # outline: the box edges carry red
        edge = np.mean([red[y0:y0 + 2, x0:x1].mean(), red[y1 - 2:y1, x0:x1].mean(), red[y0:y1, x0:x0 + 2].mean(), red[y0:y1, x1 - 2:x1].mean()])
        conf = 0.45 + 0.25 * min(1.0, edge / 0.6) + 0.15 * (1 - abs(dens - 0.42) / 0.42)
        near = any(_ov([x0, y0, x1, y1], b) > 0.2 or _dist_rect([x0, y0, x1, y1], b) <= 0.5 * T for b in walls)
        conf += 0.15 if near else -0.1
        out.append({"rect": [float(x0), float(y0), float(x1), float(y1)], "conf": round(float(min(1.0, conf)), 2)})
    return out


def _dist_rect(a, b):
    dx = max(b[0] - a[2], a[0] - b[2], 0)
    dy = max(b[1] - a[3], a[1] - b[3], 0)
    return math.hypot(dx, dy)


# ------------------------------------------------------------------------------------------------ line segments
def segments(mask, axis, minlen, close):
    """Straight runs of a mask along one axis: [(pos, s0, s1)] (pos = the line's row for 'h', column for 'v'), with gaps up
    to `close` px bridged (a symbol drawn over a line breaks it)."""
    M = mask.astype(np.uint8) if axis == "h" else np.ascontiguousarray(mask.T).astype(np.uint8)
    if close > 1:
        M = cv2.morphologyEx(M, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (int(close) | 1, 1)))
    M = cv2.morphologyEx(M, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(minlen), 1)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(M, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if h > 6:                           # a thick bar, not a line
            continue
        out.append((y + (h - 1) / 2, float(x), float(x + w - 1)))
    return sorted(out)


# ------------------------------------------------------------------------------------------------ stairs
def stairs(m, T, ppm, rooms, walls):
    """[{runs: [{rect, from, treads}], conf, arrow}] one entry per flight (a dog-leg is two flights)."""
    dark = m["dark"]
    H, W = dark.shape
    minlen = max(8, int(0.5 * ppm))
    # furniture drawn over a flight (dining chairs) hides parts of the tread lines: coloured ink may bridge a gap
    bridge = dark | m["orange"] | m["blue"] | m["red"] | m.get("cyan", np.zeros_like(dark)) | m.get("magenta", np.zeros_like(dark))
    flights = []
    used = set()
    for axis in ("h", "v"):                 # treads drawn as horizontal lines: the flight runs along y
        segs = [s for s in segments(bridge, axis, minlen, close=max(3, int(0.1 * ppm)))]
        segs = [s for s in segs if _dark_share(dark, axis, s) >= 0.5]
        tol = max(3.0, 0.05 * ppm)
        smin, smax = 0.18 * ppm, 0.45 * ppm
        n = len(segs)
        for i in range(n):
            if (axis, i) in used:
                continue
            chain = [i]
            last = segs[i]
            step = None
            for j in range(i + 1, n):
                p, a, b = segs[j]
                d = p - last[0]
                if d < 0.6 * smin:
                    continue
                if d > smax * 1.6:
                    break
                if _same_extent((a, b), segs[i][1:]) and smin <= d <= smax and \
                        (step is None or abs(d - step) <= 0.3 * step):
                    step = d if step is None else step
                    chain.append(j)
                    last = segs[j]
            if len(chain) < 4:
                continue
            for j in chain:
                used.add((axis, j))
            ps = [segs[j][0] for j in chain]
            # lines may overshoot into a wall or under a symbol: the inner quartiles of their ends
            a0 = float(np.percentile([segs[j][1] for j in chain], 75))
            a1 = float(np.percentile([segs[j][2] for j in chain], 25))
            sp = float(np.median(np.diff(ps)))
            lo, hi = ps[0], ps[-1]
            # a boundary line one step beyond the first/last tread closes the flight (often longer than the treads)
            for k, sign in ((0, -1), (1, 1)):
                want = (lo if k == 0 else hi) + sign * sp
                if any(abs(p - want) <= max(3, 0.25 * sp) and a <= a0 + 3 * tol and b >= a1 - 3 * tol for p, a, b in segs):
                    if k == 0:
                        lo = want
                    else:
                        hi = want
            # tread lines run on into the side walls (bridged through their red): keep the clear width between the walls
            for w in walls:
                if axis == "h":
                    cov = min(w[3], hi) - max(w[1], lo)
                    if cov >= 0.8 * (hi - lo):
                        if a0 < w[2] < (a0 + a1) / 2:
                            a0 = w[2]
                        if (a0 + a1) / 2 < w[0] < a1:
                            a1 = w[0]
                else:
                    cov = min(w[2], hi) - max(w[0], lo)
                    if cov >= 0.8 * (hi - lo):
                        if a0 < w[3] < (a0 + a1) / 2:
                            a0 = w[3]
                        if (a0 + a1) / 2 < w[1] < a1:
                            a1 = w[1]
            rect = [a0, lo, a1, hi] if axis == "h" else [lo, a0, hi, a1]
            treads = int(round((hi - lo) / sp))
            # not a wall: a flight is mostly empty between its lines
            ra = (rect[2] - rect[0]) * (rect[3] - rect[1])
            if any(_inter(rect, w) > 0.5 * ra for w in walls):
                continue
            flights.append({"rect": [round(v, 1) for v in rect], "along": "y" if axis == "h" else "x", "treads": treads,
                            "step_m": round(sp / ppm, 3), "lines": len(chain)})
    out = []
    arrows = m.get("yellow")
    for f in flights:
        d, how, arrow = direction(m, f, ppm, rooms, flights)
        f["from"] = d
        conf = 0.55 + 0.1 * min(3, f["lines"] - 4) / 3 + (0.25 if how in ("arrowhead", "turn") else 0.1 if how == "room" else 0)
        width = (f["rect"][2] - f["rect"][0]) if f["along"] == "y" else (f["rect"][3] - f["rect"][1])
        if not (0.6 * ppm <= width <= 3.0 * ppm):
            conf -= 0.3
        opp = {"n": "s", "s": "n", "e": "w", "w": "e"}
        land = landing(m, f, d, ppm, walls) or landing(m, f, opp[d], ppm, walls)    # at either end: the arrow may mark the upper flight
        if land:
            conf += 0.05
        out.append({"rect": f["rect"], "from": d, "treads": f["treads"], "conf": round(min(1.0, conf), 2),
                    "direction_from": how, "step_m": f["step_m"], "arrow": arrow, "landing": land})
    del arrows
    return out


def landing(m, f, frm, ppm, walls):
    """The landing a flight starts from, drawn as a square with two diagonals that meet in the middle of the flight's first
    edge and run out to the far corners (the winder / landing mark of Indian plans): its rect [x0, y0, x1, y1] or None.
    The zone is the flight's own width, from its `frm` end outward, up to 1.8 m deep; the depth is where the diagonals end."""
    x0, y0, x1, y1 = f["rect"]
    dark = m["dark"].astype(np.uint8)
    H, W = dark.shape
    along_x = f["along"] == "x"
    reach = int(1.8 * ppm)
    # zone beside the flight's start edge
    if frm == "s":
        z = [x0, y1, x1, y1 + reach]
    elif frm == "n":
        z = [x0, y0 - reach, x1, y0]
    elif frm == "w":
        z = [x0 - reach, y0, x0, y1]
    else:
        z = [x1, y0, x1 + reach, y1]
    zx0, zy0, zx1, zy1 = _clip(z, W, H)
    if zx1 - zx0 < 0.4 * ppm or zy1 - zy0 < 0.4 * ppm:
        return None
    sub = dark[zy0:zy1 + 1, zx0:zx1 + 1] * 255
    width = (y1 - y0) if along_x else (x1 - x0)
    segs = cv2.HoughLinesP(sub, 1, np.pi / 180, threshold=max(15, int(0.25 * ppm)), minLineLength=int(0.3 * width),
                           maxLineGap=max(3, int(0.06 * ppm)))
    if segs is None or len(segs) == 0:
        return None
    segs = np.asarray(segs).reshape(-1, 4)                      # OpenCV 4: (N, 1, 4), 5: (N, 4)
    # work in flight coordinates: u across the flight (0..width), v away from the start edge (0..)
    def uv(px, py):
        px, py = px + zx0, py + zy0
        if frm == "s":
            return px - x0, py - y1
        if frm == "n":
            return px - x0, y0 - py
        if frm == "w":
            return py - y0, x0 - px
        return py - y0, px - x1
    sl = {1: [], -1: []}
    for a in segs:
        (ua, va), (ub, vb) = uv(a[0], a[1]), uv(a[2], a[3])
        if va > vb:
            ua, va, ub, vb = ub, vb, ua, va                     # a is the end nearer the start edge
        du, dv = ub - ua, vb - va
        ang = math.degrees(math.atan2(abs(du), abs(dv) + 1e-9))   # from the flight axis
        if not 25 <= ang <= 65 or math.hypot(du, dv) < 0.3 * width:
            continue
        # the near end sits at the start edge (v ~ 0)
        if va > 0.12 * width:
            continue
        sl[1 if du > 0 else -1].append((ua, va, ub, vb))
    if not sl[1] or not sl[-1]:
        return None
    best = None
    for p in sl[1]:
        for q in sl[-1]:
            # they meet in the middle of the edge and spread to the two sides
            if abs(p[0] - width / 2) > 0.2 * width or abs(q[0] - width / 2) > 0.2 * width:
                continue
            if not (p[2] > 0.7 * width and q[2] < 0.3 * width) and not (q[2] > 0.7 * width and p[2] < 0.3 * width):
                continue
            depth = max(p[3], q[3])
            if 0.35 * ppm <= depth <= 1.8 * ppm and (best is None or depth > best):
                best = depth
    if best is None:
        return None
    dep = best
    if frm == "s":
        r = [x0, y1, x1, y1 + dep]
    elif frm == "n":
        r = [x0, y0 - dep, x1, y0]
    elif frm == "w":
        r = [x0 - dep, y0, x0, y1]
    else:
        r = [x1, y0, x1 + dep, y1]
    # a wall right beyond the diagonals' end closes the landing: reach it
    for w in walls:
        if frm == "s" and w[0] <= x0 + 2 and w[2] >= x1 - 2 and 0 <= w[1] - r[3] <= 0.25 * ppm:
            r[3] = w[1]
        elif frm == "n" and w[0] <= x0 + 2 and w[2] >= x1 - 2 and 0 <= r[1] - w[3] <= 0.25 * ppm:
            r[1] = w[3]
        elif frm == "w" and w[1] <= y0 + 2 and w[3] >= y1 - 2 and 0 <= r[0] - w[2] <= 0.25 * ppm:
            r[0] = w[2]
        elif frm == "e" and w[1] <= y0 + 2 and w[3] >= y1 - 2 and 0 <= w[0] - r[2] <= 0.25 * ppm:
            r[2] = w[0]
    return [round(float(v), 1) for v in r]


def _same_extent(p, q):
    """Two tread lines cover the same stretch (one may run on into a wall or under a symbol drawn over it)."""
    ov = min(p[1], q[1]) - max(p[0], q[0])
    lp, lq = p[1] - p[0], q[1] - q[0]
    return ov >= 0.85 * min(lp, lq) and min(lp, lq) >= 0.6 * max(lp, lq)


def _dark_share(dark, axis, s):
    p, a, b = s
    r = int(round(p))
    v = dark[max(0, r - 1):r + 2, int(a):int(b) + 1] if axis == "h" else dark[int(a):int(b) + 1, max(0, r - 1):r + 2].T
    return float(v.any(axis=0).mean()) if v.size else 0.0


def direction(m, f, ppm, rooms, flights):
    """(from edge, how, arrow found): the edge the flight starts from (its bottom). how: arrowhead | turn | room | none.
    The arrow is a straight shaft along the flight in its middle part, in one ink colour; its head is two short strokes
    beside the shaft at one end (tread lines across the shaft are removed first); a dog-leg arrow has no head on the
    first flight but turns at the landing into the next one, so that flight rises toward the turn."""
    x0, y0, x1, y1 = f["rect"]
    H, W = m["ink"].shape
    along_x = f["along"] == "x"
    ends = ("w", "e") if along_x else ("n", "s")
    mid = (y0 + y1) / 2 if along_x else (x0 + x1) / 2
    L = (x1 - x0) if along_x else (y1 - y0)
    cands = []
    for name in ("yellow", "orange", "dark"):          # an arrow colour first
        M = m[name] if along_x else np.ascontiguousarray(m[name].T)   # rows = across the flight, cols = along it
        k = max(3, int(0.05 * ppm)) | 1               # symbols drawn over the shaft break it for a pixel or two
        M = cv2.morphologyEx(M.astype(np.uint8), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1))).astype(bool)
        u0, u1, v0, v1 = (x0, x1, y0, y1) if along_x else (y0, y1, x0, x1)
        found = []
        for r in range(int(v0 + 0.15 * (v1 - v0)), int(v1 - 0.15 * (v1 - v0)) + 1):
            st, en = _runs1d(M[r, int(u0):int(u1) + 1])
            for a, z in zip(st, en):
                if z - a >= 0.6 * L:
                    found.append((r, u0 + a, u0 + z))
        # one candidate per line (a 2-3 px thick line gives several rows)
        for r, a, z in found:
            if not any(abs(r - c[0]) <= 4 and c[3] == name for c in cands):
                cands.append((r, a, z, name, M))
        if cands:
            break
    turned = None
    for pos, a, z, name, M in sorted(cands, key=lambda c: abs(c[0] - mid)):
        Hm, Wm = M.shape
        row = M[int(pos)]
        lim = int(1.5 * ppm)                              # the shaft may run on past the flight (to a turn)
        a0_, z0_ = a, z
        a, z = int(a), int(z)
        while a > 0 and row[a - 1] and a > a0_ - lim:
            a -= 1
        while z < len(row) - 1 and row[z + 1] and z < z0_ + lim:
            z += 1
        k = max(5, int(0.3 * ppm)) | 1
        across = cv2.morphologyEx(M.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, k))).astype(bool)
        A = M & ~across                                   # without lines across the shaft (treads of the same colour)
        reach = max(4, int(0.18 * ppm))

        def head(tip, back):
            n = 0
            for side in (-1, 1):
                rs = sorted((pos + side * 2, pos + side * reach))
                us = sorted((tip, tip + back * reach))
                sub = A[max(0, int(rs[0])):min(Hm, int(rs[1]) + 1), max(0, int(us[0])):min(Wm, int(us[1]) + 1)]
                n += int(sub.size > 0 and sub.sum() >= 0.5 * reach)
            return n

        def turn(tip):
            if name == "dark":
                return False                               # dark treads would look like a turn
            for side in (-1, 1):
                rs = sorted((pos + side * 2, pos + side * 0.45 * ppm))
                sub = M[max(0, int(rs[0])):min(Hm, int(rs[1]) + 1), max(0, int(tip) - 3):min(Wm, int(tip) + 4)]
                if sub.size and sub.any(axis=1).mean() > 0.85:
                    return True
            return False
        h0, h1 = head(a, 1), head(z, -1)
        if h0 != h1 and max(h0, h1) == 2:
            up = 0 if h0 > h1 else 1
            return ends[1 - up], "arrowhead", True
        t0, t1 = turn(a), turn(z)
        if t0 != t1 and turned is None:
            turned = 0 if t0 else 1
    if turned is not None:
        return ends[1 - turned], "turn", True
    best = bool(cands)
    # no arrow: steps rise toward the room (or verandah) they lead into
    pad = 0.4 * ppm
    beyond = [(x0 - pad, (y0 + y1) / 2), (x1 + pad, (y0 + y1) / 2)] if along_x else \
        [((x0 + x1) / 2, y0 - pad), ((x0 + x1) / 2, y1 + pad)]
    inr = [room_of(rooms, p) is not None for p in beyond]
    if inr[0] != inr[1]:
        up = 0 if inr[0] else 1
        return ends[1 - up], "room", bool(best)
    return ends[0], "none", bool(best)


# ------------------------------------------------------------------------------------------------ projections
def projections(m, T, ppm, windows, rooms):
    """[{rect, conf, window}]: a box drawn with single lines outside an exterior window (box window, sunshade)."""
    dark = m["dark"] | m["ink"]
    H, W = dark.shape
    out = []
    for w in windows:
        r = w["rect"]
        horiz = (r[2] - r[0]) >= (r[3] - r[1])
        # which side is outside: no room just beyond that face
        c = _centre(r)
        off = 0.3 * ppm
        if horiz:
            s0, s1 = r[0], r[2]
            out_a, out_b = room_of(rooms, (c[0], r[1] - off)) is None, room_of(rooms, (c[0], r[3] + off)) is None
            side = -1 if out_a and not out_b else 1 if out_b and not out_a else 0
            face = r[1] if side < 0 else r[3]
        else:
            s0, s1 = r[1], r[3]
            out_a, out_b = room_of(rooms, (r[0] - off, c[1])) is None, room_of(rooms, (r[2] + off, c[1])) is None
            side = -1 if out_a and not out_b else 1 if out_b and not out_a else 0
            face = r[0] if side < 0 else r[2]
        if not side:
            continue
        found = None
        for dpx in range(max(3, int(0.2 * ppm)), int(0.9 * ppm)):
            p = int(round(face + side * dpx))
            if not (0 <= p < (H if horiz else W)):
                break
            seg = dark[p, int(s0):int(s1) + 1] if horiz else dark[int(s0):int(s1) + 1, p]
            if seg.size and seg.mean() >= 0.85:
                found = p
                break
        if found is None:
            continue
        # the far line's ends, then the two legs back to the wall face
        row = dark[found] if horiz else dark[:, found]
        a = int(s0)
        while a > 0 and row[a - 1]:
            a -= 1
        b = int(s1)
        while b < len(row) - 1 and row[b + 1]:
            b += 1
        if (b - a) > 3.0 * (s1 - s0) + 2 * ppm:
            continue                         # a long line (a boundary or dimension line), not a box
        lo, hi = sorted((face, found))
        legs = []
        for e in (a, b):
            seg = dark[int(lo):int(hi) + 1, max(0, e - 2):e + 3] if horiz else dark[max(0, e - 2):e + 3, int(lo):int(hi) + 1]
            legs.append(seg.any(axis=1 if horiz else 0).mean() if seg.size else 0)
        if min(legs) < 0.7:
            continue
        rect = [float(a), float(lo), float(b), float(hi)] if horiz else [float(lo), float(a), float(hi), float(b)]
        conf = 0.55 + 0.25 * min(1.0, (min(legs) - 0.7) / 0.3) + 0.1
        out.append({"rect": rect, "conf": round(min(1.0, conf), 2), "window": w.get("id"),
                    "depth_m": round((hi - lo) / ppm, 2)})
    return out


# ------------------------------------------------------------------------------------------------ compass
def north(m, T, ppm, house, texts):
    """{deg, at, conf} or None. deg: 0 = up on the image, clockwise."""
    ink = (m["ink"] | m["blue"]).astype(np.uint8)
    H, W = ink.shape
    cl = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(cl, connectivity=8)
    best = None
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if not (0.35 * ppm <= w <= 2.5 * ppm and 0.35 * ppm <= h <= 2.5 * ppm) or max(w, h) > 1.3 * min(w, h):
            continue
        fill = a / (w * h)
        if not (0.06 <= fill <= 0.55):
            continue
        comp = (lab[y:y + h, x:x + w] == i).astype(np.float32)
        # the star's middle is where its ink is densest (a letter merged into it shifts the bounding box, not this)
        blur = cv2.GaussianBlur(comp, (0, 0), max(2.0, min(w, h) / 8))
        jy, jx = np.unravel_index(int(np.argmax(blur)), blur.shape)
        cx, cy = x + jx + 0.5, y + jy + 0.5
        ys, xs = np.nonzero(comp)
        dx, dy = xs + x - cx, ys + y - cy
        rr = np.hypot(dx, dy)
        R = float(np.percentile(rr, 80))
        sel = (rr > 0.45 * R) & (rr < 1.0 * R)
        if sel.sum() < 10:
            continue
        ang = (np.degrees(np.arctan2(dx[sel], -dy[sel])) + 360) % 360
        hist, _ = np.histogram(ang, bins=36, range=(0, 360))
        peaks = [k for k in range(36) if hist[k] >= 0.5 * hist.max() and hist[k] >= hist[k - 1] and hist[k] >= hist[(k + 1) % 36]]
        # spikes: peaks about 90 degrees apart, with empty sectors between them
        if len(peaks) < 4 or (hist < 0.15 * hist.max()).sum() < 10:
            continue
        quad = sum(1 for k in peaks if any(abs(((k - p) * 10 + 180) % 360 - 180 - 90) <= 15 for p in peaks))
        if quad < 4:
            continue
        inside = house[0] < cx < house[2] and house[1] < cy < house[3]
        score = quad + (0 if inside else 2)
        far = rr > 1.25 * R                         # ink well beyond the spikes: a letter joined to the symbol
        merged = None
        if far.sum() >= 8:
            fa = np.degrees(np.arctan2(dx[far], -dy[far]))
            h2, _ = np.histogram((fa + 360) % 360, bins=72, range=(0, 360))
            merged = (float(np.argmax(h2)) * 5 + 2.5, int(h2.max()), int(np.sort(h2)[-2]) if len(h2) > 1 else 0)
        if best is None or score > best[0]:
            best = (score, cx, cy, R, i, merged)
    if not best:
        return None
    _, cx, cy, R, ci, merged = best
    # letters around the star: small components within 2 R; the largest one is N
    letters = []
    for i in range(1, n):
        if i == ci:
            continue
        x, y, w, h, a = st[i]
        lx, ly = x + w / 2, y + h / 2
        d = math.hypot(lx - cx, ly - cy)
        if R * 0.8 <= d <= 2.2 * R and max(w, h) <= 0.6 * ppm and a >= 8:
            letters.append((a, lx, ly))
    if letters:
        letters.sort(reverse=True)
        a, lx, ly = letters[0]
        deg = (math.degrees(math.atan2(lx - cx, -(ly - cy))) + 360) % 360
        sure = len(letters) == 1 or letters[0][0] >= 1.3 * letters[1][0]
        conf = 0.85 if sure else 0.55
    elif merged:
        deg, conf = merged[0], 0.7
    else:
        deg, conf = 0.0, 0.4
    snap = round(deg / 45) * 45
    deg = snap % 360 if abs(deg - snap) <= 12 else round(deg / 5) * 5 % 360     # drawn arrows point along 45-degree steps
    return {"deg": float(deg), "at": [round(cx, 1), round(cy, 1)], "conf": conf}


# ------------------------------------------------------------------------------------------------ text
def annotations(texts):
    """Tags, dimension strings and sill notes read on the drawing (de-duplicated by the tracer's OCR merge)."""
    out = []
    if not texts:
        return out
    for t in texts["tags"]:
        out.append({"kind": "tag", "text": t["tag"], "c": [round(t["c"][0], 1), round(t["c"][1], 1)]})
    for d in texts["dims"]:
        out.append({"kind": "dim", "text": d.get("text", "")[:24], "ft": round(d["ft"], 4), "c": [round(d["c"][0], 1), round(d["c"][1], 1)]})
    for s in texts["sills"]:
        out.append({"kind": "sill", "text": f"S.L.{s['in']:g}\"", "c": [round(s["c"][0], 1), round(s["c"][1], 1)]})
    return out


# ------------------------------------------------------------------------------------------------ furniture
def colour_classes(rgb):
    """Per-pixel ink classes used by the symbol rules: dark, grey (light neutral ink: sanitary ware, sinks), and the
    CAD colours (orange, cyan, magenta, blue, red, yellow, pink)."""
    f = rgb.astype(np.int16)
    mx, mn = f.max(2), f.min(2)
    chroma = mx - mn
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV_FULL)
    hue = hsv[..., 0].astype(np.float32) * (360 / 256)
    col = (chroma >= 30) & (mx >= 90)
    neutral = chroma < 30
    return {
        "dark": neutral & (mn < 110),
        "grey": neutral & (mn >= 110) & (mn < 232),
        "orange": col & (hue >= 12) & (hue < 45),
        "yellow": col & (hue >= 45) & (hue < 75),
        "green": col & (hue >= 75) & (hue < 160),
        "cyan": col & (hue >= 160) & (hue < 200),
        "blue": col & (hue >= 200) & (hue < 260),
        "magenta": col & (hue >= 260) & (hue < 330),
        "red": col & ((hue >= 330) | (hue < 12)),
    }


def symbol_ink(rgb, walls, doors, windows, rooms, columns_, flights, items, ppm):
    """Ink that can belong to furniture symbols: inside a room, not a wall/door/window/column, not text, not dimension or
    arrow lines (yellow), not long straight lines (room outlines, dimension lines), no dark tread lines in a flight."""
    H, W = rgb.shape[:2]
    cc = colour_classes(rgb)
    ink = np.zeros((H, W), bool)
    for k in ("dark", "grey", "orange", "cyan", "magenta", "blue", "red", "green"):
        ink |= cc[k]
    inroom = _box_mask((H, W), [q for r in rooms for q in r["rects"]], grow=-1)
    ink &= inroom
    g = max(2, int(0.02 * ppm))
    ink &= ~_box_mask((H, W), walls + [w["rect"] for w in windows] + [c["rect"] for c in columns_], grow=g)
    for d in doors:                          # the opening and the leaf (a bar from the hinge to the leaf end)
        ink &= ~_box_mask((H, W), [d["rect"]], grow=g)
        a, b = d["hinge"], d["leaf_end"]
        cv2.line(ink.view(np.uint8), (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), 0, max(3, int(0.14 * ppm)))
    for _, box, _ in items or []:
        x0, y0, x1, y1 = _clip([box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2], W, H)
        ink[y0:y1, x0:x1] = False
    for f in flights:
        x0, y0, x1, y1 = _clip(f["rect"], W, H)
        sub = ink[y0:y1 + 1, x0:x1 + 1]
        sub &= ~(cc["dark"] | cc["grey"])[y0:y1 + 1, x0:x1 + 1]
    # long straight lines of any colour are outlines or dimension lines, not furniture
    u8 = ink.astype(np.uint8)
    L = max(9, int(2.6 * ppm))
    longl = cv2.morphologyEx(u8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (L, 1))) | \
        cv2.morphologyEx(u8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, L)))
    ink &= ~longl.astype(bool)
    return ink, cc


TYPE_OF_ROOM = {"bed": ("bedroom", "other"), "wc": ("toilet", "other", "wash", "lobby"), "squat_pan": ("toilet", "other", "wash"),
                "hob": ("kitchen", "dining", "other"), "sink": ("kitchen", "dining", "other", "wash"),
                "mandir": ("pooja", "living", "other")}


def _fill_holes(u8):
    ff = u8.copy()
    h, w = ff.shape
    mask = np.zeros((h + 2, w + 2), np.uint8)
    pad = cv2.copyMakeBorder(ff, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    mask = np.zeros((h + 4, w + 4), np.uint8)
    cv2.floodFill(pad, mask, (0, 0), 2)
    return ((pad[1:-1, 1:-1] != 2)).astype(np.uint8)


def _holes(comp, ppm, lo=0.04, hi=0.35):
    """Enclosed white cells inside a component: [(x, y, w, h)] in component pixels, sides lo..hi m."""
    filled = _fill_holes(comp)
    holes = (filled & (1 - comp)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(holes, connectivity=4)
    return [tuple(st[i][:4]) for i in range(1, n) if lo * ppm <= st[i][2] <= hi * ppm and lo * ppm <= st[i][3] <= hi * ppm]


def _near_wall(rect, walls, ppm, within=0.3, long_side=False):
    """(side, distance m) of the nearest wall face to the rect: side n/e/s/w is where the wall is. long_side: only a
    wall along the rect's long side (the back of a wardrobe or sofa)."""
    best = None
    horiz = (rect[2] - rect[0]) >= (rect[3] - rect[1])
    for w in walls:
        ovx = min(rect[2], w[2]) - max(rect[0], w[0])
        ovy = min(rect[3], w[3]) - max(rect[1], w[1])
        if ovx > 0.3 * (rect[2] - rect[0]) and (horiz or not long_side):
            for side, d in (("n", rect[1] - w[3]), ("s", w[1] - rect[3])):
                if -0.12 * ppm <= d <= within * ppm and (best is None or d < best[1]):
                    best = (side, d)
        if ovy > 0.3 * (rect[3] - rect[1]) and (not horiz or not long_side):
            for side, d in (("w", rect[0] - w[2]), ("e", w[0] - rect[2])):
                if -0.12 * ppm <= d <= within * ppm and (best is None or d < best[1]):
                    best = (side, d)
    return (best[0], best[1] / ppm) if best else (None, None)


OPP = {"n": "s", "s": "n", "e": "w", "w": "e"}


def furniture(rgb, m, T, ppm, rooms, walls, doors, windows, cols, flights, items, texts):
    """[{type, rect, face, room, conf, why}] furniture symbols, by colour, size (metres), shape and the room they are in."""
    ink, cc = symbol_ink(rgb, walls, doors, windows, rooms, cols, flights, items, ppm)
    H, W = ink.shape
    out = []
    taken = np.zeros((H, W), bool)

    def add(typ, rect, conf, why, face=None, room=None):
        rect = [round(float(v), 1) for v in rect]
        rm = room or room_of(rooms, _centre(rect))
        if face is None:
            side, _ = _near_wall(rect, walls, ppm)
            face = OPP[side] if side else None
        it = {"type": typ, "rect": rect, "conf": round(float(min(1.0, conf)), 2), "why": why,
              "room": rm["id"] if rm else None}
        if face:
            it["face"] = face
        out.append(it)
        x0, y0, x1, y1 = _clip(rect, W, H)
        taken[y0:y1 + 1, x0:x1 + 1] = True
        return it

    rtype = lambda r: (r or {}).get("type", "other")
    # 1. wardrobes: many parallel diagonal hatch strokes in a long narrow box against a wall
    colr = (cc["orange"] | cc["cyan"] | cc["red"] | cc["magenta"]) & _box_mask((H, W), [q for r in rooms for q in r["rects"]], grow=int(0.1 * ppm))
    # diagonal strokes: the coloured ink minus its horizontal and vertical lines, in pieces 0.1 m or longer
    u8 = colr.astype(np.uint8)
    kl = max(7, int(0.22 * ppm))
    hv = cv2.morphologyEx(u8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (kl, 1))) | \
        cv2.morphologyEx(u8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kl)))
    diag = (u8 & ~hv).astype(np.uint8)
    n0, lab0, st0, cen0 = cv2.connectedComponentsWithStats(diag, connectivity=8)
    hatch = np.zeros((H, W), np.uint8)
    mids = []
    for i in range(1, n0):
        x, y, w, h, a_ = st0[i]
        ln = math.hypot(w, h)
        if ln >= 0.1 * ppm and min(w, h) >= 0.15 * max(w, h) and a_ <= 2.5 * ln:   # a slanted thin stroke
            hatch[lab0 == i] = 1
            mids.append(tuple(cen0[i]))
    k = max(3, int(0.12 * ppm)) | 1
    hb = cv2.morphologyEx(hatch, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(hb, connectivity=8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        S, L = sorted((w / ppm, h / ppm))
        if not (0.3 <= S <= 0.9 and 0.7 <= L <= 3.2):
            continue
        nl = sum(1 for p in mids if x <= p[0] <= x + w and y <= p[1] <= y + h)
        if nl < 5:
            continue
        # grow to the coloured outline around the hatch
        r = [x, y, x + w, y + h]
        cm = colr[max(0, y - 6):y + h + 6, max(0, x - 6):x + w + 6]
        ys, xs = np.nonzero(cm)
        if len(xs):
            r = [max(0, x - 6) + xs.min(), max(0, y - 6) + ys.min(), max(0, x - 6) + xs.max(), max(0, y - 6) + ys.max()]
        rm = room_of(rooms, _centre(r))
        side, dist = _near_wall(r, walls, ppm, 0.35, long_side=True)
        if not side or colr[int(r[1]):int(r[3]) + 1, int(r[0]):int(r[2]) + 1].mean() > 0.45:
            continue                         # a wardrobe stands against a wall; a solid patterned block is a mat
        conf = 0.55 + 0.05 * min(4, nl - 4) + (0.15 if side else -0.15)
        add("wardrobe", r, conf, f"{nl} hatch strokes", OPP[side] if side else None, rm)
    # 2. components of the remaining symbol ink
    kk = max(3, int(0.05 * ppm)) | 1
    cl = cv2.morphologyEx((ink & ~taken).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((kk, kk), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(cl, connectivity=8)
    comps = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if max(w, h) < 0.08 * ppm:
            continue
        sel = (lab[y:y + h, x:x + w] == i)
        px = sel & ink[y:y + h, x:x + w]
        tot = max(1, int(px.sum()))
        frac = {c: float((px & v[y:y + h, x:x + w]).sum()) / tot for c, v in cc.items()}
        comps.append({"i": i, "rect": [x, y, x + w - 1, y + h - 1], "w": w / ppm, "h": h / ppm, "mask": sel.astype(np.uint8),
                      "px": px, "frac": frac, "room": room_of(rooms, (x + w / 2, y + h / 2)), "dens": tot / (w * h)})
    used = set()

    def inside_comps(r, pred=lambda c: True):
        return [c for c in comps if c["i"] not in used and _ov(c["rect"], r) > 0.8 and pred(c)]

    # 2a. beds: a large component holding two pillows (elongated blobs side by side near one end)
    for c in sorted(comps, key=lambda c: -c["w"] * c["h"]):
        if c["i"] in used:
            continue
        S, L = sorted((c["w"], c["h"]))
        if not (1.0 <= S <= 2.6 and 1.6 <= L <= 2.8) or c["frac"]["orange"] > 0.3:
            continue
        x0, y0, x1, y1 = c["rect"]
        # the frame: dark/grey/cyan ink of the component that forms the big rectangle (bedsides lie outside it)
        sub = c["px"]
        rows, colsum = sub.mean(1), sub.mean(0)
        pil = [p for p in comps if p is not c and _ov(p["rect"], c["rect"]) > 0.9 and 0.1 <= min(p["w"], p["h"]) <= 0.4
               and 0.3 <= max(p["w"], p["h"]) <= 0.8]
        pil += [p for p in _pillows(c, ppm)]
        if len(pil) < 2:
            continue
        frame = _frame(c, ppm)
        pc = np.mean([_centre(p["rect"]) for p in pil], axis=0)
        fx = (frame[0] + frame[2]) / 2
        fy = (frame[1] + frame[3]) / 2
        fw, fh = frame[2] - frame[0], frame[3] - frame[1]
        dx, dy = (pc[0] - fx) / fw, (pc[1] - fy) / fh
        head = ("w" if dx < 0 else "e") if abs(dx) > abs(dy) else ("n" if dy < 0 else "s")
        used.add(c["i"])
        for p in pil:
            if "i" in p:
                used.add(p["i"])
        conf = 0.6 + 0.15 * min(2, len(pil)) / 2 + (0.1 if rtype(c["room"]) == "bedroom" else 0)
        add("bed", frame, conf, f"{len(pil)} pillows, head {head}", OPP[head], c["room"])
        # bedsides: ink of the component outside the frame, beside the head end
        for bs in _outside_parts(c, frame, ppm):
            S2, L2 = sorted(((bs[2] - bs[0]) / ppm, (bs[3] - bs[1]) / ppm))
            if 0.15 <= S2 and L2 <= 0.7:
                add("bedside", bs, 0.6, "box beside the bed head", OPP[head], c["room"])
    for c in comps:
        if c["i"] in used:
            continue
        r, f, S, L = c["rect"], c["frac"], min(c["w"], c["h"]), max(c["w"], c["h"])
        t = rtype(c["room"])
        side, dist = _near_wall(r, walls, ppm)
        holes = None

        def nholes(lo=0.04, hi=0.3):
            return len(_holes(c["mask"], ppm, lo, hi))
        # dining set: chairs (orange) around a table carrying plates/mats (cyan/magenta)
        if f["orange"] > 0.4 and (f["cyan"] + f["magenta"]) > 0.08 and 1.0 <= L <= 3.2 and S >= 0.9:
            tm = c["px"] & ((cc["cyan"] | cc["magenta"])[r[1]:r[3] + 1, r[0]:r[2] + 1])
            ys, xs = np.nonzero(tm)
            tr = [r[0] + xs.min() - 0.05 * ppm, r[1] + ys.min() - 0.05 * ppm, r[0] + xs.max() + 0.05 * ppm, r[1] + ys.max() + 0.05 * ppm]
            # the table runs to the component's edge along the side without chairs
            if (tr[2] - tr[0]) < (tr[3] - tr[1]):
                tr[1], tr[3] = r[1], r[3]
            else:
                tr[0], tr[2] = r[0], r[2]
            used.add(c["i"])
            add("dining_table", tr, 0.75, "table with plates and place mats", None, c["room"])
            for chair in _chairs(r, tr, ppm):
                add("chair", chair[0], 0.6, "chair beside the table", chair[1], c["room"])
            continue
        # TV: a long thin blue bar (the screen), inside the room (a window is in the wall)
        if f["blue"] > 0.3 and L >= 0.7 and S <= 0.6:
            box = list(r)
            for o in comps:                      # the unit drawn around the screen
                if o is not c and o["i"] not in used and _ov(o["rect"], r) > 0.8 and max(o["w"], o["h"]) <= 2.8:
                    box = [min(box[0], o["rect"][0]), min(box[1], o["rect"][1]), max(box[2], o["rect"][2]), max(box[3], o["rect"][3])]
                    used.add(o["i"])
            used.add(c["i"])
            add("tv_unit", box, 0.7, "screen bar", None, c["room"])
            continue
        # sofa: orange seat run(s), at least 1.2 m long and 0.45 m deep, in a living room
        if f["orange"] > 0.6 and L >= 1.2 and S >= 0.4 and t in ("living", "other", "lobby", "verandah", "bedroom"):
            used.add(c["i"])
            for part in _arms(c, ppm):
                a, b = sorted(((part[2] - part[0]) / ppm, (part[3] - part[1]) / ppm))
                if b >= 0.8:
                    sd, _ = _near_wall(part, walls, ppm, 0.6, long_side=True)
                    add("sofa", part, 0.7, "seat run with cushions", OPP[sd] if sd else None, c["room"])
            arms = _arms(c, ppm)
            for o in comps:                  # the cushions and back drawn inside the seat run
                if o["i"] not in used and any(_ov(o["rect"], a_) > 0.8 for a_ in arms) and o["frac"]["orange"] > 0.5:
                    used.add(o["i"])
            continue
        # coffee table: a magenta (or plain) rectangle in the open floor of a living room
        if f["magenta"] > 0.5 and 0.35 <= S <= 1.1 and 0.5 <= L <= 1.9:
            used.add(c["i"])
            add("coffee_table", r, 0.7, "magenta table outline", None, c["room"])
            continue
        # pooja unit: the stepped orange outline against a wall of a pooja room
        if t == "pooja" and f["orange"] > 0.5 and 0.5 <= L <= 2.0 and S <= 0.8 and side:
            used.add(c["i"])
            add("mandir", r, 0.7, "stepped outline against the pooja wall", OPP[side], c["room"])
            continue
        # hob: four burner cells in a 2 x 2 box
        if 0.3 <= S <= 0.9 and L <= 1.0 and t in TYPE_OF_ROOM["hob"]:
            hs = _holes(c["mask"], ppm, 0.04, 0.25)
            dense = c["dens"] >= 0.35 and L / max(S, 1e-6) <= 1.5 and S >= 0.4
            if _grid2x2(hs) or dense:
                used.add(c["i"])
                add("hob", r, 0.75 if _grid2x2(hs) else 0.6, "2 x 2 burners" if _grid2x2(hs) else "dense square burner plate", None, c["room"])
                continue
        # Indian WC: a dense pan (dark, or grey footrest stripes either side of the bowl)
        if t in ("toilet", "wash", "other") and c["dens"] >= 0.38 and (f["dark"] + f["grey"]) > 0.6 and 0.3 <= S <= 0.7 and 0.4 <= L <= 0.9:
            used.add(c["i"])
            add("squat_pan", r, 0.7, "dense pan with footrests", None, c["room"])
            continue
        # western WC drawn on a ledge or joined to other lines: its oval bowl is an enclosed cell 0.2-0.45 x 0.25-0.6 m
        if t in ("toilet", "wash", "other", "lobby") and (f["dark"] + f["grey"]) > 0.6 and L > 0.85:
            bowls = [h_ for h_ in _holes(c["mask"], ppm, 0.15, 0.6) if 0.18 * ppm <= min(h_[2], h_[3]) and max(h_[2], h_[3]) <= 0.6 * ppm]
            if bowls:
                bx, by, bw, bh = max(bowls, key=lambda h_: h_[2] * h_[3])
                g_ = 0.05 * ppm
                r2 = [r[0] + bx - g_, r[1] + by - g_, r[0] + bx + bw + g_, r[1] + by + bh + g_]
                used.add(c["i"])
                add("wc", r2, 0.6, "oval bowl cell", None, c["room"])
                continue
        # western WC: a rounded bowl 0.3-0.5 m wide and 0.45-0.8 m long
        if t in ("toilet", "wash", "other", "lobby") and (f["dark"] + f["grey"]) > 0.6 and 0.28 <= S <= 0.55 and 0.42 <= L <= 0.85:
            filled = _fill_holes(c["mask"])
            fr = filled.mean()
            if 0.5 <= fr <= 0.9:
                used.add(c["i"])
                add("wc", r, 0.7, "rounded bowl", None, c["room"])
                continue
        # rug / mat: a densely patterned block
        if c["dens"] >= 0.45 and S >= 0.3 and L <= 3.0:
            used.add(c["i"])
            add("rug", r, 0.6, "patterned block", None, c["room"])
            continue
        # fridge: a box against a wall with one small glyph (the letter F) in its middle
        if t in ("kitchen", "dining", "other") and 0.45 <= S <= 0.95 and 0.5 <= L <= 1.05 and side and _glyph_box(c, ppm, comps, used):
            used.add(c["i"])
            add("fridge", r, 0.55, "box with a letter in it", OPP[side], c["room"])
            continue
        # sink: grey box with a drain circle or drainboard grooves, in a kitchen
        if t in ("kitchen", "dining", "wash", "other") and f["grey"] > 0.5 and 0.3 <= S <= 0.8 and 0.4 <= L <= 1.3:
            used.add(c["i"])
            add("sink", r, 0.6, "grey basin box", None, c["room"])
            continue
        # wash basin: a small grey half-round bowl against a wall
        along = side and ((side in "ns") == (c["w"] >= c["h"]))      # a basin's long side runs along its wall
        if (f["grey"] + f["dark"]) > 0.6 and 0.12 <= S <= 0.5 and 0.3 <= L <= 0.7 and along and dist <= 0.25 \
                and t not in ("verandah", "pooja", "bedroom"):
            used.add(c["i"])
            add("basin", r, 0.6, "half-round bowl at a wall", OPP[side], c["room"])
            continue
    # fridge: a box with the letter F written in it (kitchen)
    for t_ in (texts or {}).get("letters", []):
        if t_["text"].upper() == "F":
            box = _box_around(m["ink"] | cc["grey"], t_["box"], ppm)
            if box:
                add("fridge", box, 0.75, "box with F", None, None)
    # kitchen counters: a line parallel to a wall 0.45-0.8 m into the kitchen
    for rm in rooms:
        if rtype(rm) not in ("kitchen", "dining"):
            continue
        cm = (cc["dark"] | cc["grey"]) & ~_box_mask((H, W), [f["rect"] for f in flights], grow=int(0.1 * ppm))
        cm &= ~taken
        for cr in _counters(cm, rm, walls, ppm):
            add("counter", cr[0], cr[1], "line 0.45-0.8 m off the wall", cr[2], rm)
    _attach_counter_parts(out)
    return out


def _glyph_box(c, ppm, comps, used):
    """An outline box (sparse ink) with one compact blob (a letter, its own component) near its centre."""
    if c["dens"] > 0.3:
        return False
    x0, y0, x1, y1 = c["rect"]
    w, h = x1 - x0, y1 - y0
    mid = [x0 + 0.2 * w, y0 + 0.2 * h, x1 - 0.2 * w, y1 - 0.2 * h]
    glyphs = [o for o in comps if o is not c and _inside(_centre(o["rect"]), mid) and o["frac"]["dark"] > 0.3]
    sub = c["px"].astype(np.uint8)
    inner = sub[int(0.2 * h):int(0.8 * h), int(0.2 * w):int(0.8 * w)]
    if len(glyphs) == 1 and inner.mean() < 0.02:
        used.add(glyphs[0]["i"])
        return True
    return False


def _pillows(c, ppm):
    """Pillow blobs inside a bed component (when they are joined to the frame): elongated cells 0.1-0.4 x 0.3-0.8 m."""
    out = []
    sub = c["px"].astype(np.uint8)
    k = max(3, int(0.03 * ppm)) | 1
    op = cv2.morphologyEx(sub, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(sub, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8)) & ~_frame_mask(sub, ppm), connectivity=8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        S, L = sorted((w / ppm, h / ppm))
        if 0.08 <= S <= 0.4 and 0.3 <= L <= 0.8 and a >= 0.3 * w * h:
            out.append({"rect": [c["rect"][0] + x, c["rect"][1] + y, c["rect"][0] + x + w, c["rect"][1] + y + h]})
    del op
    return out


def _frame_mask(sub, ppm):
    """Long straight strokes (the bed frame's sides) of a component."""
    L = max(9, int(0.9 * ppm))
    return cv2.morphologyEx(sub, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (L, 1))) | \
        cv2.morphologyEx(sub, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, L)))


def _frame(c, ppm):
    """The bed's own rectangle: the span of its long straight strokes."""
    fm = _frame_mask(c["px"].astype(np.uint8), ppm)
    ys, xs = np.nonzero(fm)
    if not len(xs):
        return list(c["rect"])
    # strokes that are as long as most of the component are the frame; bedside boxes are short
    rows = [y for y in range(fm.shape[0]) if fm[y].sum() >= 0.7 * (xs.max() - xs.min())]
    colz = [x for x in range(fm.shape[1]) if fm[:, x].sum() >= 0.7 * (ys.max() - ys.min())]
    x0, x1 = (min(colz), max(colz)) if colz else (xs.min(), xs.max())
    y0, y1 = (min(rows), max(rows)) if rows else (ys.min(), ys.max())
    return [c["rect"][0] + x0, c["rect"][1] + y0, c["rect"][0] + x1, c["rect"][1] + y1]


def _outside_parts(c, frame, ppm):
    sub = c["px"].astype(np.uint8).copy()
    fx0, fy0 = int(frame[0] - c["rect"][0]), int(frame[1] - c["rect"][1])
    fx1, fy1 = int(frame[2] - c["rect"][0]), int(frame[3] - c["rect"][1])
    sub[max(0, fy0 - 2):fy1 + 3, max(0, fx0 - 2):fx1 + 3] = 0
    k = max(3, int(0.05 * ppm)) | 1
    sub = cv2.morphologyEx(sub, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if min(w, h) >= 0.12 * ppm:
            out.append([c["rect"][0] + x, c["rect"][1] + y, c["rect"][0] + x + w, c["rect"][1] + y + h])
    return out


def _chairs(r, tr, ppm):
    """Chair rects on the two sides of the table inside the dining component."""
    out = []
    if (tr[2] - tr[0]) <= (tr[3] - tr[1]):            # chairs west and east
        n = max(1, int(round((tr[3] - tr[1]) / (0.45 * ppm))))
        for side, a, b, face in (("w", r[0], tr[0], "e"), ("e", tr[2], r[2], "w")):
            if b - a < 0.2 * ppm:
                continue
            for k in range(n):
                y0 = tr[1] + k * (tr[3] - tr[1]) / n
                out.append(([a, y0, b, y0 + (tr[3] - tr[1]) / n], face))
    else:
        n = max(1, int(round((tr[2] - tr[0]) / (0.45 * ppm))))
        for side, a, b, face in (("n", r[1], tr[1], "s"), ("s", tr[3], r[3], "n")):
            if b - a < 0.2 * ppm:
                continue
            for k in range(n):
                x0 = tr[0] + k * (tr[2] - tr[0]) / n
                out.append(([x0, a, x0 + (tr[2] - tr[0]) / n, b], face))
    return out


def _arms(c, ppm):
    """A straight piece's rect, or the two arms of an L-shaped one."""
    filled = _fill_holes(cv2.morphologyEx(c["mask"], cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)))
    x0, y0 = c["rect"][0], c["rect"][1]
    h, w = filled.shape
    if filled.mean() >= 0.75:
        return [list(c["rect"])]
    rows = filled.mean(1) >= 0.8
    colz = filled.mean(0) >= 0.8
    out = []
    ys = np.nonzero(rows)[0]
    xs = np.nonzero(colz)[0]
    if len(ys):
        out.append([x0, y0 + ys.min(), x0 + w - 1, y0 + ys.max()])
    if len(xs):
        r = [x0 + xs.min(), y0, x0 + xs.max(), y0 + h - 1]
        if out:                              # the vertical arm stops where the horizontal one starts
            hr = out[0]
            if hr[1] > (r[1] + r[3]) / 2:
                r[3] = hr[1]
            else:
                r[1] = hr[3]
        out.append(r)
    return out or [list(c["rect"])]


def _grid2x2(hs):
    if len(hs) < 4:
        return False
    cs = [(x + w / 2, y + h / 2, max(w, h)) for x, y, w, h in hs]
    size = np.median([c[2] for c in cs])
    cs = [c for c in cs if 0.6 * size <= c[2] <= 1.6 * size]
    if len(cs) < 4:
        return False
    xs = sorted(c[0] for c in cs)
    ys = sorted(c[1] for c in cs)
    return (xs[-1] - xs[0]) >= 1.2 * size and (ys[-1] - ys[0]) >= 1.2 * size


def _box_around(mask, box, ppm):
    """The rectangle drawn around a text box (fridge 'F'): nearest ink on all four sides within 0.6 m."""
    H, W = mask.shape
    cx, cy = int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2)
    lim = int(0.6 * ppm)
    res = []
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        x, y = cx, cy
        start = int(max(box[2] - box[0], box[3] - box[1]) / 2) + 2
        hit = None
        for k in range(start, lim):
            xx, yy = cx + dx * k, cy + dy * k
            if not (0 <= xx < W and 0 <= yy < H):
                break
            if mask[yy, xx]:
                hit = k
                break
        if hit is None:
            return None
        res.append(hit)
    r = [cx - res[0], cy - res[2], cx + res[1], cy + res[3]]
    if min(r[2] - r[0], r[3] - r[1]) < 0.3 * ppm:
        return None
    return [float(v) for v in r]


def _counters(mask, rm, walls, ppm):
    """[(rect, conf, face)]: kitchen counters drawn as a line parallel to a wall 0.45-0.8 m into the room."""
    out = []
    rs = rm["rects"]
    main = [min(q[0] for q in rs), min(q[1] for q in rs), max(q[2] for q in rs), max(q[3] for q in rs)]
    H, W = mask.shape
    x0, y0, x1, y1 = [int(round(v)) for v in main]
    for side in "nsew":
        best = None
        for d in range(int(0.45 * ppm), int(0.8 * ppm)):
            if side == "n":
                line = mask[min(H - 1, y0 + d), x0:x1 + 1]
            elif side == "s":
                line = mask[max(0, y1 - d), x0:x1 + 1]
            elif side == "w":
                line = mask[y0:y1 + 1, min(W - 1, x0 + d)]
            else:
                line = mask[y0:y1 + 1, max(0, x1 - d)]
            st, en = _runs1d(line)
            for a, z in zip(st, en):
                if z - a >= 0.6 * ppm and (best is None or z - a > best[2] - best[1]):
                    best = (d, a, z)
        if not best:
            continue
        d, a, z = best
        L = z - a
        span = x1 - x0 if side in "ns" else y1 - y0
        if L > 0.97 * span and L > 2.5 * ppm:
            continue                                        # a line across the whole room is a beam/boundary, not a counter
        if side == "n":
            r = [x0 + a, y0, x0 + z, y0 + d]
        elif side == "s":
            r = [x0 + a, y1 - d, x0 + z, y1]
        elif side == "w":
            r = [x0, y0 + a, x0 + d, y0 + z]
        else:
            r = [x1 - d, y0 + a, x1, y0 + z]
        out.append(([float(v) for v in r], 0.6, OPP[side]))
    # where two counters overlap in a corner, the shorter one stops at the longer one
    out.sort(key=lambda c: -max(c[0][2] - c[0][0], c[0][3] - c[0][1]))
    for i in range(1, len(out)):
        r = out[i][0]
        for j in range(i):
            q = out[j][0]
            if _ov(r, q) > 0:
                if (r[2] - r[0]) < (r[3] - r[1]):        # vertical piece
                    if r[1] < q[3] <= r[3] and q[1] <= r[1]:
                        r[1] = q[3]
                    elif r[1] <= q[1] < r[3] and q[3] >= r[3]:
                        r[3] = q[1]
                else:
                    if r[0] < q[2] <= r[2] and q[0] <= r[0]:
                        r[0] = q[2]
                    elif r[0] <= q[0] < r[2] and q[2] >= r[2]:
                        r[2] = q[0]
    return out


def _attach_counter_parts(items):
    """Hob and sink drawn on a counter: remember which counter carries them."""
    cs = [i for i in items if i["type"] == "counter"]
    for it in items:
        if it["type"] in ("hob", "sink"):
            c = next((c for c in cs if _ov(c["rect"], it["rect"]) > 0.5), None)
            if c:
                it["on"] = cs.index(c)


# ------------------------------------------------------------------------------------------------ all together
CLASSES = ("columns", "stairs", "projections", "furniture", "north", "annotations")


def detect(rgb, m, T, doc, texts, items):
    """Every symbol class on a traced draft (doc: the tracer's plan_src.json, rooms typed). Returns lists with conf."""
    ppm = doc["px_per_m"]
    walls = [w["rect"] for w in doc["walls"]]
    rooms = doc["rooms"]
    cols = columns(m, T, ppm, walls)
    fl = stairs(m, T, ppm, rooms, walls)
    proj = projections(m, T, ppm, doc["windows"], rooms)
    nth = north(m, T, ppm, _bbox(walls) if walls else [0, 0, 0, 0], texts)
    furn = furniture(rgb, m, T, ppm, rooms, walls, doc["doors"], doc["windows"], [c for c in cols if c["conf"] >= SHOW],
                     [f for f in fl if f["conf"] >= SHOW], items, texts)
    tags = (texts or {}).get("tags", [])
    for p in proj:                            # a free tag beside a box projection names it (B1, CB1)
        best = None
        for t in tags:
            if t["tag"][0] in "DWV":
                continue
            d = _dist_rect([t["c"][0], t["c"][1], t["c"][0], t["c"][1]], p["rect"])
            if d <= 0.6 * ppm and (best is None or d < best[0]):
                best = (d, t["tag"])
        if best:
            p["tag"] = best[1]
    return {"columns": cols, "stairs": fl, "projections": proj, "north": nth, "furniture": furn,
            "annotations": annotations(texts)}


def _bbox(rs):
    return [min(q[0] for q in rs), min(q[1] for q in rs), max(q[2] for q in rs), max(q[3] for q in rs)]


def apply(doc, det, W, H):
    """Write the confident detections into the draft (schemas/plan_src.schema.json, additive keys)."""
    C = lambda r: [round(min(max(float(r[0]), 0), W), 1), round(min(max(float(r[1]), 0), H), 1),
                   round(min(max(float(r[2]), 0), W), 1), round(min(max(float(r[3]), 0), H), 1)]
    ok = lambda d: d["conf"] >= SHOW
    doc["columns"] = [C(c["rect"]) for c in det["columns"] if ok(c)]
    doc["stairs"] = []
    for k, f in enumerate([f for f in det["stairs"] if ok(f)], 1):
        runs = [{"id": "flight", "rect": C(f["rect"]), "from": f["from"], "treads": max(1, int(f["treads"]))}]
        if f.get("landing"):                  # the flat landing at the foot: kept in the draft (editor, overlay), not built
            runs.append({"id": "landing", "rect": C(f["landing"]), "from": f["from"], "treads": 1})
        doc["stairs"].append({"id": f"stair{k}", "runs": runs, "conf": f["conf"]})
    doc["projections"] = [dict({"id": f"proj{k}", "rect": C(p["rect"])}, **({"tag": p["tag"]} if p.get("tag") else {}))
                          for k, p in enumerate([p for p in det["projections"] if ok(p)], 1)]
    doc["furniture"] = []
    counters = [f for f in det["furniture"] if f["type"] == "counter" and ok(f)]
    for k, f in enumerate([f for f in det["furniture"] if ok(f)], 1):
        e = {"id": f"{f['type']}{k}", "type": f["type"], "rect": C(f["rect"]), "conf": f["conf"]}
        if f.get("face"):
            e["face"] = f["face"]
        if f.get("room"):
            e["room"] = f["room"]
        doc["furniture"].append(e)
    del counters
    if det["north"] and ok(det["north"]):
        doc["north"] = {"deg": det["north"]["deg"], "at": [round(v, 1) for v in det["north"]["at"]]}
    doc["annotations"] = det["annotations"][:400]
    return doc


LABELS = {"columns": "Columns", "stairs": "Stair flights", "projections": "Box windows / sunshades", "north": "North arrow",
          "bed": "Beds", "bedside": "Bedside tables", "wardrobe": "Wardrobes", "sofa": "Sofas", "coffee_table": "Coffee tables",
          "tv_unit": "TV units", "mandir": "Pooja units", "rug": "Rugs / mats", "dining_table": "Dining tables",
          "chair": "Chairs", "counter": "Kitchen counters", "hob": "Hobs", "sink": "Kitchen sinks", "fridge": "Fridges",
          "squat_pan": "Indian WCs", "wc": "Western WCs", "basin": "Wash basins", "shelf": "Shelves"}
EXPECT = ("columns", "stairs", "north", "bed", "wardrobe", "sofa", "tv_unit", "mandir", "counter", "hob", "sink", "fridge",
          "wc", "squat_pan", "basin", "dining_table")


def checklist(doc, det):
    """'Captured from your drawing / not found' rows for the report and the project page: [{item, found, low, note}]."""
    rows = []
    low = lambda lst: sum(1 for x in lst if x["conf"] < SHOW)
    rows.append({"item": "Walls", "found": len(doc["walls"]), "low": 0})
    rows.append({"item": "Doors", "found": len(doc["doors"]), "low": 0,
                 "note": f"{sum(1 for d in doc['doors'] if d['tag'] != 'D')} with tags"})
    rows.append({"item": "Windows", "found": len(doc["windows"]), "low": 0,
                 "note": f"{sum(1 for w in doc['windows'] if w['tag'] not in ('W', 'V'))} with tags"})
    rows.append({"item": "Rooms", "found": len(doc["rooms"]), "low": 0,
                 "note": f"{sum(1 for r in doc['rooms'] if not r['name'].startswith('Room '))} named"})
    for k in ("columns", "stairs", "projections"):
        rows.append({"item": LABELS[k], "found": sum(1 for x in det[k] if x["conf"] >= SHOW), "low": low(det[k])})
    rows.append({"item": LABELS["north"], "found": int(bool(det["north"] and det["north"]["conf"] >= SHOW)),
                 "low": int(bool(det["north"] and det["north"]["conf"] < SHOW))})
    types = [t for t in LABELS if t not in ("columns", "stairs", "projections", "north")]
    for t in types:
        lst = [f for f in det["furniture"] if f["type"] == t]
        if lst or t in EXPECT:
            rows.append({"item": LABELS[t], "found": sum(1 for f in lst if f["conf"] >= SHOW), "low": low(lst)})
    ann = det["annotations"]
    rows.append({"item": "Tags (D1, W2, V1, B1...)", "found": sum(1 for a in ann if a["kind"] == "tag"), "low": 0})
    rows.append({"item": "Dimension strings", "found": sum(1 for a in ann if a["kind"] == "dim"), "low": 0})
    rows.append({"item": "Sill notes (S.L.)", "found": sum(1 for a in ann if a["kind"] == "sill"), "low": 0})
    for r in rows:
        r["status"] = "captured" if r["found"] else ("unsure" if r["low"] else "not found")
    return rows
