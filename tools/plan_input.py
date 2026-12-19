#!/usr/bin/env python3
"""Plan files as architects send them -> one RGB image auto_trace can read.

  PNG / JPEG / WebP   decoded as is
  PDF                 page 1 rendered with pypdfium2 (BSD-3 / Apache-2.0) at about 200 dpi, long side <= 4000 px
  DXF                 model space drawn by this file from ezdxf (MIT) entities, at an exact scale read from $INSUNITS:
                      walls black, door swings and door layers orange, window / glazing layers blue, text as text,
                      so the colour rules of auto_trace apply and px_per_m is known (no estimate needed)

    python tools/plan_input.py PLAN.(png|jpg|webp|pdf|dxf) OUT.png      # what auto_trace will see, plus a JSON summary

load(src) -> (rgb uint8 HxWx3, info dict): info["kind"] is raster, pdf or dxf; for dxf info["px_per_m"] is the scale,
info["origin_m"] the model point (metres) at pixel (0, 0) with y down. ValueError for a file it cannot read.
"""
import io
import json
import math
import pathlib
import re
import sys
import tempfile

import cv2
import numpy as np

PDF_LONG = 4000          # px: long side of a rendered PDF page
PDF_DPI = 200
DXF_LONG = 4000          # px: long side cap of a drawn DXF
DXF_PPM = (40.0, 100.0)  # px per metre: the drawn scale is in this range (100 = plan 1's resolution)
UNITS = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0, 14: 0.1}     # $INSUNITS -> metres (in, ft, mm, cm, m, dm)
BLACK, ORANGE, BLUE, GREY = (20, 20, 20), (235, 120, 20), (40, 90, 230), (150, 150, 150)
DOOR_LAYER = re.compile(r"(^|[^A-Z])(DOOR|DOORS|DR|DRS|A-DOOR|SHUTTER)([^A-Z]|$)|DOOR", re.I)
WINDOW_LAYER = re.compile(r"WIN|GLAZ|GLASS|VENT|FENESTR", re.I)
WALL_LAYER = re.compile(r"WALL|MUR|A-WALL|STRUCT|COL", re.I)
SKIP_LAYER = re.compile(r"^DEFPOINTS$|VIEWPORT|^VPORT|TITLE|BORDER|FRAME|SHEET|XREF", re.I)
FAINT_LAYER = re.compile(r"FURN|FURNITURE|FIXT|EQPM|HATCH|PATT|DIM|GRID|AXIS|CENT|LANDSC|PLANT|TREE", re.I)


def kind_of(data: bytes):
    """'pdf', 'dxf' or 'raster' (anything else: left to the image decoder)."""
    head = data[:2048]
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"AutoCAD Binary DXF"):
        return "dxf"
    txt = head.decode("latin-1", "replace").lstrip("\ufeff \t\r\n")
    if re.match(r"0\s*\r?\n\s*SECTION\s*\r?\n", txt) or re.match(r"999\s*\r?\n", txt):
        return "dxf"
    return "raster"


def load(src):
    data = src if isinstance(src, (bytes, bytearray)) else pathlib.Path(src).read_bytes()
    k = kind_of(bytes(data))
    if k == "pdf":
        return load_pdf(bytes(data))
    if k == "dxf":
        return load_dxf(bytes(data))
    return None, {"kind": "raster"}


# ------------------------------------------------------------------------------------------------ PDF
def load_pdf(data):
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise ValueError("PDF plans need pypdfium2 on the build machine (pip install pypdfium2)")
    try:
        pdf = pdfium.PdfDocument(data)
    except Exception as e:                      # encrypted, broken
        raise ValueError(f"not a readable PDF ({type(e).__name__})")
    try:
        if len(pdf) < 1:
            raise ValueError("the PDF has no pages")
        page = pdf[0]
        w, h = page.get_size()                  # points (1/72 in)
        scale = min(PDF_DPI / 72, PDF_LONG / max(w, h, 1))
        scale = max(scale, min(1.0, 1500 / max(w, h, 1)) if max(w, h) > 0 else 1.0)
        img = page.render(scale=scale, fill_color=(255, 255, 255, 255)).to_numpy()
        pages = len(pdf)
    finally:
        pdf.close()
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    img = np.ascontiguousarray(img[..., :3])    # pypdfium2 renders BGR(A) by default
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    info = {"kind": "pdf", "pages": pages, "page_pt": [round(w, 1), round(h, 1)], "dpi": round(scale * 72, 1), "warnings": []}
    if pages > 1:
        info["warnings"].append(f"the PDF has {pages} pages: page 1 was used; upload the ground-floor plan alone if it is another page")
    return rgb, info


