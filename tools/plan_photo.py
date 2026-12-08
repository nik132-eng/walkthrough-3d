"""Preprocessing for tools/auto_trace.py: turns a phone PHOTO of a floor plan into a flat, upright, evenly lit working image
that the clean-scan tracer can read. A clean scan or CAD export (white page, no perspective) passes through untouched.

    prep = prepare(rgb, use_ocr=True)       # rgb: uint8 RGB of the uploaded image
    prep.rgb      working image (the trace's pixel frame)
    prep.H        3x3 homography, input image pixels -> working pixels (identity for a scan)
    prep.photo    True when the photo path ran
    prep.info     what was found and done (goes into the report as "photo")

Steps of the photo path (no learned model except OCR's text detector/orientation classifier, bundled with rapidocr):
  1. scan or photo: a scan's background (a large-kernel closing of the image) is near white and neutral almost everywhere;
     a photo's is not (shading, colour cast, a table around the page).
  2. page: the largest bright, low-saturation quadrilateral (or the largest 4-sided edge contour) that does not touch the
     image border. Used to mask the table out and as a fallback for step 3.
  3. perspective: straight line segments (OpenCV LSD) inside the page fall into two families (the plan's horizontal and
     vertical lines). Each family's vanishing point comes from a RANSAC fit over the segments; the focal length from the two
     vanishing points being orthogonal (principal point at the image centre, square pixels), else 0.75 x the long side (a
     26 mm-equivalent phone lens). The metric rectification maps both families to the x and y axes. Falls back to the page
     quad's edges, then to a pure rotation.
  4. resolution: the rectified page is resampled to a working long side of 1400..2400 px (small photos are upscaled so
     double wall lines stay at least a few pixels apart).
  5. orientation: OCR's text detector counts wide vs tall text boxes (0/180 vs 90/270), its 0/180 classifier votes on the
     crops; the image is turned by a multiple of 90 degrees so text reads upright.
  6. fine deskew: the residual rotation that makes the ink's row and column projections sharpest (+-1 degree).
  7. light: each channel is divided by its own background (morphological closing, so ink and shadow edges keep their
     place), which removes shading, soft shadows and a colour cast in one go; outside the page becomes white.
Everything is deterministic (fixed RANSAC seed). The working frame is what the draft's pixel coordinates refer to.
"""
import math

import cv2
import numpy as np

F0 = 0.75                      # assumed focal length / long side when the vanishing points cannot give it
WORK_MIN, WORK_MAX = 1400, 2400

_ENGINE = None


def ocr_engine():
    """The rapidocr engine (one per process; loading the models takes about a second) or None when not installed."""
    global _ENGINE
    if _ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except Exception:
            return None
        _ENGINE = RapidOCR()
    return _ENGINE


class Prep:
    def __init__(self, rgb, H, photo, info):
        self.rgb, self.H, self.photo, self.info = rgb, H, photo, info

    def to_work(self, pts):
        """Input-image points [(x, y)] -> working-frame points."""
        p = np.asarray(pts, float).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(p, self.H).reshape(-1, 2)


