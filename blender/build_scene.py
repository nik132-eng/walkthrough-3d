"""Build the whole house from data/plan.json and save blender/out/scene.blend.
Run: .venv-bpy/bin/python blender/build_scene.py"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy  # noqa: E402

from lib import GENERIC, OUT, Builder, make_objects, require_signoff  # noqa: E402
from materials import MATS, TEX_SCALE, build_materials  # noqa: E402
import furniture  # noqa: E402
if GENERIC:          # a SaaS house (no basement, site or verandah): blender/shell_generic.py; this house keeps shell.py
    import shell_generic as shell  # noqa: E402
else:
    import shell  # noqa: E402


def split_basement(B, z_cut=-0.1):
    """Faces of the shell that lie entirely below the ground-floor slab's top (the basement: walls, floor, ceiling) get their own
    group, so they get their own lightmap instead of squeezing the house's."""
    dst = B.g("bsmt")
    for name in ("walls", "fc"):
        g = B.groups.get(name)
        if not g:
            continue
        keep = {"f": [], "m": [], "s": []}
        for f, m, sm in zip(g["f"], g["m"], g["s"]):
            if max(g["v"][i][2] for i in f) <= z_cut + 1e-6:
                base = len(dst["v"])
                dst["v"].extend(g["v"][i] for i in f)
                dst["f"].append(list(range(base, base + len(f))))
                dst["m"].append(m); dst["s"].append(sm)
            else:
                keep["f"].append(f); keep["m"].append(m); keep["s"].append(sm)
        used = sorted({i for f in keep["f"] for i in f})
        remap = {o: n for n, o in enumerate(used)}
        g["v"] = [g["v"][i] for i in used]
        g["f"] = [[remap[i] for i in f] for f in keep["f"]]
        g["m"], g["s"] = keep["m"], keep["s"]


def shade_flora(ob):
    """Vertex shading for the unbaked flora group: brighter facing the sun and the sky, darker underneath."""
    from mathutils import Vector
    me = ob.data
    sun = Vector((0.45, -0.35, 0.82)).normalized()
    attr = me.color_attributes.new("Col", 'FLOAT_COLOR', 'CORNER')
    vals = []
    for c in me.corner_normals:
        n = c.vector
        k = 0.50 + 0.38 * max(0.0, n.dot(sun)) + 0.12 * (0.5 + 0.5 * n.z)
        vals.extend((k, k, k, 1.0))
    attr.data.foreach_set("color", vals)
    me.color_attributes.active_color = attr


def main():
    require_signoff()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = build_materials()
    B = Builder()
    if GENERIC:
        shell.build(B)
    else:
        shell.build_shell(B)
    furniture.build_furniture(B)
    furniture.build_fixtures(B)
    split_basement(B)
    objs = make_objects(B, mats, TEX_SCALE)
    if "flora" in objs:
        shade_flora(objs["flora"])
    for name, ob in objs.items():
        tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
        print(f"{name:8s} polys {len(ob.data.polygons):6d} tris {tris:6d} mats {len(ob.data.materials)}")
    if "glass" in objs:
        objs["glass"].hide_render = True
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "materials.json").write_text(json.dumps(MATS, indent=1))
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "scene.blend"))
    print("saved", OUT / "scene.blend")


if __name__ == "__main__":
    main()
