"""Procedural trees and plants, no downloaded assets. Solid low-poly shapes (no alpha cards), in the unbaked 'flora' group: the lightmap texels
are too coarse for 0.3 m shrubs, so build_scene paints vertex shading from the normals instead. Plan coordinates (x east, y south, z up); Builder flips y."""
import math
import random

import bmesh
from mathutils import Matrix, Vector

LEAVES = ("leaf_dark", "leaf", "leaf_light")


def _blob(B, cx, cy, cz, rx, ry, rz, mat, rng, jit=0.18, sub=2):
    """Jittered, smooth-shaded icosphere: one clump of foliage."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1.0)
    for v in bm.verts:
        k = 1.0 + rng.uniform(-jit, jit)
        v.co = Vector((cx + v.co.x * rx * k, -(cy + v.co.y * ry * k), cz + v.co.z * rz * k))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    B.add_bm(bm, mat, "flora", smooth=True)


def _tier(B, cx, cy, z0, h, r, mat, rng, seg=10):
    """One conifer tier: a jittered cone."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r, radius2=r * 0.12, depth=h,
                          matrix=Matrix.Translation((cx, -cy, z0 + h / 2)))
    for v in bm.verts:
        v.co.x += rng.uniform(-0.06, 0.06) * r
        v.co.y += rng.uniform(-0.06, 0.06) * r
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    B.add_bm(bm, mat, "flora", smooth=True)


def broadleaf(B, x, y, z0, h, seed, mat_set=LEAVES):
    rng = random.Random(seed)
    th = h * 0.42
    B.cyl(x, y, z0, z0 + th, 0.12 + h * 0.014, "bark", "flora", seg=8, rad_top=0.07)
    cz = z0 + h * 0.66
    R = h * 0.30
    n = 7
    for i in range(n):
        a = i / n * math.tau + rng.uniform(-0.4, 0.4)
        d = R * rng.uniform(0.35, 0.75)
        px, py = x + math.cos(a) * d, y + math.sin(a) * d
        pz = cz + rng.uniform(-0.18, 0.28) * R
        if i < 3:
            B.rod((x, y, z0 + th * 0.8), (px, py, pz - R * 0.25), 0.045, "bark", "flora", seg=6)
        r = R * rng.uniform(0.5, 0.68)
        _blob(B, px, py, pz, r, r, r * 0.82, mat_set[i % 3], rng)
    _blob(B, x, y, cz + R * 0.55, R * 0.55, R * 0.55, R * 0.45, mat_set[1], rng)


def conifer(B, x, y, z0, h, seed):
    """Tall narrow cypress, as in the reference render."""
    rng = random.Random(seed)
    B.cyl(x, y, z0, z0 + h * 0.2, 0.09, "bark", "flora", seg=6)
    n = 7
    base = z0 + h * 0.12
    step = (h * 0.88) / n
    for i in range(n):
        f = i / n
        r = (0.95 - 0.78 * f) * h * 0.11
        _tier(B, x, y, base + i * step * 0.95, step * 1.5, r, ("leaf_dark", "leaf")[i % 2], rng)


def palm(B, x, y, z0, h, seed, lean=(0.9, -0.3)):
    """Coconut palm: curved trunk of tapered rods, a crown of drooping fronds."""
    rng = random.Random(seed)
    n = 10
    pts = []
    for i in range(n + 1):
        t = i / n
        pts.append((x + lean[0] * t * t * h * 0.16, y + lean[1] * t * t * h * 0.16, z0 + h * t))
    for i in range(n):
        B.rod(pts[i], pts[i + 1], 0.20 * (1 - 0.55 * i / n), "palm_trunk", "flora", seg=8)
    cx, cy, cz = pts[-1]
    for k in range(15):
        a = k / 15 * math.tau + rng.uniform(-0.15, 0.15)
        up = rng.uniform(0.25, 0.9)                   # fronds near the top stand up, the rest droop
        L = h * rng.uniform(0.30, 0.38)
        dx, dy = math.cos(a), math.sin(a)
        px, py = -dy, dx
        seg = 8
        left, right = [], []
        for s in range(seg + 1):
            t = s / seg
            d = L * t
            wx, wy = cx + dx * d, cy + dy * d
            wz = cz + L * up * 0.55 * math.sin(t * 1.9) - L * 0.55 * t * t * (1.15 - up * 0.6)
            w = 0.34 * math.sin(math.pi * min(1.0, t * 0.9 + 0.05)) ** 0.8 * (1 - 0.35 * t)
            left.append((wx + px * w, wy + py * w, wz - 0.05 * w))
            right.append((wx - px * w, wy - py * w, wz - 0.05 * w))
        for flip in (False, True):                    # two faces so the underside shows in the viewer too
            bm = bmesh.new()
            off = 0.004 if flip else 0.0
            L2 = [bm.verts.new((p[0], -p[1], p[2] + off)) for p in left]
            R2 = [bm.verts.new((p[0], -p[1], p[2] + off)) for p in right]
            for s in range(seg):
                f = (L2[s], L2[s + 1], R2[s + 1], R2[s])
                bm.faces.new(f[::-1] if flip else f)
            B.add_bm(bm, "frond", "flora")


def topiary(B, x, y, z0, s=1.0, seed=0):
    """Round clipped shrub in a terracotta pot."""
    rng = random.Random(seed)
    B.cyl(x, y, z0, z0 + 0.34 * s, 0.17 * s, "terracotta", "flora", seg=12, rad_top=0.23 * s)
    B.cyl(x, y, z0 + 0.34 * s, z0 + 0.345 * s, 0.215 * s, "soil", "flora", seg=12)
    B.cyl(x, y, z0 + 0.345 * s, z0 + 0.62 * s, 0.025 * s, "bark", "flora", seg=6)
    _blob(B, x, y, z0 + 0.88 * s, 0.30 * s, 0.30 * s, 0.30 * s, "leaf", rng, jit=0.1)


def broad_plant(B, x, y, z0, s=1.0, seed=0):
    """Big-leaf plant in a pot, by the verandah steps."""
    rng = random.Random(seed)
    B.cyl(x, y, z0, z0 + 0.42 * s, 0.2 * s, "plastic_blue", "flora", seg=12, rad_top=0.26 * s)
    B.cyl(x, y, z0 + 0.42 * s, z0 + 0.425 * s, 0.25 * s, "soil", "flora", seg=12)
    for i in range(7):
        a = i / 7 * math.tau + rng.uniform(-0.3, 0.3)
        d = rng.uniform(0.12, 0.3) * s
        _blob(B, x + math.cos(a) * d, y + math.sin(a) * d, z0 + (0.75 + rng.uniform(0, 0.4)) * s, 0.2 * s, 0.2 * s, 0.34 * s,
              LEAVES[i % 3], rng, jit=0.15)


def flower_bed(B, x, y, z0, n=7, seed=0):
    """Low shrub clumps dotted with white flowers, like the planter in the reference's foreground."""
    rng = random.Random(seed)
    for i in range(n):
        cx, cy = x + rng.uniform(-1.6, 1.6), y + rng.uniform(-0.8, 0.8)
        r = rng.uniform(0.28, 0.42)
        _blob(B, cx, cy, z0 + r * 0.6, r, r, r * 0.7, LEAVES[i % 3], rng, jit=0.12)
        for _ in range(6):
            a, b = rng.uniform(0, math.tau), rng.uniform(0.2, 1.0)
            B.sph(cx + math.cos(a) * r * 0.85, cy + math.sin(a) * r * 0.85, z0 + r * (0.6 + 0.5 * b), 0.05, "petal", "flora", seg=6)