# ------------------------------------------------------------------------------------------------ 1. scan or photo
def background(rgb, k):
    """Per-channel background estimate: closing (max then min filter) with a k x k box removes dark strokes thinner than
    k while keeping the position of large light/dark edges (a shadow border), then a light blur."""
    se = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    bg = cv2.morphologyEx(rgb, cv2.MORPH_CLOSE, se)
    return cv2.blur(bg, (max(3, k // 2) | 1,) * 2)


def scan_stats(rgb):
    """Fractions of the image whose background is white and neutral, and the background's spread."""
    s = 600 / max(rgb.shape[:2])
    small = cv2.resize(rgb, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else rgb
    bg = background(small, 15).astype(np.int16)
    mn, mx = bg.min(2), bg.max(2)
    white = (mn >= 232) & (mx - mn <= 14)
    return {"white_bg": round(float(white.mean()), 4), "bg_p10": int(np.percentile(mn, 10)),
            "bg_chroma_p90": int(np.percentile(mx - mn, 90))}


def looks_like_scan(st):
    return st["white_bg"] >= 0.9 and st["bg_p10"] >= 225


# ------------------------------------------------------------------------------------------------ 2. page
def _order_quad(q):
    q = np.asarray(q, float).reshape(4, 2)
    c = q.mean(0)
    ang = np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0])
    q = q[np.argsort(ang)]                       # clockwise in image coords (y down) starting at the most negative angle
    k = int(np.argmin(q.sum(1)))                 # top-left first
    return np.roll(q, -k, axis=0)


def _quad_from_contour(cnt, area_img):
    hull = cv2.convexHull(cnt)
    per = cv2.arcLength(hull, True)
    for eps in (0.01, 0.015, 0.02, 0.03, 0.04, 0.05, 0.07):
        ap = cv2.approxPolyDP(hull, eps * per, True)
        if len(ap) == 4:
            a = cv2.contourArea(ap)
            if a >= 0.12 * area_img and cv2.isContourConvex(ap):
                return ap.reshape(4, 2).astype(float), a
            return None, 0
        if len(ap) < 4:
            return None, 0
    return None, 0


def find_page(rgb):
    """(quad TL,TR,BR,BL in input pixels or None, reason). Quads touching the image border are refused (cut-off page)."""
    H, W = rgb.shape[:2]
    s = 800 / max(H, W)
    small = cv2.resize(rgb, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else rgb.copy()
    s = small.shape[1] / W
    h, w = small.shape[:2]
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    # paper: bright and unsaturated; ink inside it is closed over first
    paper = hsv[..., 2].astype(np.float32) - 0.7 * hsv[..., 1].astype(np.float32)
    paper = cv2.morphologyEx(paper, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
    paper = cv2.GaussianBlur(paper, (0, 0), 2)
    cands = []
    p8 = np.clip(paper, 0, 255).astype(np.uint8)
    _, th = cv2.threshold(p8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = cv2.morphologyEx(th, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    cs, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cands += sorted(cs, key=cv2.contourArea, reverse=True)[:3]
    # edges: the page border is a long closed contour
    edges = cv2.Canny(cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), (5, 5), 0), 30, 90)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    cs, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cands += sorted(cs, key=cv2.contourArea, reverse=True)[:3]
    best, reason = None, "no page outline found (the page may fill the frame)"
    gx = cv2.Sobel(p8, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(p8, cv2.CV_32F, 0, 1)
    grad = np.hypot(gx, gy)
    for c in cands:
        q, a = _quad_from_contour(c, h * w)
        if q is None:
            continue
        if a > 0.985 * h * w:
            continue
        if (q[:, 0] <= 2).any() or (q[:, 1] <= 2).any() or (q[:, 0] >= w - 3).any() or (q[:, 1] >= h - 3).any():
            reason = "the page touches the image border: keep the whole page in the frame"
            continue
        # the outline must sit on a brightness step: mean gradient along the quad's sides
        qq = _order_quad(q)
        pts = []
        for i in range(4):
            p0, p1 = qq[i], qq[(i + 1) % 4]
            n = max(2, int(np.hypot(*(p1 - p0))))
            t = np.linspace(0.1, 0.9, n)[:, None]
            pts.append(p0 + t * (p1 - p0))
        pts = np.concatenate(pts).astype(int)
        pts[:, 0] = np.clip(pts[:, 0], 0, w - 1)
        pts[:, 1] = np.clip(pts[:, 1], 0, h - 1)
        support = float(np.median(grad[pts[:, 1], pts[:, 0]]))
        if support < 20:
            continue
        if best is None or a > best[1]:
            best = (qq / s, a, support)
    if best is None:
        return None, reason
    return best[0], f"page found ({best[1] / (h * w):.0%} of the photo)"


# ------------------------------------------------------------------------------------------------ 3. perspective
def segments(gray, mask=None):
    """LSD segments [x0, y0, x1, y1] at least 2.5 % of the long side long (inside mask when given)."""
    lsd = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
    segs = lsd.detect(gray)[0]
    if segs is None:
        return np.zeros((0, 4))
    segs = segs.reshape(-1, 4).astype(float)
    L = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    keep = L >= 0.025 * max(gray.shape)
    if mask is not None:
        mx = ((segs[:, 0] + segs[:, 2]) / 2).astype(int).clip(0, gray.shape[1] - 1)
        my = ((segs[:, 1] + segs[:, 3]) / 2).astype(int).clip(0, gray.shape[0] - 1)
        keep &= mask[my, mx] > 0
    return segs[keep]


def _lines(segs):
    p = np.c_[segs[:, :2], np.ones(len(segs))]
    q = np.c_[segs[:, 2:], np.ones(len(segs))]
    l = np.cross(p, q)
    return l / np.linalg.norm(l[:, :2], axis=1, keepdims=True)


def _angle_err(segs, v):
    """Angle (rad) between each segment and the line from its midpoint to the vanishing point v (homogeneous)."""
    m = (segs[:, :2] + segs[:, 2:]) / 2
    d = segs[:, 2:] - segs[:, :2]
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    t = v[:2][None, :] - m * v[2]
    t /= np.maximum(1e-12, np.linalg.norm(t, axis=1, keepdims=True))
    return np.arcsin(np.clip(np.abs(d[:, 0] * t[:, 1] - d[:, 1] * t[:, 0]), 0, 1))


def fit_vp(segs, rng, tol=math.radians(0.8), iters=400):
    """(vanishing point (homogeneous, unit), inlier mask) for one family of segments; None when too few agree."""
    n = len(segs)
    if n < 4:
        return None, None
    L = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    lines = _lines(segs)
    p = L / L.sum()
    best, best_score = None, 0
    for _ in range(iters):
        i, j = rng.choice(n, 2, replace=False, p=p)
        v = np.cross(lines[i], lines[j])
        nv = np.linalg.norm(v)
        if nv < 1e-12:
            continue
        v /= nv
        inl = _angle_err(segs, v) < tol
        sc = L[inl].sum()
        if sc > best_score:
            best, best_score = inl, sc
    if best is None or best.sum() < 4:
        return None, None
    inl = best
    for _ in range(3):                           # least squares on the inliers, then re-select
        A = lines[inl] * L[inl, None]
        _, _, vt = np.linalg.svd(A.T @ A)
        v = vt[-1]
        inl2 = _angle_err(segs, v) < tol
        if inl2.sum() < 4:
            break
        inl = inl2
    return v / np.linalg.norm(v), inl


def two_families(segs):
    """Split segments by direction into the two dominant, roughly perpendicular families (masks)."""
    ang = np.degrees(np.arctan2(segs[:, 3] - segs[:, 1], segs[:, 2] - segs[:, 0])) % 180
    L = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    hist = np.bincount(np.round(ang).astype(int) % 180, weights=L, minlength=180)
    sm = sum(np.roll(hist, k) for k in range(-3, 4))
    a1 = int(np.argmax(sm))
    d = lambda a, b: np.abs((a - b + 90) % 180 - 90)
    a2c = (a1 + 90) % 180
    win = [(a2c + k) % 180 for k in range(-30, 31)]
    a2 = max(win, key=lambda a: sm[a])
    f1 = d(ang, a1) <= 25
    f2 = (d(ang, a2) <= 25) & ~f1
    return f1, f2, a1, a2


def rectify_from_vps(v1, v2, W, H):
    """(H_img->plane (3x3), focal, focal_source) for vanishing points of two perpendicular directions in an image of W x H."""
    cx, cy = W / 2, H / 2
    a1 = v1[:2] - np.array([cx, cy]) * v1[2]
    a2 = v2[:2] - np.array([cx, cy]) * v2[2]
    den = v1[2] * v2[2]
    f, how = None, "assumed"
    Lm = max(W, H)
    # both vanishing points finite and well inside reach: the orthogonality gives f
    if abs(den) > 1e-12:
        f2 = -float(a1 @ a2) / den
        far = max(np.linalg.norm(a1) / max(abs(v1[2]), 1e-12), np.linalg.norm(a2) / max(abs(v2[2]), 1e-12))
        if f2 > 0 and 0.35 * Lm <= math.sqrt(f2) <= 2.5 * Lm and far < 40 * Lm:
            f, how = math.sqrt(f2), "vanishing points"
    if f is None:
        f = F0 * Lm
    K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])
    Ki = np.linalg.inv(K)
    d1 = Ki @ v1
    d2 = Ki @ v2
    d1 /= np.linalg.norm(d1)
    d2 /= np.linalg.norm(d2)
    # the nearest exactly orthonormal pair (polar decomposition: treats both directions alike)
    U, _, Vt = np.linalg.svd(np.c_[d1, d2], full_matrices=False)
    Q = U @ Vt
    e1, e2 = Q[:, 0], Q[:, 1]
    t = Ki @ np.array([cx, cy, 1.0])
    Hp = K @ np.c_[e1, e2, t]                   # plane (x, y) -> image
    Hr = np.linalg.inv(Hp)
    Hr /= Hr[2, 2]
    # orient: image +x -> plane +x, image +y -> plane +y near the centre
    J = _jac(Hr, cx, cy)
    if J[0, 0] < 0:
        Hr = np.diag([-1.0, 1, 1]) @ Hr
    J = _jac(Hr, cx, cy)
    if J[1, 1] < 0:
        Hr = np.diag([1.0, -1, 1]) @ Hr
    return Hr, f, how


def _jac(Hm, x, y, e=1.0):
    p = cv2.perspectiveTransform(np.array([[[x, y]], [[x + e, y]], [[x, y + e]]], float), Hm).reshape(3, 2)
    return np.c_[(p[1] - p[0]) / e, (p[2] - p[0]) / e]


def quad_vps(q):
    """Vanishing points of a page quad's opposite sides (TL,TR,BR,BL)."""
    P = np.c_[q, np.ones(4)]
    top, bot = np.cross(P[0], P[1]), np.cross(P[3], P[2])
    lef, rig = np.cross(P[0], P[3]), np.cross(P[1], P[2])
    v1, v2 = np.cross(top, bot), np.cross(lef, rig)
    return v1 / np.linalg.norm(v1), v2 / np.linalg.norm(v2)


# ------------------------------------------------------------------------------------------------ 5. orientation
def text_orientation(rgb):
    """(quarter turns counter-clockwise to apply (0..3), detail). Uses OCR's detector (box shapes) and its 0/180 classifier."""
    eng = ocr_engine()
    if eng is None:
        return 0, {"method": "none (OCR not installed)"}
    s = min(1.0, 1400 / max(rgb.shape[:2]))
    img = cv2.resize(rgb, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else rgb
    bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)

    def boxes(im):
        b, _ = eng.text_detector(im)
        return [] if b is None else list(b)
    bs = boxes(bgr)
    wide = tall = 0
    for b in bs:
        w = np.linalg.norm(b[0] - b[1])
        h = np.linalg.norm(b[0] - b[3])
        if max(w, h) < 2 * min(w, h):
            continue
        if w > h:
            wide += w
        else:
            tall += h
    base = 0
    if tall > 1.3 * wide:
        base = 1                                  # text runs vertically: turn 90 degrees first
        bgr = np.ascontiguousarray(np.rot90(bgr, 1))
        bs = boxes(bgr)
    crops = eng.get_crop_img_list(bgr, eng.sorted_boxes(np.array(bs))) if bs else []
    crops = [c for c in crops if c.shape[1] >= 2 * c.shape[0]]
    up = down = 0.0
    if crops:
        _, res, _ = eng.text_cls(crops)
        for (lab, sc), c in zip(res, crops):
            wgt = c.shape[1] / c.shape[0]
            if sc >= 0.7:
                if "180" in lab:
                    down += wgt
                else:
                    up += wgt
    k = base + (2 if down > 1.2 * up else 0)
    return k % 4, {"method": "ocr text boxes", "wide": round(float(wide)), "tall": round(float(tall)),
                   "upright_votes": round(up, 1), "upside_down_votes": round(down, 1)}


# ------------------------------------------------------------------------------------------------ 6. fine deskew
def residual_angle(dark, span=1.0, step=0.1):
    """Rotation (degrees) that makes the row and column ink projections sharpest, searched within +-span."""
    s = min(1.0, 1200 / max(dark.shape))
    m = cv2.resize(dark.astype(np.uint8) * 255, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else dark.astype(np.uint8) * 255
    m = m.astype(np.float32) / 255
    h, w = m.shape
    c = (w / 2, h / 2)

    def score(a):
        R = cv2.getRotationMatrix2D(c, a, 1.0)
        r = cv2.warpAffine(m, R, (w, h), flags=cv2.INTER_LINEAR)
        return float((r.sum(1) ** 2).sum() + (r.sum(0) ** 2).sum())
    best = max(np.arange(-span, span + 1e-9, step), key=score)
    fine = max(np.arange(best - step, best + step + 1e-9, step / 5), key=score)
    return float(fine)


# ------------------------------------------------------------------------------------------------ 7. light
def flatten_light(rgb, valid=None):
    """Divide each channel by its background (shading, shadows, colour cast), stretch so paper is white and ink dark."""
    s = 0.25
    small = cv2.resize(rgb, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    k = max(9, int(0.012 * max(small.shape[:2]) * 2) | 1)
    bg = background(small, k)
    bg = cv2.resize(bg, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    out = rgb.astype(np.float32) / np.maximum(bg, 8)
    out = np.clip(out, 0, 1.05)
    # paper at 1.0; ink below. A gentle curve darkens greyish photo ink without touching the white
    out = np.clip(out / 0.97, 0, 1) ** 1.6
    out = (out * 255).astype(np.uint8)
    if valid is not None:
        out[~valid] = 255
    return out


# ------------------------------------------------------------------------------------------------ main
def prepare(rgb, use_ocr=True, force=None):
    """Prep for an RGB image. force: None (decide), 'scan' or 'photo'."""
    H0, W0 = rgb.shape[:2]
    st = scan_stats(rgb)
    photo = (not looks_like_scan(st)) if force is None else force == "photo"
    info = {"mode": "photo" if photo else "scan", "input": {"w": W0, "h": H0}, "background": st, "notes": []}
    if not photo:
        return Prep(rgb, np.eye(3), False, info)
    notes = info["notes"]
    # 2. page
    quad, why = find_page(rgb)
    info["page"] = {"found": quad is not None, "detail": why}
    if quad is not None:
        info["page"]["quad"] = [[round(float(x), 1), round(float(y), 1)] for x, y in quad]
    else:
        notes.append(why)
    # 3. perspective from the plan's own lines (analysis copy, long side <= 1600)
    a = min(1.0, 1600 / max(H0, W0))
    an = cv2.resize(rgb, None, fx=a, fy=a, interpolation=cv2.INTER_AREA) if a < 1 else rgb
    gray = cv2.cvtColor(an, cv2.COLOR_RGB2GRAY)
    mask = None
    if quad is not None:
        mask = np.zeros(gray.shape, np.uint8)
        qa = quad * a
        c = qa.mean(0)
        cv2.fillConvexPoly(mask, (c + 0.97 * (qa - c)).astype(np.int32), 255)   # stay off the page border itself
    segs = segments(gray, mask)
    rng = np.random.default_rng(12345)
    Hr, how, f, fsrc = None, None, None, None
    det = {"segments": int(len(segs))}
    if len(segs) >= 12:
        f1, f2, a1, a2 = two_families(segs)
        v1, in1 = fit_vp(segs[f1], rng)
        v2, in2 = fit_vp(segs[f2], rng)
        if v1 is not None and v2 is not None and in1.sum() >= 6 and in2.sum() >= 6:
            # the family nearer horizontal is x
            if min(a1, 180 - a1) > min(a2, 180 - a2):
                v1, v2, in1, in2 = v2, v1, in2, in1
            S = np.diag([1 / a, 1 / a, 1.0])
            v1f, v2f = S @ v1, S @ v2
            Hr, f, fsrc = rectify_from_vps(v1f, v2f, W0, H0)
            how = "plan lines"
            det.update(inliers=[int(in1.sum()), int(in2.sum())], angles=[int(a1), int(a2)])
    if Hr is None and quad is not None:
        v1, v2 = quad_vps(quad)
        Hr, f, fsrc = rectify_from_vps(v1, v2, W0, H0)
        how = "page edges"
    if Hr is None:
        Hr, how = np.eye(3), "none"
        notes.append("too few straight lines to correct the perspective")
    info["perspective"] = {"source": how, "focal_px": round(f, 1) if f else None, "focal_source": fsrc, **det}
    if fsrc == "assumed":
        notes.append("perspective too weak (or too one-sided) to measure the lens: assumed a 26 mm-equivalent phone lens")
    # output bounds: the page, else the segments' extent, else the image
    if quad is not None:
        pts = quad
    elif len(segs):
        pts = np.r_[segs[:, :2], segs[:, 2:]] / a
        lo, hi = np.percentile(pts, 1, axis=0), np.percentile(pts, 99, axis=0)
        pad = 0.04 * (hi - lo)
        lo, hi = np.maximum(lo - pad, 0), np.minimum(hi + pad, [W0 - 1, H0 - 1])
        pts = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])
    else:
        pts = np.array([[0, 0], [W0 - 1, 0], [W0 - 1, H0 - 1], [0, H0 - 1]], float)
    wp = cv2.perspectiveTransform(pts.reshape(-1, 1, 2).astype(float), Hr).reshape(-1, 2)
    lo, hi = wp.min(0), wp.max(0)
    ext = hi - lo
    # native resolution: the input-pixel length of the page's long side
    native = max(np.linalg.norm(pts[0] - pts[1]), np.linalg.norm(pts[3] - pts[2]),
                 np.linalg.norm(pts[0] - pts[3]), np.linalg.norm(pts[1] - pts[2]))
    target = float(np.clip(native, WORK_MIN, WORK_MAX))
    k = target / max(ext)
    Hw = np.array([[k, 0, -k * lo[0]], [0, k, -k * lo[1]], [0, 0, 1.0]]) @ Hr
    Wt, Ht = int(round(ext[0] * k)) + 1, int(round(ext[1] * k)) + 1
    info["resample"] = {"native_long_side": int(native), "work_long_side": int(target), "factor": round(target / native, 3)}
    if target / native > 1.6:
        notes.append(f"low resolution: the page is only {int(native)} px long; upscaled {target / native:.1f}x")
    src = rgb
    pre = 1.0
    if target / native < 0.7:                     # downsample first (warpPerspective does not area-average)
        pre = max(target / native * 1.2, 0.05)
        src = cv2.resize(rgb, None, fx=pre, fy=pre, interpolation=cv2.INTER_AREA)
    Hs = Hw @ np.diag([1 / pre, 1 / pre, 1.0])
    work = cv2.warpPerspective(src, Hs, (Wt, Ht), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                               borderValue=(255, 255, 255))
    valid = cv2.warpPerspective(np.full(src.shape[:2], 255, np.uint8), Hs, (Wt, Ht), flags=cv2.INTER_NEAREST) > 0
    if quad is not None:
        pm = np.zeros((Ht, Wt), np.uint8)
        qw = cv2.perspectiveTransform(quad.reshape(-1, 1, 2), Hw).reshape(-1, 2)
        cv2.fillConvexPoly(pm, np.round(qw).astype(np.int32), 255)
        e = max(3, int(0.004 * max(Wt, Ht)))           # the page edge itself (and table pixels blurred into it)
        pm = cv2.erode(pm, np.ones((2 * e + 1, 2 * e + 1), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
        valid &= pm > 0
    # 7. light (before orientation/deskew: those read the cleaned image)
    work = flatten_light(work, valid)
    # 5. orientation
    turns, odet = (text_orientation(work) if use_ocr else (0, {"method": "off"}))
    info["orientation"] = {"quarter_turns_ccw": turns, **odet}
    if turns:
        work = np.ascontiguousarray(np.rot90(work, turns))
        Ht, Wt = work.shape[:2]
        h0, w0 = (Wt, Ht) if turns % 2 else (Ht, Wt)          # size before the turn
        R = {1: np.array([[0, 1, 0], [-1, 0, w0 - 1], [0, 0, 1.0]]),
             2: np.array([[-1, 0, w0 - 1], [0, -1, h0 - 1], [0, 0, 1.0]]),
             3: np.array([[0, -1, h0 - 1], [1, 0, 0], [0, 0, 1.0]])}[turns]
        Hw = R @ Hw
    # 6. fine deskew
    mn = work.min(2)
    ang = residual_angle(mn < 150)
    info["deskew_deg"] = round(ang, 3)
    if abs(ang) >= 0.03:
        Ht, Wt = work.shape[:2]
        A = cv2.getRotationMatrix2D((Wt / 2, Ht / 2), ang, 1.0)
        work = cv2.warpAffine(work, A, (Wt, Ht), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                              borderValue=(255, 255, 255))
        Hw = np.r_[A, [[0, 0, 1]]] @ Hw
    Hw = Hw / Hw[2, 2]
    info["work"] = {"w": int(work.shape[1]), "h": int(work.shape[0])}
    info["H"] = [[round(float(v), 8) for v in row] for row in Hw]
    return Prep(work, Hw, True, info)