# ------------------------------------------------------------------------------------------------ DXF
def _read_dxf(data):
    try:
        import ezdxf
        from ezdxf import recover
    except ImportError:
        raise ValueError("DXF plans need ezdxf on the build machine (pip install ezdxf)")
    with tempfile.NamedTemporaryFile(suffix=".dxf") as f:
        f.write(data)
        f.flush()
        try:
            doc, auditor = recover.readfile(f.name)
        except (IOError, ezdxf.DXFStructureError) as e:
            raise ValueError(f"not a readable DXF ({type(e).__name__})")
    return doc


def _units(doc, pts):
    """(metres per drawing unit, how it was known)."""
    u = int(doc.header.get("$INSUNITS", 0) or 0)
    if u in UNITS:
        return UNITS[u], f"$INSUNITS={u}"
    if not len(pts):
        return 0.001, "guessed (empty drawing)"
    ext = max(float(np.ptp(pts[:, 0])), float(np.ptp(pts[:, 1])))
    for m, name in ((0.001, "mm"), (0.01, "cm"), (1.0, "m"), (0.3048, "ft"), (0.0254, "in")):
        if 5 <= ext * m <= 80:                  # a house is 5 to 80 m across
            return m, f"guessed {name} from the drawing size"
    return 0.001, "guessed mm"


def _layer_ok(doc, name, cache={}):
    key = (id(doc), name)
    if key not in cache:
        lay = doc.layers.get(name) if doc.layers.has_entry(name) else None
        off = bool(lay and (lay.is_off() or lay.is_frozen()))
        cache[key] = not off and not SKIP_LAYER.search(name or "")
    return cache[key]


def _entities(doc):
    """Flattened model space: (entity, layer) with blocks and dimensions exploded, layer '0' inheriting its block's."""
    msp = doc.modelspace()
    out = []

    def walk(ents, layer, depth):
        for e in ents:
            t = e.dxftype()
            lay = e.dxf.get("layer", "0") if e.dxf.hasattr("layer") else "0"
            if lay == "0" and layer:
                lay = layer
            if not _layer_ok(doc, lay):
                continue
            if t in ("INSERT", "DIMENSION", "ARC_DIMENSION", "LARGE_RADIAL_DIMENSION", "LEADER", "MLEADER", "MULTILEADER") and depth < 6:
                try:
                    sub = list(e.virtual_entities())
                except Exception:
                    continue
                walk(sub, lay if t == "INSERT" else (layer or lay), depth + 1)
            else:
                out.append((e, lay))

    walk(msp, None, 0)
    return out


def _colour(e, lay, unit):
    t = e.dxftype()
    if WINDOW_LAYER.search(lay):
        return BLUE, 2
    if DOOR_LAYER.search(lay):
        return ORANGE, 2
    if t == "ARC":                              # a door swing: a quarter arc of a leaf's radius
        r = e.dxf.radius * unit
        sweep = (e.dxf.end_angle - e.dxf.start_angle) % 360
        if 0.45 <= r <= 1.4 and 60 <= sweep <= 120:
            return ORANGE, 2
    if WALL_LAYER.search(lay):
        return BLACK, 3
    if FAINT_LAYER.search(lay):
        return GREY, 1
    return BLACK, 2


def _text(e):
    t = e.dxftype()
    try:
        if t == "TEXT" or t == "ATTRIB":
            s, p, h = e.dxf.text, e.dxf.insert, e.dxf.height
        elif t == "MTEXT":
            s, p, h = e.plain_text(split=False), e.dxf.insert, e.dxf.char_height
        else:
            return None
    except Exception:
        return None
    s = " ".join(str(s or "").split())
    return (s, (p[0], p[1]), float(h or 0)) if s else None


