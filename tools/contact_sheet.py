"""Tile room renders into one contact sheet. usage: contact_sheet.py OUT.png DIR SUFFIX [cols]"""
import pathlib, sys
from PIL import Image, ImageDraw, ImageFont
out, d, suf = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3]
cols = int(sys.argv[4]) if len(sys.argv) > 4 else 3
files = sorted(d.glob(f"*{suf}"))
tw = 600
ims = [(f.stem, Image.open(f).convert("RGB")) for f in files]
th = int(tw * ims[0][1].height / ims[0][1].width)
rows = (len(ims) + cols - 1) // cols
sheet = Image.new("RGB", (cols * tw, rows * (th + 30)), (245, 242, 236))
dr = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 20)
except OSError:
    font = ImageFont.load_default()
for i, (name, im) in enumerate(ims):
    x, y = (i % cols) * tw, (i // cols) * (th + 30)
    sheet.paste(im.resize((tw, th), Image.LANCZOS), (x, y))
    dr.text((x + 10, y + th + 4), name.replace("_", " "), fill=(40, 40, 40), font=font)
sheet.save(out)
print("wrote", out, sheet.size)
