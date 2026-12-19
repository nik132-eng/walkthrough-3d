"""Self-check of tools/auto_trace.py (floor-plan image -> draft plan_src.json).
usage: test_auto_trace.py [--table] [--keep DIR]

Runs the tracer on plan/floor-plan.png, on three variants made from it here (60 % size; JPEG + blur; 60 % + JPEG + blur:
the owner's plans are smaller and blurrier scans of the same CAD family) and on plan/basement-plan.png, then checks:
  - every output validates against schemas/plan_src.schema.json (tools/plan_src_json.py) and stays inside the image;
  - the full-size plan builds through the generic route (build_plan.py --src X.json, no --base) when OCR is installed;
  - match rates against the hand trace data/plan_src.json (Hungarian matching of rects, metres at the hand scale) are at
    least the floors below. The floors sit a little under what the tracer reached when this test was written (see
    STATE.md, auto_trace), so a regression fails while small changes in OpenCV/ONNX builds do not;
  - an unreadable file and a blank image are refused cleanly (exit 2), never a traceback.
Without OCR (rapidocr-onnxruntime missing) the label/scale checks are skipped and the geometry floors still apply.
--table prints the measured numbers (STATE.md / the report use them)."""
import json
import pathlib
import subprocess
import sys
import tempfile
import time

import cv2
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import auto_trace as A  # noqa: E402
import plan_src_json as P  # noqa: E402

try:
    import rapidocr_onnxruntime  # noqa: F401
    HAVE_OCR = True
except Exception:
    HAVE_OCR = False

# minimum fraction of hand-traced items matched within 15 cm, and minimum within 5 cm (walls/doors/windows), per image
FLOORS = {
    "full":     {"walls": (0.45, 0.35), "doors": (0.85, 0.70), "windows": (0.90, 0.70), "rooms15": 0.50},
    "s60":      {"walls": (0.30, 0.15), "doors": (0.55, 0.30), "windows": (0.80, 0.60), "rooms15": 0.20},
    "blur":     {"walls": (0.30, 0.20), "doors": (0.40, 0.30), "windows": (0.80, 0.60), "rooms15": 0.10},
    "s60blur":  {"walls": (0.30, 0.08), "doors": (0.40, 0.10), "windows": (0.80, 0.40), "rooms15": 0.10},
    # the same plan printed in black and white (grey door leaves and glazing): mono_split + shape rules
    "grey":     {"walls": (0.40, 0.30), "doors": (0.60, 0.50), "windows": (0.50, 0.25), "rooms15": 0.40},
}
MAX_FP = {"walls": 1.3, "doors": 0.8, "windows": 0.35}     # false positives (unmatched within 15 cm) / hand count
MAX_SECONDS = 20                                            # per image on one CPU core


