"""Automatic first draft of a trace: floor-plan image in, plan_src.json (schemas/plan_src.schema.json) out.
usage: auto_trace.py IMAGE --out trace.json [--debug-overlay overlay.png] [--px-per-m N] [--no-ocr] [--report r.json]
                     [--compare REF.json [--ref-image-scale K]]

For CAD-style single-floor plans (walls drawn as two parallel dark lines, doors as an orange leaf, windows as blue lines
inside the wall, text labels such as BEDROOM 15'3"x11'0"). The result is a draft for the trace editor
(apps/web /admin/trace/<houseId>, Import): the user reviews and corrects it there. It never places geometry outside the
image and every number is relative to what the image shows (no plan-specific constants).

Method (all thresholds are multiples of the wall thickness T measured from the image):
  1. colour classes: dark neutral ink (walls, text, furniture), red (columns, door stops), orange (door leaves),
     blue (window glazing); anything else is ignored for walls.
  2. wall bands: per pixel column (and row), consecutive horizontal (vertical) dark strokes whose gap is mostly not dark
     form a band sample; samples with the same two faces are joined into runs. Runs that share a stroke with two or more
     similar runs (stair treads, hatching) are dropped. T = the thickest band thickness that carries at least a quarter
     of the length of the most common one; bands from 0.35 T to 1.3 T are walls. Runs on one line are merged over gaps
     shorter than 1.3 T (joins), L corners are extended to the far face (the hand-trace convention).
  3. doors: a gap of 2 T .. 7 T between a wall end and the next wall on its line (same faces, or a crossing wall), with
     orange/red ink of at least the gap's length beside it; the hinge is the gap end nearer the orange mass.
     windows: spans of blue ink inside a wall band at least 1.5 T long.
  4. rooms: the free cells between walls, doors and windows (a grid on their edges), flood-filled; a region with two or
     more labels is split by the shortest gaps between wall ends ("beams"); a label outside every closed region gets the
     ink-bounded box around it (verandahs drawn with single lines). Rooms without a label get "Room N" / type other.
  5. labels and scale (OCR: rapidocr-onnxruntime, Apache-2.0, models bundled with the wheel, no network): room names,
     written sizes (15'3"x11'0" = clear inside size), door/window tags (D1, W2, V1) and sill levels (S.L.40").
     Scale, first that works: median of written room sizes against the detected room rectangles (at least two rooms
     agreeing within 4 %), else a written overall dimension against the longest wall run, else T = 0.23 m (9 in walls).
     The report says which one was used; the editor's Scale tool can fix it.
Output: walls split under doors, a header over every door (and a beam where a split needed one), origin at the outer NW
corner, editor.scale points consistent with px_per_m, rooms as rectangles on the wall grid (furnish.py needs shared edges).
"""
import argparse
import json
import math
import pathlib
import re
import sys
import time

import cv2
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import auto_enclosure as EN  # noqa: E402
import auto_symbols as SY  # noqa: E402
import plan_input as PI  # noqa: E402
import plan_photo as PP  # noqa: E402
import plan_src_json as P  # noqa: E402

VERSION = "auto_trace/1"
DEFAULT_WALL_M = 0.23          # 9 in brick wall: the fallback scale when no written size can be read
HEIGHTS = {"W": (0.9, 2.1), "V": (1.75, 2.25)}    # window / ventilator sill and head (m), the editor's defaults for W


# ------------------------------------------------------------------------------------------------ image + colours
def load_rgb(src):
    """uint8 RGB (alpha composited on white) from a path or bytes; raises ValueError for an unreadable image."""
    data = src if isinstance(src, (bytes, bytearray)) else pathlib.Path(src).read_bytes()
    im = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None or im.size == 0:
        raise ValueError("not a readable plan file (PNG, JPEG, WebP, PDF or DXF)")
    if im.dtype != np.uint8:
        im = (im / (256 if im.dtype == np.uint16 else 1)).astype(np.uint8)
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if im.shape[2] == 4:
        a = im[..., 3:4].astype(np.float32) / 255
        im = (im[..., :3] * a + 255 * (1 - a)).astype(np.uint8)
    if min(im.shape[:2]) < 64:
        raise ValueError(f"image too small ({im.shape[1]}x{im.shape[0]} px)")
    return cv2.cvtColor(im[..., :3], cv2.COLOR_BGR2RGB)


def colours(rgb):
    """Boolean masks by ink class. Hue in degrees; 'dark' is neutral ink, the colours need some saturation."""
    f = rgb.astype(np.int16)
    mx, mn = f.max(2), f.min(2)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV_FULL)
    hue = hsv[..., 0].astype(np.float32) * (360 / 256)
    chroma = mx - mn
    # ink: dark, or a faint thin line clearly darker than its surroundings (small or blurred scans)
    bg = cv2.dilate(mn.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(np.int16)
    ink = (mn < 170) | ((mn < 225) & (bg - mn >= 45))
    col = (chroma >= 30) & (mx >= 90)
    m = {
        "dark": ink & (chroma <= np.maximum(25, 0.3 * (255 - mn))),
        "red": col & ((hue < 12) | (hue >= 340)),
        "orange": col & (hue >= 12) & (hue < 45),
        "blue": col & (hue >= 195) & (hue < 250),
        "yellow": col & (hue >= 45) & (hue < 75),
        "ink": ink,
    }
    return m


def mono_fallback(m, rgb):
    """Colour-independent masks for a photo whose ink has no usable colour (a black-and-white copy, a faded print, a
    strong cast the light correction could not undo): walls come from the darkest ink only, and the light-grey ink
    (what orange door leaves become in grey) stands in for the door-leaf colour. Changes m in place; True when used."""
    f = rgb.astype(np.int16)
    vivid = m["ink"] & ((f.max(2) - f.min(2)) >= 60)      # clearly coloured ink, not JPEG fringes
    if vivid.sum() >= 0.02 * max(1, m["ink"].sum()):
        return False
    mn = rgb.min(2)
    m["dark"] = m["ink"] & (mn < 100)
    m["orange"] = m["ink"] & (mn >= 100)
    m["red"] = np.zeros_like(m["red"])
    return True


# ------------------------------------------------------------------------------------------------ wall bands
def _runs1d(v):
    d = np.diff(np.concatenate([[0], v.astype(np.int8), [0]]))
    return np.nonzero(d == 1)[0], np.nonzero(d == -1)[0] - 1


def band_samples(dark, minlen, tmax, solid=None, line=None, strong=None, close=3, skip=0):
    """[(along, top, bottom)] for horizontal bands of a mask: two strokes (runs >= minlen along x of `line`, default
    `dark`) whose gap is mostly not dark; with solid=(lo, hi) also single dark strokes lo..hi thick (walls drawn filled,
    or blurred into one bar)."""
    src = (dark if line is None else line).astype(np.uint8)
    if close > 1:                             # bridge 1-2 px breaks where a light line crosses a face
        src = cv2.morphologyEx(src, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (close | 1, 1)))
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (minlen | 1, 1))
    bars = cv2.morphologyEx(src, cv2.MORPH_OPEN, k)
    out = []
    cols = np.nonzero(bars.any(axis=0))[0]
    for x in cols:
        st, en = _runs1d(bars[:, x])
        n = len(st)
        S = lambda i: strong is None or strong[st[i]:en[i] + 1, x].any()

        def pair(i, j, tm=tmax):
            t0, b0, t1, b1 = st[i], en[i], st[j], en[j]
            th = b1 - t0 + 1
            if th < 4 or th > tm:
                return None
            gap = dark[b0 + 1:t1, x]
            if gap.size and gap.mean() > 0.3:
                return None
            si, sj = S(i), S(j)
            if not (si or sj):
                return None                       # two orange lines: furniture, not a wall
            return th, not (si and sj)
        pairs = []                                # (upper stroke, lower stroke, thickness, weak) of consecutive strokes
        for i in range(n):
            if solid and solid[0] <= en[i] - st[i] + 1 <= solid[1] and S(i):
                out.append((x, st[i], en[i], 0))
            if i + 1 < n:
                p = pair(i, i + 1)
                if p:
                    pairs.append((i, p[0], p[1]))
        # ladders: three or more bands in a row sharing strokes with similar spacing are stair treads, not walls
        ladder = set()
        k = 0
        while k < len(pairs):
            j = k
            while (j + 1 < len(pairs) and pairs[j + 1][0] == pairs[j][0] + 1
                   and 0.8 <= pairs[j + 1][1] / pairs[j][1] <= 1.25):
                j += 1
            if j - k + 1 >= 3:
                ladder.update(range(pairs[k][0], pairs[j][0] + 2))
            else:
                for i, _, weak in pairs[k:j + 1]:
                    out.append((x, st[i], en[i + 1], int(weak)))
            k = j + 1
        # faces with one or two lines between them (window glazing, a sill line): skip the inner strokes
        for i in range(n if skip else 0):
            for j in (i + 2, i + 3):
                if j < n and i not in ladder and j not in ladder:
                    p = pair(i, j, skip)
                    if p:
                        out.append((x, st[i], en[j], int(p[1])))
    return out


def runs_from_samples(samples, gap=2):
    """Join samples with (nearly) the same faces along consecutive positions into runs [top, bottom, s0, s1]."""
    by = {}
    for x, t, b, weak in samples:
        by.setdefault((int(t), int(b)), []).append((int(x), weak))
    runs = []
    for (t, b), xw in by.items():
        xw.sort()
        s0 = p = xw[0][0]
        nw = 0
        for x, wk in xw + [(None, 0)]:
            if x is not None and (x == s0 or x - p <= gap):
                p = x
                nw += wk
                continue
            runs.append([t, b, s0, p, p - s0 + 1, nw])
            if x is not None:
                s0 = p = x
                nw = wk
    # union runs whose faces differ by <= 1 px and that touch along the axis (anti-aliasing jitter)
    runs.sort(key=lambda r: (r[0], r[1], r[2]))
    parent = list(range(len(runs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    idx = {}
    for i, r in enumerate(runs):
        idx.setdefault((r[0], r[1]), []).append(i)
    for i, r in enumerate(runs):
        for dt in (-1, 0, 1):
            for db in (-1, 0, 1):
                for j in idx.get((r[0] + dt, r[1] + db), []):
                    if j > i and runs[j][2] <= r[3] + gap and r[2] <= runs[j][3] + gap:
                        parent[find(j)] = find(i)
    groups = {}
    for i in range(len(runs)):
        groups.setdefault(find(i), []).append(runs[i])
    out = []
    for g in groups.values():
        w = np.array([r[4] for r in g], float)
        t = int(round(_wmode([r[0] for r in g], w)))
        b = int(round(_wmode([r[1] for r in g], w)))
        s0, s1 = min(r[2] for r in g), max(r[3] for r in g)
        out.append([t, b, s0, s1, int(w.sum()), int(sum(r[5] for r in g))])
    return out


def _wmode(vals, w):
    acc = {}
    for v, k in zip(vals, w):
        acc[v] = acc.get(v, 0) + k
    return max(acc.items(), key=lambda kv: (kv[1], -kv[0]))[0]


def drop_ladders(runs):
    """Runs that share a stroke with similar runs on both sides, in chains of three or more (stair treads, hatching)."""
    n = len(runs)
    adj = [[] for _ in range(n)]
    order = sorted(range(n), key=lambda i: runs[i][0])
    tops = [runs[i][0] for i in order]
    import bisect
    for i in range(n):
        t, b, s0, s1 = runs[i][:4]
        lo = bisect.bisect_left(tops, b - 4)
        hi = bisect.bisect_right(tops, b)
        for k in range(lo, hi):
            j = order[k]
            if j == i:
                continue
            u = runs[j]
            ov = min(s1, u[3]) - max(s0, u[2])
            long_ = max(s1 - s0, u[3] - u[2])           # treads have about the same extent
            th_i, th_j = b - t, u[1] - u[0]
            if ov >= 0.6 * long_ and 0.7 <= th_i / max(1, th_j) <= 1.43:
                adj[i].append(j)
                adj[j].append(i)
    seen, bad = [False] * n, set()
    for i in range(n):
        if seen[i] or not adj[i]:
            continue
        comp, stack = [], [i]
        seen[i] = True
        while stack:
            k = stack.pop()
            comp.append(k)
            for j in adj[k]:
                if not seen[j]:
                    seen[j] = True
                    stack.append(j)
        if len(comp) >= 3:
            bad.update(comp)
    return [r for i, r in enumerate(runs) if i not in bad], len(bad)


def wall_thickness(runs):
    """(T, histogram) from runs at least 3x as long as thick: the thickest well-supported band thickness."""
    w = {}
    for t, b, s0, s1 in (r[:4] for r in runs):
        th = b - t + 1
        if s1 - s0 + 1 >= 3 * th:
            w[th] = w.get(th, 0) + (s1 - s0 + 1)
    if not w:
        return None, {}
    sm = {k: sum(w.get(k + d, 0) for d in (-1, 0, 1)) for k in w}
    top = max(sm.values())
    T = max(k for k, v in sm.items() if v >= 0.25 * top)
    # the face-to-face thickness at the peak (weighted mean within +-1)
    num = sum(w.get(k, 0) * k for k in range(T - 1, T + 2))
    den = sum(w.get(k, 0) for k in range(T - 1, T + 2))
    return num / max(1, den), dict(sorted(w.items()))


class Band:
    """A wall band: axis 'h' (faces are rows a0..a1, extent along x s0..s1) or 'v' (faces are columns)."""
    __slots__ = ("axis", "a0", "a1", "s0", "s1", "id", "free", "joint")

    def __init__(self, axis, a0, a1, s0, s1):
        self.axis, self.a0, self.a1, self.s0, self.s1 = axis, a0, a1, s0, s1
        self.id = None
        self.free = [True, True]          # ends that meet no other wall
        self.joint = [None, None]         # the perpendicular band a T-joint end stops at

    @property
    def th(self):
        return self.a1 - self.a0

    @property
    def length(self):
        return self.s1 - self.s0

    def rect(self):
        return [self.s0, self.a0, self.s1, self.a1] if self.axis == "h" else [self.a0, self.s0, self.a1, self.s1]

    def __repr__(self):
        return f"Band({self.axis} {self.rect()})"


def erase_text(m, items):
    """Remove the ink of OCR'd text from the dark mask (letters make short parallel strokes), except pixels on straight
    runs longer than the text box is high (a wall line under a label survives)."""
    dark = m["dark"].copy()
    H, W = dark.shape
    for _, box, _ in items or []:
        x0, y0 = max(0, int(box[0]) - 1), max(0, int(box[1]) - 1)
        x1, y1 = min(W, int(math.ceil(box[2])) + 2), min(H, int(math.ceil(box[3])) + 2)
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        sub = dark[y0:y1, x0:x1].astype(np.uint8)
        L = int(1.2 * min(x1 - x0, y1 - y0)) | 1
        keep = cv2.morphologyEx(sub, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (L, 1))) | \
            cv2.morphologyEx(sub, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, L)))
        dark[y0:y1, x0:x1] = keep.astype(bool)
    out = dict(m)
    out["dark"] = dark
    return out


