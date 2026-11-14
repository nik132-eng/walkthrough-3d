"""Build the whole house from data/plan.json and save blender/out/scene.blend.
Run: .venv-bpy/bin/python blender/build_scene.py"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy  # noqa: E402

from lib import OUT, Builder, make_objects  # noqa: E402
from materials import MATS, TEX_SCALE, build_materials  # noqa: E402
import furniture  # noqa: E402
import shell  # noqa: E402


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = build_materials()
    B = Builder()
    shell.build_shell(B)
    furniture.build_furniture(B)
    furniture.build_fixtures(B)
    objs = make_objects(B, mats, TEX_SCALE)
    for name, ob in objs.items():
        tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
        print(f"{name:8s} polys {len(ob.data.polygons):6d} tris {tris:6d} mats {len(ob.data.materials)}")
    objs["glass"].hide_render = True
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "materials.json").write_text(json.dumps(MATS, indent=1))
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "scene.blend"))
    print("saved", OUT / "scene.blend")


if __name__ == "__main__":
    main()
