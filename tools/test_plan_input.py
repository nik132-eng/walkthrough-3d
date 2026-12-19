#!/usr/bin/env python3
"""PDF and DXF plans through tools/plan_input.py and tools/auto_trace.py, on synthetic files only (no client drawing).

  DXF  gen_layouts houses written as an architect's CAD file would be: wall outlines (one closed polyline per wall mass,
       layer A-WALL), each door a block (leaf + quarter swing arc) inserted on layer A-DOOR, windows as a frame and two
       glazing lines on A-GLAZ, room names as TEXT, dimensions and furniture on their own layers, units mm ($INSUNITS 4).
       Checks: the scale is exact (no estimate), walls / doors / windows / rooms are found close to the source.
  PDF  plan/floor-plan.png (the repo's own house) saved as a one-page PDF: traces like the PNG.
  Bad  an empty DXF, a DXF with no units (guessed, with a warning), a broken PDF: clear errors or warnings, no crash.

    .venv/bin/python tools/test_plan_input.py
"""
import json
import math
import pathlib
import subprocess
import sys
import tempfile
import time

import cv2
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gen_layouts  # noqa: E402
import plan_input  # noqa: E402

FAILS = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        FAILS.append(msg)


def wall_outlines(doc, scale):
    """Closed outlines (mm, y up) of the union of the doc's wall rects: what a CAD wall drawing is."""
    ppm = doc["px_per_m"]
    xs = [v for w in doc["walls"] for v in (w["rect"][0], w["rect"][2])]
    ys = [v for w in doc["walls"] for v in (w["rect"][1], w["rect"][3])]
    x0, y0 = min(xs) - 20, min(ys) - 20
    W, H = int((max(xs) - x0 + 20) * scale), int((max(ys) - y0 + 20) * scale)
    m = np.zeros((H, W), np.uint8)
    for w in doc["walls"]:
        r = w["rect"]
        cv2.rectangle(m, (int(round((r[0] - x0) * scale)), int(round((r[1] - y0) * scale))),
                      (int(round((r[2] - x0) * scale)) - 1, int(round((r[3] - y0) * scale)) - 1), 255, -1)
    cs, _ = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in cs:
        c = c[:, 0, :].astype(float)
        out.append([((x / scale + x0) / ppm * 1000, -(y / scale + y0) / ppm * 1000) for x, y in c])
    return out


def to_mm(doc, x, y):
    return (x / doc["px_per_m"] * 1000, -y / doc["px_per_m"] * 1000)


