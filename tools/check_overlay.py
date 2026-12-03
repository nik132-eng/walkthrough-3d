"""Overlay check: share of the traced wall outline that lies within 3 px of ink in the plan image.
Same metric as build_plan.py's overlap line (95.9% for the current hand trace).
usage: check_overlay.py [plan_src.json] [--base FULL.json] [--image PLAN.png] [--min 95] [--png OUT.png]
  default data/plan_src.json and the image it names; exit 1 below --min percent. With --base, a trace exported by the
  editor is first moved into the base document's frame (as build_plan.py --src --base does), so the score is measured
  on the image the base was traced on. --png writes the outline: green within 3 px of ink, magenta not."""
import json
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import plan_src_json as P  # noqa: E402

MIN = 95.0


def measure(doc, image=None):
    """(score 0..1, {wall id: score}, edge mask, near mask) for a plan_src.json document."""
    import build_plan                       # outline_score and ink are the overlay metric of build_plan.py
    img = pathlib.Path(image) if image else ROOT / doc.get("image", "plan/floor-plan.png")
    line = build_plan.ink(img)
    walls = [(w["id"], w["rect"]) for w in doc["walls"]]
    return build_plan.outline_score(walls, line)


def main(argv):
    opt = lambda k: argv[argv.index(k) + 1] if k in argv else None
    skip = {argv.index(k) + 1 for k in ("--base", "--image", "--min", "--png") if k in argv}
    args = [a for i, a in enumerate(argv) if i > 0 and i not in skip and not a.startswith("--")]
    src = pathlib.Path(args[0]) if args else ROOT / "data/plan_src.json"
    doc = P.load(src, opt("--base"))
    lim = float(opt("--min") or MIN)
    score, per, edge, near = measure(doc, opt("--image"))
    low = {k: v for k, v in per.items() if v < 0.93}
    print(f"check_overlay: {score * 100:.2f}% of traced wall outline within 3 px of plan ink (min {lim:.0f}%), "
          f"{len(per)} walls; below 93%: {low or '-'}")
    if opt("--png"):
        from PIL import Image
        img = pathlib.Path(opt("--image") or ROOT / doc.get("image", "plan/floor-plan.png"))
        base = np.array(Image.open(img).convert("RGB")) // 2 + 127
        base[edge & near] = (0, 170, 0)
        base[edge & ~near] = (255, 0, 255)
        Image.fromarray(base.astype(np.uint8)).save(opt("--png"))
        print("wrote", opt("--png"))
    return 0 if score * 100 >= lim else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
