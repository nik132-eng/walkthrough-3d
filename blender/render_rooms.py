"""Cycles renders, one or more cameras per room.
usage: python blender/render_rooms.py [--mode day|evening] [--samples N] [--size WxH] [--out DIR] [names...]"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import lighting  # noqa: E402
from lib import OUT, PLAN, ROOT  # noqa: E402

S = PLAN["meta"]["px_per_m"]
OX, OY = PLAN["meta"]["px_origin"]

# name: (camera px x, y, z, look-at px x, y, z, lens mm)
CAMS = {
    "living": (690, 770, 1.45, 930, 480, 1.0, 17),
    "living_b": (1060, 400, 1.5, 800, 700, 0.8, 17),
    "pooja": (832, 318, 1.4, 1060, 300, 1.0, 17),
    "lobby": (640, 770, 1.5, 500, 575, 1.1, 18),
    "bedroom": (575, 505, 1.5, 290, 370, 0.8, 16),
    "mbed": (640, 850, 1.5, 300, 1040, 0.8, 16),
    "ctoilet": (432, 655, 1.55, 250, 580, 0.6, 14),
    "toilet": (425, 692, 1.55, 262, 806, 0.7, 14),
    "kitchen": (700, 815, 1.5, 1010, 1010, 0.9, 16),
    "dining": (1000, 1150, 1.5, 770, 900, 0.8, 17),
    "verandah": (1300, 400, 1.5, 1130, 640, 1.0, 15),
    "wash": (690, 1296, 1.55, 1000, 1225, 0.8, 14),
    "stair": (960, 1130, 1.5, 720, 1100, 1.6, 16),
}


def m(px, py):
    return ((px - OX) / S, -(py - OY) / S)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="day")
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--size", default="1200x800")
    ap.add_argument("--out", default=str(ROOT / "renders" / "tmp"))
    ap.add_argument("--exposure", type=float, default=0.7)   # +0.7 EV = the viewer's 1.6x exposure
    ap.add_argument("names", nargs="*")
    a = ap.parse_args()
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "scene.blend"))
    scene = bpy.context.scene
    lighting.setup(a.mode)
    lighting.cycles(a.samples)
    w, h = (int(v) for v in a.size.split("x"))
    scene.render.resolution_x, scene.render.resolution_y = w, h
    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 90
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'None'
    scene.view_settings.exposure = a.exposure
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_start = 0.05
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in (a.names or CAMS.keys()):
        cx, cy, cz, lx, ly, lz, lens = CAMS[name]
        p = Vector((*m(cx, cy), cz))
        t = Vector((*m(lx, ly), lz))
        cam.location = p
        cam.rotation_euler = (t - p).to_track_quat('-Z', 'Y').to_euler()
        cam.data.lens = lens
        scene.render.filepath = str(out / f"{name}_{a.mode}.jpg")
        bpy.ops.render.render(write_still=True)
        print("rendered", scene.render.filepath)


if __name__ == "__main__":
    main()
