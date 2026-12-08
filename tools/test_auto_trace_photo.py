"""Phone-photo check of tools/auto_trace.py + tools/plan_photo.py: synthetic photos of the two committed plans, measured.
usage: test_auto_trace_photo.py [--all] [--table] [--md docs/auto-trace-photos.md] [--keep DIR] [--only NAME,...]

Each variant is made here, deterministically (fixed seeds), from plan/floor-plan.png or plan/basement-plan.png: the plan is
printed on a page with margins, the page is put on a table and photographed with a pinhole camera (principal point at the
centre, focal length 0.8 x the long side, i.e. a phone lens a bit longer than the 0.75 the tracer assumes), then light,
shadow, colour cast, blur, noise, JPEG and resolution are applied. The ground-truth homography plan -> photo is known, so
the draft (in the tracer's working frame) is mapped back to plan pixels through the tracer's own photo -> working
homography (report["photo"]["H"]) and the truth, and measured with auto_trace.compare():
  - against the clean-scan auto-trace of the same plan ("recovery": share of what the tracer finds on the clean scan that it
    still finds on the photo, matched within 15 cm), and
  - for the ground floor also against the hand trace data/plan_src.json (as tools/test_auto_trace.py does).
Checks (CI runs the default set, --all adds the slower extra variants):
  - every draft validates and lies inside its working image; no crash on any variant;
  - per-variant floors on wall recovery (set a little under what was measured when this was written, so a regression
    fails while small numeric drift does not), scale within 3 % where the variant expects OCR scale;
  - honesty of the confidence score: a draft that recovers under 40 % of the clean-scan walls is never reported with
    needs_manual false, and the clean scan itself is not flagged;
  - the scan path is untouched: the clean images report no "photo" section.
--table / --md print or write the measured table (docs/auto-trace-photos.md is generated from it)."""
import json
import math
import pathlib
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

PHOTO_W, PHOTO_H = 2400, 1800          # a downsized 12 MP phone photo
F_CAM = 0.8                             # true focal length / long side of the synthetic camera


# ------------------------------------------------------------------------------------------------ synthesis
def load_plan(name):
    im = cv2.imread(str(ROOT / "plan" / name), cv2.IMREAD_UNCHANGED)
    if im.shape[2] == 4:
        a = im[..., 3:4] / 255.0
        im = (im[..., :3] * a + 255 * (1 - a)).astype(np.uint8)
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB)


def make_page(plan, rng, margin=0.08):
    """The plan printed on slightly off-white paper with margins; returns (page, (mx, my))."""
    h, w = plan.shape[:2]
    mx, my = int(margin * w), int(margin * h)
    page = np.full((h + 2 * my, w + 2 * mx, 3), (248, 247, 243), np.float32)
    page += rng.normal(0, 1.5, page.shape[:2])[..., None]
    page[my:my + h, mx:mx + w] = np.minimum(page[my:my + h, mx:mx + w], plan.astype(np.float32) * 0.97)
    return np.clip(page, 0, 255).astype(np.uint8), (mx, my)