def find_bands(m, minlen, skip=0):
    """Wall bands of both axes plus the wall thickness T."""
    dark = m["dark"]
    # wall faces are dark; column boxes inside walls are outlined in red; furniture drawn against a wall (orange) can
    # cover one face, so a band needs one dark or red face and may have an orange one
    strong = dark | m["red"]
    line = strong | m["orange"]
    H, W = dark.shape
    tmax = max(8, int(0.06 * min(H, W)))
    raw = {}
    T_ = lambda a: np.ascontiguousarray(a.T)
    for axis, f in (("h", lambda a: a), ("v", T_)):
        raw[axis] = runs_from_samples(band_samples(f(dark), minlen, tmax, line=f(line), strong=f(strong), skip=skip))
    kept, dropped = {}, 0
    for axis in raw:
        kept[axis], d = drop_ladders(raw[axis])
        dropped += d
    T, hist = wall_thickness(kept["h"] + kept["v"])
    return kept, T, hist, dropped


def solid_bands(m, minlen, T):
    """Second pass with T known: also single filled strokes 0.35 T .. 1.3 T thick (filled or blurred thin walls)."""
    dark = m["dark"]
    out = {}
    lo, hi = max(3, int(round(0.35 * T))), int(round(1.3 * T)) + 1
    for axis, mask in (("h", dark), ("v", np.ascontiguousarray(dark.T))):
        runs = runs_from_samples(band_samples(mask, minlen, hi, solid=(lo, hi)))
        out[axis], _ = drop_ladders(runs)
    return out


def _joinable(q, r, ft, T, ink=None):
    """Same faces (+- ft) and a gap along the line under 1.3 T, or under 3 T when the gap is drawn full of ink (a column
    box, hatching, a jamb line) rather than left white (a door or passage)."""
    if abs(q[0] - r[0]) > ft or abs(q[1] - r[1]) > ft:
        return False
    if r[2] <= q[3] + 1.3 * T and q[2] <= r[3] + 1.3 * T:
        return True
    if ink is None:
        return False
    a, z = (q[3], r[2]) if q[3] < r[2] else (r[3], q[2])
    if z - a > 3 * T or z - a <= 0:
        return False
    sub = ink[int(min(q[0], r[0])):int(max(q[1], r[1])) + 1, int(a) + 1:int(z)]
    return sub.size > 0 and sub.mean() >= 0.2


def _join(q, r):
    if r[3] - r[2] > q[3] - q[2]:
        q[0], q[1] = r[0], r[1]
    q[2], q[3] = min(q[2], r[2]), max(q[3], r[3])
    q[4] += r[4]
    q[5] += r[5]


def select_walls(runs, T, m=None):
    """Bands of wall thickness, merged along their line over join gaps, connected or long."""
    lo, hi = 0.35 * T, 1.3 * T + 1
    ft = max(2.0, 0.2 * T)                       # face tolerance for runs on one line (door stops, column outlines)
    bands = []
    for axis in ("h", "v"):
        ink = None if m is None else (m["ink"] if axis == "h" else np.ascontiguousarray(m["ink"].T))
        rs = [list(r) for r in runs[axis] if lo <= r[1] - r[0] + 1 <= hi and r[3] - r[2] + 1 >= max(4, 0.8 * T)]
        rs.sort(key=lambda r: (r[0], r[2]))
        # merge runs on the same faces (+- ft) over gaps < 1.3 T; the longer run's faces win; repeat until stable
        merged = []
        for r in rs:
            for q in merged:
                if _joinable(q, r, ft, T, ink):
                    _join(q, r)
                    break
            else:
                merged.append(r)
        changed = True
        while changed:
            changed = False
            for i in range(len(merged)):
                for j in range(i + 1, len(merged)):
                    q, r = merged[i], merged[j]
                    if q is not None and r is not None and _joinable(q, r, ft, T, ink):
                        _join(q, r)
                        merged[j] = None
                        changed = True
            merged = [q for q in merged if q is not None]
        for t, b, s0, s1, n, weak in merged:
            if weak > 0.5 * n and s1 - s0 + 1 < 4 * T:
                continue                          # mostly one orange face: furniture against a line, unless long
            bands.append(Band(axis, t, b, s0, s1))   # inclusive pixel edges, as plan_src.py: rows t..b -> [t, b]
    # drop bands nested in a thicker parallel band (inner face lines of the same wall)
    out = []
    for b in bands:
        if any(o is not b and o.axis == b.axis and o.a0 <= b.a0 + 1 and o.a1 >= b.a1 - 1 and o.th > b.th
               and o.s0 <= b.s0 + 2 and o.s1 >= b.s1 - 2 for o in bands):
            continue
        out.append(b)
    return out


def connect(bands, T, ink=None):
    """Snap band ends to perpendicular bands: T joints stop at the near face, L corners extend to the far face.
    Drops short bands that touch nothing (furniture, symbols)."""
    tol = max(2.0, 0.6 * T)
    hs = [b for b in bands if b.axis == "h"]
    vs = [b for b in bands if b.axis == "v"]
    links = {id(b): 0 for b in bands}

    def end_hits(b, perp):
        """For each end of b: (perp band, 'inside'|'near') when the end lies at or inside perp's span."""
        res = {0: None, 1: None}
        for o in perp:
            if not (o.s0 - tol <= b.a1 and o.s1 + tol >= b.a0):      # o must reach b's faces (span them, or end there)
                continue
            for e, pos in ((0, b.s0), (1, b.s1)):
                d_near = (o.a0 - pos) if e == 1 else (pos - o.a1)    # distance from the end to o's near face
                inside = o.a0 - tol <= pos <= o.a1 + tol
                filled = False
                if not inside and tol < d_near <= 2.5 * T and ink is not None:   # a column box drawn between them
                    s_lo, s_hi = (pos, o.a0) if e == 1 else (o.a1, pos)
                    q = [s_lo, b.a0, s_hi, b.a1] if b.axis == "h" else [b.a0, s_lo, b.a1, s_hi]
                    sub = ink[int(q[1]):int(q[3]) + 1, int(q[0]) + 1:int(q[2])]
                    filled = sub.size > 0 and sub.mean() >= 0.2
                if inside or 0 <= d_near <= tol or filled:
                    if res[e] is None:
                        res[e] = o
        return res

    hits = {id(b): end_hits(b, vs if b.axis == "h" else hs) for b in bands}
    for b in bands:
        for e in (0, 1):
            o = hits[id(b)][e]
            if o is None:
                continue
            b.free[e] = False
            links[id(b)] += 1
            links[id(o)] += 1
            # is o's end at b (an L corner)? then both extend to the far faces
            oe = None
            for k in (0, 1):
                if hits[id(o)][k] is b:
                    oe = k
            pos_b = b.s0 if e == 0 else b.s1
            if oe is not None:
                ends_at_o = (o.s0 if oe == 0 else o.s1)
                near_end = abs(ends_at_o - b.a0) <= tol + b.th or abs(ends_at_o - b.a1) <= tol + b.th
                if near_end:
                    if e == 0:
                        b.s0 = o.a0
                    else:
                        b.s1 = o.a1
                    continue
            # T joint: stop at the near face
            b.joint[e] = o
            if e == 0:
                b.s0 = o.a1 if pos_b >= o.a0 else b.s0
            else:
                b.s1 = o.a0 if pos_b <= o.a1 else b.s1
    out = []
    for b in bands:
        if b.s1 - b.s0 < 0.8 * T:
            continue
        if links[id(b)] == 0 and b.length < 6 * T:
            continue
        out.append(b)
    return dedupe(out, T)


def dedupe(bands, T):
    """Drop a band whose rectangle lies inside a bigger band's (a second detection of one wall, or the short cross band
    between a column outline and a door stop at a wall end)."""
    ft = max(2.0, 0.2 * T)
    out = []
    order = sorted(bands, key=lambda b: (-b.length * b.th, b.a0, b.s0))
    for b in order:
        r = b.rect()
        if any(all(o.rect()[k] <= r[k] + ft for k in (0, 1)) and all(o.rect()[k] >= r[k] - ft for k in (2, 3)) for o in out):
            continue
        out.append(b)
    # two parallel bands sharing a face line: a much thinner one is a furniture edge against the wall
    keep = []
    for b in out:
        thin = False
        for o in out:
            if o is b or o.axis != b.axis or b.th >= 0.7 * o.th:
                continue
            if min(abs(o.a1 - b.a0), abs(b.a1 - o.a0)) <= 3:
                ov = min(o.s1, b.s1) - max(o.s0, b.s0)
                if ov >= 0.5 * b.length:
                    thin = True
                    break
        if not thin:
            keep.append(b)
    return keep


def extend_exterior(walls, doors, windows, T, W, H):
    """Hand-trace convention for outer walls: an exterior wall that stops at a crossing wall whose far side is outside
    runs on to that wall's outer face (corners belong to both outer walls). Inner walls stop at the near face."""
    if not walls:
        return
    # every gap between wall ends counts as closed (an exterior door that was not recognised must not make the whole
    # house "outside"), and the wall mask grows by 0.6 T so small breaks (column boxes, blurred joins) are closed too
    mask = np.zeros((H, W), np.uint8)
    for r in [b.rect() for b in walls] + [_orect(d) for d in doors] + [_orect(w) for w in windows] + \
            [_orect(g) for g in gaps(walls, T)]:
        mask[max(0, int(r[1])):int(math.ceil(r[3])) + 1, max(0, int(r[0])):int(math.ceil(r[2])) + 1] = 1
    grow = max(1, int(math.ceil(0.6 * T)))
    mask = cv2.dilate(mask, np.ones((2 * grow + 1, 2 * grow + 1), np.uint8))
    n, lab = cv2.connectedComponents((1 - mask).astype(np.uint8), connectivity=4)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}

    def outside(x, y):
        if not (0 <= x < W and 0 <= y < H):
            return True
        return int(lab[int(y), int(x)]) in border
    d = grow + max(2.0, 0.5 * T)
    for b in walls:
        mid = (b.s0 + b.s1) / 2
        c = (b.a0 + b.a1) / 2
        pts = [(mid, b.a0 - d), (mid, b.a1 + d)] if b.axis == "h" else [(b.a0 - d, mid), (b.a1 + d, mid)]
        if not any(outside(*p) for p in pts):
            continue
        for e in (0, 1):
            o = b.joint[e]
            if o is None:
                continue
            far = o.a0 if e == 0 else o.a1
            beyond = far - d if e == 0 else far + d
            if outside(*((beyond, c) if b.axis == "h" else (c, beyond))):
                if e == 0:
                    b.s0 = min(b.s0, far)
                else:
                    b.s1 = max(b.s1, far)


# ------------------------------------------------------------------------------------------------ openings
def _count(mask, x0, y0, x1, y1):
    H, W = mask.shape
    x0, x1 = max(0, int(x0)), min(W, int(math.ceil(x1)))
    y0, y1 = max(0, int(y0)), min(H, int(math.ceil(y1)))
    if x1 <= x0 or y1 <= y0:
        return 0
    return int(mask[y0:y1, x0:x1].sum())


