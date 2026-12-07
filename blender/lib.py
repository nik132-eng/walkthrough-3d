"""Geometry builder shared by the Blender scripts.

All authoring is in PLAN coordinates (x east, y south, z up, metres).
Blender space is (x, -y, z). Geometry is collected per group and turned
into one mesh object per group with two UV sets: uv0 (world-scaled, for
tiling textures) and lm (lightmap atlas, filled in later by the baker).
"""
import json
import math
import os
import pathlib

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = pathlib.Path(__file__).resolve().parent.parent
# A SaaS build job (worker/run.py) works in its own folder: WALK_PLAN is its plan.json, WALK_OUT its output folder and
# WALK_INTAKE its intake.json. Without WALK_PLAN everything is this repo's house, as before.
JOB = bool(os.environ.get("WALK_PLAN"))
PLAN_FILE = pathlib.Path(os.environ["WALK_PLAN"]) if JOB else ROOT / "data" / "plan.json"
OUT = pathlib.Path(os.environ["WALK_OUT"]) if JOB and os.environ.get("WALK_OUT") else ROOT / "blender" / "out"
TEX = ROOT / "blender" / "out" / "tex"          # procedural textures (textures.py) are the same for every house
PLAN = json.loads(PLAN_FILE.read_text())
GENERIC = not PLAN.get("basement")               # a SaaS house: single floor, no basement, site or verandah extras


def intake_file():
    """data/intake.json for this repo's house. A job reads only its own intake (WALK_INTAKE, required with WALK_PLAN), so
    setting WALK_INTAKE alone never unlocks the house's gate."""
    if JOB:
        if PLAN_FILE.resolve() == (ROOT / "data" / "plan.json").resolve():
            raise SystemExit("Blocked: WALK_PLAN is this repo's data/plan.json; that house is gated by data/intake.json.")
        if not os.environ.get("WALK_INTAKE"):
            raise SystemExit("Blocked: WALK_PLAN is set but WALK_INTAKE (the job's intake.json) is not.")
        return pathlib.Path(os.environ["WALK_INTAKE"])
    return ROOT / "data" / "intake.json"


def require_signoff():
    """Stop before any Blender step until the owner has signed off the intake (docs/intake-template.md)."""
    import re
    f = intake_file()
    ok = f.is_file() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", json.loads(f.read_text()).get("signedOff", ""))
    if not ok:
        raise SystemExit(f"Blocked: {f} is missing or not signed off. The owner approves the intake and plan overlay, then signedOff is set to the date (YYYY-MM-DD).")


class Builder:
    def __init__(self):
        self.groups = {}
        self.item = ""        # M5: plan.json id of the movable piece being built ("" = fixed); stored per face

    def g(self, name):
        return self.groups.setdefault(name, {"v": [], "f": [], "m": [], "s": [], "i": []})

    def add_bm(self, bm, mat, group="furn", smooth=False):
        g = self.g(group)
        base = len(g["v"])
        bm.verts.index_update()
        bm.verts.ensure_lookup_table()
        for v in bm.verts:
            g["v"].append(tuple(v.co))
        for f in bm.faces:
            g["f"].append([base + v.index for v in f.verts])
            g["m"].append(mat)
            g["s"].append(smooth)
            g["i"].append(self.item)
        bm.free()

    # ---- primitives (plan coordinates) ----
    def box(self, x0, y0, z0, x1, y1, z1, mat, group="furn", r=0.0, seg=2):
        x0, x1 = sorted((x0, x1)); y0, y1 = sorted((y0, y1)); z0, z1 = sorted((z0, z1))
        sx, sy, sz = max(x1 - x0, 1e-4), max(y1 - y0, 1e-4), max(z1 - z0, 1e-4)
        bm = bmesh.new()
        m = Matrix.Translation(((x0 + x1) / 2, -(y0 + y1) / 2, (z0 + z1) / 2)) @ Matrix.Diagonal((sx, sy, sz, 1))
        bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        rr = min(r, sx * 0.45, sy * 0.45, sz * 0.45)
        if rr > 0.002:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=rr, segments=seg, profile=0.5, affect='EDGES')
        self.add_bm(bm, mat, group, smooth=rr > 0.002)

    def obox(self, p0, p1, thick, z0, z1, mat, group="furn", r=0.0):
        """Box along the plan segment p0->p1 with the given thickness."""
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(dx, dy)
        ang = math.atan2(-dy, dx)
        bm = bmesh.new()
        m = (Matrix.Translation(((p0[0] + p1[0]) / 2, -(p0[1] + p1[1]) / 2, (z0 + z1) / 2))
             @ Matrix.Rotation(ang, 4, 'Z') @ Matrix.Diagonal((L, thick, z1 - z0, 1)))
        bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        if r > 0.002:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=r, segments=2, profile=0.5, affect='EDGES')
        self.add_bm(bm, mat, group, smooth=r > 0.002)

    def cyl(self, x, y, z0, z1, rad, mat, group="furn", seg=20, rad_top=None, cap=True):
        bm = bmesh.new()
        m = Matrix.Translation((x, -y, (z0 + z1) / 2))
        bmesh.ops.create_cone(bm, cap_ends=cap, cap_tris=False, segments=seg, radius1=rad,
                              radius2=rad if rad_top is None else rad_top, depth=z1 - z0, matrix=m)
        self.add_bm(bm, mat, group, smooth=True)

    def rod(self, p0, p1, rad, mat, group="furn", seg=10):
        """Cylinder between two 3D plan points (x, y, z)."""
        a = Vector((p0[0], -p0[1], p0[2])); b = Vector((p1[0], -p1[1], p1[2]))
        d = b - a
        rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
        bm = bmesh.new()
        m = Matrix.Translation((a + b) / 2) @ rot
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=rad, radius2=rad,
                              depth=d.length, matrix=m)
        self.add_bm(bm, mat, group, smooth=True)

    def beam(self, p0, p1, w, h, mat, group="furn"):
        """Rectangular bar between two 3D plan points (handrails, stringers)."""
        a = Vector((p0[0], -p0[1], p0[2])); b = Vector((p1[0], -p1[1], p1[2]))
        d = b - a
        rot = Vector((1, 0, 0)).rotation_difference(d.normalized()).to_matrix().to_4x4()
        bm = bmesh.new()
        m = Matrix.Translation((a + b) / 2) @ rot @ Matrix.Diagonal((d.length, w, h, 1))
        bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        self.add_bm(bm, mat, group)

    def sph(self, x, y, z, rad, mat, group="furn", scale=(1, 1, 1), seg=14):
        bm = bmesh.new()
        m = Matrix.Translation((x, -y, z)) @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1))
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=rad, matrix=m)
        self.add_bm(bm, mat, group, smooth=True)

    def prism(self, pts, z0, z1, mat, group="furn"):
        bm = bmesh.new()
        vs = [bm.verts.new((p[0], -p[1], z0)) for p in pts]
        f = bm.faces.new(vs)
        bmesh.ops.extrude_face_region(bm, geom=[f])
        bm.verts.ensure_lookup_table()
        for v in bm.verts:
            if v not in vs:
                v.co.z = z1
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        self.add_bm(bm, mat, group)

    def quad(self, pts, mat, group="furn"):
        """Single quad from 4 plan-space 3D points (used for glass panes, ground)."""
        bm = bmesh.new()
        vs = [bm.verts.new((p[0], -p[1], p[2])) for p in pts]
        bm.faces.new(vs)
        self.add_bm(bm, mat, group)