def table(rng, kind="wood"):
    H, W = PHOTO_H, PHOTO_W
    if kind == "dark":
        base = np.full((H, W, 3), (58, 60, 66), np.float32) + rng.normal(0, 5, (H, W))[..., None]
    else:
        y = np.arange(H)[:, None]
        x = np.arange(W)[None, :]
        n = cv2.resize(rng.normal(0, 1, (H // 40, W // 40)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
        g = np.sin(y / 9.0 + 3 * n + 0.002 * x) * 0.5 + 0.5
        base = np.stack([150 + 40 * g, 100 + 28 * g, 60 + 15 * g], -1) + rng.normal(0, 4, (H, W))[..., None]
    return np.clip(base, 0, 255).astype(np.float32)


def camera(page_shape, pitch=0.0, yaw=0.0, roll=0.0, fill=0.86, shift=(0.0, 0.0)):
    """Homography page pixels -> photo pixels for a pinhole camera (focal F_CAM x long side, principal point at the centre)
    looking at the page tilted by pitch (about x), yaw (about y) and turned by roll (degrees)."""
    hp, wp = page_shape[:2]
    f = F_CAM * max(PHOTO_W, PHOTO_H)
    K = np.array([[f, 0, PHOTO_W / 2], [0, f, PHOTO_H / 2], [0, 0, 1.0]])
    p, y_, r = (math.radians(v) for v in (pitch, yaw, roll))
    Rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    Ry = np.array([[math.cos(y_), 0, math.sin(y_)], [0, 1, 0], [-math.sin(y_), 0, math.cos(y_)]])
    Rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    R = Rx @ Ry @ Rz
    corners = np.array([[0, 0], [wp, 0], [wp, hp], [0, hp]], float)

    def H_for(Z, sx, sy):
        t = R @ np.array([-wp / 2, -hp / 2, 0]) + np.array([sx, sy, Z])
        return K @ np.c_[R[:, 0], R[:, 1], t]
    Z = f * max(wp / PHOTO_W, hp / PHOTO_H) / fill
    for _ in range(6):                     # fit the page to `fill` of the frame, centred plus the shift
        Hm = H_for(Z, 0, 0)
        q = cv2.perspectiveTransform(corners.reshape(-1, 1, 2), Hm).reshape(-1, 2)
        ext = q.max(0) - q.min(0)
        Z *= max(ext[0] / PHOTO_W, ext[1] / PHOTO_H) / fill
    Hm = H_for(Z, shift[0] * Z / f * PHOTO_W, shift[1] * Z / f * PHOTO_H)
    return Hm


def photograph(plan, seed=0, pitch=0, yaw=0, roll=0, fill=0.86, shift=(0, 0), tab="wood", gradient=0.0, shadow=0.0,
               warm=False, grey=False, blur=0.0, noise=0.0, jpeg=92, long_side=None):
    """(photo RGB uint8, H plan px -> photo px)."""
    rng = np.random.default_rng(seed)
    src = cv2.cvtColor(cv2.cvtColor(plan, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB) if grey else plan
    page, (mx, my) = make_page(src, rng)
    Hm = camera(page.shape, pitch, yaw, roll, fill, shift)
    img = table(rng, tab)
    warped = cv2.warpPerspective(page, Hm, (PHOTO_W, PHOTO_H), flags=cv2.INTER_LINEAR)
    m = cv2.warpPerspective(np.full(page.shape[:2], 255, np.uint8), Hm, (PHOTO_W, PHOTO_H)).astype(np.float32) / 255
    m = cv2.GaussianBlur(m, (0, 0), 0.7)[..., None]
    img = img * (1 - m) + warped.astype(np.float32) * m
    yy, xx = np.mgrid[0:PHOTO_H, 0:PHOTO_W].astype(np.float32)
    light = np.ones((PHOTO_H, PHOTO_W), np.float32)
    if gradient:                           # a window on one side: brightness falls off across the frame
        t = (0.8 * xx / PHOTO_W + 0.6 * yy / PHOTO_H) / 1.4
        light *= 1 - gradient * t
    if shadow:                             # the phone/hand: a dark blob with a soft edge over one corner of the page
        sh = np.zeros((PHOTO_H, PHOTO_W), np.float32)
        poly = np.array([[0.55, 0.62], [1.0, 0.45], [1.0, 1.0], [0.62, 1.0]]) * [PHOTO_W, PHOTO_H]
        cv2.fillPoly(sh, [poly.astype(np.int32)], 1.0)
        sh = cv2.GaussianBlur(sh, (0, 0), 18)
        light *= 1 - shadow * sh
    img = img * light[..., None]
    if warm:                               # tungsten / evening light: strong warm cast, a bit darker
        img = img * np.array([1.0, 0.86, 0.66], np.float32) * 0.92
    if blur:
        img = cv2.GaussianBlur(img, (0, 0), blur)
    if noise:
        img = img + rng.normal(0, noise, img.shape[:2])[..., None] + rng.normal(0, noise / 2, img.shape)
    img = np.clip(img, 0, 255).astype(np.uint8)
    T_off = np.array([[1, 0, mx], [0, 1, my], [0, 0, 1.0]])
    Htot = Hm @ T_off
    if long_side:
        s = long_side / max(PHOTO_W, PHOTO_H)
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        Htot = np.diag([s, s, 1.0]) @ Htot
    ok, enc = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, jpeg])
    img = cv2.cvtColor(cv2.imdecode(enc, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    return img, Htot, enc.tobytes()


# name: (plan, kwargs, in CI, what it shows, wall-recovery floor vs clean scan or None for a documented failure)
GOOD = dict(tab="wood")
VARIANTS = {
    "flat":           ("floor-plan.png", dict(), True, "page flat on a wooden table, even light"),
    "tilt15":         ("floor-plan.png", dict(pitch=15, yaw=4), True, "camera tilted 15 deg"),
    "tilt25":         ("floor-plan.png", dict(pitch=25), True, "tilted 25 deg (pure pitch)"),
    "tilt25_oblique": ("floor-plan.png", dict(pitch=18, yaw=17), True, "tilted 18 + 17 deg (about 25 deg oblique)"),
    "rot8":           ("floor-plan.png", dict(roll=8, pitch=5), True, "page turned 8 deg"),
    "rot90":          ("floor-plan.png", dict(roll=90, pitch=8), True, "phone held sideways (90 deg)"),
    "rot180":         ("floor-plan.png", dict(roll=180, pitch=8), True, "page upside down (180 deg)"),
    "gradient":       ("floor-plan.png", dict(pitch=8, gradient=0.55), True, "light falling off to 45 % across the page"),
    "shadow":         ("floor-plan.png", dict(pitch=8, shadow=0.5), True, "soft hand/phone shadow (50 % darker) on a corner"),
    "warm":           ("floor-plan.png", dict(pitch=8, warm=True), True, "warm (tungsten) colour cast"),
    "grey":           ("floor-plan.png", dict(pitch=8, grey=True), True, "black-and-white photocopy (no colour cues)"),
    "blur":           ("floor-plan.png", dict(pitch=8, blur=1.6), True, "out of focus / shake (Gaussian 1.6 px)"),
    "noise_jpeg":     ("floor-plan.png", dict(pitch=8, noise=6, jpeg=55), True, "sensor noise + JPEG quality 55"),
    "low1600":        ("floor-plan.png", dict(pitch=8, long_side=1600), True, "photo 1600 px long"),
    "low1000":        ("floor-plan.png", dict(pitch=8, long_side=1000), False, "photo 1000 px long"),
    "low800":         ("floor-plan.png", dict(pitch=8, long_side=800), False, "photo 800 px long"),
    "typical":        ("floor-plan.png", dict(pitch=12, yaw=6, roll=3, gradient=0.35, warm=True, blur=0.9, noise=4, jpeg=75),
                       True, "typical phone photo: 13 deg tilt, 3 deg turn, uneven warm light, slight blur, JPEG 75"),
    "hard":           ("floor-plan.png", dict(pitch=22, yaw=10, gradient=0.45, shadow=0.45, blur=1.3, noise=6, jpeg=60,
                                              long_side=1400), False, "hard: 24 deg, shadow, gradient, blur, noise, 1400 px"),
    "dark_table":     ("floor-plan.png", dict(pitch=10, tab="dark"), False, "page on a dark desk"),
    "cutoff_page":    ("floor-plan.png", dict(pitch=10, fill=1.08, shift=(0.06, 0.0)), False,
                       "page edge cut off by the frame (the drawing itself still in frame)"),
    "cutoff_plan":    ("floor-plan.png", dict(pitch=10, fill=1.35, shift=(0.14, 0.0)), False,
                       "a fifth of the drawing outside the frame"),
    "b_flat":         ("basement-plan.png", dict(pitch=6), True, "basement, nearly flat"),
    "b_typical":      ("basement-plan.png", dict(pitch=12, yaw=6, roll=3, gradient=0.35, warm=True, blur=0.9, noise=4, jpeg=75),
                       True, "basement, typical phone photo"),
    "b_rot90":        ("basement-plan.png", dict(roll=-90, pitch=10), False, "basement, sideways (-90 deg)"),
}
# minimum wall recovery (photo walls matched within 15 cm / clean-scan walls) and whether the scale must come from OCR
FLOORS = {"flat": 0.6, "tilt15": 0.6, "tilt25": 0.5, "tilt25_oblique": 0.55, "rot8": 0.6, "rot90": 0.7, "rot180": 0.65,
          "gradient": 0.8, "shadow": 0.75, "warm": 0.6, "grey": 0.55, "blur": 0.45, "noise_jpeg": 0.45, "low1600": 0.6,
          "typical": 0.38, "b_flat": 0.65, "b_typical": 0.65}
OCR_SCALE = {"flat", "tilt15", "tilt25", "tilt25_oblique", "rot8", "rot90", "rot180", "gradient", "shadow", "warm", "grey",
             "noise_jpeg", "low1600"}
# drafts that must come back flagged (needs_manual): measured failures, kept as regression checks of the flag
MUST_FLAG = {"typical", "hard", "b_typical"}


# ------------------------------------------------------------------------------------------------ measuring
def map_doc(doc, M):
    """The draft with every rect mapped through M (3x3, draft pixels -> plan pixels; bounding box of the mapped corners)
    and px_per_m in plan pixels (local scale of M at the drawing's centre)."""
    def R(r):
        c = np.array([[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]], float).reshape(-1, 1, 2)
        q = cv2.perspectiveTransform(c, M).reshape(-1, 2)
        return [float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())]
    out = json.loads(json.dumps(doc))
    for k in ("walls", "doors", "windows", "headers"):
        for x in out[k]:
            x["rect"] = R(x["rect"])
    for r in out["rooms"]:
        r["rects"] = [R(q) for q in r["rects"]]
    ws = [w["rect"] for w in doc["walls"]] or [[0, 0, 10, 10]]
    cx = (min(r[0] for r in ws) + max(r[2] for r in ws)) / 2
    cy = (min(r[1] for r in ws) + max(r[3] for r in ws)) / 2
    p = cv2.perspectiveTransform(np.array([[[cx, cy]], [[cx + 1, cy]], [[cx, cy + 1]]], float), M).reshape(3, 2)
    J = np.c_[p[1] - p[0], p[2] - p[0]]
    out["px_per_m"] = doc["px_per_m"] * math.sqrt(abs(np.linalg.det(J)))
    return out


def inside(doc, W, H):
    rects = [x["rect"] for k in ("walls", "headers", "windows", "doors") for x in doc[k]]
    rects += [q for r in doc["rooms"] for q in r["rects"]]
    return all(0 <= q[0] <= q[2] <= W and 0 <= q[1] <= q[3] <= H for q in rects)


def rate(c, kind):
    return c[kind]["m15"] / c[kind]["ref"] if c[kind]["ref"] else float("nan")


def run(names, tmp, log=print):
    ref_hand = json.loads((ROOT / "data/plan_src.json").read_text())
    clean = {}
    for plan in ("floor-plan.png", "basement-plan.png"):
        doc, rep, _ = A.trace(str(ROOT / "plan" / plan))
        clean[plan] = (doc, rep)
    rows = []
    for name in names:
        plan, kw, _, what = VARIANTS[name]
        img, Htrue, jpg = photograph(load_plan(plan), seed=sum(map(ord, name)), **kw)
        path = tmp / f"{name}.jpg"
        path.write_bytes(jpg)
        t0 = time.time()
        err = None
        try:
            doc, rep, dbg = A.trace(str(path))
        except Exception as e:            # a crash is a failure of the test, recorded and reported
            err = f"{type(e).__name__}: {e}"
            doc = rep = dbg = None
        dt = time.time() - t0
        row = {"name": name, "plan": plan, "what": what, "seconds": round(dt, 1), "error": err}
        if doc is not None:
            Hw = np.array(rep["photo"]["H"]) if "photo" in rep else np.eye(3)
            M = np.linalg.inv(Htrue) @ np.linalg.inv(Hw)
            mapped = map_doc(doc, M)
            cdoc = clean[plan][0]
            row.update(valid=not P.validate(doc), inside=inside(doc, dbg["rgb"].shape[1], dbg["rgb"].shape[0]),
                       counts=rep["counts"], scale=rep["scale"], confidence=rep.get("confidence"),
                       photo=rep.get("photo", {}), vs_clean=A.compare(mapped, cdoc, 1.0))
            if plan == "floor-plan.png":
                row["vs_hand"] = A.compare(mapped, ref_hand, 1.0)
            cv2.imwrite(str(tmp / f"{name}.work.png"), cv2.cvtColor(dbg["rgb"], cv2.COLOR_RGB2BGR))
            A.overlay(dbg["rgb"], doc, tmp / f"{name}.overlay.png")
        rows.append(row)
        log(summary(row))
    return rows, clean


def summary(r):
    if r["error"]:
        return f"{r['name']:15s} CRASH {r['error']}"
    c = r["vs_clean"]
    conf = r["confidence"] or {}
    h = r.get("vs_hand")
    hs = f" | hand walls {h['walls']['m15']}/{h['walls']['ref']} doors {h['doors']['m15']}/{h['doors']['ref']} " \
         f"win {h['windows']['m15']}/{h['windows']['ref']} rooms {h['rooms']['m15']}/{h['rooms']['ref']} " \
         f"scale {h['scale_error'] * 100:+.1f}%" if h else ""
    return (f"{r['name']:15s} walls {rate(c, 'walls'):4.0%} rooms {rate(c, 'rooms'):4.0%} doors {rate(c, 'doors'):4.0%} "
            f"win {rate(c, 'windows'):4.0%} | scale {r['scale']['source']} {c['scale_error'] * 100:+.1f}% | "
            f"conf {conf.get('score')} manual={conf.get('needs_manual')} | {r['seconds']} s{hs}")


def md_table(rows, clean):
    out = ["| variant | what | walls | rooms | doors | windows | scale (source, error vs clean) | confidence | needs_manual | s |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["error"]:
            out.append(f"| {r['name']} | {r['what']} | crash: {r['error'][:60]} | | | | | | | |")
            continue
        c = r["vs_clean"]
        cell = lambda k: f"{c[k]['m15']}/{c[k]['ref']} ({rate(c, k):.0%})"
        conf = r["confidence"] or {}
        out.append(f"| {r['name']} | {r['what']} | {cell('walls')} | {cell('rooms')} | {cell('doors')} | {cell('windows')} | "
                   f"{r['scale']['source']}, {c['scale_error'] * 100:+.1f} % | {conf.get('score')} | "
                   f"{'yes' if conf.get('needs_manual') else 'no'} | {r['seconds']} |")
    hand = ["| variant | walls 5 cm / 15 cm / FP | doors | windows | rooms 15 cm | scale error |", "|---|---|---|---|---|---|"]
    for r in rows:
        h = r.get("vs_hand")
        if not h:
            continue
        cell = lambda k: f"{h[k]['m5']}/{h[k]['m15']}/{h[k]['fp15']} of {h[k]['ref']}"
        hand.append(f"| {r['name']} | {cell('walls')} | {cell('doors')} | {cell('windows')} | {h['rooms']['m15']} of "
                    f"{h['rooms']['ref']} | {h['scale_error'] * 100:+.1f} % |")
    return "\n".join(out), "\n".join(hand)


def main(argv):
    if not HAVE_OCR:
        print("OCR (rapidocr-onnxruntime) not installed: the photo checks need it (orientation, scale); skipped")
        return 0
    tmp = pathlib.Path(argv[argv.index("--keep") + 1]) if "--keep" in argv else pathlib.Path(tempfile.mkdtemp())
    tmp.mkdir(parents=True, exist_ok=True)
    names = [n for n, v in VARIANTS.items() if v[2] or "--all" in argv]
    if "--only" in argv:
        names = argv[argv.index("--only") + 1].split(",")
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)
    rows, clean = run(names, tmp)
    for plan, (doc, rep) in clean.items():
        check("photo" not in rep, f"clean {plan}: scan path (no photo preprocessing)")
        conf = rep.get("confidence", {})
        if plan == "floor-plan.png":
            check(conf.get("needs_manual") is False, f"clean {plan}: confidence {conf.get('score')} not flagged for manual")
    for r in rows:
        n = r["name"]
        if r["error"]:
            check(False, f"{n}: crashed: {r['error']}")
            continue
        check(r["valid"] and r["inside"], f"{n}: valid draft inside the working image ({r['counts']})")
        wr = rate(r["vs_clean"], "walls")
        if n in FLOORS:
            check(wr >= FLOORS[n], f"{n}: wall recovery {wr:.0%} (floor {FLOORS[n]:.0%})")
        if n in OCR_SCALE:
            se = r["vs_clean"]["scale_error"]
            check(r["scale"]["source"] in ("room sizes", "dimension line") and abs(se) <= 0.03,
                  f"{n}: scale from {r['scale']['source']}, {se * 100:+.1f}% vs the clean scan (max 3%)")
        conf = r["confidence"] or {}
        check("score" in conf and 0 <= conf["score"] <= 1 and isinstance(conf.get("reasons"), list),
              f"{n}: confidence {conf.get('score')} with reasons")
        if wr < 0.4:
            check(conf.get("needs_manual") is True, f"{n}: recovers {wr:.0%} of the walls -> needs_manual must be set")
        if n in MUST_FLAG:
            check(conf.get("needs_manual") is True, f"{n}: known weak draft (scale {r['scale']['source']}) -> needs_manual set")
    # one known length rescues the scale of a photo whose written sizes could not be used (the editor's Scale tool, or
    # known_dim from the web UI): the hand trace's longest wall, its two ends marked on the photo
    if "typical" in names:
        ref = json.loads((ROOT / "data/plan_src.json").read_text())
        w = max(ref["walls"], key=lambda x: max(x["rect"][2] - x["rect"][0], x["rect"][3] - x["rect"][1]))
        r = w["rect"]
        horiz = r[2] - r[0] >= r[3] - r[1]
        a, b = ([r[0], (r[1] + r[3]) / 2], [r[2], (r[1] + r[3]) / 2]) if horiz else ([(r[0] + r[2]) / 2, r[1]], [(r[0] + r[2]) / 2, r[3]])
        metres = (r[2] - r[0] if horiz else r[3] - r[1]) / ref["px_per_m"]
        plan, kw, _, _ = VARIANTS["typical"]
        _, Htrue, _ = photograph(load_plan(plan), seed=sum(map(ord, "typical")), **kw)
        pa, pb = cv2.perspectiveTransform(np.array([[a], [b]], float), Htrue).reshape(2, 2)
        doc, rep, _ = A.trace(str(tmp / "typical.jpg"), known_dim={"a": pa.tolist(), "b": pb.tolist(), "m": metres})
        mapped = map_doc(doc, np.linalg.inv(Htrue) @ np.linalg.inv(np.array(rep["photo"]["H"])))
        se = mapped["px_per_m"] / ref["px_per_m"] - 1
        check(rep["scale"]["source"] == "given" and abs(se) <= 0.02,
              f"typical + known_dim ({metres:.2f} m marked on the photo): scale {se * 100:+.1f}% vs the hand trace (max 2%), "
              f"confidence {rep['confidence']['score']}")
    if "--table" in argv or "--md" in argv:
        t1, t2 = md_table(rows, clean)
        print("\n" + t1 + "\n\n" + t2)
        if "--md" in argv:
            pathlib.Path(argv[argv.index("--md") + 1]).write_text(t1 + "\n\n" + t2 + "\n")
    (tmp / "rows.json").write_text(json.dumps(rows, indent=1, default=str))
    print(f"\ntest_auto_trace_photo ({len(rows)} variants, files in {tmp}): {'FAIL ' + str(len(fails)) if fails else 'all passed'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