def _sub(mask, x0, y0, x1, y1):
    H, W = mask.shape
    x0, x1 = max(0, int(x0)), min(W, int(math.ceil(x1)))
    y0, y1 = max(0, int(y0)), min(H, int(math.ceil(y1)))
    return mask[y0:y1, x0:x1], x0, y0


# ------------------------------------------------------------------------------------------------ black-and-white plans
def is_mono(m, rgb):
    """True for a drawing whose ink carries no usable colour (a black-and-white print, a CAD export in black): door leaves
    and glazing cannot be told by colour, so openings are read by their shape (mono_openings)."""
    f = rgb.astype(np.int16)
    vivid = m["ink"] & ((f.max(2) - f.min(2)) >= 60)
    return bool(vivid.sum() < 0.02 * max(1, m["ink"].sum()))


def mono_split(m, rgb):
    """A black-and-white plan: walls are drawn in the blackest ink, door leaves, glazing and furniture usually in grey
    (a colour plan printed or exported in grey). Strokes whose darkest pixel is near black are walls ("dark"); the grey
    strokes become the leaf colour ("orange"), so the colour rules keep working; when every stroke is black (a pure
    black CAD export) nothing changes but the openings are read by shape (mono_openings). Changes m in place."""
    g = rgb.min(2)
    core = cv2.erode(g, np.ones((3, 3), np.uint8))               # a stroke's darkest pixel nearby (anti-aliased edges)
    black = m["ink"] & (core < 120)
    grey = m["ink"] & ~black
    if grey.sum() >= 0.15 * max(1, m["ink"].sum()):
        m["dark"] = black
        m["orange"] = grey
        m["blue"] = grey
        m["grey_split"] = True
    m["mono_shape"] = True


def _wall_mask(walls, shape, pad=1):
    wm = np.zeros(shape, bool)
    for b in walls:
        x0, y0, x1, y1 = b.rect()
        wm[max(0, int(y0) - pad):int(math.ceil(y1)) + pad, max(0, int(x0) - pad):int(math.ceil(x1)) + pad] = True
    return wm


def _arc_score(thin, hx, hy, ux, uy, vx, vy, r):
    """Share of a quarter arc (centre hinge, from direction u to direction v, radius r .. 0.8 r) that has ink within 2 px."""
    H, W = thin.shape
    hits = n = 0
    for k in range(3, 18):
        t = math.radians(5 * k)
        c, s_ = math.cos(t), math.sin(t)
        n += 1
        for rr in (r, 0.95 * r, 0.9 * r, 0.85 * r, 0.8 * r):
            x, y = int(round(hx + rr * (c * ux + s_ * vx))), int(round(hy + rr * (c * uy + s_ * vy)))
            if 2 <= x < W - 2 and 2 <= y < H - 2 and thin[y - 2:y + 3, x - 2:x + 3].any():
                hits += 1
                break
    return hits / max(1, n)


def mono_openings(gs, walls, m, T):
    """Doors, passages and windows of a black-and-white plan, by shape: a door is a gap 2 T .. 7 T with a quarter-circle
    swing drawn from one of its ends (or two half-width swings: a double door); a window is a gap whose wall faces are
    joined by two or more thin lines running along the wall (the glazing), and it becomes a wall piece with a window in it."""
    ink = m["ink"]
    thin = ink & ~_wall_mask(walls, ink.shape)
    doors, passages, windows = [], [], []
    for g in gs:
        L = g["s1"] - g["s0"]
        h = g["axis"] == "h"
        best = (0.0, None, None)
        if 2 * T <= L <= 7 * T:
            for sgn in (-1, 1):
                face = g["a0"] if sgn < 0 else g["a1"]
                for e in (0, 1):
                    along = g["s0"] if e == 0 else g["s1"]
                    du = 1 if e == 0 else -1                       # from the hinge towards the other jamb
                    if h:
                        hx, hy, ux, uy, vx, vy = along, face, du, 0, 0, sgn
                    else:
                        hx, hy, ux, uy, vx, vy = face, along, 0, du, sgn, 0
                    sc = _arc_score(thin, hx, hy, ux, uy, vx, vy, L)
                    if sc < 0.6:                                   # a double door: two half swings
                        sc2 = _arc_score(thin, hx, hy, ux, uy, vx, vy, L / 2)
                        if sc2 >= 0.6:
                            o = g["s1"] if e == 0 else g["s0"]
                            hx2, hy2 = (o, face) if h else (face, o)
                            sc = min(sc2, _arc_score(thin, hx2, hy2, -ux, -uy, vx, vy, L / 2))
                    if sc > best[0]:
                        best = (sc, sgn, e)
        if best[0] >= 0.6:
            g.update(side=best[1], hinge_end=best[2])
            doors.append(g)
            continue
        if L >= 1.5 * T:                                           # glazing: lines along the wall across the opening
            box = (g["s0"] + 0.15 * L, g["a0"] - 1, g["s1"] - 0.15 * L, g["a1"] + 1) if h else \
                  (g["a0"] - 1, g["s0"] + 0.15 * L, g["a1"] + 1, g["s1"] - 0.15 * L)
            sub, _, _ = _sub(ink, *box)
            if sub.size:
                cover = sub.mean(axis=1) if h else sub.mean(axis=0)
                lines = _runs1d(cover >= 0.7)[0]
                if len(lines) >= 2:
                    b = Band(g["axis"], g["a0"], g["a1"], g["s0"], g["s1"])
                    b.free = [False, False]
                    walls.append(b)
                    windows.append({"band": b, "s0": g["s0"], "s1": g["s1"], "a0": g["a0"], "a1": g["a1"], "axis": g["axis"]})
                    continue
        passages.append(g)
    return doors, passages, windows


def _glazed(mask, w):
    """A window span whose glazing is two or more lines running its whole length (furniture against a wall is not)."""
    if w["axis"] == "h":
        sub, _, _ = _sub(mask, w["s0"], w["a0"] + 1, w["s1"], w["a1"] - 1)
        cover = sub.mean(axis=1) if sub.size else np.zeros(0)
    else:
        sub, _, _ = _sub(mask, w["a0"] + 1, w["s0"], w["a1"] - 1, w["s1"])
        cover = sub.mean(axis=0) if sub.size else np.zeros(0)
    return len(_runs1d(cover >= 0.75)[0]) >= 2


def openings(gs, walls, m, T):
    """(doors, passages, windows): by colour, or by shape for a black-and-white plan (m["mono_shape"])."""
    if m.get("mono_shape"):
        d0, rest = classify_doors(gs, m, T) if m.get("grey_split") else ([], gs)   # grey leaves read like the colour ones
        w0 = [w for w in find_windows(walls, m, T) if _glazed(m["blue"], w)] if m.get("grey_split") else []   # grey glazing in a band
        doors, passages, windows = mono_openings(rest, walls, m, T)
        return d0 + doors, passages, w0 + windows
    doors, passages = classify_doors(gs, m, T)
    return doors, passages, find_windows(walls, m, T)


def prune_stubs(bands, gs, T):
    """Short bands (< 3 T) with an end that meets no wall and opens on no gap: legs of symbol boxes (sunshades,
    furniture), not walls. Returns the kept bands."""
    ends = {(id(g["band"]), g["end"]) for g in gs} | {(id(g["other"]), g["other_end"]) for g in gs if g["other_end"] is not None}
    out = []
    for b in bands:
        if b.length < 3 * T and any(b.free[e] and (id(b), e) not in ends for e in (0, 1)):
            continue
        out.append(b)
    return out


def drop_islands(bands, T):
    """Wall groups (bands within 2.5 T of each other) that do not reach the largest group, lie well inside its bounding
    box (2 T clear of every side) and are small (< 30 % of its length) are furniture drawn with double lines (a car),
    not walls."""
    n = len(bands)
    if n < 2:
        return bands
    rs = [b.rect() for b in bands]
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            a, b = rs[i], rs[j]
            g = 2.5 * T                       # blur and column boxes break walls by up to about 2 T
            if a[0] - g <= b[2] and b[0] - g <= a[2] and a[1] - g <= b[3] and b[1] - g <= a[3]:
                parent[find(i)] = find(j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    size = lambda g: sum(bands[i].length for i in g)
    main = max(groups.values(), key=size)
    box = _bbox([rs[i] for i in main])
    keep = set(main)
    for g in groups.values():
        if g is main:
            continue
        gb = _bbox([rs[i] for i in g])
        m2 = 2 * T                            # clear of the outline: a group on the outline is part of the house
        inside = gb[0] >= box[0] + m2 and gb[1] >= box[1] + m2 and gb[2] <= box[2] - m2 and gb[3] <= box[3] - m2
        if not inside or size(g) >= 0.3 * size(main):
            keep.update(g)
    return [b for i, b in enumerate(bands) if i in keep]


def gaps(bands, T):
    """Openings along each band's line: (band, end, other_band, start, stop) with the gap stop..start between the band's end
    and the next wall that covers the band's faces (collinear band or crossing band), 1.2 T .. 12 T long."""
    out = []
    for b in bands:
        for e in (0, 1):
            pos = b.s1 if e == 1 else b.s0
            best = None
            for o in bands:
                if o is b:
                    continue
                if o.axis == b.axis:
                    if abs(o.a0 - b.a0) > 0.5 * T or abs(o.a1 - b.a1) > 0.5 * T:
                        continue
                    d = (o.s0 - pos) if e == 1 else (pos - o.s1)
                    stop = o.s0 if e == 1 else o.s1
                else:
                    if not (o.s0 - 2 <= b.a0 and o.s1 + 2 >= b.a1):
                        continue
                    d = (o.a0 - pos) if e == 1 else (pos - o.a1)
                    stop = o.a0 if e == 1 else o.a1
                if 1.2 * T <= d <= 12 * T and (best is None or d < best[0]):
                    best = (d, o, stop)
            if best:
                a, z = (pos, best[2]) if e == 1 else (best[2], pos)
                col = best[1].axis == b.axis
                out.append({"band": b, "end": e, "other": best[1], "other_end": (1 - e) if col else None,
                            "s0": a, "s1": z, "a0": b.a0, "a1": b.a1, "axis": b.axis, "collinear": col})
    # one entry per opening (both ends of a collinear gap find it)
    uniq = {}
    for g in out:
        key = (g["axis"], round(g["a0"]), round(g["s0"]), round(g["s1"]))
        uniq.setdefault(key, g)
    return list(uniq.values())


def classify_doors(gs, m, T):
    """Gaps 2 T .. 7 T with orange/red ink beside them are doors; the rest are passages (beam candidates)."""
    leaf = m["orange"]
    doors, passages = [], []
    for g in gs:
        L = g["s1"] - g["s0"]
        h = g["axis"] == "h"
        sides = []
        for sgn in (-1, 1):
            if h:
                y0, y1 = (g["a0"] - L, g["a0"]) if sgn < 0 else (g["a1"], g["a1"] + L)
                box = (g["s0"], y0, g["s1"], y1)
            else:
                x0, x1 = (g["a0"] - L, g["a0"]) if sgn < 0 else (g["a1"], g["a1"] + L)
                box = (x0, g["s0"], x1, g["s1"])
            sides.append((_count(leaf, *box), sgn, box))
        inside = _count(leaf, *((g["s0"], g["a0"], g["s1"], g["a1"]) if h else (g["a0"], g["s0"], g["a1"], g["s1"])))
        best = max(sides, key=lambda s: s[0])
        if 2 * T <= L <= 7 * T and best[0] >= 0.8 * L:
            sub, ox, oy = _sub(leaf, *best[2])
            ys, xs = np.nonzero(sub)
            c_along = (xs.mean() + ox) if h else (ys.mean() + oy)
            hinge_end = 0 if abs(c_along - g["s0"]) < abs(c_along - g["s1"]) else 1
            g.update(side=best[1], hinge_end=hinge_end)
            doors.append(g)
        else:
            passages.append(g)
    return doors, passages


def find_windows(bands, m, T):
    """Blue spans inside wall bands, at least 1.5 T long (merged over gaps < 0.5 T)."""
    out = []
    blue = m["blue"]
    for b in bands:
        if b.axis == "h":
            sub, ox, _ = _sub(blue, b.s0, b.a0 + 1, b.s1, b.a1 - 1)
            prof = sub.sum(axis=0)
        else:
            sub, _, oy = _sub(blue, b.a0 + 1, b.s0, b.a1 - 1, b.s1)
            prof = sub.sum(axis=1)
            ox = oy
        on = prof >= 1
        st, en = _runs1d(on)
        spans = []
        for a, z in zip(st, en):
            if spans and a - spans[-1][1] <= 0.5 * T:
                spans[-1][1] = z
            else:
                spans.append([a, z])
        for a, z in spans:
            if z - a + 1 < 1.5 * T:
                continue
            seg = sub[:, a:z + 1] if b.axis == "h" else sub[a:z + 1, :]
            rows = (seg.sum(axis=1) > 0).sum() if b.axis == "h" else (seg.sum(axis=0) > 0).sum()
            if rows < 2:                      # glazing is drawn with two or more lines across the wall
                continue
            out.append({"band": b, "s0": ox + a, "s1": ox + z + 1, "a0": b.a0, "a1": b.a1, "axis": b.axis})
    return out


# ------------------------------------------------------------------------------------------------ OCR + text
FT_IN = re.compile(r"(\d{1,3})\s*['`´’]?\s*[.,]?\s*(\d{1,2}(?:\s*[½/]|\.5)?)?\s*(?:\"|”|'')?")
TAG = re.compile(r"^(C?B|[DWV])\s*-?\s*(\d{1,2})$", re.I)
SIZE = re.compile(r"(\d{1,3})\s*['`´’\"]?\s*[.,]?\s*(\d{1,2})?\s*([½/]|1/2)?\s*[\"”']*\s*[xX×*]\s*"
                  r"(\d{1,3})\s*['`´’\"]?\s*[.,]?\s*(\d{1,2})?\s*([½/]|1/2)?")
ONE_DIM = re.compile(r"^(\d{1,3})\s*['`´’]\s*[.,]?\s*(\d{1,2})?\s*([½/]|1/2)?\s*[\"”']*$")
SILL = re.compile(r"S\.?\s*L\.?\s*(\d{1,3})", re.I)
ROOM_WORDS = ["bedroom", "bed", "room", "living", "dining", "kitchen", "toilet", "bath", "wash", "area", "pooja", "puja",
              "verandah", "veranda", "balcony", "lobby", "passage", "store", "hall", "drawing", "porch", "utility",
              "master", "guest", "study", "office", "parking", "garage", "sitout", "basement", "family", "dress", "stair"]
ABBREV = {"M": "Master", "C": "Common", "G": "Guest", "MB": "Master Bedroom", "BR": "Bedroom"}


def ocr(rgb):
    """[(text, (x0, y0, x1, y1), confidence)] or None when no OCR engine is installed. Small plans are upscaled.
    Two passes, upright and turned a quarter (vertical tags such as V1 or B1 beside a wall, written dimensions along the
    side of the plan, small tags squeezed between lines are often read only one way); the passes are merged so each
    piece of text is listed once (de-duplicated by overlap, the more confident reading wins)."""
    passes = ocr_passes(rgb)
    return None if passes is None else dedupe_text(passes[0] + passes[1])


def ocr_passes(rgb):
    """(upright, turned) OCR readings in image pixels, or None without an OCR engine (see ocr())."""
    eng = PP.ocr_engine()
    if eng is None:
        return None
    k = 1.0
    if max(rgb.shape[:2]) < 1400:
        k = min(2.5, 1400 / max(rgb.shape[:2]))
    img = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC) if k != 1 else rgb
    Hk = img.shape[0]
    out, up = [], []
    for turned in (False, True):
        src = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE) if turned else img
        res, _ = eng(cv2.cvtColor(src, cv2.COLOR_RGB2BGR))
        for box, text, conf in res or []:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            if turned:      # rotated frame: x' = H - 1 - y, y' = x
                bx = (min(ys) / k, (Hk - 1 - max(xs)) / k, max(ys) / k, (Hk - 1 - min(xs)) / k)
                if bx[3] - bx[1] < bx[2] - bx[0] and len(str(text).strip()) > 3:
                    continue    # words running across the image read sideways: the upright pass reads them properly
                                # (short tags stay: a tag crossed by a line is sometimes read only this way)
            else:
                bx = (min(xs) / k, min(ys) / k, max(xs) / k, max(ys) / k)
                if bx[3] - bx[1] > 1.5 * (bx[2] - bx[0]) and len(str(text).strip()) > 2:
                    continue    # text running down the image read upright: left to the turned pass
            (out if turned else up).append((str(text).strip(), bx, float(conf)))
    return up, out


