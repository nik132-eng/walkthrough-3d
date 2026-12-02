"""Cycles renders, one or more cameras per room.
usage: python blender/render_rooms.py [--mode day|evening] [--samples N] [--size WxH] [--out DIR] [names...]"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import lighting  # noqa: E402
from lib import OUT, PLAN, ROOT, require_signoff  # noqa: E402

S = PLAN["meta"]["px_per_m"]
OX, OY = PLAN["meta"]["px_origin"]

# name: (camera px x, y, z, look-at px x, y, z, lens mm)
CAMS = {
    "living": (690, 770, 1.45, 930, 480, 1.0, 17),
    "living_b": (1060, 400, 1.5, 800, 700, 0.8, 17),
    "pooja": (838, 300, 1.45, 1060, 299, 1.05, 17),
    "lobby": (612, 742, 1.5, 492, 578, 1.1, 21),
    "lobby_b": (491, 772, 1.5, 492, 565, 1.15, 17),
    "bedroom": (585, 500, 1.5, 300, 350, 0.8, 15),
    "bedroom_b": (250, 330, 1.5, 610, 470, 1.1, 15),
    "mbed": (640, 850, 1.5, 300, 1040, 0.8, 16),
    "mbed_b": (250, 880, 1.5, 620, 1090, 0.9, 16),
    "ctoilet": (402, 606, 1.55, 240, 612, 1.0, 15),
    "toilet": (428, 700, 1.55, 262, 790, 0.7, 14),
    "toilet_b": (262, 700, 1.55, 405, 812, 1.0, 15),
    "kitchen": (700, 815, 1.5, 1010, 1010, 0.9, 16),
    "kitchen_b": (905, 1010, 1.5, 990, 820, 1.0, 17),
    "dining": (1000, 1150, 1.5, 770, 900, 0.8, 17),
    "verandah": (1116, 376, 1.5, 1270, 650, 1.0, 15),
    "verandah_b": (1262, 686, 1.5, 1150, 420, 1.1, 14),
    "wash": (1040, 1232, 1.55, 700, 1256, 0.8, 15),
    "wash_b": (700, 1236, 1.5, 1050, 1250, 1.0, 15),
    "stair": (960, 1130, 1.5, 720, 1100, 1.6, 16),
}


def bpx(x, y):
    """basement-drawing pixel -> ground-floor pixel (the two drawings share metres, decision D3)."""
    B = PLAN["basement"]
    k = S / B["px_per_m"]
    return (OX + (x - B["px_origin"][0]) * k, OY + (y - B["px_origin"][1]) * k)


# basement cameras, authored in basement-drawing pixels; z is absolute (floor -2.85, road -2.70)
for _n, (cx, cy, cz, lx, ly, lz, lens) in {
    "basement": (960, 330, -1.10, 600, 940, -2.1, 16),      # from the driveway, looking through the opening into the hall
    "basement_b": (385, 520, -1.25, 860, 960, -2.1, 16),    # from the foot of the stair, towards the car bay
    "basement_c": (1010, 1195, -1.25, 480, 520, -1.7, 15),  # from the south-east corner, towards the stair
    "bstair": (385, 404, -0.56, 640, 404, 0.1, 17),         # on the landing, up the flight to the platform
}.items():
    CAMS[_n] = (*bpx(cx, cy), cz, *bpx(lx, ly), lz, lens)


def mp(x, y):
    """metres -> ground-floor pixel."""
    return (OX + x * S, OY + y * S)


# exterior cameras, authored in metres (x east, y south); z absolute (ground -0.6, floor 0)
for _n, (cx, cy, cz, lx, ly, lz, lens) in {
    "ext_ne": (31.0, -6.5, 3.4, 9.0, 3.0, 0.9, 26),      # the reference render's viewpoint: the road, north-east of the plot, eye 2.6 m above the road
    "ext_e": (26.0, 7.5, 2.5, 8.5, 3.0, 2.0, 22),         # front, from the forecourt
    "ext_n": (-1.0, -13.0, 4.2, 4.0, 0.0, 2.2, 28),        # north side: external stair, entrance
    "ext_aerial": (25.0, 21.0, 15.0, 5.5, 4.5, 0.5, 22),  # 45 degrees down from the south-east
}.items():
    CAMS[_n] = (*mp(cx, cy), cz, *mp(lx, ly), lz, lens)


def m(px, py):
    return ((px - OX) / S, -(py - OY) / S)


def main():
    require_signoff()
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="day")
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--size", default="1200x800")
    ap.add_argument("--out", default=str(ROOT / "renders" / "tmp"))
    ap.add_argument("--exposure", type=float, default=0.7)   # +0.7 EV = the viewer's 1.6x exposure
    ap.add_argument("--cpu", action="store_true")   # Metal shader cache can crash in restricted shells
    ap.add_argument("names", nargs="*")
    a = ap.parse_args()
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "scene.blend"))
    scene = bpy.context.scene
    lighting.setup(a.mode)
    lighting.cycles(a.samples, gpu=not a.cpu)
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
