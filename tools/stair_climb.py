"""Climbable stair for any traced stair box (the SaaS / generic route).

auto_trace reads a stair as a flight rectangle (and perhaps a landing square). The drawing never shows all the treads
needed to reach the next floor, so this module works out what a builder would draw inside that box:

  rise   = floor to the top of the roof slab (the terrace, SLAB + SLAB_T, 3.15 m)
  layout = straight flight when the box is long enough, else a U (dog-leg): two flights side by side joined by a flat
           landing or by 2..4 winders around the well between them
  treads = polygons in plan metres with the height of each tread top, equal risers, equal goings on the flights

The result is plain data (`climb` of a plan.json stair): the viewer walks it (viewer/src/nav.js), the Blender shell builds
it (blender/shell_generic.py) and tools/audit_living.py checks it against the stair rules (riser <= 0.19 m, going >= 0.25 m
on the flights, winders >= 0.20 m on the walk line, width >= 0.90 m). When the box cannot be made to code, solve() says why
and returns None: the stair then stays closed, as before this module existed.

Local frame of a box: a runs from the foot edge (a = 0, where the first riser is) to the far edge (a = L); c runs across
(0..W). U layout: flight A (c small) climbs to the far end, the winders turn round the well, flight B returns on the other
side and ends at the foot edge, where the upper floor is. Straight layout: the upper floor is at the far end."""
import math

RISER_MAX, RISER_MIN, RISER_GOOD = 0.19, 0.12, 0.175
GOING_MIN, GOING_GOOD = 0.25, 0.27
WINDER_WALK_MIN = 0.20          # going of a winder on its walk line
WIDTH_MIN = 0.90
GAP = 0.10                      # the well between the two flights of a U


def _frame(box, frm, mirror=False):
    """-> (L, W, to_world(a, c))."""
    x0, y0, x1, y1 = box
    if frm in ("n", "s"):
        L, W = y1 - y0, x1 - x0
    else:
        L, W = x1 - x0, y1 - y0

    def to_world(a, c):
        if mirror:
            c = W - c
        if frm == "n":
            return (x0 + c, y0 + a)
        if frm == "s":
            return (x0 + c, y1 - a)
        if frm == "w":
            return (x0 + a, y0 + c)
        return (x1 - a, y0 + c)
    return L, W, to_world


def _clip(poly, keep):
    """Sutherland-Hodgman against one half plane; keep(p) -> signed distance >= 0 inside."""
    out = []
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        dp, dq = keep(p), keep(q)
        if dp >= 0:
            out.append(p)
        if (dp >= 0) != (dq >= 0):
            t = dp / (dp - dq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def _area(poly):
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                   for i in range(len(poly)))) / 2


def _wedge(rect, pivot, phi0, phi1):
    """rect (a0, c0, a1, c1) cut to the cone from the pivot between the angles phi0 < phi1 (0 = towards -c, 90 = +a, 180 = +c)."""
    a0, c0, a1, c1 = rect
    poly = [(a0, c0), (a1, c0), (a1, c1), (a0, c1)]
    u1 = (math.sin(math.radians(phi0)), -math.cos(math.radians(phi0)))
    u2 = (math.sin(math.radians(phi1)), -math.cos(math.radians(phi1)))
    pa, pc = pivot
    if phi1 - phi0 > 179.99:                               # a half plane: qa >= 0
        poly = _clip(poly, lambda p: p[0] - pa)
    else:
        poly = _clip(poly, lambda p: u1[0] * (p[1] - pc) - u1[1] * (p[0] - pa))
        if poly:
            poly = _clip(poly, lambda p: (p[0] - pa) * u2[1] - (p[1] - pc) * u2[0])
    poly = [p for i, p in enumerate(poly) if i == 0 or math.hypot(p[0] - poly[i - 1][0], p[1] - poly[i - 1][1]) > 1e-6]
    if len(poly) > 1 and math.hypot(poly[0][0] - poly[-1][0], poly[0][1] - poly[-1][1]) < 1e-6:
        poly.pop()
    return poly if len(poly) >= 3 and _area(poly) > 1e-4 else None


