"""Furniture generators. Every piece is built from boxes, cylinders and spheres in code,
inside the footprint stored in data/plan.json (w, d, h, face). Local frame per piece:
u = width (left/right), v = depth (-D/2 back ... +D/2 front), z = up from the piece base."""
import math

import bmesh

from lib import PLAN, Piece

E = "emit"   # group for unlit glowing parts


def legs(p, mat, inset=0.04, h=0.12, rad=0.018, z0=0.0):
    for su in (-1, 1):
        for sv in (-1, 1):
            p.cyl(su * (p.W / 2 - inset), sv * (p.D / 2 - inset), z0, z0 + h, rad, mat, seg=10)


def rug(p):
    k = p.f.get("pattern", "plain")
    W, D = p.W / 2, p.D / 2
    if k == "border":
        p.box(-W, -D, 0, W, D, 0.010, "rug_dark")
        p.box(-W + 0.12, -D + 0.12, 0, W - 0.12, D - 0.12, 0.013, "rug")
        p.box(-W + 0.30, -D + 0.30, 0, W - 0.30, D - 0.30, 0.0135, "rug_dark")
        p.box(-W + 0.33, -D + 0.33, 0, W - 0.33, D - 0.33, 0.015, "rug")
    elif k == "pooja":
        p.box(-W, -D, 0, W, D, 0.012, "rug_accent")
        p.box(-W + 0.06, -D + 0.06, 0, W - 0.06, D - 0.06, 0.014, "saffron")
        p.box(-W + 0.12, -D + 0.12, 0, W - 0.12, D - 0.12, 0.016, "rug_accent")
    elif k == "runner":
        p.box(-W, -D, 0, W, D, 0.010, "rug")
        for s in (-1, 1):
            p.box(-W, s * D - s * 0.10, 0, W, s * D - s * 0.22, 0.012, "rug_accent")
    elif k == "mat":
        p.box(-W, -D, 0, W, D, 0.014, "rug_dark")
        p.box(-W + 0.05, -D + 0.05, 0, W - 0.05, D - 0.05, 0.016, "fabric")
    else:
        p.box(-W, -D, 0, W, D, 0.012, "rug")
        p.box(-W + 0.08, -D + 0.08, 0, W - 0.08, D - 0.08, 0.014, "linen")


def slat_panel(p):
    W = p.W / 2
    p.box(-W, -p.D / 2, 0, W, -p.D / 2 + 0.02, p.H, "charcoal")
    n = int(p.W / 0.07)
    for i in range(n):
        u = -W + 0.02 + i * (p.W - 0.04) / (n - 1)
        p.box(u - 0.018, -p.D / 2 + 0.02, 0.02, u + 0.018, p.D / 2, p.H - 0.02, "walnut")


def tv_unit(p):
    W, D = p.W / 2, p.D / 2
    p.box(-W + 0.05, -D + 0.03, 0, W - 0.05, D - 0.05, 0.08, "charcoal")
    p.box(-W, -D, 0.08, W, D, p.H - 0.03, "walnut", r=0.006)
    p.box(-W - 0.01, -D, p.H - 0.03, W + 0.01, D + 0.01, p.H, "oak", r=0.006)
    for k in range(1, 3):
        u = -W + k * p.W / 3
        p.box(u - 0.003, D - 0.002, 0.10, u + 0.003, D + 0.002, p.H - 0.05, "charcoal")
    # styling: books, vase, small plant
    p.box(-W + 0.10, -0.08, p.H, -W + 0.34, 0.09, p.H + 0.03, "fabric_accent")
    p.box(-W + 0.12, -0.07, p.H + 0.03, -W + 0.32, 0.07, p.H + 0.055, "linen")
    p.cyl(W - 0.2, 0, p.H, p.H + 0.2, 0.05, "ceramic", rad_top=0.03)
    for a in range(6):
        p.sph(W - 0.2 + 0.05 * math.cos(a * 1.1), 0.05 * math.sin(a * 1.1), p.H + 0.3 - 0.06 + 0.03 * a, 0.045, "leaf" if a % 2 else "leaf_dark", scale=(1.2, 1.2, 0.5), seg=8)


def tv(p):
    W = p.W / 2
    p.box(-W, -p.D / 2, 0, W, p.D / 2, p.H, "charcoal", r=0.004)
    p.box(-W + 0.012, p.D / 2 - 0.001, 0.012, W - 0.012, p.D / 2 + 0.003, p.H - 0.012, "screen")


def sofa(p, arm=0.16):
    W, D, H = p.W / 2, p.D / 2, p.H
    n = p.f.get("seats", 3)
    legs(p, "oak", inset=0.06, h=0.13, rad=0.02)
    e = 0.004                                                        # base and back sit 4 mm inside the arms' outer faces (coplanar faces render black)
    p.box(-W + e, -D, 0.13, W - e, D - 0.02, 0.40, "fabric", r=0.035, seg=3)
    p.box(-W + e, -D, 0.30, W - e, -D + 0.20, H, "fabric", r=0.06, seg=3)
    for s in (-1, 1):
        p.box(s * W, -D, 0.22, s * (W - arm), D - 0.02, 0.62, "fabric", r=0.055, seg=3)
    inner = p.W - 2 * arm
    sw = inner / n
    for i in range(n):
        u0 = -W + arm + i * sw
        p.box(u0 + 0.01, -D + 0.18, 0.38, u0 + sw - 0.01, D, 0.55, "fabric", r=0.05, seg=3)
        p.box(u0 + 0.02, -D + 0.16, 0.50, u0 + sw - 0.02, -D + 0.34, H + 0.04, "fabric", r=0.07, seg=3)
    p.box(-W + arm + 0.03, -D + 0.30, 0.56, -W + arm + 0.43, -D + 0.44, 0.92, "fabric_accent", r=0.06, seg=3)
    if n > 1:
        p.box(W - arm - 0.40, -D + 0.30, 0.56, W - arm - 0.03, -D + 0.43, 0.90, "fabric_dark", r=0.06, seg=3)
    if n > 2:
        p.box(-0.18, -D + 0.31, 0.56, 0.18, -D + 0.42, 0.86, "linen", r=0.05, seg=3)


def armchair(p):
    p.f["seats"] = 1
    sofa(p, arm=0.11)


def coffee_table(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, H - 0.035, W, D, H, "oak", r=0.012)
    p.box(-W + 0.05, -D + 0.05, 0.12, W - 0.05, D - 0.05, 0.145, "walnut")
    for su in (-1, 1):
        for sv in (-1, 1):
            p.box(su * (W - 0.03), sv * (D - 0.03), 0, su * (W - 0.07), sv * (D - 0.07), H - 0.035, "metal_dark")
    p.box(-0.30, -0.14, H, 0.0, 0.10, H + 0.02, "walnut", r=0.004)        # tray
    p.cyl(-0.22, -0.02, H + 0.02, H + 0.11, 0.035, "ceramic")
    p.cyl(-0.09, 0.0, H + 0.02, H + 0.08, 0.04, "brass", rad_top=0.05)
    p.box(0.12, -0.10, H, 0.38, 0.08, H + 0.03, "fabric_dark")           # books
    p.box(0.14, -0.09, H + 0.03, 0.36, 0.06, H + 0.055, "fabric_accent")


