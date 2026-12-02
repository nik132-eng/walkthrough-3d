"""Prepare the files a critic may see for one round: ONE render + the plan crop for that room, each at most 768 px
on the long edge, plus docs/critic-checklist.md. Evening renders only with --evening.
usage: critic_pack.py ROUND [--evening] [room ...]   (reads renders/tmp/*_day.jpg, writes renders/critic/ROUND/<room>/)"""
import json, pathlib, shutil, sys
from PIL import Image
MAX_PX = 768


def small(img):
    img = img.copy()
    img.thumbnail((MAX_PX, MAX_PX), Image.LANCZOS)
    return img


def put_render(f, dest):
    small(Image.open(f).convert("RGB")).save(dest, quality=88)


def put_checklist(d):
    shutil.copy(ROOT / "docs/critic-checklist.md", d / "CHECKLIST.md")

ROOT = pathlib.Path(__file__).resolve().parent.parent
plan = json.loads((ROOT / "data/plan.json").read_text())
S, (OX, OY) = plan["meta"]["px_per_m"], plan["meta"]["px_origin"]
VIEWS = {"living": ["living", "living_b"], "pooja": ["pooja"], "lobby": ["lobby", "lobby_b"], "bedroom": ["bedroom", "bedroom_b"],
         "mbed": ["mbed", "mbed_b"], "ctoilet": ["ctoilet"], "toilet": ["toilet", "toilet_b"], "kitchen": ["kitchen", "kitchen_b", "dining", "stair"],
         "verandah": ["verandah", "verandah_b"], "wash": ["wash", "wash_b"]}
BVIEWS = {"basement": ["basement", "basement_b", "basement_c", "bstair"]}     # basement renders, plan crop from basement-plan.png
rnd = sys.argv[1]
modes = ("day", "evening") if "--evening" in sys.argv else ("day",)
only = [a for a in sys.argv[2:] if a != "--evening"]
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
    small(src.crop(box)).save(d / "plan_crop.png")
    for mode in modes:
        f = ROOT / "renders/tmp" / f"{VIEWS[rid][0]}_{mode}.jpg"          # the first view is the room's main view
        if f.exists():
            put_render(f, d / f"render_{VIEWS[rid][0]}_{mode}.jpg")
    put_checklist(d)
    print(rid, sorted(p.name for p in d.iterdir()))

if not only or "basement" in only:
    bsrc = Image.open(ROOT / "plan/basement-plan.png").convert("RGB")
    d = ROOT / "renders/critic" / rnd / "basement"
    d.mkdir(parents=True, exist_ok=True)
    small(bsrc.crop((320, 235, 1075, 1255))).save(d / "plan_crop.png")
    for mode in modes:
        f = ROOT / "renders/tmp" / f"{BVIEWS['basement'][0]}_{mode}.jpg"
        if f.exists():
            put_render(f, d / f"render_{BVIEWS['basement'][0]}_{mode}.jpg")
    put_checklist(d)
    print("basement", sorted(p.name for p in d.iterdir()))

if not only or "exterior" in only:
    d = ROOT / "renders/critic" / rnd / "exterior"
    d.mkdir(parents=True, exist_ok=True)
    for v in ("ext_ne",):
        f = ROOT / "renders/tmp" / f"{v}_day.jpg"
        if f.exists():
            put_render(f, d / f"render_{v}_day.jpg")
    put_checklist(d)
    print("exterior", sorted(p.name for p in d.iterdir()))