def _iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    i = w * h
    return i / min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))


def dedupe_text(items):
    """One reading per piece of text: boxes that overlap by half (of the smaller) are the same text; keep the more
    confident one, or the longer one when one reading is a part of the other ('BEDROOM' and 'BED')."""
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    keep = []
    for it in sorted(items, key=lambda t: -t[2]):
        dup = False
        for j, q in enumerate(keep):
            if _iou(it[1], q[1]) >= 0.5:
                a, b = norm(it[0]), norm(q[0])
                if len(a) > len(b) and b in a and it[2] >= q[2] - 0.15:
                    keep[j] = it
                dup = True
                break
        if not dup:
            keep.append(it)
    return sorted(keep, key=lambda t: (t[1][1], t[1][0]))


def _inch(whole, frac):
    v = float(whole or 0)
    if frac and frac.strip() in ("½", "/", "1/2"):
        v += 0.5
    return v


def parse_size(text):
    """(a_ft, b_ft) from '15'.3"x11'.0"' style text (OCR noise tolerated), else None."""
    t = text.replace(" ", "").replace("”", '"').replace("’", "'")
    mm = SIZE.search(t)
    if not mm:
        return None
    f1, i1, h1, f2, i2, h2 = mm.groups()
    try:
        a = float(f1) + _inch(i1, h1) / 12
        b = float(f2) + _inch(i2, h2) / 12
    except ValueError:
        return None
    if not (2 <= a <= 120 and 2 <= b <= 120):
        return None
    if (i1 and float(i1) >= 12) or (i2 and float(i2) >= 12):
        return None
    return a, b


def parse_dim(text):
    t = text.replace(" ", "").replace("”", '"').replace("’", "'")
    mm = ONE_DIM.match(t)
    if not mm or "'" not in t:
        return None
    f, i, h = mm.groups()
    if i and float(i) >= 12:
        return None
    v = float(f) + _inch(i, h) / 12
    return v if 3 <= v <= 300 else None


def room_name(text):
    """A display name from a label ('M.BEDROOM' -> 'Master Bedroom', 'WASHAREA' -> 'Wash Area'), or None."""
    t = re.sub(r"[^A-Za-z./& ]", "", text).strip(" .")
    if len(re.sub(r"[^A-Za-z]", "", t)) < 3:
        return None
    words = []
    for part in re.split(r"[ ]+", t):
        pre = re.match(r"^([A-Za-z]{1,2})\.(.+)$", part)
        if pre and pre.group(1).upper() in ABBREV:
            words.append(ABBREV[pre.group(1).upper()])
            part = pre.group(2)
        words.extend(_split_words(part.strip(".")))
    words = [w for w in words if w]
    name = " ".join(w if w in ("/", "&") else w.capitalize() for w in words)
    low = name.lower()
    if not any(w in low for w in ROOM_WORDS) and len(re.sub(r"[^a-z]", "", low)) < 4:
        return None
    return name[:80]


def _split_words(s):
    """Split run-together labels on known room words ('WASHAREA' -> ['WASH', 'AREA'])."""
    low = s.lower()
    if not low or low in ROOM_WORDS or "/" in low:
        return [p for p in re.split(r"(/)", s) if p]
    for w in sorted(ROOM_WORDS, key=len, reverse=True):
        if low.startswith(w) and len(low) > len(w):
            rest = _split_words(s[len(w):])
            if rest and all(r.lower() in ROOM_WORDS for r in rest):
                return [s[:len(w)]] + rest
    return [s]


def read_texts(items):
    """Sort OCR items into labels, sizes, tags, dims, sills."""
    out = {"labels": [], "sizes": [], "tags": [], "dims": [], "sills": [], "letters": []}
    for text, box, conf in items or []:
        if conf < 0.5:
            continue
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        compact = text.replace(" ", "")
        sl = SILL.search(compact)
        tg = TAG.match(re.split(r"[ sS]\.?[lL]", compact)[0]) if compact else None
        if tg:
            out["tags"].append({"tag": tg.group(1).upper() + tg.group(2), "c": (cx, cy), "box": box})
        if sl:
            out["sills"].append({"in": float(sl.group(1)), "c": (cx, cy), "box": box})
        if tg or sl:
            continue
        sz = parse_size(text)
        if sz:
            out["sizes"].append({"ft": sz, "text": text, "c": (cx, cy), "box": box})
            continue
        d = parse_dim(text)
        if d:
            out["dims"].append({"ft": d, "text": text, "c": (cx, cy), "box": box, "vertical": (box[3] - box[1]) > 1.5 * (box[2] - box[0])})
            continue
        if re.fullmatch(r"[A-Za-z]", compact):            # a single letter inside a symbol (F = fridge, N = north)
            out["letters"].append({"text": compact.upper(), "c": (cx, cy), "box": box})
            continue
        nm = room_name(text)
        if nm:
            out["labels"].append({"name": nm, "c": (cx, cy), "box": box, "h": box[3] - box[1]})
    # label lines stacked one under another (RAINWATER / STORAGE / TANK) are one label
    labels = sorted(out["labels"], key=lambda l: l["box"][1])
    merged = []
    for lb in labels:
        for q in merged:
            h = min(q["h"], lb["h"])
            if 0 <= lb["box"][1] - q["box"][3] <= 0.8 * h and abs(lb["c"][0] - q["c"][0]) <= 1.5 * h \
                    and abs(lb["h"] - q["h"]) <= 0.3 * h:
                q["name"] = (q["name"] + " " + lb["name"])[:80]
                q["box"] = (min(q["box"][0], lb["box"][0]), q["box"][1], max(q["box"][2], lb["box"][2]), lb["box"][3])
                q["c"] = ((q["box"][0] + q["box"][2]) / 2, (q["box"][1] + q["box"][3]) / 2)
                break
        else:
            merged.append(dict(lb))
    for lb in merged:
        lb["primary"] = any(w in lb["name"].lower() for w in ROOM_WORDS)
    out["labels"] = merged
    # a size printed right under a label belongs to it (closest pairs first, one size per label)
    pairs = []
    for i, s in enumerate(out["sizes"]):
        for j, lb in enumerate(out["labels"]):
            dx, dy = abs(s["c"][0] - lb["c"][0]), s["c"][1] - lb["c"][1]
            if 0 < dy < 3 * lb["h"] and dx < 0.5 * max(lb["box"][2] - lb["box"][0], s["box"][2] - s["box"][0]) + lb["h"]:
                pairs.append((math.hypot(dx, dy), i, j))
    si, sj = set(), set()
    for _, i, j in sorted(pairs):
        if i in si or j in sj:
            continue
        si.add(i)
        sj.add(j)
        out["labels"][j]["size"] = out["sizes"][i]["ft"]
        out["labels"][j]["size_text"] = out["sizes"][i]["text"]
    return out


def fmt_ft(ft):
    f = int(ft + 1e-6)
    inch = round((ft - f) * 12, 1)
    if inch >= 12:
        f, inch = f + 1, 0
    s = f"{inch:g}".replace(".5", "½")
    return f"{f}'{s}\""


# ------------------------------------------------------------------------------------------------ rooms
class Grid:
    """Cells between the edges of blocking rects (walls, doors, windows, beams); free cells flood into regions."""

    def __init__(self, blockers, W, H):
        xs = {0.0, float(W)}
        ys = {0.0, float(H)}
        for r in blockers:
            xs.update((float(r[0]), float(r[2])))
            ys.update((float(r[1]), float(r[3])))
        self.xs = np.array(sorted(v for v in xs if 0 <= v <= W))
        self.ys = np.array(sorted(v for v in ys if 0 <= v <= H))
        nx, ny = len(self.xs) - 1, len(self.ys) - 1
        self.block = np.zeros((ny, nx), bool)
        for r in blockers:
            i0, i1 = np.searchsorted(self.xs, r[0]), np.searchsorted(self.xs, r[2])
            j0, j1 = np.searchsorted(self.ys, r[1]), np.searchsorted(self.ys, r[3])
            self.block[j0:j1, i0:i1] = True

    def regions(self):
        from scipy import ndimage
        lab, n = ndimage.label(~self.block)
        border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
        return lab, n, border

    def cell_of(self, x, y):
        i = int(np.clip(np.searchsorted(self.xs, x) - 1, 0, len(self.xs) - 2))
        j = int(np.clip(np.searchsorted(self.ys, y) - 1, 0, len(self.ys) - 2))
        return j, i

    def rects(self, cells):
        """Rectangles covering a set of cells (bool array): maximal row strips, then equal strips stacked."""
        rows = []
        for j in range(cells.shape[0]):
            st, en = _runs1d(cells[j])
            rows.append([(int(a), int(z)) for a, z in zip(st, en)])
        out, open_ = [], {}
        for j, spans in enumerate(rows + [[]]):
            nxt = {}
            for sp in spans:
                if sp in open_:
                    nxt[sp] = open_.pop(sp)
                else:
                    nxt[sp] = j
            for (a, z), j0 in open_.items():
                out.append([float(self.xs[a]), float(self.ys[j0]), float(self.xs[z + 1]), float(self.ys[j])])
            open_ = nxt
        return out