def side_table(p):
    r = min(p.W, p.D) / 2
    p.cyl(0, 0, p.H - 0.025, p.H, r, "oak", seg=28)
    p.cyl(0, 0, 0.02, p.H - 0.025, 0.02, "brass", seg=12)
    p.cyl(0, 0, 0, 0.02, r * 0.7, "brass", seg=28)
    if p.f["room"] == "verandah":
        p.cyl(0.02, 0.0, p.H, p.H + 0.09, 0.04, "ceramic")
        p.cyl(-0.08, 0.06, p.H, p.H + 0.02, 0.07, "terracotta")


def floor_lamp(p):
    r = min(p.W, p.D) / 2
    if p.z0 < 0.05:
        p.cyl(0, 0, 0, 0.02, 0.14, "brass", seg=24)
        p.cyl(0, 0, 0.02, p.H - 0.28, 0.012, "brass", seg=10)
    else:
        p.cyl(0, 0, 0, 0.14, 0.07, "ceramic", rad_top=0.04, seg=18)
        p.cyl(0, 0, 0.14, p.H - 0.28, 0.01, "brass", seg=10)
    p.cyl(0, 0, p.H - 0.30, p.H, r + 0.03, "emit_soft", E, seg=24, rad_top=r - 0.02, cap=False)
    p.cyl(0, 0, p.H - 0.012, p.H, r - 0.02, "linen", seg=24)


def table_lamp(p):
    p.cyl(0, 0, 0, 0.18, 0.055, "ceramic", rad_top=0.03, seg=18)
    p.cyl(0, 0, 0.18, 0.24, 0.008, "brass", seg=8)
    p.cyl(0, 0, 0.22, p.H, 0.12, "emit_soft", E, seg=24, rad_top=0.085, cap=False)
    p.cyl(0, 0, p.H - 0.01, p.H, 0.085, "linen", seg=24)


def console(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, H - 0.04, W, D, H, "oak", r=0.008)
    for su in (-1, 1):
        p.box(su * (W - 0.02), -D + 0.02, 0, su * (W - 0.05), D - 0.02, H - 0.04, "metal_dark")
    p.box(-W + 0.05, -D + 0.03, 0.18, W - 0.05, D - 0.03, 0.20, "walnut")
    p.cyl(-W + 0.2, 0, H, H + 0.26, 0.06, "terracotta", rad_top=0.035, seg=18)
    for a in range(6):
        p.sph(-W + 0.2 + 0.05 * math.cos(a * 1.1), 0.05 * math.sin(a * 1.1), H + 0.42 - 0.06 + 0.03 * a, 0.045, "leaf" if a % 2 else "leaf_dark", scale=(1.2, 1.2, 0.5), seg=8)
    p.cyl(W - 0.22, 0, H, H + 0.05, 0.10, "brass", rad_top=0.12, seg=20)
    p.box(-0.08, -0.08, 0.20, 0.22, 0.08, 0.36, "fabric")               # basket on lower shelf