def variants(tmp):
    im = cv2.imread(str(ROOT / "plan/floor-plan.png"), cv2.IMREAD_UNCHANGED)
    a = im[..., 3:4] / 255.0
    im = (im[..., :3] * a + 255 * (1 - a)).astype(np.uint8)
    s60 = cv2.resize(im, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
    out = {"full": (ROOT / "plan/floor-plan.png", 1.0)}
    cv2.imwrite(str(tmp / "s60.png"), s60)
    out["s60"] = (tmp / "s60.png", 0.6)
    cv2.imwrite(str(tmp / "blur.jpg"), cv2.GaussianBlur(im, (0, 0), 0.8), [cv2.IMWRITE_JPEG_QUALITY, 70])
    out["blur"] = (tmp / "blur.jpg", 1.0)
    cv2.imwrite(str(tmp / "s60blur.jpg"), cv2.GaussianBlur(s60, (0, 0), 0.7), [cv2.IMWRITE_JPEG_QUALITY, 75])
    out["s60blur"] = (tmp / "s60blur.jpg", 0.6)
    cv2.imwrite(str(tmp / "grey.png"), cv2.cvtColor(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR))
    out["grey"] = (tmp / "grey.png", 1.0)
    return out


def inside_image(doc, W, H):
    rects = [x["rect"] for k in ("walls", "headers", "windows", "doors") for x in doc[k]]
    rects += [q for r in doc["rooms"] for q in r["rects"]]
    pts = [p for d in doc["doors"] for p in (d["hinge"], d["leaf_end"])] + [r["label"] for r in doc["rooms"]]
    return all(0 <= q[0] <= q[2] <= W and 0 <= q[1] <= q[3] <= H for q in rects) and \
        all(0 <= p[0] <= W and 0 <= p[1] <= H for p in pts)


def main(argv):
    ref = json.loads((ROOT / "data/plan_src.json").read_text())
    tmp = pathlib.Path(argv[argv.index("--keep") + 1]) if "--keep" in argv else pathlib.Path(tempfile.mkdtemp())
    tmp.mkdir(parents=True, exist_ok=True)
    fails, rows = [], []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    print(f"OCR: {'rapidocr-onnxruntime' if HAVE_OCR else 'not installed (label and scale checks skipped)'}")
    docs = {}
    for name, (path, k) in variants(tmp).items():
        t0 = time.time()
        doc, rep, _ = A.trace(str(path))
        dt = time.time() - t0
        docs[name] = doc
        (tmp / f"{name}.json").write_text(json.dumps(doc, indent=1))
        img = cv2.imread(str(path))
        H, W = img.shape[:2]
        check(not P.validate(doc), f"{name}: valid plan_src.json ({rep['counts']})")
        check(inside_image(doc, W, H), f"{name}: every rect and point inside the {W}x{H} image")
        check(dt < MAX_SECONDS, f"{name}: {dt:.1f} s (< {MAX_SECONDS} s)")
        c = A.compare(doc, ref, k)
        f = FLOORS[name]
        for kind in ("walls", "doors", "windows"):
            n = c[kind]["ref"]
            r15, r5 = c[kind]["m15"] / n, c[kind]["m5"] / n
            check(r15 >= f[kind][0] and r5 >= f[kind][1],
                  f"{name}: {kind} matched {c[kind]['m5']}/{n} within 5 cm, {c[kind]['m15']}/{n} within 15 cm "
                  f"(floors {f[kind][1]:.0%} / {f[kind][0]:.0%})")
            check(c[kind]["fp15"] <= MAX_FP[kind] * n, f"{name}: {kind} false positives {c[kind]['fp15']} (max {MAX_FP[kind] * n:.0f})")
        if HAVE_OCR:
            rr = c["rooms"]["m15"] / c["rooms"]["ref"]
            check(rr >= f["rooms15"], f"{name}: rooms (bounding boxes) matched {c['rooms']['m15']}/{c['rooms']['ref']} within 15 cm "
                                      f"(floor {f['rooms15']:.0%})")
            check(rep["scale"]["source"] in ("room sizes", "dimension line", "room size") and abs(c["scale_error"]) <= 0.02,
                  f"{name}: scale {rep['scale']['px_per_m']} px/m from {rep['scale']['source']}, "
                  f"{c['scale_error'] * 100:+.2f}% vs the hand trace (max 2%)")
        rows.append((name, c, rep, dt))

    if HAVE_OCR:
        names = {r["name"] for r in docs["full"]["rooms"]}
        want = {"Bedroom", "Master Bedroom", "Kitchen / Dining", "Living Room", "Toilet", "Common Toilet", "Pooja"}
        check(len(want & names) >= 6, f"full: room names read from the plan {sorted(want & names)} (>= 6 of {len(want)})")
        types = {r["type"] for r in docs["full"]["rooms"]}
        check({"bedroom", "kitchen", "toilet", "living"} <= types, f"full: room types {sorted(types)}")
        # the full-size draft goes through the SaaS build route as is
        out = tmp / "plan_full.json"
        p = subprocess.run([sys.executable, str(ROOT / "tools/build_plan.py"), "--src", str(tmp / "full.json"), "--out", str(out),
                            "--no-overlay"], capture_output=True, text=True)
        check(p.returncode == 0 and out.exists(), "full: build_plan.py --src draft (generic route) builds"
              + ("" if p.returncode == 0 else f": {(p.stderr or p.stdout).strip().splitlines()[-1:]}"))

    # basement: another plan of the family (no hand trace for the generic route): must not crash, must be valid
    doc, rep, _ = A.trace(str(ROOT / "plan/basement-plan.png"))
    check(not P.validate(doc) and inside_image(doc, 1592, 1264), f"basement: valid, inside the image ({rep['counts']})")
    rows.append(("basement", None, rep, rep["seconds"]))

    # refusals: not an image, a blank page
    (tmp / "bad.png").write_bytes(b"not an image")
    cv2.imwrite(str(tmp / "blank.png"), np.full((400, 600, 3), 255, np.uint8))
    for f, want_rc in (("bad.png", 2), ("blank.png", 0)):
        p = subprocess.run([sys.executable, str(ROOT / "tools/auto_trace.py"), str(tmp / f), "--out", str(tmp / (f + ".json"))],
                           capture_output=True, text=True)
        ok = p.returncode == want_rc and "Traceback" not in p.stderr
        if ok and want_rc == 0:
            d = json.loads((tmp / (f + ".json")).read_text())
            ok = not P.validate(d) and not d["walls"]
        check(ok, f"{f}: exit {p.returncode} (want {want_rc}), no traceback" + (", empty valid draft" if want_rc == 0 else ""))

    if "--table" in argv:
        print("\nimage     | walls 5cm/15cm/FP | doors 5/15/FP | windows 5/15/FP | rooms 15/FP | scale (source, error) | s")
        for name, c, rep, dt in rows:
            if c is None:
                print(f"{name:9s} | {rep['counts']} | scale {rep['scale']['px_per_m']} ({rep['scale']['source']}) | {dt:.1f}")
                continue
            cell = lambda k: f"{c[k]['m5']}/{c[k]['m15']}/{c[k]['fp15']} of {c[k]['ref']}"
            print(f"{name:9s} | {cell('walls')} | {cell('doors')} | {cell('windows')} | {c['rooms']['m15']}/{c['rooms']['fp15']} of "
                  f"{c['rooms']['ref']} | {rep['scale']['source']} {c['scale_error'] * 100:+.2f}% | {dt:.1f}")
    print(f"\ntest_auto_trace: {'FAIL ' + str(len(fails)) if fails else 'all passed'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
