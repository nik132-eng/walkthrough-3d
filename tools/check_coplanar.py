"""Find overlapping coplanar same-direction faces in blender/out/scene.blend. Cycles shades such faces black or seamed
(shadow rays hit the duplicate). Catches partial overlaps (two boxes sharing a plane), not only identical faces.
usage: .venv-bpy/bin/python tools/check_coplanar.py [min_overlap_m2]   (exit 1 if any outside the furniture group; default 0.005 m2 = 50 cm2).
Faces pointing down are ignored (never seen). A pair counts when sample points of the overlap box lie inside both polygons."""
import sys
from collections import defaultdict

import bpy

MIN = float(sys.argv[1]) if len(sys.argv) > 1 else 0.005
bpy.ops.wm.open_mainfile(filepath="blender/out/scene.blend")
bad = 0
for ob in bpy.data.objects:
    if ob.type != "MESH":
        continue
    me = ob.data
    V = me.vertices
    planes = defaultdict(list)
    for p in me.polygons:
        if p.normal.z < -0.7 or p.area < 1e-4:
            continue
        n, c = p.normal, p.center
        d = n.x * c.x + n.y * c.y + n.z * c.z
        key = (round(n.x, 2), round(n.y, 2), round(n.z, 2), round(d, 3))
        co = [tuple(V[i].co) for i in p.vertices]
        box = tuple((min(v[a] for v in co), max(v[a] for v in co)) for a in range(3))
        axis = max(range(3), key=lambda k: abs(n[k]))
        poly = [tuple(v[k] for k in range(3) if k != axis) for v in co]
        planes[key].append((box, p.index, poly, axis))
    def inside(poly, x, y):
        c = False
        for k in range(len(poly)):
            (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % len(poly)]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                c = not c
        return c

    found = []
    for key, fs in planes.items():
        if len(fs) < 2:
            continue
        for i in range(len(fs)):
            for j in range(i + 1, len(fs)):
                a, b = fs[i][0], fs[j][0]
                ext = [min(a[k][1], b[k][1]) - max(a[k][0], b[k][0]) for k in range(3)]
                if not (sum(e > 1e-4 for e in ext) >= 2 and sorted(ext)[1] * sorted(ext)[2] > MIN):
                    continue
                ax = fs[i][3]
                u, v = [k for k in range(3) if k != ax]
                hit = 0
                for iu in range(6):
                    for iv in range(6):
                        x = max(a[u][0], b[u][0]) + (iu + 0.5) / 6 * ext[u]
                        y = max(a[v][0], b[v][0]) + (iv + 0.5) / 6 * ext[v]
                        hit += inside(fs[i][2], x, y) and inside(fs[j][2], x, y)
                if hit and ext[u] * ext[v] * hit / 36 > MIN:
                    found.append((key, ext, a, fs[i][1], fs[j][1]))
    for key, ext, a, f1, f2 in found[:40]:
        cx, cy, cz = [(a[k][0] + a[k][1]) / 2 for k in range(3)]
        print(f"{ob.name}: overlap near plan ({cx:.2f}, {-cy:.2f}, z {cz:.2f}) normal ({key[0]}, {-key[1]}, {key[2]}) faces {f1}/{f2}")
    print(f"{ob.name}: {len(found)} overlapping coplanar pairs")
    if ob.name != "furn":          # furniture details (stacked boxes in phase 1 pieces) are reported, not gated
        bad += len(found)
print("PASS" if not bad else f"FAIL {bad}")
sys.exit(1 if bad else 0)