def wall_art(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    k = p.f.get("kind", "abstract")
    if k.startswith("mirror"):
        p.box(-W, -D, 0, W, D + 0.01, H, "brass", r=0.004)
        p.box(-W + 0.02, D + 0.008, 0.02, W - 0.02, D + 0.014, H - 0.02, "mirror")
        if k == "mirror_lit":
            p.box(-W + 0.05, D + 0.01, H + 0.04, W - 0.05, D + 0.05, H + 0.07, "emit_warm", E)
    else:
        p.box(-W, -D, 0, W, D + 0.015, H, "walnut", r=0.003)
        p.box(-W + 0.03, D + 0.012, 0.03, W - 0.03, D + 0.018, H - 0.03, "art")


def plant(p):
    r = min(p.W, p.D) / 2
    H = p.H
    ph = min(0.42, H * 0.32)
    p.cyl(0, 0, 0, ph, r * 0.62, "terracotta" if p.f["room"] in ("verandah", "kitchen") else "ceramic", rad_top=r * 0.8, seg=20)
    p.cyl(0, 0, ph - 0.02, ph - 0.01, r * 0.74, "soil", seg=20)
    p.cyl(0, 0, ph, H * 0.6, 0.015, "walnut", seg=8)
    import random
    rnd = random.Random(hash(p.f["id"]) % 1000)
    for i in range(26):
        a = i * 2.39996
        t = rnd.random()
        rr = r * 1.15 * math.sqrt(rnd.random())
        z = ph + (H - ph) * (0.38 + 0.62 * t)
        rr *= (1.0 - 0.55 * abs(t - 0.45))
        p.sph(math.cos(a) * rr, math.sin(a) * rr, z, r * (0.22 + 0.16 * rnd.random()),
              "leaf" if i % 3 else "leaf_dark", scale=(1.25, 1.25, 0.5), seg=8)
    for i in range(5):
        a = i * 1.3
        p.rod((0, 0, ph + (H - ph) * 0.3), (math.cos(a) * r * 0.7, math.sin(a) * r * 0.7, ph + (H - ph) * 0.75), 0.006, "walnut")


def curtain(p):
    W = p.W
    n = max(3, int(W / 0.05))
    for i in range(n):
        u = -W / 2 + (i + 0.5) * W / n
        off = 0.012 if i % 2 else -0.012
        p.box(u - W / n * 0.6, off - 0.02, 0, u + W / n * 0.6, off + 0.02, p.H, "curtain", r=0.015)


def blind(p):
    W = p.W / 2
    p.box(-W, -p.D / 2, 0, W, p.D / 2 + 0.02, p.H, "linen")
    p.box(-W, -p.D / 2, p.H - 0.05, W, p.D / 2 + 0.035, p.H, "walnut")
    for k in range(1, 4):
        z = k * p.H / 4.5
        p.box(-W, p.D / 2 + 0.02, z - 0.004, W, p.D / 2 + 0.026, z + 0.004, "curtain")


def pouf(p):
    r = min(p.W, p.D) / 2
    p.cyl(0, 0, 0.03, p.H - 0.03, r, "fabric_accent", seg=24)
    p.sph(0, 0, p.H - 0.04, r * 0.98, "fabric_accent", scale=(1, 1, 0.22), seg=16)


def mandir(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, 0, W, D, 0.72, "walnut", r=0.006)
    p.box(-W - 0.01, -D, 0.72, W + 0.01, D + 0.02, 0.76, "marble", r=0.006)
    for k in (-1, 1):
        p.box(k * 0.02, D - 0.002, 0.06, k * (W - 0.03), D + 0.004, 0.68, "oak")
        p.cyl(k * 0.08, D + 0.012, 0.36, 0.40, 0.012, "brass", seg=8)
    p.box(-W, -D, 0.76, W, -D + 0.04, H, "walnut")
    p.box(-W + 0.10, -D + 0.04, 0.86, W - 0.10, -D + 0.05, H - 0.22, "emit_dim", E)        # backlit panel
    p.box(-0.17, -D + 0.04, 0.80, 0.17, -D + 0.075, 1.50, "walnut")                        # solid niche behind the idol
    for i in range(7):                                                                    # jali lattice
        u = -W + 0.10 + i * (p.W - 0.20) / 6
        p.box(u - 0.008, -D + 0.05, 0.86, u + 0.008, -D + 0.065, H - 0.22, "brass")
    for j in range(6):
        z = 0.86 + j * (H - 1.08) / 5
        p.box(-W + 0.10, -D + 0.05, z - 0.008, W - 0.10, -D + 0.065, z + 0.008, "brass")
    for k in (-1, 1):                                                                     # side posts
        p.box(k * W, -D, 0.76, k * (W - 0.07), -D + 0.11, H - 0.18, "walnut")
    for s, (inset, t) in enumerate(((0.0, 0.07), (0.08, 0.06), (0.18, 0.05))):            # stepped crown
        z = H - 0.18 + sum(x[1] for x in ((0.0, 0.07), (0.08, 0.06), (0.18, 0.05))[:s])
        p.box(-W + inset, -D, z, W - inset, -D + 0.20 - inset * 0.3, z + t, "walnut" if s < 2 else "brass")
    p.box(-0.34, -D + 0.08, 0.76, 0.34, D - 0.06, 0.80, "marble", r=0.004)                # stepped tiers
    p.box(-0.26, -D + 0.08, 0.80, 0.26, D - 0.12, 0.84, "marble", r=0.004)
    p.box(-0.18, -D + 0.08, 0.84, 0.18, D - 0.18, 0.88, "marble", r=0.004)
    p.cyl(0, -D + 0.20, 0.88, 1.12, 0.07, "idol", rad_top=0.05, seg=16)
    p.sph(0, -D + 0.20, 1.18, 0.065, "idol", seg=12)
    p.cyl(0, -D + 0.20, 1.23, 1.31, 0.045, "idol", rad_top=0.0, seg=12)
    for k in (-1, 1):
        p.cyl(k * 0.44, D - 0.10, 0.76, 0.79, 0.04, "brass", rad_top=0.055, seg=16)       # diya
        p.sph(k * 0.44, D - 0.10, 0.815, 0.016, "emit_flame", E, scale=(1, 1, 1.8), seg=8)
        p.cyl(k * 0.46, -D + 0.16, 0.76, 0.90, 0.03, "terracotta", rad_top=0.02, seg=12)  # marigold pots
        p.sph(k * 0.46, -D + 0.16, 0.94, 0.05, "saffron", seg=8)
    p.cyl(0, D - 0.09, 0.80, 0.812, 0.07, "brass", seg=20)                                # thali


def samai(p):
    p.cyl(0, 0, 0, 0.03, 0.08, "brass", seg=20)
    p.cyl(0, 0, 0.03, p.H - 0.06, 0.012, "brass", seg=10)
    for z in (0.25, 0.45):
        p.sph(0, 0, z, 0.03, "brass", seg=10)
    p.cyl(0, 0, p.H - 0.06, p.H, 0.03, "brass", rad_top=0.07, seg=20)
    p.sph(0, 0, p.H + 0.025, 0.018, "emit_flame", E, scale=(1, 1, 1.8), seg=8)


def bell(p):
    ceil = 2.7 - p.z0
    p.rod((0, 0, 0.14), (0, 0, ceil), 0.005, "brass")
    p.cyl(0, 0, 0, 0.14, 0.07, "brass", rad_top=0.02, seg=18)
    p.sph(0, 0, -0.01, 0.018, "brass", seg=8)


def wall_shelf(p):
    W, D = p.W / 2, p.D / 2
    dep = 0.20
    p.box(-W, -D, 0, W, -D + dep, p.H, "oak")
    if p.f["room"] == "pooja":
        p.cyl(-W + 0.2, -D + 0.1, p.H, p.H + 0.06, 0.06, "brass", rad_top=0.08, seg=18)
        p.box(0.0, -D + 0.03, p.H, 0.25, -D + 0.17, p.H + 0.05, "saffron")
        p.cyl(W - 0.2, -D + 0.1, p.H, p.H + 0.16, 0.035, "brass", seg=12)
    else:
        for i, m in enumerate(("ceramic", "terracotta", "ceramic")):
            p.cyl(-W + 0.08 + i * 0.1, -D + 0.1, p.H, p.H + 0.12, 0.035, m, seg=12)


def vanity(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, 0.42, W, D - 0.02, H - 0.05, "walnut", r=0.005)
    p.box(-0.003, D - 0.022, 0.44, 0.003, D - 0.016, H - 0.07, "charcoal")
    p.box(-W - 0.005, -D, H - 0.05, W + 0.005, D, H, "marble", r=0.005)
    # open vessel bowl: base plus four thin walls so the basin reads concave
    u0, u1, v0, v1 = -0.22, 0.22, -D + 0.07, D - 0.06
    p.box(u0, v0, H, u1, v1, H + 0.02, "ceramic", r=0.008)
    for a, b, c, d in ((u0, v0, u1, v0 + 0.015), (u0, v1 - 0.015, u1, v1), (u0, v0, u0 + 0.015, v1), (u1 - 0.015, v0, u1, v1)):
        p.box(a, b, H, c, d, H + 0.12, "ceramic", r=0.006)
    p.cyl(0, (v0 + v1) / 2, H + 0.02, H + 0.024, 0.02, "steel", seg=12)
    p.cyl(0, -D + 0.04, H, H + 0.22, 0.012, "brass", seg=10)
    p.rod((0, -D + 0.04, H + 0.21), (0, -D + 0.16, H + 0.21), 0.01, "brass")
    p.cyl(W - 0.08, 0, H, H + 0.13, 0.03, "ceramic", seg=12)                # soap bottle
    p.box(-W + 0.03, -0.06, 0.44 - 0.0, -W + 0.2, 0.06, 0.44, "linen")


def bed(p):
    W, D = p.W / 2, p.D / 2
    tall = p.f.get("tall", False)
    hb_w = p.f.get("headboard_w", p.W) / 2
    hb_h = 1.32 if tall else 0.80
    legs(p, "walnut", inset=0.08, h=0.12, rad=0.025)
    p.box(-W, -D + 0.06, 0.12, W, D, 0.30, "walnut", r=0.01)
    p.box(-W + 0.02, -D + 0.08, 0.30, W - 0.02, D - 0.02, 0.54, "bedding", r=0.06, seg=3)
    # headboard: upholstered channels on a walnut back
    p.box(-hb_w, -D, 0.0, hb_w, -D + 0.04, hb_h, "walnut")
    n = max(4, int(hb_w * 2 / 0.32))
    for i in range(n):
        u0 = -hb_w + 0.02 + i * (hb_w * 2 - 0.04) / n
        u1 = u0 + (hb_w * 2 - 0.04) / n
        p.box(u0 + 0.004, -D + 0.04, 0.16, u1 - 0.004, -D + 0.10, hb_h - 0.03, "fabric" if not tall else "fabric_dark", r=0.03, seg=3)
    # duvet + throw
    p.box(-W - 0.02, -D + 0.62, 0.36, W + 0.02, D + 0.01, 0.62, "bedding", r=0.07, seg=3)
    p.box(-W - 0.025, D - 0.62, 0.40, W + 0.025, D - 0.20, 0.635, "fabric_accent" if tall else "fabric", r=0.06, seg=3)
    # pillows
    for k in (-1, 1):
        p.box(k * 0.05, -D + 0.12, 0.52, k * (W - 0.05), -D + 0.50, 0.70, "bedding", r=0.08, seg=3)
        p.box(k * 0.14, -D + 0.40, 0.56, k * (W - 0.18), -D + 0.56, 0.84, "fabric" if tall else "fabric_accent", r=0.07, seg=3)
    p.box(-0.22, -D + 0.52, 0.58, 0.22, -D + 0.64, 0.78, "fabric_dark", r=0.05, seg=3)


def bedside(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    legs(p, "brass", inset=0.04, h=0.12, rad=0.012)
    p.box(-W, -D, 0.12, W, D, H, "walnut", r=0.008)
    p.box(-W + 0.02, D - 0.002, 0.15, W - 0.02, D + 0.006, 0.30, "oak")
    p.box(-W + 0.02, D - 0.002, 0.32, W - 0.02, D + 0.006, H - 0.02, "oak")
    for z in (0.225, 0.40):
        p.cyl(0, D + 0.014, z - 0.012, z + 0.012, 0.012, "brass", seg=8)
    p.box(-W + 0.05, D - 0.22, H, -W + 0.2, D - 0.05, H + 0.03, "fabric_dark")   # book


def wardrobe(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, 0, W, D - 0.02, H, "oak")
    p.box(-W, -D, 0, W, D - 0.03, 0.08, "charcoal")
    n = max(2, round(p.W / 0.5))
    dw = p.W / n
    for i in range(n):
        u0 = -W + i * dw
        p.box(u0 + 0.004, D - 0.02, 0.09, u0 + dw - 0.004, D, H - 0.004, "oak", r=0.003)
        hu = u0 + (dw - 0.05 if i % 2 == 0 else 0.05)
        p.box(hu - 0.008, D, 0.95, hu + 0.008, D + 0.025, 1.35, "brass")
    p.box(-W, -D, H, W, D - 0.01, 2.7, "wall")          # boxed in to the ceiling


def desk(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, H - 0.035, W, D, H, "oak", r=0.008)
    for su in (-1, 1):
        p.box(su * (W - 0.02), -D + 0.03, 0, su * (W - 0.05), D - 0.03, H - 0.035, "metal_dark")
    p.box(W - 0.40, -D + 0.03, H - 0.20, W - 0.05, D - 0.02, H - 0.035, "walnut")
    p.cyl(W - 0.225, D - 0.01, H - 0.13, H - 0.105, 0.012, "brass", seg=8)
    p.box(-0.20, -0.14, H, 0.16, 0.10, H + 0.012, "steel")                 # laptop
    p.box(-0.20, -0.15, H + 0.012, 0.16, -0.135, H + 0.24, "charcoal")
    p.box(-W + 0.06, -D + 0.04, H, -W + 0.26, -D + 0.18, H + 0.07, "fabric_dark")
    p.cyl(-W + 0.16, D - 0.14, H, H + 0.10, 0.04, "ceramic", seg=12)
    p.cyl(W - 0.12, -D + 0.12, H, H + 0.02, 0.07, "brass", seg=16)
    p.cyl(W - 0.12, -D + 0.12, H + 0.02, H + 0.32, 0.008, "brass", seg=8)
    p.cyl(W - 0.12, -D + 0.12, H + 0.30, H + 0.44, 0.09, "emit_soft", E, rad_top=0.06, seg=18, cap=False)


def chair(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    sh = 0.45
    for su in (-1, 1):
        p.cyl(su * (W - 0.03), D - 0.03, 0, sh - 0.05, 0.016, "walnut", seg=8)
        p.cyl(su * (W - 0.03), -D + 0.03, 0, H, 0.016, "walnut", seg=8)
    p.box(-W, -D + 0.02, sh - 0.06, W, D, sh, "fabric", r=0.025, seg=3)
    p.box(-W + 0.01, -D, sh + 0.10, W - 0.01, -D + 0.05, H, "fabric", r=0.022, seg=3)


def dresser(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    legs(p, "brass", inset=0.05, h=0.14, rad=0.012)
    p.box(-W, -D, 0.14, W, D, H, "walnut", r=0.008)
    for i in range(3):
        z0 = 0.17 + i * (H - 0.20) / 3
        p.box(-W + 0.02, D - 0.002, z0, W - 0.02, D + 0.006, z0 + (H - 0.20) / 3 - 0.02, "oak")
        p.box(-0.07, D + 0.006, z0 + 0.07, 0.07, D + 0.02, z0 + 0.085, "brass")
    p.cyl(-W + 0.16, 0, H, H + 0.22, 0.05, "ceramic", rad_top=0.03, seg=16)
    for a in range(6):
        p.sph(-W + 0.16 + 0.05 * math.cos(a * 1.1), 0.05 * math.sin(a * 1.1), H + 0.33 - 0.06 + 0.03 * a, 0.045, "leaf" if a % 2 else "leaf_dark", scale=(1.2, 1.2, 0.5), seg=8)
    p.box(W - 0.32, -0.08, H, W - 0.08, 0.08, H + 0.06, "fabric_accent", r=0.01)
    p.cyl(0.05, 0.02, H, H + 0.03, 0.06, "brass", seg=16)


def bench(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    for su in (-1, 1):
        p.box(su * (W - 0.03), -D + 0.03, 0, su * (W - 0.07), D - 0.03, H - 0.10, "oak")
    p.box(-W, -D, H - 0.10, W, D, H - 0.06, "oak")
    p.box(-W + 0.01, -D + 0.01, H - 0.06, W - 0.01, D - 0.01, H + 0.02, "fabric", r=0.03, seg=3)


def squat_pan(p):
    W, D = p.W / 2, p.D / 2
    p.box(-W - 0.03, -D - 0.26, 0.38, -W + 0.03, -D - 0.20, 0.50, "steel", r=0.01)          # health faucet on the wall
    p.rod((-W, -D - 0.2, 0.44), (-W + 0.12, -D - 0.2, 0.36), 0.008, "steel")
    # orissa pan set flush in the 0.10 m platform (the platform strips frame its footprint): ceramic deck with a
    # bowl sunk 0.07 m, raised lip, trap at the south (-local x) end, ribbed footrests either side of the long axis
    u0, u1, b = -W + 0.06, W - 0.06, 0.10
    for x0, y0, x1, y1 in ((-W, -D, W, -b), (-W, b, W, D), (-W, -b, u0, b), (u1, -b, W, b)):
        p.box(x0, y0, 0.0, x1, y1, 0.10, "ceramic")
    p.box(u0, -b, 0.0, u1, b, 0.03, "ceramic")
    p.cyl(-(W - 0.13), 0, 0.03, 0.033, 0.05, "charcoal", seg=18)
    for x0, y0, x1, y1 in ((u0, -b - 0.025, u1, -b), (u0, b, u1, b + 0.025), (u0 - 0.025, -b - 0.025, u0, b + 0.025), (u1, -b - 0.025, u1 + 0.025, b + 0.025)):
        p.box(x0, y0, 0.10, x1, y1, 0.115, "ceramic", r=0.008)
    for k in (-1, 1):
        for r in range(3):
            v = k * (0.16 + r * 0.035)
            p.box(-0.10, v - 0.01, 0.10, 0.12, v + 0.01, 0.12, "ceramic", r=0.005)


def shower_set(p):
    D = p.D / 2
    p.rod((0, -D + 0.04, 0.0), (0, -D + 0.04, p.H), 0.012, "steel")
    p.rod((0, -D + 0.04, p.H), (0, -D + 0.22, p.H), 0.012, "steel")
    p.cyl(0, -D + 0.22, p.H - 0.025, p.H, 0.07, "steel", seg=20)
    p.box(-0.08, -D, 0.35, 0.08, -D + 0.05, 0.47, "steel", r=0.01)
    p.rod((0, -D + 0.05, 0.41), (0, -D + 0.16, 0.38), 0.012, "steel")


def bucket(p):
    r = min(p.W, p.D) / 2
    p.cyl(0, 0, 0, p.H, r * 0.75, "plastic_blue", rad_top=r, seg=20)
    p.cyl(r * 0.5, r * 0.5, p.H - 0.02, p.H + 0.10, 0.05, "ceramic", rad_top=0.06, seg=14)


def panel(p):
    """Plain oak panel (fridge side)."""
    p.box(-p.W / 2, -p.D / 2, 0, p.W / 2, p.D / 2, p.H, "oak", r=0.002)


def towel_rail(p):
    W, D = p.W / 2, p.D / 2
    p.rod((-W, D + 0.06, 0), (W, D + 0.06, 0), 0.01, "steel")
    for k in (-1, 1):
        p.rod((k * W, -D, 0), (k * W, D + 0.06, 0), 0.01, "steel")
    p.box(-W + 0.08, D + 0.045, -0.45, W - 0.15, D + 0.075, 0.012, "linen", r=0.012)


def _hull(p, pts, mat):
    """Convex solid from local (u, v, z) points of a piece."""
    bm = bmesh.new()
    vs = []
    for u, v, z in pts:
        x, y = p.pt(u, v)
        vs.append(bm.verts.new((x, -y, p.z0 + z)))
    bmesh.ops.convex_hull(bm, input=vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    p.B.add_bm(bm, mat, "furn")


def car(p):
    """Generic hatchback standing on the basement floor, nose at +v. Plain forms, no brand details."""
    W, D = p.W / 2 - 0.12, p.D / 2 - 0.02
    p.box(-W, -D, 0.20, W, D, 0.72, "car_paint", r=0.09, seg=3)                       # lower body
    _hull(p, [(-W + 0.03, D - 1.0, 0.70), (W - 0.03, D - 1.0, 0.70), (-W + 0.05, D - 0.02, 0.62),   # bonnet falling to the nose
              (W - 0.05, D - 0.02, 0.62), (-W + 0.1, -0.25, 0.86), (W - 0.1, -0.25, 0.86)], "car_paint")
    glass = [(-W + 0.08, D - 1.25, 0.80), (W - 0.08, D - 1.25, 0.80), (-W + 0.08, -D + 0.30, 0.80), (W - 0.08, -D + 0.30, 0.80),
             (-W + 0.22, D - 1.95, 1.36), (W - 0.22, D - 1.95, 1.36), (-W + 0.22, -D + 0.85, 1.36), (W - 0.22, -D + 0.85, 1.36)]
    _hull(p, glass, "car_glass")                                                          # glazing: raked screen and tailgate
    _hull(p, [(-W + 0.2, D - 1.93, 1.355), (W - 0.2, D - 1.93, 1.355), (-W + 0.2, -D + 0.87, 1.355), (W - 0.2, -D + 0.87, 1.355),
              (-W + 0.2, D - 1.93, 1.40), (W - 0.2, D - 1.93, 1.40), (-W + 0.2, -D + 0.87, 1.40), (W - 0.2, -D + 0.87, 1.40)], "car_paint")   # roof
    for s in (-1, 1):
        p.box(s * (W - 0.01) - 0.005, -0.55, 0.30, s * (W - 0.01) + 0.005, -0.50, 0.74, "charcoal")       # door shut line
        p.box(s * (W + 0.02) - 0.05, D - 1.55, 0.88, s * (W + 0.02) + 0.05, D - 1.40, 0.97, "car_paint")  # mirrors
    p.box(-W, D - 0.12, 0.24, W, D + 0.012, 0.46, "charcoal", r=0.03)                  # bumpers stand 1 cm proud of the body
    p.box(-W, -D - 0.012, 0.24, W, -D + 0.12, 0.46, "charcoal", r=0.03)
    for u in (-W + 0.1, W - 0.45):
        p.box(u, D - 0.03, 0.56, u + 0.35, D + 0.005, 0.66, "emit_soft")               # head lamps
        p.box(u, -D - 0.005, 0.60, u + 0.35, -D + 0.03, 0.70, "terracotta")            # tail lamps
    for s in (-1, 1):
        for v in (D - 0.85, -D + 0.85):
            for u0, u1, rad, mat in ((s * (W - 0.12), s * (W + 0.01), 0.32, "tyre"), (s * (W + 0.01), s * (W + 0.015), 0.19, "steel")):
                a, b = p.pt(u0, v), p.pt(u1, v)
                p.B.rod((a[0], a[1], p.z0 + 0.32), (b[0], b[1], p.z0 + 0.32), rad, mat, seg=20)


def bay_lines(p):
    W, D = p.W / 2, p.D / 2
    for x0, y0, x1, y1 in ((-W, -D, -W + 0.1, D), (W - 0.1, -D, W, D), (-W, -D, W, -D + 0.1)):
        p.box(x0, y0, 0, x1, y1, p.H, "paint_white")


def tank_cover(p):
    W, D = p.W / 2, p.D / 2
    p.box(-W, -D, 0, W, D, p.H, "tank_cover")
    p.box(-0.006, -D, p.H, 0.006, D, p.H + 0.002, "charcoal")        # expansion joints
    p.box(-W, -0.006, p.H, W, 0.006, p.H + 0.0025, "charcoal")     # 0.5 mm higher: no coplanar overlap where the joints cross
    p.box(-W, -D, p.H, W, -D + 0.06, p.H + 0.004, "paint_yellow")    # painted kerb edge on the tank side
    p.box(-W, D - 0.06, p.H, W, D, p.H + 0.004, "paint_yellow")


def manhole(p):
    W, D = p.W / 2, p.D / 2
    p.box(-W - 0.04, -D - 0.04, 0, W + 0.04, D + 0.04, p.H * 0.5, "charcoal")        # frame
    p.box(-W, -D, p.H * 0.5, W, D, p.H, "steel", r=0.004)                             # cover
    for s in (-1, 1):
        p.box(s * 0.12 - 0.05, -0.012, p.H, s * 0.12 + 0.05, 0.012, p.H + 0.012, "metal_dark")   # lift handles


def dist_board(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, 0, W, D, H, "board_grey", r=0.006)
    p.box(-W + 0.04, D, 0.05, W - 0.04, D + 0.012, H - 0.05, "paint_white", r=0.004)   # door
    p.box(W - 0.08, D + 0.012, H / 2 - 0.04, W - 0.06, D + 0.03, H / 2 + 0.04, "metal_dark")   # handle
    p.box(-W + 0.1, D + 0.012, H - 0.16, -W + 0.2, D + 0.016, H - 0.1, "terracotta")    # indicator


def wc(p):
    W, D = p.W / 2, p.D / 2
    p.box(-W + 0.02, -D, 0.38, W - 0.02, -D + 0.18, p.H, "ceramic", r=0.02, seg=3)      # cistern
    p.box(-0.04, -D + 0.05, p.H, 0.04, -D + 0.12, p.H + 0.01, "steel")
    p.box(-W + 0.04, -D + 0.16, 0.0, W - 0.04, D - 0.08, 0.38, "ceramic", r=0.09, seg=4)
    p.box(-W + 0.005, -D + 0.16, 0.37, W - 0.005, D, 0.42, "ceramic", r=0.024, seg=3)
    p.box(-W + 0.06, -D + 0.24, 0.415, W - 0.06, D - 0.06, 0.425, "cab_white", r=0.004)


def glass_screen(p):
    W, D = p.W / 2, p.D / 2
    a, b = p.pt(-W, 0), p.pt(W, 0)
    if abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6:
        a, b = p.pt(0, -D), p.pt(0, D)
    p.B.quad([(a[0], a[1], 0.02), (b[0], b[1], 0.02), (b[0], b[1], p.H), (a[0], a[1], p.H)], "glass", "glass")
    p.B.rod((a[0], a[1], p.H), (b[0], b[1], p.H), 0.012, "steel")
    p.B.rod((b[0], b[1], 0), (b[0], b[1], p.H), 0.012, "steel")


def fridge(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W + 0.01, -D, 0, W - 0.01, D - 0.04, H, "steel", r=0.01)
    p.box(-W + 0.012, D - 0.04, 0.03, W - 0.012, D, 0.72, "steel", r=0.012)
    p.box(-W + 0.012, D - 0.04, 0.735, W - 0.012, D, H - 0.01, "steel", r=0.012)
    for z0, z1 in ((0.30, 0.66), (0.80, 1.30)):
        p.box(-W + 0.05, D, z0, -W + 0.07, D + 0.035, z1, "metal_dark")


def base_cabinet(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, 0, W, D - 0.07, 0.10, "charcoal")
    p.box(-W, -D, 0.10, W, D - 0.03, H - 0.04, "cab_lower")
    n = max(1, round(p.W / 0.5))
    dw = p.W / n
    for i in range(n):
        u0 = -W + i * dw
        p.box(u0 + 0.004, D - 0.03, 0.11, u0 + dw - 0.004, D - 0.012, H - 0.045, "cab_lower", r=0.003)
        p.box(u0 + dw / 2 - 0.07, D - 0.012, H - 0.12, u0 + dw / 2 + 0.07, D + 0.008, H - 0.105, "brass")
    p.box(-W, -D, H - 0.04, W, D, H, "granite", r=0.004)
    B = p.B
    x, cy = p.cx, p.cy
    if "hob" in p.f:
        y0, y1 = p.f["hob"]
        B.box(x - 0.20, y0 - 0.06, H, x + 0.20, y1 + 0.06, H + 0.012, "screen", r=0.004)
        for dx in (-0.1, 0.1):
            for yy in (y0 + 0.08, y1 - 0.08):
                B.cyl(x + dx, yy, H + 0.012, H + 0.03, 0.055, "metal_dark", seg=16)
                B.cyl(x + dx, yy, H + 0.03, H + 0.034, 0.03, "brass", seg=12)
        B.cyl(x - 0.1, y0 + 0.08, H + 0.034, H + 0.12, 0.10, "steel", seg=20)          # pan
    if "sink" in p.f:
        y0, y1 = p.f["sink"]
        B.box(x - 0.21, y0, H - 0.001, x + 0.21, y1, H + 0.006, "steel", r=0.004)
        B.box(x - 0.18, y0 + 0.03, H + 0.004, x + 0.18, y1 - 0.03, H + 0.008, "metal_dark", r=0.02)
        B.rod((x + 0.24, (y0 + y1) / 2, H), (x + 0.24, (y0 + y1) / 2, H + 0.30), 0.012, "steel")
        B.rod((x + 0.24, (y0 + y1) / 2, H + 0.30), (x + 0.06, (y0 + y1) / 2, H + 0.26), 0.012, "steel")
        B.cyl(x + 0.1, y1 + 0.16, H, H + 0.2, 0.045, "terracotta", rad_top=0.055, seg=16)   # herb pot
        B.sph(x + 0.1, y1 + 0.16, H + 0.27, 0.09, "leaf", seg=10)
    y = p.cy                                   # counters facing n/s (auto-traced plans): ranges along x
    if "hob_x" in p.f:
        x0, x1 = p.f["hob_x"]
        B.box(x0 - 0.06, y - 0.20, H, x1 + 0.06, y + 0.20, H + 0.012, "screen", r=0.004)
        for dy in (-0.1, 0.1):
            for xx in (x0 + 0.08, x1 - 0.08):
                B.cyl(xx, y + dy, H + 0.012, H + 0.03, 0.055, "metal_dark", seg=16)
                B.cyl(xx, y + dy, H + 0.03, H + 0.034, 0.03, "brass", seg=12)
    if "sink_x" in p.f:
        x0, x1 = p.f["sink_x"]
        B.box(x0, y - 0.21, H - 0.001, x1, y + 0.21, H + 0.006, "steel", r=0.004)
        B.box(x0 + 0.03, y - 0.18, H + 0.004, x1 - 0.03, y + 0.18, H + 0.008, "metal_dark", r=0.02)
    if p.f["id"] == "kt_base_n":
        for i, (m, hh) in enumerate((("ceramic", 0.22), ("ceramic", 0.17), ("terracotta", 0.13))):
            p.cyl(-W + 0.14 + i * 0.13, -D + 0.14, H, H + hh, 0.05, m, seg=16)
            p.cyl(-W + 0.14 + i * 0.13, -D + 0.14, H + hh, H + hh + 0.02, 0.052, "oak", seg=16)
        p.box(W - 0.32, -D + 0.05, H, W - 0.04, -D + 0.08, H + 0.28, "oak")              # board leaning on wall


def wall_cabinet(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, 0, W, D - 0.02, H, "oak")
    n = max(1, round(p.W / 0.5))
    dw = p.W / n
    for i in range(n):
        u0 = -W + i * dw
        p.box(u0 + 0.004, D - 0.02, 0.004, u0 + dw - 0.004, D, H - 0.004, "oak", r=0.003)
    p.box(-W, -D, H, W, D - 0.01, 2.7 - p.z0, "wall")


def dining_table(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, H - 0.04, W, D, H, "oak", r=0.012)
    for su in (-1, 1):
        for sv in (-1, 1):
            p.cyl(su * (W - 0.07), sv * (D - 0.07), 0, H - 0.04, 0.022, "walnut", rad_top=0.032, seg=12)
    long_u = p.W > p.D
    if long_u:
        p.box(-W + 0.1, -0.15, H, W - 0.1, 0.15, H + 0.004, "linen")
    else:
        p.box(-0.15, -D + 0.1, H, 0.15, D - 0.1, H + 0.004, "linen")
    p.cyl(0, 0, H + 0.004, H + 0.07, 0.11, "ceramic", rad_top=0.15, seg=22)
    for a in range(5):
        p.sph(0.07 * math.cos(a * 1.3), 0.07 * math.sin(a * 1.3), H + 0.09, 0.035,
              "saffron" if a % 2 else "leaf", seg=8)
    off = (0, 0.42) if not long_u else (0.42, 0)
    p.cyl(off[0], off[1], H + 0.004, H + 0.24, 0.04, "brass", rad_top=0.025, seg=14)
    for a in range(5):
        dx, dy = 0.07 * math.cos(a * 1.4), 0.07 * math.sin(a * 1.4)
        p.rod((off[0], off[1], H + 0.2), (off[0] + dx, off[1] + dy, H + 0.46 + 0.03 * a), 0.003, "leaf_dark")
        p.sph(off[0] + dx, off[1] + dy, H + 0.47 + 0.03 * a, 0.022, "linen", seg=8)


def pendant(p):
    r = min(p.W, p.D) / 2 + 0.04
    ceil = 2.7 - p.z0
    p.rod((0, 0, p.H), (0, 0, ceil), 0.004, "metal_dark")
    p.cyl(0, 0, 0.02, p.H, r, "brass", rad_top=0.03, seg=24)
    p.cyl(0, 0, 0.0, 0.02, r * 0.85, "emit_warm", E, seg=24)
    p.cyl(0, 0, ceil - 0.02, ceil, 0.05, "brass", seg=16)


def swing(p):
    W, D = p.W / 2, p.D / 2
    sh = 0.45
    p.box(-W, -D, sh - 0.05, W, D, sh, "walnut", r=0.008)
    n = 9
    for i in range(n):
        u = -W + 0.04 + i * (p.W - 0.08) / (n - 1)
        p.box(u - 0.02, -D, sh, u + 0.02, -D + 0.035, sh + 0.50, "walnut")
    p.box(-W, -D, sh + 0.48, W, -D + 0.045, sh + 0.54, "walnut", r=0.006)
    for k in (-1, 1):
        p.box(k * W, -D, sh, k * (W - 0.05), D, sh + 0.22, "walnut", r=0.006)
    p.box(-W + 0.06, -D + 0.05, sh, W - 0.06, D - 0.02, sh + 0.09, "fabric", r=0.035, seg=3)
    for k, m in ((-1, "fabric_accent"), (1, "fabric_dark")):
        p.box(k * 0.12, -D + 0.05, sh + 0.10, k * (W - 0.10), -D + 0.18, sh + 0.42, m, r=0.05, seg=3)
    for su in (-1, 1):
        for sv in (-1, 1):
            p.rod((su * (W - 0.03), sv * (D - 0.04), sh), (su * (W - 0.03), sv * (D - 0.14), p.H), 0.008, "brass")


def washing_machine(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    p.box(-W, -D, 0.02, W, D - 0.01, H, "cab_white", r=0.012)
    p.box(-W + 0.02, D - 0.012, H - 0.14, W - 0.02, D, H - 0.03, "charcoal")
    p.sph(0, D - 0.01, 0.40, 0.19, "screen", scale=(1, 0.12, 1) if p.f.get("face") in ("n", "s") else (0.12, 1, 1), seg=18)


def wash_platform(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    for k in (-1, 1):
        p.box(k * W, -D, 0, k * (W - 0.12), D, H - 0.06, "ext_wall")
    p.box(-W, -D, H - 0.06, W, D, H, "charcoal", r=0.004)
    p.box(-W + 0.10, -D + 0.05, H, -W + 0.60, D - 0.05, H + 0.008, "steel", r=0.004)
    p.box(-W + 0.14, -D + 0.08, H + 0.006, -W + 0.56, D - 0.08, H + 0.01, "metal_dark", r=0.02)
    p.rod((-W + 0.35, -D + 0.03, H), (-W + 0.35, -D + 0.03, H + 0.25), 0.012, "steel")
    p.rod((-W + 0.35, -D + 0.03, H + 0.25), (-W + 0.35, -D + 0.16, H + 0.22), 0.012, "steel")


def drying_rack(p):
    W, D, H = p.W / 2, p.D / 2, p.H
    for k in (-1, 1):
        p.rod((k * W, -D, 0), (k * W, D, H), 0.01, "steel")
        p.rod((k * W, D, 0), (k * W, -D, H), 0.01, "steel")
    for i in range(5):
        v = -D + i * p.D / 4
        p.rod((-W, v, H), (W, v, H), 0.006, "steel")
    p.box(-W + 0.1, -D, H - 0.45, -W + 0.5, -D + 0.02, H + 0.01, "fabric_accent", r=0.008)
    p.box(0.0, D - 0.02, H - 0.55, 0.45, D, H + 0.01, "linen", r=0.008)


def wall_light(p):
    W, D = p.W / 2, p.D / 2
    p.box(-0.05, -D, 0, 0.05, D + 0.03, p.H, "brass", r=0.005)
    p.box(-0.04, D + 0.03, 0.03, 0.04, D + 0.10, p.H - 0.03, "emit_warm", E, r=0.01)


def kerb(p):
    p.box(-p.W / 2, -p.D / 2, 0, p.W / 2, p.D / 2, p.H, "floor_wet")


def clothes_rack(p):
    """Drying rack cantilevered from the house wall (local -D side) at its mounting height."""
    W, D = p.W / 2, p.D / 2
    for u in (-W, 0, W):
        p.rod((u, -D, 0), (u, D, 0), 0.012, "steel")
        p.rod((u, -D, -0.25), (u, -D + 0.25, 0), 0.008, "steel")
    for i in range(4):
        v = -D + 0.12 + i * (p.D - 0.17) / 3
        p.rod((-W, v, 0), (W, v, 0), 0.005, "steel")
    p.box(-W + 0.2, -D + 0.11, -0.35, -W + 0.7, -D + 0.13, 0, "fabric_accent", r=0.006)
    p.box(0.25, D - 0.07, -0.3, 0.85, D - 0.05, 0, "linen", r=0.006)


def drain(p):
    p.cyl(0, 0, 0.0, 0.004, 0.06, "steel", seg=18)
    p.cyl(0, 0, 0.004, 0.005, 0.045, "metal_dark", seg=18)


def paper_holder(p):
    p.rod((0, -p.D / 2, 0.06), (0, p.D / 2 + 0.08, 0.06), 0.006, "steel")
    p.cyl(0, p.D / 2 + 0.03, 0.0, 0.11, 0.05, "cab_white", seg=14)


def curtain_rod(p):
    p.rod((-p.W / 2, 0, 0), (p.W / 2, 0, 0), 0.012, "brass")
    for k in (-1, 1):
        p.sph(k * p.W / 2, 0, 0, 0.022, "brass", seg=8)


def fan(p):
    """Ceiling fan: down rod, motor, three blades."""
    B, H = p.B, p.H
    p.cyl(0, 0, 0.10, H, 0.012, "metal_dark", seg=8)
    p.cyl(0, 0, H - 0.03, H, 0.05, "cab_white", seg=14)
    p.cyl(0, 0, 0.0, 0.10, 0.09, "cab_white", rad_top=0.07, seg=18)
    for k in range(3):
        a = math.radians(20 + 120 * k)
        c, s_ = math.cos(a), math.sin(a)
        B.obox((p.cx + c * 0.09, p.cy + s_ * 0.09), (p.cx + c * 0.62, p.cy + s_ * 0.62), 0.13, p.z0 + 0.045, p.z0 + 0.057, "walnut")


def ac(p):
    W, D = p.W / 2, p.D / 2
    p.box(-W, -D, 0, W, -D + 0.21, p.H, "cab_white", r=0.03, seg=3)
    p.box(-W + 0.04, -D + 0.20, 0.03, W - 0.04, -D + 0.215, 0.07, "charcoal")


def hood(p):
    """Ceiling-hung chimney hood over the hob (the hob sits under a window, so no wall hood fits)."""
    W, D = p.W / 2, p.D / 2
    p.box(-W, -D, 0, W, D, 0.07, "steel", r=0.006)
    p.box(-W + 0.05, -D + 0.05, 0.07, W - 0.05, D - 0.05, 0.12, "steel")
    p.box(-0.10, -0.10, 0.12, 0.10, 0.10, p.H, "steel")


GEN = dict(curtain_rod=curtain_rod, fan=fan, ac=ac, hood=hood, kerb=kerb, drain=drain, paper_holder=paper_holder, rug=rug, slat_panel=slat_panel, tv_unit=tv_unit, tv=tv, sofa=sofa, armchair=armchair,
           coffee_table=coffee_table, side_table=side_table, floor_lamp=floor_lamp, table_lamp=table_lamp,
           console=console, wall_art=wall_art, plant=plant, curtain=curtain, blind=blind, pouf=pouf,
           mandir=mandir, samai=samai, bell=bell, wall_shelf=wall_shelf, vanity=vanity, bed=bed,
           bedside=bedside, wardrobe=wardrobe, desk=desk, chair=chair, dresser=dresser, bench=bench,
           squat_pan=squat_pan, panel=panel, car=car, bay_lines=bay_lines, tank_cover=tank_cover, manhole=manhole, dist_board=dist_board, shower_set=shower_set, clothes_rack=clothes_rack, bucket=bucket, towel_rail=towel_rail, wc=wc,
           glass_screen=glass_screen, fridge=fridge, base_cabinet=base_cabinet, wall_cabinet=wall_cabinet,
           dining_table=dining_table, pendant=pendant, swing=swing, washing_machine=washing_machine,
           wash_platform=wash_platform, drying_rack=drying_rack, wall_light=wall_light)


# M5: keep equal to viewer/src/layout_rules.js (MOVABLE_TYPES, CARRIED_TYPES, carriedBy) and tools/furnish.py (MOVABLE)
MOVABLE = {"bed", "sofa", "armchair", "chair", "coffee_table", "side_table", "dining_table", "bedside", "pouf", "bench",
           "plant", "floor_lamp", "dresser", "tv_unit", "console", "clothes_rack"}
CARRIED = {"table_lamp", "floor_lamp"}


def is_movable(f):
    return f["movable"] if isinstance(f.get("movable"), bool) else (f["type"] in MOVABLE and f.get("z0", 0) == 0)


def movable_owner(items):
    """item id -> the movable piece it is exported with: itself, or the piece a lamp stands on. Fixed items are absent."""
    out = {f["id"]: f["id"] for f in items if is_movable(f)}
    for p in items:
        if not is_movable(p):
            continue
        x0, y0, x1, y1 = p["x"] - p["w"] / 2, p["y"] - p["d"] / 2, p["x"] + p["w"] / 2, p["y"] + p["d"] / 2
        top = p.get("z0", 0) + p["h"]
        for f in items:
            if f is not p and not is_movable(f) and f["type"] in CARRIED and f.get("z0", 0) > 0 \
                    and abs(f.get("z0", 0) - top) < 0.12 and x0 < f["x"] < x1 and y0 < f["y"] < y1:
                out[f["id"]] = p["id"]
    return out


def build_furniture(B):
    owner = movable_owner(PLAN["furniture"])          # ground floor only: the basement pieces stay fixed
    for f in PLAN["furniture"] + (PLAN.get("basement") or {}).get("furniture", []):
        B.item = owner.get(f["id"], "")
        GEN[f["type"]](Piece(B, f))
    B.item = ""


def build_fixtures(B):
    """Visible light fittings for the lights listed in plan.json (the light sources themselves
    are created by lighting.py)."""
    for l in PLAN["lights"]:
        x, y, z = l["x"], l["y"], l["z"]
        if l["kind"] == "down":
            B.cyl(x, y, z - 0.012, z, 0.06, "cab_white", seg=20)
            B.cyl(x, y, z - 0.016, z - 0.012, 0.042, "emit_warm", E, seg=20)
        elif l["kind"] == "strip":
            sx, sy = l["size"]
            B.box(x - sx / 2, y - sy / 2, z - 0.012, x + sx / 2, y + sy / 2, z, "emit_warm", E)
