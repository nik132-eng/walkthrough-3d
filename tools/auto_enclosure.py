"""Rooms that reach out past the wall line inside walls drawn as thin outlines (a wash area, utility yard or sit-out drawn as
an unfilled box beyond the main wall). The wall tracer only sees filled bands, so such a room was cut at the wall line.

Rule (classical, metres from the scale): a room edge on the outside of the drawing with no wall band across it, and, beyond
it, two parallel lines at its ends (within 1.6 wall thicknesses of the room's corners) that run unbroken for >= 0.5 m and are
joined by a third line parallel to the edge: that box is the room's extension. The room grows to the inner face of the lines;
the lines become thin walls (thickness = the gap to a second inner line when one is drawn, else half a wall).
Applied only when every one of those conditions holds, so a dimension line or a sunshade is not taken for a room."""
import numpy as np

SIDES = ("n", "s", "w", "e")


def _line_share(M, a, b, c, d):
    """Share of columns/rows covered by ink in the box (a..b, c..d) as 'any ink in each slice across the line'."""
    a, b, c, d = int(round(a)), int(round(b)), int(round(c)), int(round(d))
    if b < a or d < c:
        return 0.0
    sub = M[max(0, c):d + 1, max(0, a):b + 1]
    return float(sub.any(axis=0).mean()) if sub.size else 0.0


def _wall_cover(walls, side, r, T):
    """Share of the room edge covered by a wall band lying on it."""
    x0, y0, x1, y1 = r
    cov = 0.0
    for w in walls:
        q = w["rect"]
        if side in "ns":
            y = y0 if side == "n" else y1
            if q[1] - 0.5 * T <= y <= q[3] + 0.5 * T and (q[3] - q[1]) <= 3 * T:
                cov += max(0.0, min(q[2], x1) - max(q[0], x0))
        else:
            x = x0 if side == "w" else x1
            if q[0] - 0.5 * T <= x <= q[2] + 0.5 * T and (q[2] - q[0]) <= 3 * T:
                cov += max(0.0, min(q[3], y1) - max(q[1], y0))
    return cov / max(1.0, (x1 - x0) if side in "ns" else (y1 - y0))


def _area(r):
    return max(1e-9, (r[2] - r[0]) * (r[3] - r[1]))