class Piece:
    """Local frame for a furniture footprint: u = width axis, v = back->front, z up."""

    def __init__(self, B, f):
        self.B, self.f = B, f
        self.cx, self.cy = f["x"], f["y"]
        face = f.get("face", "s")
        self.fv = {"n": (0, -1), "s": (0, 1), "e": (1, 0), "w": (-1, 0)}[face]
        self.uv = (self.fv[1], -self.fv[0])
        if face in ("n", "s"):
            self.W, self.D = f["w"], f["d"]
        else:
            self.W, self.D = f["d"], f["w"]
        self.H, self.z0 = f["h"], f.get("z0", 0.0)

    def pt(self, u, v):
        return (self.cx + u * self.uv[0] + v * self.fv[0], self.cy + u * self.uv[1] + v * self.fv[1])

    def box(self, u0, v0, z0, u1, v1, z1, mat, group="furn", r=0.0, seg=2):
        a, b = self.pt(u0, v0), self.pt(u1, v1)
        self.B.box(a[0], a[1], self.z0 + z0, b[0], b[1], self.z0 + z1, mat, group, r, seg)

    def cyl(self, u, v, z0, z1, rad, mat, group="furn", **kw):
        p = self.pt(u, v)
        self.B.cyl(p[0], p[1], self.z0 + z0, self.z0 + z1, rad, mat, group, **kw)

    def sph(self, u, v, z, rad, mat, group="furn", **kw):
        p = self.pt(u, v)
        self.B.sph(p[0], p[1], self.z0 + z, rad, mat, group, **kw)

    def rod(self, a, b, rad, mat, group="furn"):
        pa, pb = self.pt(a[0], a[1]), self.pt(b[0], b[1])
        self.B.rod((pa[0], pa[1], self.z0 + a[2]), (pb[0], pb[1], self.z0 + b[2]), rad, mat, group)


def make_objects(B, mats, tex_scale):
    """Create one mesh object per group. mats: name -> bpy material. tex_scale: name -> metres per tile."""
    objs = {}
    for name, g in B.groups.items():
        if not g["f"]:
            continue
        me = bpy.data.meshes.new(name)
        me.from_pydata(g["v"], [], g["f"])
        names = sorted(set(g["m"]))
        idx = {n: i for i, n in enumerate(names)}
        for n in names:
            me.materials.append(mats[n])
        me.polygons.foreach_set("material_index", [idx[m] for m in g["m"]])
        me.polygons.foreach_set("use_smooth", g["s"])
        # M5: face -> movable piece, as an int attribute indexing the id list kept on the object ("" = fixed)
        ids = [""] + sorted({i for i in g.get("i", []) if i})
        if len(ids) > 1:
            at = me.attributes.new("item", 'INT', 'FACE')
            at.data.foreach_set("value", [ids.index(i) for i in g["i"]])
        me.validate()
        me.update()
        uv = me.uv_layers.new(name="uv0")
        data = [0.0] * (len(me.loops) * 2)
        V = me.vertices
        for p in me.polygons:
            n = p.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            sc = tex_scale.get(names[p.material_index], 1.0)
            for li in p.loop_indices:
                co = V[me.loops[li].vertex_index].co
                if ax == 2:
                    u, v = co.x, co.y
                elif ax == 0:
                    u, v = co.y, co.z
                else:
                    u, v = co.x, co.z
                data[li * 2] = u / sc
                data[li * 2 + 1] = v / sc
        uv.data.foreach_set("uv", data)
        me.uv_layers.new(name="lm")
        me.set_sharp_from_angle(angle=math.radians(40))
        ob = bpy.data.objects.new(name, me)
        if len(ids) > 1:
            ob["items"] = json.dumps(ids)
        bpy.context.scene.collection.objects.link(ob)
        objs[name] = ob
    return objs