def build_rooms(walls, doors, windows, passages, texts, m, T, W, H):
    """(rooms, beams): each room {name, rects, label, size?}; beams are passages used to separate labels.
    Free space is taken inside the walls' bounding box only (an exterior opening that was not recognised must not
    leak a room into the outside)."""
    house = _bbox([b.rect() for b in walls]) if walls else [0, 0, W, H]
    blockers = [b.rect() for b in walls] + [_orect(d) for d in doors] + [_orect(w) for w in windows]
    frame = [[0, 0, W, house[1]], [0, house[3], W, H], [0, 0, house[0], H], [house[2], 0, W, H]]
    labels = [lb for lb in (texts["labels"] if texts else [])]
    inside = [house[0] < lb["c"][0] < house[2] and house[1] < lb["c"][1] < house[3] for lb in labels]
    beams = []
    cand = sorted(passages, key=lambda g: g["s1"] - g["s0"])

    def solve(extra):
        grid = Grid(blockers + frame + [_orect(g) for g in extra], W, H)
        lab, n, _ = grid.regions()
        where = {}
        for k, lb in enumerate(labels):
            if inside[k]:
                j, i = grid.cell_of(*lb["c"])
                where.setdefault(int(lab[j, i]), []).append(k)
        return grid, lab, n, where

    crowd = lambda wh: sum(len(v) - 1 for r, v in wh.items() if r and len(v) > 1)
    grid, lab, n, where = solve(beams)
    for g in cand:                                  # shortest gaps first; keep one only if it separates labels
        if not crowd(where):
            break
        trial = solve(beams + [g])
        if crowd(trial[3]) < crowd(where):
            beams.append(g)
            grid, lab, n, where = trial
    # cells touching the house frame (exterior strips inside the bounding box)
    bj0, bi0 = grid.cell_of(house[0] + 0.5, house[1] + 0.5)
    bj1, bi1 = grid.cell_of(house[2] - 0.5, house[3] - 0.5)
    edge = set(np.unique(np.concatenate([lab[bj0, bi0:bi1 + 1], lab[bj1, bi0:bi1 + 1], lab[bj0:bj1 + 1, bi0],
                                         lab[bj0:bj1 + 1, bi1]]))) - {0}
    rooms = []
    min_area = (7 * T) ** 2
    used = set()
    for r in range(1, n + 1):
        cells = lab == r
        ks = where.get(r, [])
        if not ks:
            rects = grid.rects(cells)
            if r in edge or sum((q[2] - q[0]) * (q[3] - q[1]) for q in rects) < min_area or min(_bbox_wh(rects)) < 3 * T:
                continue
            big = max(rects, key=lambda q: (q[2] - q[0]) * (q[3] - q[1]))
            rooms.append({"name": None, "rects": rects, "label": [(big[0] + big[2]) / 2, (big[1] + big[3]) / 2], "size": None})
            continue
        used.update(ks)
        if any(labels[k]["primary"] for k in ks):    # a room word (BEDROOM) beats other text (RAINWATER TANK)
            ks = [k for k in ks if labels[k]["primary"]]
        parts = [cells] if len(ks) == 1 else split_cells(grid, cells, [labels[k]["c"] for k in ks])
        for k, part in zip(ks, parts):
            if not part.any():
                continue
            lb = labels[k]
            rooms.append({"name": lb["name"], "rects": grid.rects(part), "label": list(lb["c"]), "size": lb.get("size"),
                          "size_text": lb.get("size_text"), "shared": len(ks) > 1, "edge": r in edge,
                          "label_box": lb["box"]})
    # a labelled region on the house frame (an open yard drawn with single lines): clip it to the ink around its label
    for r in rooms:
        if r.get("name") and r.get("edge"):
            box = ink_box(m, {"c": r["label"], "box": r["label_box"]}, T, W, H, blockers, 1e18)
            if box:
                clipped = [[max(q[0], box[0]), max(q[1], box[1]), min(q[2], box[2]), min(q[3], box[3])] for q in r["rects"]]
                clipped = [q for q in clipped if q[2] - q[0] > 1 and q[3] - q[1] > 1]
                if clipped:
                    r["rects"] = clipped
    # labels outside the house box: the ink-bounded box around them (verandah drawn with single lines)
    hw, hh = house[2] - house[0], house[3] - house[1]
    for k, lb in enumerate(labels):
        if k in used or inside[k] or not walls:
            continue
        box = ink_box(m, lb, T, W, H, blockers, 0.5 * hw * hh)
        touches = box and any(abs(box[i] - v) <= 1 for i, v in ((0, house[2]), (2, house[0]), (1, house[3]), (3, house[1])))
        if box and touches:
            rooms.append({"name": lb["name"], "rects": [box], "label": list(lb["c"]), "size": lb.get("size"),
                          "size_text": lb.get("size_text"), "open": True})
    return rooms, beams