def _inter(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _outer_edge(rooms, rid, r, side, T):
    """No other room rect continues beyond this edge."""
    x0, y0, x1, y1 = r
    probe = {"n": ((x0 + x1) / 2, y0 - 0.5 * T), "s": ((x0 + x1) / 2, y1 + 0.5 * T),
             "w": (x0 - 0.5 * T, (y0 + y1) / 2), "e": (x1 + 0.5 * T, (y0 + y1) / 2)}[side]
    for room in rooms:
        for q in room["rects"]:
            if q[0] <= probe[0] <= q[2] and q[1] <= probe[1] <= q[3]:
                return False
    return True


def find(doc, m, T, ppm):
    """[{room, rect (the extension), walls: [rect], side}] (does not modify the doc)."""
    dark = m["dark"] | m["ink"]
    H, W = dark.shape
    out = []
    walls = doc["walls"]
    minrun = max(0.5 * ppm, 2.0 * T)
    for room in doc["rooms"]:
        for r in room["rects"]:
            for side in SIDES:
                x0, y0, x1, y1 = r
                span = (x1 - x0) if side in "ns" else (y1 - y0)
                if span < 0.8 * ppm or not _outer_edge(doc["rooms"], room["id"], r, side, T):
                    continue
                if _wall_cover(walls, side, r, T) > 0.25:
                    continue
                # transpose so that the edge is horizontal and "outward" is up (rows decreasing)
                if side == "n":
                    M, e0, e1, ey, sg = dark, x0, x1, y0, -1
                elif side == "s":
                    M, e0, e1, ey, sg = dark, x0, x1, y1, 1
                elif side == "w":
                    M, e0, e1, ey, sg = dark.T, y0, y1, x0, -1
                else:
                    M, e0, e1, ey, sg = dark.T, y0, y1, x1, 1
                ext = _probe(M, e0, e1, ey, sg, T, ppm, minrun)
                if not ext:
                    continue
                (ea, eb, ety, thick) = ext         # outer side lines' positions along the edge, far line's position, thickness
                far = ety
                if side == "n":
                    ext_rect = [x0, far + thick, x1, y0]
                    ws = [[ea, far, x0, y0], [x1, far, eb, y0], [ea, far, eb, far + thick]]
                elif side == "s":
                    ext_rect = [x0, y1, x1, far - thick]
                    ws = [[ea, y1, x0, far], [x1, y1, eb, far], [ea, far - thick, eb, far]]
                elif side == "w":
                    ext_rect = [far + thick, y0, x0, y1]
                    ws = [[far, ea, far + thick, eb], [far, ea, x0, y0], [far, y1, x0, eb]]
                else:
                    ext_rect = [x1, y0, far - thick, y1]
                    ws = [[x1, ea, far, y0], [x1, y1, far, eb], [far - thick, ea, far, eb]]
                if ext_rect[2] - ext_rect[0] < 0.3 * ppm or ext_rect[3] - ext_rect[1] < 0.3 * ppm:
                    continue
                # the box must be new ground: no filled wall band inside or under its lines, no other room in it
                if any(_inter(ext_rect, w["rect"]) > 0.03 * _area(ext_rect) for w in walls) or \
                        any(_inter(q, w["rect"]) > 0.3 * _area(q) for q in ws for w in walls) or \
                        any(_inter(ext_rect, q) > 0 for rm in doc["rooms"] for q in rm["rects"] if q != r):
                    continue
                out.append({"room": room["id"], "side": side, "rect": [round(float(v), 1) for v in ext_rect],
                            "walls": [[round(float(v), 1) for v in q] for q in ws]})
    return out


def _probe(M, e0, e1, ey, sg, T, ppm, minrun):
    """Edge at row `ey` spanning columns e0..e1, outward = sg (-1 up, +1 down). Returns (side line a, side line b, far row,
    thickness) in these coordinates or None."""
    Hh, Ww = M.shape
    reach = int(2.6 * ppm)
    tol = int(round(1.7 * T))

    def col_run(c):
        """Length of the unbroken ink run starting at the edge row going outward along column c (+-1 px)."""
        n = 0
        for k in range(1, reach + 1):
            y = int(ey + sg * k)
            if not (0 <= y < Hh) or not M[y, max(0, c - 1):min(Ww, c + 2)].any():
                break
            n = k
        return n
    best = None
    # candidate side lines: columns near each end of the edge with a long outward run
    def cands(c0, lo, hi):
        res = []
        for c in range(int(c0 - hi), int(c0 + lo) + 1):
            if 0 <= c < Ww:
                n = col_run(c)
                if n >= minrun:
                    res.append((c, n))
        return res
    left = cands(e0, 2, tol)       # to the left of the left corner (or 2 px inside it)
    right = cands(e1, tol, 2)
    if not left or not right:
        return None
    # the outermost columns of the long runs: the box's outer face
    ca = min(c for c, _ in left)
    cb = max(c for c, _ in right)
    n = min(max(nn for c, nn in left if abs(c - ca) <= 3), max(nn for c, nn in right if abs(c - cb) <= 3))
    # the far line: a row across both sides, near the end of the shorter run
    for k in range(int(n), int(minrun) - 1, -1):
        y = int(ey + sg * k)
        if 0 <= y < Hh and M[max(0, y - 1):y + 2, ca:cb + 1].any(axis=0).mean() >= 0.9:
            best = y
            break
    if best is None:
        return None
    # thickness: a second line parallel to the far one, up to 0.3 m inside
    thick = 0.5 * T
    for k in range(2, int(0.3 * ppm) + 1):
        y = best - sg * k
        if M[y, ca:cb + 1].mean() >= 0.8:
            thick = float(k)
            break
    if thick < 0.3 * T:
        thick = 0.5 * T
    thick = max(thick, 3.0)
    return ca, cb, float(best), thick