def _candidates(L, W, H):
    """Every layout that can work for a box, as dicts with the numbers that rank them."""
    out = []
    # straight: T treads, the upper floor at the far end
    for T in range(5, 40):
        N = T + 1
        r = H / N
        if not (RISER_MIN <= r <= RISER_MAX):
            continue
        g = min(0.30, L / T)
        if g < GOING_MIN or W < WIDTH_MIN:
            continue
        out.append({"layout": "straight", "T": T, "N": N, "r": r, "g": g, "score": abs(r - RISER_GOOD) * 12 + abs(g - GOING_GOOD) * 6})
    # U: two flights of width wf side by side (the well between them takes the rest), k treads each, and m winders
    # round the well (m = 1 is a flat landing)
    wmax = (W - GAP) / 2
    for wf in sorted({round(min(wmax, 1.2), 3), 1.0, WIDTH_MIN}, reverse=True):
        if wf > wmax + 1e-9 or wf < WIDTH_MIN - 1e-9:
            continue
        well = W - 2 * wf
        for dz in (0.0, 0.1, 0.2, 0.3):
            Dz = wf + dz
            Lf = L - Dz
            if Lf <= 0.2:
                continue
            for k in range(1, int(Lf / GOING_MIN + 1e-9) + 1):
                g = Lf / k
                if g < GOING_MIN or g > 0.34:
                    continue
                for m in (1, 2, 3, 4):
                    T = 2 * k + m
                    N = T + 1
                    r = H / N
                    if not (RISER_MIN <= r <= RISER_MAX):
                        continue
                    walk = (well / 2 + wf / 2) * math.pi / m         # going of a winder on the walk line round the well
                    if m > 1 and walk < WINDER_WALK_MIN:
                        continue
                    out.append({"layout": "u", "k": k, "m": m, "T": T, "N": N, "r": r, "g": g, "Dz": Dz, "wf": wf,
                                "score": abs(r - RISER_GOOD) * 12 + abs(g - GOING_GOOD) * 6 + (0.0 if m in (1, 3) else 0.4)
                                + dz + (0.0 if wf >= min(wmax, 1.2) - 1e-9 else 0.3)})
    return out


def solve(box, frm, rise, mirror=False):
    """-> (climb dict or None, reason). box = [x0, y0, x1, y1] in plan metres; frm = the side the first riser is on."""
    L, W, to_world = _frame(box, frm, mirror)
    cands = _candidates(L, W, rise)
    if not cands:
        need = f"a straight flight needs a box about {17 * GOING_MIN + 0.1:.1f} m long, or a U-stair about " \
               f"{2 * WIDTH_MIN + GAP:.1f} x {(rise / RISER_MAX) / 2 * GOING_MIN + 1.0:.1f} m"
        return None, f"the stair box is {W:.2f} x {L:.2f} m: too small to climb {rise:.2f} m with risers of at most " \
                     f"{RISER_MAX * 100:.0f} cm ({need})"
    best = min(cands, key=lambda c: c["score"])
    r = best["r"]
    treads, walk = [], []

    def tread(poly, z, kind, flight, idx):
        treads.append({"poly": [list(map(lambda v: round(v, 4), to_world(*p))) for p in poly], "z": round(z, 4),
                       "kind": kind, "flight": flight, "n": idx})

    if best["layout"] == "straight":
        T, g = best["T"], best["g"]
        for j in range(T):
            tread([(j * g, 0), ((j + 1) * g, 0), ((j + 1) * g, W), (j * g, W)], (j + 1) * r, "flight", "A", j + 1)
        top = T * g
        walk = [(0.0, W / 2), (top, W / 2)]
        info = {"going": round(g, 4), "width": round(W, 3), "winders": 0, "exit_a": L, "exit_dir": 1,
                "exit_c": [0.0, W], "enter_c": [0.0, W], "div": None}
    else:
        k, m, T, g, Dz, wA = best["k"], best["m"], best["T"], best["g"], best["Dz"], best["wf"]
        Lf = L - Dz
        well = W - 2 * wA
        for j in range(k):                                                       # flight A
            tread([(j * g, 0), ((j + 1) * g, 0), ((j + 1) * g, wA), (j * g, wA)], (j + 1) * r, "flight", "A", j + 1)
        pivot = (Lf, W / 2)
        zone = (Lf, 0.0, L, W)
        for j in range(m):                                                       # the turn: one flat landing or m winders
            w = _wedge(zone, pivot, 180.0 * j / m, 180.0 * (j + 1) / m)
            if w is None:
                return None, "winder geometry degenerate"
            tread(w, (k + j + 1) * r, "landing" if m == 1 else "winder", "W", k + j + 1)
        for j in range(k):                                                       # flight B back to the foot edge
            a1 = Lf - j * g
            tread([(a1 - g, W - wA), (a1, W - wA), (a1, W), (a1 - g, W)], (k + m + 1 + j) * r, "flight", "B", k + m + 1 + j)
        rho = well / 2 + wA / 2
        walk = [(0.0, wA / 2), (Lf, wA / 2)]
        if m > 1:
            for s in range(1, 8):
                phi = math.radians(180.0 * s / 8)
                walk.append((Lf + rho * math.sin(phi), W / 2 - rho * math.cos(phi)))
        else:
            walk.append((Lf + wA / 2, W / 2))
        walk += [(Lf, W - wA / 2), (0.0, W - wA / 2)]
        info = {"going": round(g, 4), "width": round(wA, 3), "winders": m if m > 1 else 0, "exit_a": 0.0, "exit_dir": -1,
                "exit_c": [W - wA, W], "enter_c": [0.0, wA], "div": [0.0, wA, Lf, W - wA],
                "winder_walk_going": round((well / 2 + wA / 2) * math.pi / m, 3) if m > 1 else None, "Dz": round(Dz, 3)}

    def z_at(a, c):                                                               # tread top under a local point
        for t in treads:
            pts = [_to_local(p, box, frm, mirror) for p in t["poly"]]
            if _inside(pts, (a, c)):
                return t["z"]
        return None

    wpts = []
    for a, c in walk:
        z = z_at(a, c)
        if z is None:                                                             # on the seam of two treads: nudge along the path
            z = z_at(a + 1e-3, c) or z_at(a - 1e-3, c) or 0.0
        x, y = to_world(a, c)
        wpts.append([round(x, 3), round(y, 3), round(z, 3)])
    ea = info["exit_a"] - info["exit_dir"] * 0.0
    cl = info["enter_c"]
    ce = info["exit_c"]
    enter = [to_world(0.0, cl[0]), to_world(0.0, cl[1])]
    exit_l = [to_world(ea, ce[0]), to_world(ea, ce[1])]
    climb = {
        "layout": best["layout"], "from": frm, "mirror": mirror, "box": [round(v, 3) for v in box], "z0": 0.0,
        "z1": round(rise, 4), "riser": round(r, 4), "risers": best["N"], "treads": treads,
        "going": info["going"], "width": info["width"], "winders": info["winders"],
        "winder_walk_going": info.get("winder_walk_going"),
        "walk": wpts,
        "enter_line": [[round(v, 3) for v in p] for p in enter],       # across the foot of the way up, where onStair starts
        "exit_line": [[round(v, 3) for v in p] for p in exit_l],       # across the top, where the upper floor is
        "exit_dir": [round(v, 3) for v in (lambda p, q: (p[0] - q[0], p[1] - q[1]))(
            to_world(ea + info["exit_dir"], 0.0), to_world(ea, 0.0))],
        "L": round(L, 3), "W": round(W, 3),
    }
    if info["div"]:
        a0, c0, a1, c1 = info["div"]
        p, q = to_world(a0, c0), to_world(a1, c1)
        climb["well"] = [round(min(p[0], q[0]), 3), round(min(p[1], q[1]), 3), round(max(p[0], q[0]), 3), round(max(p[1], q[1]), 3)]
    return climb, "ok"


