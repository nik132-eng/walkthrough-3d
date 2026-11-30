"""Prepare the files a critic may see for one round: room renders + the plan crop for that room.
usage: critic_pack.py ROUND   (reads renders/tmp/*_day.jpg, writes renders/critic/ROUND/<room>/)"""
import json, pathlib, shutil, sys
from PIL import Image
ROOT = pathlib.Path(__file__).resolve().parent.parent
plan = json.loads((ROOT / "data/plan.json").read_text())
S, (OX, OY) = plan["meta"]["px_per_m"], plan["meta"]["px_origin"]
VIEWS = {"living": ["living", "living_b"], "pooja": ["pooja"], "lobby": ["lobby", "lobby_b"], "bedroom": ["bedroom", "bedroom_b"],
         "mbed": ["mbed", "mbed_b"], "ctoilet": ["ctoilet"], "toilet": ["toilet", "toilet_b"], "kitchen": ["kitchen", "kitchen_b", "dining", "stair"],
         "verandah": ["verandah", "verandah_b"], "wash": ["wash", "wash_b"]}
BVIEWS = {"basement": ["basement", "basement_b", "basement_c", "bstair"]}     # basement renders, plan crop from basement-plan.png
rnd = sys.argv[1]
only = sys.argv[2:]
src = Image.open(ROOT / "plan/floor-plan.png").convert("RGB")
for room in plan["rooms"]:
    rid = room["id"]
    if only and rid not in only:
        continue
    d = ROOT / "renders/critic" / rnd / rid
    d.mkdir(parents=True, exist_ok=True)
    xs = [v for q in room["rects"] for v in (q[0], q[2])]
    ys = [v for q in room["rects"] for v in (q[1], q[3])]
    box = (int(min(xs) * S + OX - 45), int(min(ys) * S + OY - 45), int(max(xs) * S + OX + 45), int(max(ys) * S + OY + 45))
    c = src.crop(box)
    c.resize((c.width * 2, c.height * 2), Image.LANCZOS).save(d / "plan_crop.png")
    for v in VIEWS[rid]:
        for mode in ("day", "evening"):
            f = ROOT / "renders/tmp" / f"{v}_{mode}.jpg"
            if f.exists():
                shutil.copy(f, d / f"render_{v}_{mode}.jpg")
    print(rid, sorted(p.name for p in d.iterdir()))

if not only or "basement" in only:
    bsrc = Image.open(ROOT / "plan/basement-plan.png").convert("RGB")
    d = ROOT / "renders/critic" / rnd / "basement"
    d.mkdir(parents=True, exist_ok=True)
    c = bsrc.crop((320, 235, 1075, 1255))
    c.resize((int(c.width * 1.5), int(c.height * 1.5)), Image.LANCZOS).save(d / "plan_crop.png")
    for v in BVIEWS["basement"]:
        for mode in ("day", "evening"):
            f = ROOT / "renders/tmp" / f"{v}_{mode}.jpg"
            if f.exists():
                shutil.copy(f, d / f"render_{v}_{mode}.jpg")
    print("basement", sorted(p.name for p in d.iterdir()))

if not only or "exterior" in only:
    d = ROOT / "renders/critic" / rnd / "exterior"
    d.mkdir(parents=True, exist_ok=True)
    for v in ("ext_ne", "ext_e", "ext_n", "ext_aerial"):
        f = ROOT / "renders/tmp" / f"{v}_day.jpg"
        if f.exists():
            shutil.copy(f, d / f"render_{v}_day.jpg")
    print("exterior", sorted(p.name for p in d.iterdir()))