def write_dxf(doc, path, units=4, extras=True):
    import ezdxf
    d = ezdxf.new("R2010")
    d.header["$INSUNITS"] = units
    for name, col in (("A-WALL", 7), ("A-DOOR", 30), ("A-GLAZ", 5), ("A-ANNO-TEXT", 7), ("A-ANNO-DIMS", 8), ("A-FURN", 8)):
        d.layers.add(name, color=col)
    msp = d.modelspace()
    for poly in wall_outlines(doc, 4):
        msp.add_lwpolyline(poly, close=True, dxfattribs={"layer": "A-WALL"})
    blk = d.blocks.new("DOOR_1000")                     # a 1 m leaf, hinge at the origin, opening along +x, swing to +y
    blk.add_line((0, 0), (0, 1000), dxfattribs={"layer": "0"})
    blk.add_arc((0, 0), 1000, 0, 90, dxfattribs={"layer": "0"})
    for dr in doc["doors"]:
        hx, hy = to_mm(doc, *dr["hinge"])
        ex, ey = to_mm(doc, *dr["leaf_end"])
        L = math.hypot(ex - hx, ey - hy)
        r = dr["rect"]
        cx, cy = to_mm(doc, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        # the leaf lies along +y of the block; the closed position runs along the gap, from the hinge across the opening
        open_ang = math.degrees(math.atan2(ey - hy, ex - hx))
        horiz = (r[2] - r[0]) > (r[3] - r[1])
        gap = (cx - hx, 0) if horiz else (0, cy - hy)
        closed_ang = math.degrees(math.atan2(gap[1], gap[0]))
        # mirror when the swing runs clockwise from the gap to the open leaf
        cross = math.cos(math.radians(closed_ang)) * math.sin(math.radians(open_ang)) - math.sin(math.radians(closed_ang)) * math.cos(math.radians(open_ang))
        if cross > 0:
            msp.add_blockref("DOOR_1000", (hx, hy), dxfattribs={"layer": "A-DOOR", "xscale": L / 1000, "yscale": L / 1000, "rotation": closed_ang})
        else:
            msp.add_blockref("DOOR_1000", (hx, hy), dxfattribs={"layer": "A-DOOR", "xscale": L / 1000, "yscale": -L / 1000, "rotation": closed_ang})
    for wn in doc["windows"]:
        r = wn["rect"]
        a, b = to_mm(doc, r[0], r[1]), to_mm(doc, r[2], r[3])
        msp.add_lwpolyline([a, (b[0], a[1]), b, (a[0], b[1])], close=True, dxfattribs={"layer": "A-GLAZ"})
        if (r[2] - r[0]) > (r[3] - r[1]):
            for f in (0.4, 0.6):
                y = a[1] + (b[1] - a[1]) * f
                msp.add_line((a[0], y), (b[0], y), dxfattribs={"layer": "A-GLAZ"})
        else:
            for f in (0.4, 0.6):
                x = a[0] + (b[0] - a[0]) * f
                msp.add_line((x, a[1]), (x, b[1]), dxfattribs={"layer": "A-GLAZ"})
    for rm in doc["rooms"]:
        x, y = to_mm(doc, *rm["label"])
        msp.add_text(rm["name"].upper(), height=180, dxfattribs={"layer": "A-ANNO-TEXT", "insert": (x - 500, y)})
        if extras:                                      # a bed-sized furniture outline in rooms that would have one
            q = rm["rects"][0]
            w_, h_ = q[2] - q[0], q[3] - q[1]
            if "bed" in rm["name"].lower() and w_ > 250 and h_ > 250:
                fx, fy = to_mm(doc, q[0] + w_ * 0.3, q[1] + h_ * 0.3)
                msp.add_lwpolyline([(fx, fy), (fx + 1500, fy), (fx + 1500, fy - 1900), (fx, fy - 1900)], close=True, dxfattribs={"layer": "A-FURN"})
    if extras:                                          # an overall dimension along the top
        xs = [v for w in doc["walls"] for v in (w["rect"][0], w["rect"][2])]
        y0 = min(v for w in doc["walls"] for v in (w["rect"][1],))
        a, b = to_mm(doc, min(xs), y0), to_mm(doc, max(xs), y0)
        dim = msp.add_linear_dim(base=(a[0], a[1] + 900), p1=a, p2=b, dimstyle="EZDXF", dxfattribs={"layer": "A-ANNO-DIMS"})
        dim.render()
    d.saveas(path)


def trace(path, tmp):
    out, rep = tmp / (path.stem + ".trace.json"), tmp / (path.stem + ".report.json")
    t = time.time()
    p = subprocess.run([sys.executable, str(ROOT / "tools/auto_trace.py"), str(path), "--out", str(out), "--report", str(rep)],
                       capture_output=True, text=True, timeout=600)
    return p, (json.loads(out.read_text()) if p.returncode == 0 else None), (json.loads(rep.read_text()) if p.returncode == 0 else None), time.time() - t


def match(a_items, b_items, tol_px, key=lambda o: o["rect"]):
    """Share of b's items with an item of a whose rect centre lies within tol_px and whose long side is within 30 %."""
    used, hit = set(), 0
    for b in b_items:
        rb = key(b)
        cb = ((rb[0] + rb[2]) / 2, (rb[1] + rb[3]) / 2)
        best = None
        for i, a in enumerate(a_items):
            if i in used:
                continue
            ra = key(a)
            ca = ((ra[0] + ra[2]) / 2, (ra[1] + ra[3]) / 2)
            d = math.dist(ca, cb)
            la, lb = max(ra[2] - ra[0], ra[3] - ra[1]), max(rb[2] - rb[0], rb[3] - rb[1])
            if d < tol_px and abs(la - lb) <= 0.3 * lb + tol_px and (best is None or d < best[0]):
                best = (d, i)
        if best:
            used.add(best[1])
            hit += 1
    return hit / max(1, len(b_items))


def wall_area(doc, scale, shape, off=(0.0, 0.0)):
    m = np.zeros(shape, np.uint8)
    for w in doc["walls"]:
        r = [(w["rect"][0] - off[0]) * scale, (w["rect"][1] - off[1]) * scale, (w["rect"][2] - off[0]) * scale, (w["rect"][3] - off[1]) * scale]
        cv2.rectangle(m, (int(r[0]), int(r[1])), (int(r[2]), int(r[3])), 1, -1)
    return m.astype(bool)


def dxf_case(seed, kind, tmp):
    src, _ = gen_layouts.make(seed, kind)
    path = tmp / f"gen_{seed}_{kind}.dxf"
    write_dxf(src, path)
    rgb, info = plan_input.load(path)
    name = f"dxf seed {seed} {kind}"
    check(info["kind"] == "dxf" and info["units"] == "$INSUNITS=4", f"{name}: read as DXF in mm ({info['units']})")
    p, doc, rep, dt = trace(path, tmp)
    check(p.returncode == 0, f"{name}: auto-trace runs ({dt:.1f} s) {p.stderr.strip()[-200:]}")
    if p.returncode:
        return
    check(abs(doc["px_per_m"] - info["px_per_m"]) < 1e-6 and rep.get("scale", {}).get("source") == "dxf",
          f"{name}: scale taken from the DXF ({doc['px_per_m']} px/m, source {rep.get('scale', {}).get('source')})")
    # map the source doc into the drawn image: source px -> m -> drawn px (origin at info.origin_m, y down)
    k = info["px_per_m"] / src["px_per_m"]
    ox, oy = info["origin_m"][0], -info["origin_m"][1]                 # source y down == -(DXF y); origin top-left
    def moved(items):
        out = []
        for o in items:
            r = o["rect"]
            out.append(dict(o, rect=[r[0] * k - ox * info["px_per_m"], r[1] * k - oy * info["px_per_m"],
                                     r[2] * k - ox * info["px_per_m"], r[3] * k - oy * info["px_per_m"]]))
        return out
    ref = {"walls": moved(src["walls"]), "doors": moved(src["doors"]), "windows": moved(src["windows"])}
    tol = 0.25 * info["px_per_m"]
    H, W = rgb.shape[:2]
    a = wall_area({"walls": ref["walls"]}, 1, (H, W))
    b = wall_area(doc, 1, (H, W))
    rec, prec = (a & b).sum() / max(1, a.sum()), (a & b).sum() / max(1, b.sum())
    dr, wr = match(doc["doors"], ref["doors"], tol), match(doc["windows"], ref["windows"], tol)
    names = {r["name"].lower() for r in doc.get("rooms", [])}
    rr = sum(1 for r in src["rooms"] if r["name"].lower() in names) / max(1, len(src["rooms"]))
    print(f"     walls {len(doc['walls'])} (area recall {rec:.2f}, precision {prec:.2f}); doors {len(doc['doors'])}/{len(src['doors'])} "
          f"matched {dr:.2f}; windows {len(doc['windows'])}/{len(src['windows'])} matched {wr:.2f}; rooms named {rr:.2f}")
    check(rec >= 0.85 and prec >= 0.75, f"{name}: wall area recall {rec:.2f} >= 0.85, precision {prec:.2f} >= 0.75")
    check(dr >= 0.6, f"{name}: doors found {dr:.2f} >= 0.6")
    check(wr >= 0.6, f"{name}: windows found {wr:.2f} >= 0.6")
    check(rr >= 0.6, f"{name}: room names read {rr:.2f} >= 0.6")


def main():
    t0 = time.time()
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        for seed, kind in ((3, "rect"), (11, "L")):
            dxf_case(seed, kind, tmp)

        # PDF of the repo's own plan, as a lossless page (a CAD export) and as a JPEG page (a scan saved as PDF):
        # measured against the hand trace with test_auto_trace's floors for the clean and the blurred image
        import auto_trace
        import test_auto_trace as TA
        from PIL import Image
        png = ROOT / "plan/floor-plan.png"
        ref = json.loads((ROOT / "data/plan_src.json").read_text())
        im = Image.open(png).convert("RGB")
        for name, img, floors in (("pdf lossless", im.quantize(256, method=Image.Quantize.MEDIANCUT), TA.FLOORS["full"]),
                                  ("pdf jpeg", im, TA.FLOORS["blur"])):
            pdf = tmp / (name.replace(" ", "_") + ".pdf")
            img.save(pdf, "PDF", resolution=200.0)                    # one page; rendered back at 200 dpi = the same pixels
            rgb, info = plan_input.load(pdf)
            check(info["kind"] == "pdf" and abs(rgb.shape[1] - im.size[0]) <= 2, f"{name}: page 1 rendered {rgb.shape[1]}x{rgb.shape[0]} (png {im.size[0]}x{im.size[1]})")
            p, doc, rep, dt = trace(pdf, tmp)
            check(p.returncode == 0, f"{name}: auto-trace runs ({dt:.1f} s)")
            if p.returncode:
                continue
            c = auto_trace.compare(doc, ref, rgb.shape[1] / im.size[0])
            for kind in ("walls", "doors", "windows"):
                share = c[kind]["m15"] / c[kind]["ref"]
                check(share >= floors[kind][1], f"{name}: {kind} {c[kind]['m15']}/{c[kind]['ref']} within 15 cm (floor {floors[kind][1]})")
            check(abs(c["scale_error"]) < 0.03, f"{name}: scale error {c['scale_error'] * 100:+.2f} %")

        # bad and odd files
        import ezdxf
        e = ezdxf.new()
        e.saveas(tmp / "empty.dxf")
        p, *_ = trace(tmp / "empty.dxf", tmp)
        check(p.returncode == 2 and "no lines" in p.stderr, f"empty dxf: refused with a reason ({p.stderr.strip()[-80:]})")
        src, _ = gen_layouts.make(3, "rect")
        write_dxf(src, tmp / "nounits.dxf", units=0, extras=False)
        _, info = plan_input.load(tmp / "nounits.dxf")
        check(info["metres_per_unit"] == 0.001 and info["warnings"], f"dxf without units: guessed mm with a warning ({info['units']})")
        (tmp / "broken.pdf").write_bytes(b"%PDF-1.4\n%garbage\n")
        p, *_ = trace(tmp / "broken.pdf", tmp)
        check(p.returncode == 2 and "PDF" in p.stderr, f"broken pdf: refused with a reason ({p.stderr.strip()[-80:]})")
        check(plan_input.kind_of(png.read_bytes()) == "raster", "png: left to the image decoder")
    print(f"test_plan_input: {'ALL PASS' if not FAILS else f'{len(FAILS)} FAILED'} ({time.time() - t0:.0f} s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