def local_rect(box, frm, mirror, a0, c0, a1, c1):
    """A rectangle given in the box's (a, c) frame, as a world rect [x0, y0, x1, y1]."""
    _, _, tw = _frame(box, frm, mirror)
    p, q = tw(a0, c0), tw(a1, c1)
    return [round(min(p[0], q[0]), 3), round(min(p[1], q[1]), 3), round(max(p[0], q[0]), 3), round(max(p[1], q[1]), 3)]


def local_point(box, frm, mirror, a, c):
    _, _, tw = _frame(box, frm, mirror)
    x, y = tw(a, c)
    return [round(x, 3), round(y, 3)]


def to_local(p, box, frm, mirror):
    return _to_local(p, box, frm, mirror)


def _to_local(p, box, frm, mirror):
    x, y = p
    x0, y0, x1, y1 = box
    if frm == "n":
        a, c = y - y0, x - x0
    elif frm == "s":
        a, c = y1 - y, x - x0
    elif frm == "w":
        a, c = x - x0, y - y0
    else:
        a, c = x1 - x, y - y0
    if mirror:
        W = (x1 - x0) if frm in ("n", "s") else (y1 - y0)
        c = W - c
    return (a, c)


def _inside(poly, p, eps=1e-9):
    """Point in a convex polygon (either winding), edges included."""
    s = 0
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        cr = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        if abs(cr) <= eps:
            continue
        if s and (cr > 0) != (s > 0):
            return False
        s = 1 if cr > 0 else -1
    return True


def tread_at(climb, x, y):
    """Tread top under a plan point (or None): used by the audits; the viewer has the same rule in nav.js."""
    for t in climb["treads"]:
        if _inside(t["poly"], (x, y)):
            return t["z"]
    return None