def split_cells(grid, cells, seeds):
    """Split a region's cells between labels: each cell goes to the label nearest along paths through the region."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    js, is_ = np.nonzero(cells)
    idx = -np.ones(cells.shape, int)
    idx[js, is_] = np.arange(len(js))
    cx = (grid.xs[:-1] + grid.xs[1:]) / 2
    cy = (grid.ys[:-1] + grid.ys[1:]) / 2
    a, b, w = [], [], []
    for dj, di in ((0, 1), (1, 0)):
        j2, i2 = js + dj, is_ + di
        ok = (j2 < cells.shape[0]) & (i2 < cells.shape[1])
        ok[ok] = cells[j2[ok], i2[ok]]
        a.append(idx[js[ok], is_[ok]])
        b.append(idx[j2[ok], i2[ok]])
        w.append(np.hypot(cx[i2[ok]] - cx[is_[ok]], cy[j2[ok]] - cy[js[ok]]) + 1e-6)
    a, b, w = np.concatenate(a), np.concatenate(b), np.concatenate(w)
    g = coo_matrix((w, (a, b)), shape=(len(js), len(js))).tocsr()
    src = [int(idx[grid.cell_of(*c)]) for c in seeds]
    dist = dijkstra(g, directed=False, indices=src)
    owner = np.argmin(dist, axis=0)
    parts = []
    for k in range(len(seeds)):
        p = np.zeros(cells.shape, bool)
        sel = owner == k
        p[js[sel], is_[sel]] = True
        parts.append(p)
    return parts


def ink_box(m, lb, T, W, H, rects, limit):
    """Bounding box of the free area around a label, bounded by ink and the given wall/door/window rects; None when it
    reaches the image border, is larger than `limit` px^2, is not fairly rectangular, or is too thin. Sides within
    1.5 T of a wall face snap onto it (rooms start at wall faces)."""
    block = m["ink"].copy()
    for r in rects:
        block[max(0, int(r[1])):int(math.ceil(r[3])) + 1, max(0, int(r[0])):int(math.ceil(r[2])) + 1] = True
    x0, y0, x1, y1 = [int(round(v)) for v in lb["box"]]
    block[max(0, y0 - 2):y1 + 3, max(0, x0 - 2):x1 + 3] = False       # the label itself
    free = (~block).astype(np.uint8)
    seed = (int(np.clip(lb["c"][0], 0, W - 1)), int(np.clip(lb["c"][1], 0, H - 1)))
    if not free[seed[1], seed[0]]:
        return None
    n, lab, stats, _ = cv2.connectedComponentsWithStats(free, connectivity=4)
    bx, by, bw, bh, area = stats[lab[seed[1], seed[0]]]
    if bx <= 0 or by <= 0 or bx + bw >= W or by + bh >= H:
        return None
    if bw * bh > limit or area < 0.6 * bw * bh or min(bw, bh) < 3 * T:
        return None
    box = [float(bx), float(by), float(bx + bw - 1), float(by + bh - 1)]
    for i, face, lo, hi in ((0, 2, 1, 3), (2, 0, 1, 3), (1, 3, 0, 2), (3, 1, 0, 2)):
        best = None
        for r in rects:
            if r[hi] < box[lo] or r[lo] > box[hi]:
                continue
            d = abs(r[face] - box[i])
            if d <= 1.5 * T and (best is None or d < best[0]):
                best = (d, float(r[face]))
        if best:
            box[i] = best[1]
    return box if box[2] > box[0] and box[3] > box[1] else None


def _orect(g):
    return [g["s0"], g["a0"], g["s1"], g["a1"]] if g["axis"] == "h" else [g["a0"], g["s0"], g["a1"], g["s1"]]


def _bbox(rects):
    return [min(q[0] for q in rects), min(q[1] for q in rects), max(q[2] for q in rects), max(q[3] for q in rects)]


def _bbox_wh(rects):
    b = _bbox(rects)
    return b[2] - b[0], b[3] - b[1]


# ------------------------------------------------------------------------------------------------ scale
def dimension_lines(m, texts):
    """[(px_per_m, ft, length_px)] for written dimensions (32'3") whose dimension line can be measured: the straight
    line (yellow, else dark) running under or through the text, between the nearest end ticks on either side of it."""
    out = []
    if not texts:
        return out
    H, W = m["ink"].shape
    for d in texts["dims"]:
        x0, y0, x1, y1 = d["box"]
        vert = d["vertical"]
        for mask in (m["yellow"], m["dark"]):
            M = np.ascontiguousarray(mask.T) if vert else mask
            gapk = max(3, int(0.3 * ((x1 - x0) if vert else (y1 - y0)))) | 1     # a crossing line breaks the run
            M = cv2.morphologyEx(M.astype(np.uint8), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (gapk, 1)))
            cx, cy = ((y0 + y1) / 2, (x0 + x1) / 2) if vert else ((x0 + x1) / 2, (y0 + y1) / 2)
            th = (x1 - x0) if vert else (y1 - y0)                 # text height
            tw = (y1 - y0) if vert else (x1 - x0)
            HH, WW = M.shape
            best = None
            for row in range(max(0, int(cy - 2.5 * th)), min(HH, int(cy + 2.5 * th) + 1)):
                st, en = _runs1d(M[row])
                for a, z in zip(st, en):
                    if a <= cx <= z and z - a >= 2 * tw and (best is None or abs(row - cy) < abs(best[0] - cy)):
                        best = (row, a, z)
            if not best:
                continue
            row, a, z = best
            reach = max(2, int(0.25 * th))                       # a tick crosses the line by at least this much
            lo, hi = max(0, row - 3 * reach), min(HH, row + 3 * reach + 1)
            col = (M[lo:row - 1].sum(axis=0) >= reach) | (M[row + 2:hi].sum(axis=0) >= reach)
            ticks = [x for x in range(a, z + 1) if col[x]]
            left = [x for x in ticks if x < cx - tw / 2]
            right = [x for x in ticks if x > cx + tw / 2]
            if not left or not right:
                continue
            L = min(right) - max(left)
            if L >= 2 * tw:
                out.append((L / (d["ft"] * 0.3048), d["ft"], L))
            break
    return out


def estimate_scale(rooms, texts, walls, T, override=None, m=None):
    """(px_per_m, source, detail). See the module docstring for the order."""
    if override:
        return float(override), "given", {}
    votes = []
    for r in rooms:
        if not r.get("size") or r.get("shared"):
            continue
        a, b = (v * 0.3048 for v in r["size"])
        bb = _bbox(r["rects"])
        fill = sum((q[2] - q[0]) * (q[3] - q[1]) for q in r["rects"]) / max(1e-9, (bb[2] - bb[0]) * (bb[3] - bb[1]))
        # a near-rectangular room: its bounding box; an L-shaped one: the part that holds the label
        q = bb if fill >= 0.85 else next((q for q in r["rects"] if q[0] <= r["label"][0] <= q[2] and q[1] <= r["label"][1] <= q[3]), bb)
        w, h = q[2] - q[0], q[3] - q[1]
        for (sx, sy) in ((w / a, h / b), (w / b, h / a)):
            if abs(sx - sy) / max(sx, sy) <= 0.04:
                votes.append(((sx + sy) / 2, r["name"]))
                break
    dims = dimension_lines(m, texts) if m is not None else []
    if len(votes) >= 2:
        vals = np.array([v for v, _ in votes])
        med = float(np.median(vals))
        agree = [v for v in vals if abs(v - med) / med <= 0.04]
        if len(agree) >= 2:
            ppm = float(np.mean(agree))
            return ppm, "room sizes", {"rooms": [n for v, n in votes if abs(v - med) / med <= 0.04],
                                       "spread": round(float(np.ptp(agree) / med), 4),
                                       "dimension_lines": [round(v[0], 2) for v in dims]}
    sane = lambda ppm: abs(ppm * DEFAULT_WALL_M - T) / T < 0.6           # walls 0.1 .. 0.4 m thick
    dims = [v for v in dims if sane(v[0])]
    if dims:
        best = max(dims, key=lambda v: v[2])                              # the longest measured dimension line
        return best[0], "dimension line", {"text_ft": round(best[1], 3), "length_px": int(best[2]), "lines": len(dims)}
    if len(votes) == 1 and sane(votes[0][0]):
        return votes[0][0], "room size", {"rooms": [votes[0][1]]}
    return T / DEFAULT_WALL_M, "wall thickness", {"assumed_wall_m": DEFAULT_WALL_M}


# ------------------------------------------------------------------------------------------------ confidence
SCALE_TRUST = {"given": (1.0, "given"), "room sizes": (1.0, "high"), "dimension line": (0.75, "medium"),
               "room size": (0.4, "low"), "wall thickness": (0.25, "low")}


def confidence(walls, rooms, texts, scale_source, ppm, T, prep, ocr_on):
    """{score 0..1, level, needs_manual, reasons, parts}: how far to trust the draft, from what the tracer can check
    itself (no ground truth): enough connected walls, labelled rooms, where the scale came from, whether the written room
    sizes agree with the detected rooms at that scale, and (photos) how well the image could be straightened.
    Calibrated on tools/test_auto_trace_photo.py (docs/auto-trace-photos.md): it flags bad drafts, it does not prove a
    good one right."""
    parts, reasons = {}, []
    nw = len(walls)
    parts["walls"] = min(1.0, nw / 12)
    if nw < 12:
        reasons.append(f"only {nw} wall pieces found")
    free = sum(b.free.count(True) for b in walls) / max(1, 2 * nw)
    parts["joins"] = float(np.clip(1.2 - 1.5 * free, 0, 1))
    if free > 0.35:
        reasons.append(f"{free:.0%} of wall ends meet no other wall (broken or missed walls)")
    named = sum(1 for r in rooms if r.get("name"))
    if ocr_on:
        parts["rooms"] = min(1.0, named / 4)
        if named < 4:
            reasons.append(f"only {named} room names read")
    else:
        parts["rooms"] = 0.5 * min(1.0, len(rooms) / 4)
        reasons.append("no OCR: rooms unnamed")
    st, sc = SCALE_TRUST.get(scale_source, (0.25, "low"))
    parts["scale"] = st
    if sc == "low":
        reasons.append(f"scale from {scale_source} only: check it with the Scale tool, or give one known length")
    # written sizes vs the rooms found, at the chosen scale
    chk = ok = 0
    for r in rooms:
        if not r.get("size") or r.get("shared") or not r.get("rects"):
            continue
        bb = _bbox(r["rects"])
        w, h = (bb[2] - bb[0]) / ppm, (bb[3] - bb[1]) / ppm
        a, b = (v * 0.3048 for v in r["size"])
        chk += 1
        ok += any(abs(x - p) / p <= 0.08 and abs(y - q) / q <= 0.08 for (x, y), (p, q) in (((w, h), (a, b)), ((w, h), (b, a))))
    if chk:
        parts["sizes"] = ok / chk
        if ok / chk < 0.5:
            reasons.append(f"only {ok} of {chk} written room sizes match the rooms found")
    else:
        parts["sizes"] = 0.3
        reasons.append("no written room size to check the rooms against")
    img = 1.0
    if T < 4.5:
        img = min(img, 0.4)
        reasons.append(f"walls only {T:.1f} px thick: the image is too small or blurred")
    if prep is not None and prep.photo:
        inf = prep.info
        if not inf.get("page", {}).get("found"):
            img = min(img, 0.75)
        if inf.get("perspective", {}).get("source") in ("none", None):
            img = min(img, 0.4)
            reasons.append("the perspective could not be corrected")
        up = inf.get("resample", {}).get("factor", 1)
        if up > 1.6:
            img = min(img, 0.75 if up <= 2.2 else 0.5)
            reasons.append(f"low-resolution photo (upscaled {up:.1f}x)")
    parts["image"] = img
    W_ = {"walls": 0.22, "joins": 0.18, "rooms": 0.15, "scale": 0.15, "sizes": 0.2, "image": 0.1}
    score = sum(W_[k] * parts[k] for k in W_)
    if nw < 4:
        score = min(score, 0.15)
    if sc == "low":                               # a wrong scale makes every room the wrong size: fix it first
        score = min(score, 0.5)
    if chk >= 2 and ok / chk < 0.5:               # the written sizes disagree with the rooms: geometry or scale is off
        score = min(score, 0.5)
    score = round(float(score), 2)
    level = "usable draft" if score >= 0.75 else "review carefully" if score >= 0.55 else "needs manual"
    return {"score": score, "level": level, "needs_manual": score < 0.55, "scale_confidence": sc, "reasons": reasons,
            "parts": {k: round(float(v), 2) for k, v in parts.items()}}


# ------------------------------------------------------------------------------------------------ main
def known_scale(known_dim, prep):
    """px/m in the working frame from {"a": [x, y], "b": [x, y], "m": metres} given in input-image pixels."""
    try:
        a, b, mtr = known_dim["a"], known_dim["b"], float(known_dim["m"])
        pa, pb = prep.to_work([a, b])
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise ValueError(f"known_dim needs a, b (image points) and m (metres): {e}")
    d = float(np.hypot(*(pb - pa)))
    if not (mtr > 0 and math.isfinite(mtr) and d >= 10):
        raise ValueError("known_dim: the two points must be at least 10 px apart and the length positive")
    return d / mtr


def trace(src, px_per_m=None, use_ocr=True, log=None, known_dim=None, mode=None):
    """plan_src.json document and a report dict for an image path or bytes.
    Photos are straightened first (tools/plan_photo.py; mode None = decide, 'scan' or 'photo' to force); the draft's
    pixels are then those of the working image (debug["rgb"], report["photo"]["H"] maps input pixels to it).
    px_per_m is in working pixels; known_dim = {"a": [x, y], "b": [x, y], "m": metres} in input pixels is the easier way
    to give the scale for a photo (one known length on the plan)."""
    t0 = time.time()
    rgb0, inp = PI.load(src)                 # a PDF page or a drawn DXF; None for an image file
    if rgb0 is None:
        rgb0 = load_rgb(src)
    if inp["kind"] == "dxf":
        mode = "scan"                        # drawn here, square to the page: never a photo
    prep = PP.prepare(rgb0, use_ocr=use_ocr, force=mode)
    rgb = prep.rgb
    given = None
    if px_per_m:
        given = "px_per_m"
    elif inp.get("px_per_m"):
        px_per_m, given = inp["px_per_m"], "dxf"
    elif known_dim:
        px_per_m, given = known_scale(known_dim, prep), "known_dim"
    H, W = rgb.shape[:2]
    m0 = colours(rgb)
    mono = prep.photo and mono_fallback(m0, rgb)
    if not prep.photo and is_mono(m0, rgb):
        mono_split(m0, rgb)
    passes = ocr_passes(rgb) if use_ocr else None
    items = dedupe_text(passes[0] + passes[1]) if passes else None
    texts = read_texts(items) if items is not None else None
    # erase only the upright readings: the turned pass also "reads" wall stubs and hatching as text, and erasing
    # those boxes cuts the walls running across them
    m = erase_text(m0, passes[0] if passes else None)
    minlen0 = max(8, int(round(0.011 * min(H, W))))
    runs, T, hist, ladders = find_bands(m, minlen0)
    report = {"tool": VERSION, "image": {"w": W, "h": H}, "warnings": []}
    if not T:
        report["warnings"].append("no wall bands found: is this a floor plan with double-line walls?")
        T = max(6.0, 0.012 * min(H, W))
        runs = {"h": [], "v": []}
    # second pass with a minimum run of about one wall thickness (short stubs, column sides), plus solid bars
    minlen = max(5, int(round(0.8 * T)))
    runs2, _, _, _ = find_bands(m, min(minlen, minlen0), skip=int(1.15 * T) + 1)
    solid = solid_bands(m, max(minlen, int(2 * T)), T)
    allruns = {a: runs2[a] + solid[a] for a in ("h", "v")}
    walls = connect(select_walls(allruns, T, m), T, m["ink"])
    walls = drop_islands(prune_stubs(walls, gaps(walls, T), T), T)
    gs = gaps(walls, T)
    doors, passages, windows = openings(gs, walls, m, T)
    extend_exterior(walls, doors, windows, T, W, H)
    if items is None:
        report["warnings"].append("OCR not available (pip install rapidocr-onnxruntime): generic room names, scale from walls"
                                  if use_ocr else "OCR off: generic room names")
    rooms, beams = build_rooms(walls, doors, windows, passages, texts, m, T, W, H)
    ppm, how, detail = estimate_scale(rooms, texts, walls, T, px_per_m, m0)
    report.update(wall_thickness_px=round(T, 2), thickness_hist=hist, ladder_runs_dropped=ladders, minlen=minlen,
                  scale={"px_per_m": round(ppm, 4), "source": how, **detail},
                  wall_thickness_m=round(T / ppm, 3))
    if how == "wall thickness":
        report["warnings"].append(f"scale guessed from the wall thickness ({detail.get('assumed_wall_m')} m walls, "
                                  "often 5-10 % off): set it with the editor's Scale tool")
    doc = to_doc(walls, doors, windows, rooms, beams, texts, ppm, T, W, H, src)
    enclose(doc, m, T, ppm, W, H, report)
    det = SY.detect(rgb, m, T, doc, texts, items)
    inner = walls_in_symbols(walls, det, T, doc)
    if inner:                       # a wardrobe or stair outline taken for a wall: drop it, then rooms again
        walls = [b for b in walls if b not in inner]
        gs = gaps(walls, T)
        doors, passages, windows = openings(gs, walls, m, T)
        extend_exterior(walls, doors, windows, T, W, H)
        rooms, beams = build_rooms(walls, doors, windows, passages, texts, m, T, W, H)
        doc = to_doc(walls, doors, windows, rooms, beams, texts, ppm, T, W, H, src)
        enclose(doc, m, T, ppm, W, H, report)
        det = SY.detect(rgb, m, T, doc, texts, items)
        report["walls_in_symbols"] = [[round(v, 1) for v in b.rect()] for b in inner]
    name_passages(doc)
    SY.apply(doc, det, W, H)
    report["stair_access"] = stair_access(doc, ppm)
    report["stair_links"] = link_stairs(doc, ppm, W, H)
    report["counts"] = {k: len(doc[k]) for k in ("walls", "doors", "windows", "rooms", "headers", "columns", "stairs",
                                                   "furniture", "projections")}
    report["captured"] = SY.checklist(doc, det)
    report["symbols"] = {"show_at": SY.SHOW,
                         "low_confidence": [dict(kind=k, **{kk: vv for kk, vv in d.items() if kk in ("type", "rect", "conf", "why", "from")})
                                            for k in ("columns", "stairs", "projections", "furniture") for d in det[k] if d["conf"] < SY.SHOW],
                         "furniture": [{kk: f[kk] for kk in ("type", "room", "conf", "why") if kk in f} for f in det["furniture"]],
                         "stairs": [{kk: f[kk] for kk in ("rect", "from", "treads", "conf", "direction_from", "step_m")} for f in det["stairs"]]}
    report["confidence"] = confidence(walls, rooms, texts, how, ppm, T, prep, items is not None)
    report["scale"]["confidence"] = report["confidence"]["scale_confidence"]
    if report["confidence"]["needs_manual"]:
        report["warnings"].append("low confidence: review carefully, or trace by hand in the editor")
    if prep.photo:
        report["photo"] = prep.info
        report["photo"]["colour"] = "none: walls from the darkest ink, door leaves from light-grey ink" if mono else "used"
        report["warnings"] += [f"photo: {n}" for n in prep.info["notes"]]
    if given:
        report["scale"]["given_as"] = given
    if given == "dxf":
        report["scale"]["source"] = "dxf"
        report["scale"]["units"] = inp["units"]
    if inp["kind"] != "raster":
        report["input"] = {k: v for k, v in inp.items() if k != "warnings"}
        report["warnings"] = [f"{inp['kind']}: {w}" for w in inp.get("warnings", [])] + report["warnings"]
    report["seconds"] = round(time.time() - t0, 2)
    errs = P.validate(doc)
    if errs:
        raise RuntimeError("auto_trace produced an invalid document: " + "; ".join(errs[:5]))
    return doc, report, {"walls": walls, "doors": doors, "windows": windows, "beams": beams, "texts": texts, "T": T,
                         "rgb": rgb, "prep": prep, "items": items, "symbols": det}


def _assembly(st):
    """The flight and its landing as one box: [x0, y0, x1, y1]."""
    rs = [r["rect"] for r in st["runs"]]
    return [min(q[0] for q in rs), min(q[1] for q in rs), max(q[2] for q in rs), max(q[3] for q in rs)]


def _end_strip(box, side, depth):
    """The strip just beyond one end of the stair box (side n/s/e/w), `depth` px deep."""
    x0, y0, x1, y1 = box
    return {"n": [x0, y0 - depth, x1, y0], "s": [x0, y1, x1, y1 + depth],
            "w": [x0 - depth, y0, x0, y1], "e": [x1, y0, x1 + depth, y1]}[side]


def _grow(box, side, d):
    """The box with one side moved outward by d (negative: inward)."""
    x0, y0, x1, y1 = box
    return [x0 - d if side == "w" else x0, y0 - d if side == "n" else y0, x1 + d if side == "e" else x1, y1 + d if side == "s" else y1]


def _cover(strip, rects):
    a = max(1e-9, (strip[2] - strip[0]) * (strip[3] - strip[1]))
    return sum(max(0.0, min(strip[2], q[2]) - max(strip[0], q[0])) * max(0.0, min(strip[3], q[3]) - max(strip[1], q[1]))
               for q in rects) / a


OPEN_AIR = re.compile(r"verand|porch|sit ?out|balcon|terrace|garden|lawn|park|open|court|yard|wash|utility|o\.?t\.?s", re.I)


def stair_access(doc, ppm, report=None):
    """Real-world check of every flight's direction: you walk onto a stair at its foot, so the foot must open onto floor (a room,
    a verandah, the open ground), not onto a wall. A drawn arrow can point from a sealed landing (a dog-leg: the arrow marks
    the upper flight, which returns over the lower one); then the lower flight starts at the open end and rises toward
    the landing. When both ends are sealed nothing is changed and the stair is reported. Returns what was changed."""
    notes = []
    walls = [w["rect"] for w in doc["walls"]]
    for st in doc.get("stairs", []):
        run = next((r for r in st["runs"] if r["id"] == "flight"), None)
        if not run:
            continue
        box = _assembly(st)
        opp = {"n": "s", "s": "n", "e": "w", "w": "e"}
        foot, top = run["from"], opp[run["from"]]
        # the foot end of the whole box: where the flight starts, plus the landing if it lies there
        sealed = {}
        for side in (foot, top):
            strip = _end_strip(box, side, max(6.0, 0.15 * ppm))
            sealed[side] = _cover(strip, walls) >= 0.5
        if sealed[foot] and not sealed[top]:
            run["from"] = top
            for r in st["runs"]:
                r["from"] = top
            notes.append({"stair": st["id"], "flipped": True, "now_from": top, "why": "foot end faced a wall, the other end is open"})
        elif sealed[foot] and sealed[top]:
            notes.append({"stair": st["id"], "flipped": False, "why": "both ends face walls: no way onto the stair is drawn"})
        # inside = a stair of the house, not steps in the open: walled along both long sides (a stair room), or walled
        # along one side and standing in a room (an open-sided stair against a wall of the living or dining room)
        x0, y0, x1, y1 = box
        sides = ("n", "s") if run["from"] in "ew" else ("e", "w")
        cov = [_cover(_end_strip(_grow(box, sd, -0.05 * ppm), sd, 0.2 * ppm), walls) for sd in sides]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        in_room = any(q[0] <= cx <= q[2] and q[1] <= cy <= q[3] for r in doc.get("rooms", []) if not OPEN_AIR.search(r.get("name", ""))
                      for q in r["rects"])
        st["inside"] = bool(min(cov) >= 0.4 or (max(cov) >= 0.4 and in_room))
    return notes


def link_stairs(doc, ppm, W, H, reach=0.6):
    """Each end of a stair box meets a room: when a strip of at most `reach` m (a step kerb, the 12 in. rim of a verandah) lies
    between the room and the stair, the room grows over the strip so the stair opens onto it. A wall between them stops it.
    Returns what was joined."""
    done = []
    tol = 4.0                                        # a wall that only grazes the strip's edge does not block it
    for st in doc.get("stairs", []):
        box = _assembly(st)
        x0, y0, x1, y1 = box
        for side in ("n", "s", "e", "w"):
            for room in doc["rooms"]:
                for q in list(room["rects"]):
                    if side == "w":
                        gap, ov, span = x0 - q[2], min(y1, q[3]) - max(y0, q[1]), y1 - y0
                        strip = [q[2], max(y0, q[1]), x0, min(y1, q[3])]
                    elif side == "e":
                        gap, ov, span = q[0] - x1, min(y1, q[3]) - max(y0, q[1]), y1 - y0
                        strip = [x1, max(y0, q[1]), q[0], min(y1, q[3])]
                    elif side == "n":
                        gap, ov, span = y0 - q[3], min(x1, q[2]) - max(x0, q[0]), x1 - x0
                        strip = [max(x0, q[0]), q[3], min(x1, q[2]), y0]
                    else:
                        gap, ov, span = q[1] - y1, min(x1, q[2]) - max(x0, q[0]), x1 - x0
                        strip = [max(x0, q[0]), y1, min(x1, q[2]), q[1]]
                    if not (0.5 <= gap <= reach * ppm) or ov < 0.5 * span:
                        continue
                    if any(min(w["rect"][2], strip[2]) - max(w["rect"][0], strip[0]) > tol and
                           min(w["rect"][3], strip[3]) - max(w["rect"][1], strip[1]) > tol for w in doc["walls"]):
                        continue
                    if any(other is not room and any(min(o[2], strip[2]) - max(o[0], strip[0]) > 0 and
                                                     min(o[3], strip[3]) - max(o[1], strip[1]) > 0 for o in other["rects"])
                           for other in doc["rooms"]):
                        continue
                    room["rects"].append(_clip_rect(strip, W, H))
                    done.append({"stair": st["id"], "room": room["id"], "strip": [round(v, 1) for v in strip]})
    return done


def enclose(doc, m, T, ppm, W, H, report):
    """Grow rooms into the thin-outlined boxes beyond the wall line (tools/auto_enclosure.py) and add their thin walls."""
    found = EN.find(doc, m, T, ppm)
    if not found:
        return
    by_id = {r["id"]: r for r in doc["rooms"]}
    n = {"h": sum(1 for w in doc["walls"] if w["id"].startswith("wh")), "v": sum(1 for w in doc["walls"] if w["id"].startswith("wv"))}
    for f in found:
        room = by_id[f["room"]]
        room["rects"].append(_clip_rect(f["rect"], W, H))
        for q in f["walls"]:
            q = _clip_rect(q, W, H)
            if q[2] - q[0] < 1 or q[3] - q[1] < 1:
                continue
            k = "h" if (q[2] - q[0]) >= (q[3] - q[1]) else "v"
            n[k] += 1
            doc["walls"].append({"id": f"w{k}{n[k]}", "rect": q})
    report["enclosures"] = [{"room": f["room"], "side": f["side"], "rect": f["rect"]} for f in found]


def walls_in_symbols(walls, det, T, doc, share=0.7):
    """Wall bands that lie (by `share` of their area) inside a confident furniture symbol (wardrobe, counter, bed...):
    the symbol's outline, not a wall. A band with a different room on each side (a symbol drawn
    over a real wall, or detected a little off) stays."""
    def room_at(x, y):
        return next((r["id"] for r in doc["rooms"] if any(q[0] <= x <= q[2] and q[1] <= y <= q[3] for q in r["rects"])), None)

    def divides(r):
        d = 1.5 * T
        if (r[2] - r[0]) >= (r[3] - r[1]):
            pts = [((r[0] + r[2]) / 2 + f * (r[2] - r[0]) / 2, y) for f in (-0.6, 0, 0.6) for y in (r[1] - d, r[3] + d)]
        else:
            pts = [(x, (r[1] + r[3]) / 2 + f * (r[3] - r[1]) / 2) for f in (-0.6, 0, 0.6) for x in (r[0] - d, r[2] + d)]
        a = {room_at(*p) for p in pts[0::2]} - {None}
        b = {room_at(*p) for p in pts[1::2]} - {None}
        return bool(a and b and not (a & b))

    boxes = [f["rect"] for f in det.get("furniture", []) if f["conf"] >= SY.SHOW]   # not stairs: walls box them in
    pad = 0.3 * T
    out = []
    for b in walls:
        r = b.rect()
        a = max(1e-6, (r[2] - r[0]) * (r[3] - r[1]))
        for q in boxes:
            ix = max(0, min(r[2], q[2] + pad) - max(r[0], q[0] - pad))
            iy = max(0, min(r[3], q[3] + pad) - max(r[1], q[1] - pad))
            if ix * iy >= share * a and not divides(r):
                out.append(b)
                break
    return out


def name_passages(doc):
    """An unlabelled region ("Room N") that several doors open into, or a long narrow one, is a passage."""
    n = 0
    for r in doc["rooms"]:
        if not re.fullmatch(r"Room \d+", r["name"] or ""):
            continue
        rs = r["rects"]
        box = [min(q[0] for q in rs), min(q[1] for q in rs), max(q[2] for q in rs), max(q[3] for q in rs)]
        doors = sum(1 for d in doc["doors"] if any(_touch(d["rect"], q, 4) for q in rs))
        w, h = box[2] - box[0], box[3] - box[1]
        if doors >= 2 or max(w, h) >= 3 * min(w, h):
            n += 1
            r["name"] = "Passage" if n == 1 else f"Passage {n}"
            r["type"] = "lobby"
            ids = {q["id"] for q in doc["rooms"]}
            rid = "passage" if n == 1 else f"passage_{n}"
            r["id"] = rid if rid not in ids else r["id"]


def _touch(a, b, tol):
    return a[0] - tol <= b[2] and b[0] - tol <= a[2] and a[1] - tol <= b[3] and b[1] - tol <= a[3]


def _clip_rect(r, W, H):
    x0, y0, x1, y1 = (round(float(v), 2) for v in r)
    x0, x1 = min(max(0.0, x0), W), min(max(0.0, x1), W)
    y0, y1 = min(max(0.0, y0), H), min(max(0.0, y1), H)
    return [x0, y0, max(x0, x1), max(y0, y1)]


def to_doc(walls, doors, windows, rooms, beams, texts, ppm, T, W, H, src):
    C = lambda r: _clip_rect(r, W, H)
    tags = texts["tags"] if texts else []
    sills = texts["sills"] if texts else []

    def near_tag(rect, kinds, maxd):
        cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        best = None
        for t in tags:
            if t["tag"][0] not in kinds:
                continue
            # distance from the tag centre to the rect
            dx = max(rect[0] - t["c"][0], 0, t["c"][0] - rect[2])
            dy = max(rect[1] - t["c"][1], 0, t["c"][1] - rect[3])
            d = math.hypot(dx, dy)
            if d <= maxd and (best is None or d < best[0]):
                best = (d, t)
        return best[1] if best else None

    doc = {"$schema": "../schemas/plan_src.schema.json", "format": P.FORMAT,
           "image": "plan/" + (pathlib.Path(src).name if not isinstance(src, (bytes, bytearray)) else "plan.png"),
           "px_per_m": ppm, "origin": [0, 0], "slab": 3.0, "door_head": 2.1,
           "walls": [], "headers": [], "windows": [], "doors": [], "rooms": []}
    doc["image"] = re.sub(r"[^A-Za-z0-9._/-]", "_", doc["image"])[:120]
    # walls, longest first, ids by orientation
    ws = sorted(walls, key=lambda b: (-b.length, b.a0, b.s0))
    nh = nv = 0
    for b in ws:
        if b.axis == "h":
            nh += 1
            b.id = f"wh{nh}"
        else:
            nv += 1
            b.id = f"wv{nv}"
        doc["walls"].append({"id": b.id, "rect": C(b.rect())})
    for k, d in enumerate(sorted(doors, key=lambda g: (_orect(g)[1], _orect(g)[0])), 1):
        r = C(_orect(d))
        tg = near_tag(r, "D", 3 * T + (d["s1"] - d["s0"]))
        h = d["axis"] == "h"
        end = d["s0"] if d["hinge_end"] == 0 else d["s1"]
        face = d["a0"] if d["side"] < 0 else d["a1"]
        L = d["s1"] - d["s0"]
        hinge = [end, face] if h else [face, end]
        leaf = [end, face + d["side"] * L] if h else [face + d["side"] * L, end]
        did = f"d{k}"
        doc["doors"].append({"id": did, "tag": tg["tag"] if tg else "D", "rect": r, "head": 2.1, "state": "open",
                             "hinge": [round(min(max(v, 0), lim), 2) for v, lim in zip(hinge, (W, H))],
                             "leaf_end": [round(min(max(v, 0), lim), 2) for v, lim in zip(leaf, (W, H))]})
        doc["headers"].append({"id": f"hd_{did}", "rect": r, "z0": 2.1, "z1": 3.0})
    for k, g in enumerate(beams, 1):
        doc["headers"].append({"id": f"beam{k}", "rect": C(_orect(g)), "z0": 2.4, "z1": 3.0})
    for k, w in enumerate(sorted(windows, key=lambda g: (_orect(g)[1], _orect(g)[0])), 1):
        r = C(_orect(w))
        tg = near_tag(r, "WV", 3 * T + 0.5 * (w["s1"] - w["s0"]))
        tag = tg["tag"] if tg else "W"
        sill, head = HEIGHTS["V" if tag.startswith("V") else "W"]
        for s in sills:                                   # 'W4 S.L.40"': sill level in inches, written beside the tag
            if tg and math.hypot(s["c"][0] - tg["c"][0], s["c"][1] - tg["c"][1]) < 1e-6 + 2 * T + (tg["box"][3] - tg["box"][1]) * 3:
                sill = round(s["in"] * 0.0254, 2)
        if sill >= head:
            sill = round(head - 0.3, 2)
        doc["windows"].append({"id": f"w{k}", "tag": tag, "rect": r, "sill": sill, "head": head})
    seen, gen = set(), 0
    for r in sorted(rooms, key=lambda r: (_bbox(r["rects"])[1], _bbox(r["rects"])[0])):
        name = r["name"]
        if not name:
            gen += 1
            name = f"Room {gen}"
        rid = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "room"
        if not rid[0].isalpha():
            rid = "r_" + rid
        rid = rid[:40]
        base, k = rid, 2
        while rid in seen:
            rid, k = f"{base}_{k}", k + 1
        seen.add(rid)
        e = {"id": rid, "name": name, "rects": [C(q) for q in r["rects"]], "ceiling": 3.0 if r.get("open") else 2.7,
             "floor": "floor_main", "label": [round(float(r["label"][0]), 2), round(float(r["label"][1]), 2)]}
        if r.get("size"):
            e["written_size"] = " x ".join(fmt_ft(v) for v in r["size"])[:40]
        t = P.room_type(e)
        e["type"] = t
        e["floor"] = {"bedroom": "floor_bed", "toilet": "floor_wet", "wash": "floor_out", "pooja": "floor_pooja",
                      "verandah": "floor_out"}.get(t, "floor_main")
        if t == "wash" and r.get("open") is None:
            e["floor"] = "floor_wet"
        doc["rooms"].append(e)
    if doc["walls"]:
        doc["origin"] = [min(w["rect"][0] for w in doc["walls"]), min(w["rect"][1] for w in doc["walls"])]
        hb = _bbox([w["rect"] for w in doc["walls"]])
        a, b = [hb[0], hb[1]], [hb[2], hb[1]]
        mlen = round((hb[2] - hb[0]) / ppm, 4)
        if mlen > 0.1:
            doc["px_per_m"] = (hb[2] - hb[0]) / mlen        # exactly what the editor's Scale tool would compute
            doc["editor"] = {"scale": {"a": a, "b": b, "m": mlen}, "grid": list(doc["origin"])}
    return doc


# ------------------------------------------------------------------------------------------------ debug overlay
PAL = {"room": (90, 170, 255), "wall": (230, 30, 30), "door": (0, 170, 60), "window": (0, 90, 255), "beam": (200, 0, 200),
       "column": (140, 0, 0), "stair": (120, 40, 200), "proj": (0, 150, 150), "furniture": (255, 120, 0), "north": (0, 0, 0),
       "text": (110, 110, 110), "low": (150, 150, 150)}
SHORT = {"bed": "bed", "bedside": "side", "wardrobe": "wardrobe", "sofa": "sofa", "coffee_table": "table", "tv_unit": "TV",
         "mandir": "pooja", "rug": "rug", "dining_table": "dining", "chair": "ch", "counter": "counter", "hob": "hob",
         "sink": "sink", "fridge": "fridge", "squat_pan": "Ind. WC", "wc": "WC", "basin": "basin", "shelf": "shelf"}


def overlay(rgb, doc, path, extra=None, report=None):
    """What the tracer captured, colour-coded on the faded drawing, with a legend. Room names go in a chip at the room's
    corner (not over the drawing's own label, which read as the text twice). extra: the symbol detections (low-confidence
    ones in grey)."""
    img = (rgb.astype(np.float32) * 0.45 + 140).astype(np.uint8)
    H, W = img.shape[:2]
    s = max(1.0, min(H, W) / 1300)
    lw = max(1, int(round(2 * s)))
    fs = 0.42 * s
    ov = img.copy()
    I = lambda v: int(round(float(v)))
    for r in doc["rooms"]:
        for q in r["rects"]:
            cv2.rectangle(ov, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["room"], -1)
    img = cv2.addWeighted(ov, 0.30, img, 0.70, 0)
    for w in doc["walls"]:
        q = w["rect"]
        cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["wall"], -1)
    for h in doc["headers"]:
        if h["id"].startswith("beam"):
            q = h["rect"]
            cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["beam"], lw)
    for d in doc["doors"]:
        q = d["rect"]
        cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["door"], -1)
        cv2.line(img, (I(d["hinge"][0]), I(d["hinge"][1])), (I(d["leaf_end"][0]), I(d["leaf_end"][1])), PAL["door"], lw)
    for w in doc["windows"]:
        q = w["rect"]
        cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["window"], -1)
    for q in doc.get("columns", []):
        cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["column"], -1)
    for p in doc.get("projections", []):
        q = p["rect"]
        cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["proj"], lw)
    for st in doc.get("stairs", []):
        for run in st["runs"]:
            q = run["rect"]
            cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["stair"], lw)
            n = run.get("treads", 1)
            if run["id"] == "landing":
                cv2.line(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["stair"], 1)
                cv2.line(img, (I(q[0]), I(q[3])), (I(q[2]), I(q[1])), PAL["stair"], 1)
                continue
            along_x = run["from"] in "ew"
            for k in range(1, n):
                if along_x:
                    x = q[0] + (q[2] - q[0]) * k / n
                    cv2.line(img, (I(x), I(q[1])), (I(x), I(q[3])), PAL["stair"], 1)
                else:
                    y = q[1] + (q[3] - q[1]) * k / n
                    cv2.line(img, (I(q[0]), I(y)), (I(q[2]), I(y)), PAL["stair"], 1)
            cx, cy = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
            a = {"w": (q[0], cy), "e": (q[2], cy), "n": (cx, q[1]), "s": (cx, q[3])}[run["from"]]
            b = {"w": (q[2], cy), "e": (q[0], cy), "n": (cx, q[3]), "s": (cx, q[1])}[run["from"]]
            cv2.arrowedLine(img, (I(a[0]), I(a[1])), (I(b[0]), I(b[1])), PAL["stair"], lw + 1, tipLength=0.12)
    for f in doc.get("furniture", []):
        q = f["rect"]
        cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["furniture"], lw)
        if f.get("face"):
            cx, cy = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
            dx, dy = {"n": (0, -1), "s": (0, 1), "e": (1, 0), "w": (-1, 0)}[f["face"]]
            L = 0.3 * min(q[2] - q[0], q[3] - q[1]) + 3
            cv2.arrowedLine(img, (I(cx), I(cy)), (I(cx + dx * L), I(cy + dy * L)), PAL["furniture"], 1, tipLength=0.4)
        cv2.putText(img, SHORT.get(f["type"], f["type"]), (I(q[0]) + 2, I(q[1]) + I(12 * s)), cv2.FONT_HERSHEY_SIMPLEX,
                    fs * 0.8, (150, 60, 0), 1, cv2.LINE_AA)
    for k, lst in (extra or {}).items():                     # low-confidence detections: grey, not in the draft
        if k not in ("columns", "stairs", "projections", "furniture"):
            continue
        for d in lst:
            if d.get("conf", 1) < SY.SHOW:
                q = d["rect"]
                cv2.rectangle(img, (I(q[0]), I(q[1])), (I(q[2]), I(q[3])), PAL["low"], 1)
    for a in doc.get("annotations", []):
        if a["kind"] == "tag":
            cv2.circle(img, (I(a["c"][0]), I(a["c"][1])), I(4 * s), PAL["text"], 1)
    nth = doc.get("north")
    if nth:
        cx, cy = nth["at"]
        L = 40 * s
        ang = math.radians(nth["deg"])
        cv2.arrowedLine(img, (I(cx), I(cy)), (I(cx + L * math.sin(ang)), I(cy - L * math.cos(ang))), PAL["north"], lw + 1, tipLength=0.3)
    for r in doc["rooms"]:                                   # name chip in the room's top-left corner
        q = min(r["rects"], key=lambda q: (q[1], q[0]))
        txt = r["name"][:24]
        (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
        x, y = I(q[0]) + 3, I(q[1]) + 3
        cv2.rectangle(img, (x, y), (x + tw + 6, y + th + 6), (255, 255, 255), -1)
        cv2.rectangle(img, (x, y), (x + tw + 6, y + th + 6), PAL["room"], 1)
        cv2.putText(img, txt, (x + 3, y + th + 2), cv2.FONT_HERSHEY_SIMPLEX, fs, (20, 60, 140), 1, cv2.LINE_AA)
    # legend
    rows = [("wall", "walls"), ("door", "doors + leaf"), ("window", "windows"), ("beam", "beams"), ("column", "columns"),
            ("stair", "stairs (arrow = up)"), ("proj", "box windows / sunshades"), ("furniture", "furniture (arrow = front)"),
            ("room", "rooms (name chip)"), ("text", "tags read"), ("low", "unsure (not in draft)")]
    cnt = {"wall": len(doc["walls"]), "door": len(doc["doors"]), "window": len(doc["windows"]), "column": len(doc.get("columns", [])),
           "stair": len(doc.get("stairs", [])), "proj": len(doc.get("projections", [])), "furniture": len(doc.get("furniture", [])),
           "room": len(doc["rooms"]), "text": sum(1 for a in doc.get("annotations", []) if a["kind"] == "tag"),
           "beam": sum(1 for h in doc["headers"] if h["id"].startswith("beam"))}
    lh = I(18 * s)
    pw = I(300 * s)
    ph = lh * (len(rows) + 1) + 8
    canvas = np.full((max(H, ph + 12), W + pw + 12, 3), 255, np.uint8)  # legend in a strip right of the drawing
    canvas[:H, :W] = img
    img = canvas
    ox = W
    cv2.rectangle(img, (ox + 6, 6), (ox + 6 + pw, 6 + ph), (0, 0, 0), 1)
    cv2.putText(img, "auto_trace: what was captured", (ox + 12, 6 + lh), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), 1, cv2.LINE_AA)
    for i, (k, label) in enumerate(rows, 2):
        y = 6 + lh * i
        cv2.rectangle(img, (ox + 12, y - lh + 6), (ox + 12 + lh - 4, y - 2), PAL[k], -1)
        n = cnt.get(k)
        cv2.putText(img, f"{label}" + (f": {n}" if n is not None else ""), (ox + 12 + lh + 4, y - 4), cv2.FONT_HERSHEY_SIMPLEX,
                    fs * 0.9, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(str(path), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))


# ------------------------------------------------------------------------------------------------ comparison
def compare(doc, ref, k=1.0):
    """Match items of doc against a reference trace of the same image (ref's pixels times k = doc's pixels), positions in
    metres at the reference scale. Returns per kind: n_ref, n_new, matched within 5 cm / 15 cm, worst, false positives."""
    from scipy.optimize import linear_sum_assignment
    ppm = ref["px_per_m"] * k
    out = {}
    for kind in ("walls", "doors", "windows", "rooms"):
        A = [(_bbox(x["rects"]) if kind == "rooms" else x["rect"]) for x in doc.get(kind, [])]
        B = [[v * k for v in (_bbox(x["rects"]) if kind == "rooms" else x["rect"])] for x in ref.get(kind, [])]
        res = {"ref": len(B), "new": len(A), "m5": 0, "m15": 0}
        if A and B:
            cost = np.abs(np.array(A)[:, None, :] - np.array(B)[None, :, :]).max(axis=2) / ppm
            ii, jj = linear_sum_assignment(np.minimum(cost, 10))
            d = cost[ii, jj]
            res["m5"], res["m15"] = int((d <= 0.05).sum()), int((d <= 0.15).sum())
        res["fp15"] = res["new"] - res["m15"]
        out[kind] = res
    out["scale_error"] = round(doc["px_per_m"] / ppm - 1, 4)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("image")
    ap.add_argument("--out", required=True, help="plan_src.json to write")
    ap.add_argument("--debug-overlay", help="PNG of what was found")
    ap.add_argument("--px-per-m", type=float, help="known scale in working-image pixels (skips the estimate)")
    ap.add_argument("--known-dim", help="X0,Y0,X1,Y1,METRES: two points of the input image and the real length between them")
    ap.add_argument("--mode", choices=("scan", "photo"), help="skip the scan/photo decision")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--report", help="write the report JSON here (also printed)")
    ap.add_argument("--work-image", help="PNG of the image the draft's pixels belong to (a straightened photo, a PDF page, a drawn DXF)")
    ap.add_argument("--compare", help="reference plan_src.json of the same image: print match rates")
    ap.add_argument("--ref-image-scale", type=float, default=1.0, help="this image's size / the reference image's size")
    a = ap.parse_args(argv)
    kd = None
    if a.known_dim:
        try:
            x0, y0, x1, y1, mtr = (float(v) for v in a.known_dim.split(","))
        except ValueError:
            ap.error("--known-dim X0,Y0,X1,Y1,METRES (two image points and the length between them)")
        kd = {"a": [x0, y0], "b": [x1, y1], "m": mtr}
    try:
        doc, rep, dbg = trace(a.image, a.px_per_m, not a.no_ocr, known_dim=kd, mode=a.mode)
    except (ValueError, OSError) as e:
        print(f"auto_trace: {a.image}: {e}", file=sys.stderr)
        return 2
    pathlib.Path(a.out).write_text(json.dumps(doc, indent=1))
    if a.work_image:
        cv2.imwrite(a.work_image, cv2.cvtColor(dbg["rgb"], cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 9])
    if a.debug_overlay:
        overlay(dbg["rgb"], doc, a.debug_overlay, dbg.get("symbols"))
    if a.compare:
        rep["compare"] = compare(doc, json.loads(pathlib.Path(a.compare).read_text()), a.ref_image_scale)
    text = json.dumps(rep, indent=1, default=str)
    if a.report:
        pathlib.Path(a.report).write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
