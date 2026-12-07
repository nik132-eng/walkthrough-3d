"""Synthetic 3-room house for the SaaS worker tests: 8 m x 7 m outside, 0.23 m walls, 100 px = 1 m.
Living room (west, front door in the south wall), bedroom (north-east), kitchen (south-east). No basement, stair or site.
usage: make_synth_house.py [OUT_DIR]   writes synth_house.json (plan_src/1, as the editor exports it) and synth_house.png"""
import json
import pathlib
import sys

from PIL import Image, ImageDraw

OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).parent
T = 23                                    # wall thickness, px
X0, Y0, X1, Y1 = 50, 50, 850, 750         # outer faces
XM = 450                                  # interior wall, west face
YM = 420                                  # bedroom / kitchen wall, north face

walls = [
    ("w_n", (X0, Y0, X1, Y0 + T)), ("w_w", (X0, Y0, X0 + T, Y1)), ("w_e", (X1 - T, Y0, X1, Y1)),
    ("w_s_a", (X0, Y1 - T, 200, Y1)), ("w_s_b", (300, Y1 - T, X1, Y1)),                 # front door 200..300
    ("w_m_a", (XM, Y0 + T, XM + T, 150)), ("w_m_b", (XM, 240, XM + T, 520)), ("w_m_c", (XM, 610, XM + T, Y1 - T)),
    ("w_bk", (XM + T, YM, X1 - T, YM + T)),
]
doors = [   # id, tag, rect, hinge, leaf_end (open, swinging into the room)
    ("d_main", "D1", (200, Y1 - T, 300, Y1), (202, Y1 - T - 2), (202, Y1 - T - 100)),
    ("d_bed", "D2", (XM, 150, XM + T, 240), (XM + T + 2, 152), (XM + T + 92, 152)),
    ("d_kit", "D2", (XM, 520, XM + T, 610), (XM + T + 2, 608), (XM + T + 92, 608)),
]
windows = [
    ("win_liv_w", "W1", (X0, 250, X0 + T, 420), 0.9, 2.1),
    ("win_bed_n", "W1", (560, Y0, 720, Y0 + T), 0.9, 2.1),
    ("win_kit_e", "W2", (X1 - T, 560, X1, 670), 1.1, 2.1),
]
rooms = [
    ("living", "Living Room", [(X0 + T, Y0 + T, XM, Y1 - T)], "floor_main"),
    ("bedroom", "Bedroom", [(XM + T, Y0 + T, X1 - T, YM)], "floor_bed"),
    ("kitchen", "Kitchen", [(XM + T, YM + T, X1 - T, Y1 - T)], "floor_main"),
]
doc = {
    "$schema": "../../schemas/plan_src.schema.json", "format": "plan_src/1", "image": "synth_house.png",
    "px_per_m": 100, "origin": [X0, Y0], "slab": 3.0, "slab_t": 0.15, "door_head": 2.1, "ground_z": -0.45,
    "walls": [{"id": i, "rect": list(r)} for i, r in walls],
    "headers": [{"id": "hd_" + d[0][2:], "rect": list(d[2]), "z0": 2.1, "z1": 3.0} for d in doors],
    "windows": [{"id": i, "tag": t, "rect": list(r), "sill": s, "head": h} for i, t, r, s, h in windows],
    "doors": [{"id": i, "tag": t, "rect": list(r), "head": 2.1, "state": "open", "hinge": list(a), "leaf_end": list(b)}
              for i, t, r, a, b in doors],
    "rooms": [{"id": i, "name": n, "rects": [list(q) for q in qs], "ceiling": 3.0, "floor": f,
               "label": [(qs[0][0] + qs[0][2]) // 2, (qs[0][1] + qs[0][3]) // 2]} for i, n, qs, f in rooms],
}
doc["rooms"][1]["type"] = "bedroom"          # one explicit type; the others are inferred from the name
im = Image.new("RGB", (900, 800), "white")
d = ImageDraw.Draw(im)
for _, r in walls:
    d.rectangle(r, fill="black")
for _, _, r, _, _ in windows:
    d.rectangle(r, outline="black", fill="white")
for _, n, qs, _ in rooms:
    d.text(((qs[0][0] + qs[0][2]) // 2 - 20, (qs[0][1] + qs[0][3]) // 2), n.upper(), fill="black")
OUT.mkdir(parents=True, exist_ok=True)
im.save(OUT / "synth_house.png")
(OUT / "synth_house.json").write_text(json.dumps(doc, indent=1) + "\n")
print("wrote", OUT / "synth_house.json", OUT / "synth_house.png")