def load_dxf(data):
    from ezdxf import path as ezpath
    doc = _read_dxf(data)
    ents = _entities(doc)
    geoms, texts = [], []
    for e, lay in ents:
        tx = _text(e)
        if tx:
            texts.append((tx, lay))
            continue
        try:
            if e.dxftype() == "HATCH":
                if not e.dxf.solid_fill:
                    continue
                paths = list(ezpath.from_hatch(e))
                fill = True
            elif e.dxftype() in ("POINT", "IMAGE", "WIPEOUT", "VIEWPORT", "SOLID", "3DFACE", "MESH", "REGION", "XLINE", "RAY"):
                continue
            else:
                paths = [ezpath.make_path(e)]
                fill = False
        except Exception:
            continue
        for pth in paths:
            try:
                pts = np.array([(v.x, v.y) for v in pth.flattening(distance=0.01, segments=8)], float)
            except Exception:
                continue
            if len(pts) >= 2 and np.isfinite(pts).all():
                geoms.append((pts, e, lay, fill))
    if not geoms:
        raise ValueError("the DXF has no lines in model space")
    allp = np.concatenate([g[0] for g in geoms])
    unit, how = _units(doc, allp)
    # extent of the drawing itself: the middle 99 % of the points (a stray entity far away does not shrink the plan)
    lo, hi = np.percentile(allp, 0.5, axis=0), np.percentile(allp, 99.5, axis=0)
    pad = (hi - lo) * 0.04 + 0.5 / unit
    lo, hi = lo - pad, hi + pad
    size_m = (hi - lo) * unit
    if max(size_m) > 400:
        raise ValueError(f"the DXF model space is {max(size_m):.0f} m across: draw the plan alone (or check $INSUNITS)")
    ppm = max(DXF_PPM[0], min(DXF_PPM[1], DXF_LONG / max(size_m.max(), 1e-6)))
    W, H = int(math.ceil(size_m[0] * ppm)), int(math.ceil(size_m[1] * ppm))
    if min(W, H) < 64:
        raise ValueError(f"the DXF drawing is too small ({size_m[0]:.2f} x {size_m[1]:.2f} m): check $INSUNITS")
    img = np.full((H, W, 3), 255, np.uint8)
    to_px = lambda p: np.stack([(p[:, 0] - lo[0]) * unit * ppm, (hi[1] - p[:, 1]) * unit * ppm], 1)
    # faint first, then black, then colours on top (door leaves and glazing win where they overlap a wall line)
    order = {GREY: 0, BLACK: 1, ORANGE: 2, BLUE: 2}
    drawn = []
    for pts, e, lay, fill in geoms:
        if (pts[:, 0] < lo[0]).all() or (pts[:, 0] > hi[0]).all() or (pts[:, 1] < lo[1]).all() or (pts[:, 1] > hi[1]).all():
            continue
        col, th = (BLACK, 1) if fill else _colour(e, lay, unit)
        drawn.append((order[col], col, th, fill, np.round(to_px(pts) * 16).astype(np.int32)))
    for _, col, th, fill, q in sorted(drawn, key=lambda d: d[0]):
        if fill and len(q) >= 3:
            cv2.fillPoly(img, [q], col, cv2.LINE_AA, shift=4)
        else:
            cv2.polylines(img, [q], False, col, th, cv2.LINE_AA, shift=4)
    nt = 0
    for (s, p, h), lay in texts:
        x, y = to_px(np.array([p], float))[0]
        if not (0 <= x < W and 0 <= y < H):
            continue
        hp = max(12.0, min(60.0, h * unit * ppm)) if h > 0 else 16.0
        fs = hp / 22.0
        cv2.putText(img, s[:60], (int(x), int(y)), cv2.FONT_HERSHEY_SIMPLEX, fs, BLACK, max(1, int(round(fs * 1.6))), cv2.LINE_AA)
        nt += 1
    info = {"kind": "dxf", "px_per_m": round(ppm, 4), "units": how, "metres_per_unit": unit,
            "origin_m": [round(float(lo[0] * unit), 4), round(float(hi[1] * unit), 4)], "size_m": [round(float(v), 2) for v in size_m],
            "entities": len(geoms), "texts": nt, "warnings": []}
    if how.startswith("guessed"):
        info["warnings"].append(f"the DXF does not say its units ($INSUNITS): {how}; check the sizes")
    return img, info


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    try:
        rgb, info = load(argv[0])
    except ValueError as e:
        print(f"plan_input: {argv[0]}: {e}", file=sys.stderr)
        return 2
    if rgb is None:
        rgb = cv2.cvtColor(cv2.imread(argv[0]), cv2.COLOR_BGR2RGB)
    cv2.imwrite(argv[1], cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    print(json.dumps(dict(info, shape=list(rgb.shape))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
