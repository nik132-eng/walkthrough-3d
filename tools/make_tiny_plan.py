"""Synthetic 400 x 300 plan for apps/web's trace editor test: 100 px = 1 m, 11 px walls, one inner wall with a door gap.
usage: make_tiny_plan.py OUT.png     (then: tools/scan_lines.py OUT.png OUT.lines.json)"""
import sys
from PIL import Image, ImageDraw

WALLS = [(40, 40, 360, 50), (40, 250, 360, 260), (40, 40, 50, 260), (350, 40, 360, 260), (200, 50, 210, 120), (200, 170, 210, 250)]
im = Image.new("RGB", (400, 300), "white")
d = ImageDraw.Draw(im)
for r in WALLS:
    d.rectangle(r, fill="black")                       # inclusive pixel edges, as in plan_src.py
d.arc((150, 120, 250, 220), 270, 360, fill=(120, 120, 120))   # a door swing, thin and grey like a real drawing
d.text((90, 140), "LIVING", fill="black")
d.line((40, 280, 360, 280), fill="black")              # dimension line: 3.2 m
d.text((185, 284), "3.20", fill="black")
im.save(sys.argv[1])
